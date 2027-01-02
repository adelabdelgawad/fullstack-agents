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


def resources():
    shared_lib()
    import resource_hooks
    return resource_hooks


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


def t3_handoff_note(transcript):
    """The same-thread handover notice once a T3 session passes the shared handover size."""
    used = context_usage(transcript)
    if not used or not used[1]:
        return ""
    shared_lib()
    import usage
    from phase import configured_setting
    limit = configured_setting("model_auto_compact_token_limit")
    at = usage.handoff_at(used[1], limit if type(limit) is int and limit > 0 else 0)
    return usage.handoff_line(used[0], at) if used[0] >= at else ""


def budget_note(transcript):
    usage = context_usage(transcript)
    if not usage or not usage[1] or usage[0] < usage[1] * BUDGET_SHARE:
        return ""
    used, window = usage[0] // 1000, usage[1] // 1000
    return (f"Context budget: this session already carries {used}k of {window}k tokens, and every tool call re-sends "
            "all of it. If this prompt starts a new deliverable or topic, write a checkpoint with scripts/tasks.py "
            "checkpoint and ask the user to continue in a fresh session before doing the work. If it continues the "
            "current deliverable, put several reads in one call and give wide reads to a spawn_agent worker with "
            "fork_turns \"none\".")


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
    elif mode == "guard":
        return guard_hook(payload)
    return 0


def guard_hook(payload):
    """Before a shell command: exit 2 with the reason on stderr stops it. A check that fails stops only a removal (`unchecked`)."""
    rules = resources()
    refusal, note = rules.before_command(payload)
    beat("guard", trouble=getattr(rules, "trouble", str)())
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    if note:
        context("PreToolUse", note)
    return 0


# Used only when the shared helpers themselves cannot be loaded.
ANY_REMOVAL = re.compile(r"\b(?:rm|rmi|rmdir|unlink|shred|prune|down|drop\w*|remove|delete|clean|reset)\b|-delete|\bbranch\b", re.IGNORECASE)


def unchecked(raw, error):
    """The guard's answer when anything broke, before or inside the check: a removal must not slip through."""
    try:
        beat("guard", error)
        import command_risk
        hint = command_risk.REMOVAL_HINT
    except Exception:
        hint = ANY_REMOVAL
    if not hint.search(raw.replace("\\n", "\n")):
        return 0
    print("[fullstack-agents] BLOCKED: the resource check failed, so this removal cannot be verified. Tell the user; "
          "`hook_health.py codex` in the bundle's scripts shows the error.", file=sys.stderr)
    return 2


def start_hook(payload):
    resume = guard().continuation_line(payload.get("session_id"), payload.get("cwd"))
    launcher = launcher_hint() + ("\n" + resume if resume else "")
    profile = policy_addition(payload.get("cwd", os.getcwd()))
    if os.environ.get("T3CODE_THREAD_ID") or os.environ.get("T3CODE_HOME"):
        import t3_routing
        profile += "\n\n" + t3_routing.pointer()
    if payload.get("source") in {"resume", "compact"}:
        import task_recovery
        from task_tracking import _binding_path
        session_id = payload.get("session_id")
        recovery = (task_recovery.resume(session_id, payload.get("cwd"), resume)
                    if session_id and _binding_path(session_id).exists() else "")
        launcher = launcher_hint() + ("\n" + recovery if recovery else "")
        context("SessionStart", f"Fullstack Agents bundle: {BUNDLE}. Reuse cached profiles and loaded skill sections. Codex leads; Claude audits bounded diffs and returns repair scope. Resume fullstack-agents-task-flow only for owned work. Respect current holds and required checks." + launcher + profile)
    else:
        context("SessionStart", f"Fullstack Agents bundle root: {BUNDLE}\n\n" + (BUNDLE / "AGENTS.md").read_text() + launcher + profile)
    return 0


def prompt_hook(payload):
    prompt = payload.get("prompt", "")
    guard().record_prompt(payload)
    if any(marker in prompt for marker in ("SYSTEM NOTIFICATION - NOT USER INPUT", "<task-notification>")):
        return 0
    transcript = payload.get("transcript_path")
    if os.environ.get("T3CODE_THREAD_ID"):
        budget = t3_handoff_note(transcript)
    else:
        budget = "" if os.environ.get("T3CODE_HOME") else budget_note(transcript)
    import t3_routing
    disk = resources().codex_disk_note(payload.get("session_id"), payload.get("cwd") or os.getcwd())
    notes = [note for note in (budget, t3_routing.note(payload), disk) if note]
    if notes:
        context("UserPromptSubmit", "\n\n".join(notes))
    return 0


def stop_hook(payload):
    reason = guard().decide(payload.get("session_id"), payload.get("cwd"), payload.get("last_assistant_message"), "codex",
                            stop_hook_active=bool(payload.get("stop_hook_active")))
    if reason:
        print(json.dumps(reason if isinstance(reason, dict) else {"decision": "block", "reason": reason}))
    return 0


EVENTS = {"start": "SessionStart", "prompt": "UserPromptSubmit", "guard": "PreToolUse", "stop": "Stop"}
LEAD_HOOKS = {"start": start_hook, "prompt": prompt_hook, "guard": guard_hook, "stop": stop_hook}


def beat(mode, error=None, trouble=""):
    """Leave proof that this hook ran, or how it failed (hook_health.py)."""
    shared_lib()
    import hook_health
    hook_health.heartbeat("codex", EVENTS[mode], hook_health.own_version(), hook_health.describe(error) if error else trouble)


def run(mode, payload):
    role = os.environ.get("FSA_ROLE")
    if role in {"implementer", "worker"}:
        return worker_hook(mode, payload, role)
    shared_lib()
    if os.environ.get("T3CODE_HOME") or os.environ.get("T3CODE_THREAD_ID"):
        import t3_routing
        from task_tracking import thread_session
        if t3_routing.adopt_codex_session(payload.get("session_id")):
            payload["session_id"] = thread_session(payload.get("session_id"))
    return LEAD_HOOKS[mode](payload)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in EVENTS:
        print("Fullstack Agents hook incomplete: unknown hook mode", file=sys.stderr)
        return 1
    raw = ""
    try:
        raw = sys.stdin.read()
        code = run(mode, json.loads(raw))
        if mode != "guard":  # the guard records its own outcome, before it answers
            beat(mode, trouble=getattr(resources(), "trouble", str)())
        return code
    except Exception as error:  # the turn goes on; the failure must be visible in the hook's health
        if mode == "guard":
            return unchecked(raw, error)
        beat(mode, error)
        print(f"Fullstack Agents hook incomplete: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
