"""発言を消す (the deployment notes, 2026-11-29): the text work (bin/aiza-redact), a
session's files and its Claude Code log (now, or before it is resumed), the
lines after a message, and the tree's history. The words in here are made up.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
REPL = "(利用者の依頼で削除)"


def load_tool():
    loader = importlib.machinery.SourceFileLoader("aiza_redact_t", str(ROOT / "bin" / "aiza-redact"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_redact_t", loader))
    loader.exec_module(mod)
    return mod


R = load_tool()
SIG = "Eu8BCkYIDRgCKkB" + "A" * 120      # a thinking block's signature (base64)
IMG = "iVBORw0KGgoAAAANSUhEUg" + "Q" * 200  # an image's data

KEY = "sk-fake-" + "Ab3dEf6h" * 5     # what a pasted key looks like: one long word


class ToolTest(unittest.TestCase):
    def test_lines_with_a_word_go_the_others_stay(self):
        m = R.Matcher(keywords=["ひみつ"])
        self.assertEqual(m.text("一行目\nここにひみつがある\n三行目"), (f"一行目\n{REPL}\n三行目", 1))
        self.assertEqual(m.text("関係ない"), ("関係ない", 0))
        whole = R.Matcher(whole=["消す文そのもの"])
        self.assertEqual(whole.text("  消す文そのもの\n"), (REPL, 1))

    def test_ids_signatures_and_images_are_never_touched(self):
        m = R.Matcher(keywords=["ABC", "ひみつ"])
        row = {"type": "assistant", "uuid": "ABC-1", "sessionId": "ABC",
               "message": {"content": [
                   {"type": "thinking", "thinking": "ひみつを考える", "signature": SIG + "ABC"},
                   {"type": "image", "source": {"type": "base64", "data": IMG + "ABC"}},
                   {"type": "tool_use", "id": "toolu_ABC", "input": {"command": "echo ひみつ"}},
                   {"type": "text", "text": "TOKENABC" + "x" * 30}]},
               "wireToolInputs": {"toolu_ABC": {"command": "grep ひみつ"}}}
        out, n = m.value(row)
        c = out["message"]["content"]
        self.assertEqual(c[0], {"type": "thinking", "thinking": REPL, "signature": SIG + "ABC"})   # text only
        self.assertEqual(c[1]["source"]["data"], IMG + "ABC")
        self.assertEqual(c[2]["input"]["command"], REPL)
        self.assertEqual(c[2]["id"], "toolu_ABC")
        self.assertEqual(c[3]["text"], "TOKENABC" + "x" * 30)   # one word without spaces: a token, left
        self.assertEqual(out["wireToolInputs"], {"toolu_ABC": {"command": REPL}})
        self.assertEqual((out["uuid"], out["sessionId"]), ("ABC-1", "ABC"))
        self.assertEqual(n, 3)

    def test_a_key_pasted_alone_goes(self):
        """A message that is one long unbroken word: gone wherever it is text, alone or one line of more; an id,
        a hash, a signature or an image of the same letters stays."""
        for m in (R.Matcher(whole=[KEY]), R.Matcher(lines=[KEY]), R.Matcher(keywords=[KEY])):
            row = {"type": "user", "uuid": "u", "message": {"role": "user", "content": KEY}, "lastPrompt": KEY,
                   "toolUseResult": {"file": {"content": KEY, "base64": KEY}}, "requestDigest": KEY, "blockHashes": [KEY],
                   "message2": {"content": [{"type": "text", "text": f"  {KEY}\n"}, {"type": "text", "text": f"これです\n{KEY}\n以上"},
                                            {"type": "thinking", "thinking": KEY, "signature": KEY},
                                            {"type": "tool_use", "id": KEY, "input": {"api_key": KEY, "command": f"TOKEN={KEY}"}},
                                            {"type": "tool_result", "content": [KEY, IMG]}]}}
            got, n = m.value(row)
            self.assertEqual((got["message"]["content"], got["lastPrompt"], got["toolUseResult"]["file"]["content"]), (REPL,) * 3)
            self.assertEqual((got["toolUseResult"]["file"]["base64"], got["requestDigest"], got["blockHashes"]), (KEY, KEY, [KEY]))
            c = got["message2"]["content"]
            self.assertEqual((c[0]["text"].strip(), c[1]["text"]), (REPL, f"これです\n{REPL}\n以上"))
            self.assertEqual((c[2]["thinking"], c[2]["signature"], c[3]["id"]), (REPL, KEY, KEY))
            self.assertEqual(c[3]["input"], {"api_key": REPL, "command": REPL})
            self.assertEqual(c[4]["content"], [REPL, IMG])

    def test_what_is_under_a_kept_key_stays_whole(self):
        """A tree node's links, a chat's message keys, a file's path: the same words there are names, not text."""
        for word in (KEY, "消す長い一行です"):
            row = {"id": word, "session": word, "path": word, "cwd": word, "links": {"session": word, "url": word, "issue": {"title": word}, "docs": [word, {"ref2": word}]},
                   "msg": {"key": word, "args": {"s": word}}, "members": [word], "parent": {"text": word}, "deploy": {"repo": word, "sha": word},
                   "filePath": word, "file_path": word, "worktreePath": word, "gitCommit": {"sha": word},
                   "file": {"filePath": word, "content": word, "numLines": 1}}
            got, n = R.Matcher(whole=[word], lines=[word], keywords=[word]).value(row)
            self.assertEqual(n, 1)
            self.assertEqual(got, dict(row, file={"filePath": word, "content": REPL, "numLines": 1}))
            self.assertEqual(R.Matcher(whole=[word]).value({"file": word}), ({"file": word}, 0))

    def test_a_long_word_that_only_holds_it_by_chance_stays(self):
        uid = "11111111-2222-4333-8444-555555555555"
        m = R.Matcher(whole=["/home/u/project/folder/a", uid, KEY], lines=["/home/u/project/folder/a", "word"])
        for s in ("/home/u/project/folder/a/deeper.txt", "x" + KEY, KEY + "x", "password-word-word-word-word"):
            self.assertEqual(m.text(s), (s, 0))
        self.assertEqual(m.value({"leafUuid": uid, "conversation": uid, "text": uid})[0],
                         {"leafUuid": uid, "conversation": uid, "text": REPL})      # an id only where text goes

    def test_after_a_slash_only_what_looks_like_a_key_goes(self):
        for x in (KEY, "Ab3-dE6_gH9k-Lm2nP5_qR8sT1", "0123456789abcdef0123456789abcdef"):
            self.assertEqual(R.Matcher(whole=[x]).text(f"https://example.com/services/{x}"), (REPL, 1))
        for x in ("aiza-fork-text-2026-12-26", "Report-2026-12-26-Final", "documentation-pages", "11111111-2222-4333-8444-555555555555"):
            self.assertEqual(R.Matcher(whole=[x]).text(f"/home/u/work/{x}"), (f"/home/u/work/{x}", 0))
            self.assertEqual(R.Matcher(whole=[x]).text(f"/home/u/work/folder:{x}"), (REPL, 1))

    def test_a_diffs_lines_go_whatever_their_mark(self):
        for word, m in ((KEY, R.Matcher(whole=[KEY])), ("短い", R.Matcher(whole=["短い"])), ("消す長い一行です", R.Matcher(lines=["消す長い一行です"]))):
            hunk = {"oldStart": 1, "oldLines": 3, "newStart": 1, "newLines": 3, "lines": ["+" + word, "-" + word, " " + word, "+残す", "\\ No newline"]}
            got, n = m.value({"toolUseResult": {"structuredPatch": [hunk]}})
            self.assertEqual(n, 3)
            self.assertEqual(got["toolUseResult"]["structuredPatch"], [dict(hunk, lines=["+" + REPL, "-" + REPL, " " + REPL, "+残す", "\\ No newline"])])

    def test_the_second_copy_of_a_read_goes_too(self):
        """Claude Code keeps what Read gave twice: the tool_result, and toolUseResult.file.content."""
        row = {"parentUuid": "p", "type": "user", "message": {"role": "user", "content": [
                   {"tool_use_id": "t1", "type": "tool_result", "content": "1\t> 消す長い一行です\n2\t> 残す"}]},
               "uuid": "u", "timestamp": "2026-12-26T00:00:00.000Z", "toolUseResult": {"type": "text", "file": {
                   "filePath": "/w/消す長い一行です.md", "content": "> 消す長い一行です\n> 残す", "numLines": 2, "startLine": 1, "totalLines": 2}},
               "links": ["消す長い一行です"], "file": "消す長い一行です"}
        out, n, _, _ = R.redact_jsonl((json.dumps(row, ensure_ascii=False) + "\n").encode(), R.Matcher(lines=["消す長い一行です"]))
        got = json.loads(out)
        self.assertNotIn("消す", got["message"]["content"][0]["content"])
        second = got["toolUseResult"]["file"]["content"]       # (the mark itself gives way to the row's length)
        self.assertNotIn("消す", second)
        self.assertTrue(second.endswith("\n> 残す"), second)
        self.assertEqual((got["links"], got["file"]), (row["links"], row["file"]))       # strings of a kept key, as before
        self.assertEqual((got["uuid"], got["timestamp"]), ("u", row["timestamp"]))

    def test_rows_keep_their_length_and_time(self):
        rows = [{"timestamp": "2026-11-29T10:00:00Z", "message": {"content": "前のひみつ"}},
                {"timestamp": "2026-11-29T13:00:00Z", "message": {"content": "あとのひみつ、長い行です。" * 3}},
                {"timestamp": "2026-11-29T13:01:00Z", "message": {"content": "ひみつ"}}]
        data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode() + b'{"partial'
        m = R.Matcher(keywords=["ひみつ"])
        new, n, old_ends, new_ends = R.redact_jsonl(data, m, R._iso("2026-11-29T12:20:00Z"))
        self.assertEqual(n, 2)
        out = new.split(b"\n")
        self.assertEqual(json.loads(out[0])["message"]["content"], "前のひみつ")    # before after_ts
        self.assertEqual(json.loads(out[1])["message"]["content"], REPL)
        self.assertIn(json.loads(out[2])["message"]["content"], (REPL, ""))     # too short for the text: ""
        self.assertEqual(out[-1], b'{"partial')                                  # still being written
        self.assertEqual(old_ends, new_ends)                                      # every line its length
        self.assertEqual(len(new), len(data))

    def test_offsets_map_when_a_line_could_not_keep_its_length(self):
        data = b'{"a": "x"}\n{"b": "\\u3072"}\n{"c": "z"}\n'
        m = R.Matcher(keywords=["\u3072"])
        new, n, old_ends, new_ends = R.redact_jsonl(data, m, keep_len=False)
        self.assertEqual(n, 1)
        self.assertEqual(R.map_offset(old_ends[1], old_ends, new_ends), new_ends[1])
        self.assertEqual(R.line_offset(2, new_ends), new_ends[1])


def load_backend():
    from test_shared_search import B
    return B


class BackendTest(unittest.TestCase):
    def setUp(self):
        self.B = load_backend()
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.sdir = t / "sessions" / "0123456789ab"
        self.sdir.mkdir(parents=True)
        self.proj = t / "projects"
        self.proj.mkdir()
        self.conv = "11111111-2222-4333-8444-555555555555"
        self.transcript = self.proj / f"{self.conv}.jsonl"
        self.rdir = t / "records" / "0123456789ab"
        self.rdir.mkdir(parents=True)
        self.log = t / "screen.log"
        self.calls = []
        self.tree = []
        p = [mock.patch.object(self.B, "session_dir", lambda sid, *a, **k: self.sdir),
             mock.patch.object(self.B, "REDACT_PENDING_DIR", t / "pending"),
             mock.patch.object(self.B, "_record_dir", lambda sid, meta: self.rdir),
             mock.patch.object(self.B, "_screen_log_path", lambda *a: self.log),
             mock.patch.object(self.B, "tree_call", lambda req: self.tree.append(req) or {"ok": True}),
             mock.patch.object(self.B, "_redact_mod", R)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)
        self.addCleanup(self.tmp.cleanup)
        T = 1795900000.0
        self.T = T
        ev = [{"seq": 1, "ts": T, "type": "user_message", "text": "前の話"},
              {"seq": 2, "ts": T + 10, "type": "user_message", "text": "消したい話です\nふたつめの行の話"},
              {"seq": 3, "ts": T + 20, "type": "agent_output", "text": "了解。\n消したい話ですね、と返す\n関係のない行"},
              {"seq": 4, "ts": T + 30, "type": "agent_output", "text": "まとめ: ふたつめ\n状態: 済み"}]
        (self.sdir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
        talk = [{"ts": T + 11, "id": "x1", "text": "talkto で 消したい話です を送る長い行"}, {"ts": T + 12, "id": "x2", "text": "ok"}]
        (self.sdir / "talkto_out.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in talk))
        self.talk_size = (self.sdir / "talkto_out.jsonl").stat().st_size
        (self.sdir / "talkto_out.jsonl.offset").write_text(str(self.talk_size))
        (self.sdir / "task.json").write_text(json.dumps({"state": "done", "text": "消したい話です を片付けた"}, ensure_ascii=False))
        self.log.write_text("$ echo 消したい話です\nother\n")
        tr = [{"type": "user", "timestamp": "2026-11-29T00:00:00Z", "message": {"role": "user", "content": "前の話"}},
              {"type": "user", "timestamp": self.iso(T + 10), "message": {"role": "user", "content": "消したい話です\nふたつめの行の話"}},
              {"type": "assistant", "timestamp": self.iso(T + 15), "message": {"content": [
                  {"type": "thinking", "thinking": "", "signature": SIG},
                  {"type": "text", "text": "了解。\n消したい話ですね、と返す\n関係のない行"}]}}]
        self.transcript.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in tr))
        self.tr_size = self.transcript.stat().st_size
        (self.rdir / "state.json").write_text(json.dumps({"convs": {self.conv: {"path": str(self.transcript), "off": self.tr_size, "line": 3}}}))
        (self.rdir / "record.jsonl").write_text(json.dumps({"k": "tool_use", "ts": T + 16, "input": "cat 消したい話です.txt"}, ensure_ascii=False) + "\n")
        self.meta = {"id": "0123456789ab", "preset": "claude-tui", "tmux_location": "container",
                     "claude_session_id": self.conv, "cwd": "/x", "record": 1}

    @staticmethod
    def iso(ts):
        import datetime
        return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    def events(self):
        return {e["seq"]: e for e in map(json.loads, (self.sdir / "events.jsonl").read_text().splitlines())}

    def test_a_message_whole_everywhere_it_went(self):
        out = self.B.redact_message("0123456789ab", dict(self.meta, alive=False), 2)
        self.assertFalse(out["waiting"])
        ev = self.events()
        self.assertEqual((ev[2]["text"], ev[2]["redacted"]), (REPL, True))
        self.assertEqual(ev[1]["text"], "前の話")                                    # before it
        self.assertEqual(ev[3]["text"].split("\n"), ["了解。", REPL, "関係のない行"])   # a line quoting it
        talk = (self.sdir / "talkto_out.jsonl").read_text()
        self.assertNotIn("消したい話", talk)
        self.assertEqual(len(talk.encode()), self.talk_size)                         # lengths kept: offset right
        self.assertEqual((self.sdir / "talkto_out.jsonl.offset").read_text(), str(self.talk_size))
        self.assertNotIn("消したい話", (self.sdir / "task.json").read_text())
        self.assertNotIn("消したい話", self.log.read_text())
        self.assertNotIn("消したい話", (self.rdir / "record.jsonl").read_text())
        tr = self.transcript.read_text()
        self.assertNotIn("消したい話", tr)
        self.assertIn("前の話", tr)
        self.assertIn(SIG, tr)                                                       # the signature as it was
        self.assertEqual(self.transcript.stat().st_size, self.tr_size)               # the record's cursor still right
        self.assertEqual(self.tree[0]["op"], "redact")
        self.assertEqual(self.tree[0]["session"], "0123456789ab")
        self.assertFalse((Path(self.tmp.name) / "pending" / f"{self.conv}.json").exists())

    def test_its_status_line_goes_with_it(self):
        # B25 (2026-12-05): the 状態 line's words in task.json are a piece of the
        # removed reply, not a whole line of it: they go too.
        (self.sdir / "meta.json").write_text(json.dumps(self.meta))
        ev = [{"seq": 1, "ts": self.T, "type": "agent_output", "text": "直しました\n状態: 済み — 図の色を直した"}]
        (self.sdir / "events.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ev))
        (self.sdir / "task.json").write_text(json.dumps({"state": "done", "text": "図の色を直した", "ts": self.T}, ensure_ascii=False))
        self.B.redact_message("0123456789ab", dict(self.meta, alive=False), 1)
        task = json.loads((self.sdir / "task.json").read_text())
        self.assertEqual((task["state"], task["text"]), ("done", REPL))

    def test_a_running_session_waits_until_its_resume(self):
        out = self.B.redact_message("0123456789ab", dict(self.meta, alive=True), 2)
        self.assertTrue(out["waiting"])
        self.assertIn("消したい話", self.transcript.read_text())                       # Claude is writing it
        pending = Path(self.tmp.name) / "pending" / f"{self.conv}.json"
        self.assertTrue(pending.exists())
        self.assertEqual(oct(pending.stat().st_mode & 0o777), "0o600")
        # the resume (_reset_for_resume / create_session) makes it first
        self.assertTrue(self.B._redact_pending_apply(self.conv))
        self.assertNotIn("消したい話", self.transcript.read_text())
        self.assertFalse(pending.exists())

    def test_roots_log_goes_through_the_root_tmux(self):
        meta = dict(self.meta, tmux_location="root", alive=False)
        with mock.patch.object(self.B, "tmux_exec", lambda loc, args, timeout=15: self.calls.append((loc, args))
                               or self.B.subprocess.CompletedProcess(args, 0, "", "")):
            out = self.B.redact_message("0123456789ab", meta, 2)
        self.assertEqual(self.calls[0][0], "root")
        self.assertEqual(self.calls[0][1][0], "run-shell")
        self.assertIn(self.B.REDACT_ROOT_TOOL, self.calls[0][1][1])
        self.assertIn(f"--spec {self.conv}.json", self.calls[0][1][1])
        self.assertTrue(out["waiting"])        # no .result: it stays for the next time
        self.assertIn("消したい話", self.transcript.read_text())   # not this user's to write

    def test_the_lines_after_it_to_choose_then_those(self):
        self.B.redact_message("0123456789ab", dict(self.meta, alive=False), 2)
        # the message itself is gone; its words come from the user then
        c = self.B.redact_candidates("0123456789ab", 2, ["ふたつめ"])
        self.assertEqual([(x["seq"], x["line"]) for x in c], [(4, 0)])
        out = self.B.redact_lines("0123456789ab", dict(self.meta, alive=False), [dict(c[0])])
        self.assertEqual(out["replaced"] >= 1, True)
        self.assertEqual(self.events()[4]["text"], f"{REPL}\n状態: 済み")
        # a line that changed since it was offered is left
        self.B.redact_lines("0123456789ab", dict(self.meta, alive=False), [{"seq": 4, "line": 1, "text": "違う文"}])
        self.assertEqual(self.events()[4]["text"], f"{REPL}\n状態: 済み")

    def test_a_collaborator_only_their_own_message(self):
        with self.assertRaises(PermissionError):
            self.B.redact_message("0123456789ab", dict(self.meta, alive=False), 2, by="bob")
        with self.assertRaises(LookupError):
            self.B.redact_message("0123456789ab", dict(self.meta, alive=False), 99)

    def test_terms(self):
        self.assertEqual(self.B.redact_terms("短い 長めの言葉です。あと", ["足す"]), ["長めの言葉です", "足す"])


class RootToolTest(unittest.TestCase):
    def test_root_tool_refuses_what_is_not_a_root_log(self):
        R2 = load_tool()
        with self.assertRaises(SystemExit):
            if os.geteuid() == 0:
                raise SystemExit("root: not run here")
            R2.cmd_root(["--user", "nobody", "--spec", "x.json"])


def load_store(data_dir):
    os.environ["AIZA_TREE_DIR"] = data_dir
    os.environ["AIZA_TREE_NOTIFY_HELPER"] = ""
    os.environ["AIZA_DISCORD_TREE_LINKS"] = os.path.join(data_dir, "discord-links.json")
    os.environ["AIZA_REDACT_TOOL"] = str(ROOT / "bin" / "aiza-redact")
    loader = importlib.machinery.SourceFileLoader("aiza_tree_store_r", str(ROOT / "bin" / "aiza-tree-store"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_tree_store_r", loader))
    loader.exec_module(mod)
    mod.notice_initialize()  # explicit initialization of this fictional fixture
    return mod


class TreeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.S = load_store(self.tmp.name)
        self.S.in_lab = lambda u: u in ("alice", "bob")
        self.S.notify_members = lambda *a: None

    def hist(self, nid):
        return self.S.handle("alice", {"op": "history", "id": nid})["history"]

    def test_one_history_row_by_its_writer_or_the_owner(self):
        n = self.S.handle("alice", {"op": "add", "title": "仕事", "visibility": "lab", "members": ["bob"]})["node"]
        self.S.handle("alice", {"op": "note", "id": n["id"], "text": "ここに消したいメモ"})
        row = [e for e in self.hist(n["id"]) if e["op"] == "note"][0]
        with self.assertRaises(PermissionError):
            self.S.handle("carol", {"op": "redact", "id": n["id"], "entry_ts": row["ts"]})
        r = self.S.handle("alice", {"op": "redact", "id": n["id"], "entry_ts": row["ts"]})
        self.assertGreaterEqual(r["replaced"], 1)
        h = self.hist(n["id"])
        self.assertNotIn("消したいメモ", json.dumps(h, ensure_ascii=False))
        last = h[-1]
        self.assertEqual((last["op"], last["user"], last["changes"]), ("redact", "alice", {"entry_ts": row["ts"]}))
        self.assertNotIn("消したいメモ", json.dumps(self.S.load(), ensure_ascii=False))

    def test_a_key_pasted_alone_in_the_tree(self):
        word = "reissue.code.of.the.lab.door-" + "4711" * 3     # (what looks like a key by its form is not taken as a note at all)
        n = self.S.handle("alice", {"op": "add", "title": "仕事", "links": {"session": "0123456789ab"}})["node"]
        self.S.handle("alice", {"op": "note", "id": n["id"], "text": word})
        row = [e for e in self.hist(n["id"]) if e["op"] == "note"][0]
        self.assertGreaterEqual(self.S.handle("alice", {"op": "redact", "id": n["id"], "entry_ts": row["ts"]})["replaced"], 1)
        self.assertNotIn(word, json.dumps([self.hist(n["id"]), self.S.load()]))
        # and by the session it is of
        self.S.handle("alice", {"op": "note", "id": n["id"], "text": word})
        self.S.handle("alice", {"op": "redact", "session": "0123456789ab", "match": {"whole": [word]}})
        self.assertNotIn(word, json.dumps([self.hist(n["id"]), self.S.load()]))
        self.assertEqual(self.S.load()[n["id"]]["links"]["session"], "0123456789ab")

    def test_a_sessions_words_in_the_nodes_it_holds(self):
        n = self.S.handle("alice", {"op": "add", "title": "仕事", "links": {"session": "0123456789ab"},
                                    "ball": {"kind": "person", "who": "alice", "text": "消したい話です を見て"}})["node"]
        other = self.S.handle("alice", {"op": "add", "title": "別", "ball": {"kind": "person", "who": "alice", "text": "消したい話です"}})["node"]
        self.S.handle("alice", {"op": "redact", "session": "0123456789ab", "match": {"keywords": ["消したい話"]}})
        nodes = self.S.load()
        self.assertEqual(nodes[n["id"]]["ball"]["text"], REPL)
        self.assertEqual(nodes[other["id"]]["ball"]["text"], "消したい話です")      # not that session's
        self.assertNotIn("消したい話", json.dumps(self.hist(n["id"]), ensure_ascii=False))

    def test_a_sessions_words_in_the_meetings_and_the_meeting_log(self):
        # 発表の形 (the deployment notes): what one erased leaves no copy on root's side --
        # a proxy answer (withdrawn too), one's own explanation in the root-only log, one's question
        h = self.S.handle
        self.S.in_lab = lambda u: u in ("alice", "bob")
        n = h("alice", {"op": "add", "title": "研究", "visibility": "lab", "links": {"session": "0123456789ab"}})["node"]
        mid = h("alice", {"op": "meet", "action": "new", "title": "会", "roots": [n["id"]]})["meeting"]["id"]
        q = h("bob", {"op": "meet", "action": "question", "meeting": mid, "node": n["id"], "text": "どう測った?", "to_maker": True})["question"]
        src = [{"kind": "session", "ref": "0123456789ab#1"}]
        h("alice", {"op": "meet", "action": "answer", "meeting": mid, "question": q["id"], "text": "消したい話で測った", "ai": True,
                    "proxy": True, "sources": src})
        h("alice", {"op": "meet", "action": "withdraw", "meeting": mid, "question": q["id"]})
        h("alice", {"op": "meet", "action": "answer", "meeting": mid, "question": q["id"], "text": "消したい話をもう一度", "ai": True,
                    "proxy": True, "sources": src})
        h("alice", {"op": "meet", "action": "question", "meeting": mid, "node": n["id"], "text": "消したい話は?"})
        h("alice", {"op": "meet", "action": "explained", "node": n["id"], "kind": "explain", "content": {"did": "消したい話をした"}})
        h("bob", {"op": "meet", "action": "explained", "node": n["id"], "kind": "explain", "content": {"did": "消したい話(bob の)"}})
        r = h("alice", {"op": "redact", "session": "0123456789ab", "match": {"keywords": ["消したい話"]}})
        self.assertGreaterEqual(r["replaced"], 5)
        with open(self.S.MEET_LOG) as f:
            log = f.read()
        self.assertNotIn("消したい話で測った", log)        # the withdrawn proxy answer's words
        self.assertNotIn("消したい話をした", log)          # one's own explanation
        self.assertIn("消したい話(bob の)", log)          # someone else's: not one's to erase
        meetings = json.dumps(self.S.load_meetings(), ensure_ascii=False)
        self.assertNotIn("消したい話をもう一度", meetings)
        self.assertNotIn("消したい話は?", meetings)
        self.assertIn("どう測った?", meetings)            # bob's question stays
        self.assertNotIn("消したい話", json.dumps(self.hist(n["id"]), ensure_ascii=False))

    def test_words_over_given_nodes_root_or_the_owner(self):
        n = self.S.handle("alice", {"op": "add", "title": "仕事", "ball": {"kind": "person", "who": "alice", "text": "語を含む文"}})["node"]
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "redact", "ids": [n["id"]], "match": {"keywords": ["語を含む"]}})
        self.S.handle("root", {"op": "redact", "ids": [n["id"]], "match": {"keywords": ["語を含む"]}})
        self.assertEqual(self.S.load()[n["id"]]["ball"]["text"], REPL)


if __name__ == "__main__":
    unittest.main()
