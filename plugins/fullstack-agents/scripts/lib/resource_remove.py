"""Removes exactly one approved thing, and only while it is still that thing. Nothing here uses a force flag."""
import os
import secrets
import select
import shutil
import signal
import stat
import subprocess
from pathlib import Path

import procinfo
from resource_inspect import DELETE, LEFTOVER, STOP

FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
STOP_SECONDS = 10


class Changed(OSError):
    """What is there now is not what was approved; it was left as it is."""


def perform(argv, native, changed):
    """Run one approved step. `native` is the identity that was approved, `changed(target)` asks anew why it may not go, or ''."""
    if argv[0] == DELETE:
        delete(argv[1], native, changed)
    elif argv[0] == STOP:
        stop(argv[1])
    else:
        if reason := changed(argv[-1]):
            raise Changed(reason)
        done = subprocess.run(argv, capture_output=True, text=True, timeout=600, check=False)
        if done.returncode:
            raise OSError(f"{' '.join(argv[:3])} failed: {(done.stderr or done.stdout).strip()[-200:]}")


def _open_folder(path):
    """A directory opened one component at a time, so that no swapped-in link can redirect it."""
    folder = os.open("/", FOLDER)
    for part in Path(path).parts[1:]:
        try:
            inner = os.open(part, FOLDER, dir_fd=folder)
        finally:
            os.close(folder)
        folder = inner
    return folder


def _identity(name, folder):
    st = os.stat(name, dir_fd=folder, follow_symlinks=False)
    return f"{st.st_dev}:{st.st_ino}", stat.S_ISDIR(st.st_mode)


def _put_back(aside, name, folder, is_dir):
    """Give a directory or file its name back without replacing anything that took the name meanwhile."""
    if is_dir:
        os.rename(aside, name, src_dir_fd=folder, dst_dir_fd=folder)  # fails on a file or a directory with content
    else:
        os.link(aside, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
        os.unlink(aside, dir_fd=folder)


def delete(path, native, changed):
    """Move the approved directory or file aside inside its own folder, check it again there, then delete it."""
    if not shutil.rmtree.avoids_symlink_attacks:
        raise OSError("this system cannot delete a directory safely while others may change it")
    path, folder = Path(path), _open_folder(Path(path).parent)
    try:
        found, is_dir = _identity(path.name, folder)
        if found != native:
            raise Changed("something else is at this path now")
        aside = f"{LEFTOVER}{os.getpid()}-{secrets.token_hex(4)}"
        os.rename(path.name, aside, src_dir_fd=folder, dst_dir_fd=folder)
        try:
            if _identity(aside, folder)[0] != native:
                raise Changed("something else took this path at the last moment")
            if reason := changed(str(path.parent / aside)):
                raise Changed(reason)
            if is_dir:
                shutil.rmtree(aside, dir_fd=folder)
            else:
                os.unlink(aside, dir_fd=folder)
        except BaseException as error:
            try:
                _put_back(aside, path.name, folder, is_dir)
            except OSError:
                raise OSError(f"{error}; what is left is at {path.parent / aside}") from error
            raise
    finally:
        os.close(folder)


def stop(identity):
    """Ask one exact process to end. A reused pid is another process and is never signalled; nothing is killed."""
    pid, _, start = identity.partition(":")
    if not hasattr(os, "pidfd_open"):  # some builds of Python, such as those of uv; a plain `kill` could meet another process
        raise OSError(f"this Python cannot stop exactly one process: end {pid} by hand, or run this with the Python of the system")
    handle = os.pidfd_open(int(pid))
    try:
        if str(procinfo.start_time(int(pid))) != start:
            raise Changed("another process has this pid now")
        signal.pidfd_send_signal(handle, signal.SIGTERM)
        if not select.select([handle], [], [], STOP_SECONDS)[0]:
            raise OSError(f"it still runs {STOP_SECONDS} s after SIGTERM")
    finally:
        os.close(handle)
