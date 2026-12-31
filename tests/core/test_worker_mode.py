"""A dispatched worker session gets no lead text from any hook; the same calls do give a lead session text."""
import json
import os
import subprocess
import sys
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
            if event == "SessionStart":
                self.assertTrue(any(out for _, out in self.outputs(event, {})), event)
            for name, out in self.outputs(event, {"FSA_ROLE": "worker"}):
                with self.subTest(event=event, hook=name):
                    self.assertEqual(out, "")

    def test_the_users_words_and_controls_still_count_in_a_worker(self):
        env = {key: value for key, value in os.environ.items() if key not in ("FSA_IMPLEMENTER_RUN", "CLAUDE_CODE_SESSION_ID")}
        env.update(HOME=str(self.home), FSA_ROLE="worker", FSA_TASKS_DIR=str(self.home / "tasks"),
                   FSA_STOP_GUARD_DIR=str(self.home / "guard"))

        def run(*command, **payload):
            result = subprocess.run(command, input=json.dumps({"cwd": str(self.repo), "session_id": "w", **payload}),
                                    text=True, capture_output=True, cwd=self.repo, env=env, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        codex = [sys.executable, str(ROOT / "plugins/fullstack-agents-codex/scripts/hook.py")]
        hosts = ((["bash", str(PLUGIN / "hooks/stop-guard"), "prompt"], ["bash", str(PLUGIN / "hooks/session-task")]),
                 ([*codex, "prompt"], [*codex, "start"]))
        for number, (prompt, start) in enumerate(hosts, 1):
            with self.subTest(host=number):
                words = f"stop all work now, reason {number}"
                self.assertEqual(run(*prompt, prompt=words), "")
                run(sys.executable, str(PLUGIN / "scripts/fsa-task"), "control", "--root", str(self.repo), "--session", "w",
                    "set", "--kind", "pause", "--scope", "project", "--request", f"R{number}", "--quote", words)
                self.assertIn(f"C{number}", run(*start, source="startup"))

    def test_a_workers_brief_is_not_the_users_but_words_typed_later_are(self):
        brief = self.home / "brief.md"
        brief.write_text("Do not deploy anything. Stop all work now.\n")
        env = {**os.environ, "HOME": str(self.home), "FSA_ROLE": "worker", "FSA_BRIEF": str(brief),
               "FSA_TASKS_DIR": str(self.home / "tasks"), "FSA_STOP_GUARD_DIR": str(self.home / "guard")}
        env = {key: value for key, value in env.items() if key not in ("FSA_IMPLEMENTER_RUN", "CLAUDE_CODE_SESSION_ID")}
        for text, count in ((brief.read_text(), 0), ("stop all work now", 1)):
            for hook in ("stop-guard", "deploy-hold"):
                subprocess.run(["bash", str(PLUGIN / "hooks" / hook), "prompt"], text=True, check=True, env=env,
                               cwd=self.repo, capture_output=True,
                               input=json.dumps({"cwd": str(self.repo), "session_id": "w", "prompt": text}))
            logs = "".join(path.read_text() for path in (self.home / "tasks").rglob("*.jsonl"))
            self.assertEqual(logs.count("request.received"), count, logs)

    def test_the_worker_agent_is_small_and_never_leads(self):
        text = (PLUGIN / "agents/lead/worker.md").read_text()
        self.assertLess(len(text.encode()), 2500)
        self.assertNotIn("session lead.", text)
        self.assertNotRegex(text.split("---")[1], r"tools:.*\b(Agent|Task)\b")


if __name__ == "__main__":
    unittest.main()
