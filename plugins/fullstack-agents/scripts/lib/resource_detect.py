"""Which lasting resources a shell command creates, which it removes, and which cleanups are never targeted enough.

Pure: it reads the command and checks whether a path exists. A value only the shell knows gives no event; the review then looks for what is there."""
import itertools
import json
import os
import re
import shlex
from pathlib import Path

import command_risk
import git_state
import resource_compose
import resource_containers
import resource_copies
import resource_failures
import resource_operands
import resource_packages
import resource_patterns
import resource_restore
import shell_commands
from resource_containers import DOCKER_VALUED, EXEC_VALUED, last, options, split_global

GIT_VALUED = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
CLONE_VALUED = {"-b", "--branch", "-o", "--origin", "-c", "--config", "--depth", "--reference", "--separate-git-dir", "-j", "--jobs",
                "--template", "--shallow-since", "-u", "--upload-pack", "--server-option", "--filter"}
UP_VALUED = {"--scale", "-t", "--timeout", "--exit-code-from", "--attach", "--no-attach", "--pull", "--wait-timeout"}
DATABASE_NAME = re.compile(r"[A-Za-z_][\w$-]{0,62}\Z")
CREATE_DATABASE = re.compile(r"\bcreate\s+database\s+(?:if\s+not\s+exists\s+)?[\"`]?((?!if\s)[A-Za-z_][\w$-]{0,62})", re.IGNORECASE)
DROP_DATABASE = re.compile(r"\bdrop\s+database\s+(?:if\s+exists\s+)?[\"`]?((?!if\s)[A-Za-z_$][\w${}-]{0,62})", re.IGNORECASE)
PRUNES = {"system", "volume", "image", "builder", "container", "network", "buildx"}
SCRIPT = re.compile(r"(?:^|[;&|(\n])\s*(?:\w+=\S*\s+)*(?:(?:timeout|nohup|env|sudo|time)\s+(?:-\S+\s+|\d\S*\s+|\w+=\S*\s+)*)*(?:make|just|pytest|tox|nox|ctest"
                    r"|(?:npm|pnpm|yarn|bun|uv|poetry)\s+(?:run|test|exec)|npx|cargo\s+(?:\+\S+\s+)?(?:test|t|run|r|bench|nextest|xtask)"
                    r"|(?:docker(?:-compose|\s+compose))|go\s+(?:test|run)|(?:python[\d.]*|bash|sh|node)\s+(?!-c\b|-\s)\S+|\.{0,2}/\S+)(?:\s|$)")
SIZES = {"": 1, "c": 1, "w": 2, "b": 512, "k": 1 << 10, "m": 1 << 20, "g": 1 << 30, "t": 1 << 40, "kb": 10 ** 3, "mb": 10 ** 6, "gb": 10 ** 9, "tb": 10 ** 12}
NOTICED = 1 << 20  # a file of a stated size below this fits everywhere
LARGE = 1 << 30  # a file of a stated size below this does not count as an expensive write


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


class _Reader(resource_failures.Failures, resource_copies.Copies):
    """Walks the simple commands of one shell line, following `cd` and assignments."""

    def __init__(self, text, cwd, finished, met=()):
        self.text, self.finished = resource_patterns.plain(text), finished  # the command already ran, so a path that exists may be its own work
        self.context = command_risk.Context(cwd, Path.home())
        self.created, self.removed, self.used = [], [], []
        self.heavy = []    # places an expensive step writes to: a path, "docker", "container:<name>" for its data, "container:<name>:<path>" for a file in it,
                           # "borrowed:<JSON>" for a file in a new container with `--volumes-from` (resource_disk.borrowed)
        self.needs = []    # ("image", name) or ("compose", argv, folder): expensive only when an image is missing
        self.bulk = []     # (a Copy or the sources, target) of what is refused at STOP when it is large
        self.unclear = []  # (why nobody can tell how much a copy needs, its target or "")
        self.sized = []    # (bytes, None, target) of a file of a stated size, or (None, the Copy, target) of a copy that writes all of its sources
        self.stopped = []  # services a command stops
        self.dynamic = []  # removals of named objects whose name cannot be known here
        self.replaced = []  # paths removed and made again by this same command
        self.opened = []    # (literal start of an operand whose rest only the shell knows, whether the removal is recursive)
        self.renewed = set()  # (Compose project, service, its options, folder, environment) and ("image:", tag, (), "", ()) that an earlier step of this line may replace
        self.scopes, self.takes = 0, False  # shells made here, and whether a step removes files, also when it found none
        self.functions, self.met = shell_commands.Functions(met), {*met}
        super().__init__()
        self.recreated = []  # Compose commands (resource_docker.lost_by_recreation) whose containers may be made anew

    def run(self):
        commands = self.functions.left(shell_commands.parse(self.text, functions=self.functions))
        self.operands = resource_operands.Operands(commands, self.context, self.text)
        self._all(commands)
        if not self.forced and (named := self.functions.met - self.functions.kept - self.met):  # a call reads them, so not where they stand
            return self._again((), self.met | named)
        if not self.forced:  # an unseen step may have made that directory, or the `cd` fails: a removal counts in every case
            self._merge(self.others(self._again))
        return self

    def _again(self, forced, met=None):
        other = _Reader(self.text, self.context.start, self.finished, met or self.met)
        other.forced = forced
        return other.run()

    def _merge(self, readings):
        for other in readings:
            if other is None:
                if self.takes or self.removed or self.recreated:
                    self.dynamic.append("something in a directory that depends on which of its many steps succeed")
                return
            for name in ("removed", "opened", "dynamic", "recreated", "stopped", "used", "heavy", "needs", "bulk", "sized", "unclear"):
                mine = getattr(self, name)
                mine += [item for item in getattr(other, name) if item not in mine]
            known = {(item["kind"], item["identity"]) for item in self.created}
            self.created += [{**item, "link": ""} for item in other.created if (item["kind"], item["identity"]) not in known]

    def _all(self, commands):
        for index, command in enumerate(commands):
            while command.argv and command.argv[0].startswith("$") and (words := self._program(command)) is not None:
                shell_commands.respell(command, words)
                self._calls(command, [shell_commands.program(command)], commands, index)
            if command.argv and command.argv[0].startswith("$"):  # a loop variable may name several
                self._calls(command, self.operands.words(command.argv[0], command), commands, index)
            if not self.follow(command, commands[index:]):
                continue
            tracked = self.context.track(command)
            self.operands.note(command)
            if tracked or not command.argv:
                continue
            before = len(self.removed)
            self._one(command)
            certain = shell_commands.program(command) == "rm" and "ran" in command.link.split()
            self.note_removed([name for kind, name in self.removed[before:] if kind == "path"], certain)

    def _calls(self, command, names, commands, index):
        """Put the bodies of the functions a variable names behind the command that calls them."""
        commands[index + 1:index + 1] = [inner for name in dict.fromkeys(names) for inner in self.functions.named(name, command)]

    def _program(self, command):
        """The words of a program given by a variable of this line, such as `P="docker exec db psql"; $P -c ...`."""
        self.context.enter(command.scope)
        words = self._known(command.argv[:1], command)
        return None if words and "$" in words[0] else words

    def _one(self, command):
        name, before = shell_commands.program(command), len(self.created)
        handler = {"git": self._git, "docker": self._docker, "podman": self._docker, "docker-compose": self._compose_program,
                   "cp": self._copy, "rsync": self._copy, "rm": self._delete, "cargo": self._cargo, "createdb": self._createdb,
                   "dropdb": self._dropdb, "uv": self._venv, "virtualenv": self._venv, "python": self._venv,
                   "python3": self._venv, "shred": self._delete, "unlink": self._delete, "find": self._find, "pip": self._pip,
                   "pip3": self._pip, "dd": self._bulk, "fallocate": self._bulk, "tar": self._bulk,
                   "next": self._build, "vite": self._build, "npx": self._build}.get(name)
        if name in resource_packages.BUILDERS and _only_asks(command):
            return
        if handler:
            handler(command)
        elif name in resource_packages.PACKAGE_MANAGERS:
            self._packages(command)
        self._dumps(command)
        self._sql(command)
        repo = self._repo(command)
        for item in self.created[before:]:
            item.setdefault("repo", repo)
            item.setdefault("link", command.link)

    def _repo(self, command):
        cwd = self.context.cwd(command.scope)
        return str(cwd and command_risk.repository(cwd) or "")

    def _path(self, raw, command, base=None):
        if base is not None and not raw.startswith(("/", "~", "$")):
            raw = f"{base}/{raw}"
        path = self.context.resolve(raw, command.scope)
        return Path(os.path.realpath(path)) if path else None

    def _written(self, raw, command):
        """The path of a file that is written, also when `$(pwd)` names its folder."""
        text = self.context._expand(command_risk.dated(raw, self.context.cwd(command.scope)), self.context.variables)
        return self._path(command_risk.printed(text), command)

    def _writer(self, command):
        """The words of a command that writes, as in _known. A `$(pwd)` that a variable brought along without its folder is not known."""
        here = self.context.cwd(command.scope)
        words = self._known([command_risk.dated(word, here) for word in command.argv], command)
        return [command_risk.PRINTED.sub(command_risk.OPENED, word) for word in words]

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

    def _known(self, words, command):
        """The words with the variables this command line sets itself."""
        return [text for word in words for text in shell_commands.words(word, command, lambda raw: [self.context._expand(raw, self.context.variables)])]

    def _remove(self, kind, name):
        for word in resource_operands.braces(command_risk.DATED.sub("$(pwd)", name)):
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
            self._branch(action, rest, base, command)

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
        named = [text for raw in plain for text in self.operands.words(raw, command)]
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
        for raw in [word for raw in self._known(raws, command) for word in resource_operands.braces(raw)]:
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

    def _branch(self, action, rest, base, command):
        repo = str(command_risk.repository(base) or base)
        if action == "branch":
            _, flags, plain = options(rest, set())
            letters, words = _letters(flags), {flag for flag in flags if flag.startswith("--")}
            if letters & set("dD") or any("--delete".startswith(word) and len(word) > 3 for word in words):
                names = [] if "r" in letters or "--remotes" in words else plain
                for name in self._known(names, command):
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
        carried = [(text, there) for text, there in resource_operands.carried(command) if resource_operands.fixed(text, (), None)]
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
        self.takes = True
        self.removed += [("path", str(path)) for path in paths]
        self.opened += [(start, recursive) for start in opened]

    def _bulk(self, command):
        """Files of a stated or of a measurable size."""
        name, args = shell_commands.program(command), command.argv[1:]
        if name == "dd":
            given = dict(a.partition("=")[::2] for a in args)
            size, count = _bytes(given.get("bs") or given.get("ibs") or "512"), _bytes(given.get("count", ""))
            source = None if resource_restore.DEVICE.match(given.get("if", "/dev/zero")) else self._path(given["if"], command)
            known = [size * count] if size is not None and count is not None else []
            known += [source.stat().st_size] if source is not None and source.is_file() else []
            size = min(known, default=None)
            given = [a[3:] for a in args if a.startswith("of=") and not resource_restore.DEVICE.match(a[3:])]
            outputs = self._stated(size, given, command)
        elif name == "fallocate":
            values, _, plain = options(args, {"-l", "--length", "-o", "--offset"})
            size = _bytes(last(values, "-l", "--length"))
            outputs = self._stated(size, plain, command)
        else:
            flags = args[0].lstrip("-") if args else ""
            packs = "c" in flags if not flags.startswith(("create", "extract")) else flags == "create"
            named = last(options(args, {"-f", "--file", "-C", "--directory"})[0], "-f", "--file") or (
                args[1] if len(args) > 1 and flags.endswith("f") else "")
            outputs = [named] if packs and named not in ("", "-") else []
            members = [a for a in args[1:] if not a.startswith("-") and a != named]
            inside = last(options(args, {"-C", "--directory"})[0], "-C", "--directory")
            sources = [self._path(raw, command, inside or None) for raw in members if raw != inside]
            target = self._written(named, command) if outputs else None
            if target and sources and all(source is not None and source.exists() for source in sources):
                self.bulk.append((list(map(str, sources)), str(target)))  # measured, so a small archive passes at STOP
                outputs = []
        self.heavy += [str(path) for raw in outputs if (path := self._written(raw, command))]

    def _stated(self, size, names, command):
        """The files of `names` that are an expensive write whatever their filesystem; a known size is also compared with its room."""
        if size is not None and size >= NOTICED:
            self.sized += [(size, None, str(path)) for raw in names if (path := self._written(raw, command))]
        return [] if size is not None and size < LARGE else names

    def _build(self, command):
        words = [w for w in command.argv if not w.startswith("-")]
        if "build" in words[1:3]:
            self.heavy.append(str(self._path(".", command) or Path.cwd()))

    def _dumps(self, command):
        """What a dump or restore program writes on this host. For one in a container that is only the redirect; _inside counts the container."""
        words = self._writer(command)
        inner = resource_containers.contained(words)
        for program, args, *_ in resource_restore.programs(inner.argv) if inner else resource_restore.here(words):
            if program == resource_restore.RESTORER:
                self._restore(command, args, not inner)
                continue
            for raw in [*command.redirects, *([] if inner else resource_restore.outputs(program, args))]:
                if not resource_restore.DEVICE.match(raw):
                    self._new_path("backup", self._written(raw, command), "database dump", **{"class": "persistent"}, retention="rollback")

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
        values, _, plain = options(args[1:], {"-C", "--dir", "--prefix", "--cwd", "--filter", "-F", *resource_packages.PACKAGE_VALUED} - plain_in_pnpm)
        while len(plain) > 1 and plain[0] not in resource_packages.INSTALLS[name] | resource_packages.OTHER_COMMANDS and args[args.index(plain[0]) - 1].startswith("-"):
            plain = plain[1:]  # the value of an option this list does not know
        if plain[:2] == ["run", "build"] or plain[:1] == ["build"]:
            base = self._path(last(values, "-C", "--dir", "--prefix", "--cwd") or ".", command)
            self.heavy += [str(base)] if base else []
            return
        if not (plain and plain[0] in resource_packages.INSTALLS[name]) and (plain or name != "yarn"):
            return
        if "-g" in values or "--global" in values:
            return
        base = self._path(last(values, "-C", "--dir", "--prefix", "--cwd") or ".", command)
        self._new_path("artifact", base and base / "node_modules", "installed packages", **{"class": "shared"})
        self._store(command)

    def _store(self, command):
        """Package managers fill their own store as well, which may be on another filesystem."""
        self.heavy.append(str(Path.home() / resource_packages.STORES[shell_commands.program(command)]))

    def _pip(self, command):
        if command.argv[1:2] == ["install"]:
            self._store(command)

    def _venv(self, command):
        name, args = shell_commands.program(command), command.argv[1:]
        if name == "uv" and args[:2] == ["pip", "install"] or args[:3] == ["-m", "pip", "install"]:
            self.heavy.append(str(Path.home() / resource_packages.STORES["uv" if name == "uv" else "pip"]))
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
        values, words = split_global(self._known(command.argv[1:], command), DOCKER_VALUED)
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
            self._docker_create(command, action, rest)

    def _elsewhere(self, action, rest):
        """FSA can only look at this host's Docker, so a removal through another one is of unknown identity."""
        if action in ("rm", "rmi") or action in ("volume", "network") and rest[:1] in (["rm"], ["remove"]):
            self.dynamic.append("an object of another Docker host or engine")

    def _docker_remove(self, action, rest):
        kind = {"rm": "container", "rmi": "image"}.get(action, action)
        for name in options(rest if action in ("rm", "rmi") else rest[1:], set())[2]:
            self._remove(kind, name)  # as given: an image may be named by its id as well as by a tag

    def _docker_create(self, command, action, rest):
        if action in ("run", "create"):
            self._docker_run(rest)
            self._inside(command)
        elif action in ("exec", "start", "restart", "attach"):
            self.used += [("container", name) for name in (resource_containers.exec_options(rest)[1] if action == "exec" else options(rest, EXEC_VALUED)[2])[:1]]
            if action == "exec":
                self._inside(command)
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

    def _inside(self, command):
        """What a dump or restore program fills through its container: the data of the server there, or what may hold the file."""
        inner = resource_containers.contained(self._writer(command))
        for program, args, files, folder in resource_restore.programs(inner.argv) if inner else ():
            server, paths = resource_restore.writes(program, args, files)
            container = self._container(command, inner)
            if server:
                self.heavy.append(f"container:{container}" if container and inner.action == "exec" else "docker")
            elif inner.action == "exec" and not inner.compose and resource_restore.direct(inner.argv, program, args):
                self.heavy.append("docker")
            mounts = {at: str(source[:1] in tuple("/.~$`") and self._written(source, command) or "docker") for at, source in inner.mounts.items()}
            for path in (inner.path(raw, folder) for raw in paths):
                if inner.borrowed:
                    self.heavy.append("borrowed:" + json.dumps([path, mounts, inner.borrowed]))
                    continue
                sources, outside = resource_containers.holders(path, mounts)
                self.heavy += sources
                if outside:
                    self.heavy.append(f"container:{container}:{path}" if container else "docker")

    def _container(self, command, inner):
        """The name of the container a command runs in or, for `compose run`, of the one its service has; '' when it is not known."""
        if not inner.compose:
            return inner.name if inner.action == "exec" and "$" not in inner.name else ""
        project = self._compose_project(command, inner.given)
        return f"{project}-{inner.name}-{inner.replica}" if project and "$" not in inner.name + inner.replica else ""

    def _renews(self, name):
        import resource_docker
        self.renewed.add(("image:", "*" if "$" in name or "`" in name else resource_docker.full_name(name), (), "", ()))

    def _docker_object(self, kind, name, purpose, **fields):
        if "$" not in name and "`" not in name:
            self.created.append(event(kind, name, name, purpose, **fields))

    def _docker_run(self, args):
        given, rest = resource_containers.run_options(args)
        found, image = dict(given), rest[0] if rest else ""
        name, policy, pull, temporary = found.get("--name", ""), found.get("--restart", ""), found.get("--pull", ""), "--rm" in found
        volumes = [value for option, value in given if option in ("-v", "--volume", "--mount")]
        if image and pull == "always":
            self._renews(image)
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
        self._compose(command, self._known(command.argv[1:], command), False)

    def _compose(self, command, args, elsewhere):
        values, words = split_global(args, resource_compose.VALUED)
        if not words:
            return
        project, action, flags = self._compose_project(command, args[:len(args) - len(words)]), words[0], set(words[1:])
        removes = action in ("down", "rm") or action == "up" and flags & {"-V", "--renew-anon-volumes", "--remove-orphans"}
        renews = action in ("up", "create") and "--no-recreate" not in flags
        pull = last(options(words[1:], UP_VALUED)[0], "--pull")
        pulls = pull not in ("", "policy", "missing", "never", "if_not_present")
        forced = pulls or bool(flags & {"--force-recreate", "-V", "--renew-anon-volumes", "--build", "--always-recreate-deps"})
        if (removes or renews and forced) and (elsewhere or not project):
            self.dynamic.append("a Compose project")
        elif renews and not project and not elsewhere:
            self.dynamic.append("containers of a Compose project whose name is not known here (give it with `-p`), when it makes them anew")
        self._compose_effects(command, project, args, (removes, renews, pulls, forced), elsewhere)
        if not elsewhere:
            self._inside(command)
        call, sure = self._compose_call(command, args, action), pulls or "--build" in flags
        if action in ("build", "pull") and not elsewhere:  # noted last: the command itself is judged by `forced`
            self.heavy.append("docker")
            plain = options(words[1:], {"--policy", "--build-arg", "-m", "--memory", "--progress", "--ssh", "--builder"})[2]
            self._moves(project, plain, flags & {"--include-deps", "--with-dependencies"}, False, call)
        elif action in ("up", "create", "run") and not elsewhere and (sure or pull in ("", "policy")):
            plain = options(words[1:], UP_VALUED)[2] if action != "run" else resource_containers.compose_run_options(words[1:])[1][:1]
            self._moves(project, plain, "--no-deps" not in flags, not sure, call)

    def _compose_effects(self, command, project, args, found, elsewhere):
        """What a Compose command removes, makes anew, needs, starts and stops, when its project is known and of this host."""
        if elsewhere or not project:
            return
        (removes, renews, pulls, forced), (values, words) = found, split_global(args, resource_compose.VALUED)
        action, flags = words[0], set(words[1:])
        if removes:
            self.removed.append(("compose-volumes" if flags & {"-v", "--volumes", "-V", "--renew-anon-volumes"} else "compose", project))
        if renews:
            services = options(words[1:], UP_VALUED)[2]
            self.recreated.append({"project": project, "services": [] if re.search(r"[$`]", "".join(services)) else services, "forced": forced, "alone": "--no-deps" in flags,
                                   "policy": last(options(words[1:], UP_VALUED)[0], "--pull") in ("", "policy"),
                                   "renewed": sorted(self.renewed, key=repr),
                                   **dict(zip(("argv", "folder", "env"), self._compose_call(command, args, action)))})
        if action in ("up", "create", "run", "start"):
            if "--build" in flags or pulls:
                self.heavy.append("docker")
            elif action != "start":
                self.needs.append(("compose", *self._compose_call(command, args, action)))
            explicit = bool(last(values, "-p", "--project-name") or command.assigns.get("COMPOSE_PROJECT_NAME"))
            self.created.append(event("compose", project, project, "Compose stack", attrs={"explicit_name": explicit}))
        elif action in ("stop", "kill"):
            self.stopped.append(("compose", project))

    def _compose_call(self, command, args, action):
        """(options, folder, environment) to ask Compose about the files of this very command."""
        return tuple(args[:args.index(action)]), str(self.context.cwd(command.scope) or ""), self.operands.environment(command)

    def _moves(self, project, services, deeper, maybe, call):
        """Note which services (none: all) may get another image; `deeper`: with all they need, `maybe`: only where their `pull_policy` says so."""
        whole = not services or any(re.search(r"[$`]", name) for name in services)  # what the shell makes of it is not known here
        self.renewed |= {(project, "?" * maybe + "+" * bool(deeper) + service, *call) for service in (["*"] if whole else services)}

    def _compose_project(self, command, args):
        """Its name, '' when only the shell knows it."""
        return resource_compose.project(args, self.context.cwd(command.scope), lambda raw: self._path(raw, command), dict(self.operands.environment(command)))

    # ------------------------------------------------------------ databases

    def _server(self, command):
        """(container, user) for a client run by `docker exec`, else ('', ''). A Compose service is named as Compose names it."""
        inner = resource_containers.contained(self._known(command.argv, command))
        if not inner or inner.action != "exec":
            return "", ""
        user = next((after for word, after in zip(inner.argv, inner.argv[1:]) if word in ("-U", "--username")), "postgres")
        return self._container(command, inner) or "$unknown", user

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
        for name in self._known(options(command.argv[1:], {"-h", "-p", "-U", "--host", "--port", "--username"})[2][:1], command):
            self._drop("", name)

    def _drop(self, container, name):
        self._remove("database", f"{container or 'host'}/{name}")

    def _restore(self, command, args, outside):
        server, file, printed = resource_restore.target(args)
        files = command.redirects if printed else [file] if file and outside else []
        paths = [self._written(raw, command) for raw in files if not resource_restore.DEVICE.match(raw)]
        self.heavy += [str(path) for path in paths if path]
        if outside and (server or None in paths):
            self.heavy.append("docker")  # a server reached by address, or by the next program: most of this host's databases store through Docker

    def _sql(self, command):
        argv = self._known(command.argv, command)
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
            for meant in self.operands.meanings(clean, command) if re.search("database", clean, re.IGNORECASE) else ():
                for name in CREATE_DATABASE.findall(meant):
                    self._database(command, name)
                for name in DROP_DATABASE.findall(meant):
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
        elif any((name, *command.argv[1:len(entry)]) == entry for entry in resource_packages.CACHE_CLEANS):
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
