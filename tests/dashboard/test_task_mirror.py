"""Built-in task mirroring, clear handoffs, and completion evidence."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests.dashboard import test_task_evidence as evidence_tests

LIB = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts/lib"
sys.path.insert(0, str(LIB))
SPEC = importlib.util.spec_from_file_location("task_mirror", LIB / "task_mirror.py")
mirror = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mirror)


class TaskMirrorTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="fsa-mirror-")
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)
        self.env = mock.patch.dict(os.environ, {"FSA_TASKS_DIR": str(self.base / "state"),
                                               "CLAUDE_PID": str(os.getpid())})
        self.env.start()
        self.addCleanup(self.env.stop)

    def record(self, name, response, inputs=None, session="old"):
        return mirror.record(dict(session_id=session, tool_name=name,
                                  tool_response=response, tool_input=inputs or {}))

    def create(self, task_id="1", subject="D1: deliverable"):
        self.record("TaskCreate", {"task": dict(id=task_id, subject=subject, description="details")})

    def update(self, fields, inputs, **response):
        return self.record("TaskUpdate", dict(success=True, taskId="1", updatedFields=fields,
                                               **response), dict(taskId="1", **inputs))

    def test_create_update_list_and_delete(self):
        self.create()
        self.update(["status", "subject", "description", "addBlockedBy"],
                    dict(subject="renamed", description="new", addBlockedBy=["2"]),
                    statusChange={"from": "pending", "to": "in_progress"})
        task = mirror.load("old")["tasks"][0]
        self.assertEqual(task, dict(id="1", subject="renamed", description="new",
                                    status="in_progress", blockedBy=["2"]))
        self.record("TaskList", {"tasks": [dict(id="1", subject="listed", status="completed",
                                                blockedBy=[])]})
        task = mirror.load("old")["tasks"][0]
        self.assertEqual(task["description"], "new")
        self.assertEqual(task["status"], "completed")
        self.update([], {"status": "deleted"})
        self.assertEqual(mirror.load("old")["tasks"], [])

    def test_repeated_list_is_unchanged_including_order(self):
        self.create("2")
        self.create("1")
        before = mirror.load("old")
        listed = [{key: value for key, value in task.items() if key != "description"}
                  for task in reversed(before["tasks"])]
        self.record("TaskList", {"tasks": listed})
        self.assertEqual(mirror.load("old"), before)

    def test_malformed_and_unsuccessful_results_do_not_write(self):
        self.create()
        before = mirror.load("old")
        cases = [("TaskCreate", {}, {}), ("TaskCreate", {"success": False, "task": {}}, {}),
                 ("TaskUpdate", {"success": False}, {"taskId": "1"}),
                 ("TaskUpdate", {"success": True, "taskId": "1", "updatedFields": ["status"]}, {}),
                 ("TaskList", {"tasks": [None]}, {}),
                 ("TaskList", {"tasks": [dict(id="2", subject="x", status="bad")]}, {})]
        for name, response, inputs in cases:
            with self.subTest(name=name, response=response):
                self.record(name, response, inputs)
                self.assertEqual(mirror.load("old"), before)
        self.record("TaskCreate", {"task": {"id": "1", "subject": "x"}}, session="../escape")
        self.assertEqual(mirror.load("../escape"), {})

    def test_task_limit(self):
        self.create()
        before = mirror.load("old")
        self.record("TaskList", {"tasks": [dict(id=str(i), subject="x", status="pending", blockedBy=[])
                                           for i in range(201)]})
        self.assertEqual(mirror.load("old"), before)

    def test_as_ledger(self):
        self.assertEqual(mirror.as_ledger("missing"), {})
        self.create()
        self.create("2", "blocker")
        self.update(["addBlockedBy"], {"addBlockedBy": ["2"]})
        ledger = mirror.as_ledger("old")
        self.assertEqual(ledger["format"], "builtin")
        self.assertNotIn("file", ledger)
        self.assertEqual(ledger["items"][0]["note"], "Blocked by: 2")
        self.update(["status"], {}, statusChange={"to": "completed"})
        ledger = mirror.as_ledger("old")
        self.assertEqual((ledger["total"], ledger["completed"], ledger["active"]), (2, 1, 0))
        self.assertEqual(ledger["counts"]["done"], 1)
        self.assertEqual(ledger["items"][0]["status"], "done")

    def test_beside_a_ledger_only(self):
        self.create()
        self.assertEqual(mirror.beside("old", {"format": "v2", "items": []})["items"][0]["title"], "D1: deliverable")
        self.assertEqual(mirror.beside("old", {"error": "unreadable"})["total"], 1)
        self.assertEqual(mirror.beside("old", mirror.as_ledger("old")), {})
        self.assertEqual(mirror.beside("missing", {"format": "v2"}), {})

    def test_clear_copies_once_without_stdout(self):
        self.create()
        output = io.StringIO()
        with mock.patch.object(mirror.task_lifecycle, "_own_identity", return_value=(123, 456)):
            with contextlib.redirect_stdout(output):
                mirror.session_end(dict(session_id="old", reason="clear"))
                mirror.session_start(dict(session_id="new", source="clear"))
                mirror.session_start(dict(session_id="third", source="clear"))
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(mirror.load("new")["tasks"], mirror.load("old")["tasks"])
        self.assertEqual(mirror.load("new")["session_id"], "new")
        self.assertEqual(mirror.load("third"), {})

    def test_clear_ineligible_handoffs(self):
        self.create()
        with mock.patch.object(mirror.task_lifecycle, "_own_identity", return_value=(123, 456)):
            mirror.session_end(dict(session_id="old", reason="logout"))
            mirror.session_start(dict(session_id="new", source="clear"))
            self.assertEqual(mirror.load("new"), {})
            mirror.session_end(dict(session_id="missing", reason="clear"))
            self.assertFalse(mirror._handoff().exists())
            mirror.session_end(dict(session_id="old", reason="clear"))
            path = mirror._handoff()
            os.utime(path, (time.time() - 301, time.time() - 301))
            mirror.session_start(dict(session_id="new", source="clear"))
            self.assertEqual(mirror.load("new"), {})
            mirror.session_end(dict(session_id="old", reason="clear"))
            mirror.session_start(dict(session_id="new", source="startup"))
            self.assertEqual(mirror.load("new"), {})
        with mock.patch.object(mirror.task_lifecycle, "_own_identity", return_value=None):
            mirror.session_end(dict(session_id="old", reason="clear"))
            mirror.session_start(dict(session_id="new", source="clear"))
            self.assertEqual(mirror.load("new"), {})

    def gate(self, subject="D1: deliverable", report=None, specs=None, version="v2", parent=""):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(mirror.task_lifecycle, "_bound_ledger",
                                              return_value=(self.base, self.base / "TASKS.md")))
        stack.enter_context(mock.patch.object(mirror.task_tracking, "_read", return_value="ledger"))
        stack.enter_context(mock.patch.object(mirror.task_tracking, "_format", return_value=(version, 8)))
        stack.enter_context(mock.patch.object(mirror.task_tracking, "_parse",
                                              return_value=([dict(id="D1", parent=parent)], 0, 0)))
        stack.enter_context(mock.patch.object(mirror.task_evidence, "load_block",
                                              return_value={"deliverables": {"D1": {}} if specs is None else specs}))
        build = stack.enter_context(mock.patch.object(mirror.task_evidence, "build_report",
                                                      return_value=report or dict(ok=False, blocking=["C1: missing"])))
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            result = mirror.completed(dict(session_id="old", task_subject=subject))
        stack.close()
        return result, error.getvalue(), build

    def test_completed_blocks_and_passes(self):
        result, error, build = self.gate()
        self.assertEqual(result, 2)
        self.assertIn("D1: C1: missing", error)
        build.assert_called_once()
        self.assertEqual(self.gate(subject="D1 work", report=dict(ok=True))[0], 0)
        self.assertEqual(self.gate(report=dict(ok=False, blocking=["deliverable_state failed"]))[0], 2)

    def test_completed_with_real_accepted_spec(self):
        fixture = evidence_tests.TaskEvidenceTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.accept("D1", fixture.basic_spec())
        payload = dict(session_id="ev-session", task_subject="D1: Deliverable")
        with contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(mirror.completed(payload), 2)
        self.assertIn("D1:", error.getvalue())
        fixture.run_check("D1", "C1")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mirror.completed(payload), 0)

    def test_completed_skips_unrelated_steps_legacy_and_no_spec(self):
        for options in (dict(subject="D10: other"), dict(subject="work D1: other"),
                        dict(parent="P1"), dict(version="legacy"), dict(specs={})):
            with self.subTest(options=options):
                result, error, build = self.gate(**options)
                self.assertEqual((result, error), (0, ""))
                build.assert_not_called()
        with mock.patch.object(mirror.task_lifecycle, "_bound_ledger", return_value=None):
            self.assertEqual(mirror.completed(dict(session_id="old", task_subject="D1: task")), 0)
        with mock.patch.object(mirror.task_lifecycle, "_bound_ledger", side_effect=RuntimeError("broken")):
            with contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(mirror.completed(dict(session_id="old")), 0)
            self.assertIn("broken", error.getvalue())

    def test_isolated_cli_commands_and_invalid_json(self):
        for command in ("record", "session-end", "session-start", "completed"):
            for payload in ("{", "{}", "null"):
                with self.subTest(command=command, payload=payload):
                    result = subprocess.run([sys.executable, "-I", str(LIB / "task_mirror.py"), command],
                                            input=payload, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, "")
        payload = dict(session_id="cli", tool_name="TaskCreate",
                       tool_response={"task": dict(id="1", subject="CLI task")})
        result = subprocess.run([sys.executable, "-I", str(LIB / "task_mirror.py"), "record"],
                                input=json.dumps(payload), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(mirror.load("cli")["tasks"][0]["subject"], "CLI task")


if __name__ == "__main__":
    unittest.main()
