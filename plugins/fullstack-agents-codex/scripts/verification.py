"""Reuse of an earlier passing check, bound to code, dependencies, command and environment, never to its age."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess

import task_tracking

VARIABLES = ("DATABASE_URL", "NODE_ENV", "PYTHONPATH", "RUSTFLAGS", "RUSTUP_TOOLCHAIN", "SQLX_OFFLINE")
TOOLCHAIN_FILES = ("rust-toolchain.toml", "rust-toolchain", ".nvmrc", ".node-version", ".python-version", ".tool-versions")


def variable(name):
    """Digest of one environment variable; unset differs from empty."""
    value = os.environ.get(name)
    return "unset" if value is None else hashlib.sha256(value.encode()).hexdigest()


def content(path):
    """Digest of a file's bytes, marked when the file is executable."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return digest + "+x" if os.stat(path).st_mode & 0o100 else digest


def words(command):
    """Every candidate name in a command: bare words, plus shell-decoded ones for quoted or escaped paths."""
    found = set(re.findall(r"[\w./+@-]+", command))
    try:
        decoded = shlex.split(command)
    except ValueError:
        decoded = []
    return found.union(decoded, (word.split("=", 1)[1] for word in decoded if "=" in word))


def dependencies(root, cwd, command):
    """What a check depends on outside its declared scope: host, settings, toolchain files, and every tool or file it names."""
    found = {"host": platform.node(), **{name: variable(name) for name in VARIABLES}}
    for folder in {Path(root), Path(cwd)}:
        found.update({str(folder / name): content(folder / name) for name in TOOLCHAIN_FILES if (folder / name).is_file()})
    for word in words(command):
        named, tool = Path(cwd) / word, None if "/" in word else shutil.which(word)
        if os.path.isfile(named):
            found[str(named)] = content(named)
        elif tool:
            stat = os.stat(tool)
            found[word] = [os.path.realpath(tool), stat.st_size, stat.st_mtime_ns]
    return found


def fingerprint(found):
    return hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest()


def environment(root, cwd, command):
    return fingerprint(dependencies(root, cwd, command))


def after_run(root, cwd, command, before):
    """Fingerprint to record for a finished run. An untracked file the run rewrote is its output and counts as it is now;
    any other change keeps the starting fingerprint, so the result reads as stale."""
    now = dependencies(root, cwd, command)

    def output(name):
        return (Path(name).is_absolute() and Path(name).name not in TOOLCHAIN_FILES and name in now
                and subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch", "--", name],
                                   capture_output=True).returncode != 0)

    changed = {name for name in {*before, *now} if before.get(name) != now.get(name)}
    return fingerprint(now if all(map(output, changed)) else before)


def reusable(root, spec, key, before, current, runs, identifier):
    """True when the recorded pass ran the same command on the same files in the same environment and its log is intact."""
    import task_evidence as evidence
    prior = spec["results"].get(key, {})
    if (prior.get("environment") != current or prior.get("result") != "pass" or prior.get("exit") != 0
            or prior.get("executor") != "tool" or prior["state_before"]["digest"] != before["digest"] or not prior.get("evidence")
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
