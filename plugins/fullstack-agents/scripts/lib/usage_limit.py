"""Confirmed engine usage limits: detect the engine's own refusal in a run log, record it, refuse re-dispatch until a window resets."""
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PATTERNS = {
    "codex": re.compile(r"hit your usage limit|usage_limit_reached|Usage limit reached|out of credits|hit your spend cap"),
    "claude": re.compile(r'"api_error":\s*"usage_limit_reached"'),
}
TAIL_BYTES = 65536


def detect(engine, log):
    """The matched limit text in the log's tail, or None."""
    pattern = PATTERNS.get(engine)
    try:
        with open(log, "rb") as f:
            f.seek(0, 2)
            f.seek(max(f.tell() - TAIL_BYTES, 0))
            tail = f.read().decode(errors="replace")
    except OSError:
        return None
    m = pattern.search(tail) if pattern else None
    return m.group(0) if m else None


def marker(runs, engine):
    return Path(runs) / f"usage-limit-{engine}.json"


def _plan(engine):
    try:
        import plan_usage
    except ImportError:
        return {}
    if engine == "codex":
        return plan_usage.codex_plan()
    if engine == "claude":
        return plan_usage.claude_plan(wait=False)
    return {}


def credits_text(engine, data=None):
    data = _plan(engine) if data is None else data
    if engine != "codex":
        return "not applicable"
    state = data.get("credit_state", "unknown")
    if state == "yes":
        c = data.get("credits") or {}
        return "unlimited" if c.get("unlimited") else f"{round(c.get('balance') or 0):,}"
    return "none" if state == "no" else "unknown"


def record(runs, engine, run_id, matched):
    entry = {"engine": engine, "run": run_id, "at": time.time(), "matched": matched, "credits": credits_text(engine)}
    path = marker(runs, engine)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entry))
    tmp.replace(path)
    return entry


def _epoch(iso):
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (AttributeError, ValueError):
        return 0


def window_reset(data, since, now=None):
    """True when the engine's usage shows room: every window under 100%, or each full one's reset time passed after `since`."""
    now = now or time.time()
    windows = [w for w in data.get("windows") or [] if w.get("pct") is not None]
    if not windows or data.get("error") or data.get("stale"):
        return False
    full = [w for w in windows if w["pct"] >= 100]
    return all(since < _epoch(w.get("resets_at") or "") <= now for w in full)


def gate(runs, engine, now=None):
    """None when a dispatch may go ahead; else the refusal line. A reset window clears the marker."""
    path = marker(runs, engine)
    try:
        entry = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    data = _plan(engine)
    # Credits that became usable after a refusal recorded without them can carry the next run.
    credits_arrived = data.get("credit_state") == "yes" and entry.get("credits") in ("none", "unknown")
    if credits_arrived or window_reset(data, entry.get("at", 0), now):
        path.unlink(missing_ok=True)
        return None
    return (f"STATUS=USAGE_LIMIT_HOLD ({engine} refused run {entry.get('run')} with a confirmed usage limit "
            f"('{entry.get('matched')}'); credits {credits_text(engine, data)}; no window has reset since. Not re-dispatching: "
            f"record a capacity blocker and offer another engine; FSA_ACCEPT_USAGE_LIMIT=1 only on the user's word)")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "detect" and len(argv) == 4:
        found = detect(argv[2], argv[3])
        if found:
            print(found)
        return 0 if found else 1
    if cmd == "record" and len(argv) == 6:
        print(json.dumps(record(argv[2], argv[3], argv[4], argv[5])))
        return 0
    if cmd == "gate" and len(argv) == 4:
        line = gate(argv[2], argv[3])
        if line:
            print(line)
        return 1 if line else 0
    if cmd == "credits" and len(argv) == 3:
        print(credits_text(argv[2]))
        return 0
    print("usage: usage_limit.py detect <engine> <log> | record <runs> <engine> <run> <matched> | gate <runs> <engine> | credits <engine>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
