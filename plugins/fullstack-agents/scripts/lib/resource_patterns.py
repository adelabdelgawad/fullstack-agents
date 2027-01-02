"""What the patterns of a command line match, among the files that are there and among names that the line itself makes."""
import fnmatch
import glob
import os
import re
import unicodedata

GLOB = re.compile(r"[*?\[]")
EXTENDED = re.compile(r"([?*+@!])\(([^()]*)\)")
BRACKET = re.compile(r"\[[!^]?\]?(?:\[[:.=][^\]/]*[:.=]\]|[^\]/])*\]")
ESCAPED = re.compile(r"\\.|\[[!^]?\]?(?:\[[:.=][^\]]*[:.=]\]|\\.|[^\]\\])*\]|.", re.DOTALL)  # the parts of a pattern of `find`, where a backslash counts
UNQUOTED = re.compile(rf"{BRACKET.pattern}|.", re.DOTALL)
SPAN = re.compile(r"(?![0-9]-[0-9]).-[^\]]", re.DOTALL)
ANY_SPAN = re.compile(r".-[^\]]", re.DOTALL)
NUMBERED = {"Nd", "Nl", "No", "So"}  # the kinds of letters that glibc may sort between two digits
FOLDED = {"\u212a": "k", "\u0130": "i", "\u0131": "i"}  # letters that are one of these when case does not count
LETTER = re.compile(rf"{BRACKET.pattern}|[A-Za-z]")
MAX_PATHS = 5000
ANY = "\ue000"  # in a path: what only the shell knows, as the date in `old-$(date +%F)`

LETTERS = {"digit": "0-9", "xdigit": "0-9A-Fa-f", "lower": "a-z", "upper": "A-Z", "alpha": "A-Za-z", "alnum": "0-9A-Za-z", "blank": " \t", "space": " \t\n\r\f\v"}
CLASS = re.compile(r"\[[:.=]([^\]/]*)[:.=]\]")
FOREIGN = {**dict.fromkeys(("lower", "upper", "alpha", "alnum"), "\u00aa-\U0010ffff"), **dict.fromkeys(("blank", "space"), "\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000")}
CASED = re.compile(r"\[:(?:upper|lower):\]")  # without regard to case, programs differ in what these mean


def plain(text):
    """A command line with `!(a|b)` and its like as `*`, which means at least as much, when the line turns those patterns on. One that may stand for
    nothing, or for a name with a dot in front, says so as well, because a `*` in front does not."""
    while "extglob" in text and EXTENDED.search(text):
        text = EXTENDED.sub(_wide, text)
    return text


def _wide(group):
    """A group with a hidden name in it as `{a,b}`, when that says the same; any other one as `*`."""
    dotted = group[1] != "!" and re.search(r"(?:^|[|{,])\.", group[2])
    empty = group[1] in "?*" or group[1] != "!" and re.search(r"(?:^|\|)(?:\||$)|,\}", group[2])
    parameter = group.string.rfind("${", 0, group.start()) > group.string.rfind("}", 0, group.start())
    listed = any("|" in bracket for bracket in BRACKET.findall(group[2]))  # that one does not part two names
    if dotted and not parameter and not listed and not re.search(r"[\s,'\"{}\\]", group[2]) and "nocaseglob" not in group.string:
        names = [name + "*" * (group[1] in "+*") for name in group[2].split("|")] + [""] * (group[1] in "?*")
        return "{" + ",".join(names) + "}" if len(names) > 1 else names[0]
    return "{*" + ",.*" * bool(dotted) + "," * bool(empty) + "}" if dotted or empty else "*"


def caseless(pattern):
    """A pattern for a match without regard to case, as wide as any program reads it."""
    return BRACKET.sub(lambda m: "?" if CASED.search(m[0]) else m[0], pattern)


def normal(pattern):
    """A pattern as Python reads it: `[^a]` is `[!a]` there, and a class such as `[[:digit:]]` is `[0-9]`; a rare one counts as any letter."""
    return BRACKET.sub(_bracket, pattern)


def _bracket(found):
    text = "[!" + found[0][2:] if found[0][1] == "^" else found[0]
    if any(name not in LETTERS for name in CLASS.findall(text[1:])):
        return "?"
    return text[0] + CLASS.sub(lambda m: LETTERS[m[1]] + (FOREIGN.get(m[1], "") if text[1] != "!" else ""), text[1:])


def _parts(pattern, words=UNQUOTED):
    """A pattern as [(kind, text)], where the kind is `*`, `?`, `[` or, for a letter that means itself, ``."""
    found = []
    for word in words.findall(pattern):
        if len(word) == 2:  # a letter behind a backslash
            found.append(("", word[1]))
        else:
            found.append(("[" if len(word) > 1 else "*" if word == ANY else word if word in "*?" else "", word))
    return found


def _sure(bracket, name):
    """Whether each program agrees which letters outside ASCII a bracket takes of this name: it lists its letters, and only digits as a span or class.
    A span of digits has others between them in some languages, such as `²` and `③`."""
    listed = CLASS.sub("", bracket[1:-1].lstrip("!^"))
    numbered = any(not c.isascii() and unicodedata.category(c) in NUMBERED for c in name)
    return bracket.isascii() and set(CLASS.findall(bracket)) <= {"digit", "xdigit"} \
        and not (ANY_SPAN if numbered else SPAN).search(listed) and not any(FOLDED.get(c, "]") in listed.lower() for c in name)


def _fit(name, parts, fold=False):
    """Whether a name may fit a pattern (`_parts`). Nothing in a name is a pattern, but `ANY` in it may be any text."""
    states, seen = [(0, 0)], set()
    while states:
        at, there = state = states.pop()
        if state in seen:
            continue
        seen.add(state)
        letter, (kind, text) = name[at:at + 1], parts[there] if there < len(parts) else (None, "")
        if not letter and kind is None:
            return True
        if letter == ANY or kind == "*":  # it ends here, or takes one more letter of the other
            states += [(at + 1, there)] * bool(letter) + [(at, there + 1)] * (kind is not None)
        elif letter and kind is not None:
            states += [(at + 1, there + 1)] * bool(_takes(kind, text, letter, fold))
    return False


def _takes(kind, text, letter, fold):
    if kind == "":
        return letter == text or fold and {letter.lower()[:1], letter.upper().lower()[:1]} & {text.lower()[:1], text.upper().lower()[:1]}
    if kind == "[" and not letter.isascii():
        return not _sure(text, letter) or text[1] in "!^"
    return kind == "?" or fnmatch.fnmatchcase(letter.lower() if fold else letter, normal(text.lower() if fold else text))


def _readings(name, pattern):
    """A name and a pattern as letters and, where that differs, as the bytes that a program without a language (`LC_ALL=C`) sees."""
    as_bytes = [ANY.join(os.fsencode(part).decode("latin-1") for part in text.split(ANY)) for text in (name, pattern)]
    return [(name, pattern)] + [tuple(as_bytes)] * (not name.isascii())


def answers(name, pattern, fold):
    """What `find -name` (`fold`: `-iname`) may say about a name: both answers where programs or languages differ, or where a part of the name is unknown."""
    found = set()
    for one, other in _readings(name, pattern):
        parts, rare = _parts(other, ESCAPED), []
        for kind, text in parts:
            if kind == "[" and (any(c not in LETTERS for c in CLASS.findall(text)) or re.search(r"[\\/]", text) or fold and (not text.isascii() or CASED.search(text))):
                rare.append(text)
        unclear = ANY in one or rare or fold and not (one + other).isascii() or not one.isascii() and any(kind == "[" and not _sure(text, one) for kind, text in parts)
        fits = _fit(one, [("?", "") if kind == "[" and text in rare else (kind, text) for kind, text in parts], fold)
        found |= {True, False} if fits and unclear else {fits}
    return found


class Patterns:
    """The options of the shell that widen a pattern count for the whole line, wherever it turns them on."""

    def __init__(self, text=""):
        self.dots, self.caseless, self.deep = "dotglob" in text or "GLOBIGNORE" in text, "nocaseglob" in text, "globstar" in text

    def _cased(self, pattern):
        pattern = normal(caseless(pattern) if self.caseless else pattern)
        if not self.caseless:
            return pattern
        both = lambda m: m[0][:-1] + m[0][1:-1].lstrip("!^").swapcase() + "]" if m[0][0] == "[" else f"[{m[0]}{m[0].swapcase()}]"
        return "/".join(LETTER.sub(both, part) if GLOB.search(part) else part for part in pattern.split("/"))

    def found(self, pattern, root=None):
        """The names a pattern matches below `root`, no more than can be looked at."""
        wider = {"include_hidden": True} if self.dots else {}
        names = glob.iglob(self._cased(pattern), root_dir=root, recursive=self.deep, **wider)
        return [name for _, name in zip(range(MAX_PATHS), names)]

    def below(self, text, root):
        """What a pattern means below `root`. Quotes are gone here, so the part that exists as it is, such as `app/[id]`, is also read as that name."""
        ends = [at for at in range(1, len(text) + 1) if text[at:at + 1] in ("", "/") and os.path.lexists(os.path.join(root, text[:at]))]
        literal = text[:max(ends, default=0)]
        return [name for pattern in {text, glob.escape(literal) + text[len(literal):]} for name in self.found(pattern, root)]

    def like(self, path, pattern):
        """Whether a path fits a pattern whose `*` may stand for several folders."""
        return fnmatch.fnmatchcase(path, self._cased(pattern))

    def _fits(self, name, pattern):
        visible = self.dots or not name.startswith(".") or pattern.startswith(".")
        if name == pattern or not visible:
            return visible
        literal = [[("*" if c == ANY else c if c in "*?" else "", c) for c in pattern]] * ("[" in pattern)  # quotes are gone, so a bracket may be one
        return any(_fit(one, parts) for one, other in _readings(name, self._cased(pattern)) for parts in (_parts(other), *literal))

    def rests(self, path, pattern):
        """What is left of `pattern` below `path`, for each way in which one reaches the other: '' when it means `path` itself or a folder around it."""
        return {"/".join(rest) for rest in self._rests(path.parts, pattern.parts)}

    def _rests(self, parts, patterns):
        if not patterns or not parts:
            yield patterns
        elif self.deep and patterns[0] == "**":
            yield patterns
            for at in range(len(parts) + 1):
                yield from self._rests(parts[at:], patterns[1:])
        elif self._fits(parts[0], patterns[0]):
            yield from self._rests(parts[1:], patterns[1:])

    def moved(self, path, pattern, old):
        """What `pattern` means of a thing that is at `path` by now, by its place before, `old`."""
        found = []
        for rest in self.rests(path, pattern):
            rest = rest.replace(ANY, "*")
            found += [old / name for name in self.below(rest, old)] if GLOB.search(rest) else [old / rest]
        return found
