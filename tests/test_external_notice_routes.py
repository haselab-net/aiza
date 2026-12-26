import io
import json
import pathlib
import os
import sys
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'lib'))
import external_notice_routes as routes
from external_notice_relay import Relay, validate_routes, application_from_config
from external_notice import Rejected

class Handler:
    def __init__(self, payload=b'{}', **headers):
        self.headers = Message()
        self.headers['Content-Length'] = str(len(payload))
        self.headers['Content-Type'] = 'application/json'
        for k,v in headers.items(): self.headers[k] = v
        self.rfile = io.BytesIO(payload)
        self.answers = []
    def _json_no_store(self, code, body): self.answers.append((code,body))

class RouteTest(unittest.TestCase):
    def setUp(self):
        enabled=patch.dict(os.environ,{'AIZA_ENABLE_WEBHOOKS':'1','AIZA_ENABLE_BRIDGE':'1'})
        enabled.start(); self.addCleanup(enabled.stop)
        self.core = SimpleNamespace(_REQ=SimpleNamespace(root_cli=False), resolve_session_access=lambda *a:({},None), managed_notice_owner_page=lambda h,kind,behalf,cli: routes.root_unix_peer(h) and h.headers.get('X-Aiza-Owner-Page')==kind and not behalf and not cli and not h.headers.get('X-Aiza-Root-Cli') and not h.headers.get('X-Aiza-Via'))
    def test_direct_and_proxy_owner(self):
        h = Handler(b'{"action":"register","scope":{},"secret":"fake"}', **{'X-Aiza-Owner-Page':'webhooks'})
        with patch.object(routes,'root_unix_peer',return_value=False):
            routes.handle(self.core,h,['sessions','chat','webhooks'],None)
        self.assertEqual(h.answers[-1][0],403)
        app = SimpleNamespace(register=lambda *a: {'id':'registration'})
        with patch.object(routes,'root_unix_peer',return_value=True), patch.object(routes,'ingress',return_value=app):
            routes.handle(self.core,h,['sessions','chat','webhooks'],None)
        self.assertEqual(h.answers[-1],(200,{'id':'registration'}))
    def test_no_header_shared_cli_and_relay_on_admin(self):
        for headers, behalf in [({},None),({'X-Aiza-Owner-Page':'webhooks'},'other'),({'X-Aiza-Owner-Page':'webhooks','X-Aiza-Root-Cli':'fake'},None),({'X-Aiza-Owner-Page':'webhooks','X-Aiza-Via':'webhook-relay'},None)]:
            h = Handler(**headers)
            with patch.object(routes,'root_unix_peer',return_value=True):
                routes.handle(self.core,h,['sessions','chat','webhooks'],behalf)
            self.assertEqual(h.answers[-1][0],403)
    def test_internal_sender_requires_peer_and_marker(self):
        for peer,via in [(False,'webhook-relay'),(True,'')]:
            h = Handler(**{'X-Aiza-Via':via})
            with patch.object(routes,'root_unix_peer',return_value=peer):
                routes.handle(self.core,h,['managed-webhook-receive','reg'],None)
            self.assertEqual(h.answers[-1][0],403)
    def test_duplicate_headers(self):
        h = Handler()
        h.headers['Content-Length'] = '2'
        with self.assertRaises(Rejected): routes.body(h,100)
    def test_disabled_list_is_explicit_and_does_not_open_store(self):
        h=Handler(b'{"action":"list"}', **{'X-Aiza-Owner-Page':'webhooks'})
        with patch.dict(os.environ,{'AIZA_ENABLE_WEBHOOKS':'0'}), patch.object(routes,'root_unix_peer',return_value=True), patch.object(routes,'ingress',side_effect=AssertionError('must not open store')):
            routes.handle(self.core,h,['sessions','chat','webhooks'],None)
        self.assertEqual(h.answers[-1],(200,{'available':False,'registrations':[]}))
    def test_disabled_registration_is_not_attempted(self):
        h=Handler(b'{"action":"register","scope":{},"secret":"fictional"}', **{'X-Aiza-Owner-Page':'bridge'})
        with patch.dict(os.environ,{'AIZA_ENABLE_BRIDGE':'0'}), patch.object(routes,'root_unix_peer',return_value=True):
            routes.handle(self.core,h,['sessions','chat','bridge'],None)
        self.assertEqual(h.answers[-1][0],503)

    def test_normal_backend_always_refuses_receive(self):
        h = Handler(**{'X-Aiza-Via':'webhook-relay'})
        with patch.object(routes,'root_unix_peer',return_value=True):
            routes.handle(self.core,h,['managed-webhook-receive','reg'],None)
        self.assertEqual(h.answers[-1][0],403)

class RelayTest(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        calls=self.calls
        class Connection:
            def __init__(self,path): calls.append(('connect',path))
            def request(self,*a,**kw): calls.append(('request',a,kw))
            def getresponse(self): return SimpleNamespace(status=202)
            def close(self): calls.append(('close',))
        self.relay=Relay({'fixed-source':{'owner':'fixture','registration_id':'fixed-reg'}},enabled=True,connection=Connection,resolve=lambda owner:'/fixture/'+owner+'/ingress.sock')
        self.raw=b'{"target":"attacker","registration_id":"other"}'
    def env(self):
        return {'REQUEST_METHOD':'POST','PATH_INFO':'/hooks/fixed-source','CONTENT_LENGTH':str(len(self.raw)), 'CONTENT_TYPE':'application/json','wsgi.input':io.BytesIO(self.raw),'HTTP_WEBHOOK_ID':'evt','HTTP_WEBHOOK_TIMESTAMP':'1000','HTTP_WEBHOOK_SIGNATURE':'v1,fake'}
    def run_relay(self,env):
        result=[]
        self.relay(env,lambda status,headers:result.append(status))
        return result[0]
    def test_fixed_route_raw_only(self):
        self.assertEqual(self.run_relay(self.env()),'202 Accepted')
        self.assertEqual(self.calls[0],('connect','/fixture/fixture/ingress.sock'))
        req=self.calls[1]
        self.assertEqual(req[1],('POST','/receive/fixed-reg'))
        self.assertEqual(req[2]['body'],self.raw)
        self.assertEqual(req[2]['headers']['X-Aiza-Via'],'webhook-relay')
    def test_unknown_disabled_and_override(self):
        env=self.env(); env['PATH_INFO']='/hooks/unknown'
        self.assertEqual(self.run_relay(env),'400 Bad Request')
        self.relay.enabled=False
        self.assertEqual(self.run_relay(self.env()),'503 Service Unavailable')
        self.assertFalse(self.calls)
    def test_timeout_not_retried(self):
        def fail(path): self.calls.append(path); raise TimeoutError()
        self.relay.connection=fail
        self.assertEqual(self.run_relay(self.env()),'503 Service Unavailable')
        self.assertEqual(len(self.calls),1)
    def test_config_rejects_network_and_traversal(self):
        for dest in ('https://example.invalid','/tmp/socket','/run/aiza-backend/../evil-backend.sock'):
            with self.assertRaises(Rejected): validate_routes({'source':{'owner':dest,'registration_id':'reg'}})
        self.assertFalse(application_from_config('/does-not-exist').enabled)

if __name__ == '__main__': unittest.main()
