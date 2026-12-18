"""Start the host's CTO session: a herdr workspace and tab named `cto`, running Claude with the `cto` role.

See docs/CTO_ROUTER_DESIGN.md §4.1. The session's working directory is a plugin-owned folder, not a project
(FSA_CTO_DIR overrides ~/.local/state/fullstack-agents/cto), and its environment carries FSA_CTO=1 so the write
guard refuses shell writes outside that folder. Starting is idempotent: an existing `cto` pane is reused."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "cto"
# The CTO hands over at 100k context, not the lead's 200k: its requests live in its folder's log, so a fresh session
# loses nothing, and every tool round re-reads the whole context. Set on the typed command too, so a reused pane whose
# shell predates the setting still gets it.
CTO_HANDOFF_TOKENS = 100_000
COMMAND = f"FSA_HANDOFF_TOKENS={CTO_HANDOFF_TOKENS} cc -n cto --agent fullstack-agents:cto"


def cto_dir():
    return Path(os.environ.get("FSA_CTO_DIR") or "~/.local/state/fullstack-agents/cto").expanduser()


def run_herdr(*args, timeout=10):
    command = shutil.which("herdr")
    if not command:
        return None
    try:
        return subprocess.run([command, *args], check=False, capture_output=True, timeout=timeout, text=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def snapshot(run=run_herdr):
    """herdr's raw snapshot (workspaces, tabs, panes), or None when herdr is not running."""
    result = run("api", "snapshot")
    if result is None or result.returncode:
        return None
    try:
        import cto_codex
        snap = json.loads(result.stdout)["result"]["snapshot"]
        cto_codex.restore(snap, run)
        return snap
    except (KeyError, TypeError, ValueError):
        return None


def find(snap):
    """The CTO pane: the first pane of a tab labelled `cto`, else of a workspace labelled `cto`."""
    tabs = {t.get("tab_id") for t in snap.get("tabs", []) if t.get("label") == NAME}
    spaces = {w.get("workspace_id") for w in snap.get("workspaces", []) if w.get("label") == NAME}
    # Workers share this workspace. Never treat a project tab as the coordinator.
    panes = [p for p in snap.get("panes", []) if not p.get("cwd") or Path(p["cwd"]).resolve() == cto_dir().resolve()]
    return next((p for p in panes if p.get("tab_id") in tabs), None) \
        or next((p for p in panes if p.get("workspace_id") in spaces), None)


def prepare_folder():
    """The CTO's working folder, a local git repository so the dashboard builds its card and its request log lives
    in its own .git (the log a relayed `cto:R<n>` id is checked against)."""
    folder = cto_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / ".git").exists():
        subprocess.run(["git", "init", "-q", str(folder)], check=False, capture_output=True, timeout=10)
    return folder


def _ok(result):
    return result is not None and result.returncode == 0


def _type_command(pane_id, run):
    typed = run("pane", "send-text", pane_id, COMMAND)
    return _ok(typed) and _ok(run("pane", "send-keys", pane_id, "enter"))


def start(run=run_herdr):
    """Start or reuse the CTO session. Returns {"ok", "state": running|started|error, "pane_id", "error"}."""
    snap = snapshot(run)
    if snap is None:
        return {"ok": False, "state": "error", "pane_id": None, "error": "herdr is not running"}
    folder = prepare_folder()
    pane = find(snap)
    if pane and pane.get("agent"):
        return {"ok": True, "state": "running", "pane_id": pane.get("pane_id"), "error": ""}
    if pane is None:
        made = run("workspace", "create", "--cwd", str(folder), "--label", NAME, "--env", "FSA_CTO=1", "--env", f"FSA_HANDOFF_TOKENS={CTO_HANDOFF_TOKENS}",
                   "--env", f"FSA_CTO_DIR={folder}", "--no-focus")
        if not _ok(made):
            return {"ok": False, "state": "error", "pane_id": None, "error": _error(made, "workspace create failed")}
        snap = snapshot(run) or {}
        pane = find(snap)
        if pane is None:
            return {"ok": False, "state": "error", "pane_id": None, "error": "herdr did not report the cto workspace"}
        if pane.get("tab_id"):
            run("tab", "rename", pane["tab_id"], NAME)
    if not _type_command(pane["pane_id"], run):
        return {"ok": False, "state": "error", "pane_id": pane["pane_id"], "error": "could not type the start command"}
    return {"ok": True, "state": "started", "pane_id": pane["pane_id"], "error": ""}


def _error(result, fallback):
    if result is None:
        return "herdr is not running"
    return ((result.stdout or "") + (result.stderr or "")).strip()[-500:] or fallback


def newest_release_fsa_cto(scripts_dir=None):
    """Let pinned workers use the newest installed CTO protocol after an upgrade."""
    if os.environ.get("FSA_CTO_NO_DELEGATE") == "1":
        return None

    def version(root):
        try:
            value = json.loads((root / "RELEASE.json").read_text(encoding="utf-8"))["version"]
            parts = value.split(".") if isinstance(value, str) else []
            if len(parts) == 3 and all(part.isdecimal() for part in parts):
                return tuple(map(int, parts))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return ()

    scripts = Path(scripts_dir) if scripts_dir is not None else Path(__file__).resolve().parents[1]
    root = scripts.parents[2]
    current = version(root)
    if not current:
        return None
    try:
        newest, release = max(((version(p), p) for p in root.parent.iterdir()), default=(current, root))
        command = release / "plugins/fullstack-agents/scripts/fsa-cto"
        return command if newest > current and command.is_file() else None
    except OSError:
        return None


def main(argv):
    if argv[1:2] in (["report"], ["ask"]):
        path = newest_release_fsa_cto()
        if path:
            os.environ["FSA_CTO_NO_DELEGATE"] = "1"
            os.execv(sys.executable, [sys.executable, path, *argv[1:]])
    if argv[1:2] in (["report"], ["result"], ["ask"], ["receive"]):
        import cto_results
        return cto_results.main(argv[1:])
    if argv[1:] == ["metrics"]:
        import cto_delivery
        print(json.dumps(cto_delivery.report()))
        return 0
    if argv[1:2] and argv[1] in ("route", "relay", "spawn", "verify", "dispatch", "close", "usage"):
        import cto_route
        return cto_route.main(argv[1:])
    if argv[1:] == ["tick"]:
        import cto_tick
        return cto_tick.main(argv[2:])
    if argv[1:2] == ["peer"]:
        import cto_peer
        return cto_peer.main(argv[2:])
    if argv[1:] not in (["start"], ["status"]):
        print("usage: fsa-cto start|status|route|relay|dispatch|close|spawn|report|result|ask|verify|usage|tick|peer", file=sys.stderr)
        return 2
    if argv[1] == "status":
        snap = snapshot()
        pane = find(snap) if snap else None
        print(json.dumps({"running": bool(pane and pane.get("agent")), "pane_id": pane and pane.get("pane_id")}))
        return 0
    result = start()
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
