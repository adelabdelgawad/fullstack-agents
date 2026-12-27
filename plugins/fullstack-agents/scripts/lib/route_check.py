"""Compare a T3 delegation with the FSA routing table: `gate` before the call, `audit` after the run."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import t3_routing

ROUTE_LINE = re.compile(r"^ROUTE:[ \t]*(\S*)", re.MULTILINE)
OVERRIDE_LINE = re.compile(r"^OWNER OVERRIDE:[ \t]*\S.*$", re.MULTILINE)


def requested(target):
    """(model, effort) named by a delegate_task target; None for a part it leaves to inheritance."""
    target = target if isinstance(target, dict) else {}
    options = target.get("options")
    options = options if isinstance(options, dict) else {}
    return target.get("model"), options.get("reasoningEffort") or options.get("effort")


def expected(task, rows):
    return requested(t3_routing.target(task, rows[task][0])["target"])


def candidates(tool_input):
    """The routing rows this delegation may use; empty when neither the brief nor the role names one."""
    if line := ROUTE_LINE.search(tool_input.get("task") or ""):
        if line[1] not in t3_routing.ROUTES:
            raise ValueError(f"Unknown ROUTE `{line[1]}`. Use one of: {', '.join(t3_routing.ROUTES)}.")
        return [line[1]]
    role = tool_input.get("role")
    return [task for task, (_, _, routed) in t3_routing.ROUTES.items() if routed == role]


def gate(payload):
    """(refusal, note) for one delegate_task call."""
    tool_input = payload.get("tool_input") or {}
    if OVERRIDE_LINE.search(tool_input.get("task") or ""):
        return "", "Routing check: allowed by the OWNER OVERRIDE line in the brief. It must quote the owner's own words."
    tasks = candidates(tool_input)
    if not tasks:
        return "", "Routing check: not checked, the brief has no `ROUTE: <task>` line and the call names no role."
    rows = t3_routing.effective(payload.get("cwd") or os.getcwd())
    allowed = {task: expected(task, rows) for task in tasks}
    asked = requested(tool_input.get("target"))
    if asked in allowed.values():
        return "", ""
    routes = "; ".join(f"{task}: {model} at {effort} effort" for task, (model, effort) in allowed.items())
    return (f"[fullstack-agents] BLOCKED: this delegation asks for {asked[0] or 'an inherited model'} at "
            f"{asked[1] or 'an inherited'} effort, but the routing table gives {routes}. Use `t3_routing.py checked-target "
            "<task>` for the target. Only the owner's explicit choice may differ: quote it in an `OWNER OVERRIDE:` line."), ""


def transcript_models(path):
    """Models a provider reported for its own turns, from a Claude or Codex transcript."""
    found = set()
    with open(path, encoding="utf-8") as lines:
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type") == "assistant":
                found.add((row.get("message") or {}).get("model"))
            elif row.get("type") == "turn_context":
                found.add((row.get("payload") or {}).get("model"))
    return found - {None, "<synthetic>"}


def audit(record, cwd):
    """(Markdown table, agreement) of the route, the requested target and the provider-reported model."""
    task = record["task"]
    if task not in t3_routing.ROUTES:
        raise ValueError(f"Unknown task {task}")
    route = expected(task, t3_routing.effective(cwd))
    asked = requested(record.get("requested"))
    reported = {record["reported"]} if record.get("reported") else transcript_models(record["transcript"])
    agrees = reported == {asked[0]} and (asked == route or bool(record.get("override")))
    cells = [task, " ".join(route), " ".join(part or "inherited" for part in asked),
             ", ".join(sorted(reported)) or "none found", "yes" if agrees else "NO"]
    return ("| Task | Route | Requested | Reported model | Agrees |\n|---|---|---|---|---|\n| "
            + " | ".join(cells) + " |"), agrees


def main(args):
    if args not in (["gate"], ["audit"]):
        raise ValueError("Use gate or audit with JSON on stdin")
    payload = json.load(sys.stdin)
    if args == ["audit"]:
        table, agrees = audit(payload, os.getcwd())
        print(table)
        return 0 if agrees else 1
    refusal, note = gate(payload)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    if note:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"route_check: {error}", file=sys.stderr)
        sys.exit(2)
