"""Inventory, creation evidence and approvals of the resource lifecycle. Every file lives in a temporary directory."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts/lib"))
import resource_answer as answer
import resource_detect
import resource_evidence as evidence
import resource_store as store

CLEAN = ("T3CODE_THREAD_ID", "T3CODE_HOME", "FSA_ROLE", "FSA_RUN_ID", "FSA_IMPLEMENTER_RUN", "FSA_LEAD_SESSION", "XDG_RUNTIME_DIR")


def said(call, text="", failed=False):
    """A command's result as Claude Code writes it."""
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"tool_use_id": call, "type": "tool_result", "content": text, "is_error": failed}]}}) + "\n"


class Case(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(os.path.realpath(self.folder.name))
        environment = {k: v for k, v in os.environ.items() if k not in CLEAN}
        environment.update(FSA_RESOURCES_DIR=str(self.root / "state"), T3CODE_HOME=str(self.root / "no-t3"))
        patch = mock.patch.dict(os.environ, environment, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        ancestry = mock.patch.object(store, "_worker_ancestry", return_value=False)
        ancestry.start()
        self.addCleanup(ancestry.stop)
        self.actor = store.Actor("lead-1")

    def path_event(self, name="wt"):
        path = self.root / name
        return {"kind": "path", "identity": str(path), "name": name, "attrs": {}}, path

    def attempt(self, actor=None, name="wt", call="call-1", result=None, make=True, transcript="t.jsonl", link="ran chain"):
        """One command as the harness sees it: hook before, creation, result line after."""
        event, path = self.path_event(name)
        event["link"] = link
        log = self.root / transcript
        log.touch()
        hook = {"tool_use_id": call, "transcript_path": str(log)}
        probed = evidence.probe([event])
        with store.connect() as db:
            evidence.attempt(db, actor or self.actor, probed, hook)
        if make:
            path.mkdir(exist_ok=True)
        with log.open("a") as stream:
            stream.write(said(call) if result is None else result)
        return path

    def settle(self, actor=None):
        with store.connect() as db:
            left = evidence.settle(db, actor or self.actor)
            return left, {row["identity"]: dict(row) for row in db.execute("SELECT * FROM resources")}


class Ownership(Case):
    def test_absent_before_and_there_after_is_created(self):
        path = self.attempt()
        left, rows = self.settle()
        self.assertEqual((left, rows[str(path)]["ownership"]), (0, store.CREATED))

    def test_present_before_is_pre_existing(self):
        (self.root / "wt").mkdir()
        path = self.attempt()
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.BEFORE)

    def test_failed_command_with_partial_creation_is_reconciled_but_unproven(self):
        path = self.attempt(result=said("call-1", "Exit code 1", failed=True))
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.UNKNOWN)

    def owner_after(self, command, output="", failed=False, native="", call="call-1"):
        """What a command proves about the branch `later`, which is there afterwards."""
        created = resource_detect.read(command, str(self.root)).created
        event = next(e for e in created if e["kind"] == "branch")
        return bool(evidence._ran(event, said(call, output, failed).encode(), call, native or "0" * 40))

    def test_only_a_step_that_ran_and_succeeded_proves_creation(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        for command, output, failed, proven in (
                ("git branch later", "", False, True), ("git branch later", "fatal: exists", True, False), ("false && git branch later", "Exit code 1", True, False),
                ("false && git branch later; echo done", "done", False, False), ("true || git branch later", "", False, False),
                ("git branch later; echo done", "done", False, True), ("git branch later; echo done", "fatal: a branch named 'later' already exists\ndone", False, False),
                ("git branch later 2>/dev/null; echo done", "done", False, False), ("if false; then git branch later; fi", "", False, False),
                ("exit 0; git branch later", "", False, False), ("x=$(git branch later); echo", "", False, False), ("git branch later &", "", False, False),
                ("cd . && git branch later && echo ok", "ok", False, True), ("git branch later && false", "", True, False),
                ("git worktree add -b later wt && false", "Preparing worktree (new branch 'later')", True, True)):
            self.assertEqual(self.owner_after(command, output, failed), proven, command)

    def test_codex_results_are_read_by_exit_code(self):
        def item(**more):
            return json.dumps({"payload": {"item": {"type": "CommandExecution", "id": "c", "aggregated_output": "out", **more}}}).encode()
        self.assertEqual([evidence._outcome(item(**m), "c")[0] for m in ({"exit_code": 0}, {"exit_code": 2}, {})], [True, False, None])
        text = json.dumps({"payload": {"type": "custom_tool_call_output", "call_id": "c", "output": [{"type": "input_text", "text": '{"exit_code":0,"output":"x"}'}]}})
        self.assertEqual(evidence._outcome(text.encode(), "c")[0], True)
        self.assertIsNone(evidence._outcome(said("c", "Command running in background with ID: b1").encode(), "c")[0])

    def test_another_object_of_the_same_name_is_not_ours(self):
        path = self.attempt()
        self.settle()
        for ownership in (store.BEFORE, store.UNKNOWN):
            with store.connect() as db:
                store.record(db, self.actor, {**self.path_event()[0], "ownership": ownership, "attrs": {"native": f"other {ownership}"}})
                row = store.live(db, "path", str(path))
                self.assertEqual(row["ownership"], store.UNKNOWN)
                store.update(db, row["id"], ownership=store.CREATED)

    def test_unnamed_container_needs_its_own_id_line(self):
        made, now = "a" * 64, time.time()
        item = {"Name": "/calm_bell", "Id": made, "Created": datetime.fromtimestamp(now, timezone.utc).isoformat(), "Config": {"Image": "alpine"}}

        class Fake:
            def one(self, kind, name):
                return item if name == made else None
        row = {"call": "c", "owner": "lead-1", "at": now}

        def judged(output, link="ran chain", **changes):
            event = {"kind": "container", "name": "x", "attrs": {"image": "alpine", "unnamed": True}, "link": link}
            with store.connect() as db:
                return evidence._unnamed(db, {**row, **changes}, said("c", output).encode(), Fake(), event)[0]
        self.assertEqual(judged(made + "\n"), store.CREATED)
        self.assertEqual(judged(f"sha256:{made} layer\n"), "")
        self.assertEqual(judged(f"{made}\n{'b' * 64}\n"), store.UNKNOWN)
        self.assertEqual(judged(made, link=""), store.UNKNOWN)
        self.assertEqual(judged(made, at=now - 9 * 3600), store.FOUND)
        self.assertEqual(judged(f"{made}\n[fullstack-agents] BLOCKED"), "")
        with store.connect() as db:
            store.record(db, store.Actor("lead-2"), {"kind": "container", "identity": "calm_bell", "name": "calm_bell"})
        self.assertEqual(judged(made), store.UNKNOWN)

    def test_refused_command_proves_nothing(self):
        path = self.attempt(result=said("call-1", "The user doesn't want to proceed with this tool use", failed=True))
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.FOUND)

    def test_time_alone_only_takes_ownership_away(self):
        path = self.attempt()
        with mock.patch.object(evidence, "_birth", return_value=time.time() - 9999):
            self.assertEqual(self.settle()[1][str(path)]["ownership"], store.FOUND)

    def test_two_sessions_naming_one_resource_prove_nothing(self):
        self.attempt(store.Actor("lead-2"), call="call-2", make=False)
        path = self.attempt()
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.UNKNOWN)

    def test_missing_transcript_is_unknown_and_running_command_stays_open(self):
        path = self.attempt(result="")
        self.assertEqual(self.settle(), (1, {}))
        (self.root / "t.jsonl").unlink()
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.UNKNOWN)

    def test_truncated_transcript_is_read_again_and_half_record_waits(self):
        (self.root / "t.jsonl").write_text("x" * 5000 + "\n")
        path = self.attempt(result="")
        (self.root / "t.jsonl").write_text('{"id": "call-1", "tool_result"')
        self.assertEqual(self.settle()[0], 1)
        (self.root / "t.jsonl").write_text(said("call-1"))
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.CREATED)

    def test_rewritten_transcript_that_grew_past_the_offset_is_read_again(self):
        log = self.root / "t.jsonl"
        log.write_text("x" * 5000 + "\n")
        path = self.attempt(result="")
        with log.open("r+") as stream:  # the same file, cut and written anew until it is longer than before
            stream.truncate(0)
            stream.write(said("call-1") + "y" * 9000 + "\n")
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.CREATED)

    def test_a_half_written_rollout_is_not_complete(self):
        log = self.root / "rollout.jsonl"
        with store.connect() as db:
            log.write_text('{"a": 1}\n{"partial":')
            self.assertEqual(evidence.scan_rollout(db, self.actor, str(log), None)[1], False)
            self.assertEqual(evidence.scan_rollout(db, self.actor, str(log), None)[1:], (False, False))
            log.write_text('{"a": 1}\n{"partial": 1}\n')
            self.assertEqual(evidence.scan_rollout(db, self.actor, str(log), None)[1], True)

    def test_large_transcript_continues_where_it_stopped(self):
        path = self.attempt(result="filler\n" * 4000 + said("call-1"))
        with mock.patch.object(evidence, "CHUNK", 10000):
            lefts = [self.settle()[0] for _ in range(4)]
        self.assertEqual(lefts[:2] + lefts[-1:], [1, 1, 0])
        self.assertEqual(self.settle()[1][str(path)]["ownership"], store.CREATED)

    def test_duplicate_hook_delivery_is_one_attempt(self):
        self.attempt(result="")
        self.attempt(make=False)
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM attempts").fetchone()[0], 1)


class Integrity(Case):
    def test_damaged_and_missing_inventory_is_never_an_empty_one(self):
        self.attempt()
        self.settle()
        file = self.root / "state/inventory.sqlite"
        file.write_bytes(b"garbage" * 2000)
        with self.assertRaises(store.Damaged), store.connect() as db:
            db.execute("SELECT * FROM resources").fetchall()
        file.unlink()
        with self.assertRaises(store.Damaged), store.connect():
            pass

    def test_repair_keeps_the_old_file_and_marks_the_gap(self):
        self.attempt()
        self.settle()
        kept, saved, _ = store.repair()
        self.assertTrue(kept.exists() and saved)
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM resources").fetchone()[0], 1)
            self.assertIn("repaired", store.marked(db, "incomplete"))

    def test_interrupted_write_changes_nothing(self):
        with self.assertRaises(RuntimeError), store.connect() as db:
            store.record(db, self.actor, self.path_event()[0])
            raise RuntimeError
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM resources").fetchone()[0], 0)

    def test_journal_is_replayed_once_as_unproven(self):
        event, path = self.path_event()
        path.mkdir()
        self.assertTrue(store.journal({"owner": "lead-1", "events": [event], "error": "locked"}))
        _, rows = self.settle()
        self.assertEqual(rows[str(path)]["ownership"], store.UNKNOWN)
        self.assertFalse(list((self.root / "state").glob("degraded*")))

    def test_fallback_and_interrupted_journals_are_replayed(self):
        runtime = self.root / "run"
        runtime.mkdir()
        os.environ["XDG_RUNTIME_DIR"] = str(runtime)
        line = json.dumps({"owner": "fallback", "error": "full", "at": time.time()}) + "\n"
        (runtime / "fullstack-agents-resources.jsonl").write_text(line)
        with store.connect():
            pass
        (self.root / "state/degraded.jsonl.999999999:1.ab").write_text(line.replace("fallback", "dead"))
        with store.connect() as db:
            self.assertEqual([bool(store.marked(db, f"degraded:{name}")) for name in ("fallback", "dead")], [True, True])
        self.assertEqual([*runtime.iterdir(), *(self.root / "state").glob("degraded*")], [])

    def test_replay_keeps_the_write_lock(self):
        with store.connect():
            pass
        store.journal({"owner": "lead-1", "error": "locked"})
        with store.connect(immediate=True) as db:
            self.assertTrue(db.in_transaction)
            self.assertTrue(store.marked(db, "degraded:lead-1"))

    def test_locked_inventory_is_an_error_not_a_loss(self):
        with store.connect():
            pass
        holder = sqlite3.connect(self.root / "state/inventory.sqlite")
        holder.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError), store.connect(immediate=True):
            pass
        holder.close()

    def test_prune_keeps_active_open_and_pending(self):
        self.attempt(result="")
        with store.connect() as db:
            store.record(db, self.actor, {**self.path_event("old")[0]})
            db.execute("UPDATE resources SET updated_at = 1")
            db.execute("UPDATE attempts SET at = 1")
            db.execute("INSERT INTO reviews (owner, at, items) VALUES ('lead-1', 1, '{}')")
            store.prune(db)
            counts = [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("resources", "attempts", "reviews")]
        self.assertEqual(counts, [1, 1, 1])

    def test_prune_drops_what_is_superseded_or_expired(self):
        with store.connect() as db:
            for state in ("presented", "review completed", "presented"):
                db.execute("INSERT INTO reviews (owner, at, items, state) VALUES ('lead-1', 1, '{}', ?)", (state,))
            for review, state, expires in ((1, "unused", 2), (2, "claimed", 2)):
                db.execute("INSERT INTO approvals (review, owner, at, expires, request, digest, items, state) VALUES (?, 'lead-1', 1, ?, 'm', 'd', '{}', ?)",
                           (review, expires, state))
            db.execute("INSERT INTO transfers (source, target, rows, at) VALUES ('a', 'b', '[]', 1)")
            store.prune(db)
            self.assertEqual([r[0] for r in db.execute("SELECT id FROM reviews")], [2, 3])
            self.assertEqual([r[0] for r in db.execute("SELECT state FROM approvals")], ["claimed"])
            self.assertEqual(db.execute("SELECT count(*) FROM transfers").fetchone()[0], 0)


class Grammar(unittest.TestCase):
    def test_plain_decisions(self):
        for text, wanted in {
            "Approve RV12": ("approve", 12, []), "approve rv12 RS3 RS7.": ("approve", 12, ["3", "7"]), "Approve RV12 RS3.stop": ("approve", 12, ["3.stop"]),
            "Approve RV12: RS3, RS7 and RS9": ("approve", 12, ["3", "7", "9"]), "Keep RV12": ("keep", 12, []), "Defer RV12": ("defer", 12, []),
            "Revoke RV12": ("revoke", 12, []), "Confirm RV12 RS9": ("confirm", 12, ["9"]), "أوافق على RV12": ("approve", 12, []),
            "موافق على RV١٢ RS٣": ("approve", 12, ["3"]), "احتفظ ب RV12": ("keep", 12, []), "أجّل RV12": ("defer", 12, []), "ألغِ RV12": ("revoke", 12, []),
        }.items():
            self.assertEqual(answer.parse(text), [wanted], text)

    def test_everything_else_decides_nothing(self):
        for text in ("1", "yes", "ok", "Approve", "approve it", "Approve RV12?", "Don't approve RV12", "do not approve RV12", "Approve RV12 if it is clean",
                     "Approve RV12 except RS3", "Approve RV12 later", "I approve of the plan", "> Approve RV12", '"Approve RV12"', "He said Approve RV12",
                     "Approve RV12\nbut wait", "لا أوافق على RV12", "مش موافق على RV12", "أوافق على RV12 بعد المراجعة", "هل أوافق على RV12؟", "نعم", "موافق", "RV12",
                     "Approve RV12 and RV13", "1. Approve RV12", "Approve RV12 RSx", "Approve RV12 RS3 and", "Approve RV12RS3"):
            self.assertEqual(answer.parse(text), [], text)


class Approval(Case):
    def setUp(self):
        super().setUp()
        self.words = []
        patch = mock.patch.object(answer, "messages", lambda actor, cwd: list(self.words))
        patch.start()
        self.addCleanup(patch.stop)
        with store.connect() as db:
            self.rows = [store.record(db, self.actor, {**self.path_event(n)[0], "ownership": store.CREATED}) for n in ("a", "b")]
            items = {str(i): {"action": "x", "fingerprint": "f"} for i in self.rows}
            self.number = db.execute("INSERT INTO reviews (owner, at, items, shown) VALUES ('lead-1', ?, ?, ?)",
                                     (time.time(), json.dumps(items), json.dumps({str(i): {
                                         "native": "n", "doubt": [], "askable": False, "line": f"RS{i} path `{n}`", "recommendation": "RECOMMEND REMOVE", "reason": "unused"}
                                         for i, n in zip(self.rows, ("a", "b"))}))).lastrowid

    def show(self):
        with store.connect() as db:
            answer.present(db, self.actor, "\n".join([f"## RV{self.number}", *(f"| RS{i} path `{n}` | RECOMMEND REMOVE | unused |" for i, n in zip(self.rows, "ab")),
                                                     f"- `Approve RV{self.number}` removes"]))

    def say(self, text, at=None):
        self.words.append((f"m{len(self.words)}", text, at or time.time() + 0.01 * (1 + len(self.words))))

    def answer(self, actor=None):
        with store.connect() as db:
            return answer.answer(db, actor or self.actor, self.number, ".")

    def claim(self):
        with store.connect(immediate=True) as db:
            return answer.claim(db, self.actor, self.number, ".")

    def test_approval_needs_a_shown_review_and_works_once(self):
        self.say(f"Approve RV{self.number}")
        self.assertRaises(answer.Refused, self.answer)  # not shown
        self.words.clear()
        self.show()
        self.say(f"Approve RV{self.number}", at=1)
        self.assertRaises(answer.Refused, self.answer)  # written before it was shown
        self.say(f"Approve RV{self.number}")
        self.assertIn("approved", self.answer())
        self.claim()
        self.assertRaises(answer.Refused, self.claim)
        self.assertRaises(answer.Refused, self.answer)  # the same message again

    def test_a_partly_shown_review_is_not_presented(self):
        with store.connect() as db:
            one, two = (f"RS{i} path {n} RECOMMEND REMOVE unused" for i, n in zip(self.rows, "ab"))
            decide = f"Approve RV{self.number}"
            for text in (f"RV{self.number} RS{self.rows[0]}", f"No review today RV{self.number} RS{self.rows[0]} RS{self.rows[1]}", f"{decide}\n{one}",
                         f"{one}\n{two}", f"{decide}\n{one}\n{two.replace('REMOVE', 'KEEP')}", f"{decide}\n{one}\n{two.replace('path b', 'path c')}"):
                answer.present(db, self.actor, text)
                self.assertIsNone(db.execute("SELECT presented_at FROM reviews").fetchone()[0], text)
        self.say(f"Approve RV{self.number}")
        self.assertRaises(answer.Refused, self.answer)

    def test_later_revocation_stops_an_unused_approval(self):
        self.show()
        self.say(f"Approve RV{self.number}")
        self.answer()
        self.say(f"Revoke RV{self.number}")
        self.assertRaises(answer.Refused, self.claim)
        self.assertIn("1 unused", self.answer())

    def test_expired_partial_and_foreign_ids(self):
        self.show()
        self.say(f"Approve RV{self.number} RS{self.rows[0]}")
        self.answer()
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT state FROM reviews").fetchone()[0], "partially approved")
            self.assertEqual(list(json.loads(db.execute("SELECT items FROM approvals").fetchone()[0])), [str(self.rows[0])])
            db.execute("UPDATE approvals SET expires = 1")
        self.assertRaises(answer.Refused, self.claim)
        self.say(f"Approve RV{self.number} RS999")
        self.assertRaises(answer.Refused, self.answer)

    def test_worker_and_other_session_cannot_answer(self):
        self.show()
        self.say(f"Approve RV{self.number}")
        self.assertRaises(answer.Refused, self.answer, store.Actor("lead-1", agent="sub"))
        self.assertRaises(answer.Refused, self.answer, store.Actor("lead-2"))

    def test_concurrent_claims_have_one_winner(self):
        self.show()
        self.say(f"Approve RV{self.number}")
        self.answer()
        results = []

        def go():
            try:
                results.append(bool(self.claim()))
            except (answer.Refused, sqlite3.OperationalError):
                results.append(False)
        threads = [threading.Thread(target=go) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sum(results), 1)

    def test_claimed_resource_cannot_be_taken_into_use(self):
        self.show()
        self.say(f"Approve RV{self.number}")
        self.answer()
        self.claim()
        with self.assertRaises(store.Claimed), store.connect() as db:
            store.note_use(db, store.Actor("lead-2"), "path", str(self.root / "a"))

    def test_keep_and_defer_are_stored_apart(self):
        self.show()
        self.say(f"Keep RV{self.number} RS{self.rows[0]}")
        self.answer()
        self.say(f"Defer RV{self.number} RS{self.rows[1]}")
        self.answer()
        with store.connect() as db:
            self.assertEqual([r[0] for r in db.execute("SELECT decision FROM resources ORDER BY id")], ["keep", "deferred"])


if __name__ == "__main__":
    unittest.main()
