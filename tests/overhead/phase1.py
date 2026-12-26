"""Matched local replay. No agents, services, account files, cargo, or application data."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

SIZES = {"small": [[2]], "medium": [[5]], "large": [[2, 3, 6], [4, 1]]}
WRITE = "from pathlib import Path; import sys; [Path(p).write_text('int x'+p[1:-2]+'(void){return 1;}') for p in sys.argv[1:]]"
REVIEW = "from pathlib import Path; import sys; assert all(Path(p).read_text()=='int x'+p[1:-2]+'(void){return 1;}' for p in sys.argv[1:])"


def trial(source, mode, size, new, root):
    folder = source / "plugins"
    task = (folder / "fullstack-agents/scripts/fsa-task" if mode == "claude"
            else folder / "fullstack-agents-codex/scripts/tasks.py")
    env = dict(os.environ, HOME=str(root), FSA_TASKS_DIR=str(root / "state"), PYTHONDONTWRITEBYTECODE="1")
    if mode == "t3":
        env["T3CODE_THREAD_ID"] = "fixture"

    def call(*args, data=None):
        return subprocess.run(args, input=json.dumps(data) if data else None, cwd=root, env=env, check=True,
                              stdout=subprocess.PIPE, text=True).stdout

    def cli(action, *args, data=None):
        return call(sys.executable, str(task), action, "--root", str(root), "--file", "tasks.md",
                    "--session", "sample", *args, data=data)

    call("git", "init", "-q", "-b", "main")
    limit = 5 if new else 1
    (root / ".claude").mkdir()
    (root / ".claude/fsa-team.conf").write_text(f"edit_budget={limit}\ngated_extensions=c\n")
    units = sum(len(wave) for wave in SIZES[size])
    jobs, serial = [], 0
    for wave, widths in enumerate(SIZES[size]):
        for width in widths:
            key = f"T{len(jobs)}"
            paths = [f"x{i}.c" for i in range(serial, serial + width)]
            serial += width
            jobs.append(dict(id=key, paths=paths, state="ready", kind="write", resources=[],
                             needs=["T0", "T1", "T2"] if wave else [], risks=["recovery"] if key == "T4" else []))
    start = time.perf_counter()
    flags = ["--schedule", "-"] if new else []
    initial = cli("init", *flags, *(v for j in jobs for v in ("--task", j["id"] + "|pending|Unit|")),
                  data=dict(jobs=jobs) if new else None)
    ops, workers, builds, reviews, done = 1, 0, 0, 0, []
    if mode == "t3":
        route = Path(task).with_name("t3_routing.py")
        assert json.loads(call(sys.executable, str(route), "target", "code"))["target"]["model"] == "gpt-6.3-astra"
    while len(done) < units:
        pending = [j for j in jobs if j["id"] not in done]
        ready = [j for j in pending if set(j["needs"]) <= set(done)]
        if new:
            wave_plan = json.loads(initial)["schedule"] if not done else json.loads(
                call(sys.executable, str(task), "schedule", "--root", str(root), "--input", "-",
                     data=dict(jobs=pending, done=done)))
            routes = wave_plan["ready"]
            assert set(routes) == {j["id"] for j in ready}
        else:
            routes = {j["id"]: "delegate" if j["risks"] or len(j["paths"]) > limit else "direct" for j in ready}
        for j in ready:
            paths = j["paths"]
            if routes[j["id"]] == "direct":
                for p in paths:
                    (root/p).write_text("int x" + p[1:-2] + "(void){return 1;}")
            else:
                call(sys.executable, "-c", WRITE, *paths)
                workers += 1
                if not new:  # UCM legacy worker check, then integrated lead batch.
                    call("cc", "-fsyntax-only", *paths)
                    builds += 1
        call("cc", "-fsyntax-only", *(p for j in ready for p in j["paths"]))
        builds += 1
        for j in ready:
            call(sys.executable, "-c", REVIEW, *j["paths"])
            reviews += 1
            done.append(j["id"])
        updates = [dict(id=j["id"], status="verifying", note="checked " + j["id"]) for j in ready]
        if new:
            cli("batch", "--input", "-", data=dict(updates=updates))
            ops += 1
        else:
            for u in updates:
                cli("set", "--id", u["id"], "--status", u["status"], "--note", u["note"])
                ops += 1
    return dict(seconds=round(time.perf_counter()-start, 4), admin=ops, worker_stubs=workers,
                checks=builds, review_stubs=reviews, units=units)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    for i in range(3):
        for size in SIZES:
            for mode in ("claude", "codex", "t3"):
                for new in ([False, True] if i % 2 == 0 else [True, False]):
                    with tempfile.TemporaryDirectory() as d:
                        values = trial((args.candidate if new else args.baseline).resolve(), mode, size, new, Path(d))
                        print(json.dumps(dict(run=i, size=size, mode=mode, candidate=new, **values)), flush=True)
