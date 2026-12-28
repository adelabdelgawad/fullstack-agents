"""Whole-project compile checks that would miss an edit a gate refused and nobody has made since."""
import os
import re
import tempfile
from pathlib import Path

import command_risk
import shell_commands
import test_scope

DROPPED = "FSA_EDIT_DROPPED"
SOURCES = {"rust": {".rs", ".toml", ".sql"}, "javascript": {".ts", ".tsx", ".js", ".jsx", ".mjs", ".mts", ".json", ".css"},
           "python": {".py", ".pyi"}}
CARGO_CHECKS = {"check", "c", "clippy", "build", "b"}
PACKAGE_CHECKS = re.compile(r"^(build|check|lint|type-?check|types)$")
INFORMATIONAL = {"--help", "-h", "--version", "-V", "--showConfig", "--print-config"}
FOLDER_OPTIONS = {"-C", "--dir", "--prefix", "--cwd"}
VALUED = {"-c", "--config", "--config-file", "--ext", "--rule", "-f", "--format", "-o", "--output-file", "--max-warnings",
          "--cache-location", "--cache-strategy", "--ignore-pattern", "--ignore-path", "--parser", "--plugin", "--env",
          "--global", "--python-version", "--pythonversion", "--python-executable", "--cache-dir", "--level"}


def _checked_language(argv):
    """The language whose whole project this simple command compiles, or None."""
    if not argv or INFORMATIONAL & set(argv):
        return None
    name, args = argv[0].rsplit("/", 1)[-1], argv[1:]
    if name in ("npx", "bunx", "pnpx", "node", *shell_commands.SHELLS):
        return _checked_language(shell_commands.skip_options(args, {"-p", "--package"}))
    if name in ("npm", "pnpm", "yarn", "bun"):
        return _package_language(args)
    if name in ("cargo", "agent-cargo.sh"):
        subcommand = test_scope.cargo_subcommand(args[1:] if name == "agent-cargo.sh" else args)[:1]
        return "rust" if CARGO_CHECKS & set(subcommand) else None
    if name in ("tsc", "vue-tsc"):
        return None if "-v" in args or _names_typescript_files(args) else "javascript"
    if name in ("next", "eslint"):
        return "javascript" if args[:1] == ["build"] or (name == "eslint" and _whole(args)) else None
    return "python" if name in ("mypy", "pyright") and not _names_python_files(args) else None


def _positional(args):
    return [arg for before, arg in zip(["", *args], args) if not arg.startswith("-") and before not in VALUED]


def _whole(args):
    paths = _positional(args)
    return not paths or bool({".", "./"} & set(paths))


def _names_typescript_files(args):
    project = {"-p", "--project", "-b", "--build"} & {arg.split("=", 1)[0] for arg in args}
    return not project and any(re.search(r"\.[cm]?[jt]sx?$", arg) for arg in _positional(args))


def _names_python_files(args):
    paths = _positional(args)
    return bool(paths) and all(path.endswith((".py", ".pyi")) for path in paths)


def _package_language(args):
    args = shell_commands.skip_options(args, test_scope.PACKAGE_VALUES)
    if args[:1] in (["exec"], ["dlx"], ["x"]):
        return _checked_language(args[1:])
    if args[:1] in (["run"], ["run-script"]):
        args = args[1:]
    if args and PACKAGE_CHECKS.match(args[0]):
        return "javascript"
    return _checked_language(args) if args[:1] in (["tsc"], ["next"], ["eslint"]) else None


def _folder(command, context):
    """The directory whose project `command` checks."""
    argv = command.argv[:command.argv.index("--")] if "--" in command.argv else command.argv
    if shell_commands.program(command) == "agent-cargo.sh" and "/" in argv[0]:
        script = context.resolve(argv[0], command.scope)
        return script.parent if script else context.start
    for index, arg in enumerate(argv):
        option, _, value = arg.partition("=")
        if option in FOLDER_OPTIONS or option == "--manifest-path":
            value = value or next(iter(argv[index + 1:]), ".")
            path = context.resolve(value, command.scope) or context.start
            return path.parent if option == "--manifest-path" else path
    return context.cwd(command.scope) or context.start


def _same_project(path, folder):
    owner = command_risk.repository(folder)
    return command_risk.repository(path.parent) == owner if owner else path.is_relative_to(folder)


def _record(session):
    base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "fullstack-agents-state"
    return base / f"refused-edits-{re.sub(r'[^A-Za-z0-9_-]', '', session)}"


def unresolved(session):
    """Files whose refused edit was not followed by any change of the file."""
    try:
        lines = _record(session).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    refused = dict(reversed(line.split("\t", 1)) for line in lines if "\t" in line)
    return [Path(path) for path, at in refused.items() if not _changed_since(path, at)]


def _changed_since(path, at):
    try:
        return os.stat(path).st_mtime > float(at)
    except (OSError, ValueError):
        return False


def refusal(text, session, cwd):
    """Why `text` may not run yet, or None."""
    files = unresolved(session) if session else []
    if not files:
        return None
    context = command_risk.Context(cwd, Path.home())
    for command in shell_commands.parse(text):
        if context.track(command) or command.assigns.get(DROPPED) == "1":
            continue
        language = _checked_language(command.argv)
        if not language:
            continue
        folder = _folder(command, context)
        open_files = [f for f in files if f.suffix in SOURCES[language] and _same_project(f, folder)]
        if open_files:
            shown = "\n".join(f"  {path}" for path in open_files[:5])
            return (f"[fullstack-agents] BLOCKED: `{' '.join(command.argv)[:120]}` checks the whole project, but a gate refused "
                    f"an edit that is still missing:\n{shown}\nMake that edit first (load the skill the gate named), finish the "
                    "other edits, then run the check once.\n"
                    f"If the change no longer needs that edit, prefix the check with {DROPPED}=1.")
    return None
