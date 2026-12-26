import base64
import copy
import json
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'lib'))
import test_external_bridge as bridge_fixtures
from discord_gateway_bridge import Forwarder, run
from external_bridge import Bridge
from external_notice import Store, Rejected

SCOPE=dict(service='discord',organization='101',installation='102',channel='103',thread='104',sender='105',work_scope='試験だけ',allow_body=True)
SECRET='whsec_'+base64.b64encode(b'fictional-separated-signing-key!!').decode()

def message():
    return NS(id=10000001,guild=NS(id=101),channel=NS(id=104,parent_id=103),author=NS(id=105,bot=False),webhook_id=None,type=NS(value=0),attachments=[],embeds=[],stickers=[],edited_at=None,content='架空本文')

class DiscordTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name); self.addCleanup(self.store.close)
        self.managed=bridge_fixtures.Managed()
        self.bridge=Bridge(self.store,self.managed,enabled=True,clock=lambda:1000)
        self.rid=self.bridge.register('chat',SCOPE,SECRET)['id']
        self.calls=[]
        bridge=self.bridge; calls=self.calls; rid=self.rid
        class Connection:
            def __init__(self,path): calls.append(('connect',path))
            def request(self,method,path,body,headers):
                calls.append(('request',method,path,body,headers))
                bridge.receive(rid,body,headers)
            def getresponse(self): return NS(status=202)
            def close(self): pass
        self.forward=Forwarder(self.store,SCOPE,self.rid,SECRET,'fixture',connection=Connection,resolve=lambda owner:'/fixture.sock',clock=lambda:1000)
    def test_verified_gateway_to_queue_and_text_api(self):
        self.assertTrue(self.forward.on_message(message(),102))
        self.assertFalse(self.managed.inputs)
        self.bridge.dispatch_once()
        self.assertEqual(self.managed.texts,['架空本文'])
        event=json.loads(self.calls[1][3])
        self.assertEqual(event['installation'],'102')
    def test_bot_application_mismatch_not_filled_from_config(self):
        for application in (None,999):
            with self.assertRaises(Rejected): self.forward.on_message(message(),application)
        self.assertFalse(self.calls)
    def test_source_ids(self):
        for field in ('guild','channel','author'):
            m=message(); getattr(m,field).id=999
            with self.assertRaises(Rejected): self.forward.on_message(m,102)
        m=message(); m.channel.parent_id=999
        with self.assertRaises(Rejected): self.forward.on_message(m,102)
    def test_bot_webhook_system_attachments_and_edits(self):
        cases=[('webhook_id',1),('attachments',[1]),('embeds',[1]),('stickers',[1]),('edited_at','edited')]
        for field,value in cases:
            m=message(); setattr(m,field,value)
            with self.assertRaises(Rejected): self.forward.on_message(m,102)
        m=message(); m.author.bot=True
        with self.assertRaises(Rejected): self.forward.on_message(m,102)
        m=message(); m.type.value=1
        with self.assertRaises(Rejected): self.forward.on_message(m,102)
    def test_reconnect_duplicate_order_and_changed_text(self):
        self.forward.on_message(message(),102)
        self.assertFalse(self.forward.on_message(message(),102))
        m=message(); m.id-=1
        with self.assertRaises(Rejected): self.forward.on_message(m,102)
        m=message(); m.content='changed'
        with self.assertRaises(Rejected): self.forward.on_message(m,102)
        self.assertEqual(len(self.calls),2)
    def test_unknown_never_retries(self):
        def fail(path): self.calls.append(path); raise TimeoutError()
        self.forward.connection=fail
        with self.assertRaises(TimeoutError): self.forward.on_message(message(),102)
        self.assertFalse(self.forward.on_message(message(),102))
        self.assertEqual(len(self.calls),1)
    def test_untrusted_body_and_control_rejected(self):
        m=message(); m.content='evil\u202e'
        with self.assertRaises(Rejected): self.forward.on_message(m,102)
        with self.assertRaises(Rejected): self.bridge.receive(self.rid,b'{}',{'webhook-id':'1','webhook-timestamp':'1000','webhook-signature':'v1,fake'})
    def test_disabled_bot_never_loads_credentials(self):
        with self.assertRaises(Rejected): run('/not-a-real-config')

if __name__=='__main__': unittest.main()
