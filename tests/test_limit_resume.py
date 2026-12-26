"""使用量の上限で止まったチャットを、明けたら続けさせる (2026-12-11): the notice read, the wait kept and
ended, and the one line sent when the time has passed or the login file changed."""
import datetime
import unittest

from test_shared_search import load_backend

B = load_backend()
UTC = datetime.timezone.utc


def at(*a):
    return datetime.datetime(*a, tzinfo=UTC).timestamp()


class ResetTimeTest(unittest.TestCase):
    def test_the_notice_s_time(self):
        ref = at(2026, 12, 11, 4, 0)
        self.assertEqual(B.limit_reset_time("You've hit your 5-hour limit · resets 9:30am (UTC)", ref), at(2026, 12, 11, 9, 30))
        self.assertEqual(B.limit_reset_time("You've hit your limit · resets 3am (UTC)", ref), at(2026, 12, 12, 3, 0))  # tomorrow
        self.assertEqual(B.limit_reset_time("You've hit your weekly limit · resets Dec 14, 5pm (UTC)", ref), at(2026, 12, 14, 17, 0))
        self.assertEqual(B.limit_reset_time("resets 17:00 (UTC)", ref), at(2026, 12, 11, 17, 0))
        self.assertIsNone(B.limit_reset_time("You've hit your limit", ref))
        self.assertIsNone(B.limit_reset_time("resets 9 (UTC)", ref))
        # the machine's own zone (2026-12-11: root's said (Asia/Tokyo), read as nothing)
        self.assertEqual(B.limit_reset_time("You've hit your 5-hour limit · resets 9:50pm (Asia/Tokyo)", ref), at(2026, 12, 11, 12, 50))
        self.assertEqual(B.limit_reset_time("You've hit your weekly limit · resets Dec 13, 8pm (Asia/Tokyo)", ref), at(2026, 12, 13, 11, 0))
        self.assertIsNone(B.limit_reset_time("resets 9:50pm (Nowhere/Zone)", ref))

    def test_what_is_a_notice(self):
        for yes in ("You've hit your 5-hour limit · resets 9:30am (UTC)", "You’ve hit your weekly limit",
                    "Claude usage limit reached. Your limit will reset at 3pm (UTC)."):
            self.assertTrue(B.LIMIT_RE.search(yes), yes)
        for no in ("The rate limit resets every hour.", "I hit a limit in the API", "limit"):
            self.assertFalse(B.LIMIT_RE.search(no), no)


class WaitTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        B.LIMIT_WAITS = Path(tempfile.mkdtemp()) / "limit-waits.json"
        B._limit_waits = None
        self.sent, self.tasks, self.events = [], [], []
        self.metas = {"aaaaaaaaaa01": {"preset": "claude-tui", "tmux_location": "container"}}
        self.cred = [100, 400]
        self.card = False
        self.saved = {k: getattr(B, k) for k in ("load_meta", "spawn_kind_of", "_limit_cred", "_asks_open", "send_message_waking",
                                                  "set_task", "task_user_sent", "append_event", "load_task", "save_task")}
        B.load_meta = lambda sid: self.metas.get(sid)
        B.spawn_kind_of = lambda sid: "devbox"
        B._limit_cred = lambda place, slow=True: self.cred
        B._asks_open = lambda sid: self.card
        B.send_message_waking = lambda sid, text, **kw: self.sent.append((sid, text, kw.get("from_user")))
        self.task_now = {}              # the ✅ as set_task left it (the check reads it back)

        def set_task(sid, task, **kw):
            self.tasks.append((sid, task["text"]))
            self.task_now[sid] = dict(task)
        B.set_task = set_task
        B.load_task = lambda sid: self.task_now.get(sid)
        B.save_task = lambda sid, task: self.task_now.__setitem__(sid, dict(task))
        B.task_user_sent = lambda sid: None
        B.append_event = lambda sid, ev: self.events.append((sid, ev))

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        B._limit_waits = None

    def notice(self, ts, text="You've hit your 5-hour limit · resets 9:30am (UTC)"):
        B.limit_note_event("aaaaaaaaaa01", {"type": "agent_output", "ai": True, "text": text, "ts": ts})

    def test_after_the_reset_time_it_is_sent_once(self):
        import time
        self.notice(time.time() - 6 * 3600, text="You've hit your limit")     # not read: 5 hours on
        B._limit_check_once()
        B._limit_check_once()
        self.assertEqual(self.sent, [("aaaaaaaaaa01", B.LIMIT_RESUME_TEXT, "⏰ AI座")])
        self.assertEqual(self.tasks[-1], ("aaaaaaaaaa01", "⏰ 上限明けで続きを頼んだ"))

    def test_before_the_time_nothing_unless_the_login_changed(self):
        import time
        self.notice(time.time(), text="You've hit your limit")
        B._limit_check_once()
        self.assertEqual(self.sent, [])
        self.cred = [200, 410]          # logged in again: the file's time and size changed
        B._limit_check_once()
        self.assertEqual(len(self.sent), 1)

    def test_the_stop_is_shown(self):
        """2026-12-11, the user."""
        # 18:59 UTC + the five-hour fallback coincides with 23:59.
        # The same reset is deduplicated, an unrelated stop must still show.
        ref = at(2026, 12, 19, 18, 59)
        full = []
        B.set_task = lambda sid, task, **kw: (full.append(task), self.task_now.__setitem__(sid, dict(task)))
        self.notice(ref, text="You've hit your limit · resets 11:59pm (UTC)")
        self.assertEqual(full[0]["state"], "snooze")
        self.assertTrue(full[0]["limit"])
        self.assertTrue(full[0]["limit_known"])
        self.assertTrue(full[0]["text"].startswith("⏳ 上限で止まった(明け "))
        line = [ev for sid, ev in self.events if ev.get("limit_until")]
        self.assertEqual(len(line), 1)
        self.assertEqual(line[0]["msg"]["key"], "limit.stopped")
        full.clear()
        self.notice(ref, text="You've hit your limit")
        self.assertEqual(full, [])
        self.notice(ref + 120, text="You've hit your limit")
        self.assertEqual(len(full), 1)
        self.assertFalse(full[0]["limit_known"])

    def test_a_login_written_after_the_notice_is_seen_without_a_first_look(self):
        """2026-12-11: root renewed its login while nothing could look at root; the first look came after."""
        import time
        self.notice(time.time() - 600, text="You've hit your limit")
        self.cred = None                                    # root's window closed: not looked at
        B._limit_check_once()
        self.assertEqual(self.sent, [])
        self.cred = [int(time.time()) - 60, 500]           # then seen, written after the notice
        B._limit_check_once()
        self.assertEqual(len(self.sent), 1)

    def test_a_word_after_the_notice_ends_the_wait(self):
        import time
        self.notice(time.time() - 6 * 3600, text="You've hit your limit")
        B.limit_note_event("aaaaaaaaaa01", {"type": "user_message", "text": "続けて"})
        B._limit_check_once()
        self.assertEqual(self.sent, [])

    def test_not_while_a_card_waits(self):
        import time
        self.notice(time.time() - 6 * 3600, text="You've hit your limit")
        self.card = True
        B._limit_check_once()
        self.assertEqual(self.sent, [])
        self.card = False
        B._limit_check_once()
        self.assertEqual(len(self.sent), 1)

    def test_the_email_box_says_it_sent(self):
        import time
        self.metas["aaaaaaaaaa01"] = {"preset": "mail-tui", "tmux_location": "host"}
        B.spawn_kind_of = lambda sid: "mail"
        self.notice(time.time() - 6 * 3600, text="You've hit your limit")
        B._limit_check_once()
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(any("AI座 が" in ev.get("text", "") for _, ev in self.events))

    def test_codex_s_screen_words_are_not_its_notice(self):
        """Codex's stop is told from its records (limit_note_codex), not from a reply that quotes the words."""
        import time
        self.metas["aaaaaaaaaa01"] = {"preset": "codex-tui"}
        self.notice(time.time() - 6 * 3600, text="You've hit your limit")
        B._limit_check_once()
        self.assertEqual(self.sent, [])

    # 2026-12-14 (the user, via the aiza 担当): Codex too; 作業中だったもの全部 resumed, but not one a person
    # stopped, nor one whose 待ち became 済み・寝かせ meanwhile.
    def codex_stop(self, resets, ts=None, preset="codex-tui", **meta):
        import time
        self.metas["aaaaaaaaaa01"] = {"preset": preset, "tmux_location": "container", **meta}
        B.limit_note_codex("aaaaaaaaaa01", {"type": "limit", "resets": int(resets), "ts": ts or time.time()})

    def test_codex_stop_waits_until_its_reset(self):
        import time
        self.codex_stop(time.time() + 120)
        self.assertTrue(self.task_now["aaaaaaaaaa01"]["limit"])
        self.assertEqual([ev["msg"]["key"] for _, ev in self.events if ev.get("limit_until")], ["limit.stopped_codex"])
        B._limit_check_once()
        self.assertEqual(self.sent, [])                     # not yet; no login file is looked at for Codex
        with B._limit_lock:
            B._limit_load()["aaaaaaaaaa01"]["resets"] = time.time() - 1
        B._limit_check_once()
        self.assertEqual(self.sent, [("aaaaaaaaaa01", B.LIMIT_RESUME_TEXT, "⏰ AI座")])

    def test_codex_root_shell_and_the_same_stop_twice(self):
        import time
        r = int(time.time() + 300)
        self.codex_stop(r, preset="root-shell", launch="codex")
        self.codex_stop(r, preset="root-shell", launch="codex")         # its records and its chat's own word
        self.assertEqual(len([1 for _, ev in self.events if ev.get("limit_until")]), 1)
        self.assertEqual(B._limit_load()["aaaaaaaaaa01"]["place"], "codex:devbox")

    def test_codex_old_or_odd_resets_are_ignored(self):
        import time
        self.codex_stop(time.time() - 10)
        self.codex_stop(time.time() + 200 * 86400)
        self.assertEqual(B._limit_load(), {})

    def test_a_person_s_stop_drops_it(self):
        import time
        self.notice(time.time() - 6 * 3600, text="You've hit your limit")
        B.limit_forget("aaaaaaaaaa01", "stopped by a person")
        self.assertEqual(self.task_now["aaaaaaaaaa01"]["state"], "working")
        self.metas["aaaaaaaaaa01"]["stopped"] = True
        B._limit_check_once()
        self.assertEqual(self.sent, [])

    def test_done_or_snoozed_meanwhile_is_not_resumed(self):
        import time
        for state in ("done", "snooze", "you"):
            self.notice(time.time() - 6 * 3600, text="You've hit your limit")
            self.task_now["aaaaaaaaaa01"] = {"state": state, "text": "", "until": time.time() + 3600}
            B._limit_check_once()
            self.assertEqual(self.sent, [], state)
            self.assertEqual(B._limit_load(), {})


if __name__ == "__main__":
    unittest.main()
