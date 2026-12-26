"""寝かせの起こしが1日を超え、再起動を挟んでも通る (2026-12-15: 起こしが1日を超えられるように).

A 寝かせ set three days ahead, with a reboot between (/run emptied: the wake requests, root's notes and
results; the backend's memory cleared), woken at its date end to end -- the backend's date, root's wake
(aiza-resume-after-boot wake), root's word and the backend's reading of it -- for the Email box's Codex
(the backend's own record of root's mark, 監査) and a root Claude, with its screen or 会話だけ, whose 🔗
has long expired (its own due 寝かせ is enough). Synthetic: no tmux, no box, no real backend.

    python3 -m unittest tests.test_wake_long -v
"""
import json
import os
import re
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from site_ext import needs_site  # noqa: E402
from test_mail_codex_wake import B, R, SID, THREAD, GEN  # noqa: E402

DAY = 86400
CSID = "0123abcd-0000-4000-8000-0123456789ab"


class Started:
    """threading.Thread, recorded only (the watch is run by the test itself)."""
    started = []

    def __init__(self, target, args=(), daemon=None, **kw):
        self.target, self.args = target, args

    def start(self):
        Started.started.append((self.target, self.args))


@needs_site
class LongSnoozeAcrossRebootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        import pwd
        self.user = pwd.getpwuid(os.getuid()).pw_name
        self.now = time.time()
        self.t0 = self.now - 3 * DAY              # set three days ago, due now
        self.key = self.dir / "key"
        self.key.write_text("k\n")
        self.store = self.dir / "home" / self.user / ".aiza-state" / "sessions"
        (self.store / SID).mkdir(parents=True)
        Started.started = []
        for p in (patch.object(B.threading, "Thread", Started),
                  patch.object(B, "_task_push_due", lambda sid, meta, task: self.pushed.append(sid)),
                  patch.object(R, "ROOT_CLI_KEY", str(self.key)),
                  patch.object(R, "WAKE_DONE_UID", os.getuid()), patch.object(B, "ROOT_WAKE_DONE_UID", os.getuid()),
                  patch.object(B, "MAIL_CODEX_MARK_UID", os.getuid()),
                  patch.object(B, "MAIL_CODEX_MARKS", self.dir / "state" / "mail-codex-marks.json"),
                  patch.object(R, "STATE_STORE", str(self.dir / "home" / "{user}" / ".aiza-state" / "sessions")),
                  patch.object(R, "log", lambda m: None)):
            p.start()
            self.addCleanup(p.stop)
        (self.dir / "state").mkdir()
        self.pushed = []
        self.reboot()

    def reboot(self):
        """/run is a new tmpfs; the backend starts with nothing in memory."""
        self.run = self.dir / f"run-{time.monotonic_ns()}"
        for d in ("aiza-wake", "aiza-wake-done", "aiza-wake-mark"):
            (self.run / d).mkdir(parents=True)
        for p in (patch.object(B, "WAKE_DIR", str(self.run / "aiza-wake")),
                  patch.object(R, "WAKE_DIR", str(self.run / "aiza-wake")),
                  patch.object(B, "ROOT_WAKE_DONE", str(self.run / "aiza-wake-done")),
                  patch.object(R, "WAKE_DONE", str(self.run / "aiza-wake-done")),
                  patch.object(B, "MAIL_CODEX_MARK_DONE", str(self.run / "aiza-wake-mark")),
                  patch.object(R, "MARK_DONE", str(self.run / "aiza-wake-mark"))):
            p.start()
            self.addCleanup(p.stop)
        B._mail_codex_mark_asked.clear()
        B._root_stop_asked.clear()
        Started.started = []

    def the_date(self, meta, task):
        """The backend's date (as its loop fires it), root's wake, and what the backend's watch reads."""
        asked = time.time()
        B._task_wake_at_until(SID, meta, task)
        if not Started.started:
            return None
        (target, args), = Started.started
        self.assertIs(target, B._root_wake_watch)
        R.wake()
        return B._root_wake_result(SID, asked)

    # ---- the Email box's Codex -------------------------------------------------------------------------
    def test_email_codex_three_days_and_a_reboot(self):
        meta = {"id": SID, "preset": "mail-shell", "launch": "codex", "tmux_location": "host", "stopped": True,
                "ended_ts": self.t0 + 1800}
        task = {"state": "snooze", "declared": True, "text": "返信", "ts": self.t0, "until": self.now - 5,
                "auto_stopped": self.t0 + 1800, "fired": self.now}
        # before the reboot: root marked it, the backend kept that as its own record (three days ago)
        B._state_map_put(B.MAIL_CODEX_MARKS, SID, {"thread": THREAD, "gen": GEN, "ts": self.t0 + 1700})
        self.reboot()
        resumed = []

        def backend(user, method, path, body=None, timeout=60, headers=None):
            # the user's backend's own route, as root's request reaches it
            self.assertEqual(headers, {"X-Aiza-Root-Cli": "k"})
            self.assertEqual(path, f"/sessions/{SID}/mail-codex-root-resume")
            out = []

            class H:
                def _json(self, status, obj):
                    out.append((status, obj))

                def _read_json_body(self):
                    return body
            B._REQ.root_cli = True
            try:
                B._mail_codex_root_route(H(), SID, None)
            finally:
                B._REQ.root_cli = False
            return out[-1]
        with (patch.object(B, "MAILBOX", B.MAILBOX or {"dir": self.dir, "container_name": "mail"}),
              patch.object(B, "spawn_kind_of", lambda sid: "mail"),
              patch.object(B, "load_meta", lambda sid: meta), patch.object(B, "load_task", lambda sid: task),
              patch.object(B, "create_session", lambda *a, **k: resumed.append(k) or {"id": SID}),
              patch.object(R, "backend", backend)):
            got = self.the_date(meta, task)
        self.assertEqual(got, "ok")
        self.assertEqual([(k["resume"], k["mail_codex_root"]) for k in resumed], [(THREAD, GEN)])
        self.assertEqual(self.pushed, [])

    # ---- a root Claude ---------------------------------------------------------------------------------
    def root_case(self, chat, task_change=None, meta_in_store=True, linked=False, confirmed=True):
        meta = {"id": SID, "preset": "root-shell", "launch": "claude", "tmux_location": "root", "stopped": True,
                "claude_session_id": CSID, "claude_cwd": "/root/w", "cwd": "/root/w", "label": "x",
                "ended_ts": self.t0 + 3600, **({"chat": True} if chat else {})}
        task = {"state": "snooze", "declared": True, "text": "確かめる", "ts": self.t0, "until": self.now - 5,
                "fired": self.now, **(task_change or {})}
        place = self.store / SID if meta_in_store else self.dir / "home" / self.user / "mailbox" / ".aiza" / SID
        place.mkdir(parents=True, exist_ok=True)
        (place / "meta.json").write_text(json.dumps(meta))
        (place / "task.json").write_text(json.dumps(task))
        self.reboot()
        sent = []

        self.notices = []

        def chat_notice(user, sid, text, *, entries=None):
            self.assertIsNone(entries)
            self.notices.append(text)
            return True

        def run(argv, **kw):
            if "send-keys" in argv and "-l" in argv:
                self.notices.append(argv[-1])
            sent.append(argv)
            out = "❯ \n" if "capture-pane" in argv else ""
            return R.subprocess.CompletedProcess(argv, 0, out, "")
        idle = types.SimpleNamespace(ESC_RE=re.compile(r"(?!)"), DIM_RE=re.compile(r"(?!)"),
                                     PROMPT_RE=re.compile(r"^❯"), BUSY_RE=re.compile(r"(?!)"),
                                     NOTICE="", BUSY_WHEN="", IDLE_WHEN="", BUSY_STATE="")
        unlock = B.UnlockRequired.__new__(B.UnlockRequired)

        def closed(*a, **k):
            raise unlock
        with (patch.object(B, "load_meta", lambda sid: meta), patch.object(B, "reopen_as_chat", lambda *a: False),
              patch.object(B, "create_session", closed),
              patch.object(R, "meta_path", lambda user, sid, loc="container": str(place / "meta.json")),
              patch.object(R, "_linked", lambda user, sid: linked),
              patch.object(R.subprocess, "run", run), patch.object(R.time, "sleep", lambda s: None),
              patch.object(R, "_idle_module", lambda: idle), patch.object(R, "_root_only_dir", lambda p: p),
              patch.object(R, "backend", lambda *a, **k: (201, {"id": SID, "chat": confirmed})),
              patch.object(R, "root_chat_notice", chat_notice)):
            got = self.the_date(meta, task)
        keys = [a[-2] for a in sent if "send-keys" in a and "-l" not in a and a[-1] == "Enter" and a[-2] != SID]
        return got, keys

    def test_root_claude_with_its_screen_three_days_and_a_reboot_with_its_link_long_gone(self):
        # ended with its screen: it comes back as 会話だけ all the same
        got, keys = self.root_case(chat=False)
        self.assertEqual(got, "ok")
        self.assertEqual(self.notices, [R.DUE_NOTICE])
        self.assertEqual(len(keys), 1)
        self.assertTrue(keys[0].startswith(R.CHAT_RELAY + f" {self.user} {SID} -- claude "))

    def test_root_claude_without_a_confirmed_chat_is_not_started(self):
        got, keys = self.root_case(chat=False, confirmed=False)
        self.assertEqual(got, "ng")
        self.assertEqual(keys, [])

    def test_root_claude_chat_only_three_days_and_a_reboot(self):
        got, keys = self.root_case(chat=True)
        self.assertEqual(got, "ok")
        self.assertEqual(self.notices, [R.DUE_NOTICE])
        self.assertEqual(len(keys), 1)
        self.assertTrue(keys[0].startswith(R.CHAT_RELAY + f" {self.user} {SID} -- claude "))

    def test_without_a_link_only_its_own_due_snooze_counts(self):
        for change, in_store in (({"until": self.now + DAY}, True), ({"by_hand": True}, True),
                                 ({"declared": False}, True), ({"limit": True}, True), ({"fired": None}, True),
                                 ({"state": "done"}, True), ({}, False)):
            with self.subTest(change=change, in_store=in_store):
                got, keys = self.root_case(chat=False, task_change=change, meta_in_store=in_store)
                self.assertEqual(got, "ng")
                self.assertEqual(keys, [])

    def test_a_linked_one_as_before(self):
        got, keys = self.root_case(chat=False, task_change={"until": self.now + DAY}, linked=True)
        self.assertEqual(got, "ok")


if __name__ == "__main__":
    unittest.main()
