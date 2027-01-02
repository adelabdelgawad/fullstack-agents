"""The disk limits by capacity and kind of filesystem, the room that is left, and where a link below a container's mount leads."""
import itertools
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resource_hooks import FakeDocker, HookCase  # noqa: E402

import resource_containers  # noqa: E402
import resource_copies  # noqa: E402
import resource_disk  # noqa: E402
import resource_hooks as hooks  # noqa: E402

GIB = resource_disk.GIB
VOLUME = resource_disk.volume


def measured(total, used, kind="ext4", memory=None, path="/", reserved=0, **setting):
    """The row of a filesystem of `total` GiB with `used` GiB in use and `reserved` GiB for root only."""
    stat = mock.Mock(f_frsize=4096, f_blocks=int(total * GIB / 4096), f_bfree=int((total - used) * GIB / 4096), f_bavail=int((total - used - reserved) * GIB / 4096))
    with mock.patch.multiple(resource_disk, _kind=lambda _: kind, _memory=lambda: memory), mock.patch("os.statvfs", lambda _: stat), \
            mock.patch.dict(os.environ, {f"KC_AGENT_DISK_{name}": value for name, value in setting.items()}):
        return VOLUME(path)


class Limits(unittest.TestCase):
    def setUp(self):
        clean = mock.patch.dict(os.environ)
        clean.start()
        self.addCleanup(clean.stop)
        for name in [name for name in os.environ if name.startswith("KC_AGENT_DISK_")]:
            del os.environ[name]

    def test_a_large_filesystem_keeps_the_limits_of_3_138_0(self):
        for total, share in itertools.product((100, 140.1, 148, 726.1, 766, 4000), range(0, 101)):
            used = total * share / 100
            row, free = measured(total, used), total - used
            blocks, left = int(total * GIB / 4096), int(free * GIB / 4096)
            percent = -(-100 * (blocks - left) // blocks)
            before = "STOP" if percent >= 75 or free < 50 else "WARN" if percent >= 65 or free < 100 else "OK"
            self.assertEqual((row["level"], row["expected_gib"]), (before, 0), (total, share))

    def test_what_is_reserved_for_root_does_not_make_a_filesystem_small(self):
        self.assertEqual(measured(100, 55, reserved=5)["level"], "STOP")
        self.assertEqual(measured(99, 55, reserved=5)["level"], "OK")

    def test_a_small_filesystem_has_limits_it_can_meet(self):
        for total in (0.5, 2, 16, 40, 99):
            for share, level in ((0, "OK"), (50, "OK"), (63, "OK"), (66, "WARN"), (73, "WARN"), (76, "STOP"), (100, "STOP")):
                self.assertEqual(measured(total, total * share / 100)["level"], level, (total, share))
            self.assertFalse(resource_disk.full(measured(total, 0)), total)

    def test_an_expensive_step_of_unknown_size_needs_some_room_on_a_small_filesystem(self):
        row = measured(16, 11.2)
        self.assertEqual((row["level"], resource_disk.full(row)), ("WARN", True))
        self.assertFalse(resource_disk.full(measured(16, 10)))
        self.assertFalse(resource_disk.full(measured(766, 766 * 0.735)))

    def test_a_filesystem_in_memory_has_no_more_room_than_the_memory(self):
        self.assertEqual(measured(16, 1, "tmpfs", (31, 20))["level"], "OK")
        self.assertEqual(measured(16, 1, "tmpfs", (31, 5))["level"], "WARN")
        row = measured(16, 1, "tmpfs", (31, 3))
        self.assertEqual((row["level"], row["free_gib"]), ("STOP", 3))
        self.assertEqual(measured(16, 1, "ext4", (31, 3))["level"], "OK")
        self.assertEqual(measured(16, 1, "tmpfs", None)["level"], "OK")
        self.assertEqual(measured(0, 0, "tmpfs", (31, 20))["level"], "OK", "a tmpfs without a size")
        self.assertEqual(measured(0, 0)["level"], "STOP", "a filesystem that says no size")
        self.assertEqual(measured(200, 120, "tmpfs", (400, 300))["level"], "OK")

    def test_the_settings_of_the_host_stay_and_one_filesystem_can_have_its_own(self):
        self.assertEqual(measured(766, 766 * 0.72, STOP_PERCENT="70")["level"], "STOP")
        self.assertEqual(measured(766, 600, STOP_PERCENT="101", STOP_FREE_GIB="0", WARN_PERCENT="101", WARN_FREE_GIB="0")["level"], "OK")
        self.assertEqual(measured(766, 766 * 0.72, STOP_PERCENT="x")["level"], "WARN")
        for wrong in ("nan", "inf"):
            self.assertEqual(measured(766, 766 * 0.76, STOP_PERCENT=wrong)["level"], "STOP")
        own = json.dumps({"/": {"STOP_PERCENT": 95, "STOP_FREE_GIB": 2, "WARN_PERCENT": 90, "WARN_FREE_GIB": 3}})
        self.assertEqual([measured(40, used, OVERRIDES=own)["level"] for used in (35, 36.5, 38.5)], ["OK", "WARN", "STOP"])
        self.assertEqual(measured(40, 35, OVERRIDES=own.replace('"/"', '"/elsewhere"'))["level"], "STOP")
        for wrong in ("{", "[]", '{"/": 5}', '{"/": {"STOP": 1}}', '{"/": {"STOP_PERCENT": "99"}}', '{"/": {"STOP_PERCENT": -1}}', '{"/": {"STOP_PERCENT": NaN}}',
                      '{"/": {"STOP_PERCENT": true}}'):
            self.assertEqual(measured(40, 35, OVERRIDES=wrong)["level"], "STOP", wrong)
            with mock.patch.dict(os.environ, KC_AGENT_DISK_OVERRIDES=wrong):
                self.assertIn("ignored", resource_disk.overrides()[1], wrong)

    def test_the_kind_of_the_last_filesystem_mounted_at_a_place_counts(self):
        text = "a /x\\040y ext4 rw 0 0\nb /x\\040y tmpfs rw 0 0\nc /z xfs rw 0 0\n"
        with mock.patch.object(Path, "read_text", lambda *_, **__: text):
            self.assertEqual([resource_disk._kind(mount) for mount in ("/x y", "/z", "/none")], ["tmpfs", "xfs", ""])
        with mock.patch.object(Path, "read_text", side_effect=OSError):
            self.assertEqual((resource_disk._kind("/z"), resource_disk._memory()), ("", None))


class Sizes(HookCase):
    """A step whose size is known, against the room that is left. The fake filesystem has 2 GiB before its STOP."""
    room, small = 2.0, 0

    def volume(self, path):
        return {**super().volume(path), "room_gib": self.room, "expected_gib": self.small}

    def setUp(self):
        super().setUp()
        (self.repo / "src").mkdir()
        (self.repo / "src/a").write_bytes(b"x" * (3 << 20))

    def noted(self, command):
        """It runs, and the note says that nobody can tell whether it fits."""
        self.assertIn("only plain copies are measured", self.allowed(command), command)

    def test_a_file_of_a_stated_size_must_fit(self):
        for command in ("fallocate -l 3G a", "dd if=/dev/zero of=a bs=1M count=3000", "dd of=a if=/dev/zero bs=1G count=3"):
            self.assertIn("would reach it", self.refused(command))
        for command in ("fallocate -l 1500M a", "dd if=/dev/zero of=a bs=1M count=1500", "dd if=/dev/zero of=/dev/null bs=1G count=30"):
            self.allowed(command)
        self.small, self.room = 0.2, 0.5
        self.refused("fallocate -l 600M a")
        self.allowed("fallocate -l 400M a")

    def test_a_write_to_memory_is_measured_and_one_to_a_device_is_not(self):
        self.refused("dd if=/dev/zero of=/dev/shm/fsa-test bs=1G count=3")
        self.allowed("dd if=/dev/zero of=/dev/sdx bs=1G count=3")

    def test_a_tiny_filesystem_counts_from_one_mib(self):
        self.small, self.room = 0.005, 0.01
        self.refused("fallocate -l 12M a")
        self.allowed("fallocate -l 9M a")

    def test_a_copy_must_fit(self):
        self.small, self.room = 0.001, 0.002
        for command in ("cp -r src copy", "cp src/a b", "cp -a src/. copy", "rsync -av src/ copy", "cp src/a new out", "cp -t . src/a", "cp src/* .", "cp -rtout src",
                        "cp --target-directory=out src/a", "rsync -av --info=progress2 src/ copy", "rsync -a --info progress2 --bwlimit 9 src copy", "cp -r --preserve=mode src copy"):
            self.refused(command)
        for command in ("cp -rl src copy", "cp -r --reflink=always src copy", "rsync -a --exclude target src/ copy", "rsync -an src/ copy", "cp -r missing copy", "cp src copy",
                        "rsync -a src/ host:copy", "cp -r --no-clob src copy", "cp src/a /dev/null"):
            self.allowed(command)
        self.room = 1
        self.allowed("cp -r src new")

    def test_what_is_there_already_is_not_added_again(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "out").mkdir()
        (self.repo / "out/a").touch()
        self.refused("cp -r src out")
        self.refused("rsync -a src/ out")
        (self.repo / "out/a").write_bytes(b"y" * (3 << 20))
        self.refused("cp -r src out")
        for command in ("rsync -a src/ out", "cp -r src/. out", "cp src/* out", "cp src/a out", "cp -T src/a out/a"):
            self.allowed(command)

    def test_a_link_that_is_copied_as_a_link_adds_nothing(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "alias").symlink_to("src/a")
        (self.repo / "folder").mkdir()
        (self.repo / "folder/link").symlink_to("../src/a")
        for command in ("cp -a alias out", "cp -P alias out", "cp -r folder out", "rsync -a folder/ out", "rsync -a alias out"):
            self.allowed(command)
        for command in ("cp alias out", "cp -rL folder out", "rsync -aL folder/ out", "cp -rH alias out"):
            self.refused(command)

    def test_a_copy_into_memory_is_measured_however_its_folder_is_written(self):
        self.small, self.room = 0.001, 0.002
        for command in ("cp src/a /dev/shm", "cp src/a /dev/shm/", "cp src/a /dev/shm/fsa-test"):
            self.refused(command)
        for command in ("cp src/a /dev/null", "D=/dev/null; cp src/a $D"):
            self.allowed(command)

    def test_the_old_file_counts_while_it_is_there(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "out").mkdir()
        (self.repo / "out/a").write_bytes(b"y" * (3 << 20))
        os.utime(self.repo / "out/a", (1000, 1000))
        self.refused("rsync -a src/ out")
        for command in ("cp -b src/a out", "cp --backup=numbered src/a out", "cp -S .old src/a out", "rsync -ab src/ out", "rsync -a --inplace src/ out"):
            self.noted(command)
        for command in ("cp src/a out", "cp --remove-destination src/a out"):
            self.assertEqual(self.allowed(command), "")
        found = os.stat(self.repo / "src/a")
        os.utime(self.repo / "out/a", ns=(found.st_atime_ns, found.st_mtime_ns))
        self.allowed("rsync -a src/ out")  # it is up to date
        self.refused("rsync -aI src/ out")
        os.link(self.repo / "out/a", self.repo / "second")
        self.allowed("cp src/a out")
        for command in ("cp --remove-destination src/a out", "cp -a src/a out", "rsync -aI src/ out"):  # the second name keeps the old file
            self.refused(command)

    def test_a_copy_with_an_option_that_is_not_known_is_not_measured(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "out").mkdir()
        (self.repo / "out/a").write_bytes(b"x" * (3 << 20))
        for name in ("src/a", "out/a"):
            os.utime(self.repo / name, (1000, 1000))
        self.allowed("rsync -avhz --delete --stats --chmod=go-w src/ out")
        self.noted("rsync -a --some-new-option src/ out")
        with open(self.repo / "sparse", "wb") as file:
            file.truncate(3 << 20)
        self.allowed("rsync -aS sparse out")
        self.allowed("cp --sparse=auto sparse out")
        self.noted("rsync -aS --preallocate sparse out")
        self.refused("cp --sparse=nev sparse out")

    def test_at_stop_the_other_folders_of_rsync_are_measured(self):
        for folder in ("temp", "safe"):
            (self.repo / folder).mkdir()
        (self.repo / "safe/a").write_bytes(b"y" * (3 << 20))
        os.utime(self.repo / "safe/a", (1000, 1000))
        full = str(self.repo / "temp")
        self.levels = {full: "STOP"}
        healthy = self.volume
        with mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": -1 if str(path).startswith(full) else 99}), \
                mock.patch.object(hooks, "COPY_LIMIT", 1 << 20):
            for command in ('rsync -a -T "$PWD/temp" src/ safe', "rsync -a --temp-dir=../temp src/ safe", f"rsync -a --backup-dir={full} src/ safe", f"rsync -a -T {full} --exclude x src/ safe"):
                self.refused(command)
            for command in ("rsync -a src/ safe", f"rsync -a --backup-dir={full} src/ safe/new", f"rsync -an -T {full} src/ safe"):
                self.allowed(command)
            for command in (f"rsync -a -T {full} --partial-dir=p src/ safe", f"rsync -a --partial-dir=p -T {full} src/ safe", f"rsync -a --partial-dir={full} src/ safe"):
                self.refused(command)
            (self.repo / "safe/a").unlink()
            (self.repo / "safe/old/deep").mkdir(parents=True)
            self.allowed(f"rsync -a --delete --backup-dir={full} src/ safe")
            (self.repo / "safe/old/deep/b").write_bytes(b"y" * (3 << 20))
            for command in (f"rsync -a --delete --backup-dir={full} src/ safe", f"rsync -a --del --backup-dir={full} --exclude x src/ safe"):
                self.refused(command)
            self.refused(f"rsync -a --backup-dir={full} src/ safe")  # all that is in the target counts

    def test_a_very_long_list_of_files_is_measured_only_at_stop(self):
        for name in "bcd":
            (self.repo / "src" / name).touch()
        (self.repo / "many").mkdir()
        for number in range(3):
            (self.repo / f"many/l{number}").symlink_to("../src/a")
        with mock.patch.object(hooks, "COPY_LIMIT", 1 << 20), mock.patch.object(resource_copies, "MAX_FILES", 2):
            for self.room, self.levels in ((0.002, {}), (-1, {str(self.repo): "STOP"})):
                for command in ("cp src/* out", "rsync src/* out", "cp many/* out", "cp ./m*/* out"):
                    self.noted(command)
            for command in ("cp -a src/* out", "cp -rL many/* out"):
                self.refused(command)
        with mock.patch.object(hooks, "COPY_LIMIT", 1 << 20), mock.patch.object(resource_copies, "SECONDS", -1):
            self.refused("cp src/a out")  # too large to measure, at STOP

    def test_a_copied_checkout_is_recorded_where_it_is(self):
        import resource_detect
        (self.repo / "src/.git").mkdir()
        for name in "bcd":
            (self.repo / "src" / name).touch()
        with mock.patch.object(resource_copies, "MAX_FILES", 2):
            self.assertEqual(resource_detect.read("cp -a src/* made", str(self.repo)).created, [])
        (self.repo / "app/.git").mkdir(parents=True)
        (self.repo / "alias").symlink_to("app")
        (self.repo / "out").mkdir()
        for command, place in {"cp -a alias out": None, "cp -a app/ out": "out/app", "cp -a app/. new": "new", "rsync -a app new": "new/app", "rsync -a app/ new": "new",
                               "cp -aL alias out": "out/alias", "cp -a app new": "new", "cp -at out app": "out/app", "rsync -an app new": None,
                               "rsync -a --copy-unsafe-links alias out": None, "rsync -ak alias out": "out/alias"}.items():
            found = [event["identity"] for event in resource_detect.read(command, str(self.repo)).created]
            self.assertEqual(found, [str(self.repo.resolve() / place)] if place else [], command)

    def test_holes_count_when_the_copy_fills_them(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "out").mkdir()
        with open(self.repo / "sparse", "wb") as file:
            file.truncate(3 << 20)
        for command in ("rsync -a sparse out", "cp --sparse=never sparse out", "cp --sparse never sparse out"):
            self.refused(command)
        for command in ("rsync -aS sparse out", "cp sparse out"):
            self.allowed(command)

    def test_a_source_is_taken_as_it_is_written(self):
        self.small, self.room = 0.001, 0.002
        for folder in ("out", "src/sub", "none/empty"):
            (self.repo / folder).mkdir(parents=True)
        (self.repo / "none/.hidden").touch()
        (self.repo / "none/a").write_bytes(b"x" * (3 << 20))
        (self.repo / "aliasdir").symlink_to("src")
        (self.repo / "link").symlink_to("src/sub")
        for command in ("cp -a aliasdir/. out", "cp -a aliasdir/ out", "cp link/../a out", "cp -a src/[a] out",
                        "cp -a {src,none/empty} out", "D=src; cp -a $D/a out", "cp -L src/a aliasdir/a out"):
            self.refused(command)
        for command in ("cp -a aliasdir out", "cp -aL none/*/ out", "cp -a none/*/ out", "cp -a none/.* out", "cp -L -a aliasdir out"):
            self.allowed(command)
        for command in ("cp --parents src/a out", "cp --par src/a out", "rsync -aR src/a out"):
            self.noted(command)

    def test_every_name_of_a_shared_file_counts(self):
        self.small, self.room = 0.001, 0.004
        self.allowed("cp -a src copy")
        os.link(self.repo / "src/a", self.repo / "src/again")
        for command in ("cp -a src copy", "rsync -aH src/ copy", "cp -r src copy"):
            self.refused(command)
        (self.repo / "out").mkdir()
        (self.repo / "out/a").write_bytes(b"y" * (3 << 20))
        self.room = 0.002
        self.allowed("cp -a src/a out")
        self.refused("cp -a src/a src/again out")

    def test_a_backup_folder_is_not_measured_before_stop(self):
        (self.repo / "small").write_text("x")
        self.assertEqual(self.allowed("rsync -a -T tmp small out/"), "")
        self.noted("rsync -a --backup-dir=old small out/")  # it may get all that is in the target

    def test_what_is_mounted_below_a_folder_counts_there_and_only_there(self):
        inner = str(self.repo / "out/data")
        for folder in ("out/data", "src/data"):
            (self.repo / folder).mkdir(parents=True)
        tight, healthy, self.levels = inner, self.volume, {inner: "OK"}
        with mock.patch.object(resource_disk, "mounts", lambda path: [each for each in (inner,) if each.startswith(f"{path}/")]), \
                mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": 0.002 if healthy(path)["mount"] == tight else 99, "expected_gib": 0.001}):
            self.allowed("cp -a src/. out")
            (self.repo / "src/data/b").write_bytes(b"x" * (3 << 20))
            for command in ("cp -a src/. out", "rsync -a src/ out", "cp -r src/data out"):
                self.refused(command)
            self.allowed("cp -a src out")
            tight = "/"  # the target itself has no room, and needs none for what goes to the other filesystem
            (self.repo / "src/a").unlink()
            self.allowed("cp -a src/. out")
            self.refused("cp -a src out")

    def test_at_stop_a_named_place_below_a_mounted_folder_counts_there(self):
        inner, healthy = str(self.repo / "out/src"), self.volume
        for folder in ("out/src", "src/data"):
            (self.repo / folder).mkdir(parents=True)
        (self.repo / "src/a").rename(self.repo / "src/data/f")
        self.levels = {inner: "STOP"}
        with mock.patch.object(resource_disk, "mounts", lambda path: [each for each in (inner,) if each.startswith(f"{path}/")]), mock.patch.object(hooks, "COPY_LIMIT", 1 << 20), \
                mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": -1 if healthy(path)["level"] == "STOP" else 99}):
            for command in ("rsync -aR ./src/data/f out", "cp -a --parents src/data out", "cp -a --parents ./src/data out", "cp -a src out"):
                self.refused(command)

    def test_a_copy_onto_a_link_in_the_target_is_not_measured(self):
        """Found by the reviews: `cp` writes through it, `rsync` replaces it, and what lies behind it may be anywhere."""
        self.small, self.room = 0.001, 0.002
        for folder in ("far", "out/sub", "src/sub"):
            (self.repo / folder).mkdir(parents=True)
        (self.repo / "far/a").write_bytes(b"y" * (3 << 20))
        (self.repo / "out/a").symlink_to("../far/a")
        (self.repo / "src/sub/b").write_bytes(b"x" * (3 << 20))
        for command in ("cp src/a out", "cp --remove-destination src/a out", "rsync -a src/a out", "rsync -aI src/a out/a", "rsync -a --inplace -I src/a out/a",
                        "cp --remove-destination src/a out/a"):
            self.noted(command)
        self.assertEqual(self.allowed("cp src/a out/a"), "")  # the file behind it is replaced in place
        (self.repo / "src/a").unlink()
        (self.repo / "out/sub").rmdir()
        (self.repo / "out/sub").symlink_to("../far")
        for command in ("rsync -a src/ out", "cp -a src/. out"):
            self.noted(command)
        (self.repo / "src/sub/b").write_text("x")
        self.assertEqual(self.allowed("rsync -a src/ out"), "")  # too small to matter wherever it goes
        (self.repo / "there").symlink_to("far")
        (self.repo / "src/sub/b").write_bytes(b"x" * (3 << 20))
        self.refused("cp -a src there")  # the target itself is a folder, by whatever name

    def test_at_stop_only_the_part_for_that_filesystem_counts(self):
        inner = str(self.repo / "out/data")
        for folder in ("out/data", "src/data"):
            (self.repo / folder).mkdir(parents=True)
        (self.repo / "src/a").rename(self.repo / "src/data/f")
        healthy = self.volume
        with mock.patch.object(resource_disk, "mounts", lambda path: [each for each in (inner,) if each.startswith(f"{path}/")]), mock.patch.object(hooks, "COPY_LIMIT", 1 << 20), \
                mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": -1 if healthy(path)["level"] == "STOP" else 99}):
            self.levels = {inner: "OK", "/": "STOP"}
            for command in ("cp -a src/. out", "rsync -a src/ out"):
                self.allowed(command)
            self.refused("cp -a src out")
            self.refused("rsync -a --exclude x src out")
            self.levels = {inner: "STOP"}
            for command in ("cp -a src/. out", "rsync -a src/ out", "rsync -a --exclude x src/ out"):
                self.refused(command)

    def test_at_stop_both_sides_of_a_link_in_the_target_count(self):
        for folder in ("far", "out"):
            (self.repo / folder).mkdir()
        (self.repo / "far/a").touch()
        (self.repo / "out/a").symlink_to("../far/a")
        healthy = self.volume
        with mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": 99}), mock.patch.object(hooks, "COPY_LIMIT", 1 << 20):
            for full in ("far", "out"):
                self.levels = {str(self.repo / full): "STOP"}
                for command in ("cp -r src/a out", "cp -a --remove-destination src/a out/a", "rsync -a src/a out", "rsync -a src/a out/a"):
                    self.refused(command)
            self.assertEqual(self.allowed("cp -r src/a out/a"), "")  # it writes only to the healthy one
            (self.repo / "there").symlink_to("far")
            self.assertEqual(self.allowed("cp -r src/a there"), "")

    def test_at_stop_a_copy_that_replaces_the_link_itself_counts_for_its_side(self):
        """Found by the reviews: a backup moves the link away and writes a new file where it was."""
        for folder in ("far", "out"):
            (self.repo / folder).mkdir()
        (self.repo / "far/a").touch()
        (self.repo / "out/a").symlink_to("../far/a")
        (self.repo / "out/folder").symlink_to("../far")
        healthy = self.volume
        self.levels = {str(self.repo / "out"): "STOP"}
        with mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": 99}), mock.patch.object(hooks, "COPY_LIMIT", 1 << 20):
            for command in ("cp -r -b src/a out/a", "cp -r --backup=numbered src/a out/a", "cp -r -S .old src/a out/a", "cp -r -T -b src/a out/folder",
                            "cp -rT --remove-destination src/a out/folder"):
                self.refused(command)
            self.assertEqual(self.allowed("cp -rf src/a out/a"), "")
            (self.repo / "far/a").chmod(0o444)
            self.refused("cp -rf src/a out/a")  # it cannot write the file, so it removes the link

    def test_the_note_knows_the_limit_of_every_filesystem_a_copy_may_fill(self):
        for folder in ("far", "out"):
            (self.repo / folder).mkdir()
        (self.repo / "far/a").touch()
        (self.repo / "out/a").symlink_to("../far/a")
        healthy, far = self.volume, str(self.repo / "far")
        self.levels = {far: "OK"}
        with mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "expected_gib": 0.001 if str(path).startswith(far) else 0}):
            for command in ("cp src/a out", "cp -r src/a out", "rsync -a --partial-dir=../far src/a out/b"):
                self.noted(command)
            self.assertEqual(self.allowed("cp -r src/a out/b"), "")

    def test_many_links_in_the_target_are_measured_once_for_each_filesystem(self):
        for folder in ("far", "out"):
            (self.repo / folder).mkdir()
        for number in range(50):
            (self.repo / f"src/b{number}").write_text("x")
            (self.repo / f"out/b{number}").symlink_to(f"../far/b{number}")
        self.levels = {str(self.repo / "out"): "STOP", str(self.repo / "far"): "STOP"}
        with mock.patch.object(resource_copies, "large", return_value=False) as large:
            self.allowed("cp -r src/b* out")
            self.assertLessEqual(large.call_count, 3)
        with mock.patch.object(resource_copies, "large", return_value=True) as large:
            self.refused("cp -r src/b* out")
            self.assertEqual(large.call_count, 1)

    def test_the_order_of_the_sources_changes_nothing(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "src/b").write_bytes(b"x" * (3 << 20))
        (self.repo / "src/ln").symlink_to("a")
        (self.repo / "out").mkdir()
        (self.repo / "out/a").symlink_to("../elsewhere")
        (self.repo / "out/ln").symlink_to("a")
        for command in ("cp src/a src/b out", "cp src/b src/a out"):
            self.noted(command)
        self.refused("cp -a src/b src/ln out")  # a link that replaces a link is a plain copy

    def test_at_stop_a_folder_of_rsync_lies_beside_a_target_that_is_a_file(self):
        full, healthy = str(self.repo / "temp"), self.volume
        for folder in ("temp", "out"):
            (self.repo / folder).mkdir()
        (self.repo / "small").write_text("x")
        (self.repo / "out/f").write_bytes(b"y" * (3 << 20))
        self.levels = {full: "STOP"}
        with mock.patch.object(resource_disk, "volume", lambda path: {**healthy(path), "room_gib": 99}), mock.patch.object(hooks, "COPY_LIMIT", 1 << 20):
            self.refused("rsync -a --backup-dir=../temp small out/f")
            self.refused("rsync -a -T ../temp src/a out/new")

    def test_a_copy_nobody_can_measure_is_reported(self):
        self.small, self.room = 0.001, 0.002
        (self.repo / "one").write_text("x")
        self.assertEqual(self.allowed("rsync -a --exclude x one out"), "")
        for command in ("rsync -a --exclude x src/ out", "cp -ru src out", "rsync -a host:src/ out", 'cp -r src "$(pick)"', 'cp -r "$(pick)" out', "cp -r later out",
                        "rsync -aK one out", "cp -r later* out"):
            self.assertIn("nobody can tell", self.allowed(command), command)
        for command in ("cp -al src out", "cp -r --reflink=always src out", "rsync -a src/ host:out", "rsync -an src/ out", "cp one out", 'cp one "$(pick)"'):
            self.assertEqual(self.allowed(command), "", command)
        with mock.patch.object(resource_copies, "SECONDS", -1):
            self.assertIn("too large to measure", self.allowed("cp -r one out"))
            self.levels = {str(self.repo): "STOP"}
            self.refused("cp -r one out")
        self.levels, scan = {}, os.scandir
        with mock.patch("os.scandir", side_effect=lambda path: scan(path) if "src" not in str(path) else (_ for _ in ()).throw(PermissionError(13, "no"))):
            self.assertIn("cannot be read", self.allowed("cp -r src out"))

    def test_at_stop_only_what_is_written_counts(self):
        self.room, self.levels = -1, {str(self.repo): "STOP"}
        (self.repo / "alias.bin").symlink_to("src/a")
        with mock.patch.object(hooks, "COPY_LIMIT", 1 << 20):
            for command in ("rsync -an src/ out", "rsync -a --dry-run src/ out", "cp -a alias.bin out", "rsync -a alias.bin out"):
                self.allowed(command)
            for command in ("rsync -a src/ out", "cp -aL alias.bin out", "rsync -a --exclude x src/ out", "cp -rn src out"):
                self.refused(command)

    def test_a_large_filesystem_refuses_no_small_copy(self):
        self.room = 0.0001
        self.allowed("cp -r src copy")
        with mock.patch.object(hooks, "COPY_LIMIT", 1 << 20):
            self.refused("cp -r src copy")

    def test_an_expensive_step_needs_room_on_a_small_filesystem(self):
        FakeDocker.there = {("image", "a"): "1"}
        self.small, self.room = 1, 0.5
        for command in ("git worktree add ../new", "pg_dump -h db -f a app", "docker build -t a ."):
            self.refused(command)
        self.allowed("docker run --rm a true")
        self.room = 1.5
        self.allowed("git worktree add ../new")


class Links(HookCase):
    def test_a_link_below_a_mount_is_followed_as_the_container_sees_it(self):
        live, cold = self.root / "live", self.root / "cold"
        for folder in (live, cold, live / "sub", self.root / "archive"):
            folder.mkdir()
        for name, to in {"latest": "../archive", "all": "/archive/x", "tmp": "/tmp", "here": "sub", "loop": "loop", "two": "latest"}.items():
            (live / name).symlink_to(to)
        mounts = {"/live": str(live), "/archive": str(cold)}
        for path, found in {"/live/latest/a": ([f"{cold}/a"], False), "/live/all/a": ([f"{cold}/x/a"], False), "/live/tmp/a": ([], True),
                            "/live/here/a": ([f"{live}/sub/a"], False), "/live/two/b/a": ([f"{cold}/b/a"], False), "/live/latest/": ([str(cold)], False),
                            "/live/latest/../a": ([], True), "/live/here/../a": ([f"{live}/a"], False), "/live/all/../a": ([f"{cold}/a"], False),
                            "/live/new/../../archive/a": ([f"{cold}/a"], False), "/live/loop/a": ([str(live), str(cold)], True), "/live/new/a": ([f"{live}/new/a"], False)}.items():
            self.assertEqual(resource_containers.holders(path, mounts), found, path)
        with mock.patch("os.readlink", side_effect=PermissionError(13, "no")):  # nobody can see where it leads
            self.assertEqual(resource_containers.holders("/live/sub/a", mounts), ([str(live), str(cold)], True))
        self.levels = {str(live): "STOP", str(cold): "STOP"}
        for path in ("latest/a.dump", "all/../a.dump"):
            self.refused(f"docker run --rm -v {live}:/live -v {cold}:/archive postgres pg_dump -h db -f /live/{path} app")
        self.levels = {str(live): "STOP"}
        self.allowed(f"docker run --rm -v {live}:/live -v {cold}:/archive postgres pg_dump -h db -f /live/all/../a.dump app")


if __name__ == "__main__":
    unittest.main()
