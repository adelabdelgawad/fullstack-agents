"""Scope cards (docs/CTO_ROUTER_DESIGN.md §4.2): store, draft, refresh, `fsa-task scope` and the hook."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "plugins/fullstack-agents/scripts/lib"
sys.path.insert(0, str(LIB))
import scope_cards

LEDGER = {"file": "/r/docs/tasks/x.md", "title": "Templates editor", "items": []}
REQUESTS = {"format": "requests", "items": [
    {"id": "R1", "title": "Add a preview pane", "status": "done"},
    {"id": "R2", "title": "Fix the save button", "status": "in_progress"},
    {"id": "R3", "title": "Understanding request R3…", "status": "pending"}]}


class ScopeCardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"FSA_SCOPES_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        facts = [patch.object(scope_cards, "_ledger", return_value=LEDGER),
                 patch.object(scope_cards, "_requests", return_value=REQUESTS)]
        for fact in facts:
            fact.start()
            self.addCleanup(fact.stop)

    def test_write_read_list_find(self):
        scope_cards.write({"session_id": "s-1", "name": "ucm-templates", "last_active": "2026-12-10T10:00:00Z"})
        scope_cards.write({"session_id": "s-2", "name": "other", "last_active": "2026-12-10T11:00:00Z"})
        self.assertEqual(scope_cards.read("s-1")["name"], "ucm-templates")
        self.assertEqual([c["session_id"] for c in scope_cards.list_cards()], ["s-2", "s-1"])
        self.assertEqual(scope_cards.find("UCM-Templates")["session_id"], "s-1")
        self.assertIsNone(scope_cards.read("missing"))
        with self.assertRaises(ValueError):
            scope_cards.read("../escape") or scope_cards.write({"session_id": "../escape"})

    def test_draft_from_ledger_title_and_request_titles(self):
        card = scope_cards.draft("s-1", LEDGER, REQUESTS)
        self.assertTrue(card["draft"])
        self.assertEqual(card["scope"], "Templates editor — requests: Fix the save button; Add a preview pane")
        self.assertEqual(card["requests"], ["R2", "R3"])
        request_only = scope_cards.draft("s-2", REQUESTS, {})
        self.assertEqual(request_only["scope"], "requests: Fix the save button; Add a preview pane")

    def test_refresh_redraws_a_draft_but_keeps_a_set_scope(self):
        card = scope_cards.refresh("s-1", str(REPO), "ucm-templates")
        self.assertTrue(card["draft"])
        self.assertEqual((card["ledger"], card["requests"], card["state"]), ("/r/docs/tasks/x.md", ["R2", "R3"], "active"))
        self.assertTrue(card["repository"] and card["host"] and card["last_active"])
        scope_cards.set_scope("s-1", str(REPO), "Templates   editor\nfor UCM", ["app/templates"], state="idle")
        card = scope_cards.refresh("s-1", str(REPO), "")
        self.assertEqual((card["scope"], card["draft"], card["paths"], card["name"]),
                         ("Templates editor for UCM", False, ["app/templates"], "ucm-templates"))
        with self.assertRaises(ValueError):
            scope_cards.set_scope("s-1", str(REPO), "  ")

    def test_hook_reads_the_name_from_the_transcript_and_never_raises(self):
        transcript = Path(self.tmp.name) / "t.jsonl"
        transcript.write_text("\n".join(json.dumps(x) for x in (
            {"type": "custom-title", "customTitle": "old"}, {"type": "user"},
            {"type": "agent-name", "agentName": "ucm-templates"})) + "\n")
        scope_cards.hook(json.dumps({"session_id": "s-3", "cwd": str(REPO), "transcript_path": str(transcript)}))
        self.assertEqual(scope_cards.read("s-3")["name"], "ucm-templates")
        with contextlib.redirect_stderr(io.StringIO()):
            scope_cards.hook("not json")
            scope_cards.hook(json.dumps({"session_id": "../bad", "cwd": str(REPO)}))


class ScopeCommandTest(unittest.TestCase):
    def test_fsa_task_scope_set_show_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "FSA_SCOPES_DIR": tmp, "FSA_TASKS_DIR": tmp}
            base = [sys.executable, str(REPO / "plugins/fullstack-agents/scripts/fsa-task"), "scope"]

            def run(*args):
                result = subprocess.run([*base, *args, "--root", str(REPO)], env=env, capture_output=True,
                                        text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            run("set", "--session", "s-9", "--name", "cto", "--text", "Routes work", "--path", "a", "--source", "cto")
            self.assertEqual(run("show", "--name", "cto")["scope"], "Routes work")
            self.assertEqual([(c["session_id"], c["draft"], c["source"]) for c in run("list")], [("s-9", False, "cto")])


if __name__ == "__main__":
    unittest.main()
