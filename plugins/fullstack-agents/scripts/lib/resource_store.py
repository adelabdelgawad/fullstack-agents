"""Inventory of the resources FSA sessions create: one small SQLite file, kept across context resets and handovers.

It holds identities, purposes, sizes and decisions. It never holds a command line, an environment or a credential.
A damaged or missing inventory is an error the caller sees, never an empty one: "nothing tracked" must not mean "safe"."""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import resource_t3

SCHEMA = """
CREATE TABLE IF NOT EXISTS resources (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, identity TEXT NOT NULL, name TEXT NOT NULL,
  project TEXT, repo TEXT, owner TEXT NOT NULL, thread TEXT, lead TEXT, worker TEXT, purpose TEXT, source TEXT NOT NULL,
  created_at REAL NOT NULL, ownership TEXT NOT NULL DEFAULT 'unknown', evidence TEXT NOT NULL DEFAULT '',
  class TEXT NOT NULL DEFAULT '', retention TEXT NOT NULL DEFAULT '', attrs TEXT NOT NULL DEFAULT '{}', parent INTEGER,
  size INTEGER, reclaimable INTEGER, size_note TEXT, state TEXT NOT NULL DEFAULT 'active', recommendation TEXT, reason TEXT,
  reviewed_at REAL, decision TEXT NOT NULL DEFAULT '', decided_at REAL, updated_at REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS resources_live ON resources(kind, identity) WHERE state = 'active';
CREATE INDEX IF NOT EXISTS resources_owner ON resources(owner, state);
CREATE INDEX IF NOT EXISTS resources_state ON resources(state, kind);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, identity TEXT NOT NULL, event TEXT NOT NULL, owner TEXT NOT NULL,
  thread TEXT, lead TEXT, worker TEXT, absent INTEGER, call TEXT NOT NULL DEFAULT '', transcript TEXT NOT NULL DEFAULT '',
  position TEXT NOT NULL DEFAULT '', at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'attempted', outcome TEXT NOT NULL DEFAULT '',
  settled_at REAL, UNIQUE (call, kind, identity, at));
CREATE INDEX IF NOT EXISTS attempts_open ON attempts(state, owner);
CREATE INDEX IF NOT EXISTS attempts_name ON attempts(kind, identity);
CREATE TABLE IF NOT EXISTS users (resource INTEGER NOT NULL, owner TEXT NOT NULL, thread TEXT, at REAL NOT NULL,
  PRIMARY KEY (resource, owner));
CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, at REAL NOT NULL,
  items TEXT NOT NULL, shown TEXT NOT NULL DEFAULT '[]', lines TEXT NOT NULL DEFAULT '[]', state TEXT NOT NULL DEFAULT 'review completed', presented_at REAL);
CREATE TABLE IF NOT EXISTS approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, review INTEGER NOT NULL, owner TEXT NOT NULL,
  at REAL NOT NULL, expires REAL NOT NULL, request TEXT NOT NULL, digest TEXT NOT NULL, items TEXT NOT NULL,
  results TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL DEFAULT 'unused', UNIQUE (review, request));
CREATE TABLE IF NOT EXISTS claims (resource INTEGER PRIMARY KEY, approval INTEGER NOT NULL, process TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, target TEXT NOT NULL, rows TEXT NOT NULL,
  at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS marks (key TEXT PRIMARY KEY, value TEXT NOT NULL, at REAL NOT NULL);
"""
TABLES = ("resources", "attempts", "users", "reviews", "approvals", "claims", "transfers", "marks")
COLUMNS = ("kind", "identity", "name", "project", "repo", "owner", "thread", "lead", "worker", "purpose", "source", "created_at",
           "ownership", "evidence", "class", "retention", "attrs", "parent", "updated_at")
CREATED, CONFIRMED, BEFORE, BORROWED, FOUND, UNKNOWN = (
    "created", "confirmed", "pre-existing", "borrowed", "discovered", "unknown")
OURS = (CREATED, CONFIRMED)  # only these can ever be recommended for removal
PLACED = ("worktree", "clone", "artifact", "backup", "path", "branch")
DAY = 86400
RELEASED_DAYS, REVIEW_DAYS, MAX_RELEASED, MAX_JOURNAL = 30, 90, 2000, 1 << 20
LEFT_OPEN = {"purpose": "", "source": "command", "class": "", "retention": "", "parent": None, "ownership": UNKNOWN, "evidence": ""}


class Damaged(Exception):
    """The inventory is corrupt or has disappeared. `fsa-resource repair` keeps the old file and saves what can be read."""


class Claimed(Exception):
    """An approved cleanup is removing this resource right now."""


def state_dir():
    return Path(os.environ.get("FSA_RESOURCES_DIR") or "~/.local/state/fullstack-agents/resources").expanduser()


def _file():
    return state_dir() / "inventory.sqlite"


def _sentinel():
    return state_dir() / "inventory.created"


def exists():
    """Whether an inventory is here, or was here and is gone."""
    return _file().exists() or _sentinel().exists()


def _private(path):
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))


def _open():
    folder, path = state_dir(), _file()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    fresh = not path.exists()
    if fresh and _sentinel().exists():
        raise Damaged("the inventory file is missing: run `fsa-resource repair`")
    if fresh:
        _private(path)
    db = sqlite3.connect(path, timeout=2)
    db.row_factory = sqlite3.Row
    try:
        _prepare(db)
    except BaseException:
        db.close()
        raise
    return db


def _prepare(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'marks'").fetchone():
        if _sentinel().exists():
            raise Damaged("the inventory file is empty: run `fsa-resource repair`")
        db.executescript(SCHEMA)
        _private(_sentinel())
    elif "lines" not in {column["name"] for column in db.execute("PRAGMA table_info(reviews)")}:  # an inventory from before this column
        try:
            db.execute("ALTER TABLE reviews ADD COLUMN lines TEXT NOT NULL DEFAULT '[]'")
        except sqlite3.OperationalError as error:
            if "duplicate column" not in str(error):  # another process was faster
                raise


@contextmanager
def connect(immediate=False):
    """One transaction on the inventory; the directory and the file are private to the user.

    `immediate` takes the write lock first, so what is read cannot change before it is written."""
    db = None
    try:
        db = _open()
        for path in _waiting():
            _replay(db, path)  # in a transaction of its own, so that it cannot end the one below
        if immediate:
            db.execute("BEGIN IMMEDIATE")
        with db:
            yield db
    except sqlite3.DatabaseError as error:
        if isinstance(error, (sqlite3.OperationalError, sqlite3.IntegrityError, sqlite3.ProgrammingError)):
            raise  # locked, full or read-only: the file itself is sound
        raise Damaged(f"the inventory is damaged ({error}): run `fsa-resource repair`") from None
    finally:
        if db is not None:
            db.close()


# ---------------------------------------------------------------- what could not be stored


def _journals():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return [state_dir() / "degraded.jsonl"] + ([Path(runtime) / "fullstack-agents-resources.jsonl"] if runtime else [])


def journal(entry):
    """Keep an event the inventory could not take; True when it is on disk. It is replayed at the next connection."""
    line = (json.dumps({**entry, "at": entry.get("at") or time.time()}) + "\n").encode()
    for path in _journals():
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600)
            try:
                if os.fstat(handle).st_size < MAX_JOURNAL:
                    os.write(handle, line)
                    return True
            finally:
                os.close(handle)
        except OSError:
            continue
    return False


def _waiting():
    """Journals to replay: each one, and what a process that died while replaying had already taken for itself."""
    for path in _journals():
        if path.exists():
            yield path
        for taken in path.parent.glob(path.name + ".*"):
            owner = taken.name[len(path.name) + 1:].rpartition(".")[0]
            if owner == process_mark() or not process_alive(owner):
                yield taken


def _replay(db, path):
    """Turn journaled attempts into attempt rows of unknown prior state, and remember that tracking was interrupted."""
    journal_name = next(known.name for known in _journals() if path.name.startswith(known.name))
    taken = path.with_name(f"{journal_name}.{process_mark()}.{secrets.token_hex(4)}")
    try:
        os.rename(path, taken)  # one process takes the file; a concurrent one finds none
    except OSError:
        return
    for line in taken.read_bytes().splitlines():
        try:
            entry = json.loads(line)
            owner = entry["owner"]
            db.execute("INSERT OR REPLACE INTO marks VALUES (?, ?, ?)", (f"degraded:{owner}", str(entry.get("error", ""))[:200], entry["at"]))
            for event in entry.get("events") or []:
                db.execute("INSERT OR IGNORE INTO attempts (kind, identity, event, owner, thread, lead, worker, absent, call, at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)", (event["kind"], event["identity"], json.dumps(event), owner,
                                                                      entry.get("thread"), entry.get("lead"), entry.get("worker"),
                                                                      entry.get("call") or "", entry["at"]))
        except (ValueError, KeyError, TypeError):
            continue
    db.commit()
    taken.unlink(missing_ok=True)


def repair():
    """Move a damaged inventory aside, never delete it, and copy every row that can still be read into a new one."""
    path, kept = _file(), None
    if path.exists():
        kept = path.with_name(f"inventory.damaged-{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}.sqlite")
        os.rename(path, kept)
        for suffix in ("-journal", "-wal"):
            if (side := Path(f"{path}{suffix}")).exists():
                os.rename(side, f"{kept}{suffix}")
    _sentinel().unlink(missing_ok=True)
    saved = lost = 0
    with connect() as db:
        for table in TABLES if kept else ():
            good, bad = _salvage(db, kept, table)
            saved, lost = saved + good, lost + bad
        mark(db, "incomplete", f"repaired: {saved} rows saved, {lost or 'no'} tables or rows unreadable")
    return kept, saved, lost


def _salvage(db, source, table):
    saved = lost = 0
    try:
        old = sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return 0, 1
    try:
        cursor = old.execute(f"SELECT * FROM {table}")
        names = [column[0] for column in cursor.description]
        while True:
            try:
                row = cursor.fetchone()
                if row is None:
                    break
                db.execute(f"INSERT OR IGNORE INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})", row)
                saved += 1
            except sqlite3.DatabaseError:
                lost += 1
                break
    except sqlite3.Error:
        lost += 1
    finally:
        old.close()
    return saved, lost


# ---------------------------------------------------------------- who


class Actor:
    """Who owns what this process creates. A T3 thread keeps one identity through resets, handovers and provider changes."""

    def __init__(self, session, agent=""):
        self.thread = os.environ.get("T3CODE_THREAD_ID") or None
        self.owner = resource_t3.owner(self.thread) if self.thread else session
        self.agent = agent  # an in-process subagent of the session
        self.worker = os.environ.get("FSA_RUN_ID") or os.environ.get("FSA_ROLE") or agent or None
        self.lead = os.environ.get("FSA_LEAD_SESSION") if self.worker else None
        if not self.owner:
            raise ValueError("no session id: pass --session")

    def is_worker(self, deep=False):
        """`deep`, for decisions: a thread T3 cannot name counts as a worker, and the processes that started this one are asked too,
        so a worker cannot shed its role by changing variables."""
        if self.agent or os.environ.get("FSA_IMPLEMENTER_RUN") or self.worker or (child := resource_t3.is_child(self.thread)):
            return True
        return deep and (child is None or _worker_ancestry(self.thread))

    def threads(self):
        """This thread and the threads of the workers it delegated to."""
        return [self.thread, *resource_t3.descendants(self.thread)] if self.thread else []


def _worker_ancestry(thread):
    import procinfo
    pid, seen = procinfo.parent(os.getpid()), set()
    while pid and pid > 1 and pid not in seen:
        seen.add(pid)
        for entry in procinfo.environ(pid) or ():
            name, _, value = entry.partition(b"=")
            if name in (b"FSA_ROLE", b"FSA_RUN_ID", b"FSA_IMPLEMENTER_RUN") and value:
                return True
            if name == b"T3CODE_THREAD_ID" and value and value.decode(errors="replace") != thread:
                return True  # the command runs in another thread than it claims
        pid = procinfo.parent(pid)
    return False


# ---------------------------------------------------------------- rows


def live(db, kind, identity):
    return db.execute("SELECT * FROM resources WHERE kind = ? AND identity = ? AND state = 'active'", (kind, identity)).fetchone()


def record(db, actor, event, at=None):
    """Add a resource with the ownership its evidence supports, or note the use of one that another session tracks."""
    now = at or time.time()
    row = live(db, event["kind"], event["identity"])
    if row:
        refuse_claimed(db, row["id"])
        if row["owner"] != actor.owner:
            db.execute("INSERT OR REPLACE INTO users VALUES (?, ?, ?, ?)", (row["id"], actor.owner, actor.thread, now))
            if event.get("ownership") == CREATED:  # two sessions claim the creation: neither is believed
                update(db, row["id"], ownership=UNKNOWN, evidence="two sessions claim to have created it")
        elif event.get("ownership") == CREATED and row["ownership"] not in OURS:
            update(db, row["id"], ownership=CREATED, evidence=event.get("evidence", ""), created_at=now, decision="", reviewed_at=None,
                   attrs=json.dumps({**json.loads(row["attrs"]), **(event.get("attrs") or {})}, sort_keys=True))
        elif (event.get("attrs") or {}).get("native") and row["ownership"] in OURS:
            _seen_again(db, row, event, now)
        return row["id"]
    repo = event.get("repo") or ""
    values = {"project": Path(repo).name, "repo": repo, "owner": actor.owner, "thread": actor.thread, "lead": actor.lead,
              "worker": actor.worker, "created_at": now, **LEFT_OPEN, **event, "updated_at": time.time()}
    values["attrs"] = json.dumps(event.get("attrs") or {}, sort_keys=True)
    marks = ", ".join("?" * len(COLUMNS))
    return db.execute(f"INSERT INTO resources ({', '.join(COLUMNS)}) VALUES ({marks})",
                      [values[name] for name in COLUMNS]).lastrowid


def _seen_again(db, row, event, now):
    """A proven resource met again. Only proof that this task made the new one keeps the ownership; another thing of that name is not ours."""
    old = json.loads(row["attrs"])
    attrs = {**old, **event["attrs"]}
    if event.get("ownership") == CREATED or row["kind"] == "compose":  # a stack changes with its members, which have their own proof
        if attrs != old:
            update(db, row["id"], attrs=json.dumps(attrs, sort_keys=True), created_at=now, reviewed_at=None)
    elif row["kind"] != "branch" and old.get("native") and attrs["native"] != old["native"]:  # a branch moves with its commits
        update(db, row["id"], ownership=UNKNOWN, evidence="something else has its name now, and nothing shows that this task made that",
               attrs=json.dumps(attrs, sort_keys=True), reviewed_at=None, decision="")


def note_use(db, actor, kind, identity):
    """Another session works with a tracked resource, so its owner may no longer remove it alone."""
    row = live(db, kind, identity)
    if row and row["owner"] != actor.owner:
        refuse_claimed(db, row["id"])
        known = db.execute("SELECT at FROM users WHERE resource = ? AND owner = ?", (row["id"], actor.owner)).fetchone()
        if not known or time.time() - known["at"] > 3600:
            db.execute("INSERT OR REPLACE INTO users VALUES (?, ?, ?, ?)", (row["id"], actor.owner, actor.thread, time.time()))


def refuse_claimed(db, identifier):
    claim = db.execute("SELECT * FROM claims WHERE resource = ?", (identifier,)).fetchone()
    if claim and process_alive(claim["process"]):
        raise Claimed(f"RS{identifier} is being removed by an approved cleanup right now")


def refuse_inside_claimed(db, identity):
    """The same for something new inside a directory that is being removed."""
    for claim in db.execute("SELECT c.process, r.id, r.identity FROM claims c JOIN resources r ON r.id = c.resource").fetchall():
        if identity.startswith((claim["identity"] + "/", claim["identity"] + "#")) and process_alive(claim["process"]):
            raise Claimed(f"RS{claim['id']} around it is being removed by an approved cleanup right now")


def inside(db, path):
    """Every session's tracked paths and branches that lie in a directory."""
    marks = ", ".join("?" * len(PLACED))
    return [row for first, last in (("/", "0"), ("#", "$")) for row in db.execute(  # the character after / is 0, after # it is $
        f"SELECT * FROM resources WHERE state = 'active' AND kind IN ({marks}) AND identity > ? AND identity < ?",
        (*PLACED, path + first, path + last))]


def process_mark(pid=None):
    """`pid:start`: a process a reused pid cannot be mistaken for."""
    import procinfo
    pid = pid or os.getpid()
    return f"{pid}:{procinfo.start_time(pid)}"


def process_alive(text):
    import procinfo
    pid, _, start = text.partition(":")
    try:
        return procinfo.exists(int(pid)) and str(procinfo.start_time(int(pid))) == start
    except (OSError, ValueError):
        return False


def _scope(actor):
    threads = actor.threads() or [""]
    return f"(owner = ? OR lead = ? OR thread IN ({', '.join('?' * len(threads))}))", (actor.owner, actor.owner, *threads)


def owned(db, actor, state="active"):
    """Rows of this session and of the workers it started."""
    where, values = _scope(actor)
    return db.execute(f"SELECT * FROM resources WHERE state = ? AND {where} ORDER BY id", (state, *values)).fetchall()


def attempts(db, actor, state="attempted"):
    where, values = _scope(actor)
    return db.execute(f"SELECT * FROM attempts WHERE state = ? AND {where} ORDER BY id", (state, *values)).fetchall()


def update(db, identifier, **fields):
    names = ", ".join(f"{name} = ?" for name in fields)
    db.execute(f"UPDATE resources SET {names}, updated_at = ? WHERE id = ?", (*fields.values(), time.time(), identifier))


def users(db, identifier):
    return db.execute("SELECT owner, thread FROM users WHERE resource = ?", (identifier,)).fetchall()


def digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def mark(db, key, value="1"):
    """True when `key` was not yet marked with `value`."""
    row = db.execute("SELECT value FROM marks WHERE key = ?", (key,)).fetchone()
    if row is None or row["value"] != str(value):
        db.execute("INSERT OR REPLACE INTO marks VALUES (?, ?, ?)", (key, str(value), time.time()))
        return True
    return False


def marked(db, key):
    row = db.execute("SELECT value FROM marks WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def marked_once(key):
    """`marked` for a caller without an open inventory."""
    with connect() as db:
        return marked(db, key)


def decision_lines(db, review, lines):
    """What the reply has to say word for word before the user's words can decide a review."""
    db.execute("UPDATE reviews SET lines = ? WHERE id = ?", (json.dumps([line for line in lines if line]), review))


def prune(db):
    """Keep the inventory bounded. Active rows, open attempts, a session's newest review and usable or running approvals never go."""
    now = time.time()
    audited = "id NOT IN (SELECT CAST(j.key AS INTEGER) FROM approvals a, json_each(a.items) j)"  # goes with its approval
    db.execute(f"DELETE FROM resources WHERE state = 'released' AND updated_at < ? AND {audited}", (now - RELEASED_DAYS * DAY,))
    db.execute(f"DELETE FROM resources WHERE state = 'released' AND {audited} AND id NOT IN "
               "(SELECT id FROM resources WHERE state = 'released' ORDER BY id DESC LIMIT ?)", (MAX_RELEASED,))
    db.execute("DELETE FROM users WHERE resource NOT IN (SELECT id FROM resources)")
    db.execute("DELETE FROM attempts WHERE state <> 'attempted' AND at < ?", (now - RELEASED_DAYS * DAY,))
    old = now - REVIEW_DAYS * DAY
    db.execute("DELETE FROM approvals WHERE at < ? AND expires < ? AND state <> 'claimed'", (old, old))
    db.execute("DELETE FROM reviews WHERE at < ? AND id NOT IN (SELECT max(id) FROM reviews GROUP BY owner) "
               "AND id NOT IN (SELECT review FROM approvals)", (old,))
    db.execute("DELETE FROM transfers WHERE at < ?", (old,))
    db.execute("DELETE FROM marks WHERE at < ? AND key NOT IN ('incomplete')", (old,))
