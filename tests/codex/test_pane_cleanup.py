"""Exercise the real dispatcher, ledger and release paths against a local fake herdr."""
import json
import subprocess
import unittest

from dispatch_support import DispatchCase, SCRIPTS, write


class PaneCleanupTests(unittest.TestCase):
    def setUp(self):
        self.case = c = DispatchCase("codex")
        self.addCleanup(c.cleanup)
        for key in ("FSA_CTO", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDE_CONFIG_DIR"):
            c.env.pop(key, None)
        self.runs = c.base / "runs"
        self.closed = c.base / "closed"
        c.env.update(HERDR_ENV="1", HERDR_PANE_ID="w1:p1", FSA_CODEX_RUNS_DIR=str(self.runs),
                     CODEX_THREAD_ID="pane-test", FSA_FAKE_MODE="touch", FSA_FAKE_TOUCH="app.py",
                     CLOSED=str(self.closed))
        write(c.base / "bin/herdr", """#!/bin/bash
echo "$*" >>"$CLOSED.calls"
case "$1 $2" in
"api snapshot") jq -n --arg label "${SESSION-lead}" --arg title "$TITLE" --arg pane "$HERDR_PANE_ID" '{result:{snapshot:{
    panes:[{pane_id:$pane,cwd:"/work/manual",agent_session:{title:$title},tab_id:"t1",workspace_id:"w1"}],
    tabs:[{tab_id:"t1",label:$label}],workspaces:[{workspace_id:"w1",label:"caller"}]}}}' ;;
"workspace list") jq -s '{result:{workspaces:.}}' < "$CLOSED.spaces" ;;
"workspace create")
    [ "$FAIL" != workspace ] || exit 1
    jq -nc --arg label "$6" --arg id "w$(wc -l < "$CLOSED.spaces")" \\
        '{label:$label,workspace_id:$id}' | tee -a "$CLOSED.spaces" | jq '{result:{workspace:.}}' ;;
"tab create")
    [ "$FAIL" != tab ] || exit 1
    jq -nc --arg id "$4:p2" '{result:{root_pane:{pane_id:$id}}}' ;;
"pane get") printf '{"result":{"pane":{"terminal_id":"%s"}}}' "${TERM_ID:-term_1}" ;;
"pane run") [ "$WATCH_ONLY" = 1 ] || bash -c "$4" ;;
"pane process-info") printf '{"result":{"process_info":{"shell_pid":1,"foreground_processes":[{"pid":%s}]}}}' "${FG:-1}" ;;
"pane close") echo "$3" >>"$CLOSED" ;;
esac
""", 0o755)

        (c.base / "closed.spaces").touch()

    def worker(self, session, label, **env):
        c = self.case
        return subprocess.run(["bash", "-c", '. "$1"; herdr_worker_pane "$PWD" "$2"', "bash",
                               str(SCRIPTS / "lib/herdr-grid.sh"), label], cwd=c.root,
                              env={**c.env, "SESSION": session, **env}, capture_output=True, text=True)

    def test_session_workspaces(self):
        sessions = [("lead A", "first", 0), ("lead A", "next", 0), ("lead B", "last", 1), ("", "watch", 2)]
        for name, worker, index in sessions:
            result = self.worker(name, worker)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f"w{index}:p2\n")
        calls = (self.case.base / "closed.calls").read_text().splitlines()
        self.assertFalse(any(line.startswith("pane split") for line in calls))
        cwd = self.case.root
        self.assertEqual([line for line in calls if line.startswith("workspace create")],
                         [f"workspace create --cwd {cwd} --label {name} --no-focus"
                          for name in ("lead A", "lead B", "manual-w1:p1")])
        self.assertEqual([line for line in calls if line.startswith("tab create")],
                         [f"tab create --workspace w{i} --label {label} --cwd {cwd} --no-focus"
                          for _, label, i in sessions])

    def test_manual_session_reuses_its_own_workspace(self):
        self.assertNotIn("FSA_CTO", self.case.env)
        for tab, pane in [("", "w1:p1"), ("", "w1:p1"), ("Tab 2", "w1:p2")]:
            result = self.worker(tab, "worker", HERDR_PANE_ID=pane)
            self.assertEqual(result.returncode, 0, result.stderr)
        spaces = (self.case.base / "closed.spaces").read_text().splitlines()
        self.assertEqual([json.loads(line)["label"] for line in spaces], ["manual-w1:p1", "manual-w1:p2"])

    def test_manual_session_name_precedes_tab(self):
        transcript = self.case.home / ".claude/projects/manual/hand.jsonl"
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_text(json.dumps({"type": "custom-title", "customTitle": "Claude lead"}))
        for env in ({"CLAUDE_CODE_SESSION_ID": "hand"}, {}):
            result = self.worker("named tab", "worker", TITLE="Herdr lead", **env)
            self.assertEqual(result.returncode, 0, result.stderr)
        spaces = (self.case.base / "closed.spaces").read_text().splitlines()
        self.assertEqual([json.loads(line)["label"] for line in spaces], ["Claude lead", "Herdr lead"])

    def test_watch_uses_worker_tab(self):
        self.command("herdr-watch.sh", "log", "watch", WATCH_ONLY="1")
        calls = (self.case.base / "closed.calls").read_text()
        self.assertIn("tab create --workspace w0 --label watch --cwd", calls)
        self.assertIn("pane run w0:p2 tail", calls)

    def test_creation_failures_return_no_pane(self):
        for step in ("workspace", "tab"):
            result = self.worker("lead", "worker", FAIL=step)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot create", result.stderr)
            self.assertIn(step, result.stderr)

    def command(self, script, *args, **env):
        c = self.case
        result = subprocess.run([str(SCRIPTS / script), *args], cwd=c.root, env={**c.env, **env},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def dispatch(self, code=0):
        result = self.case.dispatch("--herdr")
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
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
        self.assertEqual(self.closed.read_text(), "w0:p2\n")

    def test_release_checks_opt_out_terminal_and_foreground(self):
        run, result = self.dispatch()
        self.assertEqual(result["state"], "succeeded")
        for env in ({"FSA_HERDR_AUTO_CLOSE": "0"}, {"TERM_ID": "replacement"}, {"FG": "2"}):
            self.command("codex-task.sh", "release", run, "--confirm", **env)
            self.assertFalse(self.closed.exists())
        self.command("codex-task.sh", "release", run, "--confirm")
        self.assertEqual(self.closed.read_text(), "w0:p2\n")

    def test_failed_run_stays_open_even_after_release(self):
        self.case.env["FSA_FAKE_MODE"] = "fail"
        run, result = self.dispatch(code=3)  # An interactive run exits with its engine's failure.
        self.assertEqual(result["state"], "engine_failed")
        self.command("codex-task.sh", "release", run, "--confirm")
        self.assertFalse(self.closed.exists())
