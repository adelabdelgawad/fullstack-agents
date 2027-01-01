"""Resource review: reconcile the inventory with the host, recommend, and ask for one cleanup decision."""
import json
import os
import time
from pathlib import Path

import resource_detect
import resource_disk
import resource_docker
import resource_evidence
import resource_inspect
import resource_store as store
import resource_t3
from resource_inspect import PATH_KINDS

REMOVE, KEEP, SHARED, ROLLBACK, INVESTIGATE, RELEASED = (
    "RECOMMEND REMOVE", "RECOMMEND KEEP", "SHARED OR IN USE", "REQUIRED FOR ROLLBACK", "REQUIRES INVESTIGATION", "ALREADY RELEASED")
ORDER = (REMOVE, INVESTIGATE, ROLLBACK, KEEP, SHARED, RELEASED)
DECLARED = {"volume", "database"}  # these hold data, so a temporary container or stack never makes them temporary
SMALL = 100 * 10 ** 6
EARLY = 5
OTHER_ROWS = 15
SCAN_SECONDS = 20
LEVELS = ("OK", "WARN", "STOP")
REVIEWED, QUIET = "review completed", "nothing significant"  # the Stop hook waits until a completed review was shown


def human(size):
    if size is None:
        return "unknown"
    for unit, scale in (("GB", 10 ** 9), ("MB", 10 ** 6), ("kB", 10 ** 3)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} B"


def class_of(row, by_id):
    """A row's own class, else the class of the stack that made it."""
    parent = by_id.get(row["parent"])
    return row["class"] or (parent["class"] if parent is not None and row["kind"] not in DECLARED else "")


def reap(db):
    """Close approvals whose cleanup died. They are spent: what it had not finished needs a new review and a new answer."""
    for approval in db.execute("SELECT * FROM approvals WHERE state = 'claimed'").fetchall():
        claims = db.execute("SELECT process FROM claims WHERE approval = ?", (approval["id"],)).fetchall()
        if any(store.process_alive(claim["process"]) for claim in claims):
            continue
        results = json.loads(approval["results"])
        done = {key: results.get(key, "interrupted").replace("started", "interrupted") for key in json.loads(approval["items"])}
        db.execute("UPDATE approvals SET state = 'done', results = ? WHERE id = ?", (json.dumps(done), approval["id"]))
        db.execute("UPDATE reviews SET state = 'cleanup failed' WHERE id = ?", (approval["review"],))
        db.execute("DELETE FROM claims WHERE approval = ?", (approval["id"],))


# ---------------------------------------------------------------- what the inventory misses


def reconcile(db, actor, session, host):
    """Settle what commands announced and add what else this task left. Returns why the picture is incomplete."""
    gaps = []
    if actor.thread and resource_t3.is_child(actor.thread) is None:
        gaps.append("T3's records cannot be read, so the work this thread delegated is not known")
    elif actor.thread and resource_t3.damaged():
        gaps.append("T3 holds a damaged thread record, which may be a worker of this task")
    if left := resource_evidence.settle(db, actor):
        gaps.append(f"{left} commands whose result is not known yet")
    db.commit()
    gaps += _scan_codex(db, actor, session)
    for row in store.owned(db, actor):
        try:
            if row["kind"] == "compose":
                _expand_stack(db, actor, row, host)
            elif row["kind"] == "container":
                _expand_container(db, actor, row, host)
        except resource_docker.Unavailable as error:
            gaps.append(f"RS{row['id']}: {error}")
    for identity, name, started in resource_inspect.background(actor.threads(), actor.owner):
        _add(db, actor, None, "process", identity, "background process", store.FOUND, "it runs with this session's environment", name=name, at=started)
    db.commit()
    return gaps


def _scan_codex(db, actor, session):
    """Read the transcripts of this task's Codex sessions for commands no hook saw. Returns what could not be read."""
    deadline, known, gaps = time.monotonic() + SCAN_SECONDS, resource_t3.codex_sessions(actor.threads()), []
    unread = "a Codex transcript was not read to its end: run the review again"
    if known is None or None in known:
        gaps.append("T3 cannot say which Codex sessions this task ran")
        known = [native for native in known or [] if native]
    for native in dict.fromkeys([session, *(known or [])]):
        path = resource_evidence.rollout_of(native)
        if not path and native in (known or []):
            gaps.append(f"the transcript of Codex session {native[:13]} is missing")
        complete, waits = not path, 0
        while not complete:
            if time.monotonic() > deadline:
                return [*gaps, unread]
            _, complete, moved = resource_evidence.scan_rollout(db, actor, path, lambda text, cwd: resource_detect.read(text, cwd, finished=True))
            db.commit()
            if not complete and not moved:  # its last record is being written
                if (waits := waits + 1) > 5:
                    return [*gaps, unread]
                time.sleep(0.2)
    return gaps


def _add(db, actor, parent, kind, identity, purpose, ownership, evidence, native="", name="", at=None, repo=""):
    """Record a resource unless it is known. Only the creation evidence of its own stack or container may replace what is known."""
    if ownership != store.CREATED and store.live(db, kind, identity):
        return
    store.record(db, actor, {"kind": kind, "identity": identity, "name": name or identity, "purpose": purpose, "ownership": ownership,
                             "evidence": evidence, "source": parent["kind"] if parent else "found", "parent": parent["id"] if parent else None,
                             "repo": parent["repo"] if parent else repo, "attrs": {"native": native} if native else {}},
                 at=at or (parent["created_at"] if parent else None))


def _expand_stack(db, actor, row, host):
    """The objects that carry the stack's label. Only those the command's own output reports as made are this task's."""
    made, members = json.loads(row["attrs"]).get("made") or {}, host.docker.members(row["identity"])
    for kind, name, _ in members:
        native = resource_docker.object_identity(host.docker, kind, name)[0]
        if row["ownership"] in (*store.OURS, store.BEFORE) and made.get(f"{kind} {name}") == native:
            ownership, evidence = store.CREATED, "this task's compose command reported that it made it"
        elif row["ownership"] in (store.BEFORE, store.BORROWED):
            ownership, evidence = store.BEFORE, "its stack was there before this task"
        else:
            ownership, evidence = store.FOUND, "it carries the stack's label, but no command output shows that this task made it"
        _add(db, actor, row, kind, name, f"stack {row['name']}", ownership, evidence, native)
    if not members:
        store.update(db, row["id"], state="released", recommendation=RELEASED)


def _expand_container(db, actor, row, host):
    """A volume Docker made without a name came with the container when it is as old as that and was not there before; all others
    need their own evidence."""
    native = json.loads(row["attrs"]).get("native")
    for volume, anonymous in host.docker.volumes_of(row["identity"]).items():
        identity, born = resource_docker.object_identity(host.docker, "volume", volume)
        holder, started = resource_docker.object_identity(host.docker, "container", row["identity"])
        same = row["ownership"] == store.CREATED and native == holder and started
        fits = same and born and int(row["created_at"]) <= born <= started + EARLY  # Docker stores whole seconds
        if anonymous and fits and resource_evidence.absent_at_start(row["owner"], "volume", volume) is True:
            found = store.CREATED, "an unnamed volume Docker made for this task's container"
        else:
            found = store.FOUND, "a container of this task uses it, but nothing shows who made it"
        _add(db, actor, row, "volume", volume, f"data of container {row['name']}", *found, identity)


def strangers(db, actor, host, repos):
    """(text about new objects nothing links to this task, why the comparison is incomplete). Linked ones are recorded as found."""
    ours, others, gap = resource_evidence.linked(db, actor.owner, repos, host.docker)
    for kind, name, native in ours:
        tie = "in a repository it works in" if kind == "worktree" else "its compose folder is in this repository"
        _add(db, actor, None, kind, name, "not stated", store.FOUND, f"new since this session began, {tie}", native,
             name=Path(name).name if kind == "worktree" else name, repo=next(iter(repos), "") if kind == "worktree" else "")
    db.commit()
    return others, gap


# ---------------------------------------------------------------- recommendation


def _other_users(db, actor, row):
    """Who else uses it: other sessions, and this task's own workers while they run."""
    users, mine = store.users(db, row["id"]), set(actor.threads())
    own = {actor.owner, *map(resource_t3.owner, mine)}
    names = [f"session {user['owner'][:11]}" for user in users if user["owner"] not in own]
    return names + ["a worker that is still running"] * any(resource_t3.running(thread) for thread in _workers(actor, row, users, mine))


def _workers(actor, row, users, mine):
    return {row["thread"], *(user["thread"] for user in users if user["thread"] in mine)} - {None, actor.thread}


def _unknown_workers(db, actor, row):
    states = [resource_t3.running(thread) for thread in _workers(actor, row, store.users(db, row["id"]), set(actor.threads()))]
    return ["nobody can say whether a worker that uses it still runs"] if None in states else []


def enclosing(rows):
    """{row id: ids of the tracked paths it lies in, and for a branch the clone that holds it}, worked out once for all rows."""
    paths, found = {}, {}
    for row in rows:
        if row["kind"] in PATH_KINDS:
            paths.setdefault(row["identity"], []).append(row)
    for row in rows:
        if row["kind"] in PATH_KINDS:
            found[row["id"]] = [outer["id"] for place in map(str, Path(row["identity"]).parents) for outer in paths.get(place, ())]
        elif row["kind"] == "branch":
            found[row["id"]] = [outer["id"] for outer in paths.get(row["identity"].rpartition("#")[0], ()) if outer["kind"] == "clone"]
    return found


def _must_stay(row, by_id):
    return row["decision"] == "keep" or row["retention"] == "rollback" or row["kind"] == "backup" or class_of(row, by_id) == "persistent"


def _databases(rows):
    """{container: database rows}, worked out once for all rows."""
    found = {}
    for row in rows:
        if row["kind"] == "database":
            found.setdefault(json.loads(row["attrs"]).get("container"), []).append(row)
    return found


def _content_held(db, row, databases, by_id):
    """What a tracked parent would take with it although it needs its own decision, whoever tracks it."""
    held = []
    for inner in store.inside(db, row["identity"]) if row["kind"] in PATH_KINDS else ():
        if inner["id"] not in by_id:
            held.append(f"RS{inner['id']} ({inner['name']}) of another session inside it")
        elif _must_stay(inner, by_id):
            held.append(f"RS{inner['id']} ({inner['name']}) inside it has to stay")
    if row["kind"] == "container":
        held += [f"database {r['name']} inside it is not declared temporary" for r in databases.get(row["identity"], ())
                 if r["class"] != "temporary"]
    return held


def standing(db, actor, row, facts):
    """Everything a KEEP was decided on: when one of these changes, the user is asked again."""
    return store.digest(json.dumps([facts.fingerprint, sorted(_other_users(db, actor, row)), row["ownership"]]))


def ours(rows):
    return {(row["kind"], row["identity"]) for row in rows if row["ownership"] in store.OURS}


def judge(db, actor, row, facts, databases, by_id):
    """(recommendation, reason) from the facts; the first rule that applies decides, and doubt never ends in REMOVE."""
    attrs = json.loads(row["attrs"])
    kind, used = class_of(row, by_id), facts.used_by + _other_users(db, actor, row)
    if facts.error:
        return INVESTIGATE, facts.error
    if not facts.exists:
        return RELEASED, "it no longer exists"
    if row["ownership"] in (store.BEFORE, store.BORROWED):
        return SHARED, "it was there before this task, which only used it"
    if used:
        return SHARED, f"in use by {', '.join(used)}"
    if kind == "shared":
        return SHARED, "a dependency or build directory the checkout still uses"
    if attrs.get("native") and row["kind"] not in ("branch", "compose") and attrs["native"] != facts.seen:
        return INVESTIGATE, "another resource now has this name"
    if attrs.get("born") and facts.born and abs(attrs["born"] - facts.born) > 1:
        return INVESTIGATE, "it was made anew after this task made it"  # a file system gives an inode number out again
    if row["retention"] == "rollback":
        return ROLLBACK, "kept to undo this task's change"
    if row["decision"] == "keep" and attrs.get("kept") == standing(db, actor, row, facts):
        return KEEP, "you chose to keep it"
    if loss := facts.loss + _content_held(db, row, databases, by_id):
        return KEEP, f"removal would lose: {'; '.join(loss)}"
    return _unproven(db, row, facts, kind) or (REMOVE, _evidence(row, facts))


def _unproven(db, row, facts, kind):
    """Everything that needs an answer before a removal can be recommended, or None. The user's `Confirm` settles the doubts he was shown
    about this very object, never others."""
    if kind == "persistent":
        return KEEP, "declared persistent"
    settled = json.loads(row["attrs"]).get("confirmed") or {}
    same = settled.get("native") == facts.seen
    accepted = settled.get("doubt", []) if same else []
    asked = [f"{row['evidence'] or 'nothing shows who made it'}"] if row["ownership"] not in store.OURS else []
    if row["ownership"] == store.CONFIRMED and not same:  # a branch keeps its name when its commit changes
        asked = ["it is no longer what you confirmed"]
    asked += [doubt for doubt in facts.doubt if doubt not in accepted]
    facts.askable = bool(asked)
    undeclared = [] if kind else ["it holds data and is not declared temporary" if row["kind"] in DECLARED else "nobody has declared whether it is temporary"]
    if not asked + undeclared:
        return None
    return INVESTIGATE, "; ".join(undeclared + asked) + (". If it belongs to this work and may go in spite of this, confirm it" if asked else "")


def _repaired(db, row):
    mark = db.execute("SELECT at FROM marks WHERE key = 'incomplete'").fetchone()
    if not mark or row["created_at"] >= mark["at"]:
        return []
    return [f"the inventory was repaired after it was recorded ({time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mark['at']))}), so its users may be missing"]


def _evidence(row, facts):
    proof = {"worktree": "clean, its commits are published", "clone": "clean, its commits are published",
             "branch": "its commits are published", "container": "running, will be stopped" if facts.running else "stopped"}.get(row["kind"])
    origin = "created by this task" if row["ownership"] == store.CREATED else "you confirmed that it is this task's"
    return "; ".join(filter(None, [f"temporary, {origin}", proof, "nothing else uses it"]))


def assess(db, actor, rows, host, only=None, gaps=()):
    """{id: (facts, recommendation, reason)}. A resource still held by something that stays is in use. `gaps`: why this look at the
    task is incomplete; nothing is recommended for removal then unless the user accepts exactly that."""
    host.ours, around, result, by_id = ours(rows), enclosing(rows), {}, {row["id"]: row for row in rows}
    databases = _databases(rows)
    for row in rows:
        if row["kind"] == "compose" or only is not None and only != row["id"] and only not in around.get(row["id"], ()):
            continue
        facts = resource_inspect.inspect(row, host)
        facts.doubt += [*_unknown_workers(db, actor, row), *_repaired(db, row), *gaps]
        result[row["id"]] = (facts, *judge(db, actor, row, facts, databases, by_id))
    changed = True
    while changed:
        changed = _hold_parents(db, actor, rows, result, around)
        going = {(row["kind"], row["identity"]) for row in rows if row["id"] in result and result[row["id"]][1] == REMOVE}
        for identifier, (facts, recommendation, _) in list(result.items()):
            held = [name for key, name in facts.holders.items() if key not in going]
            if recommendation == REMOVE and held:
                result[identifier] = (facts, SHARED, f"in use by {', '.join(held[:3])}")
                changed = True
    return result


def _hold_parents(db, actor, rows, result, around):
    """A directory may not go while something tracked in it may not: that needs its own answer first. True when one was held back."""
    changed = False
    for row in rows:
        if row["id"] not in result or row["kind"] not in PATH_KINDS:
            continue
        recommendation = result[row["id"]][1]
        if recommendation in (REMOVE, RELEASED) or recommendation == SHARED and row["class"] == "shared" and not _other_users(db, actor, row):
            continue  # a dependency or build directory of the checkout goes with it
        for outer in around[row["id"]]:  # listed itself too when it needs an answer, see _groups
            if outer in result and result[outer][1] == REMOVE:
                result[outer] = (result[outer][0], INVESTIGATE, f"RS{row['id']} ({row['name']}) inside it is not free to go: {result[row['id']][2]}")
                changed = True
    return changed


# ---------------------------------------------------------------- review


def _nested(row, around, result, *kinds):
    """Whether the row lies inside another reviewed one (with one of these recommendations)."""
    return any(outer in result and result[outer][1] in (kinds or ORDER[:-1]) for outer in around.get(row["id"], ()))


def removable(rows, result):
    """Rows recommended for removal, without those that go with their parent directory."""
    around = enclosing(rows)
    return [r for r in rows if r["id"] in result and result[r["id"]][1] == REMOVE and not _nested(r, around, result, REMOVE)]


def significant(row, size):
    """Worth a line to the user: services, data, checkouts and anything large."""
    if row["kind"] in ("branch", "network"):
        return False
    return row["kind"] not in ("artifact", "path") or size is None or size >= SMALL


def offer(facts, deferred=False):
    """{action: what an approval is bound to} of one removable resource. `deferred`: only an approval that names it covers it."""
    return {name: {"deferred": deferred, "action": facts.action(name), "fingerprint": facts.fingerprint, "content": facts.content, "size": facts.size,
                   "reclaimable": 0 if name == "stop" else facts.reclaimable} for name, _ in facts.steps}


def _keep_results(db, actor, rows, result):
    now = time.time()
    for row in rows:
        if row["kind"] == "compose":
            store.update(db, row["id"], reviewed_at=now)
        if row["id"] not in result:
            continue
        facts, recommendation, reason = result[row["id"]]
        attrs = json.loads(row["attrs"])
        if facts.seen and not attrs.get("native"):
            attrs["native"] = facts.seen
        attrs["standing"] = standing(db, actor, row, facts)
        store.update(db, row["id"], recommendation=recommendation, reason=reason, reviewed_at=now, size=facts.size,
                     reclaimable=facts.reclaimable, size_note=facts.note, attrs=json.dumps(attrs, sort_keys=True),
                     state="released" if recommendation == RELEASED else "active")


def _save(db, actor, items, shown, state):
    """The review's number: the last one when nothing changed since, so an answer to it still counts."""
    last = db.execute("SELECT * FROM reviews WHERE owner = ? ORDER BY id DESC LIMIT 1", (actor.owner,)).fetchone()
    if last and last["state"] in (REVIEWED, QUIET, "presented") and (json.loads(last["items"]), json.loads(last["shown"])) == (items, shown):
        return last["id"]
    return db.execute("INSERT INTO reviews (owner, at, items, shown, state) VALUES (?, ?, ?, ?, ?)",
                      (actor.owner, time.time(), json.dumps(items), json.dumps(shown), state)).lastrowid


def disk_level():
    """The worst level of the filesystems resources usually fill."""
    return max((row["level"] for row in resource_disk.volumes([Path.home(), *resource_disk.docker_roots()])), key=LEVELS.index)


def boundary(actor):
    """The finished work this session has come to: its task ledger once every deliverable in it is closed, else ''."""
    import task_rules
    import task_tracking
    ledger = task_tracking.load_tasks(actor.owner, os.getcwd())
    items = [item for item in ledger.get("items") or [] if not item.get("parent")]
    closed = items and all(item["status"] in task_rules.TERMINAL for item in items)
    return f"{ledger['file']} {len(items)}" if closed else ""


def put_off(db, actor):
    """Note the disk level and the work at which the user deferred something."""
    store.mark(db, f"deferred:{actor.owner}", disk_level())
    store.mark(db, f"deferred-at:{actor.owner}", boundary(actor))


def _still_deferred(db, actor, asked):
    """Whether what the user put off stays out of the question: until he asks, this session's planned work is finished, or the disk got
    tighter than it was then."""
    then = store.marked(db, f"deferred:{actor.owner}")
    if asked or then not in LEVELS or LEVELS.index(disk_level()) > LEVELS.index(then):
        return False
    return boundary(actor) in ("", store.marked(db, f"deferred-at:{actor.owner}"))


def _groups(rows, result):
    """Table entries: one per resource, one per stack and recommendation, and none for what its directory already covers."""
    going = {row["id"] for row in removable(rows, result)}
    groups, by_id, around = {}, {row["id"]: row for row in rows}, enclosing(rows)
    for row in rows:
        recommendation = result[row["id"]][1] if row["id"] in result else ""
        if recommendation and (row["id"] in going or recommendation == ROLLBACK or not _nested(row, around, result)
                               or recommendation == INVESTIGATE and _nested(row, around, result, INVESTIGATE)):  # its directory waits for it
            stack = by_id.get(row["parent"])
            key = (stack["id"], *result[row["id"]][1:]) if stack is not None and stack["kind"] == "compose" else (row["id"],)
            groups.setdefault(key, []).append(row)
    return sorted(groups.values(), key=lambda g: (ORDER.index(result[g[0]["id"]][1]), -_total(g, result)))


def _total(rows, result, field="reclaimable"):
    """Images count only the layers no other image uses, so no layer is counted twice."""
    return sum(getattr(result[r["id"]][0], "reclaimable" if r["kind"] == "image" else field) or 0 for r in rows)


def _usage(group, result):
    sizes = [(row, result[row["id"]][0]) for row in group]
    if any(facts.size is None and facts.exists for _, facts in sizes):
        return "unknown"
    total = human(_total(group, result, "size"))
    row, facts = sizes[0]
    if len(group) > 1:
        return f"{total} (shared layers left out)" if any(r["kind"] == "image" for r in group) else total
    if facts.size and facts.reclaimable is not None and facts.reclaimable < facts.size * 0.95:
        return f"{human(facts.size)}, frees {human(facts.reclaimable)}"
    return total


def _label(group):
    """Every resource of a line by id, kind and name: nobody can approve what he was not told."""
    return ", ".join(f"RS{row['id']} {row['kind']} `{row['name']}`" for row in group)


def _cell(value):
    return str(value).replace("|", "/").replace("\n", " ")


def _shown(listed, result):
    """{id: what the reply has to say about it and what a `Confirm` would settle}, stored with the review."""
    return {str(row["id"]): {"native": result[row["id"]][0].seen, "doubt": result[row["id"]][0].doubt, "askable": result[row["id"]][0].askable,
                             "line": _cell(_label(group)), "recommendation": result[row["id"]][1],
                             "reason": _cell(result[row["id"]][2]) if result[row["id"]][1] in (REMOVE, INVESTIGATE, ROLLBACK) else ""}
            for group in listed for row in group}


def _listed(groups, result):
    """The table's entries and how many of those that stay are left out of it."""
    shown = [g for g in groups if result[g[0]["id"]][1] in (REMOVE, INVESTIGATE, ROLLBACK)]
    others = [g for g in groups if result[g[0]["id"]][1] in (KEEP, SHARED)]
    return shown + others[:OTHER_ROWS], max(0, len(others) - OTHER_ROWS)


def _table(listed, more, result):
    lines = ["| Resource | Purpose | Disk Usage | Recommendation | Reason |", "| --- | --- | --- | --- | --- |"]
    for group in listed:
        facts, recommendation, reason = result[group[0]["id"]]
        cells = (_label(group), group[0]["purpose"] or "not stated", _usage(group, result), recommendation, reason)
        lines.append("| " + " | ".join(map(_cell, cells)) + " |")
    if more:
        lines.append(f"\n{more} more that stay: `fsa-resource list`.")
    return lines


def _put_aside(rows, result):
    """Ids of what the user deferred and what lies in it, with what cannot go before it (the branch of a deferred worktree, the volume of a
    deferred container) and what it lies in itself, which would take it along. A database lies in its container and in its volumes."""
    names, around = {(row["kind"], row["identity"]): row["id"] for row in rows}, enclosing(rows)
    for container, databases in _databases(rows).items():
        places = [names.get(("container", container)), *(i for i, (facts, *_) in result.items() if ("container", container) in facts.holders
                                                       and any(row["id"] == i and row["kind"] == "volume" for row in rows))]
        for row in databases:
            around.setdefault(row["id"], []).extend(place for place in places if place is not None)
    asked = {row["id"] for row in rows if row["decision"] == "deferred"}
    found = asked | {identifier for identifier, outer in around.items() if asked & set(outer)}
    while more := ({identifier for identifier, (facts, *_) in result.items() if found & {names.get(holder) for holder in facts.holders}}
                   | {outer for identifier in found for outer in around.get(identifier, ())}) - found:
        found |= more
    return found


def _question(review, rows, result, aside, listed):
    """The decision lines. Only these exact forms, alone in a message, decide anything."""
    going, lines = removable(rows, result), []
    unsure = [r["id"] for g in listed for r in g if result[r["id"]][1] == INVESTIGATE and result[r["id"]][0].askable]
    later = [row for row in going if row["id"] in aside]
    asked = [row for row in going if row not in later]
    if asked:
        first = asked[0]
        actions = [name for name, _ in result[first["id"]][0].steps]
        one = f"RS{first['id']}" + (f".{actions[0]}" if len(actions) > 1 else "")
        lines += [f"- `Approve RV{review}` removes all recommended ones: {', '.join('RS%d' % row['id'] for row in asked)}, about "
                  f"{human(_total(asked, result))}.",
                  f"- `Approve RV{review} {one}` does only that" + (" (`.stop` and `.remove` are separate actions)." if len(actions) > 1 else "."),
                  f"- `Keep RV{review}` keeps them and asks again only when they change; `Defer RV{review}` decides later. Both also take RS ids."]
    if later:
        names = [f"RS{row['id']}" for row in later]
        lines.append(f"- You deferred these or something they hold: {', '.join(names)}. `Approve RV{review} {' '.join(names)}` removes them, nothing else does.")
    if unsure:
        lines.append(f"- `Confirm RV{review} RS{unsure[0]}` says that it belongs to this work and may go although FSA could not check what "
                     "its reason names. Nothing is removed by it: a new review then offers it.")
    return ["", f"**Cleanup decision RV{review}**: nothing is deleted without one of these lines as your whole message.", *lines] if lines else []


def _summary(groups, result, others):
    """Totals, filesystems and services below the table."""
    def rows(*kinds):
        return [row for group in groups for row in group if result[row["id"]][1] in kinds]
    released, unknown = rows(RELEASED), [r for r in rows(*ORDER[:-1]) if result[r["id"]][0].size is None]
    mine, around = rows(REMOVE, KEEP, ROLLBACK, INVESTIGATE), enclosing([row for group in groups for row in group])
    lines = ["", f"- Measured use of this task's resources: {human(_total([r for r in mine if not _nested(r, around, result, REMOVE, KEEP, ROLLBACK, INVESTIGATE)], result, 'size'))}"
             + (f"; size unknown for {', '.join('RS%d' % r['id'] for r in unknown)}" if unknown else "") + ".",
             f"- Safely reclaimable (estimate): {human(_total(rows(REMOVE), result))}.",
             f"- To be kept: {len(rows(KEEP, ROLLBACK))}; shared or in use: {len(rows(SHARED))}; uncertain: {len(rows(INVESTIGATE))}; "
             f"already released: {len(released)}."]
    lines.append("- Disk: " + "; ".join(map(resource_disk.describe, resource_disk.volumes(
        [Path.home(), *resource_disk.docker_roots(), *(r["identity"] for r in mine if r["kind"] in PATH_KINDS)]))) + ".")
    services = [row["name"] for row in rows(*ORDER[:-1]) if result[row["id"]][0].running]
    if services:
        lines.append(f"- Still running: {', '.join(services)}.")
    if others:
        lines.append(f"- New on this host since the session began, nothing links them to this task: {resource_inspect._names(others, 5)}. "
                     "If this task made one: `fsa-resource track`.")
    return lines


def _degraded(db, actor, gaps):
    """The gaps, with commands that could not be recorded. Once everything is settled and compared with the start, those are made good."""
    key = f"degraded:{actor.owner}"
    if (note := store.marked(db, key)) and not gaps:
        db.execute("DELETE FROM marks WHERE key = ?", (key,))
    return [*gaps, f"some commands could not be recorded ({note})"] if note and gaps else gaps


def _banner(db, gaps):
    """Why this review may not show everything, or ''."""
    if note := store.marked(db, "incomplete"):
        gaps = [*gaps, f"the inventory was repaired ({note})"]
    return f"INCOMPLETE: {'; '.join(dict.fromkeys(gaps))}." if gaps else ""


def review(db, actor, session="", deferred=False, repos=()):
    """(review id or None, report). The inventory keeps the result, so a later session need not inspect again."""
    reap(db)
    host = resource_inspect.Host()
    gaps = reconcile(db, actor, session, host)
    repos = sorted({*repos, *(row["repo"] for row in store.owned(db, actor) if row["repo"])})
    others, gap = strangers(db, actor, host, repos)
    rows = store.owned(db, actor)
    gaps = _degraded(db, actor, gaps + [gap] * bool(gap and rows))
    db.commit()  # inspection takes seconds, and other sessions record meanwhile
    result, banner = assess(db, actor, rows, host, gaps=gaps), _banner(db, gaps)
    _keep_results(db, actor, rows, result)
    store.prune(db)
    live = [row for row in rows if row["id"] in result and result[row["id"]][1] != RELEASED]
    if not any(significant(row, result[row["id"]][0].size) and result[row["id"]][1] != SHARED for row in live):
        identifier = _save(db, actor, {}, {}, QUIET) if result else None  # nothing is shown, so nothing can be approved
        small = f"; {len(live)} small or shared ones remain (`fsa-resource list`)" if live else ""
        unlinked = f" New on this host, nothing links them to this task: {resource_inspect._names(others, 5)}." if others else ""
        return identifier, " ".join(filter(None, [f"Resource review: no significant resources were left by this task{small}.{unlinked}", banner]))
    groups = _groups(rows, result)
    listed, more = _listed(groups, result)
    aside = _put_aside(rows, result) if _still_deferred(db, actor, deferred) else set()
    items = {f"{row['id']}.{name}": item for row in removable(rows, result)
             for name, item in offer(result[row["id"]][0], row["id"] in aside).items()}
    identifier = _save(db, actor, items, _shown(listed, result), REVIEWED)
    question = _question(identifier, rows, result, aside, listed)
    store.decision_lines(db, identifier, question)
    return identifier, "\n".join([f"## Resource review RV{identifier}", "", *([f"**{banner}**", ""] if banner else []), *_table(listed, more, result),
                                  *_summary(groups, result, others), *question])
