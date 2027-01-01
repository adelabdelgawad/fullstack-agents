"""The lifecycle against the real Docker daemon. Opt in with FSA_DOCKER_TESTS=1: it uses images that are already on this host, pulls
nothing, and creates and removes only objects whose name starts with this run's own `fsa-test-<random>`."""
import json
import os
import re
import secrets
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_lifecycle import FlowCase  # noqa: E402

import resource_hooks as hooks  # noqa: E402
import resource_review as review  # noqa: E402
import resource_store as store  # noqa: E402

PLAIN, POSTGRES = "nginx:1.27-alpine", "postgres:16-alpine"


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=False)


def ready():
    return os.environ.get("FSA_DOCKER_TESTS") == "1" and not docker("image", "inspect", PLAIN, POSTGRES).returncode


@unittest.skipUnless(ready(), "needs FSA_DOCKER_TESTS=1 and the local images")
class Docker(FlowCase):
    def setUp(self):
        super().setUp()
        self.name = f"fsa-test-{secrets.token_hex(4)}"
        self.made, self.unnamed = [], set()
        self.addCleanup(self.sweep)

    def do(self, *args, **kwargs):
        """Remembers the anonymous volumes of this test's own containers: cleanup may remove the container and then a check fails."""
        result = super().do(*args, **kwargs)
        for container in docker("ps", "-aq", "--filter", f"name={self.name}").stdout.split():
            mounts = docker("inspect", "--format", "{{range .Mounts}}{{.Name}} {{end}}", container).stdout.split()
            self.unnamed.update(name for name in mounts if re.fullmatch("[0-9a-f]{64}", name))
        return result

    def sweep(self):
        """Only what this very test made: by its random name, or by the id its own command printed."""
        for kind, flags in (("container", ["rm", "-f", "-v"]), ("network", ["rm"]), ("volume", ["rm"]), ("image", ["rm"])):
            listing = {"container": ["ps", "-a", "--format", "{{.Names}}"], "image": ["image", "ls", "--format", "{{.Repository}}:{{.Tag}}"]}
            names = docker(*listing.get(kind, [kind, "ls", "--format", "{{.Name}}"])).stdout.split()
            for name in [n for n in names if n.startswith(self.name)]:
                docker(kind, *flags, name)
        for container in self.made:
            docker("container", "rm", "-f", "-v", container)
        for volume in self.unnamed:
            docker("volume", "rm", volume)

    def there(self, kind, name):
        return not docker(kind, "inspect", name).returncode

    def rec(self, name):
        return self.row(name)["recommendation"], self.row(name)["ownership"]

    def test_container_volume_and_network_in_order(self):
        self.do(f"docker network create {self.name}-n")
        self.do(f"docker run -d --name {self.name}-c --network {self.name}-n -v {self.name}-v:/data -v /anon {PLAIN}")
        self.review()
        self.assertEqual(self.rec(f"{self.name}-c")[1], store.CREATED, self.report)
        self.assertEqual(self.rec(f"{self.name}-v"), (review.INVESTIGATE, store.CREATED), self.report)
        with store.connect() as db:
            db.execute("UPDATE resources SET class = 'temporary'")
        self.review()
        for refused in (f"docker rm -f {self.name}-c", f"docker volume rm {self.name}-v", "docker volume prune -f"):
            self.assertTrue(hooks.before_command({"tool_input": {"command": refused}, "cwd": str(self.repo), "session_id": self.session})[0], refused)
        container = self.row(f"{self.name}-c")["id"]
        self.answer(f"Approve RV# RS{container}.stop")
        self.assertIn("STOPPED", self.clean())
        self.assertTrue(self.there("container", f"{self.name}-c"))
        self.review()
        self.answer("Approve RV#")
        text = self.clean()
        self.assertEqual(self.state(), "cleanup completed", f"{self.report}\n{text}")
        for kind, name in (("container", "c"), ("volume", "v"), ("network", "n")):
            self.assertFalse(self.there(kind, f"{self.name}-{name}"), text)
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM resources WHERE state = 'active'").fetchone()[0], 0, text)

    def test_what_was_there_before_stays(self):
        docker("run", "-d", "--name", f"{self.name}-old", PLAIN)
        self.do(f"docker run -d --name {self.name}-old {PLAIN}")
        self.review()
        self.assertEqual(self.row(f"{self.name}-old")["recommendation"], review.SHARED, self.report)
        self.assertNotIn("Approve", self.report)

    def test_container_without_a_name_is_proven_by_its_printed_id(self):
        self.made.append(self.do(f"docker run -d {PLAIN}").stdout.strip())
        self.review()
        with store.connect() as db:
            row = db.execute("SELECT * FROM resources WHERE kind = 'container'").fetchone()
        self.assertEqual((row["ownership"], json.loads(row["attrs"])["native"]), (store.CREATED, self.made[0]))

    def test_data_written_inside_a_container_is_kept(self):
        self.do(f"docker run -d --name {self.name}-c {PLAIN}")
        docker("exec", f"{self.name}-c", "sh", "-c", "echo rows > /srv/app.sqlite")
        self.review()
        self.declare(f"{self.name}-c")
        self.review()
        self.assertEqual(self.rec(f"{self.name}-c")[0], review.KEEP, self.report)
        self.assertIn("/srv/app.sqlite", self.report)
        self.assertNotIn(f"`Approve RV{self.number}`", self.report)

    def test_replaced_container_is_not_the_approved_one(self):
        self.do(f"docker run -d --name {self.name}-c {PLAIN}")
        self.review()
        self.declare(f"{self.name}-c")
        self.review()
        self.answer("Approve RV#")
        docker("rm", "-f", f"{self.name}-c")
        docker("run", "-d", "--name", f"{self.name}-c", PLAIN)
        self.assertIn("another resource now has this name", self.clean())
        self.assertTrue(self.there("container", f"{self.name}-c"))

    def test_unknown_database_stops_the_recommendation(self):
        name = f"{self.name}-pg"
        self.do(f"docker run -d --name {name} -e POSTGRES_PASSWORD=x {POSTGRES}")
        for _ in range(100):
            if not docker("exec", name, "psql", "-h", "127.0.0.1", "-U", "postgres", "-c", "select 1").returncode:
                break
            time.sleep(0.3)
        self.do(f"docker exec {name} createdb -U postgres mine")
        docker("exec", name, "createdb", "-U", "postgres", "theirs")
        self.review()
        with store.connect() as db:
            db.execute("UPDATE resources SET class = 'temporary'")
        self.review()
        self.assertEqual(self.row("mine")["ownership"], store.CREATED, self.report)
        self.assertEqual(self.row(name)["recommendation"], review.INVESTIGATE, self.report)
        self.assertIn("theirs", self.report)
        docker("exec", name, "dropdb", "-U", "postgres", "theirs")
        self.review()
        self.answer("Approve RV#")
        text = self.clean()
        self.assertEqual(self.state(), "cleanup completed", f"{self.report}\n{text}")
        self.assertIn("DROPPED", text)
        self.assertFalse(self.there("container", name))

    def test_stack_and_its_rebuild(self):
        (self.repo / "compose.yml").write_text(f"name: {self.name}\nservices:\n  web:\n    image: {PLAIN}\n    environment: {{A: \"${{A:-1}}\"}}\n"
                                               "    volumes: [data:/data]\n  two:\n    image: " + PLAIN + "\nvolumes:\n  data:\n")
        self.do("docker compose up -d")
        hooks._missing(self.session)
        self.do("A=2 docker compose up -d")
        docker("run", "-d", "--name", f"{self.name}-stranger", "--label", f"com.docker.compose.project={self.name}", PLAIN)
        self.review()
        with store.connect() as db:
            rows = {r["name"]: r for r in db.execute("SELECT * FROM resources WHERE kind <> 'compose'")}
            db.execute("UPDATE resources SET class = 'temporary'")
        made = {name: row["ownership"] for name, row in rows.items()}
        self.assertEqual(made, {f"{self.name}-web-1": "created", f"{self.name}-two-1": "created", f"{self.name}_default": "created",
                                f"{self.name}_data": "created", f"{self.name}-stranger": "discovered"}, self.report)
        self.review()
        self.answer("Approve RV#")
        text = self.clean()
        self.assertTrue(self.there("container", f"{self.name}-stranger"))
        self.assertFalse(self.there("container", f"{self.name}-web-1"), text)
        self.assertFalse(self.there("volume", f"{self.name}_data"), text)
        self.assertEqual(self.state(), "cleanup completed", text)

    def test_image_tags(self):
        (self.repo / "Dockerfile").write_text("FROM scratch\nCOPY Dockerfile /\n")
        self.do(f"docker build -q -t {self.name}:a .")
        self.review()
        self.assertEqual(self.row(f"{self.name}:a")["ownership"], store.CREATED, self.report)
        self.declare(f"{self.name}:a")
        self.review()
        self.answer("Approve RV#")
        text = self.clean()
        self.assertFalse(self.there("image", f"{self.name}:a"), text)


if __name__ == "__main__":
    unittest.main()
