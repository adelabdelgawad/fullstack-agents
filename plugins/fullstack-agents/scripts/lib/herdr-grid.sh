# Give each worker a tab in the workspace named for its session.
herdr_worker_pane() {
  local cwd=$1 worker=${2:-worker} name workspace pane
  set -o pipefail
  name=$(herdr api snapshot | python3 -I -c '
import json, os, re, sys
from pathlib import Path

lib, pane_id = sys.argv[1:]
snapshot = json.load(sys.stdin)["result"]["snapshot"]
pane = next(p for p in snapshot["panes"] if p["pane_id"] == pane_id)
agent = pane.get("agent_session") or {}
sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID") or agent.get("value")
name = ""
if sid and pane.get("agent") in (None, "claude"):
    sys.path.insert(0, lib)
    import scope_cards
    if scope_cards.SID.fullmatch(sid):
        import cto_usage
        try:
            name = scope_cards.name_from_transcript(cto_usage.transcript(sid))
        except OSError:
            pass
        name = name or (scope_cards.read(sid) or {}).get("name")
name = (name or "").strip() or (agent.get("title") or "").strip()
if not name:
    tab = next((t for t in snapshot["tabs"] if t["tab_id"] == pane.get("tab_id")), {})
    name = (tab.get("label") or "").strip()
    if re.fullmatch(r"(?:new )?(?:tab|shell|terminal|bash|zsh|fish|claude|codex)?[ #0-9-]*", name, re.I):
        folder = Path(pane.get("cwd") or os.getcwd()).name or "root"
        short = pane_id if len(pane_id) <= 16 else pane_id[-8:]
        name = f"{folder}-{short}"
print(name)
' "$(dirname "${BASH_SOURCE[0]}")" "$HERDR_PANE_ID") || {
    echo "herdr: cannot resolve session name for $HERDR_PANE_ID" >&2
    return 1
  }

  # Serialize first launches from this installation when flock is available.
  {
    if command -v flock >/dev/null; then
      flock 9 || return 1
    fi
    workspace=$(herdr workspace list | jq -er --arg name "$name" '
      [.result.workspaces[] | select(.label == $name) | .workspace_id][0] // ""') || {
      echo "herdr: cannot list workspaces for $name" >&2
      return 1
    }
    if [ -z "$workspace" ]; then
      workspace=$(herdr workspace create --cwd "$cwd" --label "$name" --no-focus |
        jq -er '.result.workspace.workspace_id | strings | select(length > 0)') || {
        echo "herdr: cannot create workspace $name" >&2
        return 1
      }
    fi
  } 9<"${BASH_SOURCE[0]}"
  pane=$(herdr tab create --workspace "$workspace" --label "$worker" --cwd "$cwd" --no-focus |
    jq -er '.result.root_pane.pane_id | strings | select(length > 0)') || {
    echo "herdr: cannot create worker tab $worker in $name" >&2
    return 1
  }
  printf '%s\n' "$pane"
}

# A pane id can be reused. Retain the terminal identity from before the run.
herdr_worker_terminal() {
  [ "${FSA_HERDR_AUTO_CLOSE:-1}" != 0 ] || return 0
  herdr pane get "$1" | jq -r '.result.pane.terminal_id // empty'
}
