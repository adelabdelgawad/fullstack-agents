#!/usr/bin/env bash
# Self-check for out-of-scope attribution. Run: bash scripts/lib/run-scope.test.sh
set -uo pipefail

source "$(dirname "$0")/run-scope.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
runs="$tmp/runs" root="$tmp/repo" other="$tmp/other"
mkdir -p "$runs" "$root/.codex-briefs" "$other"
brief="$root/.codex-briefs/unit.md"
: > "$brief"

export CLAUDE_CONFIG_DIR="$tmp/config" HOME="$tmp/home"
unset FSA_CODEX_RUNS_DIR
mkdir -p "$CLAUDE_CONFIG_DIR/projects/repo"

# run <id> <root> <start> <end|live> <allowed paths...>; touched paths go in <id>.post.txt via touch_paths.
run() {
  local id=$1 r=$2 start=$3 end=$4
  shift 4
  printf '%s\n' "$@" > "$runs/$id.allow"
  jq -n --arg root "$r" '{root: $root, session: "lead-1"}' > "$runs/$id.meta.json"
  : > "$runs/$id.pre.txt"
  touch -d "@$start" "$runs/$id.pre.txt"
  if [ "$end" != live ]; then
    : > "$runs/$id.post.txt"
    touch -d "@$end" "$runs/$id.post.txt"
  fi
}
touch_paths() {
  local id=$1 end
  shift
  end=$(date -r "$runs/$id.post.txt" +%s)
  printf 'h %s\n' "$@" | sort > "$runs/$id.post.txt"
  touch -d "@$end" "$runs/$id.post.txt"
}

now=$(date +%s)
iso() { date -u -d "@$1" +%Y-%m-%dT%H:%M:%S.000Z; }
edit() { jq -cn --arg ts "$(iso "$1")" --arg f "$2" --arg tool "${3:-Edit}" '{type: "assistant", timestamp: $ts, message: {content: [{type: "tool_use", name: $tool, input: {file_path: $f, command: $f}}]}}'; }
{
  edit $((now - 300)) "$root/docs/lead.md" Write
  edit $((now - 300)) "$root/src/lead_bash.rs" Bash
  edit $((now - 9000)) "$root/src/lead_before.rs"
} > "$CLAUDE_CONFIG_DIR/projects/repo/lead-1.jsonl"
run implement-1-me "$root" $((now - 600)) $((now - 60)) src/mine.rs
run implement-2-parallel "$root" $((now - 590)) $((now - 100)) src/parallel.rs
run implement-3-before "$root" $((now - 5000)) $((now - 4000)) src/before.rs
run implement-4-elsewhere "$other" $((now - 590)) $((now - 100)) src/elsewhere.rs
run implement-5-live "$root" $((now - 120)) live src/live.rs
touch_paths implement-1-me src/mine.rs src/parallel.rs src/before.rs src/elsewhere.rs src/live.rs \
  .codex-briefs/next.md src/unclaimed.rs docs/lead.md src/lead_bash.rs src/lead_before.rs

got=$(run_outside "$runs" implement-1-me "$root" "$brief" | tr '\n' ' ')
want="src/before.rs src/elsewhere.rs src/lead_bash.rs src/lead_before.rs src/unclaimed.rs "

fail=0
chk() {
    if [ "$2" = "$3" ]; then
        echo "ok   $1"
    else
        echo "FAIL $1 (want '$2', got '$3')"
        fail=1
    fi
}
chk "own, overlapping-run, live-run, brief and in-window lead-edit paths are claimed; the rest is out of scope" "$want" "$got"

printf '%s\n' 'x a-b' 'x a_b' 'x aB' > "$runs/locale.pre.txt"
printf '%s\n' 'x aB' 'x a-b' 'x a_b' > "$runs/locale.post.txt"
changed=$(LC_ALL=C run_touched "$runs" locale) || fail=1
chk "snapshot order alone changes no paths" "" "$changed"

run implement-6-clean "$root" $((now - 50)) $((now - 40)) src/clean.rs
touch_paths implement-6-clean src/clean.rs
chk "a run touching only its own paths has nothing out of scope" "" "$(run_outside "$runs" implement-6-clean "$root" "$brief")"

run implement-9-dir "$root" $((now - 50)) $((now - 40)) src/feature/ src/exact.rs
touch_paths implement-9-dir src/feature/a.rs src/feature/deep/b.rs src/exact.rs src/featurex.rs src/exact.rs.bak
chk "a directory entry claims every path under it; exact entries stay exact" "src/exact.rs.bak src/featurex.rs " \
  "$(run_outside "$runs" implement-9-dir "$root" "$brief" | tr '\n' ' ')"

# A concurrent run recorded in a legacy registry directory still claims its paths.
legacy="$tmp/legacy"
mkdir -p "$legacy" "$root/.claude"
printf 'runs_dir=%s\nlegacy_runs_dirs=%s\n' "$runs" "$legacy" > "$root/.claude/fsa-team.conf"
run implement-7-mine "$root" $((now - 30)) $((now - 10)) src/seven.rs
printf '%s\n' src/legacy.rs > "$legacy/implement-8-legacy.allow"
jq -n --arg root "$root" '{root: $root, session: "lead-2"}' > "$legacy/implement-8-legacy.meta.json"
: > "$legacy/implement-8-legacy.pre.txt"; touch -d "@$((now - 25))" "$legacy/implement-8-legacy.pre.txt"
touch_paths implement-7-mine src/seven.rs src/legacy.rs
chk "a live-window run in a legacy registry directory claims its paths" "" "$(run_outside "$runs" implement-7-mine "$root" "$brief")"

chk "resolver: env wins" "/x/env" "$(FSA_CODEX_RUNS_DIR=/x/env fsa_runs_dir "$root")"
chk "resolver: binding when no env" "$runs" "$(fsa_runs_dir "$root")"
chk "resolver: default without binding" "$HOME/.codex/fsa-runs" "$(fsa_runs_dir "$other")"
chk "resolver: read dirs list primary then existing legacy" "$runs $legacy " "$(fsa_runs_read_dirs "$root" | tr '\n' ' ')"
printf 'runs_dir=~/kc\n' > "$other/.claude-conf.tmp"; mkdir -p "$other/.claude"; mv "$other/.claude-conf.tmp" "$other/.claude/fsa-team.conf"
chk "resolver: ~ expands to HOME" "$HOME/kc" "$(fsa_runs_dir "$other")"

exit $fail
