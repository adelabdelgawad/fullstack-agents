"""Agent settings per session: the CTO default is copied at session start, the dispatcher and the Agent hook
read the session's own copy, and a later change to the default never reaches a running session."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from dispatch_support import SCRIPTS, DispatchCase

sys.path.insert(0, str(SCRIPTS / "lib"))
import agent_config  # noqa: E402

HOOK = SCRIPTS.parent / "hooks" / "agent-model"


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmp.name
        self.addCleanup(lambda: os.environ.pop("CLAUDE_CONFIG_DIR") if self.old is None
                        else os.environ.__setitem__("CLAUDE_CONFIG_DIR", self.old))

    def test_snapshot_copies_the_default_once_and_later_default_changes_do_not_reach_it(self):
        agent_config.save(None, {"implementer": "codex", "subagents": {"test-runner": "haiku"}})
        self.assertEqual(agent_config.snapshot("s1")["implementer"], "codex")
        agent_config.save(None, {"implementer": "grok"})
        self.assertEqual(agent_config.snapshot("s1")["implementer"], "codex")
        self.assertEqual(agent_config.snapshot("s2"), {"implementer": "grok"})

    def test_t3_new_sessions_use_live_routes_without_rewriting_existing_sessions(self):
        from unittest.mock import patch
        saved = agent_config.save(None, {"implementer": "codex", "models": {"codex_implement": "old"}})
        agent_config.snapshot("old")
        with patch.dict(os.environ, T3CODE_THREAD_ID="thread"):
            self.assertEqual(agent_config.snapshot("new"), {})
            self.assertEqual(agent_config.snapshot("old"), saved)
            self.assertEqual(agent_config.load(), saved)

    def test_inherit_copies_the_old_session_over_the_new_one(self):
        agent_config.save("old", {"implementer": "codex"})
        agent_config.save("new", {})
        self.assertEqual(agent_config.inherit("new", "old"), {"implementer": "codex"})
        self.assertEqual(agent_config.load("new"), {"implementer": "codex"})
        self.assertIsNone(agent_config.inherit("new", "never-had-settings"))
        self.assertEqual(agent_config.load("new"), {"implementer": "codex"})

    def test_a_session_without_a_file_has_no_settings(self):
        agent_config.save(None, {"implementer": "codex"})
        self.assertIsNone(agent_config.load("old-session"))

    def test_validation_drops_empty_values_and_refuses_bad_ones(self):
        self.assertEqual(agent_config.validate({"implementer": "", "models": {"codex_plan": ""}, "subagents": {}}), {})
        for bad in ({"implementer": "gpt"}, {"models": {"codex_plan": "x; rm -rf /"}}, {"models": {"nope": "m"}},
                    {"subagents": {"test-runner": "gpt-5"}}, {"subagents": {"evil": "haiku"}}, []):
            with self.assertRaises(ValueError):
                agent_config.validate(bad)
        with self.assertRaises(ValueError):
            agent_config.path_of("../escape")

    def test_env_lines_name_only_what_the_session_sets(self):
        cfg = {"implementer": "grok", "models": {"grok_implement": "xai/grok-5"}, "grok_scan": True}
        self.assertEqual(agent_config.env_lines(cfg),
                         ["FSA_IMPLEMENTER=grok", "FSA_GROK_MODEL_IMPLEMENT=xai/grok-5", "FSA_GROK_INVESTIGATE=1"])

    def test_set_implementer_switches_engine_and_its_implement_model_and_keeps_the_rest(self):
        agent_config.save("s1", {"implementer": "grok", "models": {"codex_plan": "gpt-x"}, "grok_scan": True})
        self.assertEqual(agent_config.set_implementer("s1", "codex"),
                         {"implementer": "codex", "models": {"codex_plan": "gpt-x", "codex_implement": "gpt-6.3-astra"},
                          "grok_scan": True})
        cfg = agent_config.set_implementer("s1", "claude")
        self.assertEqual((cfg["implementer"], cfg["models"]["claude_implement"]), ("claude", "claude-sonnet-5-6"))
        self.assertEqual(agent_config.load("s1"), cfg)
        self.assertEqual(agent_config.set_implementer("fresh", "codex")["implementer"], "codex")
        for bad in ("grok", "gpt", "", None, ["codex"]):
            with self.assertRaises(ValueError):
                agent_config.set_implementer("s1", bad)
        self.assertIn("gpt-6.3-astra", agent_config.model_choices()["codex"])

    def test_codex_choices_come_from_its_visible_models(self):
        from unittest.mock import patch
        (Path(self.tmp.name) / "models_cache.json").write_text(json.dumps({"models": [
            {"slug": "gpt-6-sol", "visibility": "list"}, {"slug": "gpt-reserve", "visibility": "hide"}]}))
        with patch.dict(os.environ, {"CODEX_HOME": self.tmp.name}):
            self.assertEqual(agent_config.model_choices()["codex"], ["gpt-6.3-astra", "gpt-6-sol"])
        with patch.dict(os.environ, {"CODEX_HOME": str(Path(self.tmp.name) / "none")}):
            self.assertIn("gpt-5.6-sol", agent_config.model_choices()["codex"])

    def test_current_session_prefers_the_dispatcher_pin(self):
        self.assertEqual(agent_config.current_session(
            {"FSA_SESSION_PIN": "/x/pins/session-abc.json", "CLAUDE_CODE_SESSION_ID": "other"}), "abc")
        self.assertEqual(agent_config.current_session({"CLAUDE_CODE_SESSION_ID": "cc"}), "cc")
        self.assertIsNone(agent_config.current_session({}))

    def test_implementer_cli_shows_and_switches_the_current_session(self):
        script = SCRIPTS / "lib" / "agent_config.py"
        env = {**os.environ, "FSA_SESSION_PIN": "", "CLAUDE_CODE_SESSION_ID": "s9"}
        env.pop("T3CODE_THREAD_ID", None)

        def cli(*args):
            return subprocess.run([sys.executable, "-I", str(script), "implementer", *args], capture_output=True,
                                  text=True, env=env, timeout=30)

        shown = cli()
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("implementer: codex", shown.stdout)
        self.assertFalse(agent_config.path_of("s9").exists())
        run = cli("Codex")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.splitlines(), ["session: s9", "implementer: codex", "implement model: gpt-6.3-astra"])
        self.assertEqual(agent_config.load("s9")["models"]["codex_implement"], "gpt-6.3-astra")
        self.assertEqual(cli("--session", "s8", "claude").stdout.splitlines()[1:],
                         ["implementer: claude", "implement model: claude-sonnet-5-6"])
        self.assertEqual(cli("grok").returncode, 1)
        env["CLAUDE_CODE_SESSION_ID"] = ""
        self.assertEqual(cli("codex").returncode, 2)

    def test_hook_sets_the_configured_subagent_model(self):
        agent_config.save("s1", {"subagents": {"bounded-extractor": "sonnet"}})
        event = {"session_id": "s1", "tool_input": {"subagent_type": "fullstack-agents:bounded-extractor", "prompt": "p"}}
        run = subprocess.run(["bash", str(HOOK)], input=json.dumps(event), capture_output=True, text=True,
                             env={**os.environ}, timeout=30)
        out = json.loads(run.stdout)["hookSpecificOutput"]
        self.assertEqual(out["updatedInput"], {**event["tool_input"], "model": "sonnet"})
        other = {"session_id": "s1", "tool_input": {"subagent_type": "Explore", "prompt": "p"}}
        run = subprocess.run(["bash", str(HOOK)], input=json.dumps(other), capture_output=True, text=True,
                             env={**os.environ}, timeout=30)
        self.assertEqual(run.stdout.strip(), "")


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.case = DispatchCase("codex")
        self.addCleanup(self.case.cleanup)
        self.config = self.case.base / "claude-config"
        self.case.brief.write_text("PLAN: none: test\nALLOWED_PATHS:\napp.py\n\nGOAL: x\n")

    def dispatch(self, cfg, **env):
        sessions = self.config / "fullstack-agents" / "agents"
        sessions.mkdir(parents=True, exist_ok=True)
        (sessions / "session-s1.json").write_text(json.dumps(cfg))
        pin = str(self.config / "fullstack-agents" / "pins" / "session-s1.json")
        result = self.case.dispatch(env={"CLAUDE_CONFIG_DIR": str(self.config), "FSA_SESSION_PIN": pin, **env})
        self.assertEqual(result.returncode, 0, result.stderr)
        runs = Path(self.case.manifest(result)["log"]).parent
        return json.loads((runs / f"{self.case.manifest(result)['run']}.meta.json").read_text())

    def test_cto_model_flag_applies_to_one_run_only(self):
        result = subprocess.run([str(SCRIPTS / "codex-task.sh"), "implement", str(self.case.brief),
                                 "--cto-model", "codex/gpt-6.1-sol"],
                                cwd=self.case.root, env={**self.case.env, "FSA_IMPLEMENTER": "claude"},
                                capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.case.manifest(result)["model"], "gpt-6.1-sol")
        self.assertFalse((self.case.home / ".claude/fullstack-agents/agents").exists())

    def test_session_settings_win_over_the_environment(self):
        meta = self.dispatch({"implementer": "codex", "models": {"codex_implement": "gpt-test-1"}},
                             FSA_IMPLEMENTER="claude", FSA_CODEX_MODEL_IMPLEMENT="gpt-env")
        self.assertEqual((meta["engine"], meta["model"], meta["requested"]["engine_source"]),
                         ("codex", "gpt-test-1", "session"))

    def test_without_session_settings_the_environment_still_applies(self):
        meta = self.dispatch({}, FSA_IMPLEMENTER="codex")
        self.assertEqual((meta["engine"], meta["requested"]["engine_source"]), ("codex", "env"))

    def route(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPTS / "lib/t3_routing.py"), *args], cwd=self.case.root,
                              env={**self.case.env, "T3CODE_THREAD_ID": "t1"}, capture_output=True, text=True, check=True)

    def test_t3_table_beats_session_settings_and_environment(self):
        saved = {"implementer": "codex", "models": {"codex_implement": "gpt-session"}}
        env = {"T3CODE_THREAD_ID": "t1", "FSA_IMPLEMENTER": "codex", "FSA_CODEX_MODEL_IMPLEMENT": "gpt-env",
               "FSA_CLAUDE_MODEL_IMPLEMENT": "claude-env"}
        for alias, engine, model in (("sonnet", "claude", "claude-sonnet-5-6"), ("astra", "codex", "gpt-6.3-astra")):
            self.route("set", "project", "code", alias)
            meta = self.dispatch(saved, **env)
            self.assertEqual((meta["engine"], meta["model"], meta["requested"]["engine_source"]), (engine, model, "route"))

    def test_t3_refuses_a_brief_or_flag_that_disagrees_with_the_table(self):
        self.route("set", "project", "code", "sonnet")
        t3 = {"T3CODE_THREAD_ID": "t1"}
        cto = subprocess.run([str(SCRIPTS / "codex-task.sh"), "implement", str(self.case.brief),
                              "--cto-model", "codex/gpt-6.3-astra"],
                             cwd=self.case.root, env={**self.case.env, **t3}, capture_output=True, text=True, timeout=90)
        self.case.brief.write_text("IMPLEMENTER: codex\n" + self.case.brief.read_text())
        for result in (cto, self.case.dispatch(env=t3)):
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("routing table sends code to claude/claude-sonnet-5-6", result.stderr)
        self.assertEqual(self.case.call_log(), [])

    def test_t3_scan_routed_to_claude_goes_to_delegation(self):
        self.route("set", "project", "research", "sonnet")
        result = self.case.dispatch(env={"T3CODE_THREAD_ID": "t1", "FSA_IMPLEMENTER": "codex",
                                         "FSA_CODEX_MODEL_INVESTIGATE": "gpt-env"}, mode="investigate")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Use T3 delegation for research", result.stderr)

    def test_t3_implementer_command_reads_and_sets_the_table(self):
        self.route("set", "project", "code", "sonnet")
        def cli(*args):
            return subprocess.run([sys.executable, "-I", str(SCRIPTS / "lib/agent_config.py"), "implementer", *args],
                                  cwd=self.case.root, env={**self.case.env, "T3CODE_THREAD_ID": "t1"},
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(cli().stdout.splitlines(), ["implementer: claude", "implement model: claude-sonnet-5-6",
                                                     "source: routing table (project)"])
        self.assertIn("source: routing table (session)", cli("codex").stdout)
        self.assertIn("gpt-6.3-astra", self.route("target", "code").stdout)
        self.assertEqual(cli("grok").returncode, 1)


if __name__ == "__main__":
    unittest.main()
