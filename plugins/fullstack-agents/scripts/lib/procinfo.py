"""Process facts: read from /proc where it exists (Linux, unchanged), from psutil elsewhere (Windows, R265).

psutil is imported only on the non-/proc path, so Linux needs no third-party package."""
import os
import signal
import subprocess
from pathlib import Path

PROC = Path("/proc")


def _windows():
    return os.name == "nt"


def _has_proc():
    return not _windows() and (PROC / "self").is_dir()


def _psutil():
    try:
        import psutil
    except ImportError:
        raise RuntimeError("fullstack-agents needs psutil on this platform: run `python -m pip install psutil`") from None
    return psutil


def _ask(pid, method):
    """Call one psutil.Process method, mapping its errors onto OSError like a /proc read."""
    ps = _psutil()
    try:
        return getattr(ps.Process(int(pid)), method)()
    except ValueError:
        raise FileNotFoundError(f"no process {pid!r}") from None
    except ps.NoSuchProcess:
        raise FileNotFoundError(f"no process {pid}") from None
    except ps.AccessDenied:
        raise PermissionError(f"process {pid} is not readable") from None


def _stat_fields(pid):
    return (PROC / str(pid) / "stat").read_text().rsplit(")", 1)[-1].split()


def pids():
    if _has_proc():
        return [int(p.name) for p in PROC.iterdir() if p.name.isdigit()]
    return list(_psutil().pids())


def exists(pid):
    if _has_proc():
        return (PROC / str(pid)).exists()
    try:
        return _psutil().pid_exists(int(pid))
    except ValueError:
        return False


def owned_by_me(pid):
    """True when `pid` runs as this user; False when it is gone or unreadable."""
    try:
        if _has_proc():
            return (PROC / str(pid)).stat().st_uid == os.getuid()
        return _ask(pid, "username") == _psutil().Process().username()
    except OSError:
        return False


def start_time(pid):
    """A per-boot start stamp that differs for a reused pid: Linux clock ticks, Windows creation time in ms.
    Raises FileNotFoundError when the process is gone, another OSError when it is unreadable."""
    if _has_proc():
        fields = _stat_fields(pid)
        return int(fields[19]) if len(fields) > 19 else None
    return round(_ask(pid, "create_time") * 1000)


def started_at(pid):
    """Wall-clock start in epoch seconds; None when unreadable."""
    try:
        if _has_proc():
            boot = next(int(line.split()[1]) for line in (PROC / "stat").read_text().splitlines()
                        if line.startswith("btime "))
            return boot + int(_stat_fields(pid)[19]) / os.sysconf("SC_CLK_TCK")
        return float(_ask(pid, "create_time"))
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def parent(pid):
    """Parent pid, or None when the process is gone or unreadable."""
    try:
        if _has_proc():
            return int(_stat_fields(pid)[1])
        return _ask(pid, "ppid")
    except (OSError, ValueError, IndexError):
        return None


def cmdline(pid):
    """argv as a list of str, or None when the process is gone or unreadable."""
    try:
        if _has_proc():
            raw = (PROC / str(pid) / "cmdline").read_bytes().decode("utf-8", "replace")
            return raw.split("\0")[:-1] if raw.endswith("\0") else raw.split("\0")
        return list(_ask(pid, "cmdline"))
    except OSError:
        return None


def environ(pid):
    """Environment entries as b"KEY=VALUE", or None when the environment is hidden."""
    try:
        if _has_proc():
            return (PROC / str(pid) / "environ").read_bytes().split(b"\0")
        return [f"{k}={v}".encode() for k, v in _ask(pid, "environ").items()]
    except OSError:
        return None


def env_value(pid, name):
    prefix = f"{name}=".encode()
    return next((e[len(prefix):].decode() for e in environ(pid) or () if e.startswith(prefix)), "")


def cwd(pid):
    try:
        if _has_proc():
            return os.readlink(PROC / str(pid) / "cwd")
        return _ask(pid, "cwd")
    except OSError:
        return ""


def open_paths(pid):
    """Paths of the files `pid` holds open, or None when they are unreadable."""
    try:
        if _has_proc():
            return [os.readlink(fd) for fd in (PROC / str(pid) / "fd").iterdir()]
        return [f.path for f in _ask(pid, "open_files")]
    except OSError:
        return None


def process_group(pid):
    """POSIX process group id, or None (gone, or Windows, which has no process groups)."""
    if _windows():
        return None
    try:
        return os.getpgid(pid)
    except OSError:
        return None


# Windows creation flags, spelled out because subprocess defines them only on Windows.
CREATE_NEW_PROCESS_GROUP = 0x00000200
DETACHED_PROCESS = 0x00000008


def detached():
    """Popen keyword arguments that start a child in its own session (POSIX) or process group (Windows)."""
    if _windows():
        return {"creationflags": CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS}
    return {"start_new_session": True}


def kill_tree(pid):
    """Kill a child started with detached() and everything it started."""
    if _windows():
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)
        return
    os.killpg(os.getpgid(pid), signal.SIGKILL)
