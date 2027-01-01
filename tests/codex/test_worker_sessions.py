"""Worker sessions use the same simulated Herdr workspace as pane cleanup."""
import json
import subprocess
import sys
import unittest

import test_pane_cleanup
from dispatch_support import SCRIPTS, write


INTERACTIVE = r'''
import json, os, sys, time
from pathlib import Path

env = os.environ
args = sys.argv[1:]
run = env["FSA_RUN_ID"]
with open(env["FSA_TEST_CALL"], "a") as calls:
    print(json.dumps(args), file=calls)
if "ENGINE_EXIT" in env:
    sys.exit(int(env["ENGINE_EXIT"]))
worker = env["FSA_ROLE"] == "worker"
if not worker:
    Path("app.py").write_text("value = 2\n")
    assert run in args[-1]
    assert "FINAL ANSWER CONTRACT" in args[-1]
answer = "build complete" if worker else '```json\n{"summary":"done","files":["app.py"],"tests":[],"open_risks":[]}\n```'

def record(kind, **fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        print(json.dumps(dict(type=kind, **fields)), file=stream)

if Path(sys.argv[0]).name == "codex":
    path = Path(env["CODEX_HOME"], "sessions/2026/12/19/rollout-x.jsonl")
    record("session_meta", payload=dict(cwd=os.getcwd(), id="thread-x"))
    record("event_msg", payload=dict(type="task_started"))
    record("event_msg", payload=dict(type="user_message", message=args[-1]))
    record("event_msg", payload=dict(type="task_complete", last_agent_message=answer))
else:
    sid = args[args.index("--session-id") + 1]
    path = Path(env["CLAUDE_CONFIG_DIR"], "projects/enc", sid + ".jsonl")
    if env.get("QUESTION"):
        record("assistant", message=dict(stop_reason="end_turn", content=[dict(type="text", text="Proceed?")]))
        time.sleep(3)
        record("user", message=dict(content="yes"))
    record("assistant", message=dict(stop_reason="end_turn", content=[dict(type="text", text=answer)]))
for _ in range(150):
    if not path.exists():
        break
    time.sleep(0.1)
'''


class WorkerSessions(unittest.TestCase):
    def setUp(self):
        fixture = test_pane_cleanup.PaneCleanupTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.case = case = fixture.case
        self.runs = fixture.runs
        self.calls = case.base / "closed.calls"
        self.prompt = case.base / "worker prompt.md"
        write(self.prompt, "Run the build\nSecond line")
        engine = case.base / "bin/fake claude"
        write(engine, """#!/bin/bash
echo "$FSA_RUN_ID $FSA_ROLE $1 $2 $3" >> "$HOME/worker.calls"
echo "$FSA_LEAD_SESSION" > "$HOME/lead"
cat > "$HOME/input"
echo '{"type":"result","result":"old"}'
echo noise
echo '{"type":"result","result":"build complete"}'
exit "${ENGINE_EXIT:-0}"
""", 0o755)
        case.env.update(FSA_WORKER_CLAUDE=str(engine),
                        SESSION="lead-session", FAIL="", WATCH_ONLY="0", TITLE="")

    def interactive(self, engine):
        case = self.case
        herdr = case.base / "bin/herdr"
        write(herdr, herdr.read_text().replace('bash -c "$4" ;;',
                                              'bash -c "$4" </dev/null >/dev/null 2>&1 & ;;'))
        cli = case.base / "bin" / engine
        write(cli, "#!" + sys.executable + "\n" + INTERACTIVE, 0o755)
        case.env.update(CLAUDE_CONFIG_DIR=str(case.home / "config"), CODEX_HOME=str(case.home / "codex"),
                        FSA_WORKER_CLAUDE=str(cli))
        write(case.brief, case.brief.read_text().replace("IMPLEMENTER: codex", "IMPLEMENTER: " + engine))

    def worker(self, *extra, role="test-runner"):
        return subprocess.run([SCRIPTS / "fsa-worker", "run", "--role", role,
                               "--prompt-file", self.prompt, *extra], cwd=self.case.root,
                              env=self.case.env, stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=30)

    def record(self):
        path, = self.runs.glob("worker-*.result.json")
        return json.loads(path.read_text())

    def test_t3_test_worker(self):
        self.case.env["T3CODE_THREAD_ID"] = "t3-test"
        result = self.worker("--headless")
        self.assertEqual(2, result.returncode)
        self.assertIn("test requires codex/gpt-6-luna. Use T3 delegation", result.stderr)
        subprocess.run([sys.executable, "-I", str(SCRIPTS / "lib/t3_routing.py"), "set", "session", "test", "haiku", "low"],
                       cwd=self.case.root, env=self.case.env, check=True, capture_output=True)
        result = self.worker("--headless")
        self.assertEqual(0, result.returncode, result.stderr)
        runner = (self.runs / (self.record()["id"] + ".runner.sh")).read_text()
        self.assertIn("--model claude-haiku-5-5 --effort low", runner)

    def test_headless(self):
        result = self.worker("--headless")
        self.assertEqual(0, result.returncode, result.stderr)
        record = self.record()
        self.assertEqual(("test-runner", 0), (record["role"], record["exit"]))
        self.assertIn("session_id=" + record["session_id"], result.stdout)
        self.assertTrue(result.stdout.endswith("\nbuild complete\n"))
        run = record["id"]
        self.assertEqual("build complete", (self.runs / f"{run}.result.md").read_text())
        self.assertEqual(self.prompt.read_text(), (self.case.home / "input").read_text())
        self.assertIn(f"export FSA_RUN_ID={run}", (self.runs / f"{run}.runner.sh").read_text())
        self.assertIn(f"{run} worker -p --model haiku", (self.case.home / "worker.calls").read_text())
        self.assertFalse(self.calls.exists())

    def test_the_worker_knows_whose_resources_it_creates(self):
        self.case.env.pop("CODEX_THREAD_ID", None)
        self.case.env["CLAUDE_CODE_SESSION_ID"] = "lead-session"
        result = self.worker("--headless")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("lead-session\n", (self.case.home / "lead").read_text())

    def test_visible(self):
        self.interactive("claude")
        result = self.worker("--name", "my-worker", role="generic")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(result.stdout.endswith("\nbuild complete\n"))
        args, = self.case.call_log()
        self.assertEqual(self.prompt.read_text(), args[-1])
        self.assertNotIn("-p", args)
        self.assertIn("--label lead-session", self.calls.read_text())
        self.assertIn("tab create --workspace w0 --label generic my-worker", self.calls.read_text())
        self.assertEqual("w0:p2", self.record()["pane"])

    def test_rejects_invalid_arguments(self):
        for role in ("unknown", "fullstack-agent", "cto"):
            self.assertEqual(2, self.worker(role=role).returncode)
        self.assertEqual(2, self.worker("--name", "bad/name").returncode)

    def test_refuses_a_whole_suite_before_starting(self):
        write(self.prompt, "COMMANDS:\n1. `cargo test -p app`\nLOGS: logs/\n")
        result = self.worker("--headless")
        self.assertEqual(2, result.returncode)
        self.assertIn("cargo test -p app", result.stderr)
        self.assertFalse((self.case.home / "worker.calls").exists())
        write(self.prompt, "COMMANDS:\n1. FSA_FULL_TESTS=1 cargo test -p app\nLOGS: logs/\n")
        self.assertEqual(0, self.worker("--headless").returncode)

    def test_engine_failure(self):
        self.case.env["ENGINE_EXIT"] = "17"
        self.assertEqual(17, self.worker().returncode)
        self.assertEqual(17, self.record()["exit"])
        self.assertEqual(1, len((self.case.home / "worker.calls").read_text().splitlines()))

    def test_tab_failure(self):
        self.case.env["FAIL"] = "tab"
        result = self.worker()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("headless", result.stderr)
        self.assertEqual("", self.record()["pane"])
        self.assertEqual(1, len((self.case.home / "worker.calls").read_text().splitlines()))

    def dispatch_interactive(self, engine):
        self.interactive(engine)
        result = self.case.dispatch(timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("pane run", self.calls.read_text())
        run = self.case.manifest(result)["run"]
        self.assertEqual("w0:p2", json.loads((self.runs / f"{run}.result.json").read_text())["herdr_pane"])
        args, = self.case.call_log()
        for flag in ("-p", "exec", "--output-format", "--verbose", "--json-schema", "-o"):
            self.assertNotIn(flag, args)
        self.assertNotIn("| tee", (self.runs / f"{run}.runner.sh").read_text())
        self.assertEqual("done", json.loads((self.runs / f"{run}.last.txt").read_text())["summary"])
        self.assertEqual("succeeded", json.loads((self.runs / f"{run}.result.json").read_text())["state"])
        return run

    def test_codex_default(self):
        run = self.dispatch_interactive("codex")
        meta = json.loads((self.runs / f"{run}.meta.json").read_text())
        self.assertEqual("thread-x", meta["engine_session_id"])
        self.assertIn("task_complete", (self.runs / f"{run}.log").read_text())

    def test_claude_waits_past_question(self):
        self.case.env["QUESTION"] = "1"
        run = self.dispatch_interactive("claude")
        log = (self.runs / f"{run}.log").read_text()
        self.assertIn("Proceed?", log)
        self.assertIn("done", log)

    def test_cli_exits_without_result(self):
        self.interactive("codex")
        result = self.case.dispatch(env={"ENGINE_EXIT": "0"}, timeout=30)
        self.assertEqual(1, result.returncode, result.stderr)
        run = self.case.manifest(result)["run"]
        self.assertEqual("1", (self.runs / f"{run}.engine_exit").read_text().strip())

    def test_claude_headless(self):
        write(self.case.brief, self.case.brief.read_text().replace("IMPLEMENTER: codex", "IMPLEMENTER: claude"))
        result = self.case.dispatch("--headless")
        self.assertEqual(0, result.returncode, result.stderr)
        call, = self.case.call_log()
        self.assertIn("-p", call["args"])
        self.assertIn("stream-json", call["args"])
        self.assertNotIn("FINAL ANSWER CONTRACT", call["stdin"])

    def test_oversized_prompt_uses_headless(self):
        write(self.case.brief, self.case.brief.read_text() + "x" * 120001)
        result = self.case.dispatch()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("120000", result.stderr)
        self.assertIn("exec", self.case.call_log()[0]["args"])

    def test_codex_headless(self):
        result = self.case.dispatch("--headless")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(self.calls.exists())
        run = self.case.manifest(result)["run"]
        self.assertNotIn("herdr_pane", json.loads((self.runs / f"{run}.result.json").read_text()))

    def test_codex_fallback(self):
        self.case.env["FAIL"] = "tab"
        result = self.case.dispatch()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("headless", result.stderr)
        self.assertEqual(1, len(self.case.call_log()))

    def test_gate_order(self):
        config = json.loads((SCRIPTS.parent / "hooks/hooks.json").read_text())
        group = next(g for g in config["hooks"]["PreToolUse"] if g.get("matcher") == "Agent|Task")
        self.assertTrue(group["hooks"][0]["command"].endswith(" worker-gate"))
