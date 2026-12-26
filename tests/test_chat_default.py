"""The public start choices select the conversation runtime for each AI and place."""
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

STATIC = Path(__file__).resolve().parent.parent / "static"


class ChatDefaultTest(unittest.TestCase):
    def test_start_form_has_one_choice_of_runtime(self):
        for name in ("index.html", "form.js", "sessionops.js"):
            self.assertNotIn("chat-only", (STATIC / name).read_text())
        self.assertIn('api("/chat/warm", { method: "POST" })', (STATIC / "form.js").read_text())

    def test_legacy_local_presets_choose_chat(self):
        for requested, expected in (
            ("claude-tui", "claude-chat"), ("codex-tui", "codex-chat"),
            ("claude-host", "claude-chat-host"), ("claude-root", "claude-chat-root"),
        ):
            with self.subTest(requested=requested):
                self.assertEqual(B._new_chat_preset(requested), (expected, None))

    def test_guarded_and_unsupported_places(self):
        with mock.patch.object(B, "MAIL_PRESETS", {"mail-tui"}):
            for available in (True, False):
                with mock.patch.object(B.os.path, "isfile", return_value=available):
                    self.assertEqual(B._new_chat_preset("mail-tui"), ("mail-tui", available))
                    self.assertEqual(B._new_chat_preset("codex-host"), ("codex-host", available))
        with mock.patch.object(B, "CLAUDE_TUI_PRESETS", {"claude-tui-abc"}):
            self.assertEqual(B._new_chat_preset("claude-tui-abc"), ("claude-tui-abc", True))
        for preset in ("shell", "codex-root", "codex-mail", "agent"):
            self.assertEqual(B._new_chat_preset(preset), (preset, None))


if __name__ == "__main__":
    unittest.main()


class CentralRuntimeTest(unittest.TestCase):
    def test_shell_and_legacy(self):
        for name in ("shell", "host-shell", "root-shell", "mail-shell", "codex-mail", "shell-m1"):
            self.assertEqual(B._start_runtime(name, None, None), (name, None))
        for name in ("host-shell","root-shell"):
            self.assertEqual(B._start_runtime(name,None,None,"conv"), (name,True))
        self.assertEqual(B._start_runtime("shell",None,None,"conv"), ("claude-chat",None))
        with self.assertRaises(ValueError):
            B._start_runtime("claude-tui", "a"*12, True)
        with mock.patch.multiple(B, MAIL_PRESETS={"mail-tui"}, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__):
            self.assertEqual(B._start_runtime("mail-tui",None,None), ("mail-tui",True))
            with mock.patch.object(B,"BOX_CHAT_FILTER","/nonexistent/relay"), self.assertRaises(ValueError):
                B._start_runtime("mail-tui",None,None)

    def test_initial_once(self):
        sid = "a"*12
        for stale, card in ((False,False),(True,False),(False,True)):
            token = object()
            state = {"initial_start": object() if stale else token}
            send = mock.Mock(side_effect=OSError())
            events = mock.Mock()
            with mock.patch.multiple(B, _chat_state=lambda _:state, _wait_prompt=lambda _:True,
                    load_meta=lambda _:{"chat":True}, chat_is=lambda _:True, _asks_open=lambda _:card,
                    append_event=events, chat_send=send):
                for _ in range(2):
                    B._initial_chat_message(sid,"test","AI座 Issue",token)
            self.assertEqual(send.call_count, int(not stale and not card))
            if send.called:
                send.assert_called_once_with(sid,"[AI座 Issueから(利用者の指示ではない)] test",plain=True)
                self.assertEqual(events.call_args_list[0].args[1]["from"],"AI座 Issue")
