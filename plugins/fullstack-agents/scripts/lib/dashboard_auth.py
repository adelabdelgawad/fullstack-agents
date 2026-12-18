"""Local dashboard accounts. A credential revision revokes sessions across processes."""
import argparse
import getpass
import hashlib
import hmac
import ipaddress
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
TOKEN_USER = "Admin token"  # spaces are forbidden in account names
BUSY = "Sign-in is busy. Please try again shortly."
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
        if not self.path.exists():
            initial = dict(account("adel", "admin", True), bootstrap=True)
            with self.edit() as users:
                if not self.path.exists():
                    users["adel"] = initial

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
        self.slots = threading.BoundedSemaphore(4)
        self.pending = set()
        self.dummy = credential(secrets.token_hex(32))

    def token_revision(self, token):
        revisions = sorted((name, user["revision"]) for name, user in self.store.read().items())
        return digest(json.dumps([token, revisions]))

    def resolve(self, sid, touch=True, token=""):
        with self.lock:
            key = digest(sid)
            session = self.sessions.get(key)
            if session:
                now = time.monotonic()
                name, revision, start, last = session
                if name == TOKEN_USER:
                    user = dict(role="admin", revision=self.token_revision(token))
                else:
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

    def issue(self, name, revision, sid):
        with self.lock:
            now = time.monotonic()
            self.logout(sid)
            raw = secrets.token_urlsafe(32)
            self.sessions = {k: v for k, v in self.sessions.items() if now-v[3] < IDLE and now-v[2] < ABSOLUTE}
            self.sessions[digest(raw)] = [name, revision, now, now]
            return raw

    def blocked(self, key):
        now = time.monotonic()
        self.failures = {k: v for k, v in self.failures.items() if now < v[1] + 1800}
        return self.failures.get(key, (0, 0))[1] > now

    def failed(self, key):
        count = self.failures.get(key, (0, 0))[0] + 1
        delay = 0 if count < 5 else 2 ** min(10, count - 5)
        self.failures[key] = count, time.monotonic() + delay
        audit("login fail", "-")

    def check_token(self, ip, value, token):
        key = ("token", ip)
        with self.lock:
            if self.blocked(key):
                return False
            if token and secrets.compare_digest(value.encode(), token.encode()):
                self.failures.pop(key, None)
                return True
            self.failed(key)
            return False

    def authenticate(self, name, password, ip, change=None, sid="", direct=True):
        key = (digest(name), ip)
        with self.lock:
            if self.blocked(key):
                raise ValueError(INVALID)
            if key in self.pending or sum(peer == ip for _, peer in self.pending) >= 2:
                raise ValueError(BUSY)
            self.pending.add(key)
        acquired = False
        try:
            acquired = self.slots.acquire(timeout=1)
            if not acquired:
                raise ValueError(BUSY)
            snapshot = self.store.read()
            if snapshot.get("adel", {}).get("bootstrap") and not (direct and ipaddress.ip_address(ip).is_loopback):
                raise ValueError("Remote sign-in disabled. Run fsa-dashboard user passwd adel on the host first.")
            user = snapshot.get(name)
            record = user["credential"] if user else self.dummy
            if not verify(password, record) or not user or user.get("disabled"):
                with self.lock:
                    self.failed(key)
                raise ValueError(INVALID)
            replacement = None
            if change is not None:
                policy(name, change)
                if password == change:
                    raise ValueError("Choose a different password.")
                replacement = account(change, user["role"])
            elif record["params"] != PARAMS:
                replacement = dict(user, credential=credential(password))

            # Compare again under the file lock in case a CLI edit raced the KDF.
            with self.lock, self.store.edit() as users:
                if users.get(name) != user:
                    raise ValueError(INVALID)
                if change is not None:
                    identity = self.resolve(sid)
                    if not identity or identity[0] != name:
                        raise ValueError(INVALID)
                if replacement:
                    user = users[name] = replacement
                self.failures.pop(key, None)
                raw = self.issue(name, user["revision"], sid)
            audit("password change" if change is not None else "login ok", name)
            return raw, user["must_change_password"]
        finally:
            with self.lock:
                self.pending.remove(key)
                if acquired:
                    self.slots.release()


def protect_admin(users, name):
    enabled = {key for key, user in users.items() if user["role"] == "admin" and not user.get("disabled")}
    if enabled == {name}:
        raise ValueError("Cannot remove, disable or demote the last enabled administrator.")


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
        prepared = credential(password)
    with store.edit() as users:
        if (name in users) == (args.action == "add"):
            parser.error("Account already exists" if name in users else "Unknown account")
        if args.action == "remove" or (args.action == "role" and args.role != "admin"):
            try:
                protect_admin(users, name)
            except ValueError as exc:
                parser.error(str(exc))
        if args.action == "remove":
            del users[name]
        elif args.action == "role":
            users[name].update(role=args.role, revision=secrets.token_hex(16))
        else:
            user = users.setdefault(name, {"role": getattr(args, "role", "limited")})
            user.update(credential=prepared, revision=secrets.token_hex(16), must_change_password=False)
            user.pop("bootstrap", None)
    audit(args.action, name)


def manage(store, actor, fields):
    action, name, role = fields.get("action"), fields.get("name", ""), fields.get("role", "limited")
    if not re.fullmatch("[a-zA-Z0-9_.-]{1,64}", name) or role not in ("limited", "admin"):
        raise ValueError("Invalid username or role.")
    if action not in ("add", "reset", "disable", "remove"):
        raise ValueError("Unknown action.")
    temporary = None
    if action in ("add", "reset"):
        temporary = secrets.token_urlsafe(18)
        policy(name, temporary)
        prepared = account(temporary, role, True)
    with store.edit() as users:
        if (name in users) == (action == "add"):
            raise ValueError("Account already exists." if name in users else "Unknown account.")
        if action in ("remove", "disable"):
            protect_admin(users, name)
        if action == "remove":
            del users[name]
        elif action == "disable":
            users[name].update(disabled=True, revision=secrets.token_hex(16))
        else:
            if action == "reset":
                prepared["role"] = users[name]["role"]
            users[name] = prepared
    audit(f"{action} by {actor}", name)
    return temporary
