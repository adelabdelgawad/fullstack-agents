"""Wait for a completed interactive turn while leaving the CLI attached to its pane."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import result_fence


def _config_bases():
    named = (os.environ.get("CLAUDE_CONFIG_DIR"), "~/.claude", "~/.claude-anthropic")
    return [Path(base).expanduser() for base in dict.fromkeys(base for base in named if base)]


def entries(text):
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:  # The writer may still be appending the last line.
            continue
        if isinstance(item, dict):
            yield item


def claude_final(records):
    message = {}
    for item in records:
        if item.get("type") == "user":
            message = {}
        elif item.get("type") == "assistant":
            message = item.get("message") or {}
    texts = [block["text"] for block in message.get("content", []) if block.get("type") == "text"]
    # A final message's thinking line can land before its text line; wait for the text.
    if message.get("stop_reason") == "end_turn" and texts:
        return "\n".join(texts)
    return None


def codex_final(records):
    final = None
    for item in records:
        if item.get("type") != "event_msg":
            continue
        payload = item.get("payload") or {}
        if payload.get("type") == "task_started":
            final = None
        elif payload.get("type") == "task_complete":
            final = payload.get("last_agent_message")
    return final


def rollouts(since):
    home = Path(os.getenv("CODEX_HOME") or "~/.codex").expanduser()
    candidates = []
    for path in (home / "sessions").rglob("rollout-*.jsonl"):
        try:
            modified = path.stat().st_mtime
        except FileNotFoundError:
            continue
        if modified >= since:
            candidates.append((modified, path))
    for _, path in sorted(candidates, reverse=True):
        yield path


def find_session(args):
    if args.engine == "claude":
        for base in _config_bases():
            for path in base.glob(f"projects/*/{args.session}.jsonl"):
                return path, args.session
        return None
    for path in rollouts(args.since):
        text = path.read_text(errors="replace")
        if args.run not in text:
            continue
        meta = next((row.get("payload") for row in entries(text)
                     if row.get("type") == "session_meta"), None)
        if meta and meta.get("cwd") == args.root and meta.get("id"):
            return path, meta["id"]
    return None


def collect(args, path):
    records = entries(path.read_text(errors="replace"))
    final = claude_final(records) if args.engine == "claude" else codex_final(records)
    if final is None:
        return False
    if args.json:
        result = result_fence.parse(final)
        if result is None:
            return False
        args.json.write_text(json.dumps(result, ensure_ascii=False))
    elif args.text:
        args.text.write_text(final)
    shutil.copyfile(path, args.log)
    return True


def wait(args):
    session = None
    while True:
        # Read the transcript before the exit status: a CLI may finish its turn and exit between polls.
        exited = args.status.exists() and args.status.read_text().strip()
        try:
            session = session or find_session(args)
            if session and collect(args, session[0]):
                print(f"session_id={session[1]}")
                return 0
        except FileNotFoundError:
            session = None
        if exited:
            return int(exited) or 1
        if subprocess.run(["herdr", "pane", "get", args.pane], capture_output=True).returncode:
            return 1
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["wait"])
    parser.add_argument("--engine", choices=["claude", "codex"], required=True)
    for name in ("root", "run", "pane"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--since", type=float, required=True)
    parser.add_argument("--session")
    parser.add_argument("--status", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", type=Path)
    output.add_argument("--text", type=Path)
    args = parser.parse_args()
    if args.engine == "claude" and not args.session:
        parser.error("Claude requires --session")
    return wait(args)


if __name__ == "__main__":
    sys.exit(main())
