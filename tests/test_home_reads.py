"""自宅の PC (the deployment notes): its chats are handed to nobody who goes through them all -- the nightly
summaries, つなぐ's topics, the voice's list and reading out, the tree's names (the audit).

    python3 -m unittest discover -s tests -p 'test_home_reads.py' -v
"""
import importlib.machinery
import importlib.util
import json
import pathlib
import re
import subprocess
import tempfile
import time
import types
import unittest
from unittest import mock

import test_home_gate as G
from site_ext import needs_ext
from test_shared_search import B

ROOT = pathlib.Path(__file__).resolve().parent.parent
H, S, SECRET = "a" * 12, "b" * 12, "ひみつの名前"


def script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / path))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(m)
    return m


class Reads(G.Base):
    def setUp(self):
        super().setUp()
        B._home_dir_known.clear()
        self.addCleanup(B._home_dir_known.clear)
        for sid, m in self.metas.items():
            m["label"] = SECRET if sid == H else "ふつうの名前"
            m["created_ts"] = time.time()
            (self.root / sid / "meta.json").write_text(json.dumps(m))
            (self.root / sid / "events.jsonl").write_text(json.dumps({"type": "agent_output", "text": "本文" + sid}) + "\n")

    def tier(self, tier):
        p = mock.patch.object(B, "_open_window_tier", lambda: tier)
        p.start()
        self.addCleanup(p.stop)

    def names(self, walk):
        return sorted(d.name for d in walk())

    def test_the_walk_leaves_them_out(self):
        self.assertEqual(self.names(B.iter_session_dirs), [S, "c" * 12])
        self.assertEqual(self.names(B.home_session_dirs), [H])
        self.assertEqual(self.names(B.every_session_dir), [H, S, "c" * 12])

    def test_one_that_cannot_be_told_is_left_out_too(self):
        (self.root / S / "meta.json").write_text("{")
        self.assertNotIn(S, self.names(B.iter_session_dirs))
        self.assertIn(S, self.names(B.every_session_dir))

    def test_extensions_get_the_walk_without_them(self):
        src = (ROOT / "bin" / "aiza-backend").read_text(encoding="utf-8")
        self.assertIn('"iter_session_dirs": "iter_session_dirs"', src)
        # who sees them too, by name: a new one is thought over, and written here
        users, f = {}, None
        for line in src.splitlines():
            m = re.match(r"def (\w+)", line)
            f = m.group(1) if m else f
            for w in ("every_session_dir()", "home_session_dirs()", "_walk_session_dirs()"):
                if w in line and not line.startswith("def "):
                    users.setdefault(f, set()).add(w)
        self.assertEqual(set(users), {
            "iter_session_dirs", "home_session_dirs", "every_session_dir", "_home_end_chats", "_home_chat_sweep", "list_sessions",
            "_claude_session_labels", "_claude_session_last_locations", "search_events", "_task_check_once",
            "search_work"})      # the owner's own search too: one that needs the window is counted, not read (below)

    def test_the_search_by_work_counts_it_and_reads_it_in_the_window_only(self):
        def ask():
            for _ in range(100):
                r = B.search_work("ひみつの名前")
                if not r["building"]:
                    return r
                time.sleep(0.05)
            self.fail("still reading")
        with mock.patch.object(B, "tree_call", lambda req, **k: {"nodes": []}):
            self.tier(None)
            r = ask()
            self.assertGreaterEqual(r["locked"], 1)
            self.assertNotIn(H, json.dumps(r))
            self.assertNotIn(SECRET, json.dumps(r, ensure_ascii=False))
            self.tier("root")
            self.assertNotIn(SECRET, json.dumps(ask(), ensure_ascii=False))     # its name wants its owner's page too
            with mock.patch.object(B, "_home_window_open", lambda: True):
                self.assertIn(H, [h["session_id"] for h in ask()["hits"]])

    # N3
    def test_the_voice(self):
        asked = []
        with mock.patch.object(B, "load_task", lambda sid: {"state": "you", "text": "状態の文" + sid}), \
                mock.patch.object(B, "_open_window_tier", lambda: "host"), \
                mock.patch.object(B, "_voice_ask", lambda text, *a: asked.append(text) or
                                  json.dumps({"action": "read", "session": H, "full": True})):
            out = B.voice_command({"text": "読んで", "current": H})
            self.assertEqual(out["action"], "none")
            self.assertNotIn("read_text", out)
            self.assertEqual(len(asked), 1)
            self.assertIn("ふつうの名前", asked[0])
            for word in (SECRET, H):
                self.assertNotIn(word, asked[0])
            for brief in (False, True):
                with self.assertRaises(ValueError):
                    B.voice_summarize_session(H, brief)
            self.assertEqual(len(asked), 1)

    # N4
    def test_the_trees_names(self):
        held = [{"owner": "me", "session": s, "role": "lead", "from": 1} for s in (H, S)]
        node = {"id": "n000000000001", "title": "枝", "owner": "me", "held": held, "links": {"session": H},
                "helpers": [{"owner": "me", "session": H}]}

        def listed(**kw):
            with mock.patch.object(B, "tree_call", lambda r: {"user": "me", "nodes": [json.loads(json.dumps(node))]}), \
                    mock.patch.object(B, "usage_summary", lambda sid: None):
                return json.dumps([B.tree_list(**kw), B.tree_held_all()], ensure_ascii=False)
        for is_open, key in ((False, None), (False, "k"), (True, None)):
            self.request(key)
            self.window(is_open)
            self.tier("host" if is_open and key else None)
            for slim in (False, True):
                got = listed(slim=slim)
                self.assertNotIn(SECRET, got)
                self.assertIn(B.LOCKED_NAME, got)
        self.request("k")
        self.window()
        self.tier("host")
        self.assertIn(SECRET, listed())             # its owner's page with the window open
        with mock.patch.object(B, "tree_call", lambda r: {"nodes": [node]}), \
                mock.patch.object(B, "tree_node_of_session", lambda *a: node), mock.patch.object(B, "tree_home", lambda *a: node), \
                mock.patch.object(B.getpass, "getuser", lambda: "me"):
            code, said = B._tree_from_session(S, {"cmd": "history"})       # to a chat never
        self.assertEqual(code, "ok")
        self.assertIn("ふつうの名前", said)
        self.assertIn(B.HOME_LABEL, said)
        self.assertNotIn(SECRET, said)

    def test_the_board_takes_no_name_of_theirs(self):
        kept = []
        with mock.patch.object(B, "board_machines", lambda: ["winbox-a"]), \
                mock.patch.object(B, "_board_update", lambda apply: apply(kept)):
            for is_open in (True, False):
                self.window(is_open)
                with self.assertRaises(ValueError):
                    B.board_command("use", "winbox-a", "作業", session_id=H)
            self.assertEqual(kept, [])
            self.assertEqual(B.board_command("use", "winbox-a", "作業", session_id=S)["label"], "ふつうの名前")

    def test_a_locked_row_has_no_folder_and_no_registration(self):
        def row(place, **kw):
            return dict({"id": H, "label": SECRET, "tmux_location": place, "cwd": "/c/Users/x", "claude_cwd": "/c/Users/x/y"}, **kw)
        for status in ({"unlocked": False}, {"unlocked": True, "tier": "host"}):
            with mock.patch.object(B, "_unlockd_call", lambda *a, **k: status):
                home, host = B.redact_locked_sessions(
                    [row("ssh:home1", preset="claude-tui-home1", home_reg="r" * 8), row("host", preset="host-shell")], owner=True)
            self.assertNotIn("home_reg", home)
            for m in (home, host):
                self.assertEqual("/c/Users" in json.dumps(m), status["unlocked"], m)
                self.assertEqual(m.get("claude_ran", False), not status["unlocked"])

    # N1
    @unittest.skipUnless((ROOT / "bin" / "aiza-work-summary-nightly").exists(), "the study's parts are not in this copy")
    def test_the_nightly_summaries(self):
        home = self.root / "u"
        st = home / ".aiza-state" / "sessions"
        st.mkdir(parents=True)
        for sid in (H, S):
            (self.root / sid).rename(st / sid)
            m = json.loads((st / sid / "meta.json").read_text())
            (st / sid / "meta.json").write_text(json.dumps(dict(m, archived=True)))
        broken = st / ("d" * 12)
        broken.mkdir()
        (broken / "events.jsonl").write_text("{}\n")
        N, W = script("nightly", "bin/aiza-work-summary-nightly"), script("summary", "bin/aiza-work-summary")
        pw = types.SimpleNamespace(pw_dir=str(home), pw_name="u")
        self.assertEqual([pathlib.Path(x[1]).name for x in N.targets(pw, {"u": {H, S}})], [S])
        self.assertEqual([pathlib.Path(x[1]).name for x in N.label_targets(pw)], [S])
        o = json.loads((ROOT / "lib" / "work_summary_options.json").read_text())
        (st / H / "events.jsonl").write_text(json.dumps({"type": "user_message", "text": "本文" * 100}) + "\n")
        with mock.patch.object(W.subprocess, "run", side_effect=AssertionError("asked")):
            self.assertEqual(W.run_one(st / H, o), "skip")
            self.assertEqual(W.label_one(st / H), "skip")
        done = {"v": 1, "ts": 5.0, "table": o["version"], "summary": {
            "kind": o["kinds"][0], "steps": [], "made": [], "outputs": [], "outcome": o["outcomes"][0], "decisions": 0}}
        for sid in (H, S):
            (st / sid / W.OUT_NAME).write_text(json.dumps(done))
        with mock.patch.object(W.pathlib.Path, "home", lambda: home), mock.patch.object(W, "mail_root", lambda h: None):
            W.collect()
        rows = (home / ".aiza-state" / "research.jsonl").read_text()
        self.assertIn(S, rows)
        self.assertNotIn(H, rows)

    # N2
    @needs_ext("tsunagu")
    def test_the_topics_of_tsunagu(self):
        T = script("tsunagu_b", "ext/tsunagu/backend.py")
        for walk in (B.iter_session_dirs, B.every_session_dir):       # the walk leaves it out, and so does its own test
            T.api = types.SimpleNamespace(iter_session_dirs=walk, load_meta=B.load_meta, mail_presets=set())
            got = T.session_topics()
            self.assertIn("ふつうの名前", got)
            self.assertNotIn(SECRET, got)

    def test_null_asks_first(self):
        src = (ROOT / "bin" / "aiza-backend").read_text(encoding="utf-8")
        line = next(x for x in src.splitlines() if 'body["skip_permissions"]' in x)
        said = line.strip().rstrip(",").split("=", 1)[1]
        for body, want in (({}, None), ({"skip_permissions": None}, False), ({"skip_permissions": False}, False),
                           ({"skip_permissions": True}, True)):
            self.assertIs(eval(said, {"body": body}), want)
        self.assertIs(B._start_skips("claude-tui", None), True)
        self.assertIs(B._start_skips("claude-tui", False), False)


if __name__ == "__main__":
    unittest.main()
