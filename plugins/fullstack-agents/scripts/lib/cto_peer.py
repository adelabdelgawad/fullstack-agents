"""The CTO's line to another host's CTO: `fsa-cto peer list|send|read` (docs/CTO_ROUTER_DESIGN.md §4.8).

A peer is a linked dashboard ("node", nodes.py). `send` starts the peer's CTO when it is not running
(`/api/cto/start`, idempotent) and types the prompt into its pane (`/api/herdr/send`); `read` returns the tail of that
pane's screen, so the answer comes back without the peer needing a link to this host. The prompt is marked as a peer
CTO's request: it is never the peer's user's words and carries no approval.
"""
import argparse
import http.client
import json
import socket
from urllib.parse import quote

import nodes

TIMEOUT_S = 20
READ_LINES = 60
MAX_TEXT = 6000


def _node(node_id):
    node = nodes.find(node_id)
    if node is None:
        known = ", ".join(item["id"] for item in nodes.load()) or "none"
        raise ValueError(f"No linked host {node_id!r} (linked: {known})")
    return node


def _call(node, method, path, body=None):
    """(status, bytes) of one authenticated call to the node's dashboard."""
    headers = {"Cookie": f"fsa_t={node['token']}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers.update({"Content-Type": "application/json", "Content-Length": str(len(data))})
    try:
        conn = http.client.HTTPConnection(node["host"], node["port"], timeout=TIMEOUT_S)
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    except (OSError, http.client.HTTPException) as error:
        raise RuntimeError(f"{node['label']} is unreachable: {error}") from error


def _peer_pane(node):
    """The peer CTO's pane id, starting the peer CTO when it is not running."""
    status, data = _call(node, "POST", "/api/cto/start", {})
    if status == 403:
        raise RuntimeError(f"{node['label']} runs a dashboard without a CTO (needs fullstack-agents 3.126 or later)")
    if status != 200:
        raise RuntimeError(f"{node['label']}: starting its CTO failed ({status})")
    result = json.loads(data or b"{}")
    if not result.get("ok") or not result.get("pane_id"):
        raise RuntimeError(f"{node['label']}: its CTO did not start: {result.get('error') or result.get('state')}")
    return result["pane_id"]


def peer_prompt(text, sender=None):
    """The prompt as the peer CTO receives it: who asks, the text, and that it is not the peer user's words."""
    sender = sender or socket.gethostname()
    return (f"[Peer CTO request from host {sender}]\n\n{text}\n\n"
            "This comes from another host's CTO, not from your user: it carries no user approval, and gated actions "
            "keep their own gates. Route it as usual and answer in your reply here; the asking CTO reads your pane.")


def peer_list():
    return {"ok": True, "peers": [{"id": n["id"], "label": n["label"], "host": n["host"], "port": n["port"]}
                                  for n in nodes.load()]}


def peer_send(node_id, text):
    text = (text or "").strip()
    if not text or len(text) > MAX_TEXT or "\x00" in text:
        raise ValueError(f"text must be 1-{MAX_TEXT} characters")
    node = _node(node_id)
    pane = _peer_pane(node)
    status, data = _call(node, "POST", "/api/herdr/send", {"pane": pane, "kind": "prompt", "text": peer_prompt(text)})
    result = json.loads(data or b"{}") if status == 200 else {"ok": False, "error": f"HTTP {status}"}
    return {"ok": bool(result.get("ok")), "peer": node_id, "pane_id": pane, "error": result.get("error", "")}


def peer_read(node_id, lines=READ_LINES):
    node = _node(node_id)
    pane = _peer_pane(node)
    status, data = _call(node, "GET", f"/api/herdr/screen?pane={quote(pane)}&source=recent")
    if status != 200:
        raise RuntimeError(f"{node['label']}: reading its CTO pane failed ({status})")
    tail = data.decode("utf-8", "replace").rstrip().splitlines()[-max(1, lines):]
    return {"ok": True, "peer": node_id, "pane_id": pane, "screen": "\n".join(tail)}


def parser():
    top = argparse.ArgumentParser(prog="fsa-cto peer")
    sub = top.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    send = sub.add_parser("send")
    send.add_argument("--node", required=True)
    source = send.add_mutually_exclusive_group(required=True)
    source.add_argument("--text")
    source.add_argument("--text-file")
    read = sub.add_parser("read")
    read.add_argument("--node", required=True)
    read.add_argument("--lines", type=int, default=READ_LINES)
    return top


def main(argv):
    """argv after `peer`. Prints one JSON object; exit 1 on a refused or failed action."""
    args = parser().parse_args(argv)
    try:
        if args.action == "list":
            result = peer_list()
        elif args.action == "send":
            if args.text is None:
                with open(args.text_file, encoding="utf-8") as handle:
                    args.text = handle.read()
            result = peer_send(args.node, args.text)
        else:
            result = peer_read(args.node, args.lines)
    except (ValueError, RuntimeError, OSError) as error:
        result = {"ok": False, "error": str(error)}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1
