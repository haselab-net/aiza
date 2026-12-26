"""Historical login secrets cannot become search hits or exported context."""
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from test_shared_search import B

class LoginHistory(unittest.TestCase):
    def test_search_skips_login_before_opening_log_for_every_viewer(self):
        sid = 'aaaaaaaaaaaaaaaa'
        for meta in ({'preset': 'codex-login'}, {'preset': 'claude-login-keys'}, {'pty_login': True}):
            for viewer in (None, 'reader'):
                with self.subTest(meta=meta, viewer=viewer), patch.object(B, 'iter_session_dirs', return_value=[Path('/synthetic') / sid]), patch.object(B, 'sb_read_text', return_value=json.dumps(meta)), patch.object(B, 'sb_open') as log:
                    self.assertEqual(B.search_events('SYNTHETICCODE', viewer)['hits'], [])
                    log.assert_not_called()

    def test_other_history_extractors_do_not_read_login_logs(self):
        with patch.object(B, 'load_meta', return_value={'preset': 'codex-login'}), patch.object(B, 'sb_read_text') as read, patch.object(B, 'sb_open') as opened:
            self.assertEqual(B.events_page('synthetic'), ([], False))
            self.assertEqual(B._runtime_history_events('synthetic'), [])
            self.assertEqual(B._last_reply('synthetic'), '')
            self.assertNotIn('SYNTHETICCODE', B.build_transcript('synthetic'))
            B._carry_over_history('synthetic', Path('/nonexistent'))
            read.assert_not_called()
            opened.assert_not_called()
