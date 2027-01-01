"""The commands of fsa-resource, T3 threads, Codex transcripts and several sessions. Git, files and processes are real, Docker is absent."""
import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_lifecycle import Files  # noqa: E402

import resource_answer as answer  # noqa: E402
import resource_cleanup as cleanup  # noqa: E402
import resource_cli as cli  # noqa: E402
import resource_hooks as hooks  # noqa: E402
import resource_remove as remove  # noqa: E402
import resource_review as review  # noqa: E402
import resource_store as store  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts/fsa-resource"
T3_TABLES = ("CREATE TABLE orchestration_v2_projection_threads (thread_id, payload_json, created_at, deleted_at)",
             "CREATE TABLE orchestration_v2_projection_runs (thread_id, status)",
             "CREATE TABLE orchestration_v2_projection_provider_threads (thread_id, driver, payload_json)",
             "CREATE TABLE orchestration_v2_projection_messages (message_id, thread_id, role, payload_json, created_at)")


class CommandCase(Files):
    def setUp(self):
        super().setUp()
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.repo)

    def run_cli(self, *argv, session=None):
        return cli.execute(cli.parser().parse_args(["--session", session or self.session, *map(str, argv)]))

    def last(self, kind):
        with store.connect() as db:
            return dict(db.execute("SELECT * FROM resources WHERE kind = ? ORDER BY id DESC", (kind,)).fetchone())


# Inherited scenarios run in their own file only.
for _name in [name for name in dir(Files) if name.startswith("test_")]:
    setattr(CommandCase, _name, None)


class Commands(CommandCase):
    def test_tracked_by_hand_is_never_proven(self):
        made = self.root / "dump"
        made.mkdir()
        (made / "a.bin").write_bytes(b"x" * (64 << 20))
        self.assertIn("Only the user can confirm", self.run_cli("track", "artifact", made, "--class", "temporary", "--purpose", "dump"))
        self.assertIn("tracked already", self.run_cli("track", "artifact", made))
        row = self.last("artifact")
        self.assertEqual((row["ownership"], row["class"]), (store.FOUND, "temporary"))
        self.review()
        self.assertEqual(self.last("artifact")["recommendation"], review.INVESTIGATE)
        self.assertIn("RS", self.run_cli("list"))

    def test_bad_input_is_refused(self):
        for argv, text in ((("track", "path", self.root / "absent"), "does not exist"),
                           (("track", "path", self.repo, "--purpose", "postgres://u:secret@h/db"), "credentials"),
                           (("set", "RS99", "--class", "temporary"), "not an active resource"), (("set", "RS99"), "nothing to set"),
                           (("adopt", "t3-abc"), "T3 keeps"), (("adopt", "../x"), "no session id")):
            with self.assertRaises(ValueError, msg=argv) as caught:
                self.run_cli(*argv)
            self.assertIn(text, str(caught.exception))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_cli("cleanup", "everything")

    def test_process_by_number(self):
        child = subprocess.Popen(["sleep", "60"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.run_cli("track", "process", child.pid, "--class", "temporary")
        self.review()
        self.assertEqual(self.last("process")["identity"], store.process_mark(child.pid))
        self.assertIsNone(child.poll())

    def test_whole_way_by_command(self):
        path = self.root / "wt"
        self.do(f"git worktree add -q -b wt {path}")
        self.assertIn("RS", self.run_cli("review"))
        ids = self.run_cli("list").split()[0]
        self.assertIn("updated", self.run_cli("set", ids, "--class", "temporary"))
        branch = self.last("branch")["id"]
        self.run_cli("set", f"RS{branch}", "--class", "temporary")
        report = self.run_cli("review")
        hooks.presented(self.session, report)
        self.number = int(report.split("RV", 1)[1].split()[0])
        self.says("Approve RV#")
        self.assertIn("approved", self.run_cli("answer", f"RV{self.number}"))
        self.assertIn("REMOVED", self.run_cli("cleanup", f"RV{self.number}"))
        self.assertFalse(path.exists())
        left = subprocess.run(["git", "-C", str(self.repo), "branch", "--list", "wt"], capture_output=True, text=True, check=True)
        self.assertEqual(left.stdout, "")

    def test_revoked_approval_is_spent(self):
        path = self.worktree()
        self.answer("Approve RV#")
        self.run_cli("revoke", self.number)
        with self.assertRaises(answer.Refused):
            self.run_cli("cleanup", self.number)
        self.assertTrue(path.exists())

    def test_worker_reads_but_never_decides(self):
        self.worktree()
        with mock.patch.dict(os.environ, FSA_ROLE="worker", FSA_LEAD_SESSION=self.session):
            self.run_cli("list")
            for argv in (("answer", self.number), ("cleanup", self.number), ("revoke", self.number), ("adopt", "abcdef12"), ("repair",)):
                with self.assertRaises(ValueError) as caught:
                    self.run_cli(*argv)
                self.assertIn("worker", str(caught.exception))

    def test_deferred_health_repair_and_preflight(self):
        self.worktree()
        with mock.patch.object(review, "disk_level", return_value="OK"):
            self.answer("Defer RV#")
            self.assertIn("wt", self.run_cli("deferred"))
            self.assertIn("removes all recommended", self.run_cli("review", "--deferred"))
        self.assertIn("inventory: readable", self.run_cli("health"))
        self.assertIn("yours: RS", self.run_cli("preflight"))
        self.assertIn("another session: RS", self.run_cli("preflight", session="other-session"))
        self.assertIn("saved rows", self.run_cli("repair"))
        self.assertIn("incomplete", self.run_cli("health"))

    def test_entry_point(self):
        def call(*argv):
            return subprocess.run([sys.executable, str(SCRIPT), "--session", "s-1", *argv], capture_output=True, text=True, cwd=self.repo, check=False)
        self.assertEqual((call("list").returncode, call("list").stdout), (0, "none\n"))
        self.assertIn("no significant resources", call("review").stdout)
        refused = call("set", "RS1", "--class", "shared")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("fsa-resource: RS1", refused.stderr)


class Adoption(CommandCase):
    old = "11111111-2222-3333-4444-555555555555"

    def setUp(self):
        super().setUp()
        self.home = self.root / "claude"
        (self.home / "projects/p").mkdir(parents=True)
        (self.home / "sessions").mkdir()
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home)
        self.do(f"git worktree add -q -b wt {self.root / 'wt'}", session=self.old)
        with store.connect() as db:
            review.resource_evidence.settle(db, store.Actor(self.old))

    def test_interrupted_session_is_recovered(self):
        with self.assertRaisesRegex(ValueError, "no transcript"):
            self.run_cli("adopt", self.old)
        (self.home / f"projects/p/{self.old}.jsonl").touch()
        live = self.home / "sessions/1.json"
        live.write_text(json.dumps({"sessionId": self.old, "pid": os.getpid()}))
        with self.assertRaisesRegex(ValueError, "still running"):
            self.run_cli("adopt", self.old)
        live.write_text("{")
        with self.assertRaisesRegex(ValueError, "cannot be read"):
            with mock.patch.object(cli.procinfo, "exists", return_value=True):
                self.run_cli("adopt", self.old)
        live.unlink()
        with self.assertRaisesRegex(ValueError, "only the user hands over"):
            self.run_cli("adopt", self.old)
        self.says(f"Adopt {self.old}")
        self.says(f"wait, is {self.old} really over?")
        with self.assertRaisesRegex(ValueError, "only the user hands over"):
            self.run_cli("adopt", self.old)
        self.says(f"Adopt {self.old}")
        self.assertRegex(self.run_cli("adopt", self.old), r"^[12] resources of this project adopted")
        self.assertIn("wt", self.run_cli("list"))
        self.assertEqual(self.run_cli("list", session=self.old), "none")

    def test_used_resources_stay(self):
        (self.home / f"projects/p/{self.old}.jsonl").touch()
        with store.connect() as db:
            store.note_use(db, store.Actor("third"), "worktree", str(self.root / "wt"))
        self.says(f"Adopt {self.old}")
        self.assertIn("stay because other sessions use them", self.run_cli("adopt", self.old))


class Scenarios(CommandCase):
    def commit(self, where, text="x"):
        subprocess.run(["git", "-C", str(where), "commit", "-q", "--allow-empty", "-m", text], check=True, capture_output=True)

    def test_unpublished_commits_are_kept(self):
        self.do(f"git worktree add -q -b wt {self.root / 'wt'}")
        self.commit(self.root / "wt", "only here")
        self.review(show=False)
        with store.connect() as db:
            db.execute("UPDATE resources SET class = 'temporary'")
        self.review()
        self.assertEqual(self.last("branch")["recommendation"], review.KEEP)
        self.assertNotIn(f"Approve RV{self.number} RS{self.last('branch')['id']}", self.report)

    def test_rollback_backup_is_kept(self):
        target = self.root / "before.dump"
        target.write_bytes(b"x" * (64 << 20))
        self.run_cli("track", "backup", target, "--class", "temporary", "--retention", "rollback")
        self.review()
        self.assertEqual(self.last("backup")["recommendation"], review.ROLLBACK)

    def test_nothing_made_nothing_asked(self):
        self.do("git status")
        self.assertIn("no significant resources", self.review())
        self.assertIsNone(hooks.at_stop(self.session, lambda: True))

    def test_two_cleanups_of_one_approval(self):
        """Both start together: one removes, the other finds the approval spent."""
        path = self.worktree()
        self.answer("Approve RV#")
        gate, said = threading.Barrier(2), []

        def go():
            gate.wait()
            try:
                said.append(cleanup.cleanup(store.connect, self.actor, self.number, str(self.repo)))
            except (answer.Refused, store.Claimed) as error:
                said.append(error)
        threads = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(type(s).__name__ for s in said), ["Refused", "str"])
        self.assertFalse(path.exists())

    def test_user_who_comes_at_the_last_moment_stops_it(self):
        """A process enters after every check and before the deletion."""
        path, real = self.worktree(), remove.perform
        self.answer("Approve RV#")

        def late(step, seen, free):
            child = subprocess.Popen(["sleep", "60"], cwd=path)
            self.addCleanup(child.wait)
            self.addCleanup(child.kill)
            return real(step, seen, free)
        with mock.patch.object(remove, "perform", late):
            text = self.clean()
        self.assertIn("SKIPPED", text)
        self.assertTrue((path / ".git").exists())

    def test_failed_action_stops_what_depends_on_it(self):
        path = self.worktree()
        with store.connect() as db:
            db.execute("UPDATE resources SET class = 'temporary'")
        self.review()
        self.answer("Approve RV#")
        real = remove.perform

        def broken(step, seen, free):
            if "worktree" in " ".join(map(str, step)) or str(path) in " ".join(map(str, step)):
                raise OSError("disk error")
            return real(step, seen, free)
        with mock.patch.object(remove, "perform", broken):
            text = self.clean()
        self.assertIn("FAILED - disk error", text)
        self.assertEqual(self.state(), "cleanup failed")
        self.assertTrue(subprocess.run(["git", "-C", str(self.repo), "branch", "--list", "wt"], capture_output=True, check=True).stdout, text)

    def test_large_inventory_stays_fast(self):
        with store.connect() as db:
            for n in range(20000):
                db.execute("INSERT INTO resources (kind, identity, name, owner, source, state, attrs, created_at, updated_at)"
                           " VALUES ('path', ?, 'x', ?, 'hook', 'active', '{}', ?, ?)",
                           (f"/nowhere/{n}", f"s{n % 500}", time.time(), time.time()))
        start = time.perf_counter()
        for _ in range(20):
            hook = {"tool_input": {"command": "git status"}, "cwd": str(self.repo), "session_id": self.session}
            self.assertEqual(hooks.before_command(hook)[0], "")
        ordinary = (time.perf_counter() - start) / 20
        start = time.perf_counter()
        hooks.before_command({"tool_input": {"command": f"mkdir -p {self.root / 'a'} && git worktree add {self.root / 'b'}"}, "cwd": str(self.repo),
                              "session_id": self.session, "tool_use_id": "c", "transcript_path": ""})
        self.assertLess(ordinary, 0.02)
        self.assertLess(time.perf_counter() - start, 0.5)


class Codex(CommandCase):
    """Commands of a Codex session whose hooks did not run are read from its rollout file."""
    def rollout(self, session, *commands):
        folder = self.root / "codex/sessions/2027/01/01"
        folder.mkdir(parents=True, exist_ok=True)
        os.environ["CODEX_HOME"] = str(self.root / "codex")
        with (folder / f"rollout-2027-01-01T00-00-00-{session}.jsonl").open("a") as stream:
            for command in commands:
                item = {"type": "CommandExecution", "command": ["bash", "-lc", command], "cwd": self.repo.as_uri(), "started_at_ms": time.time() * 1000}
                stream.write(json.dumps({"payload": {"item": item}}) + "\n")

    def test_unseen_commands_are_found_but_unproven(self):
        for name in ("a", "b"):
            subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", "-b", name, str(self.root / name)], check=True, capture_output=True)
        self.rollout(self.session, f"git worktree add -q -b a {self.root / 'a'}")
        self.review(session=self.session)
        self.assertEqual(self.row("a")["ownership"], store.FOUND)
        self.declare("a")
        self.review(session=self.session)
        self.assertEqual(self.row("a")["recommendation"], review.INVESTIGATE)
        self.rollout(self.session, f"git worktree add -q -b b {self.root / 'b'}")
        self.review(session=self.session)
        self.assertEqual(self.row("b")["source"], "rollout")


class T3(CommandCase):
    """A thread keeps its resources through resets; work it delegated belongs to it; T3's own worktrees are T3's."""
    def setUp(self):
        super().setUp()
        self.t3 = self.root / "t3"
        (self.t3 / "userdata").mkdir(parents=True)
        os.environ.update(T3CODE_HOME=str(self.t3), T3CODE_THREAD_ID="lead")
        with self.base() as db:
            for statement in T3_TABLES:
                db.execute(statement)
        self.thread("lead")
        self.actor = store.Actor("any")

    @contextlib.contextmanager
    def base(self):
        db = sqlite3.connect(self.t3 / "userdata/statev2.sqlite")
        with db:
            yield db
        db.close()

    def thread(self, name, parent=None, path=None):
        lineage = {"rootThreadId": "lead", **({"parentThreadId": parent, "relationshipToParent": "subagent"} if parent else {})}
        with self.base() as db:
            db.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, ?, NULL)",
                       (name, json.dumps({"lineage": lineage, "worktreePath": path}), "2027-01-01T00:00:00Z"))

    def test_same_owner_after_a_reset(self):
        self.do(f"git worktree add -q -b wt {self.root / 'wt'}", session="first-provider-session")
        self.review(show=False)
        self.assertIn("wt", self.run_cli("list", session="second-provider-session"))

    def test_child_thread_work_belongs_to_the_lead(self):
        self.thread("child", "lead")
        with mock.patch.dict(os.environ, T3CODE_THREAD_ID="child"):
            self.do(f"git worktree add -q -b wt {self.root / 'wt'}", session="child-session")
            with self.assertRaisesRegex(ValueError, "worker"):
                self.run_cli("cleanup", 1)
        self.review()
        self.assertIn("wt", self.report)
        self.assertEqual(self.row("wt")["ownership"], store.CREATED)
        with self.base() as db:
            db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('child', 'running')")
        self.declare("wt")
        self.review()
        self.assertNotEqual(self.row("wt")["recommendation"], review.REMOVE)

    def test_worktree_of_t3_is_left_to_t3(self):
        path = self.t3 / "worktrees/p/wt"
        path.parent.mkdir(parents=True)
        self.do(f"git worktree add -q -b wt {path}")
        self.review(show=False)
        self.declare("wt")
        self.review()
        self.assertNotEqual(self.row("wt")["recommendation"], review.REMOVE)
        self.assertIn("T3", self.row("wt")["reason"])


if __name__ == "__main__":
    unittest.main()
