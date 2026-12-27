"""Shared defaults for authorized FSA delegations on a T3 host."""
import hashlib
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coordination_log

MODELS = {
    "sol": ("codex", "gpt-6.2-sol"),
    "luna": ("codex", "gpt-6-luna"),
    "astra": ("codex", "gpt-6.3-astra"),
    "sonnet": ("claudeAgent", "claude-sonnet-5-6"),
    "haiku": ("claudeAgent", "claude-haiku-5-5"),
    "opus": ("claudeAgent", "claude-opus-5-6"),
}
# task: (model alias, effort, T3 role)
ROUTES = {
    "research": ("sol", "medium", "research"),
    "research-complex": ("astra", "medium", "research"),
    "plan": ("opus", "medium", "general"),
    "design": ("astra", "high", "design"),
    "code": ("sol", "medium", "implementation"),
    "code-complex": ("astra", "medium", "implementation"),
    "test": ("luna", "medium", "test"),
    "review": ("astra", "medium", "review"),
    "audit": ("opus", "medium", "review"),
    "operate": ("sol", "medium", "general"),
}
DEFAULTS = {task: alias for task, (alias, _, _) in ROUTES.items()}
WORKER_INSTANCES = {"codex": "codexWorker", "claudeAgent": "claudeWorker"}
SCOPES = ("default", "project", "session")
# A stored choice for the plain row also moves its complex row, unless that row has its own.
PLAIN_ROW = {"code-complex": "code", "research-complex": "research"}


def locations(cwd):
    def key(value):
        return hashlib.sha256(str(value).encode()).hexdigest()
    home = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3").resolve()
    base = Path.home() / ".fullstack-agents" / "t3-routing" / key(home)
    result = {"default": base / "default",
              "project": base / "projects" / key(coordination_log._project_root(cwd))}
    if thread := os.environ.get("T3CODE_THREAD_ID"):
        result["session"] = base / "threads" / key(thread)
    return result


def older_project(cwd):
    """The project folder of earlier releases, keyed by the exact directory; still read, never written."""
    return locations(cwd)["project"].with_name(hashlib.sha256(str(Path(cwd).resolve()).encode()).hexdigest())


def stored(folder, scope):
    rows = {}
    for task in DEFAULTS:
        path = folder / task
        if path.is_file():
            model = path.read_text().strip()
            if model not in MODELS:
                raise ValueError(f"Invalid {scope} route for {task}")
            rows[task] = (model, scope)
    return rows


def effective(cwd, through="session"):
    rows = {task: (model, "FSA") for task, model in DEFAULTS.items()}
    for scope, folder in locations(cwd).items():
        if scope == "project":
            rows.update(stored(older_project(cwd), scope))
        rows.update(stored(folder, scope))
        if scope == through:
            break
    for task, plain in PLAIN_ROW.items():
        if rows[task][1] == "FSA" and rows[plain][1] != "FSA":
            rows[task] = rows[plain]
    return rows


def change(cwd, scope, task, model):
    folder = locations(cwd).get(scope)
    if not folder or model not in (*MODELS, None) or task not in DEFAULTS:
        raise ValueError("Invalid scope, task or model, or missing T3 thread")
    if model is None:
        for place in (folder, older_project(cwd)) if scope == "project" else (folder,):
            (place / task).unlink(missing_ok=True)
        return
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
        tmp.write(model)
    os.replace(tmp.name, folder / task)


def target(task, model, effort=None):
    _, default_effort, role = ROUTES[task]
    provider, slug = MODELS[model]
    option = "reasoningEffort" if provider == "codex" else "effort"
    return {"role": role, "interactionMode": "plan" if task == "plan" else "default",
            "target": {"providerInstanceId": provider, "model": slug, "options": {option: effort or default_effort}}}


def runs_children(provider, parent):
    return bool(parent) and provider.get("canRunChildTask") is True and (
        parent == provider["providerInstanceId"] or provider.get("canRunCrossProviderChildTask") is True)


def instance(builtin, capabilities):
    """The lean worker instance of the same driver when the host offers one that runs children, else the built-in."""
    rows = {row["providerInstanceId"]: row for row in capabilities["providers"]}
    worker = rows.get(WORKER_INSTANCES[builtin])
    driver = rows.get(builtin, {}).get("driverKind", builtin)
    usable = (worker and worker.get("driverKind") == driver
              and runs_children(worker, capabilities.get("inheritedProviderInstanceId")))
    return worker["providerInstanceId"] if usable else builtin


def checked_target(task, model, capabilities, effort=None):
    """Validate against the host's orchestrator_capabilities response before delegation."""
    request = target(task, model, effort)
    spec = request["target"]
    effort, = spec["options"].values()
    spec["providerInstanceId"] = instance(spec["providerInstanceId"], capabilities)
    for provider in capabilities["providers"]:
        if provider["providerInstanceId"] != spec["providerInstanceId"]:
            continue
        if not runs_children(provider, capabilities.get("inheritedProviderInstanceId")):
            raise ValueError(f"Child route disabled or unknown for {task}/{model}: {provider.get('constraints', [])}")
        for entry in provider["models"]:
            if entry["id"] != spec["model"]:
                continue
            offered = {item["id"]: item.get("values", []) for item in entry.get("options", [])}
            if all(value in offered.get(key, []) for key, value in spec["options"].items()):
                spec["driverKind"] = provider["driverKind"]
                return request
    raise ValueError(f"Requested route unavailable: {task}/{model} with {effort} effort")


def local_model(cwd, task, provider):
    actual, slug = MODELS[effective(cwd)[task][0]]
    if provider != actual:
        raise ValueError(f"{task} requires {actual}/{slug}. Use T3 delegation for this route.")
    return slug


def status(rows):
    lines = ["| Task | Provider | Model | Effort | Source |", "|---|---|---|---|---|"]
    for task, (model, source) in rows.items():
        provider, slug = MODELS[model]
        engine = "Codex" if provider == "codex" else "Claude"
        lines.append(f"| {task.capitalize()} | {engine} | {slug} | {ROUTES[task][1].title()} | {source} |")
    return "\n".join(lines)


def note(payload):
    if not os.environ.get("T3CODE_THREAD_ID") and not os.environ.get("T3CODE_HOME"):
        return ""
    if payload.get("agent_id") or os.environ.get("FSA_IMPLEMENTER_RUN"):
        return ""
    script = shlex.quote(str(Path(__file__).resolve()))
    prompt = (payload.get("prompt") or "").strip()
    if prompt.lower().split()[:1] in (["/fsa"], ["fsa"]):
        return (f"FSA routing command. Use python3 {script} in the project root with validated arguments only: "
                "status [default|project|session], set SCOPE TASK MODEL, reset [SCOPE [TASK]], models. "
                "Scopes: default/project/session. Models: astra/sol/luna/sonnet/haiku/opus. For /fsa alone show help. "
                "Only write on an explicit set/reset request. Return the resulting Markdown table.")
    if not os.environ.get("T3CODE_THREAD_ID"):
        return (f"In T3 keep the selected lead. For authorized delegation use python3 {script} target TASK "
                f"from the project root for {', '.join(ROUTES)}.")
    rows = effective(payload.get("cwd") or os.getcwd())
    groups = [",".join(t for t, (m, _) in rows.items() if m == model) + "=" + slug
              for model, (_, slug) in MODELS.items() if any(m == model for m, _ in rows.values())]
    efforts = " ".join(f"{task}={effort}" for task, (_, effort, _) in ROUTES.items() if effort != "medium")
    return ("FSA Assisted defaults for authorized delegation only. Keep the selected lead. Explicit request overrides win. "
            + " ".join(groups) + f". All medium except {efforts}. For T3 delegate_task use python3 " + script +
            " checked-target TASK [explicit alias [effort]] with orchestrator_capabilities JSON on stdin, and start the brief "
            "with `ROUTE: TASK` (plus `OWNER OVERRIDE: <his words>` for an explicit override). Never silently substitute.")


def cli(args, cwd):
    match args:
        case ["checked-target", task, *override] if task in DEFAULTS and len(override) <= 2:
            model = override[0] if override else effective(cwd)[task][0]
            if model not in MODELS:
                raise ValueError("Unrecognized model override")
            return json.dumps(checked_target(task, model, json.load(sys.stdin), *override[1:]))
        case ["target", task] if task in DEFAULTS:
            return json.dumps(target(task, effective(cwd)[task][0]))
        case ["models"]:
            return "\n".join(f"{key}: {slug}" for key, (_, slug) in MODELS.items())
        case ["status", scope] if scope in SCOPES:
            rows = effective(cwd, scope)
            if scope == "session":
                rows = {k: v for k, v in rows.items() if v[1] == scope}
                if not rows:
                    return "No session overrides."
            return status(rows)
        case ["status"]:
            pass
        case ["set", scope, task, model]:
            change(cwd, scope, task, model)
        case ["reset", *rest] if len(rest) <= 2:
            scope = rest[0] if rest else "session"
            for task in ([rest[1]] if len(rest) == 2 else DEFAULTS):
                change(cwd, scope, task, None)
        case _:
            raise ValueError("Use status [scope], models, set scope task model, reset [scope [task]], or target task")
    return status(effective(cwd))


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["hook"]:
            text = note(json.load(sys.stdin))
            if text:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))
        else:
            print(cli(sys.argv[1:], os.getcwd()))
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))
