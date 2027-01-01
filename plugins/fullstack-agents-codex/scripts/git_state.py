"""Facts about git worktrees and directories that decide whether removing one loses anything. Read only."""
import os
import subprocess
from pathlib import Path

import procinfo

ENV = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}


def git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV, timeout=60,
                       check=False)
    return p.stdout.strip() if p.returncode == 0 else None


def branch_commit(repo, name):
    """The commit of a local branch, '' when it or its whole repository is gone; raises when git cannot say."""
    if not Path(repo).is_dir():
        return ""
    p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], capture_output=True, text=True, env=ENV,
                       timeout=60, check=False)
    if p.returncode not in (0, 1):
        raise OSError(f"git cannot read the branches of {repo}: {p.stderr.strip()[:120]}")
    if p.returncode == 0:
        return p.stdout.strip()
    # the same answer stands for a damaged branch: only the listing warns about one, and one that points to nothing is a name of its own
    p = subprocess.run(["git", "-C", str(repo), "for-each-ref", f"refs/heads/{name}"], capture_output=True, text=True, env=ENV, timeout=60, check=False)
    if p.returncode or p.stderr.strip() or git(repo, "symbolic-ref", "--quiet", f"refs/heads/{name}") is not None:
        raise OSError(f"git cannot read the branch {name} of {repo}: {p.stderr.strip()[:120]}")
    return ""


def size_mb(path):
    if os.name == "nt":  # no du there
        total = sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file() and not f.is_symlink())
        return total // (1024 * 1024)
    p = subprocess.run(["du", "-sm", str(path)], capture_output=True, text=True, timeout=300, check=False)
    return int(p.stdout.split()[0]) if p.stdout else 0


def live_cwds():
    """Working directories of running processes, so a worktree in use is never called safe."""
    return {cwd for cwd in map(procinfo.cwd, procinfo.pids()) if cwd}


def default_ref(repo):
    head = git(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    for ref in (head, "refs/remotes/origin/main", "refs/heads/main", "refs/heads/master"):
        if ref and git(repo, "rev-parse", "--verify", "--quiet", ref):
            return ref
    return None


def worktrees(repo):
    out, entry = [], {}
    for line in (git(repo, "worktree", "list", "--porcelain") or "").splitlines() + [""]:
        if not line and entry:
            out.append(entry)
            entry = {}
        elif " " in line:
            key, value = line.split(" ", 1)
            entry[key] = value
        elif line:
            entry[line] = True
    return out


def merged(wt, head, target):
    if not target:
        return "unknown"
    if git(wt, "merge-base", "--is-ancestor", head, target) is not None:
        return "in history"
    cherry = git(wt, "cherry", target, head)
    if cherry is not None and cherry and all(line.startswith("-") for line in cherry.splitlines()):
        return "patch-equivalent"
    return "no"


def classify(wt, main_path, target, cwds):
    path = wt["worktree"]
    status = git(path, "status", "--porcelain=v1", "--untracked-files=normal")
    if status is None:
        return "keep", "unreadable", 0
    lines = status.splitlines()
    tracked = sum(1 for line in lines if not line.startswith("??"))
    untracked = len(lines) - tracked
    state = merged(path, wt.get("HEAD", ""), target)
    in_use = any(c == path or c.startswith(path + "/") for c in cwds)
    why = f"merged: {state}; dirty {tracked}, untracked {untracked}{'; a process runs in it' if in_use else ''}"
    if path == main_path or in_use or tracked or state in ("no", "unknown") or wt.get("locked"):
        return "keep", why, untracked
    return ("safe" if not untracked else "probably safe"), why, untracked


# What a tool leaves in a directory it makes again by itself. A name like `build` alone proves nothing: somebody may keep results there.
MARKS = {"node_modules": (".package-lock.json", ".modules.yaml", ".yarn-integrity", ".yarn-state.yml", ".bin"), ".venv": ("pyvenv.cfg",),
         "venv": ("pyvenv.cfg",), "target": (".rustc_info.json", "CACHEDIR.TAG"), "coverage": ("lcov.info", "coverage-final.json", ".last-run.json"),
         ".next": ("BUILD_ID", "build-manifest.json", "trace", "cache", "dev")}
CACHES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".turbo"}
OUTPUTS = {"dist", "build", "out"}
COMPILED = (".js", ".mjs", ".cjs", ".css", ".map", ".d.ts", ".wasm", ".o", ".a", ".so", ".class", ".jar", ".whl", ".woff", ".woff2", ".tsbuildinfo")
MAX_OUTPUTS = 20_000


def marked(path):
    """Whether a tool's own mark says that it made this directory and can make it again."""
    return any(Path(path, mark).exists() for mark in (*MARKS.get(Path(path).name, ()), "CACHEDIR.TAG"))


def _compiled(folder):
    """Whether an output directory holds nothing but what a compiler writes."""
    names = (name for _, _, files in os.walk(folder, onerror=_raise) for name in files)
    return all(count < MAX_OUTPUTS and name.endswith(COMPILED) for count, name in enumerate(names))


def _raise(error):
    raise error


def rebuilt(root, name, data=()):
    """Whether a tool makes an ignored entry of a checkout again. `data`: relative paths of data files, which no tool makes again."""
    parts = Path(name).parts
    if name.endswith((".pyc", ".tsbuildinfo", ".egg-info/")) or parts[-1] == "next-env.d.ts":
        return True
    at = next((i for i, part in enumerate(parts) if part in MARKS or part in CACHES or part in OUTPUTS), None)
    if at is None:
        return False
    top = Path(*parts[:at + 1])
    if top.name != ".mypy_cache" and any(top in Path(item).parents for item in data):
        return False
    return top.name in CACHES or marked(root / top) or top.name in OUTPUTS and _compiled(root / top)
