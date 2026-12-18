"""Bind an interactive Codex thread when herdr detects the CLI but omits agent_session."""
import json
import os
from pathlib import Path
import shlex
import tempfile
import time

import cto_session
import procinfo
import request_inbox
import scope_cards


def foreground(pane, run=cto_session.run_herdr):
    result = run("pane", "process-info", "--pane", pane)
    if not cto_session._ok(result):
        return None
    try:
        processes = json.loads(result.stdout)["result"]["process_info"]["foreground_processes"]
        pid, = [p["pid"] for p in processes if p["name"] == "codex"]
        start = procinfo.start_time(pid)
        return [pid, start] if start else None
    except (KeyError, ValueError, TypeError, OSError):
        return None


def restore(snapshot, run):
    missing = {p["pane_id"]: p for p in snapshot.get("panes", [])
               if p.get("agent") == "codex" and not p.get("agent_session")}
    if not missing:
        return
    for card in scope_cards.list_cards():
        pane = missing.get(card.get("codex_pane"))
        if (pane and card.get("codex_process") and card.get("started_by") == "cto"
                and card["codex_process"] == foreground(pane["pane_id"], run)):
            pane["agent_session"] = {"value": card["session_id"]}


def wait(pane, run, sleep, timeout):
    deadline = time.monotonic() + timeout
    process = None
    with tempfile.TemporaryDirectory(prefix="cto-thread-") as folder:
        out = Path(folder) / "id"
        while time.monotonic() < deadline:
            snap = cto_session.snapshot(run) or {}
            live = next((p for p in snap.get("panes", []) if p["pane_id"] == pane), {})
            if live.get("agent") == "codex" and live.get("agent_status") in ("idle", "done"):
                sid = (live.get("agent_session") or {}).get("value")
                if sid:
                    return sid, foreground(pane, run)
                if process is None:
                    process = foreground(pane, run)
                    if process:
                        cmd = 'printf %s "$CODEX_THREAD_ID" > ' + shlex.quote(str(out))
                        if not cto_session._ok(run("agent", "prompt", pane,
                                                  f"Register with the CTO. Run only `{cmd}` then finish this turn.")):
                            break
                elif out.is_file() and process == foreground(pane, run):
                    sid = out.read_text().strip()
                    if request_inbox.SESSION_ID_RE.fullmatch(sid):
                        return sid, process
            sleep(2)
    return None, None


def assigned(pane, sid):
    card = scope_cards.read(sid) or {}
    return bool(pane and pane.get("agent") == "codex" and card.get("engine") == "codex"
                and card.get("started_by") == "cto" and card.get("codex_pane") == pane.get("pane_id")
                and (pane.get("agent_session") or {}).get("value") == sid
                and os.environ.get("CODEX_THREAD_ID") == sid)
