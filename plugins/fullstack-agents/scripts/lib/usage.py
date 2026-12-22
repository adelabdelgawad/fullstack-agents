"""Token usage, context fill, compactions and estimated cost read incrementally from agent transcripts."""
import calendar
import json
import os
import re
import threading
import time
from pathlib import Path

PRICE_FILE = Path(os.environ.get("FSA_PRICES") or Path.home() / ".config" / "fullstack-agents" / "prices.json")
DEFAULT_WINDOW = 200_000
SAMPLE_KEEP_S = 600
IDS_KEEP = 4096
BLOWOUT_FILL = 0.9
WARN_FILL = 0.8
HANDOFF_FILL = 0.85
HANDOFF_TOKENS = 200_000
PLAN_HANDOFF_TOKENS = 100_000
PERSIST = ("ino", "offset", "model", "context", "window", "compactions", "compact_pre", "compact_min", "started")
DEFAULT_PRICES = {
    "claude-fable-5-1": {"input": 10.0, "output": 50.0, "cache_read": 0.25, "window": 1_000_000},
    "claude-mythos-5-1": {"input": 10.0, "output": 50.0, "cache_read": 0.25, "window": 1_000_000},
    "claude-fable-5": {"input": 10.0, "output": 50.0, "cache_read": 1.0, "window": 1_000_000},
    "claude-opus-5-6": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "window": 1_000_000},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "window": 1_000_000},
    "claude-opus-5": {"input": 5.0, "output": 25.0, "cache_read": 0.5, "window": 1_000_000},
    "claude-opus-4": {"input": 5.0, "output": 25.0, "cache_read": 0.5, "window": 1_000_000},
    "claude-sonnet-5-6": {"input": 2.0, "output": 10.0, "cache_read": 0.1, "window": 1_000_000},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.1, "window": 1_000_000},
    "claude-sonnet-5": {"input": 2.0, "output": 10.0, "cache_read": 0.2, "window": 1_000_000},
    "claude-sonnet-4": {"input": 3.0, "output": 15.0, "cache_read": 0.3, "window": 1_000_000},
    "claude-haiku-5-5": {"input": 0.1, "output": 0.5, "cache_read": 0.01, "window": 1_000_000},
    "claude-haiku-4": {"input": 1.0, "output": 5.0, "cache_read": 0.1, "window": 200_000},
}
_CACHE, _LOCK = {}, threading.Lock()
USER_RE = re.compile(rb'"type":\s*"user"')
_PRICES = {"mtime": None, "table": DEFAULT_PRICES}

SECRET_RES = [
    (re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:.*?-----END [A-Z ]*PRIVATE KEY-----|[^\"]*)", re.DOTALL), rb"[redacted]"),
    (re.compile(rb"sk-ant-[A-Za-z0-9_-]{8,}"), rb"[redacted]"),
    (re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}"), rb"[redacted]"),
    (re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}"), rb"[redacted]"),
    (re.compile(rb"\bAKIA[0-9A-Z]{16}\b"), rb"[redacted]"),
    (re.compile(rb"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), rb"[redacted]"),
    (re.compile(rb"(?i)(\bbearer\s+)[A-Za-z0-9._~+/=-]{12,}"), rb"\1[redacted]"),
    (re.compile(rb"(\b[a-z][a-z0-9+.-]*://[^\s:/@\"'\\]*:)[^\s@/\"'\\]+@"), rb"\1[redacted]@"),
    (re.compile(rb"(?i)(\\?\"[a-z0-9_]*(?:secret|password|passwd|token|api_key|private_key)[a-z0-9_]*\\?\"\s*:\s*\\?\")"
                rb"[^\"\\]{6,}"), rb"\1[redacted]"),
    (re.compile(rb"(?i)(\b[A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*[=:]\s*)"
                rb"[^\s\"'\\,;]{6,}"), rb"\1[redacted]"),
]


def redact(body):
    """Bytes with secret-shaped strings replaced by [redacted]; JSON stays valid because no pattern spans a quote."""
    for pattern, repl in SECRET_RES:
        body = pattern.sub(repl, body)
    return body


def prices():
    try:
        mtime = PRICE_FILE.stat().st_mtime
    except OSError:
        mtime = None
    if mtime != _PRICES["mtime"]:
        table = dict(DEFAULT_PRICES)
        if mtime is not None:
            try:
                loaded = json.loads(PRICE_FILE.read_text())
                table.update({k: v for k, v in loaded.items() if isinstance(v, dict)})
            except (OSError, ValueError):
                pass
        _PRICES.update(mtime=mtime, table=table)
    return _PRICES["table"]


def price_of(model):
    table = prices()
    key = max((k for k in table if model and model.startswith(k)), key=len, default=None)
    return table.get(key) if key else None


def window_of(model, seen=0):
    window = (price_of(model) or {}).get("window") or DEFAULT_WINDOW
    return 1_000_000 if seen > window else window


def handoff_at(window, compact_min=0):
    """Context size that calls for a checkpoint: the lowest of the token cap, the window share and the smallest compaction share."""
    try:
        cap = int(os.environ.get("FSA_HANDOFF_TOKENS") or HANDOFF_TOKENS)
    except ValueError:
        cap = HANDOFF_TOKENS
    limits = [cap, int(window * HANDOFF_FILL)] + ([int(compact_min * HANDOFF_FILL)] if compact_min else [])
    return min(x for x in limits if x > 0)


def cost_of(model, t):
    p = price_of(model)
    if not p:
        return None
    rate = p["input"]
    return (t["input"] * rate + t["output"] * p["output"] + t["write_5m"] * rate * 1.25
            + t["write_1h"] * rate * 2 + t["cache_read"] * p.get("cache_read", rate * 0.1)) / 1e6


def _blank():
    return {"ino": None, "offset": 0, "ids": [], "seen": set(), "models": {}, "model": "", "context": 0,
            "window": 0, "compactions": 0, "compact_pre": 0, "compact_min": 0, "samples": [], "daily": {}, "codex_prev": {}, "agent": False,
            "started": False}


def _iso(ts):
    try:
        return calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return 0


def _zero():
    return {"input": 0, "output": 0, "write_5m": 0, "write_1h": 0, "cache_read": 0}


def _add(st, model, at, t):
    day = time.strftime("%Y-%m-%d", time.localtime(at or time.time()))
    for totals in (st["models"].setdefault(model, _zero()), st["daily"].setdefault(day, {}).setdefault(model, _zero())):
        for k, v in t.items():
            totals[k] += v
    st["samples"].append((at, t["input"] + t["output"] + t["write_5m"] + t["write_1h"] + t["cache_read"]))


def _claude_line(st, d):
    if d.get("type") == "user":
        st["started"] = True
        return
    if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
        meta = d.get("compactMetadata") or {}
        st["compactions"] += 1
        st["compact_pre"] = meta.get("preTokens") or st["compact_pre"]
        if meta.get("preTokens"):
            st["compact_min"] = min(st["compact_min"] or meta["preTokens"], meta["preTokens"])
        st["context"] = meta.get("postTokens") or 0
        return
    msg = d.get("message") or {}
    u = msg.get("usage")
    if d.get("type") != "assistant" or not isinstance(u, dict):
        return
    # A cleared session's transcript opens with a copy of the previous conversation's last reply: not this session's.
    if not st["started"]:
        return
    key = msg.get("id") or d.get("requestId") or d.get("uuid")
    if key in st["seen"]:
        return
    st["seen"].add(key)
    st["ids"].append(key)
    if len(st["ids"]) > IDS_KEEP:
        st["seen"].discard(st["ids"].pop(0))
    cc = u.get("cache_creation") or {}
    w1h = cc.get("ephemeral_1h_input_tokens") or 0
    t = {"input": u.get("input_tokens") or 0, "output": u.get("output_tokens") or 0,
         "write_1h": w1h, "write_5m": max((u.get("cache_creation_input_tokens") or 0) - w1h, 0),
         "cache_read": u.get("cache_read_input_tokens") or 0}
    model = msg.get("model") or st["model"]
    if model and not model.startswith("<"):
        st["model"] = model
    _add(st, st["model"], _iso(d.get("timestamp")), t)
    if st["agent"] or not d.get("isSidechain"):
        st["context"] = t["input"] + t["write_5m"] + t["write_1h"] + t["cache_read"]


def _codex_line(st, d):
    p = d.get("payload") or {}
    if d.get("type") == "turn_context" and isinstance(p.get("model"), str):
        st["model"] = p["model"]
        return
    if p.get("type") != "token_count" or not isinstance(p.get("info"), dict):
        return
    info = p["info"]
    last, total = info.get("last_token_usage") or {}, info.get("total_token_usage") or {}
    st["context"] = last.get("input_tokens") or 0
    st["window"] = info.get("model_context_window") or st["window"]
    cached = total.get("cached_input_tokens") or 0
    now_t = {"input": max((total.get("input_tokens") or 0) - cached, 0), "output": total.get("output_tokens") or 0,
             "write_5m": 0, "write_1h": total.get("cache_write_input_tokens") or 0, "cache_read": cached}
    prev = st["codex_prev"]
    delta = {k: max(v - prev.get(k, 0), 0) for k, v in now_t.items()}
    st["codex_prev"] = now_t
    if any(delta.values()):
        _add(st, st["model"], _iso(d.get("timestamp")), delta)


def new_tally():
    """Empty usage state for a caller that feeds transcript lines itself (tally_line)."""
    return {**_blank(), "started": True}


def tally_line(st, d, engine="claude"):
    """Account one parsed transcript line into a new_tally() state, deduping usage by message id."""
    try:
        (_codex_line if engine == "codex" else _claude_line)(st, d)
    except (AttributeError, TypeError):
        pass


def models_cost(models):
    """Estimated cost of per-model token totals; None when no model has a known price."""
    return _sum_costs([cost_of(m, t) for m, t in models.items()])


def _scan(path, engine):
    try:
        info = os.stat(path)
    except OSError:
        return None
    with _LOCK:
        st = _CACHE.get(str(path))
        if st is None or st["ino"] != info.st_ino or info.st_size < st["offset"]:
            st = _CACHE[str(path)] = _blank()
            st["ino"], st["agent"] = info.st_ino, engine == "claude-agent"
        if info.st_size == st["offset"]:
            return st
        with open(path, "rb") as f:
            f.seek(st["offset"])
            chunk = f.read(info.st_size - st["offset"])
        end = chunk.rfind(b"\n") + 1
        st["offset"] += end
        claude = engine != "codex"
        marks = (b'"usage"', b"compact_boundary") if claude else (b"token_count", b"turn_context")
        handle = _claude_line if claude else _codex_line
        for line in chunk[:end].splitlines():
            if not any(m in line for m in marks) and (st["started"] or not claude or not USER_RE.search(line)):
                continue
            try:
                handle(st, json.loads(line))
            except (ValueError, AttributeError, TypeError):
                continue
        cutoff = time.time() - SAMPLE_KEEP_S
        st["samples"] = [s for s in st["samples"] if s[0] >= cutoff]
        return st


def _summary(st, now):
    tokens = sum(sum(t.values()) for t in st["models"].values())
    costs = [cost_of(m, t) for m, t in st["models"].items()]
    cost = sum(c for c in costs if c is not None) if any(c is not None for c in costs) else None
    window = st["window"] or window_of(st["model"], st["context"])
    fill = min(st["context"] / window, 1.0) if window else 0.0
    handoff = handoff_at(window, st["compact_min"])
    return {"model": st["model"], "tokens": tokens, "cost": cost, "context": st["context"], "window": window,
            "fill": round(fill, 4), "compactions": st["compactions"], "compact_pre": st["compact_pre"],
            "handoff_at": handoff, "handoff": st["context"] >= handoff,
            "tpm": sum(n for at, n in st["samples"] if now - at <= 60),
            "today": _today(st, now), "blowout": st["compactions"] > 0 or fill >= BLOWOUT_FILL}


def _today(st, now):
    models = st["daily"].get(time.strftime("%Y-%m-%d", time.localtime(now)), {})
    costs = [c for c in (cost_of(m, t) for m, t in models.items()) if c is not None]
    return {"tokens": sum(sum(t.values()) for t in models.values()), "cost": sum(costs) if costs else None}


def _agent_label(meta):
    try:
        d = json.loads(meta.read_text())
    except (OSError, ValueError):
        return ""
    return " · ".join(x for x in (str(d.get("agentType", "")).split(":")[-1], d.get("description", "")) if x)


def _sum_costs(values):
    known = [v for v in values if v is not None]
    return sum(known) if known else None


def plan_handoff_at():
    """Context size from which a full-path task hands over once its plan is fixed; 0 disables it."""
    try:
        return int(os.environ.get("FSA_PLAN_HANDOFF_TOKENS") or PLAN_HANDOFF_TOKENS)
    except ValueError:
        return PLAN_HANDOFF_TOKENS


def t3_handoff(checkpoint, adopt=None):
    """Keep the visible T3 timeline while rotating the provider session."""
    first = f" Make `{adopt}` the first step in the queued message." if adopt else ""
    if os.environ.get("FSA_AUTO_HANDOFF") == "off":
        return f"In T3 automatic handoff is disabled. {checkpoint} Leave the chat intact and wait for explicit approval before queueing a handoff."
    return (f"In T3, wait for background work to finish and resolve outstanding approvals. {checkpoint} "
            "Use t3_thread_list to verify currentThreadId matches T3CODE_THREAD_ID. If IDs differ or this is a worker, do not send. Otherwise "
            "queue exactly one t3_thread_send to that same threadId with mode=\"queue\" and freshContext=true. "
            "Start message with # HANDOFF RESUME and include the request, constraints, approved plan, progress, "
            "absolute checkpoint and evidence paths, and next step." + first +
            " After confirmed queueing, end this turn without waiting. On resume read the checkpoint and continue. "
            "If unavailable or unconfirmed, stay in this chat and report the checkpoint. Never clear the chat, "
            "restart, open another thread or use plan mode for this handoff.")


def plan_handoff_line(context, adopt):
    if os.environ.get("T3CODE_THREAD_ID"):
        return (f"PLAN-HANDOFF: execution has started at {context:,} tokens. Only after plan approval, " +
                t3_handoff("Save the fixed plan with `fsa-task checkpoint`.", adopt))
    return (f"PLAN-HANDOFF: the plan is fixed and execution has started at {context:,} tokens of context. Execution does "
            "not need the investigation history. At the next safe point (no background agent, shell or worker run still "
            "going: a clear stops them), unless the user still has to approve the plan, "
            "hand over exactly as for HANDOFF: write the checkpoint (`fsa-task checkpoint`), then EnterPlanMode and "
            "ExitPlanMode with a resume plan whose first line is `# HANDOFF RESUME` (goal, the fixed plan, what is done, "
            f"the next step, absolute paths of the checkpoint and authoritative files). The plan's first step is `{adopt}`.")


def handoff_line(context, at, adopt=None, repeat=False):
    first = f" The plan's first step is `{adopt}`." if adopt else ""
    again = (" REPEATED: the handover is still not done. Start no new background agent, shell or worker run until it "
             "is; let the running ones finish (or stop them), then hand over at once." if repeat else "")
    if os.environ.get("T3CODE_THREAD_ID"):
        checkpoint = ("Write $FSA_CTO_DIR/CHECKPOINT.md via Bash." if os.environ.get("FSA_CTO") == "1" else
                      "Write `fsa-task checkpoint` for a bound ledger or save a checkpoint at an absolute path.")
        return (f"HANDOFF: context is at {context:,} tokens (checkpoint size {at:,}). " +
                t3_handoff(checkpoint, adopt) + again)
    return (f"HANDOFF: context is at {context:,} tokens (checkpoint size {at:,}). At the next safe point (no background "
            "agent, shell or worker run still going: a clear stops them), write the checkpoint (`fsa-task checkpoint` "
            "when a task ledger is bound, otherwise a file with an absolute path), then hand over: load EnterPlanMode "
            "and ExitPlanMode with ToolSearch when they are deferred, call EnterPlanMode, and submit with ExitPlanMode "
            "a short resume plan whose first line is `# HANDOFF RESUME` (goal, what is done, the next step, absolute "
            f"paths of the checkpoint and authoritative files).{first} \"Yes, clear context\" continues it in a fresh "
            "context; in a herdr pane the auto-handoff hook selects it. If the plan is kept in context or declined, "
            "continue; automatic compaction summarises the conversation, so reread the ledger, checkpoint and "
            "authoritative files when needed." + _cto_handoff() + again)


def _cto_handoff():
    """The CTO has Edit and Write disabled: it writes the plan file from Bash, which its write guard allows."""
    if os.environ.get("FSA_CTO") != "1":
        return ""
    return (" CTO: your checkpoint is $FSA_CTO_DIR/CHECKPOINT.md (your open requests stay in your request log). Edit "
            "and Write are off for you, so after EnterPlanMode write the resume plan with a Bash heredoc to the plan "
            "file path plan mode names (`cat > ~/.claude/plans/<name>.md <<'EOF'`), then call ExitPlanMode.")


def resume_scan(path, saved):
    """Lead context state advanced past a saved PERSIST subset; None when the transcript cannot be read."""
    st = _blank()
    st.update({k: saved[k] for k in PERSIST if k in saved})
    if "started" not in saved and saved.get("offset"):
        st["started"] = True  # state saved before this field existed was already past the first prompt
    with _LOCK:
        _CACHE[str(path)] = st
    st = _scan(path, "claude")
    return {k: st[k] for k in PERSIST} if st else None


def transcript_usage(path, engine="claude", now=None):
    """Usage summary of one transcript, or None when it cannot be read."""
    st = _scan(path, engine)
    return _summary(st, now or time.time()) if st else None


def session_usage(path, now=None):
    """Lead usage plus its subagents' tokens and cost; context fill stays the lead's own."""
    now = now or time.time()
    lead = transcript_usage(path, "claude", now)
    if not lead:
        return None
    agents = {}
    for log in sorted(Path(path).with_suffix("").glob("subagents/*.jsonl")):
        u = transcript_usage(log, "claude-agent", now)
        if u:
            u["label"] = _agent_label(log.with_name(log.stem + ".meta.json"))
            u["updated"] = log.stat().st_mtime
            agents[log.stem.removeprefix("agent-")] = u
    sub_cost = [a["cost"] for a in agents.values() if a["cost"] is not None]
    lead["agents"] = {k: {f: v[f] for f in ("model", "tokens", "cost", "fill", "compactions", "label", "updated")} for k, v in agents.items()}
    lead["agent_tokens"] = sum(a["tokens"] for a in agents.values())
    lead["agent_cost"] = sum(sub_cost) if sub_cost else None
    lead["total_cost"] = None if lead["cost"] is None and not sub_cost else (lead["cost"] or 0) + sum(sub_cost)
    lead["tpm"] += sum(a["tpm"] for a in agents.values())
    lead["today"] = {"tokens": lead["today"]["tokens"] + sum(a["today"]["tokens"] for a in agents.values()),
                     "cost": _sum_costs([lead["today"]["cost"]] + [a["today"]["cost"] for a in agents.values()])}
    return lead
