"""Session-local mirrors of Claude Code tasks and their completion evidence gate."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))

import request_inbox
import task_evidence
import task_lifecycle
import task_rules
import task_tracking
from task_tracking import SID, _atomic, _lock, _state_dir


def _path(session_id):
    if not isinstance(session_id, str) or not SID.fullmatch(session_id):
        raise ValueError("Invalid mirror session id")
    return _state_dir() / "mirror" / f"{session_id}.json"


def load(session_id):
    try:
        data = json.loads(_path(session_id).read_text())
        return data if isinstance(data, dict) and isinstance(data.get("tasks"), list) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _task(raw, description=""):
    if not isinstance(raw, dict):
        raise ValueError("Invalid task")
    task_id, subject = raw.get("id"), raw.get("subject")
    status, blockers = raw.get("status", "pending"), raw.get("blockedBy", [])
    description = raw.get("description", description)
    if not isinstance(task_id, str) or not task_id or not isinstance(subject, str):
        raise ValueError("Invalid task identity")
    if status not in ("pending", "in_progress", "completed"):
        raise ValueError("Invalid task status")
    if not isinstance(description, str) or not isinstance(blockers, list):
        raise ValueError("Invalid task details")
    if any(not isinstance(value, str) for value in blockers):
        raise ValueError("Invalid blockers")
    return dict(id=task_id, subject=subject, description=description,
                status=status, blockedBy=sorted(set(blockers)))


def _updated(tasks, inputs, response):
    if response.get("success") is not True:
        raise ValueError("Unsuccessful update")
    task_id = inputs.get("taskId")
    if not isinstance(task_id, str) or response.get("taskId") != task_id:
        raise ValueError("Invalid update identity")
    if task_id not in tasks:
        raise ValueError("Unknown task")
    if inputs.get("status") == "deleted":
        del tasks[task_id]
        return tasks
    fields = response.get("updatedFields")
    if not isinstance(fields, list):
        raise ValueError("Invalid updated fields")
    task = dict(tasks[task_id])
    if "statusChange" in response or "status" in fields:
        task["status"] = response["statusChange"]["to"]
    for field in ("subject", "description"):
        if field in fields:
            task[field] = inputs[field]
    if "addBlockedBy" in fields:
        additions = inputs["addBlockedBy"]
        if not isinstance(additions, list):
            raise ValueError("Invalid blockers")
        task["blockedBy"] = task["blockedBy"] + additions
    tasks[task_id] = _task(task)
    return tasks


def _apply(payload, tasks):
    response = payload.get("tool_response")
    if not isinstance(response, dict) or response.get("success") is False:
        raise ValueError("Invalid response")
    name = payload.get("tool_name")
    if name == "TaskCreate":
        task = _task({**response["task"], "status": "pending", "blockedBy": []})
        tasks[task["id"]] = task
    elif name == "TaskUpdate":
        tasks = _updated(tasks, payload["tool_input"], response)
    elif name == "TaskList":
        if not isinstance(response.get("tasks"), list):
            raise ValueError("Invalid task list")
        if any(not isinstance(raw, dict) or not {"id", "subject", "status", "blockedBy"} <= raw.keys()
               for raw in response["tasks"]):
            raise ValueError("Incomplete task list")
        listed = [_task(raw, tasks.get(raw.get("id"), {}).get("description", ""))
                  for raw in response["tasks"]]
        tasks = {task["id"]: task for task in listed}
        if len(tasks) != len(listed):
            raise ValueError("Duplicate task id")
    else:
        raise ValueError("Unknown tool")
    if len(tasks) > 200:
        raise ValueError("Too many tasks")
    return sorted(tasks.values(), key=lambda task: task["id"])


def record(payload):
    try:
        session_id = payload.get("session_id")
        path = _path(session_id)
        with _lock(path.parent, path):
            previous = load(session_id)
            tasks = {task["id"]: task for task in previous.get("tasks", [])}
            changed = _apply(payload, tasks)
            if previous and changed == previous["tasks"]:
                return 0
            data = dict(session_id=session_id, tasks=changed,
                        updated=datetime.now(timezone.utc).isoformat())
            _atomic(path, json.dumps(data, ensure_ascii=False) + "\n")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return 0


def as_ledger(session_id):
    data = load(session_id)
    if not data:
        return {}
    tasks = data["tasks"]
    open_ids = {task["id"] for task in tasks if task["status"] != "completed"}
    items = []
    for task in tasks:
        blockers = [value for value in task["blockedBy"] if value in open_ids]
        items.append(dict(id=task["id"], title=task["subject"],
                          status="done" if task["status"] == "completed" else task["status"],
                          note="Blocked by: " + ", ".join(blockers) if blockers else "",
                          owner="", activity="", active_until="", is_active=False))
    counts = {status: sum(item["status"] == status for item in items)
              for status in task_rules.LEGACY_STATUSES}
    return dict(format="builtin", title="Built-in tasks", updated=data["updated"],
                items=items, counts=counts, total=len(items), completed=counts["done"], active=0)


def beside(session_id, tracking):
    """The built-in list shown next to a session's tracked list, empty when that list already is the built-in one."""
    return {} if (tracking or {}).get("format") == "builtin" else as_ledger(session_id)


def _handoff():
    directory = _state_dir() / "mirror" / "handoff"
    for path in directory.glob("*.json"):
        if time.time() - path.stat().st_mtime > 300:
            path.unlink(missing_ok=True)
    identity = task_lifecycle._own_identity()
    return directory / f"{identity[0]}-{identity[1]}.json" if identity else None


def _owns_unfinished_work(cwd, session_id):
    if not cwd:
        return False
    if any(issue["owner"] == session_id and issue["status"] in ("open", "in_progress")
           for issue in request_inbox.issues(cwd)):
        return True
    return any(entry["owner"] == session_id and entry["_done"] is None
               for entry in request_inbox.open_requests(cwd))


def session_end(payload):
    try:
        if payload.get("reason") != "clear":
            return 0
        session_id = payload.get("session_id")
        _path(session_id)
        path = _handoff()
        cwd = payload.get("cwd")
        if path is not None and (load(session_id) or _owns_unfinished_work(cwd, session_id)):
            with _lock(path.parent, path):
                _atomic(path, json.dumps({"session_id": session_id}) + "\n")
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return 0


def session_start(payload):
    try:
        if payload.get("source") != "clear":
            return 0
        session_id = payload.get("session_id")
        destination = _path(session_id)
        path = _handoff()
        if path is None:
            return 0
        with _lock(path.parent, path):
            record = json.loads(path.read_text())
            path.unlink()
            data = load(record["session_id"])
            if data:
                data["session_id"] = session_id
                with _lock(destination.parent, destination):
                    _atomic(destination, json.dumps(data, ensure_ascii=False) + "\n")
            # After the mirror copy, so a coordination-log failure cannot drop the task list carry-over.
            if payload.get("cwd"):
                request_inbox.transfer_issues(payload["cwd"], record["session_id"], session_id)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return 0


def completed(payload):
    try:
        bound = task_lifecycle._bound_ledger(payload.get("session_id"))
        subject = payload.get("task_subject")
        if bound is None or not isinstance(subject, str):
            return 0
        root, path = bound
        text = task_tracking._read(path)
        if task_tracking._format(text)[0] != "v2":
            return 0
        items, _start, _end = task_tracking._parse(text)
        item = next((row for row in items if not row.get("parent") and
                     re.match(re.escape(row["id"]) + r"(?=:| )", subject)), None)
        if item is None:
            return 0
        block = task_evidence.load_block(text)
        if item["id"] not in block["deliverables"]:
            return 0
        report = task_evidence.build_report(root, block, item["id"], path)
        if not report["ok"]:
            for line in report["blocking"]:
                print(f"{item['id']}: {line}", file=sys.stderr)
            return 2
    except Exception as error:
        print(f"Task mirror completion check: {error}", file=sys.stderr)
    return 0


def main(argv=None):
    commands = {"record": record, "session-end": session_end,
                "session-start": session_start, "completed": completed}
    try:
        args = sys.argv[1:] if argv is None else argv
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or len(args) != 1 or args[0] not in commands:
            return 0
        return commands[args[0]](payload)
    except (ValueError, OSError):
        return 0


if __name__ == "__main__":
    sys.exit(main())
