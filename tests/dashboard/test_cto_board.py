import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts/lib"))
import cto_board as board


class BoardTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, FSA_TASKS_DIR=folder.name, FSA_CTO_DIR=folder.name)
        env.start()
        self.addCleanup(env.stop)
        board.log.append(folder.name, "agent", "request.received", id="R1", text="Build")
        self.key = board.record("question", request="R1", question="Which?")["id"]

    def test_answer_once(self):
        board.record("answer", decision=self.key, answer="A")
        with self.assertRaises(ValueError):
            board.record("answer", decision=self.key, answer="B")
        state = board.snapshot()
        self.assertEqual("A", state["decisions"][0]["answer"])
        self.assertIsNotNone(state["metrics"]["wait_p90_s"])
        self.assertEqual("unclassified", state["requests"][0]["state"])

    def test_proof(self):
        proof = dict(change="diff", tests="ok", audit="pending", artifacts="view.png")
        with self.assertRaises(ValueError):
            board.record("proof", request="R2", **proof)
        board.record("proof", request="R1", **proof)
        self.assertEqual("view.png", board.snapshot()["proof"][0]["artifacts"])

    def test_cli(self):
        import subprocess
        import json
        cli = Path(board.__file__).parents[1] / "fsa"

        def run(*args):
            return json.loads(subprocess.check_output([sys.executable, cli, *args]))

        key = run("ask", "R1", "Which one?")["id"]
        board.record("review", decision=key, review="Suggest B")
        with patch.dict(os.environ, FSA_CTO="1"):
            self.assertNotIn("notified", run("answer", key, "A"))
        with self.assertRaises(ValueError):
            board.record("review", decision=key, review="late")
        run("proof", "R1", "diff", "passed", "pending", "screen")
        self.assertEqual("A", run("inbox")["decisions"][0]["answer"])
        self.assertEqual(2, run("metrics")["decisions"])
        result = subprocess.run([sys.executable, cli, "answer", key, "B"], capture_output=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn(b"already answered", result.stderr)
        with patch.dict(os.environ, PATH=""):
            self.assertFalse(run("status")["running"])

    def test_reviews(self):
        import cto_consult
        for mode in cto_consult.MODES:
            with patch.object(cto_consult, "call", side_effect=lambda m, p: m + " suggestion") as call:
                result = cto_consult.review(self.key, mode, "Test only")
                self.assertEqual(5 if mode in ("debate", "consensus") else 3, call.call_count)
                self.assertIn("Codex synthesis", result["review"])
                self.assertEqual(mode != "second", call.call_args_list[0].args[1] == call.call_args_list[1].args[1])
        with patch.object(cto_consult, "call", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                cto_consult.review(self.key)
        card = board.snapshot()["decisions"][0]
        self.assertFalse(card["answer"])
        self.assertEqual(4, len(card["reviews"]))

    def test_scheduler(self):
        from cto_planning import schedule
        jobs = [dict(id="a", files=["x"]), dict(id="b", files=["./x"]),
                dict(id="c", files=["y"]), dict(id="d", files=["z"], after=["b"])]
        self.assertEqual([["a", "c"], ["b"], ["d"]], schedule(jobs, 2)["batches"])
        for path in ("src/", "x/.", "x/y", "../x"):
            with self.assertRaises(ValueError):
                schedule(jobs + [dict(id="bad", files=[path])], 2)
        jobs[0]["after"] = ["a"]
        with self.assertRaises(ValueError):
            schedule(jobs, 2)

    def test_memory(self):
        import cto_planning as plan
        board.record("answer", decision=self.key, answer="A")
        with patch.object(Path, "cwd", return_value=Path(board.root())):
            dep = Path.cwd() / "example"
            dep.write_text("old")
            plan.remember(" " + self.key, [str(dep)])
            self.assertEqual("A", plan.recall()[self.key]["answer"])
            dep.write_text("new")
            self.assertTrue(plan.recall()[self.key]["stale"])

    def test_routing(self):
        import cto_planning as plan
        for name, cost in (("A", 1), ("B", 2)):
            for _ in range(5):
                result = plan.run("outcome", dict(category="ui", model=name, cost=cost,
                                                  status="pass", rework=0, findings=0))
        self.assertEqual("A", result["recommended"])
        self.assertIsNone(plan.select("db")["recommended"])

    def test_notice_only_to_matching_cto(self):
        pane = dict(agent="claude", cwd=board.root(), pane_id="A")
        with patch.object(board.cto_session, "snapshot", return_value={}), \
                patch.object(board.cto_session, "find", return_value=pane), \
                patch.object(board.cto_session, "run_herdr") as run:
            run.return_value.returncode = 0
            result = board.record("answer", decision=self.key, answer="sensitive")
            self.assertTrue(result["notified"])
            self.assertNotIn("sensitive", run.call_args.args[-1])
            pane["cwd"] = "/other"
            self.assertFalse(board.notify(self.key))
            run.assert_called_once()

    def test_trends(self):
        import cto_trends
        import time
        board.record("answer", decision=self.key, answer="A", send_notice=False)
        now = time.time() + 10
        self.assertEqual(1, cto_trends.compare(1, now)["current"]["answers"])
        after = cto_trends.compare(1, now + 86400)
        self.assertEqual(1, after["previous"]["answers"])
        self.assertEqual(0, after["current"]["answers"])
        self.assertIsNone(after["current"]["p90_s"])
