"""Exercise browser selection without network access or browser dependencies."""
import contextlib
import importlib.util
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/skills/browser-automation/scripts/read_page.py"
SPEC = importlib.util.spec_from_file_location("read_page", SCRIPT)
reader = importlib.util.module_from_spec(SPEC)
with patch("sys.dont_write_bytecode", True):
    SPEC.loader.exec_module(reader)


class BrowserRouting(unittest.TestCase):
    def invoke(self, results, *args):
        output = io.StringIO()
        with patch.object(reader, "fetch", side_effect=results) as fetch, contextlib.redirect_stdout(output), \
                patch("sys.argv", ["read_page", "https://example.org", *args]):
            status = reader.main()
        return status, json.loads(output.getvalue()), [call.args[0] for call in fetch.call_args_list]

    def test_plain_text_stops_early(self):
        self.assertEqual(self.invoke(["hello"])[2], ["http"])

    def test_dynamic_marker_fallback_and_bound(self):
        status, result, engines = self.invoke([ValueError(), "loading", "x" * 100 + "ready!"],
                                               "--expect", "ready", "--limit", "5")
        self.assertEqual(engines, ["http", "moli", "chromium"])
        self.assertEqual((status, result["text"], result["truncated"]), (0, "ready", True))

    def test_missing_cli_and_empty_page_fail(self):
        status, result, _ = self.invoke([TimeoutError(), FileNotFoundError(), " "])
        self.assertEqual((status, result["engine"]), (1, None))

    def test_explicit_engine_never_retries(self):
        self.assertEqual(self.invoke([TimeoutError()], "--engine", "moli")[2], ["moli"])

    def test_reject_local_files_and_embedded_credentials(self):
        for url in ("file:///etc/passwd", "https://user:secret@example.org"):
            with patch("sys.argv", ["read_page", url]), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                reader.main()
