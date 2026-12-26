"""Scope cards shared by Claude workers and implementer dispatches."""
import os
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scope_cards  # noqa: E402


def repository(cwd):
    return scope_cards._git(cwd, "rev-parse", "--show-toplevel") or str(cwd)


def default_name(role, run):
    return f"{role}-{run.split('-')[-1]}"


def start(session_id, cwd, role, scope, run, pane="", name=""):
    first_line = scope.partition("\n")[0][:200]
    return scope_cards.write({
        "session_id": session_id, "name": name or default_name(role, run),
        "cwd": str(cwd), "repository": repository(cwd), "host": socket.gethostname(),
        "branch": scope_cards._git(cwd, "branch", "--show-current"),
        "scope": f"worker {role}: {first_line}",
        "draft": False, "paths": [], "source": "worker", "role": "worker", "worker_role": role,
        "started_by": os.getenv("CLAUDE_CODE_SESSION_ID") or os.getenv("CLAUDE_SESSION_ID") or os.getenv("CODEX_THREAD_ID") or "",
        "run": run, "pane": pane, "state": "active", "requests": [], "last_active": scope_cards._now(),
    })


def finish(session_id):
    """The worker result must survive even if coordination storage is unavailable."""
    try:
        card = scope_cards.read(session_id)
        if not card or card.get("finish_reported"):
            return
        card.update(state="done", last_active=scope_cards._now(), finish_reported=False)
        scope_cards.write(card)
        if card.get("source") == "worker" and card.get("started_by") and card.get("run"):
            import coordination_log
            coordination_log.append(card["cwd"], card["started_by"], "worker.finished",
                                    worker=session_id, run=card["run"], role=card["worker_role"], timeout=0.1)
            card["finish_reported"] = True
            scope_cards.write(card)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print(f"Worker finish telemetry unavailable: {type(error).__name__}", file=sys.stderr)


if __name__ == "__main__":
    {"start": start, "finish": finish}[sys.argv[1]](*sys.argv[2:])
