"""Compare a T3 delegation with the FSA routing table: `gate` and `native` before the call, `audit` after the run."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slash_commands
import t3_routing

ROUTE_LINE = re.compile(r"^ROUTE:[ \t]*(\S*)", re.MULTILINE)
OVERRIDE_LINE = re.compile(r"^OWNER OVERRIDE:[ \t]*\S.*$", re.MULTILINE)


OVERRIDE_NOTE = ("Routing check: allowed by the OWNER OVERRIDE line in the brief. "
                 "It must quote the owner's own words.")


def requested(target):
    """(model, effort) named by a delegate_task target; None for a part it leaves to inheritance."""
    target = target if isinstance(target, dict) else {}
    options = target.get("options")
    options = options if isinstance(options, dict) else {}
    return target.get("model"), options.get("reasoningEffort") or options.get("effort")


def expected(task, rows):
    return requested(t3_routing.target(task, rows[task][0])["target"])


def candidates(brief, role=None):
    """The routing rows this delegation may use: its ROUTE line, else the rows of its role, else the whole table."""
    if line := ROUTE_LINE.search(brief):
        if line[1] not in t3_routing.ROUTES:
            raise ValueError(f"Unknown ROUTE `{line[1]}`. Use one of: {', '.join(t3_routing.ROUTES)}.")
        routed = t3_routing.ROUTES[line[1]][2]
        if role and role != routed:
            raise ValueError(f"ROUTE `{line[1]}` belongs to role `{routed}`, but the call names role `{role}`.")
        return [line[1]]
    return [task for task, (_, _, routed) in t3_routing.ROUTES.items() if role in (None, "", routed)]


def gate(payload):
    """(refusal, note) for one delegate_task call."""
    tool_input = payload.get("tool_input") or {}
    brief = tool_input.get("task") or ""
    if OVERRIDE_LINE.search(brief):
        return "", OVERRIDE_NOTE
    tasks = candidates(brief, tool_input.get("role"))
    if not tasks:
        return "", f"Routing check: not checked, role `{tool_input.get('role')}` has no row in the routing table."
    rows = t3_routing.effective(payload.get("cwd") or os.getcwd())
    allowed = {task: expected(task, rows) for task in tasks}
    asked = requested(tool_input.get("target"))
    if asked in allowed.values():
        return "", ""
    routes = "; ".join(f"{task}: {model} at {effort} effort" for task, (model, effort) in allowed.items())
    return (f"[fullstack-agents] BLOCKED: this delegation asks for {asked[0] or 'an inherited model'} at "
            f"{asked[1] or 'an inherited'} effort, but the routing table gives {routes}. Use `t3_routing.py checked-target "
            "<task>` for the target. Only the owner's explicit choice may differ: quote it in an `OWNER OVERRIDE:` line."), ""


def declared_model(agent):
    """The model a bundled agent's own file names; empty when it names none or inherits."""
    prefix, _, name = agent.partition("fullstack-agents:")
    files = Path(__file__).resolve().parents[2].glob("agents/*/*.md")
    path = next((file for file in files if not prefix and file.stem == name), None)
    model = slash_commands._frontmatter(path, ("model",)).get("model", "") if path else ""
    return "" if model == "inherit" else model


def native(payload):
    """(refusal, note) for an in-process Agent call that may write: its model must be on the routing table."""
    tool_input = payload.get("tool_input") or {}
    brief, model, effort = (tool_input.get(key) or "" for key in ("prompt", "model", "effort"))
    if OVERRIDE_LINE.search(brief):
        return "", OVERRIDE_NOTE
    model = (model or declared_model(tool_input.get("subagent_type") or "")).removesuffix("[1m]")
    rows = t3_routing.effective(payload.get("cwd") or os.getcwd())
    allowed = {(alias, t3_routing.ROUTES[task][1]) for task in candidates(brief) for alias in [rows[task][0]]
               if t3_routing.MODELS[alias][0] == "claudeAgent"}
    alias = next((name for name, (_, slug) in t3_routing.MODELS.items() if model in (name, slug)), None)
    if tool_input.get("subagent_type") != "fork" and any(
            alias == name and effort in ("", level) for name, level in allowed):
        return "", ""
    choices = ", ".join(sorted(f"{name} at {level} effort" for name, level in allowed)) or "no in-process model"
    return (f"[fullstack-agents] BLOCKED: this in-process agent asks for {model or 'the inherited model'}, but the routing "
            f"table gives {choices}. Name one of those in `model`, or use `delegate_task` with `t3_routing.py checked-target "
            "<task>`. A fork always runs the lead's model. Only the owner's explicit choice may differ: quote it in an "
            "`OWNER OVERRIDE:` line."), ""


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
    if args not in (["gate"], ["native"], ["audit"]):
        raise ValueError("Use gate, native or audit with JSON on stdin")
    payload = json.load(sys.stdin)
    if args == ["audit"]:
        table, agrees = audit(payload, os.getcwd())
        print(table)
        return 0 if agrees else 1
    refusal, note = (native if args == ["native"] else gate)(payload)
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
