"""Plan one dispatch wave from current claims. Never grants write or approval authority."""
from fnmatch import fnmatchcase
from pathlib import Path
import team_conf


def _strings(values):
    if not isinstance(values, list) or any(not isinstance(s, str) or not s.strip() for s in values):
        raise ValueError("expected an array of nonempty strings")
    return set(values)


def _paths(root, values):
    paths = _strings(values)
    for name in paths:
        path = root / name
        if (Path(name).is_absolute() or name != path.resolve().relative_to(root).as_posix()
                or ".." in Path(name).parts or "\n" in name):
            raise ValueError("use canonical project-relative paths")
    return paths


def classify(config, paths, opened, risks):
    if risks or any(fnmatchcase(p, g) or fnmatchcase(p + "/child", g)
                    for p in paths for g in config.get("carve_outs", [])):
        return "specialist"
    limit = config.get("edit_budget")
    extensions = tuple("." + ext for ext in config.get("gated_extensions", []))
    new = {p for p in paths - opened if p.endswith(extensions)}
    if limit and new and len(new) + sum(p.endswith(extensions) for p in opened) > limit:
        return "delegate"
    return "direct"


def _overlap(a, b):
    return any(x == y or x in y.parents or y in x.parents for x in map(Path, a) for y in map(Path, b))


def schedule(root, data):
    """Parents provide actual active jobs, dependencies and all read/write/resource claims."""
    try:
        config = team_conf.load(root)
    except team_conf.ConfError as error:
        raise ValueError(str(error)) from error
    if set(data) - {"jobs", "opened", "done"}:
        raise ValueError("unknown scheduling field")
    opened = _paths(root, data.get("opened", []))
    done = _strings(data.get("done", []))
    jobs = data["jobs"]
    ids = _strings([job["id"] for job in jobs])
    if len(ids) != len(jobs) or ids & done:
        raise ValueError("duplicate or already completed job")
    claims, ready, wait = [], {}, {}
    # Existing claims first. Pending writers take precedence over overlapping checks.
    def order(j):
        return (j["state"] != "active", j["kind"] != "write", j["kind"] == "review")
    for job in sorted(jobs, key=order):
        if set(job) - {"id", "state", "kind", "paths", "inputs", "needs", "risks", "resources"}:
            raise ValueError("unknown job field")
        key, state, kind = job["id"], job["state"], job["kind"]
        if state not in ("active", "ready", "blocked") or kind not in ("write", "verify", "review"):
            raise ValueError("invalid job state or kind")
        files = _paths(root, job["paths"])
        if not files:
            raise ValueError("empty job scope")
        reads = files | _paths(root, job.get("inputs", []))
        writes = files if kind == "write" else set()
        resources = _strings(job["resources"])
        risks = _strings(job["risks"])
        if any((root / p).is_dir() or any(c in p for c in "*?[") for p in writes):
            risks.add("non-file scope")
        needs = _strings(job["needs"])
        if state == "active":
            # Count active writes conservatively until the lead refreshes actual ownership.
            opened.update(writes)
        else:
            if state == "blocked" or needs - done:
                wait[key] = "blocked" if state == "blocked" else sorted(needs - done)
                continue
            conflicts = [name for name, r, w, res in claims
                         if res & resources or _overlap(writes, r) or _overlap(reads, w)]
            if conflicts:
                wait[key] = conflicts
                continue
            route = classify(config, writes, opened, risks) if writes else kind
            ready[key] = route
            if route == "direct":
                opened.update(writes)
        claims.append((key, reads, writes, resources))
    return {"ready": ready, "waiting": wait}


def batch(args, root, path, data):
    """One owned write for progress only. Keep approval, blocker and completion gates separate."""
    from argparse import Namespace
    import task_tracking as tasks
    import task_blockers
    import task_checkpoint

    if set(data) - {"updates", "checkpoint"} or not isinstance(data["updates"], list):
        raise ValueError("expected updates and optional checkpoint")
    with tasks._lock(root, path):
        path, text = tasks._owned_text(args, root, path)
        items, start, end = tasks._parse(text)
        version, _ = tasks._format(text)
        blockers = task_blockers.load_block(text) if task_blockers.has_block(text) else None
        rows = {item["id"]: item for item in items}
        logs, seen = [], set()
        for row in data["updates"]:
            key = row["id"]
            item = rows[key]
            if key in seen or set(row) - {"id", "status", "note", "activity", "owner"}:
                raise ValueError("duplicate row or unsupported field")
            seen.add(key)
            if (item["status"] not in ("pending", "in_progress", "verifying")
                    or row.get("status", item["status"]) not in ("pending", "in_progress", "verifying")
                    or (blockers and task_blockers.row_has_open_blocker(blockers, key))):
                raise ValueError("use the dedicated lifecycle command for this transition")
            change = Namespace(id=[key], status=row.get("status"), title=None, active_for=None,
                               owner=row.get("owner"), activity=row.get("activity"),
                               note=row.get("note"), reason=None)
            lines, _ = tasks._apply_set_rows(change, items, version, blockers)
            logs.extend(lines)
        updated = tasks._mutated(text, items, start, end, version, logs)
        if "checkpoint" in data:
            updated, _ = task_checkpoint.apply(updated, data["checkpoint"], root, path.stem, args.session)
        if updated != text:
            tasks._atomic(path, updated)
        return {"file": str(path), "changed": updated != text, "rows": sorted(seen)}
