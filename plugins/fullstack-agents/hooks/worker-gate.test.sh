#!/usr/bin/env bash
set -eu -o pipefail
gate="$(cd "$(dirname "$0")" && pwd)/worker-gate"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp"
unset T3CODE_THREAD_ID FSA_INPROCESS_AGENTS CLAUDE_PROJECT_DIR
repo="$tmp/test repo"
mkdir -p "$repo/.claude"
git -C "$repo" init -q

check() {
  local rc=0 output
  output=$(jq -nc --arg type "$2" --arg cwd "$repo" \
    '{cwd:$cwd,tool_input:{subagent_type:$type}}' | bash "$gate" 2>&1) || rc=$?
  if [ "$rc" != "$1" ]; then
    echo "FAIL $2 expected $1 got $rc $output" >&2
    exit 1
  fi
  if [ "$1" = 2 ]; then
    [[ "$output" == *"$3"* && "$output" == *"$4"* ]]
  fi
}

for kind in general-purpose "" Explore Plan fork claude fullstack-agents:test-runner; do
  check 2 "$kind" fsa-worker codex-task.sh
done
for kind in fullstack-agents:{bounded-extractor,diff-reviewer,web-researcher} claude-code-guide statusline-setup web-fetch; do
  check 0 "$kind"
done
FSA_INPROCESS_AGENTS=1 check 0 Explore
T3CODE_THREAD_ID=t1 check 0 general-purpose
echo worker_sessions=off > "$repo/.claude/fsa-team.conf"
check 0 Explore
echo worker_sessions=invalid > "$repo/.claude/fsa-team.conf"
check 2 Explore invalid worker_sessions
echo "worker-gate checks passed"
