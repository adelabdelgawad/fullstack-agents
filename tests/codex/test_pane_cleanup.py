"""Exercise the real dispatcher, ledger and release paths against a local fake herdr."""
import json
import subprocess
import unittest

from dispatch_support import DispatchCase, SCRIPTS, write


class PaneCleanupTests(unittest.TestCase):
    def setUp(self):
        self.case = c = DispatchCase("codex")
        self.addCleanup(c.cleanup)
        self.runs = c.base / "runs"
        self.closed = c.base / "closed"
        c.env.update(HERDR_ENV="1", HERDR_PANE_ID="w1:p1", FSA_CODEX_RUNS_DIR=str(self.runs),
                     CODEX_THREAD_ID="pane-test", FSA_FAKE_MODE="touch", FSA_FAKE_TOUCH="app.py",
                     CLOSED=str(self.closed))
        write(c.base / "bin/herdr", """#!/bin/bash
case "$2" in
layout) echo '{"result":{"layout":{"panes":[{"pane_id":"w1:p1","rect":{"y":0}}]}}}' ;;
split) echo '{"result":{"pane":{"pane_id":"w1:p2"}}}' ;;
get) printf '{"result":{"pane":{"terminal_id":"%s"}}}' "${TERM_ID:-term_1}" ;;
run) bash -c "$4" ;;
process-info) printf '{"result":{"process_info":{"shell_pid":1,"foreground_processes":[{"pid":%s}]}}}' "${FG:-1}" ;;
close) echo "$3" >>"$CLOSED" ;;
esac
""", 0o755)

    def command(self, script, *args, **env):
        c = self.case
        result = subprocess.run([str(SCRIPTS / script), *args], cwd=c.root, env={**c.env, **env},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def dispatch(self):
        result = self.case.dispatch("--herdr")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        path, = self.runs.glob("*.result.json")
        self.assertFalse(self.closed.exists())
        return path.name.removesuffix(".result.json"), json.loads(path.read_text())

    def test_done_closes_only_after_ledger_write(self):
        c = self.case
        args = ["--root", str(c.root), "--file", "tasks.md"]
        self.command("fsa-task", "init", *args, "--format", "legacy", "--task", "T1|pending|work|")
        c.brief.write_text("TASK: tasks.md#T1\n" + c.brief.read_text())
        run, result = self.dispatch()
        self.assertEqual(result["state"], "succeeded")
        self.assertIn(f"awaiting lead audit (run {run})", (c.root / "tasks.md").read_text())
        self.command("fsa-task", "set", *args, "--id", "T1", "--status", "done", "--note", "accepted")
        self.assertEqual(self.closed.read_text(), "w1:p2\n")

    def test_release_checks_opt_out_terminal_and_foreground(self):
        run, result = self.dispatch()
        self.assertEqual(result["state"], "succeeded")
        for env in ({"FSA_HERDR_AUTO_CLOSE": "0"}, {"TERM_ID": "replacement"}, {"FG": "2"}):
            self.command("codex-task.sh", "release", run, "--confirm", **env)
            self.assertFalse(self.closed.exists())
        self.command("codex-task.sh", "release", run, "--confirm")
        self.assertEqual(self.closed.read_text(), "w1:p2\n")

    def test_failed_run_stays_open_even_after_release(self):
        self.case.env["FSA_FAKE_MODE"] = "fail"
        run, result = self.dispatch()
        self.assertEqual(result["state"], "engine_failed")
        self.command("codex-task.sh", "release", run, "--confirm")
        self.assertFalse(self.closed.exists())
