"""Optional direct TLS. A reload replaces the context only for new connections."""
import argparse
import ipaddress
import json
import os
import signal
import ssl
import sys
import tempfile
import threading
from pathlib import Path


def config_path():
    return Path.home() / ".local/state/fsa-dashboard/tls.json"


def configure(argv):
    parser = argparse.ArgumentParser(prog="fsa-dashboard tls")
    parser.add_argument("action", choices=["set"])
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args(argv)
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump({"cert": str(args.cert.absolute()), "key": str(args.key.absolute())}, f)
    os.replace(f.name, path)
    print("TLS paths saved. Restart the dashboard to enable HTTPS.")


def paths():
    cert, key = os.getenv("FSA_DASHBOARD_TLS_CERT"), os.getenv("FSA_DASHBOARD_TLS_KEY")
    if cert is not None or key is not None:
        if not cert or not key:
            raise ValueError("Both TLS paths are required")
        return cert, key
    path = config_path()
    if path.exists():
        config = json.loads(path.read_bytes())
        return config["cert"], config["key"]
    return None


def context(pair):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    ctx.load_cert_chain(*pair)
    return ctx


def enable(server, pair):
    server.tls = context(pair)
    if hasattr(signal, "SIGHUP") and threading.current_thread() is threading.main_thread():
        def reload_cert(*_):
            try:
                server.tls = context(paths() or pair)
            except (OSError, ValueError, KeyError, TypeError):
                print("TLS reload failed. Keeping previous certificate.", file=sys.stderr)
        signal.signal(signal.SIGHUP, reload_cert)


def trusted_proxies():
    return {ip.strip() for ip in os.getenv("FSA_DASHBOARD_TRUSTED_PROXIES", "").split(",") if ip.strip()}


def client(peer, headers, encrypted):
    trusted = trusted_proxies()
    if peer in trusted:
        encrypted |= headers.get("X-Forwarded-Proto", "").lower() == "https"
        for address in reversed(headers.get("X-Forwarded-For", "").split(",")):
            if peer not in trusted:
                break
            try:
                peer = str(ipaddress.ip_address(address.strip()))
            except ValueError:
                break
    return peer, encrypted
