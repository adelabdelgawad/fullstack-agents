"""Behavioral checks with local fake CLIs; never call an authenticated model."""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "integrations/codex/scripts"
sys.path.insert(0, str(SCRIPTS))
from build import SOURCE, frontmatter, render
from install import install


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, **kwargs)


LEAKED_SESSION_ENV_VARS = ("T3CODE_THREAD_ID", "T3CODE_HOME", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDE_PID", "CODEX_THREAD_ID", "FSA_ROLE",
                           "HERDR_ENV", "HERDR_PANE_ID")


def clean_env(**overrides):
    """Base env for subprocesses that run a hook or dispatch: never inherits the invoking shell's FSA_ROLE."""
    env = {key: value for key, value in os.environ.items() if key not in LEAKED_SESSION_ENV_VARS}
    env.update(overrides)
    return env


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix="fsa-codex-tests-")
        cls.bundle = Path(cls.scratch.name) / "bundle"
        cls.inventory = render(cls.bundle)

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def test_web_researcher_stays_claude_only(self):
        # Codex roles cannot restrict tools to web search, so the role would read the repository it claims not to.
        self.assertFalse((self.bundle / "roles/fullstack-agents-web-researcher.toml").exists())
        self.assertFalse((self.bundle / "agents/lead/web-researcher.md").exists())
        self.assertNotIn("fullstack-agents-web-researcher", [a["name"] for a in self.inventory["agents"]])

    def test_every_source_skill_and_resource_is_available(self):
        for source in (SOURCE / "skills").iterdir():
            if not source.is_dir():
                continue
            target = self.bundle / "skills" / ("fullstack-agents-" + source.name)
            self.assertTrue((target / "SKILL.md").is_file())
            for resource in source.rglob("*"):
                if resource.is_file() and resource.name != "SKILL.md":
                    self.assertTrue((target / resource.relative_to(source)).is_file())
        for name in self.inventory["skills"]:
            metadata, _ = frontmatter((self.bundle / "skills" / name / "SKILL.md").read_text())
            self.assertEqual(metadata["name"], name)
            self.assertTrue(metadata["description"])
            self.assertLessEqual(len(name), 64)

    def test_only_extractor_selects_a_lightweight_model(self):
        for record in self.inventory["agents"]:
            role = tomllib.loads((self.bundle / "roles" / (record["name"] + ".toml")).read_text())
            self.assertEqual(role["name"], record["name"])
            self.assertTrue(role["developer_instructions"])
            if record["name"] == "fullstack-agents-bounded-extractor":
                self.assertEqual(role["model"], "gpt-6-luna")
                self.assertEqual(role["model_reasoning_effort"], "low")
            else:
                self.assertNotIn("model", role)
            if record["read_only"]:
                self.assertEqual(role["sandbox_mode"], "read-only")

    def test_build_leaves_claude_sources_unchanged(self):
        for name, expected in self.inventory["source_hashes"].items():
            self.assertEqual(hashlib.sha256((SOURCE / name).read_bytes()).hexdigest(), expected)

    def test_build_refuses_nonempty_output(self):
        with self.assertRaises(ValueError):
            render(self.bundle)

    def test_no_claude_dispatcher_is_packaged(self):
        self.assertFalse((self.bundle / "scripts/codex-task.sh").exists())
        self.assertTrue((self.bundle / "scripts/handoff.py").exists())
        self.assertTrue((self.bundle / "scripts/phase.py").exists())

    def test_rendered_workflow_resolves_bare_metal_binding_before_worktrees(self):
        agents = (self.bundle / "AGENTS.md").read_text()
        task_flow = (self.bundle / "skills/fullstack-agents-task-flow/SKILL.md").read_text()
        coordination = (self.bundle / "skills/fullstack-agents-team-coordination/SKILL.md").read_text()
        for text in (agents, task_flow, coordination):
            self.assertIn("resolve", text.lower())
            self.assertIn("existing", text.lower())
            self.assertIn("do not create another worktree", text.lower())
        self.assertLess(task_flow.index("resolve the project\n   execution binding"),
                        task_flow.index("Check `git status --short`"))

    def test_bare_metal_no_deploy_keeps_authorized_dev_completion_steps(self):
        agents = (self.bundle / "AGENTS.md").read_text()
        self.assertIn("committed to the bound development branch", agents)
        self.assertIn("authorized native development reload", agents)
        self.assertIn("development database migration", agents)
        self.assertIn("Do not merge to main", agents)
        self.assertIn("Docker production app images", agents)

    def test_phase_journal_root_stays_at_original_session_cwd(self):
        for path in (self.bundle / "AGENTS.md",
                     self.bundle / "skills/fullstack-agents-task-flow/SKILL.md"):
            text = path.read_text()
            self.assertIn("original session working directory", text)
            self.assertIn("phase journal root", text)

    def test_native_plugin_manifest_and_hooks_reference_bundled_resources(self):
        manifest = json.loads((self.bundle / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(manifest["name"], "fullstack-agents-codex")
        self.assertTrue((self.bundle / manifest["skills"]).is_dir())
        hooks = json.loads((self.bundle / manifest["hooks"]).read_text())["hooks"]
        self.assertEqual(set(hooks), {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop"})
        for groups in hooks.values():
            self.assertIn('${PLUGIN_ROOT}', groups[0]["hooks"][0]["command"])
            self.assertIn('runpy.run_path', groups[0]["hooks"][0]["command"])
        self.assertTrue((self.bundle / "scripts/hook.py").is_file())

    def test_hook_survives_evicted_version_and_selects_latest_semantic_version(self):
        hooks = json.loads((self.bundle / "hooks/hooks.json").read_text())["hooks"]
        with tempfile.TemporaryDirectory(prefix="fsa hook cache ") as directory:
            cache = Path(directory)
            old = cache / "3.58.6"
            old.mkdir()
            for version in ("3.9.0", "3.59.0", "3.100.0", "not-a-version"):
                write(cache / version / "scripts/hook.py",
                      "import json,sys; print(json.dumps({'version':" + repr(version) +
                      ", 'mode':sys.argv[1], 'payload':json.load(sys.stdin)}))")
            env = clean_env(PLUGIN_ROOT=str(old))
            old.rmdir()  # Reproduce cache eviction while the session retains its hook command.
            for event, mode in (("SessionStart", "start"), ("UserPromptSubmit", "prompt"), ("PreToolUse", "pre"), ("PostToolUse", "post"),
                                ("Stop", "stop")):
                command = hooks[event][0]["hooks"][0]["command"]
                result = run(["bash", "-c", command], env=env, input='{"cwd":"/fixture"}')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {"version":"3.100.0", "mode":mode, "payload":{"cwd":"/fixture"}})
            write(old / "scripts/hook.py", "print('current-root')")
            result = run(["bash", "-c", hooks["SessionStart"][0]["hooks"][0]["command"]], env=env, input="{}")
            self.assertEqual(result.stdout.strip(), "current-root")

    def test_hook_isolates_workspace_imports_and_retains_hook_sibling_imports(self):
        hooks = json.loads((self.bundle / "hooks/hooks.json").read_text())["hooks"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            workspace.mkdir()
            for module in ("re", "pathlib"):
                write(workspace / (module + ".py"), "raise RuntimeError('workspace module must not load')")
            script = root / "cache/3.59.1/scripts/hook.py"
            write(script, "import hook_helper; print(hook_helper.VALUE)")
            write(script.parent / "hook_helper.py", "VALUE='sibling-import-ok'")
            env = clean_env(PLUGIN_ROOT=str(root / "cache/3.58.6"), PYTHONPATH=str(workspace))
            result = run(["bash", "-c", hooks["SessionStart"][0]["hooks"][0]["command"]], cwd=workspace, env=env, input="{}")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "sibling-import-ok")

    def test_hook_missing_entire_cache_reports_actionable_failure(self):
        hooks = json.loads((self.bundle / "hooks/hooks.json").read_text())["hooks"]
        with tempfile.TemporaryDirectory() as directory:
            env = clean_env(PLUGIN_ROOT=str(Path(directory) / "missing" / "3.58.6"))
            result = run(["bash", "-c", hooks["SessionStart"][0]["hooks"][0]["command"]], env=env, input="{}")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("reinstall the plugin", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_large_skills_have_short_indexes_and_working_reference_links(self):
        entry = self.bundle / "skills/fullstack-agents-nextjs/SKILL.md"
        self.assertLess(len(entry.read_text()), 6000)
        self.assertGreater(len((entry.parent / "references/skill-guide.md").read_text()), len(entry.read_text()))
        for name in ("fullstack-agents-nextjs", "fullstack-agents-data-table"):
            guide = self.bundle / "skills" / name / "references/skill-guide.md"
            import re
            for raw in re.findall(r"\]\(([^\s)]+)\)", guide.read_text()):
                target = raw.split("#", 1)[0]
                if target and not target.startswith(("https:", "http:")):
                    self.assertTrue((guide.parent / target).exists(), f"broken link: {name}: {raw}")


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="fsa-codex-project-")
        self.root = Path(self.scratch.name) / "project with spaces"
        self.root.mkdir()
        for name, value in {".claude/settings.local.json": '{"agent":"existing"}',
                            "CLAUDE.md": "Existing Claude instructions\n",
                            "AGENTS.md": "Existing shared instructions\n",
                            ".codex/config.toml": 'model = "existing-model"\n',
                            ".codex/hooks.json": json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo existing"}]}]}}),
                            ".codex/agents/my-agent.toml": 'name = "my-agent"\n'}.items():
            write(self.root / name, value)
        self.originals = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def tearDown(self):
        self.scratch.cleanup()

    def install(self, dry=False):
        with contextlib.redirect_stdout(io.StringIO()):
            install(self.root, dry)

    def test_install_preserves_claude_shared_instructions_and_codex_settings(self):
        self.install()
        for name, value in self.originals.items():
            if name != ".codex/hooks.json":
                self.assertEqual((self.root / name).read_bytes(), value)
        hooks = json.loads((self.root / ".codex/hooks.json").read_text())["hooks"]
        self.assertEqual(hooks["SessionStart"][0]["hooks"][0]["command"], "echo existing")
        inventory = json.loads((self.root / ".codex/fullstack-agents/inventory.json").read_text())
        for name in inventory["skills"]:
            self.assertTrue((self.root / ".agents/skills" / name / "SKILL.md").is_file())
        # Absolute, quoted hook commands work when installed in a path with spaces.
        command = hooks["SessionStart"][1]["hooks"][0]["command"]
        result = run(command, shell=True, input='{"cwd":"' + str(self.root) + '"}', cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["hookEventName"], "SessionStart")

    def test_reinstall_is_idempotent_and_does_not_duplicate_hooks(self):
        self.install()
        first = (self.root / ".codex/hooks.json").read_bytes()
        self.install()
        self.assertEqual((self.root / ".codex/hooks.json").read_bytes(), first)
        self.assertEqual((self.root / ".codex/config.toml").read_bytes(), self.originals[".codex/config.toml"])

    def test_created_config_survives_reinstall(self):
        (self.root / ".codex/config.toml").unlink()
        self.install()
        config = self.root / ".codex/config.toml"
        config.write_text('model = "user-selected-after-install"\n')
        self.install()
        self.assertEqual(config.read_text(), 'model = "user-selected-after-install"\n')

    def test_dry_run_does_not_write_anything(self):
        self.install(dry=True)
        current = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(current, self.originals)

    def test_unowned_collision_fails_before_writing(self):
        conflict = self.root / ".codex/agents/fullstack-agents-review-security.toml"
        write(conflict, "custom role\n")
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(conflict.read_text(), "custom role\n")
        self.assertFalse((self.root / ".codex/fullstack-agents").exists())

    def test_modified_owned_file_is_not_overwritten(self):
        self.install()
        path = self.root / ".codex/fullstack-agents/AGENTS.md"
        path.write_text("local customization\n")
        hooks = (self.root / ".codex/hooks.json").read_bytes()
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(path.read_text(), "local customization\n")
        self.assertEqual((self.root / ".codex/hooks.json").read_bytes(), hooks)

    def test_symlinked_parent_is_refused(self):
        outside = Path(self.scratch.name) / "outside"
        outside.mkdir()
        (self.root / ".agents").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(list(outside.iterdir()), [])


FAKE_CLAUDE = '''import json, os, sys
from pathlib import Path
Path(os.environ["FSA_TEST_CALL"]).write_text(json.dumps({"args": sys.argv[1:], "input": sys.stdin.read()}))
for name, value in json.loads(os.environ.get("FSA_TEST_WRITES", "{}")).items():
    Path(name).write_text(value)
if os.environ.get("FSA_TEST_EXIT"):
    sys.exit(int(os.environ["FSA_TEST_EXIT"]))
print(os.environ["FSA_TEST_RESPONSE"])
'''
FAKE_CODEX = '''import json, os, sys
from pathlib import Path
Path(os.environ["FSA_TEST_CALL"]).write_text(json.dumps({"args": sys.argv[1:], "input": sys.stdin.read(), "role": os.getenv("FSA_ROLE")}))
for name, value in json.loads(os.environ.get("FSA_TEST_WRITES", "{}")).items():
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)
output = Path(sys.argv[sys.argv.index("--output-last-message") + 1])
output.write_text(os.environ["FSA_TEST_RESPONSE"])
print('{"type":"thread.started","thread_id":"worker-child"}')
print('{"type":"thread.completed"}')
sys.exit(int(os.environ.get("FSA_TEST_EXIT", "0")))
'''


class CLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle_tmp = tempfile.TemporaryDirectory(prefix="fsa-codex-cli-bundle-")
        cls.bundle = Path(cls.bundle_tmp.name) / "bundle"
        render(cls.bundle)

    @classmethod
    def tearDownClass(cls):
        cls.bundle_tmp.cleanup()

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="fsa-codex-cli-")
        self.root = Path(self.scratch.name) / "repo"
        self.root.mkdir()
        for args in (("init", "-q"), ("config", "user.email", "tests@example.invalid"), ("config", "user.name", "Tests")):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)
        write(self.root / "app.py", "value = 1\n")
        write(self.root / "other.py", "other = 1\n")
        subprocess.run(["git", "-C", str(self.root), "add", "app.py", "other.py"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "baseline"], check=True)
        write(self.root / "app.py", "value = 2\n")
        self.plan = Path(self.scratch.name) / "plan.md"
        self.plan.write_text("Outcome: change value to 2\nFiles: app.py\nAcceptance: value equals 2\nChecks: fixture check passes\n")
        self.bin = Path(self.scratch.name) / "bin"
        self.bin.mkdir()
        for name, code in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
            path = self.bin / name
            path.write_text("#!" + sys.executable + "\n" + code)
            path.chmod(0o755)
        self.call = Path(self.scratch.name) / "call.json"
        self.home = Path(self.scratch.name) / "home"
        write(self.home / ".bashrc", "alias cc='claude --dangerously-skip-permissions'\n")
        self.env = clean_env(PATH=str(self.bin) + os.pathsep + os.environ["PATH"], FSA_TEST_CALL=str(self.call),
                             CODEX_HOME=str(Path(self.scratch.name) / "codex-home"), CODEX_THREAD_ID="test-lead",
                             HOME=str(self.home))
        self.runs = Path(self.scratch.name) / "runs"
        self.runs.mkdir()

    def tearDown(self):
        self.scratch.cleanup()

    def audit(self, response=None, extra=()):
        self.env["FSA_TEST_RESPONSE"] = json.dumps(response or {"structured_output": {"verdict": "PASS", "summary": "No issues", "findings": []}})
        return run([sys.executable, str(self.bundle / "scripts/handoff.py"), "--root", str(self.root),
                    "--plan", str(self.plan), "--files", "app.py", "--runs-dir", str(self.runs), *extra], env=self.env)

    def issue(self, **changes):
        finding = {"file": "app.py", "line": 1, "severity": "medium", "issue": "Fixture finding",
                   "evidence": "value = 2", "repair_scope": ["app.py"]}
        finding.update(changes)
        return {"structured_output": {"verdict": "CHANGES", "summary": "Repair required", "findings": [finding]}}

    def test_audit_pass_uses_tool_free_claude_and_saves_evidence(self):
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(manifest["verdict"], "PASS")
        handoff = json.loads(Path(manifest["handoff"]).read_text())
        self.assertFalse(handoff["claims_verified_by_lead"])
        self.assertEqual(handoff["source_hashes"]["app.py"], hashlib.sha256((self.root / "app.py").read_bytes()).hexdigest())
        call = json.loads(self.call.read_text())
        self.assertEqual(call["args"][call["args"].index("--tools") + 1], "")
        self.assertEqual(call["args"][call["args"].index("--setting-sources") + 1], "")
        self.assertIn("--disable-slash-commands", call["args"])
        # The launch is the user's `cc` alias expansion; the tool-free flags leave it nothing to bypass.
        self.assertEqual(call["args"][:2], ["--dangerously-skip-permissions", "-p"])
        self.assertIn("-value = 1", call["input"])
        self.assertIn("+value = 2", call["input"])
        self.assertEqual((self.root / "app.py").read_text(), "value = 2\n")

    def test_missing_cc_alias_is_incomplete_names_the_alias_and_never_calls_claude(self):
        (self.home / ".bashrc").write_text("")
        result = self.audit()
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("alias cc=", result.stdout + result.stderr)
        self.assertFalse(self.call.exists())

    def test_identical_prior_pass_skips_model_and_changes_invalidate_reuse(self):
        first = self.audit()
        self.assertEqual(first.returncode, 0, first.stderr)
        prior = json.loads(first.stdout)["handoff"]
        self.call.unlink()
        reused = self.audit(extra=("--previous", prior))
        self.assertEqual(reused.returncode, 0, reused.stderr)
        self.assertTrue(json.loads(reused.stdout)["reused"])
        self.assertFalse(self.call.exists())
        write(self.root / "app.py", "value = 3\n")
        changed = self.audit(extra=("--previous", prior))
        self.assertEqual(changed.returncode, 0, changed.stderr)
        self.assertNotIn("reused", json.loads(changed.stdout))
        self.assertTrue(self.call.exists())

    def test_prior_pass_reuse_requires_same_plan_context_and_model(self):
        first = self.audit()
        prior = json.loads(first.stdout)["handoff"]
        for extra in [("--model", "other-auditor"), ("--context", "other.py:1:1")]:
            self.call.unlink()
            result = self.audit(extra=("--previous", prior, *extra))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(self.call.exists())
            self.assertNotIn("reused", json.loads(result.stdout))
        self.plan.write_text(self.plan.read_text()+"Changed acceptance.\n")
        self.call.unlink()
        result = self.audit(extra=("--previous", prior))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.call.exists())

    def test_audit_defaults_to_opus_and_preserves_overrides(self):
        self.env.pop("FSA_CLAUDE_AUDIT_MODEL", None)
        for env_model, extra, expected in (
            (None, (), "opus"),
            ("configured-auditor", (), "configured-auditor"),
            ("configured-auditor", ("--model", "explicit-auditor"), "explicit-auditor"),
        ):
            with self.subTest(expected=expected):
                if env_model:
                    self.env["FSA_CLAUDE_AUDIT_MODEL"] = env_model
                result = self.audit(extra=extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                args = json.loads(self.call.read_text())["args"]
                self.assertEqual(args[args.index("--model") + 1], expected)

    def test_phase_cli_requires_registered_evidence_without_calling_a_model(self):
        state = Path(self.scratch.name) / "flow-state"
        env = {**self.env, "CODEX_THREAD_ID": "lead-session"}
        for phase in ("investigate", "plan", "implement", "validate", "audit", "complete"):
            result = run([sys.executable, str(self.bundle / "scripts/phase.py"),
                          "--root", str(self.root), "--phase", phase, "--state-dir", str(state)], env=env)
            if phase == "complete":
                self.assertIn("no registered evidence ledger", result.stderr)
                self.assertNotEqual(result.returncode, 0)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((state / "lead-session.json").read_text())
        self.assertEqual((record["lead"], record["auditor"], record["phase"]), ("codex", "opus", "audit"))
        self.assertEqual([e["phase"] for e in record["history"]],
                         ["investigate", "plan", "implement", "validate", "audit"])
        self.assertFalse(self.call.exists())

    def test_task_tracking_reference_is_bundled_and_its_skill_link_resolves(self):
        skill = self.bundle / "skills/fullstack-agents-task-flow/SKILL.md"
        target = skill.parent / "references/task-tracking.md"
        self.assertTrue(target.is_file())
        self.assertIn("(references/task-tracking.md)", skill.read_text())
        self.assertIn("scripts/tasks.py", target.read_text())
        self.assertTrue((self.bundle / "scripts/task_tracking.py").is_file())
        self.assertTrue((self.bundle / "scripts/tasks.py").is_file())

    def test_phase_flow_links_tasks_and_refuses_premature_completion(self):
        env = {**self.env, "CODEX_THREAD_ID": "tracked-lead", "FSA_TASKS_DIR": str(Path(self.scratch.name) / "task-registry")}
        tasks = self.bundle / "scripts/tasks.py"
        result = run([sys.executable, str(tasks), "init", "--root", str(self.root), "--file", "docs/tasks/work.md", "--title", "Work", "--task", "T01|running|Implement|Audit pending"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        state = Path(self.scratch.name) / "task-flow-state"
        cmd = [sys.executable, str(self.bundle / "scripts/phase.py"), "--root", str(self.root), "--state-dir", str(state)]
        result = run([*cmd, "--phase", "implement"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((state / "tracked-lead.json").read_text())
        self.assertEqual(record["task_tracking"]["counts"]["in_progress"], 1)
        self.assertNotIn("running", record["task_tracking"]["counts"])
        result = run([*cmd, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("T01", result.stderr)
        self.assertEqual(json.loads((state / "tracked-lead.json").read_text())["phase"], "implement")
        # Hand-edit to done: a bare status transition has no recorded evidence spec and would hit the L2 gate.
        ledger = self.root / "docs/tasks/work.md"
        ledger.write_text(ledger.read_text().replace("| T01 | in_progress |", "| T01 | done |"))
        result = run([*cmd, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unverified delivery", result.stderr)
        (self.root / "docs/tasks/work.md").unlink()
        result = run([*cmd, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ledger is invalid", result.stderr)

    def test_phase_completion_refuses_verifying_and_skipped_rows(self):
        env = {**self.env, "CODEX_THREAD_ID": "verify-lead", "FSA_TASKS_DIR": str(Path(self.scratch.name) / "verify-registry")}
        tasks = self.bundle / "scripts/tasks.py"
        result = run([sys.executable, str(tasks), "init", "--root", str(self.root), "--file", "docs/tasks/verify.md",
                      "--task", "T1|verifying|Review|", "--task", "T2|skipped|Skip|", "--task", "T3|canceled|Cancel|"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        state = Path(self.scratch.name) / "verify-phase"
        command = [sys.executable, str(self.bundle / "scripts/phase.py"), "--root", str(self.root), "--state-dir", str(state)]
        result = run([*command, "--phase", "implement"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([*command, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("T1", result.stderr)
        # Hand-edit to done: a bare status transition has no recorded evidence spec and would hit the L2 gate.
        ledger = self.root / "docs/tasks/verify.md"
        ledger.write_text(ledger.read_text().replace("| T1 | verifying |", "| T1 | done |"))
        result = run([*command, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unverified delivery", result.stderr)

    def test_phase_completion_guard_covers_canonical_in_progress_and_activity_metadata(self):
        env = {**self.env, "CODEX_THREAD_ID": "active-lead", "FSA_TASKS_DIR": str(Path(self.scratch.name) / "active-registry")}
        tasks = self.bundle / "scripts/tasks.py"
        result = run([sys.executable, str(tasks), "init", "--root", str(self.root), "--file", "docs/tasks/active.md", "--task", "T1|in_progress|Implement|"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([sys.executable, str(tasks), "set", "--root", str(self.root), "--file", "docs/tasks/active.md", "--id", "T1", "--status", "in_progress", "--owner", "lead", "--activity", "Run tests", "--active-for", "120"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        state = Path(self.scratch.name) / "active-phase"
        command = [sys.executable, str(self.bundle / "scripts/phase.py"), "--root", str(self.root), "--state-dir", str(state)]
        result = run([*command, "--phase", "implement"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((state / "active-lead.json").read_text())
        self.assertEqual(record["task_tracking"]["counts"]["in_progress"], 1)
        result = run([*command, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ledger state is executable", result.stderr)
        self.assertIn("T1", result.stderr)
        self.assertEqual(json.loads((state / "active-lead.json").read_text())["phase"], "implement")
        # Hand-edit to done: a bare status transition has no recorded evidence spec and would hit the L2 gate.
        ledger = self.root / "docs/tasks/active.md"
        ledger.write_text(ledger.read_text().replace("| T1 | in_progress |", "| T1 | done |"))
        result = run([*command, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unverified delivery", result.stderr)
        record = json.loads((state / "active-lead.json").read_text())
        self.assertEqual((record["phase"], record["task_tracking"]["completed"]), ("implement", 0))

    def test_phase_completion_matches_team_board_for_a_v2_waiting_external_ledger(self):
        env = {**self.env, "CODEX_THREAD_ID": "ext-lead", "FSA_TASKS_DIR": str(Path(self.scratch.name) / "ext-registry")}
        tasks = self.bundle / "scripts/tasks.py"
        result = run([sys.executable, str(tasks), "init", "--root", str(self.root), "--file", "docs/tasks/ext.md",
                      "--task", "T1|pending|Implement|"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([sys.executable, str(tasks), "block", "--root", str(self.root), "--file", "docs/tasks/ext.md",
                      "--rows", "T1", "--kind", "external", "--class", "other", "--text", "CI quota window"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        identifier = json.loads(result.stdout)["id"]
        state = Path(self.scratch.name) / "ext-phase"
        command = [sys.executable, str(self.bundle / "scripts/phase.py"), "--root", str(self.root), "--state-dir", str(state)]
        result = run([*command, "--phase", "implement"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([*command, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("waiting_external", result.stderr)
        evidence = Path(self.scratch.name) / "ci-cleared.txt"
        evidence.write_text("quota window cleared\n")
        result = run([sys.executable, str(tasks), "resolve", "--root", str(self.root), "--file", "docs/tasks/ext.md",
                      "--id", identifier, "--evidence", str(evidence), "--reason", "quota window reopened"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([sys.executable, str(tasks), "set", "--root", str(self.root), "--file", "docs/tasks/ext.md",
                      "--id", "T1", "--status", "skipped"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([*command, "--phase", "complete"], env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unverified delivery", result.stderr)

    def test_tasks_init_refuses_to_guess_between_codex_and_a_stale_claude_session(self):
        env = {**self.env, "CODEX_THREAD_ID": "tracked-lead", "CLAUDE_CODE_SESSION_ID": "stale-claude",
               "CLAUDE_PID": str(2 ** 22 + 7), "FSA_TASKS_DIR": str(Path(self.scratch.name) / "ambiguous-registry")}
        tasks = self.bundle / "scripts/tasks.py"
        result = run([sys.executable, str(tasks), "init", "--root", str(self.root), "--file", "docs/tasks/ambiguous.md",
                      "--task", "T1|running|Implement|"], env=env)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("pass --session", result.stderr)

    def test_phase_cli_preserves_evidence_and_clears_it_for_new_task(self):
        state = Path(self.scratch.name) / "evidence-state"
        env = {**self.env, "FSA_CLAUDE_AUDIT_MODEL": "sonnet"}
        command = [sys.executable, str(self.bundle / "scripts/phase.py"),
                   "--root", str(self.root), "--session", "lead", "--state-dir", str(state)]
        def report(phase, *extra):
            result = run([*command, "--phase", phase, *extra], env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads((state / "lead.json").read_text())
        record = report("validate", "--check", "unit checks passed", "--check", "diff clean",
                        "--summary", "Finished", "--auditor-model", "custom-auditor")
        self.assertEqual(record["auditor"], "custom-auditor")
        record = report("audit")
        self.assertEqual(record["checks"], ["unit checks passed", "diff clean"])
        self.assertEqual(record["summary"], "Finished")
        self.assertEqual(record["auditor"], "sonnet")
        record = report("validate", "--check", "replacement")
        self.assertEqual(record["checks"], ["replacement"])
        record = report("investigate")
        self.assertEqual((record["checks"], record["summary"]), ([], ""))
        record = report("plan")
        self.assertEqual((record["checks"], record["summary"]), ([], ""))

    def test_phase_cli_rejects_unsafe_session_and_recovers_malformed_history(self):
        state = Path(self.scratch.name) / "flow-state"
        command = [sys.executable, str(self.bundle / "scripts/phase.py"), "--root", str(self.root),
                   "--phase", "plan", "--state-dir", str(state)]
        for session in ("../escape", "", "/absolute"):
            result = run([*command, "--session", session], env=self.env)
            self.assertNotEqual(result.returncode, 0)
        write(state / "lead-session.json", "{broken")
        result = run([*command, "--session", "lead-session"], env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads((state / "lead-session.json").read_text())["history"]), 1)

    def test_audit_changes_returns_issue_and_bounded_repair_brief(self):
        result = self.audit(self.issue())
        self.assertEqual(result.returncode, 3, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(manifest["repair_scope"], ["app.py"])
        brief = Path(manifest["brief"]).read_text()
        self.assertIn("ALLOWED_PATHS:\n- app.py\n", brief)
        self.assertIn("app.py:1", brief)

    def test_untracked_submitted_file_is_included(self):
        write(self.root / "new.py", "new_value = 3\n")
        result = self.audit(extra=("--files", "new.py"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("+new_value = 3", json.loads(self.call.read_text())["input"])

    def test_invalid_audit_never_passes(self):
        values = [{"structured_output": {"verdict": "PASS", "summary": "bad", "findings": [self.issue()["structured_output"]["findings"][0]]}},
                  self.issue(file="other.py"), self.issue(repair_scope=["../escape.py"]),
                  {"is_error": True}, {"result": "PASS"}]
        for response in values:
            with self.subTest(response=response):
                result = self.audit(response)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertNotIn('"verdict": "PASS"', result.stdout)

    def test_oversized_packet_fails_before_calling_claude(self):
        result = self.audit(extra=("--max-chars", "20"))
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.call.exists())

    def test_outside_path_and_symlink_escape_fail_before_calling_claude(self):
        outside = Path(self.scratch.name) / "outside.py"
        outside.write_text("outside\n")
        (self.root / "linked.py").symlink_to(outside)
        for name in ("../outside.py", "linked.py"):
            result = self.audit(extra=("--files", name))
            self.assertEqual(result.returncode, 2)
            self.assertFalse(self.call.exists())

    def test_cli_failure_is_incomplete(self):
        self.env["FSA_TEST_EXIT"] = "1"
        result = self.audit()
        self.assertEqual(result.returncode, 2)
        self.assertIn("incomplete", result.stderr)

    def test_changed_context_invalidates_audit(self):
        self.env["FSA_TEST_WRITES"] = json.dumps({"other.py": "other = 9\n"})
        result = self.audit(extra=("--context", "other.py:1:1"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("changed during", result.stderr)

    def test_change_during_packet_build_is_rejected_before_model_call(self):
        import handoff
        from types import SimpleNamespace
        from unittest.mock import patch
        original = handoff.packet
        def change_after_read(args, root, files):
            value = original(args, root, files)
            (root / "app.py").write_text("value = 99\n")
            return value
        args = SimpleNamespace(root=self.root, files=["app.py"], plan=self.plan,
                               context=[], previous=None, base="HEAD", max_chars=32000,
                               max_files=8, runs_dir=self.runs, model="sonnet", budget=1, timeout=5)
        with patch.object(handoff, "packet", side_effect=change_after_read):
            with self.assertRaisesRegex(ValueError, "while building"):
                handoff.audit(args)
        self.assertFalse(self.call.exists())

    def worker(self, writes=None, mode="implement", brief_text=None, runs_dir=None, extra=()):
        self.env["FSA_TEST_RESPONSE"] = json.dumps({"summary": "unit complete", "files": ["app.py"], "tests": [], "open_risks": []})
        self.env["FSA_TEST_WRITES"] = json.dumps(writes or {})
        brief = Path(self.scratch.name) / "brief.md"
        brief.write_text(brief_text or "PLAN: none: lead planned\nALLOWED_PATHS:\n- app.py\n\nSKILLS: fastapi\nTASK: change value\n")
        return run([sys.executable, str(self.bundle / "scripts/worker.py"), mode, str(brief),
                    "--root", str(self.root), "--runs-dir", str(runs_dir or self.runs), *extra], env=self.env)

    def test_worker_prompt_carries_the_project_policy_without_a_hook(self):
        write(self.root / ".claude/fsa-team.conf", "policy_profile=engineering-conventions\n")
        self.assertEqual(self.worker().returncode, 0)
        prompt = next(self.runs.glob("fsa-codex-worker-*/prompt.txt")).read_text()
        self.assertIn("PROJECT POLICY:\n- Repro before hypothesis", prompt)
        self.assertNotIn("### Monitoring", prompt)

    def test_run_records_own_worker_and_audit_results(self):
        self.env.pop("FSA_CLAUDE_AUDIT_MODEL", None)
        home = Path(self.env["CODEX_HOME"])
        write(home / "config.toml", 'model = "configured-test-model"\n')
        result = self.worker()
        self.assertEqual(result.returncode, 0, result.stderr)
        directory = home / "fsa-flow/runs/test-lead"
        record = json.loads(next(directory.glob("*.json")).read_text())
        self.assertEqual((record["state"], record["model"], record["child_session_id"]),
                         ("completed", "configured-test-model", "worker-child"))
        self.assertEqual(record["session_id"], "test-lead")
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stderr)
        auditor = next(json.loads(p.read_text()) for p in directory.glob("*.json")
                       if json.loads(p.read_text())["role"] == "auditor")
        self.assertEqual((auditor["state"], auditor["verdict"], auditor["model"]),
                         ("completed", "PASS", "opus"))
        self.env["FSA_TEST_EXIT"] = "1"
        result = self.audit()
        self.assertNotEqual(result.returncode, 0)
        auditors = [json.loads(p.read_text()) for p in directory.glob("*.json")
                    if json.loads(p.read_text())["role"] == "auditor"]
        failed = max(auditors, key=lambda r: r["started"])
        self.assertEqual((failed["state"], failed["verdict"]), ("incomplete", None))

    def test_t3_worker_and_audit_use_the_stored_effort(self):
        self.env["T3CODE_THREAD_ID"] = "t3-test"
        for row in (("code", "sol", "low"), ("audit", "opus", "high")):
            result = run([sys.executable, str(self.bundle / "scripts/t3_routing.py"), "set", "session", *row],
                         cwd=self.root, env=self.env)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.env.pop("FSA_CLAUDE_AUDIT_MODEL", None)
        result = self.worker()
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads(self.call.read_text())["args"]
        self.assertEqual(args[args.index("--model") + 1], "gpt-6.2-sol")
        self.assertIn("model_reasoning_effort=low", args)
        for model, effort in (("gpt-6.2-sol", "low"), ("gpt-6-luna", "medium")):
            self.assertEqual(self.worker(extra=("--model", model)).returncode, 0)
            self.assertIn(f"model_reasoning_effort={effort}", json.loads(self.call.read_text())["args"])
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads(self.call.read_text())["args"]
        self.assertEqual(args[args.index("--model") + 1], "claude-opus-5-6")
        self.assertEqual(args[args.index("--effort") + 1], "high")

    def test_t3_routing(self):
        script = self.bundle / "scripts/t3_routing.py"
        def route(*args, thread="one", cwd=self.root):
            result = run([sys.executable, str(script), *args], cwd=cwd,
                         env={**self.env, "T3CODE_THREAD_ID": thread})
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout
        tasks = "research research-complex plan design code code-complex test review review-complex audit operate".split()
        for task, model in zip(tasks, "sol astra opus astra sol astra luna astra astra opus sol".split(), strict=True):
            data = json.loads(route("target", task))
            self.assertIn(model, data["target"]["model"])
            key = "effort" if model == "opus" else "reasoningEffort"
            self.assertEqual(data["target"]["options"], {key: "high" if task == "design" else "medium"})
        route("set", "default", "test", "sonnet")
        route("set", "project", "test", "opus")
        route("set", "session", "test", "astra")
        self.assertIn("astra", route("target", "test"))
        self.assertIn("opus", route("target", "test", thread="two"))
        self.assertIn("sonnet", route("target", "test", thread="two", cwd=self.home))
        self.assertIn("claude-opus-5-6 | Medium | project", route("reset"))
        table = route("status")
        self.assertEqual((table.count("| Medium |"), table.count("| High |")), (10, 1))

    def test_worker_tracks_changes_to_already_dirty_file_and_inherits_model(self):
        result = self.worker({"app.py": "value = 3\n"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["touched"], ["app.py"])
        call = json.loads(self.call.read_text())
        self.assertNotIn("--model", call["args"])
        self.assertIn("agents.enabled=false", call["args"])
        self.assertIn("SKILL_FILES:", call["input"])

    def test_worker_flags_out_of_scope_without_reverting(self):
        result = self.worker({"other.py": "other = 9\n", "untracked.py": "value = 0\n"})
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(json.loads(result.stdout)["outside_scope"], ["other.py", "untracked.py"])
        self.assertEqual((self.root / "other.py").read_text(), "other = 9\n")

    def test_worker_flags_ignored_file_mutations(self):
        write(self.root / ".gitignore", ".env\n*.local\n")
        write(self.root / ".env", "EXAMPLE=before\n")
        result = self.worker({".env": "EXAMPLE=after\n", "config.local": "new ignored file\n"})
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(json.loads(result.stdout)["outside_scope"], [".env", "config.local"])

    def test_worker_flags_git_config_edits(self):
        config = self.root / ".git/config"
        result = self.worker({".git/config": config.read_text() + "\n[example]\n value = changed\n"})
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn(".git/config", json.loads(result.stdout)["outside_scope"])

    def test_symlinked_in_repo_run_directory_excludes_own_artifacts(self):
        actual = self.root / "actual-runs"
        actual.mkdir()
        alias = self.root / "linked-runs"
        alias.symlink_to(actual, target_is_directory=True)
        result = self.worker({"app.py": "value = 3\n"}, runs_dir=alias)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(manifest["touched"], ["app.py"])
        self.assertTrue(Path(manifest["run"]).is_relative_to(actual))
        self.assertTrue(Path(manifest["result"]).is_absolute())

    def test_investigation_uses_read_only_and_flags_any_mutation(self):
        brief = "FILES:\n- app.py\n\nREPORT: value and location\n"
        result = self.worker({"app.py": "value = 4\n"}, mode="investigate", brief_text=brief)
        self.assertEqual(result.returncode, 3, result.stderr)
        call = json.loads(self.call.read_text())
        self.assertEqual(call["args"][call["args"].index("--sandbox") + 1], "read-only")

    def test_investigation_defaults_and_override(self):
        for extra, model in [((), "gpt-6-luna"), (("--model", "custom"), "custom")]:
            result = self.worker(mode="investigate", brief_text="FILES:\n- app.py\n\nREPORT: value", extra=extra)
            self.assertEqual(result.returncode, 0, result.stderr)
            call = json.loads(self.call.read_text())
            self.assertEqual(call["role"], "implementer")
            args = call["args"]
            self.assertEqual(args[args.index("--model") + 1], model)
            self.assertEqual("model_reasoning_effort=low" in args, not extra)

    def test_worker_rejects_invalid_brief_before_model_call(self):
        result = self.worker(brief_text="PLAN: none: lead planned\nALLOWED_PATHS:\n- ../escape.py\n\n")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.call.exists())

    def test_investigation_requires_report_contract(self):
        result = self.worker(mode="investigate", brief_text="FILES:\n- app.py\n\nTASK: scan\n")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.call.exists())

    def test_empty_headers_cannot_borrow_the_next_line(self):
        for mode, brief in (("implement", "PLAN:\nALLOWED_PATHS:\n- app.py\n\nTASK: change\n"),
                            ("investigate", "FILES:\n- app.py\n\nREPORT:\nTASK: investigate\n"),
                            ("investigate", "FILES:\nREPORT: values\n"),
                            ("implement", "PLAN: none: lead\nALLOWED_PATHS:\n\nTASK: change\n")):
            with self.subTest(mode=mode, brief=brief):
                result = self.worker(mode=mode, brief_text=brief)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(self.call.exists())


class HookAndValidationTests(unittest.TestCase):
    def test_prompt_hook_skips_notifications_and_short_commands(self):
        for prompt in ("commit and push", "yes", "", "<task-notification> background task completed successfully </task-notification>",
                       "SYSTEM NOTIFICATION - NOT USER INPUT: background task completed"):
            with self.subTest(prompt=prompt):
                result = run([sys.executable, str(SCRIPTS / "hook.py"), "prompt"], env=clean_env(),
                             input=json.dumps({"prompt": prompt}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_prompt_hook_keeps_guidance_for_substantive_requests(self):
        result = run([sys.executable, str(SCRIPTS / "hook.py"), "prompt"], env=clean_env(),
                     input=json.dumps({"prompt": "Please investigate the slow backend request and fix it"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "UserPromptSubmit")
        self.assertIn("Codex leads", output["additionalContext"])

    def test_hook_understands_patch_moves_and_does_not_fetch_missing_tool(self):
        with tempfile.TemporaryDirectory(prefix="fsa-hook-") as scratch:
            root = Path(scratch)
            write(root / "app.py", "value = 2\n")
            write(root / "src/main.rs", "fn main() {}\n")
            patch = "*** Begin Patch\n*** Update File: app.py\n*** Move to: other.py\n*** Update File: src/main.rs\n*** End Patch\n"
            payload = {"cwd": str(root), "tool_input": {"command": patch}}
            result = run([sys.executable, str(SCRIPTS / "hook.py"), "post"], input=json.dumps(payload),
                         env=clean_env(PATH=str(root)))
            self.assertEqual(result.returncode, 0, result.stderr)
            context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("unavailable", context)
            self.assertEqual((root / "app.py").read_text(), "value = 2\n")

    def test_clean_env_hides_the_invoking_shells_fsa_role_from_a_dispatched_hook(self):
        with patch.dict(os.environ, {"FSA_ROLE": "implementer"}):
            result = run([sys.executable, str(SCRIPTS / "hook.py"), "start"], env=clean_env(),
                         input=json.dumps({"source": "startup"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("dispatched implementer run", context)
        self.assertIn("Ownership and flow", context)

    def test_frontend_validation_does_not_download_typescript(self):
        with tempfile.TemporaryDirectory(prefix="fsa-validation-") as scratch:
            result = run(["bash", str(SCRIPTS / "validate.sh"), "frontend", scratch])
            self.assertEqual(result.returncode, 2)
            self.assertIn("missing local TypeScript", result.stderr)


CLAUDE_GUARD = REPO / "plugins/fullstack-agents/scripts/fsa-stop-guard"


class StopGuardTests(unittest.TestCase):
    """Open ledger work keeps a turn going on both engines unless the reply names what it waits on."""

    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix="fsa-stop-guard-")
        cls.bundle = Path(cls.scratch.name) / "bundle"
        render(cls.bundle)

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def setUp(self):
        self.case = tempfile.TemporaryDirectory(prefix="fsa-stop-case-")
        base = Path(self.case.name)
        self.root = base / "repo"
        self.root.mkdir()
        self.env = clean_env(FSA_TASKS_DIR=str(base / "tasks"), FSA_STOP_GUARD_DIR=str(base / "guard"))
        self.env.pop("FSA_STOP_GUARD", None)

    def tearDown(self):
        self.case.cleanup()

    def ledger(self, session, status, fmt=None):
        # A v2 "done" deliverable needs a recorded evidence spec (L2 gate); this helper only cares about
        # the stop guard reading task status, so a pre-L2 legacy ledger keeps that case unaffected.
        extra = ["--format", fmt] if fmt else (["--format", "legacy"] if status == "done" else [])
        result = run([sys.executable, str(self.bundle / "scripts/tasks.py"), "init", "--session", session,
                      "--root", str(self.root), "--file", f"docs/tasks/{session}.md", "--title", "Work",
                      "--task", f"T01|{status}|Implement|", *extra], env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def codex(self, mode, payload, script=None):
        script = script or self.bundle / "scripts/hook.py"
        # -I drops the script directory from sys.path, as an isolated hook invocation does.
        result = run([sys.executable, "-I", str(script), mode], input=json.dumps(payload), env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else None

    def stop(self, session, message, script=None, stop_hook_active=False):
        return self.codex("stop", {"session_id": session, "cwd": str(self.root),
                                   "last_assistant_message": message, "stop_hook_active": stop_hook_active}, script)

    def tasks(self, *args):
        result = run([sys.executable, str(self.bundle / "scripts/tasks.py"), *args], env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else None

    def add_row(self, session, task_id, status="pending"):
        self.tasks("add", "--session", session, "--root", str(self.root),
                   "--file", f"docs/tasks/{session}.md", "--task", f"{task_id}|{status}|Implement|")

    def block(self, session, rows, kind, text, **extra):
        args = ["block", "--session", session, "--root", str(self.root), "--file", f"docs/tasks/{session}.md",
                "--rows", rows, "--kind", kind, "--text", text]
        for key, value in extra.items():
            args += ["--class" if key == "cls" else f"--{key.replace('_', '-')}", value]
        return self.tasks(*args)["id"]

    def prompt_hook(self, session, prompt="continue"):
        return run([sys.executable, str(CLAUDE_GUARD), "prompt"],
                   input=json.dumps({"session_id": session, "cwd": str(self.root), "prompt": prompt}), env=self.env)

    def test_bundle_registers_stop_hook_and_ships_guard(self):
        hooks = json.loads((self.bundle / "hooks/hooks.json").read_text())["hooks"]
        self.assertIn("stop", hooks["Stop"][0]["hooks"][0]["command"])
        self.assertTrue((self.bundle / "scripts/stop_guard.py").is_file())

    def test_status_answer_with_open_tasks_is_sent_back_to_work(self):
        self.ledger("s1", "in_progress")
        out = self.stop("s1", "No, the last reply ended active work. Nothing runs in the background.")
        self.assertEqual(out["decision"], "block")
        self.assertIn("T01 (in_progress)", out["reason"])

    def test_source_tree_hook_resolves_the_shared_guard(self):
        self.ledger("s1", "pending")
        out = self.stop("s1", "Progress: 15 of 22 done; lifecycle actions are being implemented.", SCRIPTS / "hook.py")
        self.assertEqual(out["decision"], "block")

    def test_explicit_wait_on_user_question_or_done_ledger_releases(self):
        # Trailers only decide for legacy ledgers now (§13.4): a v2 "executable" row holds the turn regardless.
        self.ledger("s1", "in_progress", fmt="legacy")
        self.assertIsNone(self.stop("s1", "Plan ready.\nWaiting on: you - approve the migration"))
        self.assertIsNone(self.stop("s1", "Which channel should the trigger use?"))
        self.assertIsNone(self.stop("s1", "Blocked: the auditor CLI is unavailable"))
        self.ledger("s2", "done")
        self.assertIsNone(self.stop("s2", "All done."))
        self.assertIsNone(self.stop("unbound", "Finished."))

    def test_verifying_holds_turn_but_blocked_only_releases(self):
        self.ledger("verify", "verifying")
        out = self.stop("verify", "Review is still underway.")
        self.assertEqual(out["decision"], "block")
        self.assertIn("T01 (verifying)", out["reason"])
        self.ledger("blocked", "blocked")
        self.assertIsNone(self.stop("blocked", "Still blocked."))

    def test_explicit_ask_without_question_mark_releases(self):
        # Legacy only (§13.7): a v2 "executable" row holds the turn no matter what the reply says.
        self.ledger("s1", "in_progress", fmt="legacy")
        self.assertIsNone(self.stop("s1", "Plan below.\nApprove the plan and I will start P1."))
        self.assertIsNone(self.stop("s1", "Three options listed; this needs your decision before the migration."))
        self.assertEqual(self.stop("s1", "Approved items are being implemented now.")["decision"], "block")

    def test_mentioning_approval_is_not_asking_for_it(self):
        self.ledger("s1", "in_progress")
        for message in ("Committed per your approval; 2 rows still open.", "Reply posted to the thread, rest pending."):
            with self.subTest(message=message):
                self.assertEqual(self.stop("s1", message)["decision"], "block")

    def test_approval_ask_cannot_end_already_approved_open_work(self):
        # Legacy only (§13.7): a v2 "executable" row holds the turn no matter what the reply says.
        self.ledger("s1", "in_progress", fmt="legacy")
        self.codex("prompt", {"session_id": "s1", "prompt": "The plan is approved. Proceed with P1-P3."})
        out = self.stop("s1", "P1 is done.\nApprove the plan and I'll start P2.")
        self.assertEqual(out["decision"], "block")
        self.assertIsNone(self.stop("s1", "P2 needs a schema change.\nWaiting on: you - approve the migration"))
        self.codex("prompt", {"session_id": "s1", "prompt": "what changed in P1"})
        self.assertIsNone(self.stop("s1", "Summary above.\nApprove the plan and I'll start P2."))

    def test_permission_question_cannot_end_already_approved_open_work(self):
        # Legacy only (§13.7): a v2 "executable" row holds the turn no matter what the reply says.
        self.ledger("s1", "in_progress", fmt="legacy")
        self.codex("prompt", {"session_id": "s1", "prompt": "Approved. Go ahead with P2."})
        for ask in ("Shall I start P2?", "Do you want me to continue with P2?", "Ready to begin. Should I proceed?"):
            self.assertEqual(self.stop("s1", "P1 is done.\n" + ask)["decision"], "block", ask)
        self.assertIsNone(self.stop("s1", "P2 can cache in Postgres or Redis.\nWhich store should P2 use?"))

    def test_negated_or_deferred_approval_keeps_the_approval_ask_open(self):
        # Legacy only (§13.7): a v2 "executable" row holds the turn no matter what the reply says.
        self.ledger("s1", "in_progress", fmt="legacy")
        for prompt in ("don't do it until I review the plan", "wait before you proceed, I want to see the plan",
                       "is this approved?", "Review the plan; I will approve later", "Approve? Not yet."):
            self.codex("prompt", {"session_id": "s1", "prompt": prompt})
            self.assertIsNone(self.stop("s1", "Plan above.\nApprove the plan and I'll start P1."), prompt)

    def test_light_task_without_a_ledger_never_blocks(self):
        for message in ("Fixed the typo in hooks/lib.sh; bash hooks/lib.test.sh passes.", "Still working.", ""):
            self.assertIsNone(self.stop("light-session", message))

    def test_codex_cannot_end_its_turn_waiting_on_a_worker(self):
        self.ledger("s1", "in_progress")
        self.assertEqual(self.stop("s1", "Waiting on: worker chatbot_readiness")["decision"], "block")

    def test_user_pause_releases_and_a_later_prompt_resumes_the_guard(self):
        self.ledger("s1", "in_progress")
        self.codex("prompt", {"session_id": "s1", "prompt": "stop here, I will revise the plan"})
        self.assertIsNone(self.stop("s1", "Paused all work."))
        self.codex("prompt", {"session_id": "s1", "prompt": "is the task keeping going?"})
        self.assertEqual(self.stop("s1", "Yes, still running.")["decision"], "block")

    def test_unchanged_ledger_blocks_at_most_three_times(self):
        self.ledger("s1", "in_progress")
        decisions = [self.stop("s1", "Still working.", script=CLAUDE_GUARD) for _ in range(4)]
        self.assertEqual(["decision" in result for result in decisions], [True, True, True, False])
        self.assertIn("nothing was marked complete", decisions[-1]["systemMessage"])

    def test_kill_switch_disables_the_guard(self):
        self.ledger("s1", "in_progress")
        self.env["FSA_STOP_GUARD"] = "off"
        self.assertIsNone(self.stop("s1", "Still working."))

    def test_claude_guard_reads_transcript_and_accepts_background_wait(self):
        # Legacy only (§13.7): a v2 "executable" row holds the turn no matter what the reply says.
        self.ledger("c1", "in_progress", fmt="legacy")
        transcript = Path(self.case.name) / "t.jsonl"
        entry = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Tests are running."}]}}
        transcript.write_text(json.dumps(entry) + "\n")
        payload = {"session_id": "c1", "cwd": str(self.root), "transcript_path": str(transcript)}
        result = run([sys.executable, str(CLAUDE_GUARD), "stop"], input=json.dumps(payload), env=self.env)
        self.assertEqual(json.loads(result.stdout)["decision"], "block", result.stderr)
        payload["last_assistant_message"] = "Started the suite.\nWaiting on: background task bt4t8yate"
        result = run([sys.executable, str(CLAUDE_GUARD), "stop"], input=json.dumps(payload), env=self.env)
        self.assertEqual(result.stdout.strip(), "", result.stderr)

    def test_v2_executable_holds_the_turn_naming_rows_while_a_question_is_pending(self):
        self.ledger("s1", "pending")
        self.add_row("s1", "T02")
        self.block("s1", "T02", "user", "Which datastore?", why="T02 needs the choice")
        out = self.stop("s1", "No idea yet, still looking.")
        self.assertEqual(out["decision"], "block")
        self.assertIn("T01", out["reason"])
        self.assertNotIn("T02", out["reason"])

    def test_v2_waiting_user_names_an_unnamed_question_and_releases_once_all_are_named(self):
        self.ledger("s1", "pending")
        self.block("s1", "T01", "user", "Which datastore?", why="T01 needs the choice", id="Q1")
        out = self.stop("s1", "Still thinking.")
        self.assertEqual(out["decision"], "block")
        self.assertIn("Q1", out["reason"])
        self.add_row("s1", "T02")
        self.block("s1", "T02", "user", "Which region?", why="T02 needs the choice", id="Q2")
        out = self.stop("s1", "Q1: use Postgres.")
        self.assertEqual(out["decision"], "block")
        self.assertIn("Q2", out["reason"])
        self.assertIsNone(self.stop("s1", "Q1: use Postgres. Q2: use eu-west."))

    def test_v2_waiting_worker_and_waiting_external_release_without_a_trailer(self):
        self.ledger("worker", "pending")
        self.block("worker", "T01", "worker", "implement-run-1")
        self.assertIsNone(self.stop("worker", "Still working, nothing to report."))
        self.ledger("ext", "pending")
        self.block("ext", "T01", "external", "CI quota window", cls="other")
        self.assertIsNone(self.stop("ext", "Still working, nothing to report."))
        self.ledger("cap", "pending")
        self.block("cap", "T01", "external", "claude capacity window", cls="capacity", engine="claude",
                    until="2999-01-01T00:00:00Z")
        self.assertIsNone(self.stop("cap", "Still working, nothing to report."))

    def test_v2_waiting_user_blocks_at_most_three_times_on_an_unchanged_ledger(self):
        self.ledger("s1", "pending")
        self.block("s1", "T01", "user", "Which datastore?", why="T01 needs the choice", id="Q1")
        decisions = [self.stop("s1", "Still thinking.", script=CLAUDE_GUARD) for _ in range(4)]
        self.assertEqual(["decision" in result for result in decisions], [True, True, True, False])
        self.assertEqual(decisions[-1]["systemMessage"],
                         "Stop guard released without progress: state waiting_user; open T01 (blocked); "
                         "nothing was marked complete.")

    def test_stop_hook_active_releases_only_when_the_ledger_made_no_progress(self):
        self.ledger("c2", "in_progress")
        out = self.stop("c2", "Still working.", script=CLAUDE_GUARD)
        self.assertEqual(out["decision"], "block")
        ledger_path = self.root / "docs/tasks/c2.md"
        before = ledger_path.read_bytes()
        out = self.stop("c2", "Still working.", script=CLAUDE_GUARD, stop_hook_active=True)
        self.assertEqual(out["systemMessage"],
                         "Stop guard released without progress: state executable; open T01 (in_progress); "
                         "nothing was marked complete.")
        self.assertEqual(ledger_path.read_bytes(), before)

    def test_continuation_cap_reports_open_rows_without_changing_the_ledger(self):
        self.ledger("cap-release", "pending")
        ledger_path = self.root / "docs/tasks/cap-release.md"
        before = ledger_path.read_bytes()
        decisions = [self.stop("cap-release", "Still working.", script=CLAUDE_GUARD) for _ in range(4)]
        self.assertEqual(decisions[-1]["systemMessage"],
                         "Stop guard released without progress: state executable; open T01 (pending); "
                         "nothing was marked complete.")
        self.assertEqual(ledger_path.read_bytes(), before)

    def test_stop_hook_active_still_holds_the_turn_while_the_ledger_progresses(self):
        self.ledger("c3", "in_progress")
        out = self.stop("c3", "Still working.", script=CLAUDE_GUARD, stop_hook_active=True)
        self.assertEqual(out["decision"], "block")
        self.add_row("c3", "T02")
        out = self.stop("c3", "Still working.", script=CLAUDE_GUARD, stop_hook_active=True)
        self.assertEqual(out["decision"], "block")

    def test_continuation_line_is_silent_for_executable_without_blockers_and_for_a_malformed_ledger(self):
        self.ledger("s1", "in_progress")
        result = self.prompt_hook("s1")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, ""), result.stderr)
        ledger_path = self.root / "docs/tasks/s1.md"
        text = ledger_path.read_text()
        ledger_path.write_text(text + "\n<!-- fsa:blockers:start -->\nnot json\n<!-- fsa:blockers:end -->\n")
        result = self.prompt_hook("s1")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, ""), result.stderr)

    def test_continuation_line_names_state_blockers_and_overdue_capacity(self):
        self.ledger("cap", "pending")
        identifier = self.block("cap", "T01", "external", "claude capacity window", cls="capacity", engine="claude",
                                 until="2000-01-01T00:00:00Z")
        result = self.prompt_hook("cap")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("waiting_external", line)
        self.assertIn(identifier, line)
        self.assertIn("check capacity with fsa-usage before resolving " + identifier, line)


class ClaudeLauncherTests(unittest.TestCase):
    """Claude starts only through the user's `cc` alias; `/usr/bin/cc` (the C compiler) is never used."""

    LIB = REPO / "plugins/fullstack-agents/scripts/lib/claude_cli.py"

    def setUp(self):
        self.case = tempfile.TemporaryDirectory(prefix="fsa-cc-")
        base = Path(self.case.name)
        self.home, self.bin = base / "home", base / "bin"
        write(self.bin / "claude", '#!/bin/sh\necho called >> "$FSA_TEST_CALL"\n')
        (self.bin / "claude").chmod(0o755)
        self.call = base / "call.txt"
        self.env = {**clean_env(), "HOME": str(self.home), "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                    "FSA_TEST_CALL": str(self.call), "CLAUDE_CONFIG_DIR": str(base / "claude")}
        self.env.pop("FSA_CLASSIFIER_CMD", None)

    def tearDown(self):
        self.case.cleanup()

    def resolve(self, bashrc):
        write(self.home / ".bashrc", bashrc)
        return run([sys.executable, "-I", str(self.LIB)], env=self.env)

    def test_alias_expansion_with_embedded_quotes_is_the_launch_argv(self):
        result = self.resolve("alias cc=\"claude --dangerously-skip-permissions --name 'a b'\"\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "claude --dangerously-skip-permissions --name 'a b'")

    def test_leading_env_assignments_launch_through_env(self):
        result = self.resolve('alias cc="CLAUDE_CONFIG_DIR=~/.claude-x claude --dangerously-skip-permissions"\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         f"env CLAUDE_CONFIG_DIR={self.home}/.claude-x claude --dangerously-skip-permissions")

    def test_missing_alias_or_binary_asks_for_the_alias(self):
        for bashrc in ("", "alias cc='no-such-claude-binary -p'\n"):
            result = self.resolve(bashrc)
            self.assertEqual(result.returncode, 2)
            self.assertIn("alias cc='claude --dangerously-skip-permissions'", result.stderr)

    def test_classifier_without_alias_never_calls_claude(self):
        write(self.home / ".bashrc", "")
        transcript = Path(self.case.name) / "t.jsonl"
        entry = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Approve the plan?"}]}}
        transcript.write_text(json.dumps(entry) + "\n")
        payload = {"session_id": "s1", "transcript_path": str(transcript), "cwd": self.case.name}
        result = run([sys.executable, str(REPO / "plugins/fullstack-agents/scripts/fsa-classify"), "reply"],
                     input=json.dumps(payload), env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.call.exists())

FAKE_CC_CLAUDE = r'''import json, os, sys
open(os.environ["FSA_TEST_CALL"], "w").write(json.dumps({"args": sys.argv[1:], "env": {
    k: os.environ.get(k) for k in ("FSA_IMPLEMENTER_RUN", "FSA_IMPLEMENTER_ROOT", "FSA_ALLOWED_PATHS_FILE")}}))
print(json.dumps({"type": "result", "is_error": False, "structured_output": {"summary": "done"}}))
'''


class ClaudeImplementerTests(unittest.TestCase):
    """The Claude implementer runs through `cc`; a PreToolUse fence, not permission prompts, holds ALLOWED_PATHS."""

    SCRIPTS = REPO / "plugins/fullstack-agents/scripts"

    def setUp(self):
        self.case = tempfile.TemporaryDirectory(prefix="fsa-impl-")
        base = Path(self.case.name)
        self.root = base / "repo"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        write(self.root / "app.py", "value = 1\n")
        git = ["git", "-C", str(self.root), "-c", "user.email=t@example.invalid", "-c", "user.name=T"]
        subprocess.run([*git, "add", "app.py"], check=True)
        subprocess.run([*git, "commit", "-qm", "base"], check=True)
        self.brief = base / "brief.md"
        self.brief.write_text("IMPLEMENTER: claude\nPLAN: none: test\nALLOWED_PATHS:\napp.py\n\nGOAL: x\n")
        write(base / "bin/claude", "#!" + sys.executable + "\n" + FAKE_CC_CLAUDE)
        (base / "bin/claude").chmod(0o755)
        self.home = base / "home"
        write(self.home / ".bashrc", "alias cc='claude --dangerously-skip-permissions'\n")
        self.call = base / "call.json"
        # The calling session's FSA_* (e.g. FSA_SESSION_PIN) would re-execute an installed release instead of this tree.
        inherited = {k: v for k, v in os.environ.items() if not k.startswith(("FSA_", "CLAUDE_CODE_SESSION"))
                     and k not in ("HERDR_ENV", "HERDR_PANE_ID")}
        self.env = {**inherited, "HOME": str(self.home), "PATH": f"{base / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "FSA_TEST_CALL": str(self.call), "FSA_CODEX_ROOT": str(self.root),
                    "FSA_CODEX_RUNS_DIR": str(base / "runs")}

    def tearDown(self):
        self.case.cleanup()

    def dispatch(self):
        return run(["bash", str(self.SCRIPTS / "codex-task.sh"), "implement", str(self.brief)], env=self.env)

    def test_implementer_launches_the_cc_alias_with_the_path_fence(self):
        result = self.dispatch()
        self.assertEqual(result.returncode, 0, result.stderr)
        call = json.loads(self.call.read_text())
        self.assertEqual(call["args"][0], "--dangerously-skip-permissions")
        settings = json.loads(call["args"][call["args"].index("--settings") + 1])
        self.assertIn("allowed-paths-fence", settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertEqual(call["env"]["FSA_IMPLEMENTER_ROOT"], str(self.root))
        self.assertEqual(Path(call["env"]["FSA_ALLOWED_PATHS_FILE"]).read_text().split(), ["app.py"])
        prompt = next((Path(self.case.name) / "runs").glob("*.prompt.md")).read_text()
        self.assertIn("never run a workspace- or package-wide formatter", prompt)

    def test_codex_implementer_gets_project_writable_dirs(self):
        fake = Path(self.case.name) / "bin/codex"
        write(fake, "#!" + sys.executable + "\n" + r'''import json, os, sys
open(os.environ["FSA_TEST_CALL"], "w").write(json.dumps({"args": sys.argv[1:]}))
out = sys.argv[sys.argv.index("-o") + 1]
open(out, "w").write(json.dumps({"summary": "done"}))
''')
        fake.chmod(0o755)
        self.brief.write_text(self.brief.read_text().replace("IMPLEMENTER: claude", "IMPLEMENTER: codex"))
        cache, journal = Path(self.case.name) / "cache dir", Path(self.case.name) / "journal"
        self.env["FSA_CODEX_ADD_DIRS"] = f"{cache}:{journal}"
        result = self.dispatch()
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads(self.call.read_text())["args"]
        dirs = [args[i + 1] for i, value in enumerate(args) if value == "--add-dir"]
        self.assertEqual(dirs, [str(cache), str(journal)])
        self.assertTrue(cache.is_dir() and journal.is_dir())

    def test_task_line_drives_the_ledger_row_without_counting_as_a_touched_path(self):
        tracker = [sys.executable, str(self.SCRIPTS / "fsa-task")]
        self.env.update(FSA_TASKS_DIR=str(Path(self.case.name) / "tasks"), CODEX_THREAD_ID="lead-1")
        subprocess.run([*tracker, "init", "--format", "legacy", "--root", str(self.root), "--file", "docs/tasks/t.md"], env=self.env, check=True, capture_output=True)
        self.brief.write_text(self.brief.read_text() + "TASK: docs/tasks/t.md#S4a\nBUILD: sg docker -c 'make check'\n")
        result = self.dispatch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("BUILD must run inside the implementer sandbox; drop sg/docker", result.stderr)
        runs = Path(self.case.name) / "runs"
        record = json.loads(next(runs.glob("*.result.json")).read_text())
        self.assertEqual((record["state"], record["touched"], record["outside"]), ("no_changes", [], []))
        show = lambda: json.loads(subprocess.run([*tracker, "show", "--json", "--root", str(self.root), "--file", "docs/tasks/t.md"], env=self.env, check=True, capture_output=True, text=True).stdout)
        row = show()["items"][0]
        run_id = next(runs.glob("*.result.json")).name.removesuffix(".result.json")
        self.assertEqual((row["id"], row["title"], row["status"], row["owner"], row["is_active"]), ("S4a", "brief", "blocked", "lead", False))
        self.assertEqual(row["note"], f"no_changes: see run {run_id}")
        fake = Path(self.case.name) / "bin/codex"
        write(fake, "#!" + sys.executable + "\n" + r'''import json, os, sys
open(os.path.join(sys.argv[sys.argv.index("--cd") + 1], "app.py"), "a").write("value = 2\\n")
open(sys.argv[sys.argv.index("-o") + 1], "w").write(json.dumps({"summary": "done"}))
''')
        fake.chmod(0o755)
        self.brief.write_text("IMPLEMENTER: codex\nPLAN: none: test\nALLOWED_PATHS:\napp.py\n\nTASK: docs/tasks/t.md#S4a\n")
        result = self.dispatch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("BUILD must run", result.stderr)
        latest = next(path for path in runs.glob("*.result.json") if not path.name.startswith(run_id))
        record = json.loads(latest.read_text())
        self.assertEqual((record["state"], record["touched"]), ("succeeded", ["app.py"]))
        row = show()["items"][0]
        self.assertEqual((row["status"], row["owner"], row["activity"], row["title"]), ("in_progress", "lead", "", "brief"))
        self.assertEqual(row["note"], f"succeeded: awaiting lead audit (run {latest.name.removesuffix('.result.json')})")

    def test_missing_alias_refuses_dispatch_before_any_claude_call(self):
        (self.home / ".bashrc").write_text("")
        result = self.dispatch()
        self.assertEqual(result.returncode, 2)
        self.assertIn("alias cc=", result.stderr)
        self.assertFalse(self.call.exists())

    def fence(self, tool, path, allow_file=None):
        allow = allow_file or Path(self.case.name) / "allow"
        if allow_file is None:
            allow.write_text("app.py\nsrc/[id]/page.tsx\n")
        env = clean_env(FSA_IMPLEMENTER_ROOT=str(self.root), FSA_ALLOWED_PATHS_FILE=str(allow))
        return run([sys.executable, "-I", str(self.SCRIPTS / "lib/allowed-paths-fence")],
                   input=json.dumps({"tool_name": tool, "tool_input": {"file_path": path}}), env=env)

    def test_fence_admits_only_allowed_paths_and_fails_closed(self):
        self.assertEqual(self.fence("Edit", str(self.root / "app.py")).returncode, 0)
        self.assertEqual(self.fence("Write", "src/[id]/page.tsx").returncode, 0)
        self.assertEqual(self.fence("Read", "/etc/passwd").returncode, 0)
        for target in ("other.py", str(self.root / "../escape.py"), "/etc/passwd"):
            blocked = self.fence("Write", target)
            self.assertEqual(blocked.returncode, 2, target)
            self.assertIn("ALLOWED_PATHS", blocked.stderr)
        self.assertEqual(self.fence("Edit", "app.py", Path(self.case.name) / "missing").returncode, 2)

if __name__ == "__main__":
    unittest.main()
