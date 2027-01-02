# Resource lifecycle and disk awareness

FSA remembers what its sessions create on a host (worktrees, branches, clones, containers, images, volumes, networks, Compose
stacks, databases, background processes, large artifacts), reviews it before a task ends, and removes only what the user
approved. Claude and Codex share one inventory; T3 stays the owner of threads and of the worktrees it made.

## What happens in a task

1. **Before a command.** The `PreToolUse` hook both editions already run reads the command. If it names a resource, the hook
   checks whether that exact object exists and stores the attempt. Ordinary commands cause no lookup.
2. **After it.** The transcript's own result and a new look decide: absent before, named by the command, a command that certainly ran and succeeded, and there now means
   *created*. Anything else is *pre-existing* or *found*. Time never proves ownership. What a script made is found by comparing
   with a snapshot taken before the session's first script or resource command, and stays unproven. So does a step behind a condition,
   in the background, in `$(...)`, with a muted error, or whose output goes into a pipe.
3. **Before the end.** The `Stop` hook asks for `fsa-resource review` while resources are unreviewed or the report has not reached
   the user. It gives up after two refusals in one turn, says so openly, and asks again in the next finishing turn.
   The report goes into the reply unchanged, with every reason and every decision line: a shortened or altered one counts as not shown.
4. **The user decides** with one of the lines the report prints, as the whole message, within 24 hours and on the newest shown
   review. Nothing else counts, not `yes`, `1` or a question. A later message that mentions `RV12` without a plain decision, such as
   "do not approve RV12", suspends the approval.

| Line | Effect |
|---|---|
| `Approve RV12` / `Approve RV12 RS3 RS7.stop` | The recommended ones, or only those named |
| `Keep RV12 [RS..]` | Kept; asked again only when the resource changes |
| `Defer RV12 [RS..]` | Decided later; `Approve RV12` alone never includes it. Offered again on request, when the disk gets tighter, or once when the session's task ledger has no open deliverable |
| `Confirm RV12 RS9` | It belongs to this work and may go in spite of the doubts shown for it; removes nothing. Holds for that very object and those doubts |
| `Adopt <session>` | Allows `fsa-resource adopt` to take over from that ended session |
| `Revoke RV12` | Withdraws an unused approval |

5. **Cleanup.** `fsa-resource answer RV12` reads the decision from the user's own messages, `cleanup RV12` spends it once. Each resource
   is inspected again and compared with what was approved; a difference, a new user or a new process leaves it alone. Users go
   before what they use; a failure stops only what depends on it. No force flag is used anywhere.

## Commands

`scripts/fsa-resource` (Codex: `python3 scripts/fsa-resource` in the bundle): `preflight`, `review [--deferred]`, `set`, `list`, `track`,
`deferred`, `answer`, `cleanup`, `revoke`, `adopt SESSION` (take over from an ended standalone session of the same project, after the user's own `Adopt <session>`), `health`,
`repair`. Workers and subagents may not decide, clean up, adopt or repair.

## Recommendations

`REMOVE` needs all of: proven or confirmed ownership, a declared temporary purpose, no other user, no data or work that would be lost,
and a complete inspection. Otherwise `KEEP`, `SHARED`, `REQUIRED FOR ROLLBACK` or `INVESTIGATE`. Another session's resource inside a
directory holds the directory as well.

- **Kept:** unsaved or unpublished work, data files in a path or in a container's writable layer.
- **Doubts.** Each makes it `INVESTIGATE`, and only the user's `Confirm` of exactly that doubt lifts it: contents FSA cannot read (Redis,
  MySQL, MongoDB, any volume with content that no running PostgreSQL server lists), other files a container wrote, tables in a default
  database, a worker whose state is unknown, unreadable T3 records, a repaired inventory, and every reason the report calls `INCOMPLETE`.
- **Rebuildable** ignored directories do not count as work: `node_modules`, `target`, `venv`, `.next` and `coverage` with their tool's own
  mark, `dist`, `build` and `out` only when they hold compiled files. A data file inside is a loss in all of them, except one that came with an
  installed package. In an ordinary directory a data file is a doubt.

## Refused directly

Removal of an existing container, image, volume, network, stack, database, worktree, checkout or tracked path or branch, from any
session and without exception; every `prune`; pathless `git clean`, also without `-f`; a recursive removal whose target
cannot be known from the command; a Compose command that would make a container anew
while it holds files outside its volumes (an ordinary `up` counts only when the configuration or the image changed); emptying a package cache. No environment variable opens this. Still free:
`docker run --rm`, `docker rm -f name` when no such container exists, ordinary untracked files, `git clean` with a path that holds nothing tracked here,
and replacing a tracked dependency or Cargo folder (never a checkout) in the command that recreates it.

## Disk levels

Measured per filesystem when an expensive command is about to write there. `WARN` (65% used or under 100 GiB free) adds one note.
`STOP` (75% used or under 50 GiB free) refuses what would fill that filesystem (image builds and pulls, worktrees, clones, builds, installs,
dumps, copies over 1 GiB) and nothing else. FSA deletes nothing because of a level.

- **Capacity.** From 100 GiB on, these limits hold as they stand. On a smaller filesystem, and on one in memory (`tmpfs`, `ramfs`) of any size, the
  free space asked for is the matching share of its own size when that is less (what ext4 reserves for root counts for the 100 GiB): 25% for `STOP`, 35% for `WARN`. So a 16 GiB `/tmp` stops under
  4 GiB free, not under 50. A filesystem that reports no size keeps the full limits.
- **Memory.** A `tmpfs` has never more free space than the memory that is still available.
- **Size of the step.** A file or plain copy whose size is known (`fallocate`, `dd`, `cp`, `rsync`) is also refused before `STOP` when it is over 1 GiB and would
  bring the filesystem there. On a small filesystem the limit is 10% of its size when that is less than 1 GiB, and a step of unknown size is taken to need that much.
  A plain copy counts what it needs while it runs: what is replaced in place counts only for its growth, for `rsync` also the temporary file beside the old one, and
  holes where the copy fills them; of a shared file (hard links) every name. Another filesystem mounted below the target is measured by itself, with what the copy has for it.
- **Only a note before `STOP`.** FSA does not measure an unusual copy: with a backup, `--parents`, `rsync -R`, `--inplace`, `-T`, `--partial-dir`, `--backup-dir`, options that
  leave something out (`-u`, `-n`, `-x`, `--exclude`) or that FSA does not know, with a link in the target where it writes, or with over 20000 files from one pattern. When its
  sources hold more than 1 GiB (10% of a small filesystem that it may fill), and always with `--backup-dir`, it runs with a note that nobody can tell whether it fits. **It can bring a filesystem to
  `STOP`.** The same note comes when a plain copy is too large to measure in half a second or has a folder that cannot be read, with `-K`, and, for a recursive copy, with
  sources on another machine, not there yet or known only to the shell.
- **At `STOP`** recursive copies of over 1 GiB are refused whatever their options, counted as all that the sources hold, also for what is mounted below the target and for the
  other folders of `rsync` (that of `--backup-dir` may get all that is in the target). So is a plain copy too large to measure. Where a file named on the
  command line meets a link in the target, both the filesystem of the link and the one it leads to count; so they do when the target itself is a link that the copy may
  replace (`rsync`, a backup, `--remove-destination`). For a link deeper in a copied folder only the filesystem of the target counts.
  Not seen when the target itself is a link to a file: that `cp -f` replaces the link because the file behind it is a running program, and where a relative folder
  of `rsync` (`-T tmp`) lies, which is looked for beside the file behind the link.
  An unusual copy that is not recursive gets the note.
- **Not measured before `STOP`:** files of a stated size under 1 MiB, a `tar`, and what several commands of one line need together. Never: `mv` to another
  filesystem, `install`, downloads and `>`. A file that `rsync -c` would copy although size and time are the same counts as up to date.
- **Settings.** `KC_AGENT_DISK_{WARN,STOP}_{PERCENT,FREE_GIB}`, shared with the host's own guards. `KC_AGENT_DISK_OVERRIDES` sets the limits of single
  filesystems by mount point, as they are written: `{"/tmp": {"STOP_PERCENT": 90, "STOP_FREE_GIB": 1}}`, also `WARN_PERCENT` and `WARN_FREE_GIB`.
  A wrong entry is ignored and named by `fsa-resource preflight`. They are set by the user, never by an agent.

## When something fails

Tracking that fails never stops ordinary work; the gap is journalled, replayed later and shown as `INCOMPLETE`. A removal that
cannot be checked is refused. A damaged or missing inventory is never replaced silently: `fsa-resource repair` keeps the old file, and old
rows then recommend nothing without a new proof.

State: `~/.local/state/fullstack-agents/resources/` (SQLite, no credentials, bounded: closed rows are pruned, active ones never).

## Limits

- A hook sees the command line, not what a script does inside. A script can still remove anything the user account can.
- The Codex hook protects only after the user approved it in `/hooks` ([codex.md](codex.md)), and a command runs if Codex stops the hook at its time limit.
- `git worktree remove` deletes ignored files. They are part of what is compared right before the removal, but a file written in the
  last milliseconds is not seen.
- A step behind a condition is read as if it ran: after `if [ -d x ]; then cd x; fi; rm -rf y`, only `x/y` is looked at. The same holds for a
  group or loop behind `&&`: `make && { cd x; }; rm -rf y`.
  A `cd` whose directory is missing, that has a pattern (it may match several or none) or whose `&&` follows a step that may fail, is read both ways, each by itself; a removal behind
  more of them than can be looked at is refused. An assignment in such places is not read both ways: after `make && t=x; rm -rf $t`, only `x`
  is looked at. What `declare -l`, `-u` or `-n` makes of a value is not followed, nor a loop variable whose list turns out to be empty, nor what
  one round of a loop leaves to the next. `set -a` is not followed, so a variable it exports counts as missing in a child shell. The format
  of a `printf` whose output goes to `xargs` is not filled in.
- A function is read where the line calls it. When a line defines the same function twice, a call inside another function or through a variable may get the wrong one,
  and the command of `trap` is read with the folder and variables of the place where it stands, not with those at the end. A function that is
  defined behind a step that fails (`cd missing && f() { ...; }; f`) is read as if it were there, and so is one that is called before its
  definition. A function that calls itself is read for its first round only. `sh -c` texts are read as Bash, also where `sh` is dash, which
  knows neither `declare`, `function`, `pushd` nor `~+`.
- `find cache/ -name "*[^a-z]"` takes the slash at the end of the folder as part of its name, so it may select the folder itself. That is not seen.
- A link that the same line makes is not followed (`ln -s box l; rm -rf l/`), and a folder that `find ... -delete` removed still counts as there
  for a `cd` behind it. An `mv` whose target is a variable without quotes that turns out to be empty is read with the words as they stand.
- An absolute path behind the variable of a `mktemp` that fails is not seen (`d=$(mktemp -d missing/XXX); rm -rf $d/$PWD/box`).
- An `mv` of which only the shell knows both the source and the target is not followed (`set -- box old; mv "$1" "$2"; rm -rf old`). Nor is a
  relative folder that `pushd -n` put on the stack, the command of `script -c`, or what `tar --remove-files` and `rsync --delete` take away.
- Quotes around a folder name such as `'app/[id]'/*` are not seen, so a checkout in `app/i` or `app/d` next to it is refused too.
- The disk levels know these database programs, on the host and in a container (`docker exec`, `docker run`, Compose, also inside `sh -c`): `pg_restore`,
  `pg_dump`, `pg_dumpall`, `mysqldump`, `mariadb-dump` and `mongodump`. Not measured: a dump that `psql`, `mysql` or `mongorestore` reads, `COPY`,
  `pg_basebackup`, and a dump that goes through a pipe (`| gzip > x`). When the line does not tell in which folder of a container a file ends up (a variable, a
  `cd` that is not one plain absolute path), every mount of it and Docker's storage count, but not a further
  filesystem below such a mount. A symbolic link in a mounted folder is followed as the container sees it; one that belongs to the image itself is not
  seen. A folder of the host that only the shell knows (`$(git rev-parse
  --show-toplevel)`, a variable the line does not set) is not measured; `$PWD` and `$(pwd)` are known.
  Mounts that `--volumes-from` takes from another container count as well; when that container cannot be read (Docker does not answer, it is made in the
  same line, only the shell knows its name), such a dump is refused.
- Code inside a script file and aliases in a git configuration file are not seen by the command hook.
- The name of a Compose project that needs more than a plain `name:` is asked from `docker compose config`; without an answer in 2 seconds it is
  unknown, and a forced recreation or removal is refused. The same holds for files that come through a pipe (`-f -`): give the name with `-p`.
- Compose is asked with its files as they are before the command. A step that rewrites `compose.yml` or `.env` and an `up` on the same line are not
  seen together: run them as two commands. Variables set on the line are passed on; those of a sourced file (`. ./.env.prod`) or set after `set -a` are not.
- What `find -exec` or `xargs` creates is recorded as unproven, because either may run nothing and still succeed.
- Of a single file over 256 MB only samples are read; its change time decides the rest.
- Use is noticed from commands. Editor tools and files that are only read do not make a session a user of a checkout.
- The comparison at the end of work runs only when the session ran script-like or creating commands.
- Logs, lock and cache files, package folders and a changed file in `/etc` do not count as files a container wrote.
- A volume has no identity that Docker can remove by, so its name and age are asked again right before; the gap to the command remains.
  Any change of its size after the approval asks for a new review. A change that keeps the size is noticed only for PostgreSQL, whose
  running server tells its next transaction.
- A session that once used a shared resource stays listed as a user until its row is closed: FSA then keeps too much, never too little.
- A process is stopped only by a Python with `os.pidfd_open`; the builds that `uv` installs lack it, and that item of a cleanup then fails with a message.
- An attempt without a result for 6 hours counts as unproven. A project-local Codex installation cannot be verified.
- A remote Docker host is never inspected, so removals and forced recreation there are refused. An ordinary `up` there passes unchecked.
