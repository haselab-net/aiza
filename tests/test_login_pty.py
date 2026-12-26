"""Login without a screen: the backend runs the login command on its own pty,
says the URL in the chat, hands the user's line to it, and records the end.

    python3 -m unittest discover -s tests -v
"""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

FAKE = r'''
import sys
print("Opening browser to sign in\u2026")
sys.stdout.write("visit:\n\x1b]8;;https://example.test/oauth?x=1\x07\x1b[94mhttps://example.test/oauth?x=1\x1b[39m\x1b]8;;\x07\n")
sys.stdout.write("Paste code here if prompted > "); sys.stdout.flush()
code = sys.stdin.readline().strip()
print("Login successful" if code == "good-code" else "Login failed")
sys.exit(0 if code == "good-code" else 1)
'''

# A tool that draws its input box again (ink's TextInput) after reading the line.
REDRAW = r'''
import sys
sys.stdout.write("Paste code here > "); sys.stdout.flush()
code = sys.stdin.readline().strip()
sys.stdout.write("\rPaste code here > " + code + "\n")
sys.stdout.write("\rPaste code here > " + code.split("#")[0] + "\n")
sys.stdout.write("\x1b[2KPaste code here > " + code.split("#")[-1] + "\n")
sys.stdout.write("Login failed\n")
'''


# A redraw that arrives in two pieces, a quiet moment between them.
SPLIT = r'''
import sys, time
sys.stdout.write("Paste code here > "); sys.stdout.flush()
code = sys.stdin.readline().strip()
sys.stdout.write("\\rPaste code here > " + code[:9]); sys.stdout.flush()
time.sleep(1.0)
sys.stdout.write(code[9:] + "\\n"); sys.stdout.flush()
time.sleep(0.5)
sys.stdout.write("Login failed\\n")
'''


class LoginPtyTest(unittest.TestCase):
    def test_text_strips_escapes_keeps_url_once(self):
        raw = b"a\r\n\x1b]8;;https://h/p?q=1\x07\x1b[94mhttps://h/p?q=1\x1b[39m\x1b]8;;\x07\r\nb"
        self.assertEqual(B.login_pty_text(raw), "a\nhttps://h/p?q=1\nb")

    def test_scopes(self):
        self.assertIn("claude-login", B.LOGIN_PTY_PRESETS)
        self.assertIn("codex-login-host", B.LOGIN_PTY_PRESETS)
        self.assertNotIn("claude-login-root", B.LOGIN_PTY_PRESETS)
        self.assertNotIn("codex-login-root", B.LOGIN_PTY_PRESETS)

    def test_argv_host_and_container(self):
        argv, env, _ = B.login_pty_argv(B.TMUX_PRESETS["claude-login"])
        self.assertEqual(argv, ["sandbox", "--stdin", "exec", "--", "/usr/bin/script",
                                "-qef", "--echo", "never", "-c", "exec claude auth login", "/dev/null"])
        other, _, _ = B.login_pty_argv(B.TMUX_PRESETS["codex-login"])
        self.assertEqual(other[-2], "exec codex login --device-auth")
        argv, env, cwd = B.login_pty_argv(B.TMUX_PRESETS["claude-login-host"])
        self.assertEqual(argv[1:], ["auth", "login"])

    def _claude_login_over(self, script, age=0.0, typed=False, cancelled=False):
        """A Claude login whose program ends by itself: what is left of its chat."""
        events, meta = [], {"id": "s2", "preset": "claude-login-home1", "created_ts": time.time() - age}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(
                B, append_event=lambda sid, ev: events.append(ev), load_meta=lambda sid: meta,
                save_meta=lambda sid, m: None, delete_session=lambda sid: events.append({"type": "deleted"})):
            t = B.start_login_pty("s2", [sys.executable, "-c", script], dict(__import__("os").environ), tmp, quiet=0.1)
            if typed:
                B._login_ptys["s2"]["typed"].add("a-code-of-theirs")
            if cancelled:
                B._login_pty_cancelled.add("s2")
                self.addCleanup(B._login_pty_cancelled.discard, "s2")
            t.join(10)
        return events

    def test_its_end_is_seen_while_something_it_left_holds_the_terminal(self):
        left = ("import subprocess, sys; "
                "subprocess.Popen(['sleep', '8'], start_new_session=True); print('said', flush=True)")
        began = time.time()
        events = self._claude_login_over(left)
        self.assertLess(time.time() - began, 5)
        self.assertIn("session_ended", [e["type"] for e in events])
        self.assertIn("said", repr(events))

    def test_one_that_said_nothing_did_not_succeed(self):
        self.assertIn("Login failed", repr(self._claude_login_over("pass")))

    def test_a_login_over_at_once_stays_and_says_why(self):
        # 2026-12-25: a home PC's ended within a second and took its reason with it
        over = "import time; time.sleep(.5); print('cannot do that here')"
        events = self._claude_login_over(over)
        self.assertIn("cannot do that here", repr(events))
        self.assertEqual(events[-1]["type"], "session_ended")
        for kw in ({"age": B.CLAUDE_LOGIN_MIN_SECONDS}, {"typed": True}, {"cancelled": True}):
            self.assertEqual(self._claude_login_over(over, **kw)[-1]["type"], "deleted", kw)

    def _run(self, answer, script=FAKE, wait="Paste code"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        events, saved = [], {}
        meta = {"id": "s1", "preset": "codex-login", "pty_login": True, "stopped": False}
        stubs = {
            "append_event": lambda sid, ev: events.append(ev),
            "load_meta": lambda sid: meta,
            "save_meta": lambda sid, m: None,
            "delete_session": lambda sid: events.append({"type": "deleted"}),
        }
        for k, v in stubs.items():
            saved[k] = getattr(B, k)
            setattr(B, k, v)
        self.addCleanup(lambda: [setattr(B, k, v) for k, v in saved.items()])
        t = B.start_login_pty("s1", [sys.executable, "-c", script], dict(__import__("os").environ), tmp.name, quiet=0.1)
        for _ in range(100):
            if any(wait in (e.get("text") or "") for e in events):
                break
            time.sleep(0.05)
        said = "\n".join(e.get("text", "") for e in events)
        if script is FAKE:
            self.assertIn("https://example.test/oauth?x=1", said)
            self.assertEqual(said.count("https://example.test/oauth?x=1"), 1)
        self.assertNotIn("\x1b", said)
        B.login_pty_write("s1", answer)
        t.join(5)
        return events

    def test_good_code_ends_ok(self):
        events = self._run("good-code")
        self.assertTrue(any("Login successful" in (e.get("text") or "") for e in events))
        self.assertEqual(events[-1]["type"], "session_ended")
        self.assertNotIn("s1", B._login_ptys)

    def test_bad_code_says_failed(self):
        events = self._run("nope")
        self.assertTrue(any("Login failed" in (e.get("text") or "") for e in events))
        self.assertNotIn("nope", repr(events))   # not echoed back into the chat

    def test_a_redrawn_input_box_does_not_leak_the_code(self):
        events = self._run("SECRETCODE123#statevalue99", script=REDRAW, wait="Paste code")
        said = repr(events)
        self.assertNotIn("SECRETCODE123", said)
        self.assertNotIn("statevalue99", said)
        self.assertNotIn("SECRETCODE", said)

    def test_a_redraw_in_two_pieces_does_not_leak_the_middle(self):
        events = self._run("SECRETCODE123#statevalue99", script=SPLIT, wait="Paste code")
        time.sleep(2.0)
        said = repr(events)
        for part in ("SECRET", "ETCODE", "DE123", "CODE123", "state", "value99"):
            self.assertNotIn(part, said)
        self.assertIn("Paste code here >", said)

    def test_mask_cuts_and_prefixes(self):
        typed = {"SECRETCODE123#statevalue99"}
        self.assertEqual(B.login_mask("> SECRETCODE123#statevalue99", typed), f"> {B.LOGIN_PTY_MASK}")
        self.assertEqual(B.login_mask("> x#statevalue99", typed), f"> x#{B.LOGIN_PTY_MASK}")
        self.assertEqual(B.login_mask("> SECRETCO", typed), f"> {B.LOGIN_PTY_MASK}")
        self.assertEqual(B.login_mask("Paste code here > ", typed), "Paste code here > ")

    def test_only_what_this_process_made_is_a_login(self):
        self.assertFalse(B.is_pty_login("zzz-never"))
        B._login_pty_ids.add("made-here")
        self.assertTrue(B.is_pty_login("made-here"))

    def test_nothing_from_others_is_written(self):
        B._login_pty_ids.add("s9")
        meta = {"id": "somewhere-else", "preset": "codex-login", "pty_login": True}   # meta.json says another id
        saved = B.load_meta
        B.load_meta = lambda sid: meta
        self.addCleanup(lambda: setattr(B, "load_meta", saved))
        for kw in ({"from_user": "x"}, {"talk_origin": "t"}, {"handoff_reply_id": "h"}):
            with self.assertRaises(RuntimeError):
                B.send_message("s9", "code", True, **kw)

    def test_env_is_cut_down(self):
        import os
        os.environ["AIZA_TEST_SECRET"] = "x"
        self.addCleanup(lambda: os.environ.pop("AIZA_TEST_SECRET", None))
        _, env, _ = B.login_pty_argv(B.TMUX_PRESETS["claude-login-host"])
        self.assertNotIn("AIZA_TEST_SECRET", env)
        self.assertEqual(env["TERM"], "xterm-256color")

    def test_write_after_end_raises(self):
        with self.assertRaises(RuntimeError):
            B.login_pty_write("nobody", "x")


if __name__ == "__main__":
    unittest.main()
