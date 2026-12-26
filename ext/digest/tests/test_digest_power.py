from types import SimpleNamespace
from unittest.mock import patch
from digest_helpers import B, WithDigest

class PowerTest(WithDigest):
    def test_denied(self):
        req=SimpleNamespace(command='POST')
        with patch.object(self.D,'_power_command') as call, patch.object(self.D.api,'service_power_owner',return_value=False):
            self.assertEqual(self.D.route_power(req,(),{}, {'action':'stop'})[0],403)
            call.assert_not_called()

    def test_owner(self):
        req=SimpleNamespace(command='POST')
        with patch.object(self.D,'_power_command',return_value='off') as call, patch.object(self.D.api,'service_power_owner',return_value=True),patch.object(B,'list_sessions',return_value=[]),patch.object(self.D,'has_digest',return_value=True):
            self.assertEqual(self.D.route_power(req,(),{}, {'action':'stop','user':'else'})[0],400)
            call.assert_not_called()
            self.assertEqual(self.D.route_power(req,(),{}, {'action':'stop'})[1]['state'],'off')
            call.assert_called_once_with('off')
            call.return_value='on'
            self.assertEqual(self.D.route_power(req,(),{}, {'action':'resume'})[1]['state'],'on')
            call.assert_called_with('resume')
            call.return_value=None
            self.assertEqual(self.D.route_power(req,(),{}, {'action':'resume'})[0],503)

    def test_busy(self):
        with patch.object(self.D,'_power_command',return_value='off'),patch.object(B,'list_sessions',return_value=[dict(alive=True,group='digest')]):
            self.assertEqual(self.D.route_power(SimpleNamespace(command='GET'),(),{},None)[1]['state'],'partial')

    def test_paused(self):
        with patch.object(self.D.os,'lstat',return_value=True),patch.object(self.D,'_migrate_waits') as migrate,patch.object(self.D,'run_setup') as setup:
            self.assertTrue(B._group_paused('digest'))
            self.assertFalse(B._group_paused(None))
            self.D.wait_tick()
            migrate.assert_not_called()
            self.assertIsNone(self.D.digest_counts())
            for route in [self.D.route_setup_status,self.D.route_box_login,self.D.route_on,self.D.route_box_session,
                          self.D.route_watch_wake,self.D.route_continue,self.D.route_setup]:
                self.assertEqual(route(None,(),{}, {})[0],409)
            setup.assert_not_called()
