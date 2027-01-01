"""Which existing paths the operand of a removal means, as far as the command line itself says.

Variables, `for` loops, `cd`, pipes into xargs and the tests of `find` are followed. What stays open is returned as open, never
guessed: the caller decides what an unnamed target is worth."""
import glob
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

import command_risk
import shell_commands

FRESH = re.compile(r"(?:\$\(|`)\s*mktemp\b[^;|&`()]*(?:\)|`)")  # a directory that did not exist before this command
TOPLEVEL = re.compile(r"\$\(\s*git\s+rev-parse\s+--show-toplevel\s*(?:2>\s*/dev/null\s*)?\)")
REQUIRED = re.compile(r"\$\{(\w+):?\?[^}]*\}")
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|([A-Za-z_]\w*))")
OPEN = re.compile(r"[$`]")
REMOVERS = {"rm", "shred", "unlink"}
FILTERS = {"grep", "egrep", "fgrep", "rg", "head", "tail", "sort", "uniq"}  # pass on a part of what they read
DECLARATIONS = {"", "export", "local", "readonly", "declare", "typeset"}
FIND_VALUED = {"-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex", "-regextype", "-type", "-xtype", "-maxdepth", "-mindepth",
               "-mtime", "-mmin", "-ctime", "-cmin", "-atime", "-amin", "-size", "-newer", "-newermt", "-user", "-group", "-perm", "-links", "-inum",
               "-samefile", "-uid", "-gid", "-fstype", "-lname", "-ilname"}
FIND_PLAIN = {"-not", "!", "-o", "-or", "-a", "-and", "(", ")", ",", "-empty", "-prune", "-depth", "-xdev", "-mount", "-true", "-false", "-follow",
              "-L", "-H", "-P", "-readable", "-writable", "-executable", "-noleaf", "-nouser", "-nogroup"}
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
    def __init__(self, commands, context):
        self.context, self.loops, self.blind, self.later = context, {(): {}}, {}, {}
        self.given, self.exported = {}, {name: {()} for name in os.environ}  # {variable: the shells that set or export it}
        for command in commands:
            name, pairs = shell_commands.program(command), dict(command.assigns)
            if name in DECLARATIONS:
                pairs |= dict(m.groups() for m in map(shell_commands.ASSIGNMENT.match, command.argv[1:]) if m)
                self.later |= {key: value for key, value in pairs.items() if key not in self.later}

    def note(self, command):
        """Follow a loop head or a directory change that the context could not resolve."""
        name, loops = shell_commands.program(command), self._loops(command.scope)
        scope = self.context.shell(command.scope)
        if name in DECLARATIONS:  # the newer value counts
            for given in (*command.assigns, *(word.partition("=")[0] for word in command.argv[1:] if "=" in word)):
                loops.pop(given, None)
                self.given.setdefault(given, set()).add(scope)
        if name == "export" or name in ("declare", "typeset") and "-x" in command.argv:
            for word in command.argv[1:]:
                self.exported.setdefault(word.partition("=")[0], set()).add(scope)
        if name == "unset":
            for word in command.argv[1:]:
                self.given[word] = set()
                self.context.variables.pop(word, None)
                loops.pop(word, None)
        if name == "for" and command.argv[2:3] == ["in"]:
            self.given.setdefault(command.argv[1], set()).add(scope)
            loops[command.argv[1]] = command.argv[3:]
            self.context.variables.pop(command.argv[1], None)
        elif name in ("cd", "pushd") and self.context.cwd(command.scope) is None:
            target = next((a for a in command.argv[1:] if not a.startswith("-")), "")
            text = (self.meanings(target, command) or [""])[0]
            if text.startswith("/") and not OPEN.search(text):
                self.context.cwds[scope] = Path(os.path.normpath(text))
            else:
                self.blind[scope] = text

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
        known = {**os.environ, **self.later, **self.context.variables, "PWD": str(here) if here else "$PWD"}
        for _ in range(3):
            texts = [self.context._expand(text, known) for text in texts]
        top = command_risk.repository(self.context.cwd(command.scope) or self.context.start)
        return [TOPLEVEL.sub(lambda _: str(top), text) if top else text for text in texts]

    def _without_unset(self, text, scope):
        """[the word as it is when the variables this shell may not have are empty], so `cache/$t` is also read as `cache/`."""
        names, scope, new = {a or b for a, b in VARIABLE.findall(text)} & ({*self.given} | {*self.later}), self.context.shell(scope), False
        while names:
            names -= {name for name in names if scope in self.given.get(name, ())}
            if not scope:
                break
            if str(scope[-1]).startswith(shell_commands.NEW_SHELL):
                names, new = {name for name in names if not any(scope[:len(at)] == at for at in self.exported.get(name, ()))}, True
                break
            scope = scope[:-1]
        short = VARIABLE.sub(lambda m: "" if (m[1] or m[2]) in names else m[0], text)
        # in a function the variable is set by the time it is called, so a word that would start at the root is not meant
        return [short] if short not in ("", text) and (new or not short.startswith("/")) else []

    def _directory(self, scope):
        while scope not in self.blind and scope:
            scope = scope[:-1]
        return self.blind.get(scope, "")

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
            for text in [text for one in raws_now for word in braces(one) for text in self.meanings(word, command)]:
                self._place(text, command, paths, opened)
        return paths, opened

    def _place(self, text, command, paths, opened):
        if self.context.cwd(command.scope) is None and not text.startswith(("/", "~")):
            text = f"{self._directory(command.scope) or '$unknown'}/{text}"
        fresh = FRESH.match(text)
        if fresh and ".." not in text[fresh.end():].split("/"):
            return
        if OPEN.search(text):
            if os.path.basename(text) in MADE_AGAIN and OPEN.split(text)[0] == "":
                opened.append("*/" + os.path.basename(text))
                return
            start = OPEN.split(text)[0]
            folder = self.context.resolve(start if start.endswith("/") else os.path.dirname(start) or ".", command.scope) if start else None
            opened.append("" if folder is None else f"{str(folder).rstrip('/')}/{'' if start.endswith('/') else os.path.basename(start)}")
            return
        path = self.context.resolve(text, command.scope)
        if path is None:
            return
        found = [path]
        if re.search(r"[*?\[]", str(path)):  # quotes are gone here, so it may also be the very name
            here = Path("/") if text.startswith(("/", "~")) else self.context.cwd(command.scope)
            root = next(p for p in (here, *here.parents) if p == path or p in path.parents)
            found = [root / name for name in _matches(str(path)[len(str(root)):].lstrip("/"), root)]
        paths += [_itself(item, text) for item in found]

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
        places = self._starts([s for s in starts if s not in flags] or ["."], command)
        if places is None or any(OPEN.search(test) for test in tests):
            return None
        return self._ask(flags, places, [*tests, *([] if acted else ["-print0"])], self.context.cwd(command.scope))

    def _starts(self, raws, command):
        """The existing places a `find` starts at, spelled as it gets them: `-path` and its like compare that spelling. None when unknown."""
        here, found = self.context.cwd(command.scope), []
        for text in [text for raw in raws for word in braces(raw) for text in self.meanings(word, command)]:
            text = str(Path.home()) + text[1:] if text == "~" or text.startswith("~/") else text
            if OPEN.search(text) or here is None and not text.startswith("/"):
                return None
            names = [text, *(_matches(text, here or "/") if re.search(r"[*?\[]", text) else ())]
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


def _matches(text, root):
    """What a pattern means below `root`. Quotes are gone here, so the part that exists as it is, such as `app/[id]`, is also read as that name."""
    ends = [at for at in range(1, len(text) + 1) if text[at:at + 1] in ("", "/") and os.path.lexists(os.path.join(root, text[:at]))]
    literal = text[:max(ends, default=0)]
    return [name for pattern in {text, glob.escape(literal) + text[len(literal):]}
            for _, name in zip(range(MAX_PATHS), glob.iglob(pattern, root_dir=root))]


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
