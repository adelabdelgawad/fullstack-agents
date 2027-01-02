"""The whole way of a resource: hook, command, transcript, review, the user's answer, cleanup. Git and processes are real, Docker is absent."""
import json
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_store import Case, said  # noqa: E402

import resource_answer as answer  # noqa: E402
import resource_cleanup as cleanup  # noqa: E402
import resource_docker  # noqa: E402
import resource_hooks as hooks  # noqa: E402
import resource_inspect as inspection  # noqa: E402
import resource_remove as remove  # noqa: E402
import resource_review as review  # noqa: E402
import resource_store as store  # noqa: E402

GIT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
ROOMY = {"KC_AGENT_DISK_STOP_PERCENT": "101", "KC_AGENT_DISK_STOP_FREE_GIB": "0", "KC_AGENT_DISK_WARN_PERCENT": "101", "KC_AGENT_DISK_WARN_FREE_GIB": "0"}


class FlowCase(Case):
    """Plays the harness: `do` runs a command the way Claude Code does, `says` is a message of the user."""
    session = "lead-1"

    def setUp(self):
        super().setUp()
        os.environ.update(**GIT, **ROOMY)
        self.repo, self.said, self.calls = self.root / "repo", [], 0
        self.repo.mkdir()
        for args in (("init", "-q", "-b", "main"), ("commit", "-q", "--allow-empty", "-m", "x")):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)
        patch = mock.patch.object(answer, "messages", lambda actor, cwd: self.said)
        patch.start()
        self.addCleanup(patch.stop)

    def do(self, command, session=None):
        session, self.calls = session or self.session, self.calls + 1
        call, log = f"call-{self.calls}", self.root / f"{session}.jsonl"
        log.touch()
        hook = {"tool_input": {"command": command}, "cwd": str(self.repo), "session_id": session, "tool_use_id": call, "transcript_path": str(log)}
        refusal, _ = hooks.before_command(hook)
        self.assertEqual(refusal, "", command)
        done = subprocess.run(command, shell=True, cwd=self.repo, capture_output=True, text=True, check=False)
        with log.open("a") as stream:
            stream.write(said(call, done.stdout + done.stderr, bool(done.returncode)))
        return done

    def review(self, show=True, **more):
        with store.connect() as db:
            self.number, self.report = review.review(db, self.actor, repos=[str(self.repo)], **more)
        if show:
            hooks.presented(self.session, self.report)
        return self.report

    def says(self, text):
        self.said.append((f"m{len(self.said)}", text.replace("RV#", f"RV{getattr(self, 'number', 0)}"), time.time()))

    def answer(self, text):
        self.says(text)
        with store.connect(immediate=True) as db:
            return answer.answer(db, self.actor, self.number, str(self.repo))

    def clean(self):
        return cleanup.cleanup(store.connect, self.actor, self.number, str(self.repo))

    def row(self, name, kind="%"):
        with store.connect() as db:
            return dict(db.execute("SELECT * FROM resources WHERE name = ? AND kind LIKE ? AND kind <> 'branch' ORDER BY id DESC", (name, kind)).fetchone())

    def declare(self, *names, klass="temporary"):
        with store.connect() as db:
            for name in names:
                db.execute("UPDATE resources SET class = ? WHERE name = ?", (klass, name))

    def state(self):
        with store.connect() as db:
            return db.execute("SELECT state FROM reviews WHERE id = ?", (self.number,)).fetchone()[0]


class Files(FlowCase):
    def setUp(self):
        super().setUp()
        real = resource_docker.run

        def run(*argv, **more):
            if argv[0] == "docker":
                raise resource_docker.Missing("docker is not installed")
            return real(*argv, **more)
        patch = mock.patch.object(resource_docker, "run", run)
        patch.start()
        self.addCleanup(patch.stop)

    def worktree(self, name="wt"):
        self.do(f"git worktree add -q -b {name} {self.root / name}")
        with store.connect() as db:
            hooks._missing(self.session)
        self.review(show=False)
        self.declare(name)
        self.review()
        return self.root / name

    def test_worktree_from_creation_to_removal(self):
        path = self.worktree()
        row = self.row("wt")
        self.assertIn(f"Approve RV{self.number}", self.report)
        self.assertIn("RECOMMEND REMOVE", self.report)
        self.assertTrue(path.exists())
        self.answer("Approve RV#")
        text = self.clean()
        self.assertFalse(path.exists(), text)
        self.assertEqual((self.row("wt")["state"], self.state()), ("released", "cleanup completed"), text)
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claims").fetchone()[0], 0)
        self.assertEqual(row["ownership"], store.CREATED)
        with self.assertRaises(answer.Refused):
            self.clean()

    def test_nothing_goes_without_a_plain_answer(self):
        path = self.worktree()
        for words in ("1", "yes", "Approve RV# but keep the branch", "should I Approve RV#?"):
            with self.assertRaises(answer.Refused):
                self.answer(words)
            with self.assertRaises(answer.Refused):
                self.clean()
        self.assertTrue(path.exists())

    def test_undeclared_or_unproven_is_never_recommended(self):
        self.do(f"git worktree add -q -b a {self.root / 'a'}")
        subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", "-b", "b", str(self.root / "b")], check=True, capture_output=True)
        self.review()
        with store.connect() as db:
            branch = db.execute("SELECT * FROM resources WHERE kind = 'branch'").fetchone()
        self.assertEqual((branch["class"], branch["recommendation"]), ("", review.INVESTIGATE))
        self.assertEqual(self.row("b")["ownership"], store.FOUND)  # made by nobody's command, seen against the snapshot
        self.assertIn(f"Confirm RV{self.number} RS{self.row('b')['id']}", self.report)
        self.declare("b")
        self.answer(f"Confirm RV# RS{self.row('b')['id']}")
        self.review()
        self.assertEqual(self.row("b")["recommendation"], review.REMOVE)
        self.assertTrue((self.root / "b").exists())

    def test_change_after_the_answer_voids_it(self):
        path = self.worktree()
        self.answer("Approve RV#")
        (path / "__pycache__").mkdir()
        (path / "__pycache__/x.pyc").write_text("x")
        text = self.clean()
        self.assertIn("SKIPPED", text)
        self.assertTrue(path.exists())
        self.assertEqual(self.state(), "cleanup failed")

    def test_unsaved_work_is_kept(self):
        self.do(f"git worktree add -q -b wt {self.root / 'wt'}")
        (self.root / "wt/notes.txt").write_text("mine")
        self.review(show=False)
        self.declare("wt")
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.KEEP)
        self.assertIn("notes.txt", self.report)

    def test_another_session_using_it_stops_the_removal(self):
        path = self.worktree()
        self.answer("Approve RV#")
        self.do(f"ls {path}", session="other-session")
        self.do(f"git -C {path} log -1", session="other-session")
        with store.connect() as db:
            store.note_use(db, store.Actor("other-session"), "worktree", str(path))
        self.assertIn("SHARED", self.clean())
        self.assertTrue(path.exists())

    def test_running_process_holds_the_path(self):
        path = self.worktree()
        self.answer("Approve RV#")
        child = subprocess.Popen(["sleep", "60"], cwd=path)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.assertIn(f"process {child.pid}", self.clean())
        self.assertTrue(path.exists())

    def test_keep_rests_until_it_changes(self):
        path = self.worktree()
        self.answer("Keep RV#")
        self.assertIn("you chose to keep it", self.review())
        (path / "__pycache__").mkdir()
        self.assertEqual((self.review(), self.row("wt")["recommendation"])[1], review.REMOVE)

    def test_defer_rests_until_asked_or_tighter(self):
        self.worktree()
        with mock.patch.object(review, "disk_level", return_value="OK"):
            self.answer("Defer RV#")
            self.assertIn("You deferred these", self.review())
            self.assertIn("removes all recommended", self.review(deferred=True))
        with mock.patch.object(review, "disk_level", return_value="WARN"):
            self.assertIn("removes all recommended", self.review())

    def test_interrupted_cleanup_is_closed_and_not_repeated(self):
        path = self.worktree()
        self.answer("Approve RV#")
        with mock.patch.object(remove, "perform", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.clean()
        self.assertEqual(self.state(), "cleanup failed")
        with store.connect() as db:
            self.assertIn("interrupted", db.execute("SELECT results FROM approvals").fetchone()[0])
        with self.assertRaises(answer.Refused):
            self.clean()
        self.assertTrue(path.exists())

    def test_dead_cleanup_releases_its_claim(self):
        self.worktree()
        self.answer("Approve RV#")
        with store.connect(immediate=True) as db:
            answer.claim(db, self.actor, self.number, str(self.repo))
            db.execute("UPDATE claims SET process = '999999999:1'")
        with store.connect() as db:
            review.reap(db)
            self.assertEqual(db.execute("SELECT count(*) FROM claims").fetchone()[0], 0)
        self.assertEqual(self.state(), "cleanup failed")

    def test_repaired_inventory_recommends_nothing_old(self):
        self.worktree()
        time.sleep(0.01)
        store.repair()
        self.assertIn("INCOMPLETE", self.review())
        self.assertEqual(self.row("wt")["recommendation"], review.INVESTIGATE)

    def test_stop_hook_waits_for_the_review_to_be_shown(self):
        self.do(f"git worktree add -q -b wt {self.root / 'wt'}")
        self.assertIn("nobody has reviewed", hooks.at_stop(self.session, lambda: True))
        self.review(show=False)
        self.assertIn("has not reached the user", hooks.at_stop(self.session, lambda: True))
        hooks.presented(self.session, self.report)
        self.assertIsNone(hooks.at_stop(self.session, lambda: True))

    def test_a_python_that_cannot_hold_a_process_says_so(self):
        child = subprocess.Popen(["sleep", "60"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        with mock.patch.object(remove, "os", mock.Mock(spec=["close"])), self.assertRaisesRegex(OSError, "by hand"):
            remove.stop(store.process_mark(child.pid))
        self.assertIsNone(child.poll())

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "this build of Python cannot do it")
    def test_process_is_stopped_only_when_it_is_the_same(self):
        child = subprocess.Popen(["sleep", "60"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        with self.assertRaises(remove.Changed):
            remove.stop(f"{child.pid}:1")
        self.assertIsNone(child.poll())
        remove.stop(store.process_mark(child.pid))
        self.assertEqual(child.wait(5), -signal.SIGTERM)


class Delete(Case):
    """Removal of a path while others may change it."""
    def setUp(self):
        super().setUp()
        self.path = self.root / "d"
        self.path.mkdir()
        (self.path / "f").write_text("x")
        st = os.lstat(self.path)
        self.native = f"{st.st_dev}:{st.st_ino}"

    def left(self):
        return sorted(p.name for p in self.root.iterdir() if p.name != "state")

    def test_removes_exactly_the_approved_directory(self):
        remove.delete(str(self.path), self.native, lambda p: "")
        self.assertEqual(self.left(), [])

    def test_replaced_directory_stays(self):
        self.path.rename(self.root / "old")
        self.path.mkdir()
        with self.assertRaises(remove.Changed):
            remove.delete(str(self.path), self.native, lambda p: "")
        self.assertEqual(self.left(), ["d", "old"])

    def test_last_moment_user_gets_it_back(self):
        with self.assertRaises(remove.Changed):
            remove.delete(str(self.path), self.native, lambda p: "process 1")
        self.assertEqual((self.left(), (self.path / "f").read_text()), (["d"], "x"))

    def test_link_in_the_way_is_not_followed(self):
        real = self.root / "real"
        self.path.rename(self.root / "moved")
        real.mkdir()
        (self.root / "moved").rename(real / "d")
        (self.root / "link").symlink_to(real)
        with self.assertRaises(OSError):
            remove.delete(str(self.root / "link/d"), self.native, lambda p: "")
        self.assertTrue((real / "d/f").exists())

    def test_name_taken_meanwhile_is_not_overwritten(self):
        file = self.root / "file"
        file.write_text("old")
        st = os.lstat(file)

        def taken(_):
            file.write_text("new")
            return "somebody"
        with self.assertRaises(OSError) as caught:
            remove.delete(str(file), f"{st.st_dev}:{st.st_ino}", taken)
        self.assertEqual(file.read_text(), "new")
        self.assertIn(inspection.LEFTOVER, str(caught.exception))

    def test_leftover_of_a_dead_cleanup_is_found(self):
        aside = self.root / f"{inspection.LEFTOVER}1-ab"
        self.path.rename(aside)
        row = {"kind": "path", "identity": str(self.path), "attrs": json.dumps({"native": self.native}), "class": ""}
        self.assertIn(str(aside), inspection.inspect(row, inspection.Host()).error)


class Order(unittest.TestCase):
    def rows(self, *rows):
        return [{"id": i, "kind": k, "identity": n, "attrs": json.dumps(a)} for i, k, n, a in rows]

    def test_users_go_before_what_they_use(self):
        rows = self.rows((1, "volume", "v", {}), (2, "container", "c", {}), (3, "database", "c/app", {"container": "c"}), (4, "image", "i", {}))
        items = dict.fromkeys(["1.remove", "2.stop", "2.remove", "3.drop", "4.remove"])
        keys, needs = cleanup.order(items, rows, {1: {("container", "c"): ""}, 4: {("container", "c"): ""}})
        self.assertEqual(keys[:3], ["3.drop", "2.stop", "2.remove"])
        self.assertEqual(needs["1.remove"], {"2.remove"})


if __name__ == "__main__":
    unittest.main()
