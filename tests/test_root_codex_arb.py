"""aiza-resume-after-boot for root's Codex (wake and talkto, 2026-12-15).

Why these tests: (1) a stopped root Codex is resumed only by a thread root can vouch for -- a root-owned
codex-active.json (or the 会話だけ meta) AND a rollout of root's own that names it; (2) the line typed is the fixed
`codex resume <thread> --no-daemon --sandbox workspace-write --ask-for-approval on-request` (screen) or the relay's codex-chat line (会話だけ), the thread quoted;
(3) a talkto types into a Codex input line only, never a bare shell or a menu, and gives a Codex chat to its in.sock.
Synthetic only: no root, no tmux, no backend."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from site_ext import load_rab, needs_site
from test_talkto_root_relay import FAKE_TMUX, ROOT

SID = "cccc00000000aa01"
NEW = "dddd0000aa02"
THREAD = "019b2d3c-1111-7222-8333-444455556666"


@needs_site
class CodexArbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = load_rab("aiza_rab_codex")

    def setUp(self):
        R = self.R
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for n in ("req", "done", "bin", "tmux", "sess", "codex"):
            (self.dir / n).mkdir()
        (self.dir / "bin" / "tmux").write_text(FAKE_TMUX)
        (self.dir / "bin" / "tmux").chmod(0o755)
        (self.dir / "sock").touch()
        self.saved = {n: getattr(R, n) for n in ("TALKTO_DIR", "TALKTO_DONE", "TALKTO_WAIT", "ROOT_TMUX_SOCK", "ROOT_UID",
                                                  "ROOT_CODEX_SESSIONS", "meta_path", "_linked", "log", "backend",
                                                  "_root_only_dir", "_chat_give")}
        R.TALKTO_DIR, R.TALKTO_DONE, R.TALKTO_WAIT = str(self.dir / "req"), str(self.dir / "done"), 1
        R.ROOT_TMUX_SOCK = str(self.dir / "sock")
        R.ROOT_UID = os.getuid()                # the test's own user stands for root
        R.ROOT_CODEX_SESSIONS = str(self.dir / "codex")
        self.meta = {"id": SID, "preset": "root-shell", "tmux_location": "root", "tmux_name": SID, "launch": "codex"}
        (self.dir / "meta.json").write_text(json.dumps(self.meta))
        R.meta_path = lambda user, sid, loc="container": str(self.dir / "meta.json") if sid == SID else None
        R._linked = lambda user, sid: True
        self.logs = []
        R.log = self.logs.append
        R._root_only_dir = lambda d: "/root"
        self.env = {k: os.environ.get(k) for k in ("PATH", "FAKE_TMUX")}
        os.environ["PATH"] = f"{self.dir / 'bin'}:{os.environ['PATH']}"
        os.environ["FAKE_TMUX"] = str(self.dir / "tmux")
        self.pane("codex", "──\n› \n──\n  gpt-5 default")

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

    def record(self, thread=THREAD, active=True, rollout=True, rollout_id=None):
        if active:
            f = self.dir / "sess" / "codex-active.json"
            f.write_text(json.dumps({"session_id": thread, "active": False}))
            os.chmod(f, 0o644)
        if rollout:
            d = self.dir / "codex" / "2026" / "12" / "15"
            d.mkdir(parents=True, exist_ok=True)
            f = d / f"rollout-2026-12-15T00-00-00-{thread}.jsonl"
            f.write_text(json.dumps({"type": "session_meta", "payload": {"id": rollout_id or thread}}) + "\n")
            os.chmod(f, 0o644)

    # --- talkto ---
    def test_typed_into_codex_input_line(self):
        answer, keys = self.ask("やあ")
        self.assertEqual((answer, keys[0][-1], keys[1][-1]), ("ok", "やあ", "Enter"))

    def test_codex_never_into_a_bare_shell_or_a_menu(self):
        self.pane("bash", "root@host:~# ")
        self.assertEqual(self.ask("x"), ("ng not Codex", []))
        self.pane("codex", "› 1. Yes, run it\n  2. No\n\nPress enter to confirm or esc to cancel")
        self.assertEqual(self.ask("x"), ("ng a menu is open", []))
        for q in ("› 1. Yes, continue\n  2. No, quit\n  Press enter to continue", "› 1. Yes, continue\n  2. No, quit", "› Yes, continue"):
            self.pane("codex", "────\n Do you trust the contents of this directory?\n" + q)
            answer, keys = self.ask("x")
            self.assertEqual((answer[:3], keys), ("ng ", []), q)
        self.pane("codex", "working…")
        self.assertEqual(self.ask("x"), ("ng no input line", []))

    def test_claude_pane_unchanged_and_codex_chat_goes_to_the_socket(self):
        (self.dir / "meta.json").write_text(json.dumps(self.meta | {"launch": "claude"}))
        self.pane("claude", "──\n❯ \n──")
        self.assertEqual(self.ask("c")[0], "ok")
        given = []
        self.R._chat_give = lambda d, text: given.append((d, text)) or True
        (self.dir / "meta.json").write_text(json.dumps(self.meta | {"chat": True}))
        self.assertEqual(self.ask("hi")[0], "ok")
        self.assertEqual([g[1] for g in given], ["hi"])
        self.assertTrue(given[0][0].startswith("/run/aigw-root-chat/") and given[0][0].endswith(f"/{SID}"))

    # --- vouching for the thread ---
    def test_thread_needs_roots_file_and_roots_rollout(self):
        R, sdir = self.R, str(self.dir / "sess")
        self.assertIsNone(R._codex_thread_of(self.meta, sdir))              # no record
        self.record(rollout=False)
        self.assertEqual(R._codex_thread_of(self.meta, sdir), THREAD)
        self.assertFalse(R._codex_rollout_recorded(THREAD))                 # not in root's records
        self.record(thread=THREAD, active=False, rollout_id="019b2d3c-9999-7222-8333-444455556666")
        self.assertFalse(R._codex_rollout_recorded(THREAD))                 # a rollout naming another thread
        self.record(active=False)
        self.assertTrue(R._codex_rollout_recorded(THREAD))

    def test_a_file_not_roots_or_a_link_or_a_bad_id_is_refused(self):
        R, sdir = self.R, str(self.dir / "sess")
        self.record(active=True, rollout=False)
        R.ROOT_UID = os.getuid() + 1
        self.assertIsNone(R._codex_thread_of(self.meta, sdir))              # owned by someone else
        R.ROOT_UID = os.getuid()
        f = self.dir / "sess" / "codex-active.json"
        f.rename(self.dir / "real.json")
        f.symlink_to(self.dir / "real.json")
        self.assertIsNone(R._codex_thread_of(self.meta, sdir))              # a link
        f.unlink()
        f.write_text(json.dumps({"session_id": "../../etc"}))
        self.assertIsNone(R._codex_thread_of(self.meta, sdir))              # not a conversation id
        self.assertEqual(R._codex_thread_of(self.meta | {"chat": True, "claude_session_id": THREAD}, sdir), THREAD)

    def test_a_group_writable_file_is_refused(self):
        self.record(active=True, rollout=False)
        os.chmod(self.dir / "sess" / "codex-active.json", 0o664)
        self.assertIsNone(self.R._codex_thread_of(self.meta, str(self.dir / "sess")))

    # --- the wake ---
    def wake_env(self, status=201):
        R = self.R
        self.calls, self.runs = [], []
        R.backend = lambda user, m, path, body=None, **kw: self.calls.append(body) or (status, {"id": NEW, "chat": True, "root_launch": []})
        real = subprocess.run

        def fake(cmd, *a, **kw):
            if cmd and cmd[0] in ("tmux", "systemctl"):
                self.runs.append(cmd)
                out = (self.dir / "tmux" / "screen").read_text() if "capture-pane" in cmd else ""
                return subprocess.CompletedProcess(cmd, 0, out, "")
            return real(cmd, *a, **kw)
        self.sub_saved = (R.subprocess.run, R.time.sleep)
        R.subprocess.run = fake
        R.time.sleep = lambda s: None
        self.addCleanup(lambda: (setattr(R.subprocess, "run", self.sub_saved[0]), setattr(R.time, "sleep", self.sub_saved[1])))

    def e(self):
        return {"user": "dana", "id": SID, "preset": "root-shell", "meta": str(self.dir / "sess" / "meta.json"),
                "claude_session_id": None}

    def test_wake_resumes_a_screen_through_the_chat_relay(self):
        self.record()
        self.wake_env()
        self.assertTrue(self.R.root_deferred_codex(self.e(), self.meta, "k", ""))
        self.assertEqual(self.calls[0]["resume"], THREAD)
        self.assertTrue(self.calls[0]["root_deferred"])
        typed = [c for c in self.runs if "send-keys" in c][-1]
        self.assertEqual(typed[-2], f"{self.R.CHAT_RELAY} dana {NEW} -- {self.R.CODEX_CHAT_BIN} --resume {THREAD}")

    def test_wake_resumes_a_chat_through_the_relay(self):
        self.record(active=False)
        self.wake_env()
        meta = self.meta | {"chat": True, "claude_session_id": THREAD}
        self.assertTrue(self.R.root_deferred_codex(self.e(), meta, "k", ""))
        typed = [c for c in self.runs if "send-keys" in c][-1]
        self.assertEqual(typed[-2], f"/usr/local/sbin/aiza-chat-relay dana {NEW} -- "
                                    f"/opt/sandbox-shared/tools/bin/aiza-codex-chat --resume {THREAD}")

    def test_wake_without_a_vouched_thread_asks_nothing_of_the_backend(self):
        self.record(rollout=False)
        self.wake_env()
        self.assertFalse(self.R.root_deferred_codex(self.e(), self.meta, "k", ""))
        self.assertFalse(self.R.root_deferred_codex(self.e(), self.meta | {"launch": "claude"}, "k", ""))
        self.assertEqual((self.calls, self.runs), ([], []))

    def test_wake_backend_refusal_types_nothing(self):
        self.record()
        self.wake_env(status=403)
        self.assertFalse(self.R.root_deferred_codex(self.e(), self.meta, "k", ""))
        self.assertFalse([c for c in self.runs if "send-keys" in c])

    def test_wake_notice_sets_typed_for_wake_report(self):
        """wake() writes "ok" only when e["typed"] (an earlier change's wake_report): a chat's notice through the relay's
        in.sock, a screen's once its input line shows."""
        self.record()
        self.wake_env()
        e = self.e()
        self.pane("codex", "──\n› \n──")
        sent = []
        self.R.root_chat_notice = lambda user, sid, text, entries=None: sent.append(text) or True
        self.assertTrue(self.R.root_deferred_codex(e, self.meta, "k", "", notice="起こしました"))
        self.assertIs(e["typed"], True)
        self.assertEqual(sent, ["起こしました"])
        e2 = self.e()
        given = []
        self.R.root_chat_notice = lambda user, sid, text, wait=None, entries=None: given.append((user, sid, text)) or False
        self.record(active=False)
        self.assertTrue(self.R.root_deferred_codex(e2, self.meta | {"chat": True, "claude_session_id": THREAD}, "k", "", notice="n"))
        self.assertEqual((e2["typed"], given), (False, [("dana", NEW, "n")]))

    def test_resumed_codex_checks_wake_entries_at_the_prompt(self):
        self.record()
        self.wake_env()
        self.pane("codex", "──\n› \n──")
        self.R._root_generation_open = lambda user, generation: generation == "live"
        entries = [{"source": "browser", "generation_required": True,
                    "unlock_generation": pin, "text": pin} for pin in ("old", "live")]
        sent = []
        self.R.ROOT_CHAT_DIR = str(self.dir)
        d = self.dir / "dana" / NEW
        d.mkdir(parents=True, exist_ok=True)
        (d / "in.sock").touch()
        self.R._chat_give = lambda folder, text: sent.append(text) or True
        self.assertTrue(self.R.root_deferred_codex(self.e(), self.meta, "k", "", notice_entries=entries))
        self.assertIn("live", sent)
        self.assertNotIn("old", sent)

    def test_no_screen_fallback(self):
        self.record()
        self.wake_env()
        for extra in ({}, {"chat": False}, {"chat": None}, {"chat": "true"}, {"chat": 1}):
            self.R.backend = lambda *a, **kw: (201, {"id": NEW, **extra})
            self.assertFalse(self.R.root_deferred_codex(self.e(), self.meta, "k", ""))
        self.assertFalse([c for c in self.runs if "tmux" in c])

    def test_a_backend_id_that_is_not_a_plain_session_id_starts_nothing(self):
        self.record()
        self.wake_env()
        for bad in ("../x", "a b;rm", "dddd0000aa0", "DDDD0000AA02", None, 7):
            self.R.backend = lambda user, m, path, body=None, bad=bad, **kw: (201, {"id": bad, "chat": True})
            self.runs.clear()
            self.assertFalse(self.R.root_deferred_codex(self.e(), self.meta, "k", ""))
            self.assertFalse([c for c in self.runs if "send-keys" in c or "respawn-pane" in c])

    def test_only_the_codex_binary_not_node(self):
        self.pane("node", "› ")
        self.assertEqual(self.ask("x"), ("ng not Codex", []))
