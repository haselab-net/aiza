"""Login prompt handoff. Synthetic events only; never start a login."""
import io
import queue
import unittest
from unittest.mock import patch
from test_shared_search import B


class Prompt(unittest.TestCase):
    sid = "0123456789ab"
    gen = "a" * 48

    def setUp(self):
        self.h = object.__new__(B.Handler)
        self.h.wfile = io.BytesIO()
        self.q = queue.Queue()
        for p in (patch.object(B.threading, "Timer"), patch.object(B, "_window_still_authorized", return_value=True),
                  patch.object(B._REQ, "unlock_key", "test-owner", create=True),
                  patch.object(B._REQ, "root_cli", False, create=True),
                  patch.object(B._REQ, "window_generation", self.gen, create=True),
                  patch.dict(B._root_login_bindings, {self.sid: {"generation":self.gen}})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(B._login_prompt_clear, self.sid, end=True)

    def attach(self, q=None, viewer=None, gen=None):
        with B._subscribers_lock:
            B._login_prompt_attach(self.sid, q or self.q, viewer, gen or self.gen)

    def write(self, auth=lambda:True):
        marker, token = self.q.get_nowait()
        self.assertIs(marker, B._LOGIN_TICKET)
        return B._login_prompt_write(self.h,self.sid,self.q,token,None,self.gen,auth)

    def start(self, preset="claude-login-root"):
        B._login_prompt_start(self.sid,preset)

    def emit(self, text="SYNTHETIC"):
        with patch.object(B,"append_event") as disk:
            B._login_agent_output(self.sid,text)
            disk.assert_not_called()

    def test_four_delayed_subscriptions(self):
        for p in ("claude-login","claude-login-host","claude-login-mail","claude-login-root"):
            with self.subTest(preset=p):
                self.start(p)
                self.emit()
                self.attach()
                self.assertTrue(self.write())
                self.assertIn(b"SYNTHETIC",self.h.wfile.getvalue())
                self.h.wfile = io.BytesIO()
                self.attach(queue.Queue())
                self.assertTrue(self.q.empty())

    def test_a_home_pc_counts_among_them_a_lab_machine_does_not(self):
        with patch.dict(B._LOGIN_PROMPT_TIERS, {"claude-login-home1": "host"}):
            self.start("claude-login-home1")
            self.emit()
            self.attach(gen="b" * 48)       # another window: nothing
            self.assertTrue(self.q.empty())
            self.attach()
            self.assertTrue(self.write())
            self.assertIn(b"SYNTHETIC", self.h.wfile.getvalue())
        for m in B.SSH_MACHINES:
            self.assertEqual(f"claude-login-{m}" in B._LOGIN_PROMPT_TIERS, B.home_machine(m), m)

    def test_live_and_split(self):
        self.start()
        self.attach()
        self.emit()
        self.emit()
        self.assertTrue(self.write())
        self.assertTrue(self.q.empty())
        self.assertEqual(self.h.wfile.getvalue().count(b"SYNTHETIC"),2)

    def test_wrong_browser_or_viewer(self):
        self.start()
        self.emit()
        self.attach(viewer="other")
        self.attach(gen="b"*48)
        with patch.object(B._REQ,"unlock_key","other"):
            self.attach()
        self.assertTrue(self.q.empty())
        self.attach()
        self.assertTrue(self.write())

    def test_revoke_at_send(self):
        self.start()
        self.emit()
        self.attach()
        B._window_still_authorized.return_value=False
        self.assertFalse(self.write())
        self.assertFalse(self.h.wfile.getvalue())

    def test_clear_or_replace(self):
        for op in [lambda:B._login_prompt_clear(self.sid),lambda:B._login_prompt_clear(self.sid,end=True),
                   self.start,lambda:self.attach(queue.Queue())]:
            self.start()
            self.emit()
            self.attach()
            op()
            self.write()
            self.assertFalse(self.h.wfile.getvalue())

    def test_limit_and_expiry(self):
        self.start()
        self.emit("あ"*4000)
        self.emit("あ"*1500)
        self.emit()
        self.attach()
        self.assertTrue(self.q.empty())
        self.start()
        self.emit()
        self.attach()
        with patch.object(B.time,"monotonic",return_value=float("inf")):
            self.write()
            self.assertFalse(self.h.wfile.getvalue())

    def test_other_presets_excluded(self):
        self.start("codex-login")
        self.assertNotIn(self.sid,B._login_prompts)

    def test_input_invalidates_ticket_but_keeps_live_stream(self):
        for text in ["", "  ", "synthetic"]:
            self.start("claude-login-host")
            self.attach()
            self.emit("OLD")
            with patch.dict(B._login_ptys,{self.sid:dict(fd=30,typed=set())}), patch.object(B,"load_meta",return_value={}), patch.object(B.os,"write",side_effect=lambda fd,b:len(b)):
                B.login_pty_write(self.sid,text)
            self.emit("NEXT")
            self.assertTrue(self.write())
            self.assertTrue(self.write())
            self.assertNotIn(b"OLD",self.h.wfile.getvalue())
            self.assertIn(b"NEXT",self.h.wfile.getvalue())
            self.h.wfile=io.BytesIO()

    def test_timeout_live_only(self):
        self.start()
        self.emit("OLD")
        B._login_prompt_clear(self.sid,live=True)
        self.emit("NOT_SUBSCRIBED")
        self.attach()
        self.assertTrue(self.q.empty())
        self.emit("NEXT")
        self.assertTrue(self.write())
        self.assertIn(b"NEXT",self.h.wfile.getvalue())
        self.assertNotIn(b"OLD",self.h.wfile.getvalue())
