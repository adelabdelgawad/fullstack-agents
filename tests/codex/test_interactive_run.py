"""Turn boundaries and the fenced result shared by interactive and Grok runs."""
import json
import sys
import unittest

from dispatch_support import SCRIPTS

sys.path.insert(0, str(SCRIPTS / "lib"))
import interactive_run
import result_fence


def fence(**fields):
    result = dict(summary="done", files=[], tests=[], open_risks=[])
    result.update(fields)
    return "```json\n" + json.dumps(result) + "\n```"


class ResultFenceTests(unittest.TestCase):
    def test_last_valid_object(self):
        text = fence(summary="old") + fence(extra=True) + fence(files="wrong") + "```json{bad}```"
        self.assertEqual({"summary": "done", "files": [], "tests": [], "open_risks": []},
                         result_fence.parse(text))

    def test_missing_or_invalid(self):
        for text in ("Proceed?", "```json{}\n```", fence(summary=[]), fence(open_risks=None)):
            self.assertIsNone(result_fence.parse(text))

    def test_limits_and_terminal_escapes(self):
        text = fence(summary="x" * 12001, files=["f"] * 41, tests=["t"] * 11, open_risks=["r"] * 6)
        result = result_fence.parse(text.replace("json", "json\x1b[0m"))
        self.assertEqual([12000, 40, 10, 5], [len(result[k]) for k in ("summary", "files", "tests", "open_risks")])


class TurnTests(unittest.TestCase):
    def test_claude_latest_turn(self):
        blocks = [{"type": "text", "text": "one"}, {"type": "thinking"}, {"type": "text", "text": "two"}]
        records = [{"type": "assistant", "message": {"stop_reason": "end_turn", "content": blocks}}]
        self.assertEqual("one\ntwo", interactive_run.claude_final(records))
        self.assertIsNone(interactive_run.claude_final(records + [{"type": "user"}]))
        thinking_only = {"type": "assistant", "message": {"stop_reason": "end_turn", "content": [{"type": "thinking"}]}}
        self.assertIsNone(interactive_run.claude_final(records + [thinking_only]))
        records.append({"type": "assistant", "message": {"stop_reason": "tool_use"}})
        self.assertIsNone(interactive_run.claude_final(records))

    def test_codex_new_task_invalidates_completion(self):
        start = {"type": "event_msg", "payload": {"type": "task_started"}}
        end = {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "done"}}
        self.assertIsNone(interactive_run.codex_final([start, end, start]))
        self.assertEqual("done", interactive_run.codex_final([start, end]))
