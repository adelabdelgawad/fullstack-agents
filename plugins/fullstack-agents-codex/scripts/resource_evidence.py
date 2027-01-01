"""What proves that a session created a resource: absent right before its command, there afterwards, and its command really ran.

An attempt is stored before the command and settled later from the harness's own transcript. Names, images and times never prove
ownership; a time that does not fit only takes it away."""
import glob
import hashlib
import json
import os
import re
import time
from pathlib import Path

import git_state
import resource_docker
import resource_store as store
import resource_t3

PATHS = {"worktree", "clone", "artifact", "backup", "path"}
OBJECTS = ("container", "image", "volume", "network")
CHUNK = 16 << 20  # bytes of transcript read for one attempt in one call; the rest is read next time
EARLY, LATE = 5, 6 * 3600
ID_LINE = re.compile(r"^[0-9a-f]{64}$", re.MULTILINE)
FAILED = re.compile(r"\b(?:fatal|error|failed|denied|cannot|can't|unable|no such|not found|already (?:exists|in use)|invalid|usage:|abort)", re.IGNORECASE)
SHORT = 20_000  # a longer output may have been cut, so that a failure in it is not seen
TAIL = 256
RESULT = (b'"tool_result"', b"_call_output", b'"CommandExecution"')
DENIED = re.compile(rb"user doesn't want to proceed|blocked by PreToolUse|PreToolUse:\w+ hook (?:error|returned)|\[fullstack-agents\] BLOCKED")
BASELINE_DAYS = 14


def _docker():
    return resource_docker.Docker(timeout=2)


# ---------------------------------------------------------------- before the command


def native(kind, identity, attrs, docker):
    """(identity of the real object or '' when there is none, when it was created); raises when nobody can say."""
    if kind in PATHS:
        if not os.path.lexists(identity):
            return "", None
        st = os.lstat(identity)
        return f"{st.st_dev}:{st.st_ino}", _birth(identity)
    if kind == "branch":
        return git_state.branch_commit(*identity.rsplit("#", 1)), None
    if kind == "compose":
        members = docker.members(identity)
        return " ".join(sorted(name for _, name, _ in members)), min((at for _, _, at in members if at), default=None)
    if kind == "database":
        return resource_docker.database_identity(docker, identity, attrs)
    if kind in OBJECTS:
        return resource_docker.object_identity(docker, kind, identity)
    raise resource_docker.Unavailable(f"{kind} cannot be checked")


def _birth(path):
    import subprocess
    anchor = Path(path, ".git")
    done = subprocess.run(["stat", "-c", "%W", "--", str(anchor if anchor.exists() else path)], capture_output=True, text=True, check=False)
    return float(done.stdout) if done.stdout.strip() not in ("", "0", "-") else None


def probe(events, docker=None):
    """[(event, absent True/False/None)]: whether each thing a command will create is there now. Reads only, before any write."""
    docker, found = docker or _docker(), []
    for event in events:
        if event["kind"] == "container" and event["attrs"].get("unnamed"):
            found.append((event, True))  # a new one by definition; its id comes from the command's own output
            continue
        try:
            found.append((event, not native(event["kind"], event["identity"], event.get("attrs") or {}, docker)[0]))
        except (resource_docker.Unavailable, OSError, ValueError, KeyError):
            found.append((event, None))
    return found


def position(path):
    """Where a transcript ends now, with the file's identity and what comes right before, so a replaced or rewritten file is noticed."""
    try:
        with open(path, "rb") as stream:
            return _place(stream, os.fstat(stream.fileno()).st_size)
    except OSError:
        return ""


def _place(stream, offset):
    stream.seek(max(0, offset - TAIL))
    before = hashlib.sha256(stream.read(min(offset, TAIL))).hexdigest()[:16]
    return f"{os.fstat(stream.fileno()).st_ino}:{offset}:{before}"


def _start(stream, place):
    """The stored offset while the file still says the same before it, else the start of the file."""
    offset = int((place or "0:0").split(":")[1] or 0)
    return offset if place and _place(stream, offset) == place else 0


def attempt(db, actor, probed, hook):
    """Store what a command is about to create. The hook may be delivered twice: the same call is one attempt."""
    now, transcript = time.time(), _transcript(hook)
    for event, absent in probed:
        call = hook.get("tool_use_id") or ""
        if call and db.execute("SELECT 1 FROM attempts WHERE call = ? AND kind = ? AND identity = ?",
                               (call, event["kind"], event["identity"])).fetchone():
            continue
        row = store.live(db, event["kind"], event["identity"])
        if row:
            store.refuse_claimed(db, row["id"])
        store.refuse_inside_claimed(db, event["identity"])
        db.execute("INSERT INTO attempts (kind, identity, event, owner, thread, lead, worker, absent, call, transcript, position, at) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (event["kind"], event["identity"], json.dumps(event, sort_keys=True), actor.owner, actor.thread, actor.lead, actor.worker,
                    None if absent is None else int(absent), call, transcript, position(transcript) if transcript else "", now))


def _transcript(hook):
    """The file that will hold the command's result; an in-process subagent writes its own."""
    path, agent = hook.get("transcript_path") or "", hook.get("agent_id") or ""
    if path and agent and path.endswith(".jsonl"):
        return f"{path[:-6]}/subagents/agent-{agent}.jsonl"
    return path


# ---------------------------------------------------------------- after the command


def _result(row):
    """(state, output line, new position). `pending`: read to the end and not there yet; `partial`: more to read;
    `missing`: the transcript is gone, was cut or never named the command."""
    if not row["call"] or not row["transcript"]:
        return "missing", b"", row["position"]
    try:
        call = row["call"].encode()
        with open(row["transcript"], "rb") as stream:
            start = _start(stream, row["position"])
            end = start + CHUNK
            stream.seek(start)
            while start < end:
                line = stream.readline()
                if not line.endswith(b"\n"):
                    return "pending", b"", _place(stream, start)  # an unfinished record is read again next time
                start += len(line)
                if call in line and any(word in line for word in RESULT):
                    return "finished", line, _place(stream, start)
            return "partial", b"", _place(stream, start)
    except OSError:
        return ("pending" if not row["position"] and time.time() - row["at"] < 3600 else "missing"), b"", row["position"]


def _contested(db, row):
    """Whether another session tried to create the same thing around the same time."""
    return bool(db.execute("SELECT 1 FROM attempts WHERE kind = ? AND identity = ? AND owner <> ? AND at BETWEEN ? AND ?",
                           (row["kind"], row["identity"], row["owner"], row["at"] - LATE, row["at"] + LATE)).fetchone())


def _text_of(content):
    return content if isinstance(content, str) else "\n".join(str(part.get("text", "")) for part in content or [] if isinstance(part, dict))


def _outcome(line, call):
    """(whether the whole command line succeeded, or None when its result does not say; what it printed)."""
    try:
        record = json.loads(line)
        payload = record.get("payload") or {}
        if (item := payload.get("item") or {}).get("type") == "CommandExecution":
            code = item.get("exit_code")
            return None if code is None else code == 0, str(item.get("aggregated_output") or "")
        if str(payload.get("type", "")).endswith("_call_output"):
            text = _text_of(payload.get("output"))
            codes = re.findall(r'(?:"exit_code"\s*:\s*|exited with code )(-?\d+)', text)
            return None if len(codes) != 1 else codes[0] == "0", text.replace("\\n", "\n").replace('"', "\n")
        block = next(part for part in record["message"]["content"] if part.get("tool_use_id") == call)
        text, more = _text_of(block.get("content")), record.get("toolUseResult")
        if text.startswith("Command running in background") or isinstance(more, dict) and (more.get("interrupted") or more.get("backgroundTaskId")):
            return None, text
        return not block.get("is_error"), text
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return None, ""


def _ran(event, line, call, native_id, made=False):
    """Why the creating command itself is known to have run and succeeded, or ''. The result of another step of the line says nothing."""
    link, (success, text) = (event.get("link") or "").split(), _outcome(line, call)
    if success and "chain" in link:
        return "the whole command line succeeded, which needs this step"
    if "ran" not in link:
        return ""
    name = re.escape(event.get("name") or "")
    printed = made or native_id in ID_LINE.findall(text) or (event["kind"] in ("worktree", "branch") and name and re.search(
        rf"^Preparing worktree \((?:new|resetting) branch '{name}'", text, re.MULTILINE)) or (event["kind"] == "clone" and re.search(
            rf"^Cloning into '(?:[^'\n]*/)?{name}'", text, re.MULTILINE))
    if printed:
        return "its own output says that it made it"
    if success and "muted" not in link and len(text) < SHORT and not FAILED.search(text):
        return "it ran unconditionally and reported no failure"
    return ""


def _unnamed(db, row, line, docker, event):
    """(ownership, evidence, native id, created at) of a container Docker named itself: only an id this very command printed tells which."""
    if DENIED.search(line):
        return "", "this task's command was refused", "", None
    _, text = _outcome(line, row["call"])
    ids = sorted(set(ID_LINE.findall(text)))
    found = [item for item in (docker.one("container", name) for name in ids[:20]) if item and item["Config"].get("Image") == event["attrs"]["image"]]
    if len(found) != 1:
        return "", "the command printed no container id that is still there", "", None
    item, name = found[0], found[0]["Name"].lstrip("/")
    event.update(identity=name, name=name, attrs={**event["attrs"], "unnamed": False})
    born, known = resource_docker.epoch(item["Created"]), store.live(db, "container", name)
    if known and known["owner"] != row["owner"]:
        return store.UNKNOWN, "another session already tracks it", item["Id"], born
    if not born or not row["at"] - EARLY <= born <= row["at"] + LATE:
        return store.FOUND, "its creation time does not fit this task's command", item["Id"], born
    if len(ids) != 1 or not _ran(event, line, row["call"], item["Id"]):
        return store.UNKNOWN, "the command's output does not prove that this command made it", item["Id"], born
    return store.CREATED, "the command printed its id", item["Id"], born


def _members_made(db, row, line, docker):
    """{"kind name": native id} of the stack members this command's own output reports as made, with those of earlier runs."""
    known = store.live(db, "compose", row["identity"])
    made = json.loads(known["attrs"]).get("made", {}) if known and known["owner"] == row["owner"] else {}
    words = rb"Creat|Recreat|Buil" + (rb"|Start" if row["absent"] else b"")  # a stack that was there may only have been started
    for kind, name, _ in docker.members(row["identity"]):
        if re.search(rb"(?<![\w.-])" + re.escape(name.encode()) + rb"[\\\"]*\s+(?:" + words + rb")", line):
            native_id, born = resource_docker.object_identity(docker, kind, name)
            if native_id and (born is None or born >= row["at"] - EARLY):
                made[f"{kind} {name}"] = native_id
    return made


def _judge(db, row, event, state, line, docker):
    """(ownership, evidence, native identity, created at); ownership '' when nothing is there."""
    if event["kind"] == "container" and event["attrs"].get("unnamed"):
        return _unnamed(db, row, line, docker, event)
    identity, born = native(row["kind"], row["identity"], event.get("attrs") or {}, docker)
    if not identity:
        return "", "it is not there", "", None
    made = False
    if row["kind"] == "compose":
        members, known = _members_made(db, row, line, docker), store.live(db, "compose", row["identity"])
        made = members != (json.loads(known["attrs"]).get("made", {}) if known and known["owner"] == row["owner"] else {})
        event["attrs"] = {**(event.get("attrs") or {}), "made": members}
    if row["absent"] == 0:
        return store.BEFORE, "it was there before the command", identity, born
    if row["absent"] is None:
        return store.UNKNOWN, "nobody could check whether it was there before the command", identity, born
    if state == "missing":
        return store.UNKNOWN, "the transcript no longer shows whether the command ran", identity, born
    if DENIED.search(line):
        return store.FOUND, "this task's command was refused, so something else made it", identity, born
    if _contested(db, row):
        return store.UNKNOWN, "two sessions tried to create it at about the same time", identity, born
    if born and not row["at"] - EARLY <= born <= row["at"] + LATE:
        return store.FOUND, "its creation time does not fit this task's command", identity, born
    if not (proof := _ran(event, line, row["call"], identity, made)):
        return store.UNKNOWN, "this task's command may not have made it: its result does not show that this step ran and succeeded", identity, born
    return store.CREATED, f"absent right before this task's command and there afterwards; {proof}", identity, born


class Whose:
    """The session that made an attempt, so settling it from the lead keeps its owner."""

    def __init__(self, row):
        self.owner, self.thread, self.lead, self.worker = row["owner"], row["thread"], row["lead"], row["worker"]


def settle(db, actor, docker=None):
    """Turn finished attempts into resources. Returns how many are still open or could not be proven.

    The same transaction stores the result and the transcript position, so an interrupted run repeats nothing."""
    rows = store.attempts(db, actor)
    docker, left = docker or _docker(), 0
    for row in rows:
        state, line, place = _result(row)
        if state == "pending" and time.time() - row["at"] > LATE:
            state = "missing"  # its session ended before the result was written
        if state in ("pending", "partial"):
            left += 1
            db.execute("UPDATE attempts SET position = ? WHERE id = ?", (place, row["id"]))
            continue
        event = json.loads(row["event"])
        try:
            ownership, evidence, identity, born = _judge(db, row, event, state, line, docker)
        except (resource_docker.Unavailable, OSError, ValueError, KeyError):
            left += 1
            continue  # Docker does not answer: the attempt stays open
        if ownership:
            attrs = {**(event.get("attrs") or {}), "native": identity, **({"born": born} if born and row["kind"] in PATHS else {})}
            store.record(db, Whose(row), {**event, "attrs": attrs, "ownership": ownership, "evidence": evidence}, at=row["at"])
        db.execute("UPDATE attempts SET state = 'settled', outcome = ?, settled_at = ?, position = ? WHERE id = ?",
                   (f"{ownership or 'nothing'}: {evidence}", time.time(), place, row["id"]))
    return left


# ---------------------------------------------------------------- what no command showed


def _baseline_file(owner):
    return store.state_dir() / "baselines" / (store.digest(owner)[:32] + ".json")


def absent_at_start(owner, kind, name):
    """Whether the snapshot says that an object was not there when the session began; None without a snapshot of that kind."""
    try:
        base = json.loads(_baseline_file(owner).read_text())
    except (OSError, ValueError):
        return None
    return None if kind in base["missing"] or kind not in base["seen"] else name not in base["seen"][kind]


def has_baseline(owner):
    """Cheap enough for every script-like command: one stat."""
    try:
        return time.time() - _baseline_file(owner).stat().st_mtime < BASELINE_DAYS * store.DAY
    except OSError:
        return False


def _seen_now(repos, docker):
    """Names and ids of this host's Docker objects and of the repositories' worktrees."""
    seen, missing = {}, []
    for kind in OBJECTS:
        try:
            seen[kind] = docker.names(kind)
        except resource_docker.Missing:
            seen[kind] = []  # no Docker on this host: there is nothing to compare
        except resource_docker.Unavailable:
            missing.append(kind)
    listed = [git_state.worktrees(repo) for repo in repos if Path(repo, ".git").exists()]
    seen["worktree"] = sorted({os.path.realpath(w["worktree"]) for worktrees in listed for w in worktrees})
    return seen, missing + ["worktree"] * (not all(listed))


def take_baseline(owner, repos, docker=None):
    """One snapshot per session of what is there already, so a script's leftovers can be told from it later."""
    path = _baseline_file(owner)
    seen, missing = _seen_now(repos, docker or _docker())
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(f"{path.name}.{os.getpid()}")
    temporary.write_text(json.dumps({"at": time.time(), "repos": sorted(repos), "seen": seen, "missing": missing}))
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    for old in path.parent.glob("*.json"):
        if time.time() - old.stat().st_mtime > BASELINE_DAYS * store.DAY:
            old.unlink(missing_ok=True)


def appeared(owner, repos, docker):
    """({kind: names} that are new since the baseline, why the comparison is incomplete or '')."""
    try:
        base = json.loads(_baseline_file(owner).read_text())
    except (OSError, ValueError):
        return {}, "no snapshot from the start of this session, so resources made inside scripts cannot be told apart"
    now, missing = _seen_now(sorted({*repos, *base["repos"]} if repos else base["repos"]), docker)
    known = {path for path in base["seen"].get("worktree", [])}
    new = {kind: [n for n in names if n not in set(base["seen"].get(kind, []))] for kind, names in now.items() if kind != "worktree"
           and kind not in base["missing"]}
    new["worktree"] = [p for p in now["worktree"] if p not in known and any(
        p in {os.path.realpath(w["worktree"]) for w in git_state.worktrees(repo)} for repo in base["repos"])]
    gaps = sorted({*missing, *base["missing"]})
    return new, f"Docker or git did not answer for: {', '.join(gaps)}" if gaps else ""


WORKDIR = "com.docker.compose.project.working_dir"


def linked(db, owner, repos, docker, limit=200):
    """([(kind, name, native id)] new since the baseline and tied to this task's repositories, other new names, why it is incomplete)."""
    new, gap = appeared(owner, repos, docker)
    if not _baseline_file(owner).exists() and not _acted(db, owner):
        gap = ""  # a lead whose workers did everything: the first such command of its own would have taken the snapshot
    repos = sorted({*repos, *_baseline_repos(owner)})
    ours, others = [], []
    for path in new.get("worktree", []):
        if os.path.exists(path) and resource_t3.manages(path) is False and not store.live(db, "worktree", path):
            ours.append(("worktree", path, native("worktree", path, {}, docker)[0]))
    for kind in OBJECTS:
        if len(new.get(kind, [])) > limit:
            gap = gap or f"more than {limit} new objects of the kind {kind}, only the first {limit} were looked at"
        for entry in new.get(kind, [])[:limit]:
            if kind == "image" and entry.endswith("<none>:<none>"):
                continue
            try:
                item = docker.one(kind, entry.partition(" ")[2] if kind == "image" else entry)
            except resource_docker.Unavailable as error:
                gap = gap or str(error)
                break
            name = (entry.partition(" ")[2] if kind == "image" else item["Name"].lstrip("/")) if item else ""
            if not name or store.live(db, kind, name):
                continue
            labels = (item["Config"].get("Labels") if kind in ("container", "image") else item.get("Labels")) or {}
            folder = labels.get(WORKDIR) or ""
            if folder and any(folder == repo or folder.startswith(repo + "/") for repo in repos):
                ours.append((kind, name, resource_docker.object_identity(docker, kind, name)[0]))
            else:
                others.append(f"{kind} {name}")
    return ours, others, gap


def _acted(db, owner):
    """Whether this session itself ran a command that creates something or may do so inside a script."""
    return bool(store.marked(db, f"scripted:{owner}") or db.execute("SELECT 1 FROM attempts WHERE owner = ? LIMIT 1", (owner,)).fetchone()
                or db.execute("SELECT 1 FROM resources WHERE owner = ? AND source = 'rollout' LIMIT 1", (owner,)).fetchone())


def _baseline_repos(owner):
    try:
        return json.loads(_baseline_file(owner).read_text())["repos"]
    except (OSError, ValueError, KeyError):
        return []


# ---------------------------------------------------------------- Codex sessions whose hooks did not run


def rollout_of(session):
    """The rollout file of a Codex session, or ''."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    found = [path for place in ("sessions/*/*/*", "archived_sessions") for path in
             glob.glob(f"{home}/{place}/rollout-*{glob.escape(session)}.jsonl")] if session else []
    return max(found, key=os.path.getmtime, default="")


def scan_rollout(db, actor, path, read):
    """Resources of commands that no hook saw, one bounded step: (seen, whether it was read to its very end, whether this step got further).
    They stay unproven: nobody looked before. A last record that is still being written is not the end.

    `read(text, cwd)` is resource_detect.read for a finished command. The offset and the rows are stored together."""
    key = f"rollout:{path}"
    seen = 0
    with open(path, "rb") as stream:
        first = start = _start(stream, store.marked(db, key))
        end = start + 4 * CHUNK
        stream.seek(start)
        while start < end:
            line = stream.readline()
            if not line.endswith(b"\n"):
                break
            start += len(line)
            if b'"CommandExecution"' in line:
                seen += _from_rollout(db, actor, line, read)
        store.mark(db, key, _place(stream, start))
        return seen, start >= os.fstat(stream.fileno()).st_size, start > first


def _from_rollout(db, actor, line, read):
    from urllib.parse import unquote, urlparse
    try:
        item = json.loads(line)["payload"]["item"]
        text, cwd, at = item["command"][-1], unquote(urlparse(item["cwd"]).path), (item.get("started_at_ms") or 0) / 1000
    except (ValueError, KeyError, TypeError, IndexError):
        return 0
    count = 0
    for event in read(text, cwd).created:
        if event["kind"] == "container" and event["attrs"].get("unnamed") or store.live(db, event["kind"], event["identity"]) or \
                db.execute("SELECT 1 FROM attempts WHERE kind = ? AND identity = ? AND owner = ?",
                           (event["kind"], event["identity"], actor.owner)).fetchone():
            continue
        store.record(db, actor, {**event, "ownership": store.FOUND, "source": "rollout",
                                 "evidence": "named by a command of this Codex session that no hook checked beforehand"}, at=at or None)
        count += 1
    return count
