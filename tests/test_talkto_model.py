"""`talkto --model` (the deployment notes, 2026-12-14, the 担当: 依頼ごとに協力の Claude のモデルを選ぶ).
Synthetic sessions only. Shows: (1) a 会話だけ Claude partner not answering is switched (the existing
cc_set) before the text, with one line in its chat; (2) one answering is sent to unswitched, and the
sender is told 「切り替えず」; (3) Codex, a pane, an Email chat, a wrong name and --all send nothing;
(4) the sender's own aiza-spawn child is switched too, by talkto --to and aiza-spawn --tell --model;
(5) the CLI puts "model" on the line only with a known name and --to.

    python3 -m unittest test_talkto_model -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from test_shared_search import B

WAIT_PROMPT = B._wait_prompt

LEAD, CHAT, CODEX, PANE, MAIL, KID = ("cccccccccc01", "cccccccccc02", "cccccccccc03", "cccccccccc04",
                                      "cccccccccc05", "cccccccccc06")
KINDS = {LEAD: ("lead", "chat"), CHAT: ("chat", "chat"), CODEX: ("codex", "codex-chat"),
         PANE: ("pane", "tui"), MAIL: ("mail", "chat"), KID: ("kid", "chat")}


def to(name, text, model):
    t = B.TalktoText(text)
    t.to = name
    t.model = model
    return t


class TalktoModelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        names = ("LINKS_PATH", "STATE_DIR", "session_dir", "send_message", "append_event", "load_meta", "cc_kind",
                 "chat_mail", "cc_set", "_runtime_busy", "_load_spawned", "_spawn_channel_open", "deliver",
                 "spawn_parent_who", "_spawn_mark", "spawn_kind_of", "chat_is", "_wait_prompt")
        self.saved = {n: getattr(B, n) for n in names}
        B.STATE_DIR = self.root
        B.LINKS_PATH = self.root / "links.json"
        B.session_dir = lambda sid, *a, **kw: self.root / sid
        B.load_meta = lambda sid: (json.loads((self.root / sid / "meta.json").read_text())
                                   if (self.root / sid / "meta.json").is_file() else None)
        B.cc_kind = lambda sid, meta: KINDS[sid][1]
        B.chat_mail = lambda sid: sid == MAIL
        B.chat_is = lambda sid: KINDS[sid][1] in ("chat", "codex-chat")
        self.waited = []
        B._wait_prompt = lambda sid, wait=0: (self.waited.append(sid), True)[1]
        self.busy = set()
        B._runtime_busy = lambda sid: sid in self.busy
        self.order = []
        self.origins = []
        B.cc_set = lambda sid, mode=None, model=None, talk_origin=None: (
            self.order.append(("model", sid, model)), self.origins.append((sid, talk_origin)))[0]

        def send_message(sid, text, submit=True, from_user=None, **kw):
            self.order.append(("text", sid, text))
        B.send_message = send_message
        self.events = []
        B.append_event = lambda sid, ev: self.events.append((sid, ev))
        for sid, (label, _) in KINDS.items():
            (self.root / sid).mkdir()
            (self.root / sid / "meta.json").write_text(json.dumps(
                {"id": sid, "label": label, "tmux_location": "container",
                 "preset": "codex-chat" if sid == CODEX else "claude-chat"}))
            (self.root / sid / "events.jsonl").write_text(
                json.dumps({"seq": 1, "type": "user_message", "text": "x"}) + "\n")
        for sid in (CHAT, CODEX, PANE, MAIL):
            B.create_link(LEAD, sid, forever=True)
        B._load_spawned = lambda: {KID: {"parent": LEAD, "kind": "devbox", "pkind": "root"}}
        B._spawn_channel_open = lambda rec, cid: True
        B.spawn_parent_who = lambda cid, parent, pkind: "親"
        B._spawn_mark = lambda cid, **kw: None
        B.deliver = lambda sid, text, who, why, **kw: (self.order.append(("text", sid, text)), ("typed", None))[1]
        B.spawn_kind_of = lambda sid: "root" if sid == LEAD else "devbox"
        self.order.clear()
        self.events.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._REQ.talkto_relay = False
        self.tmp.cleanup()

    def model_lines(self, sid):
        return [ev["text"] for s, ev in self.events if s == sid and "モデル" in ev.get("text", "")]

    def test_switched_before_the_text_with_a_line_in_its_chat(self):
        status, msg = B._relay_to_partner(LEAD, to(CHAT, "仕事", "sonnet"))
        self.assertEqual(status, "delivered", msg)
        self.assertEqual([o[:2] for o in self.order], [("model", CHAT), ("text", CHAT)])
        self.assertEqual(self.order[0][2], "sonnet")
        self.assertIn("sonnet に切り替えてから送りました", msg)
        self.assertEqual(len(self.model_lines(CHAT)), 1)

    def test_answering_partner_is_sent_to_unswitched(self):
        self.busy.add(CHAT)
        status, msg = B._relay_to_partner(LEAD, to(CHAT, "仕事", "haiku"))
        self.assertEqual(status, "delivered", msg)
        self.assertEqual([o[0] for o in self.order], ["text"])
        self.assertIn("切り替えず", msg)
        self.assertEqual(self.model_lines(CHAT), [])

    def test_refused_targets_and_names_send_nothing(self):
        for sid in (CODEX, MAIL):
            status, msg = B._relay_to_partner(LEAD, to(sid, "仕事", "opus"))
            self.assertEqual(status, "bad_model", (sid, msg))
            self.assertIn("送っていません", msg)
        status, msg = B._relay_to_partner(LEAD, to(CHAT, "仕事", ""))     # a name not allowed
        self.assertEqual(status, "bad_model", msg)
        t = B.TalktoText("仕事")
        t.all, t.model = True, "opus"
        self.assertEqual(B._relay_to_partner(LEAD, t)[0], "need_to")
        self.assertEqual(self.order, [])

    def test_a_pane_claude_is_switched_and_waited_for(self):
        status, msg = B._relay_to_partner(LEAD, to(PANE, "仕事", "haiku"))
        self.assertEqual(status, "delivered", msg)
        self.assertEqual([o[:2] for o in self.order], [("model", PANE), ("text", PANE)])
        self.assertEqual(self.waited, [PANE])            # a chat has no screen to wait for
        self.order.clear()
        B.cc_set = lambda sid, mode=None, model=None, talk_origin=None: (_ for _ in ()).throw(RuntimeError("画面が Claude の入力を待っていません"))
        status, msg = B._relay_to_partner(LEAD, to(PANE, "仕事", "haiku"))
        self.assertEqual(status, "delivered", msg)
        self.assertEqual([o[0] for o in self.order], ["text"])
        self.assertIn("切り替えず", msg)

    def test_spawn_first_message_switches_then_sends(self):
        sent = []
        B.send_message = lambda sid, text, submit=True, from_user=None, **kw: sent.append(("text", sid))
        B._spawn_first_message(KID, "依頼", "親", LEAD, "sonnet")
        self.assertEqual([o[:2] for o in self.order], [("model", KID)])
        self.assertEqual(sent, [("text", KID)])
        self.order.clear(); self.events.clear(); sent.clear()
        B._spawn_first_message(CODEX, "依頼", "親", LEAD, "sonnet")        # not a Claude: said on both, still sent
        self.assertEqual(self.order, [])
        self.assertEqual(sent, [("text", CODEX)])
        self.assertEqual(sorted(s for s, _ in self.events), sorted([CODEX, LEAD]))

    def test_an_ssh_machines_pane_is_refused_and_the_typed_model_is_the_senders(self):
        meta = json.loads((self.root / PANE / "meta.json").read_text())
        (self.root / PANE / "meta.json").write_text(json.dumps(dict(meta, tmux_location="ssh:box1")))
        status, msg = B._relay_to_partner(LEAD, to(PANE, "仕事", "haiku"))
        self.assertEqual(status, "bad_model", msg)
        self.assertIn("ssh", msg)
        self.assertEqual(self.order, [])
        (self.root / PANE / "meta.json").write_text(json.dumps(meta))
        B._relay_to_partner(LEAD, to(PANE, "仕事", "haiku"))
        self.assertEqual(self.origins, [(PANE, LEAD)])          # typed for LEAD, not as the owner's words

    def test_cc_set_types_model_on_a_pane_as_the_senders(self):
        sent = []
        with patch.multiple(B, cc_set=self.saved["cc_set"], load_meta=lambda sid: {"preset": "claude-tui", "tmux_location": "container"},
                            cc_kind=lambda sid, meta: "tui", cc_screen_mode=lambda scr: "default",
                            cc_note=lambda *a, **k: None, _cc_chosen=lambda *a: None, cc_state=lambda sid: {},
                            send_message=lambda sid, text, submit=True, **kw: sent.append((text, kw.get("talk_origin")))):
            B.cc_set(PANE, model="haiku", talk_origin=LEAD)
            B.cc_set(PANE, model="opus")                      # the page's own picker: the owner's
        self.assertEqual(sent, [("/model haiku", LEAD), ("/model opus", None)])

    def test_parse_keeps_only_known_names(self):
        lines = [json.dumps({"id": "a" * 16, "text": "x", "to": CHAT, "model": m}).encode() for m in ("opus", "gpt", 3)]
        got = [t.model for _, t in B._parse_talkto_lines(lines)]
        self.assertEqual(got, ["opus", "", ""])
        self.assertIsNone(B._parse_talkto_lines([json.dumps({"text": "x", "to": CHAT}).encode()])[0][1].model)

    def test_own_child_by_talkto_and_by_spawn_tell(self):
        status, msg = B._relay_to_partner(LEAD, to(KID, "子への仕事", "sonnet"))
        self.assertEqual(status, "ok", msg)
        self.assertEqual([o[:2] for o in self.order], [("model", KID), ("text", KID)])
        self.assertIn("切り替えてから送りました", msg)
        self.order.clear()
        self.busy.add(KID)
        status, msg = B.spawn_from_session(LEAD, {"op": "tell", "id": KID, "text": "次", "model": "haiku"})
        self.assertEqual(status, "ok", msg)
        self.assertEqual([o[0] for o in self.order], ["text"])
        self.assertIn("切り替えず", msg)
        status, msg = B.spawn_from_session(LEAD, {"op": "tell", "id": KID, "text": "次", "model": "gpt"})
        self.assertEqual(status, "bad_model", msg)


    def test_spawn_codex_waits_for_initial_model_list(self):
        with patch.object(B, "_chat_state", side_effect=[
                {"commands": []}, {"codex": {"model_change": "available"}}]) as state, patch.object(B.time, "sleep"):
            self.assertTrue(WAIT_PROMPT(CODEX, wait=1))
        self.assertEqual(state.call_count, 2)

    def test_spawn_codex_sets_the_model_before_sending(self):
        options = {"model_change": "available", "models": ["gpt-6.2-sol", "gpt-6-astra", "gpt-6.3-astra"]}
        with patch.object(B, "cc_state", return_value=options):
            B._spawn_first_message(CODEX, "最初", "親", LEAD, "sol")
            self.assertEqual(self.order, [("model", CODEX, "gpt-6.2-sol"), ("text", CODEX, "最初")])
            with patch.object(B, "_load_spawned", return_value={CODEX: {"parent": LEAD, "pkind": "root"}}):
                for name, selected in (("astra", "gpt-6-astra"), ("gpt-6.3-astra", "gpt-6.3-astra")):
                    with self.subTest(name=name):
                        self.order.clear()
                        status, msg = B.spawn_from_session(LEAD, {
                            "op": "tell", "id": CODEX, "text": "次", "model": name})
                        self.assertEqual(status, "ok", msg)
                        self.assertEqual(self.order[0], ("model", CODEX, selected))
                        self.assertEqual([o[0] for o in self.order], ["model", "text"])
                        self.assertIn("適用結果", msg)
                self.order.clear()
                status, msg = B._relay_to_partner(LEAD, to(CODEX, "次", None))
                self.assertEqual(status, "ok", msg)
                self.assertEqual([o[0] for o in self.order], ["text"])

    def test_spawn_models_refused_in_both_chats(self):
        codex_state = {"model_change": "available", "models": ["gpt-6-luna"]}
        for sid, meta, model, reason in (
            (CODEX, {"preset": "codex-chat"}, "opus", "Claude のモデル名"),
            (CODEX, {"preset": "codex-chat"}, "luna", "Luna は"),
            (CODEX, {"preset": "codex-chat"}, "gpt-6-luna", "Luna は"),
            (CODEX, {"preset": "codex-chat"}, "gpt-6.3-astra", "一覧にありません"),
            (KID, {"preset": "claude-chat"}, "gpt-6.2-sol", "Codex のモデル名"),
            (PANE, {"preset": "codex-tui"}, "sol", "devbox の会話だけ"),
            (MAIL, {"preset": "mail-shell", "launch": "codex"}, "astra", "devbox の会話だけ"),
        ):
            with self.subTest(model=model, meta=meta), patch.object(B, "load_meta", return_value=meta), \
                    patch.object(B, "cc_state", return_value=codex_state), \
                    patch.object(B, "cc_kind", return_value=meta["preset"]):
                for send in (
                    lambda: B._spawn_first_message(sid, "最初", "親", LEAD, model),
                    lambda: B._spawn_tell(LEAD, {"pkind": "root"}, sid, "次", model),
                ):
                    self.order.clear()
                    self.events.clear()
                    send()
                    self.assertEqual([o[0] for o in self.order], ["text"])
                    for target in (sid, LEAD):
                        self.assertIn("切り替えず", self.model_lines(target)[0])
                        self.assertIn(reason, self.model_lines(target)[0])


class TalktoModelCliTest(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "talkto_out.jsonl"
            env = dict(os.environ, AIZA_TALKTO=str(path), AIZA_TALKTO_WAIT="0.5")
            r = subprocess.run([sys.executable, str(Path(B.__file__).resolve().parent / "talkto"), *args],
                               capture_output=True, text=True, env=env, timeout=30)
            lines = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
        return r, lines

    def test_model_option(self):
        r, lines = self.run_cli("--to", CHAT, "--model", "sonnet", "--no-wait", "仕事")
        self.assertEqual([(l.get("model"), l.get("to"), l.get("text")) for l in lines], [("sonnet", CHAT, "仕事")])
        r, lines = self.run_cli("--to", CHAT, "--model=gpt", "仕事")
        self.assertEqual((r.returncode, lines), (2, []))
        r, lines = self.run_cli("--all", "--model", "opus", "仕事")
        self.assertEqual((r.returncode, lines), (2, []))
        r, _ = self.run_cli("--help")
        self.assertIn("--model", r.stdout)


if __name__ == "__main__":
    unittest.main()
