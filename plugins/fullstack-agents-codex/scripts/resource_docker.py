"""What Docker and PostgreSQL say about tracked containers, images, volumes, networks and databases. Read only.

One snapshot serves a whole review. Container environments are read for references and never kept or printed."""
import functools
import json
import os
import re
import subprocess
import time
from datetime import datetime
from functools import cached_property

from resource_operands import UNKNOWN

PROJECT = "com.docker.compose.project"
KINDS = {"container", "image", "volume", "network", "compose", "database"}
UNITS = {"B": 1, "KB": 10 ** 3, "MB": 10 ** 6, "GB": 10 ** 9, "TB": 10 ** 12}


class Unavailable(Exception):
    """Docker or a database server does not answer, so nothing can be said about the resource."""


class Missing(Unavailable):
    """There is no Docker client on this host at all."""


def run(*argv, timeout=60, cwd=None, env=None):
    """(exit code, output, error) of a client command; `env` changes its environment, None unsets a variable."""
    given = {name: value for name, value in {**os.environ, **env}.items() if value is not None} if env else None
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False, cwd=cwd, env=given)
    except FileNotFoundError:
        raise Missing(f"{argv[0]} is not installed") from None
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unavailable(f"{argv[0]}: {type(error).__name__}") from None
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def epoch(text):
    """Epoch seconds of Docker's RFC 3339 times, which carry nanoseconds; None for its zero time."""
    match = re.match(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d)(\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?", text or "")
    if not match or match[1].startswith("0001"):
        return None
    zone = "+00:00" if match[4] in (None, "Z") else match[4]
    return datetime.fromisoformat(f"{match[1]}T{match[2]}{(match[3] or '')[:7]}{zone}").timestamp()


def bytes_of(text):
    """Bytes of a figure Docker prints, such as 1.26GB."""
    match = re.match(r"([\d.]+)\s*([kKMGT]?B)", text or "")
    return int(float(match[1]) * UNITS[match[2].upper()]) if match else None


class Docker:
    def __init__(self, sizes_of=None, timeout=60):
        """`sizes_of`: an earlier snapshot whose slow size accounting is used again. `timeout`: a hook must answer fast, so a short
        one also limits all calls of this object together."""
        self.timeout = timeout
        self.deadline = time.monotonic() + 3 * timeout if timeout < 10 else None
        if sizes_of and "usage" in sizes_of.__dict__:
            self.usage = sizes_of.usage

    def run(self, *argv, timeout=None, **where):
        limit = timeout or self.timeout
        if self.deadline is not None and (limit := min(limit, self.deadline - time.monotonic())) <= 0:
            raise Unavailable("Docker did not answer in time")
        return run(*argv, timeout=limit, **where)

    @cached_property
    def containers(self):
        code, out, error = self.run("docker", "ps", "-aq", "--no-trunc")
        if code:
            raise Unavailable(f"Docker does not answer: {error[:120]}")
        return self._inspect("container", out.split())

    def _inspect(self, kind, names):
        """Inspect data of the named objects; one that is gone meanwhile is left out, any other failure is no answer."""
        if not names:
            return []
        code, out, error = self.run("docker", kind, "inspect", *names)
        if code and not _gone(error):
            raise Unavailable(f"Docker does not answer: {error[:120]}")
        return json.loads(out) if out else []

    def _list(self, *argv):
        code, out, error = self.run("docker", *argv)
        if code:
            raise Unavailable(f"Docker does not answer: {error[:120]}")
        return out

    def one(self, kind, name):
        """The object, or None when Docker says it does not exist."""
        if kind == "container":
            return next((c for c in self.containers if name in (c["Name"].lstrip("/"), c["Id"])), None)
        code, out, error = self.run("docker", kind, "inspect", name)
        return _answer(code, out, error)

    @cached_property
    def usage(self):
        """Docker's own accounting of shared and unique bytes: several seconds, so only for images and volumes."""
        code, out, error = self.run("docker", "system", "df", "-v", "--format", "json", timeout=120)
        if code:
            raise Unavailable(f"docker system df: {error[:120]}")
        return json.loads(out)

    def members(self, project):
        """(kind, name, created) of every object that carries the Compose project's label."""
        found = [("container", c["Name"].lstrip("/"), epoch(c["Created"])) for c in self.containers
                 if (c["Config"].get("Labels") or {}).get(PROJECT) == project]
        for kind, field in (("network", "Created"), ("volume", "CreatedAt")):
            out = self._list(kind, "ls", "-q", "--filter", f"label={PROJECT}={project}")
            found += [(kind, item["Name"], epoch(item[field])) for item in self._inspect(kind, out.split())]
        out = self._list("image", "ls", "--filter", f"label={PROJECT}={project}", "--format", "{{.Repository}}:{{.Tag}}")
        for tag in sorted({name for name in out.split() if "<none>" not in name}):
            image = self.one("image", tag)
            found.append(("image", tag, epoch((image.get("Metadata") or {}).get("LastTagTime")) if image else None))
        return found

    def mounting(self, volume):
        return [c for c in self.containers if any(m.get("Name") == volume for m in c.get("Mounts") or [])]

    def volumes_of(self, name):
        """{volume: whether Docker made it without a name for this container, and nobody named it on the command line}."""
        item = self.one("container", name) or {}
        host = item.get("HostConfig") or {}
        asked = {bind.split(":")[0] for bind in host.get("Binds") or []} | {m.get("Source") for m in host.get("Mounts") or []}
        names = [m["Name"] for m in item.get("Mounts") or [] if m.get("Type") == "volume" and m.get("Name")]
        return {v["Name"]: "com.docker.volume.anonymous" in (v.get("Labels") or {}) and v["Name"] not in asked and not host.get("VolumesFrom") for v in self._inspect("volume", names)}

    def binding(self, path):
        """Containers, running or not, that mount `path`, something inside it or a parent of it other than /."""
        return [c for c in self.containers if any(
            s == path or s.startswith(path + "/") or path.startswith(s + "/")
            for s in (m.get("Source", "") for m in c.get("Mounts") or [] if m.get("Type") == "bind") if len(s) > 1)]

    def names(self, kind):
        """Stable names of every object of a kind: container and network ids, image ids with tags, volume names."""
        command = {"container": ("ps", "-aq", "--no-trunc"), "volume": ("volume", "ls", "-q"), "network": ("network", "ls", "-q", "--no-trunc"),
                   "image": ("image", "ls", "--no-trunc", "--format", "{{.ID}} {{.Repository}}:{{.Tag}}")}[kind]
        return sorted(set(self._list(*command).splitlines()))

    def referring(self, container):
        """Other running containers whose environment names this one while they share a network with it."""
        name, networks = container["Name"].lstrip("/"), set(container["NetworkSettings"].get("Networks") or {}) - {"bridge", "host", "none"}
        word = re.compile(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])")
        return [other["Name"].lstrip("/") for other in self.containers
                if other["Id"] != container["Id"] and other["State"].get("Running")
                and networks & set(other["NetworkSettings"].get("Networks") or {})
                and any(word.search(entry) for entry in other["Config"].get("Env") or [])]


def _gone(error):
    """Whether every line of an error says that an object does not exist."""
    return bool(error) and all(GONE.search(line.strip()) for line in error.splitlines() if line.strip())


def _answer(code, out, error):
    """The inspected object, None when Docker itself says that there is none."""
    if code and not _gone(error):
        raise Unavailable(f"Docker does not answer: {error[:120]}")
    return json.loads(out)[0] if not code else None


def object_identity(docker, kind, name):
    """(Docker's own id of a named object or '' when it does not exist, when it was created)."""
    if kind == "container":  # asked directly: one call instead of a snapshot of every container
        code, out, error = docker.run("docker", "container", "inspect", name)
        item = _answer(code, out, error)
    else:
        item = docker.one(kind, name)
    if item is None:
        return "", None
    if kind == "volume":
        return f"{item['Name']} {item.get('CreatedAt')}", epoch(item.get("CreatedAt"))
    return item["Id"], None if kind == "image" else epoch(item["Created"])  # an image's build date says nothing about its arrival


def database_identity(docker, identity, attrs):
    """(server container and oid, creation time) of a PostgreSQL database in a container."""
    server, name = attrs.get("container"), identity.rsplit("/", 1)[-1]
    if not server:
        raise Unavailable("a database of a host server cannot be checked")
    holder, _ = object_identity(docker, "container", server)
    if not holder:
        return "", None
    user = attrs.get("user") or "postgres"
    query = ("SELECT d.oid, extract(epoch FROM (pg_stat_file('base/' || d.oid || '/PG_VERSION')).modification) "
             f"FROM pg_database d WHERE d.datname = '{name}'")
    code, out, error = docker.run("docker", "exec", server, "psql", "-U", user, "-d", "postgres", "-AtF,", "-c", query)
    if code:
        raise Unavailable(f"PostgreSQL in {server}: {error[:120]}")
    oid, _, born = out.partition(",")
    return (f"{holder} {oid}", float(born)) if oid else ("", None)


def _connected_ports():
    """Remote ports of this host's established TCP connections."""
    ports = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(table, encoding="ascii") as handle:
                rows = [line.split() for line in list(handle)[1:]]
        except OSError:
            continue
        ports |= {int(row[2].rsplit(":", 1)[1], 16) for row in rows if row[3] == "01"}
    return ports


# Docker's own words for an object that does not exist; a missing socket or client plugin says "no such file" or "not found" too.
GONE = re.compile(r"^(?:error(?: response from daemon)?: )?(?:(?:no such (?:container|image|volume|network|object)|"
                  r"get \S+: no such volume)\b.*|(?:network|volume|image|container) \S+ not found)$", re.IGNORECASE)
POSTGRES = re.compile(r"postgres|postgis|timescale|pgvector")
SERVERS = re.compile(r"redis|valkey|keydb|mysql|mariadb|percona|mongo|elastic|opensearch|clickhouse|cassandra|rabbitmq|kafka|minio|qdrant|neo4j|influx|couch|mssql|oracle")
DATA_FILES = ("PG_VERSION", ".sqlite", ".sqlite3", ".db", ".dump", ".sql.gz")
WRITTEN = (*DATA_FILES, ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".parquet", ".avro", ".xlsx", ".sql", ".tar", ".tgz", ".gz", ".zip", ".rdb",
           ".aof", ".bak", ".mdb", ".ibd", ".pdf")
RESULTS = (".sql", ".csv", ".tsv", ".parquet", ".avro", ".ndjson", ".xlsx", ".xls", ".docx", ".rdb", ".aof", ".bak", ".mdb", ".ibd")  # no build writes these
SCRATCH = tuple(f"/{name}/" for name in (  # what a running system writes by itself
    "tmp", "var/tmp", "run", "var/run", "var/lock", "var/log", "var/cache", "proc", "sys", "dev", "bin", "sbin", "lib", "lib64", "usr/bin", "usr/sbin",
    "usr/lib", "usr/lib64", "usr/libexec", "usr/include", "usr/local/bin", "usr/local/lib", "usr/local/include", "usr/share/doc", "usr/share/man",
    "usr/share/info", "usr/share/locale", "usr/share/zoneinfo", "usr/share/ca-certificates", "var/lib/apt", "var/lib/dpkg", "etc/apk"))
INSTALLED = {"node_modules", "site-packages", "dist-packages", "__pycache__", ".cache", ".npm"}
LIST_DATABASES = "SELECT datname FROM pg_database WHERE NOT datistemplate"
HAS_TABLES = "SELECT 1 FROM pg_stat_user_tables LIMIT 1"


def _environment(item, name):
    return next((entry.partition("=")[2] for entry in item["Config"].get("Env") or [] if entry.startswith(name + "=")), "")


def data_server(item):
    """Which data server a container runs: postgres, another one's name, or ''."""
    words = " ".join([item["Config"].get("Image", "").rsplit("/", 1)[-1], *(m.get("Destination", "") for m in item.get("Mounts") or [])]).lower()
    if POSTGRES.search(words) or _environment(item, "PGDATA"):
        return "postgres"
    match = SERVERS.search(words)
    return match[0] if match else ""


def undeclared_data(docker, item, host):
    """Doubts about what a data server holds. Calling a container or volume temporary says nothing about the data in it."""
    server, name = data_server(item), item["Name"].lstrip("/")
    if not server:
        return []
    if server != "postgres":
        return [f"FSA cannot read what {server} holds"]
    if item["Id"] in host.stopped:
        return []  # listed right before this cleanup stopped it
    if not item["State"].get("Running"):
        return [f"{name} is a stopped PostgreSQL server, so its databases cannot be listed: start it first"]
    user = _environment(item, "POSTGRES_USER") or "postgres"

    def ask(database, query):
        code, out, error = docker.run("docker", "exec", item["Id"], "psql", "-U", user, "-d", database, "-At", "-c", query)
        if code:
            raise Unavailable(f"the databases of {name} cannot be read: {error[:120]}")
        return out.splitlines()
    try:
        names = [d for d in ask("postgres", LIST_DATABASES) if ("database", f"{name}/{d}") not in host.ours]
        own = {"postgres", _environment(item, "POSTGRES_DB") or user}  # the server makes these itself: they count once they hold tables
        unknown = [d for d in names if d not in own]
        used = [d for d in names if d in own and ask(d, HAS_TABLES)]
    except Unavailable as error:
        return [str(error)]
    return [f"{name} holds databases nobody proved to be this task's: {', '.join(unknown[:5])}"] * bool(unknown) + \
        [f"{name} has tables in its default database: {', '.join(used)}"] * bool(used)


NEXT_TRANSACTION = "SELECT txid_snapshot_xmax(txid_current_snapshot())"


def transactions(docker, item):
    """`transaction <container id> <next number>` of a running PostgreSQL server, '' when nobody can say. Whatever changes data, tables or
    databases takes a number; reading, checkpoints and the shutdown itself take none."""
    if data_server(item) != "postgres" or not item["State"].get("Running"):
        return ""
    try:
        code, out, _ = docker.run("docker", "exec", item["Id"], "psql", "-U", _environment(item, "POSTGRES_USER") or "postgres", "-d", "postgres", "-At",
                                  "-c", NEXT_TRANSACTION)
    except Unavailable:
        return ""
    return f"transaction {item['Id']} {out}" if not code and out.isdigit() else ""


def _written(docker, item):
    """(data files, other files) a container wrote outside its mounts: they go with it."""
    code, out, error = docker.run("docker", "diff", item["Id"])
    if code:
        raise Unavailable(f"docker diff: {error[:120]}")
    mounts = tuple(m["Destination"].rstrip("/") + "/" for m in item.get("Mounts") or [] if m.get("Destination"))
    lines = [(line[0], line[2:]) for line in out.splitlines() if line[:2] in ("A ", "C ", "D ")]
    folders = {path.rpartition("/")[0] for _, path in lines}
    found = [(how, path) for how, path in lines if how != "D" and not (path + "/").startswith(mounts)]
    files = [(how, path) for how, path in found if path not in folders and not path.startswith(SCRATCH) and not INSTALLED & set(path.split("/"))]
    data = [path for how, path in found if path.endswith(DATA_FILES) or (how, path) in files and path.endswith(WRITTEN)]
    other = [path for how, path in files if path not in data and not (how == "C" and path.startswith("/etc/"))]  # an entry point adapts its settings
    return data, other


def _written_data(docker, item):
    """The same with only the folders of the other files."""
    data, other = _written(docker, item)
    return data, sorted({path.rpartition("/")[0] or "/" for path in other})


ADAPTED = re.compile(r"(?:\.log|\.pid|\.sock|\.lock|\.pyc)$|^/(?:root|home/[^/]+)/\.|/\.next/")  # traces of running, not work


def lost_by_recreation(docker, step):
    """`container:path` of what the containers that a Compose command makes anew hold outside their mounts.

    `step`: project, services, forced, policy (whether `pull_policy` counts), alone (--no-deps), renewed (images an earlier step may replace), argv (Compose's own options),
    folder and env. Asked only once something was written: whether the command reaches that service and would make its container anew at all."""
    labelled = [(item, item["Config"].get("Labels") or {}) for item in docker.containers]
    named, hashes, configured, lost = set(step["services"]), None, None, []
    for item, labels in labelled:
        service = labels.get("com.docker.compose.service")
        if labels.get(PROJECT) != step["project"] or step["alone"] and named and service not in named:
            continue
        data, other = _written(docker, item)
        written = data + [path for path in other if not ADAPTED.search(path)]
        if not written:
            continue
        dependency = bool(named) and service not in named
        if configured is None and (dependency or not step["forced"]):
            configured = _configuration(docker, step)
        if dependency and service not in _reached(named, configured, labelled, step["project"]):
            continue
        if not (step["forced"] or _image_moves(docker, step, item, service, configured)):
            hashes = _config_hashes(docker, step) if hashes is None else hashes
            if hashes.get(service) == labels.get("com.docker.compose.config-hash", "") and not _newer_image(docker, item):
                continue
        lost += [f"{item['Name'].lstrip('/')}:{path}" for path in written]
    return lost


def _configuration(docker, step):
    """{service: its present configuration}, as Compose itself reads it."""
    code, out, error = docker.run("docker", "compose", *step["argv"], "config", "--format", "json", cwd=step["folder"] or None, env=dict(step["env"]))
    try:
        return json.loads(out if not code else "")["services"] or {}
    except (ValueError, KeyError, TypeError):
        raise Unavailable(f"docker compose config: {error[:120]}") from None


@functools.lru_cache(maxsize=64)
def compose_name(argv, folder, env):
    """The project name Compose itself works out from these options, folder and variables; '' when it does not say. It only reads files."""
    try:
        code, out, _ = run("docker", "compose", *argv, "config", "--format", "json", timeout=2, cwd=folder or None, env=dict(env))
        return json.loads(out if not code else "")["name"] or ""
    except (Missing, Unavailable, ValueError, KeyError, TypeError):
        return ""


def _reached(named, configured, labelled, project):
    """The named services with everything they depend on, now or when their containers were made; every service when one of them is unknown."""
    if not named <= configured.keys():
        return {*configured, *(labels.get("com.docker.compose.service") for _, labels in labelled)}
    return _with_needs(named, configured, labelled, project)


def _with_needs(named, configured, labelled=(), project=""):
    needs = {name: set(service.get("depends_on") or ()) for name, service in configured.items()}
    for _, labels in labelled:
        if labels.get(PROJECT) == project:
            made = (part.partition(":")[0] for part in labels.get("com.docker.compose.depends_on", "").split(","))
            needs.setdefault(labels.get("com.docker.compose.service"), set()).update(filter(None, made))
    found, todo = set(), list(named)
    while todo:
        if (name := todo.pop()) not in found:
            found.add(name)
            todo += needs.get(name, ())
    return found


def full_name(name):
    """An image name as Docker itself completes it: registry, `library/` and tag."""
    first, slash, _ = name.partition("/")
    if not slash or not re.search(r"[.:]", first) and first != "localhost":
        name = f"docker.io/{name}"
    name = re.sub(r"^(?:index|registry-1)\.docker\.io/", "docker.io/", name)
    name = re.sub(r"^docker\.io/(?=[^/]+$)", "docker.io/library/", name)
    return name if "@" in name or ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def _pulls(settings):
    """Whether `up` gets the image of a service again although one is there."""
    return settings.get("pull_policy") not in (None, "", "missing", "if_not_present", "never")


def _image_moves(docker, step, item, service, configured):
    """Whether the image may become another one before the container is looked at again: by an earlier step of the line, or by `pull_policy`."""
    if step["policy"] and _pulls(configured.get(service) or {}):
        return True
    image, own = full_name(item["Config"]["Image"]), (step["project"], tuple(step["argv"]), step["folder"], step["env"])
    named = {*step["services"]} & configured.keys() if step["services"] else {"*"}
    groups = {own: {f"?{'' if step['alone'] else '+'}{name}" for name in named if step["policy"]}}
    for project, name, *call in step["renewed"]:
        if project != "image:":
            groups.setdefault((project, *call), set()).add(name)
        elif name in ("*", image):
            return True
    return any(_moved_by(docker, group, names, configured if group == own else None, image, service if group[0] == step["project"] else None)
               for group, names in groups.items())


def _moved_by(docker, group, names, configured, image, service):
    """Whether a Compose command of `group` (project, options, folder, environment) for the services `names` (`+`: with what they need; `?` in front: only
    where their `pull_policy` says so) may replace `image`, or that of `service` when it is its own project."""
    project, argv, folder, env = group
    if not names:
        return False
    if not project or any(re.search(r"[$`]", word) for word in argv) or service and {"*", "+*"} & names:
        return True
    configured = _configuration(docker, {"argv": argv, "folder": folder, "env": env}) if configured is None else configured
    moved = set()
    for name in names:
        plain = name.lstrip("?+")
        if plain != "*" and plain not in configured:
            return True  # one behind a profile, whose image and needs are not known here
        reached = {*configured} if plain == "*" else _with_needs({plain}, configured) if "+" in name else {plain}
        moved |= {one for one in reached if not name.startswith("?") or _pulls(configured.get(one) or {})}
    images = [name for one in moved for name in _image_names(project, one, configured.get(one) or {})]
    return service in moved or any(UNKNOWN in name or full_name(name) == image for name in images)


def _image_names(project, service, settings):
    """The image names a build or pull of a service gives to what it gets."""
    build = settings.get("build")
    return [settings.get("image") or f"{project}-{service}", *((build.get("tags") or ()) if isinstance(build, dict) else ())]


def _config_hashes(docker, step):
    """{service: hash of its present configuration}; a container with another one is made anew by `up`."""
    code, out, error = docker.run("docker", "compose", *step["argv"], "config", "--hash", "*", cwd=step["folder"] or None, env=dict(step["env"]))
    if code:
        raise Unavailable(f"docker compose config: {error[:120]}")
    return dict(line.split(None, 1) for line in out.splitlines() if len(line.split()) == 2)


def _newer_image(docker, item):
    """Whether the name of a container's image means another image by now."""
    image = docker.one("image", item["Config"]["Image"])
    return image is None or image["Id"] != item["Image"]


def container(docker, row, facts, host):
    item = docker.one("container", row["identity"])
    if item is None:
        facts.exists = False
        return
    facts.born, facts.seen = epoch(item["Created"]), item["Id"]
    facts.running = bool(item["State"].get("Running"))
    mounts = sorted(f"{m.get('Name') or m.get('Source')}:{m.get('Destination')}" for m in item.get("Mounts") or [])
    facts.fingerprint = " ".join([item["Id"], str(item["State"].get("StartedAt")), *mounts, *sorted(item["NetworkSettings"].get("Networks") or {})])
    out = docker._list("container", "inspect", "-s", "--format", "{{.SizeRw}}", item["Id"])
    facts.size = facts.reclaimable = int(out) if out.isdigit() else None
    facts.content = transactions(docker, item) if facts.running else f"rw{facts.size}"
    facts.note = "writable layer"
    data, other = _written_data(docker, item) if facts.size != 0 else ([], [])
    if data:
        facts.loss.append(f"data files outside its volumes: {', '.join(data[:3])}")
    if other:
        facts.doubt.append(f"it wrote files outside its volumes, in {', '.join(other[:5])}")
    facts.doubt += undeclared_data(docker, item, host)
    facts.used_by += [f"container {other}" for other in docker.referring(item)]
    bound = item["NetworkSettings"].get("Ports") or {}
    ports = {int(b["HostPort"]) for bindings in bound.values() for b in bindings or [] if b.get("HostPort")}
    facts.used_by += [f"a client connected to port {port}" for port in sorted(ports & _connected_ports())]
    facts.steps = [("stop", ["docker", "stop", item["Id"]])] * facts.running + [("remove", ["docker", "rm", item["Id"]])]


def _holders(containers):
    return {("container", c["Name"].lstrip("/")): f"container {c['Name'].lstrip('/')}" for c in containers}


def image(docker, row, facts, host):
    name = row["identity"]
    item = docker.one("image", name)
    if item is None:
        facts.exists = False
        return
    facts.born = epoch((item.get("Metadata") or {}).get("LastTagTime"))
    facts.seen = facts.fingerprint = item["Id"]
    usage = next((i for i in docker.usage.get("Images") or [] if item["Id"].startswith(i["ID"]) or i["ID"].startswith(item["Id"])), None)
    others = [tag for tag in item.get("RepoTags") or [] if tag != name]
    went = [tag for (kind, tag), native in host.removed.items() if kind == "image" and native == item["Id"]]
    facts.content = " ".join(sorted({*others, *went}))
    facts.size = bytes_of(usage["Size"]) if usage else item.get("Size")
    facts.reclaimable = 0 if others else bytes_of(usage["UniqueSize"]) if usage else None
    facts.note = f"untagging only, also tagged {others[0]}" if others else "layers no other image uses"
    facts.holders = _holders(c for c in docker.containers if c["Image"] == item["Id"] and (not others or c["Config"].get("Image") == name))
    # by id it can only be the approved image; with another tag only the name can go, and is asked again right before
    facts.steps = [("remove", ["docker", "rmi", name if others or went else item["Id"]])]


def volume(docker, row, facts, host):
    name = row["identity"]
    item = docker.one("volume", name)
    if item is None:
        facts.exists = False
        return
    mounting = docker.mounting(name)
    facts.born = epoch(item.get("CreatedAt"))
    facts.seen = facts.fingerprint = f"{item['Name']} {item.get('CreatedAt')}"
    usage = next((v for v in docker.usage.get("Volumes") or [] if v["Name"] == name), None)
    facts.size = facts.reclaimable = bytes_of(usage["Size"]) if usage else None
    facts.content = str(facts.size)
    if any(c["State"].get("Running") for c in mounting):  # it changes the size by itself; a PostgreSQL server can say whether data changed
        facts.content = transactions(docker, mounting[0]) if len(mounting) == 1 and _keeps_data_in(mounting[0], name) else ""
    facts.note = "volume data"
    if facts.size != 0:
        facts.doubt += _volume_doubts(docker, facts.seen, name, mounting, host)
    facts.holders = _holders(mounting)
    facts.steps = [("remove", ["docker", "volume", "rm", name])]


def _keeps_data_in(item, name):
    """Whether a container is a PostgreSQL server whose data directory lies in this volume: only then does it know what changes there."""
    data = (_environment(item, "PGDATA") or "/var/lib/postgresql/data").rstrip("/") + "/"
    around = [m for m in item.get("Mounts") or [] if data.startswith(m["Destination"].rstrip("/") + "/")]
    return data_server(item) == "postgres" and bool(around) and max(around, key=lambda m: len(m["Destination"].rstrip("/"))).get("Name") == name


def _volume_doubts(docker, native, name, mounting, host):
    """What is unknown about a volume's content. Only a PostgreSQL server that keeps its data there can list it."""
    servers = [c for c in mounting if _keeps_data_in(c, name)]
    if mounting and len(servers) == len(mounting):
        return host.volumes.setdefault(native, [doubt for server in servers for doubt in undeclared_data(docker, server, host)])
    if not mounting and native in host.volumes:
        return host.volumes[native]  # its server was read at the start of this cleanup, which has removed it since
    return ["FSA cannot read what the volume holds"]


def network(docker, row, facts, host):
    name = row["identity"]
    item = docker.one("network", name)
    if item is None:
        facts.exists = False
        return
    facts.born, facts.seen, facts.fingerprint = epoch(item["Created"]), item["Id"], item["Id"]
    facts.size = facts.reclaimable = 0
    facts.holders = _holders(c for c in docker.containers if name in (c["NetworkSettings"].get("Networks") or {}))
    facts.steps = [("remove", ["docker", "network", "rm", item["Id"]])]


DATABASE = """SELECT d.oid, pg_database_size(d.oid), (SELECT count(*) FROM pg_stat_activity a WHERE a.datname = d.datname),
extract(epoch FROM (pg_stat_file('base/' || d.oid || '/PG_VERSION')).modification), d.datistemplate
FROM pg_database d WHERE d.datname = '{name}'"""


def database(docker, row, facts, host):
    """A PostgreSQL database inside a container. A host server's connection is not stored, so it cannot be inspected."""
    attrs, name = json.loads(row["attrs"]), row["name"]
    server, user = attrs.get("container"), attrs.get("user") or "postgres"
    if not server:
        raise Unavailable("a database of a host server: its connection is not stored, check it by hand")
    if not re.fullmatch(r"[A-Za-z_][\w$-]{0,62}", name):
        raise Unavailable("its name cannot be checked safely, check it by hand")
    item = docker.one("container", server)
    if item is None:
        facts.exists = False
        return
    if not item["State"].get("Running"):
        raise Unavailable(f"container {server} is stopped, so the database cannot be checked")
    code, out, error = docker.run("docker", "exec", item["Id"], "psql", "-U", user, "-d", "postgres", "-AtF,", "-c", DATABASE.format(name=name))
    if code:
        raise Unavailable(f"PostgreSQL in {server}: {error[:120]}")
    if not out:
        facts.exists = False
        return
    oid, size, connections, born, template = out.split(",")
    facts.born, facts.seen, facts.fingerprint, facts.content = float(born), f"{item['Id']} {oid}", f"{item['Id']} {oid} {born}", size
    facts.size = facts.reclaimable = int(size)
    facts.note = f"database in {server}"
    if name in ("postgres", attrs.get("user")) or template == "t":
        facts.loss.append("it is a system or default database of the server")
    if connections != "0":
        facts.used_by.append(f"{connections} open connections")
    facts.steps = [("drop", ["docker", "exec", item["Id"], "dropdb", "-U", user, name])]
