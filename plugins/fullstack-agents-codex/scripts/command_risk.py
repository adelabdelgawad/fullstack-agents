"""Which commands destroy data: ('catastrophic' | 'confirm', what) for each destructive simple command."""
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote

import shell_commands

SYSTEM_ROOTS = {"/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64", "/mnt", "/media", "/opt", "/proc",
                "/root", "/run", "/sbin", "/srv", "/sys", "/usr", "/usr/bin", "/usr/lib", "/usr/local", "/var", "/var/lib"}
CREDENTIALS = (".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".config/gh", ".config/gcloud",
               ".local/share/keyrings", ".netrc", ".git-credentials", ".claude/.credentials.json", ".codex/auth.json")
HOME_STORES = (".config", ".local", ".local/share", ".local/state", ".claude", ".codex")
SQL_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "clickhouse-client"}
SQL_DESTROY = re.compile(r"(?:^|;)\s*(drop\s+(?:table|database|schema)|truncate|alter\s+table\s[^;]*?\bdrop\s+column)\b",
                         re.IGNORECASE)
SQL_NOISE = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'", re.DOTALL)
# Words of the commands that create, remove or stop lasting resources or fill a disk, and of scripts that may do so unseen;
# only a match is read further (resource_hooks).
RESOURCE_HINT = re.compile(r"\b(?:worktree|clone|update-ref|docker|podman|createdb|dropdb|database|pg_dump|pg_dumpall|pg_restore|mysqldump|mongodump|venv|virtualenv"
                  r"|npm|pnpm|yarn|bun|uv|pip3?|install|ci|sync|cargo|branch|checkout|switch|cp|rsync|rm|shred|unlink|clean|purge|prune|dd|fallocate|tar|build|make|just|pytest|tox"
                  r"|nox|ctest|npx|run|test|python[\d.]*|node|bash|sh|vite|go)\b|(?:^|[\s;&|(])\.{0,2}/\S|-delete\b", re.IGNORECASE)
# Commands that can remove such a resource: these are refused, not let through, when they cannot be checked.
REMOVAL_HINT = re.compile(r"\b(?:docker|podman|docker-compose)\b[^\n]*\b(?:rm|rmi|remove|down|prune|force-recreate|renew-anon-volumes|remove-orphans)\b|\bcompose\b[^\n]*\b(?:up|create)\b|\bworktree\s+(?:remove|prune)\b|\bdropdb\b"
                          r"|\bdrop\s+database\b|(?:^|[\s;&|(/'\"`])(?:rm|unlink|shred)\s|\s-delete\b|\bgit\b[^\n]*\b(?:clean|branch|update-ref)\b[^\n]*\s-"
                          r"|\bbranch\s+-", re.IGNORECASE)
LOCAL = {"local", "declare", "typeset"}
OPENED = "${unknown}"  # the value of a variable that is no longer followed: a word that uses it stays open
PRINTED = re.compile(r"\$\(\s*pwd(?:\s+-[LP])?\s*\)|`\s*pwd(?:\s+-[LP])?\s*`")
DATED = re.compile(r"\$\(pwd@(%2F(?:(?!%00)[^)])*)\)")
FIND_UNFILTERED = {"-delete", "-depth", "-xdev", "-mount"}


def dated(text, folder):
    """`text` with every `$(pwd)` marked with the folder it prints here. It stays a value only the shell knows: no removal relies on it."""
    return PRINTED.sub(lambda _: f"$(pwd@{quote(str(folder or ''), safe='')})", text)


def printed(text):
    """`text` with the folders that `dated` marked."""
    return DATED.sub(lambda match: unquote(match[1]), text)


class Context:
    """The working directory (None once a `cd` hides it) and variables as the command line changes them, per subshell."""

    def __init__(self, cwd, home):
        self.home, self.start = Path(home), Path(cwd)
        self.cwds, self.variables, self.before = {(): self.start}, {"HOME": str(home)}, {}
        self.stacks = {(): ()}  # what `pushd` put aside, per shell; the last one is on top
        self.left = None, None  # the folder of the last `cd` or `pushd` before it, and the `$OLDPWD` there
        self.fresh = set()  # the variables that the last declaration made local
        self.shells, self.locals = {(): self.variables}, {}  # locals: {scope of a call: [(mapping, name, what it held before)]}

    @staticmethod
    def shell(scope):
        """The scope whose shell runs a command: `eval` has none of its own."""
        while scope and str(scope[-1]).startswith(shell_commands.SAME_SHELL):
            scope = scope[:-1]
        return scope

    def enter(self, scope):
        """Use the variables of the shell a command runs in: what a subshell or `sh -c` sets is gone when it ends, and so is a `local` with its function."""
        for call in [call for call in self.locals if scope[:len(call)] != call][::-1]:
            for known, name, held in self.locals.pop(call)[::-1]:
                known.pop(name, None)
                known.update({} if held is None else {name: held})
        outer = scope = self.shell(scope)
        while outer not in self.shells:
            outer = outer[:-1]
        if outer != scope:
            self.shells[scope] = dict(self.shells[outer])
        self.variables = self.shells[scope]

    @staticmethod
    def local_to(command):
        """How much of the scope of a command is the function its declaration is local to; 0 when it declares nothing local."""
        if shell_commands.program(command) not in LOCAL or any(shell_commands.flagged(command, letter) for letter in "gpfF"):
            return 0
        return Context._function(command.scope)

    @staticmethod
    def _function(scope):
        return next((at for at in range(len(scope), 0, -1) if str(scope[at - 1]).startswith(shell_commands.CALL)), 0)

    def shadow(self, command, known, name):
        """Keep what `known` holds for a variable that this command makes local to the function around it; whether it was not kept before."""
        at = self.local_to(command)
        kept = self.locals.setdefault(command.scope[:at], []) if at else []
        if not at or any(held[0] is known and held[1] == name for held in kept):  # a second declaration changes nothing
            return False
        kept.append((known, name, known.get(name)))
        return True

    def hidden(self, name):
        """Whether a function around this command has a variable of its own with that name, so that there are two."""
        return any(held[1] == name for kept in self.locals.values() for held in kept)

    def own(self, scope, name):
        """Whether the innermost function around `scope` has declared this variable, in this shell or one around it."""
        shell = self.shell(scope)
        around = [self.shells[shell[:at]] for at in range(len(shell) + 1) if shell[:at] in self.shells]
        return any(other == name and any(known is one for one in around) for known, other, _ in self.locals.get(scope[:self._function(scope)], ()))

    def lose(self, name):
        """The variables behind the local ones of that name are no longer followed."""
        for known in self.shells.values():
            self.reset(known, OPENED, name)

    def reset(self, known, value, name=None):
        """Change what `known` holds again, for `name` or for everything in it, when the functions around this command end."""
        for kept in self.locals.values():
            kept[:] = [(mapping, other, value if mapping is known and name in (None, other) else held) for mapping, other, held in kept]

    def _declare(self, command):
        """What a declaration does beside giving values; the names whose values it leaves to `OPENED`, because it means the variable behind a local one."""
        behind, self.fresh = set(), set()
        array = shell_commands.flagged(command, "a") or shell_commands.flagged(command, "A")  # a text turned into one does not stay what it was
        for word in command.argv[1:]:
            name, equals, _ = word.partition("=")
            if shell_commands.flagged(command, "g") and equals and self.hidden(name):
                behind.add(name)
            elif self.local_to(command) and not word.startswith(("-", "+")):
                self.fresh |= set() if self.own(command.scope, name) and not (array and not equals) else {name}
                self.shadow(command, self.variables, name)
                if not equals and name in self.fresh:  # empty, or with `-I` what it was; never what another step gives it
                    self.variables[name] = OPENED
        return behind

    def cwd(self, scope):
        scope = self.shell(scope)
        while scope not in self.cwds:
            scope = scope[:-1]
        return self.cwds[scope]

    def came(self, scope):
        """The folder before this one, `$OLDPWD`; a subshell starts with that of its parent. None in a shell that `env -C` starts, because the
        `cd` which stands for that option is none for the shell."""
        scope = inner = self.shell(scope)
        while scope not in self.before and scope:
            scope = scope[:-1]
        through = scope != inner and scope and str(scope[-1]).startswith("env")
        return None if through else self.before.get(scope)

    def change(self, command):
        name, here = shell_commands.program(command), self.cwd(command.scope)
        if name != "cd":
            return self._turn(command, name, here)
        target = next((a for a in command.argv[1:] if not a.startswith("-")), "~")
        scope = self.shell(command.scope)
        self.left = here, self.came(scope)
        self.cwds[scope] = self.came(scope) if "-" in command.argv[1:] else self.resolve(target, scope)
        self.before[scope] = here

    def _turn(self, command, name, here):
        """`pushd` and `popd`: where they go, and what is left on the stack. `-n` changes only the stack; `+1` and `-0` count its places from either end."""
        scope, stack = self.shell(command.scope), self._stack(command.scope)
        args, still = [arg for arg in command.argv[1:] if arg != "-n"], "-n" in command.argv[1:]
        place = next((arg for arg in args if not arg.startswith(("-", "+"))), None) if name == "pushd" else None
        self.left = here, self.came(scope)
        if place is not None:
            there = self.resolve(place, scope)
            there, stack = (here, (*stack, there)) if still else (there, (*stack, here))
        elif not args and name == "pushd":
            if still or not stack:
                return  # nothing changes, or it fails
            there, stack = stack[-1], (*stack[:-1], here)
        else:
            places = dict(enumerate([here, *reversed(stack)]))  # as `dirs` lists them
            turned = self._numbered(args[-1] if args else "+0", name, [*places])
            if not turned:
                return  # it fails
            there, stack = places.get(turned[0]), tuple(places.get(at) for at in reversed(turned[1:]))
            if name == "popd" and turned[0] == 0:  # it only forgets a place
                self.stacks[scope] = stack
                return
        self.stacks[scope] = stack
        if not still:
            self.cwds[scope], self.before[scope] = there, here

    def _stack(self, scope):
        """A subshell starts with the stack of its parent, a new shell with an empty one."""
        scope = self.shell(scope)
        while scope not in self.stacks:
            if str(scope[-1]).startswith(shell_commands.NEW_SHELL):
                return ()
            scope = self.shell(scope[:-1])
        return self.stacks[scope]

    @staticmethod
    def _numbered(word, name, places):
        """The places of the list after `pushd +1` or `popd -0`; none when that one is not there, None for each when only the shell knows."""
        if not re.fullmatch(r"[-+]\d+", word):
            return [None] * len(places)
        number = len(places) - 1 - int(word[1:]) if word[0] == "-" else int(word[1:])
        if not 0 <= number < len(places) or name == "popd" and len(places) == 1:
            return []
        return places[number:] + places[:number] if name == "pushd" else places[:number] + places[number + 1:]

    def track(self, command):
        """Apply an assignment, export or directory change; False when `command` is none of these."""
        self.enter(command.scope)
        name = shell_commands.program(command)
        if not name or name in ("export", "readonly") or name in LOCAL:
            behind = self._declare(command) if name in LOCAL else ()
            pairs = [m.groups() for m in map(shell_commands.ASSIGNMENT.match, command.argv[1:]) if m]
            self.assign({**command.assigns, **dict(pairs), **dict.fromkeys(behind, OPENED)}, command.scope)
            for given in behind:
                self.lose(given)
        elif name in ("cd", "pushd", "popd"):
            self.change(command)
        elif name == "dirs" and "-c" in command.argv[1:]:
            self.stacks[self.shell(command.scope)] = ()
        else:
            return False
        return True

    def assign(self, pairs, scope):
        cwd, before = self.cwd(scope), self.came(scope)
        here = {"PWD": str(cwd or OPENED), "OLDPWD": str(before or OPENED)}  # as they are now, not where the variable is used
        for name, value in pairs.items():
            self.variables[name] = self._expand(dated(value, cwd), {**self.variables, **here})

    @staticmethod
    def _expand(text, variables):
        def value(match):
            name = match[1] or match[2]
            return variables.get(name, variables.get(name.removeprefix(shell_commands.OUTER), match[0]))
        return re.sub(r"\$(?:\{(\w+)\}|(\w+))", value, text)

    def named(self, raw, scope):
        """Absolute path of `raw` as it is written, with its `..` and its pattern, or None when it depends on a value only the shell knows."""
        cwd = self.cwd(scope)
        variables = {**self.variables, "PWD": str(cwd) if cwd else "$PWD", "OLDPWD": str(self.came(scope) or "$OLDPWD")}
        text = self._expand(raw, variables)
        if "$" in text or "`" in text:
            return None
        if text == "~" or text.startswith("~/"):
            text = str(self.home) + text[1:]
        if cwd is None and not text.startswith("/"):
            return None
        return os.path.join(cwd or self.start, text)

    def resolve(self, raw, scope):
        """The same without `..`, and the folder for a pattern that means all of it."""
        text = self.named(raw, scope)
        return None if text is None else Path(normal(re.sub(r"(/|^)(?:\*|\.\*|\.\[!\.\]\*|\{\*,\.\*\})$", r"\1.", text)))


def normal(path):
    """The path without `..` and doubled slashes, also in front: `//etc` is `/etc`."""
    return re.sub(r"^//+", "/", os.path.normpath(path))


def repository(path):
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), None)


def disposable(path, home):
    roots = {Path("/tmp"), Path("/var/tmp"), Path("/dev/shm"), Path(tempfile.gettempdir()), home / ".cache"}
    return any(root in path.parents for root in roots)


def _path_risk(path, context, scope):
    home = context.home
    stores = [home / name for name in CREDENTIALS]
    if str(path) in SYSTEM_ROOTS or path == home or path in home.parents:
        return "catastrophic", f"deletes {path}"
    if any(path == store or store in path.parents or path in store.parents for store in stores) \
            or path in {home / name for name in HOME_STORES}:
        return "catastrophic", f"deletes credentials or user data in {path}"
    if disposable(path, home):
        return None
    cwd = context.cwd(scope)
    projects = {repository(context.start) or context.start, repository(cwd) if cwd else None} - {None}
    if any(path in project.parents for project in projects):
        return "catastrophic", f"deletes {path}, which contains the project"
    if any(path in (project, project / ".git") for project in projects):
        return "confirm", f"deletes the project directory or its history ({path})"
    if not any(project in path.parents for project in projects):
        return "confirm", f"deletes {path}, outside the project"
    return None


def _delete_targets(command):
    args = command.argv[1:]
    if "--" in args:
        split = args.index("--")
        return [a for a in args[:split] if not a.startswith("-")] + args[split + 1:]
    return [a for a in args if not a.startswith("-")]


def _find_targets(command):
    """Start paths of a deleting find, and whether it deletes everything below them."""
    args = command.argv[1:]
    deletes = "-delete" in args or any(a in ("-exec", "-execdir", "-ok") and args[i + 1:i + 2]
                                       and args[i + 1].rsplit("/", 1)[-1] == "rm" for i, a in enumerate(args))
    if not deletes:
        return [], False
    paths = []
    for arg in args:
        if arg.startswith(("-", "(", "!")):
            break
        paths.append(arg)
    tests = {a for a in args[len(paths):] if a.startswith("-")}
    return paths or ["."], tests <= FIND_UNFILTERED


def _worst(risks):
    risks = [risk for risk in risks if risk]
    return min(risks, key=lambda risk: risk[0] != "catastrophic", default=None)


def _delete_risk(command, context):
    name, whole = shell_commands.program(command), True
    if name in ("rm", "shred", "unlink"):
        targets = _delete_targets(command)
    elif name == "find":
        targets, whole = _find_targets(command)
    elif name.startswith("mkfs"):
        return "catastrophic", "formats a device"
    elif name == "dd" and any(re.match(r"of=/dev/(?!null|zero|shm)", a) for a in command.argv):
        return "catastrophic", "overwrites a device"
    else:
        return None
    paths = [path for path in (context.resolve(t, command.scope) for t in targets) if path]
    risk = _worst(_path_risk(path, context, command.scope) for path in paths)
    if risk and not whole:
        if risk[1].startswith("deletes the project directory"):
            return None
        return "confirm", risk[1].replace("deletes", "deletes matching files in", 1)
    return risk


def _git_risk(command, context):
    args, directory = command.argv[1:], context.cwd(command.scope)
    while args and args[0].startswith("-"):
        if args[0] == "-C" and len(args) > 1:
            directory = context.resolve(args[1], command.scope) or directory
        args = args[2 if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else 1:]
    if not args or (directory and disposable(directory, context.home)):
        return None
    action, rest = args[0], args[1:]
    short = "".join(a[1:] for a in rest if re.fullmatch(r"-[A-Za-z]+", a))
    if action == "reset" and "--hard" in rest:
        return "confirm", "git reset --hard discards uncommitted work"
    if action == "clean" and ("f" in short or "--force" in rest) and "n" not in short and "--dry-run" not in rest:
        return "confirm", "git clean deletes untracked files"
    if action == "checkout" and ("--" in rest or "." in rest or "f" in short or "--force" in rest):
        return "confirm", "git checkout overwrites uncommitted changes"
    staged_only = ("--staged" in rest or "S" in short) and not ("--worktree" in rest or "W" in short)
    if action == "restore" and rest and not staged_only:
        return "confirm", "git restore overwrites uncommitted changes"
    return None


def _sql_risk(command):
    """A client is recognised behind `docker exec`, `kubectl exec` or `docker compose exec` as well."""
    names = [word.rsplit("/", 1)[-1] for word in command.argv]
    if names[:1] == ["dropdb"]:
        return "confirm", "dropdb deletes a database"
    first = 0 if names[0] in SQL_CLIENTS else next(
        (i for i, name in enumerate(names) if name in SQL_CLIENTS), None) \
        if names[0] in ("docker", "podman", "kubectl", "docker-compose") else None
    if first is None:
        return None
    words = command.argv[first + 1:]
    texts = [re.sub(r"^(?:-[ce]|--(?:command|execute)=)", "", word) for word in words]
    for text in [*texts, command.stdin]:
        match = SQL_DESTROY.search(SQL_NOISE.sub(" ", text))
        if match:
            return "confirm", f"SQL {' '.join(match[1].split()[:2]).upper()} removes stored data"
    return None


def _remote_risk(command, context):
    """`ssh host '<command>'`: only its catastrophic deletes and SQL count, because its project is unknown here."""
    words = shell_commands.skip_options(command.argv[1:], {"-p", "-i", "-l", "-o", "-F", "-J", "-L", "-R", "-D"})
    remote = classify(" ".join(words[1:]), "/remote", context.home)
    return next((risk for risk in remote if risk[0] == "catastrophic" or risk[1].startswith("SQL")), None)


def classify(text, cwd, home=None):
    """Destructive commands in `text`, as (tier, description), in reading order."""
    context, risks = Context(cwd, home or Path.home()), []
    for command in shell_commands.parse(text):
        if context.track(command):
            continue
        name = shell_commands.program(command)
        if name == "ssh":
            risk = _remote_risk(command, context)
        elif name == "git":
            risk = _git_risk(command, context)
        else:
            risk = _delete_risk(command, context) or _sql_risk(command)
        if risk and risk not in risks:
            risks.append(risk)
    return risks
