"""PreToolUse(Bash): refuse shell writes to protected paths, whole-suite test runs and checks that miss a refused edit,
and report destructive commands."""
import json
import os
import sys
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import command_risk
import open_edits
import shell_commands
import team_conf
import test_scope


def _project(cwd):
    path = Path(cwd)
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), path)


def _written(command):
    """Files a simple command writes through a redirect, `tee` or `sed -i`."""
    name, args = shell_commands.program(command), command.argv[1:]
    plain = [a for a in args if not a.startswith("-")]
    if name == "tee":
        return command.redirects + plain
    if name == "sed" and any(a.startswith(("-i", "--in-place")) for a in args):
        scripted = any(a in ("-e", "-f") for a in args)
        return command.redirects + (plain if scripted else plain[1:])
    return command.redirects


def _exempt():
    """A dispatched worker is the implementer; the other names are the user's own overrides."""
    if os.environ.get("FSA_IMPLEMENTER_RUN") or os.environ.get("FSA_ROLE") == "worker":
        return True
    return any(os.environ.get(n) == "1" for n in ("FSA_SKIP_EDIT_BUDGET", "FSA_SKIP_WRITE_GUARD", "KC_CODEX_GATE_OFF"))


def protected_refusal(command, cwd, root):
    """Why this command may not run because it writes a protected path, or ''. `cd` inside the command is not followed."""
    if _exempt():
        return ""
    try:
        globs = team_conf.get(root, "carve_outs") or []
    except team_conf.ConfError as error:
        return f"[fullstack-agents] BLOCKED: invalid .claude/fsa-team.conf: {error}"
    if not globs:
        return ""
    for part in shell_commands.parse(command):
        for target in _written(part):
            relative = os.path.relpath(os.path.join(cwd, target), root)
            if relative.startswith(".."):
                continue
            if any(fnmatchcase(name, glob) for glob in globs for name in (relative, target)):
                return (f"[fullstack-agents] BLOCKED: shell write to protected path {target}. Brief an implementer. "
                        "(Override only when the user says so: FSA_SKIP_EDIT_BUDGET=1)")
    return ""


def _describe(risks):
    catastrophic = any(tier == "catastrophic" for tier, _ in risks)
    lead = "Destructive command" if not catastrophic else "DANGEROUS command"
    return f"[fullstack-agents] {lead}: " + "; ".join(what for _, what in risks[:5]) + "."


def decide(command, cwd, session=""):
    """(exit code, text): 2 refuses with a reason, 0 with text adds a warning to the session."""
    root = _project(cwd)
    refusal = protected_refusal(command, cwd, root) or test_scope.refusal(command, root) or open_edits.refusal(command, session, cwd)
    if refusal:
        return 2, refusal
    mode = team_conf.setting(root, "destructive_guard", "warn")
    risks = command_risk.classify(command, cwd) if mode != "off" else []
    if not risks:
        return 0, ""
    if mode == "block" and os.environ.get("FSA_ALLOW_DESTRUCTIVE") != "1":
        return 2, _describe(risks) + (" BLOCKED (destructive_guard=block). Ask the user, naming what is lost; only after "
                                      "their yes, they set FSA_ALLOW_DESTRUCTIVE=1 or run it themselves.")
    return 0, _describe(risks) + (" It was not stopped. If the user did not ask for exactly this, tell them now what was "
                                  "removed and whether it can be recovered.")


def main():
    try:
        hook = json.load(sys.stdin)
        command = hook["tool_input"]["command"]
        code, text = decide(command, hook.get("cwd") or os.getcwd(), hook.get("session_id") or "")
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        print(f"command_guard: not checked: {error}", file=sys.stderr)
        return 0
    if code:
        print(text, file=sys.stderr)
    elif text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}}))
    return code


if __name__ == "__main__":
    sys.exit(main())
