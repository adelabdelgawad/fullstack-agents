"""The shared stop guard applies Issue holds to the Codex engine."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "dashboard_issues_fixture", Path(__file__).resolve().parents[1] / "dashboard/test_issues.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
import request_inbox


class CodexIssuesTest(fixture.IssuesTest):
    def test_codex_issue_hold(self):
        request_inbox.cmd_classify(self.args(as_class="queued", rows=None, note="Build the requested export"), self.root)
        self.assertIn('start issue R1 ("Build the requested export")', self.hold(engine="codex"))
        self.assertIsNone(self.hold("Waiting on: you - approve export", engine="codex"))
        request_inbox.cmd_start(self.args(), self.root)
        self.assertIn("finish issue R1", self.hold(engine="codex"))
