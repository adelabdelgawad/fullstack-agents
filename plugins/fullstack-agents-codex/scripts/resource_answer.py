"""The user's decision about one exact review: read only from his own messages, by a closed grammar, and spent once.

    Approve RV12 | Approve RV12 RS3 RS7 | Keep RV12 | Defer RV12 | Revoke RV12 | Confirm RV12 RS9        (also in Arabic)

A bare "1", "yes", a question, a condition, a negation or any other word in the message decides nothing."""
import glob
import json
import os
import re
import sqlite3
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import coordination_log
import intent_words
import request_inbox
import resource_evidence
import resource_review
import resource_store as store
import resource_t3

APPROVE, KEEP, DEFER, REVOKE, CONFIRM = "approve", "keep", "defer", "revoke", "confirm"
VERBS = {APPROVE: ("approve", "approved", "اوافق علي", "موافق علي", "وافقت علي", "اعتمد"), KEEP: ("keep", "احتفظ ب", "ابق علي", "ابقي علي", "خلي"),
         DEFER: ("defer", "postpone", "اجل", "اجلي"), REVOKE: ("revoke", "withdraw", "الغ", "الغي", "اسحب"), CONFIRM: ("confirm", "اكد", "اؤكد")}
WORD = {word: verb for verb, words in VERBS.items() for word in words}
_ITEM = r"rs\d+(?:\.(?:stop|remove|drop))?"
_IDS = rf"{_ITEM}(?:(?:\s*[,،]\s*(?:and |و ?)?|\s+(?:and |و ?)?){_ITEM})*"
LINE = re.compile(rf"(?:please |من فضلك |لو سمحت )?({'|'.join(sorted(map(re.escape, WORD), key=len, reverse=True))})\s*rv(\d+)(?:(?:\s*[:,،]\s*|\s+)({_IDS}))?\s*[.!]?")
ADOPT = re.compile(r"(?:please )?adopt ([0-9a-f-]{8,64})\s*[.!]?")
UNCLEAR = "unclear"  # the user wrote about the review, but no plain decision
APPROVAL_SECONDS = 24 * 3600
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


class Refused(ValueError):
    pass


def parse(text):
    """[(verb, review, [item names])] when every line of the message is a plain decision, else []."""
    found = []
    for line in intent_words.fold(text).translate(DIGITS).splitlines():
        line = line.strip()
        if not line:
            continue
        match = LINE.fullmatch(line)
        if not match:
            return []
        items = re.findall(r"rs(\d+(?:\.\w+)?)", match[3] or "")
        found.append((WORD[match[1]], int(match[2]), items))
    return found


def _about(text, number):
    """Whether a message mentions a review, in whatever words."""
    return bool(re.search(rf"(?<![a-z0-9])rv\s*#?{number}(?!\d)", intent_words.fold(text).translate(DIGITS)))


def _epoch(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def _plain(text):
    return " ".join(str(text).split())


def _typed(session):
    """{text: how often} the harness's own transcript of a standalone session has it typed by the user: a second witness beside FSA's request log."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    found, seen = Counter(), set()
    for path in [*home.glob(f"projects/*/{glob.escape(session)}.jsonl"), *filter(None, [resource_evidence.rollout_of(session)])]:
        with open(path, "rb") as stream:
            for line in stream:
                if b'"user"' in line or b'"UserMessage"' in line:
                    identifier, text = _typed_in(line)
                    if text and (not identifier or identifier not in seen):  # a copied record is the same message
                        seen.add(identifier)
                        found[text] += 1
    return found


def _typed_in(line):
    """(id, text) of a record that holds what the user typed, else ('', '')."""
    try:
        record = json.loads(line)
        item = (record.get("payload") or {}).get("item") or {}
        if item.get("type") == "UserMessage":
            identifier, content = item.get("id"), item.get("content")
        elif record.get("type") == "user" and not record.get("isMeta") and not record.get("isSidechain") and "toolUseResult" not in record:
            identifier, content = record.get("uuid"), record["message"]["content"]
        else:
            return "", ""
        if isinstance(content, str):
            return identifier or "", _plain(content)
        if any(part.get("type") == "tool_result" for part in content):
            return "", ""
        return identifier or "", _plain(" ".join(part.get("text") or "" for part in content))
    except (ValueError, KeyError, TypeError, AttributeError):
        return "", ""


def messages(actor, cwd):
    """[(id, text, time)] of what the user himself wrote in this session, oldest first.

    In T3 its own database says who wrote a message. Elsewhere FSA's request log and the harness's transcript must agree; words that are
    not proven his are marked, so that they decide nothing but can still stop something."""
    if actor.thread:
        rows = resource_t3.user_messages(actor.thread)
        if rows is None:
            raise Refused("T3's messages cannot be read, so nobody can prove what the user wrote")
        return [(identifier, text, _epoch(at)) for identifier, text, at in rows]
    entries = [e for e in request_inbox.requests(cwd).values() if e["session"] == actor.owner]
    typed = _typed(actor.owner) if entries else Counter()

    def proven(e):
        """Each typed message is the witness of one entry: a second equal entry needs a second one."""
        typed[_plain(e["text"])] -= 1
        return not e["truncated"] and typed[_plain(e["text"])] >= 0 and coordination_log.own_words(e["text"]).strip() == e["text"].strip()
    return [(e["id"], e["text"] if proven(e) else f"(not proven to be the user's) {e['text']}", _epoch(e["at"])) for e in entries if e["own"].strip()]


def decisions(actor, cwd, number, since):
    """The user's decisions about review `number` written after `since`, oldest first. A message that mentions it without deciding counts as
    UNCLEAR: whatever he approved before is no longer certain."""
    found = []
    for identifier, text, at in messages(actor, cwd):
        if at > since:
            plain = [(verb, items, identifier, store.digest(text), at) for verb, review, items in parse(text) if review == number]
            found += plain or [(UNCLEAR, [], identifier, store.digest(text), at)] * _about(text, number)
    return found


def adoption(actor, cwd, source):
    """Check that the user's newest message about another session hands its resources over, in one plain line."""
    told = [(text, at) for _, text, at in messages(actor, cwd) if source.lower() in text.lower()]
    match = ADOPT.fullmatch(intent_words.fold(told[-1][0]).strip()) if told else None
    if not match or match[1] != source.lower() or time.time() - told[-1][1] > APPROVAL_SECONDS:
        raise Refused(f"only the user hands over another session's resources. Ask for one plain line: Adopt {source}")


def find_review(db, actor, number):
    row = db.execute("SELECT * FROM reviews WHERE id = ? AND owner = ?", (number, actor.owner)).fetchone()
    if row is None:
        raise Refused(f"this session has no review RV{number}")
    return row


def _standing(db, actor, cwd, number):
    """(review row, newest decision) after checking that the user could have meant exactly this review."""
    if actor.is_worker(deep=True):
        raise Refused("a worker, or a thread T3 cannot name, never answers or runs a cleanup: report the resources to the lead")
    row = find_review(db, actor, number)
    if not row["presented_at"]:
        raise Refused(f"the user has not seen RV{number}: put the review in a reply first")
    found = decisions(actor, cwd, number, row["presented_at"])
    if not found:
        raise Refused(f"no message of the user decides RV{number}. Ask for one plain line such as: Approve RV{number}")
    if found[-1][0] == UNCLEAR:
        raise Refused(f"the user's last words about RV{number} are no plain decision, so nothing before them counts. Ask for one plain line such as: Approve RV{number}")
    return row, found[-1]


def _current(db, actor, number, at):
    """The user decided on the newest picture he was shown, and not long ago."""
    newer = db.execute("SELECT id FROM reviews WHERE owner = ? AND id > ? AND presented_at IS NOT NULL", (actor.owner, number)).fetchone()
    if newer:
        raise Refused(f"RV{newer['id']} is newer and was shown to the user: RV{number} can no longer be decided")
    if time.time() > at + APPROVAL_SECONDS:
        raise Refused("the answer is older than 24 hours: review again and ask again")


def _named(items, offered):
    """The offered items a decision names: RS7 covers every action of RS7, RS7.stop only that one; no name covers all but the deferred ones."""
    if not items:
        return [key for key, item in offered.items() if not item.get("deferred")]
    chosen = []
    for name in items:
        match = [key for key in offered if key == name or key.partition(".")[0] == name]
        if not match:
            raise Refused(f"RS{name} was not offered for removal in this review")
        chosen += match
    return list(dict.fromkeys(chosen))


def answer(db, actor, number, cwd):
    """Store the newest decision of the user about a review; the text comes from his message, never from the caller."""
    row, (verb, items, request, digest, at) = _standing(db, actor, cwd, number)
    offered, shown = json.loads(row["items"]), json.loads(row["shown"])
    if verb == CONFIRM:
        _current(db, actor, number, at)
        return _confirm(db, actor, items, shown)
    if verb == REVOKE:
        return revoke(db, number)
    if verb in (KEEP, DEFER):
        return _put_off(db, actor, number, verb, items, offered, shown)
    _current(db, actor, number, at)
    names = _named(items, offered)
    if not names:
        raise Refused(f"RV{number} offers nothing for removal without its RS id")
    revoke(db, number)
    try:
        db.execute("INSERT INTO approvals (review, owner, at, expires, request, digest, items) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (number, actor.owner, at, at + APPROVAL_SECONDS, request, digest, json.dumps({name: offered[name] for name in names})))
    except sqlite3.IntegrityError:
        raise Refused("this message was already used: an approval works once") from None
    partial = len(names) < len(offered)
    db.execute("UPDATE reviews SET state = ? WHERE id = ?", ("partially approved" if partial else "approved", number))
    for identifier in {int(name.partition(".")[0]) for name in names}:
        store.update(db, identifier, decision="approved", decided_at=time.time())
    return f"approved: {', '.join('RS' + n for n in names)}. Run: fsa-resource cleanup RV{number}"


def _confirm(db, actor, items, shown):
    """The user says that a resource belongs to this work and may go in spite of the doubts he was shown. This holds for that very object
    and those doubts only, and it still needs its own review and approval."""
    if not items:
        raise Refused("name the resources: Confirm RV12 RS9")
    for name in items:
        identifier = int(name.partition(".")[0])
        row = db.execute("SELECT * FROM resources WHERE id = ? AND state = 'active'", (identifier,)).fetchone()
        seen = shown.get(str(identifier))
        if seen is None or row is None or identifier not in {r["id"] for r in store.owned(db, actor)}:
            raise Refused(f"RS{identifier} is not an active resource of this review")
        attrs = json.loads(row["attrs"])
        if not seen["askable"] or not seen["native"] or attrs.get("native") != seen["native"] and row["kind"] != "branch":
            raise Refused(f"RS{identifier} is not what this review asked to confirm: review again")
        attrs["confirmed"] = {"native": seen["native"], "doubt": seen["doubt"]}
        proof = {} if row["ownership"] == store.CREATED else {"ownership": store.CONFIRMED, "evidence": "the user confirmed that it belongs to this work"}
        store.update(db, identifier, attrs=json.dumps(attrs, sort_keys=True), reviewed_at=None, **proof)
    return f"confirmed: {', '.join('RS' + n for n in items)}. Nothing is removed by this: run fsa-resource review again"


def _put_off(db, actor, number, verb, items, offered, shown):
    decision = "keep" if verb == KEEP else "deferred"
    chosen = {int(n.partition(".")[0]) for n in (items or _named([], offered) or offered)}
    if extra := chosen - set(map(int, shown)):
        raise Refused(f"RS{min(extra)} is not part of RV{number}")
    revoke(db, number)
    for identifier in chosen:
        row = db.execute("SELECT attrs FROM resources WHERE id = ?", (identifier,)).fetchone()
        attrs = json.loads(row["attrs"]) if row else {}
        attrs["kept"] = attrs.get("standing") if verb == KEEP else None
        store.update(db, identifier, decision=decision, decided_at=time.time(), attrs=json.dumps(attrs, sort_keys=True))
    if verb == DEFER:
        resource_review.put_off(db, actor)
    db.execute("UPDATE reviews SET state = ? WHERE id = ?", ("retained" if verb == KEEP else "deferred", number))
    return f"{decision}: {', '.join(f'RS{i}' for i in sorted(chosen)) or 'nothing'}"


def revoke(db, number):
    """Withdraw an approval nobody has used yet."""
    done = db.execute("UPDATE approvals SET state = 'revoked' WHERE review = ? AND state = 'unused'", (number,)).rowcount
    if done:
        db.execute("UPDATE reviews SET state = 'presented' WHERE id = ?", (number,))
    return f"{done} unused approvals of RV{number} revoked"


def claim(db, actor, number, cwd):
    """Spend the approval: call it inside an immediate transaction. The user's words are read again and must still stand."""
    row, (verb, _, request, digest, _) = _standing(db, actor, cwd, number)
    approval = db.execute("SELECT * FROM approvals WHERE review = ? AND owner = ? AND state = 'unused'", (number, actor.owner)).fetchone()
    if approval is None:
        raise Refused(f"RV{number} has no unused approval. After the user's answer run: fsa-resource answer RV{number}")
    if verb != APPROVE or (request, digest) != (approval["request"], approval["digest"]):
        raise Refused("the user wrote a newer decision about this review: run `fsa-resource answer` again")
    if time.time() > approval["expires"]:
        raise Refused("the approval is older than 24 hours: review again and ask again")
    if db.execute("SELECT 1 FROM reviews WHERE owner = ? AND id > ? AND presented_at IS NOT NULL", (actor.owner, row["id"])).fetchone():
        raise Refused("a newer review was shown to the user")
    if db.execute("UPDATE approvals SET state = 'claimed' WHERE id = ? AND state = 'unused'", (approval["id"],)).rowcount != 1:
        raise Refused("another process already uses this approval")
    process = store.process_mark()
    going = {int(name.partition(".")[0]) for name in json.loads(approval["items"])}
    for path in db.execute(f"SELECT identity FROM resources WHERE id IN ({', '.join('?' * len(going))}) AND kind IN ({', '.join('?' * len(store.PLACED))}) "
                           "AND kind <> 'branch'", (*going, *store.PLACED)).fetchall():
        going |= {inner["id"] for inner in store.inside(db, path["identity"])}  # nobody may start to use what goes with its directory
    for identifier in going:
        held = db.execute("SELECT * FROM claims WHERE resource = ?", (identifier,)).fetchone()
        if held and store.process_alive(held["process"]):
            raise Refused(f"another cleanup is working on RS{identifier}")
        db.execute("INSERT OR REPLACE INTO claims VALUES (?, ?, ?, ?)", (identifier, approval["id"], process, time.time()))
    return approval


def _said(text):
    return " ".join(re.sub(r"[*`|\\]", " ", text).split()).casefold()


def _complete(row, message):
    """Whether a reply shows a review: each resource that is offered or asked about with its name, recommendation and whole reason, every
    other id, and every line that decides, word for word."""
    shown, lines = json.loads(row["shown"]), [_said(line) for line in message.splitlines()]
    open_ = (resource_review.REMOVE, resource_review.INVESTIGATE, resource_review.ROLLBACK)
    return bool(shown) and all(any(_said(wanted) in line for line in lines) for wanted in json.loads(row["lines"])) and all(
        any(all(_said(part) in line for part in (seen["line"], seen["recommendation"], seen["reason"])) for line in lines)
        if seen["recommendation"] in open_ else re.search(rf"\bRS{identifier}\b", message) for identifier, seen in shown.items())


def present(db, actor, message):
    """Note which review a reply showed in full: only then can the user's next words decide it."""
    for number in {int(n) for n in re.findall(r"\bRV(\d+)\b", message or "")}:
        row = db.execute("SELECT * FROM reviews WHERE id = ? AND owner = ? AND presented_at IS NULL", (number, actor.owner)).fetchone()
        if row and _complete(row, message):
            db.execute("UPDATE reviews SET presented_at = ?, state = 'presented' WHERE id = ?", (time.time(), number))
            for name in _named([], json.loads(row["items"])):
                db.execute("UPDATE resources SET decision = 'asked' WHERE id = ? AND decision IN ('', 'deferred')", (int(name.partition(".")[0]),))
