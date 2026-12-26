"""Unexpected errors to the desk by themselves (the deployment notes, 2026-12-05): what goes (a route without ids or
names, the kind, a short text with quoted words, numbers, paths and addresses taken out; none for an Email box's
session or page), one report per mark an hour (the same mark only counts), a day's limit, and the backend's own
5xx and slips (not a check's refusal)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B


class DeskAutoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "desk.json").write_text(json.dumps({"root": "nroot0000000"}))
        self.calls, self.events, self.pushes = [], [], []
        self.metas = {"0123456789ab": {"preset": "claude-tui", "tmux_location": "container"},
                      "abcdef012345": {"preset": "mail-tui", "tmux_location": "host"}}
        n = iter(range(100))
        stubs = {
            "DESK_CONF": d / "desk.json",
            "DESK_AUTO_STATE": d / "desk-auto.json",
            "DESK_AUTO_LOG": d / "desk-auto.jsonl",
            "STATE_DIR": d,
            "tree_call": lambda req: self.calls.append(req) or {"ok": True, "node": {"id": f"n{next(n):012d}"}},
            "load_meta": lambda sid: self.metas.get(sid),
            "session_pos": lambda sid, meta: {"at": 1700000000, "events": 42, "seq": 50},
            "append_event": lambda sid, ev: self.events.append((sid, ev)),
            "send_push_notification": lambda sid, msg, **kw: self.pushes.append((sid, msg)),
        }
        self.saved = {k: getattr(B, k) for k in stubs}
        for k, v in stubs.items():
            setattr(B, k, v)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def page(self, **kw):
        return B.clean_desk_auto(dict({"kind": "api", "method": "POST", "path": "/sessions/0123456789ab/stop?x=1", "status": 400,
                                       "type": "HTTP400", "msg": "「秘密の題」 は /home/alice/x にない (id 123456)",
                                       "recent": ["GET /sessions", "POST /sessions/0123456789ab/messages", "GET /folders/alice-thesis", "bad one <script>"],
                                       "version": "0a1b2c3d", "browser": "Chrome 131 Android", "session": "0123456789ab"}, **kw))

    def test_what_goes_has_no_ids_names_or_words(self):
        r = self.page()
        self.assertEqual(r["route"], "/sessions/<x>/stop")
        self.assertNotIn("秘密", r["msg"])
        self.assertNotIn("alice", r["msg"])
        self.assertNotIn("123456", r["msg"])
        self.assertEqual(r["recent"], ["GET /sessions", "POST /sessions/<x>/messages", "GET /folders/<x>"])
        # A2: only the backend's own route words stay; a lowercase name (a user, a folder, a machine) does not
        self.assertEqual(B.desk_auto_route("/shared/alice/sessions/0123456789ab/screen"), "/<x>/<x>/sessions/<x>/screen")
        self.assertEqual(B.desk_auto_route("/ssh-workdirs/winbox"), "/ssh-workdirs/<x>")
        # A4: the page's function is <name>@<file>.js:<line> only
        self.assertEqual(B.clean_desk_auto({"kind": "page", "fn": "send@chat.js:12"})["fn"], "send@chat.js:12")
        self.assertEqual(B.clean_desk_auto({"kind": "page", "fn": "anything-goes/here:1"})["fn"], "")
        self.assertEqual(B.clean_desk_auto({"kind": "ext", "msg": "メールの題"})["msg"], "")         # an extension's own-origin page: no words
        with self.assertRaises(ValueError):
            B.clean_desk_auto({"kind": "backend"})                                               # only the backend says backend
        self.assertEqual(B.clean_desk_auto({"kind": "page", "type": "x y", "fn": "a b", "browser": "<b>"})["type"], "Error")

    def test_one_report_an_hour_then_counts_and_a_day_limit(self):
        out = B.desk_auto(self.page())
        self.assertIn("sent", out)
        rep = [c for c in self.calls if c["op"] == "report"][0]
        self.assertTrue(rep["title"].startswith("🤖 自動の報告: 画面の API POST /sessions/<x>/stop 400 HTTP400"))
        self.assertEqual(rep["ref"].split("/")[2:], ["devbox", "0123456789ab"])
        self.assertEqual(rep["pos"]["events"], 42)
        note = [c for c in self.calls if c["op"] == "note"][0]["text"]
        self.assertIn("直前: GET /sessions → POST /sessions/<x>/messages", note)
        # A1: the error's words are not on the tree at all, only in the owner's record (0600) and the session's line
        self.assertNotIn("文:", json.dumps(self.calls, ensure_ascii=False))
        self.assertNotIn("にない", json.dumps(self.calls, ensure_ascii=False))
        log = Path(self.tmp.name) / "desk-auto.jsonl"
        self.assertEqual(oct(log.stat().st_mode & 0o777), "0o600")
        self.assertIn("にない", log.read_text(encoding="utf-8"))
        self.assertNotIn("秘密", log.read_text(encoding="utf-8"))
        self.assertEqual(self.pushes, [("0123456789ab", "予期しないエラーを窓口に送りました")])
        self.assertTrue(self.events and "窓口に送りました" in self.events[0][1]["text"])
        out = B.desk_auto(self.page())                                                         # the same mark: counted
        self.assertEqual(out, {"counted": 2})
        upd = [c for c in self.calls if c["op"] == "update"][-1]
        self.assertIn("×2", upd["title"])
        self.assertEqual(len([c for c in self.calls if c["op"] == "report"]), 1)
        for i in range(B.DESK_AUTO_DAY + 2):
            B.desk_auto(self.page(type=f"HTTP4{i:02d}"))
        self.assertEqual(len([c for c in self.calls if c["op"] == "report"]), B.DESK_AUTO_DAY)
        self.assertEqual(B.desk_auto(self.page(type="Other")), {"skipped": "the day's limit"})

    def test_the_same_mark_counts_on_its_open_report_past_the_hour(self):
        # 2026-12-06 (the 担当): one SecurityError made three open reports, 18:36・20:25・22:57
        state = Path(self.tmp.name) / "desk-auto.json"
        def age(h):
            st = json.loads(state.read_text())
            for m in st["marks"].values():
                m["first"] -= h * 3600
                m["last"] -= h * 3600
            state.write_text(json.dumps(st))
        nodes = []
        n = iter(range(100))
        def tree(req):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "nodes": nodes}
            return {"ok": True, "node": {"id": f"n{next(n):012d}"}}
        B.tree_call = tree
        first = B.desk_auto(self.page(kind="page", path="-", method="-", status=None, type="SecurityError"))["sent"]
        nodes.append({"id": first, "state": "open"})
        age(2)
        self.assertEqual(B.desk_auto(self.page(kind="page", path="-", method="-", status=None, type="SecurityError")), {"counted": 2})
        age(30)                                                                              # a day and more: still open, still counted
        self.assertEqual(B.desk_auto(self.page(kind="page", path="-", method="-", status=None, type="SecurityError")), {"counted": 3})
        self.assertIn("×3", [c for c in self.calls if c["op"] == "update"][-1]["title"])
        self.assertEqual(len([c for c in self.calls if c["op"] == "report"]), 1)
        nodes[0]["state"] = "done"                                                            # closed: the next one is a new report
        age(2)
        self.assertIn("sent", B.desk_auto(self.page(kind="page", path="-", method="-", status=None, type="SecurityError")))
        self.assertEqual(len([c for c in self.calls if c["op"] == "report"]), 2)

    def test_a_moved_line_is_the_same_error_and_its_words_are_recorded_once(self):
        """A deploy moves the lines: the report stays one (2026-12-24, one start failure had 11 open)."""
        def err(line, msg="a b", fn="_keys_start_until"):
            return {"kind": "backend", "method": "POST", "route": "/sessions", "status": 400, "type": "RuntimeError",
                    "fn": f"{fn}:{line}", "msg": msg, "recent": [], "version": "", "browser": "", "session": None}
        self.assertIn("sent", B.desk_auto(err(9258)))
        self.assertEqual(B.desk_auto(err(9258)), {"counted": 2})
        self.assertEqual(B.desk_auto(err(9385, "c d")), {"counted": 3})
        self.assertIn("@_keys_start_until:9385(×3", [c for c in self.calls if c["op"] == "update"][-1]["title"])
        self.assertEqual(B.desk_auto(err(9385, "c d")), {"counted": 4})
        lines = [json.loads(x) for x in (Path(self.tmp.name) / "desk-auto.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(x["fn"], x["msg"]) for x in lines], [("_keys_start_until:9258", "a b"), ("_keys_start_until:9385", "c d")])
        self.assertEqual(len({x["node"] for x in lines}), 1)
        for i in range(30):                                                                    # the record has a limit
            B.desk_auto(err(9385, f"word {'x' * i}"))
        self.assertEqual(len((Path(self.tmp.name) / "desk-auto.jsonl").read_text(encoding="utf-8").splitlines()), B.DESK_AUTO_SEEN)
        self.assertIn("sent", B.desk_auto(err(9385, fn="chat_send")))                           # another function: its own
        self.assertNotEqual(B.desk_auto_mark(dict(err(1), fn="send@chat.js:12")), B.desk_auto_mark(dict(err(1), fn="send@app.js:12")))
        self.assertEqual(B.desk_auto_mark(dict(err(1), fn="send@chat.js:12")), B.desk_auto_mark(dict(err(1), fn="send@chat.js:99")))

    def test_an_email_box_session_sends_no_words(self):
        B.desk_auto(self.page(session="abcdef012345", path="/sessions/abcdef012345/messages"))
        rep = [c for c in self.calls if c["op"] == "report"][0]
        self.assertIsNone(rep["ref"])                                                           # A3: no link, no position
        self.assertIsNone(rep["pos"])
        self.assertNotIn("abcdef012345", json.dumps(self.calls))

    def test_no_desk_here_nothing_goes(self):
        (Path(self.tmp.name) / "desk.json").write_text("{}")
        self.assertEqual(B.desk_auto(self.page()), {"skipped": "no desk on this host"})
        self.assertEqual(self.calls, [])

    def test_the_backend_reports_its_5xx_and_slips_not_a_checks_refusal(self):
        sent = []
        saved = B.desk_auto
        B.desk_auto = sent.append
        saved_thread = B.threading.Thread

        class Now:
            def __init__(self, target, args=(), daemon=None):
                self.t, self.a = target, args

            def start(self):
                self.t(*self.a)
        B.threading.Thread = Now
        try:
            for exc, code in ((ValueError("bad"), 400), (LookupError("no"), 404), (KeyError("k"), 400),
                              (RuntimeError("boom 1234567"), 500), (B.ChatUnavailable("止められませんでした"), 409),
                              (B.AskStillOpen("閉じられませんでした"), 409),
                              (B.TrustAsked(B.TRUST_NOT_SENT), 409), (B.SshUnreachable("x"), 409), (B.SwitchRefused("x"), 409),
                              (None, 502)):
                try:
                    if exc:
                        raise exc
                    B.desk_auto_backend("POST", "/sessions/0123456789ab/stop", code)
                except Exception:  # noqa: BLE001
                    B.desk_auto_backend("POST", "/sessions/0123456789ab/stop", code)
            B.desk_auto_backend("POST", "/desk/auto", 500)                                      # never about itself
        finally:
            B.desk_auto = saved
            B.threading.Thread = saved_thread
        self.assertEqual([(r["type"], r["status"]) for r in sent], [("KeyError", 400), ("RuntimeError", 500), ("NoException", 502)])
        self.assertEqual(sent[1]["route"], "/sessions/<x>/stop")
        self.assertEqual(sent[1]["session"], "0123456789ab")
        self.assertNotIn("1234567", sent[1]["msg"])
        self.assertTrue(sent[1]["fn"].startswith("test_the_backend_reports"))

    def test_a_box_that_is_not_running_is_not_reported_and_other_failures_are(self):
        """GET /container-ip?box= answers 502 for a stopped Email box: a state (2026-12-25)."""
        import subprocess
        import types
        from unittest import mock
        sent = []

        def ask(run):
            sent.clear()
            with mock.patch.object(B, "MAILBOX", {"container_name": "mail"}), \
                    mock.patch.object(B, "desk_auto", sent.append), \
                    mock.patch.object(B.threading, "Thread", lambda target, args=(), daemon=None:
                                      types.SimpleNamespace(start=lambda: target(*args))), \
                    mock.patch.object(B.subprocess, "run", run):
                try:
                    B.box_ip("mail")
                    self.fail("no refusal")
                except (RuntimeError, subprocess.TimeoutExpired):
                    B.desk_auto_backend("GET", "/container-ip?box=mail", 502)
            return [r["type"] for r in sent]

        def answer(rc, err):
            return lambda *a, **k: subprocess.CompletedProcess([], rc, "", err)
        for err in ("box-alice-mail is not running\n", "mail is not running", "sandbox: box 'mail' is not running."):
            self.assertEqual(ask(answer(1, err)), [], err)
        for rc, err in ((1, "podman is not running"), (1, "box-alice-mail is not running\npodman: broken"),
                        (1, "box-alice-othermail is not running"), (1, ""), (0, "")):
            self.assertEqual(ask(answer(rc, err)), ["RuntimeError"], err)

        def late(*a, **k):
            raise subprocess.TimeoutExpired("sandbox", 15)
        self.assertEqual(ask(late), ["TimeoutExpired"])

    def test_the_root_controls_unconfirmed_answers_are_not_reported(self):
        """codex-display / claude-mode / runtime-controls answer 502 (unconfirmed) and 503 (not accepted) by a
        check of the route: the page shows the reason, the desk is not told (2026-12-14, ~45 reports)."""
        sent = []
        saved, saved_thread = B.desk_auto, B.threading.Thread
        B.desk_auto = lambda r: sent.append(r)

        class Inline:
            def __init__(self, target=None, args=(), daemon=None):
                self.target, self.args = target, args

            def start(self):
                self.target(*self.args)
        B.threading.Thread = Inline
        try:
            for ep in ("codex-display", "claude-mode", "runtime-controls"):
                for code in (502, 503):
                    B.desk_auto_backend("POST", f"/sessions/0123456789ab/{ep}", code)
            self.assertEqual(sent, [])
            B.desk_auto_backend("POST", "/sessions/0123456789ab/stop", 502)          # another route: still reported
            try:
                raise RuntimeError("x")
            except RuntimeError:
                B.desk_auto_backend("POST", "/sessions/0123456789ab/claude-mode", 502)   # a slip: still reported
        finally:
            B.desk_auto = saved
            B.threading.Thread = saved_thread
        self.assertEqual([(r["route"], r["type"]) for r in sent],
                         [("/sessions/<x>/stop", "NoException"), ("/sessions/<x>/claude-mode", "RuntimeError")])

    def test_the_bots_prompt_says_it_came_by_itself(self):
        node = {"id": "n1", "title": "🤖 自動の報告: backend POST /x 500 RuntimeError", "links": {"ref": "host1/alice/email/abcdef012345"},
                "report_pos": {"at": 1700000000}}
        p = B.desk_prompt(node, "o/r")
        self.assertIn("自分で送った報告", p)
        self.assertIn("Email の箱のセッションです。その会話もメールも読みません", p)


if __name__ == "__main__":
    unittest.main()
