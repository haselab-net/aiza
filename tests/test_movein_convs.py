"""🧳 Desktop からの引っ越し 段2: conversations (the deployment notes; the 漏洩対策 audit and the
user's decision of 2026-12-11). Only projects/<name>/<uuid>.jsonl, its own folder's subagents/ and tool-results/,
and memory/<name>.md come in; a conversation is streamed through (a long line checked by its head and tail, never
held whole) and kept even when something in it looks like a secret (kind and line only); it goes into the devbox's
~/.claude/projects/<the name Claude Code uses for the AI座 folder picked>/ (never a name that came in), the folder
opened without following a link; one already there or a running session's is left out; a secret-looking one only
with its own confirmation; what was before the move never reaches the chat record (M1).

    python3 -m unittest tests.test_movein_convs -v
"""
import json
import os
import tempfile
import unittest
from pathlib import Path

from test_movein import tgz
from test_shared_search import B

U1 = "11111111-2222-4333-8444-555555555555"
U2 = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
U3 = "99999999-8888-4777-8666-555555555555"


def conv(text, cwd="/Users/tester/proj", extra=b""):
    lines = [{"type": "session-owner", "sessionId": U1},
             {"type": "user", "cwd": cwd, "sessionId": U1, "message": {"role": "user", "content": text}},
             {"type": "assistant", "cwd": cwd, "message": {"role": "assistant", "content": [{"type": "text", "text": "OK"}]}}]
    return b"".join(json.dumps(x, ensure_ascii=False).encode() + b"\n" for x in lines) + extra


class MoveInConvsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.saved = {n: getattr(B, n) for n in ("MOVEIN_DIR", "SANDHOME", "MOVEIN_CONVS", "iter_session_dirs", "load_meta",
                                                 "create_session")}
        B.MOVEIN_DIR = root / "state" / "movein"
        B.MOVEIN_CONVS = root / "state" / "movein-convs.json"
        B.SANDHOME = root / "sandhome"
        B.SANDHOME.mkdir()
        (B.SANDHOME / ".claude").mkdir()
        (B.SANDHOME / "proj" / ".git").mkdir(parents=True)
        (B.SANDHOME / "proj" / ".git" / "config").write_text(
            '[core]\n\tbare = false\n[remote "origin"]\n\turl = https://tok123@github.com/lab/proj.git\n')
        (B.SANDHOME / "other").mkdir()
        self.metas = {}
        B.iter_session_dirs = lambda: [Path(k) for k in self.metas]
        B.load_meta = lambda sid: self.metas.get(sid)
        self.claude = B.SANDHOME / ".claude"

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def receive(self, members):
        return B.movein_receive(tgz(members), rid="0" * 32, sha="f" * 64)

    def manifest(self, projects):
        return ("./manifest.json", json.dumps({"from": "desktop", "os": "mac", "projects": projects}).encode())

    def test_shapes_and_limits(self):
        r = self.receive([
            ("./projects/", None), ("./projects/-Users-tester-proj/", None),
            (f"./projects/-Users-tester-proj/{U1}.jsonl", conv("最初のお願いです\x07")),
            (f"./projects/-Users-tester-proj/{U1}/subagents/agent-a1.jsonl", b'{"x":1}\n'),
            (f"./projects/-Users-tester-proj/{U1}/tool-results/r.txt", b"out"),
            ("./projects/-Users-tester-proj/memory/MEMORY.md", b"- [x](x.md)\n"),
            ("./projects/-Users-tester-proj/memory/bad.md", b"password = abcdefghijklmnop\n"),
            ("./projects/-Users-tester-proj/notes.txt", b"x"),                  # not asked for
            ("./projects/-Users-tester-proj/../../x.jsonl", b"x"),
            (f"./projects/bad name/{U2}.jsonl", b"x"),
            (f"./projects/-Users-tester-proj/{U2}/subagents/a", ("link", "/etc/passwd")),
            (f"./projects/-Users-tester-proj/{U3}/subagents/orphan.jsonl", b"x"),   # no conversation of its own
            self.manifest([{"dir": "-Users-tester-proj", "cwd": "/Users/tester/proj\x1b[31m",
                            "remote": "https://user:pass@GitHub.com/lab/proj.git?access_token=zzz"}]),
        ])
        self.assertEqual(r["conversations"], 1)
        s = B.movein_summary()
        self.assertEqual(len(s["projects"]), 1)
        p = s["projects"][0]
        self.assertEqual(p["cwd"], "/Users/tester/proj[31m")              # control characters out
        self.assertEqual(p["remote"], "github.com/lab/proj")             # no user
        self.assertEqual(p["suggest"], "proj")                           # its .git/config's remote, token dropped
        self.assertEqual([c["id"] for c in p["convs"]], [U1])
        self.assertEqual(p["convs"][0]["title"], "最初のお願いです")
        self.assertEqual(p["convs"][0]["hits"], [])
        self.assertEqual([m["name"] for m in p["mems"]], ["MEMORY.md"])
        self.assertIn("projects/-Users-tester-proj/memory/bad.md", [f["path"] for f in s["flagged"]])
        why = {d["path"]: d["why"] for d in s["dropped"]}
        self.assertEqual(why["projects/-Users-tester-proj/notes.txt"], "頼んでいない物")
        self.assertIn(f"projects/-Users-tester-proj/{U3}/subagents/orphan.jsonl", why)
        self.assertTrue(any("bad name" in k for k in why))
        self.assertIn({"path": "proj", "remote": "github.com/lab/proj"}, s["folders"])
        self.assertNotIn(".claude", [f["path"] for f in s["folders"]])

    def test_a_long_line_and_a_secret_are_kept_by_kind_and_line(self):
        long_line = b'{"type":"user","x":"' + b"a" * (3 * 1024 * 1024) + b'sk-ant-' + b"B" * 30 + b'"}\n'
        body = conv("見て") + long_line + b'{"t":"ghp_' + b"c" * 36 + b'"}\n'
        self.receive([(f"./projects/-Users-tester-proj/{U1}.jsonl", body)])
        c = B.movein_summary()["projects"][0]["convs"][0]
        self.assertEqual(c["hits"], [{"kind": "Anthropic の鍵", "line": 4, "file": ""},
                                     {"kind": "GitHub のトークン", "line": 5, "file": ""}])   # tail of the long line too
        self.assertEqual(c["size"], len(body))
        meta = json.loads((B.MOVEIN_DIR / ("0" * 32) / "meta.json").read_text())
        self.assertNotIn("sk-ant-", json.dumps(meta))                     # no value kept, kinds and lines only
        self.assertEqual((B.MOVEIN_DIR / ("0" * 32) / "files" / "projects" / "-Users-tester-proj" / f"{U1}.jsonl").read_bytes(), body)

    def test_install_to_the_folder_picked(self):
        self.receive([(f"./projects/-Users-tester-proj/{U1}.jsonl", conv("一つ目")),
                      (f"./projects/-Users-tester-proj/{U1}/subagents/agent-a1.jsonl", b'{"x":1}\n'),
                      ("./projects/-Users-tester-proj/memory/MEMORY.md", b"mem\n"),
                      (f"./projects/-Users-tester-proj/{U2}.jsonl", conv("鍵入り", extra=b'{"k":"AKIAABCDEFGHIJKLMNOP"}\n'))])
        key = B.movein_project_key("proj")
        self.assertEqual(key, "-" + str(B.SANDHOME / "proj").strip("/").replace("/", "-").replace("_", "-").replace(".", "-"))
        with self.assertRaises(ValueError):          # a folder must be picked
            B.movein_install("0" * 32, [], [], convs=[U1], places={})
        r = B.movein_install("0" * 32, [], [], convs=[U1, U2], places={"-Users-tester-proj": "proj"},
                             mems=["projects/-Users-tester-proj/memory/MEMORY.md"])
        self.assertEqual((r["convs"], r["mems"], r["flagged_in"]), (1, 1, 0))     # U2 had a key: not without its check
        d = self.claude / "projects" / key
        self.assertEqual((d / f"{U1}.jsonl").read_bytes(), conv("一つ目"))      # not rewritten
        self.assertTrue((d / U1 / "subagents" / "agent-a1.jsonl").is_file())
        self.assertEqual((d / "memory" / "MEMORY.md").read_bytes(), b"mem\n")
        self.assertFalse((d / f"{U2}.jsonl").exists())
        moved = B.movein_moved_convs()
        self.assertEqual(moved[U1]["offset"], len(conv("一つ目")))
        self.assertEqual(oct(B.MOVEIN_CONVS.stat().st_mode & 0o777), "0o600")
        self.assertEqual([c["id"] for c in B.movein_convs_list()], [U1])

    def test_the_secret_looking_one_with_its_check(self):
        body = conv("鍵入り", extra=b'{"k":"AKIAABCDEFGHIJKLMNOP"}\n')
        self.receive([(f"./projects/-Users-tester-proj/{U2}.jsonl", body)])
        r = B.movein_install("0" * 32, [], [], convs=[U2], places={"-Users-tester-proj": "other"}, confirm_flagged=[U2])
        self.assertEqual((r["convs"], r["flagged_in"], r["flagged_kinds"]), (1, 1, ["AWS の鍵"]))
        self.assertTrue((self.claude / "projects" / B.movein_project_key("other") / f"{U2}.jsonl").is_file())

    def test_already_there_running_and_replace(self):
        key = B.movein_project_key("proj")
        d = self.claude / "projects" / key
        d.mkdir(parents=True)
        (d / f"{U1}.jsonl").write_bytes(b"old\n")
        (d / f"{U2}.jsonl").write_bytes(b"old2\n")
        self.metas = {"s1": {"claude_session_id": U2}}
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a")), (f"./projects/p/{U2}.jsonl", conv("b"))])
        r = B.movein_install("0" * 32, [], [], convs=[U1, U2], places={"p": "proj"})
        self.assertEqual(r["convs"], 0)
        self.assertEqual(sorted(x["why"] for x in r["skipped"]), ["動いているチャットの会話", "同じ会話がもう在る"])
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a")), (f"./projects/p/{U2}.jsonl", conv("b"))])
        r = B.movein_install("0" * 32, [], [], convs=[U1, U2], places={"p": "proj"}, replace=[U1, U2])
        self.assertEqual(r["convs"], 1)                                  # never a running one
        self.assertEqual((d / f"{U1}.jsonl").read_bytes(), conv("a"))
        self.assertEqual((d / f"{U2}.jsonl").read_bytes(), b"old2\n")
        self.assertEqual((self.claude / "backups" / r["backup"] / "projects" / key / f"{U1}.jsonl").read_bytes(), b"old\n")

    def test_folders_no_link_no_dots_and_new_ones(self):
        os.symlink("/etc", B.SANDHOME / "link")
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a"))])
        for bad in ("link", "../x", ".claude", "/etc", "proj/../other", "nothere"):
            with self.assertRaises(ValueError, msg=bad):
                B.movein_install("0" * 32, [], [], convs=[U1], places={"p": bad})
        with self.assertRaises(ValueError):
            B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "new folder!"}, new_folders=["new folder!"])
        r = B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "fresh"}, new_folders=["fresh"])
        self.assertEqual(r["convs"], 1)
        self.assertTrue((B.SANDHOME / "fresh").is_dir())
        self.assertNotIn("link", [f["path"] for f in B.movein_folders()])

    def test_resume_starts_the_devbox_claude_in_that_folder(self):
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a"))])
        B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "proj"})
        made = []
        B.create_session = lambda preset, label, **kw: made.append((preset, label, kw)) or {"id": "s9"}
        B.movein_resume(U1)
        self.assertEqual(made, [("claude-tui", B.MOVEIN_RESUMED_LABEL, {"cwd": "proj", "resume": U1})])
        self.assertEqual(B.movein_convs_list(), [])                       # taken up
        with self.assertRaises(LookupError):
            B.movein_resume(U2)

    def test_what_was_before_the_move_is_not_in_the_chat_record(self):
        self.assertEqual(B.movein_offset(U1), 0)
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a"))])
        B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "proj"})
        self.assertEqual(B.movein_offset(U1), len(conv("a")))


class MoveInConvsAuditFixTest(MoveInConvsTest):
    """The audit of the diff (2026-12-11)."""

    def test_a_title_with_a_key_is_none(self):
        self.receive([(f"./projects/p/{U1}.jsonl", conv("この鍵で sk-ant-" + "A" * 30 + " を試して")),
                      (f"./projects/p/{U2}.jsonl", conv("AKIA" + "B" * 16))])          # cut at 60 it would still show
        convs = {c["id"]: c for c in B.movein_summary()["projects"][0]["convs"]}
        self.assertEqual(convs[U1]["title"], "")
        self.assertEqual(convs[U2]["title"], "")
        self.assertTrue(convs[U1]["hits"] and convs[U2]["hits"])
        meta = (B.MOVEIN_DIR / ("0" * 32) / "meta.json").read_text()
        self.assertNotIn("sk-ant-", meta)
        self.assertNotIn("AKIA", meta)

    def test_the_middle_of_a_very_long_line_is_checked(self):
        line = b'{"x":"' + b"a" * (2 * 1024 * 1024) + b" ghp_" + b"c" * 36 + b" a" * (2 * 1024 * 1024) + b'"}\n'
        self.receive([(f"./projects/p/{U1}.jsonl", conv("見て") + line)])
        c = B.movein_summary()["projects"][0]["convs"][0]
        self.assertEqual([h["kind"] for h in c["hits"]], ["GitHub のトークン"])

    def test_subagents_and_the_log_start_after_the_move_in_the_record(self):
        sub = b'{"a":1}\n{"a":2}\n'
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a")),
                      (f"./projects/p/{U1}/subagents/agent-x.jsonl", sub)])
        B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "proj"})
        d = self.claude / "projects" / B.movein_project_key("proj")
        self.assertEqual(B.movein_sub_start(U1, "agent-x.jsonl"), (len(sub), 2))
        self.assertEqual(B.movein_sub_start(U1, "agent-new.jsonl"), (0, 0))       # one that came after: from 0
        self.assertEqual(B.movein_record_start(U1, d / f"{U1}.jsonl"), (len(conv("a")), 3))
        off, line, why = B._record_start({}, U1, d / f"{U1}.jsonl", None, None)
        self.assertEqual((off, line), (len(conv("a")), 3))
        self.assertIn("moved in", why)

    def test_a_fork_skips_what_it_began_with(self):
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a"))])
        B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "proj"})
        d = self.claude / "projects" / B.movein_project_key("proj")
        (d / f"{U3}.jsonl").write_bytes(conv("a") + b'{"new":1}\n')               # --fork-session's copy, then more
        off, line, why = B._record_start({"forked_from": {"conversation": U1}}, U3, d / f"{U3}.jsonl", None, None)
        self.assertEqual((off, line), (len(conv("a")), 3))
        B.movein_note_fork(U1, U3, lines=3)
        self.assertEqual(B.movein_record_start(U3, d / f"{U3}.jsonl"), (len(conv("a")), 3))
        self.assertEqual([c["id"] for c in B.movein_convs_list()], [U1])         # a fork is not listed as moved

    def test_one_a_session_holds_is_not_replaced(self):
        key = B.movein_project_key("proj")
        d = self.claude / "projects" / key
        d.mkdir(parents=True)
        (d / f"{U1}.jsonl").write_bytes(b"old\n")
        self.metas = {"s1": {"claude_session_id": U1, "stopped": True}}
        self.receive([(f"./projects/p/{U1}.jsonl", conv("a"))])
        r = B.movein_install("0" * 32, [], [], convs=[U1], places={"p": "proj"}, replace=[U1])
        self.assertEqual((r["convs"], r["skipped"][0]["why"]), (0, "AI座 のチャットが使っている会話"))


if __name__ == "__main__":
    unittest.main()


class MoveInScanAfterFiveTest(unittest.TestCase):
    def test_the_title_line_is_checked_after_five_hits(self):
        import json as _j
        S = B._MoveinScan(want_title=True)
        key = "ghp_" + "A" * 36
        for _ in range(5):
            S.feed((_j.dumps({"type": "assistant", "x": " " + key}) + "\n").encode())
        S.feed((_j.dumps({"type": "user", "message": {"content": "鍵は " + key + " です"}}) + "\n").encode())
        S.finish()
        self.assertEqual(len(S.hits), 5)
        self.assertEqual(S.title, "")

