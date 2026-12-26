"""Optional reuse for a harness-protected snapshot. Ordinary shared checks always execute."""
from contextlib import ExitStack
import hashlib
import json
import os

import task_tracking


def context(root, spec, manifest):
    """The harness attests isolation for the entire run. Hash inputs without saving secrets."""
    if not manifest:
        return None
    import task_evidence as evidence
    scope = spec["scope"]
    tree = evidence._execution_root(root, scope)
    if tree == root or not scope.get("inputs"):
        raise ValueError("reuse needs a separate protected checkout and explicit test inputs")
    path = tree / manifest
    if (manifest not in scope["inputs"] or path.resolve() != path or not path.is_relative_to(tree)
            or not path.is_file() or path.stat().st_size > 8192):
        raise ValueError("declare the harness manifest as a regular snapshot input")
    data = json.loads(path.read_text())
    expected = {"snapshot", "toolchain", "environment", "schema", "fixtures", "protected"}
    if (set(data) != expected or data["protected"] is not True or
            any(not isinstance(data[k], str) or not data[k].strip() for k in expected - {"protected"})):
        raise ValueError("incomplete isolated verification context")
    paths = set(scope["paths"] + scope["dependencies"] + scope["inputs"])
    files = set(evidence._scoped_files(tree, sorted(paths))) | set(scope["inputs"])
    if not files or len(files) > evidence.MAX_SCOPE_FILES:
        raise ValueError("empty or excessive verification scope")
    stats = []
    for rel in sorted(files):
        path = tree / rel
        if not path.is_file() or path.resolve() != path:
            raise ValueError("snapshot needs regular non-symlink files")
        stat = path.stat()
        stats.append([rel, stat.st_dev, stat.st_ino, stat.st_ctime_ns, stat.st_mode])
    payload = [data, str(tree), stats, [(key, os.getenv(key)) for key in scope["env"]]]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def unchanged(root, spec, manifest, fingerprint):
    try:
        return context(root, spec, manifest) == fingerprint
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def reusable(root, spec, key, before, fingerprint, runs, identifier):
    import task_evidence as evidence
    prior = spec["results"].get(key, {})
    if (not fingerprint or prior.get("protected_context") != fingerprint or prior.get("exit") != 0
            or prior.get("executor") != "tool" or prior.get("result") != "pass"
            or prior.get("state_before") != before or prior.get("state_after") != before
            or not prior.get("evidence") or any(r["deliverable"] == identifier for r in runs.values())):
        return False
    return evidence._check_report(root, spec, key, before)[1] is None


def run(args, root, path):
    import task_evidence
    with ExitStack() as stack:
        # Canonical order across ledgers. The normal ledger lock is only held for start/finish.
        for key in sorted(set(getattr(args, "resource", []))):
            if not key.strip() or key != key.strip():
                raise ValueError("resource name must be nonempty and trimmed")
            stack.enter_context(task_tracking._lock("verification-resource", key))
        return task_evidence.cmd_check_run(args, root, path)
