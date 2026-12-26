"""tools/aiza-redact-left: how many messages taken out of a chat are still in Claude Code's log -- counts and chat
ids only (the deployment notes). The words in here are made up.

    python3 -m unittest discover -s tests -p test_redact_left.py
"""
import contextlib
import datetime
import importlib.machinery
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    return mod


T = load("aiza_redact_left_t", ROOT / "tools" / "aiza-redact-left")
R = load("aiza_redact_t2", ROOT / "bin" / "aiza-redact")
KEY = "sk-fake-" + "Ab3dEf6h" * 5
REPL = R.REPLACEMENT
T0 = 1_790_000_000.0


def stamp(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class LeftTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.logs = self.home / ".claude" / "projects" / "-w"
        self.logs.mkdir(parents=True)

    def chat(self, n, events, rows, conv=True):
        """events: (seconds, text, redacted); rows: (seconds, text[, kind])."""
        sid, cid, at = f"{n:012x}", f"{n:08x}-1111-4111-8111-111111111111", 1000 * n
        d = self.home / ".aiza" / sid
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"claude_session_id": cid}))
        (d / "events.jsonl").write_text("".join(json.dumps(
            {"type": "user_message", "seq": i, "ts": T0 + at + t, "text": x, **({"redacted": True} if r else {})}, ensure_ascii=False) + "\n"
            for i, (t, x, r) in enumerate(events)))
        if conv:
            self.log(cid, [(at + t, *r) for t, *r in rows])
        return sid

    def log(self, cid, rows):
        out = []
        for t, x, *kind in rows:
            row = {"timestamp": stamp(T0 + t), "type": kind[0] if kind else "user"}
            if row["type"] == "user":
                row["message"] = {"role": "user", "content": x}
            elif row["type"] == "queue-operation":
                row["content"] = x
            else:
                row["attachment"] = {"type": "queued_command", "prompt": x}
            out.append(json.dumps(row, ensure_ascii=False) + "\n")
        (self.logs / f"{cid}.jsonl").write_text("".join(out))

    def run_it(self):
        out = io.StringIO()
        before = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(out), mock.patch.object(T.os, "geteuid", return_value=1000):
            T.main(["--home", str(self.home)])
        self.assertEqual({p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}, before)     # only read
        *chats, total = out.getvalue().splitlines()
        self.assertNotIn(KEY[:7], out.getvalue())
        for line in chats:
            self.assertRegex(line, r"^[0-9a-f]{12}  残っている \d+  一部だけ \d+  確かめられない \d+$")
        nums = {line[:12]: tuple(map(int, re.findall(r" (\d+)", line[12:]))) for line in chats}
        return nums, tuple(map(int, re.findall(r"\d+", total)))

    def test_the_mark_is_the_tools(self):
        self.assertEqual(T.REPLACEMENT, REPL)

    def test_what_is_left_is_counted_and_nothing_else_told(self):
        left = self.chat(1, [(0, REPL, True), (3, "つぎの発言です、これは", False)], [(1, KEY), (3.5, "つぎの発言です、これは")])
        queued = self.chat(2, [(0, REPL, True)], [(0.1, KEY, "queue-operation"), (4, KEY, "attachment")])
        part = self.chat(3, [(0, REPL, True)], [(1, f"{REPL}\n{KEY}")])
        none = self.chat(4, [(0, REPL, True), (100, REPL, True)], [(1, REPL), (50, "別の時刻")])
        gone = self.chat(5, [(0, REPL, True)], [], conv=False)
        self.chat(6, [(0, REPL, True), (20, REPL, True)], [(1, REPL), (1.2, "<task-notification>x"), (21, "")])
        self.chat(7, [(0, "消していない", False)], [(0, "消していない")])
        nums, total = self.run_it()
        self.assertEqual(nums, {left: (1, 0, 0), queued: (1, 0, 0), part: (0, 1, 0), none: (0, 0, 1), gone: (0, 0, 1)})
        self.assertEqual(total, (8, 6, 2, 1, 2))

    def test_a_neighbours_message_is_not_taken_for_it(self):
        self.chat(1, [(0, REPL, True), (0.5, "ok", False)], [(0.2, REPL), (0.6, "ok")])
        sid = self.chat(2, [(0, REPL, True), (0.5, "ok", False)], [(0.6, "ok")])
        two = self.chat(3, [(0, REPL, True), (2, REPL, True)], [(0.2, REPL), (2.2, KEY)])
        self.assertEqual(self.run_it()[0], {sid: (0, 0, 1), two: (1, 0, 0)})

    def test_a_copy_in_an_older_log_counts(self):
        sid = self.chat(1, [(0, REPL, True)], [(1, REPL)])
        self.log("99999999-1111-4111-8111-111111111111", [(1001, KEY), (1002, "ほかの会話")])
        self.assertEqual(self.run_it()[0], {sid: (1, 0, 0)})

    def test_not_as_root(self):
        with mock.patch.object(T.os, "geteuid", return_value=0), self.assertRaises(SystemExit):
            T.main(["--home", str(self.home)])


if __name__ == "__main__":
    unittest.main()
