"""What a `cp` or `rsync` on this host adds to a filesystem: which files it writes, to which places, and the room that takes while it runs.

Only a plain copy is measured: all its options are known here, no link lies in the target where it writes, and its list of files is not very long. Of any other one
nobody can tell where it writes and how much; it counts as all that the sources hold."""
import glob
import itertools
import os
import re
import stat
import time
from dataclasses import dataclass, replace
from pathlib import Path

import resource_containers
import resource_disk
import resource_patterns
import resource_restore
import shell_commands

MAX_FILES = 20000  # of one pattern; of a longer list the whole folder counts
SECONDS = 0.5  # a copy that takes longer to measure counts as too large to know
SLOW = "it is too large to measure quickly"
LINKED = "a link lies in the target"
RARE = "only plain copies are measured, not one with such options, with links in the target or with a very long list of files"
CP_LONG = ("--archive", "--attributes-only", "--backup", "--copy-contents", "--debug", "--dereference", "--force", "--help", "--interactive", "--keep-directory-symlink", "--link",
           "--no-clobber", "--no-dereference", "--no-preserve", "--no-target-directory", "--one-file-system", "--parents", "--preserve", "--recursive", "--reflink",
           "--remove-destination", "--sparse", "--strip-trailing-slashes", "--suffix", "--symbolic-link", "--target-directory", "--update", "--verbose", "--version")
VALUED = {"cp": {"-t", "--target-directory", "-S", "--suffix", "--sparse", "--no-preserve"},
          "rsync": {"-e", "--rsh", "-f", "--filter", "-T", "--temp-dir", "-B", "--block-size", "-M", "--remote-option", "--exclude", "--include", "--exclude-from",
                    "--include-from", "--files-from", "--info", "--debug", "--log-file", "--log-file-format", "--out-format", "--bwlimit", "--chmod", "--chown",
                    "--partial-dir", "--backup-dir", "--suffix", "--timeout", "--contimeout", "--max-size", "--min-size", "--max-delete", "--max-alloc",
                    "--link-dest", "--copy-dest", "--compare-dest", "--rsync-path", "--password-file", "--port", "--modify-window", "--compress-level",
                    "--compress-choice", "--checksum-choice", "--checksum-seed", "--skip-compress", "--usermap", "--groupmap", "--stop-after", "--stop-at"}}
IDLE = {"cp": {"--help", "--version", "--attributes-only"}, "rsync": {"-n", "--dry-run", "--list-only", "--help", "--version"}}  # with these nothing is written
# with these less than all of the source is written
PARTLY = {"cp": {"-n", "-u", "-l", "-s", "-x", "--no-clobber", "--update", "--link", "--symbolic-link", "--one-file-system"},
          "rsync": {"-u", "-C", "-F", "-f", "-x", "--update", "--cvs-exclude", "--filter", "--one-file-system", "--exclude", "--exclude-from", "--include", "--include-from",
                    "--files-from", "--existing", "--ignore-non-existing", "--ignore-existing", "--max-size", "--min-size", "--link-dest", "--copy-dest", "--compare-dest"}}
NO_DATA = {"-l", "-s", "--link", "--symbolic-link", "--reflink"}  # of `cp`: the files share what is there
KEEPS_LINKS = {"-K", "--keep-dirlinks", "--keep-directory-symlink"}  # a link in the target may lead to any filesystem
DEEP = {"cp": {"-r", "-R", "-a", "--recursive", "--archive"}, "rsync": {"-r", "-a", "--recursive", "--archive"}}
NAMED_PLACE = {"cp": {"--parents"}, "rsync": {"-R", "--relative"}}  # the place of a file is its name as it was written
RSYNC_FOLLOWS = {"-L", "--copy-links", "-k", "--copy-dirlinks", "--copy-unsafe-links"}
CP_LINKS = {"-L": "all", "--dereference": "all", "-H": "named", **dict.fromkeys(("-P", "--no-dereference", "-d", "-a", "--archive"), "")}  # the last one counts
ONE_FILE = {"cp": {"-a", "-d", "--archive"}, "rsync": {"-H", "--hard-links"}}  # names of one file stay names of one file
# the other options of a plain copy
HARMLESS = {"cp": {"-f", "-i", "-p", "-T", "-t", "-v", "-H", "-P", "--debug", "--force", "--interactive", "--no-dereference", "--no-preserve", "--no-target-directory",
                   "--preserve", "--reflink", "--remove-destination", "--sparse", "--strip-trailing-slashes", "--target-directory", "--verbose"},
            "rsync": {*(f"-{letter}" for letter in "lptgoDAXUNEOJWvqhzPimySI"), "--links", "--perms", "--times", "--group", "--owner", "--devices", "--specials", "--acls",
                      "--xattrs", "--atimes", "--crtimes", "--executability", "--omit-dir-times", "--omit-link-times", "--whole-file", "--verbose", "--quiet",
                      "--human-readable", "--compress", "--partial", "--progress", "--itemize-changes", "--prune-empty-dirs", "--sparse", "--ignore-times", "--size-only",
                      "--stats", "--info", "--bwlimit", "--chmod", "--chown", "--numeric-ids", "--out-format",
                      "--log-file", "--timeout", "--del", "--delete", "--delete-before", "--delete-during", "--delete-delay", "--delete-after", "--delete-excluded", "--force",
                      "--mkpath", "--no-owner", "--no-group", "--no-perms", "--no-times", "--no-o", "--no-g", "--no-p", "--no-t"}}
ASIDE = {"-T", "--temp-dir", "--partial-dir", "--backup-dir"}  # other folders that `rsync` fills


class Whole(str):
    """A folder that stands for all files in it, and for what the links in it lead to."""


def _full(option):
    """A long option of `cp`, which takes any clear beginning of it, as a whole."""
    found = [name for name in CP_LONG if option.startswith("--") and name.startswith(option)]
    return found[0] if len(found) == 1 else option


@dataclass
class Copy:
    """`follow`: which symbolic links are copied as what they lead to: "" none, "named" those on the command line, "all"."""
    sync: bool
    follow: str
    used: set
    filled: bool = False  # holes in a file are written
    links: bool = False  # names of one file stay names of one file
    sure: bool = False  # it is a plain copy
    pairs: tuple = ()  # (source, its place)
    partly: bool = False  # less than all of the sources is written
    elsewhere: frozenset = frozenset()  # other filesystems below the place, which are measured by themselves

    def has(self, sets):
        return bool(self.used & sets["rsync" if self.sync else "cp"])

    def leads(self, link):
        """Whether a link on the command line is surely copied as what it leads to."""
        return self.follow and ("--copy-unsafe-links" not in self.used or bool(self.used & RSYNC_FOLLOWS - {"--copy-unsafe-links"}) or link.endswith("/"))

    def replaces(self, link):
        """Whether a target that is a link may be replaced itself, where else the file behind it is written. An option that is not known here may do that."""
        if os.path.isdir(link):
            return bool(self.used & {"-T", "--no-target-directory"}) and not self.sync
        return self.sync or not self.knows() or "--remove-destination" in self.used or not os.access(link, os.W_OK)

    def knows(self):
        kind, more = ("rsync", RSYNC_FOLLOWS) if self.sync else ("cp", set(CP_LINKS))
        return self.used <= more.union(*(sets[kind] for sets in (HARMLESS, DEEP, ONE_FILE)))


def options(command):
    """(the options with their values, the other words) of a `cp` or `rsync`."""
    name = shell_commands.program(command)
    whole = _full if name == "cp" else str
    given, plain = resource_containers.mixed(command.argv[1:], lambda option: whole(option) in VALUED[name])
    return [(whole(option), value) for option, value in given], plain


def read(name, given):
    """How a copy with these options treats what it finds."""
    used, sync = {option for option, _ in given}, name == "rsync"
    if sync:
        follow = "all" if used & RSYNC_FOLLOWS else ""
    else:
        follow = next((CP_LINKS[option] for option, _ in reversed(given) if option in CP_LINKS), "" if used & DEEP[name] else "named")
    copy = Copy(sync, follow, used)
    copy.sure, copy.partly = copy.knows(), partial(name, given)
    sparse = bool(used & {"-S", "--sparse"}) if sync else all(value in ("auto", "always") for option, value in given if option == "--sparse")
    copy.filled = not sparse
    copy.links = bool(used & ONE_FILE[name] or any(option == "--preserve" and re.search("links|all", value) for option, value in given))
    return copy


def partial(name, given):
    return any(option in PARTLY[name] or option == "--reflink" and value in ("", "always") for option, value in given)


def _spread(copy, folder):
    """[(what counts there, its place)] of `folder` and of every other filesystem mounted below it that gets a part."""
    mounts = resource_disk.mounts(folder) if copy.has(DEEP) or copy.has(NAMED_PLACE) else []
    parts = {folder: [], **{mount: [] for mount in mounts}}
    for source, place in copy.pairs:
        inside = [mount for mount in mounts if f"{place}/".startswith(f"{mount}/")]
        parts[max(inside, key=len, default=folder)].append((source, place))
        for mount in mounts:
            part = os.path.join(source, mount[len(place.rstrip("/")) + 1:])
            if mount not in inside and mount.startswith(place.rstrip("/") + "/") and os.path.exists(part):
                parts[mount].append((part, mount))
    return [(replace(copy, pairs=tuple(own), elsewhere=frozenset(mounts) - {at}), at) for at, own in parts.items() if own or at == folder]


def _filesystems(paths):
    """One of the paths for each filesystem."""
    return list({resource_disk.device(path): path for path in paths}.values())


def places(copy, given, target, folders):
    """[(what counts there, its place)] of all filesystems a copy to `target` may fill: those of the target, and the other folders an `rsync` uses, which may
    get all sources or, for a backup, all that is in the target. `folders`: the paths that an option may name."""
    found = _spread(copy, target)
    for option, value in given if copy.sync else ():
        for path in folders(value) if option in ASIDE and value else ():
            found += _spread(replace(copy, follow="", pairs=((target, path),)), path) if option == "--backup-dir" else [(copy, path)]
    return found


def pairs(copy, sources, target, into, several):
    """[(source, its place)] of the files named on the command line. `into`: the target is a folder by an option."""
    kind = "rsync" if copy.sync else "cp"
    below = into or several or os.path.isdir(target) and (copy.sync or not copy.used & {"-T", "--no-target-directory"})
    found = []
    for text, source in sources:
        name = os.path.basename(text.rstrip("/"))
        if not copy.used & DEEP[kind] and os.path.isdir(source) and not isinstance(source, Whole):
            continue
        folder = copy.sync and os.path.isdir(source)  # `rsync` puts a folder into the target also when that is new
        if copy.has(NAMED_PLACE):
            place = os.path.join(target, (text.rpartition("/./")[2] if copy.sync else text).lstrip("/"))
        else:
            whole = name in ("", ".", "..") or copy.sync and text.endswith("/")
            place = os.path.join(target, name) if (below or folder) and not whole else target
        found.append((source, os.path.normpath(place)))
    return found


def matched(text):
    """The files that an absolute word with a pattern means, as the shell writes them; the word itself when it is a name, and the folder when
    there are too many."""
    if os.path.lexists(text) or not resource_patterns.GLOB.search(text):
        return [text]
    parts = text.split("/")
    known = next(at for at in range(len(parts), 0, -1) if os.path.lexists("/".join(parts[:at]) or "/"))
    pattern = "/".join([glob.escape("/".join(parts[:known])), resource_patterns.normal("/".join(parts[known:]))])
    found = list(itertools.islice(glob.iglob(pattern), MAX_FILES + 1))
    return found if len(found) <= MAX_FILES else [Whole("/".join(parts[:known]) + "/.")]


def _old(copy, found, place):
    """(whether the file at `place` is left as it is, the bytes that become free when it is replaced)."""
    try:
        there = os.lstat(place)
    except OSError:
        return False, 0
    if not stat.S_ISREG(there.st_mode) or not copy.sure:
        return False, 0
    same = there.st_size == found.st_size and ("--size-only" in copy.used or int(there.st_mtime) == int(found.st_mtime))
    if copy.sync and same and not copy.used & {"-I", "--ignore-times"}:
        return True, 0
    kept = there.st_nlink > 1 and (copy.sync or copy.links or "--remove-destination" in copy.used)  # a second name may keep it
    return False, 0 if kept else there.st_blocks * 512


def needs(copy, limit):
    """(the most bytes a plain copy may need at any time, counted until they pass `limit`; why that is not reliable, or ""). Every name of a shared file counts.
    Of another copy all that its sources hold."""
    total, replaced, hidden, end = 0, 0, False, time.monotonic() + SECONDS
    todo = []  # (source, place, whether it counts as what it leads to, whether all below it does)
    for source, place in copy.pairs:
        below = copy.follow == "all" or isinstance(source, Whole)
        todo.append((source, place, bool(copy.follow) or below, below))
    while todo and total + replaced <= limit and time.monotonic() <= end:
        source, place, follow, below = todo.pop()
        if place in copy.elsewhere:
            continue
        try:
            found = os.stat(source, follow_symlinks=follow)
            if stat.S_ISDIR(found.st_mode):
                todo += [(entry.path, os.path.join(place, entry.name), below, below) for entry in os.scandir(source)]
        except OSError as error:
            hidden = hidden or not isinstance(error, FileNotFoundError)
            continue
        if copy.sure and os.path.islink(place) and not stat.S_ISLNK(found.st_mode):
            return total, LINKED
        if not stat.S_ISREG(found.st_mode):
            continue
        stays, free = _old(copy, found, place)
        if stays:
            continue
        size = max(found.st_blocks * 512, found.st_size if copy.filled or not copy.sure else 0)
        total += max(0, size - free)
        if copy.sync:  # the old file goes only when the new one is complete
            replaced = max(replaced, min(free, size))
    over = total + replaced > limit
    return total + replaced, SLOW if todo and not over else "a part of it cannot be read" if hidden and not over else ""


def rare(copy, limit):
    """Why nobody can tell what a copy that is not plain needs, or "" when its sources hold no more than `limit` bytes."""
    size, why = needs(replace(copy, sure=False), limit)
    return RARE if size > limit or why or "--backup-dir" in copy.used else ""


def large(sources, limit):
    """Whether a copy, or files and folders (a link as itself), hold more than `limit` bytes, or are too large to measure quickly."""
    if isinstance(sources, Copy):
        size, why = needs(sources, limit)
        return size > limit or why == SLOW
    total, end, todo = 0, time.monotonic() + SECONDS, list(sources)
    while todo:
        path = todo.pop()
        try:
            total += os.lstat(path).st_blocks * 512
            if os.path.isdir(path) and not os.path.islink(path):
                todo += [entry.path for entry in os.scandir(path)]
        except OSError:
            continue
        if total > limit or time.monotonic() > end:
            return True
    return False


class Copies:
    """What the reader of a command line does with `cp` and `rsync`."""

    def _copy(self, command):
        name = shell_commands.program(command)
        given, plain = options(command)
        into = next((value for option, value in given if name == "cp" and option in ("-t", "--target-directory")), "")
        names, end = (plain, into) if into else (plain[:-1], plain[-1] if plain else "")
        copy = read(name, given)
        remote = [raw for raw in plain if copy.sync and re.match(r"[^/]*:", raw)]
        if not names or not end or end in remote or copy.has(IDLE):
            return
        target, deep = self.context.named(end, command.scope), copy.sync or copy.has(DEEP)
        if target is None or remote:
            self.unclear += [("only the shell knows its target", "") if target is None else ("its sources are on another machine", target)] if deep else []
            return
        if resource_restore.DEVICE.match(target):
            return
        links = [target] if os.path.islink(target) and copy.replaces(target) else []
        target, sources = os.path.realpath(target), {raw: self._as_written(raw, command) for raw in names}
        named = [pair for raw in names for pair in sources[raw]]
        copy.pairs = pairs(copy, named, target, bool(into), len(named) > 1)
        links += [place for source, place in copy.pairs if os.path.islink(place) and (copy.follow or not os.path.islink(source))]
        copy.sure = copy.sure and not links and not any(isinstance(source, Whole) for source, _ in copy.pairs)
        found = places(copy, given, target, lambda value: self._beside(value, target, command))
        aside = [(copy, place) for place in _filesystems(place for link in links for place in (os.path.dirname(link), os.path.realpath(link)))]  # it may go to either
        if not (copy.partly and not copy.sync and copy.used & NO_DATA):
            self.sized += [(None, each, place) for each, place in (found if copy.sure else [(copy, target), *found[1:], *aside])]
        if not copy.has(DEEP):
            return
        if copy.used & KEEPS_LINKS:
            self.unclear.append(("links in the target may lead it to another filesystem", target))
        if any(not os.path.lexists(path) for raw in names for _, path in sources[raw] or [("", "")]):
            self.unclear.append(("a source is not there yet, or only the shell knows it", target))
        self.bulk += [(replace(each, sure=False), place) for each, place in found + aside]  # at STOP a copy of any kind counts as all that its sources hold
        if others := [str(path) for raw in names if not sources[raw] for path in self._paths(raw, command)]:
            self.bulk.append((others, target))
        for source, place in copy.pairs:
            if not isinstance(source, Whole) and (copy.leads(source) or not os.path.islink(source)) and os.path.exists(os.path.join(source, ".git")):
                self._new_path("clone", Path(os.path.realpath(place)), f"copy of {os.path.basename(os.path.realpath(source))}", **{"class": "temporary"})

    def _beside(self, raw, target, command):
        """The folders that an option of `rsync` may mean: one without a `/` in front lies below the target, or beside it when that is a file."""
        bases = [target] if os.path.isdir(target) else [target, os.path.dirname(target)]
        folders = [folder for text in self.operands.words(raw, command)
                   for folder in ([self.context.named(text, command.scope)] if text.startswith(("/", "~", "$")) else [os.path.join(base, text) for base in bases])]
        if not folders or None in folders:
            self.unclear.append((f"only the shell knows the folder {raw}", ""))
            return []
        return list(dict.fromkeys(map(os.path.realpath, folders)))

    def _as_written(self, raw, command):
        """[(as the shell writes it, its absolute path)] of the files a word means. No `..` or link in it is resolved; what only the shell knows is left out."""
        found = []
        for text in dict.fromkeys(self.operands.words(raw, command)):
            path = self.context.named(text, command.scope)
            if path is None:
                continue
            cut = len(path) - len(text) if path.endswith(text) else 0
            found += [(each[cut:], each) for each in matched(path)]
        return found
