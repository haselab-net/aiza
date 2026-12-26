"""Root store authority epochs using fictional local data only."""
import copy
import json
import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from test_tree_store import load

SID = 'abcdef012345'


class NoticeScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.s = load(self.tmp.name)
        self.s.in_lab = lambda u: u in ('alice', 'bob')
        self.s.lab_names = lambda: set()
        self.s.notify_members = lambda *a: None
        self.root = self.add(title='root')
        self.child = self.add(title='child', parent=self.root['id'], links={'session': SID})

    def add(self, **kw):
        return self.s.handle('alice', dict(op='add', **kw))['node']

    def update(self, nid, **kw):
        return self.s.handle('alice', dict(op='update', id=nid, **kw))

    def scope(self, who='alice', **kw):
        return self.s.handle(who, dict(op='notice_scope', session=SID, **kw))

    def gen(self):
        return self.scope()['generation']

    def test_share_restore_and_direct_other_path(self):
        original = self.gen()
        self.update(self.root['id'], visibility='lab')
        self.assertFalse(self.scope()['private'])
        self.update(self.root['id'], visibility='self')
        self.assertTrue(self.scope()['private'])
        self.assertNotEqual(self.gen(), original)
        original = self.gen()
        nodes = self.s.load(); before = copy.deepcopy(nodes)
        nodes[self.child['id']]['members'] = ['bob']
        self.s.save(nodes)          # another caller using the common store save
        self.s.save(before)
        self.assertNotEqual(self.gen(), original)

    def test_detach_relink_and_unlinked_tombstone(self):
        original = self.gen()
        nodes = self.s.load(); before = copy.deepcopy(nodes)
        nodes[self.child['id']]['links'] = {}
        self.s.save(nodes)
        detached = self.gen()
        self.assertNotEqual(detached, original)
        self.s.save(before)
        self.assertNotEqual(self.gen(), original)
        # Even a previously unlinked sid cannot return to epoch:0 after a visit.
        other = '123456abcdef'
        first = self.s.handle('alice', dict(op='notice_scope', session=other))['generation']
        nodes = self.s.load(); nodes[self.child['id']]['links']['session'] = other
        self.s.save(nodes); self.s.save(before)
        last = self.s.handle('alice', dict(op='notice_scope', session=other))['generation']
        self.assertNotEqual(first, last)

    def test_move_ancestor_and_restore(self):
        outside = self.add(title='outside')
        original = self.gen()
        self.update(self.root['id'], parent=outside['id'])
        self.update(self.root['id'], parent=None)
        self.assertNotEqual(self.gen(), original)

    def test_delete_reappear_and_owner_restore(self):
        original = self.gen()
        nodes = self.s.load(); before = copy.deepcopy(nodes)
        nodes.pop(self.child['id']); self.s.save(nodes); self.s.save(before)
        self.assertNotEqual(self.gen(), original)
        original = self.gen()
        nodes = copy.deepcopy(before); nodes[self.root['id']]['owner'] = 'bob'
        self.s.save(nodes)
        self.assertFalse(self.scope()['private'])
        self.s.save(before)
        self.assertNotEqual(self.gen(), original)

    def test_progress_does_not_revoke(self):
        original = self.gen()
        nodes = self.s.load()
        nodes[self.root['id']].update(title='new title', state='done', desc={'text':'work'}, notes=[{'text':'note'}])
        nodes[self.child['id']]['ball'] = {'kind': 'ai', 'text': 'working'}
        self.s.save(nodes)
        self.assertEqual(self.gen(), original)

    def test_ledger_ahead_then_nodes_failure_never_revives(self):
        original = self.gen(); previous = self.s.load()
        nodes = copy.deepcopy(previous); nodes[self.root['id']]['visibility'] = 'lab'
        real_replace = self.s.os.replace
        def fail_nodes(src, dst, **kw):
            if dst == self.s.NODES: raise OSError('synthetic node rename failure')
            return real_replace(src, dst, **kw)
        with patch.object(self.s.os, 'replace', side_effect=fail_nodes):
            with self.assertRaises(OSError): self.s.save(nodes)
        self.assertEqual(self.s.load(), previous)
        self.assertTrue(self.scope()['private'])
        self.assertNotEqual(self.gen(), original)
        # Writing the unchanged old nodes cannot decrement the already durable counter.
        ahead = self.gen(); self.s.save(previous)
        self.assertEqual(self.gen(), ahead)

    def test_epoch_write_failure_prevents_node_save(self):
        before = self.s.load(); original = self.gen()
        nodes = copy.deepcopy(before); nodes[self.root['id']]['visibility'] = 'lab'
        with patch.object(self.s, 'notice_write', side_effect=OSError('synthetic ledger failure')):
            with self.assertRaises(OSError): self.s.save(nodes)
        self.assertEqual(self.s.load(), before)
        self.assertEqual(self.gen(), original)

    def test_missing_corrupt_and_explicit_new_epoch(self):
        original = self.gen()
        Path(self.s.NOTICE_EPOCHS).unlink()
        with self.assertRaises(FileNotFoundError): self.scope()
        with self.assertRaises(FileNotFoundError): self.s.save(self.s.load())
        self.assertFalse(Path(self.s.NOTICE_EPOCHS).exists())
        self.s.notice_initialize()
        self.assertNotEqual(self.gen(), original)
        Path(self.s.NOTICE_EPOCHS).write_text('{broken')
        with self.assertRaises(ValueError): self.scope()
        self.assertEqual(Path(self.s.NOTICE_EPOCHS).read_text(), '{broken')

    def test_peer_only_and_invalid_ancestry(self):
        self.assertTrue(self.scope()['private'])
        self.assertFalse(self.scope('bob')['private'])
        for who in ('root', self.s.GATEWAY_USER):
            with self.assertRaises(PermissionError): self.scope(who)
        with self.assertRaises(ValueError): self.scope('bob', actor='alice')
        nodes = self.s.load(); nodes[self.root['id']]['parent'] = 'missing'
        self.s.save(nodes)
        self.assertFalse(self.scope()['private'])
        nodes[self.root['id']]['parent'] = self.child['id']
        self.s.save(nodes)
        self.assertFalse(self.scope()['private'])

    def test_all_links_and_socket_peer_cannot_select_another_owner(self):
        import struct
        from types import SimpleNamespace
        other = self.add(title='second link', links={'session': SID})
        nodes = self.s.load(); nodes[other['id']]['owner'] = 'bob'
        nodes[other['id']]['session_owner'] = 'bob'
        self.s.save(nodes)
        self.assertFalse(self.scope()['private'])
        self.assertFalse(self.scope('bob')['private'])
        store = self.s
        class Connection:
            def getsockopt(self, *args): return struct.pack('3i', 123, 9876, 9876)
            def settimeout(self, *args): pass
            def recv(self, *args): return json.dumps({'op': 'notice_scope', 'session': SID, 'actor': 'alice'}).encode() + b'\n'
            def sendall(self, data): self.reply = json.loads(data)
            def close(self): pass
        conn = Connection()
        with patch.object(store.pwd, 'getpwuid', return_value=SimpleNamespace(pw_name='bob')):
            store.serve_one(conn)
        self.assertFalse(conn.reply['ok'])

    def test_no_automatic_init_cli_or_request(self):
        with self.assertRaises(ValueError): self.s.handle('alice', {'op':'init-notice-epochs'})
        source = (Path(__file__).resolve().parent.parent / 'bin/aiza-tree-store').read_text()
        self.assertIn('if os.geteuid() != 0:', source)



class BackendStoreBindingTest(unittest.TestCase):
    def test_store_restore_between_checks_refuses_queued_and_before_write(self):
        from test_shared_search import B
        with tempfile.TemporaryDirectory() as tmp:
            s = load(os.path.join(tmp, 'tree'))
            s.in_lab = lambda u: True
            s.lab_names = lambda: set()
            s.notify_members = lambda *a: None
            n = s.handle('alice', dict(op='add', title='synthetic', links={'session': SID}))['node']
            sent = []
            meta = dict(id=SID, preset='claude-chat', tmux_location='container', tmux_name=SID,
                        claude_session_id='synthetic', cwd='/synthetic', group=None)
            with patch.object(B, 'STATE_DIR', Path(tmp) / 'backend'), \
                 patch.object(B.getpass, 'getuser', return_value='alice'), \
                 patch.object(B, '_notice_folders', return_value={'assign': {}, 'folders': []}), \
                 patch.object(B, 'tree_call', side_effect=lambda req: s.handle('alice', req)), \
                 patch.object(B, '_asks_open', return_value=False), \
                 patch.object(B, 'live_tmux_names', return_value={SID}), \
                 patch.object(B, 'log'), patch.object(B, 'set_task'), patch.object(B, 'append_event'), \
                 patch.object(B, '_chat_open_in', side_effect=lambda sid: os.open('/dev/null', os.O_WRONLY)):
                B._notice_ledger().target_created(SID, {'meta': meta})
                spec = dict(weekday=1, time='09:00', timezone='UTC')
                r = B.managed_notice_register('weekly', SID, spec)
                q = B.managed_notice_accept('weekly', r['id'], 'first')
                def restore():
                    s.handle('alice', dict(op='update', id=n['id'], visibility='lab'))
                    s.handle('alice', dict(op='update', id=n['id'], visibility='self'))
                restore()
                with self.assertRaises(ValueError): B.managed_notice_accept('weekly', r['id'], 'second')
                self.assertFalse(B.managed_notice_deliver(q['id']))
                r = B.managed_notice_register('weekly', SID, spec)
                q = B.managed_notice_accept('weekly', r['id'], 'new')
                def write(sid, fd, data, deadline, before_write):
                    restore()       # root authority changes after the backend's prior check
                    before_write()
                    sent.append(data)
                with patch.object(B, '_chat_write_fifo', side_effect=write):
                    self.assertFalse(B.managed_notice_deliver(q['id']))
                self.assertEqual(sent, [])

if __name__ == '__main__': unittest.main()
