# Codex hook trust (row D8): evidence

Codex CLI 0.180.0, 2027-01-01. Everything ran against temporary `CODEX_HOME` folders; the real `~/.codex` was only read.
No approval was written anywhere, not even in a temporary home. "Kept" below therefore means that both hashes Codex compares
stayed the same, not that an approved hook was watched across the change.

## Cause

- Source, tag `rust-v0.180.0`: `codex-rs/hooks/src/engine/discovery.rs` (`hook_hash`: normalized event, matcher and handler),
  `plugin_fingerprint.rs` (every file and folder name and all contents, except `__pycache__`, `*.pyc`, `.venv`, `*.egg-info`),
  `plugin_trust.rs` (`matches_hash`: both must match; `verify` repeats it before each run), `command_runner.rs` (a mismatch
  skips the hook).
- Live host: the recorded `trusted_hash` of the three 3.137.2 hooks equals their current hash. The recorded
  `trusted_content_hash` (`9b0cc94e...`) equals the fingerprint of release 3.136.0, while the installed bundle is
  `001c71ab...`. Codex reports `modified`.
- `trust_experiment.py`: one change at a time, as Codex's `hooks/list` answers.

| Change | Definition hash | Bundle fingerprint | Approval |
|---|---|---|---|
| none; other version folder; file times; `__pycache__` | same | same | kept |
| version in `plugin.json`; `inventory.json`; a skill text; `scripts/hook.py`; formatting of `hooks.json` | same | changed | lost for all |
| one hook's command or timeout | changed for that hook | changed | lost for all |

- `release_history.py`: 173 steps between 174 releases (3.60.5 to 3.137.2). The fingerprint changed in 168. In 123 nothing but
  the version and the inventory changed; the hook definitions changed in 2. Hook runtime files were the same in 129, so a
  separate hooks-only plugin would save 6 more.

## The nine points of the directive

1. Inactive now: all three Codex hooks of 3.137.2 (`SessionStart`, `UserPromptSubmit`, `Stop`); `PreToolUse` does not exist in
   it. Source: `hook_health.py codex`. What is lost: docs/codex.md, "What an untrusted hook costs".
2. Cause: above.
3. Avoidable part: `write_manifest`, `content_digest` and `release.json` in `integrations/codex/`;
   `tests/codex/test_codex_hook_trust.py`. Not avoidable: any real change of the bundle.
4. No code grants trust: `test_the_module_holds_no_way_to_grant_trust`. An approval from before content fingerprints is not
   queried, because Codex would adopt the present files for it (`plugin_trust.rs`, `migrate_legacy_trust`).
5. Five states: `plugins/fullstack-agents/scripts/lib/hook_health.py`, `tests/core/test_hook_health.py`.
6. Notice: `notice()`, once per state and version; `NoticeTests`.
7. Steps: docs/codex.md, "After a release". Verification of real runs is owed after the next release.
8. `executing` needs a heartbeat of the installed version:
   `test_codex_without_approval_is_never_active_even_after_earlier_runs`, `test_a_source_tree_run_leaves_no_proof`,
   `test_an_unapproved_hook_is_skipped_and_leaves_no_heartbeat`.
9. Claude is judged on its own settings and heartbeats: `test_claude_is_judged_on_its_own_evidence`. It shows `trusted` until
   the heartbeat calls are in the Claude hooks and a release with them has run.
