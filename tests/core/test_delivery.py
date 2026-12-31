"""Real task CLIs and both host adapters. The IVR events are synthetic gate fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2] / "plugins"
CLAUDE = Path(os.getenv("FSA_TEST_CLAUDE", BASE / "fullstack-agents")) / "scripts"
CODEX = Path(os.getenv("FSA_TEST_CODEX", BASE / "fullstack-agents-codex")) / "scripts"
REQUEST = "End-to-end redial of the same enrollment"
LINE = "E2E PASS enrollment=17 attempts=2"


class Delivery(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.env = dict(os.environ, HOME=scratch.name, FSA_TASKS_DIR=str(self.root / "registry"),
                        FSA_STOP_GUARD_DIR=str(self.root / "guard"), CODEX_THREAD_ID="lead")
        self.env.pop("FSA_ROLE", None)
        self.env.pop("CLAUDE_CODE_SESSION_ID", None)
        self.call("git", "init", "-q")
        (self.root / "user.md").write_text(REQUEST)
        (self.root / "events").write_text("17 17")
        (self.root / "scenario.py").write_text(
            "ids = open('events').read().split()\n"
            "for i in sorted(set(ids)): print(f'E2E PASS enrollment={i} attempts={ids.count(i)}')\n")
        self.call("git", "add", "events", "scenario.py")
        self.call("git", "-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "fixture")
        self.task("init", "--task", "M5|in_progress|Redial|")
        spec = {"kind": "code", "scope": {"paths": ["scenario.py", "events"],
                "dependencies_none": "standard library", "rationale": "read all events"},
                "criteria": [{"id": "AC1", "text": REQUEST, "checks": ["C1"]}],
                "checks": {"C1": {"method": "command", "command": "python3 scenario.py",
                                   "expect": {"patterns": ["E2E PASS"]}}}}
        self.task("accept", "--id", "M5", "--input", "-", data=spec)
        self.rule = {"source": "file:user.md", "quote": REQUEST, "row": "M5", "criterion": "AC1",
                     "implementation": ["scenario.py"], "proof": {"e2e": {"check": "C1", "observed": LINE}}}
        self.task("delivery", "--input", "-", data={"retry": self.rule})

    def call(self, *cmd, data=None, error=None):
        result = subprocess.run(cmd, cwd=self.root, env=self.env, text=True, capture_output=True,
                                input=json.dumps(data) if data else None)
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def task(self, name, *args, **opts):
        return self.call(sys.executable, CLAUDE / "fsa-task", name, "--root", self.root,
                         "--file", "task.md", "--session", "lead", *args, **opts)

    def check(self, *args):
        self.call(sys.executable, CODEX / "tasks.py", "check", "run", "--root", self.root, "--file",
                  "task.md", "--id", "M5", "--check", "C1", "--log", self.root / "run.log", *args)

    def phases(self, error=None):
        self.call(sys.executable, CLAUDE / "team-board", "--session", "lead", "--board", self.root / "board",
                  "phase", "complete", error=error)
        self.call(sys.executable, CODEX / "phase.py", "--root", self.root, "--phase", "complete", error=error)

    def stops(self, claim, blocked=True):
        for hook in (CLAUDE / "fsa-stop-guard", CODEX / "hook.py"):
            output = self.call(sys.executable, hook, "stop", data={"cwd": str(self.root),
                "session_id": "lead", "last_assistant_message": claim})
            if blocked:
                self.assertIn("Completion rejected", output, hook)
            else:
                self.assertFalse(output.strip(), output)

    def test_substitute_and_premature_claim_rejected(self):
        (self.root / "events").write_text("17 18")
        self.check()
        self.task("delivery", error="observation missing")
        self.stops("Progress — M0–M5 implemented and committed")
        self.phases("cannot complete")

    def test_original_and_approval(self):
        self.rule["proof"]["unit"] = self.rule["proof"].pop("e2e")
        self.task("delivery", "--input", "-", data={"retry": self.rule}, error="unit checks")
        self.rule["proof"]["e2e"] = self.rule["proof"].pop("unit")
        self.rule["quote"] = "redial"
        self.task("delivery", "--input", "-", data={"retry": self.rule}, error="later user approval")
        (self.root / "user.md").write_text(REQUEST + " and crash recovery")
        self.task("delivery", error="original requirements changed")

    def test_captured_change_needs_affirmative_approval(self):
        self.rule["quote"] = "redial"
        for index, decision in enumerate(("Do not approve retry", "I approve retry"), 1):
            self.call(sys.executable, CODEX / "hook.py", "prompt", data={"cwd": str(self.root),
                "session_id": "lead", "prompt": decision})
            self.task("delivery", "--input", "-", "--approval", f"R{index}", "--reason", decision,
                      data={"retry": self.rule}, error="later user approval" if index == 1 else None)

    def test_codex_handoff_and_modified_response(self):
        with (self.root / "scenario.py").open("a") as stream:
            stream.write("assert len(set(ids)) == 1\n")
        self.check()
        (self.root / ".bashrc").write_text("alias cc='python3 auditor.py'\n")
        (self.root / "auditor.py").write_text(
            "import json, sys\n"
            "packet = json.loads(sys.stdin.read().split('\\n', 1)[1])['delivery']\n"
            "assert packet['original']['file:user.md'] == " + repr(REQUEST) + "\n"
            "assert packet['observations']['retry/e2e']['text'] == " + repr(LINE) + "\n"
            "print(json.dumps(dict(is_error=False, session_id='audit', structured_output=dict("
            "verdict='PASS', summary='checked', findings=[], coverage={'retry':'scenario.py retry/e2e'}))))\n")
        output = self.call(sys.executable, CODEX / "handoff.py", "--root", self.root,
                           "--plan", self.root / "user.md", "--files", "scenario.py", "--runs-dir", self.root)
        path = Path(json.loads(output)["handoff"])
        reply = path.with_name("claude.json")
        original = json.loads(reply.read_text())
        for change in ({"session_id": "lead"}, {"structured_output": {}}):
            reply.write_text(json.dumps({**original, **change}))
            self.task("delivery", "--review", path, error="does not match")
        reply.write_text(json.dumps(original))
        self.task("delivery", "--review", path)
        self.task("set", "--id", "M5", "--status", "done")
        self.phases()
        self.task("close")

    def test_review_both_hosts_and_stale_proof(self):
        self.check()
        packet = json.loads(self.task("delivery"))
        self.assertEqual(packet["original"]["file:user.md"], REQUEST)
        done = ("set", "--id", "M5", "--status", "done")
        self.task(*done, error="independent review")
        review = {"reviewer": "lead", "delivery_digest": packet["delivery_digest"],
                  "verdict": "PASS", "findings": [], "coverage": {}}
        standalone = self.root / "pass.json"
        standalone.write_text(json.dumps(review))
        self.task("delivery", "--review", standalone, error="supply handoff")
        folder = self.root / "lead/subagents"
        folder.mkdir(parents=True)
        transcript = folder / "agent-reviewer.jsonl"
        transcript.with_suffix(".meta.json").write_text(json.dumps({"agentType": "fullstack-agents:diff-reviewer"}))

        def submit(error=None):
            transcript.write_text(json.dumps({"type": "assistant", "agentId": review["reviewer"], "isSidechain": True,
                "message": {"content": [{"type": "text", "text": json.dumps(review)}]}}))
            self.task("delivery", "--review", transcript, error=error)

        submit("independent reviewer")
        review["reviewer"] = "reviewer"
        submit("cover every")
        review["coverage"]["retry"] = "scenario.py retry/e2e counted the same enrollment twice"
        submit()
        self.task(*done)
        self.phases()
        self.stops("Task complete", False)
        self.stops("Production-ready")
        original = transcript.read_bytes()
        transcript.write_text("{}")
        self.phases("review artifact missing or changed")
        transcript.write_bytes(original)
        (self.root / "run.log").write_text("unit tests passed")
        self.phases("evidence missing or altered")
        self.stops("Task complete")

    def test_rerunning_an_unchanged_check_keeps_the_review_valid(self):
        self.check()
        before = json.loads(self.task("delivery"))
        time.sleep(1.1)
        self.check("--fresh")
        after = json.loads(self.task("delivery"))
        self.assertNotEqual([c["run"] for c in before["checks"].values()], [c["run"] for c in after["checks"].values()])
        self.assertEqual(before["delivery_digest"], after["delivery_digest"])
        with patch.dict(self.env, {"SQLX_OFFLINE": "changed"}):
            self.check()
            self.assertNotEqual(after["delivery_digest"], json.loads(self.task("delivery"))["delivery_digest"])

    def say(self, session, text):
        self.call(sys.executable, CODEX / "hook.py", "prompt",
                  data={"cwd": str(self.root), "session_id": session, "prompt": text})

    def test_requests_of_every_handed_over_session_count(self):
        self.check()
        self.task("adopt", "--from", "lead", "--takeover", "lead", "--session", "b")
        self.say("b", "Also cover the cancelled enrollment")
        self.task("adopt", "--from", "b", "--takeover", "b", "--session", "c")
        self.task("delivery", "--session", "c", error="later user request R1")

    def test_confirming_later_requests_needs_a_reason_and_makes_a_review_stale(self):
        self.check()
        before = json.loads(self.task("delivery"))["delivery_digest"]
        self.say("lead", "Also cover the cancelled enrollment")
        again = ("delivery", "--input", "-")
        self.task(*again, data={"retry": self.rule}, error="R1 are not in the requirements")
        self.task(*again, "--reason", "same scenario", data={"retry": self.rule})
        packet = json.loads(self.task("delivery"))
        self.assertNotEqual(packet["delivery_digest"], before)
        self.assertEqual([(entry["requests"], entry["reason"], entry["texts"]) for entry in packet["confirmed"]],
                         [(["R1"], "same scenario", {"R1": "Also cover the cancelled enrollment"})])

    def test_a_t3_review_child_is_accepted_only_as_an_independent_reviewer_of_this_packet(self):
        self.check()
        digest = json.loads(self.task("delivery"))["delivery_digest"]
        verdict = json.dumps({"delivery_digest": digest, "verdict": "PASS", "findings": [],
                              "coverage": {"retry": "scenario.py retry/e2e counted one enrollment twice"}})
        marker = '[T3 Code: the agent in T3 thread "t" sent this message, not the user.]'

        def claude(child, brief):
            return [{"type": kind, "sessionId": child, "message": {"role": kind, "content": content}} for kind, content in
                    (("user", brief), ("assistant", [{"type": "text", "text": verdict}]))]

        def codex(child, brief):
            return [{"type": "session_meta", "payload": {"id": child}},
                    *({"type": "response_item", "payload": {"type": "message", "role": role, "content": [{"text": text}]}}
                      for role, text in (("user", brief), ("assistant", verdict)))]

        def submit(rows, name, error=None):
            path = self.root / f"{name}.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)))
            self.task("delivery", "--review", path, error=error)

        brief = f"{marker}\n\nROUTE: audit\nReview {digest}"
        for form in (claude, codex):
            with self.subTest(form=form.__name__):
                submit(form("child", brief), "rollout-other", "T3 review child")
                submit(form("child", f"Review {digest}"), "rollout-child", "T3 review child")
                submit(form("child", f"{marker}\nROUTE: audit\nReview 123"), "rollout-child", "does not name this delivery digest")
                submit(form("child", brief.replace("audit", "test")), "rollout-child", "ROUTE: audit or ROUTE: review")
                submit(form("child", "Implement the retry fix")[:-1] + form("child", brief), "rollout-child", "T3 review child")
                submit(form("lead", brief), "rollout-lead", "independent reviewer")
                rules = form("child", "# AGENTS.md instructions for /repo\n\nrules")[:-1] + form("child", brief)
                submit(rules, "rollout-child", None if form is codex else "T3 review child")
                submit(form("child", brief), "rollout-child")
        image = {"type": "user", "sessionId": "child", "message": {"role": "user", "content": [{"type": "image"}]}}
        submit([image, *claude("child", brief)], "rollout-child", "T3 review child")
        result = {"type": "user", "sessionId": "child",
                  "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}}
        submit([result, *claude("child", brief)], "rollout-child")



if __name__ == "__main__":
    unittest.main()
