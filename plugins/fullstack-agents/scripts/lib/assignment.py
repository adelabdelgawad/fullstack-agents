#!/usr/bin/env python3
"""Whether the agent making this call was assigned a protected path: its parent's brief lists the path under ALLOWED_PATHS.

The evidence is what the parent sent, never what the agent says about itself: T3's message record for a delegated thread, the first
transcript line for an in-process subagent. A lead is nobody's worker. Anything missing or unreadable is no assignment.
CLI for the shell hook: `assignment.py ROOT TARGET < hook.json`, exit 0 when assigned."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resource_t3
import task_brief

# One path with an optional note behind it: "- services/a.rs (new)". A trailing "/" claims the directory.
ENTRY = re.compile(r"(?:[-*]\s+)?(?:`([^`]+)`|([^\s`]+))(?:\s+\(.*\))?")


def _allowed(brief):
    """The entries of a brief's ALLOWED_PATHS, or None when it has no such block."""
    values = task_brief.list_tag(brief, "ALLOWED_PATHS")
    if values is None:
        return None
    entries = (ENTRY.fullmatch(part.strip()) for value in values for part in value.split(","))
    return [entry[1] or entry[2] for entry in entries if entry]


def _latest(briefs):
    """The newest list counts: a parent may widen or narrow the work later."""
    return next((found for found in map(_allowed, briefs) if found is not None), [])


def _native_brief(hook):
    """What an in-process subagent was told. One started by another subagent has no provable assignment."""
    agent, transcript = str(hook["agent_id"]), str(hook.get("transcript_path") or "")
    if not re.fullmatch(r"[\w-]+", agent) or not transcript.endswith(".jsonl"):
        return ""
    record = f"{transcript[:-6]}/subagents/agent-{agent}"
    if json.loads(Path(f"{record}.meta.json").read_text()).get("spawnDepth") != 1:
        return ""
    with open(f"{record}.jsonl", encoding="utf-8") as stream:
        first = json.loads(stream.readline())
    if first.get("type") != "user":
        return ""
    content = first["message"]["content"]
    return content if isinstance(content, str) else "\n".join(part.get("text", "") for part in content)


def _assignments(hook):
    """One list per delegation between the lead and this agent, [] for the lead itself. None when a link cannot be read."""
    lists, thread = [], os.environ.get("T3CODE_THREAD_ID")
    if hook.get("agent_id"):
        lists.append(_latest([_native_brief(hook)]))
    while thread:
        delegation = resource_t3.delegation(thread)
        if delegation is None:
            return None
        thread, briefs = delegation
        if thread:
            lists.append(_latest(briefs))
    return lists


def _covers(entries, target, root, own):
    """Whether one entry names `target`. Relative entries mean the agent's own checkout; the whole repository is no assignment."""
    for entry in entries:
        if not os.path.isabs(entry) and not own:
            continue
        path = os.path.relpath(os.path.join(root, entry), root)
        if path == "." or path.startswith(".."):
            continue
        path = os.path.join(root, path)
        if target == path or entry.endswith("/") and target.startswith(path + "/"):
            return True
    return False


def allows(hook, root, target):
    """True when every delegation from the lead down to this agent lists `target`, a file in the checkout `root`."""
    try:
        root, target = os.path.realpath(root), os.path.realpath(target)
        cwd = os.path.realpath(hook.get("cwd") or os.getcwd())
        own = next((str(path) for path in (Path(cwd), *Path(cwd).parents) if (path / ".git").exists()), "") == root
        lists = _assignments(hook)
        return bool(lists) and all(_covers(entries, target, root, own) for entries in lists)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


if __name__ == "__main__":
    sys.exit(0 if allows(json.load(sys.stdin), *sys.argv[1:3]) else 1)
