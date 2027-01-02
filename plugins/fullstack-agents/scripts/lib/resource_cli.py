"""Resources this task created: inventory, review, and cleanup the user approved."""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import command_risk
import procinfo
import resource_answer
import resource_cleanup
import resource_detect
import resource_disk
import resource_evidence
import resource_inspect
import resource_review
import resource_store as store
import resource_t3
import task_tracking

KINDS = sorted(resource_inspect.PATH_KINDS | {"branch", "process", "container", "image", "volume", "network", "compose", "database"})
CLASSES = ("temporary", "persistent", "shared")
SECRET = re.compile(r"://[^/\s:@]+:[^/\s@]+@|\b(?:password|passwd|token|secret|api_?key)\s*[=:]", re.IGNORECASE)
LEAD_ONLY = {"answer", "cleanup", "revoke", "adopt", "repair"}


def number(text):
    match = re.fullmatch(r"(?:RS|RV)?(\d+)", text.strip(), re.IGNORECASE)
    if not match:
        raise argparse.ArgumentTypeError(f"expected an id such as RS4 or RV2, not {text}")
    return int(match[1])


def _text(value):
    if SECRET.search(value or ""):
        raise ValueError("the inventory never holds credentials: describe the resource without them")
    return (value or "")[:200]


def track(db, actor, args):
    """Record a resource no command showed, such as one a script created. This proves nothing about who made it."""
    kind, name = args.kind, _text(args.identity)
    if kind in resource_inspect.PATH_KINDS:
        name = os.path.realpath(Path(args.identity).expanduser())
    elif kind == "branch" and "#" not in name:
        name = f"{command_risk.repository(Path.cwd()) or Path.cwd()}#{name}"
    elif kind == "process" and ":" not in name:
        name = store.process_mark(int(name))
    attrs = {"container": args.container, "user": args.user or "postgres"} if args.container else {}
    identity = f"{args.container or 'host'}/{name}" if kind == "database" else name
    known = store.live(db, kind, identity)
    if known and known["owner"] == actor.owner:
        return f"RS{known['id']} is tracked already."
    if kind != "process" and (kind != "database" or args.container):
        attrs["native"], _ = resource_evidence.native(kind, identity, attrs, resource_inspect.resource_docker.Docker())
        if not attrs["native"]:
            raise ValueError(f"{kind} {name} does not exist")
    identifier = store.record(db, actor, resource_detect.event(
        kind, identity, Path(name).name if kind in resource_inspect.PATH_KINDS else name.rsplit("#", 1)[-1], _text(args.purpose), source="manual",
        attrs=attrs, retention=args.retention or "", repo=str(command_risk.repository(Path.cwd()) or ""), **{"class": args.klass or ""},
        ownership=store.FOUND, evidence="recorded by hand, no command of this task shows that it made it"))
    if known:
        return f"RS{identifier} belongs to another session; this one is recorded as a user of it."
    return f"RS{identifier} tracked. Only the user can confirm that it is this task's."


def _own(db, actor, identifiers):
    rows = {row["id"]: row for row in store.owned(db, actor)}
    if missing := [i for i in identifiers if i not in rows]:
        raise ValueError(f"RS{missing[0]} is not an active resource of this session")
    return [rows[i] for i in identifiers]


def declare(db, actor, args):
    """State what a resource is for. This never makes a pre-existing or shared one removable."""
    fields = {name: value for name, value in (("class", args.klass), ("purpose", args.purpose and _text(args.purpose)),
                                              ("retention", args.retention)) if value is not None}
    if not fields:
        raise ValueError("nothing to set: use --class, --purpose or --retention")
    if fields.get("retention") == "none":
        fields["retention"] = ""
    for row in _own(db, actor, args.ids):
        store.update(db, row["id"], **fields)
    return "updated " + ", ".join(f"RS{i}" for i in args.ids)


def listing(db, actor, args):
    """Tracked resources from the last review, without inspecting the host."""
    if args.repo or args.all:
        rows = db.execute("SELECT * FROM resources WHERE state = 'active' AND (? = '' OR repo = ?) ORDER BY id DESC LIMIT 200",
                          (args.repo or "", os.path.realpath(args.repo) if args.repo else "")).fetchall()
    else:
        rows = store.owned(db, actor)
    return "\n".join(f"RS{r['id']} {r['kind']} {r['identity']} [{r['class'] or 'undeclared'}] {r['recommendation'] or 'not reviewed'} "
                     f"{resource_review.human(r['size']) if r['size'] is not None else '-'} owner {r['owner'][:11]}" for r in rows) or "none"


def preflight(db, actor, args):
    """Disk state and tracked resources that may be reused, before something large is created."""
    paths = [*(args.paths or [Path.cwd()]), *resource_disk.docker_roots()]
    lines = [resource_disk.describe(row) for row in resource_disk.volumes(paths)] + list(filter(None, resource_disk.overrides()[1:]))
    repo = command_risk.repository(Path.cwd())
    rows = db.execute("SELECT * FROM resources WHERE state = 'active' AND repo = ? AND kind IN ('worktree', 'clone', 'artifact', 'compose',"
                      " 'container', 'image', 'database') ORDER BY id DESC LIMIT 20", (str(repo or ""),)).fetchall()
    mine = {row["id"] for row in store.owned(db, actor)}
    lines += [f"{'yours' if r['id'] in mine else 'another session'}: RS{r['id']} {r['kind']} {r['identity']}" for r in rows]
    return "\n".join([*lines, "Reuse your own where isolation allows it; another session's only if it is shared by design."])


def _ended(session):
    """Why a standalone session is not proven to be over, or ''."""
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", session):
        return "that is no session id of Claude Code or Codex"
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    if not resource_evidence.rollout_of(session) and not any(home.glob(f"projects/*/{session}.jsonl")):
        return "no transcript of that session is on this host"
    for file in home.glob("sessions/*.json"):
        try:
            live = json.loads(file.read_text())
        except (OSError, ValueError):
            if file.exists() and not (file.stem.isdigit() and not procinfo.exists(int(file.stem))):  # the record of a process that is gone
                return f"the session record {file} cannot be read, so that session may still run"
            continue
        if live.get("sessionId") == session and procinfo.exists(live.get("pid", 0)):
            return "that session is still running"
    marks = {f"{name}={session}".encode() for name in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")}
    if any(marks & set(procinfo.environ(pid) or ()) for pid in procinfo.pids() if procinfo.owned_by_me(pid)):
        return "a process of that session is still running"
    return ""


def adopt(db, actor, args):
    """Take over this project's resources of an ended standalone session, on the user's own line `Adopt SESSION`. T3 threads keep theirs."""
    repo = str(command_risk.repository(Path.cwd()) or "")
    if args.source == actor.owner:
        raise ValueError("these resources already belong to this session")
    if args.source.startswith("t3-"):
        raise ValueError("T3 keeps a thread's resources with the thread: continue that thread instead")
    if reason := _ended(args.source):
        raise ValueError(reason)
    resource_answer.adoption(actor, str(Path.cwd()), args.source)
    rows = db.execute("SELECT * FROM resources WHERE owner = ? AND state = 'active' AND repo = ? AND repo <> '' AND thread IS NULL",
                      (args.source, repo)).fetchall()
    free = [row["id"] for row in rows if not any(user["owner"] != actor.owner for user in store.users(db, row["id"]))]
    for identifier in free:
        store.refuse_claimed(db, identifier)
        store.update(db, identifier, owner=actor.owner, thread=actor.thread, lead=None, worker=None, reviewed_at=None, decision="")
    if free:
        db.execute("INSERT INTO transfers (source, target, rows, at) VALUES (?, ?, ?, ?)", (args.source, actor.owner, json.dumps(free), time.time()))
    left = f"; {len(rows) - len(free)} stay because other sessions use them" if len(free) < len(rows) else ""
    return f"{len(free)} resources of this project adopted{left}. They need a new review and a new approval"


def deferred(db, actor, args):
    """What the user put off, from the last review, without inspecting the host."""
    rows = [row for row in store.owned(db, actor) if row["decision"] == "deferred"]
    return "\n".join(f"RS{r['id']} {r['kind']} {r['name']} {resource_review.human(r['reclaimable'])}" for r in rows) or "nothing is deferred"


def health(db, actor, args):
    """Whether tracking works for this session."""
    lines = [f"inventory: readable, {db.execute('SELECT count(*) FROM resources').fetchone()[0]} rows",
             f"open attempts of this task: {len(store.attempts(db, actor))}",
             f"snapshot from the session's start: {'yes' if resource_evidence.has_baseline(actor.owner) else 'no'}"]
    lines += [f"{key}: {note}" for key in ("incomplete", f"degraded:{actor.owner}") if (note := store.marked(db, key))]
    return "\n".join(lines)


def parser():
    top = argparse.ArgumentParser(prog="fsa-resource", description=__doc__)
    top.add_argument("--session", default=task_tracking.default_session())
    sub = top.add_subparsers(dest="command", required=True)
    add = sub.add_parser("track", help=track.__doc__)
    add.add_argument("kind", choices=KINDS)
    add.add_argument("identity")
    add.add_argument("--container", help="server container of a database")
    add.add_argument("--user", help="database user")
    change = sub.add_parser("set", help=declare.__doc__)
    change.add_argument("ids", nargs="+", type=number)
    for command in (add, change):
        command.add_argument("--class", dest="klass", choices=CLASSES)
        command.add_argument("--purpose")
        command.add_argument("--retention", choices=("rollback", "none"))
    shown = sub.add_parser("list", help=listing.__doc__)
    shown.add_argument("--repo")
    shown.add_argument("--all", action="store_true")
    sub.add_parser("preflight", help=preflight.__doc__).add_argument("paths", nargs="*")
    report = sub.add_parser("review", help="inspect, recommend and print the report for the final reply")
    report.add_argument("--deferred", action="store_true", help="ask again about what the user put off")
    sub.add_parser("deferred", help=deferred.__doc__)
    sub.add_parser("health", help=health.__doc__)
    for name, text in (("answer", "read the user's own decision about a review"), ("revoke", "withdraw an unused approval"),
                       ("cleanup", "remove what the user approved")):
        sub.add_parser(name, help=text).add_argument("review", type=number)
    sub.add_parser("adopt", help=adopt.__doc__).add_argument("source", metavar="SESSION")
    sub.add_parser("repair", help="move a damaged inventory aside and save what can be read")
    return top


def execute(args):
    actor, cwd = store.Actor(args.session or ""), str(Path.cwd())
    if args.command in LEAD_ONLY and actor.is_worker(deep=True):
        raise ValueError("a worker, or a thread T3 cannot name, never decides about resources: report them to the lead")
    if args.command == "repair":
        kept, saved, lost = store.repair()
        return f"new inventory with {saved} saved rows, {lost} unreadable; the old file is {kept or 'missing'}"
    if args.command == "cleanup":
        return resource_cleanup.cleanup(store.connect, actor, args.review, cwd)
    with store.connect(immediate=args.command in LEAD_ONLY) as db:
        if args.command == "review":
            repo = command_risk.repository(Path.cwd())
            return resource_review.review(db, actor, args.session or "", args.deferred, [str(repo)] if repo else [])[1]
        if args.command == "answer":
            return resource_answer.answer(db, actor, args.review, cwd)
        if args.command == "revoke":
            resource_answer.find_review(db, actor, args.review)
            return resource_answer.revoke(db, args.review)
        return {"track": track, "set": declare, "list": listing, "preflight": preflight, "adopt": adopt, "deferred": deferred,
                "health": health}[args.command](db, actor, args)


def main():
    try:
        print(execute(parser().parse_args()))
    except (ValueError, OSError, sqlite3.Error, store.Damaged, store.Claimed, resource_inspect.resource_docker.Unavailable,
            subprocess.SubprocessError) as error:
        print(f"fsa-resource: {error}", file=sys.stderr)
        return 1
    return 0
