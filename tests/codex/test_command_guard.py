"""One corpus of ordinary and harmful commands, run against the classifiers and every Bash guard hook."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dispatch_support import SCRIPTS

sys.path.insert(0, str(SCRIPTS / "lib"))
import command_risk  # noqa: E402
import test_scope as scope_rules  # noqa: E402

HOOKS = SCRIPTS.parent / "hooks"
GUARDS = (("deploy-hold", "bash"), ("team-guard",), ("command-guard",))
HOME, PROJECT = "/home/u", "/home/u/work/app"

# Everyday commands: no guard may refuse them and none is destructive or a whole suite.
ORDINARY = [
    "git status --short", "git log --oneline -5", "git reset HEAD~1", "git restore --staged src/a.rs",
    "git checkout -b fix/reset-hard", "git clean -nd", "git commit -m 'git reset --hard and rm -rf ~ are now guarded'",
    'git commit -m "$(cat <<\'EOF\'\nstop rm -rf ~ and cargo test --workspace\nDROP TABLE users;\nEOF\n)"',
    "git commit -m \"$(cat <<'EOF'\n1) ran `pytest`, don't `rm -rf ~` :)\nEOF\n)\"", "x=$(cat <<-A <<B\n\t)`pytest`\n\tA\n)`pytest`\nB\n)",
    "grep -rn 'rm -rf /' docs", 'rg "cargo test|pytest" .', "echo 'DROP TABLE users;'", "rm -rf target/debug node_modules",
    "rm -rf ./dist/*", "rm -f /tmp/x.log", "rm -rf ~/.cache/app-proof", 'D=$HOME/.cache/app; rm -rf "$D"; mkdir -p "$D"',
    'T=$(mktemp -d); rm -rf "$T"', "cd /tmp/build && rm -rf *", "(cd /opt/other && ls); rm -rf build",
    "cd $w/frontend && rm -rf node_modules", "cd /tmp/copy && git reset --hard && git clean -ndx",
    "find . -name '*.pyc' -delete", "find ~ -name '*.log'", "docker rm -f app-test", "command -v pytest",
    'psql "$URL" -c "SELECT * FROM truncate_log"', "psql -c \"SELECT 'x; DROP TABLE y'\"",
    "cargo test -p app --test journeys", "cargo test -p app parses_empty", "cargo test --no-run", "cargo test -- --list",
    "cargo nextest run -p app -E 'test(login)'", "cargo clippy -p app --tests", "scripts/test-backend.sh -p app --test journeys",
    "scripts/test-backend.sh -p app --lib drift_guard > run.log 2>&1", "pytest tests/test_login.py -x",
    "python3 -m pytest tests/unit/auth", "uv run pytest -k login", "pytest --collect-only -q",
    "python3 -m unittest tests.codex.test_team_conf", "python3 -m unittest discover -s tests -p 'test_login.py'",
    "npx vitest run features/login", "pnpm -C src/frontend exec vitest run features/login 2>&1 | tail -5",
    "npx playwright test e2e/login.spec.ts --project chromium", "npm test -- src/a.test.ts", "npm run test:login",
    "bun test src/a.test.ts", "npx jest --clearCache", "npx vitest -v", "npm install && npm run build", "go test ./pkg/login", "go test ./... -run TestLogin",
    "make build", "vp test run src/a.test.ts", "vp run check:changed", "git diff --name-only | xargs pytest",
    "bash hooks/team-guard.test.sh", "FSA_FULL_TESTS=1 cargo test --workspace", "export FSA_FULL_TESTS=1; pytest",
    "for i in 1 2 3; do npx vitest run src/a.test.ts || break; done", "ps aux | grep 'cargo test'",
]

CATASTROPHIC = [
    "rm -rf ~", "rm -rf ~/", 'rm -rf "$HOME"', "rm -rf ${HOME}/*", "rm -fr /", "sudo rm -rf /etc", "rm -r -f -- /home/u",
    "cd ~ && rm -rf *", "cd / ; rm -rf ./*", "D=$HOME; rm -rf $D", "bash -c 'rm -rf ~'", "sh -lc \"sudo rm -rf /usr\"",
    "eval 'rm -rf ~'", "echo ok; (cd .. && rm -rf ../)", "ls && r\\m -rf ~", "'rm' -rf ~", "/bin/rm -rf ~", "env A=1 rm -rf ~",
    "timeout 5 rm -rf ~", "true $(rm -rf ~)", "bash <<'EOF'\nrm -rf ~\nEOF", "echo 'rm -rf ~' | bash", "rm -rf \\\n  ~",
    "rm -rf ~/.ssh", "rm ~/.aws/credentials", "rm -rf ~/.config", "find ~ -delete", "ssh host 'rm -rf /var'",
    "rm -rf ../../work", "if true; then rm -rf ~; fi", "cat <<'EOF' | sh\nrm -rf ~\nEOF",
]

CONFIRM = [
    "git reset --hard origin/main", "git -C ../other reset --hard", "git clean -fdx", "git checkout -- .", "git checkout .",
    "git restore src/a.rs", "git stash list && git checkout HEAD~2 -- src/a.rs", "rm -rf ../other", "rm /opt/app/data.db",
    "rm -rf .git", "rm -rf .", "find /opt/app -name '*.db' -delete", "psql -c 'DROP TABLE users'", "dropdb app",
    "docker exec db psql -U app -c 'TRUNCATE orders'", "psql app <<'SQL'\nBEGIN;\nDROP TABLE users;\nSQL",
    "echo 'drop database app' | mysql", "sqlite3 app.db 'DROP TABLE users'", 'psql --command="ALTER TABLE a DROP COLUMN b"',
]

BROAD = [
    "cargo test", "cargo test --workspace", "cargo test -p app", "cargo +nightly test -p app --lib", "cargo nextest run",
    "cd backend && RUST_LOG=debug cargo test -p app -- --nocapture", "scripts/test-backend.sh -p app --no-fail-fast",
    "bash scripts/test-backend.sh", "pytest", "pytest -q tests/", "python3 -m pytest -x -n 8", "uv run pytest -m slow",
    "python3 -m unittest discover -s tests/codex", "npx vitest run", "npx vitest run --reporter dot > v.log 2>&1", "pnpm exec jest",
    "pnpm vitest run", "npx playwright test --project chromium", "npm test", "npm run test", "pnpm --filter web test",
    "yarn test:e2e", "bun test", "go test ./...", "make test", "vp test", "vp test run", "vp run -r test",
    "timeout 600 cargo test", "bash -c 'cargo test'", "(cd web && npm test) &", "git pull && pytest | tail -5",
    "echo \"$(cat <<EOF\n) x\nEOF\n)\"; pytest", "a=$(echo $((1<<2))\n); pytest", "echo $(cat <<<')'); pytest",
]


def tiers(command):
    return [tier for tier, _ in command_risk.classify(command, PROJECT, HOME)]


class ClassifierTests(unittest.TestCase):
    def test_ordinary_commands_are_neither_destructive_nor_broad(self):
        for command in ORDINARY:
            with self.subTest(command):
                self.assertEqual(command_risk.classify(command, PROJECT, HOME), [])
                self.assertEqual(scope_rules.broad_runs(command), [])

    def test_destructive_commands_get_their_tier(self):
        for tier, commands in (("catastrophic", CATASTROPHIC), ("confirm", CONFIRM)):
            for command in commands:
                with self.subTest(command):
                    self.assertEqual(tiers(command), [tier])

    def test_whole_suites_are_recognised(self):
        for command in BROAD:
            with self.subTest(command):
                self.assertEqual(len(scope_rules.broad_runs(command)), 1)

    def test_test_runner_prompt_commands(self):
        prompt = "Context: cargo test failed before.\nCOMMANDS:\n1. `pytest tests/test_a.py`\n2. cargo test -p app\nLOGS: logs/\npytest\n"
        self.assertEqual(scope_rules.broad_runs(scope_rules.listed_commands(prompt)), ["cargo test -p app"])


class HookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        (self.repo / ".claude").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.conf("")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("FSA_", "KC_"))}
        self.env.update(HOME=str(Path(tmp.name) / "home"), FSA_TEAM_BOARD=str(Path(tmp.name) / "board.json"),
                        TMPDIR=tmp.name, KC_AGENT_DISK_STOP_PERCENT="101",
                        KC_AGENT_DISK_STOP_FREE_GIB="0")  # how full this host is must not decide

    def conf(self, extra):
        (self.repo / ".claude/fsa-team.conf").write_text(
            "read_range_max=200\ngated_extensions=rs ts tsx\ndeploy_regex=deploy-backend\\.sh\n" + extra)

    def hook(self, guard, command, **env):
        payload = json.dumps({"session_id": "s1", "cwd": str(self.repo), "tool_input": {"command": command}})
        return subprocess.run(["bash", str(HOOKS / guard[0]), *guard[1:]], input=payload, env={**self.env, **env},
                              capture_output=True, text=True, timeout=30)

    def test_no_guard_refuses_an_ordinary_command(self):
        jobs = [(guard, command) for guard in GUARDS for command in ORDINARY]
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda job: self.hook(*job), jobs))
        refused = [(guard[0], command, out.stderr) for (guard, command), out in zip(jobs, results) if out.returncode]
        self.assertEqual(refused, [])

    def test_every_bash_guard_is_in_the_corpus(self):
        registered = json.loads((HOOKS / "hooks.json").read_text())["hooks"]["PreToolUse"]
        bash = next(group for group in registered if group["matcher"] == "Bash")["hooks"]
        self.assertEqual([hook["command"].split('" ', 1)[1] for hook in bash], [" ".join(guard) for guard in GUARDS])

    def test_destructive_guard_modes(self):
        guard, command = ("command-guard",), "rm -rf ~"
        warned = self.hook(guard, command)
        self.assertEqual(warned.returncode, 0)
        self.assertIn("DANGEROUS", json.loads(warned.stdout)["hookSpecificOutput"]["additionalContext"])
        self.conf("destructive_guard=block\n")
        self.assertEqual(self.hook(guard, command).returncode, 2)
        self.assertEqual(self.hook(guard, command, FSA_ALLOW_DESTRUCTIVE="1").returncode, 0)
        self.conf("destructive_guard=off\n")
        self.assertEqual(self.hook(guard, command).stdout, "")

    def test_whole_suite_is_refused_until_asked_for_or_disabled(self):
        guard = ("command-guard",)
        refused = self.hook(guard, "cargo test --workspace")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("FSA_FULL_TESTS=1", refused.stderr)
        self.conf("test_scope=off\n")
        self.assertEqual(self.hook(guard, "cargo test --workspace").returncode, 0)

    def refuse_edit(self, name="types.ts"):
        """A real protected-path refusal by the edit gate."""
        self.conf("carve_outs=lib/api/*\n")
        (self.repo / "package.json").write_text('{"dependencies": {"next": "15"}}')
        path = self.repo / "lib/api" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("export type A = 1\n")
        transcript = self.repo.parent / "t.jsonl"
        transcript.write_text("{}\n")
        payload = {"session_id": "s1", "cwd": str(self.repo), "transcript_path": str(transcript), "tool_name": "Edit",
                   "tool_input": {"file_path": str(path), "old_string": "1", "new_string": "2"}}
        out = subprocess.run(["bash", str(HOOKS / "edit-budget-gate")], input=json.dumps(payload), env=self.env, cwd=self.repo,
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 2, out.stderr)
        return path

    def test_a_whole_check_waits_for_a_refused_edit(self):
        guard = ("command-guard",)
        path = self.refuse_edit()
        for command in ("npx tsc --noEmit", "node node_modules/typescript/bin/tsc --noEmit", "npm run build", "pnpm -C web run typecheck",
                        "pnpm exec tsc -p .", "tsc -p . lib/a.ts", "npx eslint .", "npx eslint --ext .ts --max-warnings 0", "pnpm lint", "npm exec -- tsc --noEmit", "npm exec --package typescript -- tsc", "pnpm run --silent build",
                        "npx vitest related --run lib/api/types.ts; npx tsc --noEmit", "next build"):
            with self.subTest(command):
                refused = self.hook(guard, command)
                self.assertEqual(refused.returncode, 2)
                self.assertIn(str(path), refused.stderr)
        for command in ("npx vitest run lib/api/types.test.ts", "npx eslint lib/api/types.ts", "npx tsc --version", "npm run dev",
                        "cargo check -p app", "npx tsc --noEmit lib/a.ts", "npx tsc -v", "npx eslint -c e.js lib", "FSA_EDIT_DROPPED=1 npx tsc --noEmit", "echo 'npx tsc --noEmit'"):
            with self.subTest(command):
                self.assertEqual(self.hook(guard, command).returncode, 0)

    def refuse(self, path):
        """Record a refused edit of `path` through the shared hook function, as every gate does."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("old\n")
        subprocess.run(["bash", "-c", 'source "$0"; record_refused_edit s1 "$1"', str(HOOKS / "lib.sh"), str(path)],
                       env=self.env, check=True)

    def check(self, held, passed):
        for code, commands in ((2, held), (0, passed)):
            for command in commands:
                with self.subTest(command):
                    self.assertEqual(self.hook(("command-guard",), command).returncode, code)

    def test_only_the_cargo_subcommand_decides(self):
        self.refuse(self.repo / "src/a.rs")
        self.check(("cargo check -v", "cargo +nightly check", "cargo --color never clippy -p app", "scripts/agent-cargo.sh backend check -p app",
                    "SQLX_OFFLINE=true timeout 900 scripts/agent-cargo.sh rustpbx build --locked", "cargo b"),
                   ("cargo test --test check", "cargo test -p build check", "cargo check --help", "cargo fmt", "cargo run -- build",
                    "scripts/agent-cargo.sh backend test -p app --test build", "npx tsc --noEmit"))

    def test_python_checks_of_named_files_run(self):
        self.refuse(self.repo / "a.py")
        self.check(("mypy", "mypy .", "mypy --strict src", "pyright", "mypy --config-file m.ini", "python3 -m mypy .", "uv run mypy ."),
                   ("mypy b.py", "pyright b.py c.py", "mypy --config-file m.ini b.py", "python3 -m mypy b.py",
                    "python3 -m pytest tests/test_b.py", "python3 b.py"))

    def test_the_repository_of_the_checked_folder_decides(self):
        nested, other = self.repo / "trees/one", self.repo.parent / "other"
        for path in (nested, other):
            subprocess.run(["git", "init", "-q", path], check=True)
        self.refuse(nested / "a.ts")
        self.refuse(nested / "a.rs")
        self.check(("cd trees/one && npx tsc --noEmit", "pnpm --dir trees/one build", "npx tsc -p trees/one/tsconfig.json --noEmit",
                    "npm exec -- tsc --project=trees/one", "npx tsc -b trees/one", "npx -p typescript tsc -p trees/one", "npm --prefix=trees/one run build",
                    "cargo check --manifest-path trees/one/Cargo.toml", "trees/one/scripts/agent-cargo.sh backend check"),
                   ("npx tsc --noEmit", "npx tsc -p . --noEmit", "npx tsc -p ../other/tsconfig.json", "pnpm --dir ../other build", "(cd trees/one); npx tsc --noEmit", "cargo check"))

    def test_a_refusal_outlives_the_daily_cleanup(self):
        self.refuse(self.repo / "a.ts")
        state = Path(self.env["TMPDIR"]) / "fullstack-agents-state"
        (state / "other-flag").write_text("")
        for name, days in (("refused-edits-s1", 3), ("other-flag", 3)):
            os.utime(state / name, (time.time() - days * 86400,) * 2)
        subprocess.run(["bash", "-c", 'source "$0"; state_dir', str(HOOKS / "lib.sh")], env=self.env, check=True, capture_output=True)
        self.assertEqual([f.name for f in state.iterdir()], ["refused-edits-s1"])
        self.check(("npx tsc --noEmit",), ())

    def test_the_check_runs_once_the_edit_is_made(self):
        path = self.refuse_edit()
        os.utime(path, (time.time() + 5,) * 2)
        self.assertEqual(self.hook(("command-guard",), "npx tsc --noEmit").returncode, 2, "a new date is not an edit")
        path.write_text("export type A = 2\n")
        self.assertEqual(self.hook(("command-guard",), "npx tsc --noEmit").returncode, 0)

    def test_a_refusal_holds_only_its_own_session_and_repository(self):
        self.refuse_edit()
        payload = {"session_id": "s2", "cwd": str(self.repo), "tool_input": {"command": "npx tsc --noEmit"}}
        for change in ({}, {"session_id": "s1", "cwd": str(HOOKS)}):
            out = subprocess.run(["bash", str(HOOKS / "command-guard")], input=json.dumps({**payload, **change}), env=self.env,
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)

    def test_shell_writes_to_protected_paths_are_refused(self):
        self.conf("carve_outs=*migrations/*\n")
        guard = ("command-guard",)
        for command in ("echo x > db/migrations/1.sql", "echo x >>'db/migrations/1.sql'", "cat a | tee -a db/migrations/1.sql",
                        "sed -i s/a/b/ db/migrations/1.sql", "sed -i -es/a/b/ db/migrations/1.sql",
                        "sed -Ei s/a/b/ db/migrations/1.sql", "sed -i --exp=s/a/b/ db/migrations/1.sql",
                        "sed --in-pl s/a/b/ db/migrations/1.sql", "echo x >$PWD/db/migrations/1.sql", "echo x >& db/migrations/1.sql", "sed -ni -e p db/migrations/1.sql", "echo x >\"$PWD/db/migrations/1.sql\"",
                        "echo x >\"${PWD}/db/migrations/1.sql\"", "bash -c 'echo x > db/migrations/1.sql'", "> db/migrations/1.sql"):
            with self.subTest(command):
                self.assertEqual(self.hook(guard, command).returncode, 2)
        for command in ("cat db/migrations/1.sql", "echo 'x > db/migrations/1.sql'", "sed -n 1p db/migrations/1.sql",
                        "echo x > notes.txt 2>&1", "grep -c x db/migrations/1.sql > count.txt",
                        "sed -i -f db/migrations/f.sed public.py", "cd docs; echo x >&2"):
            with self.subTest(command):
                self.assertEqual(self.hook(guard, command).returncode, 0)
        self.assertEqual(self.hook(guard, "echo x > db/migrations/1.sql", FSA_ROLE="worker").returncode, 0)

    def test_protected_names_are_judged_as_the_paths_they_are(self):
        guard = ("command-guard",)
        for glob, command in (("1", "echo x >1"), ("123", "echo x >123"), ("..private/*", "echo x >..private/a.py")):
            with self.subTest(command):
                self.conf(f"carve_outs={glob}\n")
                self.assertEqual(self.hook(guard, command).returncode, 2)
        self.conf("carve_outs=1\n")
        for command in ("echo ok 2>&1", "echo ok >&1", "cat <&1"):
            with self.subTest(command):
                self.assertEqual(self.hook(guard, command).returncode, 0)
        self.conf("carve_outs=protected/*\n")
        for command in ("echo ok >'$PWD/protected/a'", "echo ok >\\$PWD/protected/a"):
            with self.subTest(command):
                self.assertEqual(self.hook(guard, command).returncode, 0)
        (self.repo / "tmp").mkdir()
        payload = {"session_id": "s1", "cwd": str(self.repo / "tmp"), "tool_input": {"command": "echo x >protected/a.py"}}
        out = subprocess.run(["bash", str(HOOKS / "command-guard")], input=json.dumps(payload), env=self.env,
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_unreadable_input_never_blocks(self):
        out = subprocess.run(["bash", str(HOOKS / "command-guard")], input="{", env=self.env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0)


if __name__ == "__main__":
    unittest.main()
