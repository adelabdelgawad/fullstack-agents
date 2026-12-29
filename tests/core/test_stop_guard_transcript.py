"""fsa-stop-guard transcript parsing: last-reply scan-back and malformed lines."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from importlib.machinery import SourceFileLoader

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins/fullstack-agents/scripts/fsa-stop-guard"

_loader = SourceFileLoader("fsa_stop_guard_transcript_test", str(SCRIPT))
guard = importlib.util.module_from_spec(importlib.util.spec_from_loader("fsa_stop_guard_transcript_test", _loader))
_loader.exec_module(guard)
import delivery  # noqa: E402  the script puts scripts/lib on the path
import stop_guard  # noqa: E402


def assistant_text(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def assistant_tool_use():
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}


def user_tool_result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": "result data"}]}}


def write_transcript(entries):
    path = Path(tempfile.mkstemp(prefix="fsa-transcript-")[1])
    path.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n")
    return path


class LastReplyTests(unittest.TestCase):
    def test_scans_backward_past_user_entries_to_the_last_assistant_text(self):
        path = write_transcript([assistant_text("Earlier text"), user_tool_result(), assistant_tool_use()])
        self.assertEqual(guard.last_reply(str(path)), "Earlier text")


class WaitingTurnTests(unittest.TestCase):
    """A turn that only waits on a recorded worker ends at its first stop; open work is still refused."""
    MESSAGE = "Hi,\n\n**Done while waiting**\n- split the patches\n\nWaiting on: the review (B1)"

    def test_only_t3_wakes_codex_and_only_for_a_delegated_task(self):
        for line, home, ends in (("Waiting on: delegated task U1", "/t3", True), ("Waiting on: delegated task U1", "", False),
                                 ("Waiting on: the build shell", "/t3", False),
                                 ("Waiting on: shell after delegated task smoke completed", "/t3", False), ("Waiting on: you - approve", "", True)):
            with self.subTest(line=line, home=home), mock.patch.dict(os.environ, T3CODE_HOME=home):
                self.assertIs(stop_guard._releases(line, "codex"), ends)

    def decide(self, state, executable, message=MESSAGE, repeat=False):
        ledger = {"format": "v2", "updated": 1, "counts": {}, "relative_file": "t.md", "file": "/t.md",
                  "items": [{"id": "A", "status": "in_progress" if executable else "blocked"}],
                  "session_state": {"state": state, "executable": executable, "questions": []}}
        with mock.patch.object(stop_guard, "load_tasks", return_value=ledger):
            return stop_guard.decide("s1", self.home, message, "claude", repeat)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = temp.name
        environment = mock.patch.dict(os.environ, FSA_STOP_GUARD_DIR=f"{temp.name}/guard", FSA_TASKS_DIR=f"{temp.name}/tasks")
        environment.start()
        self.addCleanup(environment.stop)

    def test_a_recorded_wait_ends_the_turn_at_once(self):
        self.assertIsNone(self.decide("waiting_worker", []))

    def test_open_work_is_refused_once_per_unchanged_ledger(self):
        self.assertIn("A (in_progress)", self.decide("executable", ["A"]))
        self.assertIn("released without progress", self.decide("executable", ["A"], repeat=True)["systemMessage"])

    def test_a_false_completion_claim_is_refused_every_time(self):
        for repeat in (False, True, True, True, True):
            self.assertIn("Completion rejected", self.decide("waiting_worker", [], "Everything is done.", repeat))

    def test_a_heading_over_finished_steps_claims_nothing_and_a_claim_still_counts(self):
        for text in ("**Done while waiting**\n- a", "**Done since the handover**\n- a", "Done since the last update:\n- a",
                     "Completed so far\n- a", "Done in this session\n- a", "**Done**\n- a", "**Completed:**\n\n1. a"):
            self.assertFalse(delivery.claims_completion(f"Hi,\n\n{text}\n\nWaiting on: the review"), text)
        for text in ("Done.", "**Done**", "Done since all tests pass", "Done while waiting. Everything is complete.",
                     "Everything is done", "Done so far, and all tasks are complete", "The work is complete",
                     "Done while waiting\n\nAll tasks are done", "**Done**\n- a", "Done\n\nWaiting on: you",
                     "**Done**\n- a\n\nEverything is done.\n\nWaiting on: you"):
            self.assertTrue(delivery.claims_completion(text), text)


class MalformedLineTests(unittest.TestCase):
    def test_non_object_json_lines_are_skipped_without_raising(self):
        lines = ["[1, 2, 3]", "42", json.dumps(assistant_text("Text A"))]
        path = Path(tempfile.mkstemp(prefix="fsa-transcript-")[1])
        path.write_text("\n".join(lines) + "\n")
        self.assertEqual(guard.last_reply(str(path)), "Text A")


if __name__ == "__main__":
    unittest.main()
