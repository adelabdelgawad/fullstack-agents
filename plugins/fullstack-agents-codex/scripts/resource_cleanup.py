"""Runs what the user approved: each action on its own, in dependency order, and only while it is still what he saw."""
import graphlib
import json
import os
import subprocess
from pathlib import Path

import resource_answer
import resource_disk
import resource_docker
import resource_inspect
import resource_remove
import resource_review as review
import resource_store as store

LAST = ("drop", "remove", "stop")  # the action after which a resource no longer holds others
GOOD = {"stop": "stopped", "remove": "removed", "drop": "dropped"}


def _resource(key):
    return int(key.partition(".")[0])


def order(items, rows, holders):
    """(keys so that whatever holds or lives in something goes first, {key: the keys it waits for})."""
    by_identity = {(row["kind"], row["identity"]): row["id"] for row in rows}
    last = {_resource(key): key for name in reversed(LAST) for key in items if key.endswith(f".{name}")}
    needs = {key: set() for key in items}
    for key in items:
        identifier = _resource(key)
        if key.endswith(".stop"):
            continue
        needs[key] |= {f"{identifier}.stop"} & needs.keys()
        held = (by_identity.get(holder) for holder in holders.get(identifier, ()))
        needs[key] |= {last[other] for other in held if other in last and other != identifier}
    for row in rows:
        if row["kind"] == "database" and row["id"] in last:
            server = by_identity.get(("container", json.loads(row["attrs"]).get("container")))
            for key in items:
                if _resource(key) == server:
                    needs[key].add(last[row["id"]])
    return list(graphlib.TopologicalSorter(needs).static_order()), needs


def _prepare(db, actor, approval, key, item, host):
    """(facts, step, row) when the action may run now, else (None, result, text). The start is stored before the act."""
    identifier, _, name = key.partition(".")
    rows = store.owned(db, actor)
    row = next((r for r in rows if r["id"] == int(identifier)), None)
    if row is None:
        return None, "released", "it was already gone"
    facts, recommendation, reason = review.assess(db, actor, rows, host, only=row["id"])[row["id"]]
    if recommendation == review.RELEASED:
        store.update(db, row["id"], state="released", recommendation=recommendation)
        return None, "released", "it was already gone"
    if recommendation != review.REMOVE:
        return None, "skipped", f"now {recommendation}: {reason}"
    step = next((argv for action, argv in facts.steps if action == name), None)
    if step is None:
        return None, "stopped" if name == "stop" else "skipped", "it does not run" if name == "stop" else "this action no longer applies"
    if facts.fingerprint != item["fingerprint"] or facts.action(name) != item["action"] or not _same_content(facts, item, row, host):
        return None, "skipped", "it changed after you approved it"
    _result(db, approval["id"], key, "started")
    return facts, step, row


def _same_content(facts, item, row, host):
    """Whether what the user saw is still all there is. Only differences this cleanup made itself are explained: a database it dropped,
    a server it stopped. Every other one needs a new review."""
    seen = item["content"]
    if seen.startswith("transaction "):
        if row["kind"] == "volume":
            return facts.content == seen or seen.split()[1] in host.stopped  # stopped only while it had written nothing else
        for before, after in host.wrote:
            seen = after if before == seen else seen
        return facts.content == seen or facts.seen in host.stopped
    if row["kind"] == "volume":
        return facts.size is not None and facts.size == item["size"]
    return not seen or facts.content == seen


def _server_state(host, row, facts):
    """The transaction counter of the server a database is dropped from."""
    item = host.docker.one("container", facts.seen.split()[0]) if row["kind"] == "database" else None
    return resource_docker.transactions(host.docker, item) if item else ""


def _asked_anew(row, facts):
    """The last look before an act, with nothing taken from an earlier one: changed(target) -> why it may not go, or ''."""
    def changed(target):
        if row["kind"] in resource_inspect.PATH_KINDS:
            return resource_inspect.changed_since(target, facts, resource_inspect.Host())
        if row["kind"] in ("image", "volume"):  # removed by a name that something else may have taken
            docker = resource_docker.Docker()
            if resource_docker.object_identity(docker, row["kind"], row["identity"])[0] != facts.seen:
                return "something else has this name now"
            if row["kind"] == "volume" and docker.mounting(row["identity"]):
                return "a container mounts it now"
        return ""
    return changed


def _run_one(connect, actor, approval, key, item, host):
    """(result, freed bytes, text) of one approved action."""
    with connect() as db:
        facts, step, row = _prepare(db, actor, approval, key, item, host)
    if facts is None:
        return step, 0, row
    name = key.partition(".")[2]
    try:
        before = _server_state(host, row, facts)
        resource_remove.perform(step, facts.seen, _asked_anew(row, facts))
        if before and (after := _server_state(host, row, facts)):
            host.wrote.append((before, after))
    except resource_remove.Changed as error:
        return "skipped", 0, str(error)
    except (OSError, subprocess.SubprocessError, resource_docker.Unavailable) as error:
        return "failed", 0, str(error)
    if name == "stop":
        host.stopped.add(facts.seen)
    return _verify(connect, actor, row, name, facts, host, item)


def _verify(connect, actor, row, name, facts, host, item):
    """What is true after the action: an exit code alone proves nothing."""
    after = resource_inspect.inspect(row, resource_inspect.Host(host))
    if name == "stop" and row["kind"] == "container" and after.exists:
        return ("failed", 0, after.error or "it still runs") if after.error or after.running else ("stopped", 0, item["action"])
    if after.error or after.exists:
        return "failed", 0, after.error or "it still exists after the command"
    host.removed[row["kind"], row["identity"]] = facts.seen
    with connect() as db:
        reason = {"recommendation": review.RELEASED, "state": "released"}
        store.update(db, row["id"], decision="removed", reason="removed with the user's approval", **reason)
        for inner in store.inside(db, row["identity"]) if row["kind"] in resource_inspect.PATH_KINDS else ():
            store.update(db, inner["id"], reason=f"removed with RS{row['id']}", **reason)
    return GOOD[name], item["reclaimable"] or 0, item["action"]


def _free(mounts):
    return {mount: os.statvfs(mount).f_bfree * os.statvfs(mount).f_frsize for mount in mounts}


def _begin(connect, actor, number, cwd):
    """Spend the approval and read what it covers."""
    with connect(immediate=True) as db:
        review.reap(db)
    with connect(immediate=True) as db:
        approval = resource_answer.claim(db, actor, number, cwd)
        return approval, json.loads(approval["items"]), store.owned(db, actor)


def _finish(connect, approval, number, results):
    with connect() as db:
        known = {**json.loads(db.execute("SELECT results FROM approvals WHERE id = ?", (approval["id"],)).fetchone()["results"]), **results}
        known = {key: "interrupted" if known.get(key, "started") == "started" else known[key] for key in json.loads(approval["items"])}
        complete = all(result in (*GOOD.values(), "released") for result in known.values())
        db.execute("UPDATE approvals SET state = 'done', results = ? WHERE id = ?", (json.dumps(known), approval["id"]))
        db.execute("UPDATE reviews SET state = ? WHERE id = ?", ("cleanup completed" if complete else "cleanup failed", number))
        db.execute("DELETE FROM claims WHERE approval = ?", (approval["id"],))


def cleanup(connect, actor, number, cwd):
    """Run the unused approval of a review once. A failed or skipped action stops what depends on it, nothing else."""
    approval, items, rows = _begin(connect, actor, number, cwd)
    results, lines, freed = {}, [], 0
    try:
        host = resource_inspect.Host()
        host.ours = review.ours(rows)
        chosen = [row for row in rows if row["id"] in {_resource(key) for key in items}]
        holders = {row["id"]: resource_inspect.inspect(row, host).holders for row in chosen}
        names = {row["id"]: f"{row['kind']} {row['name']}" for row in chosen}
        mounts = [v["mount"] for v in resource_disk.volumes([Path.home(), *resource_disk.docker_roots(), *(
            r["identity"] for r in chosen if r["kind"] in resource_inspect.PATH_KINDS)])]
        before = _free(mounts)
        keys, needs = order(items, chosen, holders)
        kinds, sizes = {row["id"]: row["kind"] for row in chosen}, True
        for key in keys:
            blocked = [need for need in sorted(needs[key]) if results.get(need) in ("failed", "skipped")]
            if blocked:
                result, size, text = "skipped", 0, f"RS{blocked[0]} did not succeed"
            else:
                host, sizes = resource_inspect.Host(host, sizes), True
                result, size, text = _run_one(connect, actor, approval, key, items[key], host)
            results[key], freed = result, freed + size
            sizes = sizes and not (kinds.get(_resource(key)) == "container" and not blocked)  # what it held may have another size now
            with connect() as db:
                _result(db, approval["id"], key, result)
            lines.append(f"- RS{key} {names.get(_resource(key), '')}: {result.upper()} - {text}")
    finally:
        _finish(connect, approval, number, results)
    return "\n".join([*lines, "", _space(freed, before, _free(mounts))])


def _space(freed, before, after):
    changes = "; ".join(f"{mount} {'-' if after[mount] < before[mount] else '+'}{review.human(abs(after[mount] - before[mount]))}" for mount in before)
    return f"Removed resources held {review.human(freed)}. Measured change of free space: {changes} (other programs write there too)."


def _result(db, approval, key, result):
    row = db.execute("SELECT results FROM approvals WHERE id = ?", (approval,)).fetchone()
    db.execute("UPDATE approvals SET results = ? WHERE id = ?", (json.dumps({**json.loads(row["results"]), key: result}), approval))
