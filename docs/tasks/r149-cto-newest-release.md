# R149: `fsa-cto report|ask` run the newest installed release

Goal: a worker session pinned to an older plugin release (started before an upgrade, kept across a context-clear
handoff) must still use the newest installed CTO protocol code. Root cause (verified from the coordination log and the
successor transcript): R146's successor 92ba80c0 ran `releases/3.127.14-*/.../fsa-cto report`, which lacks the 3.127.15
pane fallback, and got "Caller does not match this CTO delivery". 3.127.15 code would have accepted it.

PLAN: none: four-file change, root cause verified by the lead

STEPS:
1. `scripts/lib/cto_session.py` `main`: before handling `report` or `ask`, call a new small helper
   `newest_release_fsa_cto()` (same file, < 30 lines). When this script runs from a release directory
   (RELEASE.json two levels above the plugin root, as `fsa_release_root` in `scripts/lib/plugin-pin.sh`), scan the
   sibling release directories (each with RELEASE.json carrying `version`), and return
   `<newest>/plugins/fullstack-agents/scripts/fsa-cto` only if its version tuple is strictly higher than this
   release's and that file exists. Dev mode (no RELEASE.json), unreadable/malformed RELEASE.json, or env
   `FSA_CTO_NO_DELEGATE=1` -> return None. If a path is returned,
   `os.execv(sys.executable, [sys.executable, path, *argv[1:]])` with `FSA_CTO_NO_DELEGATE=1` set in os.environ
   first (loop guard). exec keeps pid, parent and stdin, which `cto_results.caller` and report's stdin rely on.
   Do not delegate `result` or any other subcommand.
2. `scripts/lib/cto_route.py` `relay_message` (report branch): add one sentence: "Keep this exact command, path
   included, in any handoff checkpoint." Keep the rest of the text unchanged.
3. Tests in `tests/dashboard/test_cto_session.py`: build fake releases in a tempdir (`<rel>/RELEASE.json`,
   `<rel>/plugins/fullstack-agents/scripts/fsa-cto`) and cover: newer sibling -> its path; same/older only -> None;
   dev tree (no RELEASE.json) -> None; `FSA_CTO_NO_DELEGATE=1` -> None; malformed RELEASE.json sibling ignored;
   `main(["fsa-cto","report",...])` calls `os.execv` with the newer path (patch `os.execv`), `result` does not.
   Give the helper an optional scripts-dir parameter so tests need no real release.
   PATTERN: existing `unittest` + `unittest.mock.patch` style in that file.
4. `docs/CTO_ROUTER_DESIGN.md` §4.4: one bullet stating report/ask delegate to the newest installed release.

ALLOWED_PATHS:
- plugins/fullstack-agents/scripts/lib/cto_session.py
- plugins/fullstack-agents/scripts/lib/cto_route.py
- tests/dashboard/test_cto_session.py
- docs/CTO_ROUTER_DESIGN.md

Known-red baseline: none (37 tests OK in test_cto_route + test_cto_session).
ACCEPTANCE:
1. `python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_cto_session` passes, new tests included.
2. Helper under 30 lines; no new dependency.
BUILD: python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_cto_session
Forbidden: changing worker_pane/caller/submit/ask logic; touching other paths; delegating from dev mode;
reading or writing ~/.local/share or ~/.local/state.
