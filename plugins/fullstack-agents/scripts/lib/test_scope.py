"""Which commands run a whole test suite instead of named files or tests."""
import os
import re

import shell_commands
import team_conf

OVERRIDE = "FSA_FULL_TESTS"
INFORMATIONAL = {"--help", "-h", "--version", "-V", "--list", "--listTests", "--collect-only", "--co", "--no-run",
                 "--showConfig", "--clearCache", "--show-only", "--fixtures", "--markers"}
CARGO_VALUES = {"-C", "-p", "--package", "-F", "--features", "--target", "--target-dir", "--manifest-path", "--profile", "-j",
                "--jobs", "--color", "--message-format", "--exclude", "--config", "-Z", "--test-threads", "--skip",
                "--format", "--retries", "--build-jobs", "--cargo-profile", "-P", "--partition", "--final-status-level",
                "--status-level", "--failure-output", "--success-output", "--max-fail", "--run-ignored"}
CARGO_NAMED = {"--test", "--bin", "--example", "--bench", "-E", "--filter-expr", "--filterset"}
PYTEST_VALUES = {"-n", "-p", "-c", "-o", "-W", "-m", "-r", "--maxfail", "--tb", "--rootdir", "--junitxml", "--durations",
                 "--timeout", "--ignore", "--deselect", "--cov", "--cov-report", "--log-level", "--color", "--basetemp"}
JS_VALUES = {"-c", "--config", "--project", "--reporter", "--dir", "--root", "--workers", "-j", "--maxWorkers", "--pool",
             "--environment", "--shard", "--retries", "--retry", "--timeout", "--testTimeout", "--coverage.reporter",
             "--outputFile", "--output", "--mode", "--selectProjects", "--max-workers", "--minWorkers"}
JS_NAMED = {"-t", "--testNamePattern", "-g", "--grep", "--testPathPattern", "--testPathPatterns", "--changed", "--related",
            "--findRelatedTests", "--onlyChanged", "-o", "--onlyFailures", "--last-failed", "--only-changed"}
JS_RUNNERS = {"vitest", "jest", "playwright"}
PACKAGE_VALUES = {"--filter", "-F", "-C", "--dir", "--prefix", "--cwd", "--workspace"}
ENVIRONMENTS = {"uv", "poetry", "pipenv", "hatch", "pdm"}
ENVIRONMENT_VALUES = {"--with", "--extra", "--group", "--python", "-p", "--directory"}
PACKAGE_TESTS = re.compile(r"^(t|tests?|test:(all|unit|integration|e2e|ci|coverage|run))$")
SUITE_SCRIPTS = {"test.sh", "tests.sh", "test-all.sh", "test-backend.sh", "test-frontend.sh"}
WHOLE_DIRECTORY = re.compile(r"^(\./)?((\w+/)*tests?/?|\.|src/?)$")


def _arguments(args, valued, named=()):
    """(positional arguments, whether an option already names what to run)."""
    positional, chosen, index = [], False, 0
    while index < len(args):
        arg = args[index]
        option = arg.split("=", 1)[0]
        if option in named:
            chosen = True
        if arg.startswith("-"):
            index += 2 if "=" not in arg and (arg in valued or (arg in named and arg != "-o")) else 1
            continue
        positional.append(arg)
        index += 1
    return positional, chosen


def cargo_subcommand(args):
    """`args` from the subcommand on, without a +toolchain and global options."""
    return shell_commands.skip_options(args[1:] if args[:1] and args[0].startswith("+") else args, CARGO_VALUES)


def _cargo(args):
    args = cargo_subcommand(args)
    if args[:1] in (["test"], ["t"]):
        return _cargo_suite(args[1:])
    if args[:2] in (["nextest", "run"], ["nextest", "r"]):
        return _cargo_suite(args[2:])
    return False


def _cargo_suite(args):
    positional, chosen = _arguments(args, CARGO_VALUES, CARGO_NAMED)
    return not positional and not chosen


def _pytest(args):
    positional, chosen = _arguments(args, PYTEST_VALUES, {"-k", "--lf", "--last-failed"})
    return not chosen and all(WHOLE_DIRECTORY.match(path) for path in positional)


def _unittest(args):
    if args[:1] == ["discover"]:
        pattern = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-p", "--pattern")), "test*.py")
        return "-k" not in args and pattern in ("test*.py", "test_*.py", "*_test.py", "*.py")
    positional, chosen = _arguments(args, set(), {"-k"})
    return not positional and not chosen


def _javascript(name, args):
    if name == "playwright" and args[:1] != ["test"]:
        return False
    if name == "vitest" and args[:1] in (["related"], ["bench"], ["list"], ["init"]):
        return False
    if "-v" in args:  # the version, unlike pytest's verbose
        return False
    if args[:1] in (["run"], ["watch"], ["dev"], ["test"]):
        args = args[1:]
    positional, chosen = _arguments(args, JS_VALUES, JS_NAMED)
    return not positional and not chosen


def _package_manager(name, args):
    """npm, pnpm, yarn or bun: a `test` script, or a runner started through exec/dlx or directly."""
    args = shell_commands.skip_options(args, PACKAGE_VALUES)
    if args[:1] in (["exec"], ["dlx"], ["x"]):
        return _suite(shell_commands.skip_options(args[1:], PACKAGE_VALUES))
    if args[:1] in (["run"], ["run-script"]):
        args = shell_commands.skip_options(args[1:], PACKAGE_VALUES)
        if args and not PACKAGE_TESTS.match(args[0]):
            return False
    if not args or (args[0] == "t" and name != "npm"):
        return False
    if PACKAGE_TESTS.match(args[0]):
        return _javascript("", args[1:])
    return args[0] in JS_RUNNERS and _suite(args)


def _vite_plus(args):
    if args[:1] == ["test"]:
        return _javascript("vitest", args[1:])
    if args[:1] != ["run"]:
        return False
    args = shell_commands.skip_options(args[1:], PACKAGE_VALUES)
    return bool(args) and args[0].split("#")[-1] == "test" and _javascript("", args[1:])


def _go(args):
    if args[:1] != ["test"] or any(re.match(r"--?(run|bench)\b", a) for a in args):
        return False
    return any(a.endswith("...") for a in args)


def _python(args):
    module = args.index("-m") + 1 if "-m" in args[:4] else 0
    if not module or module >= len(args):
        return False
    return _suite(args[module:]) if args[module] in ("pytest", "unittest") else False


def _make(args):
    return any(a in ("test", "tests", "test-all") for a in args) and not any("=" in a for a in args)


def _suite(argv):
    """True when this simple command runs a whole suite."""
    if not argv:
        return False
    name, args = argv[0].rsplit("/", 1)[-1], argv[1:]
    if INFORMATIONAL & set(args):
        return False
    if name in ENVIRONMENTS and args[:1] == ["run"]:
        return _suite(shell_commands.skip_options(args[1:], ENVIRONMENT_VALUES))
    if name in ("npx", "bunx", "pnpx"):
        return _suite(shell_commands.skip_options(args, {"-p", "--package"}))
    if name in shell_commands.SHELLS and args:
        return args[0].rsplit("/", 1)[-1] in SUITE_SCRIPTS and _suite(args)
    if name in SUITE_SCRIPTS:
        return _cargo_suite(args)
    if name in JS_RUNNERS:
        return _javascript(name, args)
    if name in ("npm", "pnpm", "yarn", "bun"):
        return _package_manager(name, args)
    if re.fullmatch(r"python[\d.]*", name):
        return _python(args)
    rules = {"cargo": _cargo, "pytest": _pytest, "py.test": _pytest, "unittest": _unittest, "go": _go, "make": _make,
             "vp": _vite_plus}
    return name in rules and rules[name](args)


def broad_runs(text):
    """The whole-suite commands in `text` that carry no FSA_FULL_TESTS=1."""
    found, exported = [], False
    for command in shell_commands.parse(text):
        if shell_commands.program(command) == "export" and f"{OVERRIDE}=1" in command.argv:
            exported = True
        if not exported and command.assigns.get(OVERRIDE) != "1" and _suite(command.argv):
            found.append(" ".join(command.argv))
    return found


def listed_commands(prompt):
    """The commands under a test-runner prompt's `COMMANDS:` header, up to the next header."""
    match = re.search(r"^COMMANDS:[ \t]*(.*?)(?=^[A-Z][A-Z_ ]*:|\Z)", prompt, re.MULTILINE | re.DOTALL)
    lines = [re.sub(r"^\s*(?:\d+[.)]|[-*])\s+", "", line).strip() for line in (match[1] if match else "").splitlines()]
    return "\n".join(line.strip("`") for line in lines)


def refusal(text, repo):
    """Why `text` may not run in `repo`, or None."""
    if os.environ.get(OVERRIDE) == "1" or not team_conf.setting(repo, "test_scope", True):
        return None
    commands = broad_runs(text)
    if not commands:
        return None
    shown = "\n".join(f"  {command[:200]}" for command in commands[:5])
    return (f"[fullstack-agents] BLOCKED: this runs a whole test suite:\n{shown}\n"
            "Run only the tests for the files this session's tasks changed: name the test file, the test target or a test "
            "filter (cargo test -p x --test y, pytest tests/test_x.py, vitest run src/x.test.ts).\n"
            f"A full suite runs only when the user asks for it: then prefix the command with {OVERRIDE}=1.")
