"""aiza-desk (the deployment notes): a chat's AI sends a report or a deploy
request to the desk. The backend decides who it is from the session's own
talkto file; an Email chat's text goes only through a card the owner allows."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from test_shared_search import B

CLIENT = Path(__file__).resolve().parent.parent / "bin" / "aiza-desk"
SID, MAIL = "0123456789ab", "abcdef012345"


class DeskChatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conf = Path(self.tmp.name) / "desk.json"
        self.conf.write_text(json.dumps({"root": "nd", "readers": ["desk1"]}))
        self.calls, self.events, self.told, self.shared = [], [], [], []
        self.metas = {SID: {"preset": "claude-tui", "tmux_location": "container"},
                      MAIL: {"preset": "mail-tui", "tmux_location": "host"},
                      "aaaaaaaaaaaa": {"preset": "claude-tui", "tmux_location": "ssh:winbox"}}
        stubs = {
            "DESK_CONF": self.conf,
            "GATE_DIR": Path(self.tmp.name) / "gate",
            "tree_call": lambda req: self.calls.append(req) or {"ok": True, "node": {"id": "n1"}},
            "load_meta": lambda sid: self.metas.get(sid),
            "share_session": lambda sid, u, mode="write": self.shared.append((sid, u, mode)),
            "session_pos": lambda sid, meta: {"at": 1700000000, "events": 1, "seq": 2},
            "append_event": lambda sid, ev: self.events.append((sid, ev)) or dict(ev, seq=len(self.events), ts=1.0),
            "_out_tell": lambda sid, text: self.told.append(text),
            "set_task": lambda *a, **k: None,
            "_task_push_later": lambda *a, **k: None,
            "_ask_store_put": lambda *a, **k: None,
        }
        self.saved = {k: getattr(B, k) for k in stubs}
        for k, v in stubs.items():
            setattr(B, k, v)
        B._desk_chat_times.clear()
        B._desk_chat_user_times.clear()
        B._ask_open.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        B._ask_open.clear()
        self.tmp.cleanup()

    def req(self, **kw):
        return dict({"kind": "bug", "title": "画面が崩れる"}, **kw)

    def test_the_request_is_checked(self):
        bad = [dict(kind="x"), dict(title=""), dict(title="a" * 121), dict(title=5), dict(body="a" * 2001),
               dict(body=3), dict(pick={"branch": "x"}), dict(kind="deploy"), dict(kind="deploy", pick={"branch": "a", "pull": 1}),
               dict(kind="deploy", pick={"sha": "x"}), dict(kind="deploy", pick={"branch": "a"}, body="x")]
        for b in bad:
            with self.assertRaises(ValueError, msg=b):
                B._desk_chat_clean(self.req(**b))
        kind, title, body, pick = B._desk_chat_clean(self.req(title="a\nb\x00c", body="x\r\ny\x07z  \n"))
        self.assertEqual((title, body, pick), ("a b c", "x\ny z", None))

    def test_a_devbox_chat_sends_at_once_with_the_link_and_the_body_as_a_note(self):
        st, msg = B.desk_from_session(SID, self.req(body="手順1\n手順2"))
        self.assertEqual(st, "ok", msg)
        r = self.calls[0]
        self.assertEqual((r["op"], r["desk"], r["title"]), ("report", "nd", "[不具合・AI] 画面が崩れる"))
        self.assertTrue(r["ref"].endswith(f"/devbox/{SID}"))
        self.assertEqual([c["text"] for c in self.calls[1:]], ["手順1\n手順2"])
        self.assertTrue(all(c["op"] == "note" and c["id"] == "n1" for c in self.calls[1:]))
        self.assertEqual(self.shared, [(SID, "desk1", "read")])
        line = [e for _, e in self.events if "AI が窓口に送りました" in e.get("text", "")]
        self.assertEqual(len(line), 1)
        self.assertIn("画面が崩れる", line[0]["text"])
        self.assertIn("n1", line[0]["text"])

    def test_a_host_chat_sends_and_a_long_body_is_kept_whole(self):
        self.metas[SID]["tmux_location"] = "root"
        body = "\n".join([*(f"行{i}" for i in range(20)), "", "あ" * 1500])     # (five lines of 200 until 2026-12-25)
        st, _ = B.desk_from_session(SID, self.req(kind="request", body=body))
        self.assertEqual(st, "ok")
        notes = [c for c in self.calls if c["op"] == "note"]
        self.assertEqual([c["text"] for c in notes], [body])
        self.assertEqual(self.shared, [])            # only a devbox chat is shared
        self.assertIn("[要望・AI]", self.calls[0]["title"])

    def test_the_session_is_never_taken_from_the_request(self):
        st, _ = B.desk_from_session(SID, self.req(session="abcdef012345", ref="x/y/z/w"))
        self.assertEqual(st, "ok")
        self.assertTrue(self.calls[0]["ref"].endswith(f"/devbox/{SID}"))

    def test_too_many_in_ten_minutes_and_unknown_or_ssh_chats(self):
        for _ in range(B.DESK_CHAT_PER_10MIN):
            self.assertEqual(B.desk_from_session(SID, self.req())[0], "ok")
        n = len(self.calls)
        self.assertEqual(B.desk_from_session(SID, self.req())[0], "failed")
        self.assertEqual(len(self.calls), n)
        self.assertEqual(B.desk_from_session("aaaaaaaaaaaa", self.req())[0], "failed")
        self.assertEqual(B.desk_from_session("bbbbbbbbbbbb", self.req())[0], "failed")
        self.assertEqual(B.desk_from_session("../x", self.req())[0], "failed")

    def test_no_desk_tree_on_this_host_sends_nothing(self):
        self.conf.write_text(json.dumps({"url": "https://desk.example/agents/"}))
        st, msg = B.desk_from_session(SID, self.req())
        self.assertEqual(st, "failed")
        self.assertEqual(self.calls, [])

    def test_a_tree_error_is_a_plain_failure(self):
        def boom(req):
            raise B.TreeUnavailable("secret path /run/x")
        B.tree_call = boom
        st, msg = B.desk_from_session(SID, self.req())
        self.assertEqual(st, "failed")

    def test_hidden_characters_are_dropped_from_a_devbox_chat_and_refused_from_an_email_chat(self):
        hidden = ["\u200b", "\u202e", "\U000e0041", "\ue000", "\ufe0f", "\U000e0100", "\u115f", "\u1160",
                  "\u3164", "\uffa0", "\u0378", "\U000e007f", "\u034f", "\u17b4", "\u17b5", "\u180b", "\u180d", "\u180f"]       # Cf (zero width, bidi, tags), Co, selectors, fillers, Cn
        for h in hidden:
            kind, title, body, _ = B._desk_chat_clean(self.req(title=f"a{h}b", body=f"x{h}y"))
            self.assertEqual((title, body), ("ab", "xy"), repr(h))
            for what in (dict(title=f"a{h}b"), dict(body=f"x{h}y")):
                with self.assertRaises(ValueError, msg=repr(h)):
                    B._desk_chat_clean(self.req(**what), strict=True)
        self.assertEqual(B.desk_from_session(MAIL, self.req(title="a\u200bb"))[0], "failed")
        self.assertEqual(self.calls, [])
        self.assertEqual([e for _, e in self.events if e.get("type") == "ask"], [])
        self.assertEqual(B.desk_from_session(SID, self.req(title="a\u200bb"))[0], "ok")
        self.assertEqual(self.calls[0]["title"], "[不具合・AI] ab")
        B._desk_chat_clean(self.req(title="日本語 ok ー ・", body="改行\nあり"), strict=True)

    def test_blank_look_alikes_become_a_plain_space(self):
        for sp in ["\u00a0", "\u2000", "\u2003", "\u200a", "\u202f", "\u205f", "\u2800"]:
            for strict in (False, True):
                _, title, body, _ = B._desk_chat_clean(self.req(title=f"a{sp}b", body=f"x{sp}y"), strict=strict)
                self.assertEqual((title, body), ("a b", "x y"), repr(sp))
        _, title, body, _ = B._desk_chat_clean(self.req(title="a\u3000b", body="x\u3000y"), strict=True)
        self.assertEqual(body, "x\u3000y")          # (a title's whitespace is collapsed as before)

    def test_one_users_chats_together_have_an_hourly_limit(self):
        B._desk_chat_user_times.clear()
        sessions = []
        for i in range(5):
            sid = f"{i:012x}"
            self.metas[sid] = {"preset": "claude-tui", "tmux_location": "container"}
            sessions.append(sid)
        n = 0
        for sid in sessions:
            for _ in range(B.DESK_CHAT_PER_10MIN):
                st = B.desk_from_session(sid, self.req())[0]
                if st != "ok":
                    break
                n += 1
        self.assertEqual(n, B.DESK_CHAT_PER_USER_HOUR)
        self.assertEqual(B.desk_from_session(MAIL, self.req())[0], "failed")   # the cards too
        B._desk_chat_user_times.clear()

    def test_the_box_is_told_plainly_that_it_cannot_run_a_desk_card(self):
        B.desk_from_session(MAIL, self.req())
        oid = [e for _, e in self.events if e.get("type") == "ask"][0]["gate_out"]
        h = self._gate()[oid]["hash"]
        B.out_answer(MAIL, oid, True)
        for op in ("out-check", "out-done"):
            r = B.gate_request(MAIL, {"op": op, "id": oid, "hash": h, "ok": True})
            self.assertFalse(r["ok"])
            self.assertTrue(r["final"])
            self.assertIn("窓口", r["why"])

    def test_the_line_is_read_from_the_talkto_file(self):
        line = json.dumps({"id": "abc", "desk": self.req()}).encode()
        items = B._parse_talkto_lines([line])
        self.assertEqual(items[0][0], "abc")
        self.assertEqual(items[0][1][0], "desk")
        self.assertEqual(B._parse_talkto_lines([json.dumps({"id": "abc", "desk": "x"}).encode()]), [])

    def _gate(self):
        return B._gate_load(MAIL)["outs"]

    def test_the_card_holds_the_longest_text_whole_and_says_who_sees_it(self):
        """What is kept on the tree is what the owner read on the card, to its last letter (2026-12-25)."""
        title, body = "題" * B.DESK_CHAT_TITLE_MAX, "本" * (B.DESK_CHAT_BODY_MAX - 4) + "\n終わり"
        for kind in ("bug", "request"):
            self.events.clear()
            self.calls.clear()
            B._desk_chat_user_times.clear()
            self.assertEqual(B.desk_from_session(MAIL, self.req(kind=kind, title=title, body=body))[0], "ok")
            card = [e for _, e in self.events if e.get("type") == "ask"][0]
            for shown in (card["summary"], B.out_page(MAIL, card["gate_out"])["error"]):
                self.assertIn("題と本文が、研究室の皆に見えます", shown)
                self.assertIn(title, shown)
                self.assertTrue(shown.endswith(body))
            self.assertEqual(B.out_answer(MAIL, card["gate_out"], True), "許可")
            self.assertEqual([c["text"] for c in self.calls if c["op"] == "note"], [body])

    def test_the_help_says_who_sees_it(self):
        out = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "bin/aiza-desk"), "--help"],
                             capture_output=True, text=True).stdout
        self.assertIn("題と本文は、全部そのまま仕事の木に残り、研究室の皆に見える", out)

    def test_an_email_chat_sends_nothing_until_the_owner_allows_it(self):
        st, msg = B.desk_from_session(MAIL, self.req(body="件名: 秘密のメール"))
        self.assertEqual(st, "ok")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.shared, [])
        card = [e for _, e in self.events if e.get("type") == "ask"][0]
        self.assertTrue(card["gate_out"] and card["kind"] == "permission")
        self.assertIn("件名: 秘密のメール", card["summary"])          # the whole text is on the card
        self.assertIn("画面が崩れる", card["summary"])
        oid = card["gate_out"]
        self.assertEqual(B.out_page(MAIL, oid)["error"], B._desk_card_text(self._gate()[oid]["desk"]))
        self.assertEqual(B.out_answer(MAIL, oid, True), "許可")
        self.assertEqual(self.calls[0]["title"], "[不具合・AI] 画面が崩れる")
        self.assertEqual((self.calls[0]["ref"], self.calls[0]["pos"]), (None, None))   # the card names neither
        self.assertNotIn(MAIL, json.dumps(self.calls))
        self.assertEqual(self.calls[1]["text"], "件名: 秘密のメール")
        self.assertEqual(self.shared, [])
        self.assertTrue(any("窓口に送りました" in t for t in self.told))
        self.assertNotIn("desk", self._gate()[oid])                  # the text is not kept past the answer
        self.assertNotIn("件名: 秘密のメール", B.out_page(MAIL, oid)["error"])
        with self.assertRaises(LookupError):
            B.out_answer(MAIL, oid, True)                              # once only
        self.assertEqual(len([c for c in self.calls if c["op"] == "report"]), 1)

    def refuse_notes(self, err):
        def call(req):
            self.calls.append(req)
            if req["op"] == "note":
                raise err
            return {"ok": True, "node": {"id": "n1"}}
        B.tree_call = call          # tearDown puts the real one back

    def test_a_body_the_tree_refuses_is_told_to_the_ai_and_the_owner(self):
        self.refuse_notes(ValueError("ノートを書けません: 名前に見える語があります"))
        st, msg = B.desk_from_session(SID, self.req(body="本文"))
        self.assertEqual(st, "ok")
        self.assertRegex(msg, "本文は残っていません.*名前に見える語")
        self.assertIn("aiza-tree note n1", msg)
        self.assertRegex(self.events[-1][1]["text"], "本文は残っていません.*名前に見える語")
        self.events.clear()
        B.desk_from_session(MAIL, self.req(body="本文"))
        oid = [e for _, e in self.events if e.get("type") == "ask"][0]["gate_out"]
        self.assertEqual(B.out_answer(MAIL, oid, True), "許可")
        self.assertRegex(self.told[-1], "窓口に送りました.*本文は残っていません.*名前に見える語")
        self.assertTrue(any("本文は残っていません" in e.get("text", "") for _, e in self.events))

    def test_a_tree_that_does_not_answer_the_note_is_not_called_lost_for_sure(self):
        for err in (B.TreeUnavailable("timeout"), ValueError("internal error")):     # the second: tree_call's, of the store's own trouble
            self.refuse_notes(err)
            st, msg = B.desk_from_session(SID, self.req(body="本文"))
            self.assertEqual(st, "ok")
            self.assertIn("本文が残ったか分かりません", msg)
            self.assertNotIn("残っていません", msg + self.events[-1][1]["text"])

    def test_the_rule_says_an_email_chat_gets_no_link(self):
        self.assertIn("Email の箱のチャットからは付かない", B._AIZA_DESK_RULE)

    def test_a_tab_becomes_a_space_on_the_card_and_in_the_note(self):
        B.desk_from_session(SID, self.req(body="a\tb\n\tc"))
        self.assertEqual([c["text"] for c in self.calls if c["op"] == "note"], ["a b\n c"])
        B.desk_from_session(MAIL, self.req(body="a\tb"))
        self.assertTrue([e for _, e in self.events if e.get("type") == "ask"][0]["summary"].endswith("a b"))

    def test_a_card_from_before_keeps_its_words_and_sends_what_it_did(self):
        d = {"kind": "bug", "title": "古い", "body": "あ" * 450 + "\n\nb\tc\nd\ne\nf"}
        B._own_card(MAIL, "desk", "x", d)
        oid = [e for _, e in self.events if e.get("type") == "ask"][0]["gate_out"]
        self.assertIn("窓口(研究室の皆に題が見えます)", B.out_page(MAIL, oid)["error"])
        self.assertEqual(B.out_answer(MAIL, oid, True), "許可")
        self.assertEqual([c["text"] for c in self.calls if c["op"] == "note"], ["あ" * 200, "あ" * 200, "あ" * 50, "b c", "d"])
        self.assertIsNone(self.calls[0]["ref"])

    def test_an_email_card_that_is_refused_sends_nothing_and_keeps_nothing(self):
        B.desk_from_session(MAIL, self.req(body="秘密"))
        oid = [e for _, e in self.events if e.get("type") == "ask"][0]["gate_out"]
        self.assertEqual(B.out_answer(MAIL, oid, False), "拒否")
        self.assertEqual(self.calls, [])
        self.assertNotIn("desk", self._gate()[oid])
        self.assertNotIn("秘密", json.dumps(B._gate_load(MAIL)))

    def test_the_email_box_cannot_use_the_gate_ops_to_send_it(self):
        B.desk_from_session(MAIL, self.req())
        oid = [e for _, e in self.events if e.get("type") == "ask"][0]["gate_out"]
        h = self._gate()[oid]["hash"]
        r = B.gate_request(MAIL, {"op": "out-check", "id": oid, "hash": h})
        self.assertFalse(r["ok"])                                      # not allowed yet
        B.out_answer(MAIL, oid, True)
        r = B.gate_request(MAIL, {"op": "out-check", "id": oid, "hash": h})
        self.assertFalse(r["ok"])                                      # already used by the host

    def test_an_email_chat_cannot_ask_for_a_deploy_nor_pile_up_cards(self):
        st, _ = B.desk_from_session(MAIL, self.req(kind="deploy", pick={"branch": "x"}))
        self.assertEqual(st, "failed")
        self.assertEqual([e for _, e in self.events if e.get("type") == "ask"], [])
        for i in range(B.DESK_CHAT_OPEN_CARDS):
            self.assertEqual(B.desk_from_session(MAIL, self.req(title=f"t{i}"))[0], "ok")
        self.assertEqual(B.desk_from_session(MAIL, self.req(title="more"))[0], "failed")
        self.assertEqual(self.calls, [])


class DeskClientTest(unittest.TestCase):
    def run_client(self, args, stdin="", answer=("ok", "送りました")):
        d = tempfile.mkdtemp()
        talkto = os.path.join(d, "talkto_out.jsonl")
        Path(talkto).touch()
        seen = []

        def backend():
            for _ in range(100):
                for raw in Path(talkto).read_text().splitlines():
                    o = json.loads(raw)
                    seen.append(o)
                    with open(os.path.join(d, "talkto_status.jsonl"), "a") as f:
                        f.write(json.dumps({"id": o["id"], "status": answer[0], "msg": answer[1]}) + "\n")
                    return
                time.sleep(0.05)
        t = threading.Thread(target=backend)
        t.start()
        env = dict(os.environ, AIZA_TALKTO=talkto)
        r = subprocess.run([sys.executable, str(CLIENT), *args], input=stdin, capture_output=True, text=True,
                           env=env, timeout=30)
        t.join()
        return r, seen

    def test_a_report_with_a_body_on_stdin(self):
        r, seen = self.run_client(["--kind", "bug", "--title", "壊れた"], stdin="手順\n")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "送りました"))
        self.assertEqual(seen[0]["desk"], {"kind": "bug", "title": "壊れた", "body": "手順"})

    def test_a_deploy_request_names_a_branch_or_a_pull(self):
        r, seen = self.run_client(["--kind=deploy", "--title=直した", "--pull=12"])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(seen[0]["desk"]["pick"], {"pull": 12})
        r, seen = self.run_client(["--kind", "deploy", "--title", "直した", "--branch", "fix"])
        self.assertEqual(seen[0]["desk"]["pick"], {"branch": "fix"})

    def test_a_refusal_is_a_nonzero_exit(self):
        r, _ = self.run_client(["--kind", "bug", "--title", "x"], answer=("failed", "だめ"))
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "だめ"))

    def test_bad_arguments_send_nothing(self):
        for args in (["--kind", "bug"], ["--kind", "nope", "--title", "x"], ["--kind", "deploy", "--title", "x"],
                     ["--kind", "bug", "--title", "x", "--branch", "b"], ["--title", "x" * 121, "--kind", "bug"],
                     ["--wat"], ["--kind", "deploy", "--title", "x", "--pull", "a"]):
            d = tempfile.mkdtemp()
            talkto = os.path.join(d, "talkto_out.jsonl")
            r = subprocess.run([sys.executable, str(CLIENT), *args], input="", capture_output=True, text=True,
                               env=dict(os.environ, AIZA_TALKTO=talkto), timeout=30)
            self.assertEqual(r.returncode, 2, args)
            self.assertFalse(os.path.exists(talkto), args)

    def test_help(self):
        r = subprocess.run([sys.executable, str(CLIENT), "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Email の箱", r.stdout)


if __name__ == "__main__":
    unittest.main()
