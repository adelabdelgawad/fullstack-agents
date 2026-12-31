"""Wiring of the escalated investigation: the texts reach both leads and leave routing to the host."""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE, CODEX = ROOT / "plugins/fullstack-agents", ROOT / "plugins/fullstack-agents-codex"
PROCEDURES = (CLAUDE / "skills/debug/references/escalated-investigation.md",
              CODEX / "skills/fullstack-agents-debug/references/escalated-investigation.md")
OUTCOMES = ("Root cause proven", "Partial cause proven", "Symptom reproduced, cause unknown",
            "Symptom not reproduced, investigation inconclusive", "Evidence supports absence within a defined scope")


def section(path):
    return re.search(r"## Escalated investigations\n(.*?)\n##", path.read_text(), re.S)[1]


class EscalatedInvestigationTests(unittest.TestCase):
    def test_both_leads_carry_the_rule_and_the_procedure(self):
        for lead in (CLAUDE / "agents/lead/fullstack-agent.md", CODEX / "AGENTS.md"):
            self.assertIn("escalated-investigation.md", section(lead))
        for path in PROCEDURES:
            for outcome in OUTCOMES:
                self.assertIn(f"| {outcome} |", path.read_text())

    def test_no_model_effort_or_scheduling_is_chosen_here(self):
        texts = [p.read_text() for p in PROCEDURES]
        texts += [section(CLAUDE / "agents/lead/fullstack-agent.md"), section(CODEX / "AGENTS.md")]
        for text in texts:
            self.assertIsNone(re.search(r"gpt-|claude-|opus|sonnet|haiku|astra|\bsol\b|reasoningEffort|xhigh|fsa-worker|"
                                        r"codex-task|t3_routing|delegate_task", text, re.I))

    def test_a_question_that_reports_a_failure_is_not_waved_through(self):
        hook = subprocess.run([str(CLAUDE / "hooks/prompt-scan")], capture_output=True, text=True, check=False, input=json.dumps(
            {"prompt": "Why is agent audio choppy again? You said there was no problem last month", "session_id": "t"}))
        self.assertIn("load debug", hook.stdout)


if __name__ == "__main__":
    unittest.main()
