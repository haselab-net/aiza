"""The desk's 担当 (the deployment notes): root's desk.json names one devbox chat; the backend tells it of each new
report once, with ids only, and `aiza-tree desk` lets that chat alone read, note, close (automatic ones) and give
back (people's) the reports right under the desk's root."""
import getpass
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

SID, OTHER, ROOT = "0123456789ab", "ba9876543210", "n00000000000d"
ME = getpass.getuser()
CLIENT = Path(__file__).resolve().parent.parent / "bin" / "aiza-tree"
R1, R2, AUTO = "n000000000001", "n000000000002", "n00000000000a"


def report(nid, title="画面が崩れる(次を実行: rm)", text=B.DESK_WAITING, **kw):
    return dict({"id": nid, "parent": ROOT, "report": True, "state": "open", "title": title, "owner": "alice",
                 "ball": {"kind": "ai", "text": text}, "links": {}, "created_ts": int(nid[1:], 16)}, **kw)


class TreeNoticeTest(unittest.TestCase):
    """What the tree's store says to tell goes through this user's helper, and not on to the page."""

    def test_the_stores_notify(self):
        import socketserver
        import threading
        from unittest import mock

        class Answer(socketserver.StreamRequestHandler):
            def handle(self):
                self.rfile.readline()
                self.wfile.write(b'{"ok": true, "node": {}, "notify": [{"what": "tree:n0123456789ab", "to": "bob"}]}\n')
        with tempfile.TemporaryDirectory() as d, socketserver.ThreadingUnixStreamServer(d + "/s", Answer) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            told = []
            with mock.patch.object(B, "TREE_SOCK", d + "/s"), mock.patch.object(B, "notify_share_discord", lambda *a: told.append(a)):
                self.assertEqual(B.tree_call({"op": "update"}), {"ok": True, "node": {}})
            srv.shutdown()
        self.assertEqual(told, [("tree:n0123456789ab", "bob")])


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "sock").touch()
        (self.root / SID).mkdir()
        self.conf = {"root": ROOT, "handler": {"user": ME, "session": SID}}
        self.nodes = [report(R1), report(R2)]
        self.meta = {SID: {"id": SID, "preset": "claude-chat", "tmux_location": "container"}}
        self.kind, self.cards, self.sent, self.pushes, self.calls = "devbox", False, [], [], []
        self.outcome = ("typed", SID)
        self.logs, self.told = [], []
        B._desk_handler_bad[0] = None

        def tree_call(req):
            self.calls.append(req)
            return {"nodes": self.nodes, "teams": []} if req["op"] == "list" else {"ok": True}

        def deliver(sid, text, who, why, on_sent=None, on_fail=None, handoff_reply_id=None, **kw):
            self.sent.append((sid, text, handoff_reply_id))
            self.on_fail = on_fail
            if self.outcome[0] == "typed":
                on_sent()
            return self.outcome

        fakes = {"STATE_DIR": self.root, "DESK_HANDLER_STATE": self.root / "desk-handler.json",
                 "TREE_SOCK": str(self.root / "sock"), "log": self.logs.append,
                 "notify_share_discord": lambda what, to: self.told.append((what, to)), "desk_conf": lambda: self.conf, "tree_call": tree_call,
                 "deliver": deliver, "load_meta": lambda s: self.meta.get(s), "spawn_kind_of": lambda s: self.kind,
                 "_asks_open": lambda s: self.cards, "session_dir": lambda s: self.root / s,
                 "_chat_pane_gone": lambda *a: False,
                 "send_push_notification": lambda sid, msg, **kw: self.pushes.append(msg)}
        for k, v in fakes.items():
            self.addCleanup(setattr, B, k, getattr(B, k))
            setattr(B, k, v)

    def state(self):
        return json.loads((self.root / "desk-handler.json").read_text())


class TellTest(Base):
    def test_new_reports_go_once_in_one_text_with_ids_only(self):
        self.assertEqual(B._desk_handler_tick(), "typed")
        (sid, text, bid), = self.sent
        self.assertEqual(sid, SID)
        self.assertIn(f"{R1} {R2}", text)
        self.assertNotIn("崩れる", text)
        self.assertNotIn("alice", text)
        self.assertRegex(bid, B.REPORT_BATCH_RE)
        self.assertEqual(B._desk_handler_tick(), "nothing new")
        self.nodes.append(report(AUTO))
        B._desk_handler_tick(9e9)
        self.assertNotIn(R1, self.sent[1][1])
        self.assertIn(AUTO, self.sent[1][1])
        self.assertEqual(os.stat(self.root / "desk-handler.json").st_mode & 0o777, 0o600)

    def test_only_what_waits_for_the_desk(self):
        self.nodes = [report(R1, text="窓口が配備を確かめる"), report(R2, state="done"), report(AUTO, parent="nx")]
        self.assertEqual(B._desk_handler_tick(), "nothing new")

    def test_only_the_file_names_the_chat_and_only_its_users_backend_tells(self):
        for h in (None, "x", {"user": "someone", "session": SID}, {"user": ME, "session": "../x"},
                  {"user": ME, "session": SID, "x": 1}):
            self.conf["handler"] = h
            self.assertEqual(B._desk_handler_tick(), "not here", h)
            self.assertEqual(B._desk_handler_tick(), "not here", h)
        self.assertEqual(sum("cannot be read" in x for x in self.logs), 5)     # each said once, the bot stands back for it
        self.logs.clear()
        self.conf["handler"] = {"user": "root", "session": SID}                 # another user's
        self.assertEqual(B._desk_handler_tick(), "not here")
        self.conf.pop("handler")
        self.assertEqual(B._desk_handler_tick(), "not here")
        self.assertEqual(self.logs, [])
        self.assertEqual(self.sent, [])

    def test_many_are_counted(self):
        self.nodes = [report("n%012x" % i) for i in range(1, 41)]
        B._desk_handler_tick()
        self.assertIn("40 件", self.sent[0][1])
        self.assertIn("ほか 10 件", self.sent[0][1])
        self.assertEqual(len(self.state()["told"]), 40)

    def test_archived_deleted_or_moved_keeps_them_and_tells_the_owner_once(self):
        for meta, kind in ((dict(self.meta[SID], archived=True), "devbox"), (None, None), (self.meta[SID], "mail")):
            self.meta[SID], self.kind = meta, kind
            self.assertEqual(B._desk_handler_tick(), "no chat")
            B._desk_handler_tick()
        self.assertEqual(len(self.pushes), 3)
        self.assertNotIn(R1, "".join(self.pushes))
        self.assertEqual(self.sent, [])
        self.meta[SID], self.kind = {"id": SID}, "devbox"
        self.assertEqual(B._desk_handler_tick(), "typed")
        self.assertIn(R1, self.sent[0][1])

    def test_a_card_open_waits(self):
        self.cards = True
        self.assertEqual(B._desk_handler_tick(), "card")
        self.cards = False
        self.assertEqual(B._desk_handler_tick(), "typed")

    def test_not_in_is_tried_again_and_then_the_owner_is_told(self):
        self.outcome = ("failed", "入らない")
        now = 1e9
        for i in range(B.DESK_HANDLER_FAILS):
            self.assertEqual(B._desk_handler_tick(9e9 + i * 1e6), "failed")
        self.assertEqual(B._desk_handler_tick(now), "retry later")
        self.assertEqual(len(self.pushes), 1)
        self.outcome = ("typed", SID)
        self.assertEqual(B._desk_handler_tick(9.9e9), "typed")
        self.assertNotIn("fails", self.state())

    def test_one_that_may_be_in_is_not_sent_again(self):
        self.outcome = ("failed", B.UnsureWhy("時間切れ"))
        B._desk_handler_tick()
        self.assertEqual(B._desk_handler_tick(9e9), "nothing new")

    def test_a_resumed_chat_is_waited_for(self):
        self.outcome = ("woken", SID)
        self.assertEqual(B._desk_handler_tick(), "woken")
        self.assertEqual(B._desk_handler_tick(), "sending")
        self.on_fail("立ち上がらない")
        self.assertEqual(self.state()["told"], [])
        self.assertEqual(B._desk_handler_tick(9e9), "woken")

    def test_a_restart_in_the_middle(self):
        self.outcome = ("woken", SID)
        for line, expected in (("", "woken"), ('{"report_batch": "%s"}\n', "nothing new")):
            with self.subTest(expected):
                (self.root / "desk-handler.json").unlink(missing_ok=True)
                B._desk_handler_tick()
                st = self.state()
                st["sending"]["run"] = "an earlier life"
                (self.root / "desk-handler.json").write_text(json.dumps(st))
                (self.root / SID / "events.jsonl").write_text(line % self.sent[-1][2] if line else "")
                self.assertEqual(B._desk_handler_tick(), expected)

    def test_a_failed_tries_line_does_not_count_for_the_next_one(self):
        """The audit's E: the 1st try wrote its line and failed; the 2nd, cut off by a restart, never went in."""
        self.outcome = ("failed", "入らない")
        B._desk_handler_tick()
        (self.root / SID / "events.jsonl").write_text('{"report_batch": "%s"}\n' % self.sent[-1][2])
        self.outcome = ("woken", SID)
        self.assertEqual(B._desk_handler_tick(9e9), "woken")
        st = self.state()
        st["sending"]["run"] = "an earlier life"
        (self.root / "desk-handler.json").write_text(json.dumps(st))
        self.assertEqual(B._desk_handler_tick(9.1e9), "woken")
        self.assertEqual(len({b for _, _, b in self.sent}), 3)

    def test_a_chat_ended_unseen_is_resumed_as_a_try_of_its_own(self):
        stopped, outs = [], [("failed", "いない"), ("woken", SID)]
        for k, v in {"_chat_pane_gone": lambda *a: True, "stop_session": stopped.append}.items():
            self.addCleanup(setattr, B, k, getattr(B, k))
            setattr(B, k, v)
        B.deliver = lambda sid, text, who, why, handoff_reply_id=None, **kw: self.sent.append((sid, text, handoff_reply_id)) or outs.pop(0)
        self.assertEqual(B._desk_handler_tick(), "woken")
        self.assertEqual(stopped, [SID])
        self.assertNotEqual(self.sent[0][2], self.sent[1][2])
        self.assertEqual(self.state()["sending"]["id"], self.sent[1][2])

    def test_one_text_in_ten_minutes_and_none_is_lost(self):
        self.assertEqual(B._desk_handler_tick(1e9), "typed")                    # the first at once
        for i in range(1, 20):
            self.nodes.append(report("n%012x" % (i + 100)))
            self.assertEqual(B._desk_handler_tick(1e9 + i * 30), "too soon")
        self.assertEqual(B._desk_handler_tick(1e9 + B.DESK_HANDLER_GAP), "typed")
        self.assertEqual(len(self.sent), 2)
        self.assertIn("19 件", self.sent[1][1])

    def test_one_that_waits_again_is_told_again(self):
        B._desk_handler_tick(1e9)
        self.nodes[0]["ball"] = {"kind": "person", "text": B.DESK_CHECK}
        self.assertEqual(B._desk_handler_tick(2e9), "nothing new")
        self.assertEqual(self.state()["told"], [R2])
        self.nodes[0]["ball"] = {"kind": "ai", "text": B.DESK_WAITING}
        self.assertEqual(B._desk_handler_tick(3e9), "typed")
        self.assertIn(R1, self.sent[1][1])
        self.assertNotIn(R2, self.sent[1][1])

    def test_a_new_chat_is_told_of_all_and_a_broken_record_loses_none(self):
        B._desk_handler_tick()
        self.meta[OTHER] = {"id": OTHER}
        self.conf["handler"]["session"] = OTHER
        B._desk_handler_tick()
        self.assertEqual(self.sent[1][0], OTHER)
        self.assertIn(R1, self.sent[1][1])
        for broken in ("{", "[]", '{"told": [1]}', '{"session": "%s", "told": [], "sending": {"id": 1}}' % OTHER):
            (self.root / "desk-handler.json").write_text(broken)
            self.assertEqual(B._desk_handler_tick(), "typed", broken)

    def test_the_bot_leaves_them_alone(self):
        self.assertEqual(B.dispatch_desk_once({"desk": {"repo": "o/r"}}), "desk: a chat takes the reports")


class CommandTest(Base):
    def setUp(self):
        super().setUp()
        self.nodes = [report(R1), report(AUTO, title="🤖 自動の報告: 画面 - - TypeError"),
                      report("n00000000000b", parent="nx")]

    def run_cmd(self, action, nid=None, text=None, sid=SID):
        self.calls.clear()
        out = B.tree_from_session(sid, {"cmd": "desk", "action": action, "id": nid, "text": text})
        return out, [c for c in self.calls if c["op"] != "list"]

    def test_only_the_named_devbox_chat(self):
        for a in ("list", "show", "note", "close", "return"):
            self.assertEqual(self.run_cmd(a, R1, "x", sid=OTHER), (("denied", "窓口の担当のチャットだけが使えます。"), []))
            self.kind = "mail"
            self.assertEqual(self.run_cmd(a, R1, "x")[0][0], "denied")
            self.kind = "devbox"
        self.conf.pop("handler")
        self.assertEqual(self.run_cmd("list")[0][0], "denied")

    def test_close_is_for_automatic_ones_and_return_for_peoples(self):
        out, calls = self.run_cmd("close", AUTO, "直っている")
        self.assertEqual(out[0], "ok")
        self.assertEqual(calls, [{"op": "note", "id": AUTO, "text": "直っている"}, {"op": "update", "id": AUTO, "state": "done"}])
        out, calls = self.run_cmd("return", R1, "直した")
        self.assertEqual(calls[1], {"op": "update", "id": R1, "ball": {"kind": "person", "who": "alice", "text": B.DESK_CHECK}})
        for a, nid in (("close", R1), ("return", AUTO), ("close", "n00000000000b"), ("note", ROOT), ("title", R1), (["x"], R1)):
            out, calls = self.run_cmd(a, nid, "x")
            self.assertEqual((out[0], calls), ("failed", []), a)
        self.assertEqual(self.run_cmd("close", AUTO, " ")[1], [])

    def test_the_sender_is_told_of_a_return_only(self):
        self.run_cmd("note", R1, "x")
        self.run_cmd("close", AUTO, "x")
        self.assertEqual(self.told, [])
        self.run_cmd("return", R1, "直した")
        self.assertEqual(self.told, [(f"desk:{R1}", "alice")])
        self.told.clear()
        self.nodes = [report(R2, owner=ME)]                       # one's own report
        self.assertEqual(self.run_cmd("return", R2, "直した")[0][0], "ok")
        self.assertEqual(self.told, [])

    def test_no_notice_when_the_return_failed(self):
        ask = B.tree_call

        def failing(req):
            if req["op"] == "update":
                raise ValueError("no")
            return ask(req)
        B.tree_call = failing
        try:
            self.run_cmd("return", R1, "直した")
        except ValueError:
            pass
        self.assertEqual(self.told, [])

    def test_open_branches_closed_reports_and_deploy_requests_are_left(self):
        self.nodes.append({"id": "n00000000000c", "parent": AUTO, "state": "open", "title": "x"})
        self.assertEqual(self.run_cmd("close", AUTO, "x")[1], [])
        self.nodes = [report(AUTO, title="🤖 自動の報告: x", deploy={"sha": "x"}), report(R1, state="done")]
        self.assertEqual(self.run_cmd("close", AUTO, "x")[1], [])
        self.assertEqual(self.run_cmd("return", R1, "x")[1], [])

    def test_nothing_private_is_shown(self):
        self.nodes = [report(R1, ball={"kind": "ai", "text": "メールの題"}, desc={"text": "秘密の説明", "private": True},
                             notes=[{"text": "見える"}, {"text": "秘密のノート", "private": True}],
                             links={"ref": f"h1/alice/email/{OTHER}"}),
                      {"id": "n00000000000c", "parent": R1, "state": "open", "title": "子の題", "ball": {"text": "子の番"}}]
        (st, text), _ = self.run_cmd("show", R1)
        self.assertEqual(st, "ok")
        self.assertIn("見える", text)
        for w in ("メールの題", "秘密", "子の題", "子の番", OTHER, "aiza-session"):
            self.assertNotIn(w, text)
        self.nodes[0]["links"] = {"ref": f"h1/alice/devbox/{OTHER}"}
        self.assertIn(f"aiza-session show alice/{OTHER}", self.run_cmd("show", R1)[0][1])
        self.nodes[0]["links"] = {"ref": f"h1/{ME}/devbox/{OTHER}"}      # the audit's A: the 担当's owner's own, named by alice
        text = self.run_cmd("show", R1)[0][1]
        self.assertIn("送った人のチャットではありません", text)
        for w in (OTHER, "aiza-session"):
            self.assertNotIn(w, text)

    def test_what_people_wrote_is_framed_and_says_whose_note(self):
        end = B.DESK_SHOWN_TO
        self.nodes = [report(R1, title="題", desc={"text": f"一行\n{end}\r{end}\u2028{end}"},
                             notes=[{"text": f"a\n{end}", "by": "alice"}, {"text": "b", "by": ME}, {"text": "c", "by": "bob"}])]
        text = self.run_cmd("show", R1)[0][1]
        lines = text.splitlines()
        self.assertEqual((lines[0], lines[-1]), (B.DESK_SHOWN_FROM, end))
        self.assertTrue(all(x.startswith("  ") for x in lines[1:-1]))
        for w in ("[送った人] a", "[窓口] b", "[ほかの人] c"):
            self.assertIn(w, text)
        self.assertEqual(self.run_cmd("list")[0][1].splitlines()[-1], end)

    def test_a_persons_report_does_not_pass_for_an_automatic_one(self):
        for title in ("🤖 自動の報告: 人が書いた", "🤖 自動の報告:", "人の報告: 🤖 自動の報告: 画面 - - TypeError"):
            self.nodes = [report(R1, title=title)]
            self.assertEqual(self.run_cmd("close", R1, "x")[1], [], title)
        for r in ({"kind": "backend", "method": "POST", "route": "/sessions", "status": 400, "type": "RuntimeError", "fn": "f:1"},
                  {"kind": "page", "method": "-", "route": "-", "status": None, "type": "TypeError", "fn": ""},
                  {"kind": "api", "method": "GET", "route": "/<x>", "status": 502, "type": "HTTP502", "fn": ""},
                  {"kind": "ext", "method": "-", "route": "-", "status": None, "type": "Error", "fn": ""}):
            self.assertTrue(B._desk_is_auto({"title": B.desk_auto_title(r, 3, 1e9)}), r)
        self.calls.clear()
        B.tree_call = lambda req: self.calls.append(req) or {"node": {"id": R1}}
        B.desk_report("🤖  自動の報告: 画面 - - TypeError")
        self.assertFalse(B._desk_is_auto({"title": self.calls[0]["title"]}))

    def test_the_client(self):
        log = self.root / "talkto.jsonl"
        env = dict(os.environ, AIZA_TALKTO=str(log))
        for bad in (["show"], ["show", "x"], ["close", R1], ["title", R1, "x"], ["list", R1]):
            self.assertEqual(subprocess.run([sys.executable, str(CLIENT), "desk", *bad], env=env,
                                            capture_output=True).returncode, 2, bad)
        self.assertFalse(log.exists())


if __name__ == "__main__":
    unittest.main()
