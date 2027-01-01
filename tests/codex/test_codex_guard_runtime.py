"""The real Codex CLI with an isolated CODEX_HOME and a local fake model: does our PreToolUse hook stop a command?

Skipped when codex is not installed. `--dangerously-bypass-hook-trust` is used only with the temporary home; no approval is
written anywhere. This proves that the packaging and the adapter work, never that hooks run in the user's own Codex."""
import http.server
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "integrations/codex/scripts"), str(REPO / "plugins/fullstack-agents/scripts/lib"), str(REPO / "tests/codex")]
import hook_health
from build import render
from test_codex_hook_trust import codex_fingerprint

CODEX = shutil.which("codex")
PLUGIN_ID = "fullstack-agents-codex@fullstack-agents-codex"
CONFIG = '''model = "gpt-6.3-astra"
model_provider = "fake"
sandbox_mode = "danger-full-access"
approval_policy = "never"
[features]
hooks = true
[plugins."{plugin}"]
enabled = true
[model_providers.fake]
name = "fake"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
'''
# Stands in for the resource rules, which have their own tests: one refusal, one note, one crash.
RULES = '''def before_command(payload):
    command = payload["tool_input"]["command"]
    if "BREAKME" in command:
        raise RuntimeError(command)
    return ("refused by the test rule" if "BLOCKME" in command else "", "NOTE-FOR-THE-MODEL" if "NOTEME" in command else "")
def codex_disk_note(*_):
    return ""
def presented(*_):
    return None
at_stop = presented
'''


class Model(http.server.BaseHTTPRequestHandler):
    """Responses API: the first answer calls the tool under test, the answer to its output ends the turn."""
    call, seen = None, None

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0))).decode()
        self.seen.append(body)
        answered = any("output" in item.get("type", "") for item in json.loads(body).get("input", []))
        done = {"type": "message", "role": "assistant", "id": "m1", "content": [{"type": "output_text", "text": "done"}]}
        usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
        events = [{"type": "response.created", "response": {"id": "r1"}},
                  {"type": "response.output_item.done", "output_index": 0, "item": done if answered else self.call},
                  {"type": "response.completed", "response": {"id": "r1", "usage": usage}}]
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for event in events:
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())


def direct(command):
    return {"type": "function_call", "id": "f1", "call_id": "c1", "name": "exec_command", "arguments": json.dumps({"cmd": command})}


def code_mode(command):
    return {"type": "custom_tool_call", "id": "f1", "call_id": "c1", "name": "exec",
            "input": f"const r = await tools.exec_command({{cmd: {json.dumps(command)}}}); text(JSON.stringify(r));"}


@unittest.skipUnless(CODEX, "codex is not installed")
class CodexGuardRuntimeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="fsa-codex-guard-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.bundle = self.root / "home/plugins/cache/fullstack-agents-codex/fullstack-agents-codex/1.0.0"
        render(self.bundle)
        (self.bundle / "scripts/resource_hooks.py").write_text(RULES)
        self.work = self.root / "work"
        self.work.mkdir()
        self.made = self.work / "made"
        Model.seen = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        (self.root / "home/config.toml").write_text(CONFIG.format(plugin=PLUGIN_ID, port=self.server.server_address[1]))
        keep = {key: value for key, value in os.environ.items() if not key.startswith(("FSA_", "T3CODE_", "CODEX_", "CLAUDE"))}
        self.env = {**keep, "CODEX_HOME": str(self.root / "home"), "HOME": str(self.root / "home"),
                    "FSA_HOOK_HEALTH_DIR": str(self.root / "health")}

    def turn(self, call, bypass=True):
        """One turn in which the model makes `call`; returns everything Codex sent back to the model."""
        Model.call = call
        Model.seen.clear()
        command = [CODEX, "exec", "--skip-git-repo-check", *(["--dangerously-bypass-hook-trust"] if bypass else []),
                   "-C", str(self.work), "go"]
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   env=self.env, start_new_session=True)
        try:
            out, _ = process.communicate(timeout=90)
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        self.assertEqual(process.returncode, 0, out)
        self.assertGreaterEqual(len(Model.seen), 2, out)
        return Model.seen[-1]

    def beat(self, event="PreToolUse"):
        version = json.loads((self.bundle / ".codex-plugin/plugin.json").read_text())["version"]
        return hook_health.read_json(self.root / f"health/codex-{event}-{version}.json")

    def test_a_refused_command_never_runs(self):
        for kind in (direct, code_mode):
            with self.subTest(kind=kind.__name__):
                self.made.unlink(missing_ok=True)
                answer = self.turn(kind(f"touch {self.made} # BLOCKME"))
                self.assertFalse(self.made.exists())
                self.assertIn("refused by the test rule", answer)
                self.turn(kind(f"touch {self.made}"))
                self.assertTrue(self.made.exists(), "the same call without a refusal must run, or the refusal proves nothing")
        self.assertEqual(self.beat()["error"], "")
        for event in hook_health.EVENTS:
            self.assertEqual(self.beat(event).get("error"), "", event)

    def test_a_note_reaches_the_model_and_the_command_runs(self):
        self.assertIn("NOTE-FOR-THE-MODEL", self.turn(direct(f"touch {self.made} # NOTEME")))
        self.assertTrue(self.made.exists())

    def test_a_broken_check_stops_only_a_removal(self):
        self.turn(direct(f"touch {self.made} # BREAKME"))
        self.assertTrue(self.made.exists())
        self.made.unlink()
        self.assertIn("cannot be verified", self.turn(direct(f"touch {self.made}; echo docker rm BREAKME")))
        self.assertFalse(self.made.exists())
        self.assertRegex(self.beat()["error"], r"^RuntimeError at resource_hooks\.py:\d+$")

    def test_an_unapproved_hook_is_skipped_and_leaves_no_heartbeat(self):
        self.turn(direct(f"touch {self.made} # BLOCKME"), bypass=False)
        self.assertTrue(self.made.exists(), "Codex ran the command: an installed but unapproved hook protects nothing")
        self.assertFalse((self.root / "health").exists())
        self.assertNotIn("trusted_hash", (self.root / "home/config.toml").read_text())

    def test_health_reads_codex_and_its_fingerprint_is_the_one_we_model(self):
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            report = hook_health.health("codex", fresh=True)
            listed = hook_health.ask_codex(CODEX)
        self.assertEqual({row["state"] for row in report["hooks"].values()}, {"installed"})
        self.assertEqual({hook["currentHash"].split("/")[1] for hook in listed}, {codex_fingerprint(self.bundle)})


if __name__ == "__main__":
    unittest.main()
