"""fs_watch: a change wakes the waiter at once; another name does not; a mount others write, or a
missing directory, falls back to the old poll; a missed event is covered by the live timeout.

    python3 -m unittest test_fswatch -v
"""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B


class FsWatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_a_write_wakes_it_before_the_timeout(self):
        w = B.fs_watch(self.dir, "a")
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        self.addCleanup(w.close)
        w.clear()
        threading.Timer(0.1, lambda: (self.dir / "a").write_text("x")).start()
        t = time.time()
        w.wait(5.0, 5.0)
        self.assertLess(time.time() - t, 1.0)

    def test_another_name_does_not_wake_it(self):
        w = B.fs_watch(self.dir, "a")
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        self.addCleanup(w.close)
        w.clear()
        (self.dir / "b").write_text("x")
        t = time.time()
        w.wait(0.4, 5.0)
        self.assertGreaterEqual(time.time() - t, 0.35)

    def test_an_event_between_the_look_and_the_wait_is_kept(self):
        w = B.fs_watch(self.dir, "a")
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        self.addCleanup(w.close)
        w.clear()
        (self.dir / "a").write_text("x")
        time.sleep(0.2)
        t = time.time()
        w.wait(5.0, 5.0)
        self.assertLess(time.time() - t, 0.5)

    def test_a_file_made_or_renamed_over_is_seen(self):
        w = B.fs_watch(self.dir, "a")
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        self.addCleanup(w.close)
        (self.dir / "tmp").write_text("x")
        w.clear()
        threading.Timer(0.1, lambda: (self.dir / "tmp").rename(self.dir / "a")).start()
        t = time.time()
        w.wait(5.0, 5.0)
        self.assertLess(time.time() - t, 1.0)

    def test_a_mount_others_write_polls_as_before(self):
        with mock.patch.object(B, "_fsw_fstype", lambda p: "fuse.sshfs"):
            w = B.fs_watch(self.dir, "a")
        self.assertFalse(w.live)
        t = time.time()
        w.wait(5.0, 0.2)
        self.assertLess(time.time() - t, 1.0)

    def test_a_missing_directory_polls_and_tries_again(self):
        directory = self.dir / "later"
        w = B.fs_watch(directory, "a")
        self.addCleanup(w.close)
        self.assertFalse(w.live)
        directory.mkdir()
        if B._fsw_fstype(directory) not in B._FSW_LOCAL_TYPES:
            self.skipTest("inotify is not used on this file system")
        with mock.patch.object(B, "_FSW_RETRY", 0):
            w.wait(0.01, 0.01)
        self.assertTrue(w.live)

    def test_renaming_the_watch_directory_rearms_it_on_the_new_path(self):
        directory = self.dir / "watched"
        directory.mkdir()
        w = B.fs_watch(directory, "a")
        self.addCleanup(w.close)
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        directory.rename(self.dir / "old")
        directory.mkdir()
        self.assertTrue(w.event.wait(1))
        self.assertFalse(w.live)
        w.clear()
        with mock.patch.object(B, "_FSW_RETRY", 0):
            w.wait(0.01, 0.01)
        self.assertTrue(w.live)
        (directory / "a").touch()
        self.assertTrue(w.event.wait(1))

    def test_reader_failure_closes_its_fd_and_invalidates_watchers(self):
        with mock.patch.object(B, "_fsw_fstype", return_value="unknown"):
            owner = B._FsNotify()
            w = B._FsWatch(self.dir, "a", owner)
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        owner.fd = write_fd
        owner.watches[1] = [w]
        w.wd = 1
        owner._reader(write_fd)   # a write-only descriptor cannot be read
        self.assertFalse(w.live)
        self.assertTrue(w.event.is_set())
        self.assertIsNone(owner.fd)
        with self.assertRaises(OSError):
            os.fstat(write_fd)

    def test_the_live_timeout_covers_a_missed_event(self):
        w = B.fs_watch(self.dir, "a")
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        self.addCleanup(w.close)
        w.clear()
        t = time.time()
        w.wait(0.3, 5.0)
        self.assertLess(time.time() - t, 1.0)

    def test_poke_wakes_it(self):
        w = B.fs_watch(self.dir, "a")
        self.addCleanup(w.close)
        if not w.live:
            self.skipTest("inotify is not used on this file system")
        w.clear()
        threading.Timer(0.1, w.poke).start()
        t = time.time()
        w.wait(5.0, 5.0)
        self.assertLess(time.time() - t, 1.0)


if __name__ == "__main__":
    unittest.main()
