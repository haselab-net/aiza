"""Run after applying the common managed-notice base + bridge-body patches.

Uses only synthetic management ledger/input fixtures; never real sessions.
"""
import importlib.util
import pathlib
import sys
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'lib'))
HAS_COMMON=importlib.util.find_spec('managed_notices') is not None
if HAS_COMMON:
    import test_managed_notices as common
    import test_external_notice as notice
    import test_external_bridge as bridge
    from external_notice import Store, Ingress, Rejected
    from external_bridge import Bridge

@unittest.skipUnless(HAS_COMMON,'apply common managed notice patches first')
class IntegratedTest(unittest.TestCase):
    def patch(self,name,value): common.DeliveryTests.patch(self,name,value)
    def setUp(self):
        common.DeliveryTests.setUp(self)
        path=pathlib.Path(self.tmp.name)/'ingress'; path.mkdir(mode=0o700)
        self.store=Store(path); self.addCleanup(self.store.close)
    def test_webhook_fixed_notice_no_body(self):
        app=Ingress(self.store,common.B,enabled=True,clock=lambda:1000)
        rid=app.register('abc123',notice.SCOPE,notice.SECRET)['id']
        helper=notice.NoticeTest(); helper.event=dict(notice.SCOPE,kind='ci',action='completed',text='MUST NOT APPEAR'); del helper.event['allowed']
        raw,headers=helper.envelope()
        app.receive(rid,raw,headers); app.receive(rid,raw,headers)
        self.assertEqual(len(self.sent),1)
        self.assertNotIn(b'MUST NOT APPEAR',self.sent[0])
        app.revoke(rid)
        with self.assertRaises(Rejected): app.receive(rid,raw,headers)
    def test_signed_slack_to_common_text_once(self):
        app=Bridge(self.store,common.B,enabled=True,clock=lambda:1000)
        helper=bridge.BridgeTest(); helper.bridge=app
        helper.rid=app.register('abc123',bridge.SCOPE,bridge.SECRET)['id']
        helper.event=dict(type='event_callback',team_id='Tfixture',api_app_id='Afixture',event_id='Evfixture',event=dict(type='message',channel='Cfixture',user='Ufixture',thread_ts='1000.000001',ts='1000.000002',text='synthetic external text'))
        helper.send(); self.assertFalse(self.sent)
        app.dispatch_once(); self.assertEqual(len(self.sent),1)
        self.assertIn(b'synthetic external text',self.sent[0])
        self.assertIn('本人の入力・承認・カード回答ではありません'.encode(),self.sent[0])
        self.assertFalse(app.dispatch_once())
    def test_card_and_generation_block_real_common_path(self):
        app=Ingress(self.store,common.B,enabled=True,clock=lambda:1000)
        rid=app.register('abc123',notice.SCOPE,notice.SECRET)['id']
        helper=notice.NoticeTest(); helper.event=dict(notice.SCOPE,kind='ci',action='completed'); del helper.event['allowed']
        self.patch('_asks_open',lambda sid:True)
        app.receive(rid,*helper.envelope())
        self.assertFalse(self.sent)
        common.B._notice_ledger().target_created('abc123',{'meta':self.meta})
        with self.assertRaises(Rejected): app.receive(rid,*helper.envelope(event_id='new'))
        self.assertFalse(self.sent)

if __name__=='__main__': unittest.main()
