import io
import json
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'lib'))
from codex_devbox_consent import Store
from test_shared_search import B

SID = 'abcdef123456'


class ConsentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.meta = dict(id=SID, preset='codex-chat', tmux_location='container', stopped=True,
                         skip_permissions=False, created_ts=1, label='Synthetic')
        self.thread = 'test-thread'
        self.auth = True
        self.browser = 'browser-a'
        self.created = []
        for p in [patch.object(B, '_devbox_store', return_value=self.store),
                  patch.object(B, 'load_meta', side_effect=lambda _: self.meta.copy()),
                  patch.object(B, '_codex_conv_of', side_effect=lambda _: self.thread),
                  patch.object(B, 'managed_notice_owner_page', side_effect=lambda *a: self.auth),
                  patch.object(B, 'DEMO_ROOM', False),
                  patch.object(B, 'create_session', side_effect=self.create)]:
            p.start(); self.addCleanup(p.stop)
        B._REQ.root_cli = False
        B._REQ.unlock_key = self.browser

    def create(self, *a, **kw):
        self.created.append(kw)
        self.assertIs(kw['_devbox_consent'], B._REQ.devbox_consent)
        return {'id':SID}

    def request(self, action, nonce=None):
        handler = SimpleNamespace(_read_json_body=lambda: dict(action=action, nonce=nonce),
                                  _json=lambda status, body: (status,body))
        return B._devbox_consent_route(handler,SID,None)

    def prepare(self):
        status, value = self.request('prepare')
        self.assertEqual(status,200)
        self.assertEqual(self.created,[])
        self.assertIsNone(self.store.read(SID))
        return value['nonce']

    def test_commit_once_and_competing_prepare(self):
        n = self.prepare()
        self.assertEqual(self.request('prepare')[0],409)
        self.assertEqual(self.request('commit',n)[0],201)
        self.assertEqual(self.request('commit',n)[0],409)
        self.assertEqual(len(self.created),1)
        self.assertIsNone(B._REQ.devbox_consent)

    def test_cancel_expiry_restart_wrong_browser_and_changed_target(self):
        for mode in ('cancel','expiry','restart','browser','meta','thread','record','stop','nonce'):
            with self.subTest(mode=mode):
                self.store.pending.clear()
                self.meta.update(stopped=True, created_ts=1)
                self.thread = 'test-thread'
                B._REQ.unlock_key = self.browser
                for f in self.store.directory.glob('*.json'): f.unlink()
                n = self.prepare()
                if mode == 'cancel': self.assertEqual(self.request('cancel',n)[0],200)
                if mode == 'expiry': self.store.pending[SID]['expires'] = 0
                if mode == 'restart': self.store.pending.clear()
                if mode == 'browser': B._REQ.unlock_key = 'different'
                if mode == 'meta': self.meta['created_ts'] = 2
                if mode == 'thread': self.thread = 'other-thread'
                if mode == 'record': self.store.record(SID,False,'codex')
                if mode == 'stop': self.meta['stopped'] = False
                if mode == 'nonce': n = 'wrong'
                self.assertEqual(self.request('commit',n)[0],409)
                self.assertEqual(self.created,[])
                self.assertNotIn(SID,self.store.pending)

    def test_its_owner_resumes_it_alike_shared_or_not(self):
        started = []
        for shares in ({}, {'shared_with':['bob']}, {'shared_read':['carol']}, {'shared_with':['bob'],'shared_read':['*']}):
            with self.subTest(shares):
                self.created.clear()
                self.meta = dict({k: v for k, v in self.meta.items() if not k.startswith('shared')}, **shares)
                n = self.prepare()
                self.assertEqual(self.request('commit',n)[0],201)
                started.append({k: v for k, v in self.created[0].items() if k != '_devbox_consent'})
        self.assertEqual([x == started[0] for x in started],[True] * 4)
        self.meta['shared_with'] = ['bob']
        self.created.clear()
        n = self.prepare()
        self.auth = False                                       # a co-worker's page, a talkto, a tool: never
        self.assertEqual(self.request('commit',n)[0],403)
        self.auth = True
        self.meta['shared_with'] = ['bob','dave']               # shared anew since it was asked: asked again
        self.assertEqual(self.request('commit',n)[0],409)
        self.meta['owner'] = 'someone'
        self.assertEqual(self.request('prepare')[0],409)
        self.assertEqual(self.created,[])

    def test_the_page_is_told_when_others_send_into_it(self):
        folders = [{'id':'f1','parent':None,'shared_with':['bob'],'shared_read':[]}]
        for shares, above, want in (({},[],False), ({'shared_read':['carol']},[],False),
                                    ({'shared_with':['bob']},[],True), ({},folders,True)):
            self.store.pending.clear()
            self.meta = dict({k: v for k, v in self.meta.items() if not k.startswith('shared')}, **shares)
            with patch.object(B,'_folders_above',return_value=above):
                self.assertIs(self.request('prepare')[1]['coworked'],want)

    def test_a_folder_shared_while_it_was_asked_is_asked_again(self):
        folder = {'id':'f1','parent':None,'shared_with':[],'shared_read':[]}
        with patch.object(B,'_folders_above',side_effect=lambda *a: [folder]):
            for who in (['bob'],['bob','dave']):
                n = self.prepare()
                folder['shared_with'] = who
                self.assertEqual(self.request('commit',n)[0],409)
                self.assertEqual(self.created,[])
            n = self.prepare()
            self.assertEqual(self.request('commit',n)[0],201)

    def test_auth_rechecked_and_failure_consumes(self):
        n = self.prepare()
        self.auth = False
        self.assertEqual(self.request('commit',n)[0],403)
        self.assertEqual(self.created,[])
        self.auth = True
        with patch.object(B,'create_session',side_effect=RuntimeError('lost response')):
            self.assertEqual(self.request('commit',n)[0],409)
        self.assertEqual(self.request('commit',n)[0],409)

    def test_owner_peer_enforced(self):
        from managed_notices import managed_notice_owner_page
        headers = {'X-Aiza-Owner-Page':'codex-devbox-consent'}
        h = SimpleNamespace(headers=headers)
        with patch('managed_notices.managed_notice_proxy_peer',return_value=False):
            self.assertFalse(managed_notice_owner_page(h,'codex-devbox-consent'))
        with patch('managed_notices.managed_notice_proxy_peer',return_value=True):
            self.assertTrue(managed_notice_owner_page(h,'codex-devbox-consent'))
            self.assertFalse(managed_notice_owner_page(h,'codex-devbox-consent','other'))
            self.assertFalse(managed_notice_owner_page(h,'codex-devbox-consent',root_cli=True))
            for key in ('X-Aiza-Via','X-Aiza-On-Behalf-Of','X-Aiza-Root-Cli'):
                with patch.dict(headers,{key:'spoof'}):
                    self.assertFalse(managed_notice_owner_page(h,'codex-devbox-consent'))

    def test_gateway_origin_host_and_proxy_checks(self):
        import ast
        from pathlib import Path
        from email.message import Message
        from urllib.parse import urlparse
        source = Path(B.__file__).with_name('aiza-gateway').read_text()
        tree = ast.parse(source)
        fn = next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name == '_managed_notice_browser')
        env = dict(urlparse=urlparse, PUBLIC_HOST='example.test')
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'<gateway>', 'exec'),env)
        def headers():
            h = Message()
            for k,v in [('Origin','https://example.test'),('Host','example.test'),
                        ('Content-Length','20'),('Content-Type','application/json')]: h[k]=v
            return h
        h = SimpleNamespace(headers=headers(),_current_username=lambda:'owner',_demo=None)
        call = lambda **kw: env['_managed_notice_browser'](h,'POST','/sessions/'+SID+'/codex-devbox-consent',**kw)
        self.assertEqual(call(),('codex-devbox-consent',None))
        for key in ('Origin','Host'):
            h.headers=headers();h.headers.replace_header(key,'evil.test')
            self.assertIsNotNone(call()[1])
        h.headers=headers()
        self.assertIsNotNone(call(as_user='other')[1])
        self.assertIsNotNone(call(target_username='other')[1])
        h._demo = True
        self.assertIsNotNone(call()[1])

    def test_ui_cancel_commit_and_lost_response_never_retry(self):
        import subprocess
        from pathlib import Path
        text = (Path(B.__file__).parent.parent/'static/sessionops.js').read_text()
        start = text.index('  async function resumeDevboxWithConsent')
        end = text.index('  let resumingSession',start)
        script = text[start:end] + """
const assert = require('assert');
let agree=false, calls=[], fail=false, coworked=false, asked='';
const sessionPath=(sid,path)=>sid+path;
const t=(key,args)=>key;
const ui={confirm:async(text)=>{asked=text;return agree;}};
async function api(path,req) {
 const body=JSON.parse(req.body);calls.push(body.action);
 if(body.action==='prepare')return {nonce:'n',label:'Synthetic',sid:'s',coworked};
 if(fail && body.action==='commit')throw Error('lost response');
 return {id:'s'};
}
(async()=>{
 assert.equal(await resumeDevboxWithConsent({id:'s'}),null);
 assert.deepEqual(calls,['prepare','cancel']);
 assert.equal(asked,'sessionops.codex_devbox_consent');
 coworked=true;await resumeDevboxWithConsent({id:'s'});
 assert.equal(asked,'sessionops.codex_devbox_consent\\nsessionops.codex_devbox_coworked');
 calls=[];agree=true;
 assert.deepEqual(await resumeDevboxWithConsent({id:'s'}),{id:'s'});
 assert.deepEqual(calls,['prepare','commit']);
 calls=[];fail=true;
 await assert.rejects(resumeDevboxWithConsent({id:'s'}));
 assert.deepEqual(calls,['prepare','commit']);
})().catch(e=>{console.error(e);process.exit(1)});
"""
        subprocess.run(['node','-e',script],check=True)

    def test_concurrent_commit_only_starts_once(self):
        import threading
        n = self.prepare()
        barrier = threading.Barrier(2, timeout=5)
        outcomes = []
        def commit():
            B._REQ.unlock_key = self.browser
            B._REQ.root_cli = False
            barrier.wait()
            outcomes.append(self.request('commit',n)[0])
        threads = [threading.Thread(target=commit) for _ in range(2)]
        for t in threads: t.start()
        for t in threads: t.join(5)
        self.assertEqual(sorted(outcomes),[201,409])
        self.assertEqual(len(self.created),1)

    def test_host_record_survives_restart_and_is_not_box_meta(self):
        self.store.record(SID,False,'codex')
        self.assertIs(Store(self.tmp.name).read(SID)['skip'],False)
        self.meta['skip_permissions'] = True
        self.assertIs(self.store.read(SID)['skip'],False)

    def test_legacy_true_uses_backend_required_consent(self):
        self.meta['skip_permissions'] = True
        n = self.prepare()
        self.assertEqual(self.request('commit',n)[0],201)
        self.assertEqual(len(self.created),1)

    def test_backend_required_ui_ignores_legacy_true_and_checks_target(self):
        import subprocess
        from pathlib import Path
        source = (Path(B.__file__).parent.parent/'static/sessionops.js').read_text()
        start = source.index('  async function offerRequiredDevboxConsent')
        end = source.index('  async function resumeDevboxWithConsent',start)
        script = source[start:end] + """
const assert=require('assert');
let calls=[];
async function resumeDevboxWithConsent(s) {calls.push(s.id);return {id:s.id};}
(async()=>{
 const e={devboxCodexConsentSession:'chosen'};
 assert.deepEqual(await offerRequiredDevboxConsent(e,{id:'chosen',skip_permissions:true}),{id:'chosen'});
 assert.deepEqual(calls,['chosen']);
 await assert.rejects(offerRequiredDevboxConsent(e,{id:'other'}));
 await assert.rejects(offerRequiredDevboxConsent(e,{id:'chosen',owner:'other'}));
 assert.deepEqual(calls,['chosen']);
})().catch(e=>{console.error(e);process.exit(1)});
"""
        subprocess.run(['node','-e',script],check=True)
