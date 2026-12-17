"""Receipt tracking in the existing CTO log. A receipt is evidence of capture only."""
import math
import re
import secrets
import time
from datetime import datetime

import coordination_log as log
import cto_session
import request_inbox

DELIVERY = re.compile(r"\[delivery ([a-f0-9]{24})\] ")


def root():
    return str(cto_session.cto_dir())


def unwrap(text):
    """Herdr pastes long prompts. Undo only the outer matched wrapper and its escaped tags."""
    match = re.fullmatch(r'\s*<pasted_content id="([A-Za-z0-9_-]+)">\s*(.*?)\s*</pasted_content id="\1">\s*',
                         text, re.S)
    return match[2].replace(r'<\pasted_content ', '<pasted_content ').replace(r'<\/pasted_content ', '</pasted_content ') if match else text


def _failed(events, token):
    return any(e["type"] == "cto.failed" and e.get("token") == token for e in events)


def prepare(rid, target, message, dispatcher=None, pane=None, blocker=None, via=None):
    """pane: the worker's herdr pane, so a context-clear handoff (new session id, same pane) can still report."""
    with log.locked(root()) as path:
        events = log.read_path(path)["events"]
        sent = next((e for e in reversed(events) if e["type"] == "cto.sent" and e.get("id") == rid), None)
        if (sent and sent["session"] == target and sent.get("dispatcher") == dispatcher
                and sent.get("blocker") == blocker and sent.get("via") == via
                and not _failed(events, sent["token"])
                and not (via == "pane" and any(e["type"] == "cto.received" and e.get("token") == sent["token"]
                                              for e in events))
                and not any(e["type"] == "cto.result" and e.get("dispatch") == sent["seq"] for e in events)):
            token = sent["token"]
        else:
            token = secrets.token_hex(12)
        log.append_locked(path, target, "cto.sent", id=rid, token=token, dispatcher=dispatcher, pane=pane,
                          blocker=blocker, via=via)
    return f"[delivery {token}] {message}"


def relays(events):
    """User answers the CTO relayed to a blocker and has not delivered: `pending` (queued, keyed by target session
    and blocker) and `stale` (the target left its pane with no successor; keyed by request and blocker). A stale
    relay stays until the same request's answer to that blocker goes out by pane or the request closes dropped."""
    pending, stale = {}, {}
    for event in events:
        kind, rid, blocker = event["type"], event.get("id"), event.get("blocker")
        key = event.get("session"), blocker
        if kind == "cto.queued":
            pending[key] = event
        elif kind in ("cto.stale", "cto.retargeted"):
            pending.pop(key, None)
            if kind == "cto.stale":
                stale[rid, blocker] = event
        elif kind == "cto.sent" and event.get("via") == "pane":
            pending.pop(key, None)
            stale.pop((rid, blocker), None)
        elif kind == "request.done" and event.get("dropped"):
            pending = {k: v for k, v in pending.items() if v.get("id") != rid}
            stale = {k: v for k, v in stale.items() if k[0] != rid}
    return {"pending": pending, "stale": stale}


def undelivered(events, rid):
    """The request's queued or stale relays, as `<session>:<blocker> (<state>)` strings."""
    found = relays(events)
    return ([f"{e['session']}:{e.get('blocker')} (queued)" for e in found["pending"].values() if e.get("id") == rid]
            + [f"{e['session']}:{e.get('blocker')} (stale)" for e in found["stale"].values() if e.get("id") == rid])


def refuse_close(events, rid):
    """A request whose user answer is still queued or stale cannot close as answered: the answer has not arrived."""
    waiting = undelivered(events, rid)
    if waiting:
        raise ValueError(f"{rid} has an undelivered relayed answer: {', '.join(waiting)}. Flush it "
                         "(`fsa-cto relay --flush`), re-send it to the session that now owns the blocker, "
                         "or close with --dropped --reason")


def _latest(events, rid):
    return next((e for e in reversed(events) if e.get("id") == rid
                 and e["type"] in ("cto.sent", "cto.received")), None)


def pane_delivery(session, rid, token):
    events = log.read(root())["events"]
    sent = _latest(events, rid)
    if (sent and sent["type"] == "cto.sent" and sent.get("via") == "pane"
            and sent["session"] == session and sent["token"] == token and not _failed(events, token)):
        return sent
    return None


def receipt(session, origin, prompt):
    match = DELIVERY.match(unwrap(prompt))
    if not match:
        return
    rid = origin.split(":")[1]
    with log.locked(root()) as path:
        events = log.read_path(path)["events"]
        latest = _latest(events, rid)
        if (latest and latest["type"] == "cto.sent" and latest["session"] == session
                and latest["token"] == match[1]):
            log.append_locked(path, session, "cto.received", id=rid, token=match[1])


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def percentile(values, fraction):
    return round(sorted(values)[math.ceil(len(values) * fraction) - 1], 2) if values else None


def report(now=None):
    now = time.time() if now is None else now
    events = log.read(root())["events"]
    requests = request_inbox._fold(events)
    pending, durations = {}, []
    attempts = received = 0
    for event in events:
        rid = event.get("id")
        if event["type"] == "cto.sent":
            pending[rid] = event
            attempts += 1
        elif event["type"] == "cto.received":
            pending.pop(rid, None)
            received += 1
    for item in requests.values():
        if item["done_at"]:
            pending.pop(item["id"], None)
            if item["execution"] == "done":
                durations.append(stamp(item["done_at"]) - stamp(item["at"]))
    waiting = [{"request": rid, "target": e["session"], "age_s": int(now - stamp(e["at"])),
                "stale": now - stamp(e["at"]) >= 300} for rid, e in pending.items()]
    return {"attempts": attempts, "received": received, "pending": waiting,
            "completed": len(durations), "median_s": percentile(durations, .5),
            "p90_s": percentile(durations, .9), "ambiguous": sum(
                e.get("as") == "ambiguous" for e in events)}
