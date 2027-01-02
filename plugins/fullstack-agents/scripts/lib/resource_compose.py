"""The name Compose gives a project: from its options, its environment, the `.env` beside its files and the files themselves.

Only a plain name is read here. One that takes more of Compose's own rules to work out is asked from Compose itself."""
import os
import re

from resource_operands import UNKNOWN

FILES = ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")
OVERRIDES = ("compose.override.yml", "compose.override.yaml", "docker-compose.override.yml", "docker-compose.override.yaml")
NAMED = re.compile(r"^name:[ \t]*(.*?)[ \t]*(?:[ \t]#.*)?$", re.MULTILINE)
LINE = re.compile(r"^[ \t]*(?:export[ \t]+)?(\w+)[ \t]*[=:][ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|(.*?))[ \t]*(?:[ \t]#.*)?$", re.MULTILINE)
DEFAULT = re.compile(r"\$(?:(\w+)|\{(\w+)(?::-([^}$]*))?\})")
PLAIN = re.compile(r"[A-Za-z0-9][\w-]*")
KEY = re.compile(r"[\w.-]+:(?:\s|$)|#|---\s*$")  # the lines at the margin of a file whose name, if any, is written as `name: x`
VALUED = {"-f", "--file", "-p", "--project-name", "--project-directory", "--env-file", "--profile", "--ansi", "--parallel", "--progress"}
LONG = {"-f": "--file", "-p": "--project-name"}


def _text(path):
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


def _expand(text, known):
    return DEFAULT.sub(lambda m: known.get(m[1] or m[2]) or m[3] or "", text)


def _found(folder):
    """The files Compose takes by itself: those of the nearest folder that has any, with the override beside them."""
    for place in (folder, *folder.parents):
        if main := next((place / name for name in FILES if (place / name).is_file()), None):
            beside = (place / name for name in OVERRIDES)
            return [main, *[path for path in beside if path.is_file()][:1]]
    return []


def _places(words, resolve):
    """Their paths; None for one that is not known and for what comes through a pipe."""
    return [None if word == "-" or word.startswith(("/dev/", "/proc/")) else resolve(word) for word in words]


def _simple(text):
    """Whether every top-level key stands at the margin, in each document of the file, and is written as a plain word."""
    first = True
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if first if line[0] in " \t" else not KEY.match(line):
            return False
        first = line.startswith("---")
    return True


def _with(known, files):
    """The variables with those of `.env` files behind them; of several files the last one counts."""
    for path in reversed(files):
        known = {**{m[1]: m[2] or m[3] or m[4] or "" for m in LINE.finditer(_text(path) if path else "")}, **known}
    return known


def _options(args):
    """{option: its values in the order given}, the short and the long spelling together."""
    found, rest = {}, iter(args)
    for arg in rest:
        name, equals, value = arg.partition("=")
        if arg[:2] in LONG and len(arg) > 2:
            name, equals, value = arg[:2], "=", arg[2:].removeprefix("=")
        if name in VALUED:
            found.setdefault(LONG.get(name, name), []).append(value if equals else next(rest, ""))
    return found


def project(args, cwd, resolve, given):
    """`args`: the options in front of the action; `resolve` gives the path of a word, None when it is not known; `given`: the variables of the line.
    '' when only the shell knows the name."""
    values = _options(args)
    if any(re.search(r"[$`]", value) or UNKNOWN in value for name in ("--project-name", "--project-directory", "--file", "--env-file")
           for value in values.get(name, [])):
        named = values.get("--project-name", [""])[-1]
        return named.lower() if PLAIN.fullmatch(named) else ""
    name = _read(values, cwd, resolve, {name: value for name, value in {**os.environ, **given}.items() if value is not None})
    if UNKNOWN in (name or "") or name is None and cwd is None:
        return ""
    return name.lower() if name and PLAIN.fullmatch(name) else _asked(args, cwd, given)


def _asked(args, cwd, given):
    import resource_docker
    return resource_docker.compose_name(tuple(args), str(cwd or ""), tuple(sorted(given.items())))


def _read(values, cwd, resolve, known):
    """The name as far as it is plain; None or a text that is no plain name when Compose has to say."""
    if name := values.get("--project-name", [""])[-1]:
        return name
    folder, files = _places(values.get("--project-directory", [])[-1:], resolve), _places(values.get("--file", []), resolve)
    if None in (*folder, *files) or cwd is None and not (folder or files) or UNKNOWN in known.get("COMPOSE_FILE", ""):
        return known.get("COMPOSE_PROJECT_NAME", UNKNOWN)
    home = (folder or [path.parent for path in files] or [cwd])[0]
    given_files = values.get("--env-file", [])
    known = _with(known, [resolve(word) for word in given_files] or [home / ".env"])
    if not files:  # what the variables name, or what is there; its own `.env` counts less than the one of this folder
        listed = [word for word in known.get("COMPOSE_FILE", "").split(known.get("COMPOSE_PATH_SEPARATOR") or ":") if word]
        files = _places(listed, resolve) or _found(home)
        if None in files:
            return None
        home = (folder or [path.parent for path in files] or [home])[0]
        known = known if given_files else _with(known, [home / ".env"])
    if name := known.get("COMPOSE_PROJECT_NAME"):
        return name
    texts = [_text(path) for path in files]
    if not all(map(_simple, texts)):
        return None
    name = next((found[-1].strip("'\"") or "?" for text in reversed(texts) if (found := NAMED.findall(text))), "")
    return _expand(name, known) if name else re.sub(r"[^a-z0-9_-]", "", home.name.lower()).lstrip("_-")
