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
    return f"\n\nPolicy profile {name}:\n" + profile.read_text()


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


IMPLEMENTER = ("Fullstack Agents: this is a dispatched implementer run (FSA_ROLE=implementer). Follow the implementer "
               "contract and brief in the prompt; the Codex-led workflow, phases, task lists and audits do not apply.")


def implementer_hook(mode, payload):
    """A dispatched implementer never receives lead doctrine and is never held open by the stop guard."""
    if mode == "start":
        context("SessionStart", IMPLEMENTER)
    elif mode == "post":
        post(payload)
    elif mode not in ("prompt", "stop"):
        raise ValueError("unknown hook mode")
    return 0


def main():
    try:
        payload = json.load(sys.stdin)
        mode = sys.argv[1]
        if os.environ.get("FSA_ROLE") == "implementer":
            return implementer_hook(mode, payload)
        if mode == "start":
            resume = guard().continuation_line(payload.get("session_id"), payload.get("cwd"))
            launcher = launcher_hint() + ("\n" + resume if resume else "")
            profile = policy_addition(payload.get("cwd", os.getcwd()))
            if payload.get("source") in {"resume", "compact"}:
                context("SessionStart", f"Fullstack Agents bundle: {BUNDLE}. Reuse cached profiles and loaded skill sections. Codex leads; Claude audits bounded diffs and returns repair scope. Resume fullstack-agents-task-flow; preserve existing authorization and run required checks." + launcher + profile)
            else:
                context("SessionStart", f"Fullstack Agents bundle root: {BUNDLE}\n\n" + (BUNDLE / "AGENTS.md").read_text() + launcher + profile)
        elif mode == "prompt":
            prompt = payload.get("prompt", "")
            guard().record_prompt(payload)
            if any(marker in prompt for marker in ("SYSTEM NOTIFICATION - NOT USER INPUT", "<task-notification>")):
                return 0
            if len(prompt.split()) < 6:
                return 0
            context("UserPromptSubmit", "Codex leads: reuse the cached scan and skills, route by service/lane, search before bounded reads. Follow fullstack-agents-task-flow: investigate, plan, implement, validate, bounded read-only Opus audit, scoped Codex repair. For implementation, record actual phase transitions with scripts/phase.py from this bundle and register a repository Markdown task list with scripts/tasks.py and update statuses for the dashboard Tasks section; complete only when the work is done. Do not add approval rounds for already authorized work.")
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
