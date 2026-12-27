"""fsa-stop-guard transcript parsing: last-reply scan-back and malformed lines."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from importlib.machinery import SourceFileLoader

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins/fullstack-agents/scripts/fsa-stop-guard"

_loader = SourceFileLoader("fsa_stop_guard_transcript_test", str(SCRIPT))
guard = importlib.util.module_from_spec(importlib.util.spec_from_loader("fsa_stop_guard_transcript_test", _loader))
_loader.exec_module(guard)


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


class MalformedLineTests(unittest.TestCase):
    def test_non_object_json_lines_are_skipped_without_raising(self):
        lines = ["[1, 2, 3]", "42", json.dumps(assistant_text("Text A"))]
        path = Path(tempfile.mkstemp(prefix="fsa-transcript-")[1])
        path.write_text("\n".join(lines) + "\n")
        self.assertEqual(guard.last_reply(str(path)), "Text A")


if __name__ == "__main__":
    unittest.main()
