---
name: fullstack-agents-workspace-hygiene
description: "Disk cleanup of a development workspace — which worktrees, branches and build caches are safe to delete, and removing them without touching another session's work."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Workspace hygiene

Start with the plugin's `scripts/fsa-hygiene [<root>] [--caches] [--no-size]`. It is read-only and
classifies every git worktree under the root:

| Verdict | Meaning | Removal |
|---|---|---|
| safe | clean, merged (in the default branch's history or every commit patch-equivalent there), no untracked files, no process inside | with the user's approval, step 1 |
| probably safe | as safe, but untracked files remain (briefs, notes, logs) | as safe, after the untracked files were copied aside or given up by the user |
| keep | main checkout, dirty, unmerged, locked, or a process runs in it | never, unless its owner says so |

`--caches` lists rebuildable directories (`target`, `.next`, `node_modules`, ...) with sizes.

## Procedure

1. Nothing is removed without the user's approval of exactly that thing: not a `safe` worktree, not a rebuildable
   cache, not when a disk guard blocks work. A full disk is a reason to ask now, with sizes.
   - Resources of this task: `scripts/fsa-resource review`, its report in the reply, then `fsa-resource answer RV<n>` and
     `fsa-resource cleanup RV<n>` after the user's `Approve RV<n>`.
   - Older worktrees, containers and databases: `fsa-resource track <kind> <name> --class temporary --purpose "..."` for
     each one the user may want gone, then a review. He confirms that they belong to this work (`Confirm RV<n> RS...`), and
     the next review offers them for approval. Direct removal commands are refused.
   - Untracked caches (`--caches` rows): list path and size, and delete exactly the paths he names.
2. Before removing, re-run the report: a worktree that changed state since the report moves to keep.
3. Claims: when other sessions share the repository, read the team board (`team-coordination`); a
   claimed path is keep.
4. Branches: part of the same approval, only after the worktree is gone, and only with `git branch -d`. A branch merged
   only by patch equivalence fails `-d`: give the user the `-D` command to run himself. Project guard hooks win.
5. Caches: never clean a shared cache while a peer builds (`team-coordination`, shared build cache).
6. Production data, media stores and quarantines are not workspace hygiene: report them, never delete.
7. Report what was removed, the space freed (`df -h` before and after), and where backups went.
