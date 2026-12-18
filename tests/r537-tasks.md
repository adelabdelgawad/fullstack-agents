# R537

<!-- fsa:tasks:start -->
| ID | Status | Task | Note | Owner | Activity | Active until | Parent |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T01 | done | Trace herdr labels and pane IDs | Verified root pane contract |  |  |  |  |
| T02 | done | Route workers and verify fake herdr and suites | Six focused tests passed. Both suites match five baseline failures. Local diff review only per no real calls. | lead | Running suites |  |  |
<!-- fsa:tasks:end -->

## Task log
<!-- fsa:log:start -->
- 2026-12-18T19:44:22Z - init
- 2026-12-18T19:44:35Z T02 status from="pending" to="in_progress" reason=""
- 2026-12-18T19:45:39Z T01 accept reason="" invalidated=""
- 2026-12-18T19:45:39Z T02 accept reason="" invalidated=""
- 2026-12-18T19:45:45Z T01 check_start check="C1" run="9e6954f1dd6f53227e7749e007606f86"
- 2026-12-18T19:45:45Z T01 check_finish check="C1" run="9e6954f1dd6f53227e7749e007606f86" result="pass" executor="tool" reason=""
- 2026-12-18T19:45:45Z T01 status from="in_progress" to="done" reason=""
- 2026-12-18T19:45:45Z T01 note
- 2026-12-18T19:45:45Z T01 done_gate accepted="C1"
- 2026-12-18T19:46:06Z T02 check_start check="C1" run="bb48b9cabe21a2d6fae3fcfc6f9d5cab"
- 2026-12-18T19:46:09Z T02 check_finish check="C1" run="bb48b9cabe21a2d6fae3fcfc6f9d5cab" result="fail" executor="tool" reason=""
- 2026-12-18T19:46:23Z T02 check_start check="C1" run="ccb52e98e76e6a3935360397bc921587"
- 2026-12-18T19:46:26Z T02 check_finish check="C1" run="ccb52e98e76e6a3935360397bc921587" result="pass" executor="tool" reason=""
- 2026-12-18T19:49:01Z T02 status from="in_progress" to="done" reason=""
- 2026-12-18T19:49:01Z T02 note
- 2026-12-18T19:49:01Z T02 done_gate accepted="C1"
<!-- fsa:log:end -->

<!-- fsa:evidence:start -->
```json
{
  "baselines": {},
  "deliverables": {
    "T01": {
      "automated_waiver": null,
      "checks": {
        "C1": {
          "command": "grep -n root_pane plugins/fullstack-agents/scripts/lib/cto_route.py",
          "cwd": ".",
          "definition_digest": "3d01d94809789529695ed527b4c80a5b55ee2feeb6389de1e2e95878a5bc5b86",
          "expect": {
            "patterns": [
              "pane_id"
            ],
            "reject": []
          },
          "method": "command"
        }
      },
      "completed": {
        "at": "2026-12-18T19:45:45.246919Z",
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
          "text": "Confirm tab creation returns root pane ID"
        }
      ],
      "kind": "investigation",
      "results": {
        "C1": {
          "definition_digest": "3d01d94809789529695ed527b4c80a5b55ee2feeb6389de1e2e95878a5bc5b86",
          "evidence": [
            {
              "path": "/home/adel/.local/state/fullstack-agents/tasks/evidence/d699c76320865acf/T01-C1-20261218T194545Z.log",
              "sha256": "ee699596a50d14afce31804237c63906d9c57839afb934a0e48f1ef2c72ff54b"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-18T19:45:45.160671Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-18T19:45:45.124950Z",
          "state_after": {
            "digest": "9ac7db328804646cc7bd2e63fa3f71154cb72f5af68f533ccd9ce28ce8d214a1",
            "files": 6,
            "head": "3db2c39e0fdb63cdf0425ad0a43add8681d6e83b"
          },
          "state_before": {
            "digest": "9ac7db328804646cc7bd2e63fa3f71154cb72f5af68f533ccd9ce28ce8d214a1",
            "files": 6,
            "head": "3db2c39e0fdb63cdf0425ad0a43add8681d6e83b"
          }
        }
      },
      "scope": {
        "dependencies": [
          "tests/codex/dispatch_support.py"
        ],
        "dependencies_none": null,
        "env": [],
        "inputs": [],
        "paths": [
          "plugins/fullstack-agents/scripts/lib/cto_route.py",
          "plugins/fullstack-agents/scripts/lib/herdr-grid.sh",
          "plugins/fullstack-agents/scripts/codex-task.sh",
          "plugins/fullstack-agents/scripts/herdr-watch.sh",
          "tests/codex/test_pane_cleanup.py"
        ],
        "rationale": "Routing, launchers and fake engine harness"
      },
      "spec_at": "2026-12-18T19:45:39.445445Z"
    },
    "T02": {
      "automated_waiver": null,
      "checks": {
        "C1": {
          "command": "python3 -m unittest discover -s tests/codex -p test_pane_cleanup.py -v",
          "cwd": ".",
          "definition_digest": "8928216fd4eee377e49b639e08ac383ced5a82f98e3ff07b0f922edae8cc7076",
          "expect": {
            "patterns": [
              "test_session_workspaces.*ok"
            ],
            "reject": []
          },
          "method": "command"
        }
      },
      "completed": {
        "at": "2026-12-18T19:49:01.348849Z",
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
          "text": "Worker tabs reuse session workspaces and preserve cleanup"
        }
      ],
      "kind": "code",
      "results": {
        "C1": {
          "definition_digest": "8928216fd4eee377e49b639e08ac383ced5a82f98e3ff07b0f922edae8cc7076",
          "evidence": [
            {
              "path": "/tmp/plugin-workspaces-01a28aae-a014-70b0-ac64-7f039540358f/pane-fixed.log",
              "sha256": "20ce26eb72ad377ff35135706f16510d23a08e9c29539065798efe2e5f6fdf34"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-18T19:46:26.105026Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-18T19:46:23.512808Z",
          "state_after": {
            "digest": "e621a9f5c6fe18b28fd21196e5cdcb9f4268fcbbaf61b20226742737d09a67e2",
            "files": 6,
            "head": "3db2c39e0fdb63cdf0425ad0a43add8681d6e83b"
          },
          "state_before": {
            "digest": "e621a9f5c6fe18b28fd21196e5cdcb9f4268fcbbaf61b20226742737d09a67e2",
            "files": 6,
            "head": "3db2c39e0fdb63cdf0425ad0a43add8681d6e83b"
          }
        }
      },
      "scope": {
        "dependencies": [
          "tests/codex/dispatch_support.py"
        ],
        "dependencies_none": null,
        "env": [],
        "inputs": [],
        "paths": [
          "plugins/fullstack-agents/scripts/lib/cto_route.py",
          "plugins/fullstack-agents/scripts/lib/herdr-grid.sh",
          "plugins/fullstack-agents/scripts/codex-task.sh",
          "plugins/fullstack-agents/scripts/herdr-watch.sh",
          "tests/codex/test_pane_cleanup.py"
        ],
        "rationale": "Routing, launchers and fake engine harness"
      },
      "spec_at": "2026-12-18T19:45:39.516836Z"
    }
  },
  "runs": {},
  "schema": 1
}
```
<!-- fsa:evidence:end -->
Use api snapshot to resolve caller, workspace list for exact reuse, tab create for root pane. Update both callers, layout guide, test_pane_cleanup.py, regenerate mirror and run dashboard/codex. Check failure paths and avoid duplicate creates.
