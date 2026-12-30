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
UNIT_LINE = re.compile(r"^UNIT:[ \t]*\S", re.MULTILINE)
REPORT_LINE = re.compile(r"^REPORT:[ \t]*`?(?:/|[A-Za-z]:[\\/])\S", re.MULTILINE)
OVERRIDE_NOTE = ("Routing check: allowed by the OWNER OVERRIDE line in the brief. "
                 "It must quote the owner's own words.")


def requested(target):
    """(model, effort) named by a delegate_task target; None for a part it leaves to inheritance."""
    target = target if isinstance(target, dict) else {}
    options = target.get("options")
    options = options if isinstance(options, dict) else {}
    return target.get("model"), options.get("reasoningEffort") or options.get("effort")


def expected(task, cwd):
    model, effort = t3_routing.effective(cwd)[task][0], t3_routing.efforts(cwd)[task]
    return requested(t3_routing.target(task, model, effort)["target"])


def routed_task(brief, role=None):
    """The routing row named by the brief's ROUTE line."""
    line = ROUTE_LINE.search(brief)
    if not line or line[1] not in t3_routing.ROUTES:
        problem = f"Unknown ROUTE `{line[1]}`." if line else "The brief has no `ROUTE:` line."
        raise ValueError(f"{problem} Classify the task as one of: {', '.join(t3_routing.ROUTES)}.")
    routed = t3_routing.ROUTES[line[1]][2]
    if role and role != routed:
        raise ValueError(f"ROUTE `{line[1]}` belongs to role `{routed}`, but the call names role `{role}`.")
    return line[1]


def require_lines(brief):
    """Every T3 brief names its unit and, except a plan, the file that takes the detailed evidence."""
    line = ROUTE_LINE.search(brief)
    needed = {"ROUTE": line, "UNIT": UNIT_LINE.search(brief),
              "REPORT": REPORT_LINE.search(brief) or (line and line[1] == "plan")}
    if missing := [name for name, found in needed.items() if not found]:
        raise ValueError(f"The brief lacks its {', '.join(missing)} line. Start it with:\n{t3_routing.BRIEF_LINES}\n"
                         f"Tasks: {', '.join(t3_routing.ROUTES)}.")


def gate(payload):
    """(refusal, note) for one delegate_task call."""
    tool_input = payload.get("tool_input") or {}
    brief = tool_input.get("task") or ""
    require_lines(brief)
    task = routed_task(brief, tool_input.get("role"))
    if OVERRIDE_LINE.search(brief):
        return "", OVERRIDE_NOTE
    model, effort = expected(task, payload.get("cwd") or os.getcwd())
    asked = requested(tool_input.get("target"))
    if asked == (model, effort):
        return "", ""
    return (f"[fullstack-agents] BLOCKED: this delegation asks for {asked[0] or 'an inherited model'} at "
            f"{asked[1] or 'an inherited'} effort, but the routing table gives {task}: {model} at {effort} effort. Use "
            f"`t3_routing.py checked-target {task}` for the target. Only the owner's explicit choice may differ: quote it "
            "in an `OWNER OVERRIDE:` line."), ""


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
    task = routed_task(brief)
    if OVERRIDE_LINE.search(brief):
        return "", OVERRIDE_NOTE
    model = (model or declared_model(tool_input.get("subagent_type") or "")).removesuffix("[1m]")
    cwd = payload.get("cwd") or os.getcwd()
    routed, level = t3_routing.effective(cwd)[task][0], t3_routing.efforts(cwd)[task]
    native_route = t3_routing.MODELS[routed][0] == "claudeAgent"
    alias = next((name for name, (_, slug) in t3_routing.MODELS.items() if model in (name, slug)), None)
    if tool_input.get("subagent_type") != "fork" and native_route and alias == routed and effort in ("", level):
        return "", ""
    choices = f"{routed} at {level} effort for {task}" + ("" if native_route else ", which does not run in-process")
    return (f"[fullstack-agents] BLOCKED: this in-process agent asks for {model or 'the inherited model'}, but the routing "
            f"table gives {choices}. Name that model, or use `delegate_task` with `t3_routing.py checked-target "
            f"{task}`. A fork always runs the lead's model. Only the owner's explicit choice may differ: quote it in an "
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
    route = expected(task, cwd)
    asked = requested(record.get("requested"))
    reported = {record["reported"]} if record.get("reported") else transcript_models(record["transcript"])
    agrees = reported == {asked[0]} and (bool(os.environ.get("T3CODE_THREAD_ID")) or
                                         asked == route or bool(record.get("override")))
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
    if os.environ.get("T3CODE_THREAD_ID"):
        return 0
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
