"""Which existing paths the operand of a removal means, as far as the command line itself says.

Variables, `for` loops, `cd`, pipes into xargs and the tests of `find` are followed. What stays open is returned as open, never
guessed: the caller decides what an unnamed target is worth."""
import dataclasses
import itertools
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

import command_risk
import resource_patterns
import shell_commands

SPELLED = re.compile(r"-(?:i?path|i?wholename|i?regex|m(?:ax|in)depth)")  # tests of `find` that ask for the whole path or the depth
MAX_UNCLEAR = 3  # tests of one `find` with two possible answers; each doubles the questions
FRESH = re.compile(r"(?:\$\(|`)\s*mktemp\b[^;|&`()]*(?:\)|`)")  # a directory that did not exist before this command
TOPLEVEL = re.compile(r"\$\(\s*git\s+rev-parse\s+--show-toplevel\s*(?:2>\s*/dev/null\s*)?\)")
REQUIRED = re.compile(r"\$\{(\w+):?\?[^}]*\}")
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|([A-Za-z_]\w*))")
OPEN = re.compile(r"[$`]")
UNSEEN = re.compile(r"\$\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)|`[^`]*`|\$\{[^{}]*\}|\$\w+|\$[@*#?$!-]")  # what a word leaves to the shell
GLOB = resource_patterns.GLOB
BACK = re.compile(r"/+\.\.(?=/|$)")
GLOB_ALL = re.compile(r"\*|\.\*|\.\[!\.\]\*")
HIDDEN, LATENT = "hidden", "latent"
EARLY = "fsa_early_"  # in front of a variable that had no value yet when another one took it over
UNKNOWN = "fsa-unknown"  # also valid in the name of an image
OURS = re.compile(r"(?:HOME|PATH)$|LD_")  # decide which program a check itself runs
REMOVERS = {"rm", "shred", "unlink"}
FILTERS = {"grep", "egrep", "fgrep", "rg", "head", "tail", "sort", "uniq"}  # pass on a part of what they read
DECLARATIONS = {"", "export", "local", "readonly", "declare", "typeset"}
FIND_VALUED = {"-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex", "-regextype", "-type", "-xtype", "-maxdepth", "-mindepth",
               "-mtime", "-mmin", "-ctime", "-cmin", "-atime", "-amin", "-size", "-newer", "-newermt", "-user", "-group", "-perm", "-links", "-inum",
               "-samefile", "-uid", "-gid", "-fstype", "-lname", "-ilname"}
FIND_PLAIN = {"-not", "!", "-o", "-or", "-a", "-and", "(", ")", ",", "-empty", "-prune", "-depth", "-xdev", "-mount", "-true", "-false", "-follow",
              "-L", "-H", "-P", "-readable", "-writable", "-executable", "-noleaf", "-nouser", "-nogroup"}
# What a folder answers anew when something went into it, or when it was moved itself; `-empty` it then is not.
TIMED = {"-mtime", "-mmin", "-ctime", "-cmin", "-atime", "-amin", "-size", "-newer", "-newermt", "-links"}
# What nobody knows of a folder that is not there yet, or that may go to another disk.
OWNED = {"-perm", "-inum", "-samefile", "-fstype", "-user", "-group", "-uid", "-gid", "-nouser", "-nogroup", "-readable", "-writable", "-executable"}
FIND_RUNS = {"-exec", "-execdir", "-ok", "-okdir"}
# Directories a build or an install makes again: known by name although only the shell knows where they are.
MADE_AGAIN = {"node_modules", ".next", ".turbo", "dist", "target", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "coverage", ".venv"}
MAX_PATHS, MAX_MEANINGS, FIND_SECONDS = 5000, 200, 1


BRACE = re.compile(r"\{([^{}]*)\}")
SPAN = re.compile(r"(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])(?:\.\.(-?\d+))?")
HANDED = re.compile(r"\{\}|\$(?:[@*0-9]|\{[@*0-9]\})")  # what `find -exec` puts into a command, directly or as an argument of `sh -c`


def braces(text):
    """The words the shell makes of `a{b,c}`, `a{01..03}` and `a{1..9..2}`. Quotes are gone here, so the text itself stays among them."""
    done, todo = [text], [text]
    while todo:
        word = todo.pop()
        for match in BRACE.finditer(word):
            if word[:match.start()].endswith("$"):
                continue
            span = SPAN.fullmatch(match[1])
            parts = match[1].split(",") if "," in match[1] else _span(*span.groups()) if span else []
            if parts:
                made = [word[:match.start()] + part + word[match.end():] for part in parts]
                todo += made
                done += made
                break
        if len(done) > MAX_PATHS:
            return ["$unknown"]
    return done


def _span(first, last, step):
    """A sequence as bash makes it: in its own direction, and as wide as its ends when one of them starts with a zero."""
    numbers = first.lstrip("-").isdigit() and last.lstrip("-").isdigit()
    start, end = (int(first), int(last)) if numbers else (ord(first[0]), ord(last[0]))
    width = max(len(first), len(last)) if numbers and any(re.match(r"-?0\d", word) for word in (first, last)) else 0
    by = (abs(int(step or 1)) or 1) * (1 if end >= start else -1)
    return [f"{n:0{width}d}" if numbers else chr(n) for n in range(start, end + (1 if by > 0 else -1), by)[:MAX_PATHS + 1]]


def is_recursive(args):
    return any(arg == "--recursive" or re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*", arg) for arg in args)


class Operands:
    def __init__(self, commands, context, text=""):
        self.patterns = resource_patterns.Patterns(text)
        self.context, self.loops, self.blind, self.later = context, {(): {}}, {}, {}
        # {variable: {shell: whether it set or exported it, or unset it}}; `HIDDEN`: a program may get the exported variable behind a local one,
        # `LATENT`: until that one has a value
        self.given, self.exported = {}, {name: {(): True} for name in os.environ}
        self.moved = set()  # (where an `mv` of this line may have put something, where it was)
        self.hiding = set()  # where it may have put something unknown
        self.astray = set()  # what it put in a place of which nothing is known
        self.converted = set()  # variables that were an array or had a `-l`: a program gets none, or another text
        for command in commands:
            name, pairs = shell_commands.program(command), dict(command.assigns)
            if name in DECLARATIONS:
                pairs |= dict(m.groups() for m in map(shell_commands.ASSIGNMENT.match, command.argv[1:]) if m)
                self.later |= {key: value for key, value in pairs.items() if key not in self.later}

    def note(self, command):
        """Follow a loop head or a directory change that the context could not resolve."""
        name, loops = shell_commands.program(command), self._loops(command.scope)
        scope = self.context.shell(command.scope)
        if name in DECLARATIONS:
            self._declared(command, name, scope, loops)
        if command.child or command.outer:
            self._inside(command)
        if name == "unset":
            for word in command.argv[1:]:
                self._no_export(word, scope)
                self.given.setdefault(word, {})[scope] = False  # in this shell and those it starts
                self.context.variables.pop(word, None)
                if self.context.hidden(word):  # in a function called by the one it is local to, the variable behind it is back
                    self.context.variables[word] = command_risk.OPENED
                    if not self.context.own(command.scope, word):
                        self.context.lose(word)
                        self._behind(word, scope, True, True)
                loops.pop(word, None)
        if name == "for" and command.argv[2:3] == ["in"]:
            listed = [text for word in command.argv[3:] for text in self._listed(word, command)]  # before the variable has its first value
            self.given.setdefault(command.argv[1], {})[scope] = True
            self._valued(command.argv[1], scope)
            loops[command.argv[1]] = listed
            self.context.variables.pop(command.argv[1], None)
        elif shell_commands.enters(command):
            self._moved(command, scope)

    def places(self, command, base):
        """(the folders a `cd` from `base` can end in, whether it may fail although they are there); None when the context itself knows where it goes."""
        targets = [arg for arg in command.argv[1:] if not arg.startswith("-")]
        target, early = targets[0] if targets else "~", self._early(targets[0], command.scope) if targets else ()
        crowded = len(targets) > 1 or any(len(shell_commands.WORD.findall(text)) > 1 for marked in command.loose.get(target, ()) for text in self.meanings(marked, command))
        early = () if self.postponed(command.scope) else early
        if early:
            target = VARIABLE.sub(lambda m: "" if (m[1] or m[2]) in early else m[0], self._unset(target, command.scope)[0])
        crowded = crowded or bool(targets) and target not in command.loose and "" in self.meanings(target, command)  # a new Bash refuses `cd ""`
        texts, found = self.words(target, command) or [""], []
        looped = any((a or b) in self._loops(command.scope) for a, b in VARIABLE.findall(target))  # goes into one after the other
        plain = not any(GLOB.search(text) or BACK.search(text) for text in texts)
        if plain and not early and not crowded and base and self.context.resolve(target, command.scope):
            return None
        for start in [str(base)] if base else self.folders(command.scope):
            for text in texts:
                text = str(self.context.home) + text[1:] if text == "~" or text.startswith("~/") else text
                place = text if text.startswith("/") or OPEN.match(text) else f"{start}/{text}"
                names = [place] if OPEN.search(place) else self._folders(place)
                several = not looped and bool(GLOB.search(text)) and len(names) > 1
                names = [os.path.normpath(place)] if several and os.path.isdir(place) else names  # a name with brackets that is there, most likely quoted
                crowded = crowded or several
                # a pattern may match files or several folders, or be a quoted name; a loop over one goes into each that is there
                crowded = crowded or bool(GLOB.search(target if looped else text)) and not os.path.isdir(place) or not _passable(text, start)
                found += [name for name in names if name not in found]
        return (found, crowded) if len(found) <= MAX_MEANINGS else (["$unknown"], True)

    def _folders(self, place):
        """The folders that a pattern in a `cd` means, and the one of that very name; the place itself when nothing matches."""
        place = command_risk.normal(place)
        found = list(filter(os.path.isdir, self.patterns.found(place)))[:MAX_MEANINGS + 1] if GLOB.search(place) else []
        return [place, *found] if found and os.path.isdir(place) and place not in found else found or [place]

    def _moved(self, command, scope):
        """Follow a `cd` whose folder the context does not know."""
        here, came = self.context.cwds[scope], self.context.before.get(scope)
        self.context.cwds[scope], self.context.before[scope] = self.context.left  # its words mean what they did before it
        places = self.places(command, self.context.left[0])
        self.context.cwds[scope], self.context.before[scope] = here, came
        if places:
            known = len(places[0]) == 1 and not OPEN.search(places[0][0])
            self.context.cwds[scope], self.blind[scope] = Path(places[0][0]) if known else None, places[0]

    def _fill_in(self, command):
        """Give the text this command runs the variables that the shell around it filled in: {name there: value, None when it is not known, or the words of a loop}."""
        found, loops = {}, self._loops(command.scope)
        for given in command.outer:
            name = given.removeprefix(shell_commands.OUTER)
            unset = name in self._unset(f"${{{name}}}", command.scope)[1] and name not in os.environ
            known = self.context.variables.get(name, os.environ.get(name))
            if unset or name in loops or known is not None or given != name:
                found[given] = "" if unset else loops.get(name, command_risk.OPENED if known is None else known)
        return found

    def _inside(self, command):
        """A shell this command starts has none of the variables that were not exported; text that was filled in before it starts keeps them."""
        scope, filled = (*command.scope, command.child) if command.child else command.scope, self._fill_in(command)
        here = self.context.cwd(command.scope)
        own = {name: self.context._expand(command_risk.dated(value, here), self.context.variables) for name, value in command.assigns.items()} if command.child else {}
        never, loops = self._unset("".join(f"${{{name}}}" for name in {*self.given, *self.later} - {*os.environ}), command.scope)[1], self._loops(scope)
        self.context.enter(scope)
        for name in {*self.given, *self.later} - {*command.outer, *own} if command.child else ():
            known = self._handed(name, scope)
            if known in (HIDDEN, LATENT):
                own[name] = command_risk.OPENED
            elif not known or name in never:
                own[name] = ""
        for name, value in {**own, **filled}.items():
            loops.pop(name, None)
            self.context.variables.pop(name, None)
            (loops if isinstance(value, list) else self.context.variables)[name] = value
            if value != "" or name in command.assigns:
                self.given.setdefault(name, {})[self.context.shell(scope)] = True
            elif command.child:
                self.given.setdefault(name, {})[self.context.shell(scope)] = False
            if name in command.assigns and command.child:
                self.exported.setdefault(name, {})[scope] = True
        self.context.enter(command.scope)

    def _listed(self, word, command):
        """The values that a word in the list of a loop stands for; a quoted variable that is or may be unset gives an empty one."""
        if word in command.loose:
            return self.words(word, command)
        text, gone, *_ = self._unset(word, command.scope)
        empty = not VARIABLE.sub(lambda m: "" if (m[1] or m[2]) in gone else m[0], text)
        return [*self.meanings(word, command), *([""] if empty else [])]

    def _declared(self, command, name, scope, loops):
        """Which variables a declaration gives a value, and which a program gets from now on."""
        local, words = self.context.local_to(command), [word for word in command.argv[1:] if not word.startswith(("-", "+"))]
        everywhere = name in command_risk.LOCAL and shell_commands.flagged(command, "g")
        for given, equals in [(word, "=") for word in command.assigns] + [word.partition("=")[:2] for word in words if "=" in word or local]:
            self.context.shadow(command, loops, given)
            self.context.shadow(command, self.exported.setdefault(given, {}), scope)
            self.context.shadow(command, self.given.setdefault(given, {}), scope)
            if equals or given in self.context.fresh:
                loops.pop(given, None)  # the newer value counts
                self.given[given][scope] = bool(equals)
            if equals:
                self._valued(given, scope)
                self._copied(given, command)
        no_more = name == "export" and shell_commands.flagged(command, "n") or name in command_risk.LOCAL and shell_commands.flagged(command, "x", "+")
        exports = name == "export" or name in command_risk.LOCAL and shell_commands.flagged(command, "x")
        if name in command_risk.LOCAL and any(shell_commands.flagged(command, letter) for letter in "aAlucn"):
            self.converted |= {word.partition("=")[0] for word in words}
        for given, equals, _ in (word.partition("=") for word in words):
            if everywhere and self.context.hidden(given):
                self._behind(given, scope, bool(equals), no_more or exports)
            elif no_more:
                self._no_export(given, scope)
            elif exports or local and not equals and given in self.context.fresh and self._nearest(self.exported[given], scope):
                unset = not equals and self.context.hidden(given) and self.context.variables.get(given, command_risk.OPENED) == command_risk.OPENED
                if exports or self._nearest(self.exported[given], scope) != HIDDEN:
                    self.exported.setdefault(given, {})[scope] = LATENT if unset else True

    def _early(self, word, scope):
        """The variables of a word that get their value only later on the line, or have lost it."""
        return {name for name in self._unset(word, scope)[1] if name in self.later and name not in os.environ}

    @staticmethod
    def postponed(scope):
        """Whether this is the text of a `trap` or a function nothing calls here: it runs when the whole line has set its variables."""
        return any(isinstance(one, int) and one < 0 or str(one).startswith(shell_commands.FUNCTION) for one in scope)

    def _copied(self, name, command):
        """A value made of a variable that has none yet does not change when that one gets its own."""
        value = self.context.variables.get(name, "")
        for early in self._early(value, command.scope):
            value = re.sub(rf"\$(?:\{{{early}\}}|{early}(?!\w))", f"${{{EARLY}{early}}}", value)
            self.later[EARLY + early] = self.later[early]
            self.given[EARLY + early] = {(): False}
            self.context.variables[name] = value

    def _behind(self, name, scope, valued, exporting):
        """`declare -g` in a function that has a variable of its own with that name: it means the one behind."""
        if valued:
            self.context.reset(self.given[name], True)
            for loops in self.loops.values():
                self.context.reset(loops, None, name)
        if exporting:
            self.exported.setdefault(name, {})[scope] = HIDDEN
            self.context.reset(self.exported[name], HIDDEN)

    def _valued(self, name, scope):
        """A local variable that had no value has one now, so a program gets that."""
        if self._nearest(self.exported.get(name, {}), scope) == LATENT:
            self.exported[name][scope] = True

    def _no_export(self, name, scope):
        """A program no longer gets this variable. One behind it that was exported is not hidden by it."""
        shells = self.exported.setdefault(name, {})
        shells[scope] = HIDDEN if self.context.hidden(name) and self._nearest(shells, scope) else False

    def environment(self, command):
        """((variable, value or None when it is unset), ...) that a program gets from this line; `UNKNOWN` stands for what only the shell knows."""
        self.context.enter(command.scope)
        scope, here, found = self.context.shell(command.scope), self.context.variables, {}
        for name in self.exported:
            known = self._handed(name, scope)
            if known in (HIDDEN, LATENT):
                found[name] = command_risk.OPENED
            elif known is False and name in os.environ:
                found[name] = None
            elif known and name in here:
                found[name] = here[name]
            elif known and (given := self._nearest(self.given.get(name, {}), scope)) is not None:
                found[name] = command_risk.OPENED if given else None
        found |= {name: self.context._expand(value, {**os.environ, **here}) for name, value in command.assigns.items()}
        return tuple(sorted((name, UNKNOWN if value and OPEN.search(value) else value) for name, value in found.items() if not OURS.match(name)))

    def _handed(self, name, scope):
        """Whether a program started in `scope` gets this variable; `HIDDEN` or `LATENT` when it may get another value than is known here."""
        known = self._nearest(self.exported.get(name, {}), scope)
        return HIDDEN if known and name in self.converted else known

    @staticmethod
    def _nearest(shells, scope):
        """What the innermost shell around `scope` that says something says; None when none does."""
        return next((shells[scope[:at]] for at in range(len(scope), -1, -1) if scope[:at] in shells), None)

    def _loops(self, scope):
        """{variable: its words} of the loops in the shell a command runs in; a subshell starts with those of its parent."""
        outer = scope = self.context.shell(scope)
        while outer not in self.loops:
            outer = outer[:-1]
        if outer != scope:
            self.loops[scope] = dict(self.loops[outer])
        return self.loops[scope]

    def meanings(self, raw, command):
        """The texts a word can stand for; one that still holds `$` or a backtick is open."""
        texts = [REQUIRED.sub(r"${\1}", raw)]
        texts += self._without_unset(texts[0], command.scope)
        for name, values in self._loops(command.scope).items():
            use = re.compile(rf"\$(?:\{{{name}\}}|{name}(?!\w))")
            texts = [use.sub(lambda _, value=value: value, text) for text in texts for value in (values if use.search(text) else [""])][:MAX_MEANINGS]
        here = self.context.cwd(command.scope)
        known = {**os.environ, **self.later, **self.context.variables, "PWD": str(here) if here else "$PWD",
                 "OLDPWD": str(self.context.came(command.scope) or "$OLDPWD")}
        for _ in range(3):
            texts = [self.context._expand(text, known) for text in texts]
        top = command_risk.repository(self.context.cwd(command.scope) or self.context.start)
        return [TOPLEVEL.sub(lambda _: str(top), text) if top else text for text in texts]

    def words(self, raw, command):
        """Its meanings, each split as the shell splits it."""
        return shell_commands.words(raw, command, lambda text: [meaning for part in braces(text) for meaning in self.meanings(part, command)])

    def _unset(self, text, scope):
        """(the word with the values that are known here, its variables that this shell may not have, those that may have another value, whether it is a new shell)."""
        text = self.context._expand(text, self.context.variables)
        names, scope, new, behind = {a or b for a, b in VARIABLE.findall(text)} & ({*self.given} | {*self.later}), self.context.shell(scope), False, set()
        empty = {name for name in names if self._nearest(self.given.get(name, {}), scope) is False}  # unset in this very shell
        names -= empty
        while names:
            names -= {name for name in names if self.given.get(name, {}).get(scope)}
            if not scope:
                break
            if str(scope[-1]).startswith(shell_commands.NEW_SHELL):
                behind = {name for name in names if self._handed(name, scope) in (HIDDEN, LATENT)}
                names, new = {name for name in names if not self._handed(name, scope)}, True
                break
            scope = scope[:-1]
        return text, names | empty, behind, new

    def _without_unset(self, raw, scope):
        """[the word as it is when the variables this shell may not have are empty], so `cache/$t` is also read as `cache/`; and open when it may have another value."""
        text, gone, behind, new = self._unset(raw, scope)
        short = VARIABLE.sub(lambda m: "" if (m[1] or m[2]) in gone else m[0], text)
        # in a function the variable is set by the time it is called, so a word that would start at the root is not meant
        bare = shell_commands.MARKS.sub("", short)
        whole = new or not bare.startswith("/") or bare.startswith("//") or shell_commands.MARKS.sub("", text).startswith("/")
        return ([short] if bare and short != text and whole else []) + (
            [VARIABLE.sub(lambda m: command_risk.OPENED if (m[1] or m[2]) in behind else m[0], text)] if behind else [])

    def unset_so_far(self, raw, command):
        """Whether a word uses a variable that the line sets only later, so that it is empty here."""
        here = {*os.environ, *self.context.variables, *self._loops(command.scope), "PWD"}
        return any((a or b) in self.later and (a or b) not in here for a, b in VARIABLE.findall(raw))

    def folders(self, scope):
        """The folders a step may run in when that depends on a variable."""
        while scope not in self.blind and scope:
            scope = scope[:-1]
        return self.blind.get(scope) or ["$unknown"]

    def read(self, raws, command):
        """(existing or named paths, literal starts of the operands that stay open; '' when nothing of one is known, `*/name` for a build directory)."""
        paths, opened = [], []
        for raw in raws:
            if "$stdin" in raw:
                fed = self._fed(command)
                if fed is None:
                    opened.append("")
                    continue
                listed, words = fed
                paths += listed if raw == "$stdin" else []
                raws_now = [] if raw == "$stdin" and listed else [raw.replace("$stdin", word) for word in words]
            else:
                raws_now = [raw]
            for text in [text for one in raws_now for text in self.words(one, command)]:
                self._place(text, command, paths, opened)
        return paths, opened

    def _place(self, text, command, paths, opened):
        if not text:  # names nothing
            return
        if self.context.cwd(command.scope) is None and not text.startswith(("/", "~", "$", "`")):
            for folder in self.folders(command.scope):
                self._place(f"{folder}/{text}", command, paths, opened)
            return
        fresh = FRESH.match(text)
        if fresh and ".." not in text[fresh.end():].split("/"):
            paths += map(Path.resolve, self._came_from(Path(text)))  # new itself, but not what was moved there
            opened += [""] if self._hides(Path(text)) else []
            return
        if OPEN.search(text):
            if os.path.basename(text) in MADE_AGAIN and OPEN.split(text)[0] == "":
                opened.append("*/" + os.path.basename(text))
                return
            start = OPEN.split(text)[0]
            folder = self.context.resolve(start if start.endswith("/") else os.path.dirname(start) or ".", command.scope) if start else None
            if wide := self.blurred(text, command):
                paths += map(Path.resolve, self._came_from(wide))
                opened += [""] if self._hides(wide) else []
            opened.append("" if folder is None else f"{str(folder).rstrip('/')}/{'' if start.endswith('/') else os.path.basename(start)}")
            return
        path = self.context.resolve(text, command.scope)
        if path is None:
            return
        named = self.at(text, command)
        opened += [""] if self._hides(named) else []
        found, here = [path], Path("/") if text.startswith(("/", "~")) else self.context.cwd(command.scope)
        root = next(p for p in (here, *here.parents) if p == path or p in path.parents)
        if re.search(r"[*?\[]", str(path)[len(str(root)):]):  # quotes are gone here, so it may also be the very name
            found = [root / name for name in self.patterns.below(str(path)[len(str(root)):].lstrip("/"), root)]
        there = any(map(os.path.lexists, found))  # without it, the name is one the line made, perhaps by that move; with it, a folder may have gone inside
        lost = [one for one in self.astray if not there or one.is_dir()] if is_recursive(command.argv[1:]) else ()
        paths += [_itself(item, text) for item in [*found, *self._came_from(named), *lost]]

    def blurred(self, text, command):
        """The path of a word with `ANY` for each part that only the shell knows; None when nothing is known of where it is."""
        wide = UNSEEN.sub(resource_patterns.ANY, text)
        return None if OPEN.search(wide) or wide.split("/")[0] == resource_patterns.ANY else self.at(wide, command)

    def note_open_moves(self, sources, texts, command, hidden):
        """The same as `note_moves` for targets such as `old-$(date +%F)`."""
        texts = [text for text in texts if OPEN.search(text) and not FRESH.match(text)]
        places = [self.blurred(text, command) for text in texts]
        self.note_moves(sources, list(filter(None, places)), hidden)
        if None in places:
            self.astray |= {old for source in map(Path, sources) for old in (source, *self._came_from(source)) if os.path.lexists(old)}

    def note_moves(self, sources, targets, hidden):
        """Remember every place where an `mv` may have put something; none is forgotten, because a later step may not do what it says.
        `hidden` is whether it moves something that only the shell knows."""
        found = set()
        self.hiding |= {Path(target) for target in targets} if hidden else set()
        for source, target in itertools.product(map(Path, sources), map(Path, targets)):
            for place in (target, target / source.name):
                found.add((place, source))
                for new, old in self.moved:
                    if source in (new, *new.parents):
                        found.add((place / new.relative_to(source), old))
                    elif new in source.parents:
                        found.add((place, old / source.relative_to(new)))
        self.moved |= {(new, old) for new, old in found if new != old and os.path.lexists(old)}
        if len(self.moved) > MAX_PATHS:  # no longer told apart: each removal is checked as if it meant all of them
            self.moved = {(Path("/"), old) for _, old in self.moved}

    def at(self, text, command):
        """The path of a word, where `dir/*` stays that."""
        name = os.path.basename(text)
        path = self.context.resolve(os.path.dirname(text) or ("/" if text.startswith("/") else "."), command.scope) if GLOB_ALL.fullmatch(name) else None
        return path / name if path else self.context.resolve(text, command.scope)

    def moved_like(self, path):
        """The places of moved things, and the folders around them, that a pattern means; of what is inside one, its place before."""
        around = [one for new, _ in self.moved for one in (new, *new.parents) if len(one.parts) == len(path.parts) and "" in self.patterns.rests(one, path)]
        return list(dict.fromkeys([*around, *self._came_from(path)]))

    def _hides(self, path):
        return any(self.patterns.rests(one, path) for one in self.hiding)

    def _came_from(self, path):
        """What a removal of `path` means besides what is there now: things this line moved there, by their place before it."""
        return [one for one in dict.fromkeys(one for new, old in self.moved for one in self.patterns.moved(new, path, old)) if os.path.lexists(one)]

    def _fed(self, command):
        """([paths], [words]) that a pipe hands to xargs, or None when only running it would tell."""
        source = command.source
        while source is not None and shell_commands.program(source) in FILTERS and len(_plain(source)) <= 1:
            source = source.source
        if source is not None and shell_commands.program(source) == "find":
            found = self.find(source)
            return None if found is None else tuple(map(list, zip(*found))) or ([], [])
        return ([], command.stdin.split()) if command.stdin else None

    def find(self, command):
        """[(path, the word `find` makes of it)] of what it selects, asked from find itself with nothing but its tests; None when that cannot be known."""
        starts, tests = [], []
        args, acted = command.argv[1:], False
        while args and args[0] in ("-L", "-H", "-P"):
            tests_first, args = args[0], args[1:]
            starts.append(tests_first)
        while args and not args[0].startswith(("-", "(", "!")):
            starts.append(args.pop(0))
        while args:
            word = args.pop(0)
            if word in FIND_RUNS:
                end = next((i for i, a in enumerate(args) if a in (";", "+")), len(args))
                args = args[end + 1:]
            elif word in FIND_VALUED and args:
                tests += [word, *self.meanings(args.pop(0), command)[:1]]
                continue
            elif word in FIND_PLAIN:
                tests.append(word)
                continue
            elif word not in ("-delete", "-print", "-print0"):
                return None
            tests.append("-print0")
            acted = True
        flags = [s for s in starts if s in ("-L", "-H", "-P")]
        spelled = any(map(SPELLED.fullmatch, tests))
        places = self._starts([s for s in starts if s not in flags] or ["."], command, spelled)
        if places is None or any(OPEN.search(test) for test in tests):
            return None
        tests += [] if acted else ["-print0"]
        found = self._ask(flags, places, tests, self.context.cwd(command.scope))
        if found is None:
            return None
        if self.moved:  # what went into a folder that is selected, as that folder is by then
            variants = [found] if not {"-empty", *TIMED} & set(tests) else [self._ask(flags, places, one, self.context.cwd(command.scope)) for one in self._variants(tests, TIMED, holds=True)]
            if not variants or None in variants:
                return None
            found = found + [(old, name) for path, name in dict.fromkeys(itertools.chain(*variants)) for old in self._came_from(path)]
        # a folder that went to a place only the shell knows may be anywhere, under any name: each `find` may mean it, whatever its tests say
        return found + self._renamed([s for s in starts if s not in flags] or ["."], tests, command) + [(old, str(old)) for old in self.astray if old.is_dir()]

    def _renamed(self, raws, tests, command):
        """What this line moved below these places and a `-name` means only by its new name, or by that of a folder around it which the line makes: `find` is
        asked about its old place, each such test answered here."""
        named = any(test in ("-name", "-iname") for test in tests[:-1])
        places = [self.context.resolve(text, command.scope) for raw in raws for text in self.words(raw, command)] if named else []
        below = lambda path: any(place and "" in self.patterns.rests(path, place) for place in places)
        found = []
        for new, old in self.moved:
            made = [one for one in new.parents if not os.path.lexists(one) and below(one)]
            if below(new) and self._selects(old, self._variants(tests, {"-ctime", "-cmin", "-inum", "-fstype"}, new.name)) \
                    or any(self._selects("/", self._variants(tests, TIMED | OWNED, one.name, holds=True)) for one in made):
                found.append((old, str(new)))
        return found

    def _selects(self, place, variants):
        return not variants or any(met or met is None for met in (self._ask([], [str(place)], ["-maxdepth", "0", *one], None) for one in variants))

    @staticmethod
    def _variants(tests, unclear, name=None, holds=False):
        """These tests in each way in which they may be answered: one of `unclear` by a yes or a no, because behind a `!` a yes is no safer than a no; a `-name` for
        the name given; `-empty` by a no for a folder that `holds` something. Nothing when these are too many."""
        left, answered = list(tests), []
        while left:
            test = left.pop(0)
            value = [left.pop(0)] if test in FIND_VALUED and left else []
            if test in ("-name", "-iname") and name is not None:
                answers = resource_patterns.answers(name, value[0], test == "-iname") if value else {False}
            else:
                answers = {True, False} if test in unclear else {False} if holds and test == "-empty" else ()
            answered.append([["-true" if answer else "-false"] for answer in answers] or [[test, *value]])
        if sum(len(one) > 1 for one in answered) > MAX_UNCLEAR:
            return []
        return [[word for words in one for word in words] for one in itertools.product(*answered)]

    def _starts(self, raws, command, spelled):
        """The existing places a `find` starts at, spelled as it gets them: `-path` and its like compare that spelling. None when unknown.
        Things this line moved there are looked at where they were, unless a test asks for the depth or the spelling (`spelled`)."""
        here, found = self.context.cwd(command.scope), []
        for text in [text for raw in raws for text in self.words(raw, command)]:
            text = str(Path.home()) + text[1:] if text == "~" or text.startswith("~/") else text
            if OPEN.search(text) or here is None and not text.startswith("/"):
                return None
            place = self.context.resolve(text, command.scope)
            moved = self._came_from(self.at(text, command)) if place else []
            if place and self._hides(place) or moved and spelled:
                return None
            found += map(str, moved)
            names = [text, *(self.patterns.below(text, here or "/") if re.search(r"[*?\[]", text) else ())]
            found += [name for name in names if os.path.lexists(os.path.join(here or "/", name))]
        return None if len(found) > MAX_MEANINGS else list(dict.fromkeys(found))

    @staticmethod
    def _ask(flags, places, tests, here):
        names, until = [], time.monotonic() + FIND_SECONDS
        for place in places:
            base = _itself(Path(os.path.join(here or "/", place)), place)
            try:
                done = subprocess.run(["find", *flags, place, *tests], stdin=subprocess.DEVNULL, capture_output=True, cwd=here or "/",
                                      timeout=max(0.01, until - time.monotonic()), check=False)
            except (OSError, subprocess.TimeoutExpired):
                return None
            if done.returncode:
                return None  # a part could not be read, so the list may be short
            names += [(base / name[len(place):].lstrip("/"), name) for name in map(os.fsdecode, done.stdout.split(b"\0")) if name]
            if len(names) > MAX_PATHS:
                return None
        return names


def _passable(text, start):
    """Whether each folder that `..` leaves again is there: `cd missing/../src` fails."""
    left = [text[:match.start()] for match in BACK.finditer(text)]
    return all(set(name.split("/")) <= {"", ".", ".."} or os.path.isdir(os.path.join(start, name)) for name in left)


def _itself(path, text):
    """The real path of what `text` names; a link is named itself, not what it points to."""
    return path.parent.resolve() / path.name if path.is_symlink() and not text.endswith("/") else path.resolve()


def _plain(command):
    return [arg for arg in command.argv[1:] if not arg.startswith("-")]


def _fixed(word, moves, matches):
    """What a word of a command `find` runs names besides the matches themselves: nothing, the word with each match in it, or an open word
    when it is worked out from a match in a way only the shell follows, or decides where the next step works."""
    if not HANDED.search(word):
        return [word]
    if HANDED.fullmatch(word) and not moves:
        return []
    if moves or matches is None or HANDED.sub("", word) != word.replace("{}", "") or "$(" in word or "`" in word:
        return ["$unknown"]
    return [word.replace("{}", match) for match in matches]


def carried(command):
    """[(text of a command a `find` runs, whether it runs in the directory of each match)]."""
    args, found = command.argv[1:], []
    for index, word in enumerate(args):
        if word in FIND_RUNS:
            end = next((i for i, a in enumerate(args[index + 1:], index + 1) if a in (";", "+")), len(args))
            found.append((shlex.join(args[index + 1:end]), word in ("-execdir", "-okdir")))
    return found


def fixed(text, scope, matches=None):
    """The commands of such a text without the words that only name what the `find` selects (`matches` as it hands them over, None when unknown). Whether one ever
    runs depends on the matches, so the success of the `find` proves nothing about it."""
    found = []
    for inner in shell_commands.parse(text, scope):
        if shell_commands.program(inner) == "mv" and any(map(HANDED.search, inner.argv)):  # one step for each match
            for match in ["$unknown"] if matches is None else matches:
                found.append(dataclasses.replace(inner, argv=[HANDED.sub(lambda _: match, word) for word in inner.argv], link=""))
            continue
        moves = shell_commands.program(inner) in ("cd", "pushd")
        kept = [new for word in inner.argv for new in _fixed(word, moves, matches)]
        if len(kept) > 1 or moves or inner.assigns:
            inner.argv, inner.link = kept, ""
            found.append(inner)
    return found


def found_removal(command):
    """(whether a `find` removes what it selects, whether with everything below it)."""
    args = command.argv[1:]
    for index, word in enumerate(args):
        if word == "-delete":
            return True, False
        if word in FIND_RUNS:
            end = next((i for i, a in enumerate(args[index + 1:], index + 1) if a in (";", "+")), len(args))
            words = [w.rsplit("/", 1)[-1] for w in args[index + 1:end]]
            inner = shell_commands.parse(shlex.join(args[index + 1:end]))
            # a word such as `{}.bak` names something else (`fixed`)
            remover = next((c for c in inner if shell_commands.program(c) in REMOVERS and any(w == "{}" or OPEN.search(w) for w in c.argv[1:])), None)
            if remover:
                return True, is_recursive(remover.argv[1:])
            if words[:2] == ["git", "worktree"] and "remove" in words:
                return True, True
    return False, False
