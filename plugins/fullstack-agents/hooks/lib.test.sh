#!/usr/bin/env bash
# Self-check for the hook helpers. Run: bash hooks/lib.test.sh
set -uo pipefail

source "$(dirname "$0")/lib.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fail=0
chk() {
    if [ "$2" = "$3" ]; then
        echo "ok   $1"
    else
        echo "FAIL $1 (want $2, got $3)"
        fail=1
    fi
}
yn() { "$@" && echo yes || echo no; }

json_fields '{"prompt":"two\nlines","tool_input":{"command":"git push"},"tool_response":{"interrupted":false}}' prompt tool_input.command tool_response.interrupted absent
chk "json_fields keeps multi-line values" "two
lines" "${JSON_FIELDS[0]}"
chk "json_fields reads nested paths" "git push" "${JSON_FIELDS[1]}"
chk "json_fields renders booleans as JSON" "false" "${JSON_FIELDS[2]}"
chk "json_fields returns empty for absent paths" "4:" "${#JSON_FIELDS[@]}:${JSON_FIELDS[3]}"
json_fields 'not json' a b
chk "json_fields on bad JSON yields empty values" "2::" "${#JSON_FIELDS[@]}:${JSON_FIELDS[0]}:${JSON_FIELDS[1]}"

exit $fail
