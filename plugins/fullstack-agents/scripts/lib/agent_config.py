"""Agent settings per session: implementer engine, engine models and subagent models.

The default (default.json) is copied into a session's own file when the session starts, so a later change
to the default reaches only new sessions. A missing key means the built-in default. Values are validated on
every read and write; nothing here is ever evaluated as shell.

CLI (hooks and the dispatcher):
  agent_config.py snapshot <sid>        copy the default into the session file unless it exists
  agent_config.py inherit <sid> <old>   copy the old session's settings over <sid> (a context handoff)
  agent_config.py env <sid>             KEY=value lines for codex-task.sh (only keys the session sets)
  agent_config.py check-model <engine/slug>   validate a model named for one run
  agent_config.py hook                  PreToolUse Agent|Task: set the configured subagent model
  agent_config.py implementer [--session <sid>] [codex|claude]
                                        show, or switch, a session's implementer and its implement model
                                        (default session: FSA_SESSION_PIN, then CLAUDE_CODE_SESSION_ID)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINES = ("claude", "codex", "grok")
SUBAGENT_MODELS = ("haiku", "sonnet", "opus", "fable")
# Config key -> (dispatcher env var, built-in default).
MODELS = {
    "claude_implement": ("FSA_CLAUDE_MODEL_IMPLEMENT", "claude-sonnet-5-6"),
    "codex_investigate": ("FSA_CODEX_MODEL_INVESTIGATE", "gpt-5.6-luna"),
    "codex_plan": ("FSA_CODEX_MODEL_PLAN", "gpt-5.6-sol"),
    "codex_implement": ("FSA_CODEX_MODEL_IMPLEMENT", "gpt-5.6-sol"),
    "grok_investigate": ("FSA_GROK_MODEL_INVESTIGATE", "xai/grok-4.7"),
    "grok_implement": ("FSA_GROK_MODEL_IMPLEMENT", "xai/grok-4.7"),
}
SUBAGENTS = {"bounded-extractor": "haiku", "test-runner": "haiku", "diff-reviewer": "sonnet", "web-researcher": "sonnet"}
BUILTIN = {"implementer": "codex", "models": {k: v[1] for k, v in MODELS.items()}, "grok_scan": False,
           "subagents": dict(SUBAGENTS)}
# Models offered per engine. Codex's own visible models (its model cache) replace the Codex list.
MODEL_CHOICES = {
    "claude": ["claude-sonnet-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-opus-5", "claude-opus-5-5",
               "claude-opus-5-6", "claude-haiku-5-5", "claude-fable-5-1"],
    "codex": ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna", "gpt-6.1-sol", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"],
    "grok": ["xai/grok-4.7", "xai/grok-4.6", "xai/grok-4.5", "xai/grok-4.3"],
}
# The implementer switch (/fullstack-agents:implementer): engine -> the
# implement model it sets. The one place this mapping lives. ENGINES keeps
# grok for the dispatcher (an IMPLEMENTER: grok brief line, FSA_IMPLEMENTER, a session saved by an earlier release);
# the switch offers only these two.
IMPLEMENTER_PRESETS = {"codex": ("codex_implement", "gpt-6.3-astra"), "claude": ("claude_implement", "claude-sonnet-5-6")}
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:\[\]-]{0,79}$")
SID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "fullstack-agents" / "agents"


def codex_models():
    """Model slugs Codex lists in its picker (~/.codex/models_cache.json), or [] when the cache is missing."""
    cache = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "models_cache.json"
    try:
        data = json.loads(cache.read_text())
    except (OSError, ValueError):
        return []
    models = data.get("models", data) if isinstance(data, dict) else data
    if not isinstance(models, list):
        return []
    return [m["slug"] for m in models if isinstance(m, dict) and m.get("visibility") == "list"
            and isinstance(m.get("slug"), str) and MODEL_RE.match(m["slug"])]


# The first plugin release whose dispatcher and hooks read these settings. A session pinned to an older release
# (scripts/lib/plugin-pin.sh) keeps dispatching through it, so its saved settings take effect only once it re-pins.
SETTINGS_SINCE = (3, 112, 0)


def pinned_release(sid):
    """The plugin version a session dispatches through (its pin), or None when it has no readable pin."""
    if not SID_RE.match(sid or ""):
        return None
    try:
        version = json.loads((config_dir().parent / "pins" / f"session-{sid}.json").read_text()).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return version if isinstance(version, str) and version else None


def settings_apply(version):
    """False only for a pinned release known to predate agent settings; an unknown version gets the benefit."""
    try:
        return tuple(int(x) for x in version.split(".")[:3]) >= SETTINGS_SINCE
    except (AttributeError, ValueError):
        return True


def model_choices():
    """Offered models per engine; an implementer preset's model is always offered for its engine."""
    choices = {**MODEL_CHOICES, "codex": codex_models() or MODEL_CHOICES["codex"]}
    for engine, (_, model) in IMPLEMENTER_PRESETS.items():
        if model not in choices[engine]:
            choices[engine] = [model, *choices[engine]]
    return choices


def path_of(sid=None):
    if sid is None:
        return config_dir() / "default.json"
    if not SID_RE.match(sid):
        raise ValueError("bad session id")
    return config_dir() / f"session-{sid}.json"


def validate(cfg):
    """A normalized copy holding only valid, non-empty settings; ValueError names the first bad one."""
    if not isinstance(cfg, dict):
        raise ValueError("settings must be an object")
    out = {}
    if cfg.get("implementer"):
        if cfg["implementer"] not in ENGINES:
            raise ValueError("implementer must be one of " + ", ".join(ENGINES))
        out["implementer"] = cfg["implementer"]
    models = {}
    for key, value in (cfg.get("models") or {}).items():
        if key not in MODELS:
            raise ValueError(f"unknown model setting {key}")
        if value:
            if not isinstance(value, str) or not MODEL_RE.match(value):
                raise ValueError(f"bad model name for {key}")
            models[key] = value
    if models:
        out["models"] = models
    if cfg.get("grok_scan") is not None:
        out["grok_scan"] = bool(cfg["grok_scan"])
    subagents = {}
    for name, value in (cfg.get("subagents") or {}).items():
        if name not in SUBAGENTS:
            raise ValueError(f"unknown subagent {name}")
        if value:
            if value not in SUBAGENT_MODELS:
                raise ValueError("subagent model must be one of " + ", ".join(SUBAGENT_MODELS))
            subagents[name] = value
    if subagents:
        out["subagents"] = subagents
    return out


def load(sid=None):
    """The saved settings, or None when there is no file (a session that predates the feature)."""
    try:
        return validate(json.loads(path_of(sid).read_text()))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}


def save(sid, cfg):
    clean = validate(cfg)
    target = path_of(sid)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".agents-")
    with os.fdopen(fd, "w") as fh:
        json.dump(clean, fh, indent=2)
    os.replace(tmp, target)
    return clean


def snapshot(sid):
    """Give a new session its own copy of the CTO default; an existing session file is never replaced."""
    if path_of(sid).exists():
        return load(sid)
    cfg = load() or {}
    if os.environ.get("T3CODE_THREAD_ID"):
        # Leave these routes live. Copying Office defaults would hide later T3 project and session changes.
        cfg.pop("implementer", None)
        for key in ("codex_implement", "codex_investigate", "codex_plan"):
            cfg.get("models", {}).pop(key, None)
        for key in ("diff-reviewer", "test-runner"):
            cfg.get("subagents", {}).pop(key, None)
    return save(sid, cfg)


def inherit(sid, from_sid):
    """A handoff session continues its predecessor: copy the predecessor's settings over the new session's.

    Returns the copied settings, or None (nothing changed) when the predecessor has no settings file."""
    cfg = load(from_sid)
    if cfg is None:
        return None
    return save(sid, cfg)


def implementer_models():
    """Engine -> the implement model its switch sets, for the Office's read-only model text."""
    return {engine: model for engine, (_, model) in IMPLEMENTER_PRESETS.items()}


def set_implementer(sid, engine):
    """Switch a session (None: the CTO default) to a preset implementer; every other setting is kept."""
    if not isinstance(engine, str) or engine not in IMPLEMENTER_PRESETS:
        raise ValueError("implementer must be one of " + ", ".join(IMPLEMENTER_PRESETS))
    key, model = IMPLEMENTER_PRESETS[engine]
    cfg = load(sid) or {}
    return save(sid, {**cfg, "implementer": engine, "models": {**(cfg.get("models") or {}), key: model}})


def current_session(environ=None):
    """The session a command runs in: the dispatcher's pin file name first (what codex-task.sh reads), then
    Claude Code's session id. None when neither is set."""
    environ = os.environ if environ is None else environ
    pin = environ.get("FSA_SESSION_PIN") or ""
    name = os.path.basename(pin)
    if name.startswith("session-") and name.endswith(".json"):
        return name[len("session-"):-len(".json")]
    return environ.get("CLAUDE_CODE_SESSION_ID") or environ.get("CLAUDE_SESSION_ID") or None


def describe_implementer(sid, cfg):
    """One line per fact: the session, its effective implementer and implement model, and whether they apply."""
    cfg = cfg or {}
    engine = cfg.get("implementer") or BUILTIN["implementer"]
    key = f"{engine}_implement"
    model = (cfg.get("models") or {}).get(key) or BUILTIN["models"].get(key, "n/a")
    lines = [f"session: {sid}", f"implementer: {engine}", f"implement model: {model}"]
    pinned = pinned_release(sid)
    if not settings_apply(pinned):
        lines.append(f"note: this session dispatches through plugin {pinned}, which ignores agent settings; "
                     "they apply once it resumes or hands off onto the installed release")
    return lines


def routed_implementer(args):
    """In T3 the implementer is the routing table's Code row; a switch sets this thread's override."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t3_routing
    root = os.environ.get("FSA_CODEX_ROOT") or subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or os.getcwd()
    if args:
        engine = args[0].strip().lower()
        if engine not in IMPLEMENTER_PRESETS:
            raise ValueError("implementer must be one of " + ", ".join(IMPLEMENTER_PRESETS))
        slug = IMPLEMENTER_PRESETS[engine][1]
        alias = next(name for name, (_, model) in t3_routing.MODELS.items() if model == slug)
        t3_routing.change(root, "session", "code", alias)
    alias, source = t3_routing.effective(root)["code"]
    provider, slug = t3_routing.MODELS[alias]
    return [f"implementer: {'codex' if provider == 'codex' else 'claude'}", f"implement model: {slug}",
            f"source: routing table ({source})"]


def implementer_cli(args):
    if os.environ.get("T3CODE_THREAD_ID") and args[:1] != ["--session"] and len(args) <= 1:
        try:
            print("\n".join(routed_implementer(args)))
        except (OSError, ValueError) as exc:
            print(f"agent_config: {exc}", file=sys.stderr)
            return 1
        return 0
    sid = None
    if args[:1] == ["--session"] and len(args) >= 2:
        sid, args = args[1], args[2:]
    sid = sid or current_session()
    if not sid or len(args) > 1:
        print("agent_config: usage: implementer [--session <sid>] [" + "|".join(IMPLEMENTER_PRESETS) + "]"
              + ("" if sid else " (no session id: set FSA_SESSION_PIN or CLAUDE_CODE_SESSION_ID)"), file=sys.stderr)
        return 2
    try:
        cfg = set_implementer(sid, args[0].strip().lower()) if args else load(sid)
    except (OSError, ValueError) as exc:
        print(f"agent_config: {exc}", file=sys.stderr)
        return 1
    print("\n".join(describe_implementer(sid, cfg)))
    return 0


def env_lines(cfg):
    lines = []
    if cfg.get("implementer"):
        lines.append(f"FSA_IMPLEMENTER={cfg['implementer']}")
    for key, value in (cfg.get("models") or {}).items():
        lines.append(f"{MODELS[key][0]}={value}")
    if "grok_scan" in cfg:
        lines.append(f"FSA_GROK_INVESTIGATE={1 if cfg['grok_scan'] else 0}")
    return lines


def hook_output(event, cfg):
    """PreToolUse result that sets the configured model on an Agent call, or None to leave it alone."""
    tool_input = event.get("tool_input") or {}
    name = str(tool_input.get("subagent_type") or "").split(":")[-1]
    model = (cfg.get("subagents") or {}).get(name)
    if not model or tool_input.get("model") == model:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                   "permissionDecisionReason": f"session agent settings: {name} runs on {model}",
                                   "updatedInput": {**tool_input, "model": model}}}


def check_model(selection):
    """Validate codex-task.sh's `--cto-model ENGINE/SLUG` against the offered models."""
    engine, _, slug = selection.partition("/")
    if engine not in IMPLEMENTER_PRESETS or not MODEL_RE.match(slug) or slug not in model_choices()[engine]:
        raise ValueError(f"unknown model {selection}")


def main(argv):
    if argv[:1] == ["hook"]:
        try:
            event = json.load(sys.stdin)
            out = hook_output(event, load(str(event.get("session_id") or "")) or {})
        except (ValueError, TypeError, AttributeError):
            return 0
        if out:
            print(json.dumps(out))
        return 0
    if argv[:1] == ["implementer"]:
        return implementer_cli(argv[1:])
    if len(argv) == 2 and argv[0] == "check-model":
        try:
            check_model(argv[1])
        except ValueError as exc:
            print(f"agent_config: {exc}", file=sys.stderr)
            return 1
        return 0
    if len(argv) == 3 and argv[0] == "inherit":
        try:
            cfg = inherit(argv[1], argv[2])
        except (OSError, ValueError) as exc:
            print(f"agent_config: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(cfg))
        return 0
    if len(argv) == 2 and argv[0] in ("snapshot", "env"):
        try:
            cfg = snapshot(argv[1]) if argv[0] == "snapshot" else load(argv[1]) or {}
        except (OSError, ValueError) as exc:
            print(f"agent_config: {exc}", file=sys.stderr)
            return 1
        if argv[0] == "env":
            print("\n".join(env_lines(cfg)))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
