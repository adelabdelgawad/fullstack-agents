# FSA simplification: what was kept, removed and checked

Status: released in 3.136.0 once its last review passes. Owner: Adel. Retire this file when the release notes of the version that
ships it carry the summary.

## Commits and rollback points

| Commit | Content | Undo |
|---|---|---|
| `f5aca8b` | State before the work | |
| `6339bae` | Skills cut to preferences and safeguards; hooks suggest instead of force | `git revert` |
| `435c669` | One proof and review rule; checks reused until an input changes | `git revert` |
| `b47b203` | Orchestration left to T3; Codex hook trust documented | `git revert` |
| "fix(fsa): close the review findings" | Environment and file mode bound into evidence; three lost rules restored | `git revert` |
| "fix(fsa): tell a command's inputs from its outputs" | Repair of the second review's findings | `git revert` |
| "fix(fsa): observe what a check writes" | Third review's findings; the command reader is gone | `git revert` |
| UCM `19594e015`, `ebb518a76` and one wording follow-up | Table reference page and Rust safeguards in UCM's own documents | `git revert`, independent of FSA |

Revert the FSA commits newest first, then rebuild the Codex edition. Every removed text is recoverable from `f5aca8b`.

## Skills (all 34)

| Skill | Kept | Removed |
|---|---|---|
| rust-correctness | Seven safeguards the compiler does not enforce | Ownership and error-code tutorial |
| senior-engineer | Search first, reuse, size limits | Generic design guidance, forced loading |
| codebase-scanning | What to detect in an unfamiliar service | Mandatory scan before every generation |
| rust-axum-api, rust-sqlx, rust-testing | Project conventions and known traps | Framework tutorials |
| rust-nextjs-contract | Wire rules; the project's contract is the source of truth | Duplicated examples |
| rust-quality-gates | Check chain, migration safety | Repeated rules |
| rust-clean-architecture, python-clean-architecture | Layer rules and references | "Read before acting" text |
| fastapi, celery, tasks-management, websocket | Lane conventions and references | Tutorials, reading procedure |
| data-table | Page contract, all references; the project's reference page comes first | Order to read every reference |
| nextjs, fetch-architecture | Rules and references | Duplicate sheet rules, reading procedure |
| debug | Root cause first, all escalation rules | Commands that do not exist, generic steps |
| batch-error-resolution, prompt-polish, fusion-panel, constitution | The method in short form | Long procedures, the fixed 80% coverage rule |
| using-fullstack-agents | One routing table | Its 300-line guide |
| docker, frontend-transformation, backend-migration-from-frontend | Rules and references | Reading procedure, repetition |
| task-flow | Tiers, contract, proof and review, briefs, ledger, questions block only their row | Repeated T3 and scheduling text; standalone detail moved to the guide |
| webrtc-media, browser-automation, cross-host-coordination, production-data-change, workspace-hygiene, session-review, team-coordination | Everything | Nothing |

## Behaviour that changed

- **Skill loading.** Before an edit the gate asks for one matching lane skill. `senior-engineer` and `codebase-scanning` load
  on demand.
- **Checks.** A pass is bound to scope content, dependencies, command and environment, not to its time. `fsa-task check run`
  answers `reused` on a shared checkout; `--fresh` forces a run. Rerunning an unchanged check no longer invalidates a review.
- **Reviews.** The whole change once, then only open findings, the repair and what the repair affects.
- **T3.** T3 owns dispatch, model choice, scheduling, monitoring, retries and continuation. Standalone sessions keep every
  script and rule.

Unchanged: deploy hold, write, run-owner, team, command, read and edit-budget guards, ledger approvals, user holds, required
reviews, escalated investigations.

## Preferences reaching each agent

| Channel | Claude | Codex |
|---|---|---|
| Project `AGENTS.md` | Yes | Yes |
| `engineering-conventions` policy | Yes | Lead and T3 sessions: only with trusted hooks. `worker.py` workers: yes, in the prompt |
| Skills | Yes | Yes, when selected |

[codex.md](../codex.md#what-an-untrusted-hook-costs) explains the trust reset. UCM's `AGENTS.md` therefore repeats the few rules
no implementer may miss: the one intentional copy.

**andalusia-assist** (assessed, not edited). It sets the same policy, so its Codex workers miss it in the same way; its
`AGENTS.md` needs the same short block. After a release only one lane skill is required before an edit there and check reuse
applies. Its own verification scope, carve-outs, security review and deploy rules win and do not change.

## Known limits

- Reuse is as good as the declared scope: an undeclared dependency is not noticed. Use `--fresh` on doubt.
- No measurement of the saving was made; none was allowed in this task.
- A check recorded by an older release has no environment and must run once more before its row can be completed.
- Codex hook trust can only be granted by the user, in `/hooks`, after a release.

## Verification

One independent review (GPT-6.3 Astra, medium) of `f5aca8b..35ffdf9` found one blocker, six important defects and one minor
one. The lead confirmed all eight in the source and fixed them: environment ignored at completion and in the review digest,
unset equal to empty, executable bit ignored, a commit forcing a rerun, the full `unsafe` rule, confirmation before large
concurrent work, the first-paint trace for medium work, and the policy missing from dispatched Codex workers.

A second review, of that repair only, closed six of the eight and found two high defects, one medium and one minor in it: input
files mistaken for output files, results without a recorded environment still accepted, only the first `tee` target
recognised, and unclear policy wording. All four were fixed.

A third review found the command reader still dropping two real inputs. It was removed: every file a command names is now an
input, and the files the run itself rewrites are observed, not guessed. A fourth review closed those findings and found one more:
quoted file names with spaces or brackets were missed. They are now read as the shell reads them, only adding candidates; the
lead verified that fix with tests, without a fifth review.

`test_task_workflow` and `test_bundle_current` have no `unittest.main()`, so running the file directly executes nothing. They
were first counted as passed on zero tests; run through `python3 -m unittest discover` they pass (6 and 2 tests). Always check
the `Ran N tests` line.

Each batch ran the tests that cover the files it changed; all passed: skill gate, prompt scan, prompt polish, classify and
library hooks; the Codex listing, integration, dispatch, roles, session context, versions, policy, workflow paths and
context budget tests; the core escalation, evidence, delivery, brief, blocker, workflow and format tests. A reference check over
both editions found no broken link, and the generated Codex edition equals a fresh build. No whole-suite run or benchmark was made.
