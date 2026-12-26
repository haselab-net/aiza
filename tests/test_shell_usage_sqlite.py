"""Indexed usage identities avoid rewriting the full historical ID list."""
import json
import sqlite3
import contextlib
import unittest
from unittest.mock import patch
import test_shell_claude_recovery as recovery
from test_shell_claude_watcher import B
from test_usage import line


class IndexedUsageTest(unittest.TestCase):
    setUp = recovery.RecoveryTest.setUp
    tearDown = recovery.RecoveryTest.tearDown

    def test_large_identity_set_has_bounded_append_publication(self):
        n = 50000
        usage = self.root / self.sid / B.USAGE_FILENAME
        usage.write_text(json.dumps({'identity_version': 1,
                                    'ids': [f'old-{i}' for i in range(n)],
                                    'by_model': {'claude-opus-5-5': {'messages': n}}}))
        B._shell_usage_protect(self.sid)
        writes = []
        original = B.sb_write_text_atomic
        def record(path, data, *a, **kw):
            if path == usage:
                writes.append(len(data.encode()))
            return original(path, data, *a, **kw)
        with patch.object(B, 'sb_write_text_atomic', side_effect=record):
            B.usage_note(self.sid, line('fresh'), strict=True)
            B.usage_note(self.sid, line('fresh'), strict=True)
            B.usage_note(self.sid, line('old-0'), strict=True)
        self.assertEqual(len(writes), 1)
        self.assertLess(writes[0], 8192)
        with contextlib.closing(sqlite3.connect(B._usage_db_path(self.sid))) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM identities').fetchone()[0], n + 1)
        data = json.loads(usage.read_text())
        self.assertEqual(data['by_model']['claude-opus-5-5']['messages'], n + 1)
        self.assertLessEqual(len(data['ids']), 128)
        print(f'usage SQL: {n} prior IDs, publication {writes[0]} bytes for one new ID')

    def test_failed_mirror_retries_committed_transaction_once(self):
        original = B.sb_write_text_atomic
        count = [1]
        def once(path, data, *a, **kw):
            if path.name == B.USAGE_FILENAME and count[0]:
                count[0] -= 1
                raise OSError('public mirror')
            return original(path, data, *a, **kw)
        with patch.object(B, 'sb_write_text_atomic', side_effect=once):
            with self.assertRaises(OSError):
                B.usage_note(self.sid, line('one'), strict=True)
        B.usage_note(self.sid, line('one'), strict=True)
        data = json.loads((self.root / self.sid / B.USAGE_FILENAME).read_text())
        self.assertEqual(data['by_model']['claude-opus-5-5']['messages'], 1)

    def test_codex_and_non_strict_writers_use_same_index(self):
        for i in range(140):
            B.usage_note(self.sid, line(str(i)), strict=True)
        B.usage_codex_note(self.sid, 'gpt-test', {'input_tokens': 1}, 'one')
        B.usage_note(self.sid, line('0'))
        B.usage_codex_note(self.sid, 'gpt-test', {'input_tokens': 1}, 'one')
        data = json.loads((self.root / self.sid / B.USAGE_FILENAME).read_text())
        self.assertEqual(data['by_model']['claude-opus-5-5']['messages'], 140)
        self.assertEqual(data['by_model']['gpt-test']['messages'], 1)

    def test_index_loss_never_reimports_bounded_mirror_or_stale_json(self):
        path = self.root / self.sid / B.USAGE_FILENAME
        for i in range(130):
            B.usage_note(self.sid, line(str(i)), strict=True)
        original = path.read_bytes()
        db = B._usage_db_path(self.sid)
        offline = db.with_suffix(".offline")
        db.rename(offline)
        for stale in (False, True):
            if stale:
                B._shell_usage_path(self.sid).write_text('{"ids":["0"],"by_model":{}}')
            for strict in (False, True):
                with self.assertRaises(OSError):
                    B.usage_note(self.sid, line("0"), strict=strict)
            self.assertFalse(db.exists())
            self.assertEqual(path.read_bytes(), original)
        db.with_suffix(".indexed").unlink()
        with self.assertRaises(OSError):
            B._shell_usage_protect(self.sid)
        self.assertFalse(db.exists())
        self.assertEqual(path.read_bytes(), original)
        offline.rename(db)
        B.usage_note(self.sid, line("0"), strict=True)
        self.assertEqual(path.read_bytes(), original)
        B.usage_note(self.sid, line("new"), strict=True)
        self.assertEqual(json.loads(path.read_text())["by_model"]["claude-opus-5-5"]["messages"], 131)

    def test_corrupt_staging_file_is_not_used(self):
        stale = B._usage_db_path(self.sid).with_suffix(".new")
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_bytes(b"bad sqlite")
        B.usage_note(self.sid, line("first"), strict=True)
        self.assertTrue(B._usage_db_path(self.sid).is_file())

    def test_relay_counter_advances_only_on_commit(self):
        B.usage_note(self.sid, line("setup"), strict=True)
        path = self.root / self.sid / B.USAGE_FILENAME
        run, thread = "a"*32, "019a0000-0000-7000-8000-000000000001"
        st = {"codex_usage_binding": [run, thread]}
        def relay(tokens):
            B._codex_chat_usage_line(self.sid, st, dict(usage_run=run, session_id=thread,
                model="gpt-test", turn_id="one", token_usage={"input_tokens":tokens}))
        with patch.object(B, "_usage_db_open", side_effect=sqlite3.OperationalError("transient")):
            with self.assertRaises(sqlite3.OperationalError):
                relay(20)
        relay(20)
        self.assertEqual(json.loads(path.read_text())["by_model"]["gpt-test"]["input"], 20)
        with patch.object(B, "_usage_db_mirror", side_effect=OSError("transient")):
            with self.assertRaises(OSError):
                relay(30)
        relay(30)
        self.assertEqual(json.loads(path.read_text())["by_model"]["gpt-test"]["input"], 30)
        relay(40)
        self.assertEqual(json.loads(path.read_text())["by_model"]["gpt-test"]["input"], 40)
