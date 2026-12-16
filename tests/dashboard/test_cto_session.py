"""The CTO session starts once in a herdr workspace `cto` (plugin-owned cwd, FSA_CTO=1) and is reused afterwards."""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugins/fullstack-agents/scripts/lib"))
import cto_session

OK = types.SimpleNamespace(returncode=0, stdout="", stderr="")


def fake_herdr(snapshots):
    calls = []
    queue = list(snapshots)

    def run(*args, **_):
        calls.append(args)
        if args == ("api", "snapshot"):
            snap = queue.pop(0) if len(queue) > 1 else queue[0]
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"result": {"snapshot": snap}}), stderr="")
        return OK
    return run, calls


EMPTY = {"workspaces": [{"workspace_id": "w1", "label": "ucm"}], "tabs": [], "panes": []}
CREATED = {"workspaces": [*EMPTY["workspaces"], {"workspace_id": "w2", "label": "cto"}],
           "tabs": [{"tab_id": "w2:t1", "label": "1"}],
           "panes": [{"pane_id": "w2:p1", "tab_id": "w2:t1", "workspace_id": "w2", "agent": ""}]}


class ReleaseDelegationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.releases = Path(tmp.name)
        guard = patch.dict(os.environ, {"FSA_CTO_NO_DELEGATE": "0"})
        guard.start()
        self.addCleanup(guard.stop)
        self.scripts = self.release("current", "3.127.9").parent

    def release(self, name, version):
        root = self.releases / name
        command = root / "plugins/fullstack-agents/scripts/fsa-cto"
        command.parent.mkdir(parents=True)
        command.touch()
        (root / "RELEASE.json").write_text(json.dumps({"version": version}))
        return command

    def test_newest_numeric_version_ignores_malformed_siblings(self):
        newest = self.release("a", "3.127.15")
        self.release("b", "3.127.10")
        self.release("bad", "invalid")
        self.release("broken", "4.0.0")
        (self.releases / "broken/RELEASE.json").write_text("{")
        self.assertEqual(newest, cto_session.newest_release_fsa_cto(self.scripts))

    def test_same_or_older(self):
        self.release("same", "3.127.9")
        self.release("older", "3.126.99")
        self.assertIsNone(cto_session.newest_release_fsa_cto(self.scripts))

    def test_dev_or_malformed_current_release(self):
        self.release("new", "3.127.15")
        manifest = self.releases / "current/RELEASE.json"
        manifest.unlink()
        self.assertIsNone(cto_session.newest_release_fsa_cto(self.scripts))
        manifest.write_text("[]")
        self.assertIsNone(cto_session.newest_release_fsa_cto(self.scripts))

    def test_missing_command(self):
        self.release("new", "3.127.15").unlink()
        self.assertIsNone(cto_session.newest_release_fsa_cto(self.scripts))

    @patch.dict(os.environ, {"FSA_CTO_NO_DELEGATE": "1"})
    def test_loop_guard(self):
        self.release("new", "3.127.15")
        self.assertIsNone(cto_session.newest_release_fsa_cto(self.scripts))

    def test_report_and_ask_exec_newer_release(self):
        newest = self.release("new", "3.127.15")
        for action in ("report", "ask"):
            args = [action, "R149", "--delivery", "token"]
            with self.subTest(action=action), patch.dict(os.environ), \
                    patch.object(cto_session, "__file__", str(self.scripts / "lib/cto_session.py")), \
                    patch("os.execv", side_effect=SystemExit) as execute:
                with self.assertRaises(SystemExit):
                    cto_session.main(["fsa-cto", *args])
                execute.assert_called_once_with(sys.executable, [sys.executable, newest, *args])
                self.assertEqual("1", os.environ["FSA_CTO_NO_DELEGATE"])

    def test_result_stays_local(self):
        with patch.object(cto_session, "newest_release_fsa_cto") as lookup, \
                patch("os.execv") as execute, patch("cto_results.main") as local:
            cto_session.main(["fsa-cto", "result", "R149"])
            lookup.assert_not_called()
            execute.assert_not_called()
            local.assert_called_once_with(["result", "R149"])


class CtoSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.dict(os.environ, {"FSA_CTO_DIR": f"{self.tmp.name}/cto"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_creates_workspace_in_plugin_folder_names_tab_and_starts_cto_role(self):
        run, calls = fake_herdr([EMPTY, CREATED])
        result = cto_session.start(run)
        self.assertEqual(("started", "w2:p1"), (result["state"], result["pane_id"]))
        create = next(c for c in calls if c[:2] == ("workspace", "create"))
        self.assertIn(f"{self.tmp.name}/cto", create)
        self.assertIn("FSA_CTO=1", create)
        self.assertTrue(Path(f"{self.tmp.name}/cto/.git").is_dir())
        self.assertIn(("tab", "rename", "w2:t1", "cto"), calls)
        self.assertIn(("pane", "send-text", "w2:p1", "FSA_HANDOFF_TOKENS=100000 cc -n cto --agent fullstack-agents:cto"), calls)
        self.assertIn(("pane", "send-keys", "w2:p1", "enter"), calls)

    def test_running_cto_is_reused(self):
        live = {**CREATED, "tabs": [{"tab_id": "w2:t1", "label": "cto"}],
                "panes": [{**CREATED["panes"][0], "agent": "claude"}]}
        run, calls = fake_herdr([live])
        self.assertEqual("running", cto_session.start(run)["state"])
        self.assertEqual([("api", "snapshot")], calls)

    def test_idle_cto_pane_gets_the_command_without_a_new_workspace(self):
        idle = {**CREATED, "tabs": [{"tab_id": "w2:t1", "label": "cto"}]}
        run, calls = fake_herdr([idle])
        self.assertEqual("started", cto_session.start(run)["state"])
        self.assertFalse(any(c[:2] == ("workspace", "create") for c in calls))

    def test_herdr_down_is_an_error(self):
        self.assertEqual("herdr is not running", cto_session.start(lambda *a, **k: None)["error"])


if __name__ == "__main__":
    unittest.main()
