"""What T3 knows about threads and worktrees, read only. T3 stays the owner of both."""
import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

THREADS = "orchestration_v2_projection_threads"
ROOT = "CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.lineage.rootThreadId') END"
LIVE_RUNS = ("queued", "preparing", "starting", "running", "waiting")
ENDED_RUNS = ("completed", "failed", "cancelled", "interrupted")


def home():
    return Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3").resolve()


def owner(thread):
    """The same identity task_tracking.thread_session gives the thread's lead."""
    return "t3-" + hashlib.sha256(f"{home()}\0{thread}".encode()).hexdigest()


@contextmanager
def _database():
    path = home() / "userdata/statev2.sqlite"
    if not path.is_file():
        yield None
        return
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=2)
    try:
        yield db
    finally:
        db.close()


def _query(sql, *values):
    """Rows, or None when T3's database is missing or unreadable."""
    try:
        with _database() as db:
            return db.execute(sql, values).fetchall() if db else None
    except sqlite3.Error:
        return None


def _expected():
    """Whether T3 is in use here: then a database that is missing or unreadable is a gap, not the absence of T3."""
    return bool(os.environ.get("T3CODE_THREAD_ID")) or (home() / "userdata").exists()


def _lineage(thread):
    """(parent, relationship, root), or None when T3 does not know the thread or cannot be read."""
    rows = _query("SELECT json_extract(payload_json, '$.lineage.parentThreadId'), "
                  "json_extract(payload_json, '$.lineage.relationshipToParent'), "
                  f"json_extract(payload_json, '$.lineage.rootThreadId') FROM {THREADS} WHERE thread_id = ?", thread)
    return rows[0] if rows else None


def is_child(thread):
    """True for a thread another thread delegated work to; None when nobody can say."""
    if not thread:
        return False
    lineage = _lineage(thread)
    return None if lineage is None else lineage[1] == "subagent"


def delegation(thread):
    """(parent, what the parent sent, newest first) of a delegated thread, (None, []) of any other; None when T3 cannot say."""
    lineage = _lineage(thread)
    if lineage is None:
        return None
    parent, relationship, _ = lineage
    if relationship != "subagent" or not parent:
        return None, []
    rows = _query("SELECT json_extract(payload_json, '$.text') FROM orchestration_v2_projection_messages "
                  "WHERE thread_id = ? AND role = 'user' AND json_valid(payload_json) "
                  "AND json_extract(payload_json, '$.createdBy') = 'agent' AND json_extract(payload_json, '$.senderThreadId') = ? "
                  "ORDER BY created_at DESC, rowid DESC", thread, parent)
    return None if rows is None else (parent, [text for text, in rows if text])


def descendants(thread):
    """Ids of the delegated threads below `thread`."""
    rows = _query(f"SELECT thread_id, json_extract(payload_json, '$.lineage.parentThreadId') FROM {THREADS} "
                  f"WHERE {ROOT} = ? AND CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.lineage.relationshipToParent') END = 'subagent'",
                  (_lineage(thread) or (None, None, thread))[2]) or []
    children, found, todo = {}, [], [thread]
    for child, parent in rows:
        children.setdefault(parent, []).append(child)
    while todo:
        new = [child for child in children.get(todo.pop(), []) if child not in found]
        found += new
        todo += new
    return found


def running(thread):
    """Whether a run of the thread is active; None when T3 cannot say or uses a status nobody knows here."""
    rows = _query("SELECT DISTINCT status FROM orchestration_v2_projection_runs WHERE thread_id = ?", thread)
    if rows is None:
        return None
    found = {status for status, in rows}
    return True if found & set(LIVE_RUNS) else None if found - set(ENDED_RUNS) else False


def damaged():
    """Whether T3 holds thread records nobody can read: one of them may be a worker of this task or bind a worktree."""
    rows = _query(f"SELECT 1 FROM {THREADS} WHERE deleted_at IS NULL AND NOT json_valid(payload_json) LIMIT 1")
    return bool(rows)


def created_at(thread):
    rows = _query(f"SELECT created_at FROM {THREADS} WHERE thread_id = ?", thread) if thread else None
    return rows[0][0] if rows else None


def bound():
    """Worktrees T3 binds a thread to; None when T3 is in use here and cannot say."""
    rows = _query("SELECT DISTINCT CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.worktreePath') END "
                  f"FROM {THREADS} WHERE deleted_at IS NULL")
    if rows is None:
        return None if _expected() else set()
    return None if damaged() else {path for path, in rows if path}


def manages(path, known=False):
    """Whether T3 created this worktree or binds a thread to it; None when nobody can say. `known`: an earlier answer of `bound`."""
    path = os.path.realpath(path)
    if path.startswith(f"{home()}/worktrees/"):
        return True
    paths = bound() if known is False else known
    return None if paths is None else path in paths


def of_codex(session):
    """The T3 thread that runs a native Codex session: a Codex hook sees T3CODE_HOME but not the thread."""
    native = "CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.nativeThreadRef.nativeId') END"
    rows = _query("SELECT thread_id FROM orchestration_v2_projection_provider_threads "
                  f"WHERE driver = 'codex' AND {native} = ? AND {native} IS NOT NULL LIMIT 1", session)
    return rows[0][0] if rows else None


def codex_sessions(threads):
    """Native Codex sessions these T3 threads ran; None stands for one T3 cannot name, None alone when it cannot say at all."""
    native = "CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.nativeThreadRef.nativeId') END"
    rows = _query(f"SELECT DISTINCT {native} FROM orchestration_v2_projection_provider_threads WHERE driver = 'codex' "
                  f"AND thread_id IN ({', '.join('?' * len(threads))})", *threads) if threads else []
    return None if rows is None else [row[0] for row in rows]


def user_messages(thread):
    """[(id, text, created at)] the user himself wrote in a thread: T3 marks what agents and schedules send. None when unreadable."""
    return _query("SELECT message_id, json_extract(payload_json, '$.text'), created_at FROM orchestration_v2_projection_messages "
                  "WHERE thread_id = ? AND role = 'user' AND json_valid(payload_json) "
                  "AND json_extract(payload_json, '$.createdBy') = 'user' ORDER BY created_at", thread)
