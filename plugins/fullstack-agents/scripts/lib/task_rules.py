"""Pure lifecycle rules shared by task-ledger consumers."""
from collections import Counter
from datetime import datetime, timezone

LEGACY_STATUSES = ("pending", "in_progress", "blocked", "done", "skipped", "canceled")
V2_STATUSES = ("pending", "in_progress", "verifying", "blocked", "scheduled", "done", "skipped", "canceled")
OPEN = frozenset(("pending", "in_progress", "verifying", "blocked", "scheduled"))
TERMINAL = frozenset(("done", "skipped", "canceled"))
HOLDS_TURN = frozenset(("pending", "in_progress", "verifying"))


def validate_parents(items):
    by_id = {item["id"]: item for item in items}
    parents = {item["parent"] for item in items if item.get("parent")}
    for item in items:
        parent_id = item.get("parent", "")
        if not parent_id:
            continue
        if parent_id == item["id"]:
            raise ValueError(f"Task {item['id']} cannot parent itself")
        parent = by_id.get(parent_id)
        if parent is None:
            raise ValueError(f"Unknown parent task ID: {parent_id}")
        if parent.get("parent"):
            raise ValueError(f"Child task {parent_id} cannot be a parent")
        if item["id"] in parents:
            raise ValueError(f"Parent task {item['id']} cannot be given a parent")


def validate_open_steps(items):
    by_id = {item["id"]: item for item in items}
    invalid = [(item["id"], item["parent"]) for item in items
               if item.get("parent") and item["status"] in OPEN and by_id[item["parent"]]["status"] in TERMINAL]
    if invalid:
        rows = ", ".join(f"step {step} / parent {parent}" for step, parent in invalid)
        raise ValueError(
            f"Open steps cannot have terminal parents: {rows}; reopen the parent "
            f"(set --status in_progress --reason …) or close the steps first"
        )


def counts(items, version):
    statuses = V2_STATUSES if version == "v2" else LEGACY_STATUSES
    status_counts = dict.fromkeys(statuses, 0)
    status_counts.update(Counter(item["status"] for item in items))
    if version == "legacy":
        return status_counts, {"total": len(items), "completed": status_counts["done"]}
    deliverables = [item for item in items if not item.get("parent")]
    included = [item for item in deliverables if item["status"] not in ("skipped", "canceled")]
    steps = [item for item in items if item.get("parent")]
    return status_counts, {
        "total": len(included), "completed": sum(item["status"] == "done" for item in included),
        "deliverables": _group(included, statuses), "steps": _group(steps, statuses),
    }


def _group(items, statuses):
    values = dict.fromkeys(statuses, 0)
    values.update(Counter(item["status"] for item in items))
    return {"total": len(items), "completed": values["done"], "counts": values}


def _epoch(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.timestamp() if parsed.tzinfo else None
    except (ValueError, OverflowError, TypeError):
        return None


def _live_lease(item, now):
    if item["status"] not in ("in_progress", "verifying") or not item.get("owner") or item["owner"] == "lead":
        return False
    if "is_active" in item:
        return bool(item["is_active"])
    deadline = _epoch(item.get("active_until"))
    return deadline is not None and deadline > now


def _external_entry(identifier, entry):
    info = {"id": identifier, "text": entry["text"], "rows": entry["rows"],
            "class": "dependency" if entry["kind"] == "row" else entry.get("class", "other")}
    if entry.get("class") == "capacity":
        info["engine"], info["until"] = entry.get("engine", ""), entry.get("until", "")
        if entry.get("offer"):
            info["offer"] = entry["offer"]
    return info


WAITING_KINDS = frozenset(("worker", "row"))


def row_wait(open_blockers):
    """Display status of a `blocked` row from its open blockers, shared by every dashboard count and colour.

    Only a user question or an external (capacity, infrastructure, other) condition makes a row blocked. A row
    whose open blockers are all worker blockers (any text) or row dependencies is waiting, not blocked:
    ("waiting_worker", "worker") or ("waiting_row", "<row ids>[, worker]"). Returns None when the row is blocked.
    """
    if not open_blockers or any(e["kind"] not in WAITING_KINDS for e in open_blockers):
        return None
    rows = sorted({e["text"] for e in open_blockers if e["kind"] == "row"})
    worker = ["worker"] if any(e["kind"] == "worker" for e in open_blockers) else []
    return ("waiting_row" if rows else "waiting_worker"), ", ".join(rows + worker)


def apply_display_status(tracking):
    """Mark each blocked row that only waits (row_wait) with display_status/waiting_on and move it from the
    blocked count to its own `waiting` count: no view counts it as blocked, and none counts it as in progress,
    because nothing is working on a row that waits."""
    items, blockers = tracking.get("items") or [], tracking.get("blockers") or {}
    moved = 0
    for item in items:
        if item["status"] != "blocked":
            continue
        wait = row_wait([e for e in blockers.values() if e.get("status", "open") == "open" and item["id"] in e["rows"]])
        if wait:
            item["display_status"], item["waiting_on"] = wait
            moved += 1
    if moved:
        counts = dict(tracking["counts"])
        counts["blocked"] = max(0, counts.get("blocked", 0) - moved)
        counts["waiting"] = counts.get("waiting", 0) + moved
        tracking["counts"] = counts


STALE_NOTE_SECONDS = 15 * 60
NOTE_EVENTS = frozenset(("add", "note"))
PROGRESS_EVENTS = frozenset(("status", "check_start", "check_finish", "accept", "done_gate", "attribute"))


def mark_stale_notes(items, log_lines, now, max_age=STALE_NOTE_SECONDS):
    """Flag an open row's note as stale (`note_stale`, `note_age` seconds) when it is older than max_age and the
    row's checks or status moved on after it, so a view does not present an old plan step as the current work."""
    noted, moved = {}, {}
    for line in log_lines:
        parts = line.split(" ", 4)
        if len(parts) < 4 or parts[0] != "-":
            continue
        at = _epoch(parts[1])
        if at is None:
            continue
        if parts[3] in NOTE_EVENTS:
            noted[parts[2]] = at
        elif parts[3] in PROGRESS_EVENTS:
            moved[parts[2]] = at
    for item in items:
        note_at, moved_at = noted.get(item["id"]), moved.get(item["id"])
        if (item["status"] in OPEN and item.get("note") and note_at and moved_at and moved_at > note_at
                and now - note_at > max_age):
            item["note_stale"], item["note_age"] = True, int(now - note_at)


def apply_live_shell(tracking, shell_labels):
    """A lead row in progress with no reported activity shows the lead's newest running background shell as its
    activity (`live_activity`): that shell is the work actually under way."""
    if not shell_labels:
        return
    for item in tracking.get("items") or []:
        if (item["status"] in ("in_progress", "verifying") and item.get("owner") in ("", "lead", None)
                and not item.get("activity")):
            item["live_activity"] = shell_labels[0]


def session_state(items, blockers, now):
    """§13.3 as reduced by §13.10: one derived state plus the lists that explain it."""
    open_items = [item for item in items if item["status"] in OPEN]
    if not open_items:
        return {"state": "done", "executable": [], "questions": [], "workers": [], "external": [], "scheduled": []}
    open_blockers = {bid: entry for bid, entry in blockers.items() if entry["status"] == "open"}
    questions = [{"id": bid, "text": e["text"], "why": e["why"], "rows": e["rows"]}
                 for bid, e in sorted(open_blockers.items()) if e["kind"] == "user"]
    workers = [{"id": bid, "text": e["text"], "rows": e["rows"]}
               for bid, e in sorted(open_blockers.items()) if e["kind"] == "worker"]
    external = [_external_entry(bid, e) for bid, e in sorted(open_blockers.items()) if e["kind"] in ("external", "row")]
    live_workers = [{"row": item["id"], "owner": item["owner"], "activity": item["activity"]}
                    for item in open_items if _live_lease(item, now)]
    executable = [item["id"] for item in open_items
                  if item["status"] not in ("blocked", "scheduled") and not _live_lease(item, now)]
    if executable:
        state = "executable"
    elif live_workers or workers:
        state = "waiting_worker"
    elif questions:
        state = "waiting_user"
    else:
        state = "waiting_external"
    scheduled = [{"row": item["id"], "title": item.get("title", ""), "note": item.get("note", "")}
                 for item in open_items if item["status"] == "scheduled"]
    return {"state": state, "executable": executable, "questions": questions,
            "workers": workers + live_workers, "external": external, "scheduled": scheduled}


def log_line(identifier, event, **values):
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    fields = " ".join(f'{key}="{_quote(str(value))}"' for key, value in values.items())
    return f"- {stamp} {identifier or '-'} {event}" + (f" {fields}" if fields else "") + "\n"


def _quote(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
