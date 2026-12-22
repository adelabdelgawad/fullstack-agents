"""The CTO's routing tools: score a request against scope cards, build the relayed message, start a scoped session.

See docs/CTO_ROUTER_DESIGN.md §4.3 (routing), §4.4 (relay and consent) and §4.7 (limits). The CTO's own requests
live in the coordination log of its folder (cto_session.cto_dir()); a relayed message carries `cto:R<n>` and the
user's verbatim words, and the receiving session's request capture checks both against that log (verify)."""
import argparse
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

import coordination_log
import cto_session
import cto_results
import scope_cards

MARKER = re.compile(r"\bcto:(R\d+)\b")
WORD = re.compile(r"[a-z0-9][a-z0-9_.-]*[a-z0-9]")
STOP = frozenset((
    "the", "and", "for", "with", "this", "that", "from", "into", "have", "has", "are", "was", "were", "will", "can",
    "not", "but", "you", "your", "our", "its", "please", "make", "sure", "also", "then", "than", "them", "they",
    "there", "what", "when", "where", "which", "who", "why", "how", "all", "any", "add", "fix", "new", "use", "get",
    "set", "run", "see", "now", "let", "only", "just", "more", "some", "each", "other", "about"))
STATUS = re.compile(r"^\s*(what('s| is| are)?|status|how('s| is| are)|which|show|list|is|are|any)\b.*"
                    r"\b(running|status|progress|doing|open|working|sessions?|state|done|stuck|waiting)\b", re.IGNORECASE | re.DOTALL)
LIVE_STATES = ("active", "idle")
MIN_SCORE = 3
AMBIGUOUS_RATIO = 0.75
STRONG, REPO, WEAK = 3, 2, 1
SPAWN_WAIT = 90.0


def max_sessions():
    try:
        return max(0, int(os.environ.get("FSA_CTO_MAX_SESSIONS", "6")))
    except ValueError:
        return 6


def words(text):
    return {w for w in WORD.findall(str(text or "").lower().replace("/", " ")) if len(w) > 2 and w not in STOP}


def _strong_words(card):
    paths = " ".join(str(p) for p in card.get("paths") or [])
    return words(" ".join([str(card.get("name") or "").replace("-", " "), str(card.get("name") or ""),
                           str(card.get("branch") or "").replace("-", " "), paths]))


def score(text, card):
    """Overlap of the request's words with the card: name, branch and key paths weigh STRONG, the repository name
    REPO (alone it is not a match: other sessions share the repository), the scope text and ledger title WEAK.
    Returns (score, shared words)."""
    asked = words(text)
    strong = asked & _strong_words(card)
    repo = (asked & words(Path(str(card.get("repository") or "")).name)) - strong
    weak = (asked & words(f"{card.get('scope', '')} {card.get('ledger_title', '')}")) - strong - repo
    return STRONG * len(strong) + REPO * len(repo) + WEAK * len(weak), sorted(strong | repo | weak)


def _routable(card):
    if card.get("role") == "worker":
        return False
    cto = str(cto_session.cto_dir())
    return card.get("state") in LIVE_STATES and card.get("name") != cto_session.NAME and card.get("cwd") != cto


def route(text, cards, busy=()):
    """Decide one job: status | match | new | ambiguous, with the scored candidates and a one-line reason."""
    if STATUS.match(text or ""):
        return {"decision": "status", "reason": "a question about state: answer from cards, ledgers and requests",
                "candidates": []}
    scored = sorted(({"session_id": c["session_id"], "name": c.get("name", ""), "score": s, "shared": shared,
                      "busy": c["session_id"] in busy} for c in cards if _routable(c)
                     for s, shared in [score(text, c)] if s), key=lambda r: -r["score"])
    top = [c for c in scored if c["score"] >= MIN_SCORE]
    if not top:
        return {"decision": "new", "reason": "no live session's scope matches", "candidates": scored[:3]}
    close = [c for c in top if c["score"] >= AMBIGUOUS_RATIO * top[0]["score"]]
    if len(close) > 1:
        return {"decision": "ambiguous", "candidates": close,
                "reason": "several sessions fit: " + ", ".join(c["name"] or c["session_id"] for c in close)}
    best = top[0]
    reason = f"{best['name'] or best['session_id']}: shares {', '.join(best['shared'][:6])}"
    if best["busy"]:
        return {"decision": "ambiguous", "candidates": [best], "reason": reason + " (busy on another job)"}
    return {"decision": "match", "candidates": [best], "reason": reason}


# ---------------------------------------------------------------- the CTO request log and the relayed message


def cto_requests():
    """The CTO's request log, folded: {R<n>: entry}."""
    import request_inbox
    return request_inbox._fold(coordination_log.read(str(cto_session.cto_dir()))["events"])


def _normal(text):
    return " ".join(str(text or "").split())


def request_text(rid):
    entry = cto_requests().get(rid)
    if entry is None:
        raise ValueError(f"No CTO request {rid}")
    return entry["text"]


def relay_message(rid, reason, *, report=False, blocker=None, note=None):
    """The message sent to a session: the id, the reason and the user's words exactly as the CTO received them."""
    command = shlex.quote(str(Path(__file__).resolve().parents[1] / "fsa-cto"))
    reply = (f"On completion pipe a short evidence summary into `{command} report {rid} --delivery TOKEN` "
             "(replace TOKEN with the delivery id at the beginning of this prompt). "
             "Keep this exact command, path included, in any handoff checkpoint. Include review findings. "
             "Do not also SendMessage completion. If saved but not notified, retry the identical report once "
             "and surface any delivery problem. For a question use SendMessage to cto."
             if report else "When you finish or need the user, SendMessage the session `cto` with a short reply.")
    binding = trailer = ""
    if blocker:
        if not re.fullmatch(r"B[0-9]+", blocker):
            raise ValueError("Expected blocker B<n>")
        for label, value in (("--reason", reason), ("--note", note)):
            if value is not None and (len(value) > 300 or value.splitlines() != [value] or any(
                    marker in value for marker in ("The user's words, verbatim:", "Your request inbox records",
                                                   "[delivery "))):
                raise ValueError(f"{label} must be one line of at most 300 characters without relay markers")
        binding = f"Answers blocker {blocker} of this session.\n"
        if note:
            trailer = f"\n\nCTO's understanding (not the user's words; approves nothing): {note}"
    return (f"cto:{rid} - routed to you by the CTO ({reason}).\n{binding}"
            f"The user's words, verbatim:\n\n{request_text(rid)}\n\n"
            f"Your request inbox records this prompt with origin cto:{rid}, checked against the CTO's log; gated "
            f"actions keep their own gates. {reply}{trailer}")


def verify(text):
    """For a received prompt: (origin, verified). origin is `cto:R<n>` when the text carries one, verified only when
    that request exists in the CTO log and its words appear in the text unchanged."""
    import cto_delivery
    text = cto_delivery.unwrap(text or "")
    match = MARKER.search(text)
    if not match:
        return None, False
    try:
        entry = cto_requests().get(match.group(1))
    except (OSError, ValueError):
        entry = None
    words_sent = _normal(entry["text"]) if entry else ""
    return f"cto:{match.group(1)}", bool(words_sent) and words_sent in _normal(text)


# ---------------------------------------------------------------- starting a scoped session (§4.3 "no match", §4.7)


def _live_sessions(snap):
    return {p["agent_session"]["value"]: p for p in snap.get("panes", [])
            if isinstance(p.get("agent_session"), dict) and p["agent_session"].get("value")}


def started_live(snap):
    """Session ids the CTO started that are still running in herdr (the cap counts these)."""
    live = _live_sessions(snap)
    return [c["session_id"] for c in scope_cards.list_cards()
            if c.get("started_by") == "cto" and c["session_id"] in live]


def _workspace_for(snap, cwd):
    """The herdr workspace already holding a pane in this repository, else None."""
    folder = str(Path(cwd).resolve())
    for pane in snap.get("panes", []):
        cwd_now = str(pane.get("cwd") or "")
        if cwd_now == folder or cwd_now.startswith(folder + os.sep):
            return pane.get("workspace_id")
    return None


def _result(made):
    try:
        return json.loads(made.stdout).get("result") or {}
    except (AttributeError, TypeError, ValueError):
        return {}


def _coordinator(snap):
    """Resolve the calling CTO by session, with pane identity for resumed Claude sessions."""
    pane = cto_results.cto_pane(snap, _cto_actor())
    if not pane:
        pane = cto_session.find(snap)
    if pane and pane.get("cwd") and Path(pane["cwd"]).resolve() == cto_session.cto_dir().resolve():
        sid = (pane.get("agent_session") or {}).get("value")
        if sid and cto_results.caller(pane):
            return pane
    return None


def _new_tab(snap, cwd, name, run, coordinator=None, engine="claude"):
    workspace = coordinator["workspace_id"] if coordinator else _workspace_for(snap, cwd)
    if workspace is None:
        made = run("workspace", "create", "--cwd", cwd, "--label", Path(cwd).name, "--no-focus")
        if not cto_session._ok(made):
            raise RuntimeError(cto_session._error(made, "workspace create failed"))
        workspace = (_result(made).get("workspace") or {}).get("workspace_id") or _workspace_for(
            cto_session.snapshot(run) or {}, cwd)
    # A tab can inherit the workspace environment. The child is a project lead, never the CTO.
    env = ("--env", "FSA_CTO=0", "--env", "FSA_HANDOFF_TOKENS=") if coordinator else ()
    if engine == "claude-codex":
        env += ("--env", "FSA_LEAD_EDITS=none")
    made = run("tab", "create", "--workspace", str(workspace), "--cwd", cwd, "--label", name, *env, "--no-focus")
    pane = (_result(made).get("root_pane") or {}).get("pane_id")
    if not cto_session._ok(made) or not pane:
        raise RuntimeError(cto_session._error(made, "tab create failed"))
    return pane


def _wait_agent(pane, run, sleep, timeout):
    """The session id herdr detects in the pane once the agent has started, else None."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for sid, live in _live_sessions(cto_session.snapshot(run) or {}).items():
            if live.get("pane_id") == pane:
                return sid
        sleep(2)
    return None


def engine_note(model):
    command = shlex.quote(str(Path(__file__).resolve().parents[1] / "codex-task.sh"))
    return (f"[CTO engine · {model}] Codex implements, you scope, validate and revise. "
            f"Write the brief under docs/tasks/ and run `{command} --herdr implement <brief> --cto-model {model}`; "
            "never edit source yourself (FSA_LEAD_EDITS=none blocks it, and do not write files from the shell either). "
            "Audit the diff against the scope, rerun the tests yourself, send confirmed repairs back to Codex "
            "in a new brief (after two failed repairs, change the approach). Deploy, migration and production gates and team-board claims "
            "stay with you.")


def spawn(name, cwd, rid, scope, engine="claude", model=None, run=cto_session.run_herdr, sleep=time.sleep,
          timeout=SPAWN_WAIT):
    """Start the selected CLI in a new herdr tab in cwd, give it the relayed request as its first prompt and write its
    card (started_by cto). Refuses above FSA_CTO_MAX_SESSIONS live CTO-started sessions."""
    if engine not in ("claude", "codex", "claude-codex"):
        raise ValueError("--engine must be claude, codex or claude-codex")
    if engine != "claude":
        import agent_config
        import cto_models
        if model is None:
            model = "codex/" + agent_config.IMPLEMENTER_PRESETS["codex"][1]
        if not model.startswith("codex/"):
            raise ValueError("--engine codex requires --model codex/<slug>")
        cto_models.resolve(model)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", name or ""):
        raise ValueError("--name must be a short lowercase slug, e.g. ucm-templates")
    if not Path(cwd).is_dir():
        raise ValueError(f"No such folder: {cwd}")
    import cto_delivery
    import request_inbox as inbox
    inbox.require_spawnable(cto_delivery.root(), rid)
    snap = cto_session.snapshot(run)
    if snap is None:
        raise RuntimeError("herdr is not running")
    live = started_live(snap)
    if len(live) >= max_sessions():
        return {"ok": False, "state": "cap", "live": live,
                "error": f"{len(live)} CTO-started sessions are running (cap {max_sessions()}): ask which to retire"}
    coordinator = _coordinator(snap)
    dispatcher = coordinator["agent_session"]["value"] if coordinator else None
    message = relay_message(rid, f"new session for: {scope}", report=bool(dispatcher))
    if engine == "claude-codex":
        message += "\n\n" + engine_note(model)
    pane = _new_tab(snap, cwd, name, run, coordinator, engine)
    command = f"cc -n {name}"
    if engine == "codex":
        command = shlex.join(["codex", "-C", cwd, "-m", model.split("/", 1)[1],
                              "--dangerously-bypass-approvals-and-sandbox"])
    if not cto_session._ok(run("pane", "send-text", pane, command)) \
            or not cto_session._ok(run("pane", "send-keys", pane, "enter")):
        raise RuntimeError("could not type the start command")
    if engine == "codex":
        import cto_codex
        session_id, process = cto_codex.wait(pane, run, sleep, timeout)
    else:
        session_id = _wait_agent(pane, run, sleep, timeout)
    if session_id is None:
        return {"ok": False, "state": "no-agent", "pane_id": pane, "error": "Agent did not start in the new tab"}
    card = scope_cards.set_scope(session_id, cwd, scope, name=name, source="cto")
    if engine != "claude":
        card.update(engine=engine, engine_model=model)
    if engine == "codex":
        card.update(codex_pane=pane, codex_process=process)
    scope_cards.write({**card, "started_by": "cto", "requests": sorted({*card.get("requests", []), rid})})
    ns = argparse.Namespace(id=rid, as_class="queued", rows=None, note=scope, any_session=True,
                            session=dispatcher or _cto_actor(), to=session_id)
    inbox.cmd_classify(ns, cto_delivery.root())
    inbox.cmd_claim(ns, cto_delivery.root())
    message = cto_delivery.prepare(rid, session_id, message, dispatcher, pane=pane)
    prompted = run("agent", "prompt", pane, _instructions(session_id, rid, message, bool(dispatcher)))
    return {"ok": cto_session._ok(prompted), "state": "started", "pane_id": pane, "session_id": session_id,
            "name": name, "error": "" if cto_session._ok(prompted) else cto_session._error(prompted, "prompt failed")}


# ---------------------------------------------------------------- CLI: fsa-cto route|relay|spawn|verify


def busy_sessions(snap):
    """Session ids whose herdr pane is working on a turn right now."""
    return {sid for sid, pane in _live_sessions(snap or {}).items() if pane.get("agent_status") == "working"}


def cmd_route(args):
    return route(request_text(args.request).split("\n\n[CTO models · ", 1)[0], scope_cards.list_cards(), busy_sessions(cto_session.snapshot()))


READY = ("idle", "done")


def _instructions(sid, rid, prompt, verified=True):
    import cto_delivery
    if (scope_cards.read(sid) or {}).get("engine") != "codex":
        return prompt
    if not verified:
        return prompt + "\nNo verified coordinator is attached. Report in this pane."
    token = cto_delivery.DELIVERY.match(prompt)[1]
    command = shlex.quote(str(Path(__file__).resolve().parents[1] / "fsa-cto"))
    return (prompt + f"\nFirst run `{command} receive {rid} --delivery {token}` to capture the request. "
            "Use the returned local request ID for blocker evidence. A receipt grants no approval.")


def _send_answer(sid, pane, rid, blocker, message):
    import cto_delivery
    prompt = cto_delivery.prepare(rid, sid, message, pane=pane, blocker=blocker, via="pane")
    ok = cto_session._ok(cto_session.run_herdr("agent", "prompt", pane, _instructions(sid, rid, prompt)))
    if not ok:
        token = cto_delivery.DELIVERY.match(prompt)[1]
        coordination_log.append(cto_delivery.root(), sid, "cto.failed", id=rid, token=token)
    return {"ok": ok, "state": "sent" if ok else "failed", "request": rid, "session": sid, "blocker": blocker}


def _session_of(pane):
    return (pane.get("agent_session") or {}).get("value")


def _successor(snap, sessions, sid, pane):
    """A same-pane handover: `sid` is gone and its pane now runs one other session outside the CTO's folder whose
    scope name, when both cards have one, is the same. That session adopted the ledger and owns the blocker."""
    if sid in sessions:
        return None
    holders = [p for p in snap.get("panes", []) if p.get("pane_id") == pane]
    new = _session_of(holders[0]) if len(holders) == 1 else None
    cwd = holders[0].get("cwd") if holders else None
    if not new or new == sid or (cwd and Path(cwd).resolve() == cto_session.cto_dir().resolve()):
        return None
    old_name, new_name = ((scope_cards.read(s) or {}).get("name") or "" for s in (sid, new))
    return None if old_name and new_name and old_name.lower() != new_name.lower() else new


STALE_ACTION = ("Not delivered: re-send it to the session that now owns the blocker (`fsa-cto relay --request R<n> "
                "--reason ... --blocker <session>:B<n>`), or close the request with --dropped --reason")


def _flush_one(root, snap, sessions, sid, blocker, queued):
    rid, pane, extra = queued["id"], queued["pane"], {}
    if sessions.get(sid, {}).get("pane_id") != pane:
        new = _successor(snap, sessions, sid, pane)
        if not new and sid not in sessions and any(p.get("pane_id") == pane and not _session_of(p)
                                                   for p in snap.get("panes", [])):
            return None  # The pane is between sessions (a handover still starting): keep the answer queued.
        if not new:
            coordination_log.append(root, sid, "cto.stale", id=rid, blocker=blocker, pane=pane)
            return {"ok": False, "state": "stale", "request": rid, "session": sid, "blocker": blocker,
                    "action": STALE_ACTION}
        coordination_log.append(root, sid, "cto.retargeted", id=rid, blocker=blocker, pane=pane, to=new)
        coordination_log.append(root, new, "cto.queued", id=rid, blocker=blocker, pane=pane,
                                reason=queued["reason"], note=queued.get("note"))
        sid, extra = new, {"retargeted_from": sid}
    if sessions[sid].get("agent_status") not in READY:
        return {"ok": True, "state": "queued", "request": rid, "session": sid, "blocker": blocker, **extra} if extra else None
    result = _send_answer(sid, pane, rid, blocker, relay_message(rid, queued["reason"], blocker=blocker,
                                                                 note=queued.get("note")))
    if not result["ok"]:
        coordination_log.append(root, sid, "cto.queued", id=rid, blocker=blocker, pane=pane,
                                reason=queued["reason"], note=queued.get("note"))
    return {**result, **extra}


def _flush_answers(snap):
    """Send each queued answer whose target is idle; follow a same-pane handover to the new session; otherwise mark
    it stale, which keeps it listed (`cto_delivery.relays`) and blocks the CTO's Stop and the request's close."""
    if snap is None:
        return {"ok": False, "error": "herdr snapshot unavailable", "results": []}
    sessions, root = _live_sessions(snap), str(cto_session.cto_dir())
    import cto_delivery
    pending = cto_delivery.relays(coordination_log.read(root)["events"])["pending"]
    results = [r for (sid, blocker), queued in pending.items()
               if (r := _flush_one(root, snap, sessions, sid, blocker, queued))]
    return {"ok": all(r.get("ok", True) for r in results), "results": results}


def stop_check(session_id, stop_hook_active=False):
    """CTO Stop hook: flush queued answers (only from the real CTO pane), then block once while any relayed user
    answer is stale, so it is never dropped without the CTO and the user seeing it."""
    snap = cto_session.snapshot()
    pane = cto_results.cto_pane(snap, session_id) if snap and session_id else None
    if pane and cto_results.caller(pane):
        _flush_answers(snap)
    import cto_delivery
    stale = cto_delivery.relays(coordination_log.read(str(cto_session.cto_dir()))["events"])["stale"]
    if not stale or stop_hook_active:
        return None
    lines = "; ".join(f"{rid} -> {e['session']}:{blocker}" for (rid, blocker), e in stale.items())
    return (f"Undelivered relayed user answer(s): {lines}. The target session left its pane and no successor was "
            f"found. {STALE_ACTION}. Tell the user which answer is waiting.")


def cmd_relay(args):
    if args.flush and any(v is not None for v in (args.request, args.reason, args.blocker, args.note)):
        raise ValueError("Use relay --flush alone")
    if args.flush or args.blocker is not None:
        snap = cto_session.snapshot()
        if snap is None and args.flush:
            return _flush_answers(snap)
        if snap is None or _coordinator(snap) is None:
            raise ValueError("relay --blocker/--flush runs only in the CTO session")
    if args.flush:
        return _flush_answers(snap)
    if not args.request or not args.reason:
        raise ValueError("relay requires --request and --reason")
    if args.blocker is not None:
        target, _, blocker = args.blocker.rpartition(":")
        if not target or not blocker:
            raise ValueError("Expected --blocker <session>:B<n>")
        sid, _ = _target(target)
        message = relay_message(args.request, args.reason, blocker=blocker, note=args.note)
        live = _live_sessions(snap).get(sid, {})
        pane = live.get("pane_id")
        if not pane:
            raise ValueError(f"No live pane for {sid}")
        if live.get("agent_status") not in READY:
            coordination_log.append(str(cto_session.cto_dir()), sid, "cto.queued", id=args.request,
                                    blocker=blocker, pane=pane, reason=args.reason, note=args.note)
            return {"ok": True, "state": "queued", "request": args.request, "session": sid, "blocker": blocker}
        return _send_answer(sid, pane, args.request, blocker, message)
    if args.note is not None:
        raise ValueError("--note requires --blocker")
    return {"request": args.request, "message": relay_message(args.request, args.reason)}


def cmd_spawn(args):
    return spawn(args.name, str(Path(args.cwd).expanduser().resolve()), args.request, args.scope,
                 engine=args.engine, model=args.model)


def _target(name_or_id):
    """The session id and name a request goes to: a full session id, else the one scope card with that name."""
    import request_inbox
    if request_inbox.SESSION_ID_RE.match(name_or_id or ""):
        card = scope_cards.read(name_or_id) or {}
        return name_or_id, card.get("name") or name_or_id
    card = scope_cards.find(name_or_id)
    if not card:
        raise ValueError(f"No single session named {name_or_id!r}: pass its full session id")
    return card["session_id"], card.get("name") or name_or_id


def _cto_actor():
    import agent_config
    return agent_config.current_session() or "cto"


def cmd_dispatch(args):
    """relay + classify queued + claim --to in one call: prints the message to send and the session it goes to."""
    import request_inbox as inbox
    sid, name = _target(args.to)
    snap = cto_session.snapshot() or {}
    coordinator = _coordinator(snap)
    dispatcher = coordinator["agent_session"]["value"] if coordinator else None
    message = relay_message(args.request, args.reason, report=bool(dispatcher))
    root, actor = str(cto_session.cto_dir()), dispatcher or _cto_actor()
    ns = argparse.Namespace(id=args.request, as_class="queued", rows=None, note=args.note or args.reason,
                            session=actor, to=sid, any_session=True)
    inbox.cmd_classify(ns, root)
    inbox.cmd_claim(ns, root)
    import cto_delivery
    pane = _live_sessions(snap).get(sid, {}).get("pane_id")
    message = cto_delivery.prepare(args.request, sid, message, dispatcher, pane=pane)
    return {"request": args.request, "to": name, "session": sid, "message": _instructions(sid, args.request, message, bool(dispatcher))}


def cmd_close(args):
    """Close several of the CTO's requests at once (answered, finished, folded or withdrawn)."""
    if args.dropped and not (args.reason or "").strip():
        raise ValueError("--dropped requires --reason")
    import request_inbox as inbox
    root, actor = str(cto_session.cto_dir()), _cto_actor()
    if not args.dropped:
        import cto_delivery
        events = coordination_log.read(root)["events"]
        for rid in args.requests:
            cto_delivery.refuse_close(events, rid)
    closed = []
    for rid in args.requests:
        if cto_requests().get(rid, {}).get("class") == "unclassified":
            classification = args.as_class or ("cancel" if args.dropped else "answer")
            inbox.cmd_classify(argparse.Namespace(id=rid, as_class=classification, rows=None,
                                                  note=args.reason or "closed by CTO", session=actor,
                                                  any_session=True), root)
        done = argparse.Namespace(id=rid, dropped=args.dropped, reason=args.reason or "", session=actor,
                                  any_session=True)
        closed.append(inbox.cmd_done(done, root)["id"])
    return {"closed": closed}


def cmd_usage(args):
    import cto_usage
    return cto_usage.report(args.session)


def cmd_verify(args):
    text = sys.stdin.read() if args.text_file == "-" else Path(args.text_file).read_text(encoding="utf-8")
    origin, verified = verify(text)
    return {"origin": origin, "verified": verified}


def parser():
    import request_inbox
    top = argparse.ArgumentParser(prog="fsa-cto")
    sub = top.add_subparsers(dest="action", required=True)
    routing = sub.add_parser("route")
    routing.add_argument("--request", required=True)
    relay = sub.add_parser("relay")
    relay.add_argument("--request")
    relay.add_argument("--reason")
    relay.add_argument("--blocker")
    relay.add_argument("--note")
    relay.add_argument("--flush", action="store_true")
    start = sub.add_parser("spawn")
    start.add_argument("--engine", choices=("claude", "codex", "claude-codex"), default="claude")
    start.add_argument("--model")
    for flag in ("--name", "--cwd", "--request", "--scope"):
        start.add_argument(flag, required=True)
    check = sub.add_parser("verify")
    check.add_argument("--text-file", required=True)
    send = sub.add_parser("dispatch")
    send.add_argument("--request", required=True)
    send.add_argument("--reason", required=True)
    send.add_argument("--to", required=True, help="the target's full session id or its scope-card name")
    send.add_argument("--note", help="your understanding of the request (default: the reason)")
    close = sub.add_parser("close")
    close.add_argument("requests", nargs="+")
    close.add_argument("--reason")
    close.add_argument("--as", dest="as_class", choices=[v for v in request_inbox.AS_VALUES if v != "queued"])
    close.add_argument("--dropped", action="store_true")
    spend = sub.add_parser("usage")
    spend.add_argument("--session", help="a CTO session id (default: this session, else the newest CTO transcript)")
    return top


def main(argv):
    """argv without the program name. Prints one JSON object; exit 1 on a refused or failed action."""
    args = parser().parse_args(argv)
    handlers = {"route": cmd_route, "relay": cmd_relay, "spawn": cmd_spawn, "verify": cmd_verify,
                "dispatch": cmd_dispatch, "close": cmd_close, "usage": cmd_usage}
    try:
        result = handlers[args.action](args)
    except (ValueError, RuntimeError, OSError) as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok", True) else 1
