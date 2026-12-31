"""One requirements and release gate for both hosts. Existing v2 checks own test execution."""
import hashlib
import json
import re
from pathlib import Path

import request_inbox
import route_check
import task_evidence as evidence
import task_rules
import task_tracking as tasks


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def source(root, key, inbox):
    if key in inbox:
        record = inbox[key]
        require(not record["truncated"], f"{key} truncated; preserve the complete approved source")
        return record["text"]
    require(key.startswith("file:"), f"missing original request {key}")
    path = tasks._file(root, key[5:])
    return tasks._read(path, 32000)


def validate(root, items, block, contract, inbox):
    require(isinstance(contract, dict) and contract, "record the approved requirements with delivery --input")
    specs = block["deliverables"]
    rows = {i["id"] for i in items if not i.get("parent")}
    covered, sources = set(), {}
    require(rows and rows == set(specs), "every deliverable needs an acceptance spec")
    for rid, rule in contract.items():
        require(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", rid) and isinstance(rule, dict)
                and set(rule) == {"source", "quote", "row", "criterion", "implementation", "proof"},
                f"{rid}: expected source, quote, row, criterion, implementation and proof")
        key, row = rule["source"], rule["row"]
        if key not in sources:
            sources[key] = source(root, key, inbox)
        quote = rule["quote"]
        words = inbox[key]["own"] if key in inbox else sources[key]
        require(isinstance(quote, str) and quote.strip() and quote in words,
                f"{rid}: quote must be verbatim from {key}")
        require(row in rows, f"{rid}: missing deliverable {row}")
        spec = specs[row]
        criterion = next((c for c in spec["criteria"] if c["id"] == rule["criterion"]), None)
        require(criterion, f"{rid}: unknown criterion")
        covered.add((row, criterion["id"]))
        paths = evidence._str_list(rule["implementation"], "implementation")
        require(paths and set(paths) <= set(spec["scope"]["paths"]), f"{rid}: implementation outside checked scope")
        checkout = evidence._execution_root(root, spec["scope"])
        require(set(paths) <= set(evidence._scoped_files(checkout, paths))
                and all((checkout / p).is_file() for p in paths), f"{rid}: cite checked implementation files")
        proof = rule["proof"]
        require(isinstance(proof, dict) and proof, f"{rid}: specify applicable layers and scenario evidence")
        for layer, expected in proof.items():
            require(layer.strip() and isinstance(expected, dict) and set(expected) == {"check", "observed"}
                    and expected["check"] in criterion["checks"] and isinstance(expected["observed"], str)
                    and expected["observed"].strip(), f"{rid}/{layer}: link a check and an exact observed line")
            check = spec["checks"][expected["check"]]
            if layer in ("e2e", "runtime", "deployed", "production-ready"):
                require(check["method"] == "command", f"{rid}/{layer}: require an executed scenario")
            if layer == "e2e":
                require(re.fullmatch(r"E2E PASS [^\n]+", expected["observed"]),
                        f"{rid}: require named E2E PASS scenario output")
        if re.search(r"\b(e2e|end[- ]to[- ]end)\b", quote + " " + criterion["text"], re.I):
            require("e2e" in proof, f"{rid}: unit checks cannot stand in for end-to-end evidence")
    missing = [f"{r}/{c['id']}" for r in rows for c in specs[r]["criteria"] if (r, c["id"]) not in covered]
    require(not missing, "unmapped acceptance criteria: " + ", ".join(missing))
    return sources


def requests(root):
    return request_inbox.requests(root)


ADOPTED = re.compile(r"^- \S+ adopted by (\S+) from (\S+) \(", re.MULTILINE)


def lineage(text, data, session):
    """Every session whose prompts count for this ledger: the recorded ones, this one, and all it was handed over from."""
    found = {*data.get("sessions", []), session}
    for successor, source_session in reversed(ADOPTED.findall(text)):
        if successor in found:
            found.add(source_session)
    return found


def unmapped(inbox, data, sessions, sources):
    """User prompts after the last confirmation that the requirements neither cite nor record as an approval."""
    known = {*sources, *(entry["request"] for entry in data["changes"])}
    return [key for key, entry in inbox.items()
            if entry["session"] in sessions and entry["seq"] > data["watermark"] and key not in known]


def bind(args, root, items, block, text):
    contract = evidence._read_input(args.input)
    inbox = requests(root)
    sources = validate(root, items, block, contract, inbox)
    previous = block.get("delivery", {})
    prior = previous.get("requirements", {})
    hashes = {key: digest(text) for key, text in sources.items()}
    history = previous.get("changes", [])
    changed = [k for k, rule in prior.items() if contract.get(k) != rule
               or previous["sources"][rule["source"]] != hashes.get(rule["source"])]
    if changed:
        import stop_guard
        record = inbox.get(args.approval)
        require(record and not record["truncated"]
                and stop_guard._approves(record["own"])
                and record["seq"] > previous["watermark"] and record["session"] == args.session
                and all(re.search(r"\b" + re.escape(k) + r"\b", record["own"]) for k in changed)
                and args.reason and args.reason.strip() and args.reason.strip() in record["own"],
                "material change requires a later user approval naming changed IDs and quoting the decision")
        history = [*history, {"request": args.approval, "decision": args.reason,
                             "previous": {k: prior[k] for k in changed}}]
    sessions = sorted(lineage(text, previous, args.session))
    watermark = max((e["seq"] for e in inbox.values()), default=0)
    confirmed = previous.get("confirmed", [])
    later = unmapped(inbox, {**previous, "changes": history}, sessions, sources) if previous else []
    if later:
        require(args.reason and args.reason.strip(), f"later user requests {', '.join(later)} are not in the requirements; "
                "add them, or give --reason why the requirements already cover them")
        confirmed = [*confirmed, {"requests": later, "reason": args.reason.strip(), "session": args.session}]
    if contract == prior and not changed:
        previous.update(watermark=watermark, sessions=sessions, confirmed=confirmed)
        return
    for row in {rule["row"] for k, rule in contract.items() if k in changed or k not in prior}:
        spec = block["deliverables"][row]
        spec["results"] = {}
        spec.pop("completed", None)
    require(not block["runs"], "finish running checks before changing requirements")
    block["delivery"] = {"requirements": contract, "sources": hashes, "changes": history,
                         "sessions": sessions, "watermark": watermark, "confirmed": confirmed}


def packet(root, path, items, block, session):
    data = block.get("delivery", {})
    contract = data.get("requirements")
    inbox = requests(root)
    sources = validate(root, items, block, contract, inbox)
    require(data["sources"] == {k: digest(v) for k, v in sources.items()}, "original requirements changed")
    later = unmapped(inbox, data, lineage(tasks._read(path), data, session), sources)
    require(not later, f"later user request {', '.join(later)} is not in the requirements; add it, or run "
            "`delivery --input` again with --reason to confirm the requirements still cover it")
    require(not block["runs"], "checks still running")
    checks = {}
    for row, spec in block["deliverables"].items():
        report = evidence.build_report(root, block, row, path)
        require(report["ok"], evidence.render_report_text(report))
        for name in report["checks"]:
            check = spec["checks"][name]
            result = spec["results"][name]
            require(result["result"] == "pass" and result["evidence"],
                    f"{row}/{name}: a baseline or waiver cannot prove acceptance")
            if check["method"] == "command":
                require(result["executor"] == "tool" and result["exit"] == 0,
                        f"{row}/{name}: command was not executed successfully")
            checks[f"{row}/{name}"] = {"definition": check, "evidence": result["evidence"],
                                       "state": result["state_after"]["digest"],
                                       "environment": result.get("environment"), "run": result["finished_at"]}
    observations = {}
    for rid, rule in contract.items():
        for layer, proof in rule["proof"].items():
            result = checks[rule["row"] + "/" + proof["check"]]
            for entry in result["evidence"]:
                with Path(entry["path"]).open(errors="replace") as stream:
                    number = next((n for n, line in enumerate(stream, 1) if line.rstrip("\n") == proof["observed"]), None)
                if number:
                    observations[f"{rid}/{layer}"] = {"file": entry["path"], "line": number, "text": proof["observed"]}
                    break
            else:
                raise ValueError(f"{rid}/{layer}: requested observation missing from evidence")
    payload = {"observations": observations, "original": sources, "changes": data["changes"], "requirements": contract, "checks": checks,
               "criteria": {k: v["criteria"] for k, v in block["deliverables"].items()}}
    if data.get("confirmed"):
        payload["confirmed"] = [{**entry, "texts": {key: inbox[key]["text"] for key in entry["requests"]}}
                                for entry in data["confirmed"]]
    # The review stays valid while code, dependencies, commands and observations do: a rerun's log and time do not count.
    bound = {**payload, "observations": {key: seen["text"] for key, seen in observations.items()},
             "checks": {key: {k: check[k] for k in ("definition", "state", "environment")} for key, check in checks.items()}}
    return {"delivery_digest": digest(bound), **payload}


def validate_review(review, packet, session):
    require(review.get("delivery_digest") == packet["delivery_digest"], "missing or stale independent review")
    require(review.get("verdict") == "PASS" and review.get("findings") == [], "independent review did not pass")
    require(isinstance(review.get("reviewer"), str) and review["reviewer"].strip()
            and review["reviewer"].strip() != session, "independent reviewer required")
    coverage = review.get("coverage")
    require(isinstance(coverage, dict) and set(coverage) == set(packet["requirements"]),
            "independent review must cover every requirement")
    for rid, rule in packet["requirements"].items():
        require(isinstance(coverage[rid], str) and coverage[rid].strip()
                and any(p in coverage[rid] for p in rule["implementation"]),
                f"{rid}: missing independent implementation citation")
        require(all(f"{rid}/{layer}" in coverage[rid] for layer in rule["proof"]),
                f"{rid}: reviewer must cite each observed requirement/layer")


def _message_text(content):
    parts = [{"text": content}] if isinstance(content, str) else content or []
    return "\n".join(part["text"] for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str))


def _only_tool_results(content):
    return isinstance(content, list) and all(isinstance(part, dict) and part.get("type") == "tool_result"
                                             for part in content)


AGENT_BRIEF = "[T3 Code: the agent in T3 thread"
HOST_CONTEXT = ("# AGENTS.md instructions", "<environment_context>", "<user_instructions>")


def t3_child(rows):
    """(session id, first real user message, last answer) of a T3 child, from its Claude or Codex transcript."""
    child, brief, answer = "", None, ""
    for row in rows:
        payload = row.get("payload") or {}
        if row.get("type") == "session_meta":
            child = payload["id"]
        elif row.get("type") in ("user", "assistant") and not row.get("isSidechain"):
            child = row.get("sessionId") or child
        message = payload if payload.get("type") == "message" else row.get("message") or {}
        said = _message_text(message.get("content")) if not row.get("isSidechain") else ""
        host = row.get("isSidechain") or row.get("isMeta") or _only_tool_results(message.get("content")) \
            or (message is payload and said.startswith(HOST_CONTEXT))
        if message.get("role") == "user" and brief is None and not host:
            brief = said.strip()
        elif message.get("role") == "assistant" and said.strip():
            answer = said
    return child, brief or "", answer


def t3_review(path, current, sessions):
    child, brief, answer = t3_child(json.loads(line) for line in path.read_text().splitlines() if line.strip())
    require(child and path.stem.endswith(child) and brief.startswith(AGENT_BRIEF),
            "supply handoff.json, a diff-reviewer transcript or a T3 review child's transcript")
    route = route_check.ROUTE_LINE.search(brief)
    require(route and route[1] in ("audit", "review", "review-complex"),
            "the review brief must be sent with ROUTE: audit or ROUTE: review")
    require(child not in sessions, "independent reviewer required")
    require(current["delivery_digest"] in brief, "the review brief does not name this delivery digest")
    review = json.loads(answer)
    require(isinstance(review, dict), "the reviewer's last message must be the JSON verdict")
    return {**review, "reviewer": child}


def review_artifact(filename, current, session, sessions):
    path = Path(filename).resolve(strict=True)
    files = [path]
    if path.name == "handoff.json":
        reply, prompt = path.with_name("claude.json"), path.with_name("packet.txt")
        files.extend((reply, prompt))
        review = json.loads(path.read_text())
        response = json.loads(reply.read_text())
        submitted = json.loads(prompt.read_text().split("\n", 1)[-1])
        require(submitted["delivery"] == current and submitted["diff"].strip()
                and review.get("claims_verified_by_lead") is False
                and review["reviewer"].endswith("/" + path.parent.name)
                and response.get("session_id") and response["session_id"] != session
                and response.get("is_error") is False and response["structured_output"] ==
                {k: review[k] for k in ("verdict", "summary", "findings", "coverage")},
                "verdict does not match the auditor run")
    elif path.suffix == ".jsonl" and path.parent.name != "subagents":
        review = t3_review(path, current, sessions)
    else:
        require(path.suffix == ".jsonl" and path.parent.parent.name == session,
                "supply handoff.json, a diff-reviewer transcript or a T3 review child's transcript")
        meta = path.with_suffix(".meta.json")
        files.append(meta)
        require(json.loads(meta.read_text())["agentType"].split(":")[-1] == "diff-reviewer",
                "expected an independent diff-reviewer")
        messages = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        reply = next(m for m in reversed(messages) if m.get("type") == "assistant")
        review = json.loads(next(part["text"] for part in reversed(reply["message"]["content"])
                                 if part["type"] == "text"))
        require(reply.get("agentId") == review["reviewer"] and reply.get("isSidechain"),
                "verdict must be the reviewer's own response")
    validate_review(review, current, session)
    return {**{k: review[k] for k in ("delivery_digest", "verdict", "findings", "coverage", "reviewer")},
            "artifacts": {str(file): hashlib.sha256(file.read_bytes()).hexdigest() for file in files}}


def command(args, root, path):
    with tasks._lock(root, path):
        path, text = tasks._owned_text(args, root, path)
        require(tasks._format(text)[0] == "v2", "upgrade the legacy ledger before delivery")
        items, start, end = tasks._parse(text)
        block = evidence.load_block(text)
        if args.input:
            bind(args, root, items, block, text)
            action = "requirements"
        else:
            current = packet(root, path, items, block, args.session)
            if not args.review:
                return current
            try:
                block["delivery"]["review"] = review_artifact(
                    args.review, current, args.session, lineage(text, block["delivery"], args.session))
            except (StopIteration, IndexError, KeyError) as exc:
                raise ValueError("incomplete reviewer artifact") from exc
            action = "independent_review"
        evidence._write(path, text, items, start, end, block, [task_rules.log_line("", action)])
        return {"recorded": action, "requirements": list(block["delivery"]["requirements"])}


def final(root, path, session, text=None):
    text = tasks._read(path) if text is None else text
    require(tasks._format(text)[0] == "v2", "legacy status is not verification; upgrade and record evidence")
    items = tasks._parse(text)[0]
    require(items and all(i["status"] == "done" for i in items), "unfinished, skipped or canceled rows remain")
    import task_blockers
    if task_blockers.has_block(text):
        require(not any(b["status"] == "open" for b in task_blockers.load_block(text)["blockers"].values()),
                "open blockers remain")
    block = evidence.load_block(text)
    for item in items:
        if not item.get("parent"):
            require(block["deliverables"].get(item["id"], {}).get("completed"),
                    f"{item['id']}: no recorded done gate")
    current = packet(root, path, items, block, session)
    review = block["delivery"].get("review", {})
    validate_review(review, current, session)
    require(review.get("artifacts"), "missing review provenance")
    for name, expected in review["artifacts"].items():
        file = Path(name)
        require(file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == expected,
                "review artifact missing or changed")
    return current


def refusal(tracked, session, message=""):
    if not tracked or not tracked.get("file"):
        return "no registered evidence ledger"
    try:
        record, _ = tasks._load_binding(session)
        path = tasks._file(Path(record["root"]), record["file"])
        require(str(path) == tracked["file"], "ledger changed during verification")
        current = final(Path(record["root"]), path, session)
        layers = {layer for rule in current["requirements"].values() for layer in rule["proof"]}
        for stage, pattern in (("production-ready", r"production[- ]ready|ready for production"),
                               ("deployed", r"(?m)^(?:successfully )?deployed\b")):
            require(not re.search(pattern, message, re.I) or stage in layers, f"no {stage} evidence")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        return f"unverified delivery: {exc}"
    return None


def claims_completion(message):
    # A quoted span mentions a word ("Done" claims are checked); it never claims the work is finished.
    text = re.sub(r"\"[^\"\n]*\"|“[^”\n]*”", "", message or "")
    text = re.sub(r"[*#_\x60]", "", text).strip()
    # A progress count ("Completed tasks: 3 / 64") reports progress; it never claims the work is finished.
    text = re.sub(r"(?im)^[^\w\n]*(?:completed|done|finished) tasks?\s*[:=]?\s*\d+\s*(?:/|of)\s*\d+.*$", "", text)
    # A heading over a list of finished steps ("Done while waiting") names a period, not the whole work.
    text = re.sub(r"(?im)^[^\w\n]*(?:completed|done|finished) (?:so far|meanwhile|in the meantime|while (?:waiting|you|the)\b"
                  r"|(?:this|in this) (?:turn|session|step)\b|since (?:(?:the|my|our|your) )?(?:last|previous|handover|"
                  r"handoff|update|report|checkpoint|restart)\b)[^.!?;,\n]{0,40}:?[ \t]*$", "", text)
    if re.search(r"(?i)(?:^|\n)\W*(?:waiting on|blocked|paused): .*\Z", text):
        text = re.sub(r"(?im)^[^\w\n]*(?:completed|done|finished):?[ \t]*$(?=\n+[ \t]*(?:-|\d+\.) )", "", text)
    return bool(re.search(
        r"(?im)\bm\d+\s*[-–]\s*m\d+ (?:implemented and committed|complete[d]?)\b|"
        r"^(?:I(?: have|['’]ve)? (?:completed|finished)\b|all .*? (?:are |were )?(?:complete[d]?|done)$)|"
        r"^(?:[^\w\n]*)(?:(?:all |the |this )?(?:work|requirements|tasks?|implementation|milestones?|"
        r"delivery|project|everything|m\d+\s*[-–]\s*m\d+)(?: (?:is|are|now|has been|were))*[ .:—-]+)?"
        r"(?:(?:successfully )?deployed|done|complete[d]?|fully (?:implemented|verified)|production[- ]ready|implemented and committed)\b"
        r"|\b(?:all (?:requirements|milestones|tasks) (?:are )?(?:met|complete[d]?|verified)|ready for production)\b",
        text))
