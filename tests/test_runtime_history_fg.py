"""Synthetic F/G coverage for owner runtime history actions."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import load_backend

B = load_backend()
SRC = "a1a1a1a1a1a1"
CHILD = "b2b2b2b2b2b2"
THREAD = "01234567-0123-7123-8123-0123456789ab"
NEW_THREAD = "11234567-0123-7123-8123-0123456789ab"


class RuntimeHistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / SRC).mkdir()
        self.meta = {"id": SRC, "label": "合成会話", "preset": "claude-tui",
                     "tmux_location": "container", "alive": True,
                     "cwd": None, "skip_permissions": True}
        self.events = [
            {"seq": 2, "type": "user_message", "text": "synthetic one"},
            {"seq": 3, "type": "agent_output", "text": "synthetic response"},
            {"seq": 5, "type": "user_message", "text": "synthetic two"},
            {"seq": 6, "type": "agent_output", "text": "synthetic response two"},
            {"seq": 8, "type": "user_message", "text": "synthetic target"},
        ]
        self.write_events()
        self.patches = patch.multiple(
            B,
            load_meta=lambda sid: dict(self.meta) if sid == SRC else None,
            session_dir=lambda sid: self.root / sid,
            spawn_kind_of=lambda sid: "devbox",
            session_group=lambda meta: None,
            session_origin=lambda meta: None,
            chat_is=lambda sid: True,
            chat_root=lambda sid: None,
            chat_mail=lambda sid: None,
            fork_kind=lambda meta, sid: "claude-tui",
            fork_shared_ok=lambda sid, meta: True,
            _codex_conv_of=lambda sid: THREAD,
            _REQ=type("Request", (), {})(),
        )
        self.patches.start()
        self.addCleanup(self.patches.stop)
        self.addCleanup(self.tmp.cleanup)

    def write_events(self):
        (self.root / SRC / "events.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in self.events), encoding="utf-8")

    def test_claude_forks_from_previous_user_message_without_changing_at(self):
        called = []

        def fork(sid, label, at=None):
            called.append((sid, label, at))
            return {"id": CHILD}

        with patch.object(B, "fork_session", side_effect=fork):
            caps = B.runtime_history_caps(SRC, self.meta)
            self.assertEqual(caps, {"can_new": True, "can_fork": True})
            result = B.runtime_history_action(SRC, self.meta, "fork", 8)
        self.assertEqual(result, CHILD)
        self.assertEqual(called[0][2], 5)
        self.assertEqual([e["seq"] for e in B._runtime_history_user_events(SRC)], [2, 5, 8])

    def test_first_user_message_uses_new_session(self):
        created = []

        def create(preset, label, **kwargs):
            created.append((preset, kwargs))
            return {"id": CHILD}

        with patch.object(B, "create_session", side_effect=create):
            result = B.runtime_history_action(SRC, self.meta, "fork", 2)
        self.assertEqual(result, CHILD)
        self.assertEqual(created[0][0], "claude-tui")
        self.assertNotIn("resume", created[0][1])
        self.assertTrue((self.root / SRC / "events.jsonl").exists())

    def test_email_and_host_can_only_start_blank_sessions(self):
        cases = (
            ("mail", {"id": SRC, "preset": "mail-tui", "launch": None,
                      "tmux_location": "container", "alive": True}),
            (None, {"id": SRC, "preset": "host-shell", "launch": "claude",
                    "tmux_location": "host", "alive": True}),
        )
        for place, meta in cases:
            with self.subTest(place=place):
                self.meta.clear()
                self.meta.update(meta)
                with patch.object(B, "spawn_kind_of", return_value=place), \
                        patch.object(B, "create_session", return_value={"id": CHILD}) as create:
                    self.assertEqual(B.runtime_history_caps(SRC, self.meta),
                                     {"can_new": True, "can_fork": False})
                    self.assertEqual(B.runtime_history_action(SRC, self.meta, "new", None), CHILD)
                    create.assert_called_once()
                    with self.assertRaises((PermissionError, ValueError)):
                        B.runtime_history_action(SRC, self.meta, "fork", 8)

    def test_codex_uses_item_id_turn_id_official_fork_and_exclusive_chat_copy(self):
        self.meta.update(preset="codex-chat", launch="codex")
        self.events = [
            {"seq": 1, "type": "user_message", "text": "synthetic one"},
            {"seq": 2, "type": "codex_ack", "original_seq": 1,
             "codex_event_id": THREAD + ":item-one"},
            {"seq": 3, "type": "agent_output", "text": "synthetic"},
            {"seq": 4, "type": "user_message", "text": "synthetic target"},
            {"seq": 5, "type": "codex_ack", "original_seq": 4,
             "codex_event_id": THREAD + ":item-target"},
        ]
        self.write_events()
        created = []
        rpc = []

        def relay(sid, subtype, **params):
            rpc.append((sid, subtype, params))
            return {"parent": THREAD, "thread": NEW_THREAD, "item": "item-target"}

        with patch.object(B, "_runtime_rpc", create=True, side_effect=relay), \
                patch.object(B, "create_session", side_effect=lambda preset, label, **kw:
                             created.append((preset, kw)) or {"id": CHILD}), \
                patch.object(B, "_runtime_history_record_fork") as record:
            caps = B.runtime_history_caps(SRC, self.meta)
            self.assertEqual(caps, {"can_new": True, "can_fork": True})
            result = B.runtime_history_action(SRC, self.meta, "fork", 4)
        self.assertEqual(result, CHILD)
        self.assertEqual(rpc, [(SRC, "runtime_fork", {"thread": THREAD, "item": "item-target"})])
        self.assertEqual(created[0][1]["resume"], NEW_THREAD)
        self.assertEqual(created[0][1]["carry_history"], (SRC, 4))
        record.assert_called_once_with(SRC, self.meta, {"id": CHILD}, NEW_THREAD)
        self.assertEqual(B._codex_conv_of(SRC), THREAD)

    def test_foreign_or_unsupported_sources_fail_closed(self):
        self.meta["owner"] = "another-user"
        self.assertEqual(B.runtime_history_caps(SRC, self.meta),
                         {"can_new": False, "can_fork": False})
        with self.assertRaises(PermissionError):
            B.runtime_history_action(SRC, self.meta, "new", None)


if __name__ == "__main__":
    unittest.main()
