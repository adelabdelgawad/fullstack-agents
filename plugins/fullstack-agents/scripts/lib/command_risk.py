"""Which commands destroy data: ('catastrophic' | 'confirm', what) for each destructive simple command."""
import os
import re
import tempfile
from pathlib import Path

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
FIND_UNFILTERED = {"-delete", "-depth", "-xdev", "-mount"}


class Context:
    """The working directory (None once a `cd` hides it) and variables as the command line changes them, per subshell."""

    def __init__(self, cwd, home):
        self.home, self.start = Path(home), Path(cwd)
        self.cwds, self.variables, self.before = {(): self.start}, {"HOME": str(home)}, {}
        self.shells = {(): self.variables}

    @staticmethod
    def shell(scope):
        """The scope whose shell runs a command: `eval` has none of its own."""
        while scope and str(scope[-1]).startswith(shell_commands.SAME_SHELL):
            scope = scope[:-1]
        return scope

    def enter(self, scope):
        """Use the variables of the shell a command runs in: what a subshell or `sh -c` sets is gone when it ends."""
        outer = scope = self.shell(scope)
        while outer not in self.shells:
            outer = outer[:-1]
        if outer != scope:
            self.shells[scope] = dict(self.shells[outer])
        self.variables = self.shells[scope]

    def cwd(self, scope):
        scope = self.shell(scope)
        while scope not in self.cwds:
            scope = scope[:-1]
        return self.cwds[scope]

    def change(self, command):
        back, here = "-" in command.argv[1:] or shell_commands.program(command) == "popd", self.cwd(command.scope)
        target = next((a for a in command.argv[1:] if not a.startswith("-")), "~")
        scope = self.shell(command.scope)
        self.cwds[scope] = self.before.get(scope) if back else self.resolve(target, scope)
        self.before[scope] = here

    def track(self, command):
        """Apply an assignment, export or directory change; False when `command` is none of these."""
        self.enter(command.scope)
        name = shell_commands.program(command)
        if not name or name == "export":
            pairs = [m.groups() for m in map(shell_commands.ASSIGNMENT.match, command.argv[1:]) if m]
            self.assign({**command.assigns, **dict(pairs)})
        elif name in ("cd", "pushd", "popd"):
            self.change(command)
        else:
            return False
        return True

    def assign(self, pairs):
        for name, value in pairs.items():
            self.variables[name] = self._expand(value, self.variables)

    @staticmethod
    def _expand(text, variables):
        return re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: variables.get(m[1] or m[2], m[0]), text)

    def resolve(self, raw, scope):
        """Absolute path of `raw`, or None when it depends on a value only the shell knows."""
        cwd = self.cwd(scope)
        variables = {**self.variables, "PWD": str(cwd) if cwd else "$PWD"}
        text = self._expand(raw, variables)
        if "$" in text or "`" in text:
            return None
        if text == "~" or text.startswith("~/"):
            text = str(self.home) + text[1:]
        text = re.sub(r"(?:/|^)(?:\*|\.\*|\.\[!\.\]\*|\{\*,\.\*\})$", "/." if text.startswith("/") else ".", text)
        if cwd is None and not text.startswith("/"):
            return None
        return Path(os.path.normpath((cwd or self.start) / text))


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
