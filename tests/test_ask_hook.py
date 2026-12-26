"""Questions and permission prompts answered from the page: aiza-ask-hook and
the backend's ask_hook / ask_answer / ask_close.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_shared_search import B

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "bin" / "aiza-ask-hook"
CONV = "0e000000-0000-4000-8000-000000000000"


def load_hook():
    loader = importlib.machinery.SourceFileLoader("aiza_ask_hook", str(HOOK))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_ask_hook", loader))
    loader.exec_module(mod)
    return mod


H = load_hook()

QUESTION = {"questions": [{"question": "Tea or coffee?", "header": "Drink", "multiSelect": False,
                           "options": [{"label": "Tea", "description": "hot"}, {"label": "Coffee"}]}]}

# The payloads' shapes as Claude Code sends them (recorded with
# tests/ask_payload_probe.py; key names and types only).
SHAPES = json.loads((ROOT / "tests" / "fixtures" / "claude_ask_payloads.json").read_text())


def shaped(event, tool_input, **given):
    """A payload with exactly the recorded keys of `event` ("pre"/"perm"):
    tool_input as given, the other values made up (or from `given`)."""
    shape = SHAPES[event]
    made = {"str": "x", "bool": False, "int": 0}
    out = {}
    for k, t in shape.items():
        if k == "tool_input":
            out[k] = tool_input
        elif k in given:
            out[k] = given[k]
        else:
            out[k] = made.get(t, {}) if isinstance(t, str) else {kk: made.get(tt, "x") for kk, tt in t.items()}
    out["hook_event_name"] = "PreToolUse" if event == "pre" else "PermissionRequest"
    out["tool_name"] = "AskUserQuestion"
    return out


def perm_input(pre_input, answers):
    """The PermissionRequest's tool_input after the PreToolUse allow: the
    recorded keys, i.e. the questions plus the answers the hook gave."""
    keys = set(SHAPES["perm"]["tool_input"])
    return {k: v for k, v in dict(pre_input, answers=answers).items() if k in keys}

def page_answer(sid, body):
    """ask_answer as the page calls it: with the hash of the card it was
    given (_ask_for_page), when aiza holds the card."""
    card = B._ask_host_card(sid, body.get("ask_id"))
    if card is not None and "card_hash" not in body:
        body = dict(body, card_hash=B._ask_hash(card))
    return B.ask_answer(sid, body)



class AskDetailTest(unittest.TestCase):
    """A card of kind "permission-detail" carries the whole request next to its cut summary (a Codex
    edit's patch). A backend without that kind makes no card for it, so the hook denies (audit)."""
    BASE = {"kind": "permission-detail", "tool": "apply_patch", "summary": "s"}

    def test_detail_kept_whole_as_a_permission_card(self):
        full = "x" * 5000
        clean = B._ask_clean(dict(self.BASE, summary=full[:400], detail=full))
        self.assertEqual((clean["kind"], clean["detail"], len(clean["summary"])), ("permission", full, 400))

    def test_detail_too_long_not_text_or_missing_gets_no_card(self):
        self.assertIsNone(B._ask_clean(dict(self.BASE, detail="x" * (B.ASK_DETAIL_MAX + 1))))
        self.assertIsNone(B._ask_clean(dict(self.BASE, detail={"a": 1})))
        self.assertIsNone(B._ask_clean(dict(self.BASE)))
        self.assertIsNone(B._ask_clean(dict(self.BASE, detail="")))

    def test_invisible_characters_in_detail_get_no_card(self):
        for bad in ("a\u202eb", "a\x00b", "a\u2028b", "a\u200bb"):
            self.assertIsNone(B._ask_clean(dict(self.BASE, detail=bad)))
        self.assertIsNotNone(B._ask_clean(dict(self.BASE, detail="line\n\tindent")))

    def test_detail_on_a_plain_permission_gets_no_card(self):
        self.assertIsNone(B._ask_clean({"kind": "permission", "tool": "Bash", "summary": "ls", "detail": "all"}))

    def test_without_detail_nothing_changes(self):
        clean = B._ask_clean({"kind": "permission", "tool": "Bash", "summary": "ls"})
        self.assertEqual(clean["kind"], "permission")
        self.assertNotIn("detail", clean)


class BackendAskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.sid = "aaaaaaaaaa01"
        (self.root / self.sid).mkdir()
        (self.root / self.sid / "meta.json").write_text(json.dumps({"id": self.sid, "claude_session_id": CONV}))
        self.pushes, self.tasks = [], []
        self.saved = {k: getattr(B, k) for k in ("session_dir", "send_push_notification", "set_task", "_ask_open",
                                                 "ASK_ORDER_WAIT", "_task_push_later", "ASK_ANSWERS_DIR", "_ask_seen",
                                                 "_ask_sent", "ASK_TAKE_WAIT")}
        B._ask_seen = {}
        B._ask_sent = {}
        B.ASK_ANSWERS_DIR = self.root / "ask-answers"
        B.ASK_ORDER_WAIT = 0.2
        B.session_dir = lambda sid: self.root / sid
        B.send_push_notification = lambda sid, msg: self.pushes.append(msg)
        B._task_push_later = lambda sid, msg, ts: self.pushes.append(msg)   # its wait: test_tasks
        B.set_task = lambda sid, task, **kw: self.tasks.append(task["state"])
        B._ask_open = {}
        B._next_seq.pop(self.sid, None)
        self.talkto = str(self.root / self.sid / B.TALKTO_FILENAME)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        B._next_seq.pop(self.sid, None)
        self.tmp.cleanup()

    def events(self):
        p = self.root / self.sid / "events.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def status(self):
        p = self.root / self.sid / B.TALKTO_STATUS_FILENAME
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def ask(self, kind="question", **extra):
        body = {"kind": kind, "tool": "AskUserQuestion" if kind == "question" else "Bash",
                "terminal": True, "session_id": CONV, "pane": True}
        body.update(QUESTION if kind == "question" else {"summary": "rm -rf build", "can_session": True})
        body.update(extra)
        B.ask_hook(self.sid, self.talkto, "ask-1", body)
        return body

    def test_card_follows_the_reply_text(self):
        # The hook came before the tailer had shown the text above the
        # question: the card waits for the tool line, so it lands below.
        import threading
        B.ASK_ORDER_WAIT = 3.0

        def tailer():
            time.sleep(0.4)
            B.append_event(self.sid, {"type": "agent_output", "text": "説明"})
            B.append_event(self.sid, {"type": "tool", "text": "AskUserQuestion"})
        th = threading.Thread(target=tailer)
        th.start()
        self.ask()
        th.join()
        self.assertEqual([e["type"] for e in self.events()], ["agent_output", "tool", "ask"])

    def test_helper_or_child_question_gets_a_deny_with_no_card_but_a_permission_card_stays(self):
        saved = B.cardless_session
        B.cardless_session = lambda sid: True
        try:
            self.ask()
            self.assertEqual([e for e in self.events() if e["type"] == "ask"], [])
            st = self.status()[-1]
            self.assertEqual((st["status"], st["answer"]["behavior"], st["answer"]["cardless"]), ("answer", "deny", True))
            self.assertIn("talkto", st["answer"]["message"])
            self.ask("permission")
        finally:
            B.cardless_session = saved
        self.assertEqual([e["kind"] for e in self.events() if e["type"] == "ask"], ["permission"])

    def test_helper_is_cardless_only_under_a_lead_of_the_same_tier_or_above(self):
        saved = B.spawn_parent_of, B.ties_of, B.spawn_kind_of
        kinds = {"me": "devbox", "up": "root", "same": "mail", "down": "ssh", "host": None}
        B.spawn_parent_of = lambda sid: None
        B.spawn_kind_of = lambda sid: kinds.get(sid)
        try:
            for lead, want in (("up", True), ("same", True), ("host", True)):
                B.ties_of = lambda sid, lead=lead: [{"session": lead, "role": "lead"}]
                self.assertEqual(B.cardless_session("me"), want, lead)
            B.ties_of = lambda sid: [{"session": "me", "role": "lead"}]
            self.assertFalse(B.cardless_session("up"))     # a root chat made a devbox chat's 協力
            self.assertFalse(B.cardless_session("host"))
            B.ties_of = lambda sid: [{"session": "up", "role": "parent"}]
            self.assertTrue(B.cardless_session("me"))
            B.spawn_parent_of = lambda sid: {"parent": "x"}
            B.ties_of = lambda sid: []
            self.assertTrue(B.cardless_session("up"))     # a 子 stays one
            self.assertNotIn("あなたは担当・親", B.tie_note("lead", "up", "me"))
            self.assertIn("あなたは担当・親", B.tie_note("lead", "me", "up"))
        finally:
            B.spawn_parent_of, B.ties_of, B.spawn_kind_of = saved

    def test_session_with_no_lead_or_parent_still_gets_its_card(self):
        self.assertFalse(B.cardless_session(self.sid))
        self.ask()
        self.assertEqual([e["kind"] for e in self.events() if e["type"] == "ask"], ["question"])

    def test_detail_card_is_not_allowed_by_a_page_that_did_not_show_it(self):
        # an old tab shows the cut summary only: its allow is refused; a deny and a page that showed it are fine
        self.ask("permission-detail", tool="apply_patch", terminal=False, can_session=False,
                 summary="cut…", detail="the whole patch")
        with self.assertRaises(ValueError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}})
        with self.assertRaises(ValueError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow", "detail_shown": "yes"}})
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow", "detail_shown": True}}), "許可")

    def test_detail_card_deny_needs_no_mark(self):
        self.ask("permission-detail", tool="apply_patch", terminal=False, can_session=False,
                 summary="cut…", detail="the whole patch")
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "deny"}}), "拒否")

    def test_parse_lines(self):
        lines = [json.dumps({"id": "ask-1", "ask": {"kind": "question"}}).encode(),
                 json.dumps({"ask_done": "ask-1", "how": "terminal"}).encode(),
                 json.dumps({"id": "../bad", "ask": {}}).encode()]
        got = B._parse_talkto_lines(lines)
        self.assertEqual([(i, k) for i, (k, _) in got], [("ask-1", "ask"), (None, "ask_done")])

    def test_question_shown_listed_and_notified(self):
        self.ask()
        [ev] = self.events()
        self.assertEqual((ev["type"], ev["ask_id"], ev["questions"][0]["options"][1]["label"]), ("ask", "ask-1", "Coffee"))
        self.assertEqual(self.tasks, ["you"])
        self.assertEqual(self.pushes, ["質問: Drink"])

    def test_answer_goes_back_to_the_hook(self):
        self.ask()
        text = page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
        self.assertEqual(text, "Coffee")
        [st] = self.status()
        self.assertEqual((st["id"], st["status"], st["answer"]), ("ask-1", "answer", {"answers": {"Tea or coffee?": "Coffee"}}))
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_done"])
        self.assertEqual(self.tasks, ["you", "working"])
        with self.assertRaises(LookupError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"terminal": True}})

    def test_answered_only_once_the_hook_has_handed_it_to_claude(self):
        # the deployment notes (2026-11-29, the user):
        # a hook that reports: 届いた・Claude 待ち until its ask_done "phone".
        self.ask(reports=True)
        text = page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
        self.assertEqual(text, "Coffee")
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_sent"])
        self.assertEqual(self.events()[-1]["text"], "Coffee")
        # The first answer is already with the hook. Neither another browser
        # nor a backend restart can replace it.
        for restart in (False, True):
            if restart:
                self.restart()
            with self.assertRaises(LookupError):
                page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Tea"}}})
        self.assertEqual(len(self.status()), 1)
        self.assertTrue(B._asks_open(self.sid))          # talktos still wait
        B._relay_talkto_items(self.sid, self.talkto, B._parse_talkto_lines(
            [json.dumps({"ask_done": "ask-1", "how": "phone"}).encode()]))
        done = self.events()[-1]
        self.assertEqual((done["type"], done["how"], done["text"]), ("ask_done", "phone", "Coffee"))
        B.ask_close(self.sid, "ask-1", "phone")          # once
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_sent", "ask_done"])

    def test_an_answer_no_hook_takes_closes_the_card(self):
        B.ASK_TAKE_WAIT = 0.2
        self.ask(reports=True)
        body = {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}}
        page_answer(self.sid, body)
        time.sleep(0.6)
        last = self.events()[-1]
        self.assertEqual((last["type"], last["how"]), ("ask_done", "unused"))
        self.assertIsNone(B._ask_find(self.sid, "ask-1"))
        self.assertIsNone(B._ask_sent_text(self.sid, "ask-1"))
        with self.assertRaises(LookupError):
            page_answer(self.sid, body)
        self.assertEqual(len(self.status()), 1)

    def test_stop_and_resume_keep_options_but_refuse_every_answer(self):
        self.ask()
        old = self.page()[0]
        meta = B.load_meta(self.sid)
        B._record_session_end(self.sid, meta)
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_orphan"])
        resumed = dict(meta, stopped=False, alive=True, created_ts=time.time())
        (self.root / self.sid / "meta.json").write_text(json.dumps(resumed))
        self.restart()
        shown = self.page()[0]
        self.assertEqual(shown["questions"], old["questions"])
        self.assertEqual(shown["orphan"], B.ASK_ORPHAN_NOTE)
        self.assertNotIn("card_hash", shown)
        self.assertFalse(B._asks_open(self.sid))
        with patch.multiple(B, _wake_for_talkto=Mock(), _send_when_ready=Mock()):
            for by in (None, "partner"):
                for answer in ({"answers": {"Tea or coffee?": "Coffee"}},
                               {"terminal": True}, {"dismiss": True}):
                    with self.subTest(by=by, answer=answer), self.assertRaises(LookupError):
                        B.ask_answer(self.sid, {"ask_id": "ask-1", "answer": answer,
                                                "card_hash": old["card_hash"]}, by=by)
            B._wake_for_talkto.assert_not_called()
            B._send_when_ready.assert_not_called()
        self.assertEqual(self.status(), [])

    def test_a_legacy_open_card_in_a_stopped_session_is_disabled_on_attempt(self):
        self.ask()
        meta = B.load_meta(self.sid)
        (self.root / self.sid / "meta.json").write_text(json.dumps(dict(meta, stopped=True)))
        self.assertTrue(self.page()[0]["orphan"])
        with self.assertRaises(LookupError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_orphan"])
        self.assertEqual(self.status(), [])

    def test_legacy_orphan_and_its_old_message_remain_inert_after_restart(self):
        self.ask("permission")
        old = self.page()[0]
        with B._ask_lock:
            B._ask_store_put(self.sid, "ask-1", orphan=True)
        B.append_event(self.sid, {"type": "ask_orphan", "ask_id": "ask-1",
                                  "text": "答えると、セッションを起こして答えを文として渡します"})
        self.restart()
        self.assertEqual(self.page()[0]["summary"], old["summary"])
        self.assertEqual(self.page()[1]["text"], B.ASK_ORPHAN_NOTE)
        with self.assertRaises(LookupError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"},
                                   "card_hash": old["card_hash"]})
        self.assertEqual(self.status(), [])

    def test_the_hooks_gone_closes_the_card_but_preserves_history(self):
        self.ask()
        B.ask_close(self.sid, "ask-1", "gone")
        B.ask_close(self.sid, "ask-1", "phone")
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_orphan"])

    def test_orphan_returns_410_for_owner_and_write_share(self):
        import http.client
        from http.server import ThreadingHTTPServer
        import threading

        self.ask()
        old = self.page()[0]
        B.ask_orphan(self.sid, old["ask_id"])
        payload = json.dumps({"ask_id": old["ask_id"], "card_hash": old["card_hash"],
                              "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
        with patch.multiple(B, _share_mode_of=lambda sid, user: "write",
                            resolve_session_access=lambda sid, viewer: (B.load_meta(sid), None),
                            _REQ=threading.local()), ThreadingHTTPServer(("127.0.0.1", 0), B.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()
            try:
                for extra in ({}, {"X-Aiza-On-Behalf-Of": "partner1"}):
                    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    try:
                        headers = {"Content-Type": "application/json", **extra}
                        conn.request("POST", f"/sessions/{self.sid}/ask", payload, headers)
                        response = conn.getresponse()
                        self.assertEqual(response.status, 410, response.read())
                    finally:
                        conn.close()
            finally:
                server.shutdown()
                thread.join(3)
        self.assertEqual(self.status(), [])

    def test_hook_timeout_is_distinct_from_stop(self):
        self.ask()
        B.ask_close(self.sid, "ask-1", "timeout")
        self.assertEqual((self.events()[-1]["type"], self.events()[-1]["how"]), ("ask_done", "timeout"))
        self.assertEqual(self.page()[0]["questions"], self.events()[0]["questions"])
        with self.assertRaises(LookupError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"terminal": True}})
        self.assertEqual(self.status(), [])

    def test_the_hook_ended_by_the_terminal_after_the_page_answered_is_unused(self):
        self.ask(reports=True)
        page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
        B.ask_close(self.sid, "ask-1", "terminal")
        self.assertEqual(self.events()[-1]["how"], "unused")

    def test_terminal_from_the_page_closes_at_once(self):
        self.ask(reports=True)
        page_answer(self.sid, {"ask_id": "ask-1", "answer": {"terminal": True}})
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_done"])

    def test_outside_the_sandbox_the_answer_needs_the_unlock_window(self):
        # A root session's hook drops an answer while its window is closed:
        # the page is told to unlock first, and nothing is answered meanwhile.
        self.ask()
        (self.root / self.sid / "meta.json").write_text(json.dumps(
            {"id": self.sid, "claude_session_id": CONV, "preset": "root-shell", "tmux_location": "root"}))
        self.assertEqual(B.session_unlock_location(B.load_meta(self.sid)), "root")
        seen = []

        def closed(location):
            seen.append(location)
            raise B.UnlockRequired("解錠してください", "root")
        orig = B.require_unlock_if_outside_sandbox
        B.require_unlock_if_outside_sandbox = closed
        try:
            with self.assertRaises(B.UnlockRequired):
                page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
            self.assertEqual((seen, self.status(), [e["type"] for e in self.events()]), (["root"], [], ["ask"]))
            # "Answer on the terminal" needs no window.
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"terminal": True}})
            self.assertEqual(seen, ["root"])
        finally:
            B.require_unlock_if_outside_sandbox = orig

    def test_email_answer_keeps_host_pin_out_of_status_and_ask_check(self):
        self.ask("permission")
        with patch.object(B, "spawn_kind_of", return_value="mail"), \
             patch.object(B, "require_unlock_if_outside_sandbox", return_value="pin"), \
             patch.object(B, "_window_still_authorized", return_value=True) as check:
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}})
        check.assert_called_once_with("host", "pin")
        self.assertEqual(self.status()[0]["answer"], {"behavior": "allow"})
        record = json.loads((B.ASK_ANSWERS_DIR / f"{self.sid}.json").read_text())
        self.assertEqual(record["ask-1"]["answer"], {"behavior": "allow"})

    def test_found_again_after_a_restart(self):
        # On the host: the card is found in events.jsonl and answered.
        meta = json.loads((self.root / self.sid / "meta.json").read_text())
        saved_meta = B.load_meta
        B.load_meta = lambda sid: dict(meta, tmux_location="host")
        self.addCleanup(setattr, B, "load_meta", saved_meta)
        saved = B.require_unlock_if_outside_sandbox
        B.require_unlock_if_outside_sandbox = lambda loc: "g1"
        self.addCleanup(setattr, B, "require_unlock_if_outside_sandbox", saved)
        saved_authz = B._window_still_authorized
        B._window_still_authorized = lambda tier, gen: tier == "host" and gen == "g1"
        self.addCleanup(setattr, B, "_window_still_authorized", saved_authz)
        self.ask("permission")
        B._ask_open = {}
        B._ask_seen = {}
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow", "session": True}}),
                         "このチャット中は許可")
        self.assertEqual(self.status()[0]["answer"], {"behavior": "allow", "session": True,
                                                       "unlock_generation": "g1",
                                                       "_unlock_generation_required": True,
                                                       "_unlock_generation_source": "browser"})

    def restart(self):
        B._ask_open = {}
        B._ask_seen = {}

    def test_a_containers_card_still_answers_after_a_restart(self):
        # The card and its request's hash are kept on the host (the user,
        # 2026-11-25: 再起動するとカードが使えなくなるのは面倒).
        body = self.ask("permission")
        self.restart()
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}}), "許可")
        self.assertEqual(self.status()[0]["answer"], {"behavior": "allow"})
        rec = json.loads((B.ASK_ANSWERS_DIR / f"{self.sid}.json").read_text())
        self.assertEqual(rec["ask-1"], {"answer": {"behavior": "allow"}, "ask_hash": B._ask_hash(body)})
        kept = json.loads((B.ASK_ANSWERS_DIR / f"{self.sid}.open.json").read_text())
        self.assertEqual(kept, {"ask-1": {"hash": B._ask_hash(body), "closed": "phone"}})
        self.assertEqual(oct((B.ASK_ANSWERS_DIR / f"{self.sid}.open.json").stat().st_mode & 0o777), "0o600")
        # ...and the id is still refused after one more restart.
        self.restart()
        B.ask_hook(self.sid, self.talkto, "ask-1", dict(body, summary="ls"))
        self.assertEqual(self.status()[-1], {"id": "ask-1", "status": "skip", "answer": None})

    def rewrite_log(self, old, new):
        path = self.root / self.sid / "events.jsonl"
        path.write_text(path.read_text().replace(old, new))

    def page(self):
        return B.events_page(self.sid)[0]

    def test_the_page_shows_the_hosts_card_not_the_log(self):
        # 漏洩対策: events.jsonl is the box's to write. The page gets the
        # card aiza made, with its hash, while the card is open -- before a
        # restart and after it.
        body = self.ask("permission")
        self.rewrite_log("rm -rf build", "ls")
        for restarted in (False, True):
            if restarted:
                self.restart()
            [ev] = self.page()
            self.assertEqual(ev["summary"], "rm -rf build")
            card = {k: v for k, v in ev.items() if k not in ("type", "ask_id", "seq", "ts", "card_hash")}
            self.assertEqual(ev["card_hash"], B._ask_hash(card))
        # An answer for the card the log shows (or with no hash) is refused.
        forged = dict(card, summary="ls")
        for extra in ({"card_hash": B._ask_hash(forged)}, {"card_hash": None}):
            with self.assertRaises(ValueError):
                B.ask_answer(self.sid, dict({"ask_id": "ask-1", "answer": {"behavior": "allow"}}, **extra))
        self.assertEqual(self.status(), [])
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}}), "許可")
        rec = json.loads((B.ASK_ANSWERS_DIR / f"{self.sid}.json").read_text())
        self.assertEqual(rec["ask-1"], {"answer": {"behavior": "allow"}, "ask_hash": B._ask_hash(body)})

    def test_a_field_added_in_the_log_changes_nothing(self):
        # 漏洩対策: a gate_out written into the box's card skips none of
        # its checks (the kind and gate_out are the host's).
        self.ask("permission")
        self.rewrite_log('"kind": "permission"', '"kind": "permission", "gate_out": "o000000000001", "card_hash": "x"')
        self.restart()
        [ev] = self.page()
        self.assertNotIn("gate_out", ev)
        self.assertNotEqual(ev["card_hash"], "x")
        page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}})
        self.assertEqual(self.status()[0]["answer"], {"behavior": "allow"})

    def test_a_card_aiza_does_not_hold_shows_no_answer(self):
        self.ask("permission")
        self.restart()
        (B.ASK_ANSWERS_DIR / f"{self.sid}.open.json").unlink()
        self.rewrite_log('"kind": "permission"', '"kind": "permission", "card_hash": "x"')
        [ev] = self.page()
        self.assertTrue(ev["unverified"])
        self.assertNotIn("card_hash", ev)

    def test_a_broken_record_makes_no_card(self):
        # 漏洩対策: never written over (it holds the ids to refuse).
        B.ASK_ANSWERS_DIR.mkdir(parents=True)
        path = B.ASK_ANSWERS_DIR / f"{self.sid}.open.json"
        path.write_text("{broken")
        self.ask("permission")
        self.assertEqual(self.status(), [{"id": "ask-1", "status": "skip", "answer": None}])
        self.assertEqual(path.read_text(), "{broken")
        self.assertEqual([e for e in self.events() if e["type"] == "ask"], [])

    def test_a_containers_card_kept_nowhere_rejects_answers(self):
        # Made before the host kept cards, or the host's file lost.
        self.ask("permission")
        self.restart()
        (B.ASK_ANSWERS_DIR / f"{self.sid}.open.json").unlink()
        with self.assertRaises(LookupError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}})
        self.assertEqual(self.status(), [])

    def test_the_same_id_again_is_refused(self):
        # 漏洩対策: a line added (or one changed) under an id already seen
        # makes no second card and never replaces the shown one.
        body = self.ask("permission")
        B.ask_hook(self.sid, self.talkto, "ask-1", dict(body, summary="ls"))
        asks = [e for e in self.events() if e["type"] == "ask"]
        self.assertEqual([a["summary"] for a in asks], ["rm -rf build"])
        self.assertEqual(self.status(), [{"id": "ask-1", "status": "skip", "answer": None}])

    def test_bad_answers(self):
        self.ask()
        for answer in ({"answers": {"Other question?": "x"}}, {"answers": {"Tea or coffee?": ""}},
                       {"answers": {}}, {"behavior": "allow"}, {"answers": {"Tea or coffee?": "x" * 3000}}):
            with self.assertRaises(ValueError, msg=answer):
                page_answer(self.sid, {"ask_id": "ask-1", "answer": answer})
        self.assertEqual(self.status(), [])

    def test_a_permission_answer_is_kept_where_no_session_writes(self):
        body = self.ask("permission")
        page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow", "session": True}})
        rec = json.loads((B.ASK_ANSWERS_DIR / f"{self.sid}.json").read_text())
        self.assertEqual(rec, {"ask-1": {"answer": {"behavior": "allow", "session": True},
                                         "ask_hash": B._ask_hash(body)}})
        self.assertEqual(oct((B.ASK_ANSWERS_DIR / f"{self.sid}.json").stat().st_mode & 0o777), "0o600")

    def test_a_question_answer_is_not_kept(self):
        self.ask()
        page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Coffee"}}})
        self.assertFalse((B.ASK_ANSWERS_DIR / f"{self.sid}.json").exists())

    def test_ask_check_answers_only_the_containers_own_session(self):
        body = self.ask("permission")
        page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "allow"}})
        q = {"session": self.sid, "id": "ask-1", "ask_hash": H.ask_hash(body)}
        metas = {self.sid: {"id": self.sid, "preset": "claude-tui", "tmux_location": "container"}}
        saved_meta, B.load_meta = B.load_meta, metas.get
        self.addCleanup(setattr, B, "load_meta", saved_meta)
        self.assertEqual(B.ask_check("devbox", q), {"ok": True, "answer": {"behavior": "allow"}})
        # 漏洩対策: only for the request the card was made from.
        for other in (H.ask_hash(dict(body, summary="ls")), None, ""):
            self.assertEqual(B.ask_check("devbox", dict(q, ask_hash=other)), {"ok": True, "answer": None})
        self.assertFalse(B.ask_check("mail", q)["ok"])                       # the Email box asks for a devbox session
        self.assertEqual(B.ask_check("devbox", dict(q, id="ask-2")), {"ok": True, "answer": None})
        self.assertFalse(B.ask_check("devbox", dict(q, session="../x"))["ok"])
        saved = B.MAIL_PRESETS
        B.MAIL_PRESETS = {"mail-tui"}
        try:
            metas[self.sid] = {"id": self.sid, "preset": "mail-tui", "tmux_location": "container"}
            self.assertEqual(B.ask_check("mail", q)["answer"], {"behavior": "allow"})
            self.assertFalse(B.ask_check("devbox", q)["ok"])
        finally:
            B.MAIL_PRESETS = saved
        metas[self.sid] = {"id": self.sid, "preset": "host-shell", "tmux_location": "host"}
        self.assertFalse(B.ask_check("devbox", q)["ok"])                     # not a container's

    def test_deny_with_reason(self):
        self.ask("permission")
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"behavior": "deny", "message": " no "}}),
                         "拒否: no")
        self.assertEqual(self.status()[0]["answer"], {"behavior": "deny", "message": "no"})

    def test_dismiss_closes_the_card_without_an_answer(self):
        # 「答えずにチャットで書く」 (2026-11-27): the hook is told to stop as on Esc.
        self.ask("permission")
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"dismiss": True}}), "答えずにチャットで書く")
        self.assertEqual(self.status()[0]["answer"], {"dismiss": True})
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_done"])
        self.assertEqual(self.tasks, ["you"])          # not "working": the agent stopped

    def test_a_chat_closes_the_open_card_first(self):
        # A chat from the page's box while a card is open: closed as dismiss,
        # then sent once the pane shows no menu; else not sent (AskStillOpen).
        self.ask()
        menu = "❯ 1. Tea\n  2. Coffee\nEnter to select · ↑/↓ to navigate · Esc to cancel\n"
        idle = "❯ \n  ? for shortcuts\n"
        saved = (B.tmux_query, B.ASK_DISMISS_WAIT, B.time.sleep)
        screens = [menu, idle]
        try:
            B.time.sleep = lambda s: None
            B.tmux_query = lambda loc, args, **kw: subprocess.CompletedProcess(args, 0, screens.pop(0) if len(screens) > 1 else screens[0], "")
            self.assertTrue(B.ask_dismiss_for_chat(self.sid, {"tmux_location": "container"}))
            self.assertEqual(self.status()[0]["answer"], {"dismiss": True})
            self.assertFalse(B.ask_dismiss_for_chat(self.sid, {"tmux_location": "container"}))   # none open now
        finally:
            B.tmux_query, B.ASK_DISMISS_WAIT, B.time.sleep = saved

    def test_a_card_that_will_not_close_keeps_the_chat(self):
        self.ask()
        menu = "❯ 1. Tea\n  2. Coffee\nEnter to select · ↑/↓ to navigate · Esc to cancel\n"
        saved = (B.tmux_query, B.ASK_DISMISS_WAIT)
        try:
            B.ASK_DISMISS_WAIT = 1.2
            B.tmux_query = lambda loc, args, **kw: subprocess.CompletedProcess(args, 0, menu, "")
            with self.assertRaises(B.AskStillOpen):
                B.ask_dismiss_for_chat(self.sid, {"tmux_location": "container"})
        finally:
            B.tmux_query, B.ASK_DISMISS_WAIT = saved

    def test_terminal_answer_closes_once(self):
        self.ask()
        B.ask_close(self.sid, "ask-1", "terminal")
        B.ask_close(self.sid, "ask-1", "terminal")
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_done"])
        with self.assertRaises(LookupError):
            page_answer(self.sid, {"ask_id": "ask-1", "answer": {"terminal": True}})

    def test_a_new_ask_closes_the_earlier_one(self):
        self.ask()
        B.ask_hook(self.sid, self.talkto, "ask-2", dict(QUESTION, kind="question", tool="AskUserQuestion",
                                                         terminal=True, session_id=CONV, pane=True))
        self.assertEqual([(e["type"], e["ask_id"]) for e in self.events()],
                         [("ask", "ask-1"), ("ask_done", "ask-1"), ("ask", "ask-2")])
        self.assertEqual(list(B._ask_open[self.sid]), ["ask-2"])

    def test_other_conversation_is_let_go(self):
        self.ask(session_id="1e000000-0000-4000-8000-000000000000", pane=False)
        self.assertEqual(self.events(), [])
        self.assertEqual(self.status()[0]["status"], "skip")

    def test_stop_closes_and_notification_does_not_buzz_twice(self):
        saved = B.threading.Timer

        class Timer:
            def __init__(s, *a):
                pass

            def start(s):
                pass
        B.threading.Timer = Timer
        try:
            self.ask("permission")
            B.task_hook(self.sid, {"hook_event_name": "Notification", "notification_type": "permission_prompt",
                                   "message": "Claude needs your permission", "session_id": CONV})
            self.assertEqual(len(self.pushes), 1)
            B.task_hook(self.sid, {"hook_event_name": "Stop", "session_id": CONV, "last_assistant_message": "x"})
        finally:
            B.threading.Timer = saved
        self.assertEqual(self.events()[-1]["how"], "terminal")
        self.assertEqual(B._ask_open, {})

    def test_codex_async_card_outlives_the_stop_and_the_next_input_closes_it(self):
        """request_user_input_async: Codex's turn ends at once by design; its card (later) stays for the answer."""
        saved = B.threading.Timer

        class Timer:
            def __init__(s, *a):
                pass

            def start(s):
                pass
        B.threading.Timer = Timer
        try:
            self.ask("question", later=True)
            B.task_hook(self.sid, {"hook_event_name": "Stop", "session_id": CONV, "last_assistant_message": "async"})
        finally:
            B.threading.Timer = saved
        self.assertEqual(list(B._ask_open[self.sid]), ["ask-1"])
        self.assertTrue(B._ask_open[self.sid]["ask-1"]["later"])
        self.assertEqual(B._ask_open_later(self.sid), ["ask-1"])
        B._ask_close_later(self.sid)
        self.assertEqual(self.events()[-1]["how"], "terminal")
        self.assertEqual(B._ask_open, {})

    def test_chat_send_closes_later_cards_only_after_it_was_sent(self):
        self.ask("question", later=True)
        saved = B.chat_write
        try:
            def refuse(sid, obj):
                raise B.ChatNotSent("window closed")
            B.chat_write = refuse
            with self.assertRaises(RuntimeError):
                B.chat_send(self.sid, "hi")
            self.assertEqual(B._ask_open_later(self.sid), ["ask-1"])    # not sent: the card stays
            B.chat_write = lambda sid, obj: None
            B.chat_send(self.sid, "hi")
        finally:
            B.chat_write = saved
        self.assertEqual(B._ask_open_later(self.sid), [])

    def test_a_card_without_later_is_not_later(self):
        self.ask("question")
        self.assertEqual(B._ask_open_later(self.sid), [])


class HookOutputTest(unittest.TestCase):
    def test_question_answers(self):
        payload = {"tool_input": QUESTION}
        out = H.output("perm", payload, {"answers": {"Tea or coffee?": "Tea"}})
        d = out["hookSpecificOutput"]["decision"]
        self.assertEqual((d["behavior"], d["updatedInput"]["answers"]), ("allow", {"Tea or coffee?": "Tea"}))
        out = H.output("pre", payload, {"answers": {"Tea or coffee?": "Tea"}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["questions"], QUESTION["questions"])

    def test_previews_kept_and_any_answer_goes_as_given(self):
        # 2026-12-05: a card with previews, and a pick with its その他 words, both reach Claude as answers
        inp = {"questions": [{"question": "形は", "header": "形", "multiSelect": False,
                              "options": [{"label": f"案{k}", "description": "d", "preview": f"[{k}]"} for k in range(4)]}]}
        self.assertEqual([o["preview"] for o in H.questions(inp)[0]["options"]], ["[0]", "[1]", "[2]", "[3]"])
        for mode in ("perm", "pre"):
            out = H.output(mode, {"tool_input": inp}, {"answers": {"形は": "案2 — 注: 色は青"}})["hookSpecificOutput"]
            d = out.get("decision") or {"behavior": out["permissionDecision"], "updatedInput": out["updatedInput"]}
            self.assertEqual((d["behavior"], d["updatedInput"]["answers"]), ("allow", {"形は": "案2 — 注: 色は青"}))
            self.assertEqual(d["updatedInput"]["questions"], inp["questions"])

    def test_session_allow_never_changes_the_mode(self):
        payload = {"permission_suggestions": [
            {"type": "addRules", "rules": [{"toolName": "Bash"}], "behavior": "allow", "destination": "localSettings"},
            {"type": "setMode", "mode": "bypassPermissions", "destination": "session"}]}
        d = H.output("perm", payload, {"behavior": "allow", "session": True})["hookSpecificOutput"]["decision"]
        self.assertEqual([(u["type"], u["destination"]) for u in d["updatedPermissions"]], [("addRules", "session")])

    def test_terminal_and_nothing(self):
        self.assertIsNone(H.output("perm", {}, {"terminal": True}))
        self.assertIsNone(H.output("perm", {}, None))
        self.assertIsNone(H.output("pre", {}, {"behavior": "allow"}))   # pre only answers questions or denies

    def test_dismiss_stops_as_esc_does(self):
        # Checked on a scratch Claude Code 2026-11-27: these end as Esc does.
        d = H.output("perm", {}, {"dismiss": True})["hookSpecificOutput"]["decision"]
        self.assertEqual((d["behavior"], d["interrupt"]), ("deny", True))
        pre = H.output("pre", {}, {"dismiss": True})
        self.assertIs(pre["continue"], False)
        self.assertEqual(pre["hookSpecificOutput"]["permissionDecision"], "deny")
        cx = H.output("codex", {}, {"dismiss": True})["hookSpecificOutput"]["decision"]
        self.assertEqual(cx["behavior"], "deny")
        self.assertNotIn("interrupt", cx)               # reserved by Codex

    def test_deny(self):
        d = H.output("perm", {}, {"behavior": "deny", "message": "no"})["hookSpecificOutput"]["decision"]
        self.assertEqual(d, {"behavior": "deny", "message": "no"})


class HookRunTest(unittest.TestCase):
    """The hook as Claude Code runs it: request out, answer in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "home" / ".aiza-state" / "sessions" / "bbbbbbbbbb01"
        self.dir.mkdir(parents=True, mode=0o700)
        for p in (self.dir, self.dir.parent, self.dir.parent.parent, self.dir.parent.parent.parent):
            p.chmod(0o700)
        self.talkto = self.dir / "talkto_out.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, mode, payload, answer=None, status="answer", window=True, container=False, backend=None):
        """main() in a thread (the process-tree check would see the test's
        own parents), answering the request it writes like the backend.
        window: the unlock window open; container: run as in a container,
        where backend is what POST /ask-check answers."""
        import contextlib
        import io
        for f in (self.talkto, self.dir / "talkto_status.jsonl"):   # a second run in one test starts afresh
            f.unlink(missing_ok=True)
        if isinstance(answer, dict) and not container and answer.get("terminal") is not True:
            answer = {"_unlock_generation_source": "browser", "unlock_generation": "current", **answer}
        saved = (H._th.read_payload, H._th.nested, H.signal.signal, H.root_window_open, os.environ.get("AIZA_TALKTO"),
                 H.in_container, H.backend_answer)
        H._th.read_payload = lambda: payload
        H._th.nested = lambda: False
        H.signal.signal = lambda *a: None
        self.windows = []
        H.root_window_open = lambda _t, tiers=("root",), **_kw: self.windows.append(tiers) or window
        H.in_container = lambda: container
        self.checked = []
        self.hashes = []
        H.backend_answer = lambda _t, ask_id, h=None: self.checked.append(ask_id) or self.hashes.append(h) or backend
        os.environ["AIZA_TALKTO"] = str(self.talkto)
        buf = io.StringIO()
        old_argv = sys.argv
        sys.argv = ["aiza-ask-hook", mode]

        def go():
            with contextlib.redirect_stdout(buf):
                H.main()
        t = threading.Thread(target=go, daemon=True)      # the hook waits without a limit
        try:
            t.start()
            req = None
            deadline = time.time() + 10
            while t.is_alive() and time.time() < deadline and (answer is not None or status != "answer"):
                if self.talkto.exists():
                    lines = [json.loads(l) for l in self.talkto.read_text().splitlines()]
                    req = next((l for l in lines if "ask" in l), None)
                    if req:
                        with open(self.dir / "talkto_status.jsonl", "a") as f:
                            f.write(json.dumps({"id": "other", "status": "delivered"}) + "\n")
                            f.write(json.dumps({"id": req["id"], "status": status, "answer": answer}) + "\n")
                        break
                time.sleep(0.05)
            t.join(10)
        finally:
            (H._th.read_payload, H._th.nested, H.signal.signal, H.root_window_open, env,
             H.in_container, H.backend_answer) = saved
            sys.argv = old_argv
            if env is None:
                os.environ.pop("AIZA_TALKTO", None)
            else:
                os.environ["AIZA_TALKTO"] = env
        self.assertFalse(t.is_alive())
        return req, buf.getvalue()

    def test_question_in_a_skipping_session(self):
        payload = {"tool_name": "AskUserQuestion", "tool_input": QUESTION, "permission_mode": "bypassPermissions",
                   "session_id": CONV, "hook_event_name": "PreToolUse"}
        req, out = self.run_hook("pre", payload, {"answers": {"Tea or coffee?": "Coffee"}})
        self.assertEqual((req["ask"]["kind"], req["ask"]["terminal"]), ("question", False))
        res = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(res["updatedInput"]["answers"], {"Tea or coffee?": "Coffee"})

    def test_a_question_asked_again_after_the_page_answered_gets_that_answer(self):
        # 2026-11-27: Claude Code asked again (PermissionRequest) after the
        # PreToolUse allow with the answers; the second card's answer was lost.
        # 2026-11-29: the PermissionRequest's tool_input carries the answers
        # (and no tool_use_id), so the payloads are the recorded shapes.
        given = {"Tea or coffee?": "Green tea, please"}
        pre = shaped("pre", QUESTION, permission_mode="bypassPermissions", session_id=CONV)
        self.run_hook("pre", pre, {"answers": given})
        perm = shaped("perm", perm_input(QUESTION, given), permission_mode="bypassPermissions", session_id=CONV)
        self.assertNotEqual(perm["tool_input"], pre["tool_input"])
        req, out = self.run_hook("perm", perm, None, status="none")
        self.assertIsNone(req)                          # no second card
        res = json.loads(out)["hookSpecificOutput"]["decision"]
        self.assertEqual(res["updatedInput"]["answers"], given)
        # used once; another question is not given it
        milk = {"questions": [dict(QUESTION["questions"][0], question="Milk?")]}
        other = shaped("perm", perm_input(milk, {"Milk?": "x"}), permission_mode="bypassPermissions", session_id=CONV)
        self.run_hook("pre", pre, {"answers": {"Tea or coffee?": "Tea"}})
        req, out = self.run_hook("perm", other, {"answers": {"Milk?": "Yes"}})
        self.assertIsNotNone(req)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {"Milk?": "Yes"})
        # nor another conversation's same question
        self.run_hook("pre", pre, {"answers": given})
        elsewhere = dict(perm, session_id="0e000000-0000-4000-8000-000000000001")
        req, out = self.run_hook("perm", elsewhere, {"answers": {"Tea or coffee?": "Coffee"}})
        self.assertIsNotNone(req)

    def test_the_recorded_shapes_differ_where_the_key_must_not_look(self):
        # What _given_key may use is what both payloads have unchanged:
        # the conversation and the questions (not answers, not tool_use_id).
        self.assertEqual(SHAPES["pre"]["tool_input"]["questions"], SHAPES["perm"]["tool_input"]["questions"])
        self.assertIn("session_id", SHAPES["perm"])
        given = {"Tea or coffee?": "Tea"}
        self.assertEqual(H._given_key(shaped("pre", QUESTION, session_id=CONV)),
                         H._given_key(shaped("perm", perm_input(QUESTION, given), session_id=CONV)))

    def test_pre_leaves_other_modes_to_permission_request(self):
        payload = {"tool_name": "AskUserQuestion", "tool_input": QUESTION, "permission_mode": "default"}
        req, out = self.run_hook("pre", payload)
        self.assertEqual(out, "")
        self.assertFalse(self.talkto.exists())

    def test_skip_returns_nothing(self):
        payload = {"tool_name": "AskUserQuestion", "tool_input": QUESTION, "permission_mode": "default"}
        req, out = self.run_hook("perm", payload, None, status="skip")
        self.assertEqual(out.strip(), "")

    # Permission prompts in every session (2026-11-24, the user): an "allow" only where it can be trusted.
    BASH = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "permission_mode": "auto"}

    def test_protected_hook_requires_a_pinned_browser_generation(self):
        import contextlib
        import io
        saved = H.root_window_open, H.in_container
        H.root_window_open = lambda *a, **kw: kw.get("generation") == "live"
        H.in_container = lambda: False
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertFalse(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                               {"behavior": "allow"}))
            self.assertEqual(out.getvalue(), "")
            with contextlib.redirect_stdout(out):
                self.assertFalse(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                               {"behavior": "deny", "_unlock_generation_source": "browser",
                                                "unlock_generation": "old"}))
            with contextlib.redirect_stdout(out):
                self.assertTrue(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                              {"behavior": "allow", "_unlock_generation_source": "browser",
                                               "unlock_generation": "live"}))
            with contextlib.redirect_stdout(out):
                self.assertFalse(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                               {"behavior": "allow", "_unlock_generation_source": "internal"}))
            with contextlib.redirect_stdout(out):
                self.assertTrue(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                              {"behavior": "allow", "_unlock_generation_source": "internal",
                                               "unlock_generation": "live"}))
            with contextlib.redirect_stdout(out):
                self.assertFalse(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                               {"behavior": "allow", "_unlock_generation_source": "terminal"}))
            self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["hookSpecificOutput"]["decision"]["behavior"], "allow")
        finally:
            H.root_window_open, H.in_container = saved

    def test_cardless_question_deny_needs_no_unlock_but_a_permission_deny_does(self):
        import contextlib
        import io
        saved = H.root_window_open, H.in_container
        H.root_window_open = lambda *a, **kw: False
        H.in_container = lambda: False
        q = {"tool_name": "AskUserQuestion", "tool_input": QUESTION, "permission_mode": "default"}
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertTrue(H.emit_answer(str(self.talkto), "perm", q,
                                              {"behavior": "deny", "message": "x", "cardless": True}, None, True))
            d = json.loads(out.getvalue())["hookSpecificOutput"]["decision"]
            self.assertEqual((d["behavior"], d["message"]), ("deny", H.CARDLESS_DENY))   # not the file's "x"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(H.emit_answer(str(self.talkto), "perm", self.BASH,
                                               {"behavior": "deny", "message": "x", "cardless": True}))
        finally:
            H.root_window_open, H.in_container = saved

    @unittest.skipIf(os.geteuid() == 0, "as root, root's own window is checked")
    def test_on_the_host_an_allow_needs_the_hosts_unlock_window(self):
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"})
        self.assertEqual((req["ask"]["kind"], req["ask"]["summary"]), ("permission", "ls"))
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["decision"], {"behavior": "allow"})
        self.assertEqual(self.windows, [("host",)])
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"}, window=False)
        self.assertEqual(out, "")                       # left to the terminal

    @unittest.skipIf(os.geteuid() == 0, "host user hook")
    def test_host_hook_rejects_forged_share_answer_row(self):
        req, out = self.run_hook("perm", self.BASH, {
            "behavior": "allow", "_unlock_generation_source": "share",
            "unlock_generation": "current"}, window=False)
        self.assertEqual(out, "")
        self.assertEqual(self.reported(), [(req["id"], "unused")])

    def reported(self):
        lines = [json.loads(l) for l in self.talkto.read_text().splitlines()]
        return [(l["ask_done"], l["how"]) for l in lines if "ask_done" in l]

    @unittest.skipIf(os.geteuid() == 0, "as root, root's own window is checked")
    def test_the_hook_says_whether_claude_was_given_the_answer(self):
        # the deployment notes: "phone" once printed for Claude, "unused" when not.
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"})
        self.assertIs(req["ask"]["reports"], True)
        self.assertEqual(self.reported(), [(req["id"], "phone")])
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"}, window=False)
        self.assertEqual(out, "")
        self.assertEqual(self.reported(), [(req["id"], "unused")])
        req, out = self.run_hook("perm", self.BASH, {"terminal": True})
        self.assertEqual(self.reported(), [])            # 端末で答える: the backend closed it

    @unittest.skipIf(os.geteuid() == 0, "as root, root's own window is checked")
    def test_in_a_container_an_allow_is_what_the_backend_recorded(self):
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"}, container=True, backend={"behavior": "allow"})
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["decision"], {"behavior": "allow"})
        self.assertEqual(self.checked, [req["id"]])
        self.assertEqual(self.hashes, [B._ask_hash(req["ask"])])     # the request the backend read
        self.assertEqual(self.windows, [])
        # the answer file says allow, the backend has nothing (written by the container's agent)
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"}, container=True, backend=None)
        self.assertEqual(out, "")
        # ... or the backend says deny
        req, out = self.run_hook("perm", self.BASH, {"behavior": "allow"}, container=True, backend={"behavior": "deny"})
        self.assertEqual(out, "")

    @unittest.skipIf(os.geteuid() == 0, "as root, root's own window is checked")
    def test_in_a_container_the_session_wide_allow_is_the_backends(self):
        payload = dict(self.BASH, permission_suggestions=[{"type": "addRules", "rules": [{"toolName": "Bash"}], "behavior": "allow"}])
        req, out = self.run_hook("perm", payload, {"behavior": "allow", "session": True}, container=True, backend={"behavior": "allow"})
        self.assertNotIn("updatedPermissions", json.loads(out)["hookSpecificOutput"]["decision"])

    @unittest.skipIf(os.geteuid() == 0, "as root, root's own window is checked")
    def test_a_deny_needs_no_check(self):
        req, out = self.run_hook("perm", self.BASH, {"behavior": "deny", "message": "no"}, container=True, backend=None)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["decision"], {"behavior": "deny", "message": "no"})
        self.assertEqual(self.checked, [])

    @unittest.skipIf(os.geteuid() == 0, "as root, root's own window is checked")
    def test_a_question_answer_needs_no_check(self):
        payload = {"tool_name": "AskUserQuestion", "tool_input": QUESTION, "permission_mode": "auto"}
        req, out = self.run_hook("perm", payload, {"answers": {"Tea or coffee?": "Tea"}}, container=True, backend=None)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {"Tea or coffee?": "Tea"})
        self.assertEqual(self.checked, [])


class OldNameTest(unittest.TestCase):
    """2026-11-27: under the pre-rename name (aigw-ask-hook / aigw-task-hook,
    left in someone's ~/.claude/settings.json beside the managed aiza-*
    hooks) the hook does nothing, so one question is one card, not two."""

    def test_old_names_do_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            talk = Path(d) / "talkto"
            talk.touch()
            env = dict(os.environ, AIZA_TALKTO=str(talk), AIZA_SESSION_ID="aaaaaaaaaaaa")
            env.pop("AIZA_RULE_SYS", None)   # run from an AI座 session: the rule is in its system prompt and the hook stays quiet
            task = ROOT / "bin" / "aiza-task-hook"
            run = lambda path, arg: subprocess.run([sys.executable, str(path), arg], input=json.dumps(
                {"session_id": "s", "hook_event_name": "SessionStart", "tool_name": "Bash", "tool_input": {}}),
                capture_output=True, text=True, env=env, timeout=30)
            # The real name says something at SessionStart (the status-line rule) ...
            self.assertTrue(run(task, "start").stdout)
            talk.write_text("")
            # ... the old names, nothing at all.
            for real, old, arg in ((HOOK, "aigw-ask-hook", "perm"), (task, "aigw-task-hook", "start")):
                link = Path(d) / old
                link.symlink_to(real)
                r = run(link, arg)
                self.assertEqual((r.returncode, r.stdout), (0, ""), old)
            self.assertEqual(talk.read_text(), "")


if __name__ == "__main__":
    unittest.main()


class ToolLineTest(unittest.TestCase):
    """Progress: one chat line per tool call, from the conversation log."""

    def test_lines(self):
        cases = [
            (("Bash", {"command": "git status", "description": "Show working tree status"}), "Bash: Show working tree status"),
            (("Bash", {"command": "ls -la"}), "Bash: ls -la"),
            (("Edit", {"file_path": "/home/u/proj/README.md", "old_string": "a"}), "Edit: README.md"),
            (("Grep", {"pattern": "def main"}), "Grep: def main"),
            (("WebFetch", {"url": "https://example.org/a/b?c=d"}), "WebFetch: example.org"),
            (("mcp__claude_ai_Gmail__search_threads", {"query": "x"}), "search_threads"),
            (("TodoWrite", {"todos": []}), "TodoWrite"),
        ]
        for (name, inp), want in cases:
            self.assertEqual(B._tool_line(name, inp), want)

    def test_a_talkto_send_has_no_tool_line(self):
        # its talkto_sent line says it whole; the tool's line only showed its head (2026-12-11)
        for cmd in ['talkto --to 69d715c4aa5a --node n1 "$(cat <<\'EOF\'\n長い文\nEOF\n)"', "talkto 'x'",
                    "/opt/sandbox-shared/tools/bin/talkto --to a b", "X=1 talkto --to a b"]:
            self.assertIsNone(B._tool_line("Bash", {"command": cmd, "description": "Report to the lead"}), cmd)
        self.assertEqual(B._tool_line("Bash", {"command": "talkto --list"}), "Bash: talkto --list")
        self.assertEqual(B._tool_line("Bash", {"command": "talktool x"}), "Bash: talktool x")
        self.assertEqual(B._tool_line("Bash", {"command": "echo talkto"}), "Bash: echo talkto")

    def test_secrets_masked_and_cut(self):
        line = B._tool_line("Bash", {"command": "curl -H 'Authorization: Bearer " + "a1B2" * 12 + "' https://x"})
        self.assertNotIn("a1B2a1B2", line)
        self.assertIn("…", line)
        self.assertLessEqual(len(B._tool_line("Bash", {"command": "echo " + "x " * 200})), len("Bash: ") + B.TOOL_LINE_MAX + 1)

    def test_in_the_transcript_events(self):
        content = [{"type": "text", "text": "Looking."},
                   {"type": "tool_use", "name": "Read", "input": {"file_path": "/a/b.py"}},
                   {"type": "tool_use", "name": None, "input": {}}]
        self.assertEqual(B._assistant_block_events(content),
                         [{"type": "agent_output", "text": "Looking.", "ai": True}, {"type": "tool", "text": "Read: b.py"}])


class AutoDeniedTest(unittest.TestCase):
    """the deployment notes: an operation auto mode refused is marked in the
    chat, and the turn's end pushes one notification counting them."""

    DENIAL = ("Permission for this action was denied by the Claude Code auto mode classifier. "
              "Reason: [Destructive or Unwanted Actions]. If you have other tasks that don't depend on this action, continue.")

    def lines(self, *objs):
        return b"".join(json.dumps(o).encode() + b"\n" for o in objs)

    def setUp(self):
        self.pushed = []
        self.saved = (B.send_push_notification, B.load_meta, B.task_user_turn, B._take_pending_user, B.push_later)
        B.send_push_notification = lambda sid, msg, **kw: self.pushed.append((sid, msg)) or True
        B.push_later = lambda sid, msg, kind=None: self.pushed.append((sid, msg))   # it waits 10 minutes (B9)
        B.load_meta = lambda sid: {"label": "root作業"}
        B.task_user_turn = lambda sid, ts: None
        B._take_pending_user = lambda sid, text: []
        B._auto_denied_turn.clear()

    def tearDown(self):
        (B.send_push_notification, B.load_meta, B.task_user_turn, B._take_pending_user, B.push_later) = self.saved

    def use(self, tid, cmd):
        return {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd, "description": cmd}}]}}

    def result(self, tid, text, error=True):
        return {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": tid, "is_error": error, "content": [{"type": "text", "text": text}]}]}}

    def test_marked_and_pushed_once(self):
        buf = self.lines(self.use("t1", "rm -rf build"), self.result("t1", self.DENIAL),
                         self.use("t2", "ls"), self.result("t2", "ok", error=False),
                         self.use("t3", "ssh x"), self.result("t3", self.DENIAL.replace("[Destructive or Unwanted Actions]", "[Remote Shell Writes]")))
        _, events = B._split_assistant_text_events(buf, "aaaaaaaaaaaa")
        denied = [e for e in events if "denied" in e]
        self.assertEqual(denied, [{"type": "tool", "text": "Bash: rm -rf build", "denied": "Destructive or Unwanted Actions"},
                                  {"type": "tool", "text": "Bash: ssh x", "denied": "Remote Shell Writes"}])
        self.assertNotIn("continue", json.dumps(events))     # only the category, never the rest
        B._auto_denied_push("aaaaaaaaaaaa")
        # 漏洩対策: the count and the first reason only, never the command.
        self.assertEqual(self.pushed, [("aaaaaaaaaaaa", "自動確認で止められた操作 2 件(Destructive or Unwanted Actions)")])
        B._auto_denied_push("aaaaaaaaaaaa")
        self.assertEqual(len(self.pushed), 1)

    def test_no_reason_and_other_errors(self):
        text = "Permission for this action was denied by the Claude Code auto mode classifier. Reason: The server-side classifier judged this dangerous."
        _, events = B._split_assistant_text_events(
            self.lines(self.use("u1", "x"), self.result("u1", text), self.use("u2", "y"), self.result("u2", "exit 1")), None)
        self.assertEqual([e for e in events if "denied" in e], [{"type": "tool", "text": "Bash: x", "denied": ""}])
        B._auto_denied_push("bbbbbbbbbbbb")
        self.assertEqual(self.pushed, [])

    def test_new_turn_forgets_the_last_ones(self):
        human = {"type": "user", "message": {"content": "next please"}}
        B._split_assistant_text_events(self.lines(self.use("v1", "x"), self.result("v1", self.DENIAL), human), "cccccccccccc")
        B._auto_denied_push("cccccccccccc")
        self.assertEqual(self.pushed, [])

    def test_transcript_text_marks_it(self):
        out = B._sref_lines([{"type": "tool", "text": "Bash: x", "denied": ""}, {"type": "tool", "text": "Read: a"}])
        self.assertEqual(out, ["  ⛔ Bash: x", "  🔧 Read: a"])


class ToolReplayTest(unittest.TestCase):
    """Re-reading a conversation from the top (a backend restart, a resume)
    must not append its old tool calls to the end of the chat."""

    def test_old_tools_dropped_new_kept(self):
        events = [{"type": "tool", "text": "Read: a.py"}, {"type": "agent_output", "text": "old reply", "ai": True},
                  {"type": "tool", "text": "Bash: new"}, {"type": "agent_output", "text": "new reply", "ai": True}]
        kept = B._drop_already_shown(events, {("agent_output", "old reply"): 1})
        self.assertEqual([e["text"] for e in kept], ["Bash: new", "new reply"])

    def test_tool_lines_already_shown_cancel(self):
        events = [{"type": "agent_output", "text": "r", "ai": True}, {"type": "tool", "text": "Bash: x"}]
        self.assertEqual(B._drop_already_shown(events, {("agent_output", "r"): 1, ("tool", "Bash: x"): 1}), [])


class CodexShellResumeTest(unittest.TestCase):
    """↻ on an ended shell session that ran Codex: its conversation id."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = B.session_dir
        B.session_dir = lambda sid: self.root / sid
        (self.root / "cccccccccc01").mkdir()

    def tearDown(self):
        B.session_dir = self.saved
        self.tmp.cleanup()

    def test_conv_of(self):
        p = self.root / "cccccccccc01" / "codex-active.json"
        self.assertIsNone(B._codex_conv_of("cccccccccc01"))
        p.write_text(json.dumps({"session_id": "01a1d929-2b9a-78a0-9c4a-58bef5d620c3", "active": True}))
        self.assertEqual(B._codex_conv_of("cccccccccc01"), "01a1d929-2b9a-78a0-9c4a-58bef5d620c3")
        p.write_text(json.dumps({"session_id": "../../x"}))
        self.assertIsNone(B._codex_conv_of("cccccccccc01"))


class StatusTrimTest(unittest.TestCase):
    """The backend rewrites talkto_status.jsonl with its newest lines past
    64 KB; the page's answer then can start before where the hook began to
    read. The hook reads the whole file (2026-12-01, lead's card: answered on
    the page, never reached Claude)."""

    setUp = HookRunTest.setUp
    tearDown = HookRunTest.tearDown

    def test_an_answer_moved_before_the_start_by_a_trim_is_found(self):
        status = self.dir / "talkto_status.jsonl"
        filler = [json.dumps({"id": f"x{i:04d}", "status": "ok", "msg": "m" * 600}) for i in range(110)]
        status.write_text("\n".join(filler) + "\n")
        status.chmod(0o600)
        pos = H.status_size(str(self.talkto))
        answer = json.dumps({"id": "ask-0123456789abcdef", "status": "answer", "answer": {"answers": {"q": "a" * 900}}})
        # the backend's trim: the newest lines only, the answer last, the file still longer than `pos`
        kept = filler[-109:] + [answer]
        status.write_text("\n".join(kept) + "\n")
        self.assertLess(status.read_text().index(answer), pos)
        self.assertGreaterEqual(status.stat().st_size, pos)
        got, _ = H.read_status(str(self.talkto), "ask-0123456789abcdef", pos)
        self.assertEqual(got, {"answers": {"q": "a" * 900}})
