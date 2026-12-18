# Give each worker a tab in the workspace named for its lead's tab.
herdr_worker_pane() {
  local cwd=$1 worker=${2:-worker} name workspace pane
  set -o pipefail
  name=$(herdr api snapshot | jq -er --arg id "$HERDR_PANE_ID" '
    .result.snapshot as $s |
    first($s.panes[] | select(.pane_id == $id)) as $p |
    first((($s.tabs[] | select(.tab_id == $p.tab_id)),
           ($s.workspaces[] | select(.workspace_id == $p.workspace_id)))
          | .label | strings | select(length > 0))') || {
    echo "herdr: cannot resolve session label for $HERDR_PANE_ID" >&2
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
