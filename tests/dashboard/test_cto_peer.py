"""`fsa-cto peer`: reach a linked host's CTO through its dashboard (docs/CTO_ROUTER_DESIGN.md §4.8)."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugins/fullstack-agents/scripts/lib"))
import cto_peer

TOKEN = "peer-token-123"


class FakeDashboard(BaseHTTPRequestHandler):
    calls = []
    has_cto = True

    def log_message(self, *_):
        pass

    def _reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorised(self):
        return f"fsa_t={TOKEN}" in (self.headers.get("Cookie") or "")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        type(self).calls.append((self.path, body, self.headers.get("Content-Type")))
        if not self._authorised() or (self.path == "/api/cto/start" and not type(self).has_cto):
            return self._reply(403, b"forbidden", "text/plain")
        if self.path == "/api/cto/start":
            return self._reply(200, {"ok": True, "state": "started", "pane_id": "w9:p1"})
        if self.path == "/api/herdr/send":
            return self._reply(200, {"ok": True, "error": ""})
        return self._reply(404, b"", "text/plain")

    def do_GET(self):
        type(self).calls.append((self.path, None, None))
        if self._authorised() and self.path.startswith("/api/herdr/screen?pane=w9%3Ap1&source=recent"):
            return self._reply(200, "\n".join(f"line {n}" for n in range(100)).encode(), "text/plain")
        return self._reply(404, b"", "text/plain")


class CtoPeerTests(unittest.TestCase):
    def setUp(self):
        FakeDashboard.calls, FakeDashboard.has_cto = [], True
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeDashboard)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        registry = Path(tmp.name) / "nodes.json"
        registry.write_text(json.dumps([{"id": "gpu", "label": "GPU", "host": "127.0.0.1",
                                         "port": self.server.server_address[1], "token": TOKEN}]))
        env = patch.dict(os.environ, {"FSA_NODES_FILE": str(registry)})
        env.start()
        self.addCleanup(env.stop)

    def test_list_names_linked_hosts_without_their_token(self):
        peers = cto_peer.peer_list()["peers"]
        self.assertEqual([(p["id"], p["label"]) for p in peers], [("gpu", "GPU")])
        self.assertNotIn("token", peers[0])

    def test_send_starts_the_peer_cto_and_prompts_its_pane_as_a_peer_request(self):
        result = cto_peer.peer_send("gpu", "please check the ASR queue")
        self.assertEqual((result["ok"], result["pane_id"]), (True, "w9:p1"))
        (start, _, _), (send, body, ctype) = FakeDashboard.calls
        self.assertEqual((start, send, ctype), ("/api/cto/start", "/api/herdr/send", "application/json"))
        self.assertEqual((body["pane"], body["kind"]), ("w9:p1", "prompt"))
        self.assertTrue(body["text"].startswith("[Peer CTO request from host "))
        self.assertIn("please check the ASR queue", body["text"])
        self.assertIn("carries no user approval", body["text"])

    def test_read_returns_the_tail_of_the_peer_cto_pane(self):
        screen = cto_peer.peer_read("gpu", lines=3)["screen"]
        self.assertEqual(screen, "line 97\nline 98\nline 99")

    def test_old_peer_dashboard_and_unknown_host_are_refused_with_a_reason(self):
        FakeDashboard.has_cto = False
        with self.assertRaisesRegex(RuntimeError, "needs fullstack-agents 3.126"):
            cto_peer.peer_send("gpu", "hello")
        with self.assertRaisesRegex(ValueError, "No linked host 'nope'"):
            cto_peer.peer_send("nope", "hello")

    def test_empty_text_is_refused_before_any_call(self):
        with self.assertRaises(ValueError):
            cto_peer.peer_send("gpu", "  ")
        self.assertEqual(FakeDashboard.calls, [])


if __name__ == "__main__":
    unittest.main()
