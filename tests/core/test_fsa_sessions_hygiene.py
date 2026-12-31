import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/scripts"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "PATH": os.environ["PATH"], "HOME": "/nonexistent"}


def run(*args, env=None, cwd=None):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, env=env, cwd=cwd, timeout=120,
                          check=False)


class FsaSessionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        project = Path(self.tmp.name) / "projects" / "-home-u-workspace-shop"
        project.mkdir(parents=True)
        lines = [
            {"type": "user", "timestamp": "2026-10-30T08:00:00Z", "message": {"content": "fix the invoice totals"}},
            {"type": "user", "timestamp": "2026-10-30T08:01:00Z", "isMeta": True, "message": {"content": "meta"}},
            {"type": "user", "timestamp": "2026-10-30T08:02:00Z",
             "message": {"content": "<task-notification>done</task-notification>"}},
            {"type": "user", "timestamp": "2026-10-30T08:03:00Z",
             "message": {"content": "<command-name>/copy</command-name>"}},
            {"type": "assistant", "timestamp": "2026-10-30T08:04:00Z",
             "message": {"id": "m1", "model": "claude-opus-5-5",
                         "usage": {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 1000}}},
        ]
        (project / "abcdef12-0000-0000-0000-000000000000.jsonl").write_text("\n".join(map(json.dumps, lines)))
        self.env = {**os.environ, "CLAUDE_CONFIG_DIR": self.tmp.name, "HOME": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def test_find_matches_only_typed_prompts(self):
        out = run(SCRIPTS / "fsa-sessions", "find", "--days", "4000", "invoice", env=self.env).stdout
        self.assertIn("abcdef12-0000", out)
        self.assertIn("fix the invoice totals", out)
        self.assertEqual(run(SCRIPTS / "fsa-sessions", "find", "--days", "4000", "done", env=self.env).stdout, "")

    def log_request(self, repo, at, session, text):
        """One prompt in the request log of `repo`, as the prompt hook writes it."""
        lib = str(SCRIPTS / "lib")
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import coordination_log as c\n"
                "c._now_iso = lambda: sys.argv[3]\n"
                "with c.locked(sys.argv[2]) as p: c.append_locked(p, sys.argv[4], 'request.received', "
                "id='R' + sys.argv[3], text=sys.argv[5], text_sha256='x', host_id=None)")
        done = run("python3", "-I", "-c", code, lib, repo, at, session, text, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_find_reads_requests_whose_transcript_is_gone_in_any_language(self):
        repo = Path(self.tmp.name) / "shop"
        repo.mkdir()
        self.env["FSA_TASKS_DIR"] = str(Path(self.tmp.name) / "tasks")
        self.log_request(repo, "2026-10-01T08:00:00Z", "old1", "العملا بيشتكوا إن الفواتير ناقصة")
        self.log_request(repo, "2026-10-02T08:00:00Z", "old2", "Totals are wrong AGAIN in the invoice")
        self.log_request(repo, "2019-01-01T08:00:00Z", "ancient", "invoice from long ago")
        find = (SCRIPTS / "fsa-sessions", "find", "--here", "--days", "400")
        out = run(*find, "الفواتير", "again", env=self.env, cwd=repo).stdout
        self.assertIn("old1", out)
        self.assertIn("old2", out)
        self.assertNotIn("NOT SEARCHED", out)
        self.assertIn("1 requests here contain Arabic text", run(*find, "nothing", env=self.env, cwd=repo).stdout)
        self.assertIn("1 requests here contain no Arabic text", run(*find, "الفواتير", env=self.env, cwd=repo).stdout)
        self.assertNotIn("ancient", run(*find, "invoice", env=self.env, cwd=repo).stdout)
        self.assertNotIn("abcdef12", run(*find, "invoice", env=self.env, cwd=repo).stdout)
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        self.assertEqual(run(*find, "invoice", env=self.env, cwd=other).stdout, "")
        for term, found in (("فاتورة", True), ("المريض", False), ("فاتوره ناقصه", True), ("ناقصة فاتورة", False), ("فاتورة ناقصة", True), ("إن", True)):
            self.assertEqual("old1" in run(*find, term, env=self.env, cwd=repo).stdout, found, term)

    def test_replies_show_how_the_matching_turn_ended(self):
        def said(text):
            return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
        def typed(second, text):
            return {"type": "user", "timestamp": f"2026-10-30T09:00:0{second}Z", "message": {"content": text}}
        lines = [typed(1, "delivery is broken"), said("Checking."), said("The dashboard is healthy, no problem found."),
                 typed(2, "thanks"), said("You are welcome.")]
        path = Path(self.tmp.name) / "projects/-home-u-workspace-shop/beef0000-0000-0000-0000-000000000000.jsonl"
        path.write_text("\n".join(map(json.dumps, lines)))
        out = run(SCRIPTS / "fsa-sessions", "find", "--days", "4000", "--replies", "broken", env=self.env).stdout
        self.assertIn("no problem found", out)
        self.assertNotIn("welcome", out)

    def transcript(self, cwd, session, lines, directory=None):
        folder = Path(self.tmp.name) / "projects" / (directory or re.sub(r"[^A-Za-z0-9]", "-", str(cwd)))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{session}.jsonl").write_text("\n".join(json.dumps({"cwd": str(cwd), **line}) for line in lines))

    @staticmethod
    def user(at, content):
        return {"type": "user", "timestamp": at, "message": {"content": content}}

    @staticmethod
    def lead(*texts):
        return {"type": "assistant", "message": {"content": [{"type": "text", "text": text} for text in texts]}}

    def test_here_never_reads_a_project_with_a_similar_name(self):
        root = Path(self.tmp.name).resolve()
        for name in ("shop", "shop-private", "shop/api"):
            (root / name).mkdir(parents=True)
            run("git", "init", "-q", root / "shop", env=GIT_ENV)
            self.transcript(root / name, name.replace("/", "+"), [self.user("2026-10-30T08:00:00Z", f"invoice of {name}")])
        out = run(SCRIPTS / "fsa-sessions", "find", "--here", "--days", "4000", "invoice", env=self.env, cwd=root / "shop").stdout
        self.assertIn("invoice of shop/api", out)
        self.assertIn("invoice of shop\n", out)
        self.assertNotIn("private", out)

    def test_a_reply_belongs_to_its_own_request(self):
        block = [{"type": "text", "text": "now rename the button"}, {"type": "image", "source": {}}]
        self.transcript("/srv/x", "blocks", [
            self.user("2026-10-30T08:00:00Z", "exports are empty"), self.lead("Looking.", "The exports are healthy."),
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "exports are empty"}]}},
            self.user("2026-10-30T08:05:00Z", block), self.lead("Renamed.")])
        find = (SCRIPTS / "fsa-sessions", "find", "--days", "4000", "--replies")
        out = run(*find, "exports", env=self.env).stdout
        self.assertIn("The exports are healthy.", out)
        self.assertNotIn("Renamed", out)
        self.assertIn("reply: Renamed.", run(*find, "button", env=self.env).stdout)

    def test_here_follows_the_recorded_folder_not_its_name(self):
        root = Path(self.tmp.name).resolve()
        for name in ("shop-api", "shop/api"):
            (root / name).mkdir(parents=True)
        run("git", "init", "-q", root / "shop", env=GIT_ENV)
        run("git", "init", "-q", root / "shop/api", env=GIT_ENV)
        encoded = re.sub(r"[^A-Za-z0-9]", "-", str(root / "shop-api"))
        self.transcript(root / "shop/api", "nested", [self.user("2026-10-30T08:00:00Z", "invoice of the nested repository")], encoded)
        self.transcript(root / "shop-api", "own", [self.user("2026-10-30T08:00:00Z", "invoice of the flat one")], encoded)
        (Path(self.tmp.name) / "projects" / encoded / "bare.jsonl").write_text(
            json.dumps(self.user("2026-10-30T08:00:00Z", "invoice of nobody")))
        find = (SCRIPTS / "fsa-sessions", "find", "--here", "--days", "4000", "invoice")
        flat = run(*find, env=self.env, cwd=root / "shop-api").stdout
        self.assertEqual(re.findall("invoice of .*", flat), ["invoice of the flat one"])
        self.assertIn("record no folder", flat)
        self.assertNotIn("nested", run(*find, env=self.env, cwd=root / "shop").stdout)
        self.assertIn("nested", run(*find, env=self.env, cwd=root / "shop/api").stdout)

    def test_a_repeated_report_keeps_each_answer(self):
        repo = Path(self.tmp.name).resolve() / "shop"
        repo.mkdir()
        self.env["FSA_TASKS_DIR"] = str(Path(self.tmp.name) / "tasks")
        text = "refunds are missing"
        self.transcript(repo, "s1", [self.user("2026-10-01T08:00:00Z", text), self.lead("All healthy."),
                                     self.user("2026-10-02T08:00:00Z", text), self.lead("Confirmed broken.")])
        for hour in ("01T08", "02T08", "03T08"):
            self.log_request(repo, f"2026-10-{hour}:00:01Z", "s1", text)
        out = run(SCRIPTS / "fsa-sessions", "find", "--here", "--days", "4000", "--replies", "refunds", env=self.env, cwd=repo).stdout
        self.assertEqual(re.findall("reply: (.*)", out), ["none recorded", "Confirmed broken.", "All healthy."])

    def test_a_host_message_neither_hides_the_answer_nor_the_later_conclusion(self):
        notice = "<task-notification>done</task-notification>"
        for meta in (False, True):
            self.transcript("/srv/n", f"notice{meta}", [
                self.user("2026-10-01T08:00:00Z", "payouts are broken"), self.lead("Payouts failed."),
                {**self.user("2026-10-01T09:00:00Z", notice), "isMeta": meta}, self.lead("The build passed.")])
        out = run(SCRIPTS / "fsa-sessions", "find", "--days", "4000", "--replies", "payouts", env=self.env).stdout
        self.assertEqual(re.findall("(?:reply|message): (.*)", out), ["Payouts failed.", "The build passed."] * 2)

    def test_every_answer_between_host_messages_is_shown_with_its_origin(self):
        notice = self.user("2026-10-01T09:00:00Z", "<task-notification>done</task-notification>")
        self.transcript("/srv/m", "many-notices", [
            self.user("2026-10-01T08:00:00Z", "payouts are broken"), self.lead("Checking."), notice,
            self.lead("Confirmed broken."), notice, notice, self.lead("Build green.")])
        self.transcript("/srv/m", "early-notice", [
            self.user("2026-10-02T08:00:00Z", [{"type": "text", "text": "payouts are late"}, {"type": "text", "text": notice["message"]["content"]}]),
            notice, self.lead("Build green.")])
        find = (SCRIPTS / "fsa-sessions", "find", "--days", "4000", "--replies")
        self.assertEqual(re.findall("    (.*)", run(*find, "payouts", env=self.env).stdout), [
            "reply: none recorded", "after a host message: Build green.",
            "reply: Checking.", "after a host message: Confirmed broken.", "after a host message: Build green."])
        self.assertEqual(run(*find, "notification", env=self.env).stdout, "")

    def test_only_the_same_moment_makes_a_logged_request_a_duplicate(self):
        repo = Path(self.tmp.name).resolve() / "shop"
        repo.mkdir()
        self.env["FSA_TASKS_DIR"] = str(Path(self.tmp.name) / "tasks")
        self.transcript(repo, "s1", [self.user("2026-10-04T08:00:00Z", "refunds are missing")])
        for day in ("01", "04"):
            self.log_request(repo, f"2026-10-{day}T08:00:01Z", "s1", "refunds are missing")
        out = run(SCRIPTS / "fsa-sessions", "find", "--here", "--days", "4000", "refunds", env=self.env, cwd=repo).stdout
        self.assertEqual(re.findall(r"2026-10-\d\d", out), ["2026-10-04", "2026-10-01"])

    def test_a_deleted_folder_still_belongs_to_its_nearest_repository(self):
        root = Path(self.tmp.name).resolve() / "a"
        (root / "b").mkdir(parents=True)
        for repo in (root, root / "b"):
            run("git", "init", "-q", repo, env=GIT_ENV)
        self.transcript(root / "b/src", "inner", [self.user("2026-10-30T08:00:00Z", "invoice inner")])
        self.transcript(root / "src", "outer", [self.user("2026-10-30T08:00:00Z", "invoice outer")])
        for repo, own in ((root, "invoice outer"), (root / "b", "invoice inner")):
            out = run(SCRIPTS / "fsa-sessions", "find", "--here", "--days", "4000", "invoice", env=self.env, cwd=repo).stdout
            self.assertEqual(re.findall("invoice .*", out), [own])

    def test_pictures_end_a_turn_and_other_agents_are_not_the_user(self):
        self.transcript("/srv/z", "mixed", [
            self.user("2026-10-01T08:00:00Z", "cargo is late"), self.lead("First answer."),
            self.user("2026-10-01T09:00:00Z", [{"type": "image", "source": {}}]), self.lead("Picture answer."),
            self.user("2026-10-01T10:00:00Z", "cargo is lost"), self.lead("Second answer."),
            self.user("2026-10-01T11:00:00Z", [{"type": "tool_result", "content": "x"}, {"type": "text", "text": "stop"}]),
            self.lead("Stopped."),
            self.user("2026-10-01T12:00:00Z", "<task-notification>cargo report</task-notification>")])
        out = run(SCRIPTS / "fsa-sessions", "find", "--days", "4000", "--replies", "cargo", env=self.env).stdout
        self.assertEqual(re.findall("reply: (.*)", out), ["Second answer.", "First answer."])

    def test_find_is_bounded_newest_first_and_skips_prompts_older_than_asked(self):
        self.transcript("/srv/y", "many", [self.user("2019-01-01T08:00:00Z", "refund ancient")] + [
            self.user(f"2026-10-{day:02}T08:00:00Z", f"refund number {day}") for day in range(1, 21)])
        out = run(SCRIPTS / "fsa-sessions", "find", "--days", "1000", "--limit", "5", "refund", env=self.env).stdout
        self.assertEqual(re.findall(r"refund number (\d+)", out), ["20", "19", "18", "17", "16"])
        self.assertIn("15 older matches not shown", out)
        self.assertEqual(run(SCRIPTS / "fsa-sessions", "find", "--limit", "-1", "refund", env=self.env).returncode, 2)

    def test_the_codex_bundle_ships_the_same_history_search(self):
        bundle = SCRIPTS.parents[1] / "fullstack-agents-codex/scripts/fsa-sessions"
        self.assertIn("fix the invoice totals", run(bundle, "find", "--days", "4000", "invoice", env=self.env).stdout)

    def test_prompts_and_list(self):
        prompts = run(SCRIPTS / "fsa-sessions", "prompts", env=self.env).stdout.splitlines()
        self.assertEqual([p.split("\t")[3] for p in prompts], ["fix the invoice totals", "/copy"])
        listing = run(SCRIPTS / "fsa-sessions", "list", env=self.env).stdout
        self.assertIn("abcdef12", listing)
        self.assertIn("1 sessions", listing)


class FsaHygieneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "app"
        self.git("init", "-q", "-b", "main", self.repo)
        (self.repo / "a.txt").write_text("a")
        self.git("-C", self.repo, "add", "a.txt")
        self.git("-C", self.repo, "commit", "-qm", "a")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        p = run("git", *args, env=GIT_ENV)
        self.assertEqual(p.returncode, 0, p.stderr)

    def add_worktree(self, name, commit=False, untracked=False):
        path = Path(self.tmp.name) / name
        self.git("-C", self.repo, "worktree", "add", "-q", "-b", name, path)
        if commit:
            (path / f"{name}.txt").write_text(name)
            self.git("-C", path, "add", f"{name}.txt")
            self.git("-C", path, "commit", "-qm", name)
        if untracked:
            (path / "notes.md").write_text("brief")
        return path

    def test_worktrees_are_classified_and_left_untouched(self):
        self.add_worktree("merged")
        self.add_worktree("notes", untracked=True)
        self.add_worktree("unmerged", commit=True)
        before = run("git", "-C", self.repo, "worktree", "list", env=GIT_ENV).stdout
        out = run(SCRIPTS / "fsa-hygiene", self.tmp.name, "--no-size", env={**os.environ, **GIT_ENV}).stdout
        verdicts = {line.split("[")[1].split("]")[0]: line.split()[0] + (" safe" if line.startswith("probably")
                                                                         else "") for line in out.splitlines()
                    if "[" in line}
        self.assertEqual(verdicts["merged"], "safe")
        self.assertEqual(verdicts["notes"], "probably safe")
        self.assertEqual(verdicts["unmerged"], "keep")
        self.assertEqual(verdicts["main"], "keep")
        self.assertEqual(run("git", "-C", self.repo, "worktree", "list", env=GIT_ENV).stdout, before)


if __name__ == "__main__":
    unittest.main()
