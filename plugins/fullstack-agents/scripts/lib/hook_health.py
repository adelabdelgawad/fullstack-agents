#!/usr/bin/env python3
"""Are the FSA hooks of Claude and Codex really running? Five states per required hook:

  inactive   not installed, or switched off by the user
  installed  present, but the harness will not run it (Codex: not approved in /hooks; Claude: plugin or hooks disabled)
  trusted    allowed to run, no recent run seen
  executing  a run of this version inside the last 7 days left its heartbeat
  degraded   the last run failed, or some hooks run while others do not

Only a heartbeat written by the hook itself counts as a run: installation, trust and runs from a source tree never do.
Nothing here writes, copies or grants trust.

Usage: hook_health.py [claude|codex]      print the states, asking Codex now
       hook_health.py notice [SESSION]    one message when protection is missing, once per state and version
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from pathlib import Path

EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop")
CODEX_ID = "fullstack-agents-codex@"
CLAUDE_ID = "fullstack-agents@"
# Where a harness loads the plugin from; a run from any other place (a checkout, a test copy) is no proof.
INSTALLED = re.compile(r"/plugins/cache/|/fullstack-agents/releases/")
THROTTLE, GRACE, RECENT, KEPT = 60, 86400, 7 * 86400, 30 * 86400
QUERY_SECONDS, QUERY_RETRY, QUERY_AGAIN = 5, 3600, 86400
ALARMS = ("inactive", "installed", "degraded")


def state_dir():
    return Path(os.environ.get("FSA_HOOK_HEALTH_DIR") or Path.home() / ".local/state/fullstack-agents/hook-health")


def read_json(path):
    try:
        found = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=".tmp-", delete=False) as stream:
        json.dump(value, stream)
    os.replace(stream.name, path)


def own_version():
    """The version of the plugin this file was loaded from."""
    here = Path(__file__).resolve()
    for root, manifest in ((here.parents[1], ".codex-plugin/plugin.json"), (here.parents[2], ".claude-plugin/plugin.json")):
        if version := read_json(root / manifest).get("version"):
            return version
    return ""


def describe(error):
    """An exception as type and place only: its message could quote a prompt or a command."""
    trace = error.__traceback__
    while trace and trace.tb_next:
        trace = trace.tb_next
    place = f" at {Path(trace.tb_frame.f_code.co_filename).name}:{trace.tb_lineno}" if trace else ""
    return type(error).__name__ + place


# ---------------------------------------------------------------- written by the hooks


def counts_as_proof(source):
    """Only the installed plugin: a checkout, a project-local copy or a copy in the temporary folder is a test or not checked here."""
    return bool(INSTALLED.search(str(source))) and not source.is_relative_to(Path(tempfile.gettempdir()).resolve())


def beat_path(harness, event, version):
    return state_dir() / f"{harness}-{event}-{re.sub(r'[^A-Za-z0-9.+-]', '_', version)}.json"


def heartbeat(harness, event, version, error=""):
    """Record that a hook ran. Cheap and silent: at most one write a minute, and never a failure of the hook itself."""
    try:
        if not version or not (os.environ.get("FSA_HOOK_HEALTH_DIR") or counts_as_proof(Path(__file__).resolve())):
            return
        path, now = beat_path(harness, event, version), time.time()
        last = read_json(path)
        if last and last.get("error") == error and now - last.get("time", 0) < THROTTLE:
            return
        write_json(path, {"harness": harness, "event": event, "version": version, "first": last.get("first", now),
                          "time": now, "error": error[:200]})
        if not last:
            prune(harness, event, now)
    except (OSError, ValueError, TypeError):
        return


def prune(harness, event, now):
    for old in state_dir().glob(f"{harness}-{event}-*.json"):
        if now - old.stat().st_mtime > KEPT:
            old.unlink(missing_ok=True)


# ---------------------------------------------------------------- what each harness allows to run


def claude_allows():
    """(version, {event: inactive|installed|trusted}) from Claude's own settings. Claude has no trust step: enabled means allowed."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    plugins = read_json(home / "plugins/installed_plugins.json").get("plugins") or {}
    name, entries = next(((n, e) for n, e in plugins.items() if n.startswith(CLAUDE_ID) and e), ("", []))
    if not entries:
        return "", dict.fromkeys(EVENTS, "inactive")
    settings = read_json(home / "settings.json")
    enabled = (settings.get("enabledPlugins") or {}).get(name) is True and not settings.get("disableAllHooks")
    registered = read_json(Path(entries[0].get("installPath", "")) / "hooks/hooks.json").get("hooks") or {}
    return entries[0].get("version", ""), {
        event: "inactive" if event not in registered else "trusted" if enabled else "installed" for event in EVENTS}


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def codex_settings():
    """The part of Codex's configuration that concerns this plugin: (plugin entries, approval records, hooks feature)."""
    try:
        config = tomllib.loads((codex_home() / "config.toml").read_text())
    except (OSError, ValueError):
        return {}, {}, None
    plugins = {k: v for k, v in config.get("plugins", {}).items() if k.startswith(CODEX_ID)}
    records = {k: v for k, v in config.get("hooks", {}).get("state", {}).items() if k.startswith(CODEX_ID)}
    return plugins, records, config.get("features", {}).get("hooks")


def ask_codex(codex):
    """Codex's own answer about its hooks (app-server `hooks/list`, a read), or None when it does not come in time."""
    messages = ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "fsa-hook-health", "version": "1"}}},
                {"method": "initialized"}, {"id": 2, "method": "hooks/list", "params": {"cwds": [str(codex_home())]}})
    try:
        server = subprocess.Popen([codex, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None
    timer = threading.Timer(QUERY_SECONDS, server.kill)
    timer.start()
    try:
        server.stdin.write("".join(json.dumps(message) + "\n" for message in messages))
        server.stdin.flush()
        for line in server.stdout:
            answer = json.loads(line)
            if answer.get("id") == 2:
                return [hook for entry in answer["result"]["data"] for hook in entry["hooks"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    finally:
        timer.cancel()
        server.kill()
        server.wait()
        server.stdin.close()
        server.stdout.close()
    return None


def codex_state(hook):
    if not hook.get("enabled"):
        return "inactive"
    return "trusted" if hook.get("trustStatus") in ("trusted", "managed") else "installed"


def query_codex(codex, records):
    """{version, events, reason} as Codex sees the plugin now."""
    if any("trusted_content_hash" not in record for record in records.values() if "trusted_hash" in record):
        # Listing makes Codex adopt the present files for an approval recorded before it fingerprinted plugins.
        return {"version": "", "events": dict.fromkeys(EVENTS, "installed"), "reason": "approval from an older Codex: review it in /hooks"}
    hooks = ask_codex(codex)
    if hooks is None:
        return {"version": "", "events": dict.fromkeys(EVENTS, "installed"), "reason": "Codex did not answer, trust unknown", "failed": True}
    ours = {hook["eventName"].lower(): hook for hook in hooks if (hook.get("pluginId") or "").startswith(CODEX_ID)}
    source = next((Path(hook["sourcePath"]) for hook in ours.values()), None)
    version = read_json(source.parents[1] / ".codex-plugin/plugin.json").get("version", "") if source else ""
    local = source and not INSTALLED.search(str(source))
    return {"version": version, "reason": "project-local installation: whether its hooks run cannot be verified from here" if local else "",
            "events": {event: codex_state(ours[event.lower()]) if event.lower() in ours else "inactive" for event in EVENTS}}


def codex_key(codex, settings):
    """Changes whenever an approval, the content of what the hooks run, or Codex itself changes, so an unchanged host is asked once a day."""
    bundles = []
    for manifest in sorted((codex_home() / "plugins/cache").glob("*/fullstack-agents-codex/*/.codex-plugin/plugin.json")):
        root = manifest.parents[1]
        files = [manifest, *root.glob("*.json"), *root.glob("*.py"), *root.glob("hooks/**/*"), *root.glob("scripts/**/*")]
        bundles += [(str(path), hashlib.sha256(path.read_bytes()).hexdigest()) for path in sorted({*files})
                    if path.is_file() and "__pycache__" not in path.parts]
    binary = os.stat(codex)
    return hashlib.sha256(repr((os.path.realpath(codex), binary.st_size, binary.st_mtime_ns, str(codex_home()), settings, bundles)).encode()).hexdigest()


def codex_allows(fresh):
    settings = codex_settings()
    codex = shutil.which("codex")
    if not codex or not settings[0]:
        return {"version": "", "events": dict.fromkeys(EVENTS, "inactive"), "reason": "not installed"}
    path, key = state_dir() / "codex-trust.json", codex_key(codex, settings)
    known = read_json(path)
    age = time.time() - known.get("time", 0)
    if not fresh and known.get("key") == key and 0 <= age <= (QUERY_RETRY if known.get("failed") else QUERY_AGAIN):
        return known
    answer = query_codex(codex, settings[1])
    try:
        write_json(path, {**answer, "key": key, "time": time.time()})
    except OSError:
        pass  # a read-only home costs a second question, not the answer
    return answer


# ---------------------------------------------------------------- the verdict


def judge(allowed, beat, now):
    if allowed != "trusted" or not beat or now - beat.get("time", 0) > RECENT:
        return allowed
    return "degraded" if beat.get("error") else "executing"


def overall(states, oldest, now):
    """The weakest hook decides. A mix is degraded, except that a hook may stay unused for a day after the first run."""
    kinds = set(states.values())
    if len(kinds) == 1:
        return kinds.pop()
    if "degraded" in kinds or kinds & {"inactive", "installed"} and kinds & {"trusted", "executing"}:
        return "degraded"
    if kinds == {"trusted", "executing"}:
        return "degraded" if now - oldest > GRACE else "trusted"
    return "inactive"


def health(harness, fresh=False):
    """{harness, version, state, reason, hooks: {event: {state, seen, error}}}"""
    if harness == "codex":
        answer = codex_allows(fresh)
        version, allowed, reason = answer["version"], answer["events"], answer["reason"]
    else:
        (version, allowed), reason = claude_allows(), ""
    now = time.time()
    beats = {event: read_json(beat_path(harness, event, version)) if version else {} for event in EVENTS}
    states = {event: judge(allowed[event], beats[event], now) for event in EVENTS}
    oldest = min((beat.get("first", now) for beat in beats.values() if beat), default=now)
    return {"harness": harness, "version": version, "state": overall(states, oldest, now), "reason": reason,
            "hooks": {event: {"state": states[event], "seen": beats[event].get("time"), "error": beats[event].get("error", "")}
                      for event in EVENTS}}


def lines(report):
    """The report as text, one line per harness and one per hook."""
    def seen(row):
        return time.strftime("last run %Y-%m-%d %H:%M", time.localtime(row["seen"])) if row["seen"] else "no run of this version seen"
    head = f"{report['harness']} {report['version'] or '-'}: {report['state']}" + (f" ({report['reason']})" if report["reason"] else "")
    return [head, *(f"  {event}: {row['state']}, {seen(row)}" + (f", {row['error']}" if row["error"] else "")
                    for event, row in report["hooks"].items())]


def message(report):
    missing = [f"{event} {row['state']}" for event, row in report["hooks"].items() if row["state"] in ALARMS] or \
              [f"{event} never ran" for event, row in report["hooks"].items() if row["state"] == "trusted"]
    name = report["harness"].capitalize()
    fix = "In Codex, type /hooks, review the Fullstack Agents hooks and press t to approve them." if report["harness"] == "codex" \
        and any(row["state"] == "installed" for row in report["hooks"].values()) else \
        "Run `hook_health.py` from the plugin scripts for the details."
    return (f"Fullstack Agents protection in {name} is {report['state']} (version {report['version'] or 'unknown'}): "
            f"{', '.join(missing)}. {fix} Tell the user this once.")


def notice(session):
    """One message when required protection is missing, "" otherwise. A marker per harness, version and state keeps it single."""
    try:
        said = []
        for harness in ("claude", "codex"):
            report = health(harness)
            if report["state"] in ALARMS and not report["reason"].startswith(("not installed", "Codex did not")) \
                    and (report["version"] or report["reason"]):
                marker = state_dir() / f"said-{harness}-{report['version'] or 'unknown'}-{report['state']}"
                marker.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with open(marker, "x") as stream:
                        stream.write(str(session))
                except FileExistsError:
                    continue
                said.append(message(report))
            elif report["state"] in ("trusted", "executing"):
                for old in state_dir().glob(f"said-{harness}-*"):
                    if time.time() - old.stat().st_mtime > 86400:
                        old.unlink(missing_ok=True)
        return "\n".join(said)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def main(argv):
    if argv[:1] == ["notice"]:
        if text := notice(argv[1] if len(argv) > 1 else ""):
            print(text)
        return 0
    if argv and argv[0] not in ("claude", "codex"):
        print(__doc__, file=sys.stderr)
        return 2
    reports = [health(harness, fresh=True) for harness in argv[:1] or ("claude", "codex")]
    print("\n".join(line for report in reports for line in lines(report)))
    return 0 if all(report["state"] == "executing" for report in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
