"""A delegated worker may edit the protected paths its parent's brief lists; everyone else stays refused. Runs the real hooks."""
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents/hooks"
TABLES = ("CREATE TABLE orchestration_v2_projection_threads (thread_id, payload_json, created_at, deleted_at)",
          "CREATE TABLE orchestration_v2_projection_messages (message_id, thread_id, role, payload_json, created_at)")
TARGET = "services/pbx/phone/commands.rs"
# The shape of the brief whose worker was refused on 2027-01-02.
BRIEF = f"""Act as the implementation sub-agent for this task.

ALLOWED_PATHS:
- services/pbx/phone.rs
- {TARGET} (new)
- `services/media/`

Forbidden: services/pbx/other.rs"""
REVIEW = f"Review {TARGET}. Read only.\n\nFILES:\n- {TARGET}"


class EditAssignment(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.checkout("repo")
        self.t3 = self.root / "t3"
        (self.t3 / "userdata").mkdir(parents=True)
        self.base(*((statement, ()) for statement in TABLES))
        self.thread("lead")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("FSA_", "KC_", "T3CODE_", "CLAUDE"))}
        self.env.update(HOME=str(self.root / "home"), T3CODE_HOME=str(self.t3))

    def checkout(self, name):
        repo = self.root / name
        (repo / ".claude").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / ".claude/fsa-team.conf").write_text("carve_outs=services/*\n")
        return repo

    def base(self, *statements):
        db = sqlite3.connect(self.t3 / "userdata/statev2.sqlite")
        with db:
            for sql, values in statements:
                db.execute(sql, values)
        db.close()

    def thread(self, name, parent=None, relationship="subagent"):
        lineage = {"rootThreadId": "lead", **({"parentThreadId": parent, "relationshipToParent": relationship} if parent else {})}
        self.base(("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, '', NULL)", (name, json.dumps({"lineage": lineage}))))

    def message(self, thread, text, sender="lead", by="agent", at="1"):
        payload = {"text": text, "createdBy": by, **({"senderThreadId": sender} if sender else {})}
        self.base(("INSERT INTO orchestration_v2_projection_messages VALUES (?, ?, 'user', ?, ?)", (at, thread, json.dumps(payload), at)))

    def native(self, text, agent="a1", depth=1):
        """The hook fields of an in-process subagent that was given `text`."""
        folder = self.root / "project/session/subagents"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"agent-{agent}.jsonl").write_text(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
        (folder / f"agent-{agent}.meta.json").write_text(json.dumps({"agentType": "general-purpose", "spawnDepth": depth}))
        return {"agent_id": agent, "transcript_path": str(self.root / "project/session.jsonl")}

    def hook(self, name, tool_input, thread, fields, cwd):
        env = {**self.env, **({"T3CODE_THREAD_ID": thread} if thread else {})}
        call = {"session_id": "s", "cwd": str(cwd or self.repo), "tool_input": tool_input, **(fields or {})}
        done = subprocess.run(["bash", str(HOOKS / name)], input=json.dumps(call), env=env, cwd=self.repo, text=True, capture_output=True)
        self.assertIn(done.returncode, (0, 2), done.stderr)
        self.refusal = done.stderr
        return done.returncode == 0

    def edits(self, path=TARGET, thread=None, fields=None, cwd=None):
        """Whether both ways of writing `path` are allowed; they must agree."""
        target = str(self.repo / path)
        answer = self.hook("edit-budget-gate", {"file_path": target}, thread, fields, cwd)
        shell = self.hook("command-guard", {"command": f"echo x > '{target}'"}, thread, fields, self.repo)
        if cwd is None:
            self.assertEqual(answer, shell, self.refusal)
        return answer

    def test_t3_worker_edits_its_assigned_paths(self):
        self.thread("child", "lead")
        self.message("child", BRIEF)
        for path in (TARGET, "services/pbx/phone.rs", "services/media/deep/new.rs", "src/plain.rs"):
            self.assertTrue(self.edits(path, "child"), path)

    def test_native_subagent_edits_its_assigned_paths(self):
        for text in (BRIEF, [{"type": "text", "text": BRIEF}], BRIEF.replace("- services", f"- {self.repo}/services")):
            self.assertTrue(self.edits(fields=self.native(text)))
            self.assertTrue(self.edits(thread="lead", fields=self.native(text)))

    def test_unassigned_path_stays_refused(self):
        self.thread("child", "lead")
        self.message("child", BRIEF)
        (self.repo / "services/media").mkdir(parents=True)
        (self.repo / "services/media/link.rs").symlink_to("../pbx/other.rs")
        for path in ("services/pbx/other.rs", "services/pbx/phone.rs.bak", "services/media/../pbx/other.rs", "services/media/link.rs"):
            self.assertFalse(self.edits(path, "child"), path)
            self.assertFalse(self.edits(path, fields=self.native(BRIEF)), path)
        self.assertIn("ALLOWED_PATHS", self.refusal)

    def test_lead_stays_refused(self):
        self.message("lead", BRIEF, sender=None, by="user")
        self.message("lead", BRIEF, sender="lead", at="2")
        self.assertFalse(self.edits())
        self.assertFalse(self.edits(thread="lead"))
        self.thread("fork", "lead", "fork")
        self.message("fork", BRIEF)
        self.assertFalse(self.edits(thread="fork"))

    def test_reviewer_without_assignment_stays_refused(self):
        self.thread("child", "lead")
        self.message("child", REVIEW)
        self.assertFalse(self.edits(thread="child"))
        self.assertFalse(self.edits(fields=self.native(REVIEW)))

    def test_worker_cannot_pass_on_what_it_was_not_given(self):
        self.thread("reviewer", "lead")
        self.message("reviewer", REVIEW)
        self.assertFalse(self.edits(thread="reviewer", fields=self.native(BRIEF)))
        self.thread("nested", "reviewer")
        self.message("nested", BRIEF, sender="reviewer")
        self.assertFalse(self.edits(thread="nested"))
        self.assertFalse(self.edits(fields=self.native(BRIEF, depth=2)))

    def test_only_the_parent_assigns_and_its_latest_list_counts(self):
        self.thread("child", "lead")
        self.message("child", BRIEF, sender="peer")
        self.message("child", BRIEF, sender="child", at="2")
        self.message("child", BRIEF, sender=None, at="3")
        self.assertFalse(self.edits(thread="child"))
        self.message("child", BRIEF, at="4")
        self.message("child", "Keep going.", at="5")
        self.assertTrue(self.edits(thread="child"))
        self.message("child", "ALLOWED_PATHS:\n- services/pbx/phone.rs", at="6")
        self.assertFalse(self.edits(thread="child"))

    def test_relative_paths_belong_to_the_workers_own_checkout(self):
        other, fields = self.checkout("other"), self.native(BRIEF)
        self.assertFalse(self.edits(fields=fields, cwd=other))
        self.assertTrue(self.edits(fields=self.native(f"ALLOWED_PATHS: {self.repo}/{TARGET}"), cwd=other))

    def test_whole_repository_is_no_assignment(self):
        for entry in ("./", ".", "/", "*", "services/*", f"{self.repo}/", "../", "none"):
            self.assertFalse(self.edits(fields=self.native(f"ALLOWED_PATHS:\n- {entry}")), entry)

    def test_unreadable_evidence_stays_refused(self):
        fields = self.native(BRIEF)
        self.assertFalse(self.edits(fields={**fields, "agent_id": "unknown"}))
        self.assertFalse(self.edits(fields={**fields, "agent_id": "../subagents/agent-a1"}))
        self.thread("child", "lead")
        self.message("child", BRIEF)
        self.assertFalse(self.edits(thread="unknown", fields=fields))
        (self.t3 / "userdata/statev2.sqlite").write_text("damaged")
        self.assertFalse(self.edits(thread="child"))
        (self.t3 / "userdata/statev2.sqlite").unlink()
        self.assertFalse(self.edits(thread="child"))


if __name__ == "__main__":
    unittest.main()
