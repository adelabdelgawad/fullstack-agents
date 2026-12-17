"""P6: the light and full paths are defined once, escalate on stated criteria, and every always-loaded source agrees."""
import re
import unittest

from dispatch_support import SCRIPTS

PLUGIN = SCRIPTS.parent
SKILL = (PLUGIN / "skills/task-flow/SKILL.md").read_text()
LEAD = (PLUGIN / "agents/lead/fullstack-agent.md").read_text()
DOCTRINE = (PLUGIN / "hooks/session-doctrine.md").read_text()


def flat(text):
    return " ".join(text.split())


class WorkflowPathTests(unittest.TestCase):
    def section(self):
        m = re.search(r"## Light path and full path\n(.*?)\n## ", SKILL, re.S)
        self.assertIsNotNone(m)
        return flat(m.group(1))

    def test_light_path_drops_the_orchestration_overhead(self):
        light = self.section()
        for phrase in ("skip the task ledger", "`fsa-usage` calls", "detailed guide",
                       "A single focused check may run inline", "Skip manual `team-board` calls"):
            self.assertIn(phrase, light)
        self.assertIn("audit of your own diff still apply", light)

    def test_escalation_criteria_cover_risk_and_coordination(self):
        light = self.section()
        for trigger in ("delegated implementer", "carve-out", "more files than the budget", "migration",
                        "another session working on the same paths", "the user asks for tracking"):
            self.assertIn(trigger, light)

    def test_ledger_usage_and_team_board_rules_apply_to_the_full_path_only(self):
        lead = flat(LEAD)
        self.assertIn("On a full-path task, run the plugin's `scripts/fsa-usage`", lead)
        self.assertIn("run `team-board wait` yourself only when `FSA_WAIT_CLASSIFIER=off`", lead)
        self.assertIn("When a full-path task ends, run", lead)
        self.assertIn("For full-path multi-step implementation, create and register", flat(SKILL))
        self.assertNotIn("team-board wait", flat(DOCTRINE))

    def test_verification_reuse_follows_d6(self):
        skill = flat(SKILL)
        self.assertNotIn("Reuse successful test-runner logs for unchanged code", skill)
        self.assertIn("inputs were protected for the whole run", skill)
        self.assertIn('report "reuse unavailable: shared tree"', skill)
        guide = flat((PLUGIN / "skills/task-flow/references/skill-guide.md").read_text())
        self.assertIn("never on a fingerprint alone", guide)

    def test_questions_and_research_skip_task_flow(self):
        self.assertIn("A question or web research that ends in an answer needs no task-flow load", flat(LEAD))


if __name__ == "__main__":
    unittest.main()
