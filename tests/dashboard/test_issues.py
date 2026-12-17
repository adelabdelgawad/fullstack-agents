"""Queued prompt lifecycle, ownership and turn holds in isolated state."""
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts/lib"))
import coordination_log
import request_inbox
import stop_guard
import task_mirror
import task_tracking


class IssuesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="fsa-issues-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        env = patch.dict(os.environ, {"FSA_TASKS_DIR": str(self.root / "state"),
                                     "FSA_STOP_GUARD_DIR": str(self.root / "guard"),
                                     "FSA_STOP_GUARD": "on"})
        env.start()
        self.addCleanup(env.stop)
        coordination_log.append(self.root, "old", "request.received", id="R1", text="user prompt")
        coordination_log.append(self.root, "old", "request.classified", **{"id": "R1", "as": "queued"})

    def args(self, **kwargs):
        return SimpleNamespace(id="R1", session="old", **kwargs)

    def hold(self, message="Finished.", engine="claude"):
        with patch.object(stop_guard, "load_tasks", return_value=None), patch.object(
                stop_guard, "_mirror_ledger", return_value={}):
            return stop_guard.decide("old", str(self.root), message, engine)

    def test_legacy_model_and_classification_validation(self):
        issue = request_inbox.issues(self.root)[0]
        self.assertEqual((issue["owner"], issue["received_session"], issue["status"], issue["understanding"]),
                         ("old", "old", "open", ""))
        with self.assertRaisesRegex(ValueError, "state your understanding"):
            request_inbox.cmd_classify(self.args(as_class="queued", rows=None, note="  "), self.root)
        request_inbox.cmd_link(self.args(rows="A"), self.root)
        self.assertEqual(request_inbox.issues(self.root)[0]["status"], "in_progress")

    def test_commands_and_idempotent_transfer(self):
        request_inbox.cmd_start(self.args(), self.root)
        request_inbox.transfer_issues(self.root, "old", "new")
        request_inbox.transfer_issues(self.root, "old", "new")
        request_inbox.cmd_claim(self.args(to=None), self.root)
        owners = [e for e in coordination_log.read(self.root)["events"] if e["type"] == "request.owner"]
        self.assertEqual([(e["from"], e["to"]) for e in owners], [("old", "new"), ("new", "old")])
        request_inbox.cmd_done(self.args(dropped=True, reason="cancelled"), self.root)
        self.assertEqual(request_inbox.issues(self.root)[0]["status"], "dropped")
        self.assertTrue(request_inbox.issues(self.root)[0]["done_at"])
        with self.assertRaises(ValueError):
            request_inbox.cmd_start(self.args(), self.root)

    def test_list_filter_and_nonissues(self):
        args = self.args(issues=True, issue_session=None, all=False)
        self.assertEqual(request_inbox.cmd_list(args, self.root)["issues"][0]["understanding"],
                         "(no understanding recorded)")
        args.issue_session = "someone-else"
        self.assertEqual(request_inbox.cmd_list(args, self.root), {"issues": []})
        coordination_log.append(self.root, "old", "request.classified", **{"id": "R1", "as": "correction"})
        self.assertEqual(request_inbox.issues(self.root), [])

    def test_stop_cap_releases_and_rearm(self):
        self.assertIsNone(self.hold("Continue?"))
        self.assertIsNone(self.hold("Waiting on: you - a decision"))
        self.assertIsNone(self.hold("Paused: user instruction"))
        for _ in range(stop_guard.MAX_BLOCKS):
            self.assertIn("(no understanding recorded)", self.hold())
        self.assertIsNone(self.hold())
        stop_guard.record_prompt({"session_id": "old", "cwd": str(self.root), "prompt": "continue"})
        rid = request_inbox.oldest_unclassified(self.root, "old")
        request_inbox.cmd_classify(SimpleNamespace(id=rid, session="old", as_class="other", rows=None, note=""), self.root)
        self.assertIn("start issue R1", self.hold())
        request_inbox.cmd_start(self.args(), self.root)
        self.assertIn("finish issue R1", self.hold())
        with patch.dict(os.environ, {"FSA_STOP_GUARD": "off"}):
            self.assertIsNone(self.hold())

    def test_open_ledger_or_mirror_prevents_issue_hold(self):
        for source in ("load_tasks", "_mirror_ledger"):
            with patch.object(stop_guard, "load_tasks", return_value=None), patch.object(
                    stop_guard, "_mirror_ledger", return_value={}), patch.object(
                    stop_guard, source, return_value={"items": [{"id": "A", "status": "pending"}]}):
                self.assertNotIn("issue R1", stop_guard.decide("old", str(self.root), "done", "claude"))

    def test_clear_without_mirror_transfers_issues(self):
        with patch.object(task_mirror.task_lifecycle, "_own_identity", return_value=(1, 2)):
            task_mirror.session_end({"session_id": "old", "reason": "clear", "cwd": str(self.root)})
            task_mirror.session_start({"session_id": "new", "source": "clear", "cwd": str(self.root)})
        self.assertEqual(request_inbox.issues(self.root)[0]["owner"], "new")

    def test_clear_with_only_an_unclassified_request_transfers_it(self):
        root = self.root / "request-only"
        root.mkdir()
        coordination_log.append(root, "old", "request.received", id="R1", text="user prompt")
        with patch.object(task_mirror.task_lifecycle, "_own_identity", return_value=(1, 2)):
            task_mirror.session_end({"session_id": "old", "reason": "clear", "cwd": str(root)})
            task_mirror.session_start({"session_id": "new", "source": "clear", "cwd": str(root)})
        self.assertEqual(request_inbox.oldest_unclassified(root, "new"), "R1")
        self.assertIsNone(request_inbox.oldest_unclassified(root, "old"))

    def test_list_session_does_not_replace_calling_session(self):
        args = task_tracking._parser().parse_args(["request", "--root", str(self.root), "--session", "caller",
                                                   "list", "--issues", "--session", "owner"])
        self.assertEqual((args.session, args.issue_session), ("caller", "owner"))
