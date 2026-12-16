"""Host-wide CTO decision and evidence views. Decisions never grant execution permissions."""
import time
from pathlib import Path

import cto_session

import coordination_log as log
import request_inbox
from cto_delivery import percentile, report, root, stamp


def require_text(value, limit=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Expected 1 to {limit} characters")
    return value.strip()


def cards(events):
    items = {}
    for e in events:
        kind = e.get("type")
        if kind == "board.question":
            key = f"D{e['seq']}"
            items[key] = dict(id=key, request=e["request"], question=e["question"],
                              at=e["at"], answer=None, reviews=[])
        elif kind == "board.answer":
            items[e["decision"]].update(answer=e["answer"], answered=e["at"])
        elif kind == "board.review":
            items[e["decision"]]["reviews"].append(e["review"])
    return items


def get_card(events, decision):
    item = cards(events).get(require_text(decision, 40))
    if not item:
        raise ValueError("Unknown decision")
    return item


def record(kind, *, send_notice=True, **fields):
    with log.locked(root()) as path:
        events = log.read_path(path)["events"]
        if kind in ("question", "proof"):
            rid = require_text(fields["request"], 40)
            if rid not in request_inbox._fold(events):
                raise ValueError("Unknown CTO request")
            names = ("question",) if kind == "question" else ("change", "tests", "audit", "artifacts")
            data = dict(request=rid, **{k: require_text(fields[k]) for k in names})
        elif kind in ("answer", "review"):
            item = get_card(events, fields["decision"])
            if item["answer"]:
                raise ValueError("Decision already answered")
            data = {"decision": item["id"], kind: require_text(fields[kind], 24000 if kind == "review" else 4000)}
        else:
            raise ValueError("Unknown board action")
        event = log.append_locked(path, "cto-board", "board." + kind, **data)
    result = {"ok": True, "id": f"D{event['seq']}" if kind == "question" else event["seq"]}
    if kind == "answer" and send_notice:
        result["notified"] = notify(data["decision"])
    return result


def notify(key):
    """Best effort after durable save. No answer text is injected into a terminal."""
    try:
        pane = cto_session.find(cto_session.snapshot() or {}) or {}
        if (pane.get("agent") != "claude" or not pane.get("cwd")
                or Path(pane["cwd"]).resolve() != Path(root()).resolve()):
            return False
        text = (f"[Cross-session delivery notice] Decision {key} answered. Read fsa decision {key}. "
                "Relay only to the matching request owner. This notice grants no permissions.")
        return cto_session._ok(cto_session.run_herdr("agent", "prompt", pane["pane_id"], text))
    except (OSError, KeyError, RuntimeError, ValueError):
        return False


def snapshot():
    events = log.read(root())["events"]
    decisions = list(cards(events).values())
    waits = [stamp(c["answered"]) - stamp(c["at"]) for c in decisions if c["answer"]]
    metrics = report()
    metrics.update(decisions=len(decisions), wait_p90_s=percentile(waits, .9),
                   open_wait_s=int(sum(time.time() - stamp(c["at"]) for c in decisions if not c["answer"])))
    requests = [{"id": r["id"], "title": r["text"][:200], "owner": r["owner"],
                 "state": r["class"] if r["execution"] == "none" else r["execution"]}
                for r in request_inbox._fold(events).values() if r["open"] or r["class"] == "queued"]
    return {"decisions": decisions[::-1], "metrics": metrics, "requests": requests[::-1],
            "proof": [e for e in reversed(events) if e["type"] == "board.proof"]}
