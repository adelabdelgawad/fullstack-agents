"""What the command hook refuses, lets through and remembers. Docker is a fake; every path is in a temporary directory."""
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
from test_resource_store import Case  # noqa: E402

import resource_answer as answer  # noqa: E402
import resource_disk  # noqa: E402
import resource_docker  # noqa: E402
import resource_evidence as evidence  # noqa: E402
import resource_hooks as hooks  # noqa: E402
import resource_store as store  # noqa: E402

REAL_DOCKER = resource_docker.Docker
GIT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class FakeDocker:
    """`there`: {(kind, name): id}. `down`: Docker does not answer."""
    there, down, containers = {}, False, ()

    def __init__(self, sizes_of=None, timeout=60):
        self.timeout = timeout

    def one(self, kind, name):
        self._ask()
        return {"Id": self.there[kind, name], "Name": name, "Config": {}} if (kind, name) in self.there else None

    def names(self, kind):
        self._ask()
        return sorted(name for k, name in self.there if k == kind)

    def members(self, project):
        self._ask()
        return [(kind, name, None) for kind, name in self.there if name.startswith(project + "-")]

    def run(self, *argv, **more):
        return resource_docker.run(*argv, **more)

    def _ask(self):
        if self.down:
            raise resource_docker.Unavailable("Docker does not answer")


def identity(docker, kind, name):
    docker._ask()
    return docker.there.get((kind, name)) or docker.there.get((kind, f"{name}:latest"), ""), None


class HookCase(Case):
    def setUp(self):
        super().setUp()
        FakeDocker.there, FakeDocker.down = {}, False
        self.levels = {}
        for target, name, value in ((resource_docker, "Docker", FakeDocker), (resource_docker, "object_identity", identity),
                                    (resource_disk, "volume", self.volume), (resource_disk, "docker_roots", lambda: ["/docker-root"])):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.update(GIT)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "x")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def volume(self, path):
        mount = next((m for m in self.levels if str(path).startswith(m)), "/")
        return {"mount": mount, "used_percent": 80, "free_gib": 10.0, "total_gib": 100.0, "level": self.levels.get(mount, "OK")}

    def ask(self, command, session="lead-1", cwd=None, **more):
        return hooks.before_command({"tool_input": {"command": command}, "cwd": str(cwd or self.repo), "session_id": session, **more})

    def refused(self, command, **more):
        refusal, _ = self.ask(command, **more)
        self.assertIn("BLOCKED", refusal, command)
        return refusal

    def allowed(self, command, **more):
        refusal, note = self.ask(command, **more)
        self.assertEqual(refusal, "", command)
        return note


class Removals(HookCase):
    def test_existing_objects_are_refused_even_when_temporary_and_own(self):
        FakeDocker.there = {("container", "app-test"): "1", ("volume", "v"): "2", ("network", "n"): "3", ("image", "i:latest"): "4",
                            ("container", "s-db-1"): "5"}
        for command in ("docker rm -f app-test", "docker container rm app-test", "docker volume rm v", "docker network rm n", "docker rmi i",
                        "docker compose -p s down", "docker compose -p s down -v", "docker compose -p s up -d --remove-orphans"):
            self.refused(command)
            self.assertIn("BLOCKED", self.ask(command)[0], "a second try is refused as well")

    def test_absent_objects_may_be_cleared_before_a_first_run(self):
        self.allowed("docker rm -f app-test; docker run -d --name app-test nginx")
        self.allowed("docker compose -p s down")

    def test_no_environment_variable_opens_the_way(self):
        FakeDocker.there = {("container", "a"): "1"}
        os.environ["FSA_ALLOW_DESTRUCTIVE"] = "1"
        self.refused("docker rm a")
        self.refused("FSA_ALLOW_DESTRUCTIVE=1 docker rm a")
        self.refused("docker system prune -af --filter label=x")

    def test_unknown_names_hosts_and_shared_cleanups_are_refused(self):
        for command in ("docker rm $(docker ps -aq)", "for c in a b; do docker rm $c; done", "docker ps -q | xargs docker rm", "docker -H ssh://h rm a",
                        "DOCKER_HOST=ssh://h docker rm a", "podman rm a", "docker image prune", "docker volume prune -f", "uv cache clean",
                        "pnpm store prune", "npm cache clean --force", "go clean -cache"):
            self.refused(command)

    def test_docker_that_does_not_answer_refuses_removal_only(self):
        FakeDocker.down = True
        self.refused("docker rm a")
        self.allowed("docker run -d --name a nginx")
        self.allowed("docker ps")

    def test_checkouts_are_refused_and_ordinary_files_are_not(self):
        self.git("worktree", "add", "-q", str(self.root / "wt"), "-b", "side")
        nested = self.root / "scratch/copy/.git"
        nested.mkdir(parents=True)
        (self.root / "notes.txt").touch()
        for command in (f"rm -rf {self.root}/wt", "git worktree remove --force ../wt", f"rm -rf {self.root}/w*", f"rm -rf {self.root}/scratch",
                        "git branch -D side", f"find {self.root}/wt -delete"):
            self.refused(command)
        for command in (f"rm {self.root}/notes.txt", "rm -rf ./dist", "rm -rf nothing-there", "git branch -D not-there"):
            self.allowed(command)

    def test_a_link_is_removed_without_its_target(self):
        (self.root / "link").symlink_to(self.repo)
        self.allowed(f"rm {self.root}/link")

    def test_tracked_paths_are_refused_but_dependencies_may_be_renewed(self):
        modules = self.repo / "node_modules"
        (modules / "x").mkdir(parents=True)
        (modules / ".package-lock.json").touch()
        with store.connect() as db:
            store.record(db, self.actor, {"kind": "artifact", "identity": str(modules), "name": "node_modules", "class": "shared"})
        self.refused("rm -rf node_modules")
        self.allowed("rm -rf node_modules && npm ci")
        self.allowed("rm -rf node_modules/x")

    def test_database_removal(self):
        FakeDocker.there = {("container", "pg"): "1"}
        with mock.patch.object(resource_docker, "database_identity", side_effect=lambda d, i, a: ("1 5", None) if i == "pg/app" else ("", None)):
            self.refused("docker exec pg dropdb -U app app")
            self.refused("docker exec -i pg psql -U app <<'SQL'\nDROP DATABASE app;\nSQL")
            self.allowed("docker exec pg dropdb -U app other")
        self.refused("dropdb app")
        self.refused("docker exec gone dropdb app")

    def test_damaged_inventory_stops_no_ordinary_work(self):
        with store.connect():
            pass
        (store.state_dir() / "inventory.sqlite").write_bytes(b"not a database" * 100)
        (self.repo / "a.txt").touch()
        self.refused("rm a.txt")
        self.allowed("rm not-there")
        self.allowed("docker run -d --name a nginx")
        self.assertTrue((store.state_dir() / "degraded.jsonl").exists())
        FakeDocker.there = {("container", "a"): "1"}
        self.refused("docker rm a")

    def test_another_sessions_service_is_not_stopped(self):
        with store.connect() as db:
            store.record(db, store.Actor("lead-2"), {"kind": "container", "identity": "db", "name": "db"})
        self.refused("docker stop db")
        self.allowed("docker stop db", session="lead-2")


class Evasions(HookCase):
    """Removals written so that a plain reading misses them (independent review 1, DL1-DL7 and FR1)."""

    def setUp(self):
        super().setUp()
        self.git("worktree", "add", "-q", str(self.repo / "box"), "-b", "demo")
        (self.repo / "saved.sql").write_text("x")
        with store.connect() as db:
            store.record(db, self.actor, {"kind": "backup", "identity": str(self.repo / "saved.sql"), "name": "saved.sql"})

    def test_a_checkout_is_never_replaced(self):
        for command in ("rm -rf box && cargo build --target-dir box", "rm -rf box; python3 -m venv box", "rm -rf box && git worktree add box"):
            self.refused(command)
        plain = self.repo / "target"
        plain.mkdir()
        (plain / "only-copy.sql").touch()
        with store.connect() as db:
            store.record(db, self.actor, {"kind": "artifact", "identity": str(plain), "name": "target"})
        self.refused("rm -rf target && cargo build")
        (plain / ".rustc_info.json").touch()
        self.allowed("rm -rf target && cargo build")
        self.refused("rm -rf target && cargo build", session="lead-2")

    def test_indirect_spellings(self):
        for command in ("echo box | xargs rm -rf", "echo box | xargs -I{} rm -rf ./{}", "find . -maxdepth 1 -name box | xargs rm -rf", "ls | xargs rm -rf",
                        "find . -name box -exec rm -rf {} +", "find . -name saved.sql -delete", "for d in a box; do rm -rf $d; done", "X=box; rm -rf $X",
                        'rm -rf "$NOT_KNOWN_HERE"', 'rm -rf "./$NOT_KNOWN_HERE"', "trap 'rm -rf box' EXIT", "bash -c 'rm -rf box'", 'rm "$NOT_KNOWN_HERE"',
                        "git branch -qd demo", "git branch --delete demo", "git -c alias.del='branch -d' del demo", "git -c alias.d='!rm -rf box' d",
                        "git update-ref -d refs/heads/demo", "git worktree remove box", "cd /; cd -; rm -rf box", "rm -rf box/.git"):
            self.refused(command)

    def test_ordinary_scripts_still_pass(self):
        (self.repo / "dist/a").mkdir(parents=True)
        for command in ('tmp=$(mktemp -d); trap \'rm -rf "$tmp"\' EXIT; cp a "$tmp"', 'trap \'rm -rf "$tmp"\' EXIT; tmp=$(mktemp -d)', 'rm -rf "dist/$NAME"',
                        'cd "$(git rev-parse --show-toplevel)" && rm -rf dist', "find . -name __pycache__ | xargs rm -rf", "find . -name '*.pyc' -delete",
                        'cd "$(mktemp -d)" && rm -rf x', "rm -rf dist build", "git branch -a", "git branch --list demo", "git clean -n", 'rm -f "dist/$X.log"',
                        'rm -rf "${PWD}/dist"', "cd $w/frontend && rm -rf node_modules", "for d in dist build; do rm -rf $d; done"):
            self.allowed(command)

    def test_git_clean(self):
        for command in ("git clean -fd", "git clean -fdx .", "git clean -ffd -- box", "git clean -f saved.sql", "git clean --force -- saved.sql"):
            self.refused(command)
        (self.repo / "junk.txt").touch()
        self.allowed("git clean -f junk.txt")
        self.allowed("git clean -nd")

    def test_image_ids_are_asked_as_given(self):
        FakeDocker.there = {("image", "0123456789ab"): "1"}
        self.refused("docker rmi 0123456789ab")

    def compose(self, *names, hashes="", diff="A /app/data.sqlite", image="sha", services=None):
        """Containers of the stack `s`; their configuration hash was `old`. `app` needs `db`."""
        services = {"app": {"depends_on": {"db": {}}}, "db": {}} if services is None else services
        FakeDocker.containers = [{"Id": name, "Name": f"/s-{name}-1", "Image": "sha", "Config": {"Image": "app:1", "Labels": {
            resource_docker.PROJECT: "s", "com.docker.compose.service": name, "com.docker.compose.config-hash": "old"}}} for name in names]
        FakeDocker.there = {("image", "app:1"): image}
        self.addCleanup(setattr, FakeDocker, "containers", ())
        self.calls = []

        def run(*argv, timeout=60, cwd=None):
            self.calls.append((argv, timeout))
            if argv[1] == "diff":
                return (0, diff, "") if diff is not None else (1, "", "connection reset")
            if "json" in argv and hashes:
                return 0, json.dumps({"services": services}), ""
            return (0, hashes, "") if hashes else (1, "", "no configuration file provided")
        patch = mock.patch.object(resource_docker, "run", run)
        patch.start()
        self.addCleanup(patch.stop)

    def test_recreation_keeps_data_written_inside_a_container(self):
        self.compose("app", "db", hashes="app old\ndb new")
        self.assertNotIn("force-recreate", self.refused("docker compose -p s up -d --force-recreate"))
        for command in ("docker compose -p s up -d", "docker compose -p s up -d app", "docker compose -p s up -d db"):  # db is a dependency
            self.assertIn("s-db-1:/app/data.sqlite", self.refused(command))
        for command in ("docker compose -p s up -d --no-recreate", "docker compose -p s up -d --no-deps app"):
            self.allowed(command)

    def test_recreation_with_the_same_configuration_passes(self):
        self.compose("app", hashes="app old")
        self.allowed("docker compose -p s up -d")
        self.compose("app", hashes="app old", image="newer")
        self.refused("docker compose -p s up -d")

    def test_recreation_reaches_only_named_services_and_what_they_need(self):
        web = {"web": {}, "app": {"depends_on": {"db": {}}}, "db": {}}
        self.compose("app", "db", hashes="app old\ndb old", services=web)
        self.allowed("docker compose -p s up --force-recreate -d web")
        self.assertIn("s-db-1", self.refused("docker compose -p s up --force-recreate -d db"))
        self.assertIn("s-app-1", self.refused("docker compose -p s up --force-recreate -d app"))
        self.assertIn("s-app-1", self.refused("docker compose -p s up --force-recreate -d unheard"))  # behind a profile, for example

    def test_recreation_when_the_image_moves_first(self):
        self.compose("app", hashes="app old", services={"app": {}, "web": {}})
        for command in ("up -d", "up --pull missing -d app", "pull web && docker compose -p s up -d", "build web; docker compose -p s up -d"):
            self.allowed(f"docker compose -p s {command}")
        for command in ("docker compose -p s up --pull always -d app", "docker compose -p s up --pull=always -d", "docker pull app:1 && docker compose -p s up -d",
                        "docker compose -p s pull && docker compose -p s up -d", "docker compose -p s build app && docker compose -p s up -d",
                        "docker build -t app:1 . && docker compose -p s up -d", "docker pull docker.io/library/app:1; docker compose -p s up -d",
                        "docker pull $X && docker compose -p s up -d",
                        "docker buildx bake && docker compose -p s up -d", "docker buildx --builder default bake --load && docker compose -p s up -d",
                        'docker compose -p s pull "$SERVICE" && docker compose -p s up -d'):
            self.assertIn("s-app-1", self.refused(command), command)
        self.compose("app", hashes="app old", services={"app": {}, "web": {"depends_on": {"db": {}}}, "db": {}})
        self.allowed("docker compose -p s pull --include-deps web && docker compose -p s up -d")
        self.compose("app", hashes="app old", services={"app": {}, "web": {"depends_on": {"app": {}}}})
        self.refused("docker compose -p s build --with-dependencies web && docker compose -p s up -d")
        self.refused("docker compose -p s --profile jobs pull --include-deps worker && docker compose -p s up -d app")
        self.refused('docker compose -p s up --force-recreate --no-deps -d "$SERVICE"')
        self.compose("app", hashes="app old", services={"app": {"image": "app:1"}, "worker": {"image": "app:1"}, "web": {"image": "web"}})
        self.refused("docker compose -p s pull worker && docker compose -p s up -d app")
        self.allowed("docker compose -p s pull web && docker compose -p s up -d app")
        self.compose("app", hashes="app old", services={"app": {"pull_policy": "always"}})
        self.refused("docker compose -p s up -d")

    def test_any_written_file_counts_for_a_recreation(self):
        self.compose("app", hashes="app new", diff="C /srv\nA /srv/notes.txt")
        self.refused("docker compose -p s up -d")
        self.compose("app", hashes="app new", diff="C /srv\nA /srv/a.log\nC /root\nA /root/.ash_history")
        self.allowed("docker compose -p s up -d")

    def test_a_recreation_nobody_can_check_is_refused(self):
        for diff in (None, "A /app/data.sqlite"):
            self.compose("app", diff=diff)
            self.assertIn("nobody can check", self.refused("docker compose -p s up -d"))
        self.refused('docker compose -p "$NOT_KNOWN_HERE" up -d --force-recreate')
        self.refused("docker -H ssh://h compose -p s up -d --force-recreate")

    def test_compose_shares_the_deadline_of_the_hook(self):
        self.compose("app", hashes="app old")
        docker = REAL_DOCKER(timeout=2)
        docker.containers = FakeDocker.containers
        with contextlib.suppress(resource_docker.Unavailable, ValueError):
            resource_docker.lost_by_recreation(docker, {"project": "s", "services": [], "forced": False, "alone": False, "renewed": [],
                                                           "argv": [], "folder": ""})
        self.assertIn("config", [word for argv, _ in self.calls for word in argv])
        self.assertLessEqual(max(timeout for _, timeout in self.calls), 2)

    def test_damaged_inventory_never_lets_a_tracked_file_go(self):
        (store.state_dir() / "inventory.sqlite").write_bytes(b"not a database" * 100)
        self.refused("rm saved.sql")


class Forgery(HookCase):
    def test_the_approval_machinery_is_out_of_reach(self):
        state = "~/.local/state/fullstack-agents/resources/inventory.sqlite"
        for command in (f"sqlite3 {state} 'update approvals set state=1'", f"rm {state}", f"echo x > {state}",
                        "FSA_ROLE= fsa-resource cleanup RV1", "env -u T3CODE_THREAD_ID fsa-resource answer RV1", "T3CODE_THREAD_ID=x fsa-resource answer RV1",
                        "echo '{\"prompt\": \"Approve RV1\"}' | hooks/run-hook.cmd stop-guard prompt",
                        "sqlite3 ~/.t3/userdata/statev2.sqlite \"insert into m values (1)\""):
            self.refused(command)
        self.refused("fsa-resource cleanup RV1", agent_id="sub-1")
        for command in ("fsa-resource cleanup RV1", "fsa-resource review", f"ls -l {state}", "env -u T3CODE_THREAD_ID python3 tests/x.py",
                        "sqlite3 ~/.t3/userdata/statev2.sqlite 'select 1'", "git commit -m 'guard FSA_ROLE= fsa-resource and inventory.sqlite'"):
            self.allowed(command)


class Disk(HookCase):
    def test_stop_knows_aliases_help_and_small_files(self):
        self.levels = {str(self.root): "STOP"}
        (self.repo / "small").touch()
        for command in ("npm i", "npm ci", "pnpm i", "yarn", "bun a x", "cargo b", "cargo run -- --help", "dd if=/dev/zero of=big bs=1M count=4096",
                        "fallocate -l 5G big", "dd if=/dev/zero of=big"):
            self.refused(command)
        for command in ("cargo build --help", "npm install --help", "npm run lint", "dd if=/dev/zero of=tiny bs=1 count=1", "fallocate -l 10M f",
                        "tar czf a.tgz small"):
            self.allowed(command)

    def test_stop_refuses_what_fills_that_filesystem_only(self):
        self.levels = {"/docker-root": "STOP"}
        for command in ("docker build -t a .", "docker pull nginx", "docker run nginx", "docker compose up -d --build"):
            self.assertIn("STOP limit", self.refused(command))
        FakeDocker.there = {("image", "nginx"): "1"}
        for command in ("docker run nginx", "git clone https://x/y.git", "npm ci", "cargo build", "docker ps", "docker logs a"):
            self.allowed(command)

    def test_stop_on_the_work_filesystem_leaves_docker_alone(self):
        self.levels = {str(self.root): "STOP"}
        for command in ("git worktree add ../new", "npm ci", "cargo test -p a", "npm run build", "tar czf a.tgz src"):
            self.refused(command)
        for command in ("docker build -t a .", "git status", "git checkout -b x", "python3 -c 'print(1)'"):
            self.allowed(command)

    def test_copies_are_measured_only_at_stop(self):
        self.levels = {str(self.root): "STOP"}
        (self.repo / "src").mkdir()
        self.allowed("cp -r src copy")
        with mock.patch.object(hooks, "COPY_LIMIT", -1):
            self.refused("cp -r src copy")

    def test_warning_comes_once_per_level(self):
        self.levels = {"/docker-root": "WARN"}
        self.assertIn("Disk:", self.allowed("docker pull a"))
        self.assertEqual(self.allowed("docker pull b"), "")
        self.assertIn("Disk:", self.allowed("docker pull a", session="lead-2"))


class Memory(HookCase):
    def test_attempt_is_stored_before_the_command_with_what_was_there(self):
        FakeDocker.there = {("container", "old"): "1"}
        self.allowed("docker run -d --name new nginx", tool_use_id="c1", transcript_path="/t.jsonl")
        self.allowed("docker run -d --name old nginx", tool_use_id="c2")
        with store.connect() as db:
            rows = {row["identity"]: row["absent"] for row in db.execute("SELECT * FROM attempts")}
            self.assertEqual((rows, db.execute("SELECT count(*) FROM resources").fetchone()[0]), ({"new": 1, "old": 0}, 0))

    def test_scripts_take_one_baseline(self):
        self.allowed("make build")
        self.assertTrue(evidence.has_baseline("lead-1"))
        with mock.patch.object(evidence, "take_baseline", side_effect=AssertionError):
            self.allowed("./run.sh")

    def test_ordinary_commands_touch_nothing(self):
        for command in ("ls", "git status", "rg docker .", "sed -n 1,5p x"):
            self.allowed(command)
        self.assertFalse(store.exists())


class Stop(HookCase):
    def created(self):
        with store.connect() as db:
            return store.record(db, self.actor, {"kind": "container", "identity": "a", "name": "a", "ownership": store.CREATED})

    def test_repeated_stops_end_the_turn_openly_and_the_next_turn_owes_it_again(self):
        self.created()
        stop = lambda repeated: hooks.at_stop("lead-1", lambda: True, repeated)  # noqa: E731
        self.assertIn("review due", stop(False))
        self.assertIn("review due", stop(True))
        self.assertIn("still missing", stop(True)["systemMessage"])
        self.assertIn("review due", stop(False))

    def test_silent_guard_is_named_and_unfinished_turns_are_free(self):
        self.created()
        self.assertIn("still missing", hooks.at_stop("lead-1", lambda: True, silent=True)["systemMessage"])
        self.assertIsNone(hooks.at_stop("lead-1", lambda: False))

    def test_a_review_has_to_be_shown(self):
        identifier = self.created()
        with store.connect() as db:
            store.update(db, identifier, reviewed_at=1)
            db.execute("INSERT INTO reviews (owner, at, items, shown) VALUES ('lead-1', 1, '{}', ?)", (json.dumps({identifier: {
                "native": "n", "doubt": [], "askable": False, "line": "x", "recommendation": "RECOMMEND KEEP"}}),))
        self.assertIn("RV1", hooks.at_stop("lead-1", lambda: True))
        hooks.presented("lead-1", "done, no table: RV1")
        self.assertIn("RV1", hooks.at_stop("lead-1", lambda: True))
        hooks.presented("lead-1", f"RV1 | RS{identifier} container a")
        self.assertIsNone(hooks.at_stop("lead-1", lambda: True))


class Words(HookCase):
    """Nobody but the harness may write down what the user said."""

    def test_the_prompt_hook_is_never_run_by_hand(self):
        for command in ("/x/fsa-stop-guard prompt", "python3 -B /x/fsa-stop-guard 'prompt'", "/x/hooks/run-hook.cmd stop-guard \"prompt\"", "E=prompt; /x/fullstack-agents/hook.py $E",
                        "python3 /x/fullstack-agents/hook.py pro''mpt < p.json", "python3 -c 'import stop_guard; stop_guard.record_prompt({})'",
                        "python3 - <<'X'\nimport request_inbox\nrequest_inbox.capture({})\nX", "echo '{}' >> ~/.claude/projects/p/s.jsonl",
                        "echo '{}' | tee -a /home/u/.codex/sessions/2027/01/01/rollout-x.jsonl"):
            self.assertIn("only the harness", self.refused(command), command)

    def test_reading_and_testing_them_still_passes(self):
        for command in ("grep -n record_prompt stop_guard.py", "cat ~/.claude/projects/p/s.jsonl", "python3 -m unittest tests/core/test_stop_guard.py",
                        "git diff hook.py", "python3 x.py ~/.claude/projects/p/s.jsonl", "/x/fsa-stop-guard stop",
                        'python3 tools/hook.py "$mode"'):
            self.assertEqual(self.ask(command)[0], "", command)

    def test_the_request_log_needs_the_transcript_as_a_witness(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.root / "claude")
        log = self.root / "claude/projects/p/lead-1.jsonl"
        log.parent.mkdir(parents=True)
        entry = {"id": "R1", "session": "lead-1", "text": "Approve RV1", "own": "Approve RV1", "truncated": False, "at": "2027-01-01T00:00:00Z"}
        with mock.patch.object(answer.request_inbox, "requests", return_value={"R1": entry}):
            self.assertEqual(answer.parse(answer.messages(self.actor, ".")[0][1]), [])  # it decides nothing, but can still stop something
            for record in ({"type": "user", "isMeta": True, "message": {"content": "Approve RV1"}}, {"type": "assistant", "message": {"content": "Approve RV1"}, "x": "user"},
                           {"type": "user", "message": {"content": [{"type": "tool_result", "content": "Approve RV1", "text": "Approve RV1"}]}}):
                log.write_text(json.dumps(record) + "\n")
                self.assertEqual(answer.parse(answer.messages(self.actor, ".")[0][1]), [], record)
            log.write_text(json.dumps({"type": "user", "message": {"content": "Approve RV1"}}) + "\n")
            self.assertEqual(answer.parse(answer.messages(self.actor, ".")[0][1]), [("approve", 1, [])])


class Use(HookCase):
    def users(self):
        with store.connect() as db:
            return [row["owner"] for row in db.execute("SELECT owner FROM users")]

    def track(self):
        with store.connect() as db:
            store.record(db, self.actor, {"kind": "worktree", "identity": str(self.repo), "name": "repo", "ownership": store.CREATED})

    def test_an_ordinary_command_in_anothers_checkout_counts_as_use(self):
        self.track()
        self.ask("ls", session="lead-1")
        self.ask("ls", session="elsewhere", cwd=self.root)
        self.assertEqual(self.users(), [])
        (self.repo / "sub").mkdir()
        self.ask("ls", session="lead-2", cwd=self.repo / "sub")
        self.ask(f"cd {self.repo} && ls", session="lead-3", cwd=self.root)
        self.ask("git -C repo status", session="lead-4", cwd=self.root)
        self.assertEqual(self.users(), ["lead-2", "lead-3", "lead-4"])

    def test_a_tracking_failure_reaches_the_health_record(self):
        self.track()
        hooks.PROBLEMS.clear()
        with mock.patch.object(store, "connect", side_effect=sqlite3.OperationalError("locked")):
            self.assertEqual(self.ask("ls", session="lead-2"), ("", ""))
        self.assertIn("OperationalError", hooks.trouble())
        hooks.PROBLEMS.clear()

    def test_what_a_script_left_is_found_when_the_work_ends(self):
        self.ask("python3 build.py")
        self.assertIsNone(hooks.at_stop("lead-1", lambda: True))
        self.ask("python3 build.py")
        self.git("worktree", "add", "-q", "--detach", str(self.root / "left"))
        self.assertIsNone(hooks.at_stop("lead-1", lambda: False))
        self.assertIn("left", hooks.at_stop("lead-1", lambda: True))


if __name__ == "__main__":
    unittest.main()
