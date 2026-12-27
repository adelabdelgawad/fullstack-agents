"""A dispatched worker session gets no lead text from any hook; the same calls do give a lead session text."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins/fullstack-agents"
HOOKS = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
PROMPT = "Fix the failing FastAPI router test and refactor the Next.js table page that shows the wrong totals"
# Not lead text: the deploy hold is a safeguard, and plugin-repin only speaks about a moved release.
SAFEGUARDS = {"deploy-hold", "plugin-repin"}


class WorkerModeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        (self.repo / ".claude").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "Cargo.toml").write_text("[workspace]\n")
        self.home = Path(tmp.name)

    def outputs(self, event, role):
        drop = ("FSA_ROLE", "FSA_IMPLEMENTER_RUN", "HERDR_PANE_ID", "TMUX_PANE")
        env = {key: value for key, value in os.environ.items() if key not in drop}
        env.update(HOME=str(self.home), T3CODE_THREAD_ID="t1", FSA_STATE_HOME=str(self.home / "state"), **role)
        payload = json.dumps({"session_id": "s1", "source": "startup", "cwd": str(self.repo), "prompt": PROMPT,
                              "hook_event_name": event})
        for group in HOOKS[event]:
            for hook in group["hooks"]:
                name, *args = hook["command"].split('" ')[-1].split()
                if name in SAFEGUARDS:
                    continue
                result = subprocess.run(["bash", str(PLUGIN / "hooks" / name), *args], input=payload, text=True,
                                        capture_output=True, cwd=self.repo, env=env, check=False)
                self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")
                yield name, result.stdout

    def test_worker_sessions_get_no_lead_text(self):
        for event in ("SessionStart", "UserPromptSubmit"):
            self.assertTrue(any(out for _, out in self.outputs(event, {})), event)
            for name, out in self.outputs(event, {"FSA_ROLE": "worker"}):
                with self.subTest(event=event, hook=name):
                    self.assertEqual(out, "")

    def test_the_worker_agent_is_small_and_never_leads(self):
        text = (PLUGIN / "agents/lead/worker.md").read_text()
        self.assertLess(len(text.encode()), 2500)
        self.assertNotIn("session lead.", text)
        self.assertNotRegex(text.split("---")[1], r"tools:.*\b(Agent|Task)\b")


if __name__ == "__main__":
    unittest.main()
