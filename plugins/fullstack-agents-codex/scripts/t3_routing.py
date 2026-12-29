"""Shared defaults for authorized FSA delegations on a T3 host."""
import hashlib
import json
import os
import re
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
    "review-complex": ("astra", "medium", "review"),
    "audit": ("opus", "medium", "review"),
    "operate": ("sol", "medium", "general"),
}
DEFAULTS = {task: alias for task, (alias, _, _) in ROUTES.items()}
WORKER_INSTANCES = {"codex": "codexWorker", "claudeAgent": "claudeWorker"}
SCOPES = ("default", "project", "session")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Beside a row's model file. Earlier releases read only the model file, so a rollback keeps working.
EFFORT_FILE, REFUSED_FILE = ".effort", ".refused"
# The header of every T3 brief. The child may have no FSA role, so the result contract travels in the brief.
BRIEF_LINES = """ROUTE: <task>
UNIT: <ledger row or deliverable>
REPORT: /absolute/path.md - put all evidence there; reply in at most 10 lines: status, files, checks owed, blockers, this path \
(a delivery audit replies with only its JSON verdict)"""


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


def codex_link(session_id):
    return locations(os.getcwd())["default"].with_name("codex-sessions") / hashlib.sha256(session_id.encode()).hexdigest()


def link_codex_session():
    """T3 names its thread only in a Codex session's shells, so a routing command there records it for the hooks."""
    thread, session = os.environ.get("T3CODE_THREAD_ID"), os.environ.get("CODEX_THREAD_ID")
    if not thread or not session or (codex_link(session).is_file() and codex_link(session).read_text() == thread):
        return
    try:
        _write(codex_link(session), thread)
    except OSError as error:  # a sandbox without write access to the home may still read its route
        print(f"Delegation stays refused: this session's T3 thread could not be recorded ({error}). Run this command once "
              "outside the sandbox, with approval.", file=sys.stderr)


def adopt_codex_session(session_id):
    """In a Codex hook, take the thread that session's shell recorded; False while the session's own routes are unknown."""
    if not os.environ.get("T3CODE_THREAD_ID") and session_id and codex_link(session_id).is_file():
        os.environ["T3CODE_THREAD_ID"] = codex_link(session_id).read_text()
    return bool(os.environ.get("T3CODE_THREAD_ID"))


def older_project(cwd):
    """The project folder of earlier releases, keyed by the exact directory; still read, never written."""
    return locations(cwd)["project"].with_name(hashlib.sha256(str(Path(cwd).resolve()).encode()).hexdigest())


def choice(folder, scope, task):
    """(model, effort) stored for one row, or None. A choice an earlier release refused counts once its model is offered."""
    refused, path = folder / (task + REFUSED_FILE), folder / task
    words = refused.read_text().split() if refused.is_file() else []
    if not words or words[0] not in MODELS:
        if not path.is_file():
            return None
        level = folder / (task + EFFORT_FILE)
        words = [path.read_text().strip(), *(level.read_text().split() if level.is_file() else [])]
    model, effort = words[0], words[1] if len(words) > 1 else ROUTES[task][1]
    if model not in MODELS or effort not in EFFORTS:
        raise ValueError(f"Invalid {scope} route for {task}")
    return model, effort


def stored(folder, scope):
    return {task: found for task in DEFAULTS if (found := choice(folder, scope, task))}


def scope_folders(cwd, through="session"):
    for scope, folder in locations(cwd).items():
        if scope == "project":
            yield scope, older_project(cwd)
        yield scope, folder
        if scope == through:
            return


def effective(cwd, through="session"):
    rows = {task: (model, "FSA") for task, model in DEFAULTS.items()}
    for scope, folder in scope_folders(cwd, through):
        rows.update({task: (model, scope) for task, (model, _) in stored(folder, scope).items()})
    return rows


def efforts(cwd, through="session"):
    """{task: effort}; an effort is stored with its model, so a nearer model without one uses the row's default."""
    rows = {task: effort for task, (_, effort, _) in ROUTES.items()}
    for scope, folder in scope_folders(cwd, through):
        rows.update({task: effort for task, (_, effort) in stored(folder, scope).items()})
    return rows


def refused_choices(cwd):
    """Choices of the owner that this release still cannot apply, as (task, choice, scope)."""
    found = []
    for scope, folder in scope_folders(cwd):
        for task in DEFAULTS:
            path = folder / (task + REFUSED_FILE)
            text = path.read_text().strip() if path.is_file() else ""
            if text and text.split()[0] not in MODELS:
                found.append((task, text, scope))
    return found


def _write(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        tmp.write(text)
    os.replace(tmp.name, path)


def change(cwd, scope, task, model, effort=None):
    folder = locations(cwd).get(scope)
    if not folder or task not in DEFAULTS or effort not in (*EFFORTS, None):
        raise ValueError("Invalid scope, task or effort, or missing T3 thread")
    if model not in (*MODELS, None):
        if not re.fullmatch(r"[A-Za-z][\w.-]{0,63}", model):
            raise ValueError("Invalid model name")
        _write(folder / (task + REFUSED_FILE), " ".join(filter(None, (model, effort))))
        current = effective(cwd)[task][0]
        raise ValueError(f"NOT ACTIVE: this release has no model `{model}`. Recorded {task}={model} for the {scope}; it "
                         f"applies by itself once a release offers it. Until then {task} stays on {current}. "
                         "Tell the owner now.")
    for place in (folder, older_project(cwd)) if scope == "project" and model is None else (folder,):
        for suffix in ("", EFFORT_FILE, REFUSED_FILE) if model is None else (EFFORT_FILE, REFUSED_FILE):
            (place / (task + suffix)).unlink(missing_ok=True)
    if model:
        _write(folder / task, model)
        if effort:
            _write(folder / (task + EFFORT_FILE), effort)


def target(task, model, effort=None):
    _, default_effort, role = ROUTES[task]
    provider, slug = MODELS[model]
    option = "reasoningEffort" if provider == "codex" else "effort"
    return {"role": role, "interactionMode": "plan" if task == "plan" else "default",
            "target": {"providerInstanceId": provider, "model": slug, "options": {option: effort or default_effort}}}


def runs_children(provider, parent):
    return bool(parent) and provider.get("canRunChildTask") is True and (
        parent == provider["providerInstanceId"] or provider.get("canRunCrossProviderChildTask") is True)


def instances(builtin, capabilities):
    """The lean worker instance of the same driver when the host offers one that runs children, then the built-in."""
    rows = {row["providerInstanceId"]: row for row in capabilities["providers"]}
    worker = rows.get(WORKER_INSTANCES[builtin])
    driver = rows.get(builtin, {}).get("driverKind", builtin)
    usable = (worker and worker.get("driverKind") == driver
              and runs_children(worker, capabilities.get("inheritedProviderInstanceId")))
    return [row for row in (worker if usable else None, rows.get(builtin)) if row]


def offers(provider, model, options):
    entry = next((entry for entry in provider["models"] if entry["id"] == model), {})
    offered = {item["id"]: item.get("values", []) for item in entry.get("options", [])}
    return bool(entry) and all(value in offered.get(key, []) for key, value in options.items())


def checked_target(task, model, capabilities, effort=None):
    """Validate against the host's orchestrator_capabilities response before delegation."""
    request = target(task, model, effort)
    spec = request["target"]
    effort, = spec["options"].values()
    for provider in instances(spec["providerInstanceId"], capabilities):
        if not runs_children(provider, capabilities.get("inheritedProviderInstanceId")):
            raise ValueError(f"Child route disabled or unknown for {task}/{model}: {provider.get('constraints', [])}")
        if offers(provider, spec["model"], spec["options"]):
            spec.update(providerInstanceId=provider["providerInstanceId"], driverKind=provider["driverKind"])
            return request
    raise ValueError(f"Requested route unavailable: {task}/{model} with {effort} effort")


def local_route(cwd, task, provider, model=None):
    """(model, effort) for a local runner of `provider`; an explicit model off the table takes the row's default effort."""
    alias = effective(cwd)[task][0]
    actual, slug = MODELS[alias]
    if model and model not in (alias, slug):
        return model, ROUTES[task][1]
    if provider != actual:
        raise ValueError(f"{task} requires {actual}/{slug}. Use T3 delegation for this route.")
    return slug, efforts(cwd)[task]


def status(rows, levels):
    lines = ["| Task | Provider | Model | Effort | Source |", "|---|---|---|---|---|"]
    for task, (model, source) in rows.items():
        provider, slug = MODELS[model]
        engine = "Codex" if provider == "codex" else "Claude"
        lines.append(f"| {task.capitalize()} | {engine} | {slug} | {levels[task].title()} | {source} |")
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
                "status [default|project|session], set SCOPE TASK MODEL [EFFORT], reset [SCOPE [TASK]], models. "
                "Scopes: default/project/session. Models: astra/sol/luna/sonnet/haiku/opus. "
                f"Efforts: {'/'.join(EFFORTS)}. For /fsa alone show help. "
                "Only write on an explicit set/reset request. Return the resulting Markdown table.")
    if not os.environ.get("T3CODE_THREAD_ID"):
        return (f"In T3 keep the selected lead. For authorized delegation use python3 {script} target TASK "
                f"from the project root for {', '.join(ROUTES)}.")
    cwd = payload.get("cwd") or os.getcwd()
    rows = effective(cwd)
    groups = [",".join(t for t, (m, _) in rows.items() if m == model) + "=" + slug
              for model, (_, slug) in MODELS.items() if any(m == model for m, _ in rows.values())]
    levels = " ".join(f"{task}={effort}" for task, effort in efforts(cwd).items() if effort != "medium")
    refused = "".join(f" Owner choice {task}={choice} ({scope}) is NOT active: this release lacks the model. Tell the owner."
                      for task, choice, scope in refused_choices(cwd))
    return ("FSA Assisted defaults for authorized delegation only. Keep the selected lead. Explicit request overrides win. "
            + " ".join(groups) + f". All medium except {levels}. For T3 delegate_task use python3 " + script +
            " checked-target TASK [explicit alias [effort]] with orchestrator_capabilities JSON on stdin, and start the brief "
            "with these lines (plus `OWNER OVERRIDE: <his words>` for an explicit override): " + BRIEF_LINES.replace("\n", " | ")
            + " Never silently substitute." + refused)


def cli(args, cwd):
    link_codex_session()
    match args:
        case ["checked-target", task, *override] if task in DEFAULTS and len(override) <= 2:
            model = override[0] if override else effective(cwd)[task][0]
            if model not in MODELS:
                raise ValueError("Unrecognized model override")
            # A stored effort belongs to the stored model; another model starts from the row's default.
            level = override[1] if len(override) == 2 else efforts(cwd)[task] if model == effective(cwd)[task][0] else None
            return json.dumps(checked_target(task, model, json.load(sys.stdin), level))
        case ["target", task] if task in DEFAULTS:
            return json.dumps(target(task, effective(cwd)[task][0], efforts(cwd)[task]))
        case ["models"]:
            return "\n".join(f"{key}: {slug}" for key, (_, slug) in MODELS.items())
        case ["status", scope] if scope in SCOPES:
            rows = effective(cwd, scope)
            if scope == "session":
                rows = {k: v for k, v in rows.items() if v[1] == scope}
                if not rows:
                    return "No session overrides."
            return status(rows, efforts(cwd, scope))
        case ["status"]:
            pass
        case ["set", scope, task, model, *effort] if len(effort) <= 1:
            change(cwd, scope, task, model, *effort)
        case ["reset", *rest] if len(rest) <= 2:
            scope = rest[0] if rest else "session"
            for task in ([rest[1]] if len(rest) == 2 else DEFAULTS):
                change(cwd, scope, task, None)
        case _:
            raise ValueError("Use status [scope], models, set scope task model [effort], reset [scope [task]], or target task")
    return status(effective(cwd), efforts(cwd))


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
