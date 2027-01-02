"""Where dump and restore programs write, on this host or in a container (pg_restore: the options of PostgreSQL 18, read as getopt reads them)."""
import getopt
import re
import shlex

import shell_commands

RESTORER = "pg_restore"
DEVICE = re.compile(r"/dev/(?!shm(?:/|$))|/proc/")  # an output there fills no filesystem
SHELLS = shell_commands.SHELLS | {"ash"}
# programs that only name another one: what they name does not run
NAMING = set("""which whereis type man command ls test [ [[ stat file echo printf cat readlink realpath find grep rg head tail wc cp mv rm ln chmod chown
    sha256sum md5sum ps pgrep pkill pidof killall dpkg apt apt-get apk rpm""".split())
# for each dump program: the short options with a value, those whose value is always attached, and the options that name its output
POSTGRES = "deEfFhjlnNpSTtUZ", "", ("-f", "--file")
MYSQL = "hPrSTu", "p", ("-r", "--result-file", "-T", "--tab")
DUMPS = {"pg_dump": POSTGRES, "pg_dumpall": POSTGRES, "mysqldump": MYSQL, "mariadb-dump": MYSQL, "mongodump": ("cdhjopqu", "", ("-o", "--out", "--archive"))}
DUMPERS = set(DUMPS)
SMALL = {"--help", "--version", "-s", "--schema-only", "-g", "--globals-only", "-r", "--roles-only", "-V", "-?"}  # of pg_dump and pg_dumpall

SHORT = "acCd:ef:F:h:I:j:lL:n:N:Op:P:RsS:t:T:U:vwWx1"
LONG = """data-only clean create dbname= exit-on-error file= format= host= index= jobs= list use-list= schema= exclude-schema= no-owner port= function=
    no-reconnect schema-only superuser= table= trigger= username= verbose no-password password no-privileges no-acl single-transaction disable-triggers
    enable-row-security filter= if-exists no-comments no-data no-data-for-failed-tables no-policies no-publications no-schema no-security-labels no-statistics
    no-subscriptions no-table-access-method no-tablespaces restrict-key= role= section= statistics statistics-only strict-names transaction-size=
    use-set-session-authorization""".split()
HARMLESS = re.compile(r"\$\((?:(?!\b(?:cd|pushd|popd)\b)[^()])*\)")  # a substitution that leaves the folder alone
NOTHING = False, "", False


def target(words):
    """(a server or unknown, a named file, standard output): what receives the data. All empty when only a little text is printed."""
    if words[:1] in (["--help"], ["-?"], ["--version"], ["-V"]):
        return NOTHING
    try:
        found = getopt.gnu_getopt(words, SHORT, LONG)[0]
    except getopt.GetoptError:
        return True, "", True
    given = {name for name, _ in found}
    output = next((value for name, value in reversed(found) if name in ("-f", "--file")), "")
    sections = {value for name, value in found if name == "--section"}
    schema = given & {"-s", "--schema-only", "--no-data", "--statistics-only"} or sections
    if given & {"-l", "--list"} or output == "/dev/null":
        return NOTHING
    if given & {"-d", "--dbname"}:
        return True, "", False
    if output and schema and sections <= {"pre-data", "post-data"} and not given & {"-a", "--data-only"}:
        return NOTHING
    if not output or output == "-" or DEVICE.match(output):
        return True, "", True
    return False, output, False


def here(argv):
    """[(program, its arguments, [], None)] when this command of the host is a dump or restore program."""
    name = argv[0].rsplit("/", 1)[-1] if argv else ""
    return [(name, argv[1:], [], None)] if name in DUMPERS | {RESTORER} else []


def _first(argv, names):
    return next((at for at, word in enumerate(argv) if word.rsplit("/", 1)[-1] in names), len(argv))


def _folder(commands, text):
    """Where the last of these commands runs: None when none of them changes the folder, '' when it is not known."""
    moves = [command.argv[1:] for command in commands if command.argv[:1] in (["cd"], ["pushd"], ["popd"])]
    if not moves:
        return None
    plain = len(moves) == 1 and len(moves[0]) == 1 and moves[0][0].startswith("/") and not re.search(r"\(|\|\|", HARMLESS.sub("", text))
    return moves[0][0] if plain else ""


def programs(argv):
    """(program, its arguments, files its shell sends output to, its folder as in _folder) for each dump or restore program `argv` runs,
    also in the text of a shell."""
    tools, home = DUMPERS | {RESTORER}, False
    if not any(tool in word for word in argv for tool in tools):
        return []
    at = _first(argv, SHELLS | {"su"})
    if at < _first(argv, tools):
        if argv[at].endswith("su"):
            text = next((after for word, after in zip(argv[at:], argv[at + 1:]) if re.fullmatch(r"-[a-z]*c|--command", word)), "")
            argv, home = ["sh", "-c", text], bool({"-", "-l", "--login"} & set(argv[at:]))
        else:
            argv = ["sh", *argv[at + 1:]]
    found, commands, text = [], shell_commands.parse(shlex.join(argv)), " ".join(argv)
    for index, command in enumerate(commands):
        at, name = _first(command.argv, tools), command.argv[0].rsplit("/", 1)[-1] if command.argv else ""
        if at < len(command.argv) and name not in SHELLS and (name not in NAMING or name == "find" and "-exec" in command.argv):
            folder = _folder(commands[:index], text)
            found.append((command.argv[at].rsplit("/", 1)[-1], command.argv[at + 1:], [raw for raw in command.redirects if not DEVICE.match(raw)],
                          "" if home and folder is None else folder))
    return found


def direct(argv, program, args):
    """Whether a container runs this dump program without a shell: that counts for Docker, wherever the output goes."""
    return program in DUMPERS and _first(argv, {program}) < len(argv) and not {"--help", "--version", "-V", "-?"} & set(args)


def outputs(program, args):
    """The files the options of a dump program name."""
    (valued, attached, names), found, rest = DUMPS[program], [], iter(args)
    for word in rest:
        name, equals, value = word.partition("=")
        if name in names and name.startswith("--"):
            found.append(value if equals else "" if name == "--archive" else next(rest, ""))
        elif re.match(r"-[^-]", word):
            at = next((at for at, letter in enumerate(word) if at and letter in valued + attached), None)
            if at is not None and word[at] in valued:
                value = word[at + 1:] or next(rest, "")
                found += [value] if f"-{word[at]}" in names else []
    if program == "mongodump" and not re.search(r" (-o|--out|--archive|--help|--version)", " ".join(["", *args])):
        found.append("dump")  # its default, in the folder it runs in
    return [value for value in found if value and value != "-"]


def writes(program, args, files):
    """(whether it fills the server of its container, the files it writes there)."""
    if program == RESTORER:
        server, file, printed = target(args)
        return server, [file] if file else files if printed else []
    return False, [] if program.startswith("pg_") and SMALL & set(args) else [*files, *(raw for raw in outputs(program, args) if not DEVICE.match(raw))]
