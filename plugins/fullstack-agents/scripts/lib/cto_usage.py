"""`fsa-cto usage`: what the CTO session spends — tokens, cost, context fill, API rounds per user prompt and the
tools that make those rounds — read from its transcript, so the CTO's cost is checked without reading transcripts.

The cost of a CTO session is tool rounds times context size (almost every token is a cache read), so the rounds per
prompt and the tool mix are the numbers to watch."""
import json
import os
import re
from collections import Counter
from pathlib import Path

import cto_session
import usage

BASES = (os.environ.get("CLAUDE_CONFIG_DIR"), "~/.claude", "~/.claude-anthropic")
TOP_TOOLS = 6


def _bases():
    return [Path(base).expanduser() for base in dict.fromkeys(b for b in BASES if b)]


def transcript(session=None):
    """The session's transcript; with no session, this session when it is the CTO, else the newest CTO transcript."""
    if not session and os.environ.get("FSA_CTO") == "1":
        session = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
    if session:
        hits = [p for base in _bases() for p in base.glob(f"projects/*/{session}.jsonl")]
    else:
        folder = re.sub(r"[^A-Za-z0-9-]", "-", str(cto_session.cto_dir().resolve()))
        hits = [p for base in _bases() for p in (base / "projects" / folder).glob("*.jsonl")]
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None


def _is_prompt(entry):
    """A prompt the session received (typed, relayed or a notice), not a tool result or harness meta line."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    return any(isinstance(part, dict) and part.get("type") == "text" for part in content or [])


def _text(entry):
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return " ".join(part.get("text", "") for part in content or [] if isinstance(part, dict))


def rounds(path):
    """API calls, prompts, idle notices among them, and tool calls by name."""
    calls, tools, prompts, idle = set(), Counter(), 0, 0
    seen_tools = set()
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if _is_prompt(entry):
                prompts += 1
                idle += "idle notice" in _text(entry).lower()
                continue
            message = entry.get("message") or {}
            if entry.get("type") != "assistant" or entry.get("isSidechain"):
                continue
            calls.add(message.get("id") or entry.get("uuid"))
            for part in message.get("content") or []:
                if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("id") not in seen_tools:
                    seen_tools.add(part.get("id"))
                    tools[part.get("name") or "?"] += 1
    return {"api_calls": len(calls), "prompts": prompts, "idle_notices": idle,
            "rounds_per_prompt": round(len(calls) / prompts, 1) if prompts else None,
            "tools": dict(tools.most_common(TOP_TOOLS)), "tool_calls": sum(tools.values())}


def report(session=None):
    path = transcript(session)
    if not path:
        raise ValueError("no CTO transcript found (pass --session)")
    spent = usage.session_usage(path) or {}
    return {"session": path.stem, "model": spent.get("model"), "tokens": spent.get("tokens"),
            "cost": spent.get("total_cost"), "context": spent.get("context"), "fill": spent.get("fill"),
            "handoff_at": spent.get("handoff_at"), "compactions": spent.get("compactions"), **rounds(path)}
