#!/usr/bin/env bash
# Tests post-edit-validate on Rust: the owning crate's edition decides the format, and only the edited file changes.
set -uo pipefail
HOOK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/post-edit-validate"
command -v rustfmt >/dev/null 2>&1 || { echo "FAIL rustfmt is required"; exit 1; }
unset FSA_SKIP_RUSTFMT
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fail=0; check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
edit() { printf '{"tool_input":{"file_path":"%s"}}' "$1" | bash "$HOOK"; }

SOURCE='use a::{b, A};
fn   main( ){}'
UGLY='pub fn   child( ){}'
crate() {
    mkdir -p "$1/src"
    printf '[package]\nname = "%s"\nversion = "0.1.0"\n%s\n' "$2" "$3" > "$1/Cargo.toml"
    printf 'mod child;\n%s\n' "$SOURCE" > "$1/src/main.rs"
    printf '%s\n' "$UGLY" > "$1/src/child.rs"
}
mkdir -p "$tmp/w s"
printf '[workspace]\nmembers = ["new", "not-written-yet"]\nresolver = "2"\n[workspace.package]\nedition = "2024"\n' > "$tmp/w s/Cargo.toml"
crate "$tmp/w s/new" new 'edition.workspace = true'
crate "$tmp/old" old 'edition = "2021"'
mkdir -p "$tmp/loose"; printf '%s\n' "$UGLY" > "$tmp/loose/x.rs"

edit "$tmp/w s/new/src/main.rs"; rc=$?
check "hook never blocks on Rust" '[ $rc -eq 0 ]'
check "2024 inherited from the workspace sorts A first" 'grep -qF "use a::{A, b};" "$tmp/w s/new/src/main.rs"'
check "the edited file is formatted" 'grep -qF "fn main() {}" "$tmp/w s/new/src/main.rs"'
check "a declared child module is untouched" '[ "$(cat "$tmp/w s/new/src/child.rs")" = "$UGLY" ]'
edit "$tmp/old/src/main.rs"
check "2021 crate keeps b first" 'grep -qF "use a::{b, A};" "$tmp/old/src/main.rs" && grep -qF "fn main() {}" "$tmp/old/src/main.rs"'
edit "$tmp/loose/x.rs"
check "a file outside any crate is untouched" '[ "$(cat "$tmp/loose/x.rs")" = "$UGLY" ]'
printf 'fn broken( {\n' > "$tmp/old/src/broken.rs"; edit "$tmp/old/src/broken.rs"
check "a file that does not parse is untouched" '[ "$(cat "$tmp/old/src/broken.rs")" = "fn broken( {" ]'
exit $fail
