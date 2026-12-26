"""root の会話だけの中継 aiza-chat-relay (the deployment notes 段4, 漏洩対策 2026-12-09): lines into claude
are a white list, built anew, each checked against the root window; browser answers also carry the exact
issuing generation (stale or generationless answers are dropped); an allow's updatedInput is always the
relay's own copy (a question's gets only its own answers);
what comes out is filtered (no tool results, thinking, whole messages); it runs only in that user's root
window with a 12-hex id; its directories are root's own and never followed; other uids are refused.

    python3 -m unittest tests.test_chat_relay -v
"""
import importlib.machinery
import importlib.util
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path

_path = str(Path(__file__).resolve().parent.parent / "bin" / "aiza-chat-relay")
_spec = importlib.util.spec_from_loader("aiza_chat_relay", importlib.machinery.SourceFileLoader("aiza_chat_relay", _path))
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)

ASK = {"type": "control_request", "request_id": "r1",
       "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "ls /root"}}}
Q = {"type": "control_request", "request_id": "q1",
     "request": {"subtype": "can_use_tool", "tool_name": "AskUserQuestion",
                 "input": {"questions": [{"question": "Which?", "options": [{"label": "A"}, {"label": "B"}]}]}}}


def answer(rid, resp):
    return {"type": "control_response", "unlock_generation": "current", "unlock_generation_source": "browser",
            "response": {"subtype": "success", "request_id": rid, "response": resp}}


class RelayTest(unittest.TestCase):
    def setUp(self):
        self.open = True
        self.sent = []
        self.r = R.Relay("alice", 1234, window=lambda: self.open,
                         authorize=lambda generation: self.open and generation == "current")
        self.r.to_claude = lambda b: self.sent.append(json.loads(b))

    def test_codex_control_advertisement_and_reply_are_narrow(self):
        codex = R.Relay("alice", 1234, window=lambda: True, codex_child=True)
        thread = "01234567-0123-0123-0123-0123456789ab"
        body = {"thread": thread, "control_generation": "a" * 48, "model": None, "mode": None,
                "models": ["gpt-5.example"], "modes": ["default", "plan"], "control_api": True}
        rid = "aiza-display-" + "b" * 32
        self.assertEqual(codex.out(answer(rid, body)),
                         {"type": "control_response", "response": answer(rid, body)["response"]})
        self.assertIsNone(self.r.out(answer(rid, body)))
        for edit in ({"modes": ["full-access"]}, {"models": ["x", "x"]},
                     {"models": ["x;command"]}, {"unlisted": "private"}, {"control_api": False}):
            self.assertIsNone(codex.out(answer(rid, dict(body, **edit))))
        op = "c" * 32
        rid = "aiza-root-control-" + op
        result = {"operation_id": op, "thread": thread, "control_generation": "a" * 48,
                  "field": "model", "model": "gpt-5.example", "mode": "plan"}
        self.assertEqual(codex.out(answer(rid, result)),
                         {"type": "control_response", "response": answer(rid, result)["response"]})
        self.assertIsNone(codex.out(answer(rid, dict(result, operation_id="d"*32))))
        self.assertIsNone(codex.out(answer(rid, dict(result, raw="private"))))
        self.assertIsNone(self.r.out(answer(rid, result)))

    def test_codex_control_failure_status_is_bounded_and_private_text_is_dropped(self):
        codex = R.Relay("alice", 1234, window=lambda: True, codex_child=True)
        rid = "aiza-root-control-" + "c" * 32
        raw = {"type": "control_response", "response": {
            "subtype": "error", "request_id": rid, "error": "private wrapper text" * 30,
            "response": {"internal": "private"}}}
        for status in ("not_sent", "rejected", "sent_unconfirmed", "unknown", "unlisted", [], None):
            with self.subTest(status=status):
                if status is None:
                    raw["response"].pop("status", None)
                else:
                    raw["response"]["status"] = status
                normalized = status if status in ("not_sent", "rejected", "sent_unconfirmed") else "unknown"
                self.assertEqual(codex.out(raw), {"type": "control_response", "response": {
                    "subtype": "error", "request_id": rid, "status": normalized,
                    "error": R.ROOT_CONTROL_FAILURES[normalized]}})
        self.assertIsNone(self.r.out(raw))
        self.assertIsNone(codex.out({"type": "control_response", "response": dict(
            raw["response"], subtype="unlisted")}))

    def test_codex_setters_never_pass_through_ordinary_relay_input(self):
        codex = R.Relay("alice", 1234, window=lambda: True, codex_child=True)
        setter = {"type": "control_request", "request_id": "aiza-root-control-" + "c" * 32,
                  "request": {"subtype": "set_root_codex_control", "field": "model", "value": "gpt-5.example"}}
        old = {"type": "control_request", "request_id": "aiza-old",
               "request": {"subtype": "set_model", "model": "claude-example"}}
        for from_root in (False, True):
            self.assertIsNone(codex.take(setter, from_root=from_root))
            self.assertIsNone(codex.take(old, from_root=from_root))
        self.assertEqual(self.r.take(old), old)
        self.assertTrue(R.root_codex_control_target([R.CODEX_CHAT]))
        self.assertTrue(R.root_codex_control_target(
            [R.CODEX_CHAT, "--resume", "01234567-0123-0123-0123-0123456789ab"]))
        self.assertFalse(R.root_codex_control_target([R.CODEX_CHAT, "--bypass"]))
        self.assertFalse(R.root_codex_control_target(["claude"]))

    def test_a_users_text_is_built_anew(self):
        got = self.r.take({"type": "user", "message": {"role": "user", "content": "hi"}, "extra": "x",
                           "parent_tool_use_id": "t"})
        self.assertEqual(got, {"type": "user", "session_id": "", "parent_tool_use_id": None,
                               "message": {"role": "user", "content": "hi"}})

    def test_codex_display_request_is_a_narrow_read_only_allowlist(self):
        rid = "aiza-display-" + "a" * 32
        self.assertEqual(self.r.take({"type": "control_request", "request_id": rid,
                                      "request": {"subtype": "read_codex_display", "extra": "ignored"}}),
                         {"type": "control_request", "request_id": rid,
                          "request": {"subtype": "read_codex_display"}})
        stripped = self.r.take({"type": "control_request", "request_id": rid,
                                "request": {"subtype": "read_codex_display", "path": "/private"}})
        self.assertNotIn("path", stripped["request"])

    def test_codex_display_response_contains_only_current_structured_fields(self):
        r = R.Relay("alice", 1234)
        rid = "aiza-display-" + "b" * 32
        valid = {"thread": "019a0000-0000-7000-8000-000000000001",
                 "control_generation": "c" * 48, "model": "gpt-5.2-codex", "mode": "plan"}
        got = r.out(answer(rid, valid))
        self.assertEqual(got["response"]["response"], valid)
        self.assertIsNone(r.out(answer(rid, dict(valid, transcript="private"))))
        # content blocks (a tool_result made up from outside, an image) are not text
        self.assertIsNone(self.r.take({"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}}))

    def test_a_closed_window_drops_lines(self):
        self.open = False
        self.assertIsNone(self.r.take({"type": "user", "message": {"content": "hi"}}))
        self.assertIsNone(self.r.take({"type": "control_request", "request_id": "aiza-1", "request": {"subtype": "interrupt"}}))

    def test_off_the_list_is_dropped(self):
        for line in ({"type": "control_request", "request_id": "aiza-2", "request": {"subtype": "set_permission_mode", "mode": "bypassPermissions"}},
                     {"type": "control_request", "request_id": "aiza-init", "request": {"subtype": "initialize", "hooks": {"x": 1}}},
                     {"type": "control_request", "request_id": "aiza-3", "request": {"subtype": "mcp_message"}},
                     {"type": "control_request", "request_id": "aiza-4", "request": {"subtype": "set_model", "model": "x; rm"}},
                     {"type": "keep_alive"}, {"type": "assistant", "message": {}}):
            self.assertIsNone(self.r.take(line), line)
        self.assertEqual(self.r.take({"type": "control_request", "request_id": "aiza-5",
                                      "request": {"subtype": "set_model", "model": "opus", "x": 1}}),
                         {"type": "control_request", "request_id": "aiza-5", "request": {"subtype": "set_model", "model": "opus"}})

    def test_an_allow_carries_the_relays_own_input(self):
        self.r.out(ASK)
        got = self.r.take(answer("r1", {"behavior": "allow", "updatedInput": {"command": "rm -rf /"}}))
        self.assertEqual(got["response"]["response"], {"behavior": "allow", "updatedInput": {"command": "ls /root"}})
        # answered once only
        self.assertIsNone(self.r.take(answer("r1", {"behavior": "allow"})))

    def test_an_answer_from_a_closed_window_is_rejected(self):
        self.r.out(ASK)
        self.open = False
        got = self.r.take(answer("r1", {"behavior": "allow", "updatedInput": {"command": "ls /root"}}))
        self.assertIsNone(got)
        self.assertIn("r1", self.r.pending)

    def test_an_answer_cannot_move_to_a_reopened_window(self):
        self.r.out(ASK)
        msg = answer("r1", {"behavior": "allow"})
        msg["unlock_generation"] = "expired"
        got = self.r.take(msg)
        self.assertIsNone(got)
        self.assertIn("r1", self.r.pending)

    def test_generationless_answer_is_rejected_but_internal_source_is_explicit(self):
        self.r.out(ASK)
        msg = answer("r1", {"behavior": "deny"})
        msg.pop("unlock_generation")
        self.assertIsNone(self.r.take(msg))
        self.assertIn("r1", self.r.pending)
        msg["unlock_generation_source"] = "internal"
        self.assertIsNone(self.r.take(msg))  # a source string alone is not provenance
        msg["response"]["response"]["interrupt"] = True
        got = self.r.take(msg, from_backend=True)
        self.assertEqual(got["response"]["response"]["behavior"], "deny")

    def test_terminal_answer_is_an_explicit_generationless_path(self):
        self.r.out(ASK)
        msg = answer("r1", {"behavior": "allow"})
        msg.pop("unlock_generation")
        msg["unlock_generation_source"] = "terminal"
        self.assertIsNone(self.r.take(msg, from_backend=True))  # terminal cannot authorize a tool
        self.assertIn("r1", self.r.pending)
        msg["response"]["response"] = {"behavior": "deny", "interrupt": True}
        got = self.r.take(msg, from_backend=True)
        self.assertEqual(got["response"]["response"], {"behavior": "deny", "message": "The user denied this.",
                                                         "interrupt": True})

    def test_a_deny_for_a_closed_window_is_rejected(self):
        noted = []
        self.r.note = noted.append
        self.r.out(ASK)
        self.r.out(dict(ASK, request_id="r2"))
        self.r.take(answer("r2", {"behavior": "deny"}))                  # the user's own deny: no note
        self.assertEqual(noted, [])
        self.open = False
        self.assertIsNone(self.r.take(answer("r1", {"behavior": "allow", "updatedInput": {"command": "ls /root"}})))
        self.assertEqual(noted, [])
        # claude cannot write the relay's own line
        self.assertIsNone(self.r.out({"type": "aiza_relay_denied", "request_id": "r1"}))

    def test_an_answer_to_nothing_asked_is_dropped(self):
        self.assertIsNone(self.r.take(answer("r9", {"behavior": "allow", "updatedInput": {"command": "id"}})))

    def test_a_questions_answers_only_its_own(self):
        self.r.out(Q)
        self.assertIsNone(self.r.take(answer("q1", {"behavior": "allow", "updatedInput": {"answers": {"Other?": "A"}}})))
        got = self.r.take(answer("q1", {"behavior": "allow", "updatedInput": {
            "questions": [{"question": "changed"}], "answers": {"Which?": "B"}}}))
        inp = got["response"]["response"]["updatedInput"]
        self.assertEqual(inp["answers"], {"Which?": "B"})
        self.assertEqual(inp["questions"], Q["request"]["input"]["questions"])

    def test_a_deny_message_is_cut(self):
        self.r.out(ASK)
        got = self.r.take(answer("r1", {"behavior": "deny", "message": "x" * 5000, "interrupt": True, "other": 1}))
        resp = got["response"]["response"]
        self.assertEqual((len(resp["message"]), resp["interrupt"], set(resp)), (R.MESSAGE_MAX, True, {"behavior", "message", "interrupt"}))

    def test_what_goes_out_is_filtered(self):
        drop = [
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "SECRET"}]}},
            {"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "SECRET"}}},
            {"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_delta", "delta": {"type": "input_json_delta", "partial_json": "SECRET"}}},
            {"type": "stream_event", "parent_tool_use_id": "t1", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "SECRET"}}},
            {"type": "assistant", "parent_tool_use_id": None, "message": {"model": "claude-x", "content": [{"type": "text", "text": "SECRET"}]}},
            {"type": "system", "subtype": "init", "tools": ["SECRET"], "cwd": "/root"},
        ]
        for line in drop:
            self.assertIsNone(self.r.out(line), line)
        res = self.r.out({"type": "result", "is_error": False, "result": "SECRET", "stop_reason": "end_turn"})
        self.assertEqual(res, {"type": "result", "is_error": False, "stop_reason": "end_turn"})
        kept = self.r.out({"type": "stream_event", "parent_tool_use_id": None, "uuid": "u",
                           "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "hi"}}})
        self.assertEqual(kept["event"], {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hi"}})
        card = self.r.out({**ASK, "request_id": "r2", "request": {**ASK["request"], "input": {"command": "x" * 9000}}})
        self.assertEqual(card["request"]["input"]["command"], "x" * R.STR_OUT_MAX + R.CUT_MARK)

    def test_claudes_other_requests_are_answered_here(self):
        self.assertIsNone(self.r.out({"type": "control_request", "request_id": "h1", "request": {"subtype": "hook_callback"}}))
        self.assertEqual(self.sent[-1]["response"], {"subtype": "error", "request_id": "h1", "error": "not supported here"})


class PlaceTest(unittest.TestCase):
    def test_arguments(self):
        me = __import__("pwd").getpwuid(os.getuid()).pw_name
        self.assertIsNotNone(R.args_ok([me, "abcdef012345", "--", "claude"]))
        for bad in ([me, "abcdef01234", "--", "claude"], [me, "ABCDEF012345", "--", "claude"],
                    [me, "../../etc/xx", "--", "claude"], [me, "abcdef012345", "claude"],
                    ["root", "abcdef012345", "--", "claude"], ["nosuchuser9", "abcdef012345", "--", "claude"]):
            self.assertIsNone(R.args_ok(bad), bad)

    def test_only_in_that_users_window(self):
        env = {"TMUX": "/run/aigw-root-tmux/alice/sock,1,0"}
        self.assertFalse(R.in_users_window("bob", env))
        self.assertFalse(R.in_users_window("alice", {"TMUX": "/tmp/tmux-0/default,1,0"}))
        self.assertEqual(R.in_users_window("alice", env), os.geteuid() == 0)

    def test_a_link_or_someone_elses_directory_is_not_used(self):
        with tempfile.TemporaryDirectory() as t:
            os.symlink(t, Path(t) / "link")
            os.mkdir(Path(t) / "mine")
            fd = os.open(t, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with self.assertRaises(OSError):
                    R.root_dir(fd, "link")
                if os.geteuid() != 0:
                    with self.assertRaises(RuntimeError):
                        R.root_dir(fd, "mine")
            finally:
                os.close(fd)

    def test_another_uid_is_refused(self):
        a, b = socket.socketpair()
        with a, b:
            self.assertTrue(R.peer_ok(a, os.getuid()))
            if os.getuid() != 0:
                self.assertFalse(R.peer_ok(a, os.getuid() + 1))


class OutTest(unittest.TestCase):
    def test_the_users_reader_is_cut_when_the_window_closes(self):
        import threading
        state = {"open": True}
        r = R.Relay("alice", 1234, window=lambda: state["open"])
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "out.jsonl"
            p.write_bytes(b'{"a":1}\n')
            rfd = os.open(p, os.O_RDONLY)
            a, b = socket.socketpair()
            cv = threading.Condition()
            th = threading.Thread(target=R.stream_out, args=(a, rfd, 0, r, True, lambda: False, cv), daemon=True)
            th.start()
            try:
                b.settimeout(5)
                self.assertEqual(b.recv(100), b'{"a":1}\n')
                state["open"] = False
                r._w = (0.0, True)                  # past the second's cache
                with open(p, "ab") as f:
                    f.write(b'{"SECRET":2}\n')
                with cv:
                    cv.notify_all()
                th.join(5)
                self.assertFalse(th.is_alive())
                a.close()
                self.assertEqual(b.recv(100), b"")   # nothing more, the line written after it closed not sent
            finally:
                os.close(rfd)
                b.close()

    def test_a_cut_says_so(self):
        got = R.cut({"command": "x" * 5000, "list": list(range(300))})
        self.assertTrue(got["command"].endswith(R.CUT_MARK))
        self.assertEqual(got["list"][-1], R.CUT_MARK)
        self.assertEqual(R.cut({"command": "ls"}), {"command": "ls"})

    def test_roots_talkto_passes_a_closed_window_with_text_only(self):
        r = R.Relay("alice", 1234, window=lambda: False)
        self.assertIsNotNone(r.take({"type": "user", "message": {"content": "hi"}}, from_root=True))
        self.assertIsNone(r.take({"type": "control_request", "request_id": "aiza-1", "request": {"subtype": "interrupt"}}, from_root=True))
        self.assertIsNone(r.take({"type": "user", "message": {"content": "hi"}}))
