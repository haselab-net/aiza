import hashlib
import json
import pathlib
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'lib'))
from external_queue_diagnostic import diagnose

class DiagnosticTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.directory=pathlib.Path(self.tmp.name); self.path=self.directory/'fixture.sqlite'
    def create(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for table in ('receipts','bridge_receipts'):
                db.execute('CREATE TABLE '+table+' (status TEXT, text TEXT, secret TEXT)')
                db.executemany('INSERT INTO '+table+' VALUES (?,?,?)',[(s,'PRIVATE_BODY_FIXTURE','PRIVATE_KEY_FIXTURE') for s in ('unconfirmed','queued','sent')])
    def test_missing_is_not_created(self):
        self.assertFalse(diagnose(str(self.path))['available'])
        self.assertEqual(list(self.directory.iterdir()),[])
    def test_aggregate_only_and_no_mutation(self):
        self.create(); before=self.path.read_bytes(); names=list(self.directory.iterdir())
        out=diagnose(str(self.path))
        self.assertEqual(out,dict(available=True,unconfirmed_count=2,queued_count=2,oldest_age_seconds=None,age_available=False))
        self.assertEqual(self.path.read_bytes(),before); self.assertEqual(list(self.directory.iterdir()),names)
        self.assertNotIn('PRIVATE',json.dumps(out))
    def test_sidecars_corrupt_and_links_refused(self):
        self.create()
        for suffix in ('-journal','-wal','-shm'):
            side=pathlib.Path(str(self.path)+suffix); side.write_bytes(b'fixture')
            self.assertFalse(diagnose(str(self.path))['available']); side.unlink()
        link=self.directory/'link'; link.symlink_to(self.path)
        self.assertFalse(diagnose(str(link))['available'])
        self.path.write_bytes(b'corrupt PRIVATE_BODY_FIXTURE')
        self.assertFalse(diagnose(str(self.path))['available'])
    def test_cli_suppresses_path_and_exception(self):
        result=subprocess.run([sys.executable,str(ROOT/'bin/aiza-external-queue-status'),str(self.path)],capture_output=True,text=True)
        self.assertEqual(result.returncode,1); self.assertEqual(result.stderr,'')
        self.assertNotIn(str(self.directory),result.stdout)
        self.assertFalse(json.loads(result.stdout)['available'])
    def test_no_bridge_table_and_view_rejected(self):
        with closing(sqlite3.connect(self.path)) as db, db: db.execute('CREATE TABLE receipts (status TEXT)')
        self.assertEqual(diagnose(str(self.path))['unconfirmed_count'],0)
        with closing(sqlite3.connect(self.path)) as db, db: db.execute('CREATE VIEW bridge_receipts AS SELECT status FROM receipts')
        self.assertFalse(diagnose(str(self.path))['available'])

if __name__=='__main__': unittest.main()
