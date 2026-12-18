"""fsa-cto tick: the CTO's periodic check, run about every 10 minutes from a session cron the CTO creates at start.

It delivers queued relayed answers (following a same-pane handover), lists stale ones, and flags each open
assignment whose session finished without a report, stalled (working, transcript silent) or left its pane.
It sends nothing to workers beyond the queued answers; the CTO decides whom to ping. See docs/CTO_ROUTER_DESIGN.md §4.4.
"""
import json
import os
import sys
import time

import coordination_log
import cto_delivery
import cto_results
import cto_route
import cto_session
import cto_usage
import request_inbox
import task_tracking

PROMPT = "[fsa-cto tick]"
CRON = "*/10 * * * *"
STALL_S = int(os.environ.get("FSA_CTO_STALL_S") or 600)


def _silent_s(sid, now):
    path = cto_usage.transcript(sid)
    return int(now - path.stat().st_mtime) if path else None


def _session_state(snap, sent, report, now):
    """(state, details) for one dispatched request; None when it is running normally."""
    if report:
        return "reported", {}
    pane = cto_results.worker_pane(snap, sent)
    if not pane:
        return "gone", {}
    sid, status = cto_results._session(pane), pane.get("agent_status")
    if status in cto_route.READY:
        return "finished_without_report", {"pane_status": status}
    silent = _silent_s(sid, now) if status == "working" else None
    if silent is not None and silent >= STALL_S:
        return "stalled", {"silent_s": silent}
    return None


def assignments(snap, events, cto_sid, now):
    flagged, running = [], 0
    for rid, entry in request_inbox._fold(events).items():
        if entry["class"] != "queued" or entry["_done"] is not None or entry["owner"] in (None, cto_sid):
            continue
        try:
            sent, report = cto_results.assignment(events, rid, require_open=True)
        except ValueError:
            continue
        state = _session_state(snap, sent, report, now)
        if state is None:
            running += 1
            continue
        flagged.append({"request": rid, "session": entry["owner"], "state": state[0], **state[1]})
    return flagged, running


def _waiting_on_user(snap, now):
    """Check all live sessions, including workers without a dispatched request."""
    waiting = []
    prefix = "Waiting on: you"
    for pane in snap.get("panes", []):
        sid, pid = cto_results._session(pane), pane.get("pane_id")
        if sid:
            ledger = task_tracking.load_tasks(sid, pane.get("cwd"))
            for bid, entry in ledger.get("blockers", {}).items():
                if entry["kind"] == "user":
                    created = request_inbox._parse_at(entry.get("created_at"))
                    age = max(0, int(now - created)) if created is not None else None
                    waiting.append({"session": sid, "id": bid, "question": entry["text"], "age_s": age})
        if not pid or pane.get("agent_status") not in cto_route.READY:
            continue
        result = cto_session.run_herdr("pane", "read", pid, "--source", "recent", "--lines", "40", timeout=2)
        if not cto_session._ok(result):
            continue
        lines = result.stdout.rstrip().splitlines()
        line = lines[-1].strip() if lines else ""
        if line.startswith(prefix):
            # Herdr's text has no timestamps. Transcript silence approximates the wait.
            try:
                age = _silent_s(sid, now) if sid else None
            except OSError:
                age = None
            waiting.append({"session": sid, "pane": pid, "question": line[len(prefix):].lstrip(" -"),
                            "age_s": max(0, age) if age is not None else None})
    return waiting


def tick(now=None):
    snap = cto_session.snapshot()
    coordinator = cto_route._coordinator(snap) if snap else None
    if coordinator is None:
        raise ValueError("fsa-cto tick runs only in the CTO session with herdr available")
    flush = cto_route._flush_answers(snap)
    events = coordination_log.read(str(cto_session.cto_dir()))["events"]
    stale = [{"request": rid, "session": e["session"], "blocker": blocker}
             for (rid, blocker), e in cto_delivery.relays(events)["stale"].items()]
    now = time.time() if now is None else now
    flagged, running = assignments(snap, events, cto_results._session(coordinator), now)
    waiting = _waiting_on_user(snap, now)
    actions = []
    if waiting:
        actions.append("Tell the user now with the question text from waiting_on_user.")
    if stale or flagged:
        actions.append("Tell the user about stale relays and re-send them; ping or close flagged sessions; "
                       "stay quiet when nothing is flagged")
    return {"ok": flush["ok"] and not stale and not waiting, "relays": flush["results"], "stale_relays": stale,
            "sessions": flagged, "running": running, "waiting_on_user": waiting, "action": " ".join(actions)}


def main(argv):
    try:
        print(json.dumps(tick()))
        return 0
    except ValueError as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
