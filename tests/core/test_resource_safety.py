"""What may never be removed or approved: each test is a way in which an earlier version lost data or misread the user's word.

Git, files and processes are real. Docker is played at the level of its command line."""
import contextlib
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_cli import T3, CommandCase  # noqa: E402
from test_resource_store import Case  # noqa: E402

import git_state  # noqa: E402
import resource_answer as answer  # noqa: E402
import resource_docker  # noqa: E402
import resource_inspect as inspection  # noqa: E402
import resource_remove as remove  # noqa: E402
import resource_review as review  # noqa: E402
import resource_store as store  # noqa: E402


class Paths(CommandCase):
    def ignored(self, text):
        exclude = self.repo / ".git/info/exclude"
        exclude.write_text(text + "\n")

    def again(self, name="wt"):
        self.review()
        return self.row(name)["recommendation"]

    def track(self, kind, path, owner, **more):
        with store.connect() as db:
            return store.record(db, store.Actor(owner), {"kind": kind, "identity": str(path), "name": Path(path).name, "ownership": store.CREATED, **more})

    def test_results_in_a_build_directory_are_not_rebuilt(self):
        """DL3: the name of an ignored directory is no proof that a tool makes its content again."""
        path = self.worktree()
        self.ignored("build/\ntarget/\nnode_modules/\n__pycache__/")
        for folder, file, kept in (("build", "only-copy.sql", True), ("build", "main.js", False), ("target", "report.txt", True),
                                   ("target", "CACHEDIR.TAG", False), ("node_modules", ".package-lock.json", False),
                                   ("__pycache__", "a.cpython-312.pyc", False), ("__pycache__", "kept.sqlite", True)):
            (path / folder).mkdir(exist_ok=True)
            (path / folder / file).write_text("x")
            self.assertEqual(self.again(), review.KEEP if kept else review.REMOVE, f"{folder}/{file}: {self.row('wt')['reason']}")
            if kept:
                (path / folder / file).unlink()
                if not any((path / folder).iterdir()):
                    (path / folder).rmdir()

    def test_a_marked_directory_with_a_data_file_is_kept(self):
        (self.root / "target").mkdir()
        (self.root / "target/CACHEDIR.TAG").touch()
        self.assertTrue(git_state.rebuilt(self.root, "target/", []))
        self.assertFalse(git_state.rebuilt(self.root, "target/", ["target/a/app.sqlite"]))

    def test_a_directory_with_anothers_resource_inside_stays(self):
        """DL2, CO3: what another session tracks inside is seen, and nobody can take up what is being removed."""
        path = self.worktree()
        inner = path / "__pycache__"
        inner.mkdir()
        identifier = self.track("artifact", inner, "other-session")
        self.assertEqual(self.again(), review.KEEP)
        self.assertIn("of another session inside it", self.report)
        with store.connect() as db:
            db.execute("DELETE FROM resources WHERE id = ?", (identifier,))
        identifier = self.track("artifact", inner, self.session, **{"class": "shared"})
        self.assertEqual(self.again(), review.REMOVE, self.report)
        self.answer("Approve RV#")
        with store.connect(immediate=True) as db:
            answer.claim(db, self.actor, self.number, str(self.repo))
        with store.connect() as db:
            for place in (inner, path):
                with self.assertRaises(store.Claimed):
                    store.note_use(db, store.Actor("other-session"), "artifact" if place == inner else "worktree", str(place))
            with self.assertRaises(store.Claimed):
                store.refuse_inside_claimed(db, str(path / "new"))

    def test_an_unproven_path_inside_holds_its_parent(self):
        path = self.worktree()
        (path / "__pycache__").mkdir()
        self.track("artifact", path / "__pycache__", self.session, ownership=store.FOUND)
        self.assertEqual(self.again(), review.INVESTIGATE)
        self.assertIn("inside it is not free to go", self.row("wt")["reason"])

    def test_content_that_changes_at_the_last_moment_survives(self):
        """CO1: compared again after the move aside, or right before git removes a worktree."""
        path, real = self.worktree(), remove.perform
        self.ignored("late.txt")
        self.again()
        self.answer("Approve RV#")

        def late(step, seen, changed):
            (path / "late.txt").write_text("work")
            return real(step, seen, changed)
        with mock.patch.object(remove, "perform", late):
            self.assertIn("its content changed at the last moment", self.clean())
        self.assertEqual((path / "late.txt").read_text(), "work")

    def test_a_moved_tree_has_the_same_digest(self):
        tree = self.root / "tree"
        (tree / "a").mkdir(parents=True)
        (tree / "a/f").write_text("x")
        before = inspection._walk(tree)[0]
        tree.rename(self.root / "aside")
        self.assertEqual(inspection._walk(self.root / "aside")[0], before)
        st = os.lstat(self.root / "aside")
        facts = inspection.Facts(digest=before)

        def changed(place):
            (Path(place) / "a/f").write_text("newer")
            return inspection.changed_since(place, facts, inspection.Host())
        with self.assertRaisesRegex(remove.Changed, "content changed"):
            remove.delete(str(self.root / "aside"), f"{st.st_dev}:{st.st_ino}", changed)
        self.assertEqual((self.root / "aside/a/f").read_text(), "newer")

    def test_an_incomplete_look_offers_nothing_until_confirmed(self):
        """FR3: and it is complete again once everything is settled."""
        self.worktree()
        with mock.patch.object(review, "reconcile", return_value=["2 commands whose result is not known yet"]):
            self.assertEqual(self.again(), review.INVESTIGATE)
            self.assertNotIn(f"`Approve RV{self.number}`", self.report)
            self.answer(f"Confirm RV# RS{self.row('wt')['id']}")
            self.assertEqual(self.again(), review.REMOVE, self.report)
        with mock.patch.object(review, "reconcile", return_value=["something else"]):
            self.assertEqual(self.again(), review.INVESTIGATE)
        with store.connect() as db:
            store.mark(db, f"degraded:{self.session}", "disk full")
        with mock.patch.object(review, "reconcile", return_value=["something else"]):
            self.assertIn("could not be recorded", self.review())
        self.assertEqual(self.again(), review.REMOVE)
        self.assertNotIn("INCOMPLETE", self.report)

    def test_confirmation_is_bound_to_what_was_seen(self):
        """AP4: the object, the newest review and a day."""
        subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", str(self.root / "b")], check=True, capture_output=True)
        self.track("worktree", self.root / "b", self.session, ownership=store.FOUND, attrs={"native": "1:1"})
        self.review()
        row = self.row("b")["id"]
        with self.assertRaisesRegex(answer.Refused, "review again"):  # another object has that name
            self.answer(f"Confirm RV# RS{row}")
        with store.connect() as db:
            db.execute("UPDATE resources SET attrs = '{}' WHERE id = ?", (row,))
        self.review()
        old = self.number
        with mock.patch.object(answer, "APPROVAL_SECONDS", -1), self.assertRaisesRegex(answer.Refused, "older"):
            self.answer(f"Confirm RV# RS{row}")
        (self.root / "c").mkdir()
        self.track("artifact", self.root / "c", self.session, attrs={})
        (self.root / "c/f").write_bytes(b"x" * (101 << 20))
        self.review()
        self.assertNotEqual(self.number, old)
        self.number = old
        with self.assertRaisesRegex(answer.Refused, "newer"):
            self.answer(f"Confirm RV# RS{row}")

    def test_later_words_about_a_review_suspend_an_approval(self):
        """AP5."""
        path = self.worktree()
        for words in ("Do not approve RV#", f"what is in rv{self.number}?", "Approve RV#\nbut wait"):
            self.answer("Approve RV#")
            self.says(words)
            with self.assertRaisesRegex(answer.Refused, "no plain decision"):
                self.clean()
        self.says(f"and RV{self.number}7 is fine")  # another review
        self.assertTrue(path.exists())
        self.answer("Approve RV#")
        self.assertIn("REMOVED", self.clean())

    def test_a_quiet_review_cannot_be_approved(self):
        """AP2."""
        (self.root / "small").mkdir()
        self.do("true")
        self.track("artifact", self.root / "small", self.session, **{"class": "temporary"})
        self.review()
        with store.connect() as db:
            row = db.execute("SELECT * FROM reviews").fetchone()
            self.assertEqual((row["items"], row["shown"]), ("{}", "{}"))
            answer.present(db, self.actor, f"RV{row['id']}")
            self.assertIsNone(db.execute("SELECT presented_at FROM reviews").fetchone()[0])

    def test_many_resources_are_reviewed_and_removed_quickly(self):
        """PF1, PF5: nesting is worked out once; inspection stays linear."""
        rows = [{"id": n, "kind": "path", "identity": f"/r/{n % 50}/{n}", "name": "x"} for n in range(20000)]
        start = time.perf_counter()
        facts = inspection.Facts()
        self.assertEqual(len(review.removable(rows, {row["id"]: (facts, review.REMOVE, "") for row in rows})), 20000)
        self.assertLess(time.perf_counter() - start, 1.5)
        self.do("true")
        folder, count = self.root / "many", 1500
        folder.mkdir()
        with store.connect() as db:
            for n in range(20000):
                db.execute("INSERT INTO resources (kind, identity, name, owner, source, state, attrs, created_at, updated_at, ownership)"
                           " VALUES ('path', ?, 'x', ?, 'hook', 'active', '{}', 1, 1, 'created')", (f"/nowhere/{n}", f"s{n % 500}"))
            for n in range(count):
                (folder / str(n)).mkdir()
                store.record(db, self.actor, {"kind": "worktree" if n == 0 else "path", "identity": str(folder / str(n)), "name": str(n), "class": "temporary",
                                              "ownership": store.CREATED})
            db.execute("UPDATE resources SET kind = 'artifact' WHERE kind = 'worktree'")
        (folder / "0/big").write_bytes(b"x" * (101 << 20))
        start = time.perf_counter()
        self.review()
        reviewed = time.perf_counter() - start
        self.assertEqual(self.row("0")["recommendation"], review.REMOVE, self.report[:3000])
        self.assertLess(reviewed, 15)
        self.answer(f"Approve RV# RS{self.row('0')['id']}")
        start = time.perf_counter()
        self.assertIn("REMOVED", self.clean())
        self.assertLess(time.perf_counter() - start, 10)
        self.assertFalse((folder / "0").exists())


class Threads(T3):
    def child_worktree(self):
        self.thread("child", "lead")
        with mock.patch.dict(os.environ, T3CODE_THREAD_ID="child"):
            self.do(f"git worktree add -q -b wt {self.root / 'wt'}", session="child-session")
        self.review()
        self.declare("wt")

    def broken(self):
        return mock.patch.object(review.resource_t3, "_query", return_value=None)

    def test_unreadable_records_of_t3_are_no_answer(self):
        """T31, T34: nobody may decide, and nothing is offered."""
        self.child_worktree()
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.REMOVE, self.report)
        with self.broken():
            self.assertIsNone(review.resource_t3.manages(self.root / "wt"))
            self.assertTrue(self.actor.is_worker(deep=True))
            self.assertFalse(self.actor.is_worker())
            with self.assertRaisesRegex(ValueError, "cannot name"):
                self.run_cli("cleanup", self.number)
            self.assertIn("T3's records cannot be read", self.review())
        self.assertNotIn(f"`Approve RV{self.number}`", self.report)

    def test_a_worker_that_may_still_run_is_a_user(self):
        """T32, T33."""
        self.child_worktree()
        with mock.patch.object(review.resource_t3, "running", return_value=None):
            self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.INVESTIGATE)
        self.assertIn("still runs", self.row("wt")["reason"])
        self.do(f"git worktree add -q -b two {self.root / 'two'}")
        self.thread("helper", "lead")
        with mock.patch.dict(os.environ, T3CODE_THREAD_ID="helper"), store.connect() as db:
            store.note_use(db, store.Actor("helper-session"), "worktree", str(self.root / "two"))
        self.review()
        with mock.patch.dict(os.environ, T3CODE_THREAD_ID="helper"), store.connect() as db:
            store.note_use(db, store.Actor("helper-session"), "worktree", str(self.root / "two"))
        self.declare("two")
        with self.base() as db:
            db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('helper', 'running')")
        self.review()
        self.assertEqual(self.row("two")["recommendation"], review.SHARED, self.report)

    def test_a_missing_codex_transcript_is_a_gap(self):
        """T34."""
        with self.base() as db:
            db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES ('lead', 'codex', ?)",
                       (json.dumps({"nativeThreadRef": {"nativeId": "01a2-gone"}}),))
        self.do(f"git worktree add -q -b wt {self.root / 'wt'}")
        self.assertIn("the transcript of Codex session 01a2-gone is missing", self.review())


class Engine:
    """Docker's command line, answered from a table."""
    def __init__(self):
        self.containers, self.volumes, self.images, self.sizes, self.diff, self.sql, self.fail = [], {}, {}, {}, "", {}, ""

    def __call__(self, *argv, timeout=60, cwd=None):
        words = argv[1:]
        if self.fail and self.fail in " ".join(words):
            return 1, "", "connection reset"
        if words[:2] == ("ps", "-aq"):
            return 0, "\n".join(c["Id"] for c in self.containers), ""
        if words[:2] == ("system", "df"):
            return 0, json.dumps({"Volumes": [{"Name": n, "Size": s} for n, s in self.sizes.items()], "Images": []}), ""
        if words[0] == "diff":
            return 0, self.diff, ""
        if words[0] == "exec":
            return 0, self.sql.get((words[words.index("-d") + 1], words[-1]), ""), ""
        if "-s" in words:
            return 0, "10", ""
        if words[1] == "inspect":
            known = {"container": {x: c for c in self.containers for x in (c["Id"], c["Name"][1:])}, "volume": self.volumes, "image": self.images}[words[0]]
            found = [known[name] for name in words[2:] if name in known]
            return (0 if len(found) == len(words) - 2 else 1), json.dumps(found), "" if len(found) == len(words) - 2 else "Error: No such object: x"
        return 0, "", ""


def container(name, image="nginx", mounts=(), running=True, env=()):
    return {"Id": name * 3, "Name": f"/{name}", "Created": "2027-01-01T00:00:00Z", "Image": "sha", "State": {"Running": running, "StartedAt": "x"},
            "Config": {"Image": image, "Env": list(env), "Labels": {}}, "NetworkSettings": {"Networks": {}, "Ports": {}},
            "Mounts": [{"Type": "volume", "Name": n, "Destination": d} for n, d in mounts], "HostConfig": {}}


for _name in [name for name in dir(T3) if name.startswith("test_")]:
    setattr(Threads, _name, None)  # they run in their own file


class Docker(Case):
    def setUp(self):
        super().setUp()
        self.engine = Engine()
        patch = mock.patch.object(resource_docker, "run", lambda *a, **k: self.engine(*a, **k))
        patch.start()
        self.addCleanup(patch.stop)

    def facts(self, kind, name, host=None):
        row = {"kind": kind, "identity": name, "name": name, "attrs": "{}", "class": "temporary"}
        return inspection.inspect(row, host or inspection.Host())

    def volume(self, name, size="5MB"):
        self.engine.volumes[name] = {"Name": name, "CreatedAt": "2027-01-01T00:00:00Z", "Labels": {}}
        self.engine.sizes[name] = size

    def test_unknown_contents_are_a_doubt_even_when_temporary(self):
        """DL8: only the user's own word lifts it."""
        self.volume("v")
        self.assertTrue(self.facts("volume", "v").doubt)
        self.engine.sizes["v"] = "0B"
        self.assertEqual(self.facts("volume", "v").doubt, [])
        self.engine.containers = [container("r", "redis:7")]
        self.assertIn("redis", self.facts("container", "r").doubt[0])

    def test_what_a_container_wrote(self):
        """DL8: data is kept, other files are asked about, what a running system writes is neither."""
        self.engine.containers = [container("c", mounts=[("v", "/data")])]
        for diff, loss, doubt in (("C /app\nC /app/exports\nA /app/exports/unique.csv", True, False), ("C /srv\nA /srv/notes", False, True),
                                  ("C /run\nA /run/nginx.pid\nC /etc\nC /etc/nginx\nC /etc/nginx/conf.d\nC /etc/nginx/conf.d/default.conf", False, False),
                                  ("A /data\nA /data/x.csv", False, False), ("C /tmp\nA /tmp/x.json", False, False), ("C /srv\nD /srv/old", False, False)):
            self.engine.diff = diff
            facts = self.facts("container", "c")
            self.assertEqual((bool(facts.loss), bool(facts.doubt)), (loss, doubt), diff)

    def test_tables_in_the_default_database_count(self):
        """DL8."""
        self.engine.containers = [container("pg", "postgres:16", [("v", "/var/lib/postgresql/data"), ("w", "/backup")], env=["POSTGRES_DB=app"])]
        self.volume("v")
        self.volume("w")
        self.engine.sql = {("postgres", resource_docker.LIST_DATABASES): "postgres\napp"}
        self.assertEqual((self.facts("container", "pg").doubt, self.facts("volume", "v").doubt), ([], []))
        self.assertTrue(self.facts("volume", "w").doubt)  # the server keeps something else there
        self.engine.sql["app", resource_docker.HAS_TABLES] = "1"
        self.assertIn("default database: app", self.facts("container", "pg").doubt[0])
        self.assertTrue(self.facts("volume", "v").doubt)

    def test_a_failed_inspection_is_no_empty_answer(self):
        """FR2: one call that fails must not read as `no container uses it`."""
        self.engine.containers = [container("c", mounts=[("v", "/data")])]
        self.volume("v")
        self.assertIn(("container", "c"), self.facts("volume", "v").holders)
        for fail in ("container inspect", "ps -aq", "volume inspect", "system df"):
            self.engine.fail = fail
            facts = self.facts("volume", "v")
            self.assertTrue(facts.error, fail)
        self.engine.fail = "volume ls"
        with self.assertRaises(resource_docker.Unavailable):
            resource_docker.Docker().members("p")

    def test_a_hook_waits_for_docker_only_so_long(self):
        """PF2: one deadline for all calls, and no call with a longer limit of its own."""
        limits = []
        with mock.patch.object(resource_docker, "run", lambda *a, timeout=60, **k: limits.append(timeout) or (0, "", "")):
            docker = resource_docker.Docker(timeout=2)
            docker.members("p")
            self.assertLessEqual(max(limits), 2)
            docker.deadline = time.monotonic() - 1
            with self.assertRaises(resource_docker.Unavailable):
                docker.names("volume")

    def test_names_are_asked_again_right_before(self):
        """CO2: an image goes by id, a volume only while its name still means the same one."""
        import resource_cleanup as cleanup
        self.engine.images["i:1"] = {"Id": "sha256:a", "RepoTags": ["i:1"]}
        self.assertEqual(self.facts("image", "i:1").steps[0][1], ["docker", "rmi", "sha256:a"])
        self.volume("v")
        facts = self.facts("volume", "v")
        changed = cleanup._asked_anew({"kind": "volume", "identity": "v"}, facts)
        self.assertEqual(changed("v"), "")
        self.engine.containers = [container("c", mounts=[("v", "/data")])]
        self.assertIn("mounts it", changed("v"))
        self.engine.volumes["v"]["CreatedAt"] = "2027-01-01T00:00:09Z"
        self.assertIn("something else", changed("v"))

    def test_written_after_the_approval(self):
        """CO4: sizes are read anew once its container is gone, and compared with what the user saw."""
        import resource_cleanup as cleanup
        self.volume("v")
        self.engine.containers = [container("c", mounts=[("v", "/data")])]
        host = inspection.Host()
        facts = self.facts("volume", "v", host)
        item = {"content": facts.content, "size": facts.size}
        self.assertEqual(item, {"content": "", "size": 5 * 10 ** 6})
        self.engine.containers, self.engine.sizes["v"] = [], "9MB"
        self.assertTrue(cleanup._same_content(self.facts("volume", "v", inspection.Host(host)), item, {"kind": "volume"}, host))  # the old accounting
        self.assertFalse(cleanup._same_content(self.facts("volume", "v", inspection.Host(host, sizes=False)), item, {"kind": "volume"}, host))

    def test_an_anonymous_volume_needs_more_than_its_label(self):
        """OW4: one that was there before, or that the command named, is not this task's."""
        import resource_evidence as evidence
        name, made = "a" * 64, 1798761600
        self.engine.volumes[name] = {"Name": name, "CreatedAt": "2027-01-01T00:00:00Z", "Labels": {"com.docker.volume.anonymous": ""}}
        self.engine.containers = [container("c", mounts=[(name, "/data")])]

        def owner(at=made - 1, seen=(), **config):
            self.engine.containers[0]["HostConfig"] = config
            with store.connect() as db, mock.patch.object(evidence, "absent_at_start", return_value=name not in seen):
                db.execute("DELETE FROM resources")
                identifier = store.record(db, self.actor, {"kind": "container", "identity": "c", "name": "c", "ownership": store.CREATED, "attrs": {"native": "ccc"}}, at=at)
                row = db.execute("SELECT * FROM resources WHERE id = ?", (identifier,)).fetchone()
                review._expand_container(db, self.actor, row, inspection.Host())
                return store.live(db, "volume", name)["ownership"]
        self.assertEqual(owner(), store.CREATED)
        self.assertEqual(owner(seen=(name,)), store.FOUND)
        self.assertEqual(owner(Binds=[f"{name}:/data"]), store.FOUND)
        self.assertEqual(owner(at=made + 2), store.FOUND)


with contextlib.suppress(NameError):
    del T3, CommandCase, Case

if __name__ == "__main__":
    unittest.main()
