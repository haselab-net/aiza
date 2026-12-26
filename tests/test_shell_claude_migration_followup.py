"""Run with Python 3 from the audited checkout after applying r3 part 2.

The tests exercise temporary synthetic sessions. Before importing backend
fixtures, direct execution limits file opens to the checkout, a temporary
directory, and Python's runtime libraries, and blocks external connections
and subprocesses. Run as an ordinary user.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def isolate():
    if os.geteuid() == 0:
        raise SystemExit("Run this reproduction as a non-root user.")
    repo = Path.cwd()
    if not (repo / "tests/test_shell_claude_migration.py").is_file():
        raise SystemExit("Run from the r3 part 2 checkout.")
    scratch = tempfile.TemporaryDirectory(prefix="aiza-legacy-audit-", dir="/tmp")
    tmp = Path(scratch.name)
    tempfile.tempdir = str(tmp)
    os.environ["TMPDIR"] = str(tmp)
    os.environ["HOME"] = str(tmp)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(repo / "tests"))
    permitted = (repo, tmp, Path(sys.base_prefix) / "lib",
                 Path("/usr/lib/python3"), Path("/usr/share/zoneinfo"))

    def guard(event, args):
        if event == "open" and not isinstance(args[0], int):
            path = Path(os.path.abspath(args[0]))
            if path != Path("/dev/null") and not any(path.is_relative_to(p) for p in permitted):
                raise FileNotFoundError(str(path))
        if event in {"socket.connect", "subprocess.Popen", "os.system"}:
            raise RuntimeError("Isolated reproduction blocked " + event)

    sys.addaudithook(guard)
    return scratch


if __name__ == "__main__":
    scratch_dir = isolate()

import test_shell_claude_migration as migration
from test_shell_claude_migration import B, OLD, NEW, line
import test_shell_claude_watcher as watcher
from test_shell_claude_watcher import CLEAR_HEAD


class IndependentLegacy(unittest.TestCase):
    setUp = migration.MigrationTest.setUp
    tearDown = migration.MigrationTest.tearDown
    write = migration.MigrationTest.write
    shown = migration.MigrationTest.shown
    start = migration.MigrationTest.start
    settle = migration.MigrationTest.settle
    stop = migration.MigrationTest.stop
    cursor = migration.MigrationTest.cursor
    usage = migration.MigrationTest.usage
    legacy = migration.MigrationTest.legacy
    record = watcher.WatcherTest.record

    def row(self, mid):
        row = line(mid)
        row['message']['content'][0]['text'] = mid
        return json.dumps(row) + '\n'

    def total(self):
        return self.usage()['by_model']['claude-opus-5-5']['messages']

    def cutover(self):
        self.legacy()
        self.start()
        self.settle(lambda: self.cursor().exists())
        self.stop()
        self.assertEqual(self.total(), 4)

    def test_post_fence_same_file_restart_keeps_new_charge(self):
        self.cutover()
        self.write(OLD, self.row('4'))
        self.start(); self.settle(lambda: '4' in self.shown()); self.stop()
        self.assertEqual(self.total(), 5)
        self.start(); self.settle(timeout=.1)
        self.assertEqual(self.total(), 5)

    def test_replacement_preserving_prefix_does_not_lose_appended_charge(self):
        self.cutover()
        path = self.proj / (OLD + '.jsonl')
        previous_inode = path.stat().st_ino
        scratch = path.with_suffix('.snapshot')
        scratch.write_bytes(path.read_bytes() + self.row('4').encode())
        scratch.replace(path)
        self.assertNotEqual(path.stat().st_ino, previous_inode)
        self.start(); self.settle(lambda: '4' in self.shown())
        self.assertEqual(self.total(), 5)

    def test_live_discovery_drains_legacy_source_without_double_charge(self):
        self.legacy()
        self.write(NEW, CLEAR_HEAD + self.row('new'))
        self.record(NEW)
        self.start(); self.settle(lambda: 'new' in self.shown())
        self.assertEqual(self.total(), 5)

    def test_restart_after_new_source_hook_before_usage_prepare(self):
        self.cutover()
        self.write(NEW, self.row('new'))
        B.conv_report(self.sid, {
            'session_id': NEW, 'transcript_path': str(self.proj / (NEW + '.jsonl')),
            'source': 'clear', 'pane': True, 'nested': False,
        })
        original = B.conv_done
        def stop_after_hook(sid, rep):
            original(sid, rep)
            path = self.root / self.sid / 'meta.json'
            meta = json.loads(path.read_text())
            meta['stopped'] = True
            path.write_text(json.dumps(meta))
            raise OSError('synthetic restart after completed hook')
        with patch.object(B, 'conv_done', side_effect=stop_after_hook):
            self.start()
            self.settle(lambda: not self.thread.is_alive())
            self.stop()
        self.start(); self.settle(lambda: 'new' in self.shown())
        self.assertEqual(self.total(), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
