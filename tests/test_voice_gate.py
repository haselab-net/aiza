"""What the page's routes say of a chat behind the passkey window to a browser without it (the deployment notes,
the deployment notes): through the real HTTP entrance, as the user's browser with its window open and
closed, as a browser in the devbox (the user's login, another key), and as someone it is shared with.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B

BOX, MAIL, ROOT, HOST = "aaaaaaaaaaa1", "aaaaaaaaaaa2", "aaaaaaaaaaa3", "aaaaaaaaaaa4"
LOCKED = (MAIL, ROOT, HOST)
OWN, DEVBOX, SHARED = {"X-Aiza-Unlock-Key": "own"}, {"X-Aiza-Unlock-Key": "devbox"}, \
    {"X-Aiza-Unlock-Key": "own", "X-Aiza-On-Behalf-Of": "someone"}
GEN = "a" * 48
KINDS = {MAIL: "email", ROOT: "root", HOST: "host"}


def secret(sid):
    return [f"{word}-{sid}" for word in ("name", "note", "reply")]


class VoiceGateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        kept = set(B._host_ids)          # the chats made here are kept on the host: not so for the next test
        self.addCleanup(lambda: (B._host_ids.clear(), B._host_ids.update(kept)))
        root = Path(tmp.name)
        self.dirs = {BOX: root / "sessions" / BOX, MAIL: root / "mail" / ".aiza" / MAIL}
        self.dirs.update({s: root / "host" / s for s in (ROOT, HOST)})
        self.tier, self.verbs, self.asked, self.answer = "root", [], [], {}
        for sid, d in self.dirs.items():
            d.mkdir(parents=True)
            name, note, reply = secret(sid)
            (d / "meta.json").write_text(json.dumps({
                "id": sid, "label": name, "created_ts": time.time(), "shared_with": ["someone"], "shared_read": [],
                "preset": {MAIL: "mail-shell", ROOT: "root-shell", HOST: "host-shell"}.get(sid, "claude-chat"),
                "tmux_location": {MAIL: "host", ROOT: "root", HOST: "host"}.get(sid, "container")}))
            (d / "events.jsonl").write_text(json.dumps({"type": "agent_output", "text": reply}) + "\n")
        self.tasks = {s: {"state": "you", "text": secret(s)[1], "ts": 1} for s in self.dirs}
        nodes = [{"id": "n" + s, "title": "t", "owner": "me", "links": {"session": s}, "session_label": secret(s)[0],
                  "held": [{"owner": "me", "session": s, "label": secret(s)[0]}],
                  "helpers": [{"owner": "me", "session": s}], "ball": {"kind": "person"}} for s in self.dirs]
        fakes = {
            "STATE_DIR": root / "state", "SESSIONS_DIR": root / "sessions", "HOST_SESSIONS_DIR": root / "host",
            "MAIL_SESSIONS_DIR": root / "mail" / ".aiza", "MAILBOX": {"dir": root / "mail", "container_name": "m", "label": "M"},
            "session_roots": lambda: [root / "sessions", root / "host", root / "mail" / ".aiza"], "HOST_IS_SANDBOX": False,
            "MAIL_TREE_PRESETS": {"mail-tui", "mail-shell"},
            "_REQ": threading.local(), "_unlockd_call": self.unlockd, "_voice_ask": self.model,
            "load_task": lambda sid: self.tasks.get(sid), "_team_left": lambda s: None,
            "tree_call": lambda req: json.loads(json.dumps({"user": "me", "nodes": nodes, "teams": []})),
            "tree_translate": lambda n, u: 0, "tree_later": lambda n, u: None, "tree_folders": lambda n, u: None,
            "tree_lab_users": lambda: [], "usage_summary": lambda s: None,
            "load_forks": lambda: {s: {"parent": BOX, "seq": 1, "ts": 1} for s in LOCKED},
            "_load_handoffs": lambda: [{"id": "h" + s, "from": BOX, "to": s, "head": secret(s)[2], "tracked": True,
                                        "turn_reply": {"text": secret(s)[2]}} for s in self.dirs if s != BOX],
        }
        for k, v in fakes.items():
            p = patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        B._voice_brief_cache.clear()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def unlockd(self, verb, tier=None, **f):
        self.verbs.append(verb)
        rank = {None: 0, "host": 1, "root": 2}
        mine = self.tier if getattr(B._REQ, "unlock_key", None) == "own" else None
        if verb == "status":
            return {"ok": True, "unlocked": bool(mine), "tier": mine}
        if not mine or rank[mine] < rank[tier]:
            return {"ok": False, "error": "locked"}
        return {"ok": True, "unlocked": True, "authorized": True, "tier": mine, "generation": GEN,
                "expires_at": int(time.time()) + 600}

    def model(self, text, tier=None):
        self.asked.append((text, tier))
        return json.dumps(self.answer if text.startswith("状態") else {"action": "say", "say": "要約: " + text})

    def call(self, method, path, headers, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            conn.request(method, path, None if body is None else json.dumps(body),
                         {"Content-Type": "application/json", **headers})
            res = conn.getresponse()
            return res.status, json.loads(res.read())
        finally:
            conn.close()

    def closed(self):
        """The browsers without the window: the user's own once it is closed, the devbox's while it is open."""
        for tier, headers in ((None, OWN), ("root", DEVBOX), ("root", {})):
            self.tier = tier
            self.asked.clear()
            self.verbs.clear()
            yield headers

    def assert_none_of(self, sids, said):
        said = json.dumps(said, ensure_ascii=False)
        for sid in sids:
            for word in secret(sid):
                self.assertNotIn(word, said)

    def test_summary_without_the_window(self):
        for headers in self.closed():
            for sid in LOCKED:
                for brief in (False, True):
                    status, out = self.call("POST", "/voice/summary", headers, {"session_id": sid, "brief": brief})
                    self.assertEqual((status, out["unlock_required"]), (403, True))
                    self.assert_none_of([sid], out)
            self.assertEqual(self.asked, [])                    # nor to the model
            self.assertEqual(self.call("POST", "/voice/summary", headers, {"session_id": BOX})[1]["full"], secret(BOX)[2])

    def test_summary_with_the_window(self):
        for sid in self.dirs:
            status, out = self.call("POST", "/voice/summary", OWN, {"session_id": sid})
            self.assertEqual((status, out["full"]), (200, secret(sid)[2]))
            if sid != BOX:                                      # the reply itself, never by the model
                self.assertEqual((out["say"], out["kind"]), (secret(sid)[2], KINDS[sid]))
                out = self.call("POST", "/voice/summary", OWN, {"session_id": sid, "brief": True})
                self.assertEqual(out, (200, {"say": "", "kind": KINDS[sid]}))
        self.assertEqual(len(self.asked), 1)
        self.assert_none_of(LOCKED, self.asked)
        self.verbs.clear()
        self.assertEqual(self.call("POST", "/voice/summary", OWN, {"session_id": MAIL, "brief": True})[0], 200)
        self.assertNotIn("touch", self.verbs)                   # the page's own reading out: never extends it
        self.tier = "host"
        self.assertEqual(self.call("POST", "/voice/summary", OWN, {"session_id": MAIL})[0], 200)
        self.assertEqual(self.call("POST", "/voice/summary", OWN, {"session_id": ROOT})[0], 403)

    def test_a_long_one_is_read_from_its_beginning(self):
        """Not summed up, so its own words: the first 300 or so, to the end of a sentence; all of it when asked for."""
        def said(text, sid=ROOT, full=False):
            (self.dirs[sid] / "events.jsonl").write_text(json.dumps({"type": "agent_output", "text": text}) + "\n")
            self.answer = {"action": "read", "session": sid, "full": full}
            got = self.call("POST", "/voice/command", OWN, {"text": "読んで", "current": sid})[1]["read_text"]
            out = self.call("POST", "/voice/summary", OWN, {"session_id": sid})[1]
            self.assertEqual(out["full"], text[-6000:])
            if not full:
                self.assertEqual(out["say"], got)
            return got
        more, line = "\n続きは画面で。", "あ" * 39 + "。"
        for sid in LOCKED:
            self.assertEqual(said("初め。" + line * 500, sid), "初め。" + line * 7 + more)     # the reply's start, not the last 6000's
        self.assertEqual(said(line * 100, full=True), line * 100)
        self.assertEqual(said("あ" * 300), "あ" * 300)
        self.assertEqual(said("はい。" + "あ" * 330 + "。" + line), "はい。" + "あ" * 330 + "。" + more)   # not 「はい。」 alone
        self.assertEqual(said("あ" * 900), "あ" * 300 + more)
        self.assertEqual(said("あ" * 330 + "。"), "あ" * 330 + "。")                            # nothing left to see
        self.assertEqual(said("これです。\n```\n" + "x = 1\n" * 200 + "```\n" + line), "これです。\n``` ```\n" + line)
        self.assertFalse([t for t, _ in self.asked if not t.startswith("状態")])
        self.assertNotIn("ああ", str(self.asked))

    def test_summary_of_no_such_session(self):
        self.assertEqual(self.call("POST", "/voice/summary", OWN, {"session_id": "bbbbbbbbbbb1"})[0], 404)
        self.assertEqual(self.call("POST", "/voice/summary", OWN, {})[0], 400)

    def test_never_for_someone_else(self):
        for path, body in (("/voice/summary", {"session_id": BOX}), ("/voice/command", {"text": "x"})):
            self.assertEqual(self.call("POST", path, SHARED, body)[0], 403)
        for path in ("/tree", "/tree/held", "/handoffs", f"/sessions/{BOX}/forks", f"/desk/choices?session={BOX}",
                     f"/meet/files?session={BOX}"):
            self.assertEqual(self.call("GET", path, SHARED)[0], 403)
        self.assertEqual(self.asked, [])

    def test_command_without_the_window(self):
        for headers in self.closed():
            for sid in LOCKED:
                self.answer = {"action": "read", "session": sid, "full": False}
                status, out = self.call("POST", "/voice/command", headers, {"text": "読んで", "current": sid})
                self.assertEqual((status, out), (200, {"action": "none", "say": "解錠してください"}))
            self.assert_none_of(LOCKED, self.asked)
            self.assertIn(secret(BOX)[0], self.asked[0][0])
            self.assertIn(secret(BOX)[1], self.asked[0][0])
            self.told_only_the_kind()
            self.assertEqual({t for _, t in self.asked}, {None})

    def test_command_with_the_window(self):
        for tier in ("root", "host"):
            for sid in LOCKED:
                for full in (True, False):                      # a summary asked for: the reply itself
                    self.tier = tier
                    self.asked.clear()
                    self.answer = {"action": "read", "session": sid, "full": full}
                    out = self.call("POST", "/voice/command", OWN, {"text": "読んで", "current": sid})[1]
                    if (sid, tier) == (ROOT, "host"):
                        self.assertEqual(out, {"action": "none", "say": "解錠してください"})
                    else:
                        self.assertEqual(out["read_text"], secret(sid)[2])
                    self.assertEqual([t for _, t in self.asked], [tier])     # the command alone, no summary
                    self.assert_none_of(LOCKED, self.asked)
                    self.told_only_the_kind(current=sid)
        self.assertIn(secret(BOX)[0], self.asked[0][0])
        self.assertIn(secret(BOX)[1], self.asked[0][0])
        self.assertNotIn("touch", self.verbs)

    def told_only_the_kind(self, current=None):
        state = json.loads(self.asked[0][0].split("\n発話: ")[0].removeprefix("状態: "))
        rows = {r["id"]: r for r in state["sessions"]}
        for sid in LOCKED:
            self.assertEqual(rows[sid], {"id": sid, "name": B.LOCKED_KIND_NAMES[KINDS[sid]]})
        if current:
            self.assertEqual((state["current"], state["sessions"][0]["id"]), (current, current))

    def test_the_open_one_is_still_worked_on(self):
        for self.answer in ({"action": "interrupt", "session": ROOT}, {"action": "send", "session": ROOT, "text": "続けて"}):
            self.assertEqual(self.call("POST", "/voice/command", OWN, {"text": "今のを", "current": ROOT}), (200, self.answer))

    def test_the_kind_by_the_place(self):
        def kind(sid, **meta):
            return B.locked_kind(sid, dict(B.load_meta(sid), **meta))
        self.assertEqual([kind(s) for s in self.dirs], [None, "email", "root", "host"])
        # what its record says of itself does not make it less
        for preset in ("claude-chat", "claude", "shell"):
            self.assertEqual(kind(MAIL, preset=preset, tmux_location="container"), "email")
            self.assertEqual(kind(HOST, preset=preset, tmux_location="container"), "host")
        self.assertEqual(kind(ROOT, tmux_location="container"), "root")
        self.assertEqual(kind(BOX, tmux_location="ssh:home1"), "home")
        self.assertEqual(kind(BOX, tmux_location="ssh:gone-machine"), "locked")
        self.assertEqual(kind(BOX, preset="mail-shell"), "email")
        with patch.object(B, "HOST_IS_SANDBOX", True):          # the demo's host is its box
            self.assertIsNone(kind(HOST))

    def test_names_elsewhere(self):
        gets = ("/tree", "/tree/held", "/handoffs", f"/sessions/{BOX}/forks")
        for headers in self.closed():
            for path in gets:
                status, out = self.call("GET", path, headers)
                self.assertEqual(status, 200)
                self.assert_none_of(LOCKED, out)
            self.assertNotIn("touch", self.verbs)
            for path in ("/desk/choices", "/meet/files"):
                for sid in LOCKED:
                    self.assertEqual(self.call("GET", f"{path}?session={sid}", headers)[0], 403)
        self.tier = "root"
        for path in gets:
            out = json.dumps(self.call("GET", path, OWN)[1])
            for sid in LOCKED:
                self.assertIn(secret(sid)[0], out)

    def test_asking_for_a_fix_says_no_name(self):
        def ask(headers, sid):
            return self.call("POST", "/tree", headers, {"op": "fix", "id": "n1", "session": sid, "text": "直して"})[1]
        me = B.getpass.getuser()
        for need in ("archived", "busy"):
            nodes = [{"id": "n1", "title": "t", "owner": me, "links": {}, "held": [{"owner": me, "session": s} for s in self.dirs]}] \
                + [{"id": "b" + s, "title": "別の仕事", "owner": me, "links": {"session": s}, "ball": {"kind": "ai"}} for s in self.dirs]
            load = B.load_meta
            with patch.object(B, "tree_call", lambda req: {"user": me, "nodes": json.loads(json.dumps(nodes)), "teams": []}), \
                    patch.object(B, "load_meta", lambda sid: dict(load(sid), archived=need == "archived")):
                for headers in self.closed():
                    for sid in LOCKED:
                        out = ask(headers, sid)
                        self.assertEqual((out["need"], out["label"]), (need, "🔒"))
                    self.assertEqual(ask(headers, BOX)["label"], secret(BOX)[0])
                    self.assertNotIn("touch", self.verbs)
                self.tier = "host"
                self.assertEqual([ask(OWN, s)["label"] for s in (HOST, ROOT)], [secret(HOST)[0], "🔒"])
                self.tier = "root"
                for sid in self.dirs:
                    self.assertEqual((ask(OWN, sid)["need"], ask(OWN, sid)["label"]), (need, secret(sid)[0]))

    def closing(self):
        """The model, with the window closing while it thinks."""
        def ask(text, tier=None):
            got = self.model(text, tier)
            if text.startswith(self.closes_at):
                self.tier = None
            return got
        return patch.object(B, "_voice_ask", ask)

    def test_the_window_closing_during_a_summary(self):
        """Closed after the route's own look: the reply is not given."""
        self.closes_at = "["
        last = B._last_reply

        def closes(sid, *a):
            self.tier = None
            return last(sid, *a)
        with self.closing():
            with patch.object(B, "_last_reply", closes):
                for sid in LOCKED:
                    for brief in (False, True):
                        self.tier = "root"
                        status, out = self.call("POST", "/voice/summary", OWN, {"session_id": sid, "brief": brief})
                        self.assertEqual((status, out["unlock_required"], out["tier"]), (403, True, "root" if sid == ROOT else "host"))
                        self.assert_none_of([sid], out)
            self.assertEqual(self.asked, [])
            self.tier = "root"
            self.assertEqual(self.call("POST", "/voice/summary", OWN, {"session_id": BOX})[0], 200)

    def test_the_window_closing_during_a_command(self):
        for self.closes_at, answers in (("状態", ({"action": "read", "session": MAIL, "full": True},
                                                {"action": "read", "session": MAIL, "full": False},
                                                {"action": "list", "say": "一覧"})),):
            for self.answer in answers:
                self.tier = "root"
                with self.closing():
                    out = self.call("POST", "/voice/command", OWN, {"text": "読んで"})
                self.assertEqual(out, (200, {"action": "none", "say": "解錠してください"}))

    def test_deleted_chats(self):
        """Their record is gone: by the kind kept on the branch, and what was written to one needs root's window."""
        me, gone = "me", {"mail-tui": "host", "mail-shell": "host", "host-shell": "host", "root-shell": "root",
                          "claude-login-root": "root", "attach": "root", None: "root", "claude-chat": None, "codex-chat": None}
        held = [{"owner": me, "session": "cccccccccc%02d" % i, "label": f"名前{i}", **({"kind": k} if k else {})}
                for i, k in enumerate(gone)] + [{"owner": "bob", "session": "cccccccccc99", "kind": "root-shell"}]
        nodes = [{"id": "n1", "title": "t", "owner": me, "ball": {"kind": "person"}, "held": held}]
        rank = {None: 0, "host": 1, "root": 2}
        hs = [{"id": "h1", "from": BOX, "to": "cccccccccc00", "head": "渡した文", "tracked": True},
              {"id": "h2", "from": BOX, "to": BOX, "head": "箱の中", "tracked": True}]

        def names(headers):
            es = self.call("GET", "/tree/held", headers)[1]["held"]["n1"]
            return [e.get("label") for e in es]
        with patch.object(B, "tree_call", lambda req: {"user": me, "nodes": json.loads(json.dumps(nodes)), "teams": []}), \
                patch.object(B, "_load_handoffs", lambda: hs):
            for headers in self.closed():
                self.assertEqual(names(headers), [f"名前{i}" if p is None else "🔒" for i, p in enumerate(gone.values())] + [None])
                self.assertEqual([h["head"] for h in self.call("GET", "/handoffs", headers)[1]["handoffs"]], ["", "箱の中"])
            for self.tier in ("host", "root"):
                self.assertEqual(names(OWN), [f"名前{i}" if rank[p] <= rank[self.tier] else "🔒"
                                              for i, p in enumerate(gone.values())] + [None])
            self.assertEqual([h["head"] for h in self.call("GET", "/handoffs", OWN)[1]["handoffs"]], ["渡した文", "箱の中"])

    def test_the_branch_an_update_answers_with(self):
        me = B.getpass.getuser()
        node = {"id": "n1", "title": "t", "held": [{"owner": me, "session": s, "label": secret(s)[0]} for s in self.dirs]}
        with patch.object(B, "tree_call", lambda req: {"ok": True, "node": json.loads(json.dumps(node)), "nodes": []}):
            for headers in self.closed():
                for body in ({"op": "update", "id": "n1", "title": "t"}, {"op": "add", "title": "t"}, {"op": "untake", "id": "n1"},
                             {"op": "issue", "action": "ask", "id": "n1"}):
                    status, out = self.call("POST", "/tree", headers, body)
                    self.assertEqual(status, 200)
                    self.assertEqual([e["label"] for e in out["node"]["held"]], [secret(BOX)[0], "🔒", "🔒", "🔒"])
            self.tier = "root"
            self.assertEqual(self.call("POST", "/tree", OWN, {"op": "update", "id": "n1"})[1]["node"], node)

    def test_answers_that_carry_the_sessions_record(self):
        for headers in self.closed():
            with patch.object(B, "archive_session", lambda sid, on: B.load_meta(sid)), \
                    patch.object(B, "share_session", lambda sid, *a, **kw: B.load_meta(sid)), \
                    patch.object(B, "unshare_session", lambda sid, *a: B.load_meta(sid)):
                for act in ("archive", "unarchive", "share", "unshare"):
                    status, out = self.call("POST", f"/sessions/{MAIL}/{act}", headers, {"username": "someone"})
                    self.assertEqual((status, out["label"]), (200, "🔒"))
                    self.assertEqual(self.call("POST", f"/sessions/{BOX}/{act}", headers, {})[1]["label"], secret(BOX)[0])

    def test_the_lists_names_of_the_others(self):
        for headers in self.closed():
            B._REQ.unlock_key = headers.get("X-Aiza-Unlock-Key", "")
            row = {"id": BOX, "label": "x", "link": {"members": [{"id": MAIL, "label": secret(MAIL)[0]}, {"id": BOX, "label": "x"}],
                                                     "partner_label": secret(MAIL)[0]},
                   "spawned_by": {"id": ROOT, "label": secret(ROOT)[0]}}
            [out] = B.redact_locked_sessions([row], owner=True)
            self.assert_none_of(LOCKED, out)
            self.assertEqual(out["link"]["partner_label"], "🔒・x")


class ConductorTest(unittest.TestCase):
    """The conductor remembers its turns: one told of what a window guards does not answer without it."""

    def test_started_again_for_a_lower_window(self):
        class Proc:
            stdin = property(lambda self: self)
            stdout = property(lambda self: self)

            def poll(self):
                return None

            def write(self, s):
                raise OSError("enough")
        starts = []

        def start():
            starts.append(1)
            B._voice_proc, B._voice_turns, B._voice_tier = Proc(), 0, None
        saved = B._voice_proc, B._voice_turns, B._voice_tier
        self.addCleanup(lambda: [setattr(B, k, v) for k, v in zip(("_voice_proc", "_voice_turns", "_voice_tier"), saved)])
        B._voice_proc = None
        with patch.object(B, "_voice_start", start), patch.object(B, "_voice_stop", lambda: None):
            for tier, n in ((None, 1), ("host", 1), ("root", 1), ("host", 2), ("host", 2), (None, 3), (None, 3)):
                with self.assertRaises(RuntimeError):
                    B._voice_ask("x", tier)
                self.assertEqual(len(starts), n, tier)


if __name__ == "__main__":
    unittest.main()
