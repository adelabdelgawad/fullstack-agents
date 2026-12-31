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


TOKEN = re.compile(r"""([<>|&]+|[;()\n])|((?:\\.|'[^']*'|"(?:\\.|[^"\\])*"|[^\s<>|&;()'"\\])+)""", re.S)
REPORT_OPTIONS = ("--junitxml", "--junit-xml", "--outputFile")


def inputs(command):
    """The command's words without the files it writes: redirects, `tee` operands and test reports. In doubt, a word stays."""
    kept, output, tee, first = [], False, False, True
    for operator, word in TOKEN.findall(command.replace("\\\n", " ")):
        if operator:
            output = ">" in operator and "<" not in operator
            if not set(operator) & set("<>"):
                tee, first = False, True
            continue
        option = word.split("=", 1)[0] in REPORT_OPTIONS
        if not (output or option or (tee and not word.startswith("-"))):
            kept.append(word)
            tee = tee or (first and word == "tee")
            first = False
        output = option and "=" not in word
    return " ".join(kept)


def variable(name):
    """Digest of one environment variable; unset differs from empty."""
    value = os.environ.get(name)
    return "unset" if value is None else hashlib.sha256(value.encode()).hexdigest()


def content(path):
    """Digest of a file's bytes, marked when the file is executable."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return digest + "+x" if os.stat(path).st_mode & 0o100 else digest


def environment(root, cwd, command):
    """Digest of what a check depends on outside its declared scope: host, settings, tools, scripts and toolchain files."""
    found = {name: variable(name) for name in VARIABLES}
    for folder in {Path(root), Path(cwd)}:
        found.update({str(folder / name): content(folder / name) for name in TOOLCHAIN_FILES if (folder / name).is_file()})
    for word in set(re.findall(r"[\w./+@-]+", inputs(command))):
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
