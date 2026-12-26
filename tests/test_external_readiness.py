"""Unconfigured -> fictional registration -> notice -> revoke, entirely local."""
import os
import unittest
from unittest.mock import patch
import test_external_managed_integration as integration
import test_external_notice as fixtures
from external_notice import Ingress, Rejected
from external_notice_relay import application_from_config
from external_notice_listener import start
from external_notice_routes import handle
from test_external_notice_routes import Handler

class ReadinessTest(integration.IntegratedTest):
    def test_unconfigured_to_registered_to_revoked(self):
        core=integration.common.B
        with patch.dict(os.environ,{'AIZA_ENABLE_WEBHOOKS':'0','AIZA_ENABLE_BRIDGE':'0'}):
            self.assertIsNone(start(core))
            self.assertFalse(application_from_config('/nonexistent/fictional-config').enabled)
            h=Handler(b'{"action":"list"}')
            with patch.object(core,'managed_notice_owner_page',return_value=True), patch.object(core,'resolve_session_access',return_value=({},None)):
                handle(core,h,['sessions','abc123','webhooks'],None)
            self.assertEqual(h.answers[-1],(200,{'available':False,'registrations':[]}))
        app=Ingress(self.store,core,enabled=True,clock=lambda:1000)
        helper=fixtures.NoticeTest(); helper.event=dict(fixtures.SCOPE,kind='ci',action='completed'); del helper.event['allowed']
        raw,headers=helper.envelope()
        with self.assertRaises(Rejected): app.receive('not-registered',raw,headers)
        rid=app.register('abc123',fixtures.SCOPE,fixtures.SECRET)['id']
        app.receive(rid,raw,headers)
        self.assertEqual(len(self.sent),1)
        app.receive(rid,raw,headers)
        self.assertEqual(len(self.sent),1)
        app.revoke(rid)
        with self.assertRaises(Rejected): app.receive(rid,*helper.envelope(event_id='after-revoke'))
        self.assertEqual(len(self.sent),1)

if __name__=='__main__': unittest.main()
