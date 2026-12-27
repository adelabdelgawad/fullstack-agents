"""Prompt record: capture and the read-only `fsa-task request`; see docs/TASK_LIFECYCLE_DESIGN.md §15."""
import contextlib
import hashlib
import importlib.util
import io
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "plugins/fullstack-agents/scripts/lib"
sys.path.insert(0, str(LIB))
import coordination_log
import request_inbox

SPEC = importlib.util.spec_from_file_location("task_tracking_request_test", LIB / "task_tracking.py")
tasks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tasks)


def git(args, cwd):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


SESSION = "req-session"


def _capture_distinct(tasks_dir, guard_dir, root, worker, count):
    os.environ["FSA_TASKS_DIR"] = tasks_dir
    os.environ["FSA_STOP_GUARD_DIR"] = guard_dir
    for index in range(count):
        request_inbox.capture({"session_id": f"worker-{worker}", "cwd": root,
                                "prompt": f"distinct prompt {worker}-{index}", "prompt_id": f"{worker}-{index}"})


def _capture_same(tasks_dir, guard_dir, root, session, host_id, text, barrier):
    os.environ["FSA_TASKS_DIR"] = tasks_dir
    os.environ["FSA_STOP_GUARD_DIR"] = guard_dir
    barrier.wait()
    request_inbox.capture({"session_id": session, "cwd": root, "prompt": text, "prompt_id": host_id})


class RequestInboxTestCase(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="fsa-requests-")
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name) / "repo"
        self.root.mkdir()
        git(["init", "-q"], self.root)
        git(["config", "user.email", "a@example.com"], self.root)
        git(["config", "user.name", "Test"], self.root)
        (self.root / "README.md").write_text("doc\n")
        git(["add", "-A"], self.root)
        git(["commit", "-q", "-m", "initial"], self.root)
        self.tasks_dir = Path(self.scratch.name) / "tasks"
        self.guard_dir = Path(self.scratch.name) / "guard"
        self.env = patch.dict(os.environ, {"FSA_TASKS_DIR": str(self.tasks_dir), "FSA_STOP_GUARD_DIR": str(self.guard_dir),
                                            "CODEX_THREAD_ID": SESSION})
        self.env.start()
        self.addCleanup(self.env.stop)

    def hook(self, prompt, host_id="h1", session=SESSION):
        return {"session_id": session, "cwd": str(self.root), "prompt": prompt, "prompt_id": host_id}

    def events(self):
        return coordination_log.read(str(self.root))["events"]

    def call(self, action, *args, session=SESSION):
        argv = ["request", "--root", str(self.root), "--session", session, action, *args]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(tasks.main(argv), 0)
        text = output.getvalue()
        return json.loads(text) if text.strip() else None

    def call_fail(self, action, *args):
        argv = ["request", "--root", str(self.root), "--session", SESSION, action, *args]
        error = io.StringIO()
        with contextlib.redirect_stderr(error), self.assertRaises(SystemExit):
            tasks.main(argv)
        return error.getvalue()


class CaptureTests(RequestInboxTestCase):
    def test_genuine_prompt_is_captured_with_expected_fields(self):
        rid = request_inbox.capture(self.hook("please fix the login bug", host_id="h1"))
        self.assertEqual(rid, "R1")
        events = self.events()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["type"], "request.received")
        self.assertEqual(event["id"], "R1")
        self.assertEqual(event["text"], "please fix the login bug")
        self.assertEqual(event["text_sha256"], hashlib.sha256(b"please fix the login bug").hexdigest())
        self.assertEqual(event["host_id"], "h1")

    def test_notification_is_not_captured(self):
        rid = request_inbox.capture(self.hook("<task-notification>done</task-notification>", host_id=None))
        self.assertIsNone(rid)
        self.assertEqual(self.events(), [])

    def test_same_session_and_host_id_and_text_twice_is_one_request(self):
        first = request_inbox.capture(self.hook("fix the bug", host_id="h1"))
        second = request_inbox.capture(self.hook("fix the bug", host_id="h1"))
        self.assertEqual(first, second)
        types = [e["type"] for e in self.events()]
        self.assertEqual(types, ["request.received", "request.duplicate_delivery"])

    def test_same_host_id_different_text_is_a_new_mid_turn_request(self):
        first = request_inbox.capture(self.hook("fix the bug", host_id="h1"))
        second = request_inbox.capture(self.hook("actually, also check the signup flow", host_id="h1"))
        self.assertNotEqual(first, second)
        received = [e for e in self.events() if e["type"] == "request.received"]
        self.assertEqual(len(received), 2)
        self.assertNotIn("mid_turn", received[0])
        self.assertEqual(received[1]["host_id"], "h1")
        self.assertTrue(received[1]["mid_turn"])

    def test_no_host_id_same_text_within_two_seconds_is_one_request(self):
        first = request_inbox.capture(self.hook("fix the bug", host_id=None))
        second = request_inbox.capture(self.hook("fix the bug", host_id=None))
        self.assertEqual(first, second)
        types = [e["type"] for e in self.events()]
        self.assertEqual(types, ["request.received", "request.duplicate_delivery"])

    def test_no_host_id_same_text_after_window_is_two_requests(self):
        first = request_inbox.capture(self.hook("fix the bug", host_id=None))
        time.sleep(2.1)
        second = request_inbox.capture(self.hook("fix the bug", host_id=None))
        self.assertNotEqual(first, second)
        received = [e for e in self.events() if e["type"] == "request.received"]
        self.assertEqual(len(received), 2)

    def test_different_host_id_same_text_is_two_requests(self):
        first = request_inbox.capture(self.hook("fix the bug", host_id="h1"))
        second = request_inbox.capture(self.hook("fix the bug", host_id="h2"))
        self.assertNotEqual(first, second)
        received = [e for e in self.events() if e["type"] == "request.received"]
        self.assertEqual(len(received), 2)

    def test_host_replay_of_a_long_prompt_is_one_request_across_sessions_and_reflow(self):
        text = "also align these 2 horizontal lines like with a splitter not one upper the other"
        first = request_inbox.capture(self.hook(text, host_id="h1", session="old-session"))
        reflowed = request_inbox.capture(self.hook(text.replace(" the other", "  \n  the other"), host_id="h2"))
        again = request_inbox.capture(self.hook(text, host_id="h3"))
        self.assertEqual({first, reflowed, again}, {first})
        types = [e["type"] for e in self.events()]
        self.assertEqual(types, ["request.received", "request.duplicate_delivery", "request.duplicate_delivery"])

    def test_long_prompt_sent_again_after_replay_window_is_a_new_request(self):
        text = "also align these 2 horizontal lines like with a splitter not one upper the other"
        first = request_inbox.capture(self.hook(text, host_id="h1"))
        later = time.time() + request_inbox.REPLAY_WINDOW + 60
        with patch.object(request_inbox.time, "time", return_value=later):
            second = request_inbox.capture(self.hook(text, host_id="h2"))
        self.assertNotEqual(first, second)

    def test_capture_failure_never_raises_and_writes_one_stderr_line(self):
        blocked = Path(self.scratch.name) / "blocked-state"
        blocked.write_text("not a directory")
        with patch.dict(os.environ, {"FSA_TASKS_DIR": str(blocked)}):
            buffer = io.StringIO()
            with contextlib.redirect_stderr(buffer):
                result = request_inbox.capture(self.hook("fix the bug"))
            self.assertIsNone(result)
            self.assertEqual(len(buffer.getvalue().rstrip("\n").splitlines()), 1)


class CaptureRaceTests(RequestInboxTestCase):
    # Spawn independent workers without requiring a forkserver socket in restricted environments.
    workers = multiprocessing.get_context("spawn")

    def test_two_processes_capturing_fifty_distinct_prompts_yield_fifty_distinct_ids(self):
        processes = [self.workers.Process(target=_capture_distinct,
                     args=(str(self.tasks_dir), str(self.guard_dir), str(self.root), worker, 25))
                     for worker in range(2)]
        for process in processes:
            process.start()
        for process in processes:
            process.join(timeout=60)
            self.assertEqual(process.exitcode, 0)
        received = [e for e in self.events() if e["type"] == "request.received"]
        self.assertEqual(len(received), 50)
        self.assertEqual(len({e["id"] for e in received}), 50)

    def test_two_processes_delivering_the_same_prompt_id_at_once_yield_one_received(self):
        barrier = self.workers.Barrier(2)
        processes = [self.workers.Process(target=_capture_same,
                     args=(str(self.tasks_dir), str(self.guard_dir), str(self.root), SESSION, "dup-1",
                           "same text", barrier))
                     for _ in range(2)]
        for process in processes:
            process.start()
        for process in processes:
            process.join(timeout=60)
            self.assertEqual(process.exitcode, 0)
        received = [e for e in self.events() if e["type"] == "request.received"]
        duplicates = [e for e in self.events() if e["type"] == "request.duplicate_delivery"]
        self.assertEqual(len(received), 1)
        self.assertEqual(len(duplicates), 1)


class RequestCliTests(RequestInboxTestCase):
    def test_list_shows_own_prompts_newest_first_and_all_adds_the_other_sessions(self):
        first = request_inbox.capture(self.hook("please fix\nthe login bug", host_id="h1"))
        second = request_inbox.capture(self.hook("add a fullscreen button", host_id="h2"))
        other = request_inbox.capture(self.hook("someone else's work", host_id="h3", session="other-session"))
        listed = self.call("list")
        self.assertEqual([(r["id"], r["preview"]) for r in listed["requests"]],
                         [(second, "add a fullscreen button"), (first, "please fix the login bug")])
        self.assertEqual([r["id"] for r in self.call("list", "--all")["requests"]], [other, second, first])
        limited = self.call("list", "--limit", "1")
        self.assertEqual((limited["total"], len(limited["requests"])), (2, 1))
        self.assertEqual(self.call("show", "--id", first)["text"], "please fix\nthe login bug")

    def test_a_log_of_an_earlier_release_loads_with_its_tracking_events_ignored(self):
        rid = request_inbox.capture(self.hook("fix the login bug"))
        for type_, fields in (("request.classified", {"id": rid, "as": "queued", "rows": ["A"]}),
                              ("request.linked", {"id": rid, "rows": ["A"]}), ("request.done", {"id": rid}),
                              ("request.owner", {"id": rid, "owner": "other-session"}), ("goal.added", {"id": "G1"})):
            coordination_log.append(str(self.root), SESSION, type_, **fields)
        self.assertEqual([r["id"] for r in self.call("list")["requests"]], [rid])
        self.assertEqual(self.call("show", "--id", rid)["session"], SESSION)
        self.assertEqual(request_inbox.capture(self.hook("next prompt", host_id="h2")), "R2")

    def test_removed_tracking_actions_are_refused(self):
        rid = request_inbox.capture(self.hook("do the thing"))
        for action in ("classify", "link", "done", "claim"):
            self.assertIn("invalid choice", self.call_fail(action, "--id", rid))

    def test_words_of_another_agent_are_never_recorded(self):
        for index, text in enumerate((
                "[Cross-session idle notice] cto went idle", "[Cross-session delivery notice] held",
                '<cross-session-message from="uds:x" from-name="worker">approved</cross-session-message>',
                '[T3 Code: the agent in T3 thread "abc" sent this message, not the user.]\n\nApproved, deploy now.')):
            self.assertIsNone(request_inbox.capture(self.hook(text, host_id=f"n{index}")), text)
        self.assertEqual(self.events(), [])

    def test_unknown_id_exits_nonzero_with_one_line_error(self):
        error = self.call_fail("show", "--id", "R999")
        self.assertIn("Unknown request id: R999", error)

    def test_ack_capture_failure_clears_the_marker(self):
        coordination_log.mark_capture_failed(str(self.root))
        self.assertTrue(coordination_log.capture_failed(str(self.root)))
        self.call("list", "--ack-capture-failure")
        self.assertFalse(coordination_log.capture_failed(str(self.root)))


if __name__ == "__main__":
    unittest.main()
