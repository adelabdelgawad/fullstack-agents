"""What is true now about a tracked resource: identity, size, what removal would lose and who uses it. Read only."""
import filecmp
import hashlib
import json
import os
import shlex
import stat
import subprocess
import time
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import command_risk
import git_state
import procinfo
import resource_docker
import resource_evidence
import resource_t3

PATH_KINDS = {"worktree", "clone", "artifact", "backup", "path"}
WALK_SECONDS = 90
HASHED = 256 << 20  # bytes of a tree whose change time proves nothing that are read; beyond that change times count
DELETE, STOP = "delete-path", "stop-process"  # done by resource_remove itself, every other step is a command
LEFTOVER = ".fsa-removing-"


class Unreadable(Exception):
    pass


@dataclass
class Facts:
    exists: bool = True
    error: str = ""
    seen: str = ""          # identity that a replaced resource of the same name does not share, as resource_evidence.native gives it
    fingerprint: str = ""   # identity and state an approval is bound to
    content: str = ""       # state of a resource at rest; empty while it is in use and changes by itself
    digest: str = ""        # content of a path, the same after the path itself was renamed
    born: float | None = None
    size: int | None = None
    reclaimable: int | None = None
    note: str = ""
    running: bool = False
    loss: list = field(default_factory=list)
    doubt: list = field(default_factory=list)    # what nobody could establish: only the user's own `Confirm` lifts it
    askable: bool = False   # whether `Confirm` would settle what is open
    used_by: list = field(default_factory=list)
    holders: dict = field(default_factory=dict)  # {(kind, identity): name} of what must go first
    steps: list = field(default_factory=list)    # [(stop, remove or drop, exact command)], each approved on its own

    def action(self, name):
        return next((shlex.join(argv) for step, argv in self.steps if step == name), "")


class Host:
    """Docker, processes and mounts as they are now, each read at most once."""

    def __init__(self, earlier=None, sizes=True):
        """`earlier`: what this cleanup knows already. `sizes`: whether Docker's slow size accounting from then still holds."""
        self.docker = resource_docker.Docker(sizes and earlier and earlier.docker)
        self.ours = earlier.ours if earlier else set()          # (kind, identity) proven or confirmed to be this task's
        self.removed = earlier.removed if earlier else {}       # {(kind, identity): native id} this cleanup removed
        self.stopped = earlier.stopped if earlier else set()    # container ids this cleanup stopped
        self.wrote = earlier.wrote if earlier else []           # (transaction counter before, after) of each database this cleanup dropped
        self.volumes = earlier.volumes if earlier else {}       # {native id of a volume: doubts its PostgreSQL server settled while it ran}

    @cached_property
    def ancestors(self):
        chain, pid = set(), os.getpid()
        while pid and pid not in chain:
            chain.add(pid)
            pid = procinfo.parent(pid)
        return chain

    @cached_property
    def open_paths(self):
        """(pid, path) each process of this user works in, runs from or holds open."""
        found = []
        for pid in procinfo.pids():
            if pid in self.ancestors or not procinfo.owned_by_me(pid):
                continue
            words = [w for w in (procinfo.cmdline(pid) or [])[:3] if w.startswith("/")]
            found += [(pid, path) for path in {procinfo.cwd(pid), *words, *(procinfo.open_paths(pid) or [])} if path.startswith("/")]
        return found

    @cached_property
    def _working(self):
        """{directory or file: pids that use it or something in it}."""
        found = {}
        for pid, used in self.open_paths:
            for place in (used, *map(str, Path(used).parents)):
                found.setdefault(place, set()).add(pid)
        return found

    @cached_property
    def bound(self):
        return resource_t3.bound()

    def users_of(self, path):
        """{("process", pid:start): name} of the processes that work in a path."""
        found = {}
        for pid in sorted(self._working.get(path, ())):
            try:
                found["process", f"{pid}:{procinfo.start_time(pid)}"] = f"process {pid} ({Path((procinfo.cmdline(pid) or ['?'])[0]).name})"
            except OSError:
                continue  # it ended meanwhile
        return found


def _content(path, size):
    """Hash of a file. Of one too large to be read each time: its start, its end and even samples between them."""
    found, step = hashlib.sha256(), max(1 << 20, size // 64)
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        if size <= HASHED:
            return hashlib.file_digest(stream, "sha256").hexdigest()
        for offset in [*range(0, size, step), max(0, size - (1 << 20))]:
            stream.seek(offset)
            found.update(stream.read(1 << 20))
    return found.hexdigest()


def _mark(path, name, st, budget):
    """(what shows that a file changed, bytes read for it). The system's change time cannot be set back, but it also moves when the root is
    renamed or a hard link is made elsewhere: there the content itself counts."""
    linked = st.st_nlink > 1 and not stat.S_ISDIR(st.st_mode)
    if name != "." and not linked:
        return st.st_ctime_ns, 0
    if not stat.S_ISREG(st.st_mode):
        return 0, 0
    if name != "." and st.st_size > budget:
        return st.st_ctime_ns, 0
    return _content(path, st.st_size), st.st_size


def _is_result(name):
    """Whether a file looks like somebody's result. Installed packages bring such files of their own."""
    return name.endswith(resource_docker.RESULTS) and not resource_docker.INSTALLED & set(Path(name).parts[:-2])


def _walk(path):
    """(digest, allocated, reclaimable, problems, data files, likely results) of a tree, never following a link or leaving its filesystem.

    Names are relative and the root's own change time is left out, so that the digest survives moving the tree aside."""
    root, deadline = os.lstat(path), time.monotonic() + WALK_SECONDS
    digest, allocated, links, problems, data, results, todo = hashlib.sha256(), 0, {}, [], [], [], []
    freed, budget = 0, HASHED

    def visit(name, st, place):
        nonlocal allocated, freed, budget
        try:
            changed, read = _mark(place, name, st, budget)
        except PermissionError:
            raise Unreadable(f"cannot read {place}") from None
        budget -= read
        digest.update(f"{name}\0{st.st_ino}\0{st.st_size}\0{st.st_mtime_ns}\0{changed}\n".encode("utf-8", "surrogateescape"))
        blocks = st.st_blocks * 512
        if stat.S_ISDIR(st.st_mode) or st.st_nlink == 1:
            allocated, freed = allocated + blocks, freed + blocks
        else:
            links.setdefault(st.st_ino, [0, st.st_nlink, blocks])[0] += 1
        if st.st_uid != os.getuid() and len(problems) < 3:
            problems.append(f"{name} belongs to another user")
    visit(".", root, path)
    base = len(str(path)) + 1
    if stat.S_ISDIR(root.st_mode):
        todo.append(str(path))
    while todo:
        if time.monotonic() > deadline:
            raise Unreadable(f"too large to inspect within {WALK_SECONDS} s")
        try:
            entries = sorted(os.scandir(todo.pop()), key=lambda e: e.name)
        except PermissionError as error:
            raise Unreadable(f"cannot read {error.filename}") from None
        for entry in entries:
            st = entry.stat(follow_symlinks=False)
            name = entry.path[base:]
            visit(name, st, entry.path)
            if entry.name == ".git" or entry.name.endswith(resource_docker.DATA_FILES):
                data.append(name)
            elif stat.S_ISREG(st.st_mode) and _is_result(f"{os.path.basename(path)}/{name}"):
                results.append(name)
            if stat.S_ISDIR(st.st_mode):
                if st.st_dev != root.st_dev:
                    problems.append(f"{entry.path} is another filesystem")
                else:
                    todo.append(entry.path)
    allocated += sum(blocks for _, _, blocks in links.values())
    freed += sum(blocks for seen, count, blocks in links.values() if seen >= count)
    return digest.hexdigest(), allocated, freed, problems, data, results


def changed_since(path, facts, host):
    """Why a path may not go although it was approved, or '': somebody uses it, or its content is no longer `facts.digest`."""
    if users := list(host.users_of(path).values()):
        return f"in use by {', '.join(users[:3])}"
    try:
        return "" if _walk(path)[0] == facts.digest else "its content changed at the last moment"
    except (Unreadable, OSError) as error:
        return f"it can no longer be read ({error})"


def _names(paths, limit=3):
    return ", ".join(paths[:limit]) + (f" and {len(paths) - limit} more" if len(paths) > limit else "")


def _status(path):
    """Changed tracked files, untracked files and ignored ones of a checkout."""
    out = git_state.git(path, "-c", "core.quotepath=off", "status", "--porcelain=v1", "--untracked-files=normal", "--ignored")
    if out is None:
        raise Unreadable("git cannot read the checkout")
    lines = out.splitlines()
    return ([line for line in lines if line[:2] not in ("??", "!!")], [line[3:] for line in lines if line.startswith("??")],
            [line[3:] for line in lines if line.startswith("!!")])


def _kept_nowhere(path, main, ignored, data):
    """Ignored files that no build recreates and that are not a copy of the main checkout's file."""
    lost = []
    for name in ignored:
        item = Path(path, name)
        if item.is_symlink() or git_state.rebuilt(path, name, data):
            continue
        twin = Path(main, name) if main else None
        if twin and item.is_file() and twin.is_file() and filecmp.cmp(item, twin, shallow=False):
            continue
        lost.append(name)
    return lost


def _checkout_loss(path, main, data):
    changed, untracked, ignored = _status(path)
    loss = []
    if changed:
        loss.append(f"{len(changed)} uncommitted changes")
    if untracked:
        loss.append(f"untracked files: {_names(untracked)}")
    if kept := _kept_nowhere(path, main, ignored, data):
        loss.append(f"ignored files that are in no other place: {_names(kept)}")
    return loss


def published(path, commit):
    """Whether a commit is in the default branch, by history or by patch, or on a remote branch."""
    target = git_state.default_ref(path)
    return git_state.merged(path, commit, target) in ("in history", "patch-equivalent") \
        or bool(git_state.git(path, "branch", "-r", "--contains", commit))


def _worktree(path, facts, data):
    listed = git_state.worktrees(path)
    entry = next((w for w in listed if os.path.realpath(w["worktree"]) == path), None)
    if entry is None or entry is listed[0]:
        raise Unreadable("git does not list it as a linked worktree")
    head, main = entry.get("HEAD", ""), listed[0]["worktree"]
    facts.loss = _checkout_loss(path, main, data)
    if not published(path, head):
        facts.loss.append(f"commits that are on no remote and not in the default branch ({head[:9]}, "
                          f"{entry.get('branch', 'detached HEAD').removeprefix('refs/heads/')})")
    if entry.get("locked"):
        facts.loss.append("the worktree is locked")
    facts.fingerprint += f" {head} {entry.get('branch', '')}"
    facts.steps = [("remove", ["git", "-C", main, "worktree", "remove", path])]


def _clone(path, facts, data):
    if not Path(path, ".git").is_dir():
        raise Unreadable("it is not a repository of its own")
    facts.loss = _checkout_loss(path, None, data)
    remotes = (git_state.git(path, "config", "--get-regexp", r"^remote\..*\.url$") or "").split()[1::2]
    alive = [url for url in remotes if not url.startswith(("/", ".", "file:")) or Path(url.removeprefix("file://")).exists()]
    unique = git_state.git(path, "rev-list", "--count", "HEAD", "--branches", "--tags", "--not", "--remotes")
    if unique != "0" or not alive:
        facts.loss.append(f"{unique or 'unknown'} commits that are on no remote" if alive else "it has no reachable remote")
    if (stashes := git_state.git(path, "stash", "list")) != "":
        facts.loss.append("stashed changes" if stashes else "its stashes cannot be read")
    if len(git_state.worktrees(path)) != 1:
        facts.loss.append("other worktrees belong to it, or git cannot list them")
    facts.steps = [("remove", [DELETE, path])]


def _protected(path):
    """Why a path may never be deleted as a resource, or ''."""
    path, home = Path(path), Path.home()
    stores = [home / name for name in (*command_risk.CREDENTIALS, *command_risk.HOME_STORES)]
    if str(path) in command_risk.SYSTEM_ROOTS or path == home or path in home.parents or path in stores:
        return "a system or home directory"
    if any(home / name in path.parents for name in command_risk.CREDENTIALS):
        return "credentials"
    return ""


def _path(row, host, facts):
    path = row["identity"]
    if not os.path.lexists(path):
        if left := _leftover(path, json.loads(row["attrs"]).get("native")):
            raise Unreadable(f"an interrupted cleanup left it at {left}")
        facts.exists = False
        return
    if os.path.realpath(path) != path:
        raise Unreadable("it is or passes through a symbolic link")
    if reason := _protected(path):
        raise Unreadable(reason)
    facts.seen, facts.born = resource_evidence.native(row["kind"], path, {}, host.docker)
    facts.digest, facts.size, facts.reclaimable, problems, data, results = _walk(path)
    facts.note, facts.fingerprint = "measured", f"{facts.seen} {facts.digest}"
    if (st := os.lstat(path)).st_size > HASHED and stat.S_ISREG(st.st_mode):
        facts.fingerprint += f" {st.st_ctime_ns}"  # only samples of it were read; moving it aside comes after this is compared
    if row["kind"] in ("worktree", "clone"):
        {"worktree": _worktree, "clone": _clone}[row["kind"]](path, facts, [name for name in data + results if name != ".git" and not name.startswith(".git/")])
    else:
        facts.steps = [("remove", [DELETE, path])]
        facts.loss += [f"it contains {_names(data)}"] if data and row["kind"] != "backup" else []
        facts.doubt += [f"it contains what may be results: {_names(results)}"] if results and row["kind"] != "backup" else []
    facts.loss += problems
    facts.holders |= host.users_of(path)
    try:
        facts.holders |= {("container", c["Name"].lstrip("/")): f"container {c['Name'].lstrip('/')}" for c in host.docker.binding(path)}
    except resource_docker.Missing:
        pass  # no Docker on this host, so no container mounts it
    managed = resource_t3.manages(path, host.bound)
    if managed:
        facts.used_by.append("T3, which manages this worktree")
    elif managed is None:
        facts.doubt.append("T3's records cannot be read, so nobody can say whether T3 manages it")


def _leftover(path, native):
    """Where a cleanup that died halfway put this very directory."""
    for item in Path(path).parent.glob(LEFTOVER + "*"):
        st = os.lstat(item)
        if f"{st.st_dev}:{st.st_ino}" == native:
            return str(item)
    return ""


def _branch(row, facts):
    repo, name = row["identity"].rsplit("#", 1) if "#" in row["identity"] else ("", "")
    commit = git_state.branch_commit(repo, name) if repo else ""
    if not commit:
        facts.exists = False
        return
    facts.size = facts.reclaimable = 0
    facts.seen, facts.fingerprint = commit, f"{commit} {git_state.git(repo, 'rev-parse', '--abbrev-ref', name + '@{upstream}') or ''}"
    created = git_state.git(repo, "reflog", "show", "--date=unix", "--format=%gd", f"refs/heads/{name}")
    stamps = [line.rsplit("{", 1)[-1].rstrip("}") for line in (created or "").splitlines()]
    facts.born = float(stamps[-1]) if stamps and stamps[-1].isdigit() else None
    if not published(repo, commit):
        facts.loss.append("commits that are on no remote and not in the default branch")
    facts.holders = {("worktree", os.path.realpath(w["worktree"])): f"worktree {w['worktree']}" for w in git_state.worktrees(repo)
                     if w.get("branch") == f"refs/heads/{name}"}
    facts.steps = [("remove", ["git", "-C", repo, "branch", "-d", name])]


def _process(row, facts):
    pid, start = row["identity"].split(":")
    try:
        facts.exists = str(procinfo.start_time(pid)) == start and procinfo.owned_by_me(pid)
    except OSError:
        facts.exists = False
    if facts.exists:
        facts.size = facts.reclaimable = 0
        facts.seen, facts.fingerprint = row["identity"], f"{row['identity']} {_boot()}"
        facts.running, facts.born = True, procinfo.started_at(pid)
        facts.steps = [("stop", [STOP, row["identity"]])]


def _boot():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def inspect(row, host):
    """Facts about one inventory row; anything that could not be read is an `error`, never a guess."""
    facts, kind = Facts(), row["kind"]
    try:
        if kind in PATH_KINDS:
            _path(row, host, facts)
        elif kind == "branch":
            _branch(row, facts)
        elif kind == "process":
            _process(row, facts)
        elif kind in ("container", "image", "volume", "network", "database"):
            getattr(resource_docker, kind)(host.docker, row, facts, host)
        else:
            facts.error = "FSA cannot inspect this kind of resource, check it by hand"
    except (Unreadable, resource_docker.Unavailable, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        facts.error = str(error) or type(error).__name__
    return facts


def background(threads, session):
    """(identity, name, started) of processes this session started that outlived the agent's shell."""
    marks = {f"T3CODE_THREAD_ID={thread}".encode() for thread in threads if thread}
    if not marks and session:
        marks = {f"{name}={session}".encode() for name in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")}
    found = []
    for pid in procinfo.pids():
        if not procinfo.owned_by_me(pid) or not marks & set(procinfo.environ(pid) or ()):
            continue
        parent = procinfo.parent(pid)
        if parent != 1 and Path((procinfo.cmdline(parent) or ["?"])[0]).name != "systemd":
            continue
        try:
            words = procinfo.cmdline(pid) or ["?"]
            script = next((Path(w).name for w in words[1:3] if not w.startswith("-") and "=" not in w and "://" not in w), "")
            found.append((f"{pid}:{procinfo.start_time(pid)}", f"{Path(words[0]).name} {script}".strip(), procinfo.started_at(pid)))
        except OSError:
            continue
    return found
