"""Which lasting resources a shell command creates, which it removes, and which cleanups are never targeted enough.

Pure: it reads the command and checks whether a path exists. A value only the shell knows (`$(mktemp -d)`) gives no event;
the review then finds what it can from the real worktrees, containers and processes."""
import itertools
import os
import re
import shlex
from pathlib import Path

import command_risk
import git_state
import resource_operands
import shell_commands

GIT_VALUED = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
CLONE_VALUED = {"-b", "--branch", "-o", "--origin", "-c", "--config", "--depth", "--reference", "--separate-git-dir", "-j", "--jobs",
                "--template", "--shallow-since", "-u", "--upload-pack", "--server-option", "--filter"}
DOCKER_VALUED = {"-H", "--host", "-c", "--context", "--config", "-l", "--log-level"}
EXEC_VALUED = {"-e", "--env", "-u", "--user", "-w", "--workdir", "--env-file", "--detach-keys", "-t", "--time"}
RUN_FLAGS = {"--detach", "--init", "--interactive", "--no-healthcheck", "--oom-kill-disable", "--privileged", "--publish-all", "--quiet",
             "--read-only", "--rm", "--sig-proxy", "--tty", "--use-api-socket"}
UP_VALUED = {"--scale", "-t", "--timeout", "--exit-code-from", "--attach", "--no-attach", "--pull", "--wait-timeout"}
COMPOSE_VALUED = {"-f", "--file", "-p", "--project-name", "--project-directory", "--env-file", "--profile", "--ansi", "--parallel", "--progress"}
DUMPERS = {"pg_dump", "pg_dumpall", "mysqldump", "mongodump", "mariadb-dump"}
DATABASE_NAME = re.compile(r"[A-Za-z_][\w$-]{0,62}\Z")
CREATE_DATABASE = re.compile(r"\bcreate\s+database\s+(?:if\s+not\s+exists\s+)?[\"`]?([A-Za-z_][\w$-]{0,62})", re.IGNORECASE)
DROP_DATABASE = re.compile(r"\bdrop\s+database\s+(?:if\s+exists\s+)?[\"`]?([A-Za-z_][\w$-]{0,62})", re.IGNORECASE)
PACKAGE_MANAGERS = {"npm", "pnpm", "yarn", "bun"}
PRUNES = {"system", "volume", "image", "builder", "container", "network", "buildx"}
CACHE_CLEANS = {("uv", "cache", "clean"), ("uv", "cache", "prune"), ("pnpm", "store", "prune"), ("npm", "cache", "clean"), ("npm", "cache", "rm"),
                ("yarn", "cache", "clean"), ("bun", "pm", "cache"), ("pip", "cache", "purge"), ("pip3", "cache", "purge"), ("go", "clean", "-cache"),
                ("go", "clean", "-modcache")}
STORES = {"npm": ".npm", "pnpm": ".local/share/pnpm", "yarn": ".cache/yarn", "bun": ".bun", "uv": ".cache/uv", "pip": ".cache/pip", "pip3": ".cache/pip"}
SCRIPT = re.compile(r"(?:^|[;&|(\n])\s*(?:\w+=\S*\s+)*(?:(?:timeout|nohup|env|sudo|time)\s+(?:-\S+\s+|\d\S*\s+|\w+=\S*\s+)*)*(?:make|just|pytest|tox|nox|ctest"
                    r"|(?:npm|pnpm|yarn|bun|uv|poetry)\s+(?:run|test|exec)|npx|cargo\s+(?:\+\S+\s+)?(?:test|t|run|r|bench|nextest|xtask)"
                    r"|(?:docker(?:-compose|\s+compose))|go\s+(?:test|run)|(?:python[\d.]*|bash|sh|node)\s+(?!-c\b|-\s)\S+|\.{0,2}/\S+)(?:\s|$)")
INSTALLS = {"npm": {"install", "i", "in", "ins", "inst", "insta", "instal", "isnt", "isnta", "isntal", "isntall", "add", "ci", "clean-install", "ic",
                    "install-clean", "isntall-clean", "install-test", "it", "cit", "clean-install-test", "sit", "update", "up", "upgrade", "udpate"},
            "pnpm": {"install", "i", "add", "update", "up", "upgrade", "install-test", "it"},
            "yarn": {"install", "add", "up", "upgrade"}, "bun": {"install", "i", "add", "a", "update"}}
# commands that install nothing; any other word behind an unknown option is that option's value
OTHER_COMMANDS = set("""run run-script build test t exec x start stop restart dlx create init view info show v ls ll la list outdated audit explain why
    pack publish version config c get set cache doctor ping search s find fund login logout adduser whoami token owner author team access dist-tag
    dist-tags deprecate undeprecate unpublish link ln unlink uninstall un remove rm r prune dedupe ddp rebuild rb root prefix bin docs home repo bugs
    issues star stars unstar completion help edit explore diff query pkg sbom hook org profile shrinkwrap setup store env node workspace workspaces
    licenses import fetch patch patch-commit deploy server self-update approve-builds pm outdated upgrade-interactive""".split())
PACKAGE_VALUED = {"--registry", "--cache", "--userconfig", "--globalconfig", "--loglevel", "--workspace", "-w", "--omit", "--include", "--tag", "--otp",
                  "--script-shell", "--store-dir", "--virtual-store-dir", "--network-concurrency", "--network-timeout", "--reporter", "--modules-folder",
                  "--cache-folder", "--config", "-c", "--use-yarnrc", "--mutex", "--backend", "--cache-dir", "--install-strategy", "--before",
                  *(f"--{name}" for name in """access audit-level auth-type ca cafile call cert cidr cpu depth editor fetch-retries fetch-retry-factor
                    fetch-retry-maxtimeout fetch-retry-mintimeout fetch-timeout git heading https-proxy key libc local-address location lockfile-version
                    logs-dir logs-max maxsockets message min-release-age node-options noproxy os pack-destination package prefix preid proxy
                    replace-registry-host scope script-shell shell state-dir tag-version-prefix umask user-agent viewer which""".split())}
BUILDERS = PACKAGE_MANAGERS | {"cargo", "uv", "pip", "pip3", "npx", "next", "vite", "virtualenv"}
SIZES = {"": 1, "c": 1, "w": 2, "b": 512, "k": 1 << 10, "m": 1 << 20, "g": 1 << 30, "t": 1 << 40, "kb": 10 ** 3, "mb": 10 ** 6, "gb": 10 ** 9, "tb": 10 ** 12}
LARGE = 1 << 30  # a file of a stated size below this does not count as an expensive write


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


def _bytes(text):
    """A size as dd, truncate and fallocate take it, or None."""
    match = re.fullmatch(r"(\d+)([a-z]{0,2}?)(?:ib)?", text.lower())
    return int(match[1]) * SIZES[match[2]] if match and match[2] in SIZES else None


def _letters(flags):
    """The letters of short options, also of combined ones such as -qd."""
    return set("".join(flag[1:] for flag in flags if re.fullmatch(r"-[A-Za-z]+", flag)))


def _only_asks(command):
    """Whether a build or install command only prints its help or version."""
    args = command.argv[1:command.argv.index("--")] if "--" in command.argv else command.argv[1:]
    return args[:1] in (["help"], ["--version"], ["-V"]) or {"--help", "--dry-run"} & set(args) or "-h" in args and shell_commands.program(command) != "docker"


def event(kind, identity, name, purpose="", **fields):
    return {"kind": kind, "identity": str(identity), "name": str(name), "purpose": purpose, **fields}


class _Reader:
    """Walks the simple commands of one shell line, following `cd` and assignments."""

    def __init__(self, text, cwd, finished):
        self.finished = finished  # the command already ran, so a path that exists may be its own work
        self.context = command_risk.Context(cwd, Path.home())
        self.text = text
        self.created, self.removed, self.used = [], [], []
        self.heavy = []    # places an expensive step writes to: a path, "docker", or "container:<name>" for its data directory
        self.needs = []    # ("image", name) or ("compose", argv, folder): expensive only when an image is missing
        self.bulk = []     # (sources, target) of a copy whose size decides
        self.stopped = []  # services a command stops
        self.dynamic = []  # removals of named objects whose name cannot be known here
        self.replaced = []  # paths removed and made again by this same command
        self.opened = []    # (literal start of an operand whose rest only the shell knows, whether the removal is recursive)
        self.renewed = set()  # (Compose project, service) and ("image", tag) whose image an earlier step of this line may replace
        self.scopes = 0
        self.failed = ()  # (shell, its directory) of a `cd` that fails
        self.fails, self.missing, self.made = False, False, set()  # see _stays
        self.recreated = []  # Compose commands (resource_docker.lost_by_recreation) whose containers may be made anew

    def run(self):
        commands = shell_commands.parse(self.text)
        self.operands = resource_operands.Operands(commands, self.context)
        self._all(commands)
        if self.missing and not self.fails:  # an unseen step may have made that directory, or the `cd` fails: a removal counts in both cases
            other = _Reader(self.text, self.context.start, self.finished)
            other.fails = True
            other.run()
            for mine, more in ((self.removed, other.removed), (self.opened, other.opened), (self.dynamic, other.dynamic)):
                mine += [item for item in more if item not in mine]
        return self

    def _all(self, commands):
        for command in commands:
            self._stays(command)
            tracked = self.context.track(command)
            self.operands.note(command)
            if tracked or not command.argv:
                continue
            self._one(command)

    def _stays(self, command):
        """Follow a `cd` to a directory that is not there. `missing` counts them; with `fails` such a `cd` fails: what follows it with `&&`
        never runs, and the rest works where it was."""
        if self.failed and command.before not in ("&&", ""):
            scope, place = self.failed
            self.context.cwds[scope], self.failed = place, ()
        name = shell_commands.program(command)
        if name == "mkdir":
            words = (text for raw in command.argv[1:] if not raw.startswith("-") for text in self.operands.meanings(raw, command))
            self.made |= {path for word in words if (path := self.context.resolve(word, command.scope))}
        if name not in ("cd", "pushd") or "-" in command.argv[1:]:
            return
        self.context.enter(command.scope)
        path = self.context.resolve(next((arg for arg in command.argv[1:] if not arg.startswith("-")), "~"), command.scope)
        made = self.made | {Path(item["identity"]) for item in self.created if item["identity"].startswith("/")}
        if path is None or path.is_dir() or any(path == one or path in one.parents for one in made):
            return
        self.missing = True
        if self.fails and not self.failed:
            self.failed = self.context.shell(command.scope), self.context.cwd(command.scope)

    def _one(self, command):
        name, before = shell_commands.program(command), len(self.created)
        handler = {"git": self._git, "docker": self._docker, "podman": self._docker, "docker-compose": self._compose_program,
                   "cp": self._copy, "rsync": self._copy, "rm": self._delete, "cargo": self._cargo, "createdb": self._createdb,
                   "dropdb": self._dropdb, "uv": self._venv, "virtualenv": self._venv, "python": self._venv,
                   "python3": self._venv, "shred": self._delete, "unlink": self._delete, "find": self._find, "pip": self._pip,
                   "pip3": self._pip, "dd": self._bulk, "fallocate": self._bulk, "tar": self._bulk, "pg_restore": self._restore,
                   "next": self._build, "vite": self._build, "npx": self._build}.get(name)
        if name in BUILDERS and _only_asks(command):
            return
        if handler:
            handler(command)
        elif name in PACKAGE_MANAGERS:
            self._packages(command)
        self._dump(command)
        self._sql(command)
        repo = self._repo(command)
        for item in self.created[before:]:
            item.setdefault("repo", repo)
            item.setdefault("link", command.link)

    def _repo(self, command):
        cwd = self.context.cwd(command.scope)
        found = command_risk.repository(cwd) if cwd else None
        return str(found or "")

    def _path(self, raw, command, base=None):
        if base is not None and not raw.startswith(("/", "~", "$")):
            raw = f"{base}/{raw}"
        path = self.context.resolve(raw, command.scope)
        return Path(os.path.realpath(path)) if path else None

    def _new_path(self, kind, path, purpose, heavy=True, **fields):
        """A path that was there before is not created by this command, also not when the command empties it first."""
        if path is None:
            return
        if heavy:
            self.heavy.append(str(path))
        occupied = path.exists() and (not path.is_dir() or any(path.iterdir()))
        if occupied and kind == "artifact" and ("path", str(path)) in self.removed:
            self.replaced.append(str(path))
        if self.finished or not occupied:
            self.created.append(event(kind, path, path.name, purpose, **fields))

    def _known(self, words):
        """The words with the variables this command line sets itself."""
        return [self.context._expand(word, self.context.variables) for word in words]

    def _remove(self, kind, name):
        for word in resource_operands.braces(name):
            if re.search(r"[$`*?]", word) or not word:
                self.dynamic.append(f"{kind} {word or '(no name)'}")
            else:
                self.removed.append((kind, word))

    # ------------------------------------------------------------ git

    def _git(self, command):
        values, words = split_global(command.argv[1:], GIT_VALUED)
        base = self._path(last(values, "-C") or ".", command)
        if not words:
            return
        alias = next((v.partition("=")[2] for v in values.get("-c", []) if v.partition("=")[0].lower() == f"alias.{words[0]}".lower()), None)
        if alias is not None:
            return self._alias(command, alias, words[1:])
        action, rest = words[0], words[1:]
        if base is None:
            if action == "worktree" and rest[:1] == ["remove"] or action == "branch" and _letters(rest) & set("dD") or action in ("clean", "update-ref"):
                self.dynamic.append(f"something in {last(values, '-C') or 'an unknown directory'}")
            return
        if action == "clean":
            self._clean(base, rest, command)
        elif action == "update-ref" and {"-d", "--stdin"} & set(rest):
            repo, names = str(command_risk.repository(base) or base), [w for w in rest if w.startswith("refs/heads/")]
            self.removed += [("branch", f"{repo}#{name.removeprefix('refs/heads/')}") for name in names]
            self.dynamic += ["refs read from its input"] if "--stdin" in rest and re.search(r"\bdelete\b|\$", command.stdin or "$") else []
        elif action == "worktree" and rest[:1] == ["add"]:
            self._worktree_add(command, base, rest[1:])
        elif action == "worktree" and rest[:1] == ["remove"]:
            self._worktree_remove(command, options(rest[1:], set())[2], base)
        elif action == "clone":
            _, _, plain = options(rest, CLONE_VALUED)
            if plain:
                target = plain[1] if len(plain) > 1 else re.sub(r"\.git$", "", plain[0].rstrip("/").rsplit("/", 1)[-1])
                path = self._path(target, command, base)
                self._new_path("clone", path, "repository copy", **{"class": "temporary"}, repo=str(path or ""))
        elif action in ("branch", "checkout", "switch"):
            self._branch(action, rest, base)

    def _alias(self, command, alias, rest):
        """`git -c alias.x=... x`: what the alias stands for; one that starts with `!` is a shell command."""
        text = f"{alias[1:]} {shlex.join(rest)}" if alias.startswith("!") else f"git {alias} {shlex.join(rest)}"
        commands = shell_commands.parse(text, self._own_scope(command))
        for inner in commands:
            inner.link = shell_commands.within(command, inner)
        self._all(commands)

    def _clean(self, base, rest, command):
        """`git clean` with a path: git itself says what it would delete. Without one it is refused as a whole (`unbounded`)."""
        values, flags, plain = options(rest, {"-e", "--exclude"})
        letters = _letters(flags)
        if "n" in letters or "--dry-run" in flags:
            return  # without -f it may still delete: `clean.requireForce` can be off
        named = [text for raw in plain for word in resource_operands.braces(raw) for text in self.operands.meanings(word, command)]
        if opened := next(filter(resource_operands.OPEN.search, named), None):
            self.dynamic.append(f"untracked files in {opened}")
            return
        twice = "".join(flag for flag in rest if re.fullmatch(r"-[A-Za-z]+", flag)).count("f") + rest.count("--force") > 1
        kept = [f"--exclude={value}" for name in ("-e", "--exclude") for value in values.get(name, [])]
        listed = git_state.git(base, "-c", "core.quotePath=false", "clean", "-n", *["-ff"] * twice,
                               *[f"-{letter}" for letter in "dxX" if letter in letters], *kept, "--", *named)
        if listed is None:
            self.dynamic.append("untracked files git cannot list")
            return
        self.removed += [("path", str((base / line[13:].strip('"')).resolve())) for line in listed.splitlines() if line.startswith("Would remove ")]

    def _worktree_remove(self, command, raws, base):
        """A worktree may be named by the end of its path, as git allows."""
        for raw in [word for raw in self._known(raws) for word in resource_operands.braces(raw)]:
            path = self._path(raw, command, base)
            if path is None:
                self.dynamic.append(f"worktree {raw}")
            elif path.exists() or not (named := [w["worktree"] for w in git_state.worktrees(base) if w["worktree"].endswith(f"/{raw.strip('/')}")]):
                self.removed.append(("path", str(path)))
            else:
                self.removed += [("path", os.path.realpath(name)) for name in named]

    def _worktree_add(self, command, base, rest):
        values, _, plain = options(rest, {"-b", "-B", "--reason"})
        path = self._path(plain[0], command, base) if plain else None
        repo = str(command_risk.repository(base) or base)
        self._new_path("worktree", path, "isolated checkout", **{"class": "temporary"}, repo=repo)
        branch = last(values, "-b", "-B")
        if branch and "-B" not in values:
            self._new_branch(repo, branch)

    def _branch(self, action, rest, base):
        repo = str(command_risk.repository(base) or base)
        if action == "branch":
            _, flags, plain = options(rest, set())
            letters, words = _letters(flags), {flag for flag in flags if flag.startswith("--")}
            if letters & set("dD") or any("--delete".startswith(word) and len(word) > 3 for word in words):
                names = [] if "r" in letters or "--remotes" in words else plain
                for name in self._known(names):
                    self._remove("branch", f"{repo}#{name}")
            elif plain and letters <= set("ftq") and words <= {"--force", "--track", "--no-track", "--quiet"}:
                self._new_branch(repo, plain[0])
        else:
            values, _, _ = options(rest, {"-b", "-c", "--create"})
            if name := last(values, "-b", "-c", "--create"):
                self._new_branch(repo, name)

    def _new_branch(self, repo, name):
        if "$" not in name and "`" not in name:
            self.created.append(event("branch", f"{repo}#{name}", name, "branch", repo=repo))

    # ------------------------------------------------------------ files

    def _copy(self, command):
        _, flags, plain = options(command.argv[1:], {"-t", "--exclude", "--include", "-e", "--exclude-from", "--filter"})
        short = "".join(flag[1:] for flag in flags if re.fullmatch(r"-[A-Za-z]+", flag))
        if len(plain) < 2 or not (set(short) & set("raR") or flags & {"--recursive", "--archive"}) or any(":" in p for p in plain):
            return
        target = self._path(plain[-1], command)
        sources = [path for raw in plain[:-1] for path in self._paths(raw, command)]
        if target and sources:
            self.bulk.append((list(map(str, sources)), str(target)))
        for raw in plain[:-1]:
            source = self._path(raw, command)
            if source and target and (source / ".git").exists():
                inside = target.is_dir() and not raw.endswith("/") and not raw.endswith("/.")
                self._new_path("clone", target / source.name if inside else target, f"copy of {source.name}", **{"class": "temporary"})

    def _paths(self, raw, command, base=None):
        """The existing paths a shell pattern means, or the one path it names."""
        path = self._path(raw, command, base)
        if path is None or not re.search(r"[*?\[]", str(path)):
            return [path] if path else []
        return self.operands.read([raw], command)[0]

    def _delete(self, command):
        recursive = shell_commands.program(command) == "rm" and resource_operands.is_recursive(command.argv[1:])
        self._take(*self.operands.read(command_risk._delete_targets(command), command), recursive)

    def _find(self, command):
        removes, recursive = resource_operands.found_removal(command)
        carried = [(text, there) for text, there in resource_operands.carried(command) if resource_operands.fixed(text, ())]
        found = self.operands.find(command) if removes or carried else None
        few = found if found is not None and len(found) <= resource_operands.MAX_MEANINGS else None
        handed = None if few is None else [name for _, name in few]
        if removes:
            starts = [arg for arg in itertools.takewhile(lambda a: not a.startswith(("-", "(", "!")), command.argv[1:])] or ["."]
            # too much to list or not readable: then everything below its start counts
            self._take(*(([path for path, _ in found], []) if found is not None else self.operands.read(starts, command)), recursive or found is None)
        for text, there in carried:  # its own fixed operands, whatever the find selects
            places = sorted({path.parent for path, _ in found or ()}) if there else [self.context.cwd(command.scope)]
            if there and (found is None or len(places) > resource_operands.MAX_MEANINGS):
                places = [None]  # somewhere below its start
            for place in places:
                scope = self._own_scope(command)
                self.context.cwds[scope] = place
                self._all(resource_operands.fixed(text, scope, handed if few is None or not there else [f"./{p.name}" for p, _ in few if p.parent == place]))

    def _own_scope(self, command):
        """A scope no other command of this line has, so that a `cd` elsewhere cannot be taken for one in here."""
        self.scopes += 1
        return (*command.scope, "own", self.scopes)

    def _take(self, paths, opened, recursive):
        self.removed += [("path", str(path)) for path in paths]
        self.opened += [(start, recursive) for start in opened]

    def _bulk(self, command):
        """Files of a stated or of a measurable size."""
        name, args = shell_commands.program(command), command.argv[1:]
        if name == "dd":
            given = dict(a.partition("=")[::2] for a in args)
            size, count = _bytes(given.get("bs") or given.get("ibs") or "512"), _bytes(given.get("count", ""))
            source = None if given.get("if", "/dev/").startswith("/dev/") else self._path(given["if"], command)
            small = size is not None and count is not None and size * count < LARGE or source is not None and source.is_file() \
                and source.stat().st_size < LARGE
            outputs = [a[3:] for a in args if a.startswith("of=") and not a.startswith("of=/dev/") and not small]
        elif name == "fallocate":
            values, _, plain = options(args, {"-l", "--length", "-o", "--offset"})
            size = _bytes(last(values, "-l", "--length"))
            outputs = [] if size is not None and size < LARGE else plain
        else:
            flags = args[0].lstrip("-") if args else ""
            packs = "c" in flags if not flags.startswith(("create", "extract")) else flags == "create"
            named = last(options(args, {"-f", "--file", "-C", "--directory"})[0], "-f", "--file") or (
                args[1] if len(args) > 1 and flags.endswith("f") else "")
            outputs = [named] if packs and named not in ("", "-") else []
            members = [a for a in args[1:] if not a.startswith("-") and a != named]
            inside = last(options(args, {"-C", "--directory"})[0], "-C", "--directory")
            sources = [self._path(raw, command, inside or None) for raw in members if raw != inside]
            target = self._path(named, command) if outputs else None
            if target and sources and all(source is not None and source.exists() for source in sources):
                self.bulk.append((list(map(str, sources)), str(target)))  # measured, so a small archive passes at STOP
                outputs = []
        self.heavy += [str(path) for raw in outputs if (path := self._path(raw, command))]

    def _build(self, command):
        words = [w for w in command.argv if not w.startswith("-")]
        if "build" in words[1:3]:
            self.heavy.append(str(self._path(".", command) or Path.cwd()))

    def _dump(self, command):
        words = [word.rsplit("/", 1)[-1] for word in command.argv]
        inner = next((i for i, word in enumerate(words) if word in DUMPERS), None)
        remote = words[0] in ("ssh", "echo", "grep", "rg", "which", "man")
        if inner is None or remote or (inner and words[0] not in ("docker", "podman", "docker-compose")):
            return
        files = [name for name in command.redirects if not name.startswith("/dev/")]
        if inner == 0:
            values = options(command.argv[1:], {"-f", "--file", "--result-file", "-o", "--out"})[0]
            files += [value for name in ("-f", "--file", "--result-file", "-o", "--out") for value in values.get(name, [])]
        for raw in files:
            self._new_path("backup", self._path(raw, command), "database dump", **{"class": "persistent"}, retention="rollback")

    def _cargo(self, command):
        args = [a for a in command.argv[1:] if not a.startswith("+")]
        if args[:1] == ["clean"] and not {"-p", "--package", "--doc", "--dry-run", "-n"} & options(args[1:], {"-p", "--package"})[0].keys():
            target = self._cargo_target(command, args)[0]
            self.removed += [("path", str(target))] if target else []
            return
        if not args or args[0] not in ("build", "b", "test", "t", "check", "c", "clippy", "run", "r", "nextest", "bench", "doc"):
            return
        target, own = self._cargo_target(command, args)
        # a check in a build directory that is there adds little; every other build may add gigabytes
        light = args[0] in ("check", "c", "clippy") and target is not None and target.is_dir()
        self._new_path("artifact", target, "Cargo build output", heavy=not light, **{"class": "temporary" if own else "shared"})

    def _cargo_target(self, command, args):
        """(build directory or None when unknown, whether this command chose it)."""
        values, _, _ = options(args[1:], {"--target-dir", "--manifest-path"})
        own = last(values, "--target-dir") or command.assigns.get("CARGO_TARGET_DIR") or self.context.variables.get("CARGO_TARGET_DIR")
        if own:
            return self._path(own, command), True
        manifest = self._path(last(values, "--manifest-path") or "Cargo.toml", command)
        if manifest is None:
            return None, False
        root = next((p for p in manifest.parents if (p / "Cargo.lock").is_file()), manifest.parent)
        return Path(os.environ.get("CARGO_TARGET_DIR") or root / "target"), False

    def _packages(self, command):
        name, args = shell_commands.program(command), command.argv
        plain_in_pnpm = {"-w", "-c"} if name == "pnpm" else set()
        values, _, plain = options(args[1:], {"-C", "--dir", "--prefix", "--cwd", "--filter", "-F", *PACKAGE_VALUED} - plain_in_pnpm)
        while len(plain) > 1 and plain[0] not in INSTALLS[name] | OTHER_COMMANDS and args[args.index(plain[0]) - 1].startswith("-"):
            plain = plain[1:]  # the value of an option this list does not know
        if plain[:2] == ["run", "build"] or plain[:1] == ["build"]:
            base = self._path(last(values, "-C", "--dir", "--prefix", "--cwd") or ".", command)
            self.heavy += [str(base)] if base else []
            return
        if not (plain and plain[0] in INSTALLS[name]) and (plain or name != "yarn"):
            return
        if "-g" in values or "--global" in values:
            return
        base = self._path(last(values, "-C", "--dir", "--prefix", "--cwd") or ".", command)
        self._new_path("artifact", base and base / "node_modules", "installed packages", **{"class": "shared"})
        self._store(command)

    def _store(self, command):
        """Package managers fill their own store as well, which may be on another filesystem."""
        self.heavy.append(str(Path.home() / STORES[shell_commands.program(command)]))

    def _pip(self, command):
        if command.argv[1:2] == ["install"]:
            self._store(command)

    def _venv(self, command):
        name, args = shell_commands.program(command), command.argv[1:]
        if name == "uv" and args[:2] == ["pip", "install"] or args[:3] == ["-m", "pip", "install"]:
            self.heavy.append(str(Path.home() / STORES["uv" if name == "uv" else "pip"]))
            return
        if name == "uv" and args[:1] == ["sync"]:
            target = ".venv"
            self._store(command)
        elif name == "uv" and args[:1] == ["venv"]:
            target = next(iter(options(args[1:], {"--python", "-p", "--prompt"})[2]), ".venv")
        elif name == "virtualenv" and args:
            target = next(iter(options(args, {"-p", "--python"})[2]), "")
        elif args[:2] == ["-m", "venv"]:
            target = next(iter(options(args[2:], {"--prompt"})[2]), "")
        else:
            return
        self._new_path("artifact", self._path(target, command) if target else None, "Python environment", heavy=args[:1] == ["sync"],
                       **{"class": "shared"})

    # ------------------------------------------------------------ Docker

    def _docker(self, command):
        values, words = split_global(self._known(command.argv[1:]), DOCKER_VALUED)
        if not words:
            return
        action, rest = words[0], words[1:]
        if action in ("buildx", "builder"):
            rest = split_global(rest, {"--builder"})[1]
        if action in ("container", "image") and rest:
            action, rest = {"remove": "rm"}.get(rest[0], rest[0]) if action == "container" else \
                {"rm": "rmi", "remove": "rmi", "ls": "images"}.get(rest[0], rest[0]), rest[1:]
        elsewhere = last(values, "-H", "--host", "-c", "--context") or shell_commands.program(command) == "podman" or any(
            name in {**self.context.variables, **command.assigns} for name in ("DOCKER_HOST", "DOCKER_CONTEXT"))
        if action == "compose":
            self._compose(command, rest, elsewhere)
        elif elsewhere:
            self._elsewhere(action, rest)
        elif action in ("rm", "rmi") or action in ("volume", "network") and rest[:1] in (["rm"], ["remove"]):
            self._docker_remove(action, rest)
        elif action in ("stop", "kill"):
            self.stopped += [("container", name) for name in options(rest, {"-t", "--time", "-s", "--signal", "--timeout"})[2]]
        else:
            self._docker_create(action, rest)

    def _elsewhere(self, action, rest):
        """FSA can only look at this host's Docker, so a removal through another one is of unknown identity."""
        if action in ("rm", "rmi") or action in ("volume", "network") and rest[:1] in (["rm"], ["remove"]):
            self.dynamic.append("an object of another Docker host or engine")

    def _docker_remove(self, action, rest):
        kind = {"rm": "container", "rmi": "image"}.get(action, action)
        for name in options(rest if action in ("rm", "rmi") else rest[1:], set())[2]:
            self._remove(kind, name)  # as given: an image may be named by its id as well as by a tag

    def _docker_create(self, action, rest):
        if action in ("run", "create"):
            self._docker_run(rest)
        elif action in ("exec", "start", "restart", "attach"):
            self.used += [("container", name) for name in options(rest, EXEC_VALUED - {"-t"} if action == "exec" else EXEC_VALUED)[2][:1]]
            if action == "exec" and {"pg_restore", *DUMPERS} & {word.rsplit("/", 1)[-1] for word in rest} and self.used:
                self.heavy.append(f"container:{self.used[-1][1]}" if any(w.endswith("pg_restore") for w in rest) else "docker")
        elif action in ("buildx", "builder") and rest[:1] in (["build"], ["b"]) or action == "build":
            self.heavy.append("docker")
            values, _, _ = options(rest, {"-t", "--tag", "-f", "--file", "--build-arg", "--target", "--platform", "--cache-from",
                                          "--cache-to", "--secret", "--ssh", "--label", "--network", "-o", "--output", "--progress"})
            for tag in values.get("-t", []) + values.get("--tag", []):
                self._docker_object("image", _tagged(tag), "image build")
                self._renews(tag)
        elif action == "pull":
            self.heavy.append("docker")
            for tag in options(rest, {"--platform"})[2]:
                self._docker_object("image", _tagged(tag), "pulled image", **{"class": "shared"})
                self._renews(tag)
        elif action in ("load", "import") or action == "buildx" and rest[:1] == ["bake"]:
            self.heavy.append("docker")
            self._renews("$any")
        elif action == "commit" and len(plain := options(rest, {"-a", "-c", "-m", "--author", "--change", "--message"})[2]) > 1:
            self.heavy.append("docker")
            self._docker_object("image", _tagged(plain[1]), "committed container")
            self._renews(plain[1])
        elif action == "tag" and len(rest) > 1:
            self._docker_object("image", _tagged(rest[1]), "image tag")
            self._renews(rest[1])
        elif action in ("volume", "network") and rest[:1] == ["create"]:
            plain = options(rest[1:], {"-d", "--driver", "-o", "--opt", "--label", "--subnet", "--gateway", "--ip-range"})[2]
            if plain:
                self._docker_object(action, plain[-1], f"Docker {action}", **({"class": "temporary"} if action == "network" else {}))

    def _renews(self, name):
        import resource_docker
        self.renewed.add(("image", "*" if "$" in name or "`" in name else resource_docker.full_name(name)))

    def _docker_object(self, kind, name, purpose, **fields):
        if "$" not in name and "`" not in name:
            self.created.append(event(kind, name, name, purpose, **fields))

    def _docker_run(self, args):
        name, policy, index, temporary, volumes = "", "", 0, False, []
        while index < len(args) and args[index].startswith("-"):
            option, _, value = args[index].partition("=")
            flag = option in RUN_FLAGS or re.fullmatch(r"-[dit]+", option) or value or re.match(r"-[epvwulmh].", option)
            if not flag:
                index += 1
                value = args[index] if index < len(args) else ""
            name = value if option == "--name" else name
            policy = value if option == "--restart" else policy
            temporary = temporary or option == "--rm"
            if option in ("-v", "--volume", "--mount") or option.startswith("-v"):
                volumes.append(value or option[2:])
            index += 1
        image = args[index] if index < len(args) else ""
        if not image or "$" in name + image:
            return
        self.needs.append(("image", image))
        for volume in filter(None, map(_named_volume, volumes)):
            self._docker_object("volume", volume, f"data of {name or image}")
        kind = "persistent" if policy and policy != "no" else "temporary"
        attrs = {"image": image, "unnamed": not name, "self_removing": temporary}
        identity = name or f"unnamed:{image}:{len(self.created)}"
        self.created.append(event("container", identity, name or f"unnamed container of {image}", f"runs {image}", attrs=attrs,
                                  **{"class": kind}))

    def _compose_program(self, command):
        self._compose(command, self._known(command.argv[1:]), False)

    def _compose(self, command, args, elsewhere):
        values, words = split_global(args, COMPOSE_VALUED)
        if not words:
            return
        project, action, flags = self._compose_project(command, values), words[0], set(words[1:])
        removes = action in ("down", "rm") or action == "up" and flags & {"-V", "--renew-anon-volumes", "--remove-orphans"}
        renews = action in ("up", "create") and "--no-recreate" not in flags
        pulls = last(options(words[1:], UP_VALUED)[0], "--pull") not in ("", "missing", "never", "if_not_present")
        forced = pulls or bool(flags & {"--force-recreate", "-V", "--renew-anon-volumes", "--build", "--always-recreate-deps"})
        if (removes or renews and forced) and (elsewhere or not project):
            self.dynamic.append("a Compose project")
        elif renews and not project and not elsewhere:
            self.dynamic.append("containers of a Compose project whose name is not known here, when it makes them anew")
        if elsewhere or not project:
            return
        if removes:
            self.removed.append(("compose-volumes" if flags & {"-v", "--volumes", "-V", "--renew-anon-volumes"} else "compose", project))
        if renews:
            services = options(words[1:], UP_VALUED)[2]
            services = [] if any(re.search(r"[$`]", name) for name in services) else services  # any of them
            self.recreated.append({"project": project, "services": services, "forced": forced, "alone": "--no-deps" in flags,
                                   "renewed": sorted(self.renewed),
                                   "argv": args[:args.index(action)], "folder": str(self.context.cwd(command.scope) or "")})
        if action in ("up", "create", "run", "start"):
            if "--build" in flags or pulls:
                self.heavy.append("docker")
            elif action != "start":
                folder = self.context.cwd(command.scope)
                self.needs.append(("compose", args[:args.index(action)], str(folder or "")))
            explicit = bool(last(values, "-p", "--project-name") or command.assigns.get("COMPOSE_PROJECT_NAME"))
            self.created.append(event("compose", project, project, "Compose stack", attrs={"explicit_name": explicit}))
        elif action in ("build", "pull"):
            self.heavy.append("docker")
            named = options(words[1:], {"--policy", "--build-arg", "-m", "--memory", "--progress", "--ssh", "--builder"})[2]
            whole = not named or any(re.search(r"[$`]", name) for name in named)  # what the shell makes of it is not known here
            deeper = "+" if flags & {"--include-deps", "--with-dependencies"} else ""  # with all a service needs
            self.renewed |= {(project, deeper + service) for service in (["*"] if whole else named)}
        elif action in ("stop", "kill"):
            self.stopped.append(("compose", project))

    def _compose_project(self, command, values):
        name = last(values, "-p", "--project-name") or command.assigns.get("COMPOSE_PROJECT_NAME") \
            or self.context.variables.get("COMPOSE_PROJECT_NAME")
        if name:
            return "" if "$" in name else name.lower()
        file = last(values, "-f", "--file")
        folder = self._path(last(values, "--project-directory") or (os.path.dirname(file) if file else "") or ".", command)
        if folder is None:
            return ""
        names = [folder / os.path.basename(file)] if file else [folder / n for n in (
            "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")]
        source = next((p for p in names if p.is_file()), None)
        named = re.search(r"^name:\s*['\"]?([A-Za-z0-9_-]+)", source.read_text(errors="replace"), re.MULTILINE) if source else None
        return named[1].lower() if named else re.sub(r"[^a-z0-9_-]", "", folder.name.lower())

    # ------------------------------------------------------------ databases

    def _server(self, command):
        """(container, user) for a client run by `docker exec`, else ('', ''). A Compose service is named as Compose names it."""
        words = self._known(command.argv)
        if shell_commands.program(command) not in ("docker", "podman", "docker-compose") or "exec" not in words:
            return "", ""
        at = words.index("exec")
        plain = options(words[at + 1:], EXEC_VALUED | {"--index"} - {"-t"} if "compose" in " ".join(words[:at]) else EXEC_VALUED - {"-t"})[2]
        user = next((words[i + 1] for i, w in enumerate(words[:-1]) if w in ("-U", "--username") and i > at), "postgres")
        if not plain:
            return "", ""
        if "compose" not in " ".join(words[:at]):
            return plain[0], user
        start = words.index("compose") + 1 if "compose" in words[:at] else 1
        project = self._compose_project(command, split_global(words[start:], COMPOSE_VALUED)[0])
        return (f"{project}-{plain[0]}-1" if project else "$unknown"), user

    def _database(self, command, name):
        container, user = self._server(command)
        if DATABASE_NAME.match(name) and "$" not in name + container:
            attrs = {"container": container, "user": user} if container else {}
            self.created.append(event("database", f"{container or 'host'}/{name}", name, "database", attrs=attrs))

    def _createdb(self, command):
        plain = options(command.argv[1:], {"-h", "-p", "-U", "-O", "-T", "-E", "-D", "-l", "--host", "--port", "--username", "--owner", "--template"})[2]
        if plain:
            self._database(command, plain[0])

    def _dropdb(self, command):
        for name in self._known(options(command.argv[1:], {"-h", "-p", "-U", "--host", "--port", "--username"})[2][:1]):
            self._drop("", name)

    def _drop(self, container, name):
        self._remove("database", f"{container or 'host'}/{name}")

    def _restore(self, command):
        self.heavy.append("docker")  # a server reached by address: most of this host's databases store through Docker

    def _sql(self, command):
        argv = self._known(command.argv)
        words = [word.rsplit("/", 1)[-1] for word in argv]
        inner = words.index("exec") if words[0] in ("docker", "podman", "docker-compose") and "exec" in words else 0
        container = self._server(command)[0]
        if words[0] not in command_risk.SQL_CLIENTS and not (inner and any(w in command_risk.SQL_CLIENTS for w in words[inner:])):
            tool = next((w for w in words[inner:] if w in ("createdb", "dropdb")), None) if inner else None
            if tool:
                plain = options(argv[words.index(tool) + 1:], {"-h", "-p", "-U", "-O", "-T", "-E"})[2]
                if plain and tool == "createdb":
                    self._database(command, plain[0])
                elif plain:
                    self._drop(container, plain[0])
            return
        for text in [*argv[1:], command.stdin]:
            clean = command_risk.SQL_NOISE.sub(" ", text)
            for name in CREATE_DATABASE.findall(clean):
                self._database(command, name)
            for name in DROP_DATABASE.findall(clean):
                self._drop(container, name)


def _tagged(name):
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def _named_volume(text):
    """The Docker volume a `-v` or `--mount` value names, or '' for a bind mount or an anonymous one."""
    if "=" in text:
        fields = dict(part.partition("=")[::2] for part in text.split(","))
        return fields.get("source") or fields.get("src") or "" if fields.get("type", "volume") == "volume" else ""
    name, colon, _ = text.partition(":")
    return name if colon and not name.startswith(("/", ".", "~", "$")) else ""


def read(text, cwd, finished=False):
    """The command's created resources, removed ones and the places an expensive step writes to."""
    return _Reader(text, cwd, finished).run()


def unbounded(text, cwd):
    """Why a cleanup in `text` is refused: it takes whatever it finds instead of named resources."""
    context = command_risk.Context(cwd, Path.home())
    for command in shell_commands.parse(text):
        if context.track(command) or not command.argv:
            continue
        name = shell_commands.program(command)
        if name in ("docker", "podman"):
            _, words = split_global(command.argv[1:], DOCKER_VALUED)
            words = words[:1] + split_global(words[1:], {"--builder"})[1]
            if len(words) > 1 and words[0] in PRUNES and words[1] == "prune" and "--help" not in words:
                return f"`{name} {words[0]} prune` removes resources of every project and session on this host"
        elif name == "git" and (reason := _pathless_clean(command, context)):
            return reason
        elif any((name, *command.argv[1:len(entry)]) == entry for entry in CACHE_CLEANS):
            return f"`{name} {' '.join(command.argv[1:3])}` empties a package cache every project on this host shares"
    return ""


def _pathless_clean(command, context):
    values, words = split_global(command.argv[1:], GIT_VALUED)
    directory = context.resolve(last(values, "-C") or ".", command.scope)
    if words[:1] != ["clean"] or not directory:
        return ""
    _, flags, plain = options(words[1:], {"-e", "--exclude"})
    only_shown = "n" in _letters(flags) or {"--dry-run", "--help", "-h"} & flags
    if not only_shown and not [p for p in plain if p not in (".", ":/", "*")]:
        return "`git clean` without a path deletes every untracked file of the checkout, another session's included"
    return ""
