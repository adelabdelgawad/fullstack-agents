"""Append-only per-project coordination log: one JSON event per line, folded by readers into state; see docs/TASK_LIFECYCLE_DESIGN.md §15."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

import portable_lock

# Texts a host, a schedule or another agent submits as a user prompt.
MACHINE = (
    r"(?:<task-notification|\[?SYSTEM NOTIFICATION|<teammate-message|Another Claude session sent a message"
    r"|\[Cross-session (?:idle|delivery) notice\]|\[(?:T3 Code|Workbench): [^\n]*\bnot (?:from )?the user\b"
    r'|Delegated task (?:"[^\n]*" )?\[\w+\]|Delegated task node:\S+ |Delegated tasks? finished\. (?:Read|Call) '
    r"|Delegated task \S+ (?:reached a terminal state|asked a question and is still working\."
    r"|is blocked on a question(?: and cannot continue|\. Use t3_pending_request))"
    r"|\[Subagent hand-back\]|Update on pull request #\d+ \([^\n)]*\), which T3 Code is watching"
    r"|Pull request #\d+ \([^\n)]*\) was [^\n]*, so T3 Code stopped watching it\."
    r"|Message from guest [^\n]*, sent by the owner:"
    r"|Note: (?:the T3 server restarted|the agent runtime process exited), and this background work "
    r"|Continue where you left off\. Your last turn was cut short|Handoff succeeded\. You're in the new worktree\."
    r"|Your steer to thread \S+ may not have been delivered|Background task completed\.\s*\Z)")
NOT_THE_USER = re.compile(r"\s*" + MACHINE)
MACHINE_PART = re.compile(MACHINE)
# What T3 Code puts before the user's own message; an agent may have written parts of it.
PREAMBLE = re.compile(r"\s*(?:Context handoff \([\w /,]+\)(?::\n|\. \d+ handoff records)"
                      r"|The preceding assistant response in this thread came from a separate scheduled run\."
                      r"|You are in a side chat beside the main thread\."
                      r"|Note: (?:the T3 server restarted|the agent runtime process exited), and this background work "
                      r"|Note: Stop on this thread also stopped |Note: T3 Code stopped your previous turn )")
USER_PART = "\n\nUser message:\n"
OPENING = re.compile(r"<(?:cross-session|agent)-message\b")
CLOSING = r"</(?:cross-session|agent)-message>"
WHOLE_ENVELOPES = re.compile(OPENING.pattern + ".*" + CLOSING, re.DOTALL)
EACH_ENVELOPE = re.compile(OPENING.pattern + r".*?" + CLOSING, re.DOTALL)
UNCLOSED_ENVELOPE = re.compile(r"\s*" + OPENING.pattern + r"\s+\w+=")
REPLY = "<send_user_message_question_reply>"


def _answers(text):
    """The user's answers in a question reply, without the agent's questions; None when the text is no such reply."""
    if not text.lstrip().startswith(REPLY):
        return None
    try:
        replies, _ = json.JSONDecoder().raw_decode(text.lstrip()[len(REPLY):].lstrip())
        return "\n".join(reply["answer"] for reply in replies)
    except (ValueError, TypeError, KeyError):
        return ""


def own_words(text, truncated=False):
    """STRICT: only text that is certainly the user's, for proof. Whatever another author could have written is dropped."""
    if USER_PART in text or PREAMBLE.match(text):
        if truncated or text.count(USER_PART) != 1 or not PREAMBLE.match(text):
            return ""
        text = text.partition(USER_PART)[2]
    if NOT_THE_USER.match(text):
        return ""
    answers = _answers(text)
    if answers is not None:
        return answers
    if not truncated:
        text = WHOLE_ENVELOPES.sub(" ", text)
    for boundary in (OPENING, MACHINE_PART):
        found = boundary.search(text)
        text = text[:found.start()] if found else text
    return text


def possible_words(text):
    """LENIENT: all text that may be the user's, for a hold or a pause, where missing his words is the worse error."""
    for machine in (PREAMBLE, NOT_THE_USER):
        if machine.match(text):
            text = text.partition(USER_PART)[2]
    text = _answers(text) or EACH_ENVELOPE.sub(" ", text)
    return "" if UNCLOSED_ENVELOPE.match(text) else text


def _is_worker_brief(text):
    brief = os.environ.get("FSA_BRIEF")
    try:
        return bool(brief) and Path(brief).read_text().strip() == text.strip()
    except (OSError, ValueError):
        return False


def is_notification(text):
    """True when a host, a schedule or another agent wrote the text; a prompt that only quotes one is the user's."""
    if not isinstance(text, str) or not text.strip():
        return False
    return not possible_words(text).strip() or _is_worker_brief(text)


def _state_dir():
    return Path(os.environ.get("FSA_TASKS_DIR") or "~/.local/state/fullstack-agents/tasks").expanduser()


def _coordination_dir():
    return _state_dir() / "coordination"


def _project_root(cwd):
    """The main checkout of the repository (git-common-dir's parent), so worktrees share one log;
    a non-git cwd falls back to its own resolved path."""
    try:
        result = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--git-common-dir"],
                                 capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        result = None
    if result is not None and result.returncode == 0 and result.stdout.strip():
        common_dir = Path(result.stdout.strip())
        if not common_dir.is_absolute():
            common_dir = Path(cwd).expanduser().resolve() / common_dir
        return str(common_dir.resolve().parent)
    return str(Path(cwd).expanduser().resolve())


def _key(cwd):
    return hashlib.sha256(_project_root(cwd).encode("utf-8")).hexdigest()[:16]


def _log_path(cwd):
    return _coordination_dir() / f"{_key(cwd)}.jsonl"


def _now_iso():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_lines(data):
    """Parse complete JSON lines; any line that fails to parse (a torn write) is skipped and reported."""
    events, torn = [], False
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            torn = True
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            torn = True
    return events, torn


def read_path(path):
    if not path.exists():
        return {"events": [], "torn": False}
    events, torn = _parse_lines(path.read_bytes())
    return {"events": events, "torn": torn}


def read(cwd):
    return read_path(_log_path(cwd))


@contextmanager
def locked(cwd, timeout=5):
    directory = _coordination_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / f"{_key(cwd)}.lock").open("a") as stream:
        try:
            portable_lock.acquire(stream, timeout)
        except TimeoutError:
            raise TimeoutError("coordination log lock timed out") from None
        try:
            yield _log_path(cwd)
        finally:
            portable_lock.release(stream)


def append_locked(path, session, type_, **fields):
    """Append one event; the caller must already hold `locked(cwd)` for this same path. Never rewrites a prior
    line: a torn tail is left as-is and a leading newline keeps the new event from gluing onto it."""
    existing = read_path(path)["events"]
    seq = existing[-1]["seq"] + 1 if existing else 1
    event = {"seq": seq, "at": _now_iso(), "session": session, "type": type_, **fields}
    line = json.dumps(event, ensure_ascii=False).encode("utf-8")
    with path.open("a+b") as stream:
        if hasattr(os, "fchmod"):  # Windows before Python 3.13 has none; the user profile ACL applies there
            os.fchmod(stream.fileno(), 0o600)
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        prefix = b""
        if size:
            stream.seek(size - 1)
            if stream.read(1) != b"\n":
                prefix = b"\n"
        stream.write(prefix + line + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    return event


def append(cwd, session, type_, timeout=5, **fields):
    """Append one event under its own exclusive lock; `seq` is assigned while holding it."""
    with locked(cwd, timeout) as path:
        return append_locked(path, session, type_, **fields)


def _capture_failed_path(cwd):
    return _coordination_dir() / f"{_key(cwd)}.capture_failed"


def mark_capture_failed(cwd):
    directory = _coordination_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = _capture_failed_path(cwd)
    path.touch(exist_ok=True)
    os.chmod(path, 0o600)


def capture_failed(cwd):
    return _capture_failed_path(cwd).exists()


def ack_capture_failed(cwd):
    _capture_failed_path(cwd).unlink(missing_ok=True)
