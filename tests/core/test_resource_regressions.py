"""One test per finding of the second independent review (R1-R33) that no other file covers. The numbers are those of that review."""
import contextlib
import io
import json
import os
import pwd
import sqlite3
import subprocess
import sys
import time
import tokenize
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_cli import T3_TABLES, CommandCase  # noqa: E402
from test_resource_hooks import FakeDocker, HookCase  # noqa: E402
from test_resource_safety import Engine, container  # noqa: E402
from test_resource_store import Case  # noqa: E402

import command_risk  # noqa: E402
import git_state  # noqa: E402
import hook_health  # noqa: E402
import resource_answer as answer  # noqa: E402
import resource_cleanup as cleanup  # noqa: E402
import resource_detect  # noqa: E402
import resource_docker  # noqa: E402
import resource_evidence as evidence  # noqa: E402
import resource_hooks as hooks  # noqa: E402
import resource_inspect as inspection  # noqa: E402
import resource_review as review  # noqa: E402
import resource_store as store  # noqa: E402
import resource_t3  # noqa: E402
import shell_commands  # noqa: E402


class Spellings(HookCase):
    def setUp(self):
        super().setUp()
        self.git("worktree", "add", "-q", str(self.repo / "box"), "-b", "demo")

    def track(self, path, owner="lead-1", kind="artifact"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch() if path.suffix else path.mkdir(exist_ok=True)
        with store.connect() as db:
            store.record(db, store.Actor(owner), {"kind": kind, "identity": str(path), "name": path.name, "ownership": store.CREATED})

    def test_r1_anothers_resource_in_a_renewed_directory(self):
        target = self.repo / "target"
        self.track(target)
        (target / "CACHEDIR.TAG").touch()
        self.allowed("rm -rf target && cargo build")
        self.track(target / "theirs", "lead-2")
        self.refused("rm -rf target && cargo build")

    def test_r2_r3_r4_r7_expansions_and_fixed_operands(self):
        (self.repo / "other").mkdir()
        (self.repo / "other/f").touch()
        self.track(self.repo / "saved.sql", kind="backup")
        for command in ("rm -rf b{ox,ar}", "rm -rf {a..c} {box,}", "find other -exec rm -rf box \\;", "find other -type f -exec sh -c 'rm -rf box' \\;",
                        'git clean -ffd -- "$PWD/box"', "git clean -ffd -- b{ox,ar}", "git -c clean.requireForce=false clean -- saved.sql",
                        "git worktree remove b{ox,}"):
            self.refused(command)
        for command in ("rm -rf bo{x..z}", "rm -rf {a..z..1}ox", "find other -name f -execdir rm -rf ../box \\;", "(cd other) ; find . -name f -execdir rm -rf ../box \\;",
                        "sh -c 'cd other; ls'; find other -name f -exec sh -c 'rm -rf box' \\;", "find . -name f -exec sh -c 'cd other/.. && rm -rf box' \\;",
                        "find . -name f -exec sh -c 'rm -rf \"$(dirname \"$1\")\"' _ {} \\;", "find . -name f -exec rm -rf {}/../../box \\;",
                        "find . -name f -exec sh -c 'cd \"$1\" && rm -rf box' _ {} \\;"):
            self.refused(command)
        (self.repo / "other/f.bak").touch()
        self.track(self.repo / "other/f.sql", kind="backup")
        for command in ("find . -name f -exec rm -f {}.sql \\;", "find . -name f | xargs -I{} rm -f {}.sql", "find . -name f -exec sh -c 'rm -f \"$1.sql\"' _ {} \\;",
                        "t=box; (t=dist); rm -rf $t", "t=box; find other -name f -exec sh -c 't=dist; echo $t' \\; ; rm -rf $t", "t=box; sh -c 't=dist'; rm -rf $t"):
            self.refused(command)
        for command in ("find . -name f -exec rm -f {}.bak \\;", "find . -name f | xargs -I{} rm -f {}.bak", "t=box; (t=dist; rm -rf $t)"):
            self.allowed(command)
        (self.repo / "other/box/.git").mkdir(parents=True)
        for command in ("find . -path './other/f' -execdir rm -rf box \\;", "find ./other/ -path './other/f' -execdir rm -rf box \\;",
                        "find oth* -path 'other/f' -execdir rm -rf box \\;", "find . -path './other/box' -exec rm -rf {} +"):
            self.refused(command)
        self.refused("find other -name f -execdir rm -rf box \\;")
        (self.repo / "box01/.git").mkdir(parents=True)
        for command in ("rm -rf box{01..03}", "rm -rf box{3..01..2}", "rm -rf box{00..10}"):
            self.refused(command)
        for command in ("rm -rf box{1..3}", "rm -rf box{02..09..3}", "find . -name f -execdir rm -rf dist \\;", "find . -name f -execdir grep -l x {} \\;",
                        "rm -rf {dist,build}", "find other -name '*.pyc' -exec rm {} \\;", "git clean -n -- box"):
            self.allowed(command)

    def test_words_stand_for_what_the_shell_makes_of_them(self):
        for path in ("dir[1]/box/.git", "src/foo", "cache/src/foo/.git", "other"):
            (self.repo / path).mkdir(parents=True)
        for command in ("find 'dir[1]' -name box -exec rm -rf {} +", "rm -rf 'dir[1]/box'", "find src -name foo -exec rm -rf cache/{} \\;",
                        "find src -name foo | xargs -I{} rm -rf cache/{}", "(cd cache; find src -name foo) | (cd cache; xargs rm -rf)",
                        "t=box; (for t in dist; do echo $t; done); rm -rf \"$t\"", "for t in dist; do echo $t; done; t=box; rm -rf $t",
                        "t=dist; eval 't=box'; rm -rf \"$t\"", "eval 'cd cache/src'; rm -rf foo", "(eval 't=box'; rm -rf $t)"):
            self.refused(command)
        for command in ("find . -name box -exec rm -rf {}.bak \\;", "find src -name foo -exec rm -rf dist/{} \\;", "t=dist; (eval 't=box'); rm -rf $t", "for t in dist build; do rm -rf $t; done"):
            self.allowed(command)

    def test_what_the_real_bash_removed_unseen(self):
        """Found by comparing generated commands with what bash did."""
        for path in ("app/i/dist/.git", "cache/src/foo/.git", "app/[id]/copy/.git", "app/[id]/dist", "dist", "src"):
            (self.repo / path).mkdir(parents=True)
        for command in ("cd typo; rm -rf box", "cd typo; git worktree remove box", "cd typo && cd src; rm -rf box",
                        "d=build; mkdir -p $d && cd $d && rm -rf ../box", "echo 'Entering build'; cd build; rm -rf box", "find 'app/[id]'/c* -maxdepth 0 -exec rm -rf {} +",
                        "t=dist; unset t; rm -rf cache/$t", "eval 'cd dist' 2>&1 | tee log; rm -rf box", "cd dist | cat; rm -rf box", "cd dist & rm -rf box",
                        "(export t=dist); t=dist; sh -c 'rm -rf cache/$t'", "cd typo && ls; (rm -rf box)", "t=box; eval 'cd typo'; rm -rf $t", "rm -rf cache/dist; cd dist/cache; rm -rf box",
                        "t=dist; sh -c 'rm -rf cache/$t'", "rm -rf cache/$t; t=dist", "cd 'app/[id]'; rm -rf c*", "rm -rf 'app/[id]'/c*"):
            self.refused(command)
        for command in ("mkdir -p new && cd new && rm -rf box", "export t=dist; sh -c 'rm -rf cache/$t'", "cd 'app/[id]' && rm -rf d*", "t=dist; (rm -rf cache/$t)",
                        "f() { rm -rf \"$d\"/*; }; d=src; f", "cd cache && rm -rf box", "cd typo && rm -rf *", "d=build; mkdir -p $d && cd $d && rm -rf box",
                        "cd 'app/[id]' && rm -rf dist", "find . -name nothing | xargs rm -rf", "cd typo && ls && rm -rf box"):
            self.allowed(command)

    def test_wildcards_mean_what_is_in_their_own_folder(self):
        for path in ("app/[id]/copy/.git", "app/[slug]/dist", "src/foo/.git", "lib/dist"):
            (self.repo / path).mkdir(parents=True)
        for command in ("cd 'app/[id]' && rm -rf *", "cd 'app/[id]' && rm -rf ./*", "rm -rf 'app/[id]'/*", "rm -rf src/*", "rm -rf ./src/*", "rm -rf src/{*,.*}",
                        "cd lib && rm -rf ../src/*", "cd src; rm -rf ./*"):
            self.refused(command)
        for command in ("cd 'app/[slug]' && rm -rf ./*", "cd 'app/[slug]' && rm -rf *", "rm -rf lib/*", "cd lib && rm -rf ./*", "rm -rf 'app/[slug]'/*"):
            self.allowed(command)

    def test_an_unquoted_variable_is_several_words(self):
        (self.repo / "dist").mkdir()
        for command in ('D="dist box"; rm -rf $D', 'D="dist box"; for d in $D; do rm -rf "$d"; done', 'D="dist box"; find $D -maxdepth 0 -exec rm -rf {} +',
                        'B="nothing demo"; git branch -D $B', 'W="nothing box"; git worktree remove $W', 'D="dist box"; rm -rf ./$D', 'D="src box"; eval "rm -rf $D"',
                        'export D="dist box"; sh -c \'rm -rf $D\''):
            self.refused(command)
        for command in ('T=$(mktemp -d); rm -rf $T', 'T=$(mktemp -d -p /tmp x.XXXX); for d in $T; do rm -rf $d/a; done', "T=`mktemp -d`; rm -rf $T/a", 'D="dist box"; rm -rf "$D"', 'D="dist build"; rm -rf $D', 'D="dist build"; for d in $D; do rm -rf "$d"; done'):
            self.allowed(command)
        FakeDocker.there = {("container", "a"): "1"}
        self.refused('C="nothing a"; docker rm -f $C')

    def test_a_program_named_by_a_variable(self):
        FakeDocker.there = {("database", "pg/live"): "1"}
        with mock.patch.object(hooks, "_object_removal", lambda kind, name, docker: name if (kind, name) in docker.there else ""):
            for command in ('P="docker exec -i pg psql -U a"; $P -c "drop database live"', 'P="sudo docker exec pg psql"; for d in old live; do $P -c "drop database if exists $d with (force)"; done',
                            'R="rm -rf"; $R box', 'docker exec pg psql -c "drop database if exists $UNKNOWN"', 'docker exec pg psql -c "drop database ${UNKNOWN}"'):
                self.refused(command)
            for command in ('P="docker exec -i pg psql -U a"; $P -c "drop database if exists old"', 'for d in old older; do docker exec pg psql -c "drop database if exists $d"; done'):
                self.allowed(command)
        made = resource_detect.read('P="docker exec pg psql"; for d in a b; do $P -c "create database $d"; done', str(self.repo)).created
        self.assertEqual([event["identity"] for event in made], ["pg/a", "pg/b"])

    def test_a_directory_that_mkdir_cannot_make(self):
        (self.repo / "file").touch()
        for command in ("mkdir missing/sub; cd missing/sub; rm -rf box", "mkdir -p file; cd file; rm -rf box", "mkdir -p file/sub; cd file/sub; rm -rf box"):
            self.refused(command)
        for command in ("mkdir -p missing/sub; cd missing/sub; rm -rf box", "mkdir a; mkdir a/b; cd a/b; rm -rf box", "mkdir -pv a/b && cd a && rm -rf box",
                        "mkdir -m 755 a; cd a; rm -rf box"):
            self.allowed(command)

    def test_a_directory_this_line_removes(self):
        (self.repo / "dist").mkdir()
        for command in ("rm -rf dist; cd dist; rm -rf box", "mkdir new; rm -rf new; cd new; rm -rf box", "rm -rf dist; mkdir dist/sub && cd dist; rm -rf box",
                        "find . -name nothing -exec rm -rf dist \\;; mkdir dist && cd dist; rm -rf box"):
            self.refused(command)
        for command in ("rm -rf dist; mkdir dist && cd dist; rm -rf box", "rm -rf dist; mkdir -p dist/a; cd dist/a; rm -rf box"):
            self.allowed(command)
        resource_detect.read("rm -rf /; mkdir -p new", str(self.repo))

    def test_what_a_failed_cd_leaves_out(self):
        for path in ("dist", "app/only/.git"):
            (self.repo / path).mkdir(parents=True)
        for rest in ("{ ls; cd dist; }", "(ls; cd dist); cd .", "eval 'ls; cd dist'", "{ { ls; cd dist; }; cd dist; }", "ls | cat && cd dist", "{ cd typo; } && cd dist",
                     "if ls; then cd dist; fi", "sh -c 'cd dist; ls' && cd dist"):
            self.refused(f"cd missing && {rest}; rm -rf box")
        for command in ("{ cd missing; } && cd dist; rm -rf box", "cd missing && ls || cd typo && ls; rm -rf box", "cd missing | cat && (ls) && cd dist; rm -rf box", "(ls; ls) & cd missing && ls & rm -rf box", "(cd missing || exit 1) && cd dist; rm -rf box"):
            self.refused(command)
        for command in ("cd missing && { ls; rm -rf box; }", "cd missing && eval 'ls; rm -rf box'", "{ cd missing; } && rm -rf box", "cd missing && cd app || exit 1; rm -rf box",
                        "cd missing && cd app || { echo no; exit 1; }; rm -rf only", "cd missing || cd app && cd ..; rm -rf only"):
            self.allowed(command)

    def test_a_cd_that_a_failed_step_skips(self):
        for path in ("dist", "app", "app/box/.git"):
            (self.repo / path).mkdir(parents=True)
        for command in ("mkdir dist && cd dist; rm -rf box", "npm run build && cd dist; rm -rf box", "(make) && cd dist; rm -rf box", "mkdir missing/sub && cd dist; rm -rf box",
                        "make && cd dist || echo no; rm -rf box", "sh -c 'make && cd dist' && cd typo; rm -rf box"):
            self.refused(command)
        for command in ("make && cd dist && rm -rf box", "make && (cd dist; rm -rf box)", "make && { cd dist; rm -rf box; }", "make; cd dist; rm -rf box",
                        "mkdir -p dist && cd dist; rm -rf box", "make && cd dist || exit 1; rm -rf box", "cd typo || { echo no; exit 1; }; rm -rf box",
                        "echo start && cd dist; rm -rf box", "cd typo || exit 1; rm -rf *"):
            self.allowed(command)

    def test_a_group_in_a_pipeline_is_a_shell(self):
        for path in ("dist", "cache/src/.git"):
            (self.repo / path).mkdir(parents=True)
        for command in ("{ cd dist; ls; } 2>&1 | tee log; rm -rf box", "if true; then cd dist | cat; fi; rm -rf box", "for d in dist; do cd $d; done | cat; rm -rf box",
                        "t=src; for t in dist; do echo $t; done | cat; rm -rf cache/$t", "{ cd dist; ls; } & rm -rf box", "ls | { cd dist; ls; }; rm -rf box",
                        "{ { cd dist; }; ls; } | cat; rm -rf box"):
            self.refused(command)
        for command in ("{ cd dist; rm -rf box; } | tee log", "ls | while read x; do cd dist; rm -rf box; done", "{ cd dist; }; rm -rf box", "{ (cd dist; rm -rf box); } | cat",
                        "t=src; for t in dist; do rm -rf cache/$t; done | cat"):
            self.allowed(command)

    def test_a_quoted_part_keeps_its_blanks(self):
        for path in ("my box/build/.git", "my box/dist"):
            (self.repo / path).mkdir(parents=True)
        for command in ('base="my box"; target=build; rm -rf "$base"/$target', 'base="my box"; t="build dist"; rm -rf "$base"/$t', 't="build dist"; rm -rf "my box/"$t',
                        'D=" box"; rm -rf $D'):
            self.refused(command)
        for command in ('base="my box"; target=dist; rm -rf "$base"/$target', 'base="my box"; t="dist nothing"; rm -rf "$base"/$t'):
            self.allowed(command)

    def test_an_exit_that_ends_only_its_own_shell(self):
        for path in ("dist", "app/only/.git"):
            (self.repo / path).mkdir(parents=True)
        for command in ("cd missing || (exit 1); rm -rf box", "cd missing || { echo failed; exit 1; } | tee log; rm -rf box", "cd missing || (echo no; exit 1); rm -rf box",
                        "cd missing || exit 1 | cat; rm -rf box", "cd missing || sh -c 'exit 1'; rm -rf box", "(cd missing || exit 1); cd typo || ls; rm -rf box",
                        "cd missing || { test -f x && exit 1; }; rm -rf box", "cd missing || { if ls x; then exit 1; fi; }; rm -rf box",
                        "f() { cd missing || return 1; ls; }; f; rm -rf box", "sh -c 'cd missing || exit 1'; rm -rf box", "cd missing || { ls | (exit 1); }; rm -rf box"):
            self.refused(command)
        for command in ("cd missing || { echo no >&2; exit 1; }; rm -rf box", "cd missing || { echo no | tee log; exit 1; }; rm -rf box", "(cd missing || exit 1; rm -rf box)",
                        "f() { cd missing || return 1; rm -rf box; }; f", "cd missing || { echo no && exit 1; }; rm -rf box",
                        "f() { cd missing || { echo no; return 1; }; rm -rf box; }; f"):
            self.allowed(command)

    def test_a_cd_in_a_function_counts_only_where_it_runs(self):
        for path in ("dist/safe", "app/only/.git", "plain"):
            (self.repo / path).mkdir(parents=True)
        for command in ("f() { cd dist; ls; }; rm -rf box", "{ f() { cd dist; }; f | cat; }; rm -rf box", "if true; then function f { cd dist; }; fi; rm -rf box", "f() { cd dist && ls; }; f | tee log; rm -rf box", "function f { cd dist; ls; }; rm -rf box", "function f() { cd dist; }; rm -rf box",
                        "f() {\n  cd dist\n  { ls; }\n  cd safe\n}\nrm -rf box", "f() { cd missing || exit 1; }; f | cat; rm -rf box", "f() { cd app; }; f; rm -rf only",
                        "f() { rm -rf box; }; f", "function f { rm -rf box; }; f", "f() { cd missing; rm -rf box; }; f", "f () { cd dist; }; g() { cd plain; }; rm -rf box",
                        "{ cd missing || return 1; rm -rf box; }", "cd missing || return 1; rm -rf box", "a=(); cd app; rm -rf only"):
            self.refused(command)
        for command in ("f() { cd dist; rm -rf box; }; f", "f() { cd dist || return 1; rm -rf box; }; f", "f() ( cd dist; rm -rf box ); f", "a=(); cd dist; rm -rf box",
                        "f() { { cd dist; }; rm -rf box; }; f", "function f { cd dist || { echo no; return 1; }; rm -rf box; }; f", "f() { cd app; }; rm -rf plain"):
            self.allowed(command)
        for command in ("f() { git branch later; }; f", "f() ( git branch later )"):
            self.assertEqual([event["link"] for event in resource_detect.read(command, str(self.repo)).created], [""], command)

    def test_a_function_works_where_it_is_called(self):
        for path in ("dist", "app/only/.git", "plain/keep"):
            (self.repo / path).mkdir(parents=True)
        for command in ("f() { rm -rf only; }; cd app; f", "function f\n{ cd dist; }; rm -rf box", "f() # why\n{ cd dist; }\nrm -rf box", "function f ()\n{\n  cd dist\n}\nrm -rf box",
                        "a() { b; }; b() { rm -rf only; }; cd app; a", "f() { rm -rf only; }; (cd app; f)", "f() { rm -rf only; }; cd app && x=$(f)", "f() ( rm -rf only ); cd app; f",
                        "f() { rm -rf $t; }; t=box; f", "f() { rm -rf box; }; trap f EXIT", "f() { rm -rf box; f; f; f; }; f", "f() { rm -rf box; }", "f() { g() { rm -rf only; }; }; f; cd app; g",
                        "f() { case $x in a) cd dist;; esac; }; rm -rf box", "f() { test -d x || return 1; echo ok; }; f && cd dist; rm -rf box",
                        "die() { echo no; return 1; }; cd missing || die; rm -rf box", "f() { rm -rf only; }; cd app; f; f() { :; }",
                        "f() { g() { ls; }; cd dist; g; }; cd missing && f; rm -rf box", "cd missing && (g() { ls; }; cd dist; g); rm -rf box"):
            self.refused(command)
        for command in ("f() { rm -rf box; }; cd dist; f", "die() { echo no; exit 1; }; cd missing || die; rm -rf box", "log() { echo no; return 0; }; cd missing || { log; exit 1; }; rm -rf box",
                        "f() { cd dist; }; f; rm -rf box", "f() { rm -rf plain; }; f", "f() {\n  cd dist\n  rm -rf box\n}\nf", "f() { g() { ls; }; cd dist; g; rm -rf box; }; cd missing && f"):
            self.allowed(command)

    def test_a_local_variable_ends_with_its_function(self):
        (self.repo / "dist").mkdir()
        for command in ('t=dist; f() { local t=box; rm -rf "$t"; }; f', 't=dist; f() { declare t=box; rm -rf "$t"; }; f', 't=box; f() { local t=dist; ls; }; f; rm -rf "$t"',
                        't=box; f() { local t; t=dist; ls; }; f; rm -rf "$t"', "for t in box; do f() { local t=dist; ls; }; f; rm -rf $t; done", "t=dist; declare t=box; rm -rf $t",
                        "t=box; f() { local t; for t in dist x; do ls; done; }; f; rm -rf $t",
                        "t=dist; f() { declare -g t=box; }; f; rm -rf $t", "t=dist; f() { local t=x; g; }; g() { local t=box; rm -rf $t; }; f",
                        'f() { declare t; t=dist; }; for t in box; do f; rm -rf "$t"; done', "t=box; f() { typeset t; t=dist; }; f; rm -rf $t", "t=dist; f() { declare -gx t=box; }; f; rm -rf $t",
                        "t=box; declare t; rm -rf $t", "t=box; f() { declare -p t; rm -rf $t; }; f", "t=dist; f() { t=box; declare -p t; }; f; rm -rf $t", "t=box; f() { declare -f t; rm -rf $t; }; f",
                        "t=dist; f() { local t=x; declare -g t=box; }; f; rm -rf $t", "f() { local t=box; declare -g t=dist; rm -rf $t; }; f", "f() { local t=x; g; }; g() { declare -g t=box; }; t=dist; f; rm -rf $t",
                        "for t in dist; do f() { local t=x; declare -g t=box; }; f; rm -rf $t; done", "f() { local t=box; t=box; local t; rm -rf $t; }; t=dist; f",
                        "export t=box; f() { declare +x t=dist; sh -c 'rm -rf $t'; }; f", "export t=box; f() { local t; sh -c 'rm -rf $t'; }; f",
                        "export t=box; f() { local t=dist; export -n t; sh -c 'rm -rf $t'; }; f", "t=box; f() { local t=dist; g; }; g() { unset t; rm -rf $t; }; f",
                        "t=dist; f() { local t; rm -rf ./box/$t; }; f", "t=dist; f() { local t=x; g; }; g() { unset t; t=box; }; f; rm -rf $t",
                        "t=dist; export t=box; f() { local t; bash -c 'rm -rf \"$t\"'; }; f", "t=dist; export t=box; f() { declare +x t; bash -c 'rm -rf \"$t\"'; }; f",
                        't=dist; f() { local t; for t in box; do local t; rm -rf "$t"; done; }; f', "t=dist; f() { local t=dist; for t in box; do (local t; rm -rf $t); done; }; f",
                        't=dist; t=box; f() { local -I t; rm -rf "$t"; }; f', "t=dist; for t in box; do f() { local -I t; rm -rf $t; }; f; done",
                        't=dist; f() { (local t=foo); local t; rm -rf "box/$t"; }; f', "export t=box; f() { local t=foo; export -n t; g; }; g() { local t; t=dist; bash -c 'rm -rf \"$t\"'; }; f",
                        "export t=dist; f() { local t; for t in \"$t\" cache; do bash -c 'rm -rf \"box/$t\"'; done; }; f", 't=dist; f() { local t; for t in "$t" x; do rm -rf "box/$t"; done; }; f',
                        't=box; for t in "$t" dist; do rm -rf "$t"; done', "t=box; for u in \"$t\"; do t=dist; rm -rf $u; done",
                        "export t=box; f() { local -a t; for t in dist; do bash -c 'rm -rf \"box/$t\"'; done; }; f", "export t=box; f() { local -l t; for t in BOX; do bash -c 'rm -rf \"$t\"'; done; }; f"):
            self.refused(command)
        for command in ('t=box; f() { local t=dist; rm -rf "$t"; }; f', 't=dist; f() { local t=box; ls; }; f; rm -rf "$t"', 't=box; f() { local t; t=dist; rm -rf "$t"; }; f',
                        "export t=box; f() { local t=dist; sh -c 'rm -rf $t'; }; f", "t=dist; f() { declare -p t; rm -rf $t; }; f",
                        "export t=box; f() { local t; t=dist; bash -c 'rm -rf \"$t\"'; }; f", "t=box; f() { local t; for t in dist; do local t; rm -rf $t; done; }; f",
                        "export t=box; f() { local t; for t in dist; do bash -c 'rm -rf \"$t\"'; done; }; f", "t=box; f() { local t=dist; (local t; rm -rf $t); }; f", 't=dist; for t in "$t" cache; do rm -rf "$t"; done'):
            self.allowed(command)

    def test_a_child_shell_has_only_what_was_exported(self):
        (self.repo / "dist").mkdir()
        loop = 'for d in "$b" cache; do rm -rf "box/$d"; done'
        for command in (f"b=dist; bash -c '{loop}'", f"{loop}; b=dist", "b=dist; bash -c 'x=\"$b\"; rm -rf \"box/$x\"'", 'x="$b"; rm -rf "box/$x"; b=dist', 'x="$b"; for d in "$x"; do rm -rf "box/$d"; done; b=dist',
                        "b=dist; bash -c 'x=box/$b; rm -rf \"$x\"'", "b=dist; bash -c 'cd \"$b\"; rm -rf box'", "b=dist; bash -c 'cd \"box/$b\" && rm -rf ../box'", f"b=dist; bash -c 'export b; {loop}'",
                        "b=dist; bash -c 'for d in \"$b\"; do for e in \"$d\"; do rm -rf \"box/$e\"; done; done'", "for d in dist; do bash -c 'for e in \"$d\"; do rm -rf \"box/$e\"; done'; done",
                        f"b=dist; bash <<'END'\n{loop}\nEND", f"b=dist; bash -c '{loop}' _ \"$b\"", "b=dist; echo 'cd \"$b\"; rm -rf box' | bash"):
            self.refused(command)
        for command in (f"export b=dist; bash -c '{loop}'", f"b=dist bash -c '{loop}'", f"b=dist; {loop}", f"b=dist; ({loop})", f"bash -c 'b=dist; {loop}'", f"f() {{ {loop}; }}; b=dist; f",
                        'b=dist; bash -c "cd $b && rm -rf box"', 'b=dist; bash -c "x=$b; rm -rf box/\\$x"', "b=dist; bash <<END\ncd $b\nrm -rf box\nEND", 'b=dist; echo "cd $b; rm -rf box" | bash',
                        "b=dist; bash -c 'rm -rf \"$b\"'", """trap 'for d in "$t"; do rm -rf "$d"; done' EXIT; t=$(mktemp -d)"""):
            self.allowed(command)

    def test_which_shell_fills_in_a_variable(self):
        (self.repo / "dist").mkdir()
        for command in ('bash -c "x=dist; rm -rf box/$x"', 'bash -c "for d in dist; do rm -rf box/$d; done"', "bash <<END\nx=dist\nrm -rf box/$x\nEND", 'eval "x=dist; rm -rf box/$x"', 'echo "x=dist; rm -rf box/$x" | bash',
                        'x=box; bash -c "x=dist; rm -rf $x"', 'for x in dist box; do bash -c "x=dist; rm -rf $x"; done', "export t; bash -c 'rm -rf box/$t'; t=dist", 't=dist; bash -c "rm -rf box/$t/\\$t"; bash -c "rm -rf box/\\$t"'):
            self.refused(command)
        for command in ('bash -c "x=dist; rm -rf box/\\$x"', "bash <<END\nx=dist\nrm -rf box/\\$x\nEND", 'eval "x=dist; rm -rf box/\\$x"', 'x=dist; bash -c "x=box; rm -rf $x"', 'd=dist; bash -c "rm -rf box/$d"',
                        'for d in "dist"; do bash -c "rm -rf box/$d"; done', 'd=dist; bash -c "cd $d && d=x && rm -rf box"'):
            self.allowed(command)

    def test_a_value_that_comes_too_late(self):
        (self.repo / "dist").mkdir()
        for command in ('x="$t"; t=dist; rm -rf "box/$x"', 'x="$t"; t=dist; f() { rm -rf "box/$x"; }; f', 't=a; unset t; x=box/$t; t=dist; rm -rf "$x"', 'cd "box/$t" && rm -rf ../box; t=dist', 'cd "$t"; rm -rf box; t=dist'):
            self.refused(command)
        for command in ('t=dist; x="$t"; t=box; rm -rf "$x"', """trap 'x="$t"; rm -rf "$x"/*' EXIT; t=$(mktemp -d)""", """trap 'cd "$t" && rm -rf *' EXIT; t=$(mktemp -d)""",
                        'end() { cd "$t" && rm -rf *; }; trap end EXIT; t=$(mktemp -d)', 't=dist; cd "$t"; rm -rf box'):
            self.allowed(command)

    def test_a_loop_over_folders(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ('for d in dist app; do (cd "$d" && rm -rf only); done', "for d in app dist; do cd $d; rm -rf only; cd ..; done", 'for d in dist; do cd "$d" && rm -rf ../box; done', 'for d in dist missing; do cd "$d"; rm -rf box; done',
                        'for d in ./*/; do (cd "$d" && rm -rf only); done', "for d in dist app; do pushd $d; rm -rf ./only; popd; done", 'for d in dist; do cd "$d"; cd ..; rm -rf box; done', 'for d in "$PWD/app"; do cd "$d" && rm -rf only; done',
                        "bash -c 'for d in \"$t\"; do cd \"app/$d\" && rm -rf only; done'; t=dist"):
            self.refused(command)
        for command in ('for d in dist app; do (cd "$d" && rm -rf box node_modules); done', "for d in app dist; do cd $d; rm -rf target; cd ..; done", "for d in dist app; do pushd $d; rm -rf ./box; popd; done"):
            self.allowed(command)

    def test_a_cd_that_cannot_go_there(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "app/web").mkdir()
        (self.repo / "dist").mkdir()
        for command in ('cd "build/$t"; rm -rf box; t=dist', 'for d in . app; do (cd "$d"/*/; rm -rf box); done', "cd app/*/; rm -rf box", "cd ap*; rm -rf only", "cd ap*/ && rm -rf only", "cd app dist; rm -rf box",
                        'for d in "app dist"; do cd $d; rm -rf box; done', 'mkdir "a b"; d="a b"; cd $d; rm -rf box', 'cd "missing/$t"; rm -rf box', 'cd "app/$t"; rm -rf box', 'for d in dist; do rm -rf "$d"; cd "$d"; rm -rf box; done', 'for d in missing; do cd "$d" || echo no; rm -rf box; done', "cd di*; rm -rf ../box"):
            self.refused(command)
        for command in ('cd "missing/$t" && rm -rf box', 'cd "missing/$t" || exit 1; rm -rf box', 'cd "missing/$t"; rm -rf target', 'd=$(mktemp -d); cd "$d"; rm -rf box',
                        'for d in missing; do cd "$d" || exit 1; rm -rf box; done', 'for d in missing; do cd "$d" && rm -rf box; done', 'for d in new; do mkdir -p "$d" && cd "$d" && rm -rf box; done', 'for d in new; do mkdir -p "$d"; (cd "$d"; rm -rf box); done',
                        "cd di* && rm -rf box", "cd app/* && rm -rf box",
                        'for d in */; do (cd "$d"; rm -rf box node_modules); done'):
            self.allowed(command)

    def test_a_cd_is_sure_only_when_its_folder_is(self):
        for name in ("app/only/.git", "app/i", "app/[ab]", "dist"):
            (self.repo / name).mkdir(parents=True)
        (self.repo / "dist.log").touch()
        for command in ("cd 'app/[id]'; rm -rf box", 'd=$(mktemp -d ./tmp.XXXXXX); cd "$d/build"; rm -rf box', 'd=$(mktemp ./tmp.XXXXXX); cd "$d"; rm -rf box', "cd missing/../dist; rm -rf box",
                        "cd nosuch*/../dist; rm -rf box", "cd ./missing/../dist; rm -rf box", "cd dist/../app; rm -rf only"):
            self.refused(command)
        for command in ("cd 'app/[ab]'; rm -rf box", "cd dist/../app; rm -rf box", "cd ../repo/dist; rm -rf box", "cd di*/ && rm -rf box", 'd=$(mktemp -dt x.XXXXXX); cd "$d"; rm -rf box',
                        'd=$(mktemp -d); mkdir -p "$d/build"; cd "$d/build"; rm -rf box', 'd=$(mktemp -d); mkdir "$d/build"; cd "$d/build"; rm -rf ./*'):
            self.allowed(command)

    def test_a_doubled_slash_is_the_root(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in (f"rm -rf /{self.repo}/box", 'rm -rf "$nope_x/$PWD/box"', f"cd /{self.repo}/app; rm -rf only", f"cd //{self.repo}/ap*/; rm -rf only", f"rm -rf /{self.repo}/b*"):
            self.refused(command)
        self.allowed(f"rm -rf /{self.repo}/dist")
        for command in ("rm -rf //", "rm -rf //etc", "rm -rf ///etc/", "cd //etc; rm -rf ."):
            self.assertIn("catastrophic", [level for level, _ in command_risk.classify(command, self.repo)], command)

    def test_a_subshell_knows_the_folder_before(self):
        (self.repo / "app/[id]/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("cd dist/../dist; f() ( cd ~-; rm -rf 'app/[id]' ); f", "cd dist; (cd -; rm -rf 'app/[id]' box)", 'cd dist; (cd "$OLDPWD"; rm -rf box)', "cd dist; bash -c 'cd -; rm -rf box'"):
            self.refused(command)
        for command in ("cd dist; (cd -; rm -rf dist)", 'cd dist; (cd "$OLDPWD"; rm -rf dist)', "cd dist; (cd ..; cd -; rm -rf box)"):
            self.allowed(command)

    def test_a_cd_is_judged_by_its_value(self):
        for name in ("app/only/.git", "dist", "web/[ab]", "web/a", "web/b"):
            (self.repo / name).mkdir(parents=True)
        for command in ('d=missing/../dist; cd "$d"; rm -rf box', "d='ap*'; cd $d; rm -rf only", "d='no*'; cd $d; rm -rf box", "cd web/[ab]; rm -rf box", "for d in 'missing/../dist'; do cd \"$d\"; rm -rf box; done"):
            self.refused(command)
        for command in ('d=app/../dist; cd "$d"; rm -rf box', "d='di*'; cd $d && rm -rf box"):
            self.allowed(command)

    def test_a_fresh_folder_is_sure_only_when_it_is_made(self):
        for command in ('d=$(mktemp -d missing/tmp.XXXXXX); cd "$d"; rm -rf box', 'd=$(mktemp -d -p missing); cd "$d"; rm -rf box', 'd=$(mktemp -d --tmpdir=/missing); cd "$d"; rm -rf box', 'd=$(mktemp -du); cd "$d"; rm -rf box',
                        'd=$(mktemp -d --dry-run); cd "$d"; rm -rf box', 'd=$(mktemp -d /tmp/x.XX); cd "$d"; rm -rf box', 'd=$(mktemp -d); mkdir "$d/a/b"; cd "$d/a/b"; rm -rf box', 'd=$(mktemp -d); rm -rf "$d"; cd "$d"; rm -rf box',
                        'd=$(mktemp -d t.XXXXXX); cd dist; cd "$d"; rm -rf ../box', 'a=$(mktemp -d); b=$(mktemp -d); mkdir "$a/x"; cd "$b/x"; rm -rf box'):
            self.refused(command)
        for command in ('d=$(mktemp -d); cd "$d"; rm -rf box', 'd=$(mktemp -d /tmp/x.XXXXXX); cd "$d"; rm -rf box', 'd=$(mktemp -d "${TMPDIR:-/tmp}/x.XXXXXX"); cd "$d"; rm -rf box', 'd=$(mktemp -d -p /tmp x.XXX); cd "$d"; rm -rf box',
                        'd=$(mktemp -d -t x.XXXXXX 2>/dev/null); cd "$d"; rm -rf box', 'd=`mktemp -d`; cd "$d"; rm -rf box', 'd=$(mktemp -d); mkdir "$d/a" "$d/a/b"; cd "$d/a/b"; rm -rf box', 'd=$(mktemp -d); mkdir -p "$d/a/b"; cd "$d/a/b"; rm -rf box',
                        'd=$(mktemp -d); trap \'rm -rf "$d"\' EXIT; cd "$d"; rm -rf box'):
            self.allowed(command)

    def test_a_folder_that_was_moved_or_removed_is_no_longer_there(self):
        for name in ("dist", "app"):
            (self.repo / name).mkdir(exist_ok=True)
        fresh = 'd=$(mktemp -d); mkdir -p "$d/a"; '
        for command in (fresh + 'rm -rf "$d"; cd "$d"; rm -rf box', fresh + 'rm -rf "$d/a"; cd "$d/a"; rm -rf box', fresh + 'rm -rf "$d"/*; cd "$d/a"; rm -rf box', fresh + 'mv "$d/a" x; cd "$d/a"; rm -rf box',
                        'd=$(mktemp -d); rmdir "$d"; cd "$d"; rm -rf box', "rmdir dist; cd dist; rm -rf box", "mv dist old; mkdir dist && cd dist; rm -rf box", "mv dist old; cd dist; rm -rf box", "mv -f dist app old; cd app; rm -rf box", "mv -t old dist; cd dist; rm -rf box",
                        "mkdir n; rmdir n; cd n; rm -rf box", "mkdir n; rm -rf n*; cd n; rm -rf box", "o=dist; mv $o $o.bak; cd $o; rm -rf box"):
            self.refused(command)
        for command in (fresh + 'mkdir "$d/b"; rm -rf "$d/b"; cd "$d/a"; rm -rf box', fresh + 'rm -rf "$d"/*; cd "$d"; rm -rf box', "mv x dist; cd dist; rm -rf box", "mv -t dist x; cd dist; rm -rf box", "mv dist old; mkdir dist; cd dist; rm -rf box",
                        "mv dist/* app/; cd dist; rm -rf box", "mv dist old && cd dist && rm -rf box", "rmdir dist/x; cd dist; rm -rf box"):
            self.allowed(command)

    def test_a_checkout_that_was_moved_is_still_one(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("mv box old && rm -rf old", "mv box dist/ && rm -rf dist/box", "mv box dist; rm -rf dist", "mv app old; rm -rf old/only", "mv app old; rm -rf old/*", "mv box .old; git status; rm -rf .old", "mv box a; mv a b; rm -rf b",
                        "mkdir old; mv box app old; rm -rf old", "mv -t dist box; rm -rf dist/*", "mv box old; rm -rf ol*", 'n=old; mv box "$n"; rm -rf "$n"', "mv box old; (cd old && rm -rf ../old)", "mv -T box old; rm -rf old"):
            self.refused(command)
        for command in ("mv dist old && rm -rf old", "rm -rf old; mv box old", "mv box old; rm -rf dist", "mv dist old; rm -rf old/*", "mv box old; rm -rf older"):
            self.allowed(command)

    def test_an_empty_end_behind_a_whole_path(self):
        for command in ('u=$PWD/box; rm -rf "$u"/$t; t=x', 'f() { local t=x; }; u=$PWD/box; rm -rf "$u/$t"'):
            self.refused(command)

    def test_every_place_a_checkout_may_have_gone_to(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ('d=$(mktemp -d); mv box "$d"; rm -rf "$d"', 'd=$(mktemp -d); mv box "$d/"; rm -rf "$d"/*', 'd=$(mktemp -d); mv box "$d/b"; rm -rf "$d/b"', "mv box dist; mv dist old; rm -rf old", "mv box dist; mv di* old; rm -rf old",
                        "mv box old; mv old missing/new; rm -rf old", "mv -T app dist && rm -rf dist/only", "mv -tdist box; rm -rf dist/box", "mv -vt dist box; rm -rf dist/box", "mv --target=dist box; rm -rf dist/box", "mv --target dist box; rm -rf dist/box",
                        "mv -S .b box old; rm -rf old", "mv -- box old; rm -rf old", "mv box dist/.old; rm -rf dist/.[!.]*", "mv box dist/.old; rm -rf dist", "git worktree move box old; rm -rf old", "git mv app old && rm -rf old", "for d in box; do mv $d $d.old; rm -rf $d.old; done",
                        "cd di*; mv ../box old; rm -rf old", 'mv "$1" old; rm -rf old', 'd=$(mktemp -d); mv $(ls) "$d"; rm -rf "$d"'):
            self.refused(command)
        for command in ("mv box dist/.old; rm -rf dist/*", 'd=$(mktemp -d); mv dist "$d"; rm -rf "$d"', 'd=$(mktemp -d); mv box old; rm -rf "$d"', "git mv dist old; rm -rf target", 'mv "$1" old; rm -rf dist', 'd=$(mktemp -d); mv "$d"/x dist; rm -rf "$d"',
                        'd=$(mktemp -d); mv "$d"/* dist; rm -rf "$d" dist', 'mv "$f" "$f.bak"; rm -rf dist'):
            self.allowed(command)

    def test_a_moved_checkout_in_braces_and_in_find(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("mv app/only{,.bak} && rm -rf app/only.bak", "mv {box,old}; rm -rf old", "mv app old; find old -name only -exec rm -rf {} +", "mv app old; find old -delete", "mv app dist; find dist -name only -prune | xargs rm -rf",
                        "mv box dist/; find dist -mindepth 1 -maxdepth 1 -exec rm -rf {} +"):
            self.refused(command)
        for command in ("mv dist{,.bak} && rm -rf dist.bak", "mv dist old; find old -name '*.js' -delete", "mv box dist/; find dist -name '*.map' -delete"):
            self.allowed(command)

    def test_find_sees_the_new_name_of_what_was_moved(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("mv box old; find . -name old -prune -exec rm -rf {} +", "mv app old; find . -iname 'OL*' -exec rm -rf {} +", "mv app dist; mv dist/app dist/old; find dist -name old | xargs rm -rf"):
            self.refused(command)
        for command in ("mv dist old; find . -name old -prune -exec rm -rf {} +", "mv box old; find . -name '*.log' -delete", "mv box old; find dist -name old -exec rm -rf {} +"):
            self.allowed(command)

    def test_a_pattern_reaches_what_is_inside_a_moved_folder(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("mv app old; rm -rf o*/only", "mv app old; rm -rf ./o??/on*", "mv box old; find o* -name old -exec rm -rf {} +", "mv app old; mv o*/only x; rm -rf x"):
            self.refused(command)
        for command in ("mv dist old; rm -rf o*/only", "mv box dist; find dist -type f -name box -delete", "mv box old; find . -name 'OLD' -exec rm -rf {} +"):
            self.allowed(command)

    def test_brackets_as_the_shell_and_find_read_them(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("mv app old; rm -rf o[^x]d/only", "mv box old1; rm -rf old[[:digit:]]", "rm -rf b[^a]x", "rm -rf [[:lower:]]ox", "mv box old1; find . -name 'old[[:digit:]]' -exec rm -rf {} +", "mv box old1; find . -name 'old[^a]' -exec rm -rf {} +",
                        "mv box old; find . -name 'ol\\d' -exec rm -rf {} +", "cd d[^x]st; rm -rf ../box"):
            self.refused(command)
        for command in ("rm -rf d[^x]st", "mv box old1; rm -rf dis[[:alpha:]]", "mv box old1; find . -name 'new[[:digit:]]' -exec rm -rf {} +"):
            self.allowed(command)
        self.refused("mv box dist/old && find dist -name old -exec rm -rf {} +")

    def test_groups_of_extglob_that_mean_a_hidden_name(self):
        (self.repo / "dist").mkdir()
        for command in ("mv box dist/.old; rm -rf dist/@(.old|other)", "mv box dist/.old; rm -rf dist/?(x).old", "mv box dist/.old; rm -rf dist/*(x).old"):
            self.refused(f"bash -O extglob -c '{command}'")
        for command in ("mv box dist/.old; rm -rf dist/@(old|other)", "rm -rf dist/!(x)"):
            self.allowed(f"bash -O extglob -c '{command}'")

    def test_short_options_in_one_word(self):
        (self.repo / "dist").mkdir()
        for command in ("flock -xw 5 lock -c 'rm -rf box'", "flock -nE 3 lock rm -rf box", "timeout -vk 5 9 rm -rf box", "echo box | xargs -0I % rm -rf %", "echo box | xargs -rI% rm -rf %", "echo box | xargs -rn 1 rm -rf", "echo box | xargs -i rm -rf {}",
                        "echo box | xargs --replace=% rm -rf %", "echo box | xargs --max-args 1 rm -rf", "bash -c - 'rm -rf box'", r"""env -S 'rm -rf box\c unmatched"'""", 'd=$(mktemp -d -p dist --suffix .bak); mv box "$d"; rm -rf dist/*.bak'):
            self.refused(command)
        for command in ("flock -xw 5 lock -c 'rm -rf dist'", "echo dist | xargs -rI% rm -rf %", "stdbuf -oL rm -rf dist"):
            self.allowed(command)

    def test_wrappers_with_their_long_options_and_their_own_words(self):
        (self.repo / "dist").mkdir()
        for wrap in ("nice --adjustment 5", "ionice --class 3", "stdbuf --output L", "time -p", "chrt -b 0", "chrt --batch 0", "taskset 1", "taskset -c 0", "strace -fo /dev/null", "strace -f -e trace=file", "builtin eval", "sudo -D . -u me", "doas -u me", "setarch x86_64 -R", "prlimit --nofile=99"):
            self.refused(f"{wrap} rm -rf box")
            self.allowed(f"{wrap} rm -rf dist")
        for command in ('echo box | xargs --replace=% sh -c "rm -rf %"', 'echo box | xargs -i sh -c "rm -rf {}"', 'echo box | xargs -ri% sh -c "rm -rf %"', 'echo box | xargs --replace sh -c "rm -rf {}"', "time -p sh -c 'rm -rf box'"):
            self.refused(command)
        self.allowed("echo dist | xargs --replace=% rm -rf %")
        self.allowed("time -p sh -c 'rm -rf dist'")

    def test_a_move_to_a_name_that_only_the_shell_knows(self):
        for name in ("dist", "cache"):
            (self.repo / name).mkdir()
        for command in ("mv box box.$(date +%s); rm -rf box.*", 'mv box "old-$(date +%F)"; rm -rf old-2*', "ts=$(date +%s); mv box box.$ts; rm -rf box.$ts", "mv box old-$$; rm -rf old-$$", "mv box cache/b-$(date +%F); rm -rf cache/b-2*",
                        "d=cache/$(date +%F); mkdir $d; mv box $d; rm -rf cache/2*", "mv box old-$RANDOM; rm -rf old-7", 'mv box "$BACKUP"; rm -rf old', 'm() { mv "$1" "$1.bak"; }; m box; rm -rf *.bak', 'ls | while read x; do mv "$x" "$x.old"; done; rm -rf *.old'):
            self.refused(command)
        for command in ("mv dist old-$$; rm -rf old-*", "mv box box.$(date +%s); rm -rf dist", 'mv dist "$BACKUP"; rm -rf cache', 'mv "$a" "$b"; rm -rf dist', "ts=$(date +%s); mv dist dist.$ts; rm -rf dist.$ts", "mv dist cache/b-$(date +%F); rm -rf cache/b-2*"):
            self.allowed(command)

    def test_a_move_that_find_runs(self):
        (self.repo / "dist").mkdir()
        for command in (r"find . -maxdepth 1 -name box -exec mv {} old \;; rm -rf old", r"find . -maxdepth 1 -name box -exec mv {} {}.old \;; rm -rf *.old", r"find . -maxdepth 1 -name box -execdir mv {} old \;; rm -rf old",
                        r"""find . -maxdepth 1 -name box -exec sh -c 'mv "$1" "$1.old"' _ {} \;; rm -rf box.old""", r"find . -maxdepth 1 -name box -exec mv -t dist {} +; rm -rf dist"):
            self.refused(command)
        for command in (r"find . -maxdepth 1 -name dist -exec mv {} old \;; rm -rf old", r"find . -maxdepth 1 -name dist -exec mv {} {}.old \;; rm -rf *.old"):
            self.allowed(command)

    def test_the_stack_of_folders(self):
        (self.repo / "dist").mkdir()
        (self.repo / "app").mkdir()
        for command in ("pushd dist; pushd; rm -rf box", "pushd -n dist; rm -rf box", "pushd app; pushd +1; rm -rf box", "pushd app; cd ../dist; popd; rm -rf box", "pushd app; pushd ../dist; popd; popd; rm -rf box",
                        "pushd app; (popd; rm -rf box)", "popd; rm -rf box", "pushd app; pushd +1; popd; rm -rf ../box", "pushd app; pushd ../dist; pushd -0; rm -rf box",
                        "pushd app; pushd ../dist; popd +1; popd; rm -rf box", "pushd app; popd -0; popd; rm -rf ../box", "pushd app; pushd ../dist; popd -n +2; popd; rm -rf ../box", "pushd app; pushd ../dist; popd -n +1; popd; rm -rf box",
                        "pushd dist; bash -c 'popd; rm -rf ../box'", "pushd dist; dirs -c; popd; rm -rf ../box", "pushd app; pushd ../dist; n=1; popd +$n; popd; rm -rf box", "pushd app; pushd +7; rm -rf ../box"):
            self.refused(command)
        for command in ("pushd dist; rm -rf box; popd", "pushd app; pushd ../dist; popd; rm -rf box", "pushd app; popd; rm -rf dist", "pushd dist; pushd; pushd; rm -rf box", "pushd dist; pushd +1; pushd -0; rm -rf box", "pushd dist; popd +1; rm -rf box"):
            self.allowed(command)

    def test_a_checkout_that_went_where_only_the_shell_knows(self):
        (self.repo / "dist").mkdir()
        (self.repo / "src/foo/.git").mkdir(parents=True)
        for command in ('to=$(realpath dist); mv box "$to"; rm -rf dist', 'mv box "$BACKUP"; rm -rf dist', "mv box dist/backup-$(date +%F); find dist -name 'backup-[0-9]*' -exec rm -rf {} +", "mv box dist/b-$(date +%F); find dist -iname 'B-2*' | xargs rm -rf",
                        'to=$(realpath dist); mv box "$to"; find dist -mindepth 1 -delete', 'to=$(realpath dist); mv box "$to"; find dist -name box -exec rm -rf {} +', """to=$(realpath dist); mv box "$to"; find dist -mindepth 1 ! -path '*/keep' | xargs rm -rf""",
                        """to=$(realpath dist); mv box "$to"; find dist -path 'dist/*' ! -path 'dist/cache/*' -delete""", 'to=$(realpath dist)/backup; mv box "$to"; find dist -name backup -exec rm -rf {} +',
                        'to=$(realpath dist); mv src "$to"; find dist -name foo -exec rm -rf {} +', 'to=$(realpath dist); mv box "$to"; find . -name __pycache__ -prune -exec rm -rf {} +',
                        'd=$(mktemp -d -p dist --suffix= tmp.XXXXXX); mv box "$d"; rm -rf dist/tmp.??????', 'd=$(mktemp -d -p dist --suffix .XXXX); mv box "$d"; rm -rf dist/*.XXXX'):
            self.refused(command)
        (self.repo / "dist/f").touch()
        self.allowed('to=$(realpath ..); mv dist/f "$to"; rm -rf dist')
        self.allowed('to=$(realpath dist); mv dist/f "$to"; find . -name __pycache__ -prune -exec rm -rf {} +')
        self.allowed('to=$(realpath dist); mv box "$to"; find . -name __pycache__')

    def test_find_that_selects_a_folder_around_what_was_moved(self):
        for name in ("dist", "cache", "tmp1"):
            (self.repo / name).mkdir()
        for command in ("mv box dist/x; find . -name dist -exec rm -rf {} +", "mv box dist/b-$(date +%F); find . -name dist -prune | xargs rm -rf", 'u=$(mktemp -d -p dist); mv box "$u"; find . -name dist -exec rm -rf {} +',
                        "mkdir -p cache/a; mv box cache/a/x; find . -name a -exec rm -rf {} +", "mkdir -p cache/a/b; mv box cache/a/b; find . -name 'a*' -exec rm -rf {} +",
                        'export TMPDIR=$PWD/tmp1; u=$(mktemp -d); mv box "$u"; find . -name tmp1 -prune -exec rm -rf {} +'):
            self.refused(command)
        for command in ("mv box dist/x; find . -name cache -exec rm -rf {} +", "mkdir -p cache/a; mv box cache/a/x; find . -name b -exec rm -rf {} +", "mv box dist/x; find dist -name cache -exec rm -rf {} +"):
            self.allowed(command)

    def test_classes_and_hidden_names_mean_no_more_than_they_say(self):
        (self.repo / "dist").mkdir()
        for command in ("mv box dist/build-main; rm -rf dist/build-[[:digit:]]*", "mv box dist/build-main; find dist -name 'build-[[:digit:]]*' -exec rm -rf {} +", "mv box dist/b1; rm -rf dist/b[![:digit:]]",
                        "mv box dist/build-main; find dist -iname 'BUILD-[[:digit:]]*' -exec rm -rf {} +", "mv box dist/\u00e9; find dist -name '*.log' -exec rm -rf {} +",
                        "mv box dist/\u8cc7\u6599; find dist -name v1 -exec rm -rf {} +", "mv box 'dist/a*b'; find dist -name acb -exec rm -rf {} +",
                        "mv box dist/build-1; find dist -name 'build-*' ! -name 'build-[[:digit:]]' -exec rm -rf {} +", "bash -O extglob -c 'mv box dist/.a; rm -rf dist/@(.[xy]|.tmp)'",
                        "bash -O extglob -c 'mv box dist/.old; rm -rf dist/@(.tmp|.cache)'"):
            self.allowed(command)
        for command in ("mv box dist/b1; rm -rf dist/b[[:digit:]]", "mv box dist/b1; rm -rf dist/b[^[:alpha:]]", "mv box dist/b\u00e4; rm -rf dist/b[[:alpha:]]", "mv box dist/b-; rm -rf dist/b[[:punct:]]",
                        "mv box dist/Build; find dist -iname '[[:upper:]]uild' -exec rm -rf {} +", "mv box dist/Build; find dist -iname '[^[:lower:]]UILD' -exec rm -rf {} +", "mv box dist/build-123; find dist -name 'build-*' ! -iname 'build-[[:upper:]]*' -exec rm -rf {} +",
                        "mv box dist/build-\U00010400; find dist -name 'build-*' ! -name 'build-[[:lower:]]*' -exec rm -rf {} +", "mv box dist/\u0130stanbul; find dist -iname '[[:upper:]]stanbul' -exec rm -rf {} +",
                        "mv box dist/b-$(date +%F); find dist -name 'b-*' ! -name 'b-2020*' -exec rm -rf {} +", "mv box dist/bb; find dist -name 'b*' ! -name 'b[[:punct:]]' -exec rm -rf {} +",
                        "mv box 'dist/caf\u00e9-[backup]'; find dist -name '*backup*' -exec rm -rf {} +", "mv box dist/build-\u00e9; LC_ALL=C find dist -name 'build-??' -exec rm -rf {} +",
                        "mv box dist/build-\u00e9; export LC_ALL=C; rm -rf dist/build-??", "mv box \"dist/[b]-$(date +%F)\"; find dist -name '\\[b*' -exec rm -rf {} +", "mv box 'dist/[_a'; find dist -name '\\[[[:punct:]]?' -exec rm -rf {} +",
                        "shopt -s nocaseglob; mv box dist/Build; rm -rf dist/[[:upper:]]UILD",
                        "mv box 'dist/a\u2003b'; rm -rf dist/a[[:space:]]b", "mv box dist/\U00010400; rm -rf dist/[[:alpha:]]", "bash -O extglob -c 'mv box dist/.a; rm -rf dist/@(.[a|b]|.tmp)'",
                        "bash -O extglob -c 'mv box dist/.old; rm -rf dist/@(.old|.cache)'", "bash -O extglob -c 'mv box dist/.old; rm -rf dist/+(.o|ld)'", "bash -O extglob -c 'mv box dist/.old; rm -rf dist/?(.old)'"):
            self.refused(command)

    def test_find_asks_about_a_folder_as_the_move_leaves_it(self):
        for name in ("dist", "cache"):
            (self.repo / name).mkdir()
        for command in ("mv box dist/x; find . -name dist ! -empty -exec rm -rf {} +", "mv box dist/x; find . -maxdepth 1 -type d ! -empty -name 'd*' -exec rm -rf {} +",
                        "mv box dist/x; find . -name dist -mmin -1 -exec rm -rf {} +", "mv box dist/x; find . -name dist ! -mmin +1 -exec rm -rf {} +",
                        "mv box dist/x; find . -name dist -links +2 -exec rm -rf {} +", "mv box dist/x; find . -name x -cmin -1 -exec rm -rf {} +", "mv box dist/x; find . -name x ! -cmin +1 -exec rm -rf {} +",
                        "mkdir w; mv box w/x; find . -name w ! -empty -type d -exec rm -rf {} +", "mkdir w; mv box w/x; find . -name w -mmin -1 -exec rm -rf {} +",
                        *(f"mkdir w; mv box w/x; find . -name w {test} -exec rm -rf {{}} +" for test in (
                            "-writable", f"-uid {os.getuid()}", f"-gid {os.getgid()}", "! -user root", "! -nouser", "-readable", "-executable", "-perm -u+w", "-type d -user me -writable -readable -mmin -1"))):
            self.refused(command)
        for command in ("mv box dist/x; find . -name dist -empty -exec rm -rf {} +", "mkdir w; mv box w/x; find . -name w -empty -type d -exec rm -rf {} +", "mkdir w; mv box w/x; find . -name v -writable -exec rm -rf {} +", "mkdir w; mv box w/x; find . -name w -type f -writable -exec rm -rf {} +", "mv box dist/x; find . -name cache ! -mmin +1 -exec rm -rf {} +"):
            self.allowed(command)

    def test_names_as_bytes_and_brackets_that_programs_read_differently(self):
        (self.repo / "dist").mkdir()
        for command in ("mv box dist/build-\u00e9; LC_ALL=C find dist -name 'build-?*?' -exec rm -rf {} +", "mv box dist/build-\u00e9; export LC_ALL=C; rm -rf dist/build-?*?",
                        "mv box 'dist/abc]'; find dist -name '*[a\\]]' -exec rm -rf {} +", "mv box 'dist/[ab]'; find dist -name '[ab\\]' -exec rm -rf {} +", "mv box dist/build-\u00e9; rm -rf dist/build-[!0-9]*", "mv box dist/build-\u00e9; rm -rf dist/build-[a-z]*",
                        "mv box dist/build-\u0663; LC_ALL=en_US.utf8 find dist -name 'build-[0-9]' -exec rm -rf {} +", "mv box dist/\u212a; find dist -iname '[k]' -exec rm -rf {} +", "mv box dist/\u212a; shopt -s nocaseglob; rm -rf dist/k*", "mv box dist/\u0130; find dist -iname '[abi]*' -exec rm -rf {} +", "mv box dist/build-\u00b2; rm -rf dist/build-[0-9]*"):
            self.refused(command)
        for command in ("mv box dist/build-\u00e9; rm -rf dist/build-[0-9]*", "mv box dist/build-\u00e9; find dist -name 'build-[0-9]*' -exec rm -rf {} +", "mv box dist/build-\u00e9; rm -rf dist/build-[abc]", "mv box dist/build-\u0131; rm -rf dist/build-[0-9]*", "mv box dist/build-\u0663; find dist -name 'build-[[:digit:]]*' -exec rm -rf {} +"):
            self.allowed(command)

    def test_long_options_may_be_shortened(self):
        for command in ("echo box | xargs --max-arg 1 rm -rf", "flock --time 5 lock -c 'rm -rf box'", "nice --adj 5 rm -rf box", "timeout --kill 5 9 rm -rf box", "echo box | xargs --repl=% rm -rf %"):
            self.refused(command)

    def test_a_value_that_is_added_to(self):
        (self.repo / "dist").mkdir()
        for command in ("export '' x+=y; rm -rf box", "x=bo; x+=x; rm -rf $x", 'x=dist; x+=" box"; rm -rf $x', "x=bo; export x+=x; rm -rf $x", 'x=b; x+="o"; x+=x; rm -rf "./$x"'):
            self.refused(command)
        for command in ("x=di; x+=st; rm -rf $x", "x=box; x=di; x+=st; rm -rf $x"):
            self.allowed(command)

    def test_options_of_the_shell_that_widen_a_pattern(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("shopt -s dotglob; mv box dist/.old; rm -rf dist/*", "bash -O dotglob -c 'mv box dist/.old; rm -rf dist/*'", "shopt -s dotglob; mv app dist/.h; rm -rf dist/*/only", "shopt -s nocaseglob; rm -rf BO*",
                        "shopt -s globstar; rm -rf **/only", "shopt -s globstar; mv app old; rm -rf **/only", "shopt -s extglob\nrm -rf !(dist)", "shopt -s extglob\nrm -rf @(box|dist)"):
            self.refused(command)
        self.allowed("shopt -s extglob\nrm -rf dist/!(x)")

    def test_a_shell_with_options_that_take_a_word(self):
        (self.repo / "dist").mkdir()
        for command in ("bash -euo pipefail -c 'rm -rf box'", "bash -o pipefail -c 'rm -rf box'", "bash -o errexit -o pipefail -c 'rm -rf box'", "bash -c -- 'rm -rf box'", "bash -c -e 'rm -rf box'", "bash +e -c 'rm -rf box'",
                        "bash --rcfile x -c 'rm -rf box'", "bash -euo pipefail <<'X'\nrm -rf box\nX", "bash -s x <<'X'\nrm -rf box\nX", "env -i bash -euo pipefail -c 'rm -rf box'", "bash - <<'X'\nrm -rf box\nX"):
            self.refused(command)
        for command in ("bash -euo pipefail -c 'rm -rf dist'", "bash -e x.sh 'rm -rf box'"):
            self.allowed(command)

    def test_programs_that_run_another_one(self):
        (self.repo / "dist").mkdir()
        for command in ("flock /tmp/l rm -rf box", "flock -w 5 /tmp/l rm -rf box", "flock -n /tmp/l -c 'rm -rf box'", "busybox rm -rf box", "coproc rm -rf box"):
            self.refused(command)
        for command in ("flock /tmp/l rm -rf dist", "flock -n 9 || exit 1; rm -rf dist", "flock /tmp/l -c 'rm -rf dist'"):
            self.allowed(command)

    def test_mktemp_in_a_folder_this_line_took_away(self):
        (self.repo / "dist").mkdir()
        for command in ('rmdir dist; d=$(mktemp -d -p "$PWD/dist"); cd "$d"; rm -rf box', 'mv dist d2; d=$(mktemp -d "$PWD/dist/x.XXX"); cd "$d"; rm -rf box', 'rm -rf dist; export TMPDIR=$PWD/dist; d=$(mktemp -d); cd "$d"; rm -rf box',
                        'd=$(mktemp -d -pdist); mv box "$d"; rm -rf dist', 'd=$(mktemp -dp dist); mv box "$d"; rm -rf dist', 'd=$(mktemp -d --suffix=.d ./t.XXXXX); mv box "$d"; rm -rf *.d', r"env -S 'rm -rf box\c'"):
            self.refused(command)
        self.allowed('rmdir dist; mkdir dist; d=$(mktemp -d -p "$PWD/dist"); cd "$d"; rm -rf box')

    def test_a_checkout_in_a_temporary_folder_whose_place_is_named(self):
        (self.repo / "dist").mkdir()
        for command in ('d=$(mktemp -d ./t.XXXXXX); mv box "$d"; rm -rf t.*', 'd=$(mktemp -d -p dist); mv box "$d"; rm -rf dist', 'd=$(mktemp -d -p dist t.XXX); mv box "$d/b"; rm -rf dist/t*',
                        'export TMPDIR=$PWD/dist; d=$(mktemp -d); mv box "$d"; rm -rf dist'):
            self.refused(command)
        for command in ('d=$(mktemp -d ./t.XXXXXX); mv box "$d"; rm -rf dist', 'd=$(mktemp -d ./t.XXXXXX); mv dist "$d"; rm -rf t.*'):
            self.allowed(command)

    def test_what_a_pattern_takes_away_is_no_longer_there(self):
        (self.repo / "dist").mkdir()
        (self.repo / "cache").mkdir()
        for command in ("rmdir d*; cd dist; rm -rf box", "mv d* cache; cd dist; rm -rf box", "rm -rf d*; cd dist; rm -rf box", 'd=$(mktemp -d); rmdir "$d"; mkdir "$d/a"; cd "$d/a"; rm -rf box'):
            self.refused(command)
        self.allowed('d=$(mktemp -d); rmdir "$d"; mkdir -p "$d/a"; cd "$d/a"; rm -rf box')

    def test_mktemp_needs_its_temporary_folder(self):
        for command in ('export TMPDIR=missing; d=$(mktemp -d); cd "$d"; rm -rf box', 'export TMPDIR=/missing; d=$(mktemp -d -t x.XXXXXX); cd "$d"; rm -rf box', 'd=$(mktemp -d "$PWD/x.XXX" "$PWD/y.XXX"); cd "$d"; rm -rf box',
                        'd=$(mktemp -d /tmp/x.XXX /tmp/y.XXX); cd "$d"; rm -rf box', 'export TMPDIR=missing; d=$(mktemp -d); export TMPDIR=/tmp; cd "$d"; rm -rf box'):
            self.refused(command)
        for command in ('export TMPDIR=/tmp; d=$(mktemp -d); cd "$d"; rm -rf box', 'export TMPDIR=missing; d=$(mktemp -d -p /tmp); cd "$d"; rm -rf box', 'export TMPDIR=$(mktemp -d); d=$(mktemp -d); cd "$d"; rm -rf box'):
            self.allowed(command)

    def test_env_splits_its_text_in_its_own_way(self):
        for command in (r"env -S 'rm\_-rf\_box'", r"env -S 'rm\t-rf\tbox'"):
            self.refused(command)

    def test_a_backslash_between_double_quotes_stays(self):
        (self.repo / "my dir/only/.git").mkdir(parents=True)
        for command in (r'bash -c "rm -rf my\ dir"', r'bash -c "rm -rf my\ dir/$t"', r'bash -c "rm -rf bo\x"', r'bash -c "rm -rf \"my dir\""', r'eval "rm -rf my\ dir/only"'):
            self.refused(command)
        for command in (r'rm -rf "bo\x"', r'bash -c "rm -rf \"bo\\x\""'):
            self.allowed(command)

    def test_a_second_cd_starts_from_the_first(self):
        for name in ("x[1]/box", "x[1]/dist"):
            (self.repo / name).mkdir(parents=True)
        for command in ("cd x[1]; cd ~-; rm -rf box", 'cd x[1]; cd "$OLDPWD"; rm -rf box', 'cd x[1]; cd "$OLDPWD" && rm -rf box'):
            self.refused(command)
        self.allowed('cd x[1] && cd "$PWD/dist" && rm -rf box')

    def test_a_cd_behind_or_can_be_left_out_or_fail(self):
        (self.repo / "src/only/.git").mkdir(parents=True)
        for command in ("test -d x || cd x && cd src; rm -rf box", "test -d x || { cd x; } && cd src; rm -rf box", "test -d x || { cd x && true; } && cd src; rm -rf box", "test -d x || cd x && cd src; cd /tmp && rm -rf ~-/box",
                        "test -d src || cd x && cd src; rm -rf only"):
            self.refused(command)
        for command in ("test -d x || cd src; cd src && rm -rf box", "test -d x || cd x || exit 1; rm -rf target"):
            self.allowed(command)

    def test_a_subshell_after_a_function_has_the_outer_variable(self):
        loop = "t=box; f() { local t; for t in dist; do echo $t; done; }; f; "
        for command in (loop + '(rm -rf "$t")', loop + "x=$(rm -rf $t)", loop + "(true; rm -rf $t)"):
            self.refused(command)
        self.allowed("t=dist; f() { local t; for t in box; do echo $t; done; }; f; (rm -rf $t)")

    def test_every_option_of_env(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        for command in ("env --chd=app rm -rf only", "env --c app rm -rf only", "env --unset A rm -rf box", "env --uns A rm -rf box", "env -a x rm -rf box", "env --argv0=x rm -rf box", "env -S 'rm -rf box'", "env -S 'A=1 rm -rf' box",
                        "env -S '-C app rm -rf only'", "env -vS 'rm -rf box'", "env --split-string='rm -rf box'", "env --ignore-environment -C app rm -rf only", "sudo env -u A rm -rf box"):
            self.refused(command)
        for command in ("env", "env A=1", "env -S", "env -S \"it's\"", "env --chdir=app rm -rf target", "env -S 'rm -rf target'"):
            self.allowed(command)

    def test_a_cd_to_an_empty_name_stays(self):
        (self.repo / "dist").mkdir()
        for command in ('cd dist; cd ""; rm -rf "$OLDPWD/box"', 'cd dist; cd "$t"; rm -rf "$OLDPWD/box"; t=x', 'cd dist; b() { t=dist; }; cd "$t"; b; rm -rf "$OLDPWD/box"', 't=; cd dist; cd "$t"; rm -rf ~-/box',
                        'cd "" || cd dist; rm -rf "$OLDPWD/box"'):
            self.refused(command)
        for command in ('cd dist; cd ""; rm -rf box', 'cd dist; cd "" && rm -rf "$OLDPWD/box"', 't=; cd dist; cd "$t"; rm -rf box'):
            self.allowed(command)

    def test_a_variable_keeps_the_folder_it_was_given(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ('r=$PWD; cd dist; rm -rf "$r/box"', 'r="$PWD"; cd dist && rm -rf ${r}/box', 'export r=$PWD; cd dist; bash -c \'rm -rf "$r/box"\'', 'r=$PWD; (cd dist; rm -rf "$r/box")',
                        'cd app; r=$PWD; cd ..; rm -rf "$r/only"', 'f() { local r=$PWD; cd dist; rm -rf "$r/box"; }; f', 'cd dist; r="$OLDPWD"; cd ..; rm -rf "$r/box"', 'r=$PWD; cd app; cd "$r"; rm -rf box'):
            self.refused(command)
        for command in ('r=$PWD; cd app; rm -rf "$r/dist"', 'cd dist; r=$PWD; cd ..; rm -rf "$r/box"', 'r=$PWD; cd app; cd "$r"; rm -rf only'):
            self.allowed(command)

    def test_env_runs_in_another_folder(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("env -C app rm -rf only", "env --chdir=app rm -rf ./only", "sudo env -C app A=1 rm -rf only", "env --chdir app bash -c 'rm -rf only'", "env -iC app rm -rf only", "env -iCapp rm -rf only", 'env -C dist rm -rf "$PWD/box"', "env -i -u A -C app rm -rf only", 'cd dist; rm -rf "$OLDPWD/box"', "d=app; env -C \"$d\" rm -rf only", "d='target only'; env -C app rm -rf $d"):
            self.refused(command)
        (self.repo / "src/src/.git").mkdir(parents=True)
        for command in ('cd src; env -C ../dist rm -rf "$OLDPWD/src"', 'cd dist; env -C ../app rm -rf $OLDPWD/box', 'cd dist; env -C ../app rm -rf "${OLDPWD}/box"', 'cd dist; env -C ../app rm -rf "${OLDPWD:-x}/box"',
                        'cd dist; env -C ../app bash -c "rm -rf $OLDPWD/box"', "cd dist; env -C .. bash -c 'cd app; rm -rf \"$OLDPWD/box\"'",
                        "cd dist; env -C ../app bash -c 'rm -rf \"$OLDPWD/box\"'", "cd app; cd ../dist; env -C .. bash -c 'cd -; rm -rf only'", 'env -C dist bash -c "rm -rf $PWD/box"',
                        "cd dist; env -C ../app bash -c 'bash -c \"rm -rf \\$OLDPWD/box\"'"):
            self.refused(command)
        self.allowed("env -C app bash -c 'cd ../dist; rm -rf \"$OLDPWD/../dist\"'")
        for command in ("env -C dist rm -rf box", 'env -C app rm -rf "$PWD/dist"', "env -iu A rm -rf dist", "env -C app rm -rf target", "env -u A rm -rf dist"):
            self.allowed(command)

    def test_a_tilde_names_a_folder(self):
        (self.repo / "dist").mkdir()
        (self.repo / "app").mkdir()
        for command in ("cd dist; rm -rf ~-/box", "cd dist; cd ..; rm -rf ~+/box", "cd dist; env -C ../app rm -rf ~-/box", "env -C app rm -rf ~+/box", "cd dist; d=~-; rm -rf $d/box",
                        "cd dist; cd ~-; rm -rf box", "cd dist; bash -c 'rm -rf ~-/box'", "cd dist; env -C ~- rm -rf box", "f() { cd dist; rm -rf ~-/box; }; f"):
            self.refused(command)
        for command in ("cd app; rm -rf ~-/dist", "rm -rf ~+/dist", "cd dist; rm -rf box~- '~-/box'"):
            self.allowed(command)
        user = pwd.getpwuid(os.getuid())
        for command in (f"rm -rf ~{user.pw_name}", f"rm -rf ~{user.pw_name}/", f"d=~{user.pw_name}; rm -rf $d", f"cd ~{user.pw_name}; rm -rf .", "rm -rf ~root"):
            self.assertIn("catastrophic", [level for level, _ in command_risk.classify(command, self.repo, home=Path(user.pw_dir))], command)
        self.assertEqual(shell_commands.parse("rm ~nobody-here-x/a")[0].argv, ["rm", "~nobody-here-x/a"])

    def test_a_program_gets_no_converted_variable(self):
        for command in ("export t=box; f() { local -a t; export t; for t in dist; do bash -c 'rm -rf \"box/$t\"'; done; }; f", "export t=box; f() { local -l t; export t; for t in BOX; do bash -c 'rm -rf \"$t\"'; done; }; f",
                        "export t=box; f() { local t=dist; local -a t=dist; bash -c 'rm -rf \"box/$t\"'; }; f", "export t=box; f() { local t; local -l t; for t in BOX; do bash -c 'rm -rf \"$t\"'; done; }; f"):
            self.refused(command)

    def test_a_function_called_through_a_variable(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ('f() { rm -rf only; }; cd app; fn=f; "$fn"', "f() { rm -rf only; }; cd app; for c in ls f; do $c; done", 'f() { cd app; }; fn=f; $fn; rm -rf only',
                        'f() { "$fn"; rm -rf box; }; fn=f; f'):
            self.refused(command)
        for command in ("f() { ls; }; cd dist; fn=f; $fn; rm -rf box", 'f() { rm -rf box; }; cd dist; fn=f; "$fn"', "f() { rm -rf box; }; cd dist; for c in ls f; do $c; done"):
            self.allowed(command)
        self.refused("f() { rm -rf box; }; g() { ls; }; cd dist; fn=g; $fn")

    def test_the_parentheses_of_a_case_pattern(self):
        (self.repo / "app/only/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("f() (case x in x) rm -rf only;; esac); cd app; f", "(cd app; case x in x) rm -rf only;; esac)", "(cd app; case $x in a|b) ls;; (c) ls;; @(d|e)) rm -rf only;; esac)",
                        "(case x in x|y) cd dist;; esac); rm -rf box", "(f() (if ls; then ls; fi; ls); cd dist; f); rm -rf box", "x=$(case $a in a) cd dist;; esac); rm -rf box", "x=$(case $a in a|b) echo 1;; *) echo 2;; esac); rm -rf box",
                        "build() { cd dist; }; case $1 in build) ls;; esac; rm -rf box", "case $1 in\n  a) (cd dist; ls) ;;\n  *) rm -rf box ;;\nesac",
                        "case esac in x) ls;; esac; rm -rf box", "(cd app; case x in\ncase) echo ok;;\nx) rm -rf only;;\nesac)", "(cd app; case x in\n'esac') echo ok;;\nx) rm -rf only;;\nesac)",
                        "for done in a; do ls; done; rm -rf box"):
            self.refused(command)
        for command in ("(cd dist; case x in x) rm -rf box;; esac)", "case x in x) cd dist; rm -rf box;; esac"):
            self.allowed(command)

    def test_a_chain_of_functions_ends(self):
        text = "".join(f"f{n}() {{ {f'f{n + 1}; ' * 40}rm -rf box; }}; " for n in range(6)) + "f6() { ls; }; f0"
        began = time.monotonic()
        self.refused(text)
        self.assertLess(time.monotonic() - began, 3)

    def test_a_substitution_runs_when_its_step_does(self):
        for command in ("cd missing; x=$(rm -rf box)", "cd missing; echo $(rm -rf box; ls)", "cd missing\nx=`rm -rf box`", "cd missing || x=$(ls); rm -rf box"):
            self.refused(command)
        for command in ("cd missing && x=$(rm -rf box)", "cd missing || { echo $(date); exit 1; }; rm -rf box"):
            self.allowed(command)

    def test_a_group_ends_as_its_last_step_did(self):
        (self.repo / "dist").mkdir()
        for command in ("{ ls | grep zz && exit 1; } && cd dist; rm -rf box", "{ test -f x; } && cd dist; rm -rf box", "if ls; then test -f x; fi && cd dist; rm -rf box",
                        "f() { make || return 1; echo ok; }; { f; } && cd dist; rm -rf box", "f() { make; }; if ls; then f; fi && cd dist; rm -rf box",
                        "mkdir -p $d && cd dist; rm -rf box; d=new"):
            self.refused(command)
        self.allowed("{ test -f x; true; } && cd dist; rm -rf box")

    def test_more_readings_than_are_looked_at_are_refused(self):
        steps = "".join(f"cd no{n} || cd nor{n}; " for n in range(9))
        self.refused(steps + "find app -name only -prune | xargs rm -rf")
        self.allowed(steps + "ls")

    def test_an_exit_behind_a_step_of_another_shell(self):
        for command in ("cd missing || { (false) && exit 1; }; rm -rf box", "cd missing || { ls | grep x && exit 1; }; rm -rf box"):
            self.refused(command)
        self.allowed("cd missing || { (echo no); exit 1; }; rm -rf box")

    def test_unset_ends_with_its_shell(self):
        for command, wanted in (("export TAG=1; (unset TAG); docker compose -p s up", "1"), ("export TAG=1; unset TAG; docker compose -p s up", None),
                                ("export TAG=1; (unset TAG; docker compose -p s up)", None), ("(export TAG=1); TAG=2; docker compose -p s up", None)):
            self.assertEqual(dict(resource_detect.read(command, str(self.repo)).recreated[0]["env"]).get("TAG"), wanted, command)
        for command in ("t=dist; (unset t; rm -rf box/$t)", "t=dist; unset t && rm -rf box/$t & wait"):
            self.refused(command)

    def test_a_variable_keeps_words_it_holds_twice(self):
        found = resource_detect.read('R="docker run --rm --memory 2g --memory-swap 2g --cpus 2 app:3"; $R ls', str(self.repo))
        self.assertEqual(found.needs, [("image", "app:3")])

    def test_only_blanks_outside_quotes_split(self):
        for path in ("my/.git", "my box/dist", "x/my box/build/.git"):
            (self.repo / path).mkdir(parents=True)
        for command in ('base="my box"; t=dist; rm -rf "$base"/$t', 't=dist; rm -rf "my box/"$t', "t=dist; rm -rf 'my box'/$t", "t=dist; rm -rf my\\ box/$t",
                        'b="my box"; f="$b/dist"; t=dist; rm -rf "$b"/{$t,none}', 'for b in "my box"; do t=dist; rm -rf "$b"/$t; done', 'x="my box"; b="$x"; t=dist; rm -rf "$b/"$t'):
            self.allowed(command)
        for command in ('base="my box"; t=dist; rm -rf $base/$t', 't="dist my"; rm -rf "my box"/$t', 'b="my box"; t=build; rm -rf x/"$b"/$t', 'a="x/my box"; t=build; rm -rf "$a"/$t',
                        'b="my box"; rm -rf "$b"/dist $b', 'a=my; rm -rf "$a"$EMPTY', 'a=x/my; b=box; rm -rf "$a $b"/{$t,build}', 'b="my box"; t=build; rm -rf "x/$b/$t" x/$b/"$t"'):
            self.refused(command)

    def test_a_step_in_the_background_proves_nothing(self):
        for command in ("git branch later && echo done & wait", "(git branch later) & wait", "(git branch later) &", "{ git branch later; } & wait", "git branch later; ls && ls & wait",
                        "sh -c 'git branch later' & wait"):
            link = resource_detect.read(command, str(self.repo)).created[0]["link"]
            self.assertEqual(link, "ran" if "later;" in command and "{" not in command else "", command)

    def test_each_cd_may_fail_by_itself(self):
        for path in ("dist/sub/.git", "dist/safe", "app/only/.git", "plain"):
            (self.repo / path).mkdir(parents=True)
        for command in ("test -d dist && cd dist; test -f absent && cd safe; rm -rf sub", "test -d plain && cd plain; test -f absent && cd typo; cd ../dist; make && cd safe; rm -rf sub",
                        "cd dist || cd ..; rm -rf sub", "cd dist || cd .. && rm -rf sub", "test -d dist || cd typo && rm -rf box", "; ".join(["make && cd plain", "make && cd .."] * 4) + "; rm -rf anything"):
            self.refused(command)
        for command in ("make && cd app && cd ../plain; rm -rf only", "cd missing || cd plain; rm -rf box", "; ".join(["make && cd plain", "make && cd .."] * 4) + "; ls"):
            self.allowed(command)

    def test_what_runs_in_the_background_is_a_shell(self):
        (self.repo / "safe").mkdir()
        for command in ("cd safe && sleep 1 & rm -rf box", "cd safe && (sleep 1) & rm -rf box", "true && { cd safe; ls; } && ls | cat & rm -rf box", "(ls) && cd safe || ls & rm -rf box",
                        "if true; then cd safe && ls & fi; rm -rf box", "{ cd safe && ls & }; rm -rf box"):
            self.refused(command)
        for command in ("cd safe; sleep 1 & rm -rf box", "cd safe && rm -rf box & ls", "cd safe; { ls && ls & rm -rf box; }", "cd safe && { ls & rm -rf box; }",
                        "cd safe\nls && ls &\nrm -rf box"):
            self.allowed(command)

    def test_an_empty_program_prefix(self):
        for command in ("P=; $P rm -rf box", "P=; Q=; $P $Q rm -rf box", 'S=" "; $S rm -rf box'):
            self.refused(command)
        for command in ("P=; $P rm -rf nothing", "P=; $P", "P=; $P $P"):
            self.allowed(command)

    def test_shells_that_end_leave_nothing_behind(self):
        (self.repo / "cache/src/.git").mkdir(parents=True)
        (self.repo / "dist").mkdir()
        for command in ("export t=dist; unset t; sh -c 'rm -rf cache/$t'", "eval 'cd dist' 2>&1 | tee log; rm -rf box 2>&1 | tee log"):
            self.refused(command)

    def test_what_is_made_where_a_failed_cd_leaves_it(self):
        for command, path in (("cd missing; git clone https://example.org/a.git copy", "copy"), ("cd missing; npm ci", "node_modules")):
            made = {event["identity"]: event["link"] for event in resource_detect.read(command, str(self.repo)).created}
            self.assertEqual(made.get(str(self.repo / path)), "", command)
        made = resource_detect.read("git branch later; cd missing; ls", str(self.repo)).created
        self.assertEqual([event["link"] for event in made], ["ran"])
        self.assertEqual([event["name"] for event in resource_detect.read("cd missing && git clone https://example.org/a.git copy", str(self.repo)).created], ["copy"])

    def test_r8_a_checkout_at_any_depth(self):
        deep = self.repo / "scratch/a/b/c/copy"
        (deep / ".git").mkdir(parents=True)
        for n in range(300):
            (self.repo / f"scratch/{n}").mkdir()
        self.assertIn("the checkout", self.refused("rm -rf scratch"))
        (deep / ".git").rmdir()
        self.allowed("rm -rf scratch")
        with mock.patch.object(hooks, "LOOK_SECONDS", -1):
            self.assertIn("too large", self.refused("rm -rf scratch"))

    def test_r26_an_unknown_build_directory_with_a_tracked_file(self):
        self.allowed('rm -rf "$tmp/target"')
        self.track(self.root / "elsewhere/target/only.sql", kind="backup")
        self.refused('rm -rf "$tmp/target"')

    @unittest.skipIf(os.getuid() == 0, "root reads everything")
    def test_r27_a_listing_find_could_not_finish(self):
        closed = self.repo / "closed"
        closed.mkdir()
        self.allowed("find . -name nothing | xargs rm -rf")
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        self.refused("find . -name nothing | xargs rm -rf")

    def test_r5_a_piped_failure_proves_nothing(self):
        for command, muted in (("git branch later 2>&1 | tail -n 0", True), ("git branch later | cat", True), ("git branch later", False)):
            link = resource_detect.read(command, str(self.repo)).created[0]["link"]
            self.assertEqual("muted" in link.split(), muted, command)

    def test_r15_a_resource_command_in_anothers_checkout_is_use(self):
        self.track(self.root / "theirs", "lead-2", "worktree")
        self.allowed("rm -rf not-there", cwd=self.root / "theirs")
        with store.connect() as db:
            self.assertEqual([row["owner"] for row in db.execute("SELECT owner FROM users")], ["lead-1"])

    def test_r20_a_failed_comparison_is_told_once(self):
        self.allowed("python3 build.py")
        FakeDocker.down = True
        self.assertIn("could not be checked", hooks.at_stop("lead-1", lambda: True)["systemMessage"])
        self.assertIsNone(hooks.at_stop("lead-1", lambda: True))

    def test_r20_more_objects_than_are_looked_at_is_a_gap(self):
        self.allowed("python3 build.py")
        FakeDocker.there = {("volume", f"v{n}"): str(n) for n in range(5)}
        with store.connect() as db:
            self.assertEqual(evidence.linked(db, "lead-1", [], FakeDocker(), limit=5)[2], "")
            self.assertIn("more than 4 new objects", evidence.linked(db, "lead-1", [], FakeDocker(), limit=4)[2])

    def test_r21_every_removal_that_cannot_be_checked_is_refused(self):
        for command in ("docker compose up -d", "docker compose down", "docker rm a", "rm -rf box", "git clean -fd", "git branch -D demo"):
            self.assertTrue(command_risk.REMOVAL_HINT.search(command), command)
            with mock.patch.object(resource_detect, "read", side_effect=ValueError):
                self.refused(command)

    def test_r23_r24_npm_options(self):
        self.levels = {str(self.root): "STOP"}
        self.refused("npm --registry https://r.example i")
        for command in ("npm --fetch-retries 3 i", "npm --logs-dir cache ci", "pnpm -w add left-pad"):
            self.refused(command)
        self.levels = {"/docker-root": "STOP"}
        for command in ("docker buildx --builder default bake", "docker buildx --builder default build ."):
            self.refused(command)
        self.levels = {str(self.root): "STOP"}
        for command in ("npm install --dry-run", "npm --silent run i", "yarn --silent lint", "npm --json ls", "npm --json view build"):
            self.allowed(command)

    def test_what_find_or_xargs_may_never_run_proves_nothing(self):
        for command, wanted in (("git branch later", "ran chain"), ("find other -name missing -exec git branch later \\;", ""),
                                ("find other -name missing | xargs -r git branch later", ""), ("git -c alias.b='branch later' b", "ran chain"),
                                ("false; git -c alias.b='branch later' b | cat", "ran muted")):
            made = [event for event in resource_detect.read(command, str(self.repo)).created if event["kind"] == "branch"]
            self.assertEqual([set(event["link"].split()) for event in made], [set(wanted.split())], command)

    def test_sequences_are_those_of_bash(self):
        for text in ("{01..03}", "{3..01..2}", "{10..1..-4}", "{-01..1}", "{a..e..2}", "{08..11}", "{1..3}", "{c..a}"):
            wanted = subprocess.run(["bash", "-c", f"echo {text}"], capture_output=True, text=True, check=True).stdout.split()
            self.assertEqual(resource_detect.resource_operands.braces(text)[1:], wanted, text)


class Engines(Case):
    def setUp(self):
        super().setUp()
        self.engine = Engine()
        patch = mock.patch.object(resource_docker, "run", lambda *a, **k: self.engine(*a, **k))
        patch.start()
        self.addCleanup(patch.stop)

    def facts(self, kind, name, host=None):
        return inspection.inspect({"kind": kind, "identity": name, "name": name, "attrs": "{}", "class": "temporary"}, host or inspection.Host())

    def test_r12_only_dockers_own_words_mean_absent(self):
        for said in ("Error response from daemon: No such container: x", "Error: No such object: x", "Error response from daemon: get x: no such volume",
                     "Error response from daemon: network x not found"):
            self.assertTrue(resource_docker._gone(said), said)
        for said in ("dial unix /var/run/docker.sock: connect: no such file or directory", "docker: 'compose' is not a docker command", "context x not found",
                     "", "Error: No such object: x\npermission denied"):
            self.assertFalse(resource_docker._gone(said), said)

    def test_r18_only_what_the_cleanup_did_explains_a_difference(self):
        self.engine.containers = [container("pg", "postgres:16", [("v", "/var/lib/postgresql/data")])]
        self.engine.volumes["v"], self.engine.sizes["v"] = {"Name": "v", "CreatedAt": "2027-01-01T00:00:00Z", "Labels": {}}, "50MB"
        count = lambda n: self.engine.sql.__setitem__(("postgres", resource_docker.NEXT_TRANSACTION), str(n))  # noqa: E731
        count(7)
        host, same = inspection.Host(), cleanup._same_content
        server, volume = self.facts("container", "pg"), self.facts("volume", "v")
        self.assertEqual((server.content, volume.content), ("transaction pgpgpg 7",) * 2)
        item, kept = {"content": server.content, "size": 10}, {"content": volume.content, "size": volume.size}
        self.assertTrue(same(server, item, {"kind": "container"}, host))
        count(9)
        later = self.facts("container", "pg")
        self.assertFalse(same(later, item, {"kind": "container"}, host))  # somebody wrote
        host.wrote.append(("transaction pgpgpg 7", "transaction pgpgpg 9"))  # this cleanup's own dropdb
        self.assertTrue(same(later, item, {"kind": "container"}, host))
        self.engine.containers, self.engine.sizes["v"] = [], "66MB"
        gone = self.facts("volume", "v")
        self.assertFalse(same(gone, kept, {"kind": "volume"}, host))
        host.stopped.add("pgpgpg")
        self.assertTrue(same(gone, kept, {"kind": "volume"}, host))
        for size in (50 * 10 ** 6, 67 * 10 ** 6, 66 * 10 ** 6 + 1):  # without a server that can say, every change counts
            self.assertFalse(same(gone, {"content": "", "size": size}, {"kind": "volume"}, host))

    def test_a_server_speaks_only_for_its_data_directory(self):
        self.engine.containers = [container("pg", "postgres:16", [("v", "/var/lib/postgresql/data"), ("out", "/exports")])]
        self.engine.sql["postgres", resource_docker.NEXT_TRANSACTION] = "7"
        for name in ("v", "out"):
            self.engine.volumes[name], self.engine.sizes[name] = {"Name": name, "CreatedAt": "2027-01-01T00:00:00Z", "Labels": {}}, "50MB"
        self.assertEqual([self.facts("volume", name).content for name in ("v", "out")], ["transaction pgpgpg 7", ""])
        self.engine.containers = [container("pg", "postgres:16", [("out", "/var/lib/postgresql"), ("v", "/var/lib/postgresql/data")])]
        self.assertEqual([self.facts("volume", name).content for name in ("v", "out")], ["transaction pgpgpg 7", ""])

    def test_r33_a_database_waits_with_its_container_and_volume(self):
        names = (("container", "pg"), ("database", "pg/app"), ("volume", "v"), ("volume", "other"))
        with store.connect() as db:
            ids = [store.record(db, self.actor, {"kind": kind, "identity": name, "name": name, "ownership": store.CREATED,
                                                 "attrs": {"container": "pg"} if kind == "database" else {}}) for kind, name in names]
            result = {identifier: (mock.Mock(holders={("container", "pg"): "container pg"} if name == "v" else {}), review.REMOVE, "")
                      for identifier, (_, name) in zip(ids, names)}
            for asked in ids:
                db.execute("UPDATE resources SET decision = CASE id WHEN ? THEN 'deferred' ELSE '' END", (asked,))
                self.assertEqual(review._put_aside(store.owned(db, self.actor), result), {asked} if asked == ids[3] else set(ids[:3]))

    def test_image_names_are_compared_as_docker_completes_them(self):
        for name, wanted in (("redis", "docker.io/library/redis:latest"), ("docker.io/redis:7", "docker.io/library/redis:7"), ("a/b", "docker.io/a/b:latest"),
                             ("index.docker.io/library/redis", "docker.io/library/redis:latest"), ("localhost:5000/x", "localhost:5000/x:latest"),
                             ("ghcr.io/a/b:1", "ghcr.io/a/b:1")):
            self.assertEqual(resource_docker.full_name(name), wanted)


class Files(CommandCase):
    def found(self, path, kind="artifact", **more):
        with store.connect() as db:
            return store.record(db, self.actor, {"kind": kind, "identity": str(path), "name": Path(path).name, "ownership": store.FOUND, **more})

    def commit(self, repo, *more):
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "y", *more], check=True, capture_output=True)

    def test_r6_every_reason_and_every_decision_line_is_shown(self):
        self.worktree()
        other = self.root / "loose"
        other.mkdir()
        (other / "big").write_bytes(b"x" * (101 << 20))
        self.found(other, **{"class": "temporary"})
        self.review(show=False)
        reason = self.row("loose")["reason"]
        lines = [line for line in self.report.splitlines() if line.startswith("- `")]
        self.assertEqual(len(lines), 4, self.report)

        def presented(report):
            with store.connect() as db:
                answer.present(db, self.actor, report)
                return bool(db.execute("SELECT presented_at FROM reviews WHERE id = ?", (self.number,)).fetchone()[0])
        for shortened in (self.report.replace(reason, reason[:20]), *(self.report.replace(line, line[:-9]) for line in lines)):
            self.assertFalse(presented(shortened))
        self.assertTrue(presented(self.report))

    def test_r9_results_in_a_marked_build_directory(self):
        (self.repo / ".git/info/exclude").write_text("target/\nnode_modules/\n")
        path = self.worktree()
        for folder, mark in (("target", "CACHEDIR.TAG"), ("node_modules", ".package-lock.json")):
            (path / folder / "pkg/test").mkdir(parents=True)
            (path / folder / mark).touch()
        (path / "node_modules/pkg/test/sample.csv").touch()  # came with the package
        (path / "target/a.json").touch()
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.REMOVE, self.report)
        for name in ("target/only.sql", "node_modules/only.csv"):
            (path / name).touch()
            self.review()
            self.assertEqual(self.row("wt")["recommendation"], review.KEEP, name)
            (path / name).unlink()

    def test_r9_results_in_a_plain_directory_need_the_users_word(self):
        made = self.root / "export"
        made.mkdir()
        (made / "rows.csv").write_text("x")
        facts = inspection.inspect({"kind": "path", "identity": str(made), "attrs": "{}"}, inspection.Host())
        self.assertEqual((facts.loss, "rows.csv" in facts.doubt[0]), ([], True))

    def test_r13_a_git_failure_is_no_missing_branch(self):
        self.assertEqual(git_state.branch_commit(self.repo, "none"), "")
        self.assertEqual(git_state.branch_commit(self.root / "gone", "main"), "")
        self.assertTrue(git_state.branch_commit(self.repo, "main"))
        (self.repo / ".git/refs/heads/damaged").write_text("oops\n")
        with self.assertRaises(OSError):
            git_state.branch_commit(self.repo, "damaged")
        (self.repo / ".git/refs/heads/damaged").write_text("ref: refs/heads/missing\n")
        with self.assertRaises(OSError):
            git_state.branch_commit(self.repo, "damaged")
        (self.repo / ".git/HEAD").rename(self.repo / ".git/H")
        with self.assertRaises(OSError):
            evidence.native("branch", f"{self.repo}#main", {}, None)
        facts = inspection.inspect({"kind": "branch", "identity": f"{self.repo}#main", "attrs": "{}"}, inspection.Host())
        self.assertTrue(facts.exists and facts.error)

    def test_r16_a_confirmed_branch_is_bound_to_its_commit(self):
        subprocess.run(["git", "-C", str(self.repo), "branch", "old"], check=True)
        first = git_state.branch_commit(self.repo, "old")
        settled = {"confirmed": {"native": first, "doubt": []}}
        for ownership, attrs, before, after in ((store.CONFIRMED, settled, review.REMOVE, review.INVESTIGATE), (store.CREATED, {}, review.REMOVE, review.REMOVE)):
            subprocess.run(["git", "-C", str(self.repo), "branch", "-f", "old", first], check=True)
            identifier = self.found(f"{self.repo}#old", "branch", **{"class": "temporary"})
            with store.connect() as db:
                store.update(db, identifier, ownership=ownership, attrs=json.dumps(attrs))
                look = lambda: review.assess(db, self.actor, store.owned(db, self.actor), inspection.Host())[identifier][1]  # noqa: E731, B023
                self.assertEqual(look(), before)
                self.commit(self.repo)
                subprocess.run(["git", "-C", str(self.repo), "branch", "-f", "old", "main"], check=True)
                self.assertEqual(look(), after, ownership)

    def test_r17_content_counts_where_change_times_do_not(self):
        file, tree = self.root / "file", self.root / "tree"
        tree.mkdir()
        for path in (file, tree / "linked"):
            path.write_text("aaaa")
        os.link(tree / "linked", self.root / "twin")
        for top, path in ((file, file), (tree, tree / "linked")):
            before, st = inspection._walk(top)[0], os.stat(path)
            path.write_text("bbbb")
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertNotEqual(inspection._walk(top)[0], before)
        before = inspection._walk(tree)[0]
        os.link(tree / "linked", self.root / "third")
        self.assertEqual(inspection._walk(tree)[0], before)  # a new link elsewhere is no change
        with mock.patch.object(inspection, "HASHED", 2):
            before = inspection._walk(file)[0]
            file.write_text("cccc")
            self.assertNotEqual(inspection._walk(file)[0], before)

    def test_r17_a_large_file_changed_between_the_samples(self):
        file = self.root / "dump"
        with open(file, "wb") as out:
            out.truncate(512 << 20)
        row = {"kind": "path", "identity": str(file), "attrs": "{}"}
        before, st = inspection.inspect(row, inspection.Host()).fingerprint, os.stat(file)
        self.assertEqual(inspection.inspect(row, inspection.Host()).fingerprint, before)
        with open(file, "r+b") as out:
            out.seek(2 << 20)
            out.write(b"different")
        os.utime(file, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertNotEqual(inspection.inspect(row, inspection.Host()).fingerprint, before)

    def test_r19_an_unproven_resource_inside_can_be_confirmed(self):
        path = self.worktree()
        (path / "__pycache__").mkdir()
        identifier = self.found(path / "__pycache__", **{"class": "temporary"})
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.INVESTIGATE)
        self.assertIn(f"Confirm RV{self.number} RS{identifier}", self.report)
        self.answer(f"Confirm RV# RS{identifier}")
        self.review()
        self.assertEqual(self.row("wt")["recommendation"], review.REMOVE, self.report)

    def test_r33_the_general_approval_leaves_out_what_was_deferred(self):
        first, second = self.worktree(), self.worktree("two")
        with mock.patch.object(review, "disk_level", return_value="OK"):
            self.answer(f"Defer RV# RS{self.row('wt')['id']}")
            self.review()
            self.assertRegex(self.report, rf"`Approve RV{self.number} RS{self.row('wt')['id']} RS\d+` removes them")  # with its branch
            self.answer("Approve RV#")
            self.clean()
            self.assertEqual((first.exists(), second.exists()), (True, False))
            self.review()
            with self.assertRaisesRegex(answer.Refused, "without its RS id"):
                self.answer("Approve RV#")
            self.assertEqual(self.row("wt")["decision"], "deferred")
            self.answer(f"Approve RV# RS{self.row('wt')['id']}")
            self.clean()
        self.assertFalse(first.exists())

    def test_r33_what_holds_a_deferred_thing_waits_with_it(self):
        outer = self.root / "scratch"
        (outer / "in").mkdir(parents=True)
        for path in (outer, outer / "in"):
            self.found(path, ownership=store.CREATED, **{"class": "temporary"})
        with store.connect() as db:
            ids = {row["name"]: row["id"] for row in store.owned(db, self.actor)}
            for asked in ids:
                db.execute("UPDATE resources SET decision = CASE id WHEN ? THEN 'deferred' ELSE '' END", (ids[asked],))
                rows = store.owned(db, self.actor)
                self.assertEqual(review._put_aside(rows, review.assess(db, self.actor, rows, inspection.Host())), set(ids.values()), asked)

    def test_r33_finished_work_asks_again_once(self):
        self.worktree()
        with mock.patch.object(review, "disk_level", return_value="OK"):
            self.answer("Defer RV#")
            self.assertIn("You deferred these", self.review())
            with mock.patch.object(review, "boundary", return_value="/r/ledger.md 3"):
                self.assertIn("removes all recommended", self.review())
                self.answer("Defer RV#")
                self.assertIn("You deferred these", self.review())

    def test_r33_a_boundary_is_a_ledger_without_open_deliverables(self):
        import task_tracking
        for states, closed in ((["done", "skipped"], True), (["done", "in_progress"], False), ([], False)):
            ledger = {"file": "/l.md", "items": [{"status": state} for state in states]}
            with mock.patch.object(task_tracking, "load_tasks", return_value=ledger):
                self.assertEqual(bool(review.boundary(self.actor)), closed, states)


class Records(Case):
    """What T3, the transcripts and Codex say when a record is damaged or unknown."""

    def setUp(self):
        super().setUp()
        file = self.root / "no-t3/userdata/statev2.sqlite"
        file.parent.mkdir(parents=True)
        self.db = sqlite3.connect(file, isolation_level=None)
        self.addCleanup(self.db.close)
        for table in T3_TABLES:
            self.db.execute(table)
        self.thread("lead", None)

    def thread(self, name, parent, payload=None):
        lineage = {"rootThreadId": "lead", "parentThreadId": parent, "relationshipToParent": "subagent" if parent else None}
        self.db.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?, '2027-01-01T00:00:00Z', NULL)",
                        (name, payload or json.dumps({"lineage": lineage})))

    def test_r22_damaged_records_are_a_gap(self):
        self.thread("child", "lead")
        self.assertEqual((resource_t3.descendants("lead"), resource_t3.damaged(), resource_t3.bound()), (["child"], False, set()))
        self.thread("broken", "lead", "{not json")
        self.assertEqual((resource_t3.descendants("lead"), resource_t3.damaged(), resource_t3.bound()), (["child"], True, None))
        os.environ["T3CODE_THREAD_ID"] = "lead"
        with store.connect() as db:
            gaps = review.reconcile(db, store.Actor("s"), "s", mock.Mock())
        self.assertIn("damaged thread record", " ".join(gaps))

    def test_r22_a_codex_child_without_its_session_is_a_gap(self):
        for payload in ("{}", "{not json"):
            self.db.execute("DELETE FROM orchestration_v2_projection_provider_threads")
            self.db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES ('lead', 'codex', ?)", (payload,))
            self.assertEqual(resource_t3.codex_sessions(["lead"]), [None])
            os.environ["T3CODE_THREAD_ID"] = "lead"
            with store.connect() as db:
                self.assertIn("cannot say which Codex sessions", " ".join(review._scan_codex(db, store.Actor("s"), "")))

    def test_r31_an_unknown_run_status_is_no_answer(self):
        for status, wanted in (("completed", False), ("running", True), ("resting", None)):
            self.db.execute("DELETE FROM orchestration_v2_projection_runs")
            self.db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('lead', ?)", (status,))
            self.assertIs(resource_t3.running("lead"), wanted, status)

    def test_r28_one_typed_message_is_the_witness_of_one_entry(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.root / "claude")
        log = self.root / "claude/projects/p/lead-1.jsonl"
        log.parent.mkdir(parents=True)
        entries = {f"R{n}": {"id": f"R{n}", "session": "lead-1", "text": "Approve RV1", "own": "Approve RV1", "truncated": False,
                             "at": f"2027-01-01T00:0{n}:00Z"} for n in (1, 2)}

        def typed(*identifiers):
            log.write_text("".join(json.dumps({"type": "user", "uuid": i, "message": {"content": "Approve RV1"}}) + "\n" for i in identifiers))
            with mock.patch.object(answer.request_inbox, "requests", return_value=entries):
                return [bool(answer.parse(text)) for _, text, _ in answer.messages(self.actor, ".")]
        self.assertEqual(typed("a"), [True, False])
        self.assertEqual(typed("a", "a"), [True, False])
        self.assertEqual(typed("a", "b"), [True, True])

    def test_r32_another_codex_binary_asks_again(self):
        codex = self.root / "codex"
        codex.write_text("1")
        with mock.patch.object(hook_health, "codex_home", return_value=self.root):
            before = hook_health.codex_key(str(codex), ("x", {}))
            self.assertEqual(hook_health.codex_key(str(codex), ("x", {})), before)
            codex.write_text("22")
            self.assertNotEqual(hook_health.codex_key(str(codex), ("x", {})), before)

    def test_an_earlier_inventory_gets_the_new_column(self):
        with store.connect() as db:
            db.execute("ALTER TABLE reviews DROP COLUMN lines")
            db.execute("INSERT INTO reviews (owner, at, items, shown) VALUES ('lead-1', 1, '{}', '{}')")
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT lines FROM reviews").fetchone()[0], "[]")

    def test_r14_no_snapshot_is_no_proof(self):
        name = "a" * 64
        docker = mock.Mock(volumes_of=lambda _: {name: True})
        born = {"volume": (f"{name} t", 1000.0), "container": ("ccc", 1000.0)}
        with mock.patch.object(resource_docker, "object_identity", lambda docker, kind, name: born[kind]), store.connect() as db:
            for known, wanted in ((None, store.FOUND), (False, store.FOUND), (True, store.CREATED)):
                db.execute("DELETE FROM resources")
                identifier = store.record(db, self.actor, {"kind": "container", "identity": "c", "name": "c", "ownership": store.CREATED, "attrs": {"native": "ccc"}}, at=999)
                row = db.execute("SELECT * FROM resources WHERE id = ?", (identifier,)).fetchone()
                with mock.patch.object(evidence, "absent_at_start", return_value=known):
                    review._expand_container(db, self.actor, row, mock.Mock(docker=docker))
                self.assertEqual(store.live(db, "volume", name)["ownership"], wanted, known)


class OldestPython(unittest.TestCase):
    """README.md promises Python 3.11, which allows no backslash and no quote of the f-string itself inside its braces; this host may only have newer ones."""
    ROOT = Path(__file__).resolve().parents[2] / "plugins"

    @staticmethod
    def newer(text):
        """The lines of these sources that need Python 3.12."""
        found, quotes = [], []
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            kind = tokenize.tok_name[token.type]
            inner = quotes[:-1] if kind in ("FSTRING_MIDDLE", "FSTRING_END") else quotes
            if inner and ("\\" in token.string or kind == "COMMENT" or any(quote in token.string for quote in inner)):
                found.append(token.start[0])
            if kind == "FSTRING_START":
                quotes.append(token.string.lstrip("rRfF"))
            elif kind == "FSTRING_END":
                quotes.pop()
        return found

    @unittest.skipIf(sys.version_info < (3, 12), "an older Python refuses these itself")
    def test_the_check_sees_what_an_older_python_refuses(self):
        for text in ("f'{a[\"x\"]}\\n'", "rf'{a}\\.'", "f\"{'a' if b else ''}\"", "f'''{a['x']}'''", "f'{f\"{a}\"}'"):
            self.assertEqual(self.newer(text + "\n"), [], text)
        for text in ("f'{a['x']}'", "rf\"{r'\\.' if a else ''}\"", "f'{f'{a}'}'", "f\"{f'{a}\\n'}\""):
            self.assertIn(1, self.newer(text + "\n"), text)

    def test_the_library_and_the_codex_copy_need_no_newer_python(self):
        files = [*self.ROOT.glob("fullstack-agents/scripts/**/*.py"), *self.ROOT.glob("fullstack-agents-codex/scripts/*.py")]
        self.assertGreater(len(files), 50)
        for file in files:
            text = file.read_text()
            compile(text, str(file), "exec")
            self.assertEqual(self.newer(text), [], file)


with contextlib.suppress(NameError):
    del CommandCase, HookCase, Case

if __name__ == "__main__":
    unittest.main()
