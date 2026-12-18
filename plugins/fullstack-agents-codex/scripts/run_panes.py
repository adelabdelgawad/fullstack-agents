"""Best-effort cleanup after a successful run's lead acceptance has been persisted."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import runs_dir
import task_revisions


def _herdr(*args):
    result = subprocess.run(["herdr", "pane", *args], check=True, capture_output=True, timeout=3)
    return json.loads(result.stdout)["result"] if args[0] != "close" else None


def close(directory, run, *, task=None):
    if os.environ.get("FSA_HERDR_AUTO_CLOSE") == "0" or not re.fullmatch(r"[A-Za-z0-9_-]+", run):
        return
    try:
        result = json.loads((Path(directory) / f"{run}.result.json").read_text())
        terminal, pane = result.get("herdr_terminal"), result.get("herdr_pane")
        if (not terminal or not pane or pane == os.environ.get("HERDR_PANE_ID")
                or result.get("state") != "succeeded" or result.get("review")
                or (task and result.get("ownership") != "free")):
            return
        if task:
            meta = json.loads((Path(directory) / f"{run}.meta.json").read_text())
            if (meta["root"], meta["task_file"], meta["task_row"]) != task:
                return
        live = _herdr("get", pane)["pane"]
        if live["terminal_id"] != terminal or live.get("agent"):
            return
        info = _herdr("process-info", "--pane", pane)["process_info"]
        if info["shell_pid"] and [p["pid"] for p in info["foreground_processes"]] == [info["shell_pid"]]:
            _herdr("close", pane)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        print(f"Could not clean up pane for {run}: {error}", file=sys.stderr)


def accepted(root, path, rows):
    for row, note in rows:
        match = re.fullmatch(r"succeeded: awaiting lead audit \(run ([A-Za-z0-9_-]+)\)", note)
        if not match:
            continue
        try:
            task = (str(root), task_revisions.task_key(root, path), row)
            for directory in runs_dir.read_dirs(root, runs_dir.runs_dir(root)):
                if (directory / f"{match[1]}.result.json").is_file():
                    close(directory, match[1], task=task)
                    break
        except (OSError, ValueError) as error:
            print(f"Could not locate pane for {row}: {error}", file=sys.stderr)
