"""Local dashboard accounts. A credential revision revokes sessions across processes."""
import argparse
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import warnings
from contextlib import contextmanager
from pathlib import Path

import portable_lock

PARAMS = dict(n=2**15, r=8, p=1, dklen=32)
IDLE, ABSOLUTE = 8 * 3600, 7 * 86400
COMMON = {"adel", "password1234", "password12345", "123456789012", "qwerty123456",
          "qwertyuiop12", "letmein12345", "administrator", "password123!", "abcdefghijkl"}
INVALID = "Invalid username or password."


def policy(name, password):
    if len(password) < 12 or password.casefold() in COMMON | {name.casefold()}:
        raise ValueError("Use at least 12 characters and avoid your username and common passwords.")


def derive(password, salt, params):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), maxmem=256 << 20, **params).hex()


def credential(password):
    salt = secrets.token_hex(16)
    return dict(algorithm="scrypt", params=PARAMS, salt=salt, hash=derive(password, salt, PARAMS))


def verify(password, record):
    return record["algorithm"] == "scrypt" and hmac.compare_digest(
        derive(password, record["salt"], record["params"]), record["hash"])


def account(password, role, forced=False):
    return dict(role=role, must_change_password=forced, revision=secrets.token_hex(16),
                credential=credential(password))


def audit(event, name):
    print(f"dashboard {event} account={name}", file=sys.stderr, flush=True)


class Store:
    def __init__(self, directory=None):
        directory = directory or Path.home() / ".local/state/fsa-dashboard"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.chmod(0o700)
        self.path = directory / "users.json"
        with self.edit() as users:
            if not self.path.exists():
                users["adel"] = dict(account("adel", "admin", True), bootstrap=True)

    def read(self):
        return json.loads(self.path.read_bytes())

    @contextmanager
    def edit(self):
        with self.path.with_suffix(".lock").open("a+b") as lock, portable_lock.held(lock):
            users = self.read() if self.path.exists() else {}
            before = json.dumps(users)
            yield users
            data = json.dumps(users)
            if before != data:
                fd, tmp = tempfile.mkstemp(dir=self.path.parent)
                try:
                    with os.fdopen(fd, "w") as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp, self.path)
                finally:
                    Path(tmp).unlink(missing_ok=True)

    def bootstrap(self):
        return self.read().get("adel", {}).get("bootstrap", False)


def digest(sid):
    return hashlib.sha256(sid.encode()).digest()


class Auth:
    def __init__(self, store):
        self.store = store
        self.sessions = {}
        self.failures = {}
        self.lock = threading.RLock()
        self.dummy = credential(secrets.token_hex(32))

    def resolve(self, sid, touch=True):
        with self.lock:
            key = digest(sid)
            session = self.sessions.get(key)
            if session:
                now = time.monotonic()
                name, revision, start, last = session
                user = self.store.read().get(name)
                if user and not user.get("disabled") and user["revision"] == revision and now-start < ABSOLUTE and now-last < IDLE:
                    if touch:
                        session[3] = now
                    return name, user
                del self.sessions[key]
        return None

    def logout(self, sid):
        with self.lock:
            self.sessions.pop(digest(sid), None)

    def authenticate(self, name, password, ip, change=None, sid=""):
        # Serialize the backoff check and expensive KDF to bound concurrent memory.
        with self.lock:
            now = time.monotonic()
            keys = (("ip", ip), ("name", digest(name)))
            self.failures = {k: v for k, v in self.failures.items() if now < v[1] + 1800}
            if any(self.failures.get(k, (0, 0))[1] > now for k in keys):
                audit("login fail", "-")
                raise ValueError(INVALID)
            with self.store.edit() as users:
                user = users.get(name)
                record = user["credential"] if user else self.dummy
                if not verify(password, record) or not user or user.get("disabled") or (change is not None and not self.resolve(sid)):
                    for key in keys:
                        count = self.failures.get(key, (0, 0))[0] + 1
                        delay = 0 if count < 5 else 2 ** min(10, count - 5)
                        self.failures[key] = count, time.monotonic() + delay
                    audit("login fail", "-")
                    raise ValueError(INVALID)
                if change is not None:
                    policy(name, change)
                    if password == change:
                        raise ValueError("Choose a different password.")
                    user = users[name] = account(change, user["role"])
                    self.sessions = {k: v for k, v in self.sessions.items() if v[0] != name}
                elif record["params"] != PARAMS:
                    user["credential"] = credential(password)
            for key in keys:
                self.failures.pop(key, None)
            self.logout(sid)
            raw = secrets.token_urlsafe(32)
            self.sessions = {k: v for k, v in self.sessions.items() if now-v[3] < IDLE and now-v[2] < ABSOLUTE}
            self.sessions[digest(raw)] = [name, user["revision"], now, now]
            audit("password change" if change is not None else "login ok", name)
            return raw, user["must_change_password"]


def cli(argv):
    parser = argparse.ArgumentParser(prog="fsa-dashboard user")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    for action in ("add", "passwd", "remove", "role"):
        command = commands.add_parser(action)
        command.add_argument("name")
        if action in ("add", "role"):
            command.add_argument("--role" if action == "add" else "role", choices=("admin", "limited"), default="limited")
    args = parser.parse_args(argv)
    store = Store()
    if args.action == "list":
        for name, user in sorted(store.read().items()):
            print(name, user["role"], "disabled" if user.get("disabled") else "", "must_change_password" if user["must_change_password"] else "")
        return
    name = args.name
    if not re.fullmatch("[a-zA-Z0-9_.-]{1,64}", name):
        parser.error("Invalid username")
    if args.action in ("add", "passwd"):
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("New password: ")
            if password != getpass.getpass("Confirm password: "):
                parser.error("Passwords differ")
        try:
            policy(name, password)
        except ValueError as exc:
            parser.error(str(exc))
    with store.edit() as users:
        if (name in users) == (args.action == "add"):
            parser.error("Account already exists" if name in users else "Unknown account")
        if args.action == "remove":
            del users[name]
        elif args.action == "role":
            users[name].update(role=args.role, revision=secrets.token_hex(16))
        else:
            users[name] = account(password, args.role if args.action == "add" else users[name]["role"])
    audit(args.action, name)


def manage(store, actor, fields):
    action, name, role = fields.get("action"), fields.get("name", ""), fields.get("role", "limited")
    if not re.fullmatch("[a-zA-Z0-9_.-]{1,64}", name) or role not in ("limited", "admin"):
        raise ValueError("Invalid username or role.")
    if action not in ("add", "reset", "disable", "remove"):
        raise ValueError("Unknown action.")
    temporary = None
    with store.edit() as users:
        if (name in users) == (action == "add"):
            raise ValueError("Account already exists." if name in users else "Unknown account.")
        if action == "remove":
            del users[name]
        elif action == "disable":
            users[name].update(disabled=True, revision=secrets.token_hex(16))
        else:
            temporary = secrets.token_urlsafe(18)
            policy(name, temporary)
            users[name] = account(temporary, role if action == "add" else users[name]["role"], True)
    audit(f"{action} by {actor}", name)
    return temporary
