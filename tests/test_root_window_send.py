"""A root 会話だけ sent to as its window closes: the unlock is asked for (403), not a failure (502),
and the same send goes in once, after it (the relay's socket is this user's only while the window is open).

    python3 -m unittest discover -s tests -v
"""
import json
import os
import pwd
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from test_shared_search import B
from test_send_stopped import SendToStoppedTest, RUN

SID = "abcdef012345"
STUBS = ("ROOT_CHAT_DIR", "CHAT_ROOT_OPEN_WAIT", "load_meta", "chat_ssh", "spawn_kind_of", "chat_is", "chat_mail",
         "append_event", "require_unlock_if_outside_sandbox", "_note_pending_user", "_take_link_priming",
         "long_input_as_file", "_asks_open", "set_task", "_ask_close_later", "root_shell_allowed", "_root_types_talkto")


class Relay:
    """in.sock as the relay makes it; open() / close() as its chown does."""

    def __init__(self, d):
        d.mkdir(parents=True)
        self.path = d / "in.sock"
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(self.path))
        self.srv.listen(16)
        self.got = []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            with c, c.makefile() as f:
                self.got += [json.loads(x)["message"]["content"] for x in f]

    def open(self, on=True):
        os.chmod(self.path, 0o600 if on else 0)

    def wait(self, n):
        for _ in range(100):
            if len(self.got) >= n:
                break
            threading.Event().wait(0.02)
        threading.Event().wait(0.05)
        return self.got

    def end(self):
        self.srv.shutdown(socket.SHUT_RDWR)
        self.srv.close()


@unittest.skipIf(os.geteuid() == 0, "root connects to a closed socket too")
class RootWindowSendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for n in STUBS:
            self.addCleanup(setattr, B, n, getattr(B, n))
        self.events, self.primed, self.by_root = [], [], []
        B.ROOT_CHAT_DIR = Path(self.tmp.name)
        B.CHAT_ROOT_OPEN_WAIT = 0.3
        B.load_meta = lambda s: {"id": s, "preset": "root-shell", "tmux_location": "root", "launch": "claude"}
        B.chat_ssh = B.chat_mail = lambda s: None
        B.spawn_kind_of = lambda s: "root"
        B.chat_is = lambda s: True
        B.append_event = lambda s, e: self.events.append(e) or dict(e, seq=len(self.events))
        B.require_unlock_if_outside_sandbox = lambda *a, **k: None
        B._note_pending_user = B.set_task = B._ask_close_later = lambda *a, **k: None
        B._take_link_priming = lambda s: self.primed.append(s)
        B.long_input_as_file = lambda s, m, t: (t, None)
        B._asks_open = lambda s: False
        B.root_shell_allowed = lambda: True
        B._root_types_talkto = lambda s, t, e: self.by_root.append(t)
        self.relay = Relay(Path(self.tmp.name) / pwd.getpwuid(os.getuid()).pw_name / SID)
        self.addCleanup(self.relay.end)

    def said(self):
        return [e["text"] for e in self.events if e["type"] == "user_message"]

    def test_closed_asks_for_the_unlock_and_leaves_no_trace(self):
        self.relay.open(False)
        with self.assertRaises(B.UnlockRequired) as c:
            B.send_message(SID, "作りもの")
        self.assertEqual(c.exception.tier, "root")
        self.assertEqual((self.events, self.primed), ([], []))
        self.relay.open()
        B.send_message(SID, "作りもの")
        self.assertEqual(self.relay.wait(1), ["作りもの"])
        self.assertEqual(self.said(), ["作りもの"])

    def test_just_unlocked_waits_for_the_relay_to_see_it(self):
        B.CHAT_ROOT_OPEN_WAIT = 5
        self.relay.open(False)
        t = threading.Timer(0.4, self.relay.open)
        t.start()
        self.addCleanup(t.join)
        B.send_message(SID, "作りもの")
        self.assertEqual(self.relay.wait(1), ["作りもの"])

    def test_closed_after_the_line_was_written(self):
        B._chat_root_open, saved = (lambda s: self.relay.open(False)), B._chat_root_open
        self.addCleanup(setattr, B, "_chat_root_open", saved)
        with self.assertRaises(B.UnlockRequired):
            B.send_message(SID, "作りもの")
        self.assertEqual([e["type"] for e in self.events], ["user_message", "system"])
        self.assertIn("届いていません", self.events[1]["text"])
        self.assertEqual(self.relay.wait(0), [])

    def test_an_ended_ai_is_not_an_unlock(self):
        self.relay.path.unlink()
        with self.assertRaises(B.ChatSendGone):
            B.send_message(SID, "作りもの")

    def test_a_talkto_with_the_window_closed_is_still_roots_to_type(self):
        self.relay.open(False)
        B.root_shell_allowed = lambda: False
        with B._talkto_relaying():
            B.send_message(SID, "作りもの")
        self.assertEqual(self.by_root, ["作りもの"])


class RouteTest(unittest.TestCase):
    """POST /messages: 403 with the tier, and the same 送る印 goes in after the unlock."""

    def setUp(self):
        B._send_ids.clear()
        SendToStoppedTest.setUp(self)

    tearDown = SendToStoppedTest.tearDown
    make = SendToStoppedTest.make
    events = SendToStoppedTest.events
    post = SendToStoppedTest.post

    def test_the_same_send_goes_in_once_after_the_unlock(self):
        ok = B.send_message

        def closed(*a, **k):
            raise B.UnlockRequired("root の窓が閉じています", tier="root")
        B.send_message = closed
        body = {"text": "作りもの", "send_id": "a1b2c3d4e5"}
        code, got = self.post(RUN, dict(body))
        self.assertEqual((code, got.get("unlock_required"), got.get("tier")), (403, True, "root"))
        B.send_message = ok
        self.assertEqual(self.post(RUN, dict(body)), (202, {"ok": True}))
        self.assertTrue(self.post(RUN, dict(body))[1].get("duplicate"))
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
