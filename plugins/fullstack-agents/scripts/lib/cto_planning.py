"""Opt-in scheduling, decision recall and evidence-based model selection."""
import hashlib
import math
from pathlib import Path

import cto_board as board
import cto_route


def file_key(value):
    path = Path(board.require_text(value))
    if (path.anchor or ".." in path.parts or not path.parts or chr(92) in value
            or value != value.strip() or value.endswith(("/", "/."))):
        raise ValueError("Expected relative file names")
    if path.resolve() != Path.cwd() / path or path.is_symlink():
        raise ValueError("Use direct file paths")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Directories and linked files cannot be assigned")
    return str(path).casefold()


def schedule(jobs, limit):
    """Topological batches. Paths are exact, repository-relative file ownership lists."""
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 100 or not 1 <= limit <= 32:
        raise ValueError("Expected 1–100 jobs and concurrency 1–32")
    pending = {}
    for job in jobs:
        if not isinstance(job, dict):
            raise ValueError("Expected job object")
        name = board.require_text(job.get("id"), 64)
        files, after = job.get("files"), job.get("after", [])
        if name in pending or not isinstance(after, list) or not isinstance(files, list) or not files:
            raise ValueError("Expected unique ids, nonempty files and optional after lists")
        paths = {file_key(value) for value in files}
        pending[name] = (paths, {board.require_text(dep, 64) for dep in after})
    all_files = {Path(path) for paths, _ in pending.values() for path in paths}
    if any(parent in all_files for path in all_files for parent in path.parents):
        raise ValueError("A file cannot be another file's directory")
    done, batches = set(), []
    while pending:
        batch, busy = [], set()
        for name, (files, after) in pending.items():
            if after <= done and files.isdisjoint(busy):
                batch.append(name)
                busy.update(files)
                if len(batch) == limit:
                    break
        if not batch:
            raise ValueError("Missing or cyclic dependency")
        for name in batch:
            del pending[name]
        done.update(batch)
        batches.append(batch)
    return {"batches": batches}


def fingerprint(folder, files):
    result = {}
    for name in files:
        path = (folder / name).resolve()
        key = str(path.relative_to(folder))
        if not path.is_file() or path.stat().st_size > 8_000_000:
            raise ValueError("Expected regular project files up to 8 MB")
        result[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def remember(decision, files):
    item = board.get_card(board.log.read(board.root())["events"], decision)
    decision = item["id"]
    if not item["answer"] or not files:
        raise ValueError("Record an answer and supply file dependencies first")
    folder = Path.cwd()
    # Preserve logical paths so a retargeted symlink invalidates the entry.
    paths = [str(Path(f).absolute().relative_to(folder)) for f in files]
    board.log.append(board.root(), "cto-board", "board.memory", project=str(folder), decision=decision,
                     paths=paths, hashes=fingerprint(folder, paths))
    return {"saved": decision}


def recall():
    folder = Path.cwd()
    events = board.log.read(board.root())["events"]
    latest = {e["decision"]: e for e in events if e.get("type") == "board.memory"
              and e["project"] == str(folder)}
    items = board.cards(events)
    result = {}
    for key, e in latest.items():
        try:
            valid = fingerprint(folder, e["paths"]) == e["hashes"]
        except (ValueError, OSError, RuntimeError):
            valid = False
        result[key] = items[key] if valid else {"stale": True}
    return result


def select(category):
    totals = {}
    for event in board.log.read(board.root())["events"]:
        if event.get("type") == "board.outcome" and event["category"] == category:
            data = totals.setdefault(event["model"], dict(cost=0, passed=0, attempts=0, rework=0, findings=0))
            for key in data:
                data[key] += event[key]
    eligible = {}
    for model, data in totals.items():
        if data["attempts"] >= 5 and data["passed"] >= .8 * data["attempts"]:
            eligible[model] = data["cost"] / data["passed"]
    choice = min(eligible, key=eligible.get) if len(eligible) >= 2 else None
    return {"recommended": choice, "per_success": eligible, "samples": totals}


def arguments(sub):
    plan = sub.add_parser("plan")
    plan.add_argument("file", type=Path)
    plan.add_argument("--limit", type=int, default=2)
    save = sub.add_parser("remember")
    save.add_argument("decision")
    save.add_argument("files", nargs="+")
    sub.add_parser("recall")
    outcome = sub.add_parser("outcome")
    outcome.add_argument("category")
    outcome.add_argument("model")
    outcome.add_argument("cost", type=float)
    outcome.add_argument("status", choices=["pass", "fail"])
    for name in ("findings", "rework"):
        outcome.add_argument("--" + name, type=int, default=0)
    sub.add_parser("recommend").add_argument("category")


def run(action, args):
    import json
    if action == "plan":
        return schedule(json.loads(args["file"].read_text()), min(args["limit"], cto_route.max_sessions()))
    if action == "remember":
        return remember(**args)
    if action == "recall":
        return recall()
    if action == "outcome":
        if not math.isfinite(args["cost"]) or min(args[k] for k in ("cost", "rework", "findings")) < 0:
            raise ValueError("Use finite, nonnegative measurements")
        board.log.append(board.root(), "cto-board", "board.outcome", passed=int(args.pop("status") == "pass"),
                         attempts=1, **args)
    return select(args["category"])
