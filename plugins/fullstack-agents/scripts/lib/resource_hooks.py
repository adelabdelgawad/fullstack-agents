"""Resource rules inside the hooks FSA already runs: refuse what could destroy a resource, remember what a command may create.

Ordinary commands pass when tracking fails, and the gap is written down. A removal whose target, identity or use cannot be
checked is refused. No environment variable changes that; only `fsa-resource cleanup` removes, after the user's approval."""
import contextlib
import glob
import json
import os
import re
import sqlite3
import stat
import sys
import time
from functools import cached_property
from pathlib import Path

import command_risk
import git_state
import resource_copies
import resource_detect
import resource_disk
import resource_operands
import shell_commands

ERRORS = (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, RecursionError)
ROUTE = ("Removal is the user's decision: run `fsa-resource review`, put its report in the reply, and after his \"Approve RV<number>\" run "
         "`fsa-resource cleanup RV<number>`. Meanwhile use a new name, or `docker run --rm` for a throwaway container.")
GUARDED = ("FSA_RESOURCES_DIR", "FSA_TASKS_DIR", "FSA_ROLE", "FSA_RUN_ID", "FSA_LEAD_SESSION", "FSA_IMPLEMENTER_RUN", "T3CODE_THREAD_ID", "T3CODE_HOME",
           "XDG_RUNTIME_DIR")
OWN_TOOL = re.compile(r"\bfsa-resource\b|\bresource_(?:cli|answer|cleanup|remove|store)\b|\bresources\.py\b")
OWN_DATA = re.compile(r"fullstack-agents/resources/|\binventory\.sqlite\b|\bfullstack-agents-resources\.jsonl\b|\bstatev2\.sqlite\b|fullstack-agents/(?:tasks/)?coordination/")
# The hook that records the user's words: run by hand, or its functions called from inline code, it would forge them.
PROMPT_HOOK = re.compile(r"run-hook\.cmd|stop-guard|stop_guard|hook\.py|record_prompt|request_inbox|coordination_log")
HOOK_SCRIPTS = {"run-hook.cmd", "fsa-stop-guard", "stop-guard", "stop_guard.py", "hook.py"}
RECORDER = re.compile(r"\brecord_prompt\b|\brequest_inbox\b|\bcoordination_log\b|(?:stop-guard|stop_guard\.py|hook\.py)\W+(?:\w+\W+){0,3}prompt\b")
TRANSCRIPTS = re.compile(r"\.claude/projects/\S*\.jsonl|\.codex/sessions/")
PLACES = re.compile(r"(?:\bcd|\s-C)\s+(['\"]?)([^\s'\";&|]+)\1")
READERS = {"ls", "stat", "du", "wc", "file", "head", "tail", "cat", "grep", "rg", "git", "echo", "printf", "test", "[", "less", "sha256sum", "find", "jq"}
SQL_WRITE = re.compile(r"\b(?:insert|update|delete|replace|drop|alter|attach|vacuum)\b", re.IGNORECASE)
AGENT_MAY_NOT = re.compile(r"\bfsa-resource\b[^\n;|&]*\s(?:answer|cleanup|revoke|adopt|repair)\b")
TURN_BLOCKS = 2
COPY_LIMIT = 1 << 30
LOOK_SECONDS = 2


class Refusal(Exception):
    pass


PROBLEMS = []  # what went wrong in this process although the hook went on; its heartbeat says so


def _report(error):
    PROBLEMS.append(error)
    print(f"resource tracking incomplete: {error}", file=sys.stderr)


def trouble():
    """The last tracking failure for the hook's health record, or ''."""
    import hook_health
    return hook_health.describe(PROBLEMS[-1]) if PROBLEMS else ""


def actor_of(hook):
    """Who runs the command. A Codex hook knows T3's home but not always the thread, which T3's database names."""
    import resource_store as store
    import resource_t3
    session = hook.get("session_id") or ""
    if not os.environ.get("T3CODE_THREAD_ID") and os.environ.get("T3CODE_HOME") and (thread := resource_t3.of_codex(session)):
        os.environ["T3CODE_THREAD_ID"] = thread
    return store.Actor(session, hook.get("agent_id") or "")


# ---------------------------------------------------------------- before a command


def _is_ours(script, cwd):
    """Whether a script word may be FSA's own hook; `hook.py` is a common name."""
    return os.path.basename(script) != "hook.py" or "$" in script or "fullstack-agents" in os.path.realpath(os.path.join(cwd, os.path.expanduser(script)))


def _speaks_for_user(command, name, words, cwd):
    """Whether a command would write down words as the user's: the prompt hook run by hand, or its recorder called from inline code."""
    if name in READERS:
        return False
    scripts = [word for word in command.argv if os.path.basename(word) in HOOK_SCRIPTS and _is_ours(word, cwd)]
    if scripts and any(word.strip("'\"") == "prompt" or "$" in word for word in command.argv if word not in scripts):
        return True
    inline = any(re.fullmatch(r"-[A-Za-z]*[ce]", word) for word in command.argv[1:3]) or command.stdin
    if inline and RECORDER.search(f"{words} {command.stdin}"):
        return True
    written = command.redirects + (command.argv[1:] if name in ("tee", "cp", "mv", "dd", "truncate") else [])
    return any(map(TRANSCRIPTS.search, written))


def _forgery(text, agent, cwd):
    """Why a command that reaches for the approval machinery itself is refused. Only command words count, so prose stays free."""
    if not (OWN_TOOL.search(text) or OWN_DATA.search(text) or PROMPT_HOOK.search(text) or TRANSCRIPTS.search(text)):
        return ""
    runs_tool = False
    for command in shell_commands.parse(text):
        name, words = shell_commands.program(command), " ".join(command.argv)
        if _speaks_for_user(command, name, words, cwd) or any(map(TRANSCRIPTS.search, command.redirects)):
            return "only the harness reports what the user wrote"
        if name in READERS and not any(map(OWN_DATA.search, command.redirects)) and not (name == "find" and "-delete" in command.argv):
            continue
        runs_tool = runs_tool or bool(OWN_TOOL.search(words))
        if OWN_DATA.search(f"{words} {command.stdin} {' '.join(command.redirects)}") and not (
                name == "sqlite3" and "statev2.sqlite" in words and not SQL_WRITE.search(words + command.stdin)):
            return "the inventory and the record of the user's messages are changed only by FSA's own commands"
        if agent and AGENT_MAY_NOT.search(words):
            return "a subagent never answers or runs a cleanup: report the resources to the lead"
    if runs_tool and (found := next((n for n in GUARDED if re.search(rf"\b{n}=|(?:\bunset|\s-u)\s+(?:\w+\s+)*{n}\b", text)), None)):
        return f"{found} says whose resources these are and is never changed for an fsa-resource command"
    return ""


def _inside(path, root):
    return (path + "/").startswith(root.rstrip("/") + "/")


def _checkouts(path):
    """The first repository or worktree that a deletion of `path` takes along, at any depth. Raises when it cannot look everywhere."""
    end, todo = time.monotonic() + LOOK_SECONDS, [path] if os.path.isdir(path) else []
    while todo:
        folder = todo.pop()
        with os.scandir(folder) as listing:
            entries = {entry.name: entry for entry in listing}
        if ".git" in entries or {"HEAD", "objects", "refs"} <= entries.keys():
            return [folder]
        todo += [entry.path for entry in entries.values() if entry.is_dir(follow_symlinks=False)]
        if time.monotonic() > end and os.path.basename(path) not in resource_operands.MADE_AGAIN:
            raise OSError("it is too large to look for repositories inside; remove its parts one by one")
    return []


class _Tracked:
    """The tracked paths, read once per command and only when a path is removed. An unreadable inventory is an error here."""
    KINDS = "('worktree', 'clone', 'artifact', 'backup', 'path')"

    def __init__(self, actor):
        self.actor = actor

    @cached_property
    def holding(self):
        """{path: tracked rows that are there or below it}"""
        import resource_store as store
        found = {}
        if store.exists():
            with store.connect() as db:
                for row in db.execute(f"SELECT id, kind, identity, owner, class, retention FROM resources WHERE state = 'active' AND kind IN {self.KINDS}"):
                    path = row["identity"]
                    while os.path.lexists(row["identity"]):
                        found.setdefault(path, []).append(row)
                        if path == os.path.dirname(path):
                            break
                        path = os.path.dirname(path)
        return found

    def near(self, cwd):
        """A tracked file that an operand nobody can name might mean: this task's own or one below the working directory."""
        return next((row for path, row in self.rows() if os.path.isfile(path) and (row["owner"] == self.actor.owner or _inside(path, cwd))), None)

    def rows(self):
        return [(path, row) for path, rows in self.holding.items() for row in rows if path == row["identity"]]


def _renewed(path, rows, actor):
    """Whether this command may delete a directory because it makes it again: only what a package manager or Cargo marked as its own,
    with no checkout in it and nothing tracked but this task's own record of it."""
    if os.path.basename(path) not in ("node_modules", ".venv", "venv", "target") or not git_state.marked(path) or _checkouts(path):
        return False
    return all(row["identity"] == path and row["owner"] == actor.owner and not row["retention"] and row["class"] != "persistent" for row in rows)


def _path_removal(path, found, tracked):
    """What deleting `path` would take that only the user may give up, or ''. An ordinary file is never anybody's question."""
    if not os.path.lexists(path):
        return ""
    folder, name = os.path.split(path)
    if name == ".git" or os.path.basename(folder) == ".git" and name in ("HEAD", "objects", "refs"):
        return f"the history of the checkout {folder}"
    if not os.path.islink(path) and (checkouts := _checkouts(path)):
        return f"the checkout {checkouts[0]}"
    rows = tracked.holding.get(path)
    if not rows or path in found.replaced and _renewed(path, rows, tracked.actor):
        return ""
    row = rows[0]
    return f"the tracked {row['kind']} {row['identity']} (RS{row['id']})"


def _open_operand(start, recursive, found, tracked, cwd):
    """What a removal could take whose operand only the shell knows, or ''. Its literal start limits what it can mean."""
    if not start:
        if recursive:
            return "a directory that only the shell knows"
        row = tracked.near(cwd)
        return f"a file that only the shell knows, and {row['identity']} (RS{row['id']}) is tracked" if row else ""
    if start.startswith("*/"):
        row = next((row for path, row in tracked.rows() if f"{start[1:]}/" in f"{path}/"), None)
        return f"the tracked {row['kind']} {row['identity']} (RS{row['id']})" if row else ""
    places = [start.rstrip("/") or "/"] * start.endswith("/") + [p for _, p in zip(range(200), glob.iglob(glob.escape(start) + "*"))]
    return next(filter(None, (_path_removal(place, found, tracked) for place in places)), "")


def _object_removal(kind, name, docker):
    """An existing named object, or '' when it is verified absent. Raises when nobody can say."""
    import resource_docker
    import resource_evidence
    kind = "compose" if kind == "compose-volumes" else kind
    if kind == "database" and not name.startswith("host/") and not resource_docker.object_identity(docker, "container", name.split("/")[0])[0]:
        raise resource_docker.Unavailable(f"there is no container {name.split('/')[0]} to ask about the database")
    attrs = {"container": name.split("/")[0], "user": _server_user(name, docker)} if kind == "database" and not name.startswith("host/") else {}
    return f"the {kind} {name.rsplit('#', 1)[-1]}" if resource_evidence.native(kind, name, attrs, docker)[0] else ""


def _server_user(name, docker):
    item = docker.one("container", name.split("/")[0])
    environment = dict(e.partition("=")[::2] for e in (item or {}).get("Config", {}).get("Env") or [])
    return environment.get("POSTGRES_USER") or "postgres"


def _removals(found, docker, actor, cwd):
    """Refuse every removal of something that exists, tracked or not, temporary or not, one's own or not."""
    import resource_docker
    if found.dynamic:
        raise Refusal(f"this removes {found.dynamic[0]}, which cannot be identified before it runs. Name the exact resource. {ROUTE}")
    tracked, tops = _Tracked(actor), {name for kind, name in found.removed if kind == "path"}
    for start, recursive in dict.fromkeys(found.opened):
        try:
            taken = _open_operand(start, recursive, found, tracked, cwd)
        except (*ERRORS, *_damage()) as error:
            raise Refusal(f"nobody can check now what this removes ({error}). {ROUTE}") from None
        if taken:
            raise Refusal(f"this may remove {taken}. Name the exact path. {ROUTE}")
    for kind, name in dict.fromkeys(found.removed):
        if kind == "path" and os.path.dirname(name) in tops:
            continue  # goes with its directory, which is checked itself
        try:
            taken = _path_removal(name, found, tracked) if kind == "path" else _object_removal(kind, name, docker)
        except resource_docker.Missing:
            continue  # no Docker client here, so the command cannot remove anything either
        except (resource_docker.Unavailable, *ERRORS, *_damage()) as error:
            raise Refusal(f"this removes the {kind} {name}, and nobody can check now what it is ({error}). {ROUTE}") from None
        if taken:
            raise Refusal(f"this removes {taken}. {ROUTE}")
    for step in found.recreated:
        _recreation(step, docker)


def _recreation(step, docker):
    """Compose makes a container anew and drops what was written inside it: refused while that holds anything but traces of running."""
    import resource_docker
    try:
        written = resource_docker.lost_by_recreation(docker, step)
    except resource_docker.Missing:
        return
    except (resource_docker.Unavailable, *ERRORS) as error:
        raise Refusal(f"this may recreate the containers of {step['project']}, and nobody can check now what they hold ({error}). Try again, or use "
                      "`up --no-recreate`") from None
    if written:
        raise Refusal(f"this may recreate a container that holds files outside its volumes: {', '.join(written[:3])}. Copy it out with `docker cp` "
                      "and delete it inside the container first, or use `restart` or `up --no-recreate`.")


def _stops(db, actor, found):
    for kind, name in found.stopped:
        row = db.execute("SELECT id, owner FROM resources WHERE kind = ? AND identity = ? AND state = 'active'", (kind, name)).fetchone()
        if row and row["owner"] != actor.owner:
            raise Refusal(f"this stops the {kind} {name} (RS{row['id']}) that another session tracks. Ask the user first.")


# ---------------------------------------------------------------- disk


def _sizes(found):
    """The filesystem that a file of a stated size or a plain copy brings to STOP, or None. A copy of which nobody can tell goes to `found.unclear`."""
    for size, copy, target in found.sized:
        row, why = resource_disk.volume(target), ""
        if "room_gib" not in row:
            continue
        expected = (row["expected_gib"] or COPY_LIMIT / resource_disk.GIB) * resource_disk.GIB
        limit = max(row["room_gib"] * resource_disk.GIB, expected)
        if copy and copy.sure:
            size, why = resource_copies.needs(copy, limit)
        if copy and (not copy.sure or why == resource_copies.LINKED):
            size, why = 0, resource_copies.rare(copy, expected)
        if size > limit or why == resource_copies.SLOW and row["level"] == "STOP":
            return row
        found.unclear += [(why, target)] if why else []
    return None


def _unclear(found):
    """The line about copies that may be too large."""
    texts = dict.fromkeys(why + (f" ({resource_disk.describe(resource_disk.volume(target))})" if target else "") for why, target in found.unclear)
    return (f"[fullstack-agents] Disk: nobody can tell beforehand whether this copy fits: {'; '.join(texts)}. If it may be large, compare its size (`du -sh`, "
            "`rsync -n --stats`) with the free space first.") if texts else ""


def _needs_image(need, docker):
    """Whether `run` or `compose up` has to fetch or build an image first; unknown counts as yes."""
    import resource_docker
    try:
        if need[0] == "image":
            return docker.one("image", need[1]) is None
        code, out, _ = docker.run("docker", "compose", *need[1], "config", "--images", cwd=need[2] or None, env=dict(need[3]))
        return bool(code) or any(docker.one("image", name) is None for name in out.split())
    except resource_docker.Unavailable:
        return True


def _borrowed(place, docker):
    import resource_docker
    try:
        return resource_disk.borrowed(place, docker)
    except resource_docker.Unavailable as error:
        raise Refusal(f"this writes a lot to a place that `--volumes-from` may bring along, and nobody can check now where that is ({error}). Name an "
                      "existing container, make it in a command of its own first, or mount the folder with `-v`") from None


def _places(found, docker):
    """{filesystem path: needs} of everything the command may fill; what depends on a measurement comes with its test."""
    roots = resource_disk.docker_roots() if found.needs or any(p == "docker" or p.startswith("container:") for p in found.heavy) else []
    sure = [path for place in found.heavy for path in (roots if place == "docker" else resource_disk.data_of(place[10:]) or roots
                                                      if place.startswith("container:") else _borrowed(place[9:], docker)
                                                      if place.startswith("borrowed:") else [place])]
    return sure, roots


def _disk(found, docker):
    """Refuse an expensive step whose destination is at STOP; the rows of the destinations otherwise."""
    sure, roots = _places(found, docker)
    rows = resource_disk.volumes(sure)
    stopped = list(filter(resource_disk.full, rows))
    if not stopped and (tight := list(filter(resource_disk.full, resource_disk.volumes(roots)))) and any(_needs_image(n, docker) for n in found.needs):
        stopped = tight
    for sources, target in found.bulk if not stopped else ():
        row = resource_disk.volume(target)
        if row["level"] == "STOP" and resource_copies.large(sources, COPY_LIMIT):
            stopped = [row]
            break
    if not stopped and (row := _sizes(found)):
        stopped = [row]
    if stopped:
        raise Refusal(f"this writes a lot to a filesystem that is at its STOP limit or would reach it: {'; '.join(map(resource_disk.describe, stopped))}. Reuse what is "
                      "there, write to a healthy filesystem, or tell the user what fills this one (`fsa-resource preflight`, `fsa-hygiene`) and "
                      "ask for a cleanup. Reading, diagnosing, editing and approved cleanups go on.")
    return rows


def _disk_note(db, actor, rows):
    """The WARN line, once per change of level and filesystem."""
    import resource_store as store
    news = [row for row in rows if store.mark(db, f"disk:{actor.owner}:{row['mount']}", row["level"]) and row["level"] != "OK"]
    return resource_disk.note(news)


# ---------------------------------------------------------------- one command


def _places_of(text, cwd):
    """The working directory and the folders a command changes to, each with the folders above it."""
    found = {os.path.realpath(cwd)} | {os.path.realpath(os.path.join(cwd, os.path.expanduser(match[2]))) for match in PLACES.finditer(text)}
    return sorted(found | {str(parent) for place in found for parent in Path(place).parents})


def _checkouts_at(db, places):
    """Tracked checkouts a command works in, found by key."""
    return db.execute("SELECT kind, identity, owner FROM resources WHERE state = 'active' AND kind IN ('worktree', 'clone') AND identity IN "
                      f"({', '.join('?' * len(places))})", places).fetchall()


def _visited(db, actor, text, cwd):
    """Working inside another session's tracked checkout makes this session one of its users."""
    import resource_store as store
    for row in _checkouts_at(db, _places_of(text, cwd)):
        store.note_use(db, actor, row["kind"], row["identity"])


def _passing(hook, text, cwd):
    """The same for a command that needs no other check. An inventory nobody can read is reported, the command goes on."""
    import resource_store as store
    if not store.exists():
        return
    try:
        with store.connect() as db:
            session = hook.get("session_id") or ""
            if any(row["owner"] != session for row in _checkouts_at(db, _places_of(text, cwd))):
                _visited(db, actor_of(hook), text, cwd)
    except store.Claimed as error:
        raise Refusal(f"{error}. Work elsewhere or wait until it is done") from None
    except (store.Damaged, *ERRORS) as error:
        _report(error)


def _baseline(actor, cwd, docker):
    import resource_evidence
    if not resource_evidence.has_baseline(actor.owner):
        repo = command_risk.repository(Path(cwd))
        resource_evidence.take_baseline(actor.owner, [str(repo)] if repo else [], docker)


def _remember(actor, hook, found, rows, docker, cwd, scripted):
    """Store the attempt and the uses in one short transaction; everything slow was read before it."""
    import resource_evidence
    import resource_store as store
    probed = resource_evidence.probe(found.created, docker)
    with store.connect() as db:
        _stops(db, actor, found)
        resource_evidence.attempt(db, actor, probed, hook)
        for kind, name in found.used:
            store.note_use(db, actor, kind, name)
        _visited(db, actor, hook["tool_input"]["command"], cwd)
        if scripted:
            store.mark(db, f"scripted:{actor.owner}", hook.get("tool_use_id") or "1")  # its leftovers are looked for when the work ends
        return _disk_note(db, actor, rows) if rows else ""


def _check(hook, text, cwd):
    import resource_docker
    import resource_store as store
    found = resource_detect.read(text, cwd)
    scripted = bool(resource_detect.SCRIPT.search(text))
    if not (scripted or found.created or found.removed or found.opened or found.dynamic or found.heavy or found.used or found.stopped or found.bulk or found.sized or found.unclear):
        _passing(hook, text, cwd)
        return ""
    docker = resource_docker.Docker(timeout=2)
    actor = actor_of(hook)
    _removals(found, docker, actor, cwd)
    rows = _disk(found, docker)
    unclear = _unclear(found)
    if not (scripted or found.created or found.used or found.stopped or any(row["level"] != "OK" for row in rows)):
        _passing(hook, text, cwd)
        return unclear
    try:
        if scripted or found.created:
            _baseline(actor, cwd, docker)
        return "\n".join(filter(None, (_remember(actor, hook, found, rows, docker, os.path.realpath(cwd), scripted), unclear)))
    except store.Claimed as error:
        raise Refusal(f"{error}. Use another name or wait until it is done") from None
    except (store.Damaged, *ERRORS) as error:
        _report(error)
        store.journal({"owner": actor.owner, "thread": actor.thread, "lead": actor.lead, "worker": actor.worker, "call": hook.get("tool_use_id"),
                       "error": str(error), "events": found.created})
        return unclear


def before_command(hook):
    """(refusal, note) for the shell command of a PreToolUse payload, from Claude or Codex."""
    text, cwd = hook["tool_input"]["command"], hook.get("cwd") or os.getcwd()
    lead = "[fullstack-agents] BLOCKED: "
    if reason := _forgery(text, hook.get("agent_id"), cwd):
        return f"{lead}{reason}.", ""
    try:
        if not command_risk.RESOURCE_HINT.search(text):
            _passing(hook, text, cwd)
            return "", ""
        if reason := resource_detect.unbounded(text, cwd):
            return f"{lead}{reason}. Name the exact resources instead; `fsa-resource review` lists this task's own.", ""
        return "", _check(hook, text, cwd)
    except Refusal as error:
        return f"{lead}{error}", ""
    except ERRORS as error:
        _report(error)
        if command_risk.REMOVAL_HINT.search(text):
            return f"{lead}this may remove a resource and could not be checked ({type(error).__name__}). {ROUTE}", ""
        return "", ""


# ---------------------------------------------------------------- at the end of a turn


def presented(session, message):
    """A reply that shows a review lets the user's next words answer it."""
    if "RV" not in (message or ""):
        return
    try:
        import resource_store as store
        if store.exists():
            import resource_answer
            with store.connect() as db:
                resource_answer.present(db, store.Actor(session), message)
    except (*ERRORS, *_damage()) as error:
        _report(error)


def _damage():
    import resource_store as store
    return store.Damaged, store.Claimed


def unreviewed(db, actor):
    """Rows that matter and that no review has looked at; a path that is already gone does not matter."""
    import resource_store as store
    return [row for row in store.owned(db, actor)
            if row["reviewed_at"] is None and row["ownership"] not in (store.BEFORE, store.BORROWED) and row["class"] != "shared"
            and row["kind"] not in ("branch", "network")
            and (row["kind"] not in ("worktree", "clone", "artifact", "backup", "path") or os.path.lexists(row["identity"]))]


def _missing(session):
    """What the resource review still owes before this work may end, or ''. Decided by the stored state, never by wording."""
    import resource_evidence
    import resource_store as store
    if not store.exists():
        return "", None
    actor = store.Actor(session)
    if actor.is_worker():
        return "", actor
    with store.connect() as db:
        if store.attempts(db, actor):
            resource_evidence.settle(db, actor)
        rows = unreviewed(db, actor)
        last = db.execute("SELECT id, state FROM reviews WHERE owner = ? ORDER BY id DESC LIMIT 1", (actor.owner,)).fetchone()
    if rows:
        names = ", ".join(f"RS{row['id']} {row['kind']} {row['name']}" for row in rows[:6])
        return (f"Resource review due: this task has {len(rows)} resources nobody has reviewed ({names}). Run `fsa-resource review`, declare what it "
                "asks for with `fsa-resource set`, and put its report in the reply. Delete nothing yourself."), actor
    if last and last["state"] == "review completed":
        return (f"The resource review RV{last['id']} has not reached the user: put the report of `fsa-resource review` unchanged in the reply."), actor
    return "", actor


def _unannounced(actor):
    """(what a script of this task left without any command naming it, why that could not be compared fully); '' for nothing.
    Asked only after script-like commands, when the work ends."""
    import resource_docker
    import resource_evidence
    import resource_store as store
    key = f"scripted:{actor.owner}"
    with store.connect() as db:
        if not store.marked(db, key):
            return "", ""
        linked, _, gap = resource_evidence.linked(db, actor.owner, [], resource_docker.Docker(timeout=2))
        if not linked and not gap:
            db.execute("DELETE FROM marks WHERE key = ?", (key,))
    if not linked:
        return "", gap
    names = ", ".join(f"{kind} {name}" for kind, name, _ in linked[:6])
    return (f"Resource review due: {names} appeared in this task's repositories while its scripts ran, and nobody has reviewed that. "
            "Run `fsa-resource review` and put its report in the reply. Delete nothing yourself."), ""


def _gap_note(actor, gap):
    """A comparison that could not be made is told to the user once, not taken for an empty one."""
    import resource_store as store
    with store.connect() as db:
        news = gap and store.mark(db, f"gap:{actor.owner}", gap)
    return {"systemMessage": f"Fullstack Agents: what this task's scripts left on this host could not be checked ({gap}). `fsa-resource review` looks again."} \
        if news else None


def at_stop(session, finishing, repeated=False, silent=False):
    """Why a finishing turn may not end yet. Two refusals per turn at most; then the user himself is told, and the next turn owes it again.

    `finishing` is asked only when something is owed. `silent`: the stop guard is switched off, so nothing is refused but it is said."""
    try:
        import resource_store as store
        reason, actor = _missing(session)
        if actor is None or actor.is_worker() or not reason and not store.marked_once(f"scripted:{actor.owner}") or not finishing():
            return None
        gap = ""
        if not reason:
            reason, gap = _unannounced(actor)
        if not reason:
            return _gap_note(actor, gap)
        key = f"gate:{actor.owner}"
        with store.connect() as db:
            blocks = int(store.marked(db, key) or 0) if repeated else 0
            if not silent and blocks < TURN_BLOCKS:
                store.mark(db, key, blocks + 1)
                return reason
        return {"systemMessage": f"Fullstack Agents: the resource review of this task is still missing. {reason}"}
    except (*ERRORS, *_damage()) as error:
        _report(error)
        if isinstance(error, _damage()) and not repeated and finishing():
            return {"systemMessage": f"Fullstack Agents: the resource inventory cannot be read, so this task's resources were not reviewed: {error}"}
        return None


def codex_disk_note(session, cwd):
    """A tight disk is named with a Codex prompt, once per level; before its commands the same rules as in Claude apply."""
    try:
        import resource_store as store
        rows = resource_disk.volumes([cwd, *resource_disk.docker_roots()])
        if all(row["level"] == "OK" for row in rows):
            return ""
        with store.connect() as db:
            return _disk_note(db, actor_of({"session_id": session}), rows)
    except (*ERRORS, *_damage()) as error:
        _report(error)
        return ""
