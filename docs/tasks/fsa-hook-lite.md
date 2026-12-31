# FSA lightweight hooks (3.137.0)

<!-- fsa:tasks:start -->
| ID | Status | Task | Note | Owner | Activity | Active until | Parent |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1 | done | Hook set 32->21 Claude, 5->3 Codex, tests, one review, release prepared | accepted and activated; Codex hook trust pending |  |  |  |  |
<!-- fsa:tasks:end -->

## Task log
<!-- fsa:log:start -->
- 2026-12-31T14:08:33Z - init
- 2026-12-31T14:34:07Z H1 accept reason="" invalidated=""
- 2026-12-31T14:34:07Z H1 check_start check="C1" run="83cd9e26cbad50ff100c57133e21fe17"
- 2026-12-31T14:38:17Z H1 check_finish check="C1" run="83cd9e26cbad50ff100c57133e21fe17" result="pass" executor="tool" reason=""
- 2026-12-31T14:38:24Z H1 status from="in_progress" to="done" reason=""
- 2026-12-31T14:38:24Z H1 note
- 2026-12-31T14:38:24Z H1 done_gate accepted="C1"
<!-- fsa:log:end -->

<!-- fsa:evidence:start -->
```json
{
  "baselines": {},
  "deliverables": {
    "H1": {
      "automated_waiver": null,
      "checks": {
        "C1": {
          "command": "bash docs/tasks/fsa-hook-lite-check.sh",
          "cwd": ".",
          "definition_digest": "1beb3eb66104906f15af0c97fbea0aecc64f98b3198b4efe6e0a00c7bc4dcf9c",
          "expect": {
            "patterns": [
              "ALL TARGETED CHECKS PASSED"
            ],
            "reject": []
          },
          "method": "command"
        }
      },
      "completed": {
        "at": "2026-12-31T14:38:24.271725Z",
        "with": {
          "C1": "pass"
        }
      },
      "criteria": [
        {
          "checks": [
            "C1"
          ],
          "id": "AC1",
          "text": "Targeted tests of the changed hooks and retained protections pass"
        }
      ],
      "kind": "code",
      "results": {
        "C1": {
          "definition_digest": "1beb3eb66104906f15af0c97fbea0aecc64f98b3198b4efe6e0a00c7bc4dcf9c",
          "environment": "0be19d22df6de63f914b2827bae59694dd7e1d7579eeaf15ca87c5bbcb3bb2fd",
          "evidence": [
            {
              "path": "/home/adel/.local/state/fullstack-agents/tasks/evidence/fdaaa54d05151c9c/H1-C1-20261231T143407Z-eab93f0b.log",
              "sha256": "50d55f0b517ab76a79cf803910a419793c42e1af72bee5af6b9ca2e8b197919b"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-31T14:38:17.689640Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-31T14:34:07.487646Z",
          "state_after": {
            "digest": "f0f6470af238409a613d917cd92ae152c6d2238dbc90998b267f4f6e54aa854c",
            "files": 549,
            "head": "a6231cce4bf9375a3f4e34a633c9b06b039da57f"
          },
          "state_before": {
            "digest": "f0f6470af238409a613d917cd92ae152c6d2238dbc90998b267f4f6e54aa854c",
            "files": 549,
            "head": "a6231cce4bf9375a3f4e34a633c9b06b039da57f"
          }
        }
      },
      "scope": {
        "dependencies": [],
        "dependencies_none": "the plugin, its builder and its tests are all inside the scope",
        "env": [],
        "inputs": [],
        "paths": [
          "plugins/",
          "integrations/",
          "tests/",
          "README.md"
        ],
        "rationale": "every changed file is under these paths"
      },
      "spec_at": "2026-12-31T14:34:07.268890Z"
    }
  },
  "runs": {},
  "schema": 1
}
```
<!-- fsa:evidence:end -->

## Activation and rollback

- State: activated on the owner's words "run one more review of the last fix, then activate". Release
  `3.137.0-53d16daaa683`, Claude and Codex. Codex hook trust and running-session refresh are tracked outside this file.
- Backups of the Claude and Codex settings: `~/.local/share/fullstack-agents/activation-3.137.0`.
- Activate: install the exported 3.137.0 release for Claude and Codex, trust the three Codex hooks in `/hooks`, then
  apply `fsa-hook-lite-ucm.patch` (UCM) and `fsa-hook-lite-assist.patch` (andalusia-assist) and merge
  `release/3.137.0` into `main`.
- Rollback: reinstall release `3.136.0-8f57cb626a6e` (kept on disk); source commit `8f57cb6`. Reverse the two patches.
- Project settings keys that no longer enforce anything are left in place so a rollback needs no settings change.

## Known limitations

- Codex: no hook checks a shell command, so deploy holds, protected paths and destructive commands are not enforced
  there. This predates 3.137.0.
- Protected paths: writes by a script, `cp`, `mv`, variables other than `$PWD`, or a path reached through `cd` inside
  the command are not detected.
- Review: one independent review (GPT-6.3 Astra, medium) of `1d55d25` returned FAIL with seven findings
  (`fsa-hook-lite-review.md`). All were reproduced and fixed with tests; the repair had no second independent review.
- Two `phase complete` cases in `team-board.test.sh` fail, as they do on `8f57cb6`.
- Second review (GPT-6.3 Astra, medium) of `ed756ef`: the seven findings closed, three new ones in the shell check
  (`fsa-hook-lite-review2.md`), verdict FAIL. All three were reproduced and fixed with tests; re-reviewed below.
- Third review of `ed756ef..53d16da` (`fsa-hook-lite-review3.md`): PASS, two notes left as they are. `2>& 1` or
  `2>&"1"` is read as a write to file `1`, and a literal redirect whose text equals an expanded argument is treated
  as expanded. Both only over-refuse when the matching name is a protected path.
