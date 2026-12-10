"""Scope cards: one JSON card per session saying what it works on, so the CTO can route work to it.

See docs/CTO_ROUTER_DESIGN.md §4.2. A card lives in ~/.local/state/fullstack-agents/scopes/<session-id>.json
(FSA_SCOPES_DIR overrides). `fsa-task scope set` writes the session's own scope; the SessionStart/Stop hook
(`scope_cards.py hook`) refreshes the facts (repository, branch, ledger, open requests, last active) and, while no
scope was set, a draft scope built from the ledger title and request titles."""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run as a hook under `python3 -I`
import coordination_log  # noqa: E402
import request_inbox  # noqa: E402

SID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\Z")
STATES = ("active", "idle", "done", "archived")
OPEN_STATUSES = ("pending", "in_progress", "blocked", "verifying")
DRAFT_LIMIT = 300
NAME_TAIL_BYTES = 256 * 1024
NAME_KEYS = {"custom-title": "customTitle", "agent-name": "agentName"}


def scopes_dir():
    return Path(os.environ.get("FSA_SCOPES_DIR") or "~/.local/state/fullstack-agents/scopes").expanduser()


def _path(session_id):
    if not isinstance(session_id, str) or not SID.fullmatch(session_id):
        raise ValueError("Invalid session id for a scope card")
    return scopes_dir() / f"{session_id}.json"


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read(session_id):
    """The session's card, or None when it has none or it does not parse."""
    try:
        card = json.loads(_path(session_id).read_text())
    except (OSError, ValueError):
        return None
    return card if isinstance(card, dict) and card.get("session_id") == session_id else None


def write(card):
    """Write atomically, so a reader never sees half a card."""
    path = _path(card["session_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(dir=path.parent, prefix=".card-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(card, handle, ensure_ascii=False, indent=1)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    return card


def list_cards():
    folder = scopes_dir()
    cards = [read(path.stem) for path in sorted(folder.glob("*.json"))] if folder.is_dir() else []
    return sorted((c for c in cards if c), key=lambda c: c.get("last_active") or "", reverse=True)


def find(name_or_id):
    """A card by session id, else by its name (case ignored); None when nothing or several match."""
    if SID.fullmatch(name_or_id or "") and read(name_or_id):
        return read(name_or_id)
    named = [c for c in list_cards() if str(c.get("name", "")).lower() == str(name_or_id).lower()]
    return named[0] if len(named) == 1 else None


def draft_text(ledger_title, request_titles):
    """A one-line scope from what the session tracks: its ledger title, then its newest request titles."""
    parts = [ledger_title] if ledger_title else []
    titles = [t for t in request_titles if t and not t.startswith(("Request R", "Understanding request"))]
    if titles:
        parts.append("requests: " + "; ".join(reversed(titles[-3:])))
    text = " — ".join(parts)
    return text if len(text) <= DRAFT_LIMIT else text[:DRAFT_LIMIT - 1] + "…"


def draft(session_id, tracking, requests):
    """The in-memory draft card for a session with no card: scope text from its ledger and requests."""
    tracking = tracking or {}
    ledger_title = "" if tracking.get("format") == "requests" else str(tracking.get("title") or "")
    items = (requests or {}).get("items") or (tracking.get("items") if tracking.get("format") == "requests" else []) or []
    return {"session_id": session_id, "scope": draft_text(ledger_title, [str(i.get("title", "")) for i in items]),
            "draft": True, "paths": [], "state": "active",
            "requests": [i["id"] for i in items if i.get("status") in OPEN_STATUSES and i.get("id")]}


def _git(cwd, *args):
    try:
        result = subprocess.run(["git", "-C", str(cwd), *args], check=False, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _ledger(session_id, cwd):
    import task_tracking
    tracking = task_tracking.load_tasks(session_id, cwd) if cwd else {}
    return tracking if isinstance(tracking, dict) and "error" not in tracking else {}


def _requests(session_id, cwd):
    try:
        return request_inbox.session_ledgers(cwd).get(session_id, {}) if cwd else {}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def name_from_transcript(transcript):
    """The newest custom title or agent name in the transcript's tail, else ""."""
    try:
        with open(transcript, "rb") as handle:
            handle.seek(max(0, os.fstat(handle.fileno()).st_size - NAME_TAIL_BYTES))
            tail = handle.read().decode("utf-8", "ignore").splitlines()
    except (OSError, TypeError):
        return ""
    for line in reversed(tail):
        if '"custom-title"' not in line and '"agent-name"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        name = entry.get(NAME_KEYS.get(entry.get("type"), ""), "")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return ""


def refresh(session_id, cwd, name="", state="active"):
    """Update the facts on the session's card; keep a scope the session set, else redraw the draft."""
    card = read(session_id) or {"session_id": session_id, "scope": "", "draft": True, "paths": [], "source": "hook"}
    tracking, requests = _ledger(session_id, cwd), _requests(session_id, cwd)
    fresh = draft(session_id, tracking, requests)
    if card.get("draft", True):
        card["scope"] = fresh["scope"]
    root = coordination_log._project_root(cwd) if cwd else None
    card.update({"name": name or card.get("name", ""), "host": socket.gethostname(), "cwd": str(cwd or ""),
                 "repository": str(root or ""), "branch": _git(cwd, "branch", "--show-current") if cwd else "",
                 "ledger": tracking.get("file", ""), "ledger_title": tracking.get("title", ""),
                 "requests": fresh["requests"], "state": state, "last_active": _now()})
    return write(card)


def set_scope(session_id, cwd, text=None, paths=None, name=None, state=None, source="session"):
    """The session (or the CTO) states the scope: the card stops being a draft."""
    card = refresh(session_id, cwd, name or "", state or (read(session_id) or {}).get("state") or "active")
    if text is not None:
        if not text.strip():
            raise ValueError("--text must not be empty")
        card.update({"scope": " ".join(text.split()), "draft": False, "source": source})
    if paths is not None:
        card["paths"] = [p for p in paths if p]
    if state is not None:
        if state not in STATES:
            raise ValueError(f"--state must be one of {', '.join(STATES)}")
        card["state"] = state
    return write(card)


# ---------------------------------------------------------------- CLI (`fsa-task scope`) and hook


def add_arguments(command, sub):
    sub.add_argument("action", choices=("set", "show", "list", "refresh"))
    sub.add_argument("--text", help="One-paragraph scope (set)")
    sub.add_argument("--path", action="append", dest="paths", help="Key path (set; repeatable)")
    sub.add_argument("--name", help="Session name (set/refresh); show accepts a name or a session id")
    sub.add_argument("--state", choices=STATES)
    sub.add_argument("--source", choices=("session", "cto"), default="session")


def dispatch(args, root):
    if args.action == "list":
        print(json.dumps(list_cards(), ensure_ascii=False))
        return None
    if args.action == "show":
        card = find(args.name) if args.name else read(args.session or "")
        if card is None:
            raise ValueError("No scope card for that session")
        print(json.dumps(card, ensure_ascii=False))
        return None
    if not args.session:
        raise ValueError("cannot determine the session id; pass --session")
    if args.action == "refresh":
        return refresh(args.session, root, args.name or "", args.state or "active")
    return set_scope(args.session, root, args.text, args.paths, args.name, args.state, args.source)


def hook(payload):
    """SessionStart/Stop: refresh the card; silent, and never fails the turn."""
    try:
        data = json.loads(payload or "{}")
        session_id, cwd = data.get("session_id"), data.get("cwd")
        if not session_id or not cwd:
            return
        refresh(session_id, cwd, name_from_transcript(data.get("transcript_path")))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as error:  # never block a session
        print(f"scope-card: {error}", file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1:] == ["hook"]:
        hook(sys.stdin.read())
