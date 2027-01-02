"""The three levels follow risk, light work stays light, and every always-loaded source agrees."""
import re
import unittest

from dispatch_support import SCRIPTS

PLUGIN = SCRIPTS.parent
SKILL = (PLUGIN / "skills/task-flow/SKILL.md").read_text()
LEAD = (PLUGIN / "agents/lead/fullstack-agent.md").read_text()
DOCTRINE = (PLUGIN / "hooks/session-doctrine.md").read_text()
CODEX_SKILL = (PLUGIN.parents[1] / "integrations/codex/skills/task-flow/SKILL.md").read_text()
CODEX_GUIDE = (PLUGIN.parents[1] / "integrations/codex/AGENTS.md").read_text()
CRITICAL = ("authentication", "authorization", "data integrity", "destructive migrations", "production infrastructure",
            "engine behaviour", "complex architecture")


def flat(text):
    return " ".join(text.split())


def section(skill):
    return flat(re.search(r"## Three levels\n(.*?)\n## ", skill, re.DOTALL)[1])


class WorkflowPathTests(unittest.TestCase):
    def test_light_work_needs_no_plan_delegation_review_or_suite(self):
        for name, skill in (("claude", SKILL), ("codex", CODEX_SKILL)):
            with self.subTest(skill=name):
                levels = section(skill)
                self.assertIn("| Plan | None |", levels)
                self.assertIn("| Checks | The closest check of what changed, once |", levels)
                self.assertIn("| Review | Read your own diff |", levels)
                self.assertIn("File count, line count, the folder or the project name never set the level by themselves", levels)
        for text in (LEAD, CODEX_GUIDE):
            self.assertIn("no plan document, delegation,", flat(text))

    def test_tracking_and_delegation_follow_their_own_trigger(self):
        for name, skill in (("claude", SKILL), ("codex", CODEX_SKILL)):
            with self.subTest(skill=name):
                self.assertIn("These follow their own trigger, not the level", section(skill))
                self.assertIn("explicit project or user requirements apply at every level", section(skill))

    def test_recurring_checks_keep_a_bounded_checkpoint(self):
        for guide in (SKILL, (PLUGIN.parents[1] / "integrations/codex/AGENTS.md").read_text()):
            self.assertIn("at most ten lines", flat(guide))
            self.assertIn("Keep ordinary coding and short watches in the current session", flat(guide))

    def test_sensitive_work_stays_critical_everywhere(self):
        for name, text in (("claude", section(SKILL)), ("codex", section(CODEX_SKILL)), ("lead", LEAD), ("codex guide", CODEX_GUIDE)):
            for risk in CRITICAL:
                with self.subTest(source=name, risk=risk):
                    self.assertIn(risk, flat(text))

    def test_every_always_loaded_source_names_the_levels_and_no_retired_scheme(self):
        for name, text in (("lead", LEAD), ("doctrine", DOCTRINE), ("skill", SKILL), ("codex", CODEX_SKILL), ("codex guide", CODEX_GUIDE)):
            with self.subTest(source=name):
                for level in ("light", "standard", "critical"):
                    self.assertIn(level, text.lower())
                self.assertNotRegex(text, r"(?i)light path|full[- ]path|dashboard|workflow pane|three tiers|complex[- ](tier|work|task)")
        self.assertIn("Never keep two stores for one task", flat(LEAD))

    def test_both_editions_share_one_proof_and_review_rule(self):
        rule = flat(re.search(r"^## Proof and review\n.*?(?=^## )", SKILL, re.S | re.M)[0])
        generated = PLUGIN.parent / "fullstack-agents-codex/skills/fullstack-agents-task-flow/SKILL.md"
        self.assertIn(rule.replace("fsa-task", "scripts/tasks.py"), flat(generated.read_text()))
        self.assertIn("A pass stays valid until something it depends on changes", rule)
        self.assertIn("An approval or final review that the user, the project or CI requires always stands", rule)
        for text in (SKILL, CODEX_SKILL, LEAD, (PLUGIN / "skills/task-flow/references/skill-guide.md").read_text()):
            self.assertNotRegex(text, "isolated-context|reuse unavailable|D6")

    def test_questions_and_research_skip_task_flow(self):
        self.assertIn("A light change, a question or web research that ends in an answer needs no task-flow load", flat(LEAD))


if __name__ == "__main__":
    unittest.main()
