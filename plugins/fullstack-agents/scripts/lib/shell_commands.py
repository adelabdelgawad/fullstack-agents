"""Split a Bash command line into the simple commands it runs. Quoted text and heredoc bodies stay data."""
import itertools
import os
import re
import shlex
from dataclasses import dataclass, field

SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
FUNCTION = "()"  # takes the place of a function's name in front of its body
KEYWORDS = {FUNCTION, "do", "then", "else", "elif", "if", "while", "until", "!", "{", "}", "time", "fi", "done"}
# Wrappers that run the rest of their arguments, with the options that take a separate value.
WRAPPERS = {name: set(valued.split()) for name, valued in {
    "sudo": "-u -g -h -p -C -D -R -T -U -r -t --user --group --host --prompt --close-from --chdir --chroot --command-timeout --other-user --role --type",
    "doas": "-u -C", "prlimit": "-p --pid", "setarch": "", "env": "", "nohup": "", "command": "", "builtin": "", "busybox": "", "coproc": "", "setsid": "", "exec": "-a",
    "nice": "-n --adjustment", "ionice": "-c -n --class --classdata", "chrt": "-T -P -D --sched-runtime --sched-period --sched-deadline", "taskset": "",
    "stdbuf": "-i -o -e --input --output --error", "time": "-f -o --format --output", "timeout": "-s -k --signal --kill-after",
    "flock": "-w --wait --timeout -E --conflict-exit-code", "strace": "-o -e -s -a -u -E -P -S -O -I -X -b -U --output --trace --string-limit --user --env",
    "xargs": "-I -n -P -L -d -a -s -E --max-args --max-procs --max-lines --max-chars --delimiter --arg-file --process-slot-var"}.items()}
OWN_WORD = {"timeout", "flock", "chrt", "taskset", "setarch"}  # they take one word of their own before the command: a time, a file, a priority
ENV_VALUED = re.compile(r"-[i0v]*([uCSa])(.*)|--([cusa])[a-z0-9-]*(?:=(.*))?", re.DOTALL)  # a long option may be shortened: `--chd`
LIVE = re.compile(r"\$\{?([A-Za-z_]\w*)")
ESCAPED = re.compile(r"\\([$`\\])|(\$\{?[A-Za-z_])")  # in a here-document: what stays as it is, and a variable
PWD = re.compile(r"\$(?:PWD\b|\{PWD\})")
OLDPWD = re.compile(r"(\$\{?)OLDPWD\b")
TILDE = re.compile(r"~([+-]|[A-Za-z_][\w.-]*)(?=[/\s;|&()<>]|$)")  # the folder here, the one before, or the home of a user; `~` alone is left to the reader
ASSIGNMENT = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.DOTALL)
ADDED = re.compile(r"([A-Za-z_]\w*)\+=")  # `x+=y`, which is read as `x=${x}y`
HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([^\s;|&<>()'\"]+))")
REDIRECT = re.compile(r"(?:\d*|&)(?:[<>]&(?:\d+|-)(?=[\s;|&)]|$)|>>|>\||>&|<>|>|<)")
QUOTED, UNQUOTED = "\x01", "\x02"  # around what was quoted, in the marked spelling of a word
MARKS = re.compile(f"[{QUOTED}{UNQUOTED}]")
WORD = re.compile(rf"(?:{QUOTED}[^{UNQUOTED}]*{UNQUOTED}?|\$\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)|`[^`]*`|\S)+")  # a substitution or a quoted part is one word, whatever blanks it holds
CONTROL = {FUNCTION, "if", "then", "else", "elif", "while", "until", "do", "for", "case", "select", "function", "{"}
OPENERS, CLOSERS = {"{", "if", "while", "until", "for", "case", "select"}, {"}", "fi", "done", "esac"}
NAMING = {"for", "case", "select"}
NO_ARGUMENTS, NAME = re.compile(r"\([ \t]*\)\s*"), re.compile(r"[\w.:-]+")
CASE = re.compile(r"case\s+(?:\"[^\"]*\"|'[^']*'|[^\s;])+\s+in(?=\s)|esac(?![\w-])")
ENDS = {"exit", "return", "exec", "break", "continue"}
REPORTS = {"cd", "mkdir", "export", "echo", "set"}  # these say so when they fail
JOINS = {"&&", "||", "|", "|&"}  # what `&` sends to the background reaches back over these
OPERATORS = ("&&", "||", ";;", "|&", ";", "|", "&", "\n")
MAX_DEPTH = 6
DECLARING = {"export", "local", "readonly", "declare", "typeset", *KEYWORDS}
SAME_SHELL = "eval"  # starts the scope id of text that runs in the shell around it
CALL = f"{SAME_SHELL}{FUNCTION}"  # the same for the body of a function
OUTER = "fsa_outer_"  # in front of a variable that the shell around a text filled in, when the text has one of that name itself
NEW_SHELL = "sh"  # the same for a shell that gets only what was exported
MAX_CALLS = 200  # of functions in one command line


@dataclass
class Command:
    argv: list
    assigns: dict = field(default_factory=dict)
    scope: tuple = ()     # one id per enclosing subshell: a `cd` inside it does not leak out
    stdin: str = ""       # heredoc, here-string or what a piped echo, printf or cat feeds it
    redirects: list = field(default_factory=list)  # files an output redirect writes
    live_pwd: set = field(default_factory=set)  # words where the shell expands $PWD or ${OLDPWD} (not quoted literally)
    loose: dict = field(default_factory=dict)  # {word with a `$` outside quotes, which the shell splits at its blanks: its marked spellings}
    live: dict = field(default_factory=dict)  # {word, here-document or what a pipe feeds it: where the variables start that this shell fills in}
    outer: set = field(default_factory=set)  # the variables of the text it runs that it fills in itself
    child: str = ""       # the scope id of the shell it starts that gets only what was exported
    source: "Command" = field(default=None, repr=False)  # what a pipe feeds it from
    link: str = ""        # "ran": it certainly ran; "chain": success of the whole line means that it succeeded; both or neither
    before: str = ""      # the operator in front of it
    lead: tuple = ()      # the keywords in front of it, such as `then` or `{`
    fed: bool = False     # run by xargs, which may find nothing to run it for
    body: tuple = ()      # (text, id) of the function of this line it calls


class Functions:
    """The functions a command line defines. A body is read where it is called; one that nothing calls is read where it stands, as a shell of its own."""

    def __init__(self, met=()):
        self.bodies, self.count, self.calls, self.active = {}, 0, 0, []
        self.called, self.kept = {*met}, set()  # bodies that were read at a call, and those that one call could not read
        self.met = {*met}  # those that were read because a variable names them

    def begin(self, command, depth):
        """The text to read for a call, '' when it is read already or goes too deep."""
        text, body = command.body or ("", "")
        if not text or body in self.active:
            return ""
        self.calls += 1
        if depth == MAX_DEPTH or self.calls > MAX_CALLS:
            self.kept.add(body)
            return ""
        self.called.add(body)
        self.active.append(body)
        return text

    def named(self, name, command):
        """The commands of the function that a word names which was no name when the line was read, as `command` calls it."""
        text, body = self.bodies.get(name) or ("", "")
        own = f"{CALL}{body}:"
        if not text or any(str(one).startswith(own) for one in command.scope):
            return []
        if self.calls >= MAX_CALLS:
            self.kept.add(body)
            return []
        self.calls += 1
        self.met.add(body)
        found = parse(text, (*command.scope, f"{own}{self.calls}"), 1, self)
        for inner in found:
            inner.link = within(command, inner)
        return found

    def left(self, commands):
        """The commands without the bodies that were read where they are called. What begins a group, a call or a subshell says what it hangs on
        (`cd x && f`), so the step behind a definition that stood there takes its place."""
        gone, kept, scope, place = self.called - self.kept, [], None, None
        for command in commands if gone else ():
            at = next((index for index, one in enumerate(command.scope) if one in gone), None)
            around = command.scope[:at]
            if at is None:
                if place and command.scope[:len(place[0])] == place[0]:
                    command.before = place[1]
                kept.append(command)
                place = None
            elif scope is None or scope[:at] != around:
                place = (around, command.before)
            scope = command.scope
        return kept if gone else commands


class _Parser:
    def __init__(self, text, scope, depth, functions):
        self.functions, self.bodies = functions, []  # for each function that is open here: [name, start, open braces, whether `(` begins it, scope around]
        self.text, self.depth = text.replace("\\\n", ""), depth
        self.scope, self.base, self.pos, self.count = scope, scope, 0, 0
        self.commands, self.words, self.stdin = [], [], ""
        self.redirects = []
        self.live_pwd, self.has_pwd = set(), False
        self.loose, self.is_loose, self.in_quotes = set(), False, False
        self.live, self.filled = {}, []  # as in Command, and those of the word that is read now
        self.marked, self.spellings = "", {}
        self.word, self.pending, self.skip_word, self.here_string = None, [], "", False
        self.producer, self.pipes = None, []
        self.between, self.steps = "", []  # the last operator, and (command, operator before, operator after, whether a plain step, muted)
        self.silent, self.joined = False, False
        self.cases = []  # for each open `case`: [the number of scopes around it, whether a pattern comes next]

    def run(self):
        while self.pos < len(self.text):
            self._step()
        self._end_command("")
        for producer, consumer in self.pipes:
            consumer.source = producer
            name = program(producer)
            fed = " ".join(producer.argv[1:]) if name in ("echo", "printf") else producer.stdin if name == "cat" else ""
            if fed and not consumer.stdin:
                consumer.stdin, consumer.live[fed] = fed, producer.live.get(fed) or _places(producer)
        self._link()
        self._own_shells()
        return self.commands

    def _own_shells(self):
        """Give each part of a pipeline and each list that runs behind `&` a shell of its own, so a `cd` or an assignment ends with it. Of
        `{ ...; } | x` and `done | x` that is everything since the group began."""
        begun, begins, scopes = [], [], [step[0].scope for step in self.steps]
        for index, (command, before, after, plain, _) in enumerate(self.steps):
            begun += [index] * sum(word in OPENERS for word in command.lead)
            group = bool(begun) and bool({*command.lead} & CLOSERS)
            begins.append(begun.pop() if group else index)
            if after in ("|", "|&") or self.steps[begins[index]][1] in ("|", "|&") and (plain or group):
                self._own_shell(begins[index], index, scopes[begins[index]])
            last = index + 1 == len(self.steps)
            behind = self.between if last else self.steps[index + 1][1]
            if "&" in (after, behind):  # `(...) &` ends with a parenthesis, so only what follows shows it
                around = scopes[index] if after == "&" else shared(scopes[index], self.base if last else scopes[index + 1])
                for inner in self._own_shell(self._list_start(index, begins, scopes, len(around)), index, around):
                    inner.link = ""  # nobody waits for its result

    def _own_shell(self, first, last, around):
        start, end = (next(i for i, c in enumerate(self.commands) if c is self.steps[at][0]) for at in (first, last))
        for inner in self.commands[start:end + 1]:
            inner.scope = (*inner.scope[:len(around)], f"own{first}-{last}", *inner.scope[len(around):])
        return self.commands[start:end + 1]

    def _list_start(self, index, begins, scopes, depth):
        """The step that begins the list `a && b || c` which ends at `index`; `depth` is that of the shell around the list."""
        at = index
        while True:
            at = begins[at]
            while at and len(scopes[at]) > depth and scopes[at - 1][:depth + 1] == scopes[at][:depth + 1]:
                at -= 1  # to the start of the parenthesis
            leads = [word for step in self.steps[at:index + 1] for word in step[0].lead]
            inside = sum(word in OPENERS for word in leads) > sum(word in CLOSERS for word in leads)
            if not at or inside or self.steps[at][1] not in JOINS or len(scopes[at - 1]) < depth:
                return at
            at -= 1

    def _link(self):
        """What is known about whether each step of this list ran and succeeded. Whatever is not certain stays open."""
        steps, sure, reached = self.steps, "ran", True
        ends, either = any(program(step[0]) in ENDS or FUNCTION in step[0].lead for step in steps), any(step[1] == "||" for step in steps)
        for index, (command, before, after, plain, muted) in enumerate(steps):
            if not plain or program(steps[index - 1][0]) in ENDS and index:
                sure = ""  # from here on the order is not simply one after the other
            if before in ("&&", "||", "|", "|&"):
                reached = before == "&&" and reached and program(steps[index - 1][0]) in REPORTS
            else:
                reached = True
            heard = after not in ("|", "|&")  # whatever reads it may keep a failure to itself
            if sure and reached and command.scope == self.base and after != "&":
                command.link = "ran" if heard and not muted else "ran muted"
        for command, before, after, plain, _ in reversed(steps):
            if ends or not plain or before == "||" or after == "&" or either and command.scope != self.base:
                break
            command.link = f"{command.link} chain".strip()
            if before != "&&":
                break
        for command, *_ in steps:
            command.link = "" if command.fed else command.link

    def _step(self):
        if self.text[self.pos] == "~":
            self._tilde()
        text, char = self.text, self.text[self.pos]
        if char in "'\"\\`$":
            self._quoted(char)
        elif char == "#" and self.word is None:
            end = text.find("\n", self.pos)
            self.pos = len(text) if end < 0 else end
        elif char in " \t\r":
            self._end_word()
            self.pos += 1
        elif char in "()":
            self._paren(char)
        elif text.startswith("<<<", self.pos):
            self._end_word()
            self.here_string, self.pos = True, self.pos + 3
        elif char in "<>&0123456789" and self._redirect():
            pass
        else:
            self._operator_or_char(char)

    def _tilde(self):
        """Write the folder that `~+`, `~-` or `~user` names in its place, when the shell reads it so: at the start of a word or of a value."""
        match = TILDE.match(self.text, self.pos)
        if not match or not (self.word is None or ASSIGNMENT.fullmatch(self.marked) and self.word.endswith("=")):
            return
        home = os.path.expanduser(match[0])
        folder = {"+": '"${PWD}"', "-": '"${OLDPWD}"'}.get(match[1]) or (shlex.quote(home) if home != match[0] else match[0])
        self.text = self.text[:self.pos] + folder + self.text[match.end():]

    def _define(self, name, start):
        """A function begins: what is in front of its name stays a step of its own."""
        front = list(itertools.takewhile(lambda word: word in KEYWORDS, self.words))
        self.word, self.marked, self.words, self.pos = None, "", front, start
        if front:
            self._end_command("")
        self.functions.count += 1
        self.bodies.append([name, start, 0, False, self.scope])
        self.scope, self.words = (*self.scope, f"{FUNCTION}{self.functions.count}"), [FUNCTION]

    def _close(self):
        """The innermost function ends here."""
        name, start, _, bare, scope = self.bodies.pop()
        text = self.text[start:self.pos]
        self.functions.bodies[name] = (text if bare else text[text.find("{") + 1:max(text.rfind("}"), 0)], self.scope[len(scope)])
        self.scope = scope

    def _braces(self, lead):
        for word in lead:
            if self.bodies:
                self.bodies[-1][2] += (word in OPENERS) - (word in CLOSERS)
                if word in CLOSERS and self.bodies[-1][2] <= 0 and not self.bodies[-1][3]:  # `f() (` ends with its parenthesis
                    self._close()

    def _cases(self, lead):
        for word in lead:
            if word == "case":
                self.cases.append([len(self.scope), True])
            elif word == "esac" and self.cases:
                self.cases.pop()

    def _operator_or_char(self, char):
        operator = next((op for op in OPERATORS if self.text.startswith(op, self.pos)), None)
        if operator is None or operator == "|" and self._in_pattern():
            self._add(char)
            self.pos += 1
            return
        if operator == "\n":
            self._end_word()
            if self.words == [FUNCTION]:  # its body may begin on a later line
                self.pos += 1
                return
        self._end_command(operator)
        self.pos += len(operator)
        if operator == ";;" and self.cases and self.cases[-1][0] == len(self.scope):
            self.cases[-1][1] = True
        if operator == "\n" and self.pending:
            self._heredoc_bodies()

    def _redirect(self):
        heredoc = HEREDOC.match(self.text, self.pos)
        if heredoc:
            self._end_word()
            owner = {"strip": bool(heredoc[1]), "end": heredoc[2] or heredoc[3] or heredoc[4], "command": None,
                     "live": bool(heredoc[4]) and "\\" not in heredoc[0]}
            self.pending.append(owner)
            self.pos = heredoc.end()
            return True
        if self.text[self.pos].isdigit() and self.word is not None:
            return False
        match = REDIRECT.match(self.text, self.pos)
        if not match or match.end() == self.pos:
            return False
        self._end_word()
        self.skip_word = "" if re.search(r"[<>]&(?:\d+|-)$", match[0]) else match[0]
        self.silent = self.silent or match[0].startswith(("2>", "&>", ">&")) and match[0] != "2>&1"
        self.joined = self.joined or match[0] == "2>&1"
        self.pos = match.end()
        return True

    def _heredoc_bodies(self):
        for owner in self.pending:
            lines = []
            while self.pos < len(self.text):
                end = self.text.find("\n", self.pos)
                end = len(self.text) if end < 0 else end
                line, self.pos = self.text[self.pos:end], end + 1
                if (line.lstrip("\t") if owner["strip"] else line) == owner["end"]:
                    break
                lines.append(line)
            if owner["command"]:
                text, places = _filled("\n".join(lines)) if owner["live"] else ("\n".join(lines), [])
                owner["command"].stdin, owner["command"].live[text] = text, places
        self.pending = []

    def _in_pattern(self):
        """Whether a pattern of `case` stands here, whose parentheses and `|` are its own."""
        words = [*self.words, *([] if self.word is None else [self.word])]
        if self._next_pattern():
            return words[:1] != ["esac"] or QUOTED in (self.spellings["esac"][0] if self.words else self.marked)
        at = len(list(itertools.takewhile(lambda word: word in KEYWORDS, words)))
        return words[at:at + 1] == ["case"] and words[at + 2:at + 3] == ["in"]

    def _next_pattern(self):
        return bool(self.cases) and self.cases[-1] == [len(self.scope), True]

    def _pattern(self, char):
        if char == "(":
            end = self.pos if self.word is None else _closing_paren(self.text, self.pos)  # `(x)`, or a part of it such as `@(a|b)`
            self._add(self.text[self.pos:end + 1]) if self.word is not None else None
            self.pos = end + 1
            return
        self._end_word()
        if self._next_pattern():  # else `case x in` is in front of it
            self.words = []
        self._end_command("")
        self.cases[-1][1] = False
        self.pos += 1

    def _paren(self, char):
        if self._in_pattern():
            self._pattern(char)
            return
        none, words = NO_ARGUMENTS.match(self.text, self.pos), [*self.words, *([] if self.word is None else [self.word])]
        name = words[len(list(itertools.takewhile(lambda word: word in KEYWORDS, words))):]
        if none and words == [FUNCTION]:  # `function f ()`
            self.pos = none.end()
            return
        if none and NAME.fullmatch(name[-1] if name else "") and name[:-1] in ([], ["function"]):
            self._define(name[-1], none.end())
            return
        if char == "(" and words == [FUNCTION]:
            self.bodies[-1][3] = True
        self._end_command("")
        if char == "(":
            self.count += 1
            self.scope += (self.count,)
        elif not (self.scope and str(self.scope[-1]).startswith(FUNCTION)):  # a brace ends that one
            self.scope = self.scope[:-1]
            self.cases = [case for case in self.cases if case[0] <= len(self.scope)]
        self.pos += 1
        if self.bodies and self.bodies[-1][3] and len(self.scope) == len(self.bodies[-1][4]) + 1:
            self._close()

    def _quoted(self, char):
        text = self.text
        if char == "'":
            end = text.find("'", self.pos + 1)
            end = len(text) if end < 0 else end
            self._add_quoted(text[self.pos + 1:end])
            self.pos = end + 1
        elif char == "\\":
            kept = self.in_quotes and text[self.pos + 1:self.pos + 2] not in ("$", "`", '"', "\\")  # between double quotes it is a plain sign there
            (self._add if self.in_quotes else self._add_quoted)(text[self.pos + (0 if kept else 1):self.pos + 2])
            self.pos += 2
        elif char == '"':
            self.pos += 1
            self._add("")
            self.marked += QUOTED
            self.in_quotes = True
            while self.pos < len(text) and text[self.pos] != '"':
                if text[self.pos] in "\\`$":
                    self._quoted(text[self.pos])
                else:
                    self._add(text[self.pos])
                    self.pos += 1
            self.in_quotes = False
            self.marked += UNQUOTED
            self.pos += 1
        else:
            self._substitution(char)

    def _substitution(self, char):
        """`$(...)` and backticks run their content; the word keeps the raw text, which no path rule can resolve."""
        text, start = self.text, self.pos
        self.is_loose = self.is_loose or not self.in_quotes
        self.has_pwd = self.has_pwd or text.startswith(("$PWD", "${PWD}", "${OLDPWD}"), start)
        if char == "`":
            end = text.find("`", start + 1)
            end = len(text) if end < 0 else end
            inner = text[start + 1:end]
        elif text.startswith("$(", start) and not text.startswith("$((", start):
            end = _closing_paren(text, start + 1)
            inner = text[start + 2:end]
        else:
            self.filled += [len(self.word or "")] if LIVE.match(text, start) else []
            self._add("$")
            self.pos += 1
            return
        self.filled += [len(self.word or "") + match.start() for match in LIVE.finditer(text[start:end + 1])]
        self.count += 1
        inside = parse(inner, self.scope + (self.count,), self.depth + 1, self.functions)
        for command in inside:
            command.link = ""
        if inside and self.between != "||":  # `||` is left to the step itself, whose group may end the shell
            inside[0].before = self.between
        self.commands += inside
        self._add(text[start:end + 1])
        self.pos = end + 1

    def _add(self, text):
        self.word = (self.word or "") + text
        self.marked += text

    def _add_quoted(self, text):
        self.marked += QUOTED
        self._add(text)
        self.marked += UNQUOTED

    def _end_word(self):
        if self.word is None:
            return
        if self.has_pwd:
            self.live_pwd.add(self.word)
            self.has_pwd = False
        if self.is_loose:
            self.loose.add(self.word)
        if self.filled:
            self.live[self.word], self.filled = self.filled, []
        if (added := ADDED.match(self.marked)) and all(ASSIGNMENT.match(word) or word in DECLARING or word[:1] in "-+" for word in self.words):
            self.word, self.marked = (f"{added[1]}=${{{added[1]}}}{text[added.end():]}" for text in (self.word, self.marked))
        self.spellings.setdefault(self.word, []).append(self.marked)  # the same word can be quoted in one place and not in another
        self.is_loose, self.marked = False, ""
        if self.here_string:
            self.stdin, self.here_string = self.word, False
        elif self.skip_word:
            if ">" in self.skip_word:
                self.redirects.append(self.word)
            self.skip_word = ""
        else:
            self.words.append(self.word)
        self.word = None
        if len(self.words) > 1 and self.words[-2] == "function" and {*self.words[:-2]} <= KEYWORDS:
            self._define(self.words[-1], self.pos)

    def _end_command(self, operator):
        self._end_word()
        words, stdin, producer, redirects = self.words, self.stdin, self.producer, self.redirects
        self.words, self.stdin, self.producer, self.skip_word, self.redirects = [], "", None, "", []
        live_pwd, self.live_pwd = self.live_pwd, set()
        loose = {word: self.spellings[word] for word in self.loose}
        live, self.live = self.live, {}
        self.loose, self.spellings = set(), {}
        muted, self.silent, self.joined = self.silent or self.joined and bool(redirects), False, False
        if words or redirects:
            command = _unwrap(words or [":"], self.scope, stdin)
            command.redirects, command.live_pwd, command.loose, command.live = redirects, live_pwd, loose, live
            for owner in self.pending:
                owner["command"] = owner["command"] or command
            self.commands.append(command)
            plain = not ({*CONTROL, "!"} & {*words[:1]})
            command.lead = _lead(words)
            command.before, command.body = self.between, self.functions.bodies.get(program(command), ())
            self.steps.append((command, self.between, operator, plain, muted))
            self.between = ""
            if producer:
                self.pipes.append((producer, command))
            self.producer = command if operator in ("|", "|&") else None
            self._cases(command.lead)
            self._braces(command.lead)
        if operator and operator != "\n" or not self.between:
            self.between = operator


def _heredoc_end(text, pos, heredoc):
    """Index of the line end after the body that starts below `pos`; `pos` when no line closes it (`1<<2`)."""
    word = re.escape(heredoc[2] or heredoc[3] or heredoc[4])
    end = re.compile(rf"\n\t*{word}(?=\n|$)" if heredoc[1] else rf"\n{word}(?=\n|$)").search(text, pos)
    return end.end() if end else pos


def _closing_paren(text, start):
    """Index of the parenthesis closing the one at `start`, skipping quoted text and heredoc bodies."""
    level, pos, quote, heredocs, cases = 0, start, "", [], []  # cases: as in _Parser
    while pos < len(text):
        char = text[pos]
        if char == "\\" and quote != "'":
            pos += 1
        elif quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif text.startswith("<<<", pos):
            pos += 2
        elif char == "<" and (heredoc := HEREDOC.match(text, pos)):
            heredocs.append(heredoc)
            pos = heredoc.end() - 1
        elif char == "\n" and heredocs:
            for heredoc in heredocs:
                pos = _heredoc_end(text, pos, heredoc)
            heredocs = []
            continue
        elif char in "ce" and text[pos - 1] in " \t\n;(&|" and (case := CASE.match(text, pos)):
            if case[0] != "esac":
                cases.append([level, True])
                pos = case.end() - 1
            elif cases:
                cases.pop()
        elif text.startswith(";;", pos) and cases:
            cases[-1][1] = True
            pos += 1
        elif char in "()" and cases and cases[-1] == [level, True]:
            cases[-1][1] = char == "("
        elif char in "()":
            level += 1 if char == "(" else -1
            if level == 0:
                return pos
        pos += 1
    return len(text)


def _unwrap(words, scope, stdin):
    """Drop keywords, leading assignments and wrappers such as sudo or timeout from the front."""
    assigns, words, fed = {}, list(words), False
    while words:
        assignment = ASSIGNMENT.match(words[0])
        name = words[0].rsplit("/", 1)[-1]
        if assignment:
            assigns[assignment[1]] = assignment[2]
            words.pop(0)
        elif words[0] in KEYWORDS and not (name == "time" and words[1:2] and words[1].startswith("-")):
            words.pop(0)
        elif name == "command" and words[1:2] and words[1] in ("-v", "-V"):
            break
        elif name == "env" and len(words) > 1:
            folder, rest = _elsewhere(words)
            if folder:
                break
            words = rest
        elif name in WRAPPERS and len(words) > 1:
            options = words[1:]
            words = _behind(options, WRAPPERS[name])
            if name in OWN_WORD:
                words = _behind(words[1:], ()) if name == "setarch" else words[1:]
                words = ["sh", "-c", *words[1:]] if name == "flock" and words[:1] and re.fullmatch(r"-c|--com[a-z]*", words[0]) else words
            elif name == "xargs":
                words, fed = _fed_words(options[:len(options) - len(words)], words), True
        else:
            break
    return Command(words, assigns, scope, stdin, fed=fed)


def _elsewhere(words):
    """(the folder of `env -C folder command`, '' without one; the command), also of the text of `env -S`."""
    folder, at, words = "", 1, list(words)
    while at < len(words) and words[at].startswith("-"):
        option = ENV_VALUED.fullmatch(words[at])
        if option:
            letter, value = option[1] or option[3], option[2] or option[4]
            value, at = (value, at + 1) if value else ("".join(words[at + 1:at + 2]), at + 2)
            if letter in "Ss":
                words[at:at] = _split(value)
            folder = value if letter in "Cc" else folder
        else:
            at += 1
    return folder, words[at:]


def _split(text):
    """The words of `env -S`, which has signs of its own for a blank."""
    try:
        words = shlex.split(re.sub(r"\\[_tnvfr]", " ", text))
        return [*words, "$unknown"] if "\\c" in text else words  # the text ends at a `\c`, unless that is in quotes
    except ValueError:
        return [*text.split("\\c")[0].split(), "$unknown"]


def _respelled(word, command):
    """A word of this command as text that runs in another folder: what the shell filled in stays so, and `$PWD` is the folder before."""
    if word not in command.loose and word not in command.live:
        return shlex.quote(word)
    loose, places = word in command.loose, command.live.get(word, ())
    own = OLDPWD.sub(lambda m: f"{m[1]}unknown" if m.start() in places else m[0], word)  # the folder before this one, which the new text has no name for
    word = PWD.sub("${OLDPWD}", own) if word in command.live_pwd else own
    return word if loose or "$(" in word or "`" in word else '"' + re.sub(r'(["\\])', r"\\\1", word) + '"'


def respell(command, words):
    """Put `words` in the place of the first word, a variable that names the program and its first arguments."""
    known = _unwrap([*words, *command.argv[1:]], command.scope, command.stdin)
    command.argv, command.assigns, command.fed = known.argv, {**command.assigns, **known.assigns}, command.fed or known.fed


def _behind(words, valued):
    """What follows the options of a wrapper. Short ones may share a word, and the last of them may take the next word: `xargs -0I {}`, `flock -xw 5`."""
    while words and words[0].startswith("-"):
        short = re.match(r"-[A-Za-z0-9]+\Z", words[0])
        takes = next((at for at, letter in enumerate(words[0][1:], 2) if f"-{letter}" in valued), 0) if short else 0
        long = len(words[0]) > 2 and words[0].startswith("--") and any(option.startswith(words[0]) for option in valued)  # it may be shortened
        words = words[2 if long or words[0] in valued or takes and takes == len(words[0]) else 1:]
    return words


def _fed_words(options, words):
    """The command xargs runs, with `$stdin` where it puts what it reads."""
    place = ""
    for option, value in zip(options, [*options[1:], ""]):
        if found := re.fullmatch(r"-[0rtxop]*(?:I(?P<own>.*)|i(?P<old>.*))|--r[a-z]*(?:=(?P<long>.*))?", option, re.DOTALL):
            place = value if found["own"] == "" else found["own"] or found["old"] or found["long"] or "{}"
    return [word.replace(place, "$stdin") for word in words] if place else [*words, "$stdin"]


def skip_options(words, valued):
    index = 0
    while index < len(words) and words[index].startswith("-"):
        index += 2 if words[index] in valued else 1
    return words[index:]


def words(raw, command, expand):
    """The words the shell makes of `raw`; `expand` gives the texts it can stand for. Blanks split only where they were not quoted."""
    if raw not in command.loose:
        return expand(raw)
    found = []
    for marked in dict.fromkeys(command.loose[raw]):  # a word may hold the same one twice
        split = [MARKS.sub("", part[0]) for text in expand(marked) for part in WORD.finditer(text)]
        found += [word for word in split if word not in found] if found else split
    return found


def shared(one, other):
    """The scope around both."""
    return tuple(a for a, _ in itertools.takewhile(lambda pair: pair[0] == pair[1], zip(one, other)))


def enters(command):
    """Whether this is a `cd` or `pushd` into a folder that it names; `cd -` and the forms of `pushd` that only turn the stack are not."""
    name, args = program(command), command.argv[1:]
    return name == "cd" and "-" not in args or name == "pushd" and any(not arg.startswith(("-", "+")) for arg in args) and "-n" not in args


def program(command):
    return command.argv[0].rsplit("/", 1)[-1] if command.argv else ""


def flagged(command, letter, sign="-"):
    """Whether one of its short options, also of combined ones such as `-gx`, is `letter`."""
    return any(re.fullmatch(rf"{re.escape(sign)}[A-Za-z]*{letter}[A-Za-z]*", word) for word in command.argv[1:])


def _lead(words):
    """The keywords in front of a command. What follows `case` or `for` is a plain word, whatever it is."""
    found = tuple(itertools.takewhile(lambda word: word in OPENERS | CLOSERS | KEYWORDS, words))
    return found[:next((at for at, word in enumerate(found, 1) if word in NAMING), None)]


def _places(command, start=1):
    """Where this shell fills in variables in its words when they are joined."""
    found, at = [], 0
    for word in command.argv[start:]:
        found += [at + place for place in command.live.get(word, ())]
        at += len(word) + 1
    return found


def _filled(text):
    """A here-document as the shell hands it over, and where it fills in variables."""
    found, made, at = [], "", 0
    for match in ESCAPED.finditer(text):
        made += text[at:match.start()]
        found += [len(made)] if match[2] else []
        made, at = made + (match[1] or match[2]), match.end()
    return made + text[at:], found


def _told_apart(text, command):
    """The text that `command` runs, with another name for each variable that was filled in before when the text has one of that name as well."""
    places = _places(command) if program(command) == "eval" else command.live.get(text, [])
    command.outer = {LIVE.match(text, at)[1] for at in places} - {"PWD"}
    both = {name for name in command.outer if len(re.findall(rf"(?<!\w){name}(?!\w)", text)) > sum(LIVE.match(text, at)[1] == name for at in places)}
    for at in sorted(places, reverse=True):
        if LIVE.match(text, at)[1] in both:
            at += 2 if text[at + 1] == "{" else 1
            text = text[:at] + OUTER + text[at:]
    command.outer = {OUTER + name if name in both else name for name in command.outer}
    return text


def script(command):
    """The command text a shell or eval would run, or ''."""
    name, args = program(command), command.argv[1:]
    if name == "eval":
        return " ".join(args)
    if name == "env":
        folder, rest = _elsewhere(command.argv)
        text = " ".join(_respelled(word, command) for word in rest)
        return f"cd {shlex.quote(folder)} && {text}" if folder and rest else ""
    if name == "trap":
        return args[0] if len(args) > 1 and args[0] not in ("-", "-l", "-p") else ""
    if name not in SHELLS:
        return ""
    flags, args = "", list(args)
    while args and args[0][:1] in ("-", "+"):
        word = args.pop(0)
        if word in ("-", "--"):
            break
        short = "" if word.startswith("--") else word[1:]
        flags += short if word[0] == "-" else ""
        del args[:sum(letter in "oO" for letter in short) or word in ("--rcfile", "--init-file")]  # `-euo pipefail`, `-O dotglob`
    return "".join(args[:1]) if "c" in flags else command.stdin if "s" in flags or not args else ""


def within(outer, inner):
    """The link of a command that another one runs: certain only as far as both are."""
    both = {*outer.link.split()} & {*inner.link.split()} | {"muted"} & {*outer.link.split(), *inner.link.split()}
    return " ".join(sorted(both))


def parse(text, scope=(), depth=0, functions=None):
    """Every simple command `text` runs, nested shells and substitutions included, in reading order."""
    if depth > MAX_DEPTH:
        return []
    found, outermost = [], functions is None
    functions = functions or Functions()
    for command in _Parser(text, scope, depth, functions).run():
        found.append(command)
        call = functions.begin(command, depth)
        text = call or _told_apart(script(command), command)
        if text:
            kind = CALL if call else SAME_SHELL if program(command) == "eval" else NEW_SHELL if program(command) in SHELLS else "env" if program(command) == "env" else ""
            own = f"{kind}{len(found)}" if kind else -len(found)
            command.child = own if kind == NEW_SHELL else ""
            nested = parse(text, (*command.scope, own), depth + 1, functions)
            if call:
                functions.active.pop()
            for inner in nested:
                inner.assigns = {**command.assigns, **inner.assigns}
                inner.link = within(command, inner)
            found += nested
    return functions.left(found) if outermost else found
