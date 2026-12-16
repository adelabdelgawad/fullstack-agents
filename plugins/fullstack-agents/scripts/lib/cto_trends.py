"""Two adjacent rolling windows, grouped by event time. Null means no sample."""
import time

import coordination_log as log
import cto_delivery as delivery
import request_inbox


def compare(days=14, now=None):
    if not 1 <= days <= 365:
        raise ValueError("Expected 1 to 365 days per window")
    end = time.time() if now is None else now
    span = days * 86400
    events = log.read(delivery.root())["events"]
    requests = request_inbox._fold(events)
    return {"days": days, "current": window(events, requests, end - span, end),
            "previous": window(events, requests, end - span * 2, end - span)}


def window(events, requests, start, end):
    durations, waits, receipts = [], [], []
    seen, sent, questions = set(), {}, {}
    totals = dict(attempts=0, redispatches=0, ambiguous=0, answers=0,
                  model_attempts=0, findings=0, rework=0)
    for e in events:
        kind, rid = e.get("type"), e.get("id")
        if not e.get("at"):
            continue
        at = delivery.stamp(e["at"])
        included = start <= at < end
        if kind == "cto.sent":
            sent[e["token"]] = at
            if included:
                totals["attempts"] += 1
                totals["redispatches"] += int(rid in seen)
            seen.add(rid)
        if kind == "board.question":
            questions[f"D{e['seq']}"] = at
        if not included:
            continue
        if kind == "cto.received" and e["token"] in sent:
            receipts.append(at - sent[e["token"]])
        elif kind == "board.answer" and e["decision"] in questions:
            waits.append(at - questions[e["decision"]])
            totals["answers"] += 1
        elif kind == "request.classified" and e.get("as") == "ambiguous":
            totals["ambiguous"] += 1
        elif kind == "board.outcome":
            totals["model_attempts"] += 1
            for key in ("findings", "rework"):
                totals[key] += e[key]
    for r in requests.values():
        if r["execution"] == "done" and start <= delivery.stamp(r["done_at"]) < end:
            durations.append(delivery.stamp(r["done_at"]) - delivery.stamp(r["at"]))
    return dict(totals, completed=len(durations), median_s=delivery.percentile(durations, .5),
                p90_s=delivery.percentile(durations, .9), receipt_p90_s=delivery.percentile(receipts, .9),
                decision_wait_s=round(sum(waits), 2), decision_p90_s=delivery.percentile(waits, .9))
