"""Whole-project compile checks that would miss an edit a gate refused and nobody has made since."""
import os
import re
import tempfile
from pathlib import Path

import shell_commands

DROPPED = "FSA_EDIT_DROPPED"
SOURCES = {"rust": {".rs", ".toml", ".sql"}, "javascript": {".ts", ".tsx", ".js", ".jsx", ".mjs", ".mts", ".json", ".css"},
           "python": {".py", ".pyi"}}
CARGO_CHECKS = {"check", "c", "clippy", "build", "b"}
PACKAGE_CHECKS = re.compile(r"^(build|check|lint|type-?check|types)$")
INFORMATIONAL = {"--help", "-h", "--version", "-v", "-V", "--showConfig"}


def _checked_language(argv):
    """The language whose whole project this simple command compiles, or None."""
    if not argv or INFORMATIONAL & set(argv):
        return None
    name, args = argv[0].rsplit("/", 1)[-1], argv[1:]
    if name in ("npx", "bunx", "pnpx", "node", *shell_commands.SHELLS):
        return _checked_language(shell_commands.skip_options(args, {"-p", "--package"}))
    if name in ("tsc", "vue-tsc") or (name == "next" and args[:1] == ["build"]):
        return "javascript"
    if name in ("npm", "pnpm", "yarn", "bun"):
        return _package_language(args)
    if name in ("cargo", "agent-cargo.sh"):
        return "rust" if CARGO_CHECKS & set(args[:3]) else None
    return "python" if name in ("mypy", "pyright") else None


def _package_language(args):
    args = shell_commands.skip_options(args, {"--filter", "-F", "-C", "--dir", "--prefix", "--cwd", "--workspace"})
    if args[:1] in (["exec"], ["dlx"], ["x"]):
        return _checked_language(args[1:])
    if args[:1] in (["run"], ["run-script"]):
        args = args[1:]
    if args and PACKAGE_CHECKS.match(args[0]):
        return "javascript"
    return _checked_language(args) if args[:1] in (["tsc"], ["next"]) else None


def _record(session):
    base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "fullstack-agents-state"
    return base / f"refused-edits-{re.sub(r'[^A-Za-z0-9_-]', '', session)}"


def unresolved(session, root):
    """Files under `root` whose refused edit was not followed by any change of the file."""
    try:
        lines = _record(session).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    refused = dict(reversed(line.split("\t", 1)) for line in lines if "\t" in line)
    return [path for path, at in refused.items() if Path(path).is_relative_to(root) and not _changed_since(path, at)]


def _changed_since(path, at):
    try:
        return os.stat(path).st_mtime > float(at)
    except (OSError, ValueError):
        return False


def refusal(text, session, root):
    """Why `text` may not run yet, or None."""
    files = unresolved(session, root) if session else []
    if not files:
        return None
    for command in shell_commands.parse(text):
        language = _checked_language(command.argv)
        open_files = [f for f in files if language and Path(f).suffix in SOURCES[language]]
        if open_files and command.assigns.get(DROPPED) != "1":
            shown = "\n".join(f"  {path}" for path in open_files[:5])
            return (f"[fullstack-agents] BLOCKED: `{' '.join(command.argv)[:120]}` checks the whole project, but a gate refused "
                    f"an edit that is still missing:\n{shown}\nMake that edit first (load the skill the gate named), finish the "
                    "other edits, then run the check once.\n"
                    f"If the change no longer needs that edit, prefix the check with {DROPPED}=1.")
    return None
