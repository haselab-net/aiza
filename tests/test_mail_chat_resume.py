"""An ended Email chat is resumed alike shared or not, by every way there is (2026-12-26, the user), its shares as they were; one that had the screen leaves its co-workers reading. A co-worker's
text to an ended 会話だけ one resumes it; whoever only reads resumes nothing.

    python3 -m unittest test_mail_chat_resume -v
"""
import contextlib
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

import test_kind_place as K
from test_kind_place import B

ENSURE_WATCHER = B.ensure_watcher       # the real one (K's setUp stubs it)


class MailChatResumeTest(unittest.TestCase):
    tearDown = K.KindPlaceTest.tearDown

    def setUp(self):
        K.KindPlaceTest.setUp(self)
        preset = {"command": ["sandbox", "--claude", "--fg", "box", "mail", str(self.mail)], "location": "host", "width": 100}
        self.unlocks = []
        ps = [mock.patch.object(B, "MAIL_PRESETS", {"mail-tui"}),
              mock.patch.object(B, "TMUX_PRESETS", {**B.TMUX_PRESETS, "mail-tui": preset}),
              mock.patch.object(B, "PRESETS", {**B.PRESETS, "mail-tui": preset}),
              mock.patch.multiple(B, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__, box_chat_filter_current=lambda: True,
                                  MAIL_CHAT_DIR=self.mail / "streams", CHAT_RECORD=self.mail / "records", _chat_rec=None,
                                  MAIL_CHAT_COWORK_PATH=self.mail / "cowork.json", GUEST_TURN_PATH=self.mail / "guest.json",
                                  GATE_ASKED_PATH=self.mail / "asked.json", GATE_DEAD_PATH=self.mail / "dead.json",
                                  GATE_CARRIED_PATH=self.mail / "carried.json", PROMPT_SEEN_PATH=self.mail / "prompt.json", ASK_ANSWERS_DIR=self.mail / "asks",
                                  _ask_open={},
                                  send_push_notification=lambda *a, **k: None,
                                  list_sessions=lambda on_behalf_of=None: [],
                                  require_unlock_if_outside_sandbox=lambda loc, **k: self.unlocks.append(loc))]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        for name, value in (("unlock_key", "k" * 40), ("root_cli", False), ("win_proxy", False), ("talkto_wake", False)):
            self.req(name, value)
        self.sid = B.create_session("mail-tui", "x")["id"]
        self.assertTrue(B.mail_chat_is(self.sid))
        self.unlocks.clear()

    def req(self, name, value):
        had, old = hasattr(B._REQ, name), getattr(B._REQ, name, None)
        setattr(B._REQ, name, value)
        self.addCleanup(lambda: setattr(B._REQ, name, old) if had else (hasattr(B._REQ, name) and delattr(B._REQ, name)))

    def ended(self, confirmed=("bob",), **shares):
        for u in confirmed:
            B._mail_chat_cowork_put(self.sid, u, True)
        meta = B.load_meta(self.sid)
        meta.update(shares, stopped=True)
        B.save_meta(self.sid, meta)

    def resume(self):
        return B.create_session("mail-tui", None, resume=B.load_meta(self.sid)["claude_session_id"], replace_session=self.sid)

    def modes(self, sid):
        meta = B.load_meta(sid)
        return {u: B.share_mode(meta, u) for u in ("bob", "carol", "dave", "eve")}

    WANT = {"bob": "write", "carol": "read", "dave": "read", "eve": None}      # dave: a name never confirmed

    def test_the_owner_resumes_it_with_its_shares_as_they_were(self):
        self.ended(shared_with=["bob", "dave"], shared_read=["carol"], shared_ts={"bob": 5})
        before = B._state_map(B.MAIL_CHAT_COWORK_PATH)
        new = self.resume()
        self.assertEqual(new["id"], self.sid)
        self.assertFalse(B.load_meta(self.sid).get("stopped"))
        self.assertTrue(B.mail_chat_is(self.sid))
        self.assertEqual((self.modes(self.sid), B.load_meta(self.sid)["shared_ts"]), (self.WANT, {"bob": 5}))
        self.assertEqual(B._state_map(B.MAIL_CHAT_COWORK_PATH), before)
        self.assertIn("host", self.unlocks)                     # the passkey window asked for, as ever

    def test_a_list_read_during_the_resume_does_not_keep_its_readers_from_starting(self):
        # 2026-12-26, the desk: the page's list came between the resume's cleared marks and its new meta
        for poll in ("reset", "none"):
            with self.subTest(poll=poll):
                self.ended()
                started, reset = [], B._reset_for_resume

                def between(sid, *a, **k):
                    reset(sid, *a, **k)
                    if poll == "reset":
                        self.assertTrue(B.load_meta(sid)["stopped"])
                        B.ensure_watcher(sid)
                        self.assertEqual(started, [])       # still ended: nothing to read
                with mock.patch.multiple(B, ensure_watcher=ENSURE_WATCHER, _reset_for_resume=between,
                                         _start_session_thread=lambda sid, target: started.append(target.__name__),
                                         ensure_chat_tailer=lambda sid: started.append("chat")):
                    self.assertEqual(self.resume()["id"], self.sid)
                    B.ensure_watcher(self.sid)              # the next list: not a second time
                self.assertEqual(started, ["_watch_tmux_session", "_tail_claude_transcript", "chat"])

    def test_under_a_new_id_too(self):
        self.ended(shared_with=["bob", "dave"], shared_read=["carol"])
        B.guest_turn_set(self.sid)
        seen, real = [], B.save_meta
        def save(sid, meta):
            real(sid, meta)
            if sid != self.sid:
                seen.append(self.modes(sid))
        with mock.patch.object(B, "_quiesce_session", lambda *a, **k: False), mock.patch.object(B, "save_meta", save):
            new = self.resume()["id"]
        self.assertNotEqual(new, self.sid)
        self.assertTrue(seen)
        self.assertEqual([m for m in seen if m != self.WANT], [])    # at no time more than before
        # the co-worker's turn goes with it, and the ended one holds the box no more
        self.assertEqual((B.guest_turn_on(new), B.guest_turn_on(self.sid)), (True, False))
        self.assertTrue(B.gate_request(new, {"op": "turn", "session": new})["guest"])
        B.guest_turn_set(new, False)
        self.assertFalse(B.gate_request(new, {"op": "turn", "session": new})["guest"])

    def test_a_new_one_that_does_not_start_leaves_the_turn_where_it_was(self):
        self.ended(shared_with=["bob"])
        B.guest_turn_set(self.sid)
        real = B.tmux_exec
        def fails(loc, args, **kw):
            return mock.Mock(returncode=1, stderr="x", stdout="") if args[0] == "respawn-pane" else real(loc, args, **kw)
        with mock.patch.object(B, "_quiesce_session", lambda *a, **k: False), mock.patch.object(B, "tmux_exec", fails):
            with self.assertRaises(RuntimeError):
                self.resume()
        self.assertEqual(list(B._guest_turns()), [self.sid])

    def notes(self, sid):
        lines = (B.session_dir(sid) / "events.jsonl").read_text().splitlines()
        return [e for e in map(json.loads, lines) if e.get("text") == B.MAIL_CHAT_NOW_READ]

    def test_one_only_read_by_others(self):
        self.ended(confirmed=(), shared_read=["carol"], shared_ts={"carol": 5})
        self.assertEqual(self.resume()["id"], self.sid)
        meta = B.load_meta(self.sid)
        self.assertFalse(meta.get("stopped"))
        self.assertEqual((meta["shared_read"], meta["shared_ts"]), (["carol"], {"carol": 5}))
        self.assertFalse(meta.get("shared_with"))
        self.assertEqual(self.modes(self.sid), {"bob": None, "carol": "read", "dave": None, "eve": None})
        self.assertIn("host", self.unlocks)

    def test_a_name_the_owner_never_confirmed_still_only_reads(self):
        self.ended(confirmed=(), shared_with=["bob"])
        self.resume()
        self.assertEqual(self.modes(self.sid)["bob"], "read")

    def screen_ended(self, **shares):
        self.ended(**shares)
        B.chat_record_remove(self.sid)
        B.save_meta(self.sid, dict(B.load_meta(self.sid), chat=False))

    def test_one_with_the_screen_leaves_its_coworkers_reading(self):
        for new_id in (False, True):
            with self.subTest(new_id=new_id):
                self.screen_ended(confirmed=(), shared_with=["bob"], shared_read=["carol"], shared_ts={"bob": 5})
                self.assertEqual(self.modes(self.sid)["bob"], "write")
                seen, real = [], B.save_meta
                def save(sid, meta):
                    real(sid, meta)
                    if not meta.get("stopped"):
                        seen.append(self.modes(sid)["bob"])
                with mock.patch.object(B, "save_meta", save), \
                        mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                    sid = self.resume()["id"]
                self.assertEqual(sid != self.sid, new_id)
                self.assertEqual(set(seen), {"read"})          # at no time a running one's co-worker
                meta = B.load_meta(sid)
                self.assertEqual((meta["shared_with"], sorted(meta["shared_read"])), ([], ["bob", "carol"]))
                self.assertEqual(meta["shared_ts"], {"bob": 5})
                self.assertEqual(len(self.notes(sid)), 1 + new_id)     # the first one's, carried over, too
                self.assertEqual(B._mail_screen_partners(meta), [])      # a screen later gives nothing back

    def test_one_confirmed_before_the_screen_was_put_on_sends_text_again(self):
        self.screen_ended(shared_with=["bob"])
        self.resume()
        self.assertEqual((self.modes(self.sid)["bob"], self.notes(self.sid)), ("write", []))

    def test_a_folders_coworkers(self):
        """Named by the folder alone: only readers from before the meta says it runs, and told so."""
        self.screen_ended(confirmed=(), shared_with=[], shared_read=[])
        folders = {"folders": [{"id": "f1", "parent": None, "shared_with": ["bob"], "shared_read": []}],
                   "assign": {self.sid: "f1"}}
        seen, real = [], B.save_meta
        def save(sid, meta):
            real(sid, meta)
            if not meta.get("stopped"):
                seen.append(self.modes(sid)["bob"])
        with mock.patch.object(B, "_folders_cached", lambda: folders):
            self.assertEqual(self.modes(self.sid)["bob"], "write")
            with mock.patch.object(B, "save_meta", save):
                self.resume()
            self.assertEqual((set(seen), len(self.notes(self.sid))), ({"read"}, 1))
            self.ended(confirmed=())            # 会話だけ already: nothing changed, nothing said
            self.resume()
            self.assertEqual(len(self.notes(self.sid)), 1)

    def test_the_note_is_there_once_the_shares_are_written(self):
        self.screen_ended(confirmed=(), shared_with=["bob"])
        was = B.load_meta(self.sid)
        seen, real = [], B.tmux_exec
        def tmux(loc, args, **kw):
            if args[0] == "new-session":
                seen.append((B.load_meta(self.sid)["shared_read"], len(self.notes(self.sid))))
                return mock.Mock(returncode=1, stderr="x", stdout="")
            return real(loc, args, **kw)
        with mock.patch.object(B, "tmux_exec", tmux), self.assertRaises(RuntimeError):
            self.resume()
        self.assertEqual((seen, B.load_meta(self.sid)), ([(["bob"], 1)], was))

    def post(self, path, body, user):
        got = []
        h = B.Handler.__new__(B.Handler)
        h.path, h.headers = f"/sessions/{self.sid}/{path}", {"X-Aiza-On-Behalf-Of": user}
        h._json = lambda c, o, **k: got.append((c, o))
        h._read_json_body = lambda *a, **k: body
        h.do_POST()
        return got[0]

    def test_a_stop_or_a_text_that_waited_for_the_resume(self):
        """Pressed while it had the screen, done after the resume: by what the co-worker may do then."""
        for path, body in (("stop", {}), ("messages", {"text": "x", "submit": True})):
            for downgraded in (True, False):
                with self.subTest(path=path, downgraded=downgraded):
                    self.ended(confirmed=(), shared_with=["bob"], shared_read=[])
                    B.chat_record_remove(self.sid)
                    meta = B.load_meta(self.sid)
                    meta["stopped"] = False
                    B.save_meta(self.sid, meta)
                    op, got, did = B._session_op_lock(self.sid), [], []
                    waiting, real = threading.Event(), B._session_op_lock
                    def lock(sid):
                        if threading.current_thread() is t:
                            waiting.set()
                        return real(sid)
                    t = threading.Thread(target=lambda: got.append(self.post(path, body, "bob")), daemon=True)
                    with mock.patch.multiple(B, _session_op_lock=lock, guest_gate_missing=lambda *a: False,
                                             guest_text_sent=lambda *a: True, _stop_session_locked=lambda s: did.append("stop"),
                                             send_message=lambda *a, **k: did.append("text"),
                                             # the last thing before its lock: past every check at the door
                                             checked_note=lambda s: B.chat_record_add(s) if downgraded else None):
                        with op:
                            t.start()
                            self.assertTrue(waiting.wait(5))
                            if downgraded and path == "stop":
                                B.chat_record_add(self.sid)
                        t.join(5)
                    self.assertEqual((got[0][0] == 403, len(did)), (downgraded, 0 if downgraded else 1), got)

    def test_the_window_closed_leaves_it_as_it_was(self):
        self.screen_ended(confirmed=(), shared_with=["bob"], shared_read=["carol"])
        def closed(loc, **k):
            raise B.UnlockRequired("closed", "host")
        with mock.patch.object(B, "require_unlock_if_outside_sandbox", closed), self.assertRaises(B.UnlockRequired):
            self.resume()
        meta = B.load_meta(self.sid)
        self.assertEqual((meta["stopped"], meta["shared_with"], B.chat_is(self.sid)), (True, ["bob"], False))

    SHARES = {"nobody": ((), {"shared_with": [], "shared_read": []}),
              "a co-worker": (("bob",), {"shared_with": ["bob"], "shared_read": []}),
              "a reader": ((), {"shared_with": [], "shared_read": ["carol"]}),
              "a co-worker of its screen": ((), {"shared_with": ["bob"], "shared_read": []})}

    def ways(self):
        """{way: resumes the ended chat by it, the id it runs under or None}."""
        def with_req(resume, **req):
            def go():
                with contextlib.ExitStack() as st:
                    for name, value in {"unlock_key": None, **req}.items():
                        st.enter_context(mock.patch.object(B._REQ, name, value, create=True))
                    return resume()
            return go
        def wake(**kw):
            return B._wake_for_talkto(self.sid, B.load_meta(self.sid), **kw)
        def due():
            sent = []
            with mock.patch.multiple(B, _wait_prompt=lambda *a, **k: True, _task_push_due=lambda *a: None,
                                     send_message_waking=lambda sid, *a, **k: sent.append(sid)):
                B._task_wake_at_until(self.sid, B.load_meta(self.sid), {"until": 1, "text": "x", "declared": True})
            return sent[0] if sent else None
        def delivered():
            with mock.patch.object(B, "_send_when_ready", lambda *a, **k: None):
                kind, sid = B.deliver(self.sid, "x", "⏰ AI座", "試し")
            return sid if kind == "woken" else None
        return {"the owner's ↻": lambda: self.resume()["id"], "a talkto": with_req(lambda: wake(wake_text="x", wake_origin="e" * 12)),
                "its 寝かせ date": with_req(due), "a notice": with_req(delivered),
                "an extension's wait": with_req(wake, ext_unlock_exempt=True),
                "root's tool": with_req(lambda: self.resume()["id"], root_cli=True, win_proxy=True)}

    def test_every_way_resumes_it_shared_or_not(self):
        for way, go in self.ways().items():
            got = {}
            for name, (confirmed, shares) in self.SHARES.items():
                with self.subTest(way=way, shared=name):
                    B._state_map_put(B.MAIL_CHAT_COWORK_PATH, self.sid, None)
                    self.ended(confirmed=confirmed, **shares)
                    if "screen" in name:
                        B.chat_record_remove(self.sid)
                        B.save_meta(self.sid, dict(B.load_meta(self.sid), chat=False))
                    self.unlocks.clear()
                    self.assertEqual(go(), self.sid)
                    meta = B.load_meta(self.sid)
                    got[name] = (bool(meta["stopped"]), B.mail_chat_is(self.sid), meta["preset"], meta["cwd"],
                                 meta["skip_permissions"], self.unlocks[:])       # the window asked for alike
                    modes = self.modes(self.sid)
                    self.assertEqual((modes["bob"], modes["carol"], modes["eve"]),
                                     {"nobody": (None, None, None), "a co-worker": ("write", None, None),
                                      "a reader": (None, "read", None)}.get(name, ("read", None, None)))
            self.assertEqual(len({repr(v) for v in got.values()}), 1, got)
            self.assertFalse(got["nobody"][0])

    def test_the_window_closed_stops_every_way_alike(self):
        def closed(loc, **k):
            raise B.UnlockRequired("closed", "host")
        for confirmed, shares in self.SHARES.values():
            self.ended(confirmed=confirmed, **shares)
            with mock.patch.object(B, "require_unlock_if_outside_sandbox", closed):
                self.assertIsNone(B._wake_for_talkto(self.sid, B.load_meta(self.sid)))
                self.assertEqual(B._wake_failure(), ("UnlockRequired", False))
            self.assertTrue(B.load_meta(self.sid)["stopped"])

    def test_by_the_route(self):
        self.ended(confirmed=(), shared_read=["carol"])
        body = json.dumps({"preset": "mail-tui", "resume": B.load_meta(self.sid)["claude_session_id"],
                           "replace_session": self.sid})
        with ThreadingHTTPServer(("127.0.0.1", 0), B.Handler) as server:
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
            try:
                for headers, status in (({"X-Aiza-Unlock-Key": "k" * 40, "X-Aiza-On-Behalf-Of": "carol"}, 403),
                                        ({"X-Aiza-Unlock-Key": "k" * 40}, 201)):
                    with self.subTest(headers=headers):
                        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                        conn.request("POST", "/sessions", body, {"Content-Type": "application/json", **headers})
                        r = conn.getresponse()
                        got = json.loads(r.read())
                        conn.close()
                        self.assertEqual(r.status, status, got)
                        self.assertEqual(bool(B.load_meta(self.sid).get("stopped")), status != 201)
            finally:
                server.shutdown()

    # ---- a co-worker's text to an ended one ----
    def conversation(self):
        d = self.mail / ".claude" / "projects" / "x"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{B.load_meta(self.sid)['claude_session_id']}.jsonl").write_text("{}\n")

    def asked(self):
        B._state_map_put(B.GATE_ASKED_PATH, self.sid, B.time.time())

    def send_resume(self, who="bob", **body):
        return self.post("resume", {"for_send": True, "cwd": "/etc", "resume": "x", "preset": "host-shell",
                                    "skip_permissions": False, "model": "x", **body}, who)

    def test_a_coworkers_text_resumes_it_and_goes_in(self):
        self.conversation()
        self.asked()
        self.ended(shared_with=["bob"], shared_read=["carol"])
        before = B.load_meta(self.sid)
        status, row = self.send_resume()
        self.assertEqual((status, row["id"], row["share_mode"] if "share_mode" in row else "write", row["send_only"]),
                         (201, self.sid, "write", True), row)
        self.assertLessEqual(set(row), B.VIEWER_ROW_WRITE)
        meta = B.load_meta(self.sid)
        for k in ("preset", "cwd", "skip_permissions", "claude_session_id", "label", "shared_with", "shared_read"):
            self.assertEqual(meta.get(k), before.get(k), k)              # nothing of it theirs to pick
        self.assertFalse(meta["stopped"])
        sent = []
        with mock.patch.multiple(B, _wait_prompt=lambda *a, **k: True, chat_send=lambda sid, text, **k: sent.append(text),
                                 chat_start_note_sent=lambda *a: None):
            got = self.post("messages", {"text": "続き", "wait_ready": True}, "bob")
        self.assertEqual(got[0], 202, got)
        self.assertTrue(sent[0].startswith("[共有の相手「bob」から"), sent)
        self.assertTrue(B.guest_turn_on(self.sid))
        self.assertEqual(self.post("stop", {}, "bob")[0], 403)          # no more than text, as before

    def test_who_and_what_does_not_resume_it(self):
        self.conversation()
        self.asked()
        self.ended(shared_with=["bob", "dave"], shared_read=["carol"])
        def refused(want, *a, **kw):
            got = self.send_resume(*a, **kw)
            self.assertEqual(got[0], want, got)
            self.assertTrue((B.load_meta(self.sid) or {"stopped": True})["stopped"])   # (of another place's kind: none)
            return got[1]
        for who in ("carol", "dave", "eve"):                            # read-only, never confirmed, a stranger
            refused(403, who)
        self.assertEqual(refused(403, for_send=False)["error"], B.MAIL_CHAT_SEND_ONLY)
        self.assertEqual(refused(403, for_send="yes")["error"], B.MAIL_CHAT_SEND_ONLY)
        with mock.patch.object(B, "_mail_chat_card_open", lambda sid: True):
            self.assertTrue(refused(409)["owner_prompt"])
        meta = B.load_meta(self.sid)
        for change in ({"archived": True}, {"preset": "mail-shell", "launch": "codex"}, {"preset": "mail-shell"}, {"preset": "claude-tui"},
                       {"launch": "codex"}, {"claude_session_id": "ffffffff-0000-0000-0000-000000000000"}):
            B.save_meta(self.sid, dict(meta, **change))                 # (the box can write its meta)
            refused(403)
        B.save_meta(self.sid, meta)
        B._state_map_put(B.GATE_ASKED_PATH, self.sid, None)
        self.assertEqual(refused(403)["error"], B.GUEST_NO_GATE)
        self.asked()
        B.unshare_session(self.sid, "bob")
        refused(403)

    def test_one_with_the_screen_is_not_a_coworkers_to_resume_unless_they_still_write(self):
        self.conversation()
        self.asked()
        for for_send in (True, False):
            self.screen_ended(confirmed=(), shared_with=["bob"], shared_read=[])
            status, body = self.send_resume(for_send=for_send)
            self.assertEqual((status, body["error"]), (403, B.MAIL_RESUME_READS))
            self.assertEqual((B.load_meta(self.sid)["stopped"], self.modes(self.sid)["bob"]), (True, "write"))
        self.screen_ended(confirmed=("bob",), shared_with=["bob"], shared_read=[])
        self.assertEqual(self.send_resume()[0], 201)
        self.assertEqual(self.modes(self.sid)["bob"], "write")

    def test_the_gate_over_a_resume(self):
        """Seen to ask in the run before, a co-worker's text goes in; never seen, or seen dead, it does not, whoever
        resumed it -- a dead one till its owner's own ↻, and then once it asks. (Dead and shared: the next test.)"""
        ways = self.ways()
        def missing():
            return B.guest_gate_missing(self.sid, B.load_meta(self.sid))
        for way, go in ways.items():
            for new_id in (False, True):
                with self.subTest(way=way, new_id=new_id):
                    for p in (B.GATE_ASKED_PATH, B.GATE_DEAD_PATH, B.GATE_CARRIED_PATH):
                        B._state_map_put(p, self.sid, None)
                    self.ended(shared_with=["bob"])
                    go()
                    self.assertTrue(missing())                          # never asked
                    B._state_map_put(B.GATE_ASKED_PATH, self.sid, 1)
                    self.ended(shared_with=["bob"])
                    go()
                    self.assertTrue(missing())                          # nor in the run before, only long ago
                    self.asked()
                    for _ in range(2):                                  # and again, no tool used in between
                        self.ended(shared_with=["bob"])
                        with mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                            sid = go()
                        self.assertFalse(B.guest_gate_missing(sid, B.load_meta(sid)))
                        self.assertEqual(sid != self.sid, new_id)
                        self.sid = sid
        for way, go in ways.items():                                    # seen dead, shared with nobody: started, still dead
            with self.subTest(way=way, dead=True):
                self.asked()
                B._state_map_put(B.GATE_DEAD_PATH, self.sid, B.time.time())
                B._state_map_put(B.MAIL_CHAT_COWORK_PATH, self.sid, None)
                self.ended(confirmed=(), shared_with=[])
                self.assertEqual(go(), self.sid)
                self.assertTrue(missing())
                self.asked()
                self.assertEqual(missing(), way != "the owner's ↻")

    def test_a_dead_gate_with_a_share_waits_for_its_owner(self):
        self.conversation()
        folders = {"folders": [{"id": "f1", "parent": None, "shared_with": ["bob"], "shared_read": []}], "assign": {self.sid: "f1"}}
        none = {"folders": [], "assign": {}}
        for name, confirmed, shares, doc in (
                ("co-worker", ("bob",), {"shared_with": ["bob"], "shared_read": []}, none),
                ("reader", (), {"shared_with": [], "shared_read": ["carol"]}, none),
                ("the host's record alone", ("bob",), {"shared_with": [], "shared_read": []}, none),
                ("a folder", (), {"shared_with": [], "shared_read": []}, folders)):
            B._state_map_put(B.MAIL_CHAT_COWORK_PATH, self.sid, None)
            for way, go in self.ways().items():
                with self.subTest(shared=name, way=way), mock.patch.object(B, "_folders_cached", lambda: doc):
                    self.asked()
                    B._state_map_put(B.GATE_DEAD_PATH, self.sid, 5)
                    self.ended(confirmed=confirmed, **shares)
                    if way == "the owner's ↻":
                        self.assertEqual(go(), self.sid)
                        self.assertEqual(B._state_map(B.GATE_DEAD_PATH), {})
                        continue
                    if way == "root's tool":
                        with self.assertRaisesRegex(ValueError, "持ち主が ↻ で"):
                            go()
                    else:
                        self.assertIsNone(go())
                        self.assertEqual(B._wake_failure(), (B.GATE_WAITS_OWNER, False))
                    self.assertTrue(B.load_meta(self.sid)["stopped"])
                    self.assertEqual(B._state_map(B.GATE_DEAD_PATH), {self.sid: 5})
        B._state_map_put(B.GATE_DEAD_PATH, self.sid, 5)
        self.ended(shared_with=["bob"])
        self.assertEqual(self.send_resume(), (409, {"error": B.GATE_WAITS_OWNER, "not_sent": True}))
        self.assertEqual(B.deliver(self.sid, "x", "⏰ AI座", "試し"), ("stopped", B.GATE_WAITS_OWNER))
        pushed = []
        with mock.patch.object(B, "_task_push_now", lambda sid, text: pushed.append(text)):
            B._task_wake_at_until(self.sid, B.load_meta(self.sid), {"until": 1, "text": "x", "declared": True})
        self.assertEqual(pushed, [f"寝かせの期限: x({B.GATE_WAITS_OWNER})"])

    def test_a_resume_that_fails_puts_the_gates_marks_back(self):
        """Its last steps come after the marks: the owner's ↻ failed there, and the dead one was forgotten."""
        paths = (B.GATE_ASKED_PATH, B.GATE_DEAD_PATH, B.GATE_CARRIED_PATH, B.PROMPT_SEEN_PATH)
        for new_id in (False, True):
            for dead in (5, None):
                with self.subTest(new_id=new_id, dead=dead):
                    self.asked()
                    B._state_map_put(B.GATE_DEAD_PATH, self.sid, dead)
                    B._state_map_put(B.GATE_CARRIED_PATH, self.sid, 3)
                    self.ended(shared_with=["bob"])
                    was = [B._state_map(p) for p in paths]
                    with mock.patch.object(B, "chat_start_mark", side_effect=OSError), \
                            mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id), self.assertRaises(OSError):
                        self.resume()
                    self.assertEqual([B._state_map(p) for p in paths], was)

    def test_a_turn_whose_hooks_were_not_heard_is_not_carried(self):
        self.conversation()
        now = B.time.time()
        for heard in (False, True):
            for new_id in (False, True):
                with self.subTest(heard=heard, new_id=new_id):
                    self.ended(shared_with=["bob"])
                    B.save_meta(self.sid, dict(B.load_meta(self.sid), created_ts=now - 100))
                    B._state_map_put(B.GATE_ASKED_PATH, self.sid, now - 50)
                    B._state_map_put(B.GUEST_TURN_PATH, self.sid, {"since": now - 20, "text": now - 20, "consumed": now - 19,
                                                                    "as_turn": True})
                    B._state_map_put(B.PROMPT_SEEN_PATH, self.sid, now - 10 if heard else now - 60)
                    if not heard:
                        self.assertEqual(self.send_resume()[1].get("error"), B.GUEST_NO_GATE)
                        self.assertTrue(B.load_meta(self.sid)["stopped"])
                    for _ in range(2):
                        self.ended(shared_with=["bob"])
                        with mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                            self.sid = self.resume()["id"]
                        self.assertEqual(B.guest_gate_missing(self.sid, B.load_meta(self.sid)), not heard)

    def test_a_stop_after_a_text_with_no_hook_due_changes_nothing(self):
        """Handed into the running turn, which then used no tool, or not taken before the stop: no hook was due, and
        what they could send before the stop they send after it. The next one is watched: taken as a turn with no
        hook heard, it is not carried on."""
        self.conversation()
        mine = lambda text: B.GUEST_NOTE.format(who="bob") + "\n" + text
        def line(kind, text, at):
            when = B.datetime.datetime.fromtimestamp(at, B.datetime.timezone.utc).isoformat().replace("+00:00", "Z")
            row = {"type": "queue-operation", "operation": "remove", "content": text} if kind == "handed in" else \
                {"type": "user", "message": {"role": "user", "content": text}}
            B._split_assistant_text_events((json.dumps(dict(row, timestamp=when)) + "\n").encode(), self.sid)
        watched = []
        def messages(text):
            with mock.patch.multiple(B, _wait_prompt=lambda *a, **k: True, chat_send=lambda *a, **k: None,
                                     chat_start_note_sent=lambda *a: None):
                return self.post("messages", {"text": text, "wait_ready": True}, "bob")
        for how in ("handed in", "not taken"):
            with self.subTest(how), mock.patch.object(B, "_guest_watch", lambda sid, *a: watched.append(sid)):
                watched.clear()
                for p in (B.GUEST_TURN_PATH, B.GATE_CARRIED_PATH, B.PROMPT_SEEN_PATH):
                    B._state_map_put(p, self.sid, None)
                now = B.time.time()
                self.ended(shared_with=["bob"])
                B.save_meta(self.sid, dict(B.load_meta(self.sid), stopped=False, created_ts=now - 100))
                B._state_map_put(B.GATE_ASKED_PATH, self.sid, now - 50)
                self.assertEqual(messages("一")[0], 202)
                if how == "handed in":
                    line(how, mine("一"), B.time.time())
                self.assertFalse(B.guest_gate_missing(self.sid, B.load_meta(self.sid)))
                self.ended(shared_with=["bob"])
                status, row = self.send_resume()
                self.assertEqual(status, 201, row)
                self.assertEqual(messages("二")[0], 202)
                self.assertEqual(watched, [])
                line("a turn", mine("二"), B.time.time())
                self.assertEqual(watched, [self.sid])
                self.ended(shared_with=["bob"])
                self.assertEqual(self.send_resume()[1].get("error"), B.GUEST_NO_GATE)

    def test_a_screen_only_by_the_switch_and_its_yes(self):
        self.ended(shared_with=["bob"])
        with mock.patch.object(B._REQ, "chat_shell", False, create=True):      # a resume that asks for no 会話だけ
            self.resume()
        self.assertTrue(B.mail_chat_is(self.sid))
        self.ended(shared_with=["bob"])
        with self.assertRaises(B.SwitchNeedsConfirm):
            B.chat_switch(self.sid, "tui")
        self.assertTrue(B.mail_chat_is(self.sid))
        self.assertEqual(self.modes(self.sid)["dave"], None)
        with mock.patch.object(B, "_accept_workspace_trust_if_shown", lambda *a, **k: None):
            new = B.chat_switch(self.sid, "tui", confirmed=["bob"])
        self.assertFalse(B.mail_chat_is(new["id"]))
        self.assertEqual(self.modes(new["id"])["bob"], "write")

    def test_not_shared_as_before(self):
        self.ended(confirmed=())
        self.assertEqual(self.resume()["id"], self.sid)


if __name__ == "__main__":
    unittest.main()
