"""/api/agent-config: read and save the CTO default and a session's agent settings over real HTTP."""
import http.client
import http.server
import importlib.util
import json
import os
import tempfile
import threading
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
_loader = SourceFileLoader("fsa_dashboard", str(REPO / "plugins/fullstack-agents/scripts/fsa-dashboard"))
dash = importlib.util.module_from_spec(importlib.util.spec_from_loader("fsa_dashboard", _loader))
_loader.exec_module(dash)

TOKEN = "t0ken"
KNOWN = "abc-123"


class StubServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), dash.Handler)
        self.token = TOKEN

    sources = {}

    def source(self, key):
        if key in self.sources:
            return self.sources[key]
        return "/tmp/transcript.jsonl" if key == f"{KNOWN}/{KNOWN}" else None


class AgentConfigApiTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="fsa-agent-cfg-")
        self.env = patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.scratch.name})
        self.env.start()
        self.server = StubServer()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.agents = Path(self.scratch.name) / "fullstack-agents" / "agents"

    def test_cto_models_are_host_local_validated_and_bound_to_cto_prompts(self):
        path = "/api/cto/models"
        with patch.dict(os.environ, FSA_CTO_DIR=self.scratch.name):
            self.assertEqual(403, self.call("GET", path, token="wrong")[0])
            with patch.object(dash.cto_models, "settings", side_effect=PermissionError):
                self.assertEqual(503, self.call("GET", path)[0])
            settings = json.loads(self.call("GET", path)[1])
            rules = settings["rules"]
            rule = rules["implementation"]
            self.assertTrue(rule["primary"].startswith("codex/"))
            rule["reviewer"] = ""
            self.assertEqual(200, self.call("POST", path, rules)[0])
            self.assertEqual(rules, json.loads(self.call("GET", path)[1])["rules"])
            pane = dict(pane_id="p", agent="claude", cwd=self.scratch.name, tab_label="cto")
            body = dict(pane="p", kind="prompt", text="Build", selection=dict(task="implementation", rule=rule))
            with self.assertRaises(ValueError):
                dash.cto_send_args(dict(body, text="a"*8000), {"panes": [pane]})
            dash.cto_send_args(dict(body, text="a"*settings["maxText"]), {"panes": [pane]})
            args = dash.cto_send_args(body, {"panes": [pane]})
            self.assertIn("implement " + rule["primary"], args[-1])
            self.assertNotIn("independent review", args[-1])
            self.assertEqual("Build", dash.herdr_send_args(body, {"p"})[-1])
            rule["reviewer"] = "claude/claude-opus-5-5"
            self.assertIn("independent review", dash.cto_send_args(body, {"panes": [pane]})[-1])
            for invalid in (rule["primary"], "claude/bad;command", None, {}):
                rule["reviewer"] = invalid
                self.assertEqual(400, self.call("POST", path, rules)[0])
                with self.assertRaises(ValueError):
                    dash.cto_send_args(body, {"panes": [pane]})
            self.assertFalse(self.agents.exists())

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.env.stop()
        self.scratch.cleanup()

    def call(self, method, path, body=None, token=TOKEN):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        headers = {"Cookie": f"fsa_t={token}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers.update({"Content-Type": "application/json", "Content-Length": str(len(data))})
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, raw

    def test_decision_inbox(self):
        path = "/api/cto/inbox"
        self.assertEqual(403, self.call("GET", path, token="bad")[0])
        self.assertEqual(403, self.call("POST", path, {}, token="bad")[0])
        with patch.dict(os.environ, FSA_TASKS_DIR=self.scratch.name, FSA_CTO_DIR=self.scratch.name):
            dash.cto_web.board.log.append(self.scratch.name, "agent", "request.received", id="R1", text="task")
            status, data = self.call("POST", path, dict(action="ask", request="R1", question="Why?"))
            self.assertEqual(200, status)
            key = json.loads(data)["id"]
            args = dict(action="answer", decision=key, answer="yes")
            release = threading.Event()
            started = threading.Event()
            workers = []

            def review(*_):
                workers.append(threading.current_thread())
                started.set()
                release.wait(5)

            consult = dict(action="consult", decision=key, mode="independent")
            with patch.object(dash.cto_web.cto_consult, "review", review):
                self.assertEqual(200, self.call("POST", path, consult)[0])
                self.assertTrue(started.wait(2))
                try:
                    self.assertEqual(key, json.loads(self.call("GET", path)[1])["consulting"])
                    self.assertEqual(409, self.call("POST", path, consult)[0])
                    self.assertEqual(409, self.call("POST", path, args)[0])
                finally:
                    release.set()
                    workers[0].join(2)
                state = json.loads(self.call("GET", path)[1])
                self.assertIsNone(state["consulting"])
                self.assertIsNone(state["failure"])
            with patch.object(dash.cto_web.cto_consult, "review", side_effect=RuntimeError("private")), \
                    patch.object(dash.cto_web, "_error", None):
                dash.cto_web._review(key, "second", "")
                self.assertIn("failed", dash.cto_web._error)
                self.assertNotIn("private", dash.cto_web._error)
            self.assertEqual(200, self.call("POST", path, args)[0])
            self.assertEqual(409, self.call("POST", path, args)[0])
            self.assertEqual("yes", json.loads(self.call("GET", path)[1])["decisions"][0]["answer"])
            self.assertEqual(409, self.call("POST", path, dict(action="consult", decision=key, mode="second"))[0])

    def test_default_read_when_nothing_saved(self):
        status, raw = self.call("GET", "/api/agent-config")
        self.assertEqual(status, 200)
        reply = json.loads(raw)
        self.assertEqual(reply["scope"], "default")
        self.assertIsNone(reply["settings"])
        self.assertEqual(reply["builtin"]["implementer"], "codex")
        self.assertEqual(reply["builtin"]["subagents"]["test-runner"], "haiku")
        self.assertIn("codex", reply["engines"])
        self.assertIn("haiku", reply["subagent_models"])
        self.assertEqual(set(reply["model_choices"]), {"claude", "codex", "grok"})

    def test_codex_choices_come_from_its_visible_models(self):
        (Path(self.scratch.name) / "models_cache.json").write_text(json.dumps({"models": [
            {"slug": "gpt-6-sol", "visibility": "list"}, {"slug": "gpt-reserve", "visibility": "hide"}]}))
        with patch.dict(os.environ, {"CODEX_HOME": self.scratch.name}):
            reply = json.loads(self.call("GET", "/api/agent-config")[1])
        # The cache's visible models, plus the implementer switch's codex model (always offered).
        self.assertEqual(reply["model_choices"]["codex"], ["gpt-6.3-astra", "gpt-6-sol"])
        with patch.dict(os.environ, {"CODEX_HOME": str(Path(self.scratch.name) / "none")}):
            reply = json.loads(self.call("GET", "/api/agent-config")[1])
        self.assertIn("gpt-5.6-sol", reply["model_choices"]["codex"])

    def test_save_default_then_read_back(self):
        settings = {"implementer": "codex", "models": {"codex_implement": "gpt-x", "codex_plan": ""},
                    "grok_scan": True, "subagents": {"test-runner": "haiku", "diff-reviewer": ""}}
        status, raw = self.call("POST", "/api/agent-config", {"settings": settings})
        self.assertEqual(status, 200, raw)
        expected = {"implementer": "codex", "models": {"codex_implement": "gpt-x"}, "grok_scan": True,
                    "subagents": {"test-runner": "haiku"}}
        self.assertEqual(json.loads(raw)["settings"], expected)
        self.assertEqual(json.loads((self.agents / "default.json").read_text()), expected)
        self.assertEqual(json.loads(self.call("GET", "/api/agent-config")[1])["settings"], expected)

    def test_session_settings_saved_apart_from_default(self):
        status, raw = self.call("GET", f"/api/agent-config?sid={KNOWN}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["scope"], "session")
        self.assertIsNone(json.loads(raw)["settings"])
        status, raw = self.call("POST", "/api/agent-config", {"sid": KNOWN, "settings": {"implementer": "codex"}})
        self.assertEqual(status, 200, raw)
        self.assertTrue((self.agents / f"session-{KNOWN}.json").exists())
        self.assertFalse((self.agents / "default.json").exists())

    def test_implementer_switch_runs_the_shared_preset(self):
        reply = json.loads(self.call("GET", "/api/agent-config")[1])
        self.assertEqual(reply["implementer_choices"], ["codex", "claude"])
        self.assertEqual(reply["implementer_models"], {"codex": "gpt-6.3-astra", "claude": "claude-sonnet-5-5"})
        self.call("POST", "/api/agent-config", {"sid": KNOWN, "settings": {"subagents": {"test-runner": "haiku"}}})
        status, raw = self.call("POST", "/api/agent-config", {"sid": KNOWN, "implementer": "codex"})
        self.assertEqual(status, 200, raw)
        expected = {"implementer": "codex", "models": {"codex_implement": "gpt-6.3-astra"},
                    "subagents": {"test-runner": "haiku"}}
        self.assertEqual(json.loads(raw)["settings"], expected)
        self.assertEqual(json.loads((self.agents / f"session-{KNOWN}.json").read_text()), expected)
        self.assertEqual(self.call("POST", "/api/agent-config", {"sid": KNOWN, "implementer": "grok"})[0], 400)
        # The form save offers the same two engines: a saved grok implementer is refused and nothing changes.
        status, raw = self.call("POST", "/api/agent-config", {"sid": KNOWN, "settings": {"implementer": "grok"}})
        self.assertEqual((status, raw), (400, b"implementer must be one of codex, claude"))
        self.assertEqual(json.loads((self.agents / f"session-{KNOWN}.json").read_text()), expected)
        self.assertEqual(self.call("POST", "/api/agent-config", {"sid": KNOWN, "implementer": ["codex"]})[0], 400)
        self.assertEqual(self.call("POST", "/api/agent-config", {"sid": "nope", "implementer": "codex"})[0], 404)

    def test_session_pinned_before_agent_settings_is_reported(self):
        pins = Path(self.scratch.name) / "fullstack-agents" / "pins"
        pins.mkdir(parents=True)
        (pins / f"session-{KNOWN}.json").write_text(json.dumps({"version": "3.87.0"}))
        body = json.loads(self.call("GET", f"/api/agent-config?sid={KNOWN}")[1])
        self.assertEqual((body["pinned_release"], body["applies"]), ("3.87.0", False))
        (pins / f"session-{KNOWN}.json").write_text(json.dumps({"version": "3.113.2"}))
        body = json.loads(self.call("GET", f"/api/agent-config?sid={KNOWN}")[1])
        self.assertEqual((body["pinned_release"], body["applies"]), ("3.113.2", True))
        body = json.loads(self.call("GET", "/api/agent-config")[1])
        self.assertEqual((body["pinned_release"], body["applies"]), (None, True))

    def test_unknown_session_and_bad_values_rejected(self):
        self.assertEqual(self.call("GET", "/api/agent-config?sid=nope")[0], 404)
        self.assertEqual(self.call("GET", "/api/agent-config?sid=../x")[0], 404)
        self.assertEqual(self.call("POST", "/api/agent-config", {"sid": "nope", "settings": {}})[0], 404)
        status, raw = self.call("POST", "/api/agent-config", {"settings": {"implementer": "gpt"}})
        self.assertEqual(status, 400)
        self.assertIn(b"implementer", raw)
        bad_model = {"settings": {"models": {"claude_implement": "x; rm -rf /"}}}
        self.assertEqual(self.call("POST", "/api/agent-config", bad_model)[0], 400)
        self.assertEqual(self.call("POST", "/api/agent-config", ["not", "a", "dict"])[0], 400)
        self.assertFalse((self.agents / "default.json").exists())

    def test_reply_files_are_bound_to_each_assistant_message(self):
        root = Path(self.scratch.name) / "repo"
        root.mkdir()
        self.server.card_roots = {"repo": str(root)}
        self.server.session_dirs = {KNOWN: str(root)}
        self.server.card_worktrees = {}
        for name in ("guide one.md", "app.tsx", "other.py", ".env", "binary.txt"):
            (root / name).write_text("# Guide" if name != "binary.txt" else "\0")
        (root / "escape.md").symlink_to(root / "other.py")
        path = root.parent / "transcript.jsonl"
        self.server.sources = {f"{KNOWN}/{KNOWN}": str(path)}
        text = "[guide](guide%20one.md#part) `app.tsx:14` app.tsx .env escape.md ../transcript.jsonl"
        rows = [("assistant", text), ("user", "other.py"), ("assistant", "binary.txt")]
        path.write_text("".join(json.dumps({"type": role, "message": {"role": role, "content":
            [{"type": "text", "text": msg}]}}) + "\n" for role, msg in rows))
        url = f"/api/conversation?sid={KNOWN}"
        messages = json.loads(self.call("GET", url)[1])["messages"]
        first = url + "&reply=" + messages[0]["reply"]
        self.assertNotIn("reply", messages[1])
        self.assertEqual(json.loads(self.call("GET", first)[1])["files"],
                         [str(root / "guide one.md"), str(root / "app.tsx")])
        self.assertEqual(json.loads(self.call("GET", first + f"&file={root}/guide%20one.md")[1])["text"], "# Guide")
        for name in ("other.py", "binary.txt", "escape.md", ".env"):
            self.assertEqual(self.call("GET", first + f"&file={root}/{name}")[0], 404)
        last = url + "&reply=" + messages[2]["reply"]
        self.assertEqual(self.call("GET", last + f"&file={root}/binary.txt")[0], 415)

    def test_subagent_conversation_starts_with_the_team_leaders_prompt(self):
        rows = [{"type": "user", "isSidechain": True, "timestamp": "2026-11-22T07:00:00Z",
                 "message": {"role": "user", "content": "Review the saved diff\nLENS: code"}},
                {"type": "assistant", "isSidechain": True, "timestamp": "2026-11-22T07:00:05Z",
                 "message": {"role": "assistant", "content": [{"type": "text", "text": "VERDICT: ok"}]}}]
        sub = Path(self.scratch.name) / "agent-a1.jsonl"
        sub.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        shell = Path(self.scratch.name) / "b1.output"
        shell.write_text("log")
        self.server.sources = {f"{KNOWN}/a1": str(sub), f"{KNOWN}/b1": str(shell)}
        status, raw = self.call("GET", f"/api/conversation?sid={KNOWN}&id=a1")
        self.assertEqual(status, 200, raw)
        messages = json.loads(raw)["messages"]
        self.assertEqual([(m["role"], m["text"]) for m in messages],
                         [("user", "Review the saved diff\nLENS: code"), ("assistant", "VERDICT: ok")])
        self.assertEqual(self.call("GET", f"/api/conversation?sid={KNOWN}&id=b1")[0], 404)
        self.assertEqual(self.call("GET", f"/api/conversation?sid={KNOWN}&id=zz")[0], 404)
        self.assertEqual(self.call("GET", f"/api/conversation?sid={KNOWN}&id=../x")[0], 400)

    def test_requires_token(self):
        self.assertEqual(self.call("GET", "/api/agent-config", token="wrong")[0], 403)
        self.assertEqual(self.call("POST", "/api/agent-config", {"settings": {}}, token="wrong")[0], 403)


if __name__ == "__main__":
    unittest.main()
