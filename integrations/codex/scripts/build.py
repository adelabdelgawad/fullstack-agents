#!/usr/bin/env python3
"""Render a standalone Codex bundle from the shared Claude engineering content."""
import argparse
import ast
import hashlib
import json
import re
import shutil
import shlex
from pathlib import Path

PREFIX = "fullstack-agents-"

# This bootstrap lives inside the command, so it survives eviction of PLUGIN_ROOT.
HOOK_BOOTSTRAP = r"""import re, runpy, sys
from pathlib import Path
root = Path(sys.argv.pop(1))
versions = sorted(
    (p for p in root.parent.iterdir() if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", p.name)),
    key=lambda p: tuple(map(int, p.name.split("."))), reverse=True,
) if root.parent.is_dir() else []
script = next((p / "scripts/hook.py" for p in [root, *versions]
               if (p / "scripts/hook.py").is_file()), None)
if script is None:
    sys.exit("Fullstack Agents hook unavailable: reinstall the plugin or reload its cache")
sys.argv[0] = str(script)
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name="__main__")
"""


def hook_command(mode):
    return f'python3 -I -c {shlex.quote(HOOK_BOOTSTRAP)} "${{PLUGIN_ROOT}}" {mode}'


# event, hook.py mode, matcher, timeout
HOOKS = (("SessionStart", "start", "", 30), ("UserPromptSubmit", "prompt", "", 30), ("PreToolUse", "guard", "^Bash$", 30), ("Stop", "stop", "", 30))
STATUS = "Fullstack Agents Codex: "


def hook_group(mode, matcher, timeout, command):
    group = {"hooks": [{"type": "command", "command": command, "timeout": timeout, "statusMessage": STATUS + mode}]}
    return {**group, "matcher": matcher} if matcher else group


ADAPTER = Path(__file__).resolve().parents[1]
RELEASE = ADAPTER / "release.json"
SOURCE = ADAPTER.parents[1] / "plugins" / "fullstack-agents"
RUNTIME = """## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

"""

BARE_METAL_COORDINATION = """
Project execution bindings outrank the generic worktree rule above. When project
instructions bind bare-metal development to an existing checkout and branch, use
that same checkout and do not create another worktree. Resolve this binding before
branch or worktree decisions, including when the session starts in a stale default
checkout.
"""


def frontmatter(text):
    """The repository manifests use scalar, single-line names and descriptions."""
    if not text.startswith("---\n"):
        return {}, text
    header, body = text[4:].split("\n---\n", 1)
    fields = {}
    for line in header.splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key] = value.strip().strip("\"'")
    return fields, body.lstrip()


def manifest(name, description, body):
    # JSON-quoted strings are also valid YAML scalars.
    return f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n{body}"


def adapt(text, skill_names):
    text = text.replace("fullstack-agents:", PREFIX)
    for name in sorted(skill_names, key=len, reverse=True):
        text = text.replace(f"skills/{name}/", f"skills/{PREFIX}{name}/")
        text = text.replace(f"../{name}/", f"../{PREFIX}{name}/")
        # Bare cross-skill references are bundle paths, not local references.
        text = re.sub(r"(?<![\w/.-])" + re.escape(name) + r"/references/",
                      f"skills/{PREFIX}{name}/references/", text)
    text = text.replace("`Skill` tool", "skill file reader")
    text = text.replace("Skill tool", "skill file reader")
    text = text.replace("`TaskCreate`", "the lead's task tracker")
    text = text.replace("`TaskUpdate`", "the lead's task tracker")
    text = text.replace("Never use the Read tool on skill files.", "Read the skill file directly.")
    text = re.sub(r"\bClaude\b", "Codex", text)
    text = re.sub(r"\b(?:Sonnet|Haiku|Opus)(?:\s+\d+(?:\.\d+)*)?\b", "the configured Codex model", text)
    text = re.sub(r"`/(generate|review|analyze|scaffold|debug|optimize|validate|status)\b",
                  lambda match: "`$" + PREFIX + match[1], text)
    return text


def shared_section(name, title):
    """One section of the Claude skill, so an override never carries its own copy."""
    text = (SOURCE / "skills" / name / "SKILL.md").read_text()
    return re.search(rf"^## {re.escape(title)}\n.*?(?=^## |\Z)", text, re.S | re.M)[0].rstrip()


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


ADAPTER_SCRIPTS = ("hook.py", "handoff.py", "worker.py", "phase.py", "tasks.py")
LIB_ENTRIES = {
    "t3_routing", "task_tracking", "task_format", "task_evidence", "task_evidence_cli", "task_brief",
    "task_blockers", "prompt_history", "coordination_log", "request_inbox",
    "task_controls", "task_revisions", "deploy_hold", "liveness",
    "task_rules", "task_ownership", "task_checkpoint", "task_recovery", "stop_guard",
    "claude_cli", "team_conf", "code_map", "portable_lock", "procinfo", "code_map_joins", "usage", "resource_cli",
}


def imported_modules(path):
    for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                yield node.module.split(".")[0]
            else:
                yield from (alias.name for alias in node.names)


def copy_lib(scripts):
    modules = {path.stem: path for path in (SOURCE / "scripts/lib").glob("*.py")}
    pending = LIB_ENTRIES | {name for script in ADAPTER_SCRIPTS for name in imported_modules(ADAPTER / "scripts" / script)
                             if name in modules}
    copied = set()
    while pending:
        name = pending.pop()
        path = modules[name]
        shutil.copy2(path, scripts / path.name)
        copied.add(name)
        pending.update(dep for dep in imported_modules(path) if dep in modules and dep not in copied)


def render(output):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("build destination must be empty")
    skill_names = [p.name for p in sorted((SOURCE / "skills").iterdir()) if p.is_dir()]
    for name in skill_names:
        target = output / "skills" / (PREFIX + name)
        shutil.copytree(SOURCE / "skills" / name, target, ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"))
        for path in target.rglob("*.md"):
            metadata, body = frontmatter(path.read_text())
            if path.name == "SKILL.md":
                override = ADAPTER / "skills" / name / "SKILL.md"
                if override.exists():
                    body = re.sub(r"\{\{shared: (.+)\}\}", lambda m: adapt(shared_section(name, m[1]), skill_names).replace("fsa-task", "scripts/tasks.py"),
                                  override.read_text())
                    if name == "team-coordination":
                        body = body.rstrip() + "\n\n" + BARE_METAL_COORDINATION
                    path.write_text(body)
                else:
                    path.write_text(manifest(PREFIX + name,
                                             adapt(metadata["description"], skill_names),
                                             RUNTIME + adapt(body, skill_names)))
            else:
                path.write_text(adapt(path.read_text(), skill_names))

    agent_records = []
    for path in sorted((SOURCE / "agents").rglob("*.md")):
        metadata, body = frontmatter(path.read_text())
        relative = path.relative_to(SOURCE / "agents")
        name = PREFIX + metadata["name"]
        description = adapt(metadata["description"], skill_names)
        if path.stem == "fullstack-agent":
            # The entry point is the primary session, never a spawned lead.
            write(output / "agents" / relative, (ADAPTER / "AGENTS.md").read_text())
            continue
        if path.stem in {"web-researcher", "worker"}:
            # Claude-only: a Codex role cannot express web-researcher's web-only tools list, and a Codex child gets
            # its worker mode from FSA_ROLE in hook.py.
            continue
        body = RUNTIME + adapt(body, skill_names)
        write(output / "agents" / relative, body)
        instructions = (RUNTIME + f"Role: {description}\n\n"
                        f"Read `.codex/fullstack-agents/agents/{relative.as_posix()}` for the role's requirements, "
                        "using bounded ranges and only relevant examples. Work only on the parent's exact file list. "
                        "Return concise source evidence and saved check logs; do not take over planning or call the Claude auditor yourself.\n")
        role = {"name": name, "description": description, "developer_instructions": instructions}
        readonly = relative.parts[0] == "review" or path.stem in {"bounded-extractor", "diff-reviewer"}
        if path.stem == "bounded-extractor":
            role.update(model="gpt-6-luna", model_reasoning_effort="low")
        if readonly:
            role["sandbox_mode"] = "read-only"
        # Test-runner writes only logs; it needs inherited workspace permissions.
        role_text = "\n".join(f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in role.items()) + "\n"
        write(output / "roles" / f"{name}.toml", role_text)
        agent_records.append({"name": name, "source": str(relative), "read_only": readonly})

    workflow_names = []
    for path in sorted((SOURCE / "commands").glob("*.md")):
        metadata, body = frontmatter(path.read_text())
        body = adapt(body, skill_names)
        body = re.sub(r"/(review)\b", lambda match: "$" + PREFIX + match[1], body)
        write(output / "commands" / path.name, RUNTIME + body)
        name = PREFIX + path.stem
        workflow_names.append(name)
        if path.stem in skill_names:
            # debug already has a discipline skill; retain it and attach the workflow.
            skill = output / "skills" / name / "SKILL.md"
            skill.write_text(skill.read_text() + "\n## Workflow reference\n\nFor the explicit debugging workflow, read `references/workflow.md`.\n")
            write(skill.parent / "references" / "workflow.md", RUNTIME + body)
        else:
            write(output / "skills" / name / "SKILL.md",
                  manifest(name, adapt(metadata["description"], skill_names),
                           RUNTIME + f"## Workflow\n\nRead `references/workflow.md` for this workflow. "
                           "Use bounded sections and only the relevant target role. The Codex lead owns planning, "
                           "verification and the Claude audit handoff.\n"))
            write(output / "skills" / name / "references/workflow.md", body)
    shutil.copy2(ADAPTER / "AGENTS.md", output / "AGENTS.md")
    shutil.copy2(ADAPTER / "config.toml.example", output / "config.toml.example")
    (output / "scripts").mkdir(exist_ok=True)
    for name in ("validate.sh", *ADAPTER_SCRIPTS):
        shutil.copy2(ADAPTER / "scripts" / name, output / "scripts" / name)
    shutil.copy2(SOURCE / "scripts/fsa-sessions", output / "scripts/fsa-sessions")
    shutil.copy2(SOURCE / "scripts/fsa-resource", output / "scripts/fsa-resource")
    copy_lib(output / "scripts")
    shutil.copytree(SOURCE / "policies", output / "policies")
    for path in sorted((ADAPTER / "schemas").glob("*.json")):
        write(output / "schemas" / path.name, path.read_text())
    write(output / "hooks/hooks.json", json.dumps({"hooks": {
        event: [hook_group(mode, matcher, timeout, hook_command(mode))] for event, mode, matcher, timeout in HOOKS}}, indent=2) + "\n")
    inventory = {"edition": "codex-led-claude-audit", "skills": sorted(p.name for p in (output / "skills").iterdir()),
                 "workflows": workflow_names, "agents": agent_records}
    write(output / "inventory.json", json.dumps(inventory, indent=2) + "\n")
    # Normalize copied text so generated releases pass staged whitespace checks.
    for path in output.rglob("*"):
        if path.is_file() and path.suffix in {".md", ".py", ".sh", ".toml", ".json"}:
            text = path.read_text()
            clean = "\n".join(line.rstrip() for line in text.splitlines()).rstrip() + "\n"
            if clean != text:
                path.write_text(clean)
    write_manifest(output)
    return inventory


def content_digest(bundle):
    """Identity of a bundle apart from its manifest, over the files Codex itself fingerprints."""
    digest = hashlib.sha256()
    for path in sorted(bundle.rglob("*")):
        relative = path.relative_to(bundle).as_posix()
        if path.is_file() and "__pycache__" not in path.parts and relative != ".codex-plugin/plugin.json":
            digest.update(f"{relative}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return digest.hexdigest()


def write_manifest(output):
    """Codex drops the user's hook approval when any byte of the bundle changes, the version included. So a release that
    leaves the Codex content as it was keeps the version that content was first released with (release.json)."""
    released = json.loads(RELEASE.read_text()) if RELEASE.is_file() else {}
    same = released.get("content") == content_digest(output)
    version = released["version"] if same else json.loads((SOURCE / ".claude-plugin/plugin.json").read_text())["version"]
    plugin = {"name": "fullstack-agents-codex", "version": version,
              "description": "Codex-led Python/Rust/Next.js workflows with progressive skill loading and bounded Claude audit handoffs.",
              "author": {"name": "Adel Abdelgawad"}, "license": "MIT",
              "skills": "./skills/", "hooks": "./hooks/hooks.json"}
    write(output / ".codex-plugin/plugin.json", json.dumps(plugin, indent=2) + "\n")


def record_release(output):
    """Remember which version this content ships as; part of a release, never of an ordinary build."""
    version = json.loads((output / ".codex-plugin/plugin.json").read_text())["version"]
    write(RELEASE, json.dumps({"version": version, "content": content_digest(output)}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--record", action="store_true", help="release build: store its version and content in release.json")
    args = parser.parse_args()
    try:
        inventory = render(args.output)
        if args.record:
            record_release(args.output)
        print(f"Rendered {len(inventory['skills'])} skills and {len(inventory['agents'])} native roles in {args.output}")
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"build failed: {error}\n")


if __name__ == "__main__":
    main()
