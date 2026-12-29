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
    --arg model "${MODEL:-}" --arg prompt "${BRIEF:-Do it}" \
    '{cwd:$cwd,tool_input:({subagent_type:$type,prompt:$prompt} + if $model == "" then {} else {model:$model} end)}' | bash "$gate" 2>&1) || rc=$?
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
export T3CODE_THREAD_ID=t1
for kind in Explore Plan fullstack-agents:diff-reviewer; do check 0 "$kind"; done
check 2 general-purpose ROUTE Classify
BRIEF="ROUTE: audit" check 2 general-purpose BLOCKED inherited
MODEL=fable BRIEF="ROUTE: audit" check 2 general-purpose BLOCKED fable
MODEL=opus BRIEF="ROUTE: audit" check 0 general-purpose
MODEL=opus BRIEF="ROUTE: audit" check 2 fork BLOCKED fork
MODEL=opus BRIEF="ROUTE: code" check 2 general-purpose BLOCKED opus
MODEL=fable BRIEF=$'ROUTE: audit\nOWNER OVERRIDE: use Fable' check 0 general-purpose
unset T3CODE_THREAD_ID
echo worker_sessions=off > "$repo/.claude/fsa-team.conf"
check 0 Explore
echo worker_sessions=invalid > "$repo/.claude/fsa-team.conf"
check 2 Explore invalid worker_sessions
echo "worker-gate checks passed"
