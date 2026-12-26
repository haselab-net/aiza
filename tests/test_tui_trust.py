"""Claude's and Codex's question whether to trust the folder, on a screen: a start with confirmations
outside the boxes leaves it to the user, tells them, and types nothing into it meanwhile.

    python3 -m unittest discover -s tests -v
"""
import os
import subprocess
import unittest
from unittest import mock

import test_kind_place as K
from test_kind_place import B

# as Claude Code 2.1.357 draws it (its folder's name changed)
CLAUDE = """────────────────────────
 Trust this folder?
 /srv/clone
 Files here can run code without asking. Learn more
 ❯ No, exit
   Yes, I trust this folder
 enter to confirm · esc to cancel

"""
CODEX = """  Do you trust the contents of this directory?
› 1. Yes, continue
  2. No, quit
  Press enter to continue"""
# as Codex 0.180.0 draws it, 100 and 26 wide, and its /model
CODEX_180 = """  Folder access
  /srv/clone
  Trust this folder? Codex can read, edit, and run files here, subject to your permission
  settings. Folder settings can run code automatically, even without a model request. Continue
  only if you trust these files. Your trust decision will be saved.

› 1. Trust and continue
  2. Back to Agent Command Center

  enter continue · esc back · ^c quit"""
CODEX_180_NARROW = """  decision will be
  saved.

› 1. Trust and continue
  2. Back to Agent Command
     Center

  enter continue · esc
  back"""
CODEX_MODEL = """  Select Model and Effort
› 1. GPT-6.3 Astra (current)
  2. GPT-6.2 Sol
↓
  enter select · esc back"""
# a question in words nobody knows yet: by its keys, by its rows
NEW_WORDS = CODEX_180.replace("Trust and continue", "Open it").replace("Back to", "Leave for")
NEW_ROWS = NEW_WORDS.split("  enter continue")[0]
READY = "────\n❯ \n────\n  ? for shortcuts"
CODEX_READY = "────\n› Ask Codex to do anything\n────\n  ← for agents"
NARROW = """──────────────
 Trust this
 folder?
 ❯ No, exit
   Yes, I trust
   this folder
 enter to
 confirm · esc
 to cancel"""
SID = "abcdef012345"


class ScreenTest(unittest.TestCase):
    def test_told_from_an_input_line_and_from_a_talk_about_it(self):
        for s in (CLAUDE, CODEX, NARROW, CODEX_180, CODEX_180_NARROW, CODEX_180.replace("› 1.", "  1.").replace("  2.", "› 2."),
                  CLAUDE.replace("esc to cancel", "Esc to exit"), CLAUDE.replace("❯ No", "  No").replace("  Yes", "❯ Yes")):
            self.assertTrue(B.trust_question_shown(s))
            self.assertTrue(B.screen_is_waiting(s))
        for s in ("", READY, CLAUDE + READY, CLAUDE + "user@host:~$ ", "Yes, I trust this folder\nenter to confirm",
                  "● No, exit と Yes, I trust this folder の画面\n enter to confirm"):
            self.assertFalse(B.trust_question_shown(s), s)

    def test_the_input_box(self):
        for s in (READY, CODEX_READY, "\x1b[2m" + READY, READY.replace("❯ ", '❯ Try "x"')):
            self.assertTrue(B.agent_input_shown(s), s)
        for s in ("", CLAUDE, CODEX, NARROW, "~/x\n❯ claude", CLAUDE.split(" enter to")[0], "────\n❯ 1. Resume\n────",
                  "────\n────", "────"):
            self.assertFalse(B.agent_input_shown(s), s)

    def test_a_menu_by_its_shape(self):
        for s in (CODEX_180, CODEX_180_NARROW, CODEX_MODEL, NEW_WORDS, NEW_ROWS, CLAUDE,
                  "Do you want to proceed?\n❯ 1. Yes\n  2. No\n\n Esc to cancel · Tab to amend",
                  "  a\n Enter to select · ↑/↓ to navigate · Esc to cancel"):
            self.assertTrue(B.menu_shown(s), s)
            self.assertFalse(B.agent_input_shown(s), s)
        for s in ("", READY, CODEX_READY, CODEX_180 + "\n" + CODEX_READY, CODEX_180 + "\nuser@host:~$ ", CODEX_180 + "\n❯ ",
                  NEW_ROWS + "\nuser@host:~$ ", "1. a\n2. b", "~/x\n❯ claude", "◦ Working (1s • esc to interrupt)",
                  "› 1. Watch now\n  enter select · esc dismiss · type to continue\n" + CODEX_READY):
            self.assertFalse(B.menu_shown(s), s)

    def test_not_an_input_line(self):
        with mock.patch.dict(B._latest_screen, {SID: CLAUDE}):
            self.assertFalse(B._input_ready(SID))
        with mock.patch.dict(B._latest_screen, {SID: READY}):
            self.assertTrue(B._input_ready(SID))


class AsksTest(unittest.TestCase):
    def test_whose_answer_it_is(self):
        home = str(B.HOME)
        with mock.patch.object(B, "ssh_per_user", lambda m: m == "own"), \
             mock.patch.object(B, "home_location", lambda loc: loc == "ssh:home1"), \
             mock.patch.object(B, "MAIL_PRESETS", {"mail-tui"}):
            for want, *a in ((True, "host", "host-shell", False, "/srv/x"), (True, "root", "root-shell", False, "/srv/x"),
                             (True, "ssh:m", "t", False, "/d/x"), (True, "ssh:m", "t", False, None),
                             (True, "ssh:own", "t", False, "/d/x"), (True, "ssh:home1", "t", True, "/d/x"),
                             (True, "root", "root-shell", False, "/root/x"),
                             # as before: no confirmations, the boxes, the user's own home folder
                             (False, "host", "host-shell", True, "/srv/x"), (False, "ssh:m", "t", True, "/d/x"),
                             (False, "container", "claude-tui", False, "/srv/x"), (False, "host", "mail-tui", False, "/srv/x"),
                             (False, "host", "host-shell", False, home), (False, "host", "host-shell", False, None),
                             (False, "root", "root-shell", False, "/root"), (False, "ssh:own", "t", False, None)):
                self.assertIs(B._trust_asks(*a), want, a)


class Base(unittest.TestCase):
    def setUp(self):
        K.KindPlaceTest.setUp(self)
        self.addCleanup(K.KindPlaceTest.tearDown, self)
        self.events, self.pushed, self.pane, self.comm = [], [], "", "bash"
        for name, v in {"_trust_left": {}, "_latest_screen": {}, "_screen_waiting": {},
                        "append_event": lambda sid, ev, **k: self.events.append(ev) or dict(ev, seq=1),
                        "push_later": lambda sid, text, kind=None: self.pushed.append(kind),
                        "tmux_query": lambda loc, args, **k: subprocess.CompletedProcess(
                            args, 0, self.comm if args[0] == "display-message" else self.pane, "")}.items():
            p = mock.patch.object(B, name, v)
            p.start()
            self.addCleanup(p.stop)

    def show(self, sid, screen):
        """What the watcher does with a new screen."""
        self.pane = B._latest_screen[sid] = screen
        B._screen_waiting[sid] = B.screen_is_waiting(screen)
        B._trust_screen(sid, screen)

    def texts(self):
        return [e.get("text") for e in self.events]


class StartTest(Base):
    def start(self, preset, skip, cwd="/srv/clone"):
        """(the question is pressed for the user, left to them)"""
        pressed = []
        with mock.patch.object(B, "_accept_workspace_trust_if_shown", lambda loc, sid, **k: pressed.append(loc)), \
             mock.patch.object(B, "resolve_host_workdir", lambda c: c), mock.patch.object(B, "resolve_root_workdir", lambda c: c), \
             mock.patch.object(B, "resolve_workdir", lambda c: c), mock.patch.object(B, "_start_runtime", lambda p, *a: (p, False)), \
             mock.patch.object(B, "_register_root_codex_tui_run", lambda *a: None):
            meta = B.create_session(preset, "x", cwd=cwd, skip_permissions=skip, _attach=B._ATTACH_SCREEN)
        return bool(pressed), meta["id"] in B._trust_left

    def test_starts(self):
        for preset in ("claude-host", "claude-root", "codex-host", "codex-root"):
            self.assertEqual(self.start(preset, False), (False, True), preset)
        self.assertEqual(self.start("claude-root", True), (False, True))    # root's always has confirmations
        self.assertEqual(self.start("claude-root", False, "/root"), (True, False))
        for preset, skip in (("claude-host", True), ("codex-host", True), ("claude-tui", False), ("claude-tui", True)):
            self.assertEqual(self.start(preset, skip), (True, False), (preset, skip))

    def test_a_resumed_one(self):
        conv = "0b7e6c1e-1111-4222-8333-444455556666"
        for skip in (True, False):
            pressed = []
            B._trust_left.clear()
            sid = "abcdef01234" + "01"[skip]
            (self.root / "sessions" / sid).mkdir()
            B.save_meta(sid, {"id": sid, "preset": "host-shell", "tmux_location": "host", "launch": "claude", "stopped": True,
                              "claude_session_id": conv, "skip_permissions": skip, "created_ts": 1, "label": "x"})
            with mock.patch.object(B, "_accept_workspace_trust_if_shown", lambda *a, **k: pressed.append(a)), \
                 mock.patch.object(B, "resolve_host_workdir", lambda c: c), \
                 mock.patch.object(B, "find_transcript_cwd", lambda *a: "/srv/clone"), \
                 mock.patch.object(B, "list_sessions", lambda *a, **k: []), \
                 mock.patch.object(B, "_start_runtime", lambda p, *a: (p, False)):
                B.create_session("host-shell", None, resume=conv, replace_session=sid, skip_permissions=skip,
                                 _attach=B._ATTACH_SCREEN)
            self.assertEqual((bool(pressed), bool(B._trust_left)), (skip, not skip))


class LeftTest(Base):
    def setUp(self):
        super().setUp()
        self.meta = {"id": SID, "preset": "host-shell", "tmux_location": "host", "launch": "claude", "created_ts": 1}
        for name, v in {"load_meta": lambda sid: self.meta, "require_unlock_if_outside_sandbox": lambda *a, **k: None,
                        "chat_is": lambda sid: False, "_start_stuck_input_check": lambda *a: None,
                        "_take_link_priming": lambda sid: None,
                        "tmux_exec_text": lambda loc, args, text, **k: self.calls.append((loc, args)) or
                        subprocess.CompletedProcess(args, 0, "", "")}.items():
            p = mock.patch.object(B, name, v)
            p.start()
            self.addCleanup(p.stop)
        B._trust_leave(SID, shell=True)

    def refused(self, **kw):
        self.calls.clear()
        self.events.clear()
        try:
            B.send_message(SID, "jjj", **kw)
        except B.TrustAsked as e:
            self.assertEqual((self.calls, self.events), ([], []))     # nothing typed, nothing said as sent
            return str(e)
        self.assertTrue(self.calls)

    def test_the_route_answers_a_state_with_the_reason(self):
        """POST .../messages: 409 with why, no line in the chat; any other failure stays a 502 (2026-12-25)."""
        got = []
        h = mock.Mock(_send_ok=False, _json=lambda code, obj: got.append((code, obj)))
        self.pane = CLAUDE
        with mock.patch.object(B, "checked_note", lambda sid: None):
            B.Handler._post_messages(h, SID, self.meta, {"text": "jjj"}, None)
            self.assertEqual(got, [(409, {"error": B.TRUST_NOT_SENT, "not_sent": True})])
            self.assertEqual((self.calls, self.events, h._send_ok), ([], [], False))
            with mock.patch.object(B, "send_message", side_effect=RuntimeError("x")):
                B.Handler._post_messages(h, SID, self.meta, {"text": "jjj"}, None)
        self.assertEqual(got[1][0], 502)
        self.assertEqual(len(self.events), 1)

    def test_told_once_and_until_the_input_line(self):
        self.show(SID, "$ claude")
        self.assertEqual(self.events, [])
        self.show(SID, CLAUDE)
        self.show(SID, CLAUDE.replace("❯ No", "  No"))
        self.assertEqual((self.texts(), self.pushed), ([B.TRUST_ASK_NOTE], ["trust"]))
        self.assertTrue(B._screen_waiting[SID])
        self.show(SID, READY)
        self.assertNotIn(SID, B._trust_left)

    def test_no_text_goes_into_it(self):
        self.pane = CLAUDE              # not seen by the watcher yet
        self.assertEqual(self.refused(), B.TRUST_NOT_SENT)
        self.pane = "$ claude"
        self.assertEqual(self.refused(), B.TRUST_STARTING)
        self.show(SID, CLAUDE)
        for kw in ({}, {"submit": False}, {"from_user": "🔗 x", "talk_origin": None}):
            self.assertEqual(self.refused(**kw), B.TRUST_NOT_SENT)
        B._trust_left.clear()           # started before this backend was
        self.assertEqual(self.refused(), B.TRUST_NOT_SENT)
        B._latest_screen.clear()        # and has not read the pane yet
        self.assertEqual(self.refused(), B.TRUST_NOT_SENT)
        self.show(SID, READY)
        self.assertIsNone(self.refused())

    def test_the_mark_stays_until_the_input_box(self):
        for s in ("~/x\n❯ claude", CLAUDE.split(" enter to")[0]):
            self.show(SID, s)
            self.assertEqual(self.refused(), B.TRUST_STARTING, s)
            self.assertFalse(B._input_ready(SID))
        self.show(SID, CLAUDE)
        self.assertEqual((self.texts(), self.pushed), ([B.TRUST_ASK_NOTE], ["trust"]))

    def test_codex_0_180(self):
        for s in (CODEX_180, CODEX_180_NARROW):
            self.events.clear()
            B._trust_leave(SID, codex=True, shell=True)
            self.show(SID, s)
            self.assertEqual(self.texts(), [B.TRUST_ASK_NOTE])
            B._trust_left.clear()           # started before this backend was, its screen read or not
            self.assertEqual(self.refused(), B.TRUST_NOT_SENT)
            B._latest_screen.clear()
            self.assertEqual(self.refused(), B.TRUST_NOT_SENT)

    def test_a_question_in_unknown_words(self):
        for s in (NEW_WORDS, NEW_ROWS):
            self.events.clear()
            self.pushed.clear()
            B._trust_leave(SID, codex=True, shell=True)
            self.show(SID, s)
            self.show(SID, s + " ")
            self.assertEqual((self.texts(), self.pushed), ([B.MENU_ASK_NOTE], ["trust"]))
            self.assertEqual(self.refused(), B.MENU_NOT_SENT)
            B._trust_left.clear()
            self.assertEqual(self.refused(), B.MENU_NOT_SENT)
            self.assertFalse(B._input_ready(SID))
            B._latest_screen.clear()
            self.assertEqual(self.refused(), B.MENU_NOT_SENT)
        B._trust_leave(SID, codex=True, shell=True)
        self.show(SID, NEW_WORDS)
        self.events.clear()
        self.show(SID, CODEX_180)           # the folder question after another one is told too
        self.assertEqual(self.texts(), [B.TRUST_ASK_NOTE])

    def test_a_menu_takes_the_users_own_keys_only(self):
        B._trust_left.clear()
        self.show(SID, CODEX_MODEL)
        for kw in ({}, {"from_user": "🔗 x", "submit": False}, {"talk_origin": "abcdef012346"}):
            self.assertEqual(self.refused(**kw), B.MENU_NOT_SENT)
        B.send_message(SID, "jj", submit=False)
        self.assertTrue(self.calls)
        self.calls.clear()
        B.send_message(SID, "2")
        self.assertTrue(self.calls)
        self.calls.clear()
        for kw in ({"from_user": "🔗 x"}, {"talk_origin": "abcdef012346"}):
            with self.assertRaises(B.TrustAsked):
                B.send_message(SID, "2", **kw)
        self.pane = CODEX_READY             # answered a moment ago, the watcher behind
        self.assertIsNone(self.refused())
        B._latest_screen[SID] = CODEX_MODEL
        self.pane = ""                      # cannot be looked at: what was seen last
        self.assertEqual(self.refused(), B.MENU_NOT_SENT)

    def test_codex_draws_its_box_before_its_question(self):
        B._trust_leave(SID, codex=True, shell=True)
        self.show(SID, CODEX_READY)
        self.assertEqual(self.refused(), B.TRUST_STARTING)
        self.show(SID, CODEX)
        self.assertEqual(self.texts(), [B.TRUST_ASK_NOTE])
        self.show(SID, CODEX_READY)
        with mock.patch.object(B, "CODEX_READY_HOLD", 0):
            self.assertIsNone(self.refused())

    def test_the_users_shell_after_a_no(self):
        self.show(SID, CLAUDE)
        self.show(SID, "~/x\n❯ ")
        self.comm = "claude"
        B._trust_left[SID]["began"] -= 100
        self.assertEqual(self.refused(), B.TRUST_NOT_SENT)
        self.comm = "bash"
        self.assertIsNone(self.refused())
        B._trust_leave(SID)             # a pane that is no shell's: its command's name says nothing
        B._trust_left[SID]["began"] -= 100
        self.assertEqual(self.refused(), B.TRUST_STARTING)

    def test_a_pane_that_cannot_be_looked_at_keeps_its_question(self):
        self.show(SID, CLAUDE)
        self.pane = B._latest_screen[SID] = ""
        self.comm = ""
        self.assertEqual(self.refused(), B.TRUST_NOT_SENT)

    def test_a_bare_enter_is_the_users_key(self):
        self.show(SID, CLAUDE)
        B.send_message(SID, "")
        self.assertEqual(self.calls[-1][1][-1], "Enter")

    def first(self, *screens, send=None, fail=None):
        """A first message while the pane goes through `screens`, one at each look (1 s)."""
        left = list(screens)
        sent = []

        def ready(sid, wait):
            return B._input_ready(sid)

        with mock.patch.object(B, "_wait_input_ready", ready), \
             mock.patch.object(B.time, "sleep", lambda s: self.show(SID, left.pop(0)) if left else None), \
             mock.patch.object(B, "send_message", side_effect=fail or (lambda sid, text, *a, **k: sent.append(text))):
            (send or B.send_initial_message)(SID, "最初の文")
        return sent

    def test_a_first_message_waits_for_the_answer(self):
        self.show(SID, CLAUDE)
        self.assertEqual(self.first(CLAUDE, READY), ["最初の文"])
        self.assertIn(B.TRUST_FIRST_KEPT + "最初の文", self.texts())        # in the chat all the while

    def test_a_first_message_waits_for_a_menu_too(self):
        B._trust_left.clear()
        self.show(SID, NEW_WORDS)
        self.assertEqual(self.first(NEW_WORDS, CODEX_READY), ["最初の文"])
        self.assertIn(B.MENU_FIRST_KEPT + "最初の文", self.texts())

    def test_a_first_message_refused_after_the_answer(self):
        self.show(SID, CLAUDE)
        self.first(READY, fail=B.UnlockRequired("x", tier="host"))      # the window it was asked in has closed
        self.assertIn(B.TRUST_FIRST_KEPT + "最初の文", self.texts())
        self.assertIn(B.TRUST_FIRST_LOST + "文は上にあります。", self.texts())

    def test_a_first_message_after_a_no_is_given_back(self):
        self.show(SID, CLAUDE)
        B._trust_left[SID]["began"] -= 100
        self.assertEqual(self.first("~/x\n❯ "), [])                 # never typed into the shell
        self.assertIn(B.TRUST_FIRST_KEPT + "最初の文", self.texts())
        self.assertIn(B.TRUST_FIRST_LOST + "文は上にあります。", self.texts())

    def test_a_childs_first_request_waits_too(self):
        spawn = lambda sid, text: B._spawn_first_message(sid, text, "🔗 x")     # noqa: E731
        self.show(SID, CLAUDE)
        self.assertEqual(self.first(CLAUDE, READY, send=spawn), ["最初の文"])
        self.assertNotIn("最初の文", "".join(self.texts()))         # it may come from the Email box
        B._trust_leave(SID, shell=True)
        B._trust_left[SID]["began"] -= 100
        self.show(SID, CLAUDE)
        self.assertEqual(self.first("user@host:~$ ", send=spawn), [])
        self.assertIn("AI座: 最初の依頼を入れられませんでした。", self.texts())


if __name__ == "__main__":
    unittest.main()
