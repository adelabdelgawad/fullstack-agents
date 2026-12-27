"""P6: the three tiers are defined once, escalate on stated criteria, and every always-loaded source agrees."""
import re
import unittest

from dispatch_support import SCRIPTS

PLUGIN = SCRIPTS.parent
SKILL = (PLUGIN / "skills/task-flow/SKILL.md").read_text()
LEAD = (PLUGIN / "agents/lead/fullstack-agent.md").read_text()
DOCTRINE = (PLUGIN / "hooks/session-doctrine.md").read_text()
CODEX_SKILL = (PLUGIN.parents[1] / "integrations/codex/skills/task-flow/SKILL.md").read_text()
TRIGGERS = ("delegated implementer", "carve-out", "more files than the budget", "migration",
            "another session working on the same paths", "the user asks for tracking")


def flat(text):
    return " ".join(text.split())


def section(skill):
    return flat(re.search(r"## Three tiers\n(.*?)\n## ", skill, re.DOTALL)[1])


class WorkflowPathTests(unittest.TestCase):
    def test_simple_and_medium_drop_the_orchestration_overhead(self):
        tiers = section(SKILL)
        self.assertIn("Simple and medium work skip the ledger, `fsa-usage` calls, the detailed guide", tiers)
        self.assertIn("| Tracking | None | The native task list only | The repository ledger only |", tiers)
        self.assertIn("audit of your own diff still apply", tiers)

    def test_escalation_criteria_cover_risk_and_coordination(self):
        for name, skill in (("claude", SKILL), ("codex", CODEX_SKILL)):
            for trigger in TRIGGERS:
                with self.subTest(skill=name, trigger=trigger):
                    self.assertIn(trigger, section(skill))

    def test_every_always_loaded_source_names_the_tiers_and_no_retired_path(self):
        for name, text in (("lead", LEAD), ("doctrine", DOCTRINE), ("skill", section(SKILL)), ("codex", section(CODEX_SKILL))):
            with self.subTest(source=name):
                for tier in ("simple", "medium", "complex"):
                    self.assertIn(tier, text.lower())
                self.assertNotRegex(text, r"(?i)light path|full[- ]path|dashboard|workflow pane")
        self.assertIn("Never keep two stores for one task", flat(LEAD))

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
