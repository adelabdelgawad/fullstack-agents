import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOOK = REPO / "integrations/codex/scripts/hook.py"
BUNDLE = REPO / "plugins/fullstack-agents-codex"


STATE = tempfile.TemporaryDirectory(prefix="fsa-budget-state-")


def clean_env():
    """Hook env without the invoking session's role, thread identity or real resource inventory."""
    env = {key: value for key, value in os.environ.items()
           if key not in ("FSA_ROLE", "T3CODE_HOME", "T3CODE_THREAD_ID", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID")}
    return {**env, "FSA_RESOURCES_DIR": STATE.name, "CODEX_HOME": STATE.name, "FSA_HANDOFF_TOKENS": ""}


def prompt_hook(prompt, used, window=258400, hook=HOOK, **env):
    """Context the Codex prompt hook adds for a rollout whose last model call carried `used` tokens."""
    with tempfile.TemporaryDirectory(prefix="fsa-budget-") as scratch:
        transcript = Path(scratch) / "rollout.jsonl"
        usage = {"last_token_usage": {"input_tokens": used}, "model_context_window": window}
        transcript.write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": usage}})
                              + "\n" + json.dumps({"type": "response_item", "payload": {"type": "message"}}) + "\n")
        result = subprocess.run([sys.executable, str(hook), "prompt"], env={**clean_env(), **env}, capture_output=True, text=True,
                                check=False, input=json.dumps({"prompt": prompt, "transcript_path": str(transcript)}))
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"] if result.stdout else ""


class ContextBudgetTests(unittest.TestCase):
    def test_t3_hands_over_in_the_same_thread(self):
        for hook in (HOOK, BUNDLE / "scripts/hook.py"):
            with self.subTest(hook=hook):
                note = prompt_hook("next topic", 244832, hook=hook, T3CODE_THREAD_ID="current")
                for term in ("HANDOFF: context is at 244,832", "t3_thread_send", "freshContext=true"):
                    self.assertIn(term, note)
                self.assertNotIn("Context budget", note)
                self.assertNotIn("HANDOFF:", prompt_hook("next topic", 150000, hook=hook, T3CODE_THREAD_ID="current"))

    def test_t3_reserves_room_before_configured_compaction(self):
        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / "config.toml"
            env = {"CODEX_HOME": home, "T3CODE_THREAD_ID": "current"}
            config.write_text('model_auto_compact_token_limit = 130000\n')
            self.assertNotIn("HANDOFF:", prompt_hook("go", 110499, **env))
            self.assertIn("HANDOFF:", prompt_hook("go", 110500, **env))
            config.write_text('profile = "small"\nmodel_auto_compact_token_limit = 130000\n'
                              '[profiles.small]\nmodel_auto_compact_token_limit = 100000\n')
            self.assertIn("HANDOFF:", prompt_hook("go", 85000, **env))
            self.assertIn("HANDOFF:", prompt_hook("go", 70000, FSA_HANDOFF_TOKENS="70000", **env))
            for value in ("true", "-1", "bad"):
                config.write_text("model_auto_compact_token_limit = " + value)
                self.assertNotIn("HANDOFF:", prompt_hook("go", 150000, **env))

    def test_large_context_is_flagged_even_on_short_prompts(self):
        note = prompt_hook("go ahead", 244832)
        self.assertIn("244k of 258k", note)
        self.assertIn("fresh session", note)
        self.assertNotIn("Codex leads", note)
        self.assertIn("Context budget", prompt_hook("Please investigate the slow backend request and fix it", 200000))

    def test_quiet_below_half_the_window(self):
        self.assertEqual(prompt_hook("go ahead", 90000), "")
        self.assertNotIn("Context budget", prompt_hook("Please investigate the slow backend request", 90000))

    def test_missing_transcript_keeps_routing_only(self):
        result = subprocess.run([sys.executable, str(HOOK), "prompt"], env=clean_env(), capture_output=True, text=True,
                                check=False, input=json.dumps({"prompt": "Please investigate the slow backend request",
                                                               "transcript_path": "/nonexistent/rollout.jsonl"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Context budget", result.stdout)

    def test_workers_start_without_parent_history(self):
        for text in ((BUNDLE / "AGENTS.md").read_text(), (BUNDLE / "skills/fullstack-agents-task-flow/SKILL.md").read_text()):
            self.assertIn('fork_turns', text)
            self.assertIn('"none"', text)


if __name__ == "__main__":
    unittest.main()
