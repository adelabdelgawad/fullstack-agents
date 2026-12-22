"""Per-host CTO role choices. A selection travels with one request, never a session setting."""
import json
import os
import shlex
import tempfile
from pathlib import Path

if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_config
import cto_session

TASKS = ("architecture", "implementation", "debugging", "investigation", "decision", "review")


def catalog():
    choices = agent_config.model_choices()
    return [f"{engine}/{slug}" for engine in ("claude", "codex") for slug in choices[engine]
            if agent_config.MODEL_RE.fullmatch(slug)]


def resolve(key, choices=None):
    if key not in (catalog() if choices is None else choices):
        raise ValueError("Unknown CTO model")
    return key.split("/", 1)


def defaults(choices):
    codex = next(m for m in choices if m.startswith("codex/"))
    opus, sonnet = "claude/claude-opus-5-6", "claude/claude-sonnet-5-6"
    return {task: {"primary": primary, "reviewer": reviewer} for task, primary, reviewer in (
        ("architecture", opus, codex), ("implementation", codex, opus), ("debugging", codex, opus),
        ("investigation", sonnet, ""), ("decision", codex, opus), ("review", opus, ""))}


def check(rule, choices):
    if not isinstance(rule, dict) or set(rule) != {"primary", "reviewer"}:
        raise ValueError("Expected primary and reviewer")
    resolve(rule["primary"], choices)
    if rule["reviewer"] != "":
        resolve(rule["reviewer"], choices)
    if rule["primary"] == rule["reviewer"]:
        raise ValueError("Choose a different reviewer")
    return rule


def path():
    return cto_session.cto_dir() / "model-routing.json"


def settings():
    choices = catalog()
    base = defaults(choices)
    longest = sorted(choices, key=len, reverse=True)
    sample = {"task": max(TASKS, key=len), "rule": {"primary": longest[0], "reviewer": longest[1]}}
    limit = 8000 - len(annotate("", sample, choices))
    try:
        rules = json.loads(path().read_text())
        if not isinstance(rules, dict) or set(rules) != set(TASKS):
            raise ValueError("Invalid rules")
        for rule in rules.values():
            check(rule, choices)
    except FileNotFoundError:
        rules = base
    except ValueError:
        return dict(choices=choices, defaults=base, maxText=limit, rules=None)
    return dict(choices=choices, defaults=base, maxText=limit, rules=rules)


def save(rules):
    if not isinstance(rules, dict) or set(rules) != set(TASKS):
        raise ValueError("Expected all CTO task types")
    choices = catalog()
    for rule in rules.values():
        check(rule, choices)
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, delete=False) as tmp:
        json.dump(rules, tmp)
    os.replace(tmp.name, target)
    return settings()


def annotate(text, selection, choices=None):
    """Append routing instructions after the request so its opening and scope stay intact."""
    if not isinstance(selection, dict) or selection.get("task") not in TASKS:
        raise ValueError("Unknown task")
    rule = check(selection.get("rule"), choices or catalog())
    primary, reviewer = rule["primary"], rule["reviewer"]
    helper = shlex.quote(str(Path(__file__).resolve().parents[1] / "fsa-cto-model"))
    note = (f"\n\n[CTO models · {selection['task']}] Use {primary} for this task. "
            f"For analysis, pipe relevant nonsecret context to {helper} advise {primary}. "
            f"For implementation, have the receiving lead run {helper} implement {primary} <brief-file> "
            "in place of its normal implementer command. CTO stays read-only. "
            "Respect project restrictions and approval gates. Report conflicts or failures instead of silently substituting.")
    if reviewer:
        note += (f" Before closing, pipe the result and relevant nonsecret evidence to {helper} advise {reviewer} "
                 "for an independent review. Report its findings separately.")
    return text + note


if __name__ == "__main__":
    try:
        resolve(sys.argv[1])
    except ValueError as exc:
        sys.exit(str(exc))
