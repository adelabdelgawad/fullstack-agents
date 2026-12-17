"""Durable request inbox: capture, `fsa-task request`, and the stop guard's unclassified hold; see docs/TASK_LIFECYCLE_DESIGN.md §15."""
import argparse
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
import cto_delivery
import cto_route
import cto_session
import request_inbox
import stop_guard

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
    def engines(self):
        source = REPO / "plugins/fullstack-agents-codex/scripts/request_inbox.py"
        spec = importlib.util.spec_from_file_location("codex_inbox", source)
        codex = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(codex)
        return (("claude", request_inbox), ("codex", codex))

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


class PaneRelayTests(RequestInboxTestCase):
    def setUp(self):
        super().setUp()
        self.cto = str(self.root.parent / "cto")
        os.environ["FSA_CTO_DIR"] = self.cto
        cto_session.prepare_folder()
        self.words = "Yes use staging for this change"
        self.rid = request_inbox.capture(dict(self.hook(self.words), cwd=self.cto))
        message = cto_route.relay_message(self.rid, "decision", blocker="B53", note="staging only")
        self.prompt = cto_delivery.prepare(self.rid, SESSION, message, pane="w:p", blocker="B53", via="pane")

    def receive(self, prompt, **kwargs):
        rid = request_inbox.capture(self.hook(prompt, **kwargs))
        return request_inbox._fold(self.events())[rid]

    def test_peer_wrapped_relay_never_counts(self):
        entry = self.receive(f"<cross-session-message>{self.prompt}</cross-session-message>")
        self.assertTrue(entry["origin_verified"])
        self.assertFalse(entry["relay_user_word"])

    def test_altered_words_refused_even_with_original_in_trailer(self):
        entry = self.receive(self.prompt.replace(self.words, "No") + " " + self.words)
        self.assertTrue(entry["origin_verified"])
        self.assertFalse(entry["relay_user_word"])

    def test_substring_is_not_equality(self):
        entry = self.receive(self.prompt.replace(self.words, self.words + " and production"))
        self.assertTrue(entry["origin_verified"])
        self.assertFalse(entry["relay_user_word"])

    def test_other_session_token_refused(self):
        self.assertFalse(self.receive(self.prompt, session="other")["relay_user_word"])

    def test_token_cannot_bind_another_request_with_its_own_words(self):
        rid = request_inbox.capture(dict(self.hook("Other answer", "h2"), cwd=self.cto))
        entry = self.receive(self.prompt.replace(self.rid, rid).replace(self.words, "Other answer"))
        self.assertTrue(entry["origin_verified"])
        self.assertFalse(entry["relay_user_word"])

    def test_replay_is_not_verified_twice(self):
        self.assertTrue(self.receive(self.prompt)["relay_user_word"])
        self.assertFalse(self.receive(self.prompt, host_id="h2")["relay_user_word"])

    def test_logged_blocker_and_time_win_over_pasted_prompt(self):
        prompt = self.prompt.replace("B53", "B54").replace("use staging", "use   staging")
        entry = self.receive(f'<pasted_content id="1">{prompt}</pasted_content id="1">')
        self.assertTrue(entry["relay_user_word"])
        self.assertEqual("B53", entry["relay_blocker"])
        self.assertEqual(cto_route.cto_requests()[self.rid]["at"], entry["relay_answer_at"])

    def test_over_cap_prompt_cannot_supply_evidence(self):
        self.assertFalse(self.receive(self.prompt + " " * request_inbox.CAP_BYTES)["relay_user_word"])

    def test_truncated_cto_answer_cannot_be_shortened_by_normalizing_spaces(self):
        text = "Use staging" + " " * request_inbox.CAP_BYTES + "only after review"
        rid = request_inbox.capture(dict(self.hook(text, "h2"), cwd=self.cto))
        message = cto_route.relay_message(rid, "decision", blocker="B53")
        prompt = cto_delivery.prepare(rid, SESSION, message, pane="w:p", blocker="B53", via="pane")
        entry = self.receive(prompt.replace(cto_route.request_text(rid), "Use staging"))
        self.assertTrue(entry["origin_verified"])
        self.assertFalse(entry["relay_user_word"])

    def test_legacy_cto_answer_at_byte_cap_is_not_verified(self):
        answers = cto_route.cto_requests()
        answer = answers[self.rid]
        answer.pop("truncated", None)
        answer["text"] = self.words.ljust(request_inbox.CAP_BYTES)
        with patch.object(cto_route, "cto_requests", return_value=answers):
            entry = self.receive(self.prompt)
        self.assertTrue(entry["origin_verified"])
        self.assertFalse(entry["relay_user_word"])

    def test_peer_marker_inside_valid_prompt_refuses_evidence(self):
        self.assertFalse(self.receive(self.prompt + "\n<cross-session-message>")["relay_user_word"])

    def test_changing_blocker_or_transport_rotates_token(self):
        message = cto_route.relay_message(self.rid, "decision", blocker="B54")
        other = cto_delivery.prepare(self.rid, SESSION, message, pane="w:p", blocker="B54", via="pane")
        self.assertNotEqual(self.prompt.split("]")[0], other.split("]")[0])
        ordinary = cto_delivery.prepare(self.rid, SESSION, message, pane="w:p", blocker="B54")
        self.assertNotEqual(other.split("]")[0], ordinary.split("]")[0])
        self.assertFalse(self.receive(other)["relay_user_word"])
        self.assertFalse(self.receive(ordinary, host_id="h2")["relay_user_word"])


class CaptureTests(RequestInboxTestCase):
    def test_answer_is_one_unclassified_request_only_in_cto_folder(self):
        hook = dict(self.hook(""), tool_use_id="tool1", tool_response={"answers": {"Proceed?": "Yes"}})
        with patch.dict(os.environ, FSA_CTO_DIR=str(self.root.parent / "elsewhere")):
            self.assertIsNone(request_inbox.capture_answer(hook))
            self.assertEqual([], self.events())
        with patch.dict(os.environ, FSA_CTO_DIR=str(self.root)):
            rid = request_inbox.capture_answer(hook)
            self.assertEqual(rid, request_inbox.capture_answer(hook))
        received, duplicate = self.events()
        self.assertEqual("request.received", received["type"])
        self.assertEqual("answer:tool1", received["host_id"])
        self.assertEqual("Answer to the CTO's question:\nQ: Proceed?\nA: Yes", received["text"])
        self.assertEqual("request.duplicate_delivery", duplicate["type"])
        self.assertEqual("unclassified", request_inbox._fold([received])[rid]["class"])

    def test_identical_answers_to_separate_tool_calls_are_distinct_requests(self):
        hook = dict(self.hook(""), tool_use_id="tool1", tool_response={"answers": {"Proceed?": "Yes"}})
        with patch.dict(os.environ, FSA_CTO_DIR=str(self.root)):
            request_inbox.capture_answer(hook)
            request_inbox.capture_answer(dict(hook, tool_use_id="tool2"))
        first, second = self.events()
        self.assertEqual("request.received", first["type"])
        self.assertEqual("request.received", second["type"])
        self.assertNotEqual(first["id"], second["id"])

    def test_multiselect_answer_joins_choices_and_skips_empty_answers(self):
        answers = {"Choose?": ["A", "B"], "Anything else?": [], "Other?": False}
        hook = dict(self.hook(""), tool_use_id="tool1", tool_response={"answers": answers})
        with patch.dict(os.environ, FSA_CTO_DIR=str(self.root)):
            request_inbox.capture_answer(hook)
        received, = self.events()
        self.assertEqual("Answer to the CTO's question:\nQ: Choose?\nA: A, B", received["text"])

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
        self.assertIsNone(event["origin"])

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


class RequestOwnershipTests(RequestInboxTestCase):
    def test_handover_leaves_third_session_cto_delivery_private(self):
        owner = "worker-B"
        rid = request_inbox.capture(self.hook("[delivery abc] cto:R214 Investigate the build", session=owner))
        request_inbox.transfer_issues(str(self.root), "worker-A", SESSION)
        self.assertEqual(owner, request_inbox._fold(self.events())[rid]["owner"])
        self.assertEqual([], self.call("list")["requests"])
        for action, args in (("classify", ["--as", "answer"]), ("done", [])):
            self.assertIn(f"belongs to session {owner}", self.call_fail(action, "--id", rid, *args))

    def test_session_visibility_and_mutations_in_both_plugins(self):
        root = str(self.root)
        for engine, inbox in self.engines():
            with self.subTest(engine=engine):
                owner = f"{engine}-A"
                rid = inbox.capture(self.hook(f"Investigate the {engine} build", engine, owner))
                args = argparse.Namespace(session=f"{engine}-B", all=False, open_only=False,
                                          issues=False, limit=20)
                self.assertEqual([], inbox.cmd_list(args, root)["requests"])
                args.all = True
                listed = {row["id"]: row for row in inbox.cmd_list(args, root)["requests"]}
                self.assertEqual(owner, listed[rid]["session"])

                for command, fields in (
                    (inbox.cmd_classify, dict(as_class="answer", rows="", note="")),
                    (inbox.cmd_link, dict(rows="A")),
                    (inbox.cmd_done, dict(dropped=False, reason="")),
                ):
                    action = argparse.Namespace(id=rid, session=args.session, any_session=False, **fields)
                    with self.assertRaisesRegex(ValueError, "belongs to session"):
                        command(action, root)
                    action.any_session = True
                    self.assertEqual(rid, command(action, root)["id"])

    def test_transfer_moves_unclassified_request_in_both_plugins(self):
        root = str(self.root)
        for engine, inbox in self.engines():
            with self.subTest(engine=engine):
                owner, successor = f"{engine}-A", f"{engine}-C"
                rid = inbox.capture(self.hook(f"Investigate the {engine} build", engine, owner))
                self.assertIsNotNone(rid)
                self.assertEqual(rid, inbox.oldest_unclassified(root, owner))
                inbox.transfer_issues(root, owner, successor)
                self.assertEqual(rid, inbox.oldest_unclassified(root, successor))
                self.assertIsNone(inbox.oldest_unclassified(root, owner))

    def test_spawn_request_is_private_by_default(self):
        owner = "b3119ea1-owner"
        rid = request_inbox.capture(self.hook("[delivery abc] cto:R214 Investigate the build", session=owner))
        self.assertIsNone(request_inbox.oldest_unclassified(str(self.root), SESSION))
        self.assertIsNone(stop_guard.decide(SESSION, str(self.root), "", "claude"))
        self.assertEqual([], self.call("list")["requests"])
        self.assertEqual([], self.call("list", "--open")["requests"])
        self.assertEqual(rid, self.call("list", session=owner)["requests"][0]["id"])
        listed = self.call("list", "--all")["requests"][0]
        self.assertEqual((rid, owner), (listed["id"], listed["session"]))
        brief = self.call("list", "--open", "--all")
        self.assertEqual(1, brief["open"])
        self.assertIn(f" -> {owner[:8]} ", brief["requests"][0])
        for action, args in (("classify", ["--as", "answer"]), ("link", ["--rows", "A"]), ("done", [])):
            with self.subTest(action=action):
                self.assertIn(f"belongs to session {owner}", self.call_fail(action, "--id", rid, *args))
        self.call("classify", "--id", rid, "--as", "ambiguous", session=owner)
        self.call("classify", "--id", rid, "--as", "answer", "--any-session")
        self.assertEqual("answer", self.call("list", session=owner)["requests"][0]["class"])

    def test_handover_moves_the_hold_and_unfinished_requests(self):
        root = str(self.root)
        rid = request_inbox.capture(self.hook("Investigate the build"))
        unclear = request_inbox.capture(self.hook("Check the other one", "h2"))
        closed = request_inbox.capture(self.hook("Close the old ticket", "h3"))
        for request in (unclear, closed):
            self.call("classify", "--id", request, "--as", "ambiguous")
        self.call("done", "--id", closed)
        request_inbox.transfer_issues(root, SESSION, "successor")
        self.assertEqual(rid, request_inbox.oldest_unclassified(root, "successor"))
        self.assertIsNone(request_inbox.oldest_unclassified(root, SESSION))
        visible = self.call("list", session="successor")["requests"]
        self.assertEqual([rid, unclear], [r["id"] for r in visible])
        self.call("classify", "--id", rid, "--as", "answer", session="successor")


class RequestCliTests(RequestInboxTestCase):
    def test_list_and_show_reflect_a_captured_request(self):
        rid = request_inbox.capture(self.hook("please fix the login bug"))
        listed = self.call("list")
        self.assertEqual(listed["requests"], [{"id": rid, "class": "unclassified", "execution": "none",
                                                 "open": True, "preview": "please fix the login bug"}])
        shown = self.call("show", "--id", rid)
        self.assertEqual(shown["class"], "unclassified")
        self.assertEqual(shown["text"], "please fix the login bug")
        self.assertTrue(shown["open"])

    def test_classify_sets_class_and_rows(self):
        rid = request_inbox.capture(self.hook("that was wrong, fix GEN1"))
        result = self.call("classify", "--id", rid, "--as", "correction", "--rows", "GEN1", "--note", "typo")
        self.assertEqual(result, {"id": rid, "as": "correction"})
        shown = self.call("show", "--id", rid)
        self.assertEqual(shown["class"], "correction")
        self.assertEqual(shown["rows"], ["GEN1"])
        self.assertEqual(shown["note"], "typo")

    def test_classify_ambiguous_keeps_the_request_open(self):
        rid = request_inbox.capture(self.hook("not sure what this means"))
        self.call("classify", "--id", rid, "--as", "ambiguous", "--note", "unclear ask")
        shown = self.call("show", "--id", rid)
        self.assertEqual(shown["class"], "ambiguous")
        self.assertEqual(shown["note"], "unclear ask")
        self.assertTrue(shown["open"])
        listed = self.call("list")
        self.assertEqual(listed["requests"][0]["class"], "ambiguous")
        self.assertTrue(listed["requests"][0]["open"])

    def test_oldest_unclassified_ignores_ambiguous(self):
        request_inbox.capture(self.hook("not sure what this means", host_id="h1"))
        self.call("classify", "--id", "R1", "--as", "ambiguous", "--note", "unclear")
        self.assertIsNone(request_inbox.oldest_unclassified(str(self.root), SESSION))

    def test_later_classify_replaces_ambiguous(self):
        rid = request_inbox.capture(self.hook("not sure what this means"))
        self.call("classify", "--id", rid, "--as", "ambiguous", "--note", "unclear")
        self.call("classify", "--id", rid, "--as", "correction", "--rows", "GEN1", "--note", "got it")
        shown = self.call("show", "--id", rid)
        self.assertEqual(shown["class"], "correction")
        self.assertEqual(shown["rows"], ["GEN1"])
        self.assertFalse(shown["open"])

    def test_execution_state_queued(self):
        rid = request_inbox.capture(self.hook("also do this new work"))
        self.call("classify", "--id", rid, "--as", "queued", "--note", "new independent work")
        self.assertEqual(self.call("show", "--id", rid)["execution"], "queued")

    def test_execution_state_active_when_linked(self):
        rid = request_inbox.capture(self.hook("also do FSA1"))
        self.call("link", "--id", rid, "--rows", "FSA1")
        self.assertEqual(self.call("show", "--id", rid)["execution"], "active")

    def test_done_dropped_requires_reason(self):
        rid = request_inbox.capture(self.hook("do the thing"))
        error = self.call_fail("done", "--id", rid, "--dropped")
        self.assertIn("--dropped requires --reason", error)

    def test_done_dropped_with_reason_sets_execution_dropped(self):
        rid = request_inbox.capture(self.hook("do the thing"))
        result = self.call("done", "--id", rid, "--dropped", "--reason", "superseded by FSA2")
        self.assertEqual(result, {"id": rid, "execution": "dropped"})
        self.assertEqual(self.call("show", "--id", rid)["execution"], "dropped")

    def test_link_records_rows(self):
        rid = request_inbox.capture(self.hook("also do FSA1"))
        self.call("link", "--id", rid, "--rows", "FSA1,FSA2")
        shown = self.call("show", "--id", rid)
        self.assertEqual(shown["linked_rows"], ["FSA1", "FSA2"])

    def test_done_sets_execution_done(self):
        rid = request_inbox.capture(self.hook("do the thing"))
        result = self.call("done", "--id", rid)
        self.assertEqual(result, {"id": rid, "execution": "done"})
        self.assertEqual(self.call("show", "--id", rid)["execution"], "done")

    def test_unknown_id_exits_nonzero_with_one_line_error(self):
        error = self.call_fail("show", "--id", "R999")
        self.assertIn("Unknown request id: R999", error)

    def test_unknown_class_exits_nonzero_with_one_line_error(self):
        rid = request_inbox.capture(self.hook("do the thing"))
        error = self.call_fail("classify", "--id", rid, "--as", "nonsense")
        self.assertIn("Unknown classification: nonsense", error)

    def test_open_requests_lists_unclassified_and_ambiguous_oldest_first(self):
        rid1 = request_inbox.capture(self.hook("investigate the build", host_id="h1"))
        rid2 = request_inbox.capture(self.hook("not sure what this means", host_id="h2"))
        self.call("classify", "--id", rid2, "--as", "ambiguous", "--note", "unclear")
        rid3 = request_inbox.capture(self.hook("also do this new work", host_id="h3"))
        self.call("classify", "--id", rid3, "--as", "queued", "--note", "new independent work")
        open_requests = request_inbox.open_requests(str(self.root))
        self.assertEqual([r["id"] for r in open_requests], [rid1, rid2])

    def test_session_ledgers_list_each_sessions_requests_from_receipt(self):
        received = request_inbox.capture(self.hook("<pasted>\nplease fix the login bug", host_id="h1"))
        understood = request_inbox.capture(self.hook("add a fullscreen button", host_id="h2"))
        self.call("classify", "--id", understood, "--as", "other", "--note", "Fullscreen button beside the clock")
        finished = request_inbox.capture(self.hook("rename the tab", host_id="h3"))
        self.call("done", "--id", finished)
        request_inbox.capture(self.hook("someone else's work", host_id="h4", session="other-session"))
        ledger = request_inbox.session_ledgers(str(self.root))[SESSION]
        self.assertEqual(ledger["format"], "requests")
        self.assertEqual([(item["id"], item["title"], item["status"]) for item in ledger["items"]], [
            (received, f"Understanding request {received}…", "pending"),
            (understood, "Fullscreen button beside the clock", "in_progress"),
            (finished, f"Request {finished}", "done"),
        ])
        self.assertEqual((ledger["total"], ledger["completed"]), (3, 1))

    def test_claim_to_another_session_keeps_the_row_in_the_senders_list_with_its_target(self):
        rid = request_inbox.capture(self.hook("route this to the editor session", host_id="h1"))
        self.call("classify", "--id", rid, "--as", "queued", "--note", "Editor work")
        self.assertIn("full session id", self.call_fail("claim", "--id", rid, "--to", "6d3242"))
        editor = "7f93e8c7-92fd-4fb2-a1c5-82d6ec3e54d7"
        self.call("claim", "--id", rid, "--to", editor)
        ledgers = request_inbox.session_ledgers(str(self.root))
        sent = ledgers[SESSION]["items"]
        self.assertEqual([(i["id"], i["routed_to"], i["status"]) for i in sent], [(rid, editor, "in_progress")])
        self.assertNotIn("routed_to", ledgers[editor]["items"][0])

    def test_an_old_open_request_stays_listed_past_the_ledger_limit(self):
        old = request_inbox.capture(self.hook("old but still open", host_id="old"))
        for n in range(request_inbox.SESSION_LEDGER_LIMIT + 2):
            self.call("done", "--id", request_inbox.capture(self.hook(f"finished {n}", host_id=f"f{n}")))
        ids = [item["id"] for item in request_inbox.session_ledgers(str(self.root))[SESSION]["items"]]
        self.assertEqual(ids[0], old)
        self.assertEqual(len(ids), request_inbox.SESSION_LEDGER_LIMIT + 1)

    def test_folder_ledger_keeps_requests_across_a_session_restart(self):
        editor = "7f93e8c7-92fd-4fb2-a1c5-82d6ec3e54d7"
        routed = request_inbox.capture(self.hook("route this", host_id="h1"))
        self.call("classify", "--id", routed, "--as", "queued", "--note", "Editor work")
        self.call("claim", "--id", routed, "--to", editor)
        later = request_inbox.capture(self.hook("after the restart", host_id="h2", session="new-cto-session"))
        items = request_inbox.folder_ledger(str(self.root))["items"]
        self.assertEqual([(i["id"], i.get("routed_to", "")) for i in items], [(routed, editor), (later, "")])

    def test_harness_notices_are_never_captured(self):
        for notice in ("[Cross-session idle notice] cto went idle", "[Cross-session delivery notice] held"):
            self.assertIsNone(request_inbox.capture(self.hook(notice, host_id=notice)))
        self.assertEqual(request_inbox.session_ledgers(str(self.root)), {})

    def test_peer_message_is_a_request_outside_the_cto_folder_only(self):
        peer = '<cross-session-message from="uds:x" from-name="worker">R5 done</cross-session-message>'
        with patch.dict(os.environ, {"FSA_CTO_DIR": str(Path(self.scratch.name) / "elsewhere")}):
            self.assertIsNotNone(request_inbox.capture(self.hook(peer, host_id="p1")))
        with patch.dict(os.environ, {"FSA_CTO_DIR": str(self.root)}):
            self.assertIsNone(request_inbox.capture(self.hook(peer + " again", host_id="p2")))
            self.assertEqual(request_inbox.session_ledgers(str(self.root)), {})

    def test_ack_capture_failure_clears_the_marker(self):
        coordination_log.mark_capture_failed(str(self.root))
        self.assertTrue(coordination_log.capture_failed(str(self.root)))
        self.call("list", "--ack-capture-failure")
        self.assertFalse(coordination_log.capture_failed(str(self.root)))


class StopGuardHoldTests(RequestInboxTestCase):
    def test_questions_skip_housekeeping_in_both_plugins(self):
        for engine, inbox in self.engines():
            rid = inbox.capture(self.hook("How could that be done from the web ?", engine, engine))
            self.assertEqual("other", inbox._fold(self.events())[rid]["class"])
            self.assertIsNone(inbox.oldest_unclassified(str(self.root), engine))
            self.assertIsNone(stop_guard.decide(engine, str(self.root), "Open Decisions.", engine))
            followup = inbox.capture(self.hook("What about the API?", engine, engine))
            self.assertEqual(followup, inbox.oldest_unclassified(str(self.root), engine))

    def test_work_and_control_questions_still_need_attention(self):
        prompts = ["Could you fix the dashboard?", "What changed? Also deploy it.", "Why did it fail?\nRetry?",
                   "Is it safe to delete?", "Do you approve?", "How about we pause?", "yes clean it",
                   "Do it now?", "How about we switch to Postgres?", "Why not use Redis instead?",
                   "Why is the button still red?", "What is the status and please update it?"]
        prompts += ["What is the bug - purge the cache?", "What is the port: wipe the staging db?"]
        prompts += ["What is wrong with the migration, and can we roll it back?", "What is the port and drop the old table?"]
        for engine, inbox in self.engines():
            for index, text in enumerate(prompts):
                rid = inbox.capture(self.hook(text, engine + str(index), engine))
                self.assertEqual("unclassified", inbox._fold(self.events())[rid]["class"])

    def test_decide_blocks_on_oldest_unclassified_request_even_when_paused(self):
        stop_guard.record_prompt(self.hook("stop everything", host_id="h1"))  # sets legacy paused=True
        reason = stop_guard.decide(SESSION, str(self.root), "", "claude")
        self.assertIn("classify R1 with `fsa-task request classify`", reason)

    def test_decide_falls_through_once_classified(self):
        rid = request_inbox.capture(self.hook("please fix the bug", host_id="h1"))
        self.call("classify", "--id", rid, "--as", "correction")
        self.assertIsNone(stop_guard.decide(SESSION, str(self.root), "", "claude"))

    def test_decide_obeys_max_blocks(self):
        request_inbox.capture(self.hook("please fix the bug", host_id="h1"))
        for _ in range(stop_guard.MAX_BLOCKS):
            reason = stop_guard.decide(SESSION, str(self.root), "", "claude")
            self.assertIsNotNone(reason)
        self.assertIsNone(stop_guard.decide(SESSION, str(self.root), "", "claude"))

    def test_fsa_stop_guard_off_bypasses_the_hold(self):
        request_inbox.capture(self.hook("please fix the bug", host_id="h1"))
        with patch.dict(os.environ, {"FSA_STOP_GUARD": "off"}):
            self.assertIsNone(stop_guard.decide(SESSION, str(self.root), "", "claude"))


if __name__ == "__main__":
    unittest.main()
