import base64
import http.client
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'lib'))
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import test_external_notice as fixtures
from external_notice import Store, Ingress
from external_notice_listener import Server, Receiver
from external_notice_relay import Relay, UnixConnection, SocketTarget

class ListenerTest(unittest.TestCase):
    def test_isolated_relay_to_signature_verifier(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            managed=fixtures.Managed()
            app=Ingress(store,managed,enabled=True,clock=lambda:1000)
            rid=app.register('chat',fixtures.SCOPE,fixtures.SECRET)['id']
            path=directory+'/fixture.sock'
            server=Server(path,Receiver)
            os.chmod(path,0o600)
            server.ingress=app
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            relay=Relay({'fixture':{'owner':'fixture','registration_id':rid}}, enabled=True,resolve=lambda owner:SocketTarget(path,os.getuid()))
            fixture=fixtures.NoticeTest(); fixture.event=dict(fixtures.SCOPE,kind='ci',action='completed'); del fixture.event['allowed']
            def send(valid=True):
                raw, headers=fixture.envelope()
                if not valid: headers['webhook-signature']='v1,invalid'
                env={'REQUEST_METHOD':'POST','PATH_INFO':'/hooks/fixture','CONTENT_LENGTH':str(len(raw)),'CONTENT_TYPE':'application/json','wsgi.input':io.BytesIO(raw)}
                env.update({'HTTP_'+k.upper().replace('-','_'):v for k,v in headers.items()})
                statuses=[]
                relay(env,lambda status,_:statuses.append(status))
                return statuses[0]
            try:
                # Synthetic root peer only; never connects to an actual backend.
                with patch('external_notice_listener.root_unix_peer',return_value=True):
                    self.assertEqual(send(False),'503 Service Unavailable')
                    self.assertFalse(managed.inputs)
                    self.assertEqual(send(),'202 Accepted')
                    self.assertEqual(send(),'202 Accepted')
                    self.assertEqual(len(managed.inputs),1)
                    app.revoke(rid)
                    self.assertEqual(send(),'503 Service Unavailable')
                    self.assertEqual(len(managed.inputs),1)
                with patch('external_notice_listener.root_unix_peer',return_value=False):
                    self.assertEqual(send(),'503 Service Unavailable')
            finally:
                server.shutdown(); server.server_close(); thread.join(); store.close()

if __name__=='__main__': unittest.main()
