#!/usr/bin/env python3
"""Codex lifecycle adapter: no classifier model, transcript scan or Claude hooks."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]


def shared_lib():
    """The bundle ships the shared helpers beside this script; the source tree keeps them in the plugin lib."""
    here = Path(__file__).resolve().parent
    lib = here if (here / "stop_guard.py").is_file() else here.parents[2] / "plugins/fullstack-agents/scripts/lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))


def guard():
    shared_lib()
    import stop_guard
    return stop_guard


def launcher_hint():
    """Claude audits run through the user's `cc` alias; a missing alias is relayed to the user up front."""
    shared_lib()
    import claude_cli
    try:
        claude_cli.argv()
        return ""
    except claude_cli.MissingAlias as error:
        return f"\n\nClaude launcher missing: {error} Tell the user this before any Claude audit."


def context(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def policy_addition(cwd):
    """The repo's configured policy profile text; empty when unset, one warning line when unknown or invalid."""
    root = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if root.returncode != 0:
        return ""
    shared_lib()
    import team_conf
    try:
        name = team_conf.get(root.stdout.strip(), "policy_profile")
    except team_conf.ConfError as error:
        return f"\n\nFullstack Agents policy profile invalid: {error}"
    if not name:
        return ""
    profile = BUNDLE / "policies" / f"{name}.md"
    if not profile.is_file():
        # Source tree: the policies directory still lives beside the plugin, not yet copied next to this script.
        profile = BUNDLE.parents[1] / "plugins/fullstack-agents/policies" / f"{name}.md"
    if not profile.is_file():
        return f"\n\nFullstack Agents policy profile unknown: {name}"
    return f"\n\nPolicy profile {name} (complete file: {profile}):\n" + profile.read_text()


def patch_paths(command):
    paths = []
    for line in command.splitlines():
        match = re.match(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", line)
        if match:
            paths.append(match[1])
    return paths


def post(payload):
    command = payload.get("tool_input", {}).get("command", "")
    root = Path(payload.get("cwd", ".")).resolve()
    messages = []
    failed = False
    for raw in dict.fromkeys(patch_paths(command)):
        path = (root / raw).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            continue
        if path.suffix not in {".py", ".rs"}:
            continue
        # Use the nearest service directory for tool configuration.
        service = path.parent
        while service != root and not any((service / marker).exists() for marker in ("pyproject.toml", "Cargo.toml")):
            service = service.parent
        tool = "ruff" if path.suffix == ".py" else "rustfmt"
        local = service / ".venv/bin" / tool
        executable = str(local) if local.is_file() else shutil.which(tool)
        if not executable:
            messages.append(f"{raw}: {tool} unavailable; explicit project validation still required.")
            continue
        # Never fetch tools or mutate formatting from a feedback hook.
        if tool == "ruff":
            args = [executable, "check", "--output-format", "concise", "--", str(path)]
        else:
            # cargo fmt supplies the correct project edition; no guessed edition.
            messages.append(f"{raw}: check only this file: rustfmt --check --edition <crate edition> {raw} (never a workspace-wide cargo fmt).")
            continue
        try:
            result = subprocess.run(args, cwd=service, capture_output=True, text=True, timeout=20)
            if result.returncode:
                failed = True
                messages.append(f"{raw}: lint failed\n" + (result.stdout + result.stderr)[-4000:])
        except (OSError, subprocess.TimeoutExpired) as error:
            failed = True
            messages.append(f"{raw}: validation incomplete: {error}")
    if messages:
        output = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n".join(messages)}}
        if failed:
            output.update({"decision": "block", "reason": "Fix the reported lint failures and revalidate before audit."})
        print(json.dumps(output))


ROUTING = ("Codex leads: reuse the cached scan and skills, route by service/lane, search before bounded reads. Follow "
           "fullstack-agents-task-flow: investigate, plan, implement, validate, bounded read-only Opus audit, scoped Codex "
           "repair. Pick the tier first: simple work keeps no records, medium work uses the native plan tool only, and complex "
           "work registers a repository ledger with scripts/tasks.py and records phases with scripts/phase.py; complete "
           "only when the work is done. Do not add approval rounds for already authorized work. Batch independent reads into "
           "one call; start every spawn_agent worker with fork_turns \"none\" and a self-contained brief.")

# Fraction of the model window past which each prompt carries the context-budget note.
BUDGET_SHARE = 0.5
TAIL_BYTES = 4 << 20


def context_usage(transcript):
    """(input tokens of the last model call, context window) from a Codex rollout tail; None when unrecorded."""
    try:
        with open(transcript, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - TAIL_BYTES))
            lines = handle.read().splitlines()
    except (OSError, TypeError):
        return None
    for line in reversed(lines):
        if b'"token_count"' not in line:
            continue
        try:
            info = json.loads(line)["payload"]["info"]
            return info["last_token_usage"]["input_tokens"], info["model_context_window"]
        except (ValueError, KeyError, TypeError):
            continue
    return None


def budget_note(transcript):
    usage = context_usage(transcript)
    if not usage or not usage[1] or usage[0] < usage[1] * BUDGET_SHARE:
        return ""
    used, window = usage[0] // 1000, usage[1] // 1000
    if os.environ.get("T3CODE_THREAD_ID"):
        shared_lib()
        from usage import t3_handoff
        return (f"Context budget: {used}k of {window}k tokens. If this starts a new deliverable or topic, " +
                t3_handoff("Save state with scripts/tasks.py checkpoint or an absolute checkpoint file.") +
                " For an ongoing deliverable continue in place with bounded reads.")
    return (f"Context budget: this session already carries {used}k of {window}k tokens, and every tool call re-sends "
            "all of it. If this prompt starts a new deliverable or topic, write a checkpoint with scripts/tasks.py "
            "checkpoint and ask the user to continue in a fresh session before doing the work. If it continues the "
            "current deliverable, put several reads in one call and give wide reads to a spawn_agent worker with "
            "fork_turns \"none\".")


def pre(payload):
    """Refuse a T3 delegation that is unclassified or differs from the routing table, as the Claude edition does."""
    shared_lib()
    import route_check
    import t3_routing
    try:
        known = t3_routing.adopt_codex_session(payload.get("session_id"))
        refusal, note = route_check.gate(payload)
        if not known and not note:
            refusal = ("[fullstack-agents] BLOCKED: this session's own routes are not known yet. Run `python3 "
                       f"{Path(t3_routing.__file__).resolve()} checked-target TASK` in this session's shell (outside "
                       "the sandbox, with approval, if it cannot write to the home), use its target, then delegate again.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        refusal, note = f"route_check: {error}", ""
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    if note:
        context("PreToolUse", note)
    return 0


WORKER = ("Fullstack Agents: this is a dispatched {role} run (FSA_ROLE={role}). Follow the {role} "
          "contract and brief in the prompt; the Codex-led workflow, phases, task lists and audits do not apply.")


def worker_hook(mode, payload, role):
    """A dispatched worker never receives lead doctrine and is never held open by the stop guard."""
    if mode == "start":
        text = WORKER.format(role=role)
        if role == "worker":
            shared_lib()
            import task_controls
            controls = task_controls.session_start_line(payload.get("cwd") or os.getcwd(), payload.get("session_id"))
            text += "\n" + controls if controls else ""
        context("SessionStart", text)
    elif mode == "prompt" and role == "worker":
        guard().record_prompt(payload)
    elif mode == "post":
        post(payload)
    elif mode not in ("prompt", "stop"):
        raise ValueError("unknown hook mode")
    return 0


def main():
    try:
        payload = json.load(sys.stdin)
        mode = sys.argv[1]
        if mode == "pre":
            return pre(payload)
        role = os.environ.get("FSA_ROLE")
        if role in {"implementer", "worker"}:
            return worker_hook(mode, payload, role)
        if mode == "start":
            resume = guard().continuation_line(payload.get("session_id"), payload.get("cwd"))
            launcher = launcher_hint() + ("\n" + resume if resume else "")
            profile = policy_addition(payload.get("cwd", os.getcwd()))
            if payload.get("source") in {"resume", "compact"}:
                shared_lib()
                import task_recovery
                from task_tracking import _binding_path
                session_id = payload.get("session_id")
                recovery = (task_recovery.resume(session_id, payload.get("cwd"), resume)
                            if session_id and _binding_path(session_id).exists() else "")
                launcher = launcher_hint() + ("\n" + recovery if recovery else "")
                context("SessionStart", f"Fullstack Agents bundle: {BUNDLE}. Reuse cached profiles and loaded skill sections. Codex leads; Claude audits bounded diffs and returns repair scope. Resume fullstack-agents-task-flow only for owned work. Respect current holds and required checks." + launcher + profile)
            else:
                context("SessionStart", f"Fullstack Agents bundle root: {BUNDLE}\n\n" + (BUNDLE / "AGENTS.md").read_text() + launcher + profile)
        elif mode == "prompt":
            prompt = payload.get("prompt", "")
            guard().record_prompt(payload)
            if any(marker in prompt for marker in ("SYSTEM NOTIFICATION - NOT USER INPUT", "<task-notification>")):
                return 0
            notes = [note for note in (budget_note(payload.get("transcript_path")),) if note]
            if len(prompt.split()) >= 6:
                notes.insert(0, ROUTING)
            shared_lib()
            import t3_routing
            routing = t3_routing.note(payload)
            if routing:
                notes.append(routing)
            if notes:
                context("UserPromptSubmit", "\n\n".join(notes))
        elif mode == "post":
            post(payload)
        elif mode == "stop":
            reason = guard().decide(payload.get("session_id"), payload.get("cwd"),
                                    payload.get("last_assistant_message"), "codex")
            if reason:
                print(json.dumps(reason if isinstance(reason, dict) else {"decision": "block", "reason": reason}))
        else:
            raise ValueError("unknown hook mode")
    except (ValueError, OSError, KeyError, IndexError, TypeError, ImportError) as error:
        print(f"Fullstack Agents hook incomplete: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
