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
import resource_detect  # noqa: E402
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
                                    (resource_disk, "volume", self.volume), (resource_disk, "device", lambda path: self.volume(path)["mount"]),
                                    (resource_disk, "docker_roots", lambda: ["/docker-root"])):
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
        """Containers of the stack `s`; their configuration hash was `old`. `app` needs `db`. `services` may be worked out from (arguments, environment)."""
        services = {"app": {"depends_on": {"db": {}}}, "db": {}} if services is None else services
        FakeDocker.containers = [{"Id": name, "Name": f"/s-{name}-1", "Image": "sha", "Config": {"Image": "app:1", "Labels": {
            resource_docker.PROJECT: "s", "com.docker.compose.service": name, "com.docker.compose.config-hash": "old"}}} for name in names]
        FakeDocker.there = {("image", "app:1"): image}
        self.addCleanup(setattr, FakeDocker, "containers", ())
        self.calls = []

        def run(*argv, timeout=60, cwd=None, env=None):
            self.calls.append((argv, timeout))
            if argv[1] == "diff":
                return (0, diff, "") if diff is not None else (1, "", "connection reset")
            if "json" in argv and hashes:
                return 0, json.dumps({"services": services(argv, {**os.environ, **(env or {})}) if callable(services) else services}), ""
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

    def test_recreation_when_another_project_moves_the_image(self):
        self.compose("app", hashes="app old", services={"app": {"image": "app:1"}})
        self.allowed("docker compose -p s up -d app")
        for command in ("docker compose -p staging pull --include-deps worker && docker compose -p s up -d app", "docker compose -p staging build; docker compose -p s up -d",
                        'docker compose -p "$NOT_KNOWN_HERE" pull; docker compose -p s up -d', "docker compose -p staging up --build -d; docker compose -p s up -d",
                        "docker compose -p staging up --pull always -d; docker compose -p s up -d"):
            self.assertIn("s-app-1", self.refused(command), command)
        self.allowed("docker compose -p staging up -d; docker compose -p s up -d")
        for command in ("up -d --pull always --no-recreate app", "up --build --no-recreate -d", "create --build --no-recreate app", "run --build --rm app ls", "run --pull always -e A=1 app"):
            self.assertIn("s-app-1", self.refused(f"docker compose -p staging {command}; docker compose -p s up -d app"), command)
        self.allowed("docker compose -p staging up -d --no-recreate app && docker compose -p s up -d app")

    def test_recreation_when_another_project_moves_other_images(self):
        self.compose("app", hashes="app old", services={"app": {"image": "app:1"}, "worker": {"image": "worker:2"}, "web": {"build": {"tags": ["app:1"]}},
                                                        "job": {"image": "job:1", "depends_on": {"app": {}}}})
        for command in ("pull worker", "up --build --no-deps -d job", "run --build worker"):
            self.allowed(f"docker compose -p staging {command} && docker compose -p s up -d app")
        for command in ("pull app", "pull", "build web", "up --build -d job"):
            self.assertIn("s-app-1", self.refused(f"docker compose -p staging {command} && docker compose -p s up -d app"), command)
        FakeDocker.containers[0]["Config"]["Image"] = "staging-web"
        FakeDocker.there = {("image", "staging-web"): "sha"}
        self.refused("docker compose -p staging build web && docker compose -p s up -d app")

    def test_recreation_when_a_pull_policy_moves_the_image(self):
        def services(argv, env):
            return {"app": {"image": "app:1"}} if "s" in argv else {"app": {"image": "app:1", "pull_policy": policy}, "job": {"image": "job", "depends_on": {"app": {}}}, "web": {"image": "web"}}
        self.compose("app", hashes="app old", services=services)
        for policy in ("always", "build", "daily"):
            for command in ("up --no-recreate -d", "up -d job", "create app", "run --rm job ls"):
                self.assertIn("s-app-1", self.refused(f"docker compose -p staging {command} && docker compose -p s up -d"), command)
        for command in ("up -d web", "up -d --no-deps job", "run --rm web ls", "start app"):
            self.allowed(f"docker compose -p staging {command} && docker compose -p s up -d")
        policy = "missing"
        self.allowed("docker compose -p staging up -d && docker compose -p s up -d")
        self.compose("app", hashes="app old", services={"app": {"image": "app:1"}, "worker": {"image": "app:1", "pull_policy": "always"}})
        self.refused("docker compose -p s up -d")
        self.refused("docker compose -p s up -d worker && docker compose -p s up -d app")
        self.allowed("docker compose -p s up -d app")
        self.refused("docker run --pull always app:1 ls; docker compose -p s up -d app")
        self.refused("docker run --pull=always --rm app:1; docker compose -p s up -d app")
        self.allowed("docker run --pull missing app:1 ls; docker compose -p s up -d app")

    def test_compose_is_asked_with_the_environment_of_the_command(self):
        self.compose("app", hashes="app old", services=lambda argv, env: {"app": {"image": "app:1" if "s" in argv else f"app:{env.get('TAG') or 'dev'}"}})
        for command in ("TAG=1 docker compose -p staging pull app", "export TAG=1; docker compose -p staging pull app", "T=1; TAG=$T docker compose -p staging pull",
                        "env TAG=1 docker compose -p staging build app", "TAG=$(cat tag) docker compose -p staging pull", "TAG=1 sh -c 'docker compose -p staging pull'",
                        "export TAG; TAG=1; docker compose -p staging pull"):
            self.assertIn("s-app-1", self.refused(f"{command} && docker compose -p s up -d"), command)
        for command in ("docker compose -p staging pull app", "TAG=2 docker compose -p staging pull app", "TAG=1; docker compose -p staging pull app",
                        "(export TAG=1); docker compose -p staging pull app", "export TAG=1; unset TAG; docker compose -p staging pull"):
            self.allowed(f"{command} && docker compose -p s up -d")
        with mock.patch.dict(os.environ, {"TAG": "1"}):
            self.refused("docker compose -p staging pull app && docker compose -p s up -d")
            self.allowed("unset TAG; docker compose -p staging pull app && docker compose -p s up -d")

    def test_the_check_itself_runs_with_the_programs_of_the_session(self):
        for command in ("PATH=$(cat p):/x HOME=/y LD_PRELOAD=z A=1 docker compose up -d", "export PATH=/x LD_LIBRARY_PATH=/x HOME=/y A=1; docker compose up -d"):
            self.assertEqual(resource_detect.read(command, str(self.repo)).recreated[0]["env"], (("A", "1"),), command)

    def test_the_project_is_the_one_compose_finds(self):
        def project(command, cwd="."):
            return resource_detect.read(command, str(self.repo / cwd)).recreated[0]["project"]
        plain = "services: {a: {image: x}}\n"
        for folder in ("app", "other", "sub", "My.App_1"):
            (self.repo / folder).mkdir()
            (self.repo / folder / ("x" if folder == "sub" else "compose.yml")).write_text(plain)
        up = "docker compose up -d --force-recreate"
        for command, wanted in ((f"COMPOSE_FILE=app/compose.yml {up}", "app"), (f"export COMPOSE_FILE=app/compose.yml:other/compose.yml; {up}", "app"),
                                ("docker compose -f app/compose.yml -f other/compose.yml up", "app"), ("docker compose -f My.App_1/compose.yml up", "myapp_1"),
                                ("docker compose --project-directory sub -f app/compose.yml up", "sub")):
            self.assertEqual(project(command), wanted, command)
        self.assertTrue(resource_detect.read(f"COMPOSE_FILE=$(ls) {up}", str(self.repo)).dynamic)
        (self.repo / "compose.yaml").write_text(plain)
        self.assertEqual(project(up, "sub"), "repo")
        (self.repo / ".env").write_text("A=1\nexport COMPOSE_PROJECT_NAME='dot' # ours\n")
        (self.repo / "x.env").write_text("COMPOSE_PROJECT_NAME=ef\n")
        for command, wanted in ((up, "dot"), ("docker compose --env-file x.env up", "ef"), (f"COMPOSE_PROJECT_NAME=mine {up}", "mine"), ("docker compose -p p up", "p"),
                                ("docker compose -f app/compose.yml up", "app")):
            self.assertEqual(project(command), wanted, command)
        self.assertEqual(project(up, "sub"), "dot")
        (self.repo / ".env").write_text("COMPOSE_FILE=other/compose.yml\n")
        self.assertEqual(project(up), "other")
        (self.repo / ".env").write_text("COMPOSE_FILE=$HERE/compose.yml\n")
        self.assertTrue(resource_detect.read(up, str(self.repo)).dynamic)
        (self.repo / ".env").unlink()
        (self.repo / "app/compose.yml").write_text("name: ${X:-one}-q\n" + plain)
        (self.repo / "other/compose.yml").write_text("name: two\n" + plain)
        (self.repo / "compose.override.yaml").write_text("name: over\n" + plain)
        for command, wanted in (("docker compose -f app/compose.yml up", "one-q"), ("X=zz docker compose -f app/compose.yml up", "zz-q"), (up, "over"),
                                ("docker compose -f app/compose.yml -f other/compose.yml up", "two")):
            self.assertEqual(project(command), wanted, command)

    def test_a_name_that_takes_more_rules_is_asked_from_compose(self):
        asked, folder = [], str(self.repo)

        def run(*argv, timeout=60, cwd=None, env=None):
            asked.append((argv[2:-3], cwd, env))
            return answer
        patch = mock.patch.object(resource_docker, "run", run)
        patch.start()
        self.addCleanup(patch.stop)
        up = "docker compose up -d --force-recreate"
        files = (("compose.yml", "name: ${TEAM:?x}-dev\n"), ("compose.yml", "name: ${TEAM:-${USER}}-app\n"), ("compose.yml", "name: ${TEAM-x}\n"), ("compose.yml", "name: a$$b\n"),
                 ("compose.yml", '"name": other\n'), ("compose.yml", "{name: other}\n"), ("compose.yml", "name : other\n"), ("compose.yml", "# x\n  name: other\n  services: {}\n"), ("compose.yml", "!!str name: other\n"),
                 ("compose.yml", "---\n  name: other\n  services: {}\n"), ("compose.yml", "# x\n---\n# y\n\n  name: other\n"), ("compose.yml", "name: x\n---\n  name: other\n"), ("compose.yml", "name:\n  other\n"), (".env", "TEAM=a\nCOMPOSE_PROJECT_NAME=${TEAM}-dev\n"), (".env", "COMPOSE_FILE=$X.yml\n"))
        for name, text in files:
            (self.repo / "compose.yml").write_text("services: {a: {image: x}}\n")
            (self.repo / name).write_text(text)
            for answer, wanted in (((0, '{"name": "real"}', ""), "real"), ((1, "", "no"), None)):
                resource_docker.compose_name.cache_clear()
                asked.clear()
                found = resource_detect.read(f"A=1 {up}", folder)
                self.assertEqual(([one["project"] for one in found.recreated], bool(found.dynamic)), ([wanted], False) if wanted else ([], True), text)
                self.assertEqual(asked[0], ((), folder, {"A": "1"}), text)
            (self.repo / name).unlink()
        asked.clear()
        for name in ("one", "two"):
            (self.repo / f"{name}.yml").write_text(f"name: {name}\n")
        for options, wanted in (("--file one.yml -f two.yml", "two"), ("-f two.yml --file=one.yml", "one"), ("-fone.yml", "one"), ("-p a --project-name b", "b"), ("-pc", "c")):
            self.assertEqual(resource_detect.read(f"docker compose {options} up --force-recreate", folder).recreated[0]["project"], wanted, options)
        self.assertEqual(asked, [])
        for command in ("docker compose -f - down -v <<'EOF'\nname: important\nEOF", "cat one.yml | docker compose -f /dev/stdin down -v", "docker compose -f one.yml -f - down -v < two.yml"):
            self.assertTrue(resource_detect.read(command, folder).dynamic, command)
        self.assertEqual(resource_detect.read("docker compose -p mine -f - down -v < one.yml", folder).removed, [("compose-volumes", "mine")])
        self.assertEqual(asked, [])

    def test_an_exported_variable_ends_with_its_function(self):
        name = "COMPOSE_PROJECT_NAME"
        for command, wanted in ((f"f() {{ local -x {name}=other; docker compose down -v; }}; f", "other"), (f"f() {{ declare -rx {name}=other; docker compose down -v; }}; f", "other"),
                                (f"{name}=other; f() {{ local {name}=test; export {name}; }}; f; docker compose down -v", "repo"),
                                (f"export {name}=a; f() {{ local {name}=b; docker compose down -v; }}; f", "b"), (f"export {name}=a; f() {{ local {name}=b; }}; f; docker compose down -v", "a"),
                                (f"export {name}=a; export -n {name}; docker compose down -v", "repo"),
                                (f"export {name}=a; f() {{ declare +x {name}; export {name}=b; docker compose down -v; }}; f", "b"), (f"export {name}=a; f() {{ declare +x {name}=b; }}; f; docker compose down -v", "a"),
                                (f"export {name}=a; f() {{ unset {name}; docker compose down -v; }}; f", "repo"), (f"f() {{ local {name}; docker compose down -v; }}; f", "repo"),
                                (f"export {name}=a; unset {name}; export {name}; docker compose down -v", "repo")):
            self.assertEqual(resource_detect.read(command, str(self.repo)).removed, [("compose-volumes", wanted)], command)
        for inside in (f"declare +x {name}", f"declare +x {name}=b", f"local {name}", f"local {name}=b; export -n {name}", f"local {name}; unset {name}", f"local {name}=b; declare -gx {name}=c"):
            found = resource_detect.read(f"export {name}=a; f() {{ {inside}; docker compose down -v; }}; f", str(self.repo))  # the program still gets what was exported outside
            self.assertEqual((found.removed, bool(found.dynamic)), ([], True), inside)
        self.assertTrue(resource_detect.read(f"f() {{ local {name}=b; declare -gx {name}=c; }}; f; docker compose down -v", str(self.repo)).dynamic)

    def test_a_pull_the_command_forbids_moves_nothing(self):
        self.compose("app", hashes="app old", services={"app": {"image": "app:1", "pull_policy": "always"}, "worker": {"image": "app:1", "pull_policy": "always"}})
        for option in ("never", "missing"):
            self.allowed(f"docker compose -p s up -d --pull {option}")
        for option in ("", "--pull policy", "--pull always"):
            self.refused(f"docker compose -p s up -d {option}")

    def test_recreation_in_the_folder_a_failed_cd_leaves(self):
        (self.repo / "compose.yaml").write_text("name: s\n")
        self.compose("app", hashes="app old")
        for command in ("docker compose up --force-recreate", "cd missing; docker compose up --force-recreate"):
            self.assertIn("s-app-1", self.refused(command), command)

    def test_recreation_of_services_named_by_a_variable(self):
        self.compose("app", hashes="app old", services={"app": {}, "worker": {}})
        for command in ('S="app worker"; docker compose -p s up --force-recreate --no-deps $S', 'S="worker app"; docker compose -p s pull $S; docker compose -p s up -d',
                        'O="-d --force-recreate"; docker compose -p s up $O'):
            self.assertIn("s-app-1", self.refused(command), command)
        self.allowed('S="worker web"; docker compose -p s up --force-recreate --no-deps $S')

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
            resource_docker.lost_by_recreation(docker, {"project": "s", "services": [], "forced": False, "policy": True, "alone": False, "renewed": [],
                                                           "argv": [], "folder": "", "env": ()})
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

    def test_listing_a_dump_or_its_schema_fills_nothing(self):
        self.levels = {"/docker-root": "STOP"}
        for command in ("pg_restore -d x a.dump", "pg_restore -cd x a.dump", "pg_restore --dbname=x a.dump", "docker exec c pg_restore -d x /a.dump",
                        "P=/usr/lib/postgresql/18/bin/pg_restore; $P -d x a.dump", 'pg_restore $OPTIONS a.dump', "docker exec c pg_dump x",
                        "pg_restore -f - a.dump > out.sql", "pg_restore -f - a.dump | psql x", "pg_restore --file=- a.dump", "pg_restore -d x -- -l",
                        "pg_restore -f $OUT a.dump", "pg_restore -d x --help a.dump", "pg_restore -U -l -d x a.dump",
                        "pg_restore --dbname -l a.dump", "pg_restore -s -d x a.dump", "pg_restore -s --section=data -f - a.dump", "pg_restore --data-only -f - a.dump",
                        "pg_restore -f /dev/stdout a.dump", 'OUT=-; pg_restore -f "$OUT" a.dump', "pg_restore --unknown -f out.sql a.dump",
                        "docker exec c pg_restore -d x /a.dump -- -l", "docker compose -p demo exec -T db pg_restore -d app /a.dump",
                        "docker-compose -p demo exec -T db pg_restore -d app < a.dump", "docker compose -p $P exec -T db pg_restore -d app /a.dump",
                        "docker exec c sh -c 'pg_restore -d \"$DB\" /a.dump'", "docker exec c su postgres -c 'pg_restore -d x /a.dump'",
                        "docker compose -p demo exec db bash -lc 'pg_dump x > /x.sql'", "docker compose -p demo exec db pg_dump -f /x.sql x",
                        "docker compose -p demo run --rm db pg_restore -h db -d x /a.dump", "docker run --rm postgres pg_restore -h db -d x /a.dump",
                        "pg_restore --section=pre-data --section=data -f - a.dump", "pg_restore --section=pre-data -d x a.dump",
                        "pg_restore --section=$S -f - a.dump"):
            self.refused(command)
        for command in ("pg_restore -l a.dump", "pg_restore --list a.dump | head", "pg_restore --schema-only -f - a.dump | grep GRANT",
                        "pg_restore -sf- a.dump", "pg_restore -sf - a.dump", "pg_restore -lv a.dump", "pg_restore -l -- a.dump", "pg_restore --help", "pg_restore --list --section=data a.dump",
                        "pg_restore --schema-only --no-comments -f - a.dump", "pg_restore -f out.sql a.dump", "docker exec c pg_restore -l /a.dump",
                        "P=/usr/lib/postgresql/18/bin/pg_restore; $P -s -f - a.dump | head", "pg_restore --section=pre-data -f - a.dump",
                        "pg_restore --section=pre-data --section=post-data -f - a.dump", "pg_restore -f /dev/shm/out.sql a.dump",
                        "docker compose -p demo exec db pg_restore -l /a.dump", "docker exec c sh -c 'pg_restore -l /a.dump'", "docker exec c which pg_restore",
                        "docker compose -p demo exec -T db pg_dump x > out.sql", "docker compose -p demo exec db psql -l",
                        "docker exec c sh -c 'command -v pg_restore'"):
            self.allowed(command)

    def test_an_output_in_shared_memory_fills_shared_memory(self):
        self.levels = {"/dev/shm": "STOP"}
        for command in ("pg_restore -f /dev/shm/out.sql a.dump", "pg_restore -f - a.dump > /dev/shm/out.sql", "pg_dump x > /dev/shm/out.sql"):
            self.refused(command)
        for command in ("pg_restore -f /dev/stdout a.dump", "pg_dump x > /dev/null", "pg_restore -f /dev/null a.dump"):
            self.allowed(command)

    def test_a_restore_into_a_file_fills_the_filesystem_of_the_file(self):
        self.levels = {str(self.root): "STOP"}
        for command in ("pg_restore -f - a.dump > out.sql", "pg_restore -f out.sql a.dump", "pg_restore -aFc --file=out.sql a.dump",
                        "pg_restore -f - -f out.sql a.dump", "docker exec c pg_restore -f - /a.dump > out.sql", "pg_dump x > out.sql",
                        "pg_restore --data-only -f out.sql a.dump", "pg_restore --section=data -f - a.dump > out.sql", "pg_restore --data -f out.sql a.dump",
                        "docker exec c pg_restore --data-only -f - /a.dump > out.sql", "pg_restore -f /dev/stdout a.dump > out.sql",
                        'OUT=-; pg_restore -f "$OUT" a.dump > out.sql', "pg_restore --file=- -f out.sql a.dump", "pg_restore --unknown -f - a.dump > out.sql",
                        "docker compose exec -T db pg_restore -f - /a.dump > out.sql",
                        "docker exec c sh -c 'pg_dump \"$DB\"' > out.sql", "docker exec c sh -c 'pg_restore -f - /a.dump' > out.sql", "/usr/lib/postgresql/18/bin/pg_restore -f out.sql a.dump"):
            self.refused(command)
        for command in ("pg_restore -d x a.dump", "pg_restore -d x a.dump > restore.log", "pg_restore -l a.dump > contents", "pg_restore -s -f schema.sql a.dump",
                        "pg_restore -f - a.dump > /dev/null", "docker exec c pg_restore -f /out.sql /a.dump",
                        "pg_restore -f out.sql --file=/dev/null a.dump", "echo pg_restore -f - a.dump > out.sql"):
            self.allowed(command)

    def test_a_program_in_a_container_fills_what_holds_its_data_or_its_file(self):
        backups = str(self.root / "b")
        for command, places in {
                "docker compose -p demo exec db sh -ceu 'pg_restore -d app /a.dump'": ["container:demo-db-1"],
                "docker compose -p demo exec --index 2 db pg_restore -d app /a.dump": ["container:demo-db-2"],
                "docker exec -itu postgres c pg_restore -d app /a.dump": ["container:c"],
                "docker exec c sh -c 'test -x /usr/bin/pg_restore'": [], "docker exec c pgrep pg_restore": [],
                "docker exec c sh -c 'test -x /usr/bin/pg_restore && pg_restore -d x /a'": ["container:c"],
                "docker run --rm --entrypoint=pg_restore postgres -h db -d app /a.dump": ["docker"],
                "docker run --rm --entrypoint pg_restore postgres -l /a.dump": [],
                "docker run --rm -v $B:/backups postgres pg_dump -h db -f /backups/x app": [backups + "/x"],
                "docker run --rm -v $B:/backups -w /backups postgres pg_dump -h db -f x app": [backups + "/x"],
                "docker run --rm --mount type=bind,source=$B,target=/backups postgres pg_dump -h db -f /backups/x app": [backups + "/x"],
                "docker run --rm -v pg:/v postgres pg_dump -h db -f /v/x app": ["docker"],
                "docker compose -p demo exec db pg_dump -Fc -f /backups/app.dump app": ["container:demo-db-1:/backups/app.dump"],
                "docker compose -p demo exec db pg_dump -f/tmp/out.sql app": ["container:demo-db-1:/tmp/out.sql"],
                "docker compose -p demo exec db sh -c 'for d in a b; do pg_dump $d > /b/$d.sql; done'": ["container:demo-db-1:/b/"],
                "docker run --rm -v $B:/backup -v v:/v postgres sh -c 'cd /backup && pg_dump -h db -f app.dump app'": [backups + "/app.dump"],
                "docker run --rm -v $B:/backup postgres sh -c 'D=/backup; pg_dump -h db -f \"$D/app.dump\" app'": [backups, "docker"],
                "docker run --rm -v $B:/backup -w /backup postgres sh -c 'pg_dump -h db -f \"app-$(date +%F).dump\" app'": [backups],
                "docker run --rm -v $B:/backup postgres sh -c 'cd \"$X\"; pg_dump -h db app > a'": [backups, "docker"],
                "docker exec c su - postgres -c 'pg_dump x > a'": ["container:c:/"],
                "docker run --rm -i --entrypoint='' postgres pg_restore -h db -d app": ["docker"],
                "docker run --rm -v $B:/backup/ mongo mongodump --host db --out /backup": [backups],
                "docker run --rm -v $B:/backup/app mongo mongodump --host db --out /backup": [backups, "docker"],
                "docker run --rm -v $B:$X -v v:/v postgres pg_dump -h db -f $X/a app": ["docker", backups, "docker"],
                "docker run --rm -v $B:$X postgres pg_dump -h db -f /b/a app": [backups, "docker"],
                "docker run --rm -v \"$PWD:$PWD\" -w \"$PWD\" postgres pg_dump -h db -f a app": [str(self.root), "docker"],
                "docker run --rm -v $(pwd)/b:/backup postgres pg_dump -h db -f /backup/a app": [backups + "/a"],
                "docker run --rm --mount \"type=bind,src=`pwd`/b,dst=/backup\" postgres pg_dump -h db -f /backup/a app": [backups + "/a"],
                "H=$(pwd -P)/b; docker run --rm -v \"$H:/backup\" postgres pg_dump -h db -f /backup/a app": [backups + "/a"],
                "cd /; cd - >/dev/null; pg_dump -h db app > $(pwd)/b/a": [backups + "/a"], "pg_dump -h db -f \"$(pwd)/b/a\" app": [backups + "/a"],
                "docker run -itv$B:/backup postgres pg_dump -f /backup/a app": [backups + "/a"],
                "docker run -itw/backup -v$B:/backup postgres pg_dump -f a app": [backups + "/a"],
                "docker run -dP -iu 0 -e A=b -v=$B:/backup -- postgres pg_dump -f /backup/a app": [backups + "/a"],
                "docker run --tls-verify --volumes-from data:rw postgres pg_dump -h db -f /v/a app": ['borrowed:["/v/a", {}, ["data"]]'],
                "docker run -v $B:/b -v v:/v --volumes-from=c --volumes-from d postgres pg_dump -h db -f /b/a app":
                    [f'borrowed:["/b/a", {{"/b": "{backups}", "/v": "docker"}}, ["c", "d"]]'],
                "pg_dump -h db -f '$(pwd@%00)' app": [], "pg_dump -h db -f '$(pwd@%2F%00)' app": [],
                "H=$(pwd); cd b; docker run --rm -v $H/b:/b postgres pg_dump -h db -f /b/a app": [backups + "/a"],
                "H=$(pwd); cd b; pg_dump -h db -f \"$H/a\" app": [str(self.root / "a")], "cd b && H=`pwd` && cd .. && pg_dump app > $H/a": [backups + "/a"],
                "H=$(pwd) bash -c 'cd b; pg_dump -h db app > $H/a'": [str(self.root / "a")],
                "f() { cd b; pg_dump -h db -f $1/a app; }; f $(pwd)": [],
                "docker run --rm -v $B:/b -w /w postgres sh -c 'pg_dump -h db -f \"$(date +/b/%F)\" app'": [backups, "docker"],
                "docker run -t=false --rm=true -i postgres pg_restore -h db -d app": ["docker"],
                "docker exec -itw/b c pg_restore -f a x.dump": ["container:c:/b/a"],
                "docker compose -p demo exec -Tu0 db pg_restore -d app /a.dump": ["container:demo-db-1"],
                "docker compose -p demo run --rm -Tv$B:/backup db pg_dump -f /backup/a app": [backups + "/a"],
                "docker run --rm -v $B:/backup -w /backup postgres sh -c 'pg_dump -h db -f \"$(date +%F).dump\" app'": [backups],
                "docker run --rm -v $B:/backup postgres sh -c 'cd /backup && pg_dump -h db -f \"app-$(date +%F).dump\" app'": [backups],
                "docker run --rm -v $B:/backup postgres sh -c 'cd /backup && pg_dump -h db app > \"$(date +%F).sql\"'": [backups],
                "docker run --rm -v $B:/backup postgres sh -c 'x=$(cd /y; pwd); pg_dump -h db -f a app'": [backups, "docker"],
                "docker exec c pg_dump -V": [], "docker exec c pg_dump -?": [], "docker run --rm postgres pg_dump -V": [],
                "docker run --rm -i -P postgres pg_restore -h db -d app": ["docker"],
                "docker exec c test -x /usr/bin/pg_dump": [], "docker exec c pg_dump --version": [], "docker exec c pg_dump x": ["docker"],
                "docker compose -p demo exec db pg_dump -Fc -f - app > $B/app.dump": [backups + "/app.dump"],
                "docker compose -p demo exec db mysqldump -uroot -proot app > $B/app.sql": [backups + "/app.sql"],
                "docker compose -p demo run --rm --entrypoint 'sh -c' db 'pg_dump x > /b/x'": ["container:demo-db-1:/b/x"]}.items():
            self.assertEqual(resource_detect.read(f"B={backups}; {command}", str(self.root)).heavy, places, command)

    def test_short_options_of_docker_may_stand_together(self):
        found = resource_detect.read("docker run -itvdata:/x --name n postgres; docker exec -itu root c sh", str(self.root))
        self.assertEqual([(event["kind"], event["name"]) for event in found.created], [("volume", "data"), ("container", "n")])
        self.assertEqual(found.used, [("container", "c")])

    def test_the_output_of_a_dump_program_is_read_by_its_own_options(self):
        for command, files in {"pg_dump -fout.sql x": ["out.sql"], "pg_dump -vf out.sql x": ["out.sql"], "pg_dump -Fd -j 4 -f dir x": ["dir"],
                               "mysqldump -uroot -proot -f app": [], "mysqldump -rout.sql app": ["out.sql"], "mongodump --archive --db x": [],
                               "mongodump --archive=a.gz": ["a.gz"], "mongodump --db app": ["dump"], "mongodump --help": [], "mongodump -o out": ["out"],
                               "mysqldump --tab=t app": ["t"], "pg_dump -f - x": []}.items():
            self.assertEqual(resource_detect.read(command, str(self.root)).heavy, [str(self.root / name) for name in files], command)

    def test_a_file_in_a_container_is_on_the_mount_that_holds_it(self):
        mounts = [{"Source": source, "Destination": folder, "RW": writable} for source, folder, writable in
                  (("/data", "/var/lib/postgresql/data", True), ("/big", "/backups", True), ("/new", "/backups/new", True), ("/conf", "/etc/pg", False))]
        with mock.patch("resource_docker.Docker", lambda **_: mock.Mock(one=lambda *_: {"Mounts": mounts})):
            for place, found in {"c": ["/data", "/big", "/new"], "c:": ["/data", "/big", "/new"], "c:/backups/a": ["/big/a"], "c:/backups": ["/big", "/new"],
                                 "c:/backups/new/a": ["/new/a"], "c:/backupsx/a": ["/docker-root"], "c:/etc/pg/a": ["/docker-root"],
                                 "c:/tmp/a": ["/docker-root"], "c:/backups/": ["/big", "/new"], "c:/": ["/data", "/big", "/new", "/docker-root"]}.items():
                self.assertEqual(resource_disk.data_of(place), found, place)

    def test_mounts_borrowed_from_another_container_count_with_the_own_ones(self):
        mounts = [{"Source": "/stop" + folder, "Destination": folder, "RW": True} for folder in ("/backup", "/b/new")]
        data, FakeDocker.there = {"Id": "abc123", "Name": "/data", "Mounts": mounts}, {("image", "postgres"): "1"}
        plain = FakeDocker.one
        one = lambda self, kind, name: plain(self, kind, name) or (data if name == "data" else None)  # noqa: E731
        with mock.patch.multiple(FakeDocker, one=one, containers=[data]):
            for stop, free, given, path in (
                    ("/stop", 0, "--volumes-from data", "/backup/a"), ("/stop", 0, "--volumes-from abc", "/backup/a"), ("/stop", 0, "--volumes-from data", "$X"),
                    ("/stop", 0, "-v /ok:/b --volumes-from data:rw", "/b/new/a"), ("/stop", 1, "-v /ok:/b --volumes-from data", "/b/a"),
                    ("/stop", 1, "--volumes-from data", "/x/a"), ("/stop", 1, "-v /ok:/backup/ --volumes-from data", "/backup/a"),
                    ("/docker-root", 1, "--volumes-from data", "/backup/a"), ("/docker-root", 0, "--volumes-from data", "/x/a"),
                    ("/stop/backup/disk", 0, "--volumes-from data", "/backup/disk/a"), ("/stop/backup/disk", 1, "--volumes-from data", "/backup/a"),
                    ("/ok/disk", 0, "-v /ok:/o", "/o/disk/a"), ("/none", 0, "--volumes-from gone", "/x/a"), ("/none", 0, "--volumes-from data --volumes-from $C", "/x/a")):
                self.levels = {stop: "STOP"}
                (self.allowed if free else self.refused)(f"docker run --rm {given} postgres pg_dump -h db -f {path} app")
            FakeDocker.down = True
            self.assertIn("does not answer", self.refused("docker run --volumes-from data postgres pg_dump -h db -f /backup/a app"))

    @unittest.skipIf(os.geteuid() == 0, "root enters every folder")
    def test_a_folder_nobody_may_enter_is_measured_by_the_one_above(self):
        closed = self.root / "closed"
        closed.mkdir(mode=0)
        self.assertEqual(resource_disk._existing(closed / "volume/a"), closed)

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
