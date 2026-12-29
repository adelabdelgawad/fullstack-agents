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

HEAD = "UNIT: U1\nREPORT: /tmp/u1.md\n"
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

    def gate(self, target=None, task="ROUTE: code", head=HEAD, **fields):
        call = {"task": head + task, **fields, **({"target": target} if target else {})}
        return route_check.gate({"cwd": str(self.home), "tool_input": call})


class TableTests(RouteCase):
    def test_a_choice_keeps_its_effort_and_leaves_the_complex_row_alone(self):
        for scope, task, alias in (("project", "research", "sonnet"), ("project", "code", "sonnet"),
                                   ("session", "test", "luna"), ("session", "operate", "sol")):
            t3_routing.change(self.home, scope, task, alias)
        (t3_routing.locations(self.home)["session"] / "explicit-t3-targets.json").write_text("{}")
        rows = t3_routing.effective(self.home)
        self.assertEqual((rows["research"], rows["code"], rows["test"], rows["operate"]),
                         (("sonnet", "project"), ("sonnet", "project"), ("luna", "session"), ("sol", "session")))
        self.assertEqual((rows["code-complex"], rows["research-complex"]), (("astra", "FSA"), ("astra", "FSA")))
        t3_routing.change(self.home, "project", "operate", "sol", "low")
        self.assertEqual(t3_routing.efforts(self.home)["operate"], "medium")  # the session row is nearer
        t3_routing.change(self.home, "session", "operate", None)
        self.assertEqual(t3_routing.efforts(self.home)["operate"], "low")

    def test_a_refused_choice_is_reported_and_applies_once_the_model_exists(self):
        t3_routing.change(self.home, "project", "code", "opus")
        with self.assertRaisesRegex(ValueError, "NOT ACTIVE.*stays on opus"):
            t3_routing.change(self.home, "project", "code", "nova", "high")
        self.assertEqual((t3_routing.effective(self.home)["code"], t3_routing.efforts(self.home)["code"]),
                         (("opus", "project"), "medium"))
        self.assertIn("code=nova high (project) is NOT active", t3_routing.note({"cwd": str(self.home), "prompt": "x"}))
        with patch.dict(t3_routing.MODELS, nova=("codex", "gpt-nova")):
            self.assertEqual((t3_routing.effective(self.home)["code"], t3_routing.efforts(self.home)["code"]),
                             (("nova", "project"), "high"))
        t3_routing.change(self.home, "project", "code", "sol")
        self.assertEqual(t3_routing.refused_choices(self.home), [])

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

    def test_a_brief_without_its_lines_is_refused_once_with_all_of_them(self):
        for target, brief, head in ((SOL, "Do it", ""), (OPUS, "OWNER OVERRIDE: use Opus", "")):
            with self.subTest(brief=brief), self.assertRaisesRegex(ValueError, "ROUTE, UNIT, REPORT line"):
                self.gate(target, brief, head, role="implementation")
        with self.assertRaisesRegex(ValueError, "lacks its REPORT line"):
            self.gate(SOL, "ROUTE: code\nREPORT: file:line and value", "UNIT: U1\n")
        self.assertEqual(self.gate(OPUS, "ROUTE: plan", "UNIT: U1\n"), ("", ""))
        self.assertEqual(self.gate(SOL, head="UNIT: U1\nREPORT: C:\\work\\u1.md\n"), ("", ""))

    def test_effort_and_inheritance_count_as_differences(self):
        high = {**SOL, "options": {"reasoningEffort": "high"}}
        for target in (high, {"model": SOL["model"]}, None):
            with self.subTest(target=target):
                self.assertIn("BLOCKED", self.gate(target, "ROUTE: code")[0])

    def test_an_owner_override_passes_only_with_a_quote(self):
        self.assertIn("OWNER OVERRIDE", self.gate(OPUS, "ROUTE: code\nOWNER OVERRIDE: use Opus for this")[1])
        self.assertIn("BLOCKED", self.gate(OPUS, "ROUTE: code\nOWNER OVERRIDE:\nDo it")[0])

    def test_a_route_of_another_role_is_refused(self):
        with self.assertRaisesRegex(ValueError, "belongs to role"):
            self.gate(OPUS, "ROUTE: audit\nDo it", role="implementation")

    def test_a_stored_override_moves_the_expected_model(self):
        t3_routing.change(self.home, "session", "code", "opus")
        self.assertEqual(self.gate(OPUS, "ROUTE: code"), ("", ""))
        self.assertIn("BLOCKED", self.gate(SOL, "ROUTE: code")[0])
        t3_routing.change(self.home, "session", "code", "sol", "low")
        self.assertIn("sol at low", self.gate(SOL, "ROUTE: code")[0])

    def test_the_wired_hook_refuses_with_exit_2(self):
        call = {"cwd": str(self.home), "tool_input": {"task": HEAD + "ROUTE: test", "target": OPUS}}
        for target, code in ((OPUS, 2), ({"model": "gpt-6-luna", "options": {"reasoningEffort": "medium"}}, 0)):
            call["tool_input"]["target"] = target
            result = subprocess.run(["bash", str(PLUGIN / "hooks/route-check")], input=json.dumps(call), text=True,
                                    capture_output=True, check=False)
            self.assertEqual((result.returncode, "BLOCKED" in result.stderr), (code, code == 2), result.stderr)

    def test_the_codex_hook_applies_the_routes_of_its_thread(self):
        call = {"cwd": str(self.home), "session_id": "codex-1", "tool_input": {"task": HEAD + "ROUTE: code", "target": SOL}}
        def hook():
            env = {key: value for key, value in os.environ.items() if key != "T3CODE_THREAD_ID"}
            return subprocess.run([sys.executable, str(PLUGIN.parents[1] / "integrations/codex/scripts/hook.py"), "pre"],
                                  input=json.dumps(call), env=env, text=True, capture_output=True, check=False)
        self.assertIn("own routes are not known yet", hook().stderr)
        with patch.dict(os.environ, CODEX_THREAD_ID="codex-1"):
            t3_routing.cli(["status"], self.home)
            self.assertEqual(hook().returncode, 0)
            t3_routing.cli(["set", "session", "code", "opus"], self.home)
            links = t3_routing.codex_link("codex-1").parent
            links.chmod(0o500)  # a linked session needs no second write
            self.addCleanup(links.chmod, 0o700)
            with patch("sys.stderr") as warned:
                t3_routing.cli(["status"], self.home)
            warned.write.assert_not_called()
        self.assertIn("opus-5-6 at medium", hook().stderr)
        call["tool_input"]["task"] = "Do it"
        self.assertEqual(hook().returncode, 2)


class NativeTests(RouteCase):
    def native(self, route="audit", **tool_input):
        return route_check.native({"cwd": str(self.home), "tool_input": {"prompt": f"ROUTE: {route}", **tool_input}})[0]

    def test_the_agents_own_model_counts_when_the_call_names_none(self):
        runner = {"subagent_type": "fullstack-agents:test-runner", "route": "test"}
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
