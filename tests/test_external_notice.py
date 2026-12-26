import base64
import concurrent.futures
import hashlib
import hmac
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'lib'))
from external_notice import Ingress, Store, Rejected, WebhookApplication, verify

KEY = b'fictional-test-key-only-32-bytes!!'
SECRET = 'whsec_' + base64.b64encode(KEY).decode()
SCOPE = dict(service='fixture', organization='org', installation='install', repository='repo', allowed=[['ci', 'completed']])

class Managed:
    def __init__(self):
        self.registrations = {}
        self.receipts = {}
        self.inputs = []
        self.cards = False
    def managed_notice_register(self, source, session_id, spec):
        for r in self.registrations.values():
            if r['source'] == source and r['session'] == session_id:
                r['active'] = False
        rid = 'reg' + str(len(self.registrations)+1)
        r = dict(id=rid, source=source, session=session_id, generation=1, active=True, spec=spec)
        self.registrations[rid] = r
        return r
    def managed_notice_revoke(self, rid):
        self.registrations[rid]['active'] = False
    def managed_notice_registration(self, rid):
        r = self.registrations.get(rid)
        return r if r and r['active'] else None
    def managed_notice_accept(self, source, rid, occurrence_id):
        if not self.managed_notice_registration(rid): raise Rejected('revoked')
        r = dict(id='receipt'+str(len(self.receipts)), source=source, registration_id=rid, occurrence_id=occurrence_id, status='accepted')
        self.receipts[r['id']] = r
        return r
    def managed_notice_deliver(self, receipt_id):
        r = self.receipts[receipt_id]
        if not self.managed_notice_registration(r['registration_id']) or self.cards:
            r['status'] = 'rejected'
            return
        self.inputs.append(receipt_id)
        r['status'] = 'sent'

class NoticeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.addCleanup(self.store.close)
        self.managed = Managed()
        self.i = Ingress(self.store, self.managed, enabled=True, clock=lambda:1000)
        self.rid = self.i.register('chat', SCOPE, SECRET)['id']
        self.event = dict(SCOPE, kind='ci', action='completed')
        del self.event['allowed']
    def envelope(self, event=None, event_id='evt1', stamp='1000', raw=None, key=KEY):
        raw = json.dumps(self.event if event is None else event).encode() if raw is None else raw
        sig = base64.b64encode(hmac.digest(key, event_id.encode()+b'.'+stamp.encode()+b'.'+raw, 'sha256')).decode()
        return raw, {'webhook-id':event_id, 'webhook-timestamp':stamp, 'webhook-signature':'v1,'+sig}
    def send(self, **kw):
        return self.i.receive(self.rid, *self.envelope(**kw))
    def test_once_and_changed_body(self):
        self.send()
        self.assertTrue(self.send()['duplicate'])
        self.assertEqual(len(self.managed.inputs), 1)
        with self.assertRaises(Rejected): self.send(event=dict(self.event,title='changed'))
    def test_scope(self):
        for field in ('service','organization','installation','repository','kind','action'):
            with self.assertRaises(Rejected): self.send(event=dict(self.event, **{field:'other'}))
        self.assertFalse(self.managed.inputs)
    def test_disabled(self):
        self.i.enabled = False
        with self.assertRaises(Rejected): self.send()
    def test_auth_time_id_body(self):
        for stamp in ('699','1301','-1'):
            with self.assertRaises(Rejected): self.send(stamp=stamp)
        with self.assertRaises(Rejected): self.send(key=b'other')
        raw, headers = self.envelope()
        headers['webhook-id'] = 'forged'
        with self.assertRaises(Rejected): self.i.receive(self.rid, raw, headers)
        raw, headers = self.envelope()
        with self.assertRaises(Rejected): self.i.receive(self.rid, raw+b' ', headers)
    def test_multiple_signatures(self):
        raw, headers = self.envelope()
        headers['webhook-signature'] = 'v1,invalid ' + headers['webhook-signature']
        self.i.receive(self.rid, raw, headers)
        self.assertEqual(len(self.managed.inputs), 1)
    def test_revoke_and_rotation(self):
        self.i.revoke(self.rid)
        with self.assertRaises(Rejected): self.send()
        with self.assertRaises(Rejected): self.i.register('chat', SCOPE, SECRET)
        secret2 = 'whsec_'+base64.b64encode(b'x'*32).decode()
        old = self.rid
        self.rid = self.i.register('chat', SCOPE, secret2)['id']
        self.assertNotEqual(old, self.rid)
        self.send(key=b'x'*32)
    def test_common_rotation_invalidates_local(self):
        self.managed.managed_notice_register('webhook','chat',SCOPE)
        with self.assertRaises(Rejected): self.send()
    def test_unknown_no_retry_after_restart(self):
        def fail(*args): raise OSError('unknown')
        self.managed.managed_notice_accept = fail
        with self.assertRaises(OSError): self.send()
        other = Store(self.tmp.name)
        try:
            self.i = Ingress(other, self.managed, enabled=True, clock=lambda:1000)
            self.assertTrue(self.send()['duplicate'])
        finally: other.close()
    def test_unknown_delivery_no_retry(self):
        def fail(*args): raise OSError('unknown')
        self.managed.managed_notice_deliver = fail
        with self.assertRaises(OSError): self.send()
        self.assertTrue(self.send()['duplicate'])
        self.assertEqual(len(self.managed.receipts), 1)
    def test_concurrent_duplicate(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.send(), range(12)))
        self.assertEqual(sum(not r['duplicate'] for r in results), 1)
        self.assertEqual(len(self.managed.inputs), 1)
    def test_json_duplicates_and_size(self):
        for raw in (b'{"kind":"ci","kind":"ci"}', b'[]', b' '*65537):
            with self.assertRaises(Rejected): self.send(raw=raw)
    def test_card_and_revoke_at_delivery(self):
        self.managed.cards = True
        self.send()
        self.assertFalse(self.managed.inputs)
        self.managed.cards = False
        deliver = self.managed.managed_notice_deliver
        def revoked(receipt):
            self.managed.managed_notice_revoke(self.rid)
            deliver(receipt)
        self.managed.managed_notice_deliver = revoked
        self.send(event_id='evt2')
        self.assertFalse(self.managed.inputs)
    def test_wsgi(self):
        raw, headers = self.envelope()
        env = dict(REQUEST_METHOD='POST', PATH_INFO='/webhooks/'+self.rid, CONTENT_LENGTH=str(len(raw)), CONTENT_TYPE='application/json')
        env.update({'HTTP_'+k.upper().replace('-','_'):v for k,v in headers.items()})
        env['wsgi.input'] = io.BytesIO(raw)
        statuses = []
        app = WebhookApplication(self.i)
        self.assertEqual(app(env, lambda status, _:statuses.append(status)), [b'accepted\n'])
        self.assertEqual(statuses, ['202 Accepted'])
        env['HTTP_TRANSFER_ENCODING'] = 'chunked'
        app(env, lambda status, _:statuses.append(status))
        self.assertEqual(statuses[-1], '400 Bad Request')
    def test_unsafe_storage(self):
        target = pathlib.Path(self.tmp.name)/'target'
        target.mkdir(mode=0o700)
        link = pathlib.Path(self.tmp.name)/'link'
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(OSError): Store(link)
        target.chmod(0o755)
        with self.assertRaises(Rejected): Store(target)

if __name__ == '__main__': unittest.main()
