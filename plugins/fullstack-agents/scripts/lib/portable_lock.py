"""Exclusive file lock on an open stream: fcntl.flock on POSIX, msvcrt.locking on Windows (R265)."""
import os
import time
from contextlib import contextmanager

POLL_S = 0.05


def _windows():
    return os.name == "nt"


def _try_lock(stream):
    """Take the lock without waiting; False when another holder has it."""
    if _windows():
        import msvcrt
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def acquire(stream, timeout=None):
    """Hold an exclusive lock on `stream`. timeout None waits forever; otherwise TimeoutError after `timeout` s."""
    if timeout is None and not _windows():
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX)
        return
    deadline = None if timeout is None else time.monotonic() + timeout
    while not _try_lock(stream):
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("file lock timed out")
        time.sleep(POLL_S)


def release(stream):
    if _windows():
        import msvcrt
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl
    fcntl.flock(stream, fcntl.LOCK_UN)


@contextmanager
def held(stream, timeout=None):
    acquire(stream, timeout)
    try:
        yield stream
    finally:
        release(stream)
