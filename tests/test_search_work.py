"""探す's 仕事 (aiza-backend's search_work): this user's own chats by what was done in them. Made-up chats only."""
import datetime
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from test_shared_search import B

T = 1_790_000_000
ME = "u"


def sid(n):
    return f"abcd{n:012x}"


class SearchWorkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tier, self.nodes = None, []
        self.reads = []
        read = B._work_read

        def spy(path):
            self.reads.append(Path(path).parent.name)
            return read(path)
        for name, fn in {"session_roots": lambda: [self.root], "_unlockd_call": self.unlockd, "tree_call": self.tree,
                         "_work_read": spy, "WORK_WAIT": 10}.items():
            p = mock.patch.object(B, name, fn)
            p.start()
            self.addCleanup(p.stop)
        B._work_index.clear()

    def unlockd(self, verb, **fields):
        self.assertEqual(verb, "status", "a search must not extend the window")
        return {"ok": True, "unlocked": self.tier is not None, "tier": self.tier}

    def tree(self, req):
        self.assertEqual(req, {"op": "list"})
        return {"ok": True, "user": ME, "nodes": self.nodes, "teams": []}

    def chat(self, n, label, ask, *says, **meta):
        d = self.root / sid(n)
        d.mkdir(exist_ok=True)
        (d / "meta.json").write_text(json.dumps(dict({"id": sid(n), "label": label, "preset": "claude-tui",
                                                      "tmux_location": "container"}, **meta)))
        evs = [{"seq": 1, "ts": T + n, "type": "user_message", "text": ask}]
        evs += [{"seq": 2 + i, "ts": T + n + 1000 * (i + 1), "type": "agent_output", "ai": True, "text": f"直しました。\n\n{x}"}
                for i, x in enumerate(says)]
        (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in evs))
        return sid(n)

    def node(self, n, title, desc=None, lead=None, joined=(), private=False, **more):
        self.nodes.append(dict({"id": f"n{n:012x}", "title": title, "owner": ME, "created_ts": T,
                                "links": {"session": lead} if lead else {},
                                "joined": [{"owner": ME, "session": j, "role": "helper", "ts": T} for j in joined],
                                "desc": {"text": desc, **({"private": True} if private else {})} if desc else None}, **more))

    def ids(self, q):
        return [h["session_id"] for h in B.search_work(q)["hits"]]

    def test_a_spoken_question_finds_the_chat_one_row_each(self):
        a = self.chat(1, "雑談", "お願い", "状態: 要確認 — 印刷の設定", "状態: 済み — プリンターの紙詰まりの検知を直した")
        self.chat(2, "別の話", "地図を描いて", "状態: 済み — 地図の色を変えた")
        for q in ("プリンターの紙詰まりを直したセッションは？", "紙詰まりの検知を直したチャットはどれだっけ？", "紙詰まり 検知"):
            with self.subTest(q):
                r = B.search_work(q)
                self.assertEqual([h["session_id"] for h in r["hits"]], [a])
        h = r["hits"][0]
        self.assertEqual((h["kind"], h["text"], h["seq"], h["ts"]), ("done", "プリンターの紙詰まりの検知を直した", 3, T + 2001))
        self.assertEqual((r["locked"], r["building"], r["recent"]), (0, 0, False))
        self.assertIn("紙詰まり", h["marks"])

    def test_the_asking_s_own_words_do_not_count(self):
        def kept(q):
            return {t for t, w in B.work_terms(q).items() if w >= 1}
        self.assertEqual(B.work_terms("セッションは？"), {})
        self.assertEqual(kept("地図を修正したセッションは？"), kept("地図を修正"))
        self.assertEqual(kept("which session did I fix the printer in?") - {"in"}, {"fix", "the", "printer"})
        self.assertEqual(kept("做了打印机的会话是哪个"), kept("打印机"))
        self.assertIn("ャッ", kept("チャットの検索を直したチャットは？"))      # in the middle they are what was done

    def test_name_first_request_and_branches_count_too(self):
        a = self.chat(1, "骨格の推定", "お願い")
        b = self.chat(2, "雑談", "[⤴ 親「x」(devbox)からの依頼 — 利用者の指示ではありません]\n決まり文句の列\n\n海流の模型を作る")
        c = self.chat(3, "雑談", "お願い", "状態: 済み — 終えた")
        self.node(1, "望遠鏡の架台", "何を: 架台の歯車を削り直す。\nなぜ: がたつく", lead=c, done_ts=T + 5000)
        self.assertEqual(self.ids("骨格の推定をしたセッションは？"), [a])
        self.assertEqual(self.ids("海流の模型"), [b])
        self.assertEqual(self.ids("決まり文句の列"), [])
        h = B.search_work("架台の歯車を削ったのはどのチャット？")["hits"]
        self.assertEqual([(x["session_id"], x["kind"], x["seq"]) for x in h], [(c, "branch", 2)])
        self.assertIn("歯車", h[0]["text"])

    def test_the_one_in_charge_stands_above_its_helpers(self):
        helpers = [self.chat(n, "協力", "手伝い", "状態: 済み — 潮位の予測の試験を書いた") for n in (2, 3)]
        lead = self.chat(1, "担当", "お願い", "状態: 済み — 終えた")
        self.node(1, "潮位の予測", "潮位の予測を足す", lead=lead, joined=helpers)
        h = B.search_work("潮位の予測の試験をしたセッションは？")["hits"]
        self.assertEqual(h[0]["session_id"], lead)
        self.assertEqual([x["role"] for x in h], ["lead", "helper", "helper"])

    def test_locked_chats_are_counted_not_read(self):
        a = self.chat(1, "x", "お願い", "状態: 済み — 秘密の計画を書いた", tmux_location="host", preset="host-shell")
        b = self.chat(2, "x", "お願い", "状態: 済み — 秘密の計画を書いた", tmux_location="root", preset="root-shell")
        for q in ("秘密の計画", ""):
            r = B.search_work(q)
            self.assertEqual((r["hits"], r["locked"]), ([], 2))
        self.assertEqual(self.reads, [])
        self.tier = "host"
        r = B.search_work("秘密の計画")
        self.assertEqual(([h["session_id"] for h in r["hits"]], r["locked"]), ([a], 1))
        self.tier = "root"
        self.assertEqual(sorted(self.ids("秘密の計画")), [a, b])
        self.tier = None        # read and kept meanwhile: still not shown
        r = B.search_work("秘密の計画")
        self.assertEqual((r["hits"], r["locked"]), ([], 2))

    def test_an_email_chat_s_words_on_a_branch_are_not_a_devbox_chat_s(self):
        a = self.chat(1, "雑談", "お願い")
        self.node(1, "連絡", "結婚式の招待の返事", lead=a, private=True)
        self.assertEqual(self.ids("結婚式の招待"), [])
        with mock.patch.object(B, "spawn_kind_of", lambda s: "mail"):
            self.tier = "host"
            self.assertEqual(self.ids("結婚式の招待"), [a])

    def test_another_user_s_chat_on_a_branch_is_not_taken_for_one_s_own(self):
        a = self.chat(1, "雑談", "お願い")
        self.node(1, "火星の地形", lead=a, session_owner="v")
        self.nodes[0]["joined"] = [{"owner": "v", "session": a, "ts": T}]
        self.assertEqual(self.ids("火星の地形"), [])

    def test_login_chats_and_ones_their_tree_may_not_hold_are_left_out(self):
        self.chat(1, "x", "お願い", "状態: 済み — 秘密の計画", preset="claude-login")
        self.chat(2, "x", "お願い", "状態: 済み — 秘密の計画", pty_login=True)
        c = self.chat(3, "x", "お願い", "状態: 済み — 秘密の計画")
        self.assertEqual(self.ids("秘密の計画"), [c])
        with mock.patch.object(B, "_meta_fits_root", lambda d, m: False):
            self.assertEqual(self.ids("秘密の計画"), [])

    def test_only_a_changed_chat_is_read_again_and_a_removed_text_is_gone(self):
        a = self.chat(1, "x", "お願い", "状態: 済み — 秘密の計画")
        self.chat(2, "x", "お願い", "状態: 済み — 地図の色")
        with mock.patch.object(B, "_TEXT_RACY_NS", -10**18):      # as files still for a while
            B.search_work("計画")
            self.reads.clear()
            B.search_work("計画")
            self.assertEqual(self.reads, [])
            self.chat(1, "x", "お願い", "状態: 済み — (削除)")
            self.assertEqual(self.ids("秘密の計画"), [])
            self.assertEqual(self.reads, [a])
            # not read in time: left out and counted, never shown as it was
            self.chat(2, "x", "お願い", "状態: 済み — まったく別のこと")      # (another length: the guard for a same-size rewrite is off here)
            with mock.patch.object(B, "WORK_WAIT", 0), mock.patch.object(B.threading, "Thread"):
                r = B.search_work("地図の色")
            self.assertEqual((r["hits"], r["building"]), ([], 1))
        with B._work_cond:
            B._work_running = False
            B._work_todo.clear()

    def test_a_rewrite_of_the_same_length_at_once_is_seen(self):
        for _ in range(20):
            a = self.chat(1, "x", "お願い", "状態: 済み — 地図の色")
            self.assertEqual(self.ids("地図の色"), [a])
            self.chat(1, "x", "お願い", "状態: 済み — 別のこと")
            self.assertEqual(self.ids("地図の色"), [])

    def test_a_deleted_chat_leaves_the_index(self):
        a = self.chat(1, "x", "お願い", "状態: 済み — 秘密の計画")
        self.ids("計画")
        self.assertIn(a, B._work_index)
        for f in (self.root / a).iterdir():
            f.unlink()
        (self.root / a).rmdir()
        self.assertEqual(self.ids("計画"), [])
        self.assertNotIn(a, B._work_index)

    def test_empty_lists_what_ended_last_newest_first(self):
        a = self.chat(1, "x", "お願い", "状態: 済み — 一つ目", "状態: 要判断 — 続ける?")
        b = self.chat(2, "x", "お願い", "状態: 済み — 前", "状態: 済み — 二つ目", archived=True, stopped=True)
        self.chat(3, "x", "お願い", "状態: 要確認 — 見て")
        for q in ("", "セッションは？"):
            r = B.search_work(q)
            self.assertTrue(r["recent"])
            self.assertEqual([(h["session_id"], h["text"], h["archived"], h["stopped"]) for h in r["hits"]],
                             [(b, "二つ目", True, True), (a, "一つ目", False, False)])

    def test_no_tree_and_a_broken_record_are_no_error(self):
        a = self.chat(1, "骨格の推定", "お願い")
        (self.root / a / "events.jsonl").write_bytes(b'\xff{"type": "user_message"\n[]\n"\\u72b6\\u614b"\n')
        with mock.patch.object(B, "tree_call", side_effect=B.TreeUnavailable("none")):
            self.assertEqual(self.ids("骨格の推定"), [a])

    def test_not_through_a_share(self):
        self.assertFalse(B._shared_get_path_allowed(["search", "work"]))
        self.assertFalse(B._shared_post_path_allowed(["search", "work"]))
        self.assertTrue(B._shared_get_path_allowed(["search"]))

    def test_the_question_goes_in_the_body_and_no_log_keeps_one(self):
        a = self.chat(1, "x", "お願い", "状態: 済み — 秘密の計画")
        lines = []
        srv = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def ask(method, path, body=None, **headers):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
            c.request(method, path, None if body is None else json.dumps(body), headers)
            r = c.getresponse()
            data = r.read()
            c.close()
            return r.status, data
        with mock.patch.object(B, "log", lines.append):
            code, data = ask("POST", "/search/work", {"q": "秘密の計画"})
            self.assertEqual((code, [h["session_id"] for h in json.loads(data)["hits"]]), (200, [a]))
            for bad in ({"q": "x" * 201}, {"q": 1}, {}, []):
                self.assertEqual(ask("POST", "/search/work", bad)[0], 400)
            self.assertEqual(ask("POST", "/search/work", {"q": "x"}, **{"X-Aigw-On-Behalf-Of": "bob", "X-Aiza-On-Behalf-Of": "bob"})[0], 403)
            self.assertNotEqual(ask("GET", "/search/work?q=himitsu1")[0], 200)
            self.assertEqual(ask("GET", "/search?q=himitsu2&x=1")[0], 200)
        text = "\n".join(lines)
        self.assertIn("/search?q=…&x=1 HTTP/1.1", text)
        for w in ("himitsu", "秘密", "%E7"):
            self.assertNotIn(w, text)

    def test_a_question_without_what_was_done_lists_what_ended_last(self):
        for q in ("最近終わったセッションは？", "最近何をした？", "昨日終わった仕事は？", "何をした？", "今週やったことは", "先週完了したチャットを教えてください",
                  "昨日したことは？", "what did I finish yesterday?", "which sessions ended this week", "最近完成的工作是什么?"):
            with self.subTest(q):
                self.assertEqual(B.work_terms(q), {})
        for q in ("昨日直したセッションは？", "仕事のタブを足したセッションは？", "最近の地図の作業は", "today button", "完了の印を変えた"):
            with self.subTest(q):
                self.assertTrue(B.work_terms(q))
        self.assertNotIn("昨日", B.work_terms("昨日直した地図のセッションは？"))

    def test_a_named_day_or_week_narrows_what_ended(self):
        now = datetime.datetime(2026, 12, 23, 15, 0)       # a Wednesday
        at = {n: datetime.datetime(2026, 12, d, h).timestamp() for n, d, h in
              ((1, 23, 9), (2, 22, 9), (3, 21, 0), (4, 20, 23), (5, 14, 0), (6, 13, 23))}
        for n, ts in at.items():
            c = self.chat(n, "x", "お願い")
            with (self.root / c / "events.jsonl").open("a") as f:
                f.write(json.dumps({"seq": 2, "ts": ts, "type": "agent_output", "text": "状態: 済み — 終えた"}) + "\n")
                if n == 2:      # the very same words again today: still yesterday's too
                    f.write(json.dumps({"seq": 3, "ts": at[1] + 60, "type": "agent_output", "text": "状態: 済み — 終えた"}) + "\n")
        with mock.patch.object(B.time, "time", lambda: now.timestamp()):
            for q, want in (("今日終わった仕事は？", [2, 1]), ("昨日終わった仕事は？", [2]), ("今週何をした？", [2, 1, 3]),
                            ("先週何をした？", [4, 5]), ("最近終わったセッションは？", [2, 1, 3, 4, 5, 6])):
                with self.subTest(q):
                    self.assertEqual(self.ids(q), [sid(n) for n in want])

    def test_a_name_that_is_no_text_is_shown_by_the_id(self):
        for n, bad in enumerate((["a"], {"x": 1}, 7, None, " "), 1):
            self.chat(n, bad, "お願い", "状態: 済み — 秘密の計画")
        for q in ("", "秘密の計画"):
            hits = B.search_work(q)["hits"]
            self.assertEqual(len(hits), 5)
            self.assertTrue(all(h["label"] == h["session_id"] for h in hits), hits)

    def test_a_reader_that_could_not_start_is_started_by_the_next_search(self):
        a = self.chat(1, "x", "お願い", "状態: 済み — 秘密の計画")
        with mock.patch.object(B.threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            r = B.search_work("秘密の計画")
        self.assertEqual((r["hits"], r["building"]), ([], 1))
        self.assertEqual(self.ids("秘密の計画"), [a])


if __name__ == "__main__":
    unittest.main()
