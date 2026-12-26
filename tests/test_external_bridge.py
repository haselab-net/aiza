import hashlib
import hmac
import json
import pathlib
import sys
import tempfile
import threading
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'lib'))
import test_external_notice as fixtures
from external_bridge import SlackBridge, plain_text
from external_notice import Store, Rejected

SCOPE=dict(service='slack',organization='Tfixture',installation='Afixture',channel='Cfixture',thread='1000.000001',sender='Ufixture',work_scope='指定した試験の相談だけ',allow_body=True)
SECRET='0123456789abcdef0123456789abcdef'

class Managed(fixtures.Managed):
    def __init__(self):
        super().__init__(); self.texts=[]
    def managed_notice_deliver(self,receipt_id,*,external_text=None):
        super().managed_notice_deliver(receipt_id)
        if self.receipts[receipt_id]['status']=='sent':
            self.texts.append(external_text)
            return True
        return False

class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name); self.addCleanup(self.store.close)
        self.managed=Managed()
        self.bridge=SlackBridge(self.store,self.managed,enabled=True,clock=lambda:1000)
        self.rid=self.bridge.register('chat',SCOPE,SECRET)['id']
        self.event=dict(type='event_callback',team_id='Tfixture',api_app_id='Afixture',event_id='Evfixture',event=dict(type='message',channel='Cfixture',user='Ufixture',thread_ts='1000.000001',ts='1000.000002',text='架空の相談'))
    def send(self,payload=None,stamp='1000',signature=None):
        raw=json.dumps(self.event if payload is None else payload).encode()
        signed=signature or 'v0='+hmac.new(SECRET.encode(),b'v0:'+stamp.encode()+b':'+raw,hashlib.sha256).hexdigest()
        return self.bridge.receive(self.rid,raw,{'x-slack-request-timestamp':stamp,'x-slack-signature':signed})
    def test_receive_then_single_dispatch(self):
        self.send(); self.assertFalse(self.managed.inputs)
        self.assertTrue(self.bridge.dispatch_once())
        self.assertEqual(self.managed.texts,['架空の相談'])
        self.assertFalse(self.bridge.dispatch_once())
        self.assertTrue(self.send()['duplicate'])
    def test_native_signature_timestamp_scope(self):
        with self.assertRaises(Rejected): self.send(signature='v0,wrong')
        with self.assertRaises(Rejected): self.send(stamp='600')
        for key in ('team_id','api_app_id'):
            with self.assertRaises(Rejected): self.send(dict(self.event,**{key:'other'}))
        for key in ('channel','user','thread_ts'):
            event=dict(self.event['event'],**{key:'other'})
            with self.assertRaises(Rejected): self.send(dict(self.event,event=event))
        self.assertFalse(self.managed.inputs)
    def test_new_post_only(self):
        for key,value in [('subtype','message_changed'),('edited',{}),('files',[]),('attachments',[]),('deleted_ts','1000.1'),('bot_id','Bfixture')]:
            with self.assertRaises(Rejected): self.send(dict(self.event,event=dict(self.event['event'],**{key:value})))
    def test_controls_bidi_and_size(self):
        for value in ('','bad\x00','bad\x1b','bad\u202e','bad\u2066','bad\u200b','x'*4001,'字'*3000):
            with self.assertRaises(Rejected): plain_text(value)
        self.assertEqual(plain_text('line\nline'),'line\nline')
    def test_order_and_changed_duplicate(self):
        self.send()
        with self.assertRaises(Rejected): self.send(dict(self.event,event=dict(self.event['event'],text='changed')))
        for ts in ('1000.000001','1000.000002'):
            with self.assertRaises(Rejected): self.send(dict(self.event,event_id='Evother',event=dict(self.event['event'],ts=ts)))
    def test_unknown_blocks_later_and_restart(self):
        self.send()
        def fail(*args,**kwargs): raise OSError('unknown')
        self.managed.managed_notice_deliver=fail
        with self.assertRaises(OSError): self.bridge.dispatch_once()
        self.send(dict(self.event,event_id='Evnext',event=dict(self.event['event'],ts='1000.000003')))
        fresh=SlackBridge(self.store,self.managed,enabled=True,clock=lambda:1000)
        self.assertFalse(fresh.dispatch_once())
        self.assertTrue(self.send()['duplicate'])
    def test_revoke_before_dispatch(self):
        self.send(); self.bridge.revoke(self.rid)
        self.assertFalse(self.bridge.dispatch_once())
        self.assertFalse(self.managed.inputs)
        with self.assertRaises(Rejected): self.send()
    def test_common_revoke_and_card_prevent_input(self):
        self.send(); self.managed.managed_notice_revoke(self.rid)
        self.bridge.dispatch_once(); self.assertFalse(self.managed.inputs)
    def test_card_prevents_input(self):
        self.send(); self.managed.cards=True
        self.bridge.dispatch_once(); self.assertFalse(self.managed.inputs)
        self.managed.cards=False
        self.assertFalse(self.bridge.dispatch_once())
    def test_signed_challenge_no_input(self):
        self.assertEqual(self.send({'type':'url_verification','challenge':'fixture_challenge'}),{'challenge':'fixture_challenge'})
        self.assertFalse(self.bridge.dispatch_once())
    def test_slow_delivery_does_not_hold_receive_database(self):
        self.send()
        entered=threading.Event(); release=threading.Event()
        original=self.managed.managed_notice_deliver
        def slow(*args,**kw):
            entered.set(); release.wait(3)
            return original(*args,**kw)
        self.managed.managed_notice_deliver=slow
        worker=threading.Thread(target=self.bridge.dispatch_once)
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            self.assertFalse(self.send(dict(self.event,event_id='Evnext',event=dict(self.event['event'],ts='1000.000003')))['duplicate'])
            self.assertTrue(worker.is_alive())
        finally:
            release.set(); worker.join()

    def test_disabled_and_unapproved_body(self):
        self.bridge.enabled=False
        with self.assertRaises(Rejected): self.send()
        with self.assertRaises(Rejected): self.bridge.register('chat',dict(SCOPE,allow_body=False),SECRET)

if __name__=='__main__': unittest.main()
