"""Conservative migration of aggregates that have discarded old message IDs."""
import json
import unittest
import test_shell_claude_recovery as recovery
from test_shell_claude_watcher import B, OLD, NEW
from test_usage import line


class MigrationTest(unittest.TestCase):
    setUp = recovery.RecoveryTest.setUp
    tearDown = recovery.RecoveryTest.tearDown
    write = recovery.RecoveryTest.write
    shown = recovery.RecoveryTest.shown
    start = recovery.RecoveryTest.start
    settle = recovery.RecoveryTest.settle
    stop = recovery.RecoveryTest.stop
    cursor = recovery.RecoveryTest.cursor
    usage = recovery.RecoveryTest.usage

    def legacy(self):
        model = {'messages': 4, 'input': 40, 'output': 4000}
        data = {'ids': ['2', '3'], 'by_model': {'claude-opus-5-5': model}, 'updated': 123}
        (self.root / self.sid / B.USAGE_FILENAME).write_text(json.dumps(data))
        for i in range(4):
            row = line(str(i)); row['message']['content'][0]['text'] = str(i)
            self.write(OLD, json.dumps(row) + '\n')
        return data

    def test_four_legacy_messages_never_become_six(self):
        old = self.legacy()
        self.start(); self.settle(lambda: self.cursor().exists()); self.stop()
        self.assertEqual(self.usage()['by_model'], old['by_model'])
        self.assertEqual(self.usage()['updated'], 123)
        self.assertEqual(set(self.usage()['ids']), {'0', '1', '2', '3'})
        self.assertEqual(self.shown(), ['0', '1', '2', '3'])
        self.start(); self.settle(timeout=.1); self.stop()
        self.assertEqual(self.usage()['by_model'], old['by_model'])
        row = line('4'); row['message']['content'][0]['text'] = '4'
        self.write(OLD, json.dumps(row) + '\n')
        self.start(); self.settle(lambda: '4' in self.shown())
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 5)
        self.assertEqual(self.shown(), ['0', '1', '2', '3', '4'])

    def test_backfill_preserves_unknown_legacy_totals(self):
        old = self.legacy()
        path = self.proj / (OLD + '.jsonl')
        B.usage_backfill(self.sid, path, synchronous=True)
        B.usage_backfill(self.sid, path, synchronous=True)
        self.assertEqual(self.usage()['by_model'], old['by_model'])
        self.assertEqual(next(iter(self.usage()['legacy_cutover']['sources'].values()))['unconfirmed_ids'], 2)

    def test_explicit_new_source_is_not_grandfathered(self):
        self.legacy()
        B._shell_usage_prepare(self.sid, self.proj / (OLD + '.jsonl'))
        self.write(NEW, json.dumps(line('new')) + '\n')
        B._shell_usage_prepare(self.sid, self.proj / (NEW + '.jsonl'), known_new=True)
        B.usage_backfill(self.sid, self.proj / (NEW + '.jsonl'), synchronous=True)
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 5)
