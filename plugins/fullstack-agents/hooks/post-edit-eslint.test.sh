#!/usr/bin/env bash
# Tests post-edit-validate on TypeScript: the project's own ESLint advises, and the hook never blocks.
set -uo pipefail
HOOK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/post-edit-validate"
unset FSA_SKIP_ESLINT FSA_ESLINT_TIMEOUT
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fail=0; check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
edit() { printf '{"tool_input":{"file_path":"%s"}}' "$1" | bash "$HOOK"; }
mkdir -p "$tmp/my app/node_modules/.bin" "$tmp/my app/src/ui" "$tmp/none"
cat > "$tmp/my app/node_modules/.bin/eslint" <<'STUB'
#!/usr/bin/env bash
echo "$PWD|$*" >> node_modules/calls
grep -q SLOW "$1" && sleep 5
grep -q BADCONF "$1" && { echo "config broken"; exit 2; }
grep -q WARN "$1" && { echo "1 warning"; exit 0; }
grep -q any "$1" && { echo "1:7  error  \"any\" is forbidden"; exit 1; }
exit 0
STUB
chmod +x "$tmp/my app/node_modules/.bin/eslint"
f="$tmp/my app/src/ui/a.tsx"
echo 'const a: any = 1' > "$f"; out=$(edit "$f"); rc=$?
check "errors never block" '[ $rc -eq 0 ]'
check "errors arrive as additional context" 'printf "%s" "$out" | python3 -c "import json,sys; d=json.load(sys.stdin)[\"hookSpecificOutput\"]; assert d[\"hookEventName\"]==\"PostToolUse\" and \"is forbidden\" in d[\"additionalContext\"]"'
check "it runs from the package that owns eslint, on that file only" '[ "$(cat "$tmp/my app/node_modules/calls")" = "$tmp/my app|$f" ]'
out=$(FSA_SKIP_ESLINT=1 edit "$f"); check "opt-out is silent" '[ -z "$out" ]'
for word in clean WARN BADCONF; do
    echo "// $word" > "$f"; out=$(edit "$f"); check "$word file is silent" '[ -z "$out" ]'
done
echo '// SLOW any' > "$f"; out=$(FSA_ESLINT_TIMEOUT=1 edit "$f"); check "a slow run is dropped" '[ -z "$out" ]'
echo 'const a: any = 1' > "$tmp/none/b.ts"; out=$(edit "$tmp/none/b.ts"); check "no installed eslint is silent" '[ -z "$out" ]'
exit $fail
