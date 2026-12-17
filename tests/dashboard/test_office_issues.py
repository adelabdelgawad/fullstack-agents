"""Office inbox grouping is scoped to live lead sessions."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests.dashboard.test_office_teams import dash


class OfficeIssuesTests(unittest.TestCase):
    def test_owned_unowned_and_recent_done(self):
        cards = [{"sessions": [{"id": "lead"}]}, {"sessions": [{"id": "other"}]}]
        rows = [
            {"id": "open", "owner": "lead", "status": "open", "text": "x" * 5000},
            {"id": "active", "owner": "lead", "status": "in_progress", "understanding": "Implement"},
            {"id": "other", "owner": "other", "status": "open"},
            {"id": "orphan", "owner": "gone", "status": "in_progress"},
            {"id": "free", "owner": None, "status": "open"},
            {"id": "old", "owner": "gone", "status": "done"},
        ] + [
            {"id": str(i), "owner": "lead", "status": "dropped" if i == 11 else "done", "done_at": f"2026-12-{i + 1:02d}"}
            for i in range(12)
        ]
        with patch.object(dash.request_inbox, "issues", return_value=rows, create=True) as issues:
            dash.attach_office_issues(cards, "/repo")
        issues.assert_called_once_with("/repo")
        grouped = cards[0]["issues"]
        self.assertEqual([item["id"] for item in grouped["open"]], ["open"])
        self.assertEqual(len(grouped["open"][0]["text"]), 4000)
        self.assertEqual(grouped["in_progress"][0]["understanding"], "Implement")
        self.assertEqual([item["id"] for item in grouped["unowned"]], ["orphan", "free"])
        self.assertEqual(grouped["unowned"], cards[1]["issues"]["unowned"])
        self.assertEqual([item["id"] for item in grouped["done"]], [str(i) for i in range(11, 1, -1)])

    def test_missing_function_and_failure_are_empty(self):
        for inbox in (SimpleNamespace(), SimpleNamespace(issues=lambda cwd: (_ for _ in ()).throw(RuntimeError()))):
            cards = [{"sessions": [{"id": "lead"}]}]
            with patch.object(dash, "request_inbox", inbox):
                dash.attach_office_issues(cards, "/repo")
            self.assertEqual(cards[0]["issues"], {"open": [], "in_progress": [], "done": [], "unowned": []})
