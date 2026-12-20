#!/usr/bin/env python3
"""Whether a dispatched run can still edit files: running, stopped, uncertain, or legacy (a v1 record)."""
import json
import os
import signal
import sqlite3
import sys
from pathlib import Path

# `-I` (used by codex-task.sh) drops the script's own directory from sys.path; procinfo lives beside it.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import procinfo  # noqa: E402

# Codex may run tool commands through a shared app-server and code-mode host instead of the exec process.
DELEGATES = ("codex-code-mode-host", "app-server")
# An executor first seen this long after the engine recorded completion serves a later session, not the run.
LATE_EXECUTOR_GRACE = 600


def _started_after(pid, moment):
    start = procinfo.started_at(pid)
    return start is not None and start > moment


def _read(path, mode="r"):
    try:
        with open(path, mode) as fh:
            return fh.read()
    except OSError:
        return None


def process_start(pid):
    """The kernel's starttime (clock ticks since boot) for `pid`, or None when it is not running; a dispatcher_pid
    whose starttime no longer matches the one recorded at dispatch is a reused pid, not the same process."""
    try:
        start = procinfo.start_time(pid)
    except (OSError, ValueError):
        return None
    return None if start is None else str(start)


def _processes():
    """(pid, ppid, cmdline, cwd, environ-or-None) for every visible process of this user."""
    out = []
    for pid in procinfo.pids():
        if not procinfo.owned_by_me(pid):
            continue
        cmd = " ".join(procinfo.cmdline(pid) or ()).strip()
        env = procinfo.environ(pid)
        out.append((pid, procinfo.parent(pid) or 0, cmd, procinfo.cwd(pid), None if env is None else b"\0".join(env)))
    return out


def _descendants(procs, roots):
    children, found, todo = {}, set(), list(roots)
    for pid, ppid, *_ in procs:
        children.setdefault(ppid, []).append(pid)
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in found:
                found.add(child)
                todo.append(child)
    return found


def _under(path, root):
    return bool(path) and (path == root or path.startswith(root.rstrip("/") + "/"))


def editing_processes(run_id, root, pgid=None, engine=""):
    """Processes that may still edit for this run; `unreadable` counts candidates whose environment is hidden."""
    procs, marker = _processes(), f"FSA_RUN_ID={run_id}".encode()
    by_pid = {p[0]: p for p in procs}
    # The asking process and its ancestors (e.g. the dispatcher collecting its own run) are not editors.
    me = os.getpid()
    while me in by_pid:
        me = by_pid.pop(me)[1]
    procs = [p for p in procs if p[0] in by_pid]
    hits, unreadable = set(), 0
    for pid, ppid, cmd, cwd, env in procs:
        if env is None:
            unreadable += _under(cwd, root)
        elif marker in env.split(b"\0"):
            hits.add(pid)
    if pgid:
        hits.update(pid for pid in by_pid if procinfo.process_group(pid) == pgid)
    delegated = set()
    if engine == "codex":
        hosts = [p[0] for p in procs if any(d in p[2] for d in DELEGATES) and "codex" in p[2]]
        delegated = {pid for pid in _descendants(procs, hosts) if _under(by_pid[pid][3], root)}
    return sorted(hits), sorted(delegated), unreadable


def codex_completed(session_id, codex_home):
    if not session_id:
        return None
    files = sorted(Path(codex_home, "sessions").glob(f"*/*/*/rollout-*{session_id}*.jsonl"))
    if not files:
        return None
    for line in (_read(files[-1]) or "").splitlines():
        if '"task_complete"' in line:
            return True
    return False


def opencode_completed(session_id, db):
    if not session_id or not Path(db).exists():
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        rows = con.execute("select data from message where session_id=? order by time_created", (session_id,)).fetchall()
    except sqlite3.Error:
        return None
    last = [json.loads(r[0]) for r in rows if json.loads(r[0]).get("role") == "assistant"][-1:]
    return bool(last and last[0].get("time", {}).get("completed") and last[0].get("finish"))


def claude_completed(log):
    text = _read(log)
    if text is None:
        return None
    return any('"type":"result"' in line or '"type": "result"' in line for line in text.splitlines())


def finished_at(meta, runs, run_id):
    """Epoch seconds of the engine's completion record (rollout or exit file); None when unknown."""
    records = []
    if meta.get("engine") == "codex" and meta.get("engine_session_id"):
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        records = sorted(home.glob(f"sessions/*/*/*/rollout-*{meta['engine_session_id']}*.jsonl"))[-1:]
    records.append(Path(runs) / f"{run_id}.engine_exit")
    for record in records:
        try:
            return record.stat().st_mtime
        except OSError:
            continue
    return None


def engine_completed(meta, runs, run_id):
    engine, sid = meta.get("engine"), meta.get("engine_session_id")
    if engine == "codex":
        return codex_completed(sid, os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    if engine == "grok":
        data = os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")
        return opencode_completed(sid, Path(data) / "opencode" / "opencode.db")
    if engine == "claude":
        return claude_completed(Path(runs) / f"{run_id}.log")
    return None


def run_state(runs, run_id):
    runs = Path(runs)
    meta_text = _read(runs / f"{run_id}.meta.json")
    meta = json.loads(meta_text) if meta_text else {}
    if meta.get("schema", 1) < 2:
        return {"state": "legacy", "reasons": ["v1 record: callers apply the log-recency rule"]}
    root = meta.get("cwd") or meta.get("root") or ""
    hits, delegated, unreadable = editing_processes(run_id, root, meta.get("runner_pgid"), meta.get("engine", ""))
    if hits:
        return {"state": "running", "processes": hits, "reasons": ["processes carry the run marker or group"]}
    done = engine_completed(meta, runs, run_id)
    end = finished_at(meta, runs, run_id) if done else None
    if end is not None:
        delegated = [pid for pid in delegated if not _started_after(pid, end + LATE_EXECUTOR_GRACE)]
    reasons = []
    if delegated:
        reasons.append(f"delegated executor processes under the root: {delegated}")
    if unreadable:
        reasons.append(f"{unreadable} process(es) under the root hide their environment")
    if done is None:
        reasons.append("engine completion record unavailable")
    elif not done:
        reasons.append("engine record shows no completion")
    if (runs / f"{run_id}.released").exists() and not delegated and not unreadable:
        return {"state": "stopped", "reasons": ["explicitly released after process checks"]}
    return {"state": "uncertain" if reasons else "stopped", "processes": delegated, "reasons": reasons}


def release(runs, run_id, confirm):
    """Release only when nothing can still edit; `confirm` overrides a missing engine record, never live processes."""
    state = run_state(runs, run_id)
    if state["state"] == "running" or state.get("processes"):
        return 2, f"refused: processes may still edit: {state.get('processes')}"
    if state["state"] == "uncertain" and not confirm:
        return 2, "refused: " + "; ".join(state["reasons"]) + " (re-run with --confirm after checking)"
    if any("hide their environment" in r for r in state.get("reasons", [])):
        return 2, "refused: processes under the root hide their environment"
    Path(runs, f"{run_id}.released").write_text(json.dumps({"reasons": state.get("reasons", [])}) + "\n")
    import run_panes
    run_panes.close(runs, run_id)
    return 0, f"released ({state['state']})"


def main(argv):
    if len(argv) >= 3 and argv[0] == "state":
        print(json.dumps(run_state(argv[1], argv[2])))
        return 0
    if len(argv) >= 3 and argv[0] in ("pids", "signal"):
        meta = json.loads(_read(Path(argv[1], f"{argv[2]}.meta.json")) or "{}")
        hits, _, _ = editing_processes(argv[2], meta.get("cwd") or meta.get("root") or "", meta.get("runner_pgid"))
        if argv[0] == "pids":
            print("\n".join(map(str, hits)))
            return 0
        sig = getattr(signal, f"SIG{argv[3] if len(argv) > 3 else 'TERM'}")
        for pid in hits:
            try:
                os.kill(pid, sig)
            except OSError:
                continue
        return 0
    if len(argv) >= 3 and argv[0] == "release":
        code, message = release(argv[1], argv[2], "--confirm" in argv[3:])
        print(message)
        return code
    if len(argv) >= 2 and argv[0] == "pid-start":
        print(process_start(argv[1]) or "")
        return 0
    print("usage: liveness.py state|pids|signal|release|pid-start <runs-dir> <run-id> [SIG|--confirm]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
