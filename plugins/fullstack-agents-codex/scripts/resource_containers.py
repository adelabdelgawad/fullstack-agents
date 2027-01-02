"""What `docker exec`, `docker run` and their Compose forms run in a container, and where that container keeps what is written."""
import errno
import os
import posixpath
import re
import shlex
from dataclasses import dataclass, field

import resource_compose

DOCKER_VALUED = {"-H", "--host", "-c", "--context", "--config", "-l", "--log-level"}
EXEC_VALUED = {"-e", "--env", "-u", "--user", "-w", "--workdir", "--env-file", "--detach-keys", "-t", "--time"}
RUN_FLAGS = {"--detach", "--init", "--interactive", "--no-healthcheck", "--oom-kill-disable", "--privileged", "--publish-all", "--quiet",
             "--read-only", "--rm", "--sig-proxy", "--tty", "--use-api-socket", "--help", "--disable-content-trust", "-d", "-i", "-t", "-P", "-q",
             # of Podman
             "--env-host", "--http-proxy", "--no-hostname", "--no-hosts", "--passwd", "--read-only-tmpfs", "--replace", "--rmi", "--rootfs", "--tls-verify",
             "--unsetenv-all"}
COMPOSE_RUN_VALUED = {"-e", "--env", "-v", "--volume", "-p", "--publish", "-u", "--user", "-w", "--workdir", "--name", "--entrypoint", "-l", "--label",
                      "--cap-add", "--cap-drop", "--env-from-file", "--pull"}
NO_LINK = {errno.EINVAL, errno.ENOENT, errno.ENOTDIR}  # of `readlink`: this is no link
ENGINES = {"docker", "podman", "docker-compose"}
UNKNOWN = re.compile(r"[$`*?]")  # from here on only the shell knows the name
DATE = re.compile(r"\$\(\s*date\b[^()/$`]*\)|`\s*date\b[^/$`]*`")  # a name that begins with a date is a relative one


def options(args, valued):
    """(values by option, flags, positionals) of a command line; an option in `valued` takes the next word."""
    values, flags, plain, rest = {}, set(), [], iter(args)
    for arg in rest:
        if arg == "--":
            plain += rest
        elif arg.startswith("-") and len(arg) > 1:
            name, _, value = arg.partition("=")
            if value or name not in valued:
                flags.add(name)
                values.setdefault(name, []).append(value)
            else:
                values.setdefault(name, []).append(next(rest, ""))
        else:
            plain.append(arg)
    return values, flags, plain


def last(values, *names):
    return next((values[name][-1] for name in names if values.get(name) and values[name][-1]), "")


def split_global(args, valued):
    """(global option values, subcommand and its arguments)."""
    index, found = 0, []
    while index < len(args) and args[index].startswith("-"):
        step = 2 if args[index] in valued and "=" not in args[index] else 1
        found += args[index:index + step]
        index += step
    return options(found, valued)[0], args[index:]


def read(args, takes):
    """([(option, value)], what follows them), as Docker reads a command line: `takes(option)` says which ones need a value.
    Short options may stand together, the last one with its value: `-itv/data:/backup`."""
    found, index = [], 0
    while index < len(args) and args[index].startswith("-") and args[index] != "-":
        word, index = args[index], index + 1
        if word == "--":
            break
        if word.startswith("--"):
            option, given, value = word.partition("=")
        else:
            at = next((at for at in range(1, len(word)) if takes(f"-{word[at]}") or word[at + 1:at + 2] == "="), len(word) - 1)
            found += [(f"-{letter}", "") for letter in word[1:at]]
            option, given = f"-{word[at]}", word[at + 1:]
            value = given.removeprefix("=")
        if takes(option) and not given:
            value, index = args[index] if index < len(args) else "", index + 1
        found.append((option, value))
    return found, args[index:]


def mixed(args, takes):
    """(options as in `read`, the other words) of a program that takes both in any order."""
    end = args.index("--") if "--" in args else len(args)
    found, plain, left = [], [], args[:end]
    while left:
        given, left = read(left, takes)
        found, plain, left = found + given, plain + left[:1], left[1:]
    return found, plain + args[end + 1:]


def run_options(args):
    """The options of `docker run`: every one that is not a known flag takes a value."""
    return read(args, lambda option: option not in RUN_FLAGS)


def exec_options(args, compose=False):
    return read(args, (EXEC_VALUED - {"-t"} | ({"--index"} if compose else set())).__contains__)


def compose_run_options(args):
    return read(args, COMPOSE_RUN_VALUED.__contains__)


@dataclass
class Contained:
    """`name`: the container, the image or the Compose service; `given`: the options of Compose in front of `exec` or `run`."""
    action: str
    compose: bool
    name: str
    argv: list
    given: list = field(default_factory=list)
    replica: str = "1"
    folder: str = ""
    mounts: dict = field(default_factory=dict)  # {folder in the container: its source, '' for an anonymous volume}
    borrowed: list = field(default_factory=list)  # the containers whose mounts `--volumes-from` takes

    def path(self, raw, folder=None):
        """The absolute path in the container of a file named in `folder` (None: where the program starts).
        With a `/` at its end it is known only so far: the file is somewhere below."""
        folder = self.folder if folder is None else folder
        plain = UNKNOWN.split(raw)[0]
        if re.match(r"[$`~]", raw) and not DATE.match(raw) or not raw.startswith("/") and (not folder.startswith("/") or UNKNOWN.search(folder)):
            return "/"
        full = posixpath.join(folder, plain)
        return full if plain == raw else full[:full.rfind("/") + 1]


def _clean(path):
    return "/" + posixpath.normpath(path).strip("/")


def holders(path, mounts):
    """(where the mounts that may hold `path` or a part of it keep it, whether it may also lie outside of them). Below a host folder that is the place of
    `path` itself, which may be on another filesystem than the folder. A mount whose own folder is not known may hold everything."""
    known = {_clean(folder): folder for folder in mounts if folder.startswith("/") and not UNKNOWN.search(folder)}
    path = _led(path, {folder: mounts[given] for folder, given in known.items()})
    below = path.rstrip("/") + "/"
    inside = [folder for folder in known if below.startswith(folder.rstrip("/") + "/")]
    chosen = [*([max(inside, key=len)] if inside else []), *(folder for folder in known if folder.startswith(below) and folder not in inside)]
    return [_below(mounts[known[folder]], path[len(folder):] if folder in inside else "") for folder in chosen] + [mounts[folder] for folder in mounts if folder not in known.values()], not inside


def _led(path, mounts, links=16):
    """`path` as the container resolves it, step by step: a symbolic link in a mounted folder may lead into another mount, and `..` goes up from where a
    link led. After too many links '/', where every mount counts."""
    at, todo = "/", path.split("/")
    while todo:
        part = todo.pop(0)
        if part == "..":
            at = posixpath.dirname(at)
        if part in ("", ".", ".."):
            continue
        place = posixpath.join(at, part)
        top = max((folder for folder in mounts if place.startswith(folder.rstrip("/") + "/")), key=len, default=None)
        try:
            link = "" if top is None or place in mounts or not mounts[top].startswith("/") else os.readlink(_below(mounts[top], place[len(top):]))
        except OSError as error:
            if error.errno not in NO_LINK:
                return "/"  # nobody can see where this leads
            link = ""
        if not link:
            at = place
            continue
        if not links:
            return "/"
        at, todo, links = "/" if link.startswith("/") else at, link.split("/") + todo, links - 1
    return at.rstrip("/") + "/" if path.endswith("/") else at


def _below(source, rest):
    return posixpath.join(source, rest.strip("/")) if source.startswith("/") and rest.strip("/") else source


def joined(own, borrowed):
    """The mounts of a container that takes some from others: its own one wins where both have the same folder."""
    taken = {_clean(folder) for folder in own}
    return {**{folder: source for folder, source in borrowed.items() if _clean(folder) not in taken}, **own}


def _mount(option, value):
    """(folder, source) of a `-v` or `--mount`."""
    if option == "--mount":
        fields = dict(part.partition("=")[::2] for part in value.split(","))
        return fields.get("target") or fields.get("destination") or fields.get("dst") or "", fields.get("source") or fields.get("src") or ""
    source, colon, rest = value.partition(":")
    return (rest.partition(":")[0], source) if colon else (value, "")


def contained(words):
    """What a Docker or Compose command line runs in a container, None when it runs nothing there."""
    engine = words[0].rsplit("/", 1)[-1] if words else ""
    if engine not in ENGINES:
        return None
    rest, compose, given = list(words[1:]), engine == "docker-compose", []
    if not compose:
        rest = split_global(rest, DOCKER_VALUED)[1]
        compose, rest = rest[:1] == ["compose"], rest[1:] if rest[:1] in (["compose"], ["container"]) else rest
    if compose:
        after = split_global(rest, resource_compose.VALUED)[1]
        given, rest = rest[:len(rest) - len(after)], after
    if rest[:1] not in (["exec"], ["run"]):
        return None
    action, rest, values = rest[0], rest[1:], {}
    pairs, plain = exec_options(rest, compose) if action == "exec" else compose_run_options(rest) if compose else run_options(rest)
    for option, value in pairs:
        values.setdefault(option, []).append(value)
    if not plain:
        return None
    argv = plain[1:]
    if entry := last(values, "--entrypoint"):
        argv = [*(_split(entry) if compose else [entry]), *argv]
    mounts = dict(_mount(option, value) for option in ("-v", "--volume", "--mount") for value in values.get(option, []))
    return Contained(action, compose, plain[0], argv, given, last(values, "--index") or "1", last(values, "-w", "--workdir"), mounts,
                     [name.partition(":")[0] for name in values.get("--volumes-from", [])])


def _split(text):
    try:
        return shlex.split(text)
    except ValueError:
        return [text]
