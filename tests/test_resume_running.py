"""One conversation, one running session (the deployment notes, 2026-11-04):
resuming a conversation another session is running is refused with that
session's id, so the page can open it instead of starting a second copy.

    python3 -m unittest discover -s tests -v
"""
import unittest

from test_shared_search import B

CONV = "9548bfee-988a-44c8-813e-99bf3a36b0d0"


class ResumeRunningTest(unittest.TestCase):
    def setUp(self):
        self.rows = []
        stubs = {
            "list_sessions": lambda on_behalf_of=None: self.rows,
            "resolve_workdir": lambda rel, base=None: None,
            "resolve_resume_id": lambda cwd, resume, home=None: resume,
            "_unlockd_call": lambda verb, **fields: {"ok": True, "unlocked": True, "tier": "root"},
            # The first thing made after the check: stop there.
            "session_dir": self._past_the_check,
        }
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)

    class PastTheCheck(Exception):
        pass

    def _past_the_check(self, *a, **k):
        raise self.PastTheCheck()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)

    def test_refused_while_running(self):
        self.rows = [{"id": "840952c959d1", "alive": True, "claude_session_id": CONV}]
        with self.assertRaises(B.ConversationRunning) as cm:
            B.create_session("claude-tui", "Robot", resume=CONV)
        self.assertEqual(cm.exception.session_id, "840952c959d1")

    def test_not_refused_when_stopped_or_other_conversation(self):
        for rows in ([{"id": "a", "alive": False, "claude_session_id": CONV}],
                     [{"id": "a", "alive": True, "claude_session_id": "other"}]):
            self.rows = rows
            with self.assertRaises(self.PastTheCheck):
                B.create_session("claude-tui", "x", resume=CONV)

    def test_an_ssh_machine_that_does_not_answer_is_said_so(self):
        """The desk, 2026-12-18: its session is not written stopped, the page shows it ended, and ↻ said
        「別のチャットで動いています」."""
        sid, up = "840952c959d1", []
        preset = {"claude-tui-winbox": {"command": ["claude"], "location": "ssh:winbox"}}
        stubs = {"TMUX_PRESETS": dict(B.TMUX_PRESETS, **preset), "PRESETS": dict(B.PRESETS, **preset),
                 "SSH_MACHINES": dict(B.SSH_MACHINES, winbox={}),
                 "load_meta": lambda s: {"id": s, "preset": "claude-tui-winbox", "tmux_location": "ssh:winbox",
                                         "claude_session_id": CONV},
                 "ssh_reachable_or_wake": lambda m, **kw: bool(up), "home_machine": lambda m: False}
        for n, v in stubs.items():
            self.addCleanup(setattr, B, n, getattr(B, n))
            setattr(B, n, v)
        with self.assertRaises(B.SshUnreachable) as cm:
            B.create_session("claude-tui-winbox", "x", resume=CONV, replace_session=sid)
        self.assertIn("winbox", str(cm.exception))
        up.append(1)            # it answers, and the session runs there: that one takes it, as before
        with self.assertRaises(B.ConversationRunning) as cm:
            B.create_session("claude-tui-winbox", "x", resume=CONV, replace_session=sid)
        self.assertEqual(cm.exception.session_id, sid)

    def test_a_home_pc_is_not_reached_for_with_the_window_closed(self):
        """The audit: neither asked nor woken before the passkey window."""
        asked, sid = [], "840952c959d1"
        preset = {"claude-tui-home1": {"command": ["claude"], "location": "ssh:home1"}}
        stubs = {"TMUX_PRESETS": dict(B.TMUX_PRESETS, **preset), "PRESETS": dict(B.PRESETS, **preset),
                 "SSH_MACHINES": dict(B.SSH_MACHINES, home1={"home": True, "active": True, "reg": "r1"}),
                 "load_meta": lambda s: {"id": s, "preset": "claude-tui-home1", "tmux_location": "ssh:home1",
                                         "home_reg": "r1", "claude_session_id": CONV},
                 "_unlockd_call": lambda verb, **fields: {"ok": False},
                 "ssh_reachable_or_wake": lambda m, **kw: asked.append(m) or False}
        for n, v in stubs.items():
            self.addCleanup(setattr, B, n, getattr(B, n))
            setattr(B, n, v)
        with self.assertRaises(B.UnlockRequired):
            B.create_session("claude-tui-home1", "x", resume=CONV, replace_session=sid)
        self.assertEqual(asked, [])


if __name__ == "__main__":
    unittest.main()
