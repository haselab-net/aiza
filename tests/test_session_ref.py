"""aiza-session: a session reads another it was pointed at (plan stage 14).

    python3 -m unittest discover -s tests -v
"""
import getpass
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B


SSH = "claude-tui-winbox-a"
ASKERS = ["claude-tui", "mail-tui", SSH, "host-shell", "root-shell"]
READS = ({"mode": "tail"}, {"mode": "grep", "q": "秘密"})


class SessionRefTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.me = getpass.getuser()
        self.metas = {}
        self.peer = {"sessions": [], "events": {}}
        self.peer_calls = []
        self.saved = {k: getattr(B, k) for k in ("load_meta", "session_dir", "_peer_call", "MAIL_TREE_PRESETS", "SESSIONS_DIR",
                                                 "HOST_SESSIONS_DIR", "MAIL_SESSIONS_DIR", "SREF_SUMMARIES", "subprocess")}
        B.load_meta = lambda sid: self.metas.get(sid)
        for name, place in (("SESSIONS_DIR", "devbox"), ("HOST_SESSIONS_DIR", "host"), ("MAIL_SESSIONS_DIR", "mail")):
            setattr(B, name, self.root / place)
        B.session_dir = lambda sid: next((self.root / p / sid for p in ("host", "mail") if (self.root / p / sid).is_dir()),
                                         self.root / "devbox" / sid)
        self.addCleanup(patch.stopall)
        patch.dict(B.SSH_MACHINES, {"winbox-a": {}}).start()
        patch.dict(B.TMUX_PRESETS, {SSH: {"location": "ssh:winbox-a"}}).start()
        B.MAIL_TREE_PRESETS = {"mail-tui", "mail-shell"}
        B.SREF_SUMMARIES = self.root / "summaries.json"

        def peer(req, timeout=30):
            self.peer_calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "sessions": self.peer["sessions"]}
            return {"ok": True, "events": self.peer["events"].get((req["owner"], req["session"]), [])}
        B._peer_call = peer

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def own(self, sid, preset="claude-tui", label="解析", events=()):
        store = {"mail-tui": "mail", "host-shell": "host", "root-shell": "host", SSH: "host"}.get(preset, "devbox")
        self.metas[sid] = {"id": sid, "preset": preset, "label": label,
                           "tmux_location": {"root-shell": "root", "host-shell": "host", SSH: "ssh:winbox-a"}.get(preset, "container")}
        d = self.root / store / sid
        d.mkdir(parents=True, exist_ok=True)
        (d / "events.jsonl").write_text("".join(json.dumps(dict(e, seq=i + 1)) + "\n" for i, e in enumerate(events)))

    def ask(self, ref, asker_preset="claude-tui", **kw):
        sid = "aaaaaaaaaa%02d" % (90 + ASKERS.index(asker_preset))
        self.own(sid, asker_preset)
        return B.session_ref_from_session(sid, dict({"ref": ref}, **kw))

    def test_tail_of_own_session(self):
        self.own("aaaaaaaaaa01", events=[{"type": "user_message", "text": "図を直して"},
                                         {"type": "tool", "text": "Edit: fig.py"},
                                         {"type": "agent_output", "text": "直しました"}])
        status, text = self.ask("aaaaaaaaaa01", mode="tail")
        self.assertEqual(status, "ok")
        self.assertIn("[利用者] 図を直して", text)
        self.assertIn("[AI] 直しました", text)

    def test_grep(self):
        self.own("aaaaaaaaaa01", events=[{"type": "agent_output", "text": "branch i12 に push"},
                                         {"type": "agent_output", "text": "別の話"}])
        status, text = self.ask("aaaaaaaaaa01", mode="grep", q="push")
        self.assertIn("i12", text)
        self.assertNotIn("別の話", text)

    def test_someone_elses_via_gateway(self):
        self.peer["sessions"] = [{"id": "bbbbbbbbbb01", "owner": "bob", "label": "bob の解析", "preset": "claude-tui"}]
        self.peer["events"][("bob", "bbbbbbbbbb01")] = [{"type": "agent_output", "text": "結果は表 2", "seq": 1}]
        status, text = self.ask("bob/bbbbbbbbbb01", mode="tail")
        self.assertEqual(status, "ok")
        self.assertIn("結果は表 2", text)
        self.assertEqual(self.peer_calls[-1], {"op": "events", "owner": "bob", "session": "bbbbbbbbbb01", "limit": 500})

    def test_not_shared_is_refused(self):
        status, text = self.ask("bob/bbbbbbbbbb01", mode="tail")
        self.assertEqual(status, "error")

    def test_mail_rules(self):
        self.own("aaaaaaaaaa02", preset="mail-tui", events=[{"type": "agent_output", "text": "x"}])
        self.assertEqual(self.ask("aaaaaaaaaa02", mode="tail")[0], "error")          # from outside the box
        self.assertEqual(self.ask("aaaaaaaaaa02", asker_preset="mail-tui", mode="tail")[0], "ok")
        self.assertEqual(self.ask("aaaaaaaaaa02", asker_preset="mail-tui")[0], "error")  # no summary
        self.peer["sessions"] = [{"id": "bbbbbbbbbb02", "owner": "bob", "preset": "mail-tui"}]
        self.assertEqual(self.ask("bob/bbbbbbbbbb02", asker_preset="mail-tui", mode="tail")[0], "error")

    def test_a_box_does_not_pass_for_another_place(self):
        """Its sessions' records are its own to write: whatever they say, it reads what a box may."""
        self.own("aaaaaaaaaa02", "mail-tui", events=[{"type": "agent_output", "text": "メールの秘密"}])
        self.own("aaaaaaaaaa03", "root-shell", events=[{"type": "agent_output", "text": "root の秘密"}])
        self.own("aaaaaaaaaa04", "host-shell", events=[{"type": "agent_output", "text": "ホストの秘密"}])
        self.own("aaaaaaaaaa05")
        for preset, loc in (("mail-tui", "container"), ("root-shell", "root"), ("host-shell", "host"), ("mail-shell", "root")):
            self.metas["aaaaaaaaaa05"].update(preset=preset, tmux_location=loc)
            for sid in ("aaaaaaaaaa02", "aaaaaaaaaa03", "aaaaaaaaaa04"):
                for how in READS + ({},):
                    status, text = B.session_ref_from_session("aaaaaaaaaa05", dict(how, ref=sid))
                    self.assertEqual(status, "error")
                    self.assertNotIn("秘密", text)
        # nor does one of the Email box's that says it is the devbox's open itself to it
        self.metas["aaaaaaaaaa02"].update(preset="claude-tui")
        self.assertEqual(self.ask("aaaaaaaaaa02", mode="tail")[0], "error")
        for sid in (None, "../x", "ffffffffffff"):              # no session, or not one here: as a box
            self.assertEqual(B.session_ref_from_session(sid, {"ref": "aaaaaaaaaa03", "mode": "tail"})[0], "error")

    def locked(self):
        """root's and the host's: one's own and another person's (said by their backend, or by the place alone)."""
        ev = [{"type": "agent_output", "text": "中の秘密", "seq": 1}]
        self.own("aaaaaaaaaa03", "root-shell", label="題の秘密", events=ev)
        self.own("aaaaaaaaaa04", "host-shell", label="題の秘密", events=ev)
        rows = {"bbbbbbbbbb03": {"locked_kind": "root", "tmux_location": "container"}, "bbbbbbbbbb04": {"locked_kind": "host"},
                "bbbbbbbbbb05": {"tmux_location": "root"}, "bbbbbbbbbb06": {"tmux_location": "host"},
                "bbbbbbbbbb07": {"locked_kind": "odd"}}
        self.peer["sessions"] = [dict(r, id=i, owner="bob", label="題の秘密", preset="root-shell") for i, r in rows.items()]
        self.peer["events"] = {("bob", i): ev for i in rows}
        return {"aaaaaaaaaa03": "root", "aaaaaaaaaa04": "host", "bob/bbbbbbbbbb03": "root", "bob/bbbbbbbbbb04": "host",
                "bob/bbbbbbbbbb05": "root", "bob/bbbbbbbbbb06": "host", "bob/bbbbbbbbbb07": "root"}

    def test_roots_and_the_hosts_by_who_asks(self):
        class SP:
            TimeoutExpired = TimeoutError

            @staticmethod
            def run(cmd, **kw):
                raise AssertionError("summed up")
        B.subprocess = SP
        for ref, kind in self.locked().items():
            for asker in ASKERS:
                ok = asker == "root-shell" or (asker == "host-shell" and kind == "host")
                for how in READS:
                    status, text = self.ask(ref, asker, **how)
                    self.assertEqual(status, "ok" if ok else "error", (ref, asker))
                    self.assertEqual("中の秘密" in text, ok)
                    if not ok:
                        self.assertNotIn("秘密", text)          # nor its name
                        self.assertIn("talkto", text)
                for mode in ({}, {"mode": "summary"}, {"mode": "x"}):
                    status, text = self.ask(ref, asker, **mode)
                    self.assertEqual(status, "error")
                    self.assertNotIn("秘密", text)

    def test_the_devboxs_and_sshs_are_still_read(self):
        for sid, preset in (("aaaaaaaaaa01", "claude-tui"), ("aaaaaaaaaa06", SSH)):
            self.own(sid, preset, events=[{"type": "agent_output", "text": "ふつう"}])
            for asker in ASKERS:
                self.assertIn("ふつう", self.ask(sid, asker, mode="tail")[1])

    def test_the_summaries_kept_before(self):
        self.locked()
        self.own("aaaaaaaaaa01")
        self.own("aaaaaaaaaa02", "mail-tui")
        old = {f"{self.me}/aaaaaaaaaa0{i}": {"seq": 1, "text": f"要約{i}", "ts": i} for i in (1, 2, 3, 4)}
        old.update({f"{self.me}/ffffffffffff": {"text": "無い"}, "bob/bbbbbbbbbb03": {"text": "ほか"}, "odd": [],
                    "bob/bbbbbbbbbb01": {"text": "後から", "open": True}})
        B.SREF_SUMMARIES.write_text(json.dumps(old))
        B.sref_summaries_tidy()
        kept = json.loads(B.SREF_SUMMARIES.read_text())
        self.assertEqual(sorted(kept), sorted([f"{self.me}/aaaaaaaaaa01", "bob/bbbbbbbbbb01"]))
        at = B.SREF_SUMMARIES.stat().st_ino
        B.sref_summaries_tidy()                                  # once
        self.assertEqual(B.SREF_SUMMARIES.stat().st_ino, at)
        B.SREF_SUMMARIES.unlink()
        B.sref_summaries_tidy()

    def test_one_record_that_cannot_be_read(self):
        """It goes, and the others are still told apart."""
        self.locked()
        self.own("aaaaaaaaaa01")
        load, logs = B.load_meta, []

        def broken(sid):
            if sid == "aaaaaaaaaa09":
                raise ValueError("half-written")
            return load(sid)
        B.SREF_SUMMARIES.write_text(json.dumps({f"{self.me}/aaaaaaaaaa0{i}": {"seq": 1, "text": f"要約{i}", "ts": i} for i in (9, 1, 3)}))
        with patch.object(B, "load_meta", broken), patch.object(B, "log", logs.append):
            B.sref_summaries_tidy()
        self.assertEqual(list(json.loads(B.SREF_SUMMARIES.read_text())), [f"{self.me}/aaaaaaaaaa01"])
        self.assertIn("3 -> 1", logs[0])
        self.assertIn("1 whose record could not be read", logs[0])
        self.assertNotIn("aaaaaaaaaa09", logs[0])

    def test_taking_on_a_locked_ones_work(self):
        self.locked()
        for ref in ("aaaaaaaaaa03", "bob/bbbbbbbbbb03"):
            with self.assertRaises(B.SrefShut):
                B._sref_target(None, ref, "summary")
        note = B._take_note({"title": "枝"}, None, "aaaaaaaaaa03", True)
        self.assertNotIn("aiza-session", note)
        self.assertIn("talkto", note)
        self.assertIn("aiza-session show x", B._take_note({"title": "枝"}, None, "x"))

    def test_summary_is_made_once(self):
        runs = []

        class R:
            returncode, stdout = 0, "目的: 図の修正"

        class SP:
            TimeoutExpired = TimeoutError

            @staticmethod
            def run(cmd, **kw):
                runs.append((cmd, kw["input"]))
                return R()
        B.subprocess = SP
        self.own("aaaaaaaaaa01", events=[{"type": "user_message", "text": "図を直して"}])
        self.assertIn("目的: 図の修正", self.ask("aaaaaaaaaa01")[1])
        self.assertIn("前に作ったもの", self.ask("aaaaaaaaaa01")[1])
        self.assertEqual(len(runs), 1)
        self.assertIn("--tools", runs[0][0])
        self.assertIn("図を直して", runs[0][1])

    def test_bad_ref(self):
        self.assertEqual(self.ask("../x")[0], "error")


class GatewayPeerTest(unittest.TestCase):
    """The gateway's peer socket: read-only, always on the caller's behalf."""

    def setUp(self):
        from test_gateway_login import G
        self.G = G
        self.calls = []
        self.saved = (G.backend_request, G.backend_socket_path_for, G.shared_sessions_for)

        class Resp:
            status = 200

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
        G.shared_sessions_for = lambda u: [{"id": "s", "owner": "bob"}]

    def tearDown(self):
        self.G.backend_request, self.G.backend_socket_path_for, self.G.shared_sessions_for = self.saved

    def test_events_on_behalf_of_caller(self):
        r = self.G.peer_handle("alice", {"op": "events", "owner": "bob", "session": "bbbbbbbbbb01", "limit": 9999})
        self.assertTrue(r["ok"])
        sock, method, path, headers = self.calls[0]
        self.assertEqual((sock, method), ("/run/bob.sock", "GET"))
        self.assertEqual(path, "/sessions/bbbbbbbbbb01/events/page?limit=500")
        self.assertEqual(headers["X-Aiza-On-Behalf-Of"], "alice")

    def test_rejects_bad_and_writes(self):
        for req in ({"op": "events", "owner": "bob", "session": "../x"},
                    {"op": "events", "owner": "Bob;", "session": "bbbbbbbbbb01"},
                    {"op": "events", "owner": "alice", "session": "bbbbbbbbbb01"},
                    {"op": "send", "owner": "bob", "session": "bbbbbbbbbb01"}):
            self.assertFalse(self.G.peer_handle("alice", req)["ok"], req)
        self.assertEqual(self.calls, [])

    def test_list(self):
        self.assertEqual(self.G.peer_handle("alice", {"op": "list"})["sessions"], [{"id": "s", "owner": "bob"}])

    def test_share_hint_names_the_caller_as_owner(self):
        added = []
        saved = self.G._add_share_hint
        self.G._add_share_hint = lambda owner, viewer: added.append((owner, viewer))
        try:
            self.assertTrue(self.G.peer_handle("alice", {"op": "share_hint", "viewer": "bob"})["ok"])
            self.assertTrue(self.G.peer_handle("alice", {"op": "share_hint", "viewer": "*"})["ok"])
            for bad in ("alice", "Bob;", "", None, ["bob"]):
                self.assertFalse(self.G.peer_handle("alice", {"op": "share_hint", "viewer": bad})["ok"], bad)
        finally:
            self.G._add_share_hint = saved
        self.assertEqual(added, [("alice", "bob"), ("alice", "*")])


if __name__ == "__main__":
    unittest.main()
