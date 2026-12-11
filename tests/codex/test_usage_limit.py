"""A confirmed engine usage limit is recorded once and refuses re-dispatch until a window resets; credits stay unknown, never zero."""
import json
import time
import unittest
from pathlib import Path

from dispatch_support import DispatchCase


class UsageLimitTests(unittest.TestCase):
    def setUp(self):
        self.case = DispatchCase("codex")
        self.codex_home = self.case.base / "codex-home"
        self.case.env["CODEX_HOME"] = str(self.codex_home)

    def tearDown(self):
        self.case.cleanup()

    def rollout(self, pct, resets_at, credits=None):
        day = self.codex_home / "sessions/2026/12/11"
        day.mkdir(parents=True, exist_ok=True)
        limits = {"plan_type": "plus", "primary": {"used_percent": pct, "window_minutes": 300, "resets_at": resets_at}}
        if credits is not None:
            limits["credits"] = credits
        (day / "rollout-a.jsonl").write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": limits}}) + "\n")

    def engine_calls(self):
        return [c for c in self.case.call_log() if c["engine"] == "codex"]

    def test_limit_is_reported_with_unknown_credits_and_never_retried(self):
        first = self.case.dispatch(env={"FSA_FAKE_MODE": "limit"})
        self.assertIn("STATUS=USAGE_LIMIT (codex refused the run: hit your usage limit; credits unknown.", first.stdout)
        runs = Path(self.case.manifest(first)["log"]).parent
        run = self.case.manifest(first)["run"]
        self.assertEqual(json.loads((runs / f"{run}.result.json").read_text())["details"][:2], ["engine_failed", "usage_limit"])
        self.assertEqual(json.loads((runs / "usage-limit-codex.json").read_text())["credits"], "unknown")
        second = self.case.dispatch(env={"FSA_FAKE_MODE": "touch", "FSA_FAKE_TOUCH": "app.py"})
        self.assertEqual(second.returncode, 2)
        self.assertIn("STATUS=USAGE_LIMIT_HOLD", second.stdout)
        self.assertEqual(len(self.engine_calls()), 1, "a confirmed limit must not start the engine again")
        self.rollout(100.0, int(time.time()) + 3600)
        self.assertIn("STATUS=USAGE_LIMIT_HOLD", self.case.dispatch().stdout)
        self.assertEqual(len(self.engine_calls()), 1)

    def test_a_reset_window_clears_the_hold(self):
        self.case.dispatch(env={"FSA_FAKE_MODE": "limit"})
        self.rollout(100.0, int(time.time()) + 1)
        time.sleep(1.5)
        later = self.case.dispatch(env={"FSA_FAKE_MODE": "touch", "FSA_FAKE_TOUCH": "app.py"})
        self.assertIn("STATUS=OK", later.stdout)
        self.assertEqual(len(self.engine_calls()), 2)

    def test_credits_that_arrive_after_a_creditless_refusal_clear_the_hold(self):
        self.case.dispatch(env={"FSA_FAKE_MODE": "limit"})
        self.rollout(100.0, int(time.time()) + 3600, {"has_credits": True, "unlimited": False, "balance": "28000"})
        later = self.case.dispatch(env={"FSA_FAKE_MODE": "touch", "FSA_FAKE_TOUCH": "app.py"})
        self.assertIn("STATUS=OK", later.stdout)
        self.assertEqual(len(self.engine_calls()), 2)

    def test_the_user_override_dispatches_through_the_hold(self):
        self.case.dispatch(env={"FSA_FAKE_MODE": "limit"})
        forced = self.case.dispatch(env={"FSA_FAKE_MODE": "touch", "FSA_FAKE_TOUCH": "app.py", "FSA_ACCEPT_USAGE_LIMIT": "1"})
        self.assertIn("STATUS=OK", forced.stdout)

    def test_an_ordinary_failure_records_no_limit(self):
        failed = self.case.dispatch(env={"FSA_FAKE_MODE": "fail"})
        self.assertNotIn("USAGE_LIMIT", failed.stdout)
        self.assertNotIn("USAGE_LIMIT_HOLD", self.case.dispatch().stdout)


if __name__ == "__main__":
    unittest.main()
