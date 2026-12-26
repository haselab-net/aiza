"""A session whose meta.json is in a tree its box can write (the Email box's mailbox/.aiza, a devbox's
~/sandhome/.aiza) never names the host/root pane aiza touches other than its own id (漏洩対策の再々監査, 担当: 強い方, 2026-12-17). Such a meta is not taken as a session at
all (_meta_fits_root), so no way -- with the window or with none (idle, the filter's, stop-later,
talkto, spawn_exempt, share_waived, ext_unlock_exempt) -- types into, stops or kills that pane.
The host-only store's attach (HOST_SESSIONS_DIR) is named otherwise on purpose and stays.

    python3 -m unittest test_windowless_pane
"""
import json
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

SID = "a1a1a1a1a1a1"
MAIL = Path("/made-up/mailbox/.aiza")
SAND = Path("/made-up/sandhome/.aiza")
HOST = Path("/made-up/state/sessions")


class MetaPaneNameTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.multiple(B, MAIL_SESSIONS_DIR=MAIL, SESSIONS_DIR=SAND, HOST_SESSIONS_DIR=HOST,
                                SESSION_STORE_ENABLED=False, MAIL_TREE_PRESETS={"mail-tui", "mail-shell"},
                                _preset_location_ok=lambda meta: True, log=lambda *a, **k: None)
        p.start()
        self.addCleanup(p.stop)
        B._meta_other_pane_logged.clear()

    def fits(self, root, preset, loc, **name):
        return B._meta_fits_root(root / SID, dict({"id": SID, "preset": preset, "tmux_location": loc}, **name))

    def test_a_box_tree_names_only_its_own_pane(self):
        for root, preset in ((MAIL, "mail-tui"), (MAIL, "mail-shell"), (SAND, "claude-tui"), (SAND, "shell")):
            for loc in ("host", "root"):
                with self.subTest(root=str(root), preset=preset, loc=loc):
                    self.assertTrue(self.fits(root, preset, loc))                       # none: its id
                    self.assertTrue(self.fits(root, preset, loc, tmux_name=SID))
                    self.assertFalse(self.fits(root, preset, loc, tmux_name="someone-elses-pane"))

    def test_a_container_pane_and_the_host_store_are_not_this_rule(self):
        self.assertTrue(self.fits(SAND, "claude-tui", "container", tmux_name="another"))
        self.assertTrue(self.fits(HOST, "shell", "host", tmux_name="an-attached-tmux-session"))   # attach

    def stub_meta(self, meta):
        return mock.patch.multiple(B, session_dir=lambda sid, **kw: MAIL / sid,
                                   sb_read_text_cached=lambda p: json.dumps(meta))

    def test_load_meta_does_not_take_it(self):
        meta = {"id": SID, "preset": "mail-tui", "tmux_location": "host", "tmux_name": "someone-elses-pane"}
        with self.stub_meta(meta):
            self.assertIsNone(B.load_meta(SID))
        with self.stub_meta(dict(meta, tmux_name=SID)):
            self.assertEqual(B.load_meta(SID)["tmux_name"], SID)

    def test_no_way_touches_the_pane_it_names(self):
        # every gate's way open (as spawn_exempt and the others make it): still not that pane
        meta = {"id": SID, "preset": "mail-tui", "tmux_location": "host", "tmux_name": "someone-elses-pane"}
        touched = []
        with self.stub_meta(meta), \
                mock.patch.multiple(B, require_unlock_if_outside_sandbox=lambda loc: None,
                                    tmux_exec=lambda loc, args, **k: touched.append((loc, args)),
                                    send_key=lambda *a, **k: touched.append(a),
                                    _graceful_claude_exit=lambda *a: touched.append(a),
                                    _cards_orphan=lambda sid: None, append_event=lambda sid, ev: None,
                                    chat_is=lambda sid: False):
            B._stop_session_locked(SID)
            try:
                B.send_message(SID, "made-up text")
            except Exception:   # noqa: BLE001 -- no session: whatever it answers, not the pane
                pass
        self.assertFalse([t for t in touched if "someone-elses-pane" in repr(t)], touched)
        self.assertFalse([t for t in touched if t and t[0] in ("host", "root")], touched)


if __name__ == "__main__":
    unittest.main()
