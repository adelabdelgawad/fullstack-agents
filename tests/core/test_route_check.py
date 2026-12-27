"""Routing table, stored overrides, worker instances, and the check before and after a T3 delegation."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents"
sys.path.insert(0, str(PLUGIN / "scripts/lib"))
import route_check
import t3_routing

SOL = {"model": "gpt-6.2-sol", "options": {"reasoningEffort": "medium"}}
ASTRA = {"model": "gpt-6.3-astra", "options": {"reasoningEffort": "medium"}}
OPUS = {"model": "claude-opus-5-6", "options": {"effort": "medium"}}


class RouteCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = {key: value for key, value in os.environ.items() if key not in ("T3CODE_HOME", "FSA_ROLE")}
        patcher = patch.dict(os.environ, {**env, "HOME": tmp.name, "T3CODE_THREAD_ID": "t1"}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def gate(self, target=None, task="Do it", **fields):
        call = {"task": task, **fields, **({"target": target} if target else {})}
        return route_check.gate({"cwd": str(self.home), "tool_input": call})


class TableTests(RouteCase):
    def test_stored_overrides_keep_their_model_and_move_their_complex_row(self):
        for scope, task, alias in (("project", "research", "sonnet"), ("project", "code", "sonnet"),
                                   ("session", "test", "luna"), ("session", "operate", "sol")):
            t3_routing.change(self.home, scope, task, alias)
        (t3_routing.locations(self.home)["session"] / "explicit-t3-targets.json").write_text("{}")
        rows = t3_routing.effective(self.home)
        self.assertEqual((rows["research"], rows["code"], rows["test"], rows["operate"]),
                         (("sonnet", "project"), ("sonnet", "project"), ("luna", "session"), ("sol", "session")))
        self.assertEqual((rows["code-complex"], rows["research-complex"]), (("sonnet", "project"), ("sonnet", "project")))
        t3_routing.change(self.home, "project", "code-complex", "opus")
        self.assertEqual(t3_routing.effective(self.home)["code-complex"], ("opus", "project"))

    def test_a_project_route_applies_in_its_subfolders_and_an_older_key_is_still_read(self):
        repo, sub = self.home / "repo", self.home / "repo/sub"
        sub.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        t3_routing.change(repo, "project", "code", "opus")
        self.assertEqual(t3_routing.effective(sub)["code"], ("opus", "project"))
        projects = next((self.home / ".fullstack-agents/t3-routing").glob("*/projects"))
        older = projects / hashlib.sha256(str(sub.resolve()).encode()).hexdigest()
        older.mkdir()
        (older / "test").write_text("sonnet")
        self.assertEqual(t3_routing.effective(sub)["test"], ("sonnet", "project"))
        t3_routing.change(sub, "project", "test", None)
        self.assertEqual(t3_routing.effective(sub)["test"][1], "FSA")

    def test_a_worker_instance_that_cannot_run_children_is_not_used(self):
        host = self.capabilities("codex", "codexWorker")
        host["providers"][1]["canRunChildTask"] = False
        self.assertEqual(t3_routing.checked_target("design", "astra", host)["target"]["providerInstanceId"], "codex")

    def test_a_worker_instance_without_the_model_or_effort_falls_back_to_the_built_in(self):
        for models in ([], [{"id": "gpt-6.3-astra", "options": [{"id": "reasoningEffort", "values": ["medium"]}]}]):
            with self.subTest(models=models):
                host = self.capabilities("codex", "codexWorker")
                host["providers"][1]["models"] = models
                self.assertEqual(t3_routing.checked_target("design", "astra", host)["target"]["providerInstanceId"], "codex")

    def capabilities(self, *names, driver="codex"):
        options = [{"id": "reasoningEffort", "values": ["medium", "high"]}]
        return {"inheritedProviderInstanceId": "claudeAgent", "providers": [
            {"providerInstanceId": name, "driverKind": driver if name == "codexWorker" else "codex", "canRunChildTask": True,
             "canRunCrossProviderChildTask": True, "models": [{"id": "gpt-6.3-astra", "options": options}]}
            for name in names]}

    def test_checked_target_uses_the_rows_effort_and_prefers_the_worker_instance(self):
        for names, driver, expected in ((("codex",), "codex", "codex"), (("codex", "codexWorker"), "codex", "codexWorker"),
                                        (("codex", "codexWorker"), "other", "codex")):
            with self.subTest(names=names, driver=driver):
                spec = t3_routing.checked_target("design", "astra", self.capabilities(*names, driver=driver))["target"]
                self.assertEqual((spec["providerInstanceId"], spec["options"]), (expected, {"reasoningEffort": "high"}))


class GateTests(RouteCase):
    def test_the_route_line_selects_one_row(self):
        self.assertEqual(self.gate(SOL, "ROUTE: code\nDo it"), ("", ""))
        self.assertIn("gpt-6.2-sol at medium", self.gate(ASTRA, "ROUTE: code\nDo it")[0])
        self.assertEqual(self.gate(ASTRA, "ROUTE: code-complex\nDo it"), ("", ""))
        with self.assertRaisesRegex(ValueError, "Unknown ROUTE"):
            self.gate(SOL, "ROUTE: coding\nDo it")

    def test_a_role_allows_any_of_its_rows(self):
        for target in (SOL, ASTRA):
            self.assertEqual(self.gate(target, role="implementation"), ("", ""))
        self.assertIn("BLOCKED", self.gate(OPUS, role="implementation")[0])

    def test_effort_and_inheritance_count_as_differences(self):
        high = {**SOL, "options": {"reasoningEffort": "high"}}
        for target in (high, {"model": SOL["model"]}, None):
            with self.subTest(target=target):
                self.assertIn("BLOCKED", self.gate(target, "ROUTE: code")[0])

    def test_an_owner_override_passes_only_with_a_quote(self):
        self.assertIn("OWNER OVERRIDE", self.gate(OPUS, "ROUTE: code\nOWNER OVERRIDE: use Opus for this")[1])
        self.assertIn("BLOCKED", self.gate(OPUS, "ROUTE: code\nOWNER OVERRIDE:\nDo it")[0])

    def test_no_route_and_no_role_must_still_match_the_table(self):
        self.assertEqual(self.gate(OPUS), ("", ""))
        self.assertIn("BLOCKED", self.gate({"model": "claude-fable-5-1", "options": {"effort": "max"}})[0])

    def test_a_route_of_another_role_is_refused(self):
        with self.assertRaisesRegex(ValueError, "belongs to role"):
            self.gate(OPUS, "ROUTE: audit\nDo it", role="implementation")

    def test_a_stored_override_moves_the_expected_model(self):
        t3_routing.change(self.home, "session", "code", "opus")
        self.assertEqual(self.gate(OPUS, "ROUTE: code"), ("", ""))
        self.assertIn("BLOCKED", self.gate(SOL, "ROUTE: code")[0])

    def test_the_wired_hook_refuses_with_exit_2(self):
        call = {"cwd": str(self.home), "tool_input": {"task": "ROUTE: test", "target": OPUS}}
        for target, code in ((OPUS, 2), ({"model": "gpt-6-luna", "options": {"reasoningEffort": "medium"}}, 0)):
            call["tool_input"]["target"] = target
            result = subprocess.run(["bash", str(PLUGIN / "hooks/route-check")], input=json.dumps(call), text=True,
                                    capture_output=True, check=False)
            self.assertEqual((result.returncode, "BLOCKED" in result.stderr), (code, code == 2), result.stderr)


class NativeTests(RouteCase):
    def native(self, **tool_input):
        return route_check.native({"cwd": str(self.home), "tool_input": {"prompt": "Do it", **tool_input}})[0]

    def test_the_agents_own_model_counts_when_the_call_names_none(self):
        runner = {"subagent_type": "fullstack-agents:test-runner"}
        self.assertIn("haiku", self.native(**runner))
        t3_routing.change(self.home, "session", "test", "haiku")
        self.assertEqual(self.native(**runner), "")
        self.assertTrue(self.native(**runner, model="fable"))
        self.assertTrue(self.native(subagent_type="general-purpose"))

    def test_a_context_suffix_does_not_change_the_model(self):
        self.assertEqual(self.native(model="claude-opus-5-6[1m]"), self.native(model="claude-opus-5-6"))
        self.assertEqual(self.native(model="claude-opus-5-6[1m]"), "")


class AuditTests(RouteCase):
    def audit(self, **record):
        return route_check.audit({"task": "code", "requested": SOL, **record}, self.home)

    def test_reported_model_must_match_the_request_and_the_route(self):
        self.assertTrue(self.audit(reported="gpt-6.2-sol")[1])
        self.assertFalse(self.audit(reported="gpt-6.3-astra")[1])
        self.assertFalse(self.audit(requested=ASTRA, reported="gpt-6.3-astra")[1])
        self.assertTrue(self.audit(requested=ASTRA, reported="gpt-6.3-astra", override="use astra")[1])

    def test_models_come_from_both_transcript_formats(self):
        path = self.home / "run.jsonl"
        path.write_text('{"type":"turn_context","payload":{"model":"gpt-6.2-sol"}}\nnot json\n')
        self.assertTrue(self.audit(transcript=str(path))[1])
        path.write_text('{"type":"assistant","message":{"model":"<synthetic>"}}\n'
                        '{"type":"assistant","message":{"model":"claude-opus-5-6"}}\n')
        self.assertIn("claude-opus-5-6 | NO", self.audit(transcript=str(path))[0])
        path.write_text("")
        self.assertIn("none found | NO", self.audit(transcript=str(path))[0])


if __name__ == "__main__":
    unittest.main()
