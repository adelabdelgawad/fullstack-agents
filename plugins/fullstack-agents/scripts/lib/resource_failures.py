"""Where the rest of a command line works when a `cd` does not happen: its directory is not there, or a step in front of its `&&` failed."""
import dataclasses
import os
import re
import shlex
import time
from pathlib import Path

import resource_operands
import shell_commands

SURE = {"", ":", "true", "echo", "printf", "pwd", "export", "set", "shopt", "umask", "unset", "local", "declare", "popd"}  # steps that do not fail

FRESH_FOLDER = re.compile(r"(?:\$\(|`)\s*mktemp((?:\s[^;|&`()]*)?)(?:\)|`)")
DEFAULTED = re.compile(r"\$\{(\w+):?-([^{}]*)\}")  # `${TMPDIR:-/tmp}`
MAX_READINGS, SECONDS = 15, 2  # besides the first one


class Failures:
    """Part of the reader of resource_detect, which has `context`, `operands` and `created`. It reads a line first as if all went well, and
    notes in `taken` each `cd` that may not happen. `others` are the readings in which some of them do not: what follows such a `cd` with `&&`
    is left out, and the rest works where it was."""

    def __init__(self):
        self.forced, self.taken = (), []  # for each `cd` that may not happen, in order: whether it fails; the first ones are given
        self.made = set()    # directories this line makes
        self.gone = {True: set(), False: set()}  # paths this line removes: certainly, and all of them
        self.needed = False  # whether the step in front of `||` failed in this reading
        self.chain = None    # the scope of a `cd` that failed, as long as what follows depends on it
        self.buried, self.group = (), 0  # the subshell or `eval` that is left out with it, and how many groups
        self.over = None     # the scope of the shell or function that ended here with `|| exit`
        self.before = ()     # the scope of the step before this one
        self.unsure = None   # the shell of a step that may fail, as long as `&&` follows it

    def others(self, read):
        """Every other reading, made by `read(forced)`; None at the end when there are too many to look at."""
        waiting, count, until = [self], 0, time.monotonic() + SECONDS
        while waiting:
            one = waiting.pop(0)
            for at in range(len(one.forced), len(one.taken)):
                if count == MAX_READINGS or time.monotonic() > until:
                    yield None
                    return
                count += 1
                waiting.append(read((*one.taken[:at], True)))
                yield waiting[-1]

    def follow(self, command, rest):
        """Note what this command says about the directory of the ones behind it (`rest` starts with it). Returns whether this reading runs it."""
        before, self.before = self.before, command.scope
        self.context.enter(command.scope)  # what a function that ended had made local is gone, before anything is read here
        if self.over is not None and self._ended(command) or self.chain is not None and self._skips(command, rest):
            return False
        closes = not command.argv and {*command.lead} & shell_commands.CLOSERS  # a group ends as its last step did
        if not closes and command.before not in ("&&", ""):
            self.unsure = None
        elif any(shell_commands.FUNCTION in str(one) for one in before[len(command.scope):]):
            self.unsure = self.context.shell(command.scope)  # what a function returns is not known here
        if closes:
            return True
        name, runs = shell_commands.program(command), True
        if name == "git" and (moves := _git_moves(command.argv)):
            command, name = dataclasses.replace(command, argv=moves), "mv"
        if name in ("rm", "rmdir", "mv") and not self.operands.postponed(command.scope):
            self.note_removed(self._taken_away(command, name), False)
        if shell_commands.enters(command):
            sure, runs = self._changes(command)
        else:
            sure = self._makes(command) if name == "mkdir" else name in SURE
        self.needed = False
        if not sure:
            self.unsure = self.context.shell(command.scope)
        return runs

    def _skips(self, command, rest):
        """Whether a step belongs to what a failed `cd` ends: all that follows with `&&`, whole groups, subshells and `eval` texts included."""
        self.chain = shell_commands.shared(self.chain, command.scope)
        depth = len(self.chain) + 1
        if self.group > 0 or self.buried and command.scope[:len(self.buried)] == self.buried or command.before in ("&&", "", "|", "|&"):
            self.group += sum((word in shell_commands.OPENERS) - (word in shell_commands.CLOSERS) for word in command.lead)
            self.buried = command.scope[:depth] if len(command.scope) >= depth else ()
            self.group = max(self.group, 0)
            return True
        if not command.argv and {*command.lead} & shell_commands.CLOSERS:
            return True  # `{ cd x; } && y`: the group fails as its last step did
        scope, self.needed, self.chain, self.buried = self.chain, command.before == "||", None, ()
        self.over = self._gives_up(rest, scope) if self.needed else None
        return self.over is not None

    def _ended(self, command):
        """Whether a command belongs to the shell or function that ended; what comes behind it runs again."""
        inside = command.scope[:len(self.over)] == self.over
        self.over = self.over if inside else None
        return inside

    def _gives_up(self, rest, scope):
        """The scope of the shell or function that what runs after a failed step in `scope` certainly ends: `|| exit 1`, `|| { echo no; exit 1; }`, or a
        function that does so. None when it does not, as in a subshell, in a pipeline or behind a condition."""
        first, shell, group, level, sure = rest[0].scope, self.context.shell(scope), "{" in rest[0].lead, 0, True
        for command, behind in zip(rest, [*rest[1:], None]):
            level += sum((word in shell_commands.OPENERS) - (word in shell_commands.CLOSERS) for word in command.lead)
            if level < 1 if group else command is not rest[0] and len(command.scope) <= len(first):
                break
            if self.context.shell(command.scope) != shell:
                sure = False  # what it says is not followed
                continue
            name = shell_commands.program(command)
            sure = command is rest[0] or command.before != "||" and (sure or command.before not in ("&&", ""))
            if name in ("exit", "return") and sure and level == group:
                end = self._end(name, command.scope)
                if end is not None and scope[:len(end)] == end:
                    return end
            called = behind is not None and len(behind.scope) > len(command.scope) and self.context.shell(behind.scope) == shell
            sure = sure and (called or name in SURE)
        return None

    def _end(self, name, scope):
        """The scope that an `exit` or `return` in `scope` ends; None for a `return` outside of a function, which only complains."""
        shell = self.context.shell(scope)
        level = next((at for at in range(len(scope), 0, -1) if shell_commands.FUNCTION in str(scope[at - 1])), None)
        return shell if name == "exit" else None if level is None else max(shell, scope[:level], key=len)

    def _is_there(self, path, made):
        return path.is_dir() and not self._left_out(path, self.gone[False]) or any(path == one or path in one.parents for one in made)

    def _changes(self, command):
        """(whether the directory of a `cd` is there, whether this reading runs it). One that may not happen is noted."""
        self.context.enter(command.scope)
        scope = self.context.shell(command.scope)
        path = self.context.resolve(next((arg for arg in command.argv[1:] if not arg.startswith("-")), "~"), command.scope)
        made = self.made | {Path(item["identity"]) for item in self.created if item["identity"].startswith("/")}
        places, crowded = self.operands.places(command, self.context.cwd(command.scope)) or ([str(path)], False)
        there = not crowded and all(self._is_fresh(place) or self._is_there(Path(place), made) for place in places)
        if command.before == "||" and not self.needed and not (command.lead and there) and self._not_so():
            return True, False  # it was not needed, and what follows with `&&` runs all the same
        skipped = not command.lead and command.before == "&&" and self.unsure is not None and self.unsure[:len(scope)] == scope
        if (not there or skipped) and self._not_so():
            self.chain = command.scope
            return True, False
        return there, True

    def _not_so(self):
        """Whether a `cd` that may not happen does not in this reading; it is then settled what the steps in front of it did."""
        self.taken.append(len(self.taken) < len(self.forced) and self.forced[len(self.taken)])
        self.unsure = None
        return self.taken[-1]

    def _is_fresh(self, text, first=False):
        """Whether `text` is a `mktemp -d` that surely makes its folder, and nothing removed it: no option that is not known here, and a template
        in a folder that is there. One without a whole path is not sure, because a `cd` may come between."""
        found = FRESH_FOLDER.fullmatch(text)
        try:
            words = shlex.split(found[1]) if found and not self._left_out(Path(text), self.gone[False]) else []
        except ValueError:
            return False
        makes, folders, templates, given = False, [], 0, [word for word in words if re.fullmatch(r"-[dqt]*t[dqt]*|-p|--tmpdir=.*", word)]
        while words:
            word = words.pop(0)
            if word == "-p" and words or word.startswith("--tmpdir="):
                folders.append(words.pop(0) if word == "-p" else word.partition("=")[2])
            elif re.fullmatch(r"-[dqt]+|--directory|--quiet", word):
                makes = makes or "d" in word.partition("--")[0] or word == "--directory"
            elif re.search(r"XXX[^/]*$", word):
                templates += 1
                folders += [] if given and "/" not in word else [os.path.dirname(word)]
            elif word != "2>/dev/null":
                return False
        if templates > 1 or (not folders or any(re.fullmatch(r"-[dq]*t[dqt]*", word) for word in given)) and not self._has_temporary(first):
            return False
        known = {**os.environ, **self.context.variables}
        folders = [self.context._expand(DEFAULTED.sub(lambda m: known.get(m[1]) or m[2], folder), known) for folder in folders]
        return makes and all(folder.startswith("/") and self._is_there(Path(folder), self.made) for folder in folders)

    def _has_temporary(self, first):
        """Whether the folder is there in which `mktemp` works without one in its words: `$TMPDIR`, as it was before this line (`first`) and as it sets it."""
        values = {os.environ.get("TMPDIR"), *(() if first else (self.operands.later.get("TMPDIR"), self.context.variables.get("TMPDIR")))} - {None, ""}
        return all(value.startswith("/") and self._is_there(Path(value), self.made) or self._is_fresh(value, True) for value in values or {"/tmp"})

    def _makes_below(self, word, fresh, deep):
        """The same as `_makes_one` for a word below a `mktemp -d`. Two of these with the same text are not told apart, so then nothing is sure."""
        path, gone = Path(word), self._left_out(Path(word), self.gone[False])
        if sum(value == fresh for value in self.context.variables.values()) > 1 or not (self._is_fresh(fresh) or gone):
            return False
        return deep or path not in self.made and (path.parent in self.made or path.parent == Path(fresh) and not gone or str(path) == fresh and gone)

    def _taken_away(self, command, name):
        """The folders that an `mv`, `rmdir` or `rm` may take away and resource_detect does not know of: its own removals are noted there."""
        self.context.enter(command.scope)
        raws, target = _moved(command.argv[1:]) if name == "mv" else ([arg for arg in command.argv[1:] if not arg.startswith("-")], None)
        places = self._named(command, raws)
        if target:
            hidden = any(not resource_operands.FRESH.match(text) and resource_operands.OPEN.search(text) for raw in raws for text in self.operands.words(raw, command))
            targets = self._named(command, [target])
            self.operands.note_moves(places, [*targets, *(place for text in targets for place in self._real(text, command))], hidden)
            self.operands.note_open_moves(places, self._worded(command, [target]), command, hidden)
        return [one for one in places if name != "rm" or resource_operands.FRESH.match(one) or Path(one) in self.made]

    def _real(self, text, command):
        """The places of something in a `mktemp -d`, its random letters as the X of the template: another word may name the folder around it."""
        found = FRESH_FOLDER.match(text)
        try:
            words = shlex.split(found[1]) if found else []
        except ValueError:
            return []
        if not found:
            return []
        suffix = ""
        for at, word in enumerate(words):
            if re.match(r"--s[a-z]*(?:=|$)", word):  # its value may look like a template
                suffix, words[at:] = (word.partition("=")[2], words[at + 1:]) if "=" in word else ("".join(words[at + 1:at + 2]), words[at + 2:])
                break
        template = next((word for word in words if re.search(r"XXX[^/]*$", word)), "tmp.XXXXXXXXXX") + suffix
        options = [(re.fullmatch(r"(?:-[dqtu]*p|--t[a-z]*=)(.*)", word), after) for word, after in zip(words, [*words[1:], ""])]
        given = [option[1] or after for option, after in options if option]
        temporary = {os.environ.get("TMPDIR"), self.operands.later.get("TMPDIR"), self.context.variables.get("TMPDIR"), "/tmp"} - {None, ""}
        folders = given or ([""] if any("XXX" in word for word in words) and not re.search(r"(?:^|\s)-[dqu]*t|--t", found[1]) else temporary)
        known = {**os.environ, **self.context.variables, "PWD": str(self.context.cwd(command.scope) or "$PWD")}
        paths = [self.operands.at(os.path.join(self.context._expand(folder, known), template), command) for folder in folders]
        return [f"{path}{text[found.end():]}" for path in paths if path]

    def _worded(self, command, raws):
        """The texts of these words, behind the folder that a pattern or a variable named."""
        texts = [text for raw in raws for text in self.operands.words(raw, command) if text]
        if self.context.cwd(command.scope) is None:
            texts = [text if re.match(r"[/~$`]", text) else f"{folder}/{text}" for text in texts for folder in self.operands.folders(command.scope)]
        return texts

    def _named(self, command, raws):
        """What the words name as far as it is known, those of a pattern and below a `mktemp -d` included."""
        found = []
        for text in self._worded(command, raws):
            path = Path(text) if resource_operands.FRESH.match(text) else self.operands.at(text, command)
            if path and resource_operands.GLOB.search(text):
                like = [one for one in self.made if self.operands.patterns.like(str(one), str(path))]
                found += [*self.operands.patterns.found(str(path)), *map(str, [*like, *self.operands.moved_like(path)])]
            found += [str(path)] if path else []
        return found

    @staticmethod
    def _left_out(path, gone):
        return any(one in gone for one in (path, *path.parents))

    def note_removed(self, names, certain):
        """Remember what a step removed; what this line had made there is gone again."""
        paths = set(map(Path, names))
        self.made = {path for path in self.made if not self._left_out(path, paths)}
        self.gone[False] |= paths
        self.gone[True] |= paths if certain else set()

    def _makes_one(self, path, deep, gone):
        there = next((one for one in (path, *path.parents) if one in self.made or os.path.lexists(one) and not self._left_out(one, gone)), None)
        return there is not None and (there in self.made or there.is_dir()) and (deep or there == path.parent)

    def _makes(self, command):
        """Whether a `mkdir` succeeds: not below a directory that is missing or for one that is there, unless with -p, and not where a file is in the way."""
        self.context.enter(command.scope)
        deep, done = any(arg == "--parents" or re.fullmatch(r"-[a-z]*p[a-z]*", arg) for arg in command.argv[1:]), []
        if any(self.operands.unset_so_far(raw, command) for raw in command.argv[1:]):
            return False
        for word in [text for raw in command.argv[1:] if not raw.startswith("-") for text in self.operands.words(raw, command)]:
            path = self.context.resolve(word, command.scope)
            fresh = resource_operands.FRESH.match(word) if path is None else None
            if fresh:  # below a folder that is new itself
                done.append(self._makes_below(word, fresh[0], deep))
                self.made |= {Path(word)} if done[-1] else set()
                continue
            # a removal that may not have happened leaves two cases
            done.append(bool(path) and all(self._makes_one(path, deep, gone) for gone in self.gone.values()))
            # where it fails because the folder is still there, a `cd` into it works all the same
            if path and all(self._makes_one(path, deep, gone) or path.is_dir() and not self._left_out(path, gone) for gone in self.gone.values()):
                self.made.add(path)
        return bool(done) and all(done)


def _git_moves(argv):
    """`git mv` and `git worktree move` as the `mv` they are; None for any other."""
    words = [argv[0], *shell_commands.skip_options(argv[1:], {"-C", "-c", "--git-dir", "--work-tree"})]
    return ["mv", *words[2:]] if words[1:2] == ["mv"] else ["mv", *words[3:]] if words[1:3] == ["worktree", "move"] else None


def _moved(words):
    """(what an `mv` moves, where to)."""
    plain, target, words = [], None, list(words)
    while words:
        word = words.pop(0)
        option = re.fullmatch(r"-[bfinuvTZ]*([tS])(.*)|--(t|su)[a-z-]*(?:=(.*))?", word, re.DOTALL)
        if word == "--":
            plain, words = plain + words, []
        elif option:
            value = option[2] or option[4] or (words.pop(0) if words else "")
            target = value if (option[1] or option[3]) == "t" else target
        elif not word.startswith("-"):
            plain.append(word)
    if target or not plain:
        return plain, target
    return plain if resource_operands.BRACE.search(plain[-1]) else plain[:-1], plain[-1]  # `mv x{,.old}` says both in one word
