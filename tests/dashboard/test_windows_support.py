"""R265: the Windows branches of the file lock, process facts, kill tree, ConPTY terminal and upload staging,
exercised on Linux with the platform switch patched and fake msvcrt / psutil / winpty modules."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "plugins/fullstack-agents/scripts/lib"
sys.path.insert(0, str(LIB))
import herdr_web
import portable_lock
import procinfo

_loader = SourceFileLoader("fsa_dashboard_windows", str(REPO / "plugins/fullstack-agents/scripts/fsa-dashboard"))
dash = importlib.util.module_from_spec(importlib.util.spec_from_loader("fsa_dashboard_windows", _loader))
_loader.exec_module(dash)


def fake_msvcrt(held):
    """msvcrt.locking that fails while `held` names the file's lock byte."""
    calls = []

    def locking(fd, mode, size):
        calls.append((mode, size))
        if mode == module.LK_NBLCK:
            if held:
                raise OSError(36, "Resource deadlock avoided")
            held.add(fd)
        elif mode == module.LK_UNLCK:
            held.discard(fd)

    module = types.SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=locking, calls=calls)
    return module


class PortableLockTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="fsa-lock-")
        self.path = Path(self.dir.name) / "x.lock"

    def tearDown(self):
        self.dir.cleanup()

    def test_posix_second_holder_times_out_then_gets_the_lock_after_release(self):
        with open(self.path, "a") as first, open(self.path, "a") as second:
            portable_lock.acquire(first)
            with self.assertRaises(TimeoutError):
                portable_lock.acquire(second, timeout=0.1)
            portable_lock.release(first)
            with portable_lock.held(second, timeout=1):
                pass

    def test_windows_locks_byte_zero_and_waits_for_the_holder(self):
        held = set()
        msvcrt = fake_msvcrt(held)
        with patch.dict(sys.modules, {"msvcrt": msvcrt}), patch.object(portable_lock, "_windows", return_value=True), \
                open(self.path, "a") as first, open(self.path, "a") as second:
            portable_lock.acquire(first)
            self.assertEqual(msvcrt.calls[-1], (msvcrt.LK_NBLCK, 1))
            with self.assertRaises(TimeoutError):
                portable_lock.acquire(second, timeout=0.1)
            portable_lock.release(first)
            self.assertEqual(msvcrt.calls[-1], (msvcrt.LK_UNLCK, 1))
            with portable_lock.held(second, timeout=1):
                self.assertEqual(held, {second.fileno()})
            self.assertEqual(held, set())


class FakeProcess:
    TABLE: ClassVar[dict] = {
        10: {"ppid": 1, "cmdline": ["C:\\bin\\claude.exe", "-p"], "environ": {"HERDR_PANE_ID": "p7", "A": "1"},
             "cwd": "C:\\work", "create_time": 1700000000.1234, "username": "me", "open_files": ["C:\\x\\a.jsonl"]},
        11: {"ppid": 10, "cmdline": ["node"], "environ": None, "cwd": None, "create_time": 1.0, "username": "other",
             "open_files": None},
    }

    def __init__(self, pid=None):
        if pid is None:
            pid = 10
        if pid not in self.TABLE:
            raise FakePsutil.NoSuchProcess(pid)
        self.facts = self.TABLE[pid]

    def __getattr__(self, name):
        value = self.facts[name]

        def call():
            if value is None:
                raise FakePsutil.AccessDenied()
            if name == "open_files":
                return [types.SimpleNamespace(path=p) for p in value]
            return value
        return call


class FakePsutil(types.ModuleType):
    class Error(Exception):
        pass

    class NoSuchProcess(Error):
        pass

    class AccessDenied(Error):
        pass

    Process = FakeProcess

    @staticmethod
    def pids():
        return sorted(FakeProcess.TABLE)

    @staticmethod
    def pid_exists(pid):
        return pid in FakeProcess.TABLE


class ProcinfoWindowsTests(unittest.TestCase):
    def setUp(self):
        patches = [patch.dict(sys.modules, {"psutil": FakePsutil("psutil")}),
                   patch.object(procinfo, "_windows", return_value=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_facts_come_from_psutil(self):
        self.assertEqual(procinfo.pids(), [10, 11])
        self.assertEqual(procinfo.parent(11), 10)
        self.assertEqual(procinfo.cmdline(10), ["C:\\bin\\claude.exe", "-p"])
        self.assertEqual(procinfo.start_time(10), 1700000000123)
        self.assertEqual(procinfo.env_value(10, "HERDR_PANE_ID"), "p7")
        self.assertIn(b"A=1", procinfo.environ(10))
        self.assertEqual(procinfo.cwd(10), "C:\\work")
        self.assertEqual(procinfo.open_paths(10), ["C:\\x\\a.jsonl"])
        self.assertTrue(procinfo.owned_by_me(10))
        self.assertFalse(procinfo.owned_by_me(11))
        self.assertIsNone(procinfo.process_group(10))

    def test_gone_hidden_and_non_numeric_pids_read_as_absent(self):
        self.assertIsNone(procinfo.environ(11))
        self.assertEqual(procinfo.cwd(11), "")
        self.assertIsNone(procinfo.open_paths(11))
        self.assertIsNone(procinfo.parent(99))
        self.assertIsNone(procinfo.cmdline(99))
        self.assertFalse(procinfo.exists("not-a-pid"))
        self.assertEqual(procinfo.env_value("not-a-pid", "HERDR_PANE_ID"), "")
        with self.assertRaises(FileNotFoundError):
            procinfo.start_time(99)
        with patch.dict(FakeProcess.TABLE[11], {"create_time": None}), self.assertRaises(PermissionError):
            procinfo.start_time(11)

    def test_missing_psutil_names_the_install_command(self):
        with patch.dict(sys.modules, {"psutil": None}), self.assertRaisesRegex(RuntimeError, "pip install psutil"):
            procinfo.pids()

    def test_detached_and_kill_tree_use_windows_process_groups(self):
        flags = procinfo.detached()["creationflags"]
        self.assertTrue(flags & procinfo.CREATE_NEW_PROCESS_GROUP and flags & procinfo.DETACHED_PROCESS)
        with patch.object(procinfo.subprocess, "run") as run:
            procinfo.kill_tree(4242)
        self.assertEqual(run.call_args.args[0], ["taskkill", "/F", "/T", "/PID", "4242"])


class ProcinfoLinuxTests(unittest.TestCase):
    def test_proc_facts_match_this_process(self):
        me = os.getpid()
        self.assertIn(me, procinfo.pids())
        self.assertEqual(procinfo.parent(me), os.getppid())
        self.assertEqual(procinfo.cwd(me), os.getcwd())
        self.assertTrue(procinfo.owned_by_me(me))
        self.assertIsInstance(procinfo.start_time(me), int)
        self.assertEqual(procinfo.cmdline(me)[0], Path(f"/proc/{me}/cmdline").read_bytes().split(b"\0")[0].decode())
        # /proc environ is the exec-time environment, so probe a variable inherited at start.
        self.assertEqual(procinfo.env_value(me, "PATH"), os.environ["PATH"])
        self.assertEqual(procinfo.detached(), {"start_new_session": True})


class ConPtyTerminalTests(unittest.TestCase):
    def test_reads_skip_keepalives_and_eof_ends_the_stream(self):
        process = types.SimpleNamespace(reads=["", "héllo", EOFError()], written=[], size=None)

        def read(_size):
            item = process.reads.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        process.read = read
        process.write = process.written.append
        process.setwinsize = lambda rows, cols: setattr(process, "size", (rows, cols))
        term = herdr_web.ConPtyTerminal(process)
        self.assertEqual(term.read(), "héllo".encode())
        self.assertEqual(term.read(), b"")
        term.write(b"ls\r")
        herdr_web.apply_control(term, b'{"type":"resize","cols":120,"rows":40}')
        self.assertEqual((process.written, process.size), (["ls\r"], (40, 120)))

    def test_terminal_problem_names_pywinpty_only_on_windows_without_it(self):
        self.assertEqual(herdr_web.terminal_problem(), "")
        with patch.object(herdr_web, "os", types.SimpleNamespace(name="nt")):
            with patch.dict(sys.modules, {"winpty": None}):
                self.assertIn("pip install pywinpty", herdr_web.terminal_problem())
            with patch.dict(sys.modules, {"winpty": types.ModuleType("winpty")}):
                self.assertEqual(herdr_web.terminal_problem(), "")


class DashboardWindowsTests(unittest.TestCase):
    def test_rollout_paths_match_on_both_separators(self):
        self.assertTrue(dash.is_rollout("/home/u/.codex/sessions/2026/12/08/rollout-1.jsonl"))
        self.assertFalse(dash.is_rollout("/home/u/.codex/sessions"))
        self.assertFalse(dash.is_rollout("/home/u/.codex/other/rollout-1.jsonl"))

    def test_windows_upload_lands_in_a_private_temp_folder_with_a_safe_name(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(dash.tempfile, "tempdir", tmp):
            old = Path(tmp) / "fsa-dashboard-uploads" / "stale.txt"
            old.parent.mkdir()
            old.write_text("x")
            os.utime(old, (1, 1))
            path = dash.stage_upload_windows(b"data", "..\\evil name.txt")
            self.assertEqual(path.read_bytes(), b"data")
            self.assertRegex(path.name, r"^[0-9a-f]{8}-evil_name\.txt$")
            self.assertFalse(old.exists())

    def test_claude_tmp_root_has_no_uid_on_windows(self):
        with patch.dict(os.environ, {"CLAUDE_CODE_TMPDIR": "/t"}):
            self.assertEqual(dash.claude_tmp_root(), Path("/t") / f"claude-{os.getuid()}")
            with patch.object(dash, "os", types.SimpleNamespace(name="nt", environ=os.environ)):
                self.assertEqual(dash.claude_tmp_root(), Path("/t") / "claude")


if __name__ == "__main__":
    unittest.main()
