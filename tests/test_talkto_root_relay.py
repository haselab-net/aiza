"""A talkto reaches a root shell while the passkey window is closed
(the deployment notes, 2026-11-29, the user). The window closing takes the root
tmux socket away from the backend, so during a relay the backend hands the
text to root (/run/aiza-talkto) and root types it -- only into a linked
root-shell of that same user whose pane runs Claude and shows its input line.
A stopped one is woken by root with the text in the wake request.

Why these tests: (1) the backend writes the request and believes only root's
answer ("ok", "ng <why>", nothing), (2) outside a relay the page still needs
the window, (3) a wake carries the text, (4) root types into a Claude input
line and refuses a bare shell, a menu, an unlinked or stopped session.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from site_ext import load_rab, needs_site
from test_shared_search import B

ROOT = Path(__file__).resolve().parents[1]
SID = "cccc00000000aa01"


class BackendHandsItToRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "req").mkdir()
        (self.dir / "done").mkdir()
        (self.dir / "wake").mkdir()
        names = ("ROOT_TALKTO_DIR", "ROOT_TALKTO_DONE", "ROOT_TALKTO_WAIT", "WAKE_DIR", "load_meta",
                 "append_event", "root_shell_allowed", "_unlockd_call", "_note_pending_user", "_take_link_priming")
        self.saved = {n: getattr(B, n) for n in names}
        B.ROOT_TALKTO_DIR, B.ROOT_TALKTO_DONE = str(self.dir / "req"), str(self.dir / "done")
        B.ROOT_TALKTO_WAIT = 3
        B.WAKE_DIR = str(self.dir / "wake")
        B.load_meta = lambda sid: {"id": sid, "preset": "root-shell", "tmux_location": "root", "tmux_name": sid}
        self.events = []
        B.append_event = lambda sid, ev: self.events.append(ev) or {"seq": 1}
        B.root_shell_allowed = lambda: False                     # the window is closed
        B._unlockd_call = lambda verb, **kw: {"ok": False, "error": "locked"}
        B._note_pending_user = lambda *a, **kw: None
        B._take_link_priming = lambda sid: None

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._REQ.talkto_relay = False
        self.tmp.cleanup()

    def root_answers(self, answer):
        """A stand-in for root: takes the one request, answers it."""
        got = {}

        def run():
            end = time.time() + 3
            while time.time() < end:
                names = os.listdir(self.dir / "req")
                if names:
                    name = names[0]
                    p = self.dir / "req" / name
                    got["name"], got["req"] = name, json.loads(p.read_text())
                    got["mode"] = stat.S_IMODE(p.stat().st_mode)
                    if answer is not None:
                        (self.dir / "done" / name).write_text(answer + "\n")
                    return
                time.sleep(0.05)
        t = threading.Thread(target=run)
        t.start()
        return t, got

    def send(self):
        with B._talkto_relaying():
            B.send_message(SID, "[🔗「aiza」から] こんにちは", submit=True, from_user="🔗 aiza")

    def test_root_types_it_and_says_ok(self):
        t, got = self.root_answers("ok")
        self.send()
        t.join()
        self.assertRegex(got["name"], rf"^{SID}-[0-9a-f]{{16}}$")
        self.assertEqual(got["req"], {"text": "[🔗「aiza」から] こんにちは", "submit": True})
        self.assertEqual(got["mode"], 0o600)
        self.assertEqual([e["text"] for e in self.events], ["[🔗「aiza」から] こんにちは"])

    def test_a_refusal_or_silence_is_not_taken_for_delivered(self):
        t, _ = self.root_answers("ng not Claude")
        with self.assertRaisesRegex(RuntimeError, "not Claude"):
            self.send()
        t.join()
        B.ROOT_TALKTO_WAIT = 0.5
        t, _ = self.root_answers(None)
        with self.assertRaisesRegex(RuntimeError, "返事が無かった"):
            self.send()
        t.join()

    def test_outside_a_relay_the_window_is_still_needed(self):
        with self.assertRaises(B.UnlockRequired):
            B.send_message(SID, "ページから", submit=True)
        self.assertEqual(os.listdir(self.dir / "req"), [])
        self.assertEqual(self.events, [])

    def test_a_wake_carries_the_texts(self):
        self.assertTrue(B._ask_root_to_wake(SID, "一つ目"))
        self.assertTrue(B._ask_root_to_wake(SID, "二つ目"))
        lines = (self.dir / "wake" / SID).read_text().splitlines()
        self.assertEqual([json.loads(l)["text"] for l in lines], ["一つ目", "二つ目"])


FAKE_TMUX = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["FAKE_TMUX"]
a = sys.argv[1:]
if a[:1] == ["-S"]:
    a = a[2:]
if a[0] == "display-message":
    print(open(os.path.join(d, "cmd")).read().strip())
elif a[0] == "capture-pane":
    print(open(os.path.join(d, "screen")).read())
elif a[0] == "send-keys":
    with open(os.path.join(d, "sent"), "a") as f:
        f.write(json.dumps(a) + "\n")
'''


@needs_site
class RootTypesItTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = load_rab("aiza_rab")

    def setUp(self):
        R = self.R
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for n in ("req", "done", "bin", "tmux"):
            (self.dir / n).mkdir()
        (self.dir / "bin" / "tmux").write_text(FAKE_TMUX)
        (self.dir / "bin" / "tmux").chmod(0o755)
        (self.dir / "sock").touch()
        self.saved = {n: getattr(R, n) for n in ("TALKTO_DIR", "TALKTO_DONE", "TALKTO_WAIT", "ROOT_TMUX_SOCK",
                                                  "meta_path", "_linked", "log")}
        R.TALKTO_DIR, R.TALKTO_DONE = str(self.dir / "req"), str(self.dir / "done")
        R.TALKTO_WAIT = 1
        R.ROOT_TMUX_SOCK = str(self.dir / "sock")
        self.meta = {"id": SID, "preset": "root-shell", "tmux_location": "root", "tmux_name": SID}
        (self.dir / "meta.json").write_text(json.dumps(self.meta))
        R.meta_path = lambda user, sid, loc="container": str(self.dir / "meta.json") if sid == SID else None
        self.linked = True
        R._linked = lambda user, sid: self.linked
        R.log = lambda msg: None
        self.env = {k: os.environ.get(k) for k in ("PATH", "FAKE_TMUX")}
        os.environ["PATH"] = f"{self.dir / 'bin'}:{os.environ['PATH']}"
        os.environ["FAKE_TMUX"] = str(self.dir / "tmux")
        self.pane("claude", "──\n❯ \n──\n  ⏵⏵ bypass permissions on")

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(self.R, n, v)
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def pane(self, cmd, screen):
        (self.dir / "tmux" / "cmd").write_text(cmd)
        (self.dir / "tmux" / "screen").write_text(screen)

    def ask(self, text="こんにちは"):
        name = f"{SID}-{'0' * 15}1"
        (self.dir / "req" / name).write_text(json.dumps({"text": text, "submit": True}))
        self.R.talkto()
        sent = self.dir / "tmux" / "sent"
        keys = [json.loads(l) for l in sent.read_text().splitlines()] if sent.exists() else []
        return (self.dir / "done" / name).read_text().strip(), keys

    def test_typed_into_claudes_input_line(self):
        answer, keys = self.ask("[🔗「aiza」から] こんにちは")
        self.assertEqual(answer, "ok")
        self.assertEqual(keys, [["send-keys", "-t", SID, "-l", "--", "[🔗「aiza」から] こんにちは"],
                                ["send-keys", "-t", SID, "Enter"]])
        self.assertEqual(os.listdir(self.dir / "req"), [])
        self.assertEqual(stat.S_IMODE((self.dir / "done").stat().st_mode), 0o711)

    def test_never_into_the_folder_question(self):
        # as Claude Code 2.1.357 draws it, whole, before its last line, folded, and in other words
        q = "────\n Trust this folder?\n /srv/clone\n ❯ No, exit\n   Yes, I trust this folder\n"
        for screen in (q + " enter to confirm · esc to cancel", q + " Enter to confirm · Esc to exit", q,
                       q + " enter to\n confirm ·\n esc to\n cancel", "~/x\n❯ claude", "────\n❯ 1. Resume\n────"):
            self.pane("claude", screen)
            answer, keys = self.ask("jjj")
            self.assertEqual((answer[:3], keys), ("ng ", []), screen)

    def test_never_into_a_bare_root_shell(self):
        self.pane("bash", "root@host:~# ")
        answer, keys = self.ask("rm -rf /")
        self.assertEqual((answer, keys), ("ng not Claude", []))

    def test_not_into_a_menu(self):
        self.pane("claude", " ❯ 1. Yes, proceed\n   2. No\n\nEsc to cancel")
        answer, keys = self.ask()
        self.assertEqual((answer, keys), ("ng a menu is open", []))

    def test_only_a_linked_running_root_shell(self):
        self.linked = False
        self.assertEqual(self.ask(), ("ng not in a session link", []))
        self.linked = True
        (self.dir / "meta.json").write_text(json.dumps(self.meta | {"stopped": True}))
        self.assertEqual(self.ask(), ("ng stopped", []))
        (self.dir / "meta.json").write_text(json.dumps(self.meta | {"preset": "claude-tui", "tmux_location": "container"}))
        self.assertEqual(self.ask(), ("ng not a root-shell", []))

    def test_a_link_in_the_spool_is_not_followed(self):
        target = self.dir / "elsewhere"
        target.write_text(json.dumps({"text": "x"}))
        (self.dir / "req" / f"{SID}-{'0' * 15}2").symlink_to(target)
        self.R.talkto()
        self.assertEqual(os.listdir(self.dir / "req"), [])
        self.assertFalse((self.dir / "tmux" / "sent").exists())
        self.assertTrue(target.exists())

    def test_wake_texts(self):
        p = self.dir / "w"
        p.write_text(json.dumps({"text": "一つ目"}) + "\n" + json.dumps({"text": "二つ目"}) + "\nbad\n")
        self.assertEqual([x["text"] for x in self.R._request_texts(str(p), os.lstat(p), "alice")], ["一つ目", "二つ目"])
        p.write_text("")
        self.assertEqual(self.R._request_texts(str(p), os.lstat(p), "alice"), [])



@needs_site
class RootStopsIdleTest(unittest.TestCase):
    """寝かせ・済みの自動停止を root も (2026-12-04, the user): the backend only
    drops <session>.stop; root checks the state, the pane and what runs
    under it itself, and only then stops it."""
    setUp_base = RootTypesItTest.setUp
    tearDown_base = RootTypesItTest.tearDown
    pane = RootTypesItTest.pane

    @classmethod
    def setUpClass(cls):
        RootTypesItTest.setUpClass()
        cls.R = RootTypesItTest.R

    def setUp(self):
        self.setUp_base()
        R = self.R
        self.saved2 = {n: getattr(R, n) for n in ("_pane_takes_input", "_busy_under", "WAKE_DIR", "as_user")}
        self.as_users = []
        R.as_user = lambda user, fn: self.as_users.append(user) or fn()   # a test is not root: run it here
        self.busy = None
        R._pane_takes_input = lambda T, name: None
        R._busy_under = lambda T, name, conv: self.busy
        self.meta.update(launch="claude", claude_session_id="0b000000-0000-4000-8000-000000000001")
        (self.dir / "meta.json").write_text(json.dumps(self.meta))
        self.task({"state": "snooze", "until": time.time() + 86400, "ts": time.time() - 3600, "text": "待つ"})
        (self.dir / "tmux" / "cmd").write_text("bash")     # after Ctrl+C: Claude is gone

    def tearDown(self):
        for n, v in self.saved2.items():
            setattr(self.R, n, v)
        self.tearDown_base()

    def task(self, t):
        (self.dir / "task.json").write_text(json.dumps(t))

    def sent(self):
        p = self.dir / "tmux" / "sent"
        return [json.loads(l)[0] for l in p.read_text().splitlines()] if p.exists() else []

    def test_stops_an_idle_one_and_marks_it(self):
        self.assertIsNone(self.R.stop_idle_root("u", SID))
        self.assertIn("send-keys", self.sent())
        meta = json.loads((self.dir / "meta.json").read_text())
        self.assertTrue(meta["stopped"])
        self.assertTrue(json.loads((self.dir / "task.json").read_text())["auto_stopped"])
        self.assertEqual(self.as_users, ["u", "u"])        # both written as the user (the leak review)
        self.assertEqual(sorted(os.listdir(self.dir)), sorted(["bin", "done", "meta.json", "req", "sock", "task.json", "tmux"]))

    def test_a_chat_one_ends_with_its_window_no_keys(self):
        # 会話だけ (aiza-chat-relay): no input line in its pane; ended with the window, no Ctrl+C typed
        self.meta.update(chat=True)
        (self.dir / "meta.json").write_text(json.dumps(self.meta))
        takes = []
        self.R._pane_takes_input = lambda T, name: takes.append(name) or "no input line"
        self.assertIsNone(self.R.stop_idle_root("u", SID))
        self.assertEqual(takes, [])
        self.assertNotIn("send-keys", self.sent())
        self.assertTrue(json.loads((self.dir / "meta.json").read_text())["stopped"])

    def test_never_through_a_link_or_a_fifo(self):
        # the leak review: root reads with O_NOFOLLOW|O_NONBLOCK, regular files only
        target = self.dir / "elsewhere.json"
        target.write_text(json.dumps(self.meta))
        (self.dir / "meta.json").unlink()
        (self.dir / "meta.json").symlink_to(target)
        self.assertIsNotNone(self.R.stop_idle_root("u", SID))
        self.assertFalse(json.loads(target.read_text()).get("stopped"))
        (self.dir / "meta.json").unlink()
        os.mkfifo(self.dir / "meta.json")
        t0 = time.time()
        self.assertIsNone(self.R.read_json_safe(str(self.dir / "meta.json")))
        self.assertLess(time.time() - t0, 2)
        self.assertEqual(self.sent(), [])

    def test_as_user_never_as_root(self):
        self.R.as_user = self.saved2["as_user"]
        self.assertFalse(self.R.as_user("root", lambda: True))

    def test_checks_it_all_itself(self):
        now = time.time()
        for t in ({"state": "snooze", "until": now + 86400, "ts": now - 60},               # too new
                  {"state": "snooze", "until": now + 1800, "ts": now - 3600},              # date close
                  {"state": "snooze", "until": now + 86400, "ts": now - 3600, "by_hand": True},
                  {"state": "you", "ts": now - 3600},
                  {"state": "snooze", "until": now + 86400, "ts": now - 3600, "auto_stopped": now}):
            self.task(t)
            self.assertIsNotNone(self.R.stop_idle_root("u", SID), t)
        self.task({"state": "snooze", "until": now + 86400, "ts": now - 3600})
        self.busy = "work running under it"
        self.assertEqual(self.R.stop_idle_root("u", SID), "work running under it")
        self.busy = None
        self.R._pane_takes_input = lambda T, name: "a menu is open"
        self.assertEqual(self.R.stop_idle_root("u", SID), "a menu is open")
        self.R._pane_takes_input = lambda T, name: None
        self.meta.pop("launch")
        (self.dir / "meta.json").write_text(json.dumps(self.meta))
        self.assertIsNotNone(self.R.stop_idle_root("u", SID))                              # a bare root shell
        self.assertEqual(self.sent(), [])
        self.assertFalse(json.loads((self.dir / "meta.json").read_text()).get("stopped"))

    def test_the_backend_only_drops_a_request(self):
        saved = B.WAKE_DIR
        self.addCleanup(lambda: setattr(B, "WAKE_DIR", saved))
        B.WAKE_DIR = str(self.dir / "req")
        B._root_stop_asked.clear()
        B._ask_root_to_stop(SID, 1000.0)
        B._ask_root_to_stop(SID, 1100.0)                       # not again within ROOT_STOP_EVERY
        self.assertEqual(os.listdir(self.dir / "req"), [f"{SID}.stop"])
        self.assertEqual((self.dir / "req" / f"{SID}.stop").read_bytes(), b"")


@needs_site
class LinkedTest(unittest.TestCase):
    """_linked reads session_links.json as it is kept: v2 pairs (2026-12-10; before that fix it saw none), or v1 groups."""
    @classmethod
    def setUpClass(cls):
        if not hasattr(RootTypesItTest, "R"):
            RootTypesItTest.setUpClass()
        cls.R = RootTypesItTest.R

    def linked(self, doc, sid):
        import unittest.mock
        with unittest.mock.patch("builtins.open", unittest.mock.mock_open(read_data=json.dumps(doc))):
            return self.R._linked("u", sid)

    def test_pairs_and_groups(self):
        now = time.time()
        v2 = {"version": 2, "pairs": {"a|b": {"a": "a", "b": "b", "expires_ts": None},
                                      "a|c": {"a": "a", "b": "c", "expires_ts": now - 1},
                                      "a|d": {"a": "a", "b": "d", "expires_ts": now + 60}}, "sessions": {}}
        self.assertEqual([self.linked(v2, x) for x in "abcde"], [True, True, False, True, False])
        v1 = {"L1": {"members": ["a", "b"], "expires_ts": None}}
        self.assertEqual([self.linked(v1, x) for x in "abc"], [True, True, False])


if __name__ == "__main__":
    unittest.main()
