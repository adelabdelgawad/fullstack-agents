"""PreToolUse(Bash): refuse shell writes to protected paths, whole-suite test runs and checks that miss a refused edit,
and report destructive commands."""
import json
import os
import re
import sys
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignment
import command_risk
import hook_health
import open_edits
import resource_hooks
import shell_commands
import team_conf
import test_scope


def _project(cwd):
    path = Path(cwd)
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), path)


def _sed_files(args):
    """The files `sed` rewrites: none without an in-place flag, and never its script or `-f` file."""
    plain, inplace, scripted, rest = [], False, False, iter(args)
    for arg in rest:
        if arg.startswith("--") and len(arg) > 2:  # GNU sed accepts any unambiguous prefix of a long option
            name = arg.split("=", 1)[0]
            inplace = inplace or "--in-place".startswith(name)
            if "--expression".startswith(name) or "--file".startswith(name):
                scripted = True
                if "=" not in arg:
                    next(rest, None)
        elif arg.startswith("-") and len(arg) > 1:
            for position, flag in enumerate(arg[1:], 1):
                if flag == "i":
                    inplace = True
                elif flag in "ef":
                    scripted = True
                    if position == len(arg) - 1:
                        next(rest, None)
                if flag in "ief":
                    break
        else:
            plain.append(arg)
    if not inplace:
        return []
    return plain if scripted else plain[1:]


def _written(command):
    """Files a simple command writes through a redirect, `tee` or in-place `sed`."""
    name, args = shell_commands.program(command), command.argv[1:]
    if name == "tee":
        return command.redirects + [a for a in args if not a.startswith("-")]
    if name == "sed":
        return command.redirects + _sed_files(args)
    return command.redirects


def _exempt():
    """A dispatched worker is the implementer; the other names are the user's own overrides."""
    if os.environ.get("FSA_IMPLEMENTER_RUN") or os.environ.get("FSA_ROLE") == "worker":
        return True
    return any(os.environ.get(n) == "1" for n in ("FSA_SKIP_EDIT_BUDGET", "FSA_SKIP_WRITE_GUARD", "KC_CODEX_GATE_OFF"))


def protected_refusal(command, cwd, root, hook=None):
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
            path = re.sub(r"\$(PWD\b|\{(?:OLD)?PWD\})", lambda _: str(cwd), target) if target in part.live_pwd else target
            relative = os.path.relpath(os.path.join(cwd, path), root)
            if relative == ".." or relative.startswith("../"):
                continue
            if any(fnmatchcase(relative, glob) for glob in globs) and not assignment.allows(
                    {**(hook or {}), "cwd": str(cwd)}, root, os.path.join(cwd, path)):
                return (f"[fullstack-agents] BLOCKED: shell write to protected path {target}. Brief an implementer: its task must "
                        "list this path under ALLOWED_PATHS. "
                        "(Override only when the user says so: FSA_SKIP_EDIT_BUDGET=1)")
    return ""


def _describe(risks):
    catastrophic = any(tier == "catastrophic" for tier, _ in risks)
    lead = "Destructive command" if not catastrophic else "DANGEROUS command"
    return f"[fullstack-agents] {lead}: " + "; ".join(what for _, what in risks[:5]) + "."


def decide(command, cwd, session="", hook=None):
    """(exit code, text): 2 refuses with a reason, 0 with text adds a warning to the session."""
    root = _project(cwd)
    refusal = protected_refusal(command, cwd, root, hook) or test_scope.refusal(command, root) or open_edits.refusal(command, session, cwd)
    if refusal:
        return 2, refusal
    mode = team_conf.setting(root, "destructive_guard", "warn")
    risks = command_risk.classify(command, cwd) if mode != "off" else []
    if risks and mode == "block" and os.environ.get("FSA_ALLOW_DESTRUCTIVE") != "1":
        return 2, _describe(risks) + (" BLOCKED (destructive_guard=block). Ask the user, naming what is lost; only after "
                                      "their yes, they set FSA_ALLOW_DESTRUCTIVE=1 or run it themselves.")
    refusal, note = resource_hooks.before_command(
        {**(hook or {}), "tool_input": {"command": command}, "cwd": str(cwd), "session_id": session})
    if refusal:
        return 2, refusal
    if risks:
        note = "\n".join(filter(None, [_describe(risks) + (
            " It was not stopped. If the user did not ask for exactly this, tell them now what was removed and whether it can be "
            "recovered."), note]))
    return 0, note


def main():
    version, command = hook_health.own_version(), ""
    try:
        hook = json.load(sys.stdin)
        command = hook["tool_input"]["command"]
        code, text = decide(command, hook.get("cwd") or os.getcwd(), hook.get("session_id") or "", hook)
    except Exception as error:  # whatever broke, a removal must not slip through unchecked
        hook_health.heartbeat("claude", "PreToolUse", version, hook_health.describe(error))
        print(f"command_guard: not checked: {error}", file=sys.stderr)
        if not command_risk.REMOVAL_HINT.search(str(command)):
            return 0
        print("BLOCKED: the check failed, so this removal cannot be verified. Tell the user.", file=sys.stderr)
        return 2
    hook_health.heartbeat("claude", "PreToolUse", version, resource_hooks.trouble())
    if code:
        print(text, file=sys.stderr)
    elif text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}}))
    return code


if __name__ == "__main__":
    sys.exit(main())
