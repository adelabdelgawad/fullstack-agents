"""Append-only record of the user's prompts. Controls and delivery quote it as proof of the user's words."""
import hashlib
import re
import sys
import time
from datetime import datetime

import coordination_log

CAP_BYTES = 64 * 1024
DUP_WINDOW = 2.0
REPLAY_WINDOW = 30 * 60.0
REPLAY_MIN_CHARS = 40


def _cap(text):
    encoded = text.encode("utf-8")
    return text if len(encoded) <= CAP_BYTES else encoded[:CAP_BYTES].decode("utf-8", "ignore")


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_at(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, TypeError):
        return None


def _duplicate(events, session, host_id, digest, now):
    """Same session + host_id + text matches regardless of age; with no host_id, same text within DUP_WINDOW
    matches. The same host_id with different text is not a duplicate: it is a mid-turn message (see _mid_turn)."""
    received = [event for event in events if event.get("type") == "request.received" and event.get("session") == session]
    if host_id:
        return next((event for event in reversed(received)
                     if event.get("host_id") == host_id and event.get("text_sha256") == digest), None)
    for event in reversed(received):
        if event.get("host_id") or event.get("text_sha256") != digest:
            continue
        at = _parse_at(event.get("at"))
        if at is not None and now - at <= DUP_WINDOW:
            return event
    return None


def _replay(events, text, now):
    """Claude Code re-submits a queued prompt under a new prompt_id (into the next session after a context clear, and
    again later), so a long text matching a recent request of any session, ignoring whitespace, is that request."""
    words = " ".join(text.split())
    if len(words) < REPLAY_MIN_CHARS:
        return None
    for event in reversed(events):
        if event.get("type") != "request.received" or " ".join(str(event.get("text", "")).split()) != words:
            continue
        at = _parse_at(event.get("at"))
        if at is not None and now - at <= REPLAY_WINDOW:
            return event
    return None


def _mid_turn(events, session, host_id):
    """True when this host_id already delivered a request for this session: a message sent while that turn is
    still running, carrying its running prompt_id and different text (see _duplicate)."""
    return any(event.get("type") == "request.received" and event.get("session") == session
               and event.get("host_id") == host_id for event in events)


def _next_request_id(events):
    numbers = [int(match.group(1)) for event in events if event.get("type") == "request.received"
               for match in [re.fullmatch(r"R(\d+)", str(event.get("id", "")))] if match]
    return f"R{max(numbers, default=0) + 1}"


def _mark_capture_failed(cwd, error):
    print(f"fsa-request-inbox: capture failed: {error}", file=sys.stderr)
    try:
        coordination_log.mark_capture_failed(cwd)
    except OSError:
        pass


def capture(hook):
    """Append `request.received` for a genuine prompt; idempotent on duplicate hook delivery. The read, duplicate
    check and append share one held lock so concurrent captures never pick the same id. Never raises: a storage
    failure is reported on stderr and marked."""
    if not isinstance(hook, dict):
        return None
    session, cwd, text = hook.get("session_id"), hook.get("cwd"), hook.get("prompt")
    if not isinstance(session, str) or not isinstance(cwd, str) or not isinstance(text, str) or not text.strip():
        return None
    if coordination_log.is_notification(text):
        return None
    oversized = len(text.encode("utf-8")) > CAP_BYTES
    # The head of an oversized text may be all handoff or peer text, so the user's words are kept instead.
    certain = coordination_log.own_words(text).strip()
    capped = _cap(certain or coordination_log.possible_words(text).strip()) if oversized else text
    digest = _digest(capped)
    host_id = hook.get("prompt_id")
    host_id = host_id if isinstance(host_id, str) and host_id else None
    moment = time.time()
    try:
        with coordination_log.locked(cwd) as path:
            events = coordination_log.read_path(path)["events"]
            duplicate = _duplicate(events, session, host_id, digest, moment) or _replay(events, capped, moment)
            if duplicate is not None:
                coordination_log.append_locked(path, session, "request.duplicate_delivery", id=duplicate["id"])
                return duplicate["id"]
            rid = _next_request_id(events)
            fields = {"id": rid, "text": capped, "text_sha256": digest, "host_id": host_id}
            if oversized:
                fields["truncated"] = True
                fields["uncertain"] = not certain
            if host_id is not None and _mid_turn(events, session, host_id):
                fields["mid_turn"] = True
            coordination_log.append_locked(path, session, "request.received", **fields)
        return rid
    except OSError as error:
        _mark_capture_failed(cwd, error)
        return None


def _fold(events):
    """Requests by id. Logs of earlier releases also hold classification, link and ownership events; only the
    prompts themselves are read, so those load unchanged."""
    return {event["id"]: {"id": event["id"], "seq": event.get("seq"), "session": event.get("session"),
                          "at": event.get("at"), "text": event.get("text", ""),
                          "text_sha256": event.get("text_sha256"), "host_id": event.get("host_id"),
                          "mid_turn": bool(event.get("mid_turn")), "truncated": bool(event.get("truncated")),
                          "uncertain": bool(event.get("uncertain"))}
            for event in events if event.get("type") == "request.received" and isinstance(event.get("id"), str)}


def user_prompts(events):
    """Requests the user wrote, by id in log order; `own` is the part that proves his words. Earlier releases also
    logged host, agent and peer messages."""
    entries = sorted(_fold(events).values(), key=lambda entry: entry["seq"])
    return {entry["id"]: {**entry, "own": "" if entry["uncertain"] else
                          coordination_log.own_words(entry["text"], entry["truncated"])}
            for entry in entries if not coordination_log.is_notification(entry["text"])}


def requests(cwd):
    return user_prompts(coordination_log.read(cwd)["events"])


def _preview(text):
    return text if len(text) <= 80 else text[:79] + "…"


def _require(requests, rid):
    if rid not in requests:
        raise ValueError(f"Unknown request id: {rid}")


def add_arguments(command, sub):
    if command != "request":
        return
    actions = sub.add_subparsers(dest="request_action", required=True)
    listing = actions.add_parser("list", help="newest first, this session's prompts unless --all")
    listing.add_argument("--all", action="store_true")
    listing.add_argument("--limit", type=int, default=15)
    listing.add_argument("--ack-capture-failure", dest="ack_capture_failure", action="store_true")
    show = actions.add_parser("show")
    show.add_argument("--id", required=True)


def dispatch(args, root):
    if args.request_action == "show":
        found = requests(root)
        _require(found, args.id)
        return {key: value for key, value in found[args.id].items() if key != "seq"}
    if args.ack_capture_failure:
        coordination_log.ack_capture_failed(root)
    rows = [entry for entry in requests(root).values() if args.all or entry["session"] == args.session][::-1]
    return {"total": len(rows), "requests": [
        {"id": entry["id"], "at": entry["at"], "session": entry["session"],
         "preview": _preview(" ".join(entry["text"].split()))} for entry in rows[:args.limit]]}
