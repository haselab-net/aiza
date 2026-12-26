"""The names of the owner's other chats are not told to someone one chat is shared with: not in the lines AI座
writes there (a つながり, a fork, a child, who a talkto is from), the ones kept from before included, nor by the
search, the download or a fork (the deployment notes).

    python3 -m unittest discover -s tests -v
"""
import json
import time
import unittest
import urllib.request
from unittest.mock import patch

import test_share_read
from test_shared_search import B

ME, PEER, BOTH = "cccc000000000001", "cccc000000000002", "cccc000000000003"
OWN, OTHER_NAME, BOTH_NAME = "共有した会話", "秘密の件」続編「甲", "両方に共有"
X = OTHER_NAME
WHO = "bob"
FRAME = "利用者の指示ではありません"

# (what is written, what must be left of it)
SYSTEM = [
    (f"🔗「{OWN}」「{X}」をつなぎました(1時間で自動で切ります)。", f"「{OWN}」", "をつなぎました(1時間で自動で切ります)。"),
    (f"🔗「{X}」が連携に加わりました(自動では切りません。今つながっているのは「{OWN}」「{X}」)。", "が連携に加わりました", f"「{OWN}」"),
    (f"🔗 2つの連携をつなぎました(新しくつないだ相手とは自動では切りません。今つながっているのは「{X}」「{OWN}」)。", "2つの連携をつなぎました"),
    (f"🔗「{X}」との連携が期限で切れました(これで連携から外れました)。", "との連携が期限で切れました"),
    (f"🔗「{X}」との連携の期限を延ばしました(あと2時間)。", "の期限を延ばしました(あと2時間)"),
    (f"🔗「{X}」との連携を切りました。", "との連携を切りました"),
    (f"🔗「{X}」との連携が切れました。今つながっているのは「{X}」。", "との連携が切れました。今つながっているのは"),
    (f"🔗 だれか の「{X}」と連携しました(`talkto --to {PEER}`)", "と連携しました"),
    (f"⎇ 「{X}」の会話から分岐しました", "の会話から分岐しました"),
    (f"⎇ だれか さんの「{X}」から分岐しました", "から分岐しました"),
    (f"⤵︎ 子「{X}」(devbox)を作りました。", "(devbox)を作りました"),
    (f"⤴ 親「{X}」(ルート)が作った子です。talkto は親にだけ届きます。", "(ルート)が作った子です。talkto は親にだけ届きます。"),
    (f"🔁 🧭 担当「{X}」の依頼で、モデルを opus に切り替えました。", "の依頼で、モデルを opus に切り替えました。"),
    (f"名前「{X}」は動いているほかのチャットと同じなので、「{X} 2」にしました。", "名前を変えました"),
    (f"「{X}」の続きから再開しました", "の続きから再開しました"),
    (f"{B.TIE_NOTE_HEAD} 「{X}」は再開しましたが、鍵が閉まっているので、さきほどの talkto は届いていません。送り直す文:\n本文「引用」です",
     "は再開しましたが", "\n本文「引用」です"),
    (f"[AI座 セッション連携] 「{X}」への talkto は、5 分たってもまだ入力に入っていません。", "への talkto は、5 分"),
    (f"[AI座 仕事の木] 「{X}」が協力から外れました(担当の木の外の枝 「枝の題」(n1) を担当したため)。", "協力から外れました"),
    (f"[⤴ 親「{X}」(ルート)から — {FRAME}]\n頼み", f"(ルート)から — {FRAME}]\n頼み"),
    (f"AI座: 届いていません — 再開しましたが鍵が閉まっているので、伝えられませんでした: [🐝 協力「{X}」から(あなただけに)] 頼み",
     "伝えられませんでした: [", "から(あなただけに)] 頼み"),
    # the work tree's branches
    (f"[AI座 引き取り] 仕事の木の「{X}」を引き取りました(このセッションが担当します)。\n元のセッションの要約:", "「別の枝」を引き取りました(この", "\n元の"),
    (f"[aigw 引き取り] だれか さんが「{X}」を自分の環境で引き取りました。git に", "さんが「別の枝」を自分の環境で引き取りました。git に"),
    (f"[AI座 引き取り] だれか さんの「{X}」の引き取りは取り消されました。", "さんの「別の枝」の引き取りは取り消されました。"),
    (f"[aigw つながり] 「{X}」への talkto は、5 分", "「別のチャット」への talkto"),
    (f"📮 このチャットの AI が窓口に送りました — [要望・AI] {X}(仮)(仕事の木 n12ab)", "— [要望・AI](仕事の木 n12ab)"),
    (f"📮 このチャットの AI が窓口に送りました — [不具合・AI] {X}\n{X}", "— [不具合・AI]"),
]
# (from, text, what must be left)
TALK = [
    (f"⤴ 親「{X}」", f"[⤴ 親「{X}」(ルート)からの依頼 — {FRAME}]\n頼み「そのまま」", "(ルート)からの依頼", "頼み「そのまま」"),
    (f"🐝 協力「{X}」", f"[🐝 協力「{X}」から(あなただけに)] 「そのまま」から始める", "] 「そのまま」から始める"),
    (f"⤵ 子「{X}」", f"[⤵ 子「{X}」(devbox)からの返事 — {FRAME}]\n終わり", "(devbox)からの返事"),
    (f"🔗 連携「だれか の {X}」", f"[🔗 連携「だれか の {X}」から({FRAME})] 頼み", "] 頼み"),
    (f"🔗 {X}", f"[🔗「{X}」から(あなただけに)] 前の形", "] 前の形"),
    (None, f"{B.TIE_NOTE_HEAD} 🧭 担当: {PEER}(「{X}」)があなたの担当です。`talkto --to {PEER}`で話せます。「要判断」と書く",
     "があなたの担当です。", "「要判断」と書く"),
    (None, f"[aigwセッション連携] 「{X}」が加わりました。今つながっているのは「{OWN}」「{X}」です。talkto の文は全員に届きます",
     "「別のチャット」が加わりました。今つながっているのは", f"「{OWN}」「別のチャット」です。talkto の"),
    (None, f"[aigwセッション連携] このセッションは「{X}」という別のClaude Codeのセッションとつながりました。", "という別の"),
    (None, f"[🌳 仕事の木] 枝「{X}」(n12ab)の直しの依頼です。このチャットが当時\n「そのまま」", "枝「別の枝」(n12ab)の直しの依頼です。", "\n「そのまま」"),
    (f"⤴ 親「{X}」", f"[⤴ 親「{X}」(ルート)から — {FRAME}]\n依頼の枝 n12ab「{X}」の説明:\n何を「そのまま」",
     "\n依頼の枝 n12ab「別の枝」の説明:\n何を「そのまま」"),
    (f"🧭 担当「{X}」", f"[🧭 担当「{X}」から(あなただけに)] 依頼の枝 n12ab「{X}」の説明:\n何を", "から(あなただけに)] 依頼の枝 n12ab「別の枝」の説明:"),
    ("🐝 ためた報告", f"[📥 ためた報告 2件 — {FRAME}]\n\n── 1. 12/25 10:00 🐝 協力「{X}」\n一つ目「そのまま」\n\n"
                      f"── 2. 12/25 10:01\n[↩ 協力「{X}」の番] 済み — 二つ目", "一つ目「そのまま」", "済み — 二つ目"),
]
# neither changes: nothing of the owner's other chats in it
SAME = [
    {"type": "system", "text": "会話だけで開き直しました(☰ の「画面で開き直す」で戻せます)"},
    {"type": "user_message", "text": "「そのまま」と書いて", "from": "carol"},
    {"type": "user_message", "text": "[AI座 より] 「AskUserQuestion」のカードで", "from": "↩ AI座"},
    {"type": "user_message", "text": "頼み", "from": "⤴ 親(新着の箱)"},
    {"type": "agent_output", "text": "🔗「自分で書いた」をつなぎました"},
]


class ShareTitlesTest(test_share_read.ShareReadTest):
    def setUp(self):
        super().setUp()
        self.make(PEER, "shell", "container", label=X)
        self.make(BOTH, "shell", "container", label=BOTH_NAME, shared_read=[WHO])
        self.make(ME, "shell", "container", label=OWN, shared_read=[WHO])
        self.rows = [{"type": "system", "text": t} for t, *_ in SYSTEM]
        self.rows += [{"type": "user_message", "text": t, **({"from": f} if f else {})} for f, t, *_ in TALK]
        self.rows[-1]["report_batch"] = "rb-" + "0" * 24
        self.rows += [{"type": "talkto_sent", "text": "頼んだ文", "to_ids": [PEER, BOTH], "to_roles": ["peer", "child"]}] + SAME
        self.rows = [dict(e, seq=i + 1, ts=i + 1) for i, e in enumerate(self.rows)]
        # as they are kept: written before this was looked after
        (B.session_dir(ME) / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in self.rows))

    def page(self, viewer):
        status, body = self.call("GET", f"/sessions/{ME}/events/page?limit=500", viewer)
        self.assertEqual(status, 200, body)
        return body["events"]

    def gone(self, said):
        said = said if isinstance(said, str) else json.dumps(said, ensure_ascii=False)
        for bit in ("秘密の件", "続編", "甲"):
            self.assertNotIn(bit, said)

    def test_lines_kept_from_before_say_no_name(self):
        seen = self.page(WHO)
        self.assertEqual([e["seq"] for e in seen], [e["seq"] for e in self.rows])
        for e in seen:
            with self.subTest(e["seq"]):
                self.gone(e)
        left = [x[1:] for x in SYSTEM] + [x[2:] for x in TALK]
        for e, words in zip(seen, left):
            for w in words:
                with self.subTest(e["text"]):
                    self.assertIn(w, e["text"])
        self.assertEqual([e.get("from") for e in seen[len(SYSTEM):len(SYSTEM) + len(TALK)]],
                         ["⤴ 親「別のチャット」", "🐝 協力「別のチャット」", "⤵ 子「別のチャット」", "🔗 連携「別のチャット」",
                          "🔗 別のチャット", None, None, None, None, "⤴ 親「別のチャット」", "🧭 担当「別のチャット」", "🐝 ためた報告"])
        for e, kept in zip(seen[-len(SAME):], SAME):
            self.assertEqual({k: e.get(k) for k in kept}, kept)

    def test_a_receiver_shared_with_them_too_keeps_its_name(self):
        sent = next(e for e in self.page(WHO) if e["type"] == "talkto_sent")
        self.assertEqual((sent["to"], sent["to_roles"]), (["別のチャット", BOTH_NAME], ["peer", "child"]))
        self.assertNotIn("to_ids", sent)
        # one that needs the owner's window: the list hides its name, and so does this
        host = self.make("cccc000000000005", "host-shell", "host", label=X, shared_with=[WHO])
        ev = {"type": "talkto_sent", "text": "x", "to_ids": [host]}
        self.assertEqual(B.event_for_viewer(ME, ev, WHO)["to"], ["別のチャット"])

    def test_the_owner_sees_all_as_it_is_kept(self):
        seen = self.page(None)
        for e, kept in zip(seen, self.rows):
            self.assertEqual({k: e.get(k) for k in kept}, kept)
        self.assertEqual(next(e for e in seen if e["type"] == "talkto_sent")["to"], [X, BOTH_NAME])

    def test_search_goes_by_what_their_page_shows(self):
        with patch.object(B, "research_view", lambda *a, **k: None):
            for q in ("秘密の件", "甲"):
                self.assertEqual(B.search_events(q, WHO)["hits"], [])
                self.assertTrue(B.search_events(q)["hits"])         # the owner finds it as before
            hits = B.search_events("つなぎました", WHO)["hits"]
            self.assertTrue(hits)
            self.gone([h["snippet"] for h in hits])
            self.assertIn("秘密の件", json.dumps(B.search_events("つなぎました")["hits"], ensure_ascii=False))

    def test_a_long_line_made_for_it_takes_no_long_time(self):
        n = 40000
        heads = ["", "🔗", "🔗「", f"{B.TIE_NOTE_HEAD} ", "[🐝 協力「", "[↩ 協力「", "── 1. 12/25 10:00 🐝 協力「", "[AI座 引き取り] 「",
                 "[🌳 仕事の木] 枝「", "依頼の枝 n1「", "[", "📮 このチャットの AI が窓口に送りました — [要望・AI] ", "名前「", "「",
                 "AI座: 伝えられませんでした: "]
        bits = ["があなたの担当です。(", "があなたの担当です。`talkto --to ", "」(", "」", "「", "」「", "] ", "[", "(", "(仕事の木 ", "\n[🐝 協力「",
                "今つながっているのは", "」の番", "」から", "」(n1)の直しの依頼", "」の説明:", "依頼の枝 n1「", "伝えられませんでした: "]
        slow = []
        for h in heads:
            for bit in bits:
                text = h + bit * (n // len(bit))
                for ev in ({"type": "system", "text": text}, {"type": "user_message", "text": text, "from": "🐝 協力「a」"},
                           {"type": "user_message", "text": text, "report_batch": "rb"}):
                    t = time.process_time()
                    B.event_for_viewer(ME, ev, WHO)
                    if (took := time.process_time() - t) > 0.5:
                        slow.append((h, bit, ev["type"], round(took, 1)))
        self.assertEqual(slow, [])

    def test_download(self):
        def text(viewer):
            req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}/sessions/{ME}/download")
            if viewer:
                req.add_header("X-Aiza-On-Behalf-Of", viewer)
            with urllib.request.urlopen(req) as r:
                return r.read().decode()
        self.gone(text(WHO))
        self.assertIn("頼み「そのまま」", text(WHO))
        self.assertIn(X, text(None))

    def test_fork_from_a_share(self):
        with patch.object(B, "fork_shared_ok", lambda *a: True), \
                patch.object(B, "_fork_events", lambda *a: self.rows):
            got = B.fork_shared_export(ME, B.load_meta(ME), WHO)
        self.gone(got["events"])
        self.assertIn("頼み「そのまま」", json.dumps(got["events"], ensure_ascii=False))

    def test_rename_answer_alone_says_the_name_was_taken(self):
        sid = self.make("cccc000000000004", "shell", "container", shared_with=[WHO], label_asked="x")
        with patch.object(B, "rename_session", lambda s, l: dict(B.load_meta(s), label="論文 2", label_asked="論文")):
            body = self.call("POST", f"/sessions/{sid}/rename", WHO, {"label": "論文"})[1]
        self.assertEqual((body["label"], body["label_asked"]), ("論文 2", "論文"))
        rows = self.call("GET", "/sessions", WHO)[1]["sessions"]
        self.assertNotIn("label_asked", next(r for r in rows if r["id"] == sid))


# only this file's own tests, not the ones of the class its fixture is from
for _n in [n for n in dir(test_share_read.ShareReadTest) if n.startswith("test_")]:
    setattr(ShareTitlesTest, _n, None)
del _n


if __name__ == "__main__":
    unittest.main()
