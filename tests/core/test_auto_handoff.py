import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts/lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import auto_handoff
import context_handoff
import usage
from test_usage import assistant, write_lines

FAKE_HERDR = """#!/usr/bin/env bash
d="$(dirname "$0")"
echo "$*" >> "$d/calls"
case "$2" in
  wait-output) [ -f "$d/card" ] ;;
  read) if [ -f "$d/card" ] && [ ! -f "$d/pressed" ]; then cat "$d/card"; else echo "idle"; fi ;;
  send-text) touch "$d/pressed" ;;
esac
"""

STALE_HERDR = """#!/usr/bin/env bash
d="$(dirname "$0")"
echo "$*" >> "$d/calls"
case "$2" in
  get) if [ "$3" = "w1:p1" ]; then echo '{"error":{"code":"pane_not_found"}}' >&2; exit 1; else echo '{"result":{}}'; fi ;;
  list) echo '{"result":{"panes":[{"pane_id":"w1:p2","agent":"claude"},{"pane_id":"w1:p3","agent":"claude"},{"pane_id":"w1:p4"}]}}' ;;
  wait-output) [ -f "$d/card-$3" ] ;;
  read) if [ -f "$d/card-$3" ] && [ ! -f "$d/pressed-$3" ]; then cat "$d/card-$3"; else echo "idle"; fi ;;
  send-text) touch "$d/pressed-$3" ;;
esac
"""

FAKE_TMUX = """#!/usr/bin/env bash
d="$(dirname "$0")"
echo "$*" >> "$d/calls"
case "$1" in
  display-message) echo "%0" ;;
  capture-pane) if [ -f "$d/card" ] && [ ! -f "$d/pressed" ]; then cat "$d/card"; else echo "idle"; fi ;;
  send-keys) touch "$d/pressed" ;;
esac
"""


class AutoHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "s.jsonl"
        self.hook = {"session_id": "s1", "transcript_path": str(self.path), "tool_use_id": "t1",
                     "tool_input": {"plan": "# HANDOFF RESUME\n\nNext step.\n"}}
        self.env = {"HERDR_PANE_ID": "w1:p1"}
        usage._CACHE.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def warn(self, read=210_000):
        write_lines(self.path, [assistant("m1", read=read)])
        return context_handoff.notice(self.hook, self.dir)

    def test_arms_once_per_handover_call_after_the_notice(self):
        self.assertIsNone(auto_handoff.armed(self.hook, self.dir, self.env))
        self.assertIsNotNone(self.warn())
        self.assertEqual(auto_handoff.armed(self.hook, self.dir, self.env), "w1:p1")
        self.assertIsNone(auto_handoff.armed(self.hook, self.dir, self.env))
        write_lines(self.path, [assistant("m2", read=220_000)])
        self.assertIsNone(context_handoff.notice(self.hook, self.dir))
        self.assertEqual(auto_handoff.armed({**self.hook, "tool_use_id": "t2"}, self.dir, self.env), "w1:p1")

    def test_other_plans_do_not_arm(self):
        self.warn()
        other = {**self.hook, "tool_input": {"plan": "# Refactor the parser\n\n# HANDOFF RESUME\n"}}
        self.assertIsNone(auto_handoff.armed(other, self.dir, self.env))
        self.assertEqual(auto_handoff.armed(self.hook, self.dir, self.env), "w1:p1")

    def test_an_empty_plan_input_reads_this_sessions_plan_file(self):
        plans = self.dir / "plans"
        plans.mkdir()
        (plans / "mine.md").write_text("\n# HANDOFF RESUME\n")
        (plans / "other.md").write_text("# Refactor the parser\n")
        hook = {**self.hook, "tool_input": {}}
        env = {**self.env, "CLAUDE_CONFIG_DIR": str(self.dir)}
        self.warn()
        with open(self.path, "a") as stream:
            stream.write('{"type":"user","slug":"other"}\n{"type":"user","slug":"mine"}\n')
        self.assertEqual(auto_handoff.armed(hook, self.dir, env), "w1:p1")
        with open(self.path, "a") as stream:
            stream.write('{"type":"user","slug":"other"}\n')
        self.assertIsNone(auto_handoff.armed({**hook, "tool_use_id": "t2"}, self.dir, env))

    def test_arms_after_the_notice_when_the_context_shrank_without_compaction(self):
        self.assertIsNotNone(self.warn(read=266_000))
        write_lines(self.path, [assistant("m1", read=266_000), assistant("m2", read=136_000)])
        self.assertIsNone(context_handoff.notice(self.hook, self.dir))
        self.assertEqual(auto_handoff.armed(self.hook, self.dir, self.env), "w1:p1")

    def test_stays_manual_outside_herdr_or_for_subagents_and_has_no_off_switch(self):
        self.warn()
        self.assertIsNone(auto_handoff.armed(self.hook, self.dir, {}))
        self.assertIsNone(auto_handoff.armed({**self.hook, "agent_id": "a1"}, self.dir, self.env))
        self.assertEqual(auto_handoff.armed(self.hook, self.dir, {**self.env, "FSA_AUTO_HANDOFF": "off"}), "w1:p1")

    def test_the_hook_leaves_the_pane_alone_in_t3(self):
        self.warn()
        herdr = self.dir / "herdr"
        herdr.write_text(FAKE_HERDR)
        herdr.chmod(0o755)
        hook = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/hooks/auto-handoff"
        env = {**os.environ, **self.env, "PATH": f"{self.dir}:{os.environ['PATH']}", "T3CODE_THREAD_ID": "t1"}
        result = subprocess.run(["bash", str(hook)], input=json.dumps(self.hook), text=True, env=env, check=False)
        self.assertEqual(result.returncode, 0)
        self.assertFalse((self.dir / "calls").exists())

    def test_stays_manual_below_the_loop_guard_threshold(self):
        os.environ["FSA_HANDOFF_TOKENS"] = "50000"
        self.addCleanup(os.environ.pop, "FSA_HANDOFF_TOKENS")
        self.assertIsNotNone(self.warn(read=60_000))
        self.assertIsNone(auto_handoff.armed(self.hook, self.dir, self.env))

    def plan_edit(self, read=120_000, tool="Edit", mid="m1"):
        write_lines(self.path, [assistant(mid, read=read)])
        with mock.patch.object(context_handoff, "_adopt", lambda sid: "fsa-task adopt X" if sid else None):
            return context_handoff.notice({**self.hook, "tool_name": tool}, self.dir)

    def test_first_edit_on_a_large_context_gives_one_plan_handoff_that_arms(self):
        self.assertIsNone(self.plan_edit(tool="Bash"))
        line = self.plan_edit(mid="m2")
        self.assertTrue(line.startswith("PLAN-HANDOFF:"))
        self.assertIsNone(auto_handoff.armed(self.hook, self.dir, {**self.env, "T3CODE_THREAD_ID": "current"}))
        self.assertIn("fsa-task adopt X", line)
        self.assertIsNone(self.plan_edit(mid="m3"))
        self.assertEqual(auto_handoff.armed(self.hook, self.dir, self.env), "w1:p1")

    def test_no_plan_handoff_without_a_ledger_on_a_small_context_or_when_disabled(self):
        self.assertIsNone(self.plan_edit(read=60_000))
        with mock.patch.object(context_handoff, "_adopt", lambda sid: None):
            write_lines(self.path, [assistant("m2", read=120_000)])
            self.assertIsNone(context_handoff.notice({**self.hook, "tool_name": "Edit"}, self.dir))
        os.environ["FSA_PLAN_HANDOFF_TOKENS"] = "0"
        self.addCleanup(os.environ.pop, "FSA_PLAN_HANDOFF_TOKENS")
        self.assertIsNone(self.plan_edit(mid="m3"))
        self.assertIsNone(auto_handoff.armed(self.hook, self.dir, self.env))

    def watch(self, card=True):
        fake = self.dir / "herdr"
        fake.write_text(FAKE_HERDR)
        fake.chmod(0o755)
        if card:
            (self.dir / "card").write_text("❯ 1. Yes, clear context (9% used) and bypass permissions\n")
        with mock.patch.object(auto_handoff.time, "sleep"):
            result = auto_handoff.watch("w1:p1", self.dir / "log", {"HERDR_BIN_PATH": str(fake)}, "s1", wait_ms=10)
        calls = (self.dir / "calls").read_bytes().decode()
        return result, calls

    def test_presses_enter_on_the_card(self):
        result, calls = self.watch()
        self.assertEqual(result, "approved")
        self.assertIn("pane send-text w1:p1 \r", calls)
        self.assertNotIn("--source visible", calls)
        self.assertIn("pane wait-output w1:p1 --regex", calls)
        self.assertIn("--source recent --lines 40", calls)

    def test_arms_in_a_tmux_pane(self):
        self.env = {"TMUX_PANE": "%0"}
        self.assertTrue(self.warn())
        self.assertEqual(auto_handoff.armed(self.hook, self.dir, self.env), "%0")

    def test_presses_enter_on_the_card_in_tmux(self):
        fake = self.dir / "tmux"
        fake.write_text(FAKE_TMUX)
        fake.chmod(0o755)
        (self.dir / "card").write_text("❯ 1. Yes, clear context (9% used) and bypass permissions\n")
        with mock.patch.object(auto_handoff.time, "sleep"):
            result = auto_handoff.watch("%0", self.dir / "log", {"FSA_TMUX_BIN": str(fake)}, "s1", wait_ms=10)
        calls = (self.dir / "calls").read_bytes().decode()
        self.assertEqual(result, "approved")
        self.assertIn("send-keys -t %0 Enter", calls)
        self.assertIn("capture-pane -p -J -t %0 -S -40", calls)

    def test_a_missing_card_in_tmux_is_left_alone(self):
        fake = self.dir / "tmux"
        fake.write_text(FAKE_TMUX)
        fake.chmod(0o755)
        with mock.patch.object(auto_handoff.time, "sleep"):
            result = auto_handoff.watch("%0", self.dir / "log", {"FSA_TMUX_BIN": str(fake)}, "s1", wait_ms=10)
        self.assertEqual(result, "no-card")
        self.assertNotIn("send-keys", (self.dir / "calls").read_text())

    def test_a_missing_card_is_left_alone_and_logged_with_the_screen(self):
        result, calls = self.watch(card=False)
        self.assertEqual(result, "no-card")
        self.assertNotIn("send-text", calls)
        entry = json.loads((self.dir / "log").read_text().splitlines()[-1])
        self.assertEqual((entry["session"], entry["screen"]), ("s1", ["idle"]))

    def stale(self, cards):
        fake = self.dir / "herdr"
        fake.write_text(STALE_HERDR)
        fake.chmod(0o755)
        for pane, text in cards.items():
            (self.dir / f"card-{pane}").write_text(text + "\n❯ 1. Yes, clear context (9% used)\n")
        with mock.patch.object(auto_handoff.time, "sleep"):
            result = auto_handoff.watch("w1:p1", self.dir / "log", {"HERDR_BIN_PATH": str(fake)}, "s1",
                                        wait_ms=4000, mark="fsa-task adopt --from s1-uuid")
        return result, (self.dir / "calls").read_bytes().decode()

    def test_a_stale_pane_id_presses_only_the_pane_showing_this_plan(self):
        result, calls = self.stale({"w1:p2": "fsa-task adopt --from other", "w1:p3": "fsa-task adopt --from s1-uuid",
                                    "w1:p4": "fsa-task adopt --from s1-uuid"})
        self.assertEqual(result, "approved")
        self.assertIn("pane send-text w1:p3 \r", calls)
        self.assertNotIn("send-text w1:p2", calls)
        self.assertNotIn("send-text w1:p4", calls)
        self.assertEqual(json.loads((self.dir / "log").read_text())["resolved"], "w1:p3")

    def test_a_stale_pane_id_never_presses_when_the_plan_is_ambiguous_or_absent(self):
        same = "fsa-task adopt --from s1-uuid"
        self.assertEqual(self.stale({"w1:p2": same, "w1:p3": same})[0], "ambiguous")
        for pane in ("w1:p2", "w1:p3"):
            (self.dir / f"card-{pane}").unlink()
        result, calls = self.stale({"w1:p2": "fsa-task adopt --from other"})
        self.assertEqual(result, "pane-gone")
        self.assertNotIn("send-text", calls)

    def test_the_mark_is_the_last_long_plan_line_as_rendered(self):
        plan = "# HANDOFF RESUME\n\n1. Run `fsa-task adopt --from abc-123` first\n**Gates:** no real calls, ever, on any path\nok\n"
        self.assertEqual(auto_handoff.needle(plan), "Gates: no real calls, ever, on any path")


if __name__ == "__main__":
    unittest.main()
