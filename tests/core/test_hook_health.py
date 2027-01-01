"""Hook health: the five states, the heartbeat as the only proof, and a notice that does not repeat itself."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "plugins/fullstack-agents/scripts/lib"), str(ROOT / "integrations/codex/scripts")]
import hook
import hook_health as health

ALL = health.EVENTS
CODEX = {"version": "2.0", "reason": "", "events": dict.fromkeys(ALL, "trusted")}


class Isolated(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="fsa-hook-health-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "state"
        env = patch.dict(os.environ, {"HOME": str(self.root), "FSA_HOOK_HEALTH_DIR": str(self.state),
                                      "CLAUDE_CONFIG_DIR": str(self.root / "claude"), "CODEX_HOME": str(self.root / "codex")})
        env.start()
        self.addCleanup(env.stop)

    def claude(self, events=ALL, enabled=True, **settings):
        plugin = self.root / "claude/plugin"
        (plugin / "hooks").mkdir(parents=True, exist_ok=True)
        (plugin / "hooks/hooks.json").write_text(json.dumps({"hooks": {event: [] for event in events}}))
        (self.root / "claude/plugins").mkdir(exist_ok=True)
        (self.root / "claude/plugins/installed_plugins.json").write_text(json.dumps(
            {"plugins": {"fullstack-agents@x": [{"version": "1.0", "installPath": str(plugin)}]}}))
        (self.root / "claude/settings.json").write_text(json.dumps({"enabledPlugins": {"fullstack-agents@x": enabled}, **settings}))

    def beats(self, harness, version, events=ALL, age=0, **values):
        for event in events:
            at = time.time() - age
            health.write_json(health.beat_path(harness, event, version), {"first": at, "time": at, "error": "", **values})


class StateTests(Isolated):
    def state_of(self, harness="claude"):
        return health.health(harness)["state"]

    def test_claude_is_judged_on_its_own_evidence(self):
        self.assertEqual(self.state_of(), "inactive")
        self.claude(enabled=False)
        self.assertEqual(self.state_of(), "installed")
        self.claude(disableAllHooks=True)
        self.assertEqual(self.state_of(), "installed")
        self.claude()
        self.beats("codex", "1.0")
        self.assertEqual(self.state_of(), "trusted", "Codex runs prove nothing about Claude")
        self.beats("claude", "0.9")
        self.assertEqual(self.state_of(), "trusted", "a run of another version proves nothing about this one")
        self.beats("claude", "1.0")
        self.assertEqual(self.state_of(), "executing")

    def test_old_runs_failures_and_mixes(self):
        self.claude()
        self.beats("claude", "1.0", age=health.RECENT + 1)
        self.assertEqual(self.state_of(), "trusted")
        self.beats("claude", "1.0")
        self.beats("claude", "1.0", ["Stop"], error="KeyError at x.py:1")
        self.assertEqual(self.state_of(), "degraded")
        health.beat_path("claude", "Stop", "1.0").unlink()
        self.assertEqual(self.state_of(), "trusted", "a hook may not have been needed yet")
        self.beats("claude", "1.0", ["SessionStart"], age=health.GRACE + 1)
        self.assertEqual(self.state_of(), "degraded")
        self.claude(events=ALL[:3])
        self.assertEqual(self.state_of(), "degraded")

    def test_codex_without_approval_is_never_active_even_after_earlier_runs(self):
        self.beats("codex", "2.0")
        with patch.object(health, "codex_allows", return_value={**CODEX, "events": dict.fromkeys(ALL, "installed")}):
            self.assertEqual(self.state_of("codex"), "installed")
        with patch.object(health, "codex_allows", return_value=CODEX):
            self.assertEqual(self.state_of("codex"), "executing")


class CodexQueryTests(Isolated):
    def setUp(self):
        super().setUp()
        (self.root / "codex").mkdir()
        found = patch.object(health.shutil, "which", return_value="/usr/bin/true")
        found.start()
        self.addCleanup(found.stop)
        self.config()

    def config(self, record=""):
        (self.root / "codex/config.toml").write_text('[plugins."fullstack-agents-codex@m"]\nenabled = true\n' + record)

    def test_codex_is_asked_again_only_after_a_change(self):
        hooks = [{"eventName": "stop", "enabled": True, "trustStatus": "modified", "pluginId": "fullstack-agents-codex@m", "sourcePath": "/x/hooks/hooks.json"},
                 {"eventName": "sessionStart", "enabled": True, "trustStatus": "trusted", "pluginId": "other@m", "sourcePath": "/y"}]
        with patch.object(health, "ask_codex", return_value=hooks) as ask:
            for _ in range(3):
                events = health.codex_allows(False)["events"]
            self.assertEqual((events["Stop"], events["SessionStart"]), ("installed", "inactive"))
            self.assertEqual(ask.call_count, 1)
            self.config('[hooks.state."fullstack-agents-codex@m:hooks/hooks.json:stop:0:0"]\ntrusted_hash = "a"\ntrusted_content_hash = "b"\n')
            health.codex_allows(False)
            health.codex_allows(True)
            self.assertEqual(ask.call_count, 3)

    def test_changed_hook_files_and_a_day_ask_again(self):
        bundle = self.root / "codex/plugins/cache/m/fullstack-agents-codex/1"
        for name, text in ((".codex-plugin/plugin.json", "{}"), ("hooks/hooks.json", "{}"), ("scripts/hook.py", "a")):
            (bundle / name).parent.mkdir(parents=True, exist_ok=True)
            (bundle / name).write_text(text)
        with patch.object(health, "ask_codex", return_value=[]) as ask:
            health.codex_allows(False)
            (bundle / "scripts/hook.py").write_text("b")
            health.codex_allows(False)
            self.assertEqual(ask.call_count, 2)
            later = health.time.time() + 90000
            with patch.object(health.time, "time", return_value=later):
                health.codex_allows(False)
            self.assertEqual(ask.call_count, 3)

    def test_a_project_local_installation_says_it_cannot_be_verified(self):
        hooks = [{"eventName": "stop", "enabled": True, "trustStatus": "trusted", "pluginId": "fullstack-agents-codex@m", "sourcePath": "/work/app/plugin/hooks/hooks.json"}]
        with patch.object(health, "ask_codex", return_value=hooks):
            self.assertIn("cannot be verified", health.codex_allows(True)["reason"])

    def test_no_answer_and_old_approvals_are_not_called_trusted(self):
        with patch.object(health, "ask_codex", return_value=None):
            self.assertEqual(set(health.codex_allows(True)["events"].values()), {"installed"})
        self.config('[hooks.state."fullstack-agents-codex@m:hooks/hooks.json:stop:0:0"]\ntrusted_hash = "a"\n')
        with patch.object(health, "ask_codex") as ask:
            self.assertEqual(set(health.codex_allows(True)["events"].values()), {"installed"})
            ask.assert_not_called()

    def test_the_module_holds_no_way_to_grant_trust(self):
        source = Path(health.__file__).read_text()
        self.assertIsNone(re.search(r"batchWrite|value/write|bypass-hook-trust", source))


class HeartbeatTests(Isolated):
    def test_throttled_but_a_changed_outcome_is_written_at_once(self):
        health.heartbeat("claude", "Stop", "1.0")
        path = health.beat_path("claude", "Stop", "1.0")
        first = path.read_text()
        health.heartbeat("claude", "Stop", "1.0")
        self.assertEqual(path.read_text(), first)
        health.heartbeat("claude", "Stop", "1.0", "KeyError at x.py:1")
        self.assertEqual(json.loads(path.read_text())["error"], "KeyError at x.py:1")
        health.heartbeat("claude", "Stop", "1.0")
        self.assertEqual(json.loads(path.read_text())["error"], "")

    def test_a_source_tree_run_leaves_no_proof(self):
        del os.environ["FSA_HOOK_HEALTH_DIR"]
        health.heartbeat("claude", "Stop", "1.0")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_only_the_installed_plugin_counts(self):
        for path, counts in (("/home/u/.claude/plugins/cache/m/fullstack-agents/1.0/scripts/lib/hook_health.py", True),
                             ("/home/u/.local/share/fullstack-agents/releases/1.0-abc/plugins/x.py", True),
                             ("/home/u/.codex/plugins/cache/m/p/1.0/scripts/hook_health.py", True),
                             ("/home/u/project/.codex/fullstack-agents/scripts/hook_health.py", False),
                             (f"{tempfile.gettempdir()}/t/plugins/cache/m/p/1.0/scripts/hook_health.py", False),
                             ("/home/u/workspace/fullstack-agents/plugins/fullstack-agents/scripts/lib/hook_health.py", False)):
            self.assertEqual(health.counts_as_proof(Path(path)), counts, path)

    def test_it_is_cheap_and_never_raises(self):
        health.heartbeat("claude", "Stop", "1.0")
        runs = []
        for _ in range(200):
            started = time.perf_counter()
            health.heartbeat("claude", "Stop", "1.0")
            runs.append(time.perf_counter() - started)
        self.assertLess(sorted(runs)[100], 0.001)
        os.environ["FSA_HOOK_HEALTH_DIR"] = "/proc/none"
        health.heartbeat("claude", "Stop", "1.0")

    def test_an_error_is_named_without_its_message(self):
        try:
            raise ValueError("secret command text")
        except ValueError as error:
            self.assertRegex(health.describe(error), r"^ValueError at test_hook_health\.py:\d+$")


class NoticeTests(Isolated):
    def test_once_per_state_and_version_not_per_session(self):
        self.claude()
        states = {**CODEX, "events": dict.fromkeys(ALL, "installed")}
        with patch.object(health, "codex_allows", side_effect=lambda fresh: states):
            first = health.notice("s1")
            self.assertIn("/hooks", first)
            self.assertIn("Codex is installed", first)
            self.assertEqual([health.notice("s1"), health.notice("s2")], ["", ""])
            states["version"] = "2.1"
            self.assertIn("2.1", health.notice("s3"))
            states["events"] = {**states["events"], "Stop": "trusted"}
            self.assertIn("degraded", health.notice("s3"))
            self.assertEqual(health.notice("s4"), "")

    def test_silent_when_healthy_or_not_installed(self):
        self.claude()
        with patch.object(health, "codex_allows", return_value=CODEX):
            self.assertEqual(health.notice("s"), "")
        self.assertEqual(health.notice("s"), "")


class GuardTests(Isolated):
    def guard(self, command, **rule):
        return self.main(json.dumps({"tool_input": {"command": command}}), **rule)

    def main(self, raw, **rule):
        import io
        import types
        with patch.object(hook, "resources", return_value=types.SimpleNamespace(before_command=unittest.mock.Mock(**rule))), \
                patch.object(hook.sys, "stderr"), patch.object(hook.sys, "argv", ["hook.py", "guard"]), \
                patch.object(hook.sys, "stdin", io.StringIO(raw)), patch("builtins.print") as said:
            return hook.main(), " ".join(str(c.args[0]) for c in said.call_args_list)

    def test_refusal_note_and_failure(self):
        self.assertEqual(self.guard("x", return_value=("no", "")), (2, "no"))
        code, text = self.guard("x", return_value=("", "careful"))
        self.assertEqual((code, json.loads(text)["hookSpecificOutput"]), (0, {"hookEventName": "PreToolUse", "additionalContext": "careful"}))
        self.assertEqual(self.guard("ls", return_value=("", "")), (0, ""))
        self.assertEqual(self.guard("ls", side_effect=RuntimeError("x")), (0, ""))
        self.assertEqual(self.guard("docker rm -f app", side_effect=RuntimeError("x"))[0], 2)

    def test_a_failure_before_the_check_still_stops_a_removal(self):
        """The payload, the role or T3's session lookup may break before the rules are asked."""
        self.assertEqual(self.main('{"tool_input": {"command": "docker rm app"')[0], 2)
        self.assertEqual(self.main('{"tool_input": {"command": "ls"')[0], 0)
        with patch.object(hook, "run", side_effect=ImportError("t3_routing")):
            self.assertEqual(self.guard("cd x\nrm -rf y", return_value=("", ""))[0], 2)
            self.assertEqual(self.guard("ls", return_value=("", ""))[0], 0)
        with patch.object(hook, "shared_lib", side_effect=ImportError("gone")):
            self.assertEqual(self.guard("rm -rf y", return_value=("", ""))[0], 2)

    def test_workers_are_guarded_too(self):
        with patch.object(hook, "guard_hook", return_value=2) as guard:
            for role in ("worker", "implementer"):
                with patch.dict(os.environ, FSA_ROLE=role):
                    self.assertEqual(hook.run("guard", {}), 2)
        self.assertEqual(guard.call_count, 2)


if __name__ == "__main__":
    unittest.main()
