"""aiza-cache-watch (the deployment notes): the numbers of resumes and cache hits
from made-up session and conversation files, when it tells, and when the
live check is due. Nothing is sent and no gateway is called.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load():
    loader = importlib.machinery.SourceFileLoader("aiza_cache_watch", str(ROOT / "bin" / "aiza-cache-watch"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_cache_watch", loader))
    loader.exec_module(mod)
    return mod


C = load()
OWNER = C.owner
T0 = 1_700_000_000          # a made-up moment (before the files are written: they are read by mtime)


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def call(t, mid, read, made, inp=2):
    return {"type": "assistant", "timestamp": iso(t),
            "message": {"id": mid, "role": "assistant", "content": [{"type": "text", "text": "secret words"}],
                        "usage": {"cache_read_input_tokens": read, "cache_creation_input_tokens": made,
                                  "input_tokens": inp}}}


class Tree:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def session(self, sid, conv, stop_times, lines):
        d = self.root / "aiza" / sid
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"id": sid, "claude_session_id": conv, "label": "題"}))
        ev = [{"seq": 1, "ts": T0 - 5, "type": "user", "text": "本文"}]
        ev += [{"seq": 2 + i, "ts": s, "type": "system", "text": C.MARK} for i, s in enumerate(stop_times)]   # written as aiza does (ASCII)
        (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")
        p = self.root / "projects" / "k"
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{conv}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")

    def count(self, start=T0 - 10, end=T0 + 10 * 3600, seats=None):
        return C.count(start, end, metas=(str(self.root / "aiza" / "*" / "meta.json"),),
                       convs=(str(self.root / "projects" / "*" / "*.jsonl"),), seats=seats or {})


class CountTest(unittest.TestCase):
    def test_a_resume_within_the_hour_that_read_the_cache(self):
        t = Tree()
        t.session("s1", "c1", [T0 + 100], [
            call(T0, "m1", 1000, 50000), call(T0 + 50, "m2", 51000, 300),
            call(T0 + 400, "m3", 51300, 200),          # after the stop, 350 s later
            call(T0 + 400, "m3", 51300, 200),          # the same message again: once
        ])
        n = t.count()
        self.assertEqual((n["resumes"], n["within_hour"], n["hit"], n["miss"]), (1, 1, 1, 0))
        self.assertEqual((n["gaps"], n["gaps_hit"]), (1, 1))

    def test_a_miss_and_one_over_the_hour(self):
        t = Tree()
        t.session("s1", "c1", [T0 + 100, T0 + 1000], [
            call(T0, "m1", 1000, 50000),
            call(T0 + 600, "m2", 25000, 26000),        # resumed, read only the start
            call(T0 + 1000 + 4000, "m3", 0, 52000),    # resumed after more than an hour
        ])
        n = t.count()
        self.assertEqual((n["resumes"], n["within_hour"], n["hit"], n["miss"]), (2, 1, 0, 1))
        self.assertTrue(C.bad(n))

    def test_empty_calls_and_a_copied_stop_are_not_counted(self):
        t = Tree()
        lines = [call(T0, "m1", 1000, 50000), call(T0 + 200, "m0", 0, 0, 0), call(T0 + 300, "m2", 51000, 10)]
        t.session("s1", "c1", [T0 + 100], lines)
        # a resumed session carries the old one's events, the same conversation
        d = t.root / "aiza" / "s2"
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"claude_session_id": "c1"}))
        (d / "events.jsonl").write_text((t.root / "aiza" / "s1" / "events.jsonl").read_text())
        n = t.count()
        self.assertEqual((n["resumes"], n["hit"]), (1, 1))

    def test_a_resume_across_a_new_login_is_not_a_miss(self):
        t = Tree()
        t.session("s1", "c1", [T0 + 100], [call(T0, "m1", 1000, 50000), call(T0 + 600, "m2", 0, 52000)])
        n = t.count()
        self.assertEqual((n["miss"], n["seat_change"]), (1, 0))
        C.owner = lambda meta: "bot"           # the made-up tree is not under /home
        try:
            n = t.count(seats={"bot": [T0 + 300]})
            self.assertEqual((n["resumes"], n["miss"], n["seat_change"]), (0, 0, 1))
            self.assertFalse(C.bad(n))
            self.assertEqual(t.count(seats={"bot": [T0 + 700]})["miss"], 1)   # after it: still a miss
        finally:
            C.owner = OWNER

    def test_only_the_day_asked(self):
        t = Tree()
        t.session("s1", "c1", [T0 + 100], [call(T0, "m1", 1000, 50000), call(T0 + 300, "m2", 51000, 10)])
        self.assertEqual(t.count(start=T0 + 301)["resumes"], 0)

    def test_the_notice_has_numbers_only(self):
        n = {"resumes": 3, "within_hour": 2, "hit": 1, "miss": 1, "gaps": 10, "gaps_hit": 9}
        text = C.daily_text("2026-12-01", n)
        self.assertIn("1 件", text)
        self.assertNotIn("題", text)


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        C.STATE = str(Path(self.tmp.name) / "st" / "state.json")
        C.LOG = str(Path(self.tmp.name) / "log")
        self.fp = {"claude": "2.1.1", "image": "a", "backend": "b"}
        self.tries = []
        self.told = []
        C.fingerprint = lambda: dict(self.fp)
        C.probe = lambda: self.tries.append(1) or {"ok": True, "hit": True, "before": [1, 2, 3],
                                                    "after": [6, 0, 1], "gap_s": 300}
        C.tell = lambda text: self.told.append(text) or True

    def test_tried_once_a_change_has_settled(self):
        C.check(now=0)
        self.assertEqual(self.tries, [])               # first seen: wait
        C.check(now=C.SETTLE + 1)
        self.assertEqual(len(self.tries), 1)           # the first try
        C.check(now=C.SETTLE + 2)
        self.assertEqual(len(self.tries), 1)           # nothing new
        self.fp["claude"] = "2.1.2"
        C.check(now=C.SETTLE + 3)
        self.assertEqual(len(self.tries), 1)
        self.fp["backend"] = "c"                       # changed again: the wait starts again
        C.check(now=2 * C.SETTLE)
        self.assertEqual(len(self.tries), 1)
        C.check(now=3 * C.SETTLE + 1)
        self.assertEqual(len(self.tries), 2)
        rows = [json.loads(x) for x in Path(C.LOG).read_text().splitlines()]
        self.assertEqual(rows[-1]["why"], "backend・claude の変更")
        self.assertEqual(self.told, [])

    def test_a_miss_or_a_failure_is_told(self):
        C.probe = lambda: {"ok": True, "hit": False, "before": [100, 900, 2], "after": [100, 900, 2], "gap_s": 300}
        C.check(force=True, now=0)
        C.probe = lambda: {"ok": False, "step": "resume", "error": "HTTPError:500"}
        C.check(force=True, now=1)
        self.assertEqual(len(self.told), 2)
        self.assertIn("効きませんでした", self.told[0])
        self.assertIn("resume で失敗", self.told[1])

    def test_the_backend_part_is_read_not_run(self):
        src = (ROOT / "bin" / "aiza-cache-watch").read_text()
        self.assertIn("ast.parse(src)", src)
        self.assertNotIn("exec(", src)


if __name__ == "__main__":
    unittest.main()
