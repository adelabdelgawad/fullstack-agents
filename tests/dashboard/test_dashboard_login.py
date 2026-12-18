"""Exercise the actual handler against disposable accounts, never a running dashboard."""
import http.client
import json
import os
import re
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from test_herdr_web import dash, git_repo

auth = dash.dashboard_auth
GOOD = "rivers-wind-over-rock"
LOGIN = dict(username="adel", password="adel")
CHANGE = dict(password="adel", new=GOOD, confirm=GOOD)
GET = ["/api/herdr" + suffix for suffix in ("", "/live", "/client", "/screen")] + [
    "/next/herdr", "/api/node/test/api/herdr", "/api/node/test/api/state", "/api/nodes", "/api/log", "/api/output",
    "/api/slash", "/api/agent-config", "/api/cto/inbox", "/api/cto/models", "/api/fs/dirs",
    "/static/xterm/xterm.js", "/users", "/api/unclassified"]
POST = ["/api/herdr/" + suffix for suffix in ("send", "action", "live/input", "live/file", "file")] + [
    "/api/cto/start", "/api/cto/inbox", "/api/node/test/api/herdr/send", "/api/nodes/remove", "/api/nodes",
    "/api/agent-config", "/api/cto/models", "/api/favourite", "/api/future"]


class Accounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = auth.Store(Path(tmp.name) / "state")
        self.auth = auth.Auth(self.store)

    def test_policy_hash_permissions_and_upgrade(self):
        for bad in ("short", "adel", "password1234", "somebodylong"):
            with self.assertRaises(ValueError):
                auth.policy("somebodylong", bad)
        auth.policy("adel", GOOD)
        path = self.store.path
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        record = self.store.read()["adel"]["credential"]
        self.assertTrue(auth.verify("adel", record))
        self.assertFalse(auth.verify(GOOD, record))
        self.assertEqual(len(bytes.fromhex(record["salt"])), 16)
        self.assertEqual(len(bytes.fromhex(record["hash"])), 32)
        with patch.object(auth, "PARAMS", dict(auth.PARAMS, n=65536)):
            self.auth.authenticate("adel", "adel", "host")
            self.assertEqual(self.store.read()["adel"]["credential"]["params"], auth.PARAMS)

    def test_independent_backoff(self):
        with patch.object(auth.time, "monotonic", return_value=100) as clock:
            for i in range(5):
                with self.assertRaises(ValueError):
                    self.auth.authenticate("adel", "bad", "host")
            for name, ip in (("adel", "other"), ("unknown", "host")):
                with patch.object(auth, "verify") as verify, self.assertRaises(ValueError):
                    self.auth.authenticate(name, "adel", ip)
                verify.assert_not_called()
            clock.return_value += 1
            with self.assertRaises(ValueError):
                self.auth.authenticate("adel", "bad", "host")
            clock.return_value += 1
            with self.assertRaises(ValueError):
                self.auth.authenticate("adel", "adel", "host")
            clock.return_value += 1
            self.auth.authenticate("adel", "adel", "host")

    def test_session_expiry_and_cli_revocation(self):
        with patch.object(auth.time, "monotonic", return_value=0) as clock:
            sid, _ = self.auth.authenticate("adel", "adel", "host")
            self.assertNotIn(sid, str(self.auth.sessions))
            clock.return_value = auth.IDLE
            self.assertIsNone(self.auth.resolve(sid))
            sid, _ = self.auth.authenticate("adel", "adel", "host")
            for _ in range(auth.ABSOLUTE // 3600 - 1):
                clock.return_value += 3600
                self.assertTrue(self.auth.resolve(sid))
            clock.return_value += 3600
            self.assertIsNone(self.auth.resolve(sid))
        with patch.object(auth, "Store", return_value=self.store), patch.object(auth.getpass, "getpass", return_value=GOOD):
            auth.cli(["add", "sadek"])
            self.assertEqual(self.store.read()["sadek"]["role"], "limited")
            sid, _ = self.auth.authenticate("sadek", GOOD, "host")
            auth.cli(["role", "sadek", "admin"])
            self.assertIsNone(self.auth.resolve(sid))
            auth.cli(["passwd", "sadek"])
            self.assertEqual(self.store.read()["sadek"]["role"], "admin")
            auth.cli(["remove", "sadek"])
            self.assertNotIn("sadek", self.store.read())


class LoginHTTP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home = git_repo(root / "repo")
        self.env = patch.dict(os.environ, {"HOME": str(root), "CODEX_HOME": str(root / "codex")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.server = dash.Server(("127.0.0.1", 0), dash.Repo(str(self.home), None, None), "machine")
        self.server.auth = auth.Auth(auth.Store(root / "state"))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = "http://%s:%d" % self.server.server_address

    def call(self, path, cookie="", form=None, **headers):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        headers["Cookie"] = cookie
        if form is not None:
            headers.setdefault("Origin", self.origin)
        conn.request("GET" if form is None else "POST", path, None if form is None else urlencode(form), headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data, response.getheader("Set-Cookie", "")

    def test_bootstrap_csrf_rotation_and_logout(self):
        self.assertIn(b"Sign in", self.call("/")[1])
        self.assertEqual(self.call("/api/login", form=LOGIN, Origin="https://evil.invalid")[0], 403)
        self.assertEqual(self.call("/api/login", form=dict(LOGIN, password="wrong")),
                         self.call("/api/login", form=dict(LOGIN, username="nobody")))
        cookie, other = [self.call("/api/login", form=LOGIN)[2].split(";")[0] for _ in range(2)]
        self.assertIn(b"Set a new password", self.call("/", cookie)[1])
        for path in GET + ["/api/state", "/api/conversation", "/api/cto/models", "/api/cto/inbox"]:
            if path.startswith("/api/"):
                self.assertEqual(self.call(path, cookie)[0], 403, path)
            else:
                self.assertIn(b"Set a new password", self.call(path, cookie)[1])
        for path in POST + ["/api/login", "/api/favourite", "/api/agent-config"]:
            self.assertEqual(self.call(path, cookie, {})[0], 403, path)
        for form in (dict(CHANGE, password="wrong"), dict(CHANGE, new="x"), dict(CHANGE, new="x", confirm="x")):
            self.assertEqual(self.call("/api/change-password", cookie, form)[0], 403)
        status, _, rotated = self.call("/api/change-password", cookie, CHANGE)
        self.assertEqual(status, 303)
        self.assertNotEqual(cookie, rotated.split(";")[0])
        for old in (cookie, other):
            self.assertEqual(self.call("/api/state", old)[0], 401)
        self.assertIn(b'data-role="admin"', self.call("/", rotated)[1])
        self.assertEqual(self.call("/api/logout", rotated, {}, Origin="null")[0], 403)
        self.assertEqual(self.call("/api/logout", rotated, {})[0], 303)
        self.assertEqual(self.call("/api/state", rotated)[0], 401)
        self.assertEqual(self.call("/api/login", form=LOGIN)[0], 403)
        proxy = {"X-Forwarded-Proto": "https", "Origin": self.origin.replace("http:", "https:")}
        status, _, cookie = self.call("/api/login", form=dict(LOGIN, password=GOOD), **proxy)
        self.assertEqual(status, 303)
        for flag in ("HttpOnly", "SameSite=Strict", "Path=/", "Secure"):
            self.assertIn(flag, cookie)

    def test_remote_bootstrap_and_machine(self):
        accept = self.server.get_request
        with patch.object(self.server, "get_request", side_effect=lambda: (accept()[0], ("192.0.2.1", 1234))), \
                patch.object(self.server, "herdr_state", return_value={"panes": []}):
            self.assertIn(b"default administrator", self.call("/?t=bad")[1])
            self.assertEqual(self.call("/api/herdr?t=bad")[0], 401)
            self.assertEqual(self.call("/api/herdr?t=machine")[0], 200)
            self.assertEqual(self.call("/api/herdr", "fsa_t=machine")[0], 200)
            status, _, cookie = self.call("/api/login", form=LOGIN, **{"X-Forwarded-Proto": "https"})
            self.assertEqual(status, 303)
            self.assertNotIn("Secure", cookie)
            self.assertIn(b"Set a new password", self.call("/", cookie)[1])
            self.assertEqual(self.call("/api/state", cookie)[0], 403)
            self.assertEqual(self.call("/api/herdr?t=machine", cookie)[0], 200)
            status, _, cookie = self.call("/api/change-password", cookie, CHANGE)
            self.assertEqual(status, 303)
            self.assertEqual(self.call("/api/herdr", cookie)[0], 200)
            self.assertEqual(self.call("/api/login", form=dict(LOGIN, password=GOOD))[0], 303)

    def test_tls_and_proxy(self):
        cert, key = self.home / "cert.pem", self.home / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", key, "-out", cert], check=True, stderr=subprocess.DEVNULL)
        tls = dash.dashboard_tls
        tls.configure(["set", "--cert", str(cert), "--key", str(key)])
        with patch.object(tls.signal, "signal") as signal:
            tls.enable(self.server, tls.paths())
            old = self.server.tls
            signal.call_args.args[1]()
            self.assertIsNot(old, self.server.tls)
        conn = http.client.HTTPSConnection(*self.server.server_address, context=ssl.create_default_context(cafile=cert))
        conn.request("POST", "/api/login", urlencode(LOGIN), {"Origin": self.origin.replace("http:", "https:")})
        response = conn.getresponse()
        self.assertEqual(response.status, 303)
        self.assertIn("Secure", response.getheader("Set-Cookie"))
        response.read()
        conn.close()
        headers = {"X-Forwarded-For": "192.0.2.5", "X-Forwarded-Proto": "https"}
        self.assertEqual(tls.client("127.0.0.1", headers, False), ("192.0.2.5", True))
        self.assertEqual(tls.client("192.0.2.6", headers, False), ("192.0.2.6", False))

    def test_users_page(self):
        token = "fsa_t=machine"
        self.assertIn(self.origin.encode(), self.call("/users", token)[1])
        def manage(action):
            return self.call("/api/users", token, dict(action=action, name="sadek"))
        status, page, _ = manage("add")
        self.assertEqual(status, 200)
        password = re.search(b"<code>([^<]+)", page)[1].decode()
        self.assertNotIn(password.encode(), self.call("/users", token)[1])
        self.assertNotIn(password, self.server.auth.store.path.read_text())
        login = dict(username="sadek", password=password)
        sid = self.call("/api/login", form=login)[2]
        self.assertEqual(self.call("/api/state", sid)[0], 403)
        limited = self.call("/api/change-password", sid, dict(CHANGE, password=password))[2]
        self.assertIn(b'data-role="limited"', self.call("/", limited)[1])
        self.assertEqual(self.call("/api/users", limited, dict(action="remove", name="adel"))[0], 403)
        self.assertEqual(manage("reset")[0], 200)
        self.assertEqual(self.call("/api/state", limited)[0], 401)
        self.assertEqual(manage("disable")[0], 200)
        self.assertTrue(self.server.auth.store.read()["sadek"]["disabled"])
        self.assertEqual(manage("remove")[0], 200)
        self.assertNotIn("sadek", self.server.auth.store.read())

    def test_roles(self):
        with self.server.auth.store.edit() as users:
            users["adel"] = auth.account(GOOD, "admin")
            users["sadek"] = auth.account(GOOD, "limited")
        admin, user = [self.call("/api/login", form=dict(username=name, password=GOOD))[2].split(";")[0]
                       for name in ("adel", "sadek")]
        for paths, method, body in ((GET, "dashboard_get", None), (POST, "dashboard_post", {})):
            with patch.object(dash.Handler, method, lambda h: h.send(200, b"dispatched")):
                for path in paths:
                    if path.startswith("/api/"):
                        self.assertEqual(self.call(path, "", body)[0], 401, path)
                    self.assertEqual(self.call(path, user, body)[0], 403, path)
                    self.assertEqual(self.call(path, admin, body)[0], 200, path)
        self.assertIn(b'data-role="limited"', self.call("/", user)[1])
        with patch.object(self.server, "herdr_state", return_value={"panes": [{"title": "private"}]}):
            self.assertIn(b"private", self.call("/api/herdr", admin)[1])
        with patch.object(dash, "read_herdr_snapshot", side_effect=AssertionError), patch.object(dash, "plan_usage", return_value={}):
            state = json.loads(self.call("/api/state", user)[1])
            self.assertIn("cards", state)
            self.assertNotIn("session_panes", state)
            self.assertNotIn('"pane"', json.dumps(state))
