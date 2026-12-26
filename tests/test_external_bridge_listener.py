import hashlib
import hmac
import io
import os
import json
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'lib'))
import test_external_bridge as slack
import test_discord_gateway_bridge as discord_fixture
from external_bridge import Bridge
from external_notice import Store
from external_notice_listener import Server, Receiver
from external_notice_relay import Relay, SocketTarget
from discord_gateway_bridge import Forwarder

class BridgeListenerTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name); self.addCleanup(self.store.close)
        self.managed=slack.Managed()
        self.bridge=Bridge(self.store,self.managed,enabled=True,clock=lambda:1000)
        self.path=self.tmp.name+'/bridge.sock'
        self.server=Server(self.path,Receiver); self.server.bridge=self.bridge
        os.chmod(self.path,0o600)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        def close(): self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.addCleanup(close)
        peer=patch('external_notice_listener.root_unix_peer',return_value=True); peer.start(); self.addCleanup(peer.stop)
    def test_slack_http_ack_challenge_and_dispatch(self):
        rid=self.bridge.register('chat',slack.SCOPE,slack.SECRET)['id']
        relay=Relay({'fixture':{'owner':'fixture','registration_id':rid,'kind':'bridge'}},enabled=True,resolve=lambda owner:SocketTarget(self.path,os.getuid()))
        def send(payload):
            raw=json.dumps(payload).encode()
            signature='v0='+hmac.new(slack.SECRET.encode(),b'v0:1000:'+raw,hashlib.sha256).hexdigest()
            env={'REQUEST_METHOD':'POST','PATH_INFO':'/hooks/fixture','CONTENT_LENGTH':str(len(raw)), 'CONTENT_TYPE':'application/json','wsgi.input':io.BytesIO(raw),'HTTP_X_SLACK_REQUEST_TIMESTAMP':'1000','HTTP_X_SLACK_SIGNATURE':signature}
            results=[]; body=relay(env,lambda status,headers:results.append((status,headers)))
            return results[0],b''.join(body)
        (status,headers),body=send({'type':'url_verification','challenge':'fixture_challenge'})
        self.assertEqual(status,'200 OK'); self.assertEqual(json.loads(body),{'challenge':'fixture_challenge'})
        event=dict(type='event_callback',team_id='Tfixture',api_app_id='Afixture',event_id='Evfixture',event=dict(type='message',channel='Cfixture',user='Ufixture',thread_ts='1000.000001',ts='1000.000002',text='架空本文'))
        self.assertEqual(send(event)[0][0],'200 OK')
        self.assertFalse(self.managed.inputs)
        self.assertTrue(self.bridge.dispatch_once())
        self.assertEqual(self.managed.texts,['架空本文'])
        self.assertEqual(send(event)[0][0],'200 OK')
        self.assertFalse(self.bridge.dispatch_once())
    def test_discord_gateway_to_private_listener_to_queue(self):
        rid=self.bridge.register('chat',discord_fixture.SCOPE,discord_fixture.SECRET)['id']
        forward=Forwarder(self.store,discord_fixture.SCOPE,rid,discord_fixture.SECRET,'fixture',resolve=lambda owner:SocketTarget(self.path,os.getuid()),clock=lambda:1000)
        self.assertTrue(forward.on_message(discord_fixture.message(),102))
        self.assertTrue(self.bridge.dispatch_once())
        self.assertEqual(self.managed.texts,['架空本文'])
        self.assertFalse(forward.on_message(discord_fixture.message(),102))
        self.assertFalse(self.bridge.dispatch_once())

if __name__=='__main__': unittest.main()
