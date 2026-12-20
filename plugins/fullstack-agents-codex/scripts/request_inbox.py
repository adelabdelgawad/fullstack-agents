"""Durable request inbox: captures genuine prompts at UserPromptSubmit and folds them for `fsa-task request`; see docs/TASK_LIFECYCLE_DESIGN.md §15."""
import hashlib
import re
import sys
import time
from datetime import datetime

import coordination_log
import task_rules

CAP_BYTES = 64 * 1024
DUP_WINDOW = 2.0
REPLAY_WINDOW = 30 * 60.0
REPLAY_MIN_CHARS = 40
CLASSES = ("supplementary", "queued", "correction", "status", "pause", "cancel", "approval", "answer", "other")
AS_VALUES = CLASSES + ("ambiguous",)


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


HARNESS_NOTICES = ("[Cross-session idle notice]", "[Cross-session delivery notice]")
PEER_MESSAGE = "<cross-session-message"
CTO_TICK = "[fsa-cto tick]"  # The CTO's own 10-minute cron prompt (cto_tick.PROMPT), never the user's words.


def _in_cto_folder(cwd):
    try:
        import cto_session
        return coordination_log._project_root(cwd) == coordination_log._project_root(str(cto_session.cto_dir()))
    except (ImportError, OSError):
        return False


def _not_a_request(text, cto_folder):
    """Harness idle/delivery notices are never the user's words; in the CTO's folder neither is a peer session's
    message (a reply or a status note from a session it routed to), so neither becomes a request there."""
    head = text.lstrip()
    return head.startswith(HARNESS_NOTICES) or (cto_folder and head.startswith((PEER_MESSAGE, CTO_TICK)))


def _cto_origin(cwd, text):
    """(origin, verified) for a prompt relayed by the CTO (`cto:R<n>` in the text), checked against the CTO's own
    request log; (None, False) otherwise and inside the CTO folder itself (docs/CTO_ROUTER_DESIGN.md §4.4)."""
    if "cto:R" not in text or _in_cto_folder(cwd):
        return None, False
    try:
        import cto_route
        return cto_route.verify(text)
    except (ImportError, OSError, ValueError):
        return None, False


def _relay_evidence(session, origin, text, events):
    import cto_delivery
    import cto_route
    prompt = cto_delivery.unwrap(text)
    delivery = cto_delivery.DELIVERY.match(prompt)
    if not delivery or PEER_MESSAGE in prompt:
        return {}
    marker = cto_route.MARKER.match(prompt, delivery.end())
    if not marker or marker[0] != origin:
        return {}
    token, rid = delivery[1], marker[1]
    # Another capture can have committed locally while its receipt is still in flight.
    if any(e.get("relay_token") == token for e in events):
        return {}
    sent = cto_delivery.pane_delivery(session, rid, token)
    if not sent or not re.fullmatch(r"B[0-9]+", sent.get("blocker") or ""):
        return {}
    answer = cto_route.cto_requests().get(rid)
    _, start, tail = prompt.partition("The user's words, verbatim:\n\n")
    words, end, _ = tail.partition("\n\nYour request inbox records")
    if (not answer or answer.get("truncated") or not start or not end
            or len(answer["text"].encode("utf-8")) >= CAP_BYTES
            or _digest(cto_route._normal(words)) != _digest(cto_route._normal(answer["text"]))):
        return {}
    return {"relay_user_word": True, "relay_blocker": sent["blocker"], "relay_answer_at": answer["at"],
            "relay_token": token}


def _simple_question(text):
    """Only a single informational question. Leave mixed requests and commands for the lead."""
    question = text.strip().lower()
    if not re.fullmatch(r"[a-z0-9 '_]{1,359}\?", question) or re.search(r"\b(?:and|or|we|but|plus)\b", question):
        return False
    if not re.match(
        r"^(?:so )?(?:what(?:'s| is| are| does| different| wins)|where (?:is|are|do i|will i)|"
        r"how (?:does|do i|can i|could (?:i|that)|much|many)|which (?:one|version)|why (?:does|did))\b",
        question,
    ):
        return False
    return not re.search(
        r"\b(?:please|then|also|instead|still|now|you|go ahead|let.s|approv|paus|stop|cancel|resum|"
        r"continu|delet|remov|fix|add|implement|creat|chang|run|test|deploy|build|install|updat|"
        r"drop|ship|reset|roll|renam|mov|migrat|upgrad|refactor|kill|rebase|"
        r"push|commit|send|restart|writ|edit|merg|clean|switch|retry|revert|need|must|should)\w*",
        question,
    )


def capture_answer(hook):
    """Record a CTO dialog response as one request, keyed by the tool invocation."""
    if not isinstance(hook, dict):
        return None
    cwd, tool_id = hook.get("cwd"), hook.get("tool_use_id")
    if not isinstance(tool_id, str) or not tool_id or not isinstance(cwd, str) or not cwd or not _in_cto_folder(cwd):
        return None
    for key in ("tool_response", "tool_input"):
        payload = hook.get(key)
        answers = payload.get("answers") if isinstance(payload, dict) else None
        if isinstance(answers, dict) and answers:
            pairs = []
            for question, answer in answers.items():
                if isinstance(answer, list):
                    answer = ", ".join(item for item in answer if isinstance(item, str) and item.strip())
                if isinstance(answer, str) and answer.strip():
                    pairs.append(f"Q: {question}\nA: {answer}")
            if pairs:
                text = "Answer to the CTO's question:\n" + "\n".join(pairs)
                return capture(dict(hook, prompt=text, prompt_id="answer:" + tool_id), replay=False)
    return None


def capture(hook, *, replay=True):
    """Append `request.received` for a genuine prompt; idempotent on duplicate hook delivery. The read, duplicate
    check and append all happen under one held lock so two concurrent captures can neither pick the same id nor
    both miss a duplicate. Never raises: a storage failure is reported on stderr and marked, and the hook keeps
    running."""
    if not isinstance(hook, dict):
        return None
    session, cwd, text = hook.get("session_id"), hook.get("cwd"), hook.get("prompt")
    if not isinstance(session, str) or not isinstance(cwd, str) or not isinstance(text, str) or not text.strip():
        return None
    if coordination_log.is_notification(text) or _not_a_request(
            text, (PEER_MESSAGE in text or CTO_TICK in text) and _in_cto_folder(cwd)):
        return None
    capped = _cap(text)
    digest = _digest(capped)
    host_id = hook.get("prompt_id")
    host_id = host_id if isinstance(host_id, str) and host_id else None
    moment = time.time()
    origin = _cto_origin(cwd, capped)
    try:
        with coordination_log.locked(cwd) as path:
            events = coordination_log.read_path(path)["events"]
            duplicate = _duplicate(events, session, host_id, digest, moment)
            if duplicate is None and replay:
                duplicate = _replay(events, capped, moment)
                if duplicate and duplicate.get("relay_user_word"):
                    duplicate = None  # A new submission cannot inherit the first delivery's evidence.
            if duplicate is not None:
                coordination_log.append_locked(path, session, "request.duplicate_delivery", id=duplicate["id"])
                return duplicate["id"]
            rid = _next_request_id(events)
            fields = {"id": rid, "text": capped, "text_sha256": digest, "host_id": host_id, "origin": origin[0]}
            if capped != text:
                fields["truncated"] = True
            if origin[0]:
                fields["origin_verified"] = origin[1]
                fields["relay_user_word"] = False
                if origin[1] and capped == text:
                    try:
                        fields.update(_relay_evidence(session, origin[0], capped, events))
                    except (OSError, ValueError, TimeoutError):
                        pass  # Preserve ordinary request capture without granting relay evidence.
            if host_id is not None and _mid_turn(events, session, host_id):
                fields["mid_turn"] = True
            coordination_log.append_locked(path, session, "request.received", **fields)
            if not fields.get("mid_turn") and not fields.get("origin") and _simple_question(text):
                coordination_log.append_locked(path, session, "request.classified", id=rid,
                                               **{"as": "other", "note": "Informational question", "rows": []})
        if origin[1]:
            import cto_delivery
            try:
                cto_delivery.receipt(session, origin[0], text)
            except (OSError, ValueError, TimeoutError):
                pass  # The destination capture succeeded. A missed receipt stays visible.
        return rid
    except OSError as error:
        _mark_capture_failed(cwd, error)
        return None


# ---------------------------------------------------------------- folding


OPEN_CLASSES = ("unclassified", "ambiguous")


def _execution(entry):
    done = entry["_done"]
    if done is not None:
        return "dropped" if done["dropped"] else "done"
    if entry["class"] == "queued":
        return "queued"
    if entry["linked_rows"]:
        return "active"
    return "none"


def _queued_status(entry):
    if entry["_done"] is not None:
        return entry["execution"]
    return "in_progress" if entry["started"] or entry["linked_rows"] else "open"


def _fold(events):
    requests = {}
    for event in events:
        etype, rid = event.get("type"), event.get("id")
        if etype == "request.received" and isinstance(rid, str):
            requests[rid] = {"id": rid, "seq": event.get("seq"), "session": event.get("session"),
                              "at": event.get("at"), "text": event.get("text", ""),
                              "text_sha256": event.get("text_sha256"), "host_id": event.get("host_id"),
                              "mid_turn": bool(event.get("mid_turn")), "origin": event.get("origin"),
                              "origin_verified": bool(event.get("origin_verified")),
                              "relay_user_word": bool(event.get("relay_user_word")),
                              "relay_blocker": event.get("relay_blocker"),
                              "relay_answer_at": event.get("relay_answer_at"),
                              "truncated": bool(event.get("truncated")),
                              "class": "unclassified", "note": "", "rows": [], "linked_rows": [], "_done": None,
                              "owner": event.get("session"), "started": False, "done_at": None}
            continue
        entry = requests.get(rid)
        if entry is None:
            continue
        if etype == "request.classified":
            as_value = event.get("as")
            entry["class"], entry["note"] = as_value, event.get("note") or ""
            if as_value != "ambiguous":
                entry["rows"] = event.get("rows") or []
        elif etype == "request.linked":
            entry["linked_rows"] = sorted(set(entry["linked_rows"]) | set(event.get("rows") or []))
        elif etype == "request.done":
            entry["_done"] = {"dropped": bool(event.get("dropped")), "reason": event.get("reason") or ""}
            entry["done_at"] = event.get("at")
        elif etype == "request.started":
            entry["started"] = True
        elif etype == "request.owner":
            entry["owner"] = event.get("to")
    for entry in requests.values():
        entry["open"] = entry["class"] in OPEN_CLASSES
        entry["execution"] = _execution(entry)
        if entry["class"] == "queued":
            entry["status"] = _queued_status(entry)
            entry["understanding"] = entry["note"]
            entry["received_session"] = entry["session"]
    return requests


def issues(cwd):
    """Queued prompts, derived from the append-only project log, oldest first."""
    fields = ("id", "text", "understanding", "status", "owner", "received_session", "at", "done_at")
    entries = sorted(_fold(coordination_log.read(cwd)["events"]).values(), key=lambda r: r["seq"])
    return [{key: entry[key] for key in fields} for entry in entries if entry["class"] == "queued"]


def _require_issue(requests, rid, *, assume_queued=False):
    _require(requests, rid)
    entry = requests[rid]
    if (not assume_queued and entry["class"] != "queued") or _queued_status(entry) not in ("open", "in_progress"):
        raise ValueError(f"Request {rid} must be an open queued issue")
    return entry


def require_spawnable(root, rid):
    """Check whether the request could be claimed after classification as queued."""
    _require_issue(_fold(coordination_log.read(root)["events"]), rid, assume_queued=True)


def _transfer(path, actor, entry, destination):
    if entry["owner"] != destination:
        coordination_log.append_locked(path, actor, "request.owner",
                                       **{"id": entry["id"], "from": entry["owner"], "to": destination})


def transfer_issues(cwd, old_session, new_session):
    """Carry still-owned unfinished Issues, unclassified and ambiguous requests to the successor."""
    with coordination_log.locked(cwd) as path:
        for entry in _fold(coordination_log.read_path(path)["events"]).values():
            if (entry["owner"] == old_session and entry["_done"] is None
                    and (entry["open"] or entry["class"] == "queued")):
                _transfer(path, new_session, entry, new_session)


def oldest_unclassified(cwd, session):
    """Return the oldest unclassified ID held by the current owner, following handovers."""
    candidates = [r for r in _fold(coordination_log.read(cwd)["events"]).values()
                  if r["owner"] == session and r["class"] == "unclassified"]
    if not candidates:
        return None
    return min(candidates, key=lambda entry: entry["seq"])["id"]


def open_requests(cwd):
    """Unclassified or ambiguous requests of the project, oldest first, regardless of session."""
    requests = _fold(coordination_log.read(cwd)["events"]).values()
    return sorted((r for r in requests if r["class"] in OPEN_CLASSES), key=lambda entry: entry["seq"])


SESSION_LEDGER_LIMIT = 20


def _request_status(entry):
    """received -> pending; understood (classified) or started -> in_progress; closed -> done or canceled."""
    if entry["_done"] is not None:
        return "canceled" if entry["_done"]["dropped"] else "done"
    if entry["class"] in OPEN_CLASSES or entry["class"] == "queued" and entry["execution"] == "queued" \
            and not entry["started"]:
        return "pending"
    return "in_progress"


def _request_title(entry):
    """Claude's understanding (the classification note); never the prompt's raw text."""
    if entry["note"]:
        return _preview(entry["note"])
    understood = entry["class"] not in OPEN_CLASSES or entry["_done"] is not None
    return f"Request {entry['id']}" if understood else f"Understanding request {entry['id']}…"


def _ledger_item(entry, own):
    """One request row; a request handed to a session outside `own` (`claim --to`) stays in the sender's list, marked
    with the session it went to and in progress there until the sender closes it."""
    routed = entry["owner"] if entry["owner"] not in own else ""
    status = _request_status(entry)
    item = {"id": entry["id"], "title": _request_title(entry), "status": status, "note": "",
            "owner": "", "activity": "", "active_until": "", "is_active": False}
    if routed:
        item.update({"routed_to": routed, "status": "in_progress" if status == "pending" else status})
    return item


def _ledger(entries, own):
    """Every open request plus the newest SESSION_LEDGER_LIMIT, oldest first, as a task list."""
    entries = sorted(entries, key=lambda r: r["seq"])
    recent = entries[-SESSION_LEDGER_LIMIT:]
    kept = [e for e in entries[:-SESSION_LEDGER_LIMIT] if e["_done"] is None] + recent
    items = [_ledger_item(entry, own) for entry in kept]
    counts = {status: sum(item["status"] == status for item in items) for status in task_rules.LEGACY_STATUSES}
    return {"format": "requests", "title": "Requests", "updated": entries[-1]["at"], "items": items,
            "counts": counts, "total": len(items), "completed": counts["done"], "active": 0}


def _requests(cwd):
    """The folder's requests in log order, harness and peer notices left out."""
    cto_folder = _in_cto_folder(cwd)
    return [entry for entry in sorted(_fold(coordination_log.read(cwd)["events"]).values(), key=lambda r: r["seq"])
            if not _not_a_request(entry["text"], cto_folder)]


def session_ledgers(cwd):
    """Each session's own requests as a task list, so a session's Workflow shows its work from the first prompt,
    before it tracks any task. Keyed by owning session; a request it handed on stays in its list too."""
    by_session = {}
    for entry in _requests(cwd):
        if isinstance(entry["owner"], str):
            by_session.setdefault(entry["owner"], []).append(entry)
        if isinstance(entry["session"], str) and entry["owner"] != entry["session"]:
            by_session.setdefault(entry["session"], []).append(entry)
    return {session: _ledger(entries, {session}) for session, entries in by_session.items()}


def folder_ledger(cwd):
    """Every request the folder's sessions received, as one list: the CTO's, across its restarts. A request handed to
    a session outside the folder names it as `routed_to`."""
    entries = [entry for entry in _requests(cwd) if isinstance(entry["session"], str)]
    return _ledger(entries, {entry["session"] for entry in entries}) if entries else {}


# ---------------------------------------------------------------- CLI


def _parse_rows(raw):
    rows = [row.strip() for row in raw.split(",") if row.strip()]
    if not rows:
        raise ValueError("--rows must name at least one row id")
    return rows


def _preview(text):
    return text if len(text) <= 80 else text[:79] + "…"


def _require(requests, rid):
    if rid not in requests:
        raise ValueError(f"Unknown request id: {rid}")


def _owned(entry, session):
    return entry["owner"] == session or entry["session"] == session


def _append_owned(args, root, action, event, **fields):
    with coordination_log.locked(root) as path:
        requests = _fold(coordination_log.read_path(path)["events"])
        _require(requests, args.id)
        entry = requests[args.id]
        if not _owned(entry, args.session) and not getattr(args, "any_session", False):
            raise ValueError(
                f"{args.id} belongs to session {entry['owner']}, not this session: "
                f"{action} only your own requests (`fsa-task request list`); "
                "pass --any-session only to take over a predecessor's request after a handover")
        coordination_log.append_locked(path, args.session, event, id=args.id, **fields)


def cmd_list(args, root):
    if getattr(args, "ack_capture_failure", False):
        coordination_log.ack_capture_failed(root)
    if getattr(args, "issues", False):
        entries = [entry for entry in issues(root)
                   if (not args.issue_session or entry["owner"] == args.issue_session)
                   and (args.all or entry["status"] in ("open", "in_progress"))]
        return {"issues": [{**entry, "understanding": entry["understanding"] or
                            "(no understanding recorded)"} for entry in entries]}
    requests = _fold(coordination_log.read(root)["events"])
    visible = (r for r in requests.values() if args.all or _owned(r, args.session))
    ordered = sorted(visible, key=lambda entry: entry["seq"])
    if getattr(args, "open_only", False):
        return _open_brief(ordered, args.limit, args.all)
    return {"requests": [{"id": r["id"], "class": r["class"], "execution": r["execution"], "open": r["open"],
                           "preview": _preview(r["text"]), **({"session": r["owner"]} if args.all else {})}
                          for r in ordered]}


def _open_brief(ordered, limit, show_all):
    """One short line per request not yet closed, newest first, at most `limit`: the cheap view for a busy session."""
    rows = [entry for entry in ordered if entry["_done"] is None][::-1]
    lines = []
    for entry in rows[:limit]:
        owner = f" -> {entry['owner'][:8]}" if show_all or entry["owner"] != entry["session"] else ""
        preview = _preview(entry["note"] or " ".join(entry["text"].split()))[:70]
        lines.append(f"{entry['id']} {_request_status(entry)}{owner} {preview}")
    return {"open": len(rows), "shown": len(lines), "requests": lines}


def cmd_show(args, root):
    requests = _fold(coordination_log.read(root)["events"])
    _require(requests, args.id)
    shown = {key: value for key, value in requests[args.id].items() if key not in ("seq", "_done")}
    if shown["class"] == "queued":
        shown["understanding"] = shown["understanding"] or "(no understanding recorded)"
    return shown


def cmd_classify(args, root):
    if args.as_class not in AS_VALUES:
        raise ValueError(f"Unknown classification: {args.as_class}")
    if args.as_class == "queued" and not (args.note or "").strip():
        raise ValueError("state your understanding of the prompt with --note")
    rows = _parse_rows(args.rows) if args.rows else []
    _append_owned(args, root, "classify", "request.classified",
                  **{"as": args.as_class, "rows": rows, "note": args.note or ""})
    return {"id": args.id, "as": args.as_class}


def cmd_link(args, root):
    rows = _parse_rows(args.rows)
    _append_owned(args, root, "link", "request.linked", rows=rows)
    return {"id": args.id, "rows": rows}


def cmd_done(args, root):
    if args.dropped and not (args.reason and args.reason.strip()):
        raise ValueError("--dropped requires --reason")
    entry = _fold(coordination_log.read(root)["events"]).get(args.id)
    if not args.dropped and entry and entry["linked_rows"] and entry["class"] not in ("answer", "status"):
        import delivery
        import task_tracking
        refusal = delivery.refusal(task_tracking.load_tasks(args.session, root), args.session)
        if refusal:
            raise ValueError(refusal)
    if not args.dropped and _in_cto_folder(root):
        import cto_delivery
        cto_delivery.refuse_close(coordination_log.read(root)["events"], args.id)
    _append_owned(args, root, "close", "request.done", dropped=bool(args.dropped), reason=args.reason or "")
    return {"id": args.id, "execution": "dropped" if args.dropped else "done"}


def cmd_start(args, root):
    with coordination_log.locked(root) as path:
        entry = _require_issue(_fold(coordination_log.read_path(path)["events"]), args.id)
        if entry["status"] == "open":
            coordination_log.append_locked(path, args.session, "request.started", id=args.id)
    return {"id": args.id, "status": "in_progress"}


SESSION_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def cmd_claim(args, root):
    destination = args.to or args.session
    if args.to is not None and not SESSION_ID_RE.match(args.to):
        raise ValueError(f"claim --to needs a full session id, not {args.to!r} (a ListAgents ref is not a session id)")
    with coordination_log.locked(root) as path:
        entry = _require_issue(_fold(coordination_log.read_path(path)["events"]), args.id)
        _transfer(path, args.session, entry, destination)
    return {"id": args.id, "owner": destination}


def add_arguments(command, sub):
    if command != "request":
        return
    actions = sub.add_subparsers(dest="request_action", required=True)
    listing = actions.add_parser("list")
    listing.add_argument("--issues", action="store_true")
    listing.add_argument("--all", action="store_true")
    listing.add_argument("--session", dest="issue_session", default=None)
    listing.add_argument("--ack-capture-failure", dest="ack_capture_failure", action="store_true")
    listing.add_argument("--open", dest="open_only", action="store_true",
                         help="one short line per request not yet closed, newest first")
    listing.add_argument("--limit", type=int, default=15)
    show = actions.add_parser("show")
    show.add_argument("--id", required=True)
    classify = actions.add_parser("classify")
    classify.add_argument("--id", required=True)
    classify.add_argument("--as", dest="as_class", required=True)
    classify.add_argument("--rows")
    classify.add_argument("--note")
    link = actions.add_parser("link")
    link.add_argument("--id", required=True)
    link.add_argument("--rows", required=True)
    done = actions.add_parser("done")
    done.add_argument("--id", required=True)
    done.add_argument("--dropped", action="store_true")
    done.add_argument("--reason")
    for parser in (classify, link, done):
        parser.add_argument("--any-session", action="store_true",
                            help="take over a predecessor's request after a handover")
    start = actions.add_parser("start")
    start.add_argument("--id", required=True)
    claim = actions.add_parser("claim")
    claim.add_argument("--id", required=True)
    claim.add_argument("--to")


def dispatch(args, root):
    handlers = {"list": cmd_list, "show": cmd_show, "classify": cmd_classify, "link": cmd_link,
                "done": cmd_done, "start": cmd_start, "claim": cmd_claim}
    return handlers[args.request_action](args, root)
