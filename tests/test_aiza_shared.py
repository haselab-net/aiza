"""aiza-shared (2026-12-04, the user): in the Email box, only when the user
asks, read the sessions others share with them -- list them, read one log.
Only from an Email session (its talkto file), through the gateway's peer
socket, which asks the owner's backend on the user's behalf and logs each read
by ids. Never one's own, never another person's Email session.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

ROOT = Path(__file__).resolve().parent.parent


class BackendSharedTest(unittest.TestCase):
    def setUp(self):
        self.metas = {"aaaaaaaaaa00": {"id": "aaaaaaaaaa00", "preset": "mail-tui"},
                      "aaaaaaaaaa09": {"id": "aaaaaaaaaa09", "preset": "claude-tui"}}
        self.calls = []
        self.rows = [{"owner": "bob", "id": "bbbbbbbbbb01", "label": "解析の打合せ", "mode": "read", "shared_at": 1796360000.0},
                     {"owner": "carol", "id": "cccccccccc01", "label": "共同", "mode": "write", "shared_at": None}]
        self.events = [{"type": "user_message", "text": "図を直して", "ts": 1796370000.0},
                       {"type": "agent_output", "text": "直しました", "ts": 1796370100.0}]
        self.saved = {k: getattr(B, k) for k in ("load_meta", "_peer_call", "MAIL_TREE_PRESETS", "_gate_path", "append_event",
                                                 "_ask_store_put", "set_task", "_task_push_later", "_out_tell",
                                                 "SESSIONS_DIR", "HOST_SESSIONS_DIR", "MAIL_SESSIONS_DIR", "session_dir")}
        B.load_meta = lambda sid: self.metas.get(sid)
        B.MAIL_TREE_PRESETS = {"mail-tui", "mail-shell"}
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        B._gate_path = lambda sid: root / f"{sid}.gate.json"
        for name, place in (("SESSIONS_DIR", "devbox"), ("HOST_SESSIONS_DIR", "host"), ("MAIL_SESSIONS_DIR", "mail")):
            setattr(B, name, root / place)
        for place, sid in (("mail", "aaaaaaaaaa00"), ("devbox", "aaaaaaaaaa09"), ("host", "aaaaaaaaaa08")):
            (root / place / sid).mkdir(parents=True)
        B.session_dir = lambda sid: next((root / p / sid for p in ("host", "mail") if (root / p / sid).is_dir()), root / "devbox" / sid)
        self.cards, self.told = [], []
        B.append_event = lambda sid, ev: (self.cards.append(ev), ev)[1]
        B._ask_store_put = lambda *a, **k: None
        B.set_task = lambda *a, **k: None
        B._task_push_later = lambda *a, **k: None
        B._out_tell = lambda sid, text: self.told.append(text)

        def peer(req, timeout=30):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "sessions": [dict({"locked_kind": None}, **r) for r in self.rows]}
            if req["op"] == "shared_list":
                return {"ok": True, "sessions": self.rows}
            if req["op"] == "shared_read":
                return {"ok": True, "events": self.events}
            raise AssertionError(req)
        B._peer_call = peer

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        with B._ask_lock:
            B._ask_open.pop("aaaaaaaaaa00", None)
        self.tmp.cleanup()

    def allow(self, key):
        """The user allows the card for key on the page (out_answer, as the card's answer does)."""
        v = B._gate_load("aaaaaaaaaa00")
        oid = next(o for o, r in v["outs"].items() if r.get("kind") == "shared" and r.get("hash") == key and not r.get("answer"))
        self.assertEqual(B.out_answer("aaaaaaaaaa00", oid, True), "許可")

    def test_each_read_waits_for_the_users_card(self):
        status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})
        self.assertEqual(status, "error")
        self.assertIn("許可を求めました", text)
        self.assertEqual(len(self.cards), 1)
        self.assertEqual((self.cards[0]["type"], self.cards[0]["kind"], self.cards[0]["tool"]), ("ask", "permission", "共有された記録を読む"))
        self.assertIn("bob/bbbbbbbbbb01「解析の打合せ」", self.cards[0]["summary"])
        self.assertNotIn("shared_read", [c["op"] for c in self.calls])                      # nothing read yet
        B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})
        self.assertEqual(len(self.cards), 1)                                                # one card at a time
        self.allow("bob/bbbbbbbbbb01")
        self.assertIn("aiza-shared read bob/bbbbbbbbbb01", self.told[-1])
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})[0], "ok")
        # another share, or the list: a card of its own
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "carol/cccccccccc01"})[0], "error")
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "list"})[0], "error")
        self.assertEqual(len(self.cards), 3)
        # three hours on, asked again
        v = B._gate_load("aaaaaaaaaa00")
        for r in v["outs"].values():
            if r.get("answer_ts"):
                r["answer_ts"] -= B.SHARED_GRANT_SEC + 1
        B._gate_save("aaaaaaaaaa00", v)
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})[0], "error")

    def test_the_box_cannot_prepare_a_shared_card(self):
        with self.assertRaises(ValueError):
            B.out_validate({"v": 1, "kind": "shared", "text": "x"})

    def test_the_answer_goes_in_a_one_time_file(self):
        with tempfile.TemporaryDirectory() as d:
            tp = str(Path(d) / "talkto_out.jsonl")
            self.assertEqual(B.shared_answer_to_file(tp, "abcd", ("ok", "中身")), ("ok", "@file:shared-answer-abcd.txt"))
            f = Path(d) / "shared-answer-abcd.txt"
            self.assertEqual(f.read_text(), "中身")
            self.assertEqual(oct(f.stat().st_mode & 0o777), "0o600")
            self.assertEqual(B.shared_answer_to_file(tp, "x", ("error", "だめ")), ("error", "だめ"))

    def test_list(self):
        B.shared_from_session("aaaaaaaaaa00", {"op": "list"})
        self.allow("list")
        status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "list"})
        self.assertEqual(status, "ok")
        self.assertIn("bob/bbbbbbbbbb01  「解析の打合せ」  共有した人: bob  共有: 2026-12-04", text)
        self.assertIn("閲覧のみ", text)
        self.assertIn("carol/cccccccccc01  「共同」  共有した人: carol  共有: 日時不明  共同作業", text)

    def test_read_by_id_url_and_tail_since(self):
        B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})
        self.allow("bob/bbbbbbbbbb01")
        for ref in ("bob/bbbbbbbbbb01", "bbbbbbbbbb01", "https://example.org/agents/#bbbbbbbbbb01",
                    "https://example.org/agents/api/shared/bob/bbbbbbbbbb01/events"):
            status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": ref})
            self.assertEqual(status, "ok", (ref, text))
            self.assertIn("[利用者] 図を直して", text)
            self.assertIn("写さない", text)                                     # the sharer's: not copied on
            self.assertEqual(self.calls[-1], {"op": "shared_read", "owner": "bob", "session": "bbbbbbbbbb01", "limit": 500})
            self.assertEqual(len(self.cards), 1)                                            # the same 許可 for every way of naming it
        status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01", "tail": 1})
        self.assertNotIn("図を直して", text)
        self.assertIn("直しました", text)
        status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01", "since": "2026-12-04T16:41"})
        self.assertNotIn("図を直して", text)                                   # 16:40 JST is before
        self.assertIn("直しました", text)

    def test_only_from_an_email_session_and_only_what_is_shared(self):
        self.assertEqual(B.shared_from_session("aaaaaaaaaa09", {"op": "list"})[0], "error")
        self.assertEqual(B.shared_from_session(None, {"op": "list"})[0], "error")
        # by where it is: what a devbox's (or the host's) record says of itself opens nothing, not even a card
        for sid in ("aaaaaaaaaa09", "aaaaaaaaaa08"):
            for preset in ("mail-tui", "mail-shell"):
                self.metas[sid] = {"id": sid, "preset": preset}
                for req in ({"op": "list"}, {"op": "read", "ref": "bob/bbbbbbbbbb01"}):
                    self.assertEqual(B.shared_from_session(sid, req)[0], "error")
        self.assertEqual((self.calls, self.cards), ([], []))
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "dddddddddd01"})[0], "error")   # not in the list
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "no"})[0], "error")
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "send"})[0], "error")
        self.assertEqual(self.cards, [])                                                    # no card for what is not shared

    def test_roots_and_the_hosts_shared_by_others_are_refused(self):
        """By what their owner's backend says (locked_kind), else by the place alone: not named, not read, no card."""
        shut = [{"locked_kind": k} for k in ("root", "host", "email", "home", "locked", "odd")]
        shut = [dict(r, owner="bob", id=f"bbbbbbbbbb1{i}", label="題の秘密") for i, r in enumerate(shut)]
        old = {"owner": "bob", "id": "bbbbbbbbbb20", "label": "題の秘密", "tmux_location": "root"}   # one that does not say yet
        full = [dict(r, locked_kind=None) for r in self.rows] + shut + [old]
        gone = {"owner": "bob", "id": "bbbbbbbbbb21", "label": "題の秘密"}                         # not in the full list
        peer = B._peer_call
        rows = self.rows + [{k: r[k] for k in ("owner", "id", "label")} for r in shut + [old, gone]]
        B._peer_call = lambda req, timeout=30: {"sessions": full} if req["op"] == "list" else \
            {"sessions": rows} if req["op"] == "shared_list" else peer(req)
        for r in shut + [old, gone]:
            for ref in (f"bob/{r['id']}", r["id"]):
                status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": ref})
                self.assertEqual(status, "error")
                self.assertIn("読めません", text)
                self.assertNotIn("秘密", text)
        self.assertEqual((self.calls, self.cards), ([], []))
        B.shared_from_session("aaaaaaaaaa00", {"op": "list"})
        self.allow("list")
        status, text = B.shared_from_session("aaaaaaaaaa00", {"op": "list"})
        self.assertEqual(status, "ok")
        self.assertIn("2 件", text)
        self.assertNotIn("秘密", text)
        # one allowed before it went behind the window: refused all the same
        B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})
        self.allow("bob/bbbbbbbbbb01")
        full[0]["locked_kind"] = "root"
        self.assertEqual(B.shared_from_session("aaaaaaaaaa00", {"op": "read", "ref": "bob/bbbbbbbbbb01"})[0], "error")
        self.assertNotIn("shared_read", [c["op"] for c in self.calls])

    def test_share_time_is_kept_and_shown_to_that_viewer_only(self):
        tmp = tempfile.TemporaryDirectory()
        saved = {k: getattr(B, k) for k in ("load_meta", "save_meta", "share_hint", "notify_share_discord", "research_log")}
        try:
            metas = {"eeeeeeeeee01": {"id": "eeeeeeeeee01", "preset": "claude-tui", "label": "x"}}
            B.load_meta = lambda sid: json.loads(json.dumps(metas.get(sid))) if sid in metas else None
            B.save_meta = lambda sid, m: metas.__setitem__(sid, m)
            B.share_hint = lambda v: None
            B.notify_share_discord = lambda sid, v: None
            B.research_log = lambda *a, **k: None
            users = [u for u in ("root", "daemon", "bin") if u != __import__("getpass").getuser()][:2]
            B.share_session("eeeeeeeeee01", users[0], "read")
            B.share_session("eeeeeeeeee01", users[1], "write")
            self.assertEqual(sorted(metas["eeeeeeeeee01"]["shared_ts"]), sorted(users))
            B.unshare_session("eeeeeeeeee01", users[0])
            self.assertEqual(list(metas["eeeeeeeeee01"]["shared_ts"]), [users[1]])
        finally:
            for k, v in saved.items():
                setattr(B, k, v)
            tmp.cleanup()

    def test_the_tool_needs_an_aiza_session_and_says_how(self):
        tool = str(ROOT / "bin" / "aiza-shared")
        r = subprocess.run([sys.executable, tool, "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("写さない", r.stdout)
        env = {k: v for k, v in os.environ.items() if k not in ("AIZA_TALKTO", "AIGW_TALKTO")}
        r = subprocess.run([sys.executable, tool, "list"], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("AIZA_TALKTO", r.stderr)
        with tempfile.TemporaryDirectory() as d:
            talk = Path(d) / "talkto_out.jsonl"
            (Path(d) / "talkto_status.jsonl").write_text("")
            p = subprocess.Popen([sys.executable, tool, "read", "bob/bbbbbbbbbb01", "--tail", "5"], env=dict(env, AIZA_TALKTO=str(talk)),
                                 stdout=subprocess.PIPE, text=True)
            import time
            for _ in range(50):
                if talk.exists() and talk.read_text():
                    break
                time.sleep(0.1)
            line = json.loads(talk.read_text().splitlines()[0])
            self.assertEqual(line["shared"], {"op": "read", "ref": "bob/bbbbbbbbbb01", "tail": 5})
            (Path(d) / f"shared-answer-{line['id']}.txt").write_text("読んだ中身")
            (Path(d) / "talkto_status.jsonl").write_text(json.dumps({"id": line["id"], "status": "ok", "msg": f"@file:shared-answer-{line['id']}.txt"}) + "\n")
            self.assertEqual(p.communicate(timeout=10)[0].strip(), "読んだ中身")
            self.assertFalse((Path(d) / f"shared-answer-{line['id']}.txt").exists())          # read, then removed


class GatewaySharedTest(unittest.TestCase):
    def setUp(self):
        from test_gateway_login import G
        self.G = G
        self.calls, self.logs = [], []
        self.saved = (G.backend_request, G.backend_socket_path_for, G.shared_sessions_for, G.log)
        self.status = 200

        test = self

        class Resp:
            @property
            def status(self):
                return test.status

            @staticmethod
            def read():
                return json.dumps({"events": [{"type": "agent_output", "text": "x"}]}).encode()

        class Conn:
            @staticmethod
            def close():
                pass

        def req(sock, method, path, body=None, headers=None, timeout=60):
            self.calls.append((sock, method, path, headers))
            return Conn(), Resp()
        G.backend_request = req
        G.backend_socket_path_for = lambda u: f"/run/{u}.sock"
        G.shared_sessions_for = lambda u: [
            {"id": "bbbbbbbbbb01", "owner": "bob", "label": "解析", "share_mode": "read", "shared_at": 1.0, "cwd": "/x", "shared_with": ["alice", "dave"]},
            {"id": "bbbbbbbbbb02", "owner": "bob", "label": "メール", "preset": "mail-tui", "mail": True, "share_mode": "read"},
            {"id": "aaaaaaaaaa01", "owner": "alice", "label": "自分"}]
        G.log = lambda m: self.logs.append(m)

    def tearDown(self):
        self.G.backend_request, self.G.backend_socket_path_for, self.G.shared_sessions_for, self.G.log = self.saved

    def test_list_is_what_is_shared_now_without_others_names(self):
        r = self.G.peer_handle("alice", {"op": "shared_list"})
        self.assertEqual(r["sessions"], [{"owner": "bob", "id": "bbbbbbbbbb01", "label": "解析", "mode": "read", "shared_at": 1.0}])
        self.assertEqual(self.logs, ["shared-to-box: list by alice (1)"])

    def test_read_on_behalf_logged_by_ids(self):
        r = self.G.peer_handle("alice", {"op": "shared_read", "owner": "bob", "session": "bbbbbbbbbb01", "limit": 9999})
        self.assertTrue(r["ok"])
        self.assertEqual(self.calls[0][2], "/sessions/bbbbbbbbbb01/events/page?limit=500")
        self.assertEqual(self.calls[0][3], {"X-Aiza-On-Behalf-Of": "alice", "X-Aiza-Via": "email-box"})
        self.assertEqual(self.logs, ["shared-to-box: read by alice: bob/bbbbbbbbbb01 (1 events)"])

    def test_not_shared_email_own_or_unshared(self):
        for req in ({"op": "shared_read", "owner": "bob", "session": "bbbbbbbbbb02"},       # an Email session
                    {"op": "shared_read", "owner": "bob", "session": "bbbbbbbbbb09"},       # not shared (any more)
                    {"op": "shared_read", "owner": "alice", "session": "aaaaaaaaaa01"},     # one's own
                    {"op": "shared_read", "owner": "../x", "session": "bbbbbbbbbb01"},
                    {"op": "shared_read", "owner": "bob", "session": "x"}):
            self.assertFalse(self.G.peer_handle("alice", req)["ok"], req)
        self.assertEqual(self.calls, [])
        self.status = 404                                                                  # the owner's backend says no
        self.assertFalse(self.G.peer_handle("alice", {"op": "shared_read", "owner": "bob", "session": "bbbbbbbbbb01"})["ok"])


if __name__ == "__main__":
    unittest.main()
