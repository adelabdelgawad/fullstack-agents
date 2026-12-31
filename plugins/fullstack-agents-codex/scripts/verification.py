"""Reuse of an earlier passing check, bound to code, dependencies, command and environment, never to its age."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil

import task_tracking

VARIABLES = ("DATABASE_URL", "NODE_ENV", "PYTHONPATH", "RUSTFLAGS", "RUSTUP_TOOLCHAIN", "SQLX_OFFLINE")
TOOLCHAIN_FILES = ("rust-toolchain.toml", "rust-toolchain", ".nvmrc", ".node-version", ".python-version", ".tool-versions")


def environment(root, cwd, command):
    """Digest of what a check depends on outside its declared scope: host, settings, tools, scripts and toolchain files."""
    def content(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    found = {name: hashlib.sha256(os.environ.get(name, "").encode()).hexdigest() for name in VARIABLES}
    for folder in {Path(root), Path(cwd)}:
        found.update({str(folder / name): content(folder / name) for name in TOOLCHAIN_FILES if (folder / name).is_file()})
    for word in set(re.findall(r"[\w./+@-]+", command)):
        script, tool = Path(cwd) / word, None if "/" in word else shutil.which(word)
        if script.is_file():
            found[str(script)] = content(script)
        elif tool:
            stat = os.stat(tool)
            found[word] = [os.path.realpath(tool), stat.st_size, stat.st_mtime_ns]
    payload = json.dumps([platform.node(), found], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def reusable(root, spec, key, before, current, runs, identifier):
    """True when the recorded pass ran the same command on the same files in the same environment and its log is intact."""
    import task_evidence as evidence
    prior = spec["results"].get(key, {})
    if (prior.get("environment") != current or prior.get("result") != "pass" or prior.get("exit") != 0
            or prior.get("executor") != "tool" or prior.get("state_before") != before or not prior.get("evidence")
            or any(run["deliverable"] == identifier for run in runs.values())):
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
