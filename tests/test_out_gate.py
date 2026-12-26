"""Outward actions from the Email box, one card each (the deployment notes,
2026-11-20): aiza reads what `aiza-out` prepared in the box, checks its
hash, shows a card it writes itself, keeps the answer on the host bound to
that hash, and lets it run once. Only fake data.

    python3 -m unittest discover -s tests -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import email.message
import email.policy
import hashlib
import http.server
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from out_gate_fixtures import mail_bytes, write_action
from test_shared_search import B

HERE = Path(__file__).resolve().parent
HOOK = HERE.parent / "bin" / "aiza-gate-hook"
OUT = HERE.parent / "bin" / "aiza-out"
S = "aaaaaaaaaa01"


class OutGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.events, self.told, self.tasks, self.closed = [], [], [], []
        names = ("GATE_DIR", "load_meta", "MAILBOX", "MAIL_PRESETS", "MAIL_TREE_PRESETS", "append_event",
                 "set_task", "send_push_notification", "_out_tell", "ask_close", "sandbox_roots", "ASK_ANSWERS_DIR")
        self.saved = {k: getattr(B, k) for k in names}
        B.GATE_DIR = self.root / "gate"
        B.ASK_ANSWERS_DIR = self.root / "ask-answers"
        B.MAILBOX = {"dir": self.root / "box"}
        (self.root / "box").mkdir()
        B.sandbox_roots = lambda: [self.root / "box"]
        B.MAIL_PRESETS, B.MAIL_TREE_PRESETS = {"mail-tui"}, {"mail-tui", "mail-shell"}
        self.metas = {S: {"preset": "mail-tui"}, "aaaaaaaaaa02": {"preset": "mail-tui"}, "bbbbbbbbbb01": {"preset": "claude-tui"}}
        B.load_meta = lambda sid: self.metas.get(sid)
        B.append_event = lambda sid, ev: self.events.append((sid, ev)) or ev
        B.set_task = lambda sid, task: self.tasks.append((sid, task))
        B.send_push_notification = lambda sid, msg: None
        B._out_tell = lambda sid, text: self.told.append((sid, text))
        B.ask_close = lambda sid, ask, how, text=None: self.closed.append((sid, ask, how, text))
        B._out_mem.clear()
        with B._ask_lock:
            B._ask_open.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        B._out_mem.clear()
        self.tmp.cleanup()

    def gate(self, op, oid, h=None, sid=S, **kw):
        return B.gate_request(sid, dict({"op": op, "id": oid, "hash": h}, **kw))

    def card(self, oid, h):
        r = self.gate("out-card", oid, h)
        self.assertTrue(r["ok"], r)
        return r["card"]

    def test_mail_card_shows_everything_and_runs_once_after_allow(self):
        eml = mail_bytes(att=b"%PDF-1.4 fake")
        h = write_action(self.root / "box", "o000000000001", {"kind": "mail", "thread": ""}, eml)
        ask = self.card("o000000000001", h)
        ev = self.events[-1][1]
        self.assertEqual((ev["type"], ev["tool"], ev["gate_out"], ev["ask_id"]), ("ask", "メールの送信", "o000000000001", ask))
        self.assertIn("宛先 2 件: tanaka@example.ac.jp, sato@example.ac.jp (佐藤)", ev["summary"])
        self.assertIn("件名: 日程", ev["summary"])
        self.assertIn("資料.pdf(13 バイト)", ev["summary"])
        self.assertNotIn("本文です", ev["summary"])                                  # the text is on the page
        self.assertEqual(self.tasks[-1][1]["state"], "you")
        # not before the answer
        self.assertFalse(self.gate("out-check", "o000000000001", h)["ok"])
        page = B.out_page(S, "o000000000001")
        self.assertEqual(page["mail"]["text"], "本文です\n二行目\n")
        self.assertEqual(page["mail"]["to"], ["tanaka@example.ac.jp", "sato@example.ac.jp (佐藤)"])
        self.assertEqual(B.out_attachment(S, "o000000000001", 0), ("資料.pdf", b"%PDF-1.4 fake"))
        self.assertEqual(B.out_answer(S, "o000000000001", True), "許可")
        self.assertIn("aiza-out run o000000000001", self.told[-1][1])
        with self.assertRaises(LookupError):
            B.out_answer(S, "o000000000001", False)                                  # one answer
        self.assertFalse(self.gate("out-check", "o000000000001", "f" * 64)["ok"])  # another hash
        self.assertTrue(self.gate("out-check", "o000000000001", h)["ok"])
        self.assertFalse(self.gate("out-check", "o000000000001", h)["ok"])        # once
        self.assertTrue(self.gate("out-done", "o000000000001", h, ok=True)["ok"])
        self.assertIn("実行しました", self.events[-1][1]["text"])
        rec = json.loads((B.GATE_DIR / f"{S}.json").read_text())
        self.assertNotIn("本文", json.dumps(rec, ensure_ascii=False))                # the host keeps no content
        self.assertEqual(oct((B.GATE_DIR / f"{S}.json").stat().st_mode & 0o777), "0o600")

    def test_the_research_record_has_counts_and_kinds_only(self):
        # 2026-12-08 (the aiza 担当): a line per card shown, answered and finished, for the weekly aggregate --
        # no session, no id, no hash, no recipient, no text
        lines = []
        saved = B.research_log
        B.research_log = lambda kind, session=None, node=None, **f: lines.append((kind, session, node, f))
        try:
            eml = mail_bytes()
            h = write_action(self.root / "box", "o000000000031", {"kind": "mail", "thread": ""}, eml)
            self.card("o000000000031", h)
            B.out_answer(S, "o000000000031", True)
            self.gate("out-check", "o000000000031", h)
            self.gate("out-done", "o000000000031", h, ok=True)
            h2 = write_action(self.root / "box", "o000000000032", {"kind": "mail", "thread": ""}, eml)
            self.card("o000000000032", h2)
            B.out_answer(S, "o000000000032", False)
        finally:
            B.research_log = saved
        self.assertEqual([(k, s_, n, f["action"], f["out_kind"]) for k, s_, n, f in lines],
                         [("gate", None, None, "card", "mail"), ("gate", None, None, "answer", "mail"),
                          ("gate", None, None, "done", "mail"), ("gate", None, None, "card", "mail"),
                          ("gate", None, None, "answer", "mail")])
        self.assertEqual((lines[1][3]["answer"], lines[1][3]["wait_s"] % 60), ("allow", 0))
        self.assertTrue(lines[2][3]["ok"])
        self.assertEqual(lines[4][3]["answer"], "deny")
        blob = json.dumps(lines, ensure_ascii=False)
        for s_ in ("o000000000031", h, S, "tanaka", "日程", "本文"):
            self.assertNotIn(s_, blob)
        for _, _, _, f in lines:
            self.assertLessEqual(set(f), {"action", "out_kind", "answer", "wait_s", "ok"})

    def test_a_run_stopped_before_sending_may_use_the_allow_again(self):
        # 2026-12-03, the user's decision
        oid = "o000000000020"
        h = write_action(self.root / "box", oid, {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "hi"})
        self.card(oid, h)
        B.out_answer(S, oid, True)
        for left in (2, 1, 0):
            self.assertTrue(self.gate("out-check", oid, h)["ok"])
            r = self.gate("out-done", oid, h, ok=False, before_send=True, note="入力欄に書きかけの文がある")
            self.assertEqual(r.get("reuse_left"), left)
            self.assertIn(f"同じ許可でもう一度実行できます(あと {left} 回)", self.events[-1][1]["text"])
            self.assertFalse(self.gate("out-check", oid, "f" * 64)["ok"])          # only the same content
        self.assertTrue(self.gate("out-check", oid, h)["ok"])
        self.assertRegex(self.events[-1][1]["text"], r"同じ許可で.*を再実行します\(4 回目\)")   # each reuse is told (O4)
        r = self.gate("out-done", oid, h, ok=False, before_send=True)
        self.assertNotIn("reuse_left", r)                                         # the fourth: no more
        self.assertFalse(self.gate("out-check", oid, h)["ok"])
        rec = json.loads((B.GATE_DIR / f"{S}.json").read_text())["outs"][oid]
        self.assertEqual(len(rec["tries"]), 4)
        # after the sending began: once, as before
        oid2 = "o000000000021"
        h2 = write_action(self.root / "box", oid2, {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "yo"})
        self.card(oid2, h2)
        B.out_answer(S, oid2, True)
        self.assertTrue(self.gate("out-check", oid2, h2)["ok"])
        self.assertNotIn("reuse_left", self.gate("out-done", oid2, h2, ok=False, note="送れたか分からない"))
        self.assertFalse(self.gate("out-check", oid2, h2)["ok"])
        # mail: never again, whatever the box says (漏洩対策; trash is in the same list)
        oid4 = "o000000000030"
        h4 = write_action(self.root / "box", oid4, {"kind": "mail", "thread": ""}, mail_bytes())
        self.card(oid4, h4)
        B.out_answer(S, oid4, True)
        self.assertTrue(self.gate("out-check", oid4, h4)["ok"])
        self.assertNotIn("reuse_left", self.gate("out-done", oid4, h4, ok=False, before_send=True))
        self.assertFalse(self.gate("out-check", oid4, h4)["ok"])
        self.assertIn("trash", B.OUT_NO_REUSE)
        # a success is never run again, whatever it says
        oid3 = "o000000000022"
        h3 = write_action(self.root / "box", oid3, {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "ok"})
        self.card(oid3, h3)
        B.out_answer(S, oid3, True)
        self.assertTrue(self.gate("out-check", oid3, h3)["ok"])
        self.assertNotIn("reuse_left", self.gate("out-done", oid3, h3, ok=True, before_send=True))
        self.assertFalse(self.gate("out-check", oid3, h3)["ok"])

    def test_deny_and_cancel(self):
        h = write_action(self.root / "box", "o000000000002", {"kind": "slack", "channel_url": "https://app.slack.com/client/T1/C1", "channel": "#x", "text": "こんにちは"})
        self.card("o000000000002", h)
        self.assertEqual(B.out_answer(S, "o000000000002", False), "拒否")
        self.assertIn("許可しませんでした", self.told[-1][1])
        self.assertFalse(self.gate("out-check", "o000000000002", h)["ok"])
        h3 = write_action(self.root / "box", "o000000000003", {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "hi"})
        self.card("o000000000003", h3)
        self.assertTrue(self.gate("out-cancel", "o000000000003")["ok"])
        self.assertEqual(self.closed[-1][2], "gone")
        with self.assertRaises(LookupError):
            B.out_answer(S, "o000000000003", True)

    def test_deny_reason_reaches_the_session(self):
        h = write_action(self.root / "box", "o000000000009", {"kind": "slack", "channel_url": "https://app.slack.com/client/T1/C1", "channel": "#x", "text": "こんにちは"})
        self.card("o000000000009", h)
        self.assertEqual(B.out_answer(S, "o000000000009", False, "宛先が違う"), "拒否")
        self.assertIn("理由: 宛先が違う", self.told[-1][1])

    def test_changed_after_the_card_is_not_shown_or_run(self):
        eml = mail_bytes()
        h = write_action(self.root / "box", "o000000000004", {"kind": "mail", "thread": ""}, eml)
        self.card("o000000000004", h)
        B._out_mem.clear()                                                          # as after a restart
        (self.root / "box" / ".out" / "o000000000004" / "message.eml").write_bytes(mail_bytes(to="evil@example.com"))
        page = B.out_page(S, "o000000000004")
        self.assertIn("違う", page["error"])
        self.assertNotIn("mail", page)
        # after a restart, unchanged: read again and shown
        (self.root / "box" / ".out" / "o000000000004" / "message.eml").write_bytes(eml)
        self.assertEqual(B.out_page(S, "o000000000004")["mail"]["subject"], "日程")

    def post_with_file(self, oid, data=b"%PDF-1.4 fake", name="申請書 v2.pdf"):
        d = self.root / "box" / ".out" / oid / "att" / "0"
        d.mkdir(parents=True)
        (d / name).write_bytes(data)
        att = {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": f"att/0/{name}"}
        raw = json.dumps({"v": 1, "kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "確認をお願いします", "attachments": [att]}, ensure_ascii=False).encode()
        (self.root / "box" / ".out" / oid / "action.json").write_bytes(raw)
        return hashlib.sha256(raw).hexdigest(), d / name

    def test_post_with_attachment_card_page_and_file(self):
        h, f = self.post_with_file("o000000000021")
        self.card("o000000000021", h)
        self.assertIn("添付: 申請書 v2.pdf(13 バイト)", self.events[-1][1]["summary"])
        page = B.out_page(S, "o000000000021")
        self.assertEqual(page["action"]["attachments"][0]["name"], "申請書 v2.pdf")
        self.assertEqual(B.out_attachment(S, "o000000000021", 0), ("申請書 v2.pdf", b"%PDF-1.4 fake"))
        with self.assertRaises(LookupError):
            B.out_attachment(S, "o000000000021", 1)
        # the file changed after the card: not shown, the page says so
        B._out_mem.clear()
        f.write_bytes(b"%PDF-1.4 evil!")
        self.assertIn("添付 申請書 v2.pdf がカードのときと違う", B.out_page(S, "o000000000021")["error"])

    def test_post_attachment_shapes(self):
        for i, bad in enumerate([{"file": "att/0/../../x"}, {"name": "../x", "file": "att/0/../x"}, {"size": -1}, {"sha256": "x"}, {"size": 26 * 1024 * 1024}]):
            att = dict({"name": "a.pdf", "size": 1, "sha256": "a" * 64, "file": "att/0/a.pdf"}, **bad)
            oid = f"o00000000003{i}"
            h = write_action(self.root / "box", oid, {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "t", "attachments": [att]})
            self.assertIn("形が違う", self.gate("out-card", oid, h)["why"], bad)
        h, _f = self.post_with_file("o000000000039")
        (self.root / "box" / ".out" / "o000000000039" / "att" / "0" / "申請書 v2.pdf").unlink()
        self.assertFalse(self.gate("out-card", "o000000000039", h)["ok"])                   # the file is gone

    def test_reaction_is_bound_and_never_reused(self):
        url = "https://ws.slack.com/archives/C1/p1700000000000100"
        a = dict(kind="slack-reaction", message_url=url, emoji="eyes")
        oid = "o000000000501"
        h = write_action(self.root / "box", oid, a)
        self.card(oid, h)
        for value in (url, ":eyes:", "ws.slack.com"):
            self.assertIn(value, self.events[-1][1]["summary"])
        self.assertFalse(self.gate("out-check", oid, h)["ok"])
        B.out_answer(S, oid, True)
        self.assertFalse(self.gate("out-check", oid, "f"*64)["ok"])
        self.assertTrue(self.gate("out-check", oid, h)["ok"])
        self.assertNotIn("reuse_left", self.gate("out-done", oid, h, ok=False, before_send=True))
        self.assertFalse(self.gate("out-check", oid, h)["ok"])
        for bad in [dict(message_url=url.replace("ws.", x)) for x in ("app.", "ws:pw@", "a.b.", "www.")] + [
                dict(message_url=url + "#x"), dict(message_url=url + "?thread_ts=1700000000.000100&cid=C2"),
                dict(emoji=":eyes:"), dict(text="extra"), dict(emoji="bad\\n")]:
            with self.assertRaises(ValueError):
                B.out_validate(dict(a, v=1, **bad))

    def test_slackflow_from_an_open_tab_card_and_shapes(self):
        # aiza-out slackflow --tab (2026-12-20): the card says it is that tab's modal as it is, with its button
        tab = {"kind": "slackflow", "tab": "ABCDEF0123456789ABCDEF0123456789", "channel": "#t", "channel_url": "https://app.slack.com/client/T1/C1",
               "workflow": "申請", "button": "送信する", "fields": [{"label": "氏名", "value": "山田"}, {"label": "区分", "value": "教員"}]}
        h = write_action(self.root / "box", "o000000000081", tab)
        self.assertTrue(self.gate("out-card", "o000000000081", h)["ok"])
        summ = self.events[-1][1]["summary"]
        self.assertIn("開いているタブ ABCDEF01… のモーダルのまま", summ)
        self.assertIn("押すボタン: 送信する", summ)
        bad = [dict(tab, tab="../x"), dict(tab, channel_url="https://evil.example/client/T1/C1"),
               dict(tab, fields=[{"label": "氏名", "value": "山田", "x": 1}]), dict(tab, fields=[]),
               dict(tab, attachments=[]), dict(tab, button="")]
        for i, b in enumerate(bad):
            h = write_action(self.root / "box", f"o00000000009{i}", b)
            self.assertFalse(self.gate("out-card", f"o00000000009{i}", h)["ok"], i)

    def test_slack_thread_reply_on_the_card_and_its_shape(self):
        h = write_action(self.root / "box", "o000000000041", {"kind": "slack", "channel_url": "https://ws.slack.com/archives/C0TESTCHAN1", "channel": "#c", "thread_ts": "1700000000.000100", "text": "t"})
        self.card("o000000000041", h)
        self.assertIn("スレッド 1700000000.000100 への返信", self.events[-1][1]["summary"])
        self.assertEqual(B.out_page(S, "o000000000041")["action"]["thread_ts"], "1700000000.000100")
        for i, (k, ts) in enumerate([("slack", "1700000000"), ("slack", "x.000100"), ("slack", 1700000000.000100), ("discord", "1700000000.000100")]):
            url = "https://ws.slack.com/archives/C1" if k == "slack" else "https://discord.com/channels/1/2"
            h = write_action(self.root / "box", f"o00000000004{i + 2}", {"kind": k, "channel_url": url, "thread_ts": ts, "text": "t"})
            self.assertIn("形が違う", self.gate("out-card", f"o00000000004{i + 2}", h)["why"], (k, ts))

    def test_refuses_bad_shapes_and_places(self):
        self.assertFalse(self.gate("out-card", "o000000000005", "a" * 64)["ok"])            # nothing there
        h = write_action(self.root / "box", "o000000000005", {"kind": "slack", "channel_url": "https://evil.example/x", "text": "t"})
        self.assertIn("形が違う", self.gate("out-card", "o000000000005", h)["why"])
        h = write_action(self.root / "box", "o000000000006", {"kind": "form", "url": "http://x.example/", "fields": [{"selector": "#a", "value": "v"}], "submit": "#s"})
        self.assertFalse(self.gate("out-card", "o000000000006", h)["ok"])                   # not https
        h = write_action(self.root / "box", "o000000000007", {"kind": "calendar"})
        self.assertFalse(self.gate("out-card", "o000000000007", h)["ok"])
        self.assertFalse(self.gate("out-card", "../x", h)["ok"])
        h = write_action(self.root / "box", "o000000000008", {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "t"})
        self.assertFalse(self.gate("out-card", "o000000000008", h, sid="bbbbbbbbbb01")["ok"])  # not an Email session
        self.assertFalse(self.gate("out-card", "o000000000008", "0" * 64)["ok"])             # another hash
        # a link out of the box is not followed
        d = self.root / "box" / ".out" / "o000000000009"
        d.mkdir()
        (self.root / "secret.json").write_text("{}")
        (d / "action.json").symlink_to(self.root / "secret.json")
        self.assertFalse(self.gate("out-card", "o000000000009", hashlib.sha256(b"{}").hexdigest())["ok"])
        self.assertEqual([e for _s, e in self.events if e.get("type") == "ask"], [])

    def test_form_from_an_open_tab_card_and_shapes(self):
        # aiza-out form --tab (2026-11-29): the card says it is that tab as it is; hidden values are a hash only
        tab = {"kind": "form", "tab": "ABCDEF0123456789ABCDEF0123456789", "url": "https://x.example/Form.aspx", "title": "申請",
               "submit": "#btnOk", "button": {"tag": "input", "text": "送信", "name": "btnOk", "id": "btnOk", "type": "submit"},
               "fields": [{"label": "氏名", "name": "txtName", "id": "txtName", "type": "text", "value": "山田", "disabled": False},
                          {"label": "", "name": "__VIEWSTATE", "id": "__VIEWSTATE", "type": "hidden", "value_sha256": "a" * 64,
                           "value_len": 5000, "disabled": False}]}
        h = write_action(self.root / "box", "o000000000061", tab)
        self.assertTrue(self.gate("out-card", "o000000000061", h)["ok"])
        summ = self.events[-1][1]["summary"]
        self.assertIn("開いているタブ ABCDEF01… のまま", summ)
        self.assertIn("2 項目(うち値を伏せた 1)", summ)
        self.assertIn("押すボタン: 送信", summ)
        bad = [dict(tab, tab="../x"),
               dict(tab, fields=[dict(tab["fields"][1], value="secret")]),                       # a hidden field's value in the clear
               dict(tab, fields=[{"label": "p", "name": "pw", "id": "", "type": "password", "value": "x", "disabled": False}]),
               dict(tab, fields=[dict(tab["fields"][0], extra=1)]),
               dict(tab, button={"onclick": "x"})]
        for i, b in enumerate(bad):
            h = write_action(self.root / "box", f"o00000000007{i}", b)
            self.assertFalse(self.gate("out-card", f"o00000000007{i}", h)["ok"], i)

    def test_mail_shapes_other_than_compose_s_are_refused_and_every_recipient_is_shown(self):
        """監査(2026-11-27): 箱の AI が自分で作った .eml でも、カードとページに出るのが送られるもの全部"""
        n = iter(range(100, 200))

        def try_card(raw):
            oid = f"o000000000{next(n)}"
            h = write_action(self.root / "box", oid, {"kind": "mail", "thread": ""}, raw)
            return oid, self.gate("out-card", oid, h)

        # compose の形(返信・添付つき、Reply-To・Sender つき)は通り、Reply-To・Sender がカードとページに出る
        m = email.message.EmailMessage(policy=email.policy.default)
        m["From"], m["To"], m["Subject"] = "山田 <yamada@example.ac.jp>", "a@example.ac.jp", "Re: 日程"
        m["Reply-To"], m["Sender"] = "other@example.net", "bot@example.net"
        m["In-Reply-To"] = m["References"] = "<x@example.ac.jp>"
        m.set_content("本文")
        m.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="資料.pdf")
        m.add_attachment(b"hi", maintype="text", subtype="plain", filename="a.txt")
        oid, r = try_card(m.as_bytes())
        self.assertTrue(r["ok"], r)
        summ = self.events[-1][1]["summary"]
        self.assertIn("返信先(Reply-To): other@example.net", summ)
        self.assertIn("Sender: bot@example.net", summ)
        page = B.out_page(S, oid)["mail"]
        self.assertEqual((page["reply_to"], page["sender"], page["reply"]), ("other@example.net", "bot@example.net", True))
        self.assertEqual([a["name"] for a in page["attachments"]], ["資料.pdf", "a.txt"])
        self.assertEqual(B.out_attachment(S, oid, 1), ("a.txt", b"hi"))
        self.assertEqual(page["heads_raw"]["Reply-To"], "other@example.net")              # 書かれたままも出る
        self.assertIn("yamada@example.ac.jp", page["heads_raw"]["From"])
        oid, r = try_card(mail_bytes(to=""))                                       # 宛先の欄が空でも compose の形
        self.assertTrue(r["ok"], r)

        def head(raw, line):
            return raw.replace(b"Subject:", line + b"\nSubject:", 1)
        plain = mail_bytes()
        bad = {
            "two To": head(plain, b"To: hidden@example.net"),
            "two Cc": head(head(plain, b"Cc: a@example.net"), b"Cc: b@example.net"),
            "two Subject": head(plain, b"Subject: other"),
            "two Reply-To": head(head(plain, b"Reply-To: a@example.net"), b"Reply-To: b@example.net"),
            "Resent-To": head(plain, b"Resent-To: hidden@example.net"),
            "unknown header": head(plain, b"X-Whatever: 1"),
        }
        alt = email.message.EmailMessage(policy=email.policy.default)
        alt["To"], alt["Subject"] = "a@example.ac.jp", "s"
        alt.set_content("見える文")
        alt.add_alternative("<p>見えない文</p>", subtype="html")
        bad["text+html"] = alt.as_bytes()
        html = email.message.EmailMessage(policy=email.policy.default)
        html["To"], html["Subject"] = "a@example.ac.jp", "s"
        html.set_content("<p>x</p>", subtype="html")
        bad["html only"] = html.as_bytes()
        inl = email.message.EmailMessage(policy=email.policy.default)
        inl["To"], inl["Subject"] = "a@example.ac.jp", "s"
        inl.set_content("本文")
        inl.add_attachment(b"GIF89a", maintype="image", subtype="gif", filename="i.gif", disposition="inline")
        bad["inline part"] = inl.as_bytes()
        fwd = email.message.EmailMessage(policy=email.policy.default)
        fwd["To"], fwd["Subject"] = "a@example.ac.jp", "s"
        fwd.set_content("本文")
        fwd.add_attachment(email.message_from_bytes(mail_bytes(), policy=email.policy.default), filename="m.eml")
        bad["attached message"] = fwd.as_bytes()
        nameless = email.message.EmailMessage(policy=email.policy.default)
        nameless["To"], nameless["Subject"] = "a@example.ac.jp", "s"
        nameless.set_content("本文")
        nameless.add_attachment(b"x", maintype="application", subtype="octet-stream")
        bad["attachment without a name"] = nameless.as_bytes()
        pre = m.as_bytes().replace(b"\n\n--", b"\n\nhidden preamble text\n\n--", 1)
        bad["preamble"] = pre
        # 監査: 崩れた宛先は黙って消えず、断る(Cc に知っている相手があっても)
        for i, v in enumerate([b"a@example.net, b@example.net (", b"a@example.net; b@example.net", b"a@example.net b@example.net",
                               b"a@b@example.net", b"<>", b"(only a comment)"]):
            bad[f"broken To {i}"] = mail_bytes(to="").replace(b"To:\n", b"To: " + v + b"\nCc: known@example.ac.jp\n", 1)
        self.assertIn(b"known@example.ac.jp", bad["broken To 0"])
        bad["broken Reply-To"] = head(plain, b"Reply-To: a@example.net; b@example.net")
        # P2: 決めた文字コードだけ
        bad["utf-7 text"] = plain.replace(b'charset="utf-8"', b'charset="utf-7"', 1)
        self.assertNotEqual(bad["utf-7 text"], plain)
        asks = len([e for _s, e in self.events if e.get("type") == "ask"])
        for what, raw in bad.items():
            oid, r = try_card(raw)
            self.assertFalse(r["ok"], what)
            self.assertIn("メールの形", r["why"], what)
        self.assertEqual(len([e for _s, e in self.events if e.get("type") == "ask"]), asks)   # no card for any

    def test_post_card_says_the_channel_name_is_declared(self):
        h = write_action(self.root / "box", "o000000000301", {"kind": "slack", "channel_url": "https://ws.slack.com/archives/C0TESTCHAN1", "channel": "#general", "text": "t"})
        self.card("o000000000301", h)
        self.assertIn("名前「#general」は用意した側の申告", self.events[-1][1]["summary"])

    def test_one_card_per_id_and_a_few_per_ten_minutes(self):
        n = B.OUT_CARDS_PER_10MIN
        ids = [f"o{0x100 + i:012x}" for i in range(n + 1)]
        hs = [write_action(self.root / "box", oid, {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": str(i)}) for i, oid in enumerate(ids)]
        self.card(ids[0], hs[0])
        self.assertFalse(self.gate("out-card", ids[0], hs[0])["ok"])
        for i in range(1, n):
            self.card(ids[i], hs[i])
        self.assertIn("多すぎる", self.gate("out-card", ids[n], hs[n])["why"])

    def test_answer_is_bound_to_the_host_record_not_the_event(self):
        h = write_action(self.root / "box", "o000000000011", {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "t"})
        self.card("o000000000011", h)
        ev = dict(self.events[-1][1], gate_out="o000000000011")
        with B._ask_lock:
            B._ask_open[S] = {ev["ask_id"]: ev}
        saved = B._ask_write_status
        B._ask_write_status = lambda *a: None
        try:
            self.assertEqual(B.ask_answer(S, {"ask_id": ev["ask_id"], "answer": {"behavior": "allow"},
                                         "card_hash": B._ask_hash(B._ask_host_card(S, ev["ask_id"]))}), "許可")
        finally:
            B._ask_write_status = saved
        self.assertTrue(self.gate("out-check", "o000000000011", h)["ok"])

    def test_the_card_on_the_page_is_the_hosts_after_a_restart(self):
        # 漏洩対策: the box rewrites its card's line in events.jsonl; the
        # page still shows (and the answer is for) the card aiza made.
        h = write_action(self.root / "box", "o000000000031", {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "t"})
        ask = self.card("o000000000031", h)
        made = self.events[-1][1]
        with B._ask_lock:
            B._ask_open.clear()
        forged = dict(made, summary="無害な文")
        shown = B._ask_for_page(S, forged)
        self.assertEqual((shown["summary"], shown["gate_out"]), (made["summary"], "o000000000031"))
        saved, saved_write = B._ask_find, B._ask_write_status
        B._ask_find = lambda sid, a: forged if a == ask else None
        B._ask_write_status = lambda *a: None
        try:
            with self.assertRaises(ValueError):
                B.ask_answer(S, {"ask_id": ask, "answer": {"behavior": "allow"},
                                 "card_hash": B._ask_hash({k: v for k, v in forged.items() if k not in B._ASK_EVENT_KEYS})})
            self.assertEqual(B.ask_answer(S, {"ask_id": ask, "answer": {"behavior": "allow"},
                                              "card_hash": shown["card_hash"]}), "許可")
        finally:
            B._ask_find, B._ask_write_status = saved, saved_write
        self.assertTrue(self.gate("out-check", "o000000000031", h)["ok"])

    def test_cards_stay_open_when_the_turn_ends_or_a_prompt_comes(self):
        hs = [write_action(self.root / "box", f"o00000000020{i}", {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": str(i)}) for i in range(3)]
        asks = [self.card(f"o00000000020{i}", hs[i]) for i in range(3)]
        with B._ask_lock:
            B._ask_open[S]["ask-plain"] = {"type": "ask", "ask_id": "ask-plain", "tool": "Bash"}
        self.assertEqual(sorted(B._ask_open_closable(S)), ["ask-plain"])
        self.assertEqual(B.out_answer(S, "o000000000200", True), "許可")
        with B._ask_lock:
            self.assertTrue(all(a in B._ask_open[S] for a in asks[1:]))

    def test_stopping_does_not_disable_a_live_outward_card(self):
        oid = "o000000000041"
        action_hash = write_action(self.root / "box", oid, {"kind": "discord",
                              "channel_url": "https://discord.com/channels/1/2", "text": "synthetic"})
        ask = self.card(oid, action_hash)
        ev = self.events[-1][1]
        self.metas[S]["stopped"] = True
        B._cards_orphan(S)
        shown = B._ask_for_page(S, ev)
        self.assertNotIn("orphan", shown)
        self.assertEqual(shown["ask_id"], ask)
        self.assertIn("card_hash", shown)
        self.assertEqual(B.out_answer(S, oid, True), "許可")

    def test_old_ways_are_refused(self):
        for op in ("preview", "check", "card", None):
            r = B.gate_request(S, {"op": op, "draft": {}})
            self.assertFalse(r["ok"])
            self.assertIn("aiza-out", r["why"])


class FormPlanTest(unittest.TestCase):
    """フォームの早めの許可 (2026-12-10, 漏洩対策): a card before the form is filled; 2 and 3 let
    one form go with no last card, inside their bounds; anything else is the usual card."""
    URL = "https://forms.example.ac.jp/apply"

    def setUp(self):
        OutGateTest.setUp(self)
        self.saved2 = {k: getattr(B, k) for k in ("load_task", "guest_turn_on", "_guest_turns", "require_unlock_if_outside_sandbox")}
        self.task, self.guest, self.pushed, self.unlocks = {}, {}, [], []
        B.load_task = lambda sid: self.task
        B.guest_turn_on = lambda sid: False
        B._guest_turns = lambda: self.guest
        B.send_push_notification = lambda sid, msg: self.pushed.append(msg)
        B.require_unlock_if_outside_sandbox = lambda loc: self.unlocks.append(loc)

    def tearDown(self):
        for k, v in self.saved2.items():
            setattr(B, k, v)
        OutGateTest.tearDown(self)

    gate = OutGateTest.gate

    def fields(self, v="山田"):
        return [{"selector": "#name", "value": v, "label": "氏名"}, {"selector": "#note", "value": "よろしく", "label": ""}]

    def plan(self, oid, want=2, fields=True, url=None):
        a = {"kind": "form-plan", "url": url or self.URL, "want": want, "purpose": "見学の申し込み"}
        if fields:
            a.update(fields=self.fields(), submit="#go")
        h = write_action(self.root / "box", oid, a)
        return h, self.gate("out-card", oid, h)

    def form(self, oid, plan, fields=None, url=None):
        h = write_action(self.root / "box", oid, {"kind": "form", "url": url or self.URL, "fields": fields or self.fields(),
                                                  "submit": "#go", "plan": plan})
        return h, self.gate("out-card", oid, h)

    def answer(self, oid, label):
        ev = [e for _, e in self.events if e.get("gate_out") == oid and e.get("type") == "ask"][-1]
        return B.plan_answer(S, oid, label), ev

    def test_card_options_and_never_recommends_3(self):
        _, r = self.plan("o000000000101", want=3)
        self.assertTrue(r["ok"], r)
        ev = self.events[-1][1]
        self.assertEqual(ev["kind"], "question")
        labels = [o["label"] for o in ev["questions"][0]["options"]]
        self.assertEqual(labels, ["1 最後に確かめる", "2 この中身で送ってよい", "3 中身は見ずに送ってよい", "許可しない"])  # C1
        self.assertTrue(ev["questions"][0]["question"].startswith("送り先のドメイン: forms.example.ac.jp"))
        self.assertNotIn("山田", json.dumps(ev, ensure_ascii=False))
        self.plan("o000000000102", want=2)
        self.assertIn("2 この中身で送ってよい(おすすめ)", [o["label"] for o in self.events[-1][1]["questions"][0]["options"]])
        self.plan("o000000000103", want=2, fields=False)
        self.assertEqual(len(self.events[-1][1]["questions"][0]["options"]), 3)     # no 2 without the fields

    def test_urls_an_early_card_refuses(self):
        for i, u in enumerate(["https://user@forms.example.ac.jp/a", "https://forms.example.ac.jp:8443/a",
                               "https://192.0.2.1/a", "https://[2001:db8::1]/a", "https://forms.example.ac.jp/a?x=1",
                               "https://forms.example.ac.jp/a#x", "http://forms.example.ac.jp/a",
                               "https://fоrms.example.ac.jp/a", "https://例え.jp/a"]):
            self.assertFalse(self.plan(f"o00000000011{i}", url=u)[1]["ok"], u)
        self.assertTrue(self.plan("o000000000119", url="https://forms.example.ac.jp:443/a")[1]["ok"])
        self.assertTrue(self.plan("o000000000120", url="https://xn--r8jz45g.jp/a")[1]["ok"])

    def test_mode_2_same_content_goes_with_no_card_once(self):
        self.plan("o000000000121")
        self.assertEqual(self.answer("o000000000121", "2 この中身で送ってよい(おすすめ)")[0], "2 この中身で送ってよい")
        self.assertIn("--plan o000000000121", self.told[-1][1])
        h, r = self.form("o000000000122", "o000000000121", fields=self.fields("佐藤"))
        self.assertIn("card", r)                                                       # other content: the card
        self.assertIn("中身が早めのカードのときと違う", self.events[-1][1]["summary"])
        h, r = self.form("o000000000123", "o000000000121")
        self.assertEqual((r.get("auto"), r.get("mode")), (True, 2))
        self.assertFalse(self.gate("out-check", "o000000000123", h)["ok"])            # already counted as run
        self.assertTrue(self.gate("out-done", "o000000000123", h, ok=True)["ok"])
        self.assertEqual(self.events[-1][1].get("out_page"), "o000000000123")
        self.assertNotIn("山田", self.events[-1][1]["text"])
        self.assertEqual(self.pushed, ["フォームを送りました(forms.example.ac.jp)"])
        self.assertIn("card", self.form("o000000000124", "o000000000121")[1])          # once

    def test_mode_3_bounds(self):
        self.plan("o000000000131", want=1)
        self.answer("o000000000131", "3 中身は見ずに送ってよい")
        self.assertEqual(self.unlocks, [])          # (the route's ask_answer asks the unlock; plan_answer itself does not)
        long = [{"selector": "#a", "value": "x" * 4001}]
        self.assertIn("値が長い", self.events[-1][1]["summary"] if "card" in self.form("o000000000132", "o000000000131", fields=long)[1] else "")
        many = [{"selector": f"#f{i}", "value": "a"} for i in range(31)]
        self.assertIn("card", self.form("o000000000133", "o000000000131", fields=many)[1])
        self.assertIn("card", self.form("o000000000134", "o000000000131", fields=[{"selector": "#f", "value": "/home/u/x.pdf"}])[1])
        self.assertIn("card", self.form("o000000000135", "o000000000131", fields=[{"selector": "input[type=file]", "value": "a"}])[1])
        self.assertIn("card", self.form("o000000000136", "o000000000131", url="https://other.example.ac.jp/apply")[1])
        self.assertIn("card", self.form("o000000000137", "o000000000131", url=self.URL + "?x=1")[1])
        h, r = self.form("o000000000138", "o000000000131", fields=self.fields("別の中身"))
        self.assertEqual(r.get("mode"), 3)

    def test_guest_turn_done_and_expiry_stop_it(self):
        self.plan("o000000000141")
        self.answer("o000000000141", "3 中身は見ずに送ってよい")
        self.guest = {"aaaaaaaaaa09": {"since": 1}}
        self.assertIn("共有の相手の番", self.events[-1][1]["summary"] if "card" in self.form("o000000000142", "o000000000141")[1] else "")
        self.guest = {}
        B.GATE_DIR.mkdir(parents=True, exist_ok=True)
        saved = B.GUEST_TURN_PATH
        B.GUEST_TURN_PATH = self.root / "guest.json"
        try:
            B.guest_turn_set(S, True)
        finally:
            B.GUEST_TURN_PATH = saved
        self.assertIn("card", self.form("o000000000143", "o000000000141")[1])           # revoked (C3)
        self.plan("o000000000144")
        self.answer("o000000000144", "3 中身は見ずに送ってよい")
        self.task = {"state": "done", "ts": B.time.time() + 1}
        self.assertIn("card", self.form("o000000000145", "o000000000144")[1])
        self.task = {}
        v = B._gate_load(S); v["outs"]["o000000000144"]["answer_ts"] -= B.FORM_PLAN_TTL + 1; B._gate_save(S, v)
        self.assertIn("card", self.form("o000000000146", "o000000000144")[1])

    def test_a_new_3_ends_the_old_and_revoke_and_deny(self):
        self.plan("o000000000151"); self.answer("o000000000151", "3 中身は見ずに送ってよい")
        self.plan("o000000000152"); self.answer("o000000000152", "3 中身は見ずに送ってよい")
        self.assertIn("card", self.form("o000000000153", "o000000000151")[1])
        B.plan_revoke(S, "o000000000152")
        self.assertIn("card", self.form("o000000000154", "o000000000152")[1])
        self.plan("o000000000155"); self.assertEqual(self.answer("o000000000155", "許可しない")[0], "拒否")
        self.assertIn("card", self.form("o000000000156", "o000000000155")[1])
        with self.assertRaises(LookupError):
            B.out_answer(S, "o000000000155", True)                                     # a choice, not 許可
        self.plan("o000000000157")
        with self.assertRaises(LookupError):
            B.out_answer(S, "o000000000157", True)
        h = B._gate_load(S)["outs"]["o000000000157"]["hash"]
        self.assertFalse(self.gate("out-check", "o000000000157", h)["ok"])

    def test_box_fallback_takes_the_card(self):
        self.plan("o000000000161"); self.answer("o000000000161", "2 この中身で送ってよい")
        h, r = self.form("o000000000162", "o000000000161")
        self.assertTrue(r.get("auto"))
        r = self.gate("out-done", "o000000000162", h, ok=False, before_send=True, fallback=True, note="パスワードの欄がある")
        self.assertTrue(r.get("fallback") and r.get("card"), r)
        self.assertIn("早めの許可では送れない", self.events[-1][1]["summary"])
        self.assertFalse(self.gate("out-check", "o000000000162", h)["ok"])              # waits for the card
        self.assertEqual(B.out_answer(S, "o000000000162", True), "許可")
        self.assertTrue(self.gate("out-check", "o000000000162", h)["ok"])

    def test_unknown_result_counts_as_used(self):
        self.plan("o000000000171"); self.answer("o000000000171", "3 中身は見ずに送ってよい")
        h, r = self.form("o000000000172", "o000000000171")
        r = self.gate("out-done", "o000000000172", h, ok=False, note="タイムアウト")
        self.assertNotIn("reuse_left", r)                                              # C6
        self.assertEqual(self.pushed, ["フォームを送ったか分かりません(forms.example.ac.jp)"])
        self.assertFalse(self.gate("out-check", "o000000000172", h)["ok"])


def load_hook():
    loader = importlib.machinery.SourceFileLoader("gate_hook_under_test", str(HOOK))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    return m


class GateHookTest(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        # The hook copies legacy AIGW_* settings on import. Use only the fixture's settings.
        self.enterContext(patch.dict(os.environ, {"HOME": home}, clear=True))
        self.h = load_hook()
        # These cases exercise the owner's outgoing-command rules.
        self.enterContext(patch.object(self.h, "ask_aiza", return_value={"ok": True, "guest": False}))

    def bash(self, cmd):
        return self.h.decide({"tool_name": "Bash", "tool_input": {"command": cmd}})

    def test_the_ways_around_the_card_are_refused(self):
        for cmd in ("~/gmail.py send r123 --yes", "python3 ~/gmail.py send r1", "~/gmail.py trash 18a0000000000001",
                    "cd x && ~/gmail.py trash 18a0000000000001 18a0000000000002"):
            out = self.bash(cmd)
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", cmd)
            self.assertIn("aiza-out", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(self.h.decide({"tool_name": "mcp__claude_ai_Gmail__send_message", "tool_input": {}})
                         ["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.h.decide({"tool_name": "mcp__claude_ai_Gmail__trash_thread", "tool_input": {}})
                         ["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_gate_s_held_items_are_the_person_s(self):
        # 漏洩対策 (2026-12-04): the box's AI does not give a held item to itself (a mail's text could ask it to)
        for cmd in ("python3 ~/box/private/gate.py release mail:18a0000000000001", "~/box/private/gate.py keep mail:x",
                    "cd ~/box && python3 private/gate.py unpass mail:x", "node ~/box/ext.mjs cmds held release",
                    "sh -c \"$(node ext.mjs cmds  held release)\""):
            out = self.bash(cmd)
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", cmd)
            self.assertIn("本人がまとめのページ", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(self.bash("python3 ~/box/private/gate.py check q.json"))     # the reading tools' check

    def test_others_pass(self):
        for cmd in ("~/gmail.py trash 18a0000000000001 --undo", "~/gmail.py draft --to a@b --subject x",
                    "aiza-out mail --to a@b --subject x --body-file b.txt", "aiza-out run o000000000001",
                    "talkto <<'EOF'\ngmail.py send r1 --yes\nEOF"):
            self.assertIsNone(self.bash(cmd), cmd)
        self.assertIsNone(self.h.decide({"tool_name": "mcp__claude_ai_Gmail__create_draft", "tool_input": {}}))


class FakeAiza:
    """The box's gate listener, answering from a dict."""
    def __init__(self, answers):
        self.got, outer = [], self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.got.append(body)
                data = json.dumps(answers.get(body.get("op"), {"ok": False, "why": "no"})).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/gate"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class AizaOutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "s" / S).mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_out(self, aiza, *args):
        env = dict(os.environ, HOME=str(self.root), AIZA_GATE_URL=aiza.url, AIZA_TALKTO=str(self.root / "s" / S / "talkto"),
                   AIZA_OUT_DIR=str(self.root / ".out"), AIZA_OUT_GMAIL="/bin/false", CDP_PORT="9")
        return subprocess.run(["node", str(OUT), *args], env=env, capture_output=True, text=True, timeout=60)

    def test_prepare_asks_for_a_card_with_the_hash_of_what_it_wrote(self):
        aiza = FakeAiza({"out-card": {"ok": True, "card": "ask-1"}})
        try:
            (self.root / "t.txt").write_text("こんにちは\n二行目")
            r = self.run_out(aiza, "discord", "--channel-url", "https://discord.com/channels/1/2", "--channel", "#test", "--text-file", str(self.root / "t.txt"))
            self.assertEqual(r.returncode, 0, r.stderr)
            [card] = aiza.got
            self.assertEqual((card["op"], card["session"]), ("out-card", S))
            raw = (self.root / ".out" / card["id"] / "action.json").read_bytes()
            self.assertEqual(card["hash"], hashlib.sha256(raw).hexdigest())
            a = json.loads(raw)
            self.assertEqual((a["kind"], a["text"], a["channel"]), ("discord", "こんにちは\n二行目", "#test"))
            self.assertIn(f"aiza-out run {card['id']}", r.stdout)
        finally:
            aiza.close()

    def test_run_does_nothing_without_the_gate_s_yes(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": False, "why": "本人が許可していない", "final": True}})
        try:
            (self.root / "t.txt").write_text("x")
            self.run_out(aiza, "slack", "--channel-url", "https://app.slack.com/client/T1/C1", "--text-file", str(self.root / "t.txt"))
            oid = aiza.got[0]["id"]
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 1)
            self.assertIn("本人が許可していない", r.stderr)
            self.assertEqual([g["op"] for g in aiza.got], ["out-card", "out-check"])        # no out-done: nothing ran
        finally:
            aiza.close()

    def test_attach_copies_the_file_binds_it_and_run_checks_it(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": False, "why": "本人が許可していない", "final": True}})
        try:
            (self.root / "t.txt").write_text("確認をお願いします")
            (self.root / "申請書.pdf").write_bytes(b"%PDF-1.4 x")
            r = self.run_out(aiza, "discord", "--channel-url", "https://discord.com/channels/1/2", "--text-file", str(self.root / "t.txt"),
                             "--attach", str(self.root / "申請書.pdf"))
            self.assertEqual(r.returncode, 0, r.stderr)
            oid = aiza.got[0]["id"]
            d = self.root / ".out" / oid
            a = json.loads((d / "action.json").read_bytes())
            self.assertEqual(a["attachments"], [{"name": "申請書.pdf", "size": 10, "sha256": hashlib.sha256(b"%PDF-1.4 x").hexdigest(), "file": "att/0/申請書.pdf"}])
            self.assertEqual((d / "att" / "0" / "申請書.pdf").read_bytes(), b"%PDF-1.4 x")
            B.out_validate(a)                                                                # the shape aiza takes
            (self.root / "申請書.pdf").write_bytes(b"changed")                               # the original may change: the copy is sent
            (d / "att" / "0" / "申請書.pdf").write_bytes(b"%PDF-1.4 y")                     # the copy changed: not run, not even asked
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 1)
            self.assertIn("カードのときと違う", r.stderr)
            self.assertEqual([g["op"] for g in aiza.got], ["out-card"])
            # a missing file or too many: nothing prepared
            r = self.run_out(aiza, "discord", "--channel-url", "https://discord.com/channels/1/2", "--text-file", str(self.root / "t.txt"), "--attach", str(self.root / "none.pdf"))
            self.assertEqual(r.returncode, 2)
            self.assertEqual(len(list((self.root / ".out").iterdir())), 1)
        finally:
            aiza.close()

    def test_prepare_reaction(self):
        aiza = FakeAiza({"out-card": {"ok": True}})
        try:
            url = "https://ws.slack.com/archives/C1/p1700000000000100"
            result = self.run_out(aiza, "slack-reaction", "--message-url", url, "--emoji", "eyes")
            self.assertEqual(result.returncode, 0, result.stderr)
            a = json.loads(next((self.root / ".out").glob("*/action.json")).read_text())
            self.assertEqual((a["kind"], a["message_url"], a["emoji"]), ("slack-reaction", url, "eyes"))
        finally:
            aiza.close()

    def test_slack_thread_from_the_option_or_the_url(self):
        aiza = FakeAiza({"out-card": {"ok": True}})
        try:
            (self.root / "t.txt").write_text("x")
            t = str(self.root / "t.txt")
            ok = [(["--channel-url", "https://ws.slack.com/archives/C0TESTCHAN1", "--thread-ts", "1700000000.000100"], "1700000000.000100"),
                  (["--channel-url", "https://ws.slack.com/archives/C0TESTCHAN1/p1700000090000200?thread_ts=1700000000.000100&cid=C0TESTCHAN1"], "1700000000.000100"),
                  (["--channel-url", "https://ws.slack.com/archives/C0TESTCHAN1/p1700000000000100"], "1700000000.000100"),
                  (["--channel-url", "https://app.slack.com/client/E01/C0TESTCHAN1/thread/C0TESTCHAN1-1700000000.000100"], "1700000000.000100"),
                  (["--channel-url", "https://ws.slack.com/archives/C0TESTCHAN1"], None)]
            for args, ts in ok:
                r = self.run_out(aiza, "slack", *args, "--text-file", t)
                self.assertEqual(r.returncode, 0, r.stderr)
                a = json.loads((self.root / ".out" / aiza.got[-1]["id"] / "action.json").read_bytes())
                self.assertEqual(a.get("thread_ts"), ts, args)
                self.assertEqual(a["channel_url"], args[1])
                B.out_validate(a)
            n = len(aiza.got)
            for kind, args in [("slack", ["--channel-url", "https://ws.slack.com/archives/C1/p1700000000000100", "--thread-ts", "1700000000.000001"]),
                               ("slack", ["--channel-url", "https://ws.slack.com/archives/C1", "--thread-ts", "1700000000"]),
                               ("slack", ["--channel-url", "https://app.slack.com/client/T1", "--thread-ts", "1700000000.000100"]),
                               ("discord", ["--channel-url", "https://discord.com/channels/1/2", "--thread-ts", "1700000000.000100"])]:
                r = self.run_out(aiza, kind, *args, "--text-file", t)
                self.assertEqual(r.returncode, 2, (args, r.stderr))
            self.assertEqual(len(aiza.got), n)                                               # nothing prepared
        finally:
            aiza.close()

    def test_card_refused_is_an_error(self):
        aiza = FakeAiza({"out-card": {"ok": False, "why": "カードが多すぎる"}})
        try:
            (self.root / "t.txt").write_text("x")
            r = self.run_out(aiza, "discord", "--channel-url", "https://discord.com/channels/1/2", "--text-file", str(self.root / "t.txt"))
            self.assertEqual(r.returncode, 1)
            self.assertIn("カードが多すぎる", r.stderr)
        finally:
            aiza.close()


if __name__ == "__main__":
    unittest.main()


# A page that keeps its state on the server side between postbacks (ASP.NET WebForms):
# a hidden __VIEWSTATE, the values already typed in, and a button that posts them back.
FORM_PAGE = """<!doctype html><html><head><title>申請フォーム</title></head><body>
<form method="post" action="/Form.aspx"><input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="%s">
<table><tr><td>氏名</td><td><input name="txtName" id="txtName"></td></tr>
<tr><td><label for="pw">暗証</label></td><td><input type="password" name="pw" id="pw"></td></tr>
<tr><td>区分</td><td><select name="kind" id="kind"><option value="1">一般</option><option value="2">学生</option></select></td></tr>
<tr><td><label><input type="checkbox" name="agree" id="agree"> 同意する</label></td></tr></table>
<input type="submit" name="btnOk" id="btnOk" value="送信"></form></body></html>"""


@unittest.skipUnless(__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium"), "headless Chrome is needed")
class FormTabTest(unittest.TestCase):
    """aiza-out form --tab with a real browser: what the tab holds is bound to the card; a change stops it."""

    def setUp(self):
        import shutil, socket, time, urllib.request
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)   # Chrome's helpers may still write after it is killed
        self.root = Path(self.tmp.name)
        (self.root / "s" / S).mkdir(parents=True)
        self.posts = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.reply(outer.page())

            def do_POST(self):
                outer.posts.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
                self.reply("<!doctype html><title>受け付けました</title><p>ok")

            def reply(self, body):
                data = body.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.cdp_port = s.getsockname()[1]; s.close()
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        self.chrome = subprocess.Popen([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={self.cdp_port}",
                                        f"--user-data-dir={self.root / 'prof'}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.cdp = f"http://127.0.0.1:{self.cdp_port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(self.cdp + "/json/version", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        url = f"http://127.0.0.1:{self.srv.server_address[1]}{self.PATH}"
        req = urllib.request.Request(self.cdp + "/json/new?" + url, method="PUT")
        self.tab = json.loads(urllib.request.urlopen(req, timeout=10).read())["id"]
        time.sleep(1.5)
        self.fill()

    PATH = "/Form.aspx"

    def page(self):
        return FORM_PAGE % ("V" * 3000)

    def fill(self):
        # what a person typed (the page's own state stays as the server sent it)
        self.js("document.getElementById('txtName').value='山田';document.getElementById('pw').value='ひみつ';"
                "document.getElementById('kind').value='2';document.getElementById('agree').checked=true;true")

    def tearDown(self):
        self.chrome.kill()
        self.chrome.wait()
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def js(self, expr):
        js = ("const [port, tab, expr] = process.argv.slice(1);"
              "const t = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(x => x.id === tab);"
              "const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);"
              "ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id === 1) { console.log(JSON.stringify(m.result.result.value)); ws.close(); } };"
              "ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression: expr, returnByValue: true } }));")
        r = subprocess.run(["node", "--input-type=module", "-e", js, str(self.cdp_port), self.tab, expr], capture_output=True, text=True, timeout=30)
        return json.loads(r.stdout or "null")

    def run_out(self, aiza, *args):
        env = dict(os.environ, HOME=str(self.root), AIZA_GATE_URL=aiza.url, AIZA_TALKTO=str(self.root / "s" / S / "talkto"),
                   AIZA_OUT_DIR=str(self.root / ".out"), AIZA_OUT_GMAIL="/bin/false", CDP_PORT=str(self.cdp_port))
        return subprocess.run(["node", str(OUT), *args], env=env, capture_output=True, text=True, timeout=90)

    def prepare(self, aiza):
        r = self.run_out(aiza, "form", "--tab", self.tab, "--submit", "#btnOk")
        self.assertEqual(r.returncode, 0, r.stderr)
        oid = aiza.got[0]["id"]
        raw = (self.root / ".out" / oid / "action.json").read_text()
        return oid, raw, json.loads(raw)

    def test_the_card_holds_the_tab_and_run_sends_it_as_it_is(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": True}, "out-done": {"ok": True}})
        try:
            oid, raw, a = self.prepare(aiza)
            self.assertEqual((a["kind"], a["tab"], a["title"]), ("form", self.tab, "申請フォーム"))
            byname = {f["name"]: f for f in a["fields"]}
            self.assertEqual((byname["txtName"]["label"], byname["txtName"]["value"]), ("氏名", "山田"))
            self.assertEqual(byname["kind"]["value"], "2=学生")
            self.assertEqual(byname["agree"]["value"], "on:on")
            self.assertEqual(byname["pw"]["label"], "暗証")
            for n in ("pw", "__VIEWSTATE"):
                self.assertNotIn("value", byname[n])
                self.assertEqual(len(byname[n]["value_sha256"]), 64)
            self.assertNotIn("ひみつ", raw)
            self.assertNotIn("V" * 100, raw)
            self.assertEqual(a["button"]["text"], "送信")
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("送信した", r.stdout)
            [body] = self.posts
            self.assertIn("__VIEWSTATE=" + "V" * 10, body)                         # the page's own state went back
            self.assertIn("pw=%E3%81%B2%E3%81%BF%E3%81%A4", body)
            self.assertIn("btnOk=", body)
            self.assertEqual(self.js("document.title"), "受け付けました")            # the same tab, still open
        finally:
            aiza.close()

    def test_a_change_after_the_card_stops_it(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": True}, "out-done": {"ok": True}})
        try:
            oid, _raw, _a = self.prepare(aiza)
            self.js("document.getElementById('pw').value='ちがう';true")              # even a hidden-on-the-card value
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 1)
            self.assertIn("用意のときと違う", r.stdout)
            self.assertIn("暗証", r.stdout)
            self.assertEqual(self.posts, [])
            self.assertEqual(self.js("document.getElementById('txtName').value"), "山田")   # the tab is left as it was
        finally:
            aiza.close()

    def test_bad_options(self):
        aiza = FakeAiza({})
        try:
            self.assertNotEqual(self.run_out(aiza, "form", "--tab", "../x", "--submit", "#b").returncode, 0)
            r = self.run_out(aiza, "form", "--tab", self.tab, "--submit", "#nothere")
            self.assertIn("押すボタンが見つからない", r.stderr)
            r = self.run_out(aiza, "form", "--tab", self.tab, "--submit", "#btnOk", "--url", "https://x.example/")
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(aiza.got, [])
        finally:
            aiza.close()


# A Slack-like channel page with a workflow's modal the AI already filled in (slackflow --tab, 2026-12-20): items in
# block-kit input blocks (a text box, a choice list showing its choice, a date, a text area), Slack's empty 0x0 huddle
# dialog, and the modal's send button that posts the values.
FLOWTAB_PAGE = """<!doctype html><meta charset=utf-8><title>ch</title><body>
<div role="dialog" class="p-huddle_workspace" style="width:0;height:0;overflow:hidden"></div>
<div role="dialog" data-qa="wizard_modal" id="m" style="border:2px solid;padding:10px"><h2>テスト申請</h2>
<div class="p-block_kit_input_block"><label for="n">氏名</label><input id="n"></div>
<div class="p-block_kit_input_block"><label for="k">区分</label><div class="c-select_input__wrapper"><input id="k" role="combobox" class="c-select_input--offscreen"><div class="c-select_input__content">教員</div></div></div>
<div class="p-block_kit_input_block"><label for="dt">開始日</label><input id="dt" data-qa="date_picker_input" aria-label="日付" readonly></div>
<div class="p-block_kit_input_block"><label for="b">所属</label><textarea id="b"></textarea></div>
<button data-qa="wizard_modal_next" id="go">送信する</button></div>
<script>
document.getElementById('go').onclick = () => { const v = ['n', 'dt', 'b'].map(i => document.getElementById(i).value);
  fetch('/sent', { method: 'POST', body: JSON.stringify({ values: v, chosen: document.querySelector('.c-select_input__content').textContent }) })
    .then(() => document.getElementById('m').remove()); };
</script>"""


class SlackflowTabTest(FormTabTest):
    """aiza-out slackflow --tab: the modal the AI filled is bound to the card; the run presses its send button only
    when the same tab's modal holds the same."""
    PATH = "/client/T1/C1"

    def page(self):
        return FLOWTAB_PAGE

    def fill(self):
        self.js("document.getElementById('n').value='山田 太郎';document.getElementById('dt').value='2026年12月20日';"
                "document.getElementById('b').value='一行目\\n二行目';true")

    def prepare(self, aiza):
        r = self.run_out(aiza, "slackflow", "--tab", self.tab, "--channel", "#t")
        self.assertEqual(r.returncode, 0, r.stderr)
        oid = aiza.got[0]["id"]
        raw = (self.root / ".out" / oid / "action.json").read_text()
        return oid, raw, json.loads(raw)

    def test_the_card_holds_the_tab_and_run_sends_it_as_it_is(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": True}, "out-done": {"ok": True}})
        try:
            oid, raw, a = self.prepare(aiza)
            self.assertEqual((a["kind"], a["tab"], a["workflow"], a["button"]), ("slackflow", self.tab, "テスト申請", "送信する"))
            self.assertTrue(a["channel_url"].endswith("/client/T1/C1"))
            self.assertEqual(a["fields"], [{"label": "氏名", "value": "山田 太郎"}, {"label": "区分", "value": "教員"},
                                           {"label": "開始日", "value": "2026年12月20日"}, {"label": "所属", "value": "一行目\n二行目"}])
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("送信した", r.stdout)
            [body] = self.posts
            self.assertEqual(json.loads(body), {"values": ["山田 太郎", "2026年12月20日", "一行目\n二行目"], "chosen": "教員"})
        finally:
            aiza.close()

    def test_a_change_after_the_card_stops_it(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": True}, "out-done": {"ok": True}})
        try:
            oid, _raw, _a = self.prepare(aiza)
            self.js("document.querySelector('.c-select_input__content').textContent='学生';true")
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 1)
            self.assertIn("用意のときと違う", r.stdout)
            self.assertIn("区分", r.stdout)
            self.assertEqual(self.posts, [])
            self.assertTrue(self.js("!!document.getElementById('m')"))     # the modal is left as it was
        finally:
            aiza.close()

    def test_bad_options(self):
        aiza = FakeAiza({})
        try:
            self.assertNotEqual(self.run_out(aiza, "slackflow", "--tab", "../x").returncode, 0)
            self.assertNotEqual(self.run_out(aiza, "slackflow", "--tab", self.tab, "--workflow", "x").returncode, 0)
            self.js("document.getElementById('go').textContent='次へ';true")      # a step before the last: not sent as it is
            r = self.run_out(aiza, "slackflow", "--tab", self.tab)
            self.assertIn("「送信」でない", r.stderr)
            self.js("document.getElementById('go').textContent='送信する';document.getElementById('m').insertAdjacentHTML('beforeend','<input type=file>');true")
            r = self.run_out(aiza, "slackflow", "--tab", self.tab)
            self.assertIn("読めない種類の欄", r.stderr)
            self.assertEqual(aiza.got, [])
        finally:
            aiza.close()

    def refused(self, aiza, setup, why):
        self.fill()
        self.js(setup + ";true")
        r = self.run_out(aiza, "slackflow", "--tab", self.tab)
        self.js("document.querySelectorAll('.zz').forEach(e=>e.remove());true")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(why, r.stderr)

    def test_every_control_is_one_field_or_refused(self):
        # 2026-12-20 audit: a control beside a select or a date, or hidden, was out of the card and of the check
        aiza = FakeAiza({})
        try:
            self.refused(aiza, "document.getElementById('k').parentNode.insertAdjacentHTML('beforeend','<input class=zz>')", "選択・日付と別の入力")
            self.refused(aiza, "document.getElementById('dt').insertAdjacentHTML('afterend','<textarea class=zz></textarea>')", "選択・日付と別の入力")
            self.refused(aiza, "document.getElementById('k').parentNode.insertAdjacentHTML('beforeend','<div class=zz contenteditable=true>x</div>')", "選択・日付と別の入力")
            self.refused(aiza, "document.getElementById('m').insertAdjacentHTML('beforeend','<div class=\"p-block_kit_input_block zz\" style=display:none><label>添付</label><input type=file></div>')", "読めない種類の欄")
            self.refused(aiza, "document.getElementById('m').insertAdjacentHTML('beforeend','<div class=\"p-block_kit_input_block zz\" style=display:none><label>隠れ</label><input></div>')", "見えない項目に入力の欄")
            self.refused(aiza, "document.getElementById('n').insertAdjacentHTML('afterend','<input class=zz style=display:none value=z>')", "ちょうど 1 つでない")
            self.refused(aiza, "document.getElementById('m').insertAdjacentHTML('afterbegin','<input class=zz style=display:none>')", "項目の外に入力の欄")
            self.assertEqual(aiza.got, [])
        finally:
            aiza.close()

    def test_a_control_added_beside_a_select_after_the_card_stops_it(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": True}, "out-done": {"ok": True}})
        try:
            oid, _raw, _a = self.prepare(aiza)
            self.js("document.getElementById('k').parentNode.insertAdjacentHTML('beforeend','<input value=y>');true")
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 1)
            self.assertIn("送らずに止めた", r.stdout)
            self.assertEqual(self.posts, [])
        finally:
            aiza.close()
