"""Split a Bash command line into the simple commands it runs. Quoted text and heredoc bodies stay data."""
import re
from dataclasses import dataclass, field

SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "}", "time", "fi", "done"}
# Wrappers that run the rest of their arguments, with the options that take a separate value.
WRAPPERS = {"sudo": {"-u", "-g", "-h", "-p", "-C"}, "env": {"-u", "-C", "-S"}, "nohup": set(), "command": set(),
            "exec": {"-a"}, "nice": {"-n"}, "ionice": {"-c", "-n"}, "setsid": set(), "stdbuf": {"-i", "-o", "-e"},
            "time": {"-f", "-o"}, "timeout": {"-s", "-k", "--signal", "--kill-after"},
            "xargs": {"-I", "-n", "-P", "-L", "-d", "-a", "-s", "-E"}}
ASSIGNMENT = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.DOTALL)
HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([^\s;|&<>()'\"]+))")
REDIRECT = re.compile(r"(?:\d*|&)(?:[<>]&(?:\d+|-)(?=[\s;|&)]|$)|>>|>\||>&|<>|>|<)")
CONTROL = {"if", "then", "else", "elif", "while", "until", "do", "for", "case", "select", "function", "{"}
ENDS = {"exit", "return", "exec", "break", "continue"}
REPORTS = {"cd", "mkdir", "export", "echo", "set"}  # these say so when they fail
OPERATORS = ("&&", "||", ";;", "|&", ";", "|", "&", "\n")
MAX_DEPTH = 6
SAME_SHELL = "eval"  # starts the scope id of text that runs in the shell around it
NEW_SHELL = "sh"  # the same for a shell that gets only what was exported


@dataclass
class Command:
    argv: list
    assigns: dict = field(default_factory=dict)
    scope: tuple = ()     # one id per enclosing subshell: a `cd` inside it does not leak out
    stdin: str = ""       # heredoc, here-string or what a piped echo, printf or cat feeds it
    redirects: list = field(default_factory=list)  # files an output redirect writes
    live_pwd: set = field(default_factory=set)  # words where the shell expands $PWD (not quoted literally)
    source: "Command" = field(default=None, repr=False)  # what a pipe feeds it from
    link: str = ""        # "ran": it certainly ran; "chain": success of the whole line means that it succeeded; both or neither
    before: str = ""      # the operator in front of it
    fed: bool = False     # run by xargs, which may find nothing to run it for


class _Parser:
    def __init__(self, text, scope, depth):
        self.text, self.depth = text.replace("\\\n", ""), depth
        self.scope, self.base, self.pos, self.count = scope, scope, 0, 0
        self.commands, self.words, self.stdin = [], [], ""
        self.redirects = []
        self.live_pwd, self.has_pwd = set(), False
        self.word, self.pending, self.skip_word, self.here_string = None, [], "", False
        self.producer, self.pipes = None, []
        self.between, self.steps = "", []  # the last operator, and (command, operator before, operator after, whether a plain step, muted)
        self.silent, self.joined = False, False

    def run(self):
        while self.pos < len(self.text):
            self._step()
        self._end_command("")
        for producer, consumer in self.pipes:
            consumer.source = producer
            name = program(producer)
            fed = " ".join(producer.argv[1:]) if name in ("echo", "printf") else producer.stdin if name == "cat" else ""
            consumer.stdin = consumer.stdin or fed
        self._link()
        for command, before, after, plain, _ in self.steps:
            if plain and ({before, after} & {"|", "|&"} or after == "&"):
                command.scope += ("piped",)  # a shell of its own, so a `cd` or an assignment ends with it
        return self.commands

    def _link(self):
        """What is known about whether each step of this list ran and succeeded. Whatever is not certain stays open."""
        steps, sure, reached = self.steps, "ran", True
        ends, either = any(program(step[0]) in ENDS for step in steps), any(step[1] == "||" for step in steps)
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

    def _operator_or_char(self, char):
        operator = next((op for op in OPERATORS if self.text.startswith(op, self.pos)), None)
        if operator is None:
            self._add(char)
            self.pos += 1
            return
        self._end_command(operator)
        self.pos += len(operator)
        if operator == "\n" and self.pending:
            self._heredoc_bodies()

    def _redirect(self):
        heredoc = HEREDOC.match(self.text, self.pos)
        if heredoc:
            self._end_word()
            owner = {"strip": bool(heredoc[1]), "end": heredoc[2] or heredoc[3] or heredoc[4], "command": None}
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
                owner["command"].stdin = "\n".join(lines)
        self.pending = []

    def _paren(self, char):
        self._end_command("")
        if char == "(":
            self.count += 1
            self.scope += (self.count,)
        else:
            self.scope = self.scope[:-1]
        self.pos += 1

    def _quoted(self, char):
        text = self.text
        if char == "'":
            end = text.find("'", self.pos + 1)
            end = len(text) if end < 0 else end
            self._add(text[self.pos + 1:end])
            self.pos = end + 1
        elif char == "\\":
            self._add(text[self.pos + 1:self.pos + 2])
            self.pos += 2
        elif char == '"':
            self.pos += 1
            self._add("")
            while self.pos < len(text) and text[self.pos] != '"':
                if text[self.pos] in "\\`$":
                    self._quoted(text[self.pos])
                else:
                    self._add(text[self.pos])
                    self.pos += 1
            self.pos += 1
        else:
            self._substitution(char)

    def _substitution(self, char):
        """`$(...)` and backticks run their content; the word keeps the raw text, which no path rule can resolve."""
        text, start = self.text, self.pos
        self.has_pwd = self.has_pwd or text.startswith(("$PWD", "${PWD}"), start)
        if char == "`":
            end = text.find("`", start + 1)
            end = len(text) if end < 0 else end
            inner = text[start + 1:end]
        elif text.startswith("$(", start) and not text.startswith("$((", start):
            end = _closing_paren(text, start + 1)
            inner = text[start + 2:end]
        else:
            self._add("$")
            self.pos += 1
            return
        self.count += 1
        inside = parse(inner, self.scope + (self.count,), self.depth + 1)
        for command in inside:
            command.link = ""
        self.commands += inside
        self._add(text[start:end + 1])
        self.pos = end + 1

    def _add(self, text):
        self.word = (self.word or "") + text

    def _end_word(self):
        if self.word is None:
            return
        if self.has_pwd:
            self.live_pwd.add(self.word)
            self.has_pwd = False
        if self.here_string:
            self.stdin, self.here_string = self.word, False
        elif self.skip_word:
            if ">" in self.skip_word:
                self.redirects.append(self.word)
            self.skip_word = ""
        else:
            self.words.append(self.word)
        self.word = None

    def _end_command(self, operator):
        self._end_word()
        words, stdin, producer, redirects = self.words, self.stdin, self.producer, self.redirects
        self.words, self.stdin, self.producer, self.skip_word, self.redirects = [], "", None, "", []
        live_pwd, self.live_pwd = self.live_pwd, set()
        muted, self.silent, self.joined = self.silent or self.joined and bool(redirects), False, False
        if words or redirects:
            command = _unwrap(words or [":"], self.scope, stdin)
            command.redirects, command.live_pwd = redirects, live_pwd
            for owner in self.pending:
                owner["command"] = owner["command"] or command
            self.commands.append(command)
            plain = not ({*CONTROL, "!"} & {*words[:1]})
            command.before = self.between
            self.steps.append((command, self.between, operator, plain, muted))
            self.between = ""
            if producer:
                self.pipes.append((producer, command))
            self.producer = command if operator in ("|", "|&") else None
        if operator and operator != "\n" or not self.between:
            self.between = operator


def _heredoc_end(text, pos, heredoc):
    """Index of the line end after the body that starts below `pos`; `pos` when no line closes it (`1<<2`)."""
    word = re.escape(heredoc[2] or heredoc[3] or heredoc[4])
    end = re.compile(rf"\n\t*{word}(?=\n|$)" if heredoc[1] else rf"\n{word}(?=\n|$)").search(text, pos)
    return end.end() if end else pos


def _closing_paren(text, start):
    """Index of the parenthesis closing the one at `start`, skipping quoted text and heredoc bodies."""
    level, pos, quote, heredocs = 0, start, "", []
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
        elif words[0] in KEYWORDS:
            words.pop(0)
        elif name == "command" and words[1:2] and words[1] in ("-v", "-V"):
            break
        elif name in WRAPPERS and len(words) > 1:
            options = words[1:]
            words = skip_options(options, WRAPPERS[name])
            if name == "timeout":
                words = words[1:]
            elif name == "xargs":
                words, fed = _fed_words(options[:len(options) - len(words)], words), True
        else:
            break
    return Command(words, assigns, scope, stdin, fed=fed)


def _fed_words(options, words):
    """The command xargs runs, with `$stdin` where it puts what it reads."""
    place = next((option[2:] or value for option, value in zip(options, [*options[1:], ""]) if option.startswith("-I")), "")
    return [word.replace(place, "$stdin") for word in words] if place else [*words, "$stdin"]


def skip_options(words, valued):
    index = 0
    while index < len(words) and words[index].startswith("-"):
        index += 2 if words[index] in valued else 1
    return words[index:]


def program(command):
    return command.argv[0].rsplit("/", 1)[-1] if command.argv else ""


def _script(command):
    """The command text a shell or eval would run, or ''."""
    name, args = program(command), command.argv[1:]
    if name == "eval":
        return " ".join(args)
    if name == "trap":
        return args[0] if len(args) > 1 and args[0] not in ("-", "-l", "-p") else ""
    if name not in SHELLS:
        return ""
    for index, arg in enumerate(args):
        if re.fullmatch(r"-[a-z]*c[a-z]*", arg):
            return args[index + 1] if index + 1 < len(args) else ""
        if not arg.startswith("-"):
            return ""
    return command.stdin


def within(outer, inner):
    """The link of a command that another one runs: certain only as far as both are."""
    both = {*outer.link.split()} & {*inner.link.split()} | {"muted"} & {*outer.link.split(), *inner.link.split()}
    return " ".join(sorted(both))


def parse(text, scope=(), depth=0):
    """Every simple command `text` runs, nested shells and substitutions included, in reading order."""
    if depth > MAX_DEPTH:
        return []
    found = []
    for command in _Parser(text, scope, depth).run():
        found.append(command)
        script = _script(command)
        if script:
            kind = SAME_SHELL if program(command) == "eval" else NEW_SHELL if program(command) in SHELLS else ""
            own = f"{kind}{len(found)}" if kind else -len(found)
            nested = parse(script, (*command.scope, own), depth + 1)
            for inner in nested:
                inner.assigns = {**command.assigns, **inner.assigns}
                inner.link = within(command, inner)
            found += nested
    return found
