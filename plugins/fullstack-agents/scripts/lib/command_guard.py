"""PreToolUse(Bash): refuse whole-suite test runs and checks that miss a refused edit, and report destructive commands, with one parse of the project conf."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import command_risk
import open_edits
import team_conf
import test_scope


def _project(cwd):
    path = Path(cwd)
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), path)


def _describe(risks):
    catastrophic = any(tier == "catastrophic" for tier, _ in risks)
    lead = "Destructive command" if not catastrophic else "DANGEROUS command"
    return f"[fullstack-agents] {lead}: " + "; ".join(what for _, what in risks[:5]) + "."


def decide(command, cwd, session=""):
    """(exit code, text): 2 refuses with a reason, 0 with text adds a warning to the session."""
    root = _project(cwd)
    refusal = test_scope.refusal(command, root) or open_edits.refusal(command, session, root)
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
