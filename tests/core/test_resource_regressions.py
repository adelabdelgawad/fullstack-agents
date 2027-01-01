"""One test per finding of the second independent review (R1-R33) that no other file covers. The numbers are those of that review."""
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_cli import T3_TABLES, CommandCase  # noqa: E402
from test_resource_hooks import FakeDocker, HookCase  # noqa: E402
from test_resource_safety import Engine, container  # noqa: E402
from test_resource_store import Case  # noqa: E402

import command_risk  # noqa: E402
import git_state  # noqa: E402
import hook_health  # noqa: E402
import resource_answer as answer  # noqa: E402
import resource_cleanup as cleanup  # noqa: E402
import resource_detect  # noqa: E402
import resource_docker  # noqa: E402
import resource_evidence as evidence  # noqa: E402
import resource_hooks as hooks  # noqa: E402
import resource_inspect as inspection  # noqa: E402
import resource_review as review  # noqa: E402
import resource_store as store  # noqa: E402
import resource_t3  # noqa: E402


class Spellings(HookCase):
    def setUp(self):
        super().setUp()
        self.git("worktree", "add", "-q", str(self.repo / "box"), "-b", "demo")

    def track(self, path, owner="lead-1", kind="artifact"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch() if path.suffix else path.mkdir(exist_ok=True)
        with store.connect() as db:
            store.record(db, store.Actor(owner), {"kind": kind, "identity": str(path), "name": path.name, "ownership": store.CREATED})

    def test_r1_anothers_resource_in_a_renewed_directory(self):
        target = self.repo / "target"
        self.track(target)
        (target / "CACHEDIR.TAG").touch()
        self.allowed("rm -rf target && cargo build")
        self.track(target / "theirs", "lead-2")
        self.refused("rm -rf target && cargo build")

    def test_r2_r3_r4_r7_expansions_and_fixed_operands(self):
        (self.repo / "other").mkdir()
        (self.repo / "other/f").touch()
        self.track(self.repo / "saved.sql", kind="backup")
        for command in ("rm -rf b{ox,ar}", "rm -rf {a..c} {box,}", "find other -exec rm -rf box \\;", "find other -type f -exec sh -c 'rm -rf box' \\;",
                        'git clean -ffd -- "$PWD/box"', "git clean -ffd -- b{ox,ar}", "git -c clean.requireForce=false clean -- saved.sql",
                        "git worktree remove b{ox,}"):
            self.refused(command)
        for command in ("rm -rf bo{x..z}", "rm -rf {a..z..1}ox", "find other -name f -execdir rm -rf ../box \\;", "(cd other) ; find . -name f -execdir rm -rf ../box \\;",
                        "sh -c 'cd other; ls'; find other -name f -exec sh -c 'rm -rf box' \\;", "find . -name f -exec sh -c 'cd other/.. && rm -rf box' \\;",
                        "find . -name f -exec sh -c 'rm -rf \"$(dirname \"$1\")\"' _ {} \\;", "find . -name f -exec rm -rf {}/../../box \\;",
                        "find . -name f -exec sh -c 'cd \"$1\" && rm -rf box' _ {} \\;"):
            self.refused(command)
        (self.repo / "other/f.bak").touch()
        self.track(self.repo / "other/f.sql", kind="backup")
        for command in ("find . -name f -exec rm -f {}.sql \\;", "find . -name f | xargs -I{} rm -f {}.sql", "find . -name f -exec sh -c 'rm -f \"$1.sql\"' _ {} \\;",
                        "t=box; (t=dist); rm -rf $t", "t=box; find other -name f -exec sh -c 't=dist; echo $t' \\; ; rm -rf $t", "t=box; sh -c 't=dist'; rm -rf $t"):
            self.refused(command)
        for command in ("find . -name f -exec rm -f {}.bak \\;", "find . -name f | xargs -I{} rm -f {}.bak", "t=box; (t=dist; rm -rf $t)"):
            self.allowed(command)
        (self.repo / "other/box/.git").mkdir(parents=True)
        for command in ("find . -path './other/f' -execdir rm -rf box \\;", "find ./other/ -path './other/f' -execdir rm -rf box \\;",
                        "find oth* -path 'other/f' -execdir rm -rf box \\;", "find . -path './other/box' -exec rm -rf {} +"):
            self.refused(command)
        self.refused("find other -name f -execdir rm -rf box \\;")
        (self.repo / "box01/.git").mkdir(parents=True)
        for command in ("rm -rf box{01..03}", "rm -rf box{3..01..2}", "rm -rf box{00..10}"):
            self.refused(command)
        for command in ("rm -rf box{1..3}", "rm -rf box{02..09..3}", "find . -name f -execdir rm -rf dist \\;", "find . -name f -execdir grep -l x {} \\;",
                        "rm -rf {dist,build}", "find other -name '*.pyc' -exec rm {} \\;", "git clean -n -- box"):
            self.allowed(command)

    def test_words_stand_for_what_the_shell_makes_of_them(self):
        for path in ("dir[1]/box/.git", "src/foo", "cache/src/foo/.git", "other"):
            (self.repo / path).mkdir(parents=True)
        for command in ("find 'dir[1]' -name box -exec rm -rf {} +", "rm -rf 'dir[1]/box'", "find src -name foo -exec rm -rf cache/{} \\;",
                        "find src -name foo | xargs -I{} rm -rf cache/{}", "(cd cache; find src -name foo) | (cd cache; xargs rm -rf)",
                        "t=box; (for t in dist; do echo $t; done); rm -rf \"$t\"", "for t in dist; do echo $t; done; t=box; rm -rf $t",
                        "t=dist; eval 't=box'; rm -rf \"$t\"", "eval 'cd cache/src'; rm -rf foo", "(eval 't=box'; rm -rf $t)"):
            self.refused(command)
        for command in ("find . -name box -exec rm -rf {}.bak \\;", "find src -name foo -exec rm -rf dist/{} \\;", "t=dist; (eval 't=box'); rm -rf $t", "for t in dist build; do rm -rf $t; done"):
            self.allowed(command)

    def test_what_the_real_bash_removed_unseen(self):
        """Found by comparing generated commands with what bash did."""
        for path in ("app/i/dist/.git", "cache/src/foo/.git", "app/[id]/copy/.git", "app/[id]/dist", "dist", "src"):
            (self.repo / path).mkdir(parents=True)
        for command in ("cd typo; rm -rf box", "cd typo; git worktree remove box", "cd typo && cd src; rm -rf box",
                        "d=build; mkdir -p $d && cd $d && rm -rf ../box", "echo 'Entering build'; cd build; rm -rf box", "find 'app/[id]'/c* -maxdepth 0 -exec rm -rf {} +",
                        "t=dist; unset t; rm -rf cache/$t", "eval 'cd dist' 2>&1 | tee log; rm -rf box", "cd dist | cat; rm -rf box", "cd dist & rm -rf box",
                        "(export t=dist); t=dist; sh -c 'rm -rf cache/$t'", "cd typo && ls; (rm -rf box)", "t=box; eval 'cd typo'; rm -rf $t", "rm -rf cache/dist; cd dist/cache; rm -rf box",
                        "t=dist; sh -c 'rm -rf cache/$t'", "rm -rf cache/$t; t=dist", "cd 'app/[id]'; rm -rf c*", "rm -rf 'app/[id]'/c*"):
            self.refused(command)
        for command in ("mkdir -p new && cd new && rm -rf box", "export t=dist; sh -c 'rm -rf cache/$t'", "cd 'app/[id]' && rm -rf d*", "t=dist; (rm -rf cache/$t)",
                        "f() { rm -rf \"$d\"/*; }; d=src; f", "cd cache && rm -rf box", "cd typo && rm -rf *", "d=build; mkdir -p $d && cd $d && rm -rf box",
                        "cd 'app/[id]' && rm -rf dist", "find . -name nothing | xargs rm -rf", "cd typo && ls && rm -rf box"):
            self.allowed(command)

    def test_r8_a_checkout_at_any_depth(self):
        deep = self.repo / "scratch/a/b/c/copy"
        (deep / ".git").mkdir(parents=True)
        for n in range(300):
            (self.repo / f"scratch/{n}").mkdir()
        self.assertIn("the checkout", self.refused("rm -rf scratch"))
        (deep / ".git").rmdir()
        self.allowed("rm -rf scratch")
        with mock.patch.object(hooks, "LOOK_SECONDS", -1):
            self.assertIn("too large", self.refused("rm -rf scratch"))

    def test_r26_an_unknown_build_directory_with_a_tracked_file(self):
        self.allowed('rm -rf "$tmp/target"')
        self.track(self.root / "elsewhere/target/only.sql", kind="backup")
        self.refused('rm -rf "$tmp/target"')

    @unittest.skipIf(os.getuid() == 0, "root reads everything")
    def test_r27_a_listing_find_could_not_finish(self):
        closed = self.repo / "closed"
        closed.mkdir()
        self.allowed("find . -name nothing | xargs rm -rf")
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        self.refused("find . -name nothing | xargs rm -rf")

    def test_r5_a_piped_failure_proves_nothing(self):
        for command, muted in (("git branch later 2>&1 | tail -n 0", True), ("git branch later | cat", True), ("git branch later", False)):
            link = resource_detect.read(command, str(self.repo)).created[0]["link"]
            self.assertEqual("muted" in link.split(), muted, command)

    def test_r15_a_resource_command_in_anothers_checkout_is_use(self):
        self.track(self.root / "theirs", "lead-2", "worktree")
        self.allowed("rm -rf not-there", cwd=self.root / "theirs")
        with store.connect() as db:
            self.assertEqual([row["owner"] for row in db.execute("SELECT owner FROM users")], ["lead-1"])

    def test_r20_a_failed_comparison_is_told_once(self):
        self.allowed("python3 build.py")
        FakeDocker.down = True
        self.assertIn("could not be checked", hooks.at_stop("lead-1", lambda: True)["systemMessage"])
        self.assertIsNone(hooks.at_stop("lead-1", lambda: True))

    def test_r20_more_objects_than_are_looked_at_is_a_gap(self):
        self.allowed("python3 build.py")
        FakeDocker.there = {("volume", f"v{n}"): str(n) for n in range(5)}
        with store.connect() as db:
            self.assertEqual(evidence.linked(db, "lead-1", [], FakeDocker(), limit=5)[2], "")
            self.assertIn("more than 4 new objects", evidence.linked(db, "lead-1", [], FakeDocker(), limit=4)[2])

    def test_r21_every_removal_that_cannot_be_checked_is_refused(self):
        for command in ("docker compose up -d", "docker compose down", "docker rm a", "rm -rf box", "git clean -fd", "git branch -D demo"):
            self.assertTrue(command_risk.REMOVAL_HINT.search(command), command)
            with mock.patch.object(resource_detect, "read", side_effect=ValueError):
                self.refused(command)

    def test_r23_r24_npm_options(self):
        self.levels = {str(self.root): "STOP"}
        self.refused("npm --registry https://r.example i")
        for command in ("npm --fetch-retries 3 i", "npm --logs-dir cache ci", "pnpm -w add left-pad"):
            self.refused(command)
        self.levels = {"/docker-root": "STOP"}
        for command in ("docker buildx --builder default bake", "docker buildx --builder default build ."):
            self.refused(command)
        self.levels = {str(self.root): "STOP"}
        for command in ("npm install --dry-run", "npm --silent run i", "yarn --silent lint", "npm --json ls", "npm --json view build"):
            self.allowed(command)

    def test_what_find_or_xargs_may_never_run_proves_nothing(self):
        for command, wanted in (("git branch later", "ran chain"), ("find other -name missing -exec git branch later \\;", ""),
                                ("find other -name missing | xargs -r git branch later", ""), ("git -c alias.b='branch later' b", "ran chain"),
                                ("false; git -c alias.b='branch later' b | cat", "ran muted")):
            made = [event for event in resource_detect.read(command, str(self.repo)).created if event["kind"] == "branch"]
            self.assertEqual([set(event["link"].split()) for event in made], [set(wanted.split())], command)

    def test_sequences_are_those_of_bash(self):
        for text in ("{01..03}", "{3..01..2}", "{10..1..-4}", "{-01..1}", "{a..e..2}", "{08..11}", "{1..3}", "{c..a}"):
            wanted = subprocess.run(["bash", "-c", f"echo {text}"], capture_output=True, text=True, check=True).stdout.split()
            self.assertEqual(resource_detect.resource_operands.braces(text)[1:], wanted, text)


class Engines(Case):
    def setUp(self):
        super().setUp()
        self.engine = Engine()
        patch = mock.patch.object(resource_docker, "run", lambda *a, **k: self.engine(*a, **k))
        patch.start()
        self.addCleanup(patch.stop)

    def facts(self, kind, name, host=None):
        return inspection.inspect({"kind": kind, "identity": name, "name": name, "attrs": "{}", "class": "temporary"}, host or inspection.Host())

    def test_r12_only_dockers_own_words_mean_absent(self):
        for said in ("Error response from daemon: No such container: x", "Error: No such object: x", "Error response from daemon: get x: no such volume",
                     "Error response from daemon: network x not found"):
            self.assertTrue(resource_docker._gone(said), said)
        for said in ("dial unix /var/run/docker.sock: connect: no such file or directory", "docker: 'compose' is not a docker command", "context x not found",
                     "", "Error: No such object: x\npermission denied"):
            self.assertFalse(resource_docker._gone(said), said)

    def test_r18_only_what_the_cleanup_did_explains_a_difference(self):
        self.engine.containers = [container("pg", "postgres:16", [("v", "/var/lib/postgresql/data")])]
        self.engine.volumes["v"], self.engine.sizes["v"] = {"Name": "v", "CreatedAt": "2027-01-01T00:00:00Z", "Labels": {}}, "50MB"
        count = lambda n: self.engine.sql.__setitem__(("postgres", resource_docker.NEXT_TRANSACTION), str(n))  # noqa: E731
        count(7)
        host, same = inspection.Host(), cleanup._same_content
        server, volume = self.facts("container", "pg"), self.facts("volume", "v")
        self.assertEqual((server.content, volume.content), ("transaction pgpgpg 7",) * 2)
        item, kept = {"content": server.content, "size": 10}, {"content": volume.content, "size": volume.size}
        self.assertTrue(same(server, item, {"kind": "container"}, host))
        count(9)
        later = self.facts("container", "pg")
        self.assertFalse(same(later, item, {"kind": "container"}, host))  # somebody wrote
        host.wrote.append(("transaction pgpgpg 7", "transaction pgpgpg 9"))  # this cleanup's own dropdb
        self.assertTrue(same(later, item, {"kind": "container"}, host))
        self.engine.containers, self.engine.sizes["v"] = [], "66MB"
        gone = self.facts("volume", "v")
        self.assertFalse(same(gone, kept, {"kind": "volume"}, host))
        host.stopped.add("pgpgpg")
        self.assertTrue(same(gone, kept, {"kind": "volume"}, host))
        for size in (50 * 10 ** 6, 67 * 10 ** 6, 66 * 10 ** 6 + 1):  # without a server that can say, every change counts
            self.assertFalse(same(gone, {"content": "", "size": size}, {"kind": "volume"}, host))

    def test_a_server_speaks_only_for_its_data_directory(self):
        self.engine.containers = [container("pg", "postgres:16", [("v", "/var/lib/postgresql/data"), ("out", "/exports")])]
        self.engine.sql["postgres", resource_docker.NEXT_TRANSACTION] = "7"
        for name in ("v", "out"):
            self.engine.volumes[name], self.engine.sizes[name] = {"Name": name, "CreatedAt": "2027-01-01T00:00:00Z", "Labels": {}}, "50MB"
        self.assertEqual([self.facts("volume", name).content for name in ("v", "out")], ["transaction pgpgpg 7", ""])
        self.engine.containers = [container("pg", "postgres:16", [("out", "/var/lib/postgresql"), ("v", "/var/lib/postgresql/data")])]
        self.assertEqual([self.facts("volume", name).content for name in ("v", "out")], ["transaction pgpgpg 7", ""])

    def test_r33_a_database_waits_with_its_container_and_volume(self):
        names = (("container", "pg"), ("database", "pg/app"), ("volume", "v"), ("volume", "other"))
        with store.connect() as db:
            ids = [store.record(db, self.actor, {"kind": kind, "identity": name, "name": name, "ownership": store.CREATED,
                                                 "attrs": {"container": "pg"} if kind == "database" else {}}) for kind, name in names]
            result = {identifier: (mock.Mock(holders={("container", "pg"): "container pg"} if name == "v" else {}), review.REMOVE, "")
                      for identifier, (_, name) in zip(ids, names)}
            for asked in ids:
                db.execute("UPDATE resources SET decision = CASE id WHEN ? THEN 'deferred' ELSE '' END", (asked,))
                self.assertEqual(review._put_aside(store.owned(db, self.actor), result), {asked} if asked == ids[3] else set(ids[:3]))

    def test_image_names_are_compared_as_docker_completes_them(self):
        for name, wanted in (("redis", "docker.io/library/redis:latest"), ("docker.io/redis:7", "docker.io/library/redis:7"), ("a/b", "docker.io/a/b:latest"),
                             ("index.docker.io/library/redis", "docker.io/library/redis:latest"), ("localhost:5000/x", "localhost:5000/x:latest"),
                             ("ghcr.io/a/b:1", "ghcr.io/a/b:1")):
            self.assertEqual(resource_docker.full_name(name), wanted)


class Files(CommandCase):
    def found(self, path, kind="artifact", **more):
        with store.connect() as db:
            return store.record(db, self.actor, {"kind": kind, "identity": str(path), "name": Path(path).name, "ownership": store.FOUND, **more})

    def commit(self, repo, *more):
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "y", *more], check=True, capture_output=True)

    def test_r6_every_reason_and_every_decision_line_is_shown(self):
        self.worktree()
        other = self.root / "loose"
        other.mkdir()
        (other / "big").write_bytes(b"x" * (101 << 20))
        self.found(other, **{"class": "temporary"})
        self.review(show=False)
        reason = self.row("loose")["reason"]
        lines = [line for line in self.report.splitlines() if line.startswith("- `")]
        self.assertEqual(len(lines), 4, self.report)

        def presented(report):
            with store.connect() as db:
                answer.present(db, self.actor, report)
                return bool(db.execute("SELECT presented_at FROM reviews WHERE id = ?", (self.number,)).fetchone()[0])
        for shortened in (self.report.replace(reason, reason[:20]), *(self.report.replace(line, line[:-9]) for line in lines)):
            self.assertFalse(presented(shortened))
        self.assertTrue(presented(self.report))

    def test_r9_results_in_a_marked_build_directory(self):
        (self.repo / ".git/info/exclude").write_text("target/\nnode_modules/\n")
        path = self.worktree()
        for folder, mark in (("target", "CACHEDIR.TAG"), ("node_modules", ".package-lock.json")):
            (path / folder / "pkg/test").mkdir(parents=True)
            (path / folder / mark).touch()
        (path / "node_modules/pkg/test/sample.csv").touch()  # came with the package
        (path / "target/a.json").touch()
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.REMOVE, self.report)
        for name in ("target/only.sql", "node_modules/only.csv"):
            (path / name).touch()
            self.review()
            self.assertEqual(self.row("wt")["recommendation"], review.KEEP, name)
            (path / name).unlink()

    def test_r9_results_in_a_plain_directory_need_the_users_word(self):
        made = self.root / "export"
        made.mkdir()
        (made / "rows.csv").write_text("x")
        facts = inspection.inspect({"kind": "path", "identity": str(made), "attrs": "{}"}, inspection.Host())
        self.assertEqual((facts.loss, "rows.csv" in facts.doubt[0]), ([], True))

    def test_r13_a_git_failure_is_no_missing_branch(self):
        self.assertEqual(git_state.branch_commit(self.repo, "none"), "")
        self.assertEqual(git_state.branch_commit(self.root / "gone", "main"), "")
        self.assertTrue(git_state.branch_commit(self.repo, "main"))
        (self.repo / ".git/refs/heads/damaged").write_text("oops\n")
        with self.assertRaises(OSError):
            git_state.branch_commit(self.repo, "damaged")
        (self.repo / ".git/refs/heads/damaged").write_text("ref: refs/heads/missing\n")
        with self.assertRaises(OSError):
            git_state.branch_commit(self.repo, "damaged")
        (self.repo / ".git/HEAD").rename(self.repo / ".git/H")
        with self.assertRaises(OSError):
            evidence.native("branch", f"{self.repo}#main", {}, None)
        facts = inspection.inspect({"kind": "branch", "identity": f"{self.repo}#main", "attrs": "{}"}, inspection.Host())
        self.assertTrue(facts.exists and facts.error)

    def test_r16_a_confirmed_branch_is_bound_to_its_commit(self):
        subprocess.run(["git", "-C", str(self.repo), "branch", "old"], check=True)
        first = git_state.branch_commit(self.repo, "old")
        settled = {"confirmed": {"native": first, "doubt": []}}
        for ownership, attrs, before, after in ((store.CONFIRMED, settled, review.REMOVE, review.INVESTIGATE), (store.CREATED, {}, review.REMOVE, review.REMOVE)):
            subprocess.run(["git", "-C", str(self.repo), "branch", "-f", "old", first], check=True)
            identifier = self.found(f"{self.repo}#old", "branch", **{"class": "temporary"})
            with store.connect() as db:
                store.update(db, identifier, ownership=ownership, attrs=json.dumps(attrs))
                look = lambda: review.assess(db, self.actor, store.owned(db, self.actor), inspection.Host())[identifier][1]  # noqa: E731, B023
                self.assertEqual(look(), before)
                self.commit(self.repo)
                subprocess.run(["git", "-C", str(self.repo), "branch", "-f", "old", "main"], check=True)
                self.assertEqual(look(), after, ownership)

    def test_r17_content_counts_where_change_times_do_not(self):
        file, tree = self.root / "file", self.root / "tree"
        tree.mkdir()
        for path in (file, tree / "linked"):
            path.write_text("aaaa")
        os.link(tree / "linked", self.root / "twin")
        for top, path in ((file, file), (tree, tree / "linked")):
            before, st = inspection._walk(top)[0], os.stat(path)
            path.write_text("bbbb")
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertNotEqual(inspection._walk(top)[0], before)
        before = inspection._walk(tree)[0]
        os.link(tree / "linked", self.root / "third")
        self.assertEqual(inspection._walk(tree)[0], before)  # a new link elsewhere is no change
        with mock.patch.object(inspection, "HASHED", 2):
            before = inspection._walk(file)[0]
            file.write_text("cccc")
            self.assertNotEqual(inspection._walk(file)[0], before)

    def test_r17_a_large_file_changed_between_the_samples(self):
        file = self.root / "dump"
        with open(file, "wb") as out:
            out.truncate(512 << 20)
        row = {"kind": "path", "identity": str(file), "attrs": "{}"}
        before, st = inspection.inspect(row, inspection.Host()).fingerprint, os.stat(file)
        self.assertEqual(inspection.inspect(row, inspection.Host()).fingerprint, before)
        with open(file, "r+b") as out:
            out.seek(2 << 20)
            out.write(b"different")
        os.utime(file, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertNotEqual(inspection.inspect(row, inspection.Host()).fingerprint, before)

    def test_r19_an_unproven_resource_inside_can_be_confirmed(self):
        path = self.worktree()
        (path / "__pycache__").mkdir()
        identifier = self.found(path / "__pycache__", **{"class": "temporary"})
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.INVESTIGATE)
        self.assertIn(f"Confirm RV{self.number} RS{identifier}", self.report)
        self.answer(f"Confirm RV# RS{identifier}")
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.REMOVE, self.report)

    def test_r33_the_general_approval_leaves_out_what_was_deferred(self):
        first, second = self.worktree(), self.worktree("two")
        with mock.patch.object(review, "disk_level", return_value="OK"):
            self.answer(f"Defer RV# RS{self.row('wt')['id']}")
            self.review()
            self.assertRegex(self.report, rf"`Approve RV{self.number} RS{self.row('wt')['id']} RS\d+` removes them")  # with its branch
            self.answer("Approve RV#")
            self.clean()
            self.assertEqual((first.exists(), second.exists()), (True, False))
            self.review()
            with self.assertRaisesRegex(answer.Refused, "without its RS id"):
                self.answer("Approve RV#")
            self.assertEqual(self.row("wt")["decision"], "deferred")
            self.answer(f"Approve RV# RS{self.row('wt')['id']}")
            self.clean()
        self.assertFalse(first.exists())

    def test_r33_what_holds_a_deferred_thing_waits_with_it(self):
        outer = self.root / "scratch"
        (outer / "in").mkdir(parents=True)
        for path in (outer, outer / "in"):
            self.found(path, ownership=store.CREATED, **{"class": "temporary"})
        with store.connect() as db:
            ids = {row["name"]: row["id"] for row in store.owned(db, self.actor)}
            for asked in ids:
                db.execute("UPDATE resources SET decision = CASE id WHEN ? THEN 'deferred' ELSE '' END", (ids[asked],))
                rows = store.owned(db, self.actor)
                self.assertEqual(review._put_aside(rows, review.assess(db, self.actor, rows, inspection.Host())), set(ids.values()), asked)

    def test_r33_finished_work_asks_again_once(self):
        self.worktree()
        with mock.patch.object(review, "disk_level", return_value="OK"):
            self.answer("Defer RV#")
            self.assertIn("You deferred these", self.review())
            with mock.patch.object(review, "boundary", return_value="/r/ledger.md 3"):
                self.assertIn("removes all recommended", self.review())
                self.answer("Defer RV#")
                self.assertIn("You deferred these", self.review())

    def test_r33_a_boundary_is_a_ledger_without_open_deliverables(self):
        import task_tracking
        for states, closed in ((["done", "skipped"], True), (["done", "in_progress"], False), ([], False)):
            ledger = {"file": "/l.md", "items": [{"status": state} for state in states]}
            with mock.patch.object(task_tracking, "load_tasks", return_value=ledger):
                self.assertEqual(bool(review.boundary(self.actor)), closed, states)


class Records(Case):
    """What T3, the transcripts and Codex say when a record is damaged or unknown."""

    def setUp(self):
        super().setUp()
        file = self.root / "no-t3/userdata/statev2.sqlite"
        file.parent.mkdir(parents=True)
        self.db = sqlite3.connect(file, isolation_level=None)
        self.addCleanup(self.db.close)
        for table in T3_TABLES:
            self.db.execute(table)
        self.thread("lead", None)

    def thread(self, name, parent, payload=None):
        lineage = {"rootThreadId": "lead", "parentThreadId": parent, "relationshipToParent": "subagent" if parent else None}
        self.db.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, '2027-01-01T00:00:00Z', NULL)",
                        (name, payload or json.dumps({"lineage": lineage})))

    def test_r22_damaged_records_are_a_gap(self):
        self.thread("child", "lead")
        self.assertEqual((resource_t3.descendants("lead"), resource_t3.damaged(), resource_t3.bound()), (["child"], False, set()))
        self.thread("broken", "lead", "{not json")
        self.assertEqual((resource_t3.descendants("lead"), resource_t3.damaged(), resource_t3.bound()), (["child"], True, None))
        os.environ["T3CODE_THREAD_ID"] = "lead"
        with store.connect() as db:
            gaps = review.reconcile(db, store.Actor("s"), "s", mock.Mock())
        self.assertIn("damaged thread record", " ".join(gaps))

    def test_r22_a_codex_child_without_its_session_is_a_gap(self):
        for payload in ("{}", "{not json"):
            self.db.execute("DELETE FROM orchestration_v2_projection_provider_threads")
            self.db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES ('lead', 'codex', ?)", (payload,))
            self.assertEqual(resource_t3.codex_sessions(["lead"]), [None])
            os.environ["T3CODE_THREAD_ID"] = "lead"
            with store.connect() as db:
                self.assertIn("cannot say which Codex sessions", " ".join(review._scan_codex(db, store.Actor("s"), "")))

    def test_r31_an_unknown_run_status_is_no_answer(self):
        for status, wanted in (("completed", False), ("running", True), ("resting", None)):
            self.db.execute("DELETE FROM orchestration_v2_projection_runs")
            self.db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('lead', ?)", (status,))
            self.assertIs(resource_t3.running("lead"), wanted, status)

    def test_r28_one_typed_message_is_the_witness_of_one_entry(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.root / "claude")
        log = self.root / "claude/projects/p/lead-1.jsonl"
        log.parent.mkdir(parents=True)
        entries = {f"R{n}": {"id": f"R{n}", "session": "lead-1", "text": "Approve RV1", "own": "Approve RV1", "truncated": False,
                             "at": f"2027-01-01T00:0{n}:00Z"} for n in (1, 2)}

        def typed(*identifiers):
            log.write_text("".join(json.dumps({"type": "user", "uuid": i, "message": {"content": "Approve RV1"}}) + "\n" for i in identifiers))
            with mock.patch.object(answer.request_inbox, "requests", return_value=entries):
                return [bool(answer.parse(text)) for _, text, _ in answer.messages(self.actor, ".")]
        self.assertEqual(typed("a"), [True, False])
        self.assertEqual(typed("a", "a"), [True, False])
        self.assertEqual(typed("a", "b"), [True, True])

    def test_r32_another_codex_binary_asks_again(self):
        codex = self.root / "codex"
        codex.write_text("1")
        with mock.patch.object(hook_health, "codex_home", return_value=self.root):
            before = hook_health.codex_key(str(codex), ("x", {}))
            self.assertEqual(hook_health.codex_key(str(codex), ("x", {})), before)
            codex.write_text("22")
            self.assertNotEqual(hook_health.codex_key(str(codex), ("x", {})), before)

    def test_an_earlier_inventory_gets_the_new_column(self):
        with store.connect() as db:
            db.execute("ALTER TABLE reviews DROP COLUMN lines")
            db.execute("INSERT INTO reviews (owner, at, items, shown) VALUES ('lead-1', 1, '{}', '{}')")
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT lines FROM reviews").fetchone()[0], "[]")

    def test_r14_no_snapshot_is_no_proof(self):
        name = "a" * 64
        docker = mock.Mock(volumes_of=lambda _: {name: True})
        born = {"volume": (f"{name} t", 1000.0), "container": ("ccc", 1000.0)}
        with mock.patch.object(resource_docker, "object_identity", lambda docker, kind, name: born[kind]), store.connect() as db:
            for known, wanted in ((None, store.FOUND), (False, store.FOUND), (True, store.CREATED)):
                db.execute("DELETE FROM resources")
                identifier = store.record(db, self.actor, {"kind": "container", "identity": "c", "name": "c", "ownership": store.CREATED, "attrs": {"native": "ccc"}}, at=999)
                row = db.execute("SELECT * FROM resources WHERE id = ?", (identifier,)).fetchone()
                with mock.patch.object(evidence, "absent_at_start", return_value=known):
                    review._expand_container(db, self.actor, row, mock.Mock(docker=docker))
                self.assertEqual(store.live(db, "volume", name)["ownership"], wanted, known)


with contextlib.suppress(NameError):
    del CommandCase, HookCase, Case

if __name__ == "__main__":
    unittest.main()
