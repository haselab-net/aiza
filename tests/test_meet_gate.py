"""The meeting's routes and the passkey window (the deployment notes, the deployment notes): no file and no
word of a root or host chat by a browser without its window, through the real HTTP entrance -- the user's
browser with the window open, closed and lower, a devbox browser, someone else -- and the meeting going on
as before with it.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import unittest
from unittest.mock import patch

import test_voice_gate as vg
from test_meetings import ROOT as REPO, load
from test_voice_gate import B, BOX, DEVBOX, HOST, MAIL, OWN, ROOT, SHARED

NO_KEY = {}


class MeetGateTest(unittest.TestCase):
    unlockd, model, call, closed = (getattr(vg.VoiceGateTest, k) for k in ("unlockd", "model", "call", "closed"))

    def setUp(self):
        vg.VoiceGateTest.setUp(self)
        d = str(B.STATE_DIR)
        os.makedirs(d, exist_ok=True)
        self.S = load("aiza_tree_store_mg", REPO / "bin" / "aiza-tree-store",
                      {"AIZA_TREE_DIR": d, "AIZA_TREE_NOTIFY_HELPER": "", "AIZA_DISCORD_TREE_LINKS": os.path.join(d, "dl.json")})
        self.S.in_lab = lambda u: True
        self.S.notify_members = lambda *a: None
        me = self.me = B.getpass.getuser()

        def tree(req):
            try:
                return dict(self.S.handle(me, req), ok=True)
            except (LookupError, PermissionError) as e:
                raise ValueError(str(e))
        for k, v in {"tree_call": tree, "_meet_shown_seen": set(), "tree_translate": lambda *a: 0, "MEET_EXPLAIN": B.STATE_DIR / "meet-explain.json",
                     "viewer_lang": lambda: "ja"}.items():
            p = patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        for sid, sdir in self.dirs.items():
            (sdir / "outbox").mkdir()
            for f in ("a.png", "b.png"):
                (sdir / "outbox" / f).write_bytes(f"{f} of {sid}".encode())
        self.node = tree({"op": "add", "title": "研究", "visibility": "lab", "links": {"session": BOX}})["node"]["id"]

    def show(self, headers, sid, file="a.png", on=True):
        return self.call("POST", "/meet/show", headers, {"node": self.node, "session": sid, "file": file, "on": on})

    def deck(self, headers, *items):
        return self.call("POST", "/meet/deck", headers, {"node": self.node, "set": [{"session": s, "file": f} for s, f in items]})

    def up(self):
        n = next(n for n in self.S.handle(self.me, {"op": "list"})["nodes"] if n["id"] == self.node)
        return [(s["session"], s["file"]) for s in n.get("shows") or []]

    def file(self, headers, sid):
        """As the gateway reads it for a meeting (_meet_file): the status, and the bytes."""
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            conn.request("GET", f"/sessions/{sid}/files/a.png?meet=1", headers=headers)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def test_not_put_on_without_the_window(self):
        for headers in self.closed():
            for sid, tier in ((ROOT, "root"), (HOST, "host")):
                for status, out in (self.show(headers, sid), self.deck(headers, (BOX, "a.png"), (sid, "a.png"))):
                    self.assertEqual((status, out.get("unlock_required"), out.get("tier")), (403, True, tier))
                status, out = self.call("GET", f"/meet/files?session={sid}", headers)
                self.assertEqual((status, out.get("unlock_required"), out.get("tier")), (403, True, tier))
            self.assertEqual(self.up(), [])
            self.assertEqual(self.show(headers, BOX)[0], 200)            # a devbox chat's: as before
            self.assertEqual(self.deck(headers)[0], 200)

    def test_an_owner_said_is_no_way_round(self):
        for headers in self.closed():
            for sid, tier in ((ROOT, "root"), (HOST, "host")):
                for owner in ("bob", self.me, "", None, 5, True, ["bob"], {"a": 1}):
                    body = {"node": self.node, "session": sid, "file": "a.png", "on": True, "owner": owner}
                    status, out = self.call("POST", "/meet/show", headers, body)
                    self.assertEqual((status, out.get("unlock_required"), out.get("tier")), (403, True, tier), owner)
                    self.assertEqual(self.up(), [])
                for owner in (5, True, ["bob"], {"a": 1}):      # the choice reads it: another's name, or refused
                    status, _ = self.call("POST", "/meet/deck", headers,
                                          {"node": self.node, "set": [{"session": sid, "file": "a.png", "owner": owner}]})
                    self.assertIn(status, (400, 403), owner)
                    self.assertEqual(self.up(), [])
        self.tier = "root"
        self.assertEqual(self.call("POST", "/meet/show", OWN, {"node": self.node, "session": ROOT, "file": "a.png", "owner": "bob"})[0], 200)
        self.assertEqual(self.up(), [(ROOT, "a.png")])

    def test_a_host_window_is_not_roots(self):
        self.tier = "host"
        self.assertEqual(self.show(OWN, HOST)[0], 200)
        self.assertEqual(self.deck(OWN, (HOST, "a.png"), (ROOT, "a.png"))[1]["tier"], "root")
        self.assertEqual(self.show(OWN, ROOT)[1]["tier"], "root")
        self.assertEqual(self.up(), [(HOST, "a.png")])

    def test_the_email_box_never(self):
        for tier in (None, "root"):
            self.tier = tier
            for status, out in (self.show(OWN, MAIL), self.deck(OWN, (MAIL, "a.png"))):
                self.assertEqual((status, "unlock_required" in out), (403, False))

    def test_not_for_someone_else(self):
        for sid in (BOX, ROOT):
            self.assertEqual(self.show(SHARED, sid)[0], 403)
            self.assertEqual(self.deck(SHARED, (sid, "a.png"))[0], 403)
        for path in ("/meet/figpick", f"/meet/explain?node={self.node}", "/meetings"):
            self.assertEqual(self.call("GET", path, SHARED)[0], 403)
        self.assertEqual(self.up(), [])

    def test_bad_requests_are_answered(self):
        for body in ({}, {"node": self.node, "session": 5}, {"node": self.node, "session": "bbbbbbbbbbb1", "file": "a.png"}):
            self.assertEqual(self.call("POST", "/meet/show", OWN, body)[0], 404)
        for v in (None, [5], "x", [{"session": None}]):
            self.assertIn(self.call("POST", "/meet/deck", OWN, {"node": self.node, "set": v})[0], (400, 404))

    def test_a_meeting_with_the_window_and_after_it_closes(self):
        self.assertEqual(self.deck(OWN, (ROOT, "a.png"), (HOST, "a.png"), (BOX, "a.png"))[0], 200)
        mid = B.tree_call({"op": "meet", "action": "new", "title": "会", "roots": [self.node]})["meeting"]["id"]
        B.tree_call({"op": "meet", "action": "start", "meeting": mid})
        want = [(ROOT, "a.png"), (HOST, "a.png"), (BOX, "a.png")]

        def screen():
            v = self.call("GET", f"/meet/{mid}/screen", NO_KEY)[1]       # the room's screen: no browser's key
            refs = [self.call("GET", f"/meet/{mid}/screen-file?node={self.node}&i={i}", NO_KEY)[1]
                    for i in range(len(v["nodes"][0]["shows"]))]
            return [(r["session"], r["file"]) for r in refs]
        self.assertEqual(screen(), want)
        self.assertEqual([self.file(OWN, s)[0] for s, _ in want], [200] * 3)
        self.tier = None                                                 # it closes in the middle of the meeting
        self.assertEqual(screen(), want)                                 # nothing is taken off
        self.assertEqual([self.file(OWN, s)[0] for s, _ in want], [403, 403, 200])
        self.assertEqual(self.deck(OWN, *reversed(want))[0], 200)        # what is up is put in order,
        self.assertEqual(self.up(), want[::-1])
        self.assertEqual(self.deck(OWN, (ROOT, "a.png"), (ROOT, "b.png"))[0], 403)      # nothing new comes on,
        self.assertEqual(self.up(), want[::-1])
        self.assertEqual(self.show(OWN, ROOT, on=False)[0], 200)         # and one goes
        self.assertEqual(self.deck(OWN, (BOX, "a.png"))[0], 200)
        self.assertEqual(self.deck(OWN, (ROOT, "a.png"))[0], 403)        # taken off, it is new again

    def test_what_the_rooms_screen_reads(self):
        """A root or host file is read with the window of the browser that asks: the room's screen has none, so
        it gets none, the presenter's window open or not (as it was before these checks)."""
        for tier in ("root", None):
            self.tier = tier
            for sid in (ROOT, HOST):
                for headers in (NO_KEY, DEVBOX, {"X-Aiza-Unlock-Key": ""}):
                    self.assertEqual(self.file(headers, sid)[0], 403)
            self.assertEqual(self.file(NO_KEY, BOX), (200, f"a.png of {BOX}".encode()))

    def test_a_sessions_own_ai_still_shows_its_file(self):
        self.tier = None
        B._REQ.unlock_key = ""
        self.assertEqual(B.tree_from_session(BOX, {"cmd": "meet_show", "file": "a.png"})[0], "ok")
        self.assertEqual(B.tree_from_session(ROOT, {"cmd": "meet_show", "file": "a.png", "id": self.node})[0], "ok")

    def test_the_ais_draft_and_picks_from_root_and_host(self):
        def item(host=False, seen=(), src=()):
            return {"ts": 5, "did": "ひみつ", "sources": [{"kind": "session", "ref": f"{s}#3"} for s in src],
                    "seen": {"lines": [], "sessions": {s: 1 for s in seen}}, **({"host": True} if host else {})}
        st = B.meet_state()
        st["items"][self.node] = {"summary": item(True, [BOX, HOST]), "detail": item(True, [], [ROOT]),
                                  "english": item(True), "explain": item(False, [BOX])}
        B.MEET_EXPLAIN.write_text(json.dumps(st))
        picks = [{"owner": self.me, "session": s, "file": f"{s}.png", "why": "w"} for s in (BOX, ROOT, HOST)] \
            + [{"owner": "bob", "session": ROOT, "file": "bobs.png", "why": "w"}]
        B._figpick_path().write_text(json.dumps({self.node: {"picks": picks, "ts": 1}, "n000000000001": {"picks": picks[1:2], "ts": 1}}))
        path = f"/meet/explain?node={self.node}"
        files = lambda ps: [p["file"] for p in ps]
        for headers in self.closed():
            out = self.call("GET", path, headers)[1]
            self.assertEqual(list(out["items"]), ["explain"])
            self.assertEqual(out["locked"], {"summary": {"ts": 5, "tier": "host"}, "detail": {"ts": 5, "tier": "root"},
                                             "english": {"ts": 5, "tier": "root"}})
            self.assertEqual(files(out["figpick"]["picks"]), [f"{BOX}.png", "bobs.png"])
            nodes = self.call("GET", "/meet/figpick", headers)[1]["nodes"]
            self.assertEqual({k: files(v["picks"]) for k, v in nodes.items()}, {self.node: [f"{BOX}.png", "bobs.png"]})
        self.tier = "host"
        out = self.call("GET", path, OWN)[1]
        self.assertEqual((sorted(out["items"]), sorted(out["locked"])), (["explain", "summary"], ["detail", "english"]))
        self.tier = "root"
        out = self.call("GET", path, OWN)[1]
        self.assertEqual((len(out["items"]), "locked" in out, len(out["figpick"]["picks"])), (4, False, 4))
        self.assertEqual(len(self.call("GET", "/meet/figpick", OWN)[1]["nodes"]), 2)

    def drafts(self, **items):
        st = B.meet_state()
        st["items"][self.node] = items
        B.MEET_EXPLAIN.write_text(json.dumps(st))

    def locked(self):
        return {k: v["tier"] for k, v in self.call("GET", f"/meet/explain?node={self.node}", OWN)[1].get("locked", {}).items()}

    def test_a_draft_of_a_chat_that_is_gone(self):
        gone, bobs = "bbbbbbbbbbb1", "bbbbbbbbbbb2"
        src = lambda sid, **k: {"kind": "session", "ref": f"{sid}#1", **k}
        seen = lambda *sids, **k: {"lines": [], "sessions": {s: 1 for s in sids}, **k}
        self.drafts(summary={"ts": 1, "host": True, "seen": seen(HOST, gone)},                         # its tier is not known
                    detail={"ts": 1, "host": True, "seen": seen(HOST), "sources": [src(gone)]},
                    english={"ts": 1, "host": True, "seen": seen(HOST, bobs, others=[bobs])},          # another's: none here
                    explain={"ts": 1, "host": True, "seen": seen(HOST), "sources": [src(bobs, owner="bob")]},
                    why={"ts": 1, "host": True, "seen": seen(HOST, ROOT, others=[ROOT])})              # said another's, one's own
        self.tier = "host"
        self.assertEqual(self.locked(), {"summary": "root", "detail": "root", "why": "root"})
        self.tier = None
        self.assertEqual(self.locked(), {"summary": "root", "detail": "root", "english": "host", "explain": "host", "why": "root"})
        self.tier = "root"
        self.assertEqual(self.locked(), {})

    def test_the_tier_written_is_the_least(self):
        seen = {"lines": [], "sessions": {HOST: 1}}
        self.drafts(summary={"ts": 1, "host": True, "tier": "root", "seen": seen}, detail={"ts": 1, "host": True, "tier": "host", "seen": seen},
                    english={"ts": 1, "host": True, "tier": "host", "seen": {"sessions": {ROOT: 1}}},
                    explain={"ts": 1, "host": True, "tier": ["x"], "seen": seen})
        self.tier = "host"
        self.assertEqual(self.locked(), {"summary": "root", "english": "root", "explain": "root"})

    def test_what_a_draft_was_made_from_stays_in_its_tier(self):
        t = B.tree_call
        kid = {s: t({"op": "add", "title": s, "parent": self.node, "visibility": "lab", "links": {"session": s}})["node"]["id"] for s in (ROOT, HOST)}
        said, last = [], [1]
        words = lambda sid, limit=50: ([{"type": "user_message", "seq": i, "ts": float(i), "text": f"{sid} の{i}"}      # noqa: E731
                                        for i in range(1, last[0] + 1)], None)

        def claude(system, text, schema, host=False):
            said.append((host, text))
            return {"did": f"書いた{len(said)}", "why": "a", "found": "a", "open": "a", "sources": [], "points": ["a"]}

        def make(without=(), **k):
            nodes = [n for n in t({"op": "list"})["nodes"] if n["id"] not in [kid[s] for s in without]]
            self.assertTrue(B.meet_make({"node": self.node, "kind": "summary", **k}, nodes, self.me))
            return B.meet_state()["items"][self.node]["summary"]
        with patch.object(B, "events_page", words), patch.object(B, "_issue_claude", claude), \
                patch.object(B, "_meet_pick_after", lambda *a: None):
            it = make()
            self.assertIn(f"{ROOT} の1", said[-1][1])
            self.assertEqual((it["host"], it["tier"]), (True, "root"))
            last[0] = 2                                                  # more is said; root's chat is not under it now
            it = make(without=[ROOT])
            self.assertIn("書いた1\n書いた2", it["did"])
            self.assertNotIn(ROOT, it["seen"]["sessions"])
            self.assertEqual(it["tier"], "root")
            self.tier = "host"
            self.assertEqual(self.locked(), {"summary": "root"})
            it = make(without=[ROOT], fresh=True)                        # made again whole: host's words only
            self.assertEqual(it["tier"], "host")
            self.assertEqual(self.locked(), {})
            last[0] = 3
            self.assertEqual(make(without=[ROOT])["tier"], "host")
            it = make(without=[ROOT, HOST], fresh=True)                  # a devbox chat's only: no window
            self.assertEqual(("host" in it, "tier" in it), (False, False))

    def test_a_past_spans_chat_counts(self):
        node = {"id": self.node, "title": "試し", "trial": True, "owner": self.me, "links": {"session": HOST},
                "held": [{"owner": self.me, "session": ROOT, "from": 0, "to": 9}]}
        words = lambda sid, limit=50: ([{"type": "user_message", "seq": 1, "ts": 1.0, "text": sid}], None)      # noqa: E731
        got = {"did": "a", "why": "a", "found": "a", "open": "a", "sources": [], "points": ["a"]}
        with patch.object(B, "events_page", words), patch.object(B, "_issue_claude", lambda *a, **k: got), \
                patch.object(B, "_meet_pick_after", lambda *a: None):
            self.assertTrue(B.meet_make({"node": self.node, "kind": "summary"}, [node], self.me))
        it = B.meet_state()["items"][self.node]["summary"]
        self.assertEqual((list(it["seen"]["sessions"]), it["tier"]), ([HOST], "root"))      # named nowhere but in the tier
        self.tier = "host"
        self.assertEqual(self.locked(), {"summary": "root"})


if __name__ == "__main__":
    unittest.main()
