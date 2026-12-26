"""木を仕組みで育てる、通しの場面 (2026-12-06, the user). Scripted sessions -- no real conversation -- go through G1〜G6 and F1〜F6
on a real store (aiza-tree-store in a temp dir) and the backend's own functions; the small model is a stub
that answers as the script says. Each scene writes the tree it expects (parents, titles, states, balls,
links, continues) and compares it with the one made.

The same scenes' words are judged by the real model in tools/tree_grow_eval.py (by hand, not here).

    python3 -m unittest test_tree_scenarios -v
"""
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B
from test_tree_store import load as load_store

L, H, A, D, N, M, S, R, X = ("aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa03", "aaaaaaaaaa04", "aaaaaaaaaa05",
                             "aaaaaaaaaa06", "aaaaaaaaaa07", "aaaaaaaaaa08", "aaaaaaaaaa09")
KINDS = {"devbox": {"tmux_location": "container", "preset": "claude-tui"},
         "root": {"tmux_location": "root", "preset": "claude-tui"},
         "host": {"tmux_location": "host", "preset": "claude-tui"},
         "ssh": {"tmux_location": "ssh:pc1", "preset": "claude-tui"},
         "mail": {"preset": "mail-tui"}}


class _Now(threading.Thread):
    """Threads run at once (the backend's tree calls go in threads)."""
    def start(self):
        self.run()


class World:
    def __init__(self, case):
        self.tmp = tempfile.TemporaryDirectory()
        case.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        (d / "tree").mkdir()
        self.S = load_store(str(d / "tree"))
        self.S.in_lab = lambda u: True
        self.S.notify_members = lambda *a: None
        self.me = B.getpass.getuser()
        self.events, self.sent, self.notes, self.handoffs = {}, [], [], []
        self.script = []           # what the model says next: (verdict, parent title or None, title)
        self.asked = []            # (text, host) the model was given
        self.now = B.time.time()
        sock = d / "sock"
        sock.write_text("")
        (d / "s").mkdir()

        def tree(req):
            # the via as the store's socket takes it (title_via, 2026-12-10)
            self.S._via.v = getattr(B._TREE_VIA, "v", None) or "auto"
            return json.loads(json.dumps(self.S.handle(self.me, json.loads(json.dumps(req)))))

        def claude(system, text, schema, model=None, timeout=None, host=False):
            self.asked.append((text, host))
            return self.answer(text)

        def mail_judge(prompt):
            self.asked.append((prompt, "box"))
            a = self.answer(prompt)
            return (a or {}).get("verdict")

        def send(sid, text, submit=True, from_user=None, on_sent=None, **kw):
            self.sent.append((sid, text))
            if on_sent:
                on_sent()
            return True
        patches = {"tree_call": tree, "_issue_claude": claude, "_tree_grow_mail_judge": mail_judge,
                   "TREE_SOCK": str(sock), "STATE_DIR": d, "LINKS_PATH": d / "links.json",
                   "session_dir": lambda sid, *a, **k: d / "s" / sid,
                   "append_event": lambda sid, e: self.events.setdefault(sid, []).append(e) or e,
                   "events_page": lambda sid, before=None, limit=50: (list(self.events.get(sid, [])), False),
                   "send_message_waking": send, "_load_handoffs": lambda: [dict(h) for h in self.handoffs],
                   "_save_handoffs": lambda items: self.handoffs.__setitem__(slice(None), items),
                   "tree_closed_note": lambda sid, m, r, looked=False: self.notes.append((sid, r.get("closed"))),
                   "_push_seen": lambda sid: None, "spawn_parent_of": lambda sid: None,
                   "_meta_fits_root": lambda sdir, meta: True,     # every kind's directory in one temp dir
                   "_tree_grow_seen": {}, "_tree_grow_last": {}, "_team_cache": {"ts": 0.0, "teams": []},
                   "MAILBOX": {"container_name": "mail", "dir": "/x/mailbox"}, "MAIL_PRESETS": {"mail-tui"},
                   "MAIL_TREE_PRESETS": {"mail-tui", "mail-shell"}}
        for k, v in patches.items():
            p = mock.patch.object(B, k, v)
            p.start()
            case.addCleanup(p.stop)
        p = mock.patch.object(B.threading, "Thread", _Now)
        p.start()
        case.addCleanup(p.stop)

    # --- sessions ---
    def session(self, sid, label, kind="devbox", **extra):
        p = Path(self.tmp.name) / "s" / sid
        p.mkdir(exist_ok=True)
        (p / "meta.json").write_text(json.dumps(dict({"id": sid, "label": label}, **KINDS[kind], **extra)))
        return sid

    def archive(self, sid):
        p = Path(self.tmp.name) / "s" / sid / "meta.json"
        m = json.loads(p.read_text())
        m["archived"] = True
        p.write_text(json.dumps(m))
        B.tree_release({sid})

    # --- the model's script ---
    def answer(self, text):
        if not self.script:
            return None
        verdict, parent, title = self.script.pop(0)
        if verdict == "back":
            assert "back" in B.TREE_GROW_SYSTEM
        k = None
        if parent is not None:
            m = re.search(r"## 親の候補\n(.*?)(\n\n|$)", text, re.S)
            for line in (m.group(1).splitlines() if m else []):
                i, t = line.split(". ", 1)
                if re.sub(r"〔[^〕]*〕$", "", t) == parent:
                    k = int(i)
        return {"verdict": verdict, "parent": k, "title": title}

    # --- what happens ---
    def say(self, sid, text, verdict=None, parent=None, title=None, later=61):
        """The user types `text` in the page's box to `sid`; the model (if asked) says `verdict`."""
        self.now += later
        self.events.setdefault(sid, []).append({"type": "user_message", "text": text})
        if verdict is not None:
            self.script.append((verdict, parent, title))
        n = len(self.asked)
        got = B.tree_grow(sid, text, self.now)
        self.script.clear()
        self.status(sid, "working", "")
        return got, len(self.asked) > n

    def status(self, sid, state, text="", need=None):
        """The session's AI ends (or starts) a turn with this state line."""
        task = {"state": state, "text": text, "ts": self.now, **({"need": need} if need else {})}
        B.save_task(sid, task)

    def link(self, sid, nid):
        return B._tree_from_session(sid, {"cmd": "link", "id": nid})

    def split(self, sid, title, **kw):
        st, msg = B._tree_from_session(sid, dict({"cmd": "split", "desc": "試しの説明", "title": title}, **kw))
        assert st == "ok", msg
        return re.search(re.escape(f"「{title}」") + r"\((n[0-9a-f]{12})\)", msg).group(1)      # (alike titles may follow)

    def talk(self, sid, to_label, text, node=None, **kw):
        t = B.TalktoText(text)
        for k, v in kw.items():
            setattr(t, k, v)
        t.to, t.all, t.node = to_label, False, node
        B._team_cache["ts"] = 0.0
        return B._relay_to_partner(sid, t)

    # --- the tree ---
    def nodes(self):
        return {n["id"]: n for n in B.tree_list()["nodes"]}

    def by_title(self, title):
        hits = [n for n in self.nodes().values() if n.get("title") == title]
        assert len(hits) == 1, (title, [n.get("title") for n in self.nodes().values()])
        return hits[0]

    def shape(self, root_title):
        """{path: (state, ball kind, holder, plan, source, continues title, later, planned)} under a root."""
        nodes = self.nodes()
        root = self.by_title(root_title)
        out = {}

        def walk(n, path):
            links = n.get("links") or {}
            cont = nodes.get(n.get("continues"), {}).get("title")
            out[path] = (n.get("state"), (n.get("ball") or {}).get("kind"), links.get("session"), links.get("plan"),
                         links.get("source"), cont, bool(n.get("later")), bool(n.get("planned")))
            for c in sorted((x for x in nodes.values() if x.get("parent") == n["id"]), key=lambda x: x.get("created_ts") or 0):
                walk(c, path + "/" + c["title"])
        walk(root, root_title)
        return out


def row(state="open", ball=None, holder=None, plan=None, source=None, cont=None, later=False, planned=False):
    return (state, ball, holder, plan, source, cont, later, planned)


class TreeScenarioTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.w = World(self)

    def test_a_lead_hands_on_and_closes(self):
        """(a) the 担当 goes from topic to topic -- the words alone make nothing; it splits and links itself --, asks
        a 協力 on the branch it is on and an auditor on another; both report; the 担当 closes."""
        w = self.w
        w.session(L, "担当", "root")
        w.session(H, "協力", "root")
        w.session(A, "監査役", "devbox")
        root = w.S.handle(w.me, {"op": "add", "title": "AI座"})["node"]["id"]
        top = w.S.handle(w.me, {"op": "add", "parent": root, "title": "AI座の開発"})["node"]["id"]
        w.link(L, top)
        w.S.handle(w.me, {"op": "help", "id": top, "session": H})
        B.create_link(L, A, forever=True)
        before = w.shape("AI座")
        self.assertEqual(w.say(L, "それと上のバーが溢れるのも直して", "new", "AI座の開発", "上のバーの溢れ"), (None, False))
        self.assertEqual(w.shape("AI座"), before)
        bar = w.split(L, "上のバーの溢れ")
        w.link(L, bar)
        # the branch it is on goes to the 協力 and to the auditor: both join, the 担当 stays
        self.assertEqual(w.talk(L, "協力", "", node=bar)[0], "delivered")
        self.assertEqual(w.talk(L, "監査役", "見てください", node=bar, review=True)[0], "delivered")
        w.status(L, "snooze", "協力と監査待ち")
        self.assertEqual([(e["session"], e["role"]) for e in w.nodes()[bar]["joined"]], [(H, "helper"), (A, "review")])
        w.status(H, "done", "色を変えました")
        n = w.nodes()[bar]
        self.assertEqual((n["state"], n["ball"]["kind"], n["links"]["session"]), ("open", "sleep", L))      # one still works
        w.status(A, "done", "監査の結果: 可")
        n = w.nodes()[bar]
        self.assertEqual((n["state"], n["ball"]["kind"], n["ball"]["wait"]), ("open", "ai", "lead"))         # all done: the 担当's turn
        w.status(L, "working", "確かめている")
        self.assertEqual(B._tree_from_session(L, {"cmd": "done"})[0], "ok")
        # (nothing else open under them: the parents settle with it, as ever)
        self.assertEqual(w.shape("AI座"), {"AI座": row(state="done"), "AI座/AI座の開発": row(state="done"),
                                          "AI座/AI座の開発/上のバーの溢れ": row(state="done", ball="ai", holder=L)})

    def test_b_more_of_the_same_after_done_reopens_whenever(self):
        """(b) F3, 決まり 7: done, then the same work: one branch, opened again -- days later too."""
        w = self.w
        w.session(D, "ペン", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "画面"})["node"]["id"]
        pen = w.S.handle(w.me, {"op": "add", "parent": top, "title": "ペンの印"})["node"]["id"]
        w.link(D, pen)
        for i in range(4):
            w.status(D, "done", "ペンの印を直した")
            self.assertEqual(w.nodes()[pen]["state"], "done")
            self.assertEqual(w.say(D, f"ペンの印をもう少し大きく({i})", "same", None, "ペンの印", later=61 if i < 3 else 9 * 86400)[0],
                             "reopened")
        self.assertEqual(w.shape("画面"), {"画面": row(), "画面/ペンの印": row(ball="ai", holder=D)})
        w.status(D, "done", "ペンの印を直した")
        self.assertEqual(w.say(D, "別の話: 印刷も", "new", None, "印刷")[0], "kept")        # other work: its AI is told
        self.assertEqual(w.notes[-1], (D, pen))
        self.assertEqual(sorted(w.shape("画面")), ["画面", "画面/ペンの印"])

    def test_c_answers_twice_sent_and_garbled_words_grow_nothing(self):
        """(c) F5: 確認しました・良いです・the same text twice are not judged; garbled voice is unsure."""
        w = self.w
        w.session(D, "作業", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "実験"})["node"]["id"]
        w.link(D, top)
        w.status(D, "done", "実験した")
        before = w.shape("実験")
        for t in ("確認しました", "良いです。", "はい", "OK"):
            self.assertEqual(w.say(D, t, "new", None, "x"), (None, False), t)
        self.assertEqual(w.say(D, "えーとあのそのグラフのえー", "unsure")[0], "kept")
        self.assertEqual(w.say(D, "えーとあのそのグラフのえー", "same"), (None, False))   # twice
        self.assertEqual(w.shape("実験"), before)

    def test_d_a_first_request_makes_no_tree(self):
        """(d) 決まり 2."""
        w = self.w
        w.session(N, "新しい", "devbox")
        self.assertEqual(w.say(N, "ロボットの歩行を調べて", "new", None, "ロボットの歩行"), (None, False))
        self.assertEqual(w.nodes(), {})

    def test_a_split_title_is_the_sessions_own(self):
        """title_via (2026-12-10): `aiza-tree split "題"`'s title is that session's own words; the small
        model's branch is aiza's (auto)."""
        w = self.w
        w.session(D, "計画", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "卒論"})["node"]["id"]
        w.link(D, top)
        st, msg = B.tree_from_session(D, {"cmd": "split", "desc": "試しの説明", "title": "章1"})
        self.assertEqual(st, "ok", msg)
        kid = re.findall(r"\((n[0-9a-f]{12})\)", msg)[-1]
        self.assertEqual(w.S.load()[kid]["title_via"], f"session:{D}")

    def test_e_ten_plans_two_taken_the_rest_fold(self):
        """(e) G1, G4: split's children are the session's 予定; linked ones its branches; the rest fold
        once the session is done (or 14 days)."""
        w = self.w
        w.session(D, "計画", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "卒論"})["node"]["id"]
        w.link(D, top)
        kids = [w.split(D, f"章{i}") for i in range(10)]
        w.link(D, kids[0])
        w.link(D, kids[1])
        shape = w.shape("卒論")
        self.assertEqual(shape["卒論/章1"], row(holder=D, ball="ai"))
        self.assertEqual(shape["卒論/章5"], row(plan=D, planned=True))           # a plan of a working session
        self.assertEqual(shape["卒論/章0"][:3], ("open", "ai", D))                # left for 章1 (置き去り, its ball kept)
        self.assertTrue(w.nodes()[kids[0]].get("left"))
        w.status(D, "done", "章1を書いた")                                       # the session is done
        shape = w.shape("卒論")
        self.assertEqual(sorted(k for k, v in shape.items() if v[6]),
                         sorted(f"卒論/章{i}" for i in [0] + list(range(2, 10))))  # the plans and the one left fold
        self.assertEqual(shape["卒論/章1"][0], "done")

    def test_f_a_meeting_put_together_from_past_work(self):
        """(f) G5: --source / --done / --plan."""
        w = self.w
        w.session(D, "準備", "devbox")
        w.session(X, "前の実験", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "12月の発表"})["node"]["id"]
        w.split(D, "装置を作った", under=top, source=X, done=True)
        w.split(D, "測った", under=top, source=X, done=True)
        w.split(D, "次の実験", under=top, plan=True)
        self.assertEqual(w.shape("12月の発表"), {
            "12月の発表": row(),
            "12月の発表/装置を作った": row(state="done", source=X),
            "12月の発表/測った": row(state="done", source=X),
            "12月の発表/次の実験": row(later=True)})
        self.assertIsNone(w.nodes()[top].get("ball"))                           # the source session was not moved

    def test_g_a_session_archived_lets_its_branches_go(self):
        """(g)"""
        w = self.w
        w.session(D, "片付け", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "研究"})["node"]["id"]
        kid = w.S.handle(w.me, {"op": "add", "parent": top, "title": "解析"})["node"]["id"]
        w.link(D, kid)
        w.status(D, "working", "解析中")
        w.archive(D)
        self.assertEqual(w.shape("研究"), {"研究": row(), "研究/解析": row(later=True)})

    def test_h_every_kind(self):
        """(h) the Email box (in the box, one word, the fixed title, no other titles), ssh (the devbox's),
        root and the host (the host's Claude)."""
        w = self.w
        top = w.S.handle(w.me, {"op": "add", "title": "仕事"})["node"]["id"]
        sub = w.S.handle(w.me, {"op": "add", "parent": top, "title": "メールの返事"})["node"]["id"]
        for sid, kind in ((M, "mail"), (S, "ssh"), (R, "root"), (X, "host")):
            w.session(sid, kind, kind)
            nid = w.S.handle(w.me, {"op": "add", "parent": sub, "title": f"{kind}の枝"})["node"]["id"]
            w.link(sid, nid)
            if kind != "mail":
                w.status(sid, "done", "済んだ")
            self.assertEqual(w.say(sid, f"{kind} で別の仕事を始める", "new", None, f"{kind}の新しい仕事")[0],
                             "branch" if kind == "mail" else "kept", kind)
        self.assertEqual([h for _, h in w.asked], ["box", False, True, True])
        self.assertNotIn("親の候補", w.asked[0][0])                              # nothing else goes into the box
        shape = w.shape("仕事")
        self.assertEqual(shape["仕事/メールの返事/新着の仕事"], row(ball="ai", holder=M))       # the box: its own way (決まり 1)
        self.assertEqual(sorted(shape), sorted(["仕事", "仕事/メールの返事", "仕事/メールの返事/新着の仕事"]
                                               + [f"仕事/メールの返事/{k}の枝" for k in ("mail", "ssh", "root", "host")]))
        # the Email box's branches are no candidates for the others (漏洩対策 12-06)
        self.assertNotIn("mailの枝", w.asked[1][0])

    def test_i_checked_closes_and_the_same_work_next_opens_it(self):
        """(i) ✓ 確認した: done without waking; the next words on the same work open it again."""
        w = self.w
        w.session(D, "確認", "devbox")
        top = w.S.handle(w.me, {"op": "add", "title": "装置"})["node"]["id"]
        kid = w.S.handle(w.me, {"op": "add", "parent": top, "title": "配線図"})["node"]["id"]
        w.link(D, kid)
        w.status(D, "you", "配線図を見てください", need="check")
        B.task_checked(D)
        self.assertEqual(w.shape("装置")["装置/配線図"][:2], ("done", "done"))
        self.assertEqual(w.sent, [])                                            # not woken
        self.assertEqual(w.say(D, "配線図のここを直して", "same", None, "配線図")[0], "reopened")
        self.assertEqual(w.shape("装置")["装置/配線図"], row(ball="ai", holder=D))


if __name__ == "__main__":
    unittest.main()
