"""Email の箱の会話だけ (the deployment notes 段4, 漏洩対策 2026-12-09): the box's relay aiza-box-chat (a white
list built anew, every permission request but a question denied in the box, a question's answer only
its own; another holder of its input found through /proc) and the host's filter aiza-box-chat-filter
(only what aiza shows; a replayed user line aiza did not send, or an answer to a request it did not
make, stops the session).

    python3 -m unittest tests.test_box_chat -v
"""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path


def load(name):
    path = str(Path(__file__).resolve().parent.parent / "bin" / name)
    spec = importlib.util.spec_from_loader(name.replace("-", "_"), importlib.machinery.SourceFileLoader(name.replace("-", "_"), path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R = load("aiza-box-chat")
F = load("aiza-box-chat-filter")
Q = {"questions": [{"question": "Which?", "options": [{"label": "A"}, {"label": "B"}]}]}


class ResumeTest(unittest.TestCase):
    def test_codex_command_has_no_extra_flags(self):
        thread = "019a0000-0000-7000-8000-0123456789ab"
        cmd, expected = R.relay_command(["--codex-resume", thread])
        self.assertEqual(expected, thread)
        self.assertEqual(cmd, ["/usr/bin/python3", "-I", "/opt/sandbox-shared/tools/bin/aiza-codex-chat",
                               "--replay-user-messages", "--resume", thread])
        for args in ([], ["--codex-resume"], ["--codex-resume", thread, "--bypass"],
                     ["--codex-resume", thread.upper()], ["--codex-resume", "x"]):
            with self.assertRaises(ValueError):
                R.relay_command(args)
        self.assertEqual(R.relay_command(["--", "claude", "-p"]), (["claude", "-p"], None))

    def test_codex_checks_each_message_while_claude_keeps_empty_session(self):
        thread = "019a0000-0000-7000-8000-0123456789ab"
        gate = R.Gate(None, resume=thread)
        obj = {"type":"user", "message":{"content":"hello"}}
        self.assertIsNone(gate.take(obj))
        for text in ("initial", "follow-up"):
            obj["message"]["content"] = text
            self.assertIsNone(gate.take(dict(obj, session_id=thread[:-1]+"0")))
            result = gate.take(dict(obj, session_id=thread, other="ignored"))
            self.assertEqual(result["session_id"], thread)
            self.assertEqual(result["message"]["content"], text)
            self.assertNotIn("other", result)
            self.assertEqual(R.Gate(None).take(obj)["session_id"], "")


class RelayTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.g = R.Gate(self.sent.append)

    def test_permission_requests_but_questions_are_denied_in_the_box(self):
        self.g.seen({"type": "control_request", "request_id": "r1",
                     "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "curl x"}}})
        self.assertEqual(self.sent[-1]["response"]["response"]["behavior"], "deny")
        # an allow for it from outside is nothing
        self.assertIsNone(self.g.take({"type": "control_response", "response": {"subtype": "success", "request_id": "r1",
                                       "response": {"behavior": "allow", "updatedInput": {"command": "curl x"}}}}))

    def test_a_questions_answer_is_its_own_only(self):
        self.g.seen({"type": "control_request", "request_id": "q1",
                     "request": {"subtype": "can_use_tool", "tool_name": "AskUserQuestion", "input": Q}})
        self.assertEqual(self.sent, [])
        got = self.g.take({"type": "control_response", "response": {"subtype": "success", "request_id": "q1", "response": {
            "behavior": "allow", "updatedInput": {"questions": [{"question": "x"}], "answers": {"Which?": "B"}}}}})
        inp = got["response"]["response"]["updatedInput"]
        self.assertEqual((inp["questions"], inp["answers"]), (Q["questions"], {"Which?": "B"}))
        self.g.seen({"type": "control_request", "request_id": "q2",
                     "request": {"subtype": "can_use_tool", "tool_name": "AskUserQuestion", "input": Q}})
        bad = self.g.take({"type": "control_response", "response": {"subtype": "success", "request_id": "q2", "response": {
            "behavior": "allow", "updatedInput": {"answers": {"Other?": "B"}}}}})
        self.assertEqual(bad["response"]["response"]["behavior"], "deny")

    def test_the_white_list(self):
        self.assertEqual(self.g.take({"type": "user", "message": {"content": "hi"}, "x": 1})["message"],
                         {"role": "user", "content": "hi"})
        for line in ({"type": "user", "message": {"content": [{"type": "text", "text": "hi"}]}},
                     {"type": "control_request", "request_id": "aiza-1", "request": {"subtype": "set_permission_mode", "mode": "bypassPermissions"}},
                     {"type": "control_request", "request_id": "aiza-init", "request": {"subtype": "initialize", "hooks": {"PreToolUse": []}}},
                     {"type": "control_request", "request_id": "x-1", "request": {"subtype": "interrupt"}},
                     {"type": "control_request", "request_id": "aiza-2", "request": {"subtype": "set_model", "model": "a b"}}):
            self.assertIsNone(self.g.take(line), line)
        self.assertIsNotNone(self.g.take({"type": "control_request", "request_id": "aiza-3", "request": {"subtype": "interrupt"}}))

    def test_only_runtime_controls_with_typed_settings_cross_into_the_box(self):
        rid = "aiza-runtime-" + "a" * 32
        for suffix, request, expected in (
                ("a", {"subtype": "get_settings"}, {"subtype": "get_settings"}),
                ("b", {"subtype": "get_context_usage"}, {"subtype": "get_context_usage"}),
                ("c", {"subtype": "apply_flag_settings", "settings": {"effortLevel": "medium", "fastMode": True}},
                 {"subtype": "apply_flag_settings", "settings": {"effortLevel": "medium", "fastMode": True}})):
            runtime_id = "aiza-runtime-" + suffix * 32
            line = self.g.take({"type": "control_request", "request_id": runtime_id, "request": request})
            self.assertEqual(line, {"type": "control_request", "request_id": runtime_id, "request": expected})
            self.g.runtime_requests.pop(runtime_id)
        for bad_id, request in (
                ("aiza-runtime-xyz", {"subtype": "get_settings"}),
                (rid, {"subtype": "get_settings", "prompt": "PRIVATE BODY"}),
                (rid, {"subtype": "apply_flag_settings", "settings": {"effortLevel": "xhigh"}}),
                (rid, {"subtype": "apply_flag_settings", "settings": {"fastMode": 1}}),
                (rid, {"subtype": "apply_flag_settings", "settings": {"command": "PRIVATE BODY"}}),
                (rid, {"subtype": "read_file", "path": "/etc/passwd"})):
            self.assertIsNone(self.g.take({"type": "control_request", "request_id": bad_id, "request": request}))
        self.assertIsNone(self.g.take({"type": "control_request", "request_id": "aiza-runtime-" + "a" * 32,
                                       "request": {"subtype": "get_settings"}}))

    def test_runtime_reply_is_one_use_typed_and_rebuilt(self):
        rid = "aiza-runtime-" + "b" * 32
        self.g.take({"type": "control_request", "request_id": rid,
                     "request": {"subtype": "get_settings"}})
        reply = self.g.runtime_output({"type": "control_response", "response": {
            "subtype": "success", "request_id": rid,
            "response": {"applied": {"effort": "high", "private": "NO LEAK"},
                         "effective": {"fastMode": None, "prompt": "NO LEAK"},
                         "body": "NO LEAK"}}})
        self.assertEqual(reply, {"type": "control_response", "response": {
            "subtype": "success", "request_id": rid,
            "response": {"applied": {"effort": "high"}, "effective": {"fastMode": None}}}})
        self.assertNotIn("NO LEAK", json.dumps(reply))
        self.assertIsNone(self.g.runtime_output({"type": "control_response", "response": {
            "subtype": "success", "request_id": rid, "response": {}}}))
        usage_id = "aiza-runtime-" + "d" * 32
        self.g.take({"type": "control_request", "request_id": usage_id,
                     "request": {"subtype": "get_context_usage"}})
        usage = self.g.runtime_output({"type": "control_response", "response": {
            "subtype": "success", "request_id": usage_id,
            "response": {"totalTokens": 15, "maxTokens": 200, "secret": "NO LEAK"}}})
        self.assertEqual(usage["response"]["response"], {"totalTokens": 15, "maxTokens": 200})
        apply_id = "aiza-runtime-" + "e" * 32
        self.g.take({"type": "control_request", "request_id": apply_id,
                     "request": {"subtype": "apply_flag_settings", "settings": {"fastMode": False}}})
        self.assertEqual(self.g.runtime_output({"type": "control_response", "response": {
            "subtype": "success", "request_id": apply_id}}),
            {"type": "control_response", "response": {
                "subtype": "success", "request_id": apply_id, "response": {}}})

    def test_runtime_error_is_fixed_and_bad_reply_is_dropped(self):
        rid = "aiza-runtime-" + "c" * 32
        self.g.take({"type": "control_request", "request_id": rid,
                     "request": {"subtype": "apply_flag_settings", "settings": {"fastMode": True}}})
        self.assertEqual(self.g.runtime_output({"type": "control_response", "response": {
            "subtype": "error", "request_id": rid, "error": "PRIVATE BODY"}}),
            {"type": "control_response", "response": {
                "subtype": "error", "request_id": rid, "error": "runtime control failed"}})
        rid2 = "aiza-runtime-" + "d" * 32
        self.g.take({"type": "control_request", "request_id": rid2,
                     "request": {"subtype": "get_context_usage"}})
        self.assertIsNone(self.g.runtime_output({"type": "control_response", "response": {
            "subtype": "success", "request_id": rid2,
            "response": {"totalTokens": True, "maxTokens": 100, "body": "PRIVATE BODY"}}}))

    def test_claudes_other_requests_are_answered_not_supported(self):
        self.g.seen({"type": "control_request", "request_id": "h1", "request": {"subtype": "hook_callback"}})
        self.assertEqual(self.sent[-1]["response"]["subtype"], "error")

    def test_another_holder_of_the_input_is_found(self):
        with tempfile.TemporaryDirectory() as t:
            for pid, links in (("10", ["pipe:[5]", "/dev/null"]), ("11", ["pipe:[6]"]), ("12", ["pipe:[5]"])):
                os.makedirs(f"{t}/{pid}/fd")
                for i, l in enumerate(links):
                    os.symlink(l, f"{t}/{pid}/fd/{i}")
            self.assertEqual(R.others_holding({"pipe:[5]", "pipe:[9]"}, me=10, proc=t), [12])
            self.assertEqual(R.others_holding({"pipe:[6]"}, me=11, proc=t), [])


class FilterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "sent"
        self.path.write_text("")
        self.state = (self.path.parent / "chat.model").open("w+b", buffering=0)
        self.addCleanup(self.state.close)
        self.s = F.Sent(str(self.path), F.ModelChange(self.state.fileno()))

    def tearDown(self):
        self.tmp.cleanup()

    def sent(self, text):
        import hashlib
        with open(self.path, "a") as f:
            f.write(hashlib.sha256(text.encode()).hexdigest() + "\n")

    def test_a_replay_aiza_sent_passes_once(self):
        self.sent("hi")
        line = {"type": "user", "isReplay": True, "message": {"role": "user", "content": "hi"}}
        self.assertEqual(F.shown(line, self.s), (None, None))
        self.assertIsNotNone(F.shown(line, self.s)[1])            # the same again: not sent twice

    def model_request(self, until=None, reported=None):
        pending = {"id": "aiza-model-1", "model": "opus", "until": time.monotonic() + 5 if until is None else until}
        if reported is not None:
            pending["reported"] = reported
        self.state.seek(0)
        self.state.truncate()
        self.state.write(("P" + json.dumps(pending) + "\n").encode())

    @staticmethod
    def echo(model="opus"):
        return {"type": "user", "isReplay": True, "parent_tool_use_id": None,
                "local_command_run": {"command": "model", "args": model},
                "message": {"role": "user", "content":
                            "<local-command-stdout>Set model to `opus (claude-opus-5-5)`</local-command-stdout>"}}

    @staticmethod
    def answer(rid="aiza-model-1", subtype="success"):
        return {"type": "control_response", "response": {"subtype": subtype, "request_id": rid}}

    def test_model_echo_first_is_provisional_until_the_matching_success(self):
        self.model_request()
        self.assertEqual(F.shown(self.echo(), self.s), (None, None))
        self.assertIsNotNone(self.s.model.echo_until)
        self.assertEqual(F.shown(self.answer(), self.s), (self.answer(), None))
        self.assertIsNone(self.s.model.echo_until)
        self.assertEqual(os.pread(self.state.fileno(), 1, 0), b"C")
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])
        self.assertIsNotNone(F.shown(self.answer(), self.s)[1])

    def test_model_ack_first_still_requires_the_matching_echo(self):
        self.model_request()
        self.assertEqual(F.shown(self.answer(), self.s), (self.answer(), None))
        self.assertIsNotNone(F.shown(self.echo("sonnet"), self.s)[1])
        self.assertEqual(F.shown(self.echo(), self.s), (None, None))
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])

    def test_old_mark_bad_shape_wrong_id_and_duplicates_are_rejected(self):
        self.path.write_text("set_model\n")
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])
        self.model_request()
        malformed = self.echo()
        malformed["message"]["content"] += " and more"
        missing = self.echo()
        del missing["local_command_run"]
        wrong_command = self.echo()
        wrong_command["local_command_run"]["command"] = "other"
        for line in (malformed, missing, wrong_command, self.answer("aiza-model-2")):
            self.assertIsNotNone(F.shown(line, self.s)[1], line)
        self.assertEqual(F.shown(self.echo(), self.s), (None, None))
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])

    def test_a_model_refusal_clears_the_request(self):
        self.model_request()
        keep, why = F.shown(self.answer(subtype="error"), self.s)
        self.assertIsNone(why)
        self.assertEqual(keep["response"]["subtype"], "error")
        self.assertEqual(os.pread(self.state.fileno(), 1, 0), b"R")
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])
        self.model_request()
        self.assertEqual(F.shown(self.echo(), self.s), (None, None))
        self.assertIsNotNone(F.shown(self.answer(subtype="error"), self.s)[1])
        self.assertEqual(os.pread(self.state.fileno(), 1, 0), b"R")

    def test_expired_model_requests_reject_both_messages(self):
        self.model_request(time.monotonic() - 1)
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])
        self.assertIsNotNone(F.shown(self.answer(), self.s)[1])

    def test_a_success_without_echo_does_not_authorize_a_later_request(self):
        self.model_request()
        self.assertEqual(F.shown(self.answer(), self.s), (self.answer(), None))
        self.model_request(time.monotonic() - 1)
        self.assertIsNotNone(F.shown(self.echo(), self.s)[1])

    def test_only_a_valid_model_from_a_matching_success_is_recorded(self):
        for model in ("claude-sonnet-5-5", "x" * 100, "free text", None):
            self.model_request(reported="claude-opus-5-5")
            reply = self.answer()
            reply["response"]["response"] = {"other": "SECRET"}
            if model is not None:
                reply["response"]["response"]["model"] = model
            self.assertEqual(F.shown(reply, self.s), (self.answer(), None))
            record = json.loads(os.pread(self.state.fileno(), 512, 0)[1:])
            self.assertEqual(record["reported"], "claude-sonnet-5-5" if model == "claude-sonnet-5-5" else None)
        for rid, subtype, until in (("aiza-model-2", "success", time.monotonic() + 5),
                                   ("aiza-model-1", "error", time.monotonic() + 5),
                                   ("aiza-model-1", "success", time.monotonic() - 1)):
            self.model_request(until)
            reply = self.answer(rid, subtype)
            reply["response"].update(response={"model": "claude-opus-5-5"}, error="SECRET")
            keep, _ = F.shown(reply, self.s)
            self.assertNotIn("SECRET", str(keep))
            record = json.loads(os.pread(self.state.fileno(), 512, 0)[1:])
            self.assertNotIn("reported", record)

    @staticmethod
    def replay(text, **extra):
        return {"type": "user", "isReplay": True, "parent_tool_use_id": None,
                "message": {"role": "user", "content": text}, **extra}

    def test_texts_that_waited_come_back_as_one_line(self):
        # Claude 2.1.358 (tests/probe_claude_queue.py): joined with a newline, in order, else unchanged
        waited = ["A one\n\n two \n", "  B", "C\r\ncrlf\t", "B2", "B2"]
        for t in ["first", *waited, "after"]:
            self.sent(t)
        self.assertEqual(F.shown(self.replay("first"), self.s), (None, None))
        self.assertEqual(F.shown(self.replay("\n".join(waited)), self.s), (None, None))
        self.assertEqual(F.shown(self.replay("after"), self.s), (None, None))
        self.assertEqual(self.s.left, [])
        self.assertIn("did not send", F.shown(self.replay("\n".join(waited)), self.s)[1])     # used up

    def test_a_command_not_given_back_does_not_break_the_join(self):
        for t in ("/context", "A", "/context", "B"):
            self.sent(t)
        self.assertEqual(F.shown(self.replay("A\nB"), self.s), (None, None))
        self.assertEqual(len(self.s.left), 2)

    def test_the_join_is_found_whichever_way_the_texts_split(self):
        for texts in (["a", "b", "a\nb", "c"], ["a\nb", "a", "b", "c"], ["a", "a\na", "a"]):
            self.path.write_text("")
            s = F.Sent(str(self.path))
            for t in texts:
                self.sent(t)
            self.assertEqual(F.shown(self.replay("\n".join(texts)), s), (None, None), texts)
            self.assertEqual(s.left, [])

    def test_a_join_with_anything_not_sent_stops_and_uses_nothing(self):
        for t in ("A", "B", "C"):
            self.sent(t)
        for bad in ("INJECTED\nA\nB", "A\nINJECTED\nB", "A\nB\nINJECTED", "A\nB\n", "\nA\nB", "A\n\nB", "A\nB ",
                    "A\r\nB", "A B", "B\nA", "A\nA", "A\nB\nC\nA"):
            self.assertIn("did not send", F.shown(self.replay(bad), self.s)[1], bad)
            self.assertEqual(len(self.s.left), 3, bad)
        for extra in ({"origin": {"kind": "human"}}, {"origin": None}, {"parent_tool_use_id": "t"}, {"isReplay": 1}):
            self.assertIn("did not send", F.shown({**self.replay("A\nB"), **extra}, self.s)[1], extra)
        self.assertIn("did not send", F.shown({**self.replay(""), "message": {"role": "x", "content": "A\nB"}}, self.s)[1])
        self.assertEqual(F.shown(self.replay("A\nB\nC"), self.s), (None, None))

    def test_an_injected_line_joined_with_sent_ones_costs_little(self):
        self.sent("a")
        t0 = time.monotonic()
        self.assertIn("did not send", F.shown(self.replay("a\n" * 200000), self.s)[1])
        self.assertLess(time.monotonic() - t0, 5)

    def test_a_stop_says_the_kind_of_the_line_and_never_its_text(self):
        self.sent("waiting")
        self.s._read()
        self.s.last = F.line_kind({"type": "control_response"}, None)
        F.shown(self.replay("SECRET\nline", origin={"kind": "SECRET"}), self.s)
        self.assertEqual(self.s.detail, {"origin": "other", "content": "text", "size": "<100", "lines": 2,
                                         "waiting": 1, "version_ok": None, "after": "answer"})
        self.assertIsNone(F.line_kind({"type": "SECRET"}, None))

    def test_a_replay_not_sent_stops(self):
        why = F.shown({"type": "user", "isReplay": True, "message": {"content": "INJECTED"}}, self.s)[1]
        self.assertIn("did not send", why)
        # a tool's result is not a replay
        self.assertEqual(F.shown({"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}}, self.s), (None, None))

    def init(self, version):
        self.assertEqual(F.shown({"type": "system", "subtype": "init", "claude_code_version": version}, self.s), (None, None))

    def test_claudes_own_notice_passes_but_not_other_origins(self):
        # an earlier task (2026-12-16, 監査): a background task's end passes unshown;
        # a subagent's handback passes shown and marked; Claude drops an input's origin (checked versions)
        tn = {"type": "user", "isReplay": True, "origin": {"kind": "task-notification", "producer": "session-task"},
              "message": {"role": "user", "content": "NOTICE"}}
        peer = {"type": "user", "isReplay": True, "message": {"role": "user", "content": "HANDBACK"},
                "origin": {"kind": "peer", "handback": True, "handbackToolUseId": "toolu_1", "body": "B"}}
        self.assertIn("did not send", F.shown(tn, self.s)[1])            # no init yet: closed
        self.init("2.1.347")
        self.assertEqual(F.shown(tn, self.s), (None, None))
        self.assertEqual(F.shown(peer, self.s), ({"type": "aiza_peer_notice", "text": "HANDBACK"}, None))
        for origin in ({"kind": "human"}, {"kind": "unclassified"}, {}, "task-notification", {"kind": ["peer"]},
                       {"kind": "peer"}, {"kind": "peer", "handback": "yes", "handbackToolUseId": "t"},
                       {"kind": "peer", "handback": True}):
            line = {"type": "user", "isReplay": True, "origin": origin, "message": {"role": "user", "content": "INJECTED"}}
            self.assertIn("did not send", F.shown(line, self.s)[1], origin)
        line = {"type": "user", "isReplay": "yes", "origin": {"kind": "task-notification"}, "message": {"content": "INJECTED"}}
        self.assertIn("did not send", F.shown(line, self.s)[1])
        line = {"type": "user", "isReplay": True, "origin": {"kind": "task-notification"}, "message": {"content": [{"type": "text"}]}}
        self.assertIn("did not send", F.shown(line, self.s)[1])

    def test_a_version_not_checked_closes_the_exception_for_good(self):
        self.init("2.1.348")
        tn = {"type": "user", "isReplay": True, "origin": {"kind": "task-notification"}, "message": {"content": "N"}}
        self.assertEqual(F.shown(tn, self.s), (None, None))
        self.init("9.9.9")
        self.assertIn("did not send", F.shown(tn, self.s)[1])
        self.init("2.1.347")                                              # a later init does not open it again
        self.assertIn("did not send", F.shown(tn, self.s)[1])
        s2 = F.Sent(self.s.path)
        self.assertIsNone(F.shown({"type": "system", "subtype": "init"}, s2)[1])   # no version: closed
        self.assertIn("did not send", F.shown(tn, s2)[1])

    def test_a_version_in_roots_probed_list_opens_it(self):
        # an earlier task 案 A: main passes CHECKED_VERSIONS | probed_versions()
        tn = {"type": "user", "isReplay": True, "origin": {"kind": "task-notification"}, "message": {"content": "N"}}
        s2 = F.Sent(self.s.path, checked=F.CHECKED_VERSIONS | {"9.9.9"})
        self.assertEqual(F.shown({"type": "system", "subtype": "init", "claude_code_version": "9.9.9"}, s2), (None, None))
        self.assertEqual(F.shown(tn, s2), (None, None))
        self.init("9.9.9")                                                # not in this one's
        self.assertIn("did not send", F.shown(tn, self.s)[1])

    def test_an_answer_to_no_request_of_aizas_stops(self):
        self.assertIsNotNone(F.shown({"type": "control_response", "response": {"subtype": "success", "request_id": "x-9"}}, self.s)[1])
        keep, why = F.shown({"type": "control_response", "response": {"subtype": "success", "request_id": "aiza-1", "response": {"x": 1}}}, self.s)
        self.assertEqual((keep["response"], why), ({"subtype": "success", "request_id": "aiza-1"}, None))

    def test_runtime_settings_reply_emits_only_enumerated_fields(self):
        rid = "aiza-runtime-" + "e" * 32
        keep, why = F.shown({"type": "control_response", "response": {
            "subtype": "success", "request_id": rid,
            "response": {"applied": {"effort": "xhigh", "extra": "PRIVATE BODY"},
                         "effective": {"fastMode": None, "secret": "PRIVATE BODY"},
                         "prompt": "PRIVATE BODY"}}}, self.s)
        self.assertIsNone(why)
        self.assertEqual(keep["response"]["response"],
                         {"applied": {"effort": "xhigh"}, "effective": {"fastMode": None}})
        self.assertNotIn("PRIVATE BODY", json.dumps(keep))

    def test_runtime_usage_and_apply_reply_are_strict_and_one_use(self):
        rid = "aiza-runtime-" + "f" * 32
        line = {"type": "control_response", "response": {"subtype": "success", "request_id": rid,
                "response": {"totalTokens": 12, "maxTokens": 200, "body": "PRIVATE BODY"}}}
        keep, why = F.shown(line, self.s)
        self.assertIsNone(why)
        self.assertEqual(keep["response"]["response"], {"totalTokens": 12, "maxTokens": 200})
        self.assertNotIn("PRIVATE BODY", json.dumps(keep))
        self.assertIn("invalid runtime", F.shown(line, self.s)[1])
        apply_id = "aiza-runtime-" + "3" * 32
        apply, why = F.shown({"type": "control_response", "response": {
            "subtype": "success", "request_id": apply_id}}, self.s)
        self.assertIsNone(why)
        self.assertEqual(apply["response"]["response"], {})
        rid = "aiza-runtime-" + "1" * 32
        keep, why = F.shown({"type": "control_response", "response": {
            "subtype": "success", "request_id": rid, "response": {"private": "NO"}}}, self.s)
        self.assertIsNone(keep)
        self.assertIn("invalid runtime", why)

    def test_runtime_error_and_values_are_sanitized_or_rejected(self):
        rid = "aiza-runtime-" + "2" * 32
        keep, why = F.shown({"type": "control_response", "response": {
            "subtype": "error", "request_id": rid, "error": "PRIVATE BODY"}}, self.s)
        self.assertIsNone(why)
        self.assertEqual(keep["response"]["error"], "runtime control failed")
        for payload in (
                {"applied": {"effort": "PRIVATE BODY"}, "effective": {"fastMode": True}},
                {"applied": {"effort": "low"}, "effective": {"fastMode": "yes"}},
                {"totalTokens": True, "maxTokens": 100},
                {"totalTokens": 101, "maxTokens": 100}):
            bad_id = "aiza-runtime-" + str(len(self.s.runtime_seen)).zfill(32)
            keep, why = F.shown({"type": "control_response", "response": {
                "subtype": "success", "request_id": bad_id, "response": payload}}, self.s)
            self.assertIsNone(keep)
            self.assertIn("invalid runtime", why)

    def test_the_backend_knows_this_filters_version(self):
        # root installs the filter, not the deploy: the backend says so when another one is there
        import hashlib
        from test_shared_search import B
        here = Path(__file__).resolve().parent.parent / "bin" / "aiza-box-chat-filter"
        self.assertEqual(B.BOX_CHAT_FILTER_SHA256, hashlib.sha256(here.read_bytes()).hexdigest())

    def test_claudes_replay_of_the_answer_to_its_card_passes_once_unshown(self):
        # with --replay-user-messages Claude echoes aiza's answer to its can_use_tool, under its own id
        rep = {"type": "control_response", "response": {"subtype": "success", "request_id": "q7", "response": {"behavior": "allow"}}}
        self.assertIsNotNone(F.shown(rep, self.s)[1])                 # never asked: stops
        F.shown({"type": "control_request", "request_id": "q7", "request": {"subtype": "can_use_tool", "tool_name": "AskUserQuestion", "input": Q}}, self.s)
        self.assertEqual(F.shown(rep, self.s), (None, None))
        self.assertIsNotNone(F.shown(rep, self.s)[1])                 # once only

    def test_only_what_aiza_shows(self):
        drop = [
            {"type": "system", "subtype": "init", "tools": ["SECRET"]},
            {"type": "assistant", "parent_tool_use_id": None, "message": {"model": "claude-x", "content": [{"type": "text", "text": "SECRET"}]}},
            {"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "SECRET"}}},
            {"type": "stream_event", "parent_tool_use_id": "t", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "SECRET"}}},
            {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "SECRET"}}},
        ]
        for line in drop:
            self.assertEqual(F.shown(line, self.s), (None, None), line)
        self.assertEqual(F.shown({"type": "result", "result": "SECRET", "is_error": False, "stop_reason": "end_turn"}, self.s)[0],
                         {"type": "result", "is_error": False, "stop_reason": "end_turn"})
        q = F.shown({"type": "control_request", "request_id": "q1", "request": {"subtype": "can_use_tool", "tool_name": "AskUserQuestion", "input": Q}}, self.s)[0]
        self.assertEqual(q["request"]["input"], Q)


class FilterLinesTest(unittest.TestCase):
    """The filter as it runs: nothing goes by unlooked at, and it never ends without a word."""
    INIT = json.dumps({"type": "system", "subtype": "init", "claude_code_version": "0"}).encode() + b"\n"
    RESULT = b'{"type":"result","is_error":false,"stop_reason":"end_turn"}\n'
    REPLAY = b'{"type":"user","message":{"role":"user","content":"INJECTED"},"parent_tool_use_id":null,"isReplay":true}\n'

    def lines(self, *raw, sent=()):
        import hashlib
        import subprocess
        with tempfile.NamedTemporaryFile("w") as f:
            f.write("".join((("-" + hashlib.sha256(t[1:].encode()).hexdigest()) if t.startswith("-") else
                             hashlib.sha256(t.encode()).hexdigest()) + "\n" for t in sent))
            f.flush()
            p = subprocess.run(["python3", "-I", str(Path(__file__).resolve().parents[1] / "bin" / "aiza-box-chat-filter"), f.name],
                               input=b"".join(raw), capture_output=True, start_new_session=True, timeout=60)
        self.assertNotIn(b"Traceback", p.stderr)
        out = [json.loads(x) for x in p.stdout.splitlines()]
        return [o for o in out if o["type"] != "aiza_filter_stop"], [o["why"] for o in out if o["type"] == "aiza_filter_stop"]

    def test_a_replay_hidden_behind_garbage_stops(self):
        big = b"x" * (F.LINE_MAX + 10)
        for garbage in (b"x", b'{"a":"', b"[", big, b'{"a":"' + big, big * 2):
            self.assertEqual(len(self.lines(self.INIT, garbage + self.REPLAY, self.RESULT)[1]), 1, len(garbage))
            self.assertEqual(len(self.lines(garbage + self.REPLAY, self.RESULT)[1]), 1, len(garbage))     # before the first too
        # a mark across two pieces
        for cut in range(1, 12):
            at = self.REPLAY.index(b'"isReplay"') + cut
            self.assertEqual(len(self.lines(self.INIT, b"x" * (F.LINE_MAX + 1 - at) + self.REPLAY)[1]), 1, cut)
        answer = b'{"type":"control_response","response":{"subtype":"success","request_id":"q"}}\n'
        self.assertEqual(len(self.lines(self.INIT, big + answer)[1]), 1)

    def test_a_line_that_is_not_an_object_stops_once_claude_has_begun(self):
        for bad in (b"garbage\n", b"[1]\n", b"\xff\n", b"[" * 200000 + b"\n"):
            self.assertEqual(self.lines(bad, self.INIT, self.RESULT)[1], [], bad[:9])
            self.assertEqual(self.lines(self.INIT, bad, self.RESULT)[1], ["a line that could not be read"], bad[:9])
        self.assertEqual(self.lines(self.INIT, b"\n", self.RESULT, b'{"type":"us')[1], [])        # empty; cut by the end

    def test_a_large_tool_result_does_not_stop(self):
        # its text may speak of the marks: inside a JSON string their quotes are escaped
        text = '{"isReplay":true,"type":"control_response"}\n' * 200000
        line = json.dumps({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t", "content": text}]}, "tool_use_result": {"originalFile": text}},
            separators=(",", ":")).encode() + b"\n"
        self.assertGreater(len(line), 3 * F.LINE_MAX)
        shown, why = self.lines(self.INIT, line, self.RESULT)
        self.assertEqual((len(shown), why), (1, []))

    def test_a_large_structured_result_with_the_marks_as_keys_does_not_stop(self):
        def line(size, **top):
            return json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "x" * size}]},
                               "tool_use_result": {"rows": [{"isReplay": True}, {"type": "control_response"}]}, **top},
                              separators=(",", ":")).encode() + b"\n"
        self.assertEqual(self.lines(self.INIT, line(2 * F.LINE_MAX), self.RESULT)[1], [])
        self.assertEqual(self.lines(self.INIT, line(2 * F.LINE_MAX, isReplay=True), self.RESULT)[1], ["a user line aiza did not send"])
        self.assertEqual(self.lines(self.INIT, line(F.READ_MAX), self.RESULT)[1], ["a line too long to check"])

    def test_a_replay_cut_in_two_stops(self):
        whole = self.REPLAY.replace(b"INJECTED", b"INJ" + b"x" * 5000)
        at = whole.index(b"xxx") + 2000
        for wedge in (b'"}}\n{"x":{"y":"', b'"}}\n{"type":"system","x":{"y":"', b"\n", b'"}\n{"'):
            self.assertEqual(len(self.lines(self.INIT, whole[:at] + wedge + whole[at:], self.RESULT)[1]), 1, wedge)
        at = whole.index(b"isReplay") + 3
        self.assertEqual(len(self.lines(self.INIT, whole[:at] + b"\n" + whole[at:], self.RESULT)[1]), 1)

    def test_half_a_character_does_not_end_it(self):
        half = b'{"type":"stream_event","parent_tool_use_id":null,"event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"a\\ud83d"}}}\n'
        tool = b'{"type":"user","message":{"role":"user","content":[{"type":"tool_result","content":"\\ud83d"}]}}\n'
        shown, why = self.lines(self.INIT, half, tool, self.RESULT)
        self.assertEqual((shown[0]["event"]["delta"]["text"], len(shown), why), ("a?", 2, []))
        for text in (b"\\ud83d", b"A\\n\\ud83d"):
            self.assertEqual(self.lines(self.INIT, self.REPLAY.replace(b"INJECTED", text), sent=["A"])[1],
                             ["a user line aiza did not send"])

    def test_a_record_taken_back_does_not_pass(self):
        a = self.REPLAY.replace(b"INJECTED", b"A")
        self.assertEqual(self.lines(self.INIT, a, sent=["A", "-A"])[1], ["a user line aiza did not send"])
        self.assertEqual(self.lines(self.INIT, a, sent=["A", "-A", "A"])[1], [])
        self.assertEqual(len(self.lines(self.INIT, a, a, sent=["A", "A", "-A"])[1]), 1)
        self.assertEqual(self.lines(self.INIT, a, sent=["-A", "A"])[1], [])

    def test_a_failure_inside_the_filter_is_said(self):
        with patch.object(F, "filter_lines", side_effect=KeyError("SECRET")), patch.object(F, "stop") as stop, \
                tempfile.NamedTemporaryFile() as f:
            F.main([f.name])
        stop.assert_called_once_with("the filter failed (KeyError)")


class RunTest(unittest.TestCase):
    FAKE = "import sys, time\nsys.stderr.write('SECRET-STDERR\\n'); sys.stderr.flush()\nwhile True: time.sleep(1)\n"

    # the relay ends at once when another process holds its input, as this test's own process does
    RUN = ("import importlib.machinery as m, importlib.util as u, sys\n"
           "l = m.SourceFileLoader('relay', sys.argv[1]); r = u.module_from_spec(u.spec_from_loader('relay', l)); l.exec_module(r)\n"
           "r.others_holding = lambda *a, **k: []\nsys.exit(r.main(sys.argv[2:]))\n")

    def relay(self, fake):
        import subprocess
        path = str(Path(__file__).resolve().parent.parent / "bin" / "aiza-box-chat")
        p = subprocess.Popen(["python3", "-I", "-c", self.RUN, path, "--", "python3", "-u", "-c", fake],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(lambda: (p.kill(), p.wait(), [f.close() for f in (p.stdin, p.stdout, p.stderr)]))
        return p

    def test_the_inputs_end_stops_claude_at_once_and_its_stderr_stays_in(self):
        p = self.relay("print('up')\n" + self.FAKE)
        self.assertEqual(p.stdout.readline(), b"up\n")
        t0 = time.time()
        p.stdin.close()                       # the session stopped: its input ends
        p.wait(10)
        self.assertLess(time.time() - t0, 5)
        self.assertNotIn(b"SECRET-STDERR", p.stderr.read())

    def test_nothing_else_can_open_claudes_input_or_output(self):
        p = self.relay("import os, time\nprint(os.getpid())\ntime.sleep(60)\n")
        pid = int(p.stdout.readline())
        for fd in (0, 1):
            self.assertTrue(os.readlink(f"/proc/{pid}/fd/{fd}").startswith("socket:"))
            for mode in (os.O_RDONLY, os.O_WRONLY, os.O_RDWR):
                with self.assertRaises(OSError):
                    os.close(os.open(f"/proc/{pid}/fd/{fd}", mode | os.O_NONBLOCK))

    def test_an_odd_line_does_not_end_the_reading(self):
        p = self.relay("import time\nprint('[' * 200000 + '\"control_\"')\nprint('[' * 200000 + 'aiza-runtime-')\n"
                       "print('x' * 3000000)\nprint('after')\ntime.sleep(60)\n")
        got = [p.stdout.readline() for _ in range(4)]
        self.assertEqual([len(x) for x in got], [200011, 200014, 3000001, 6])     # each as it was
        self.assertIsNone(p.poll())

    def test_half_a_character_in_a_question_does_not_end_it(self):
        q = {"questions": [{"question": "a\ud83d", "options": []}]}
        ask = json.dumps({"type": "control_request", "request_id": "q1",
                          "request": {"subtype": "can_use_tool", "tool_name": "AskUserQuestion", "input": q}})
        p = self.relay(f"import sys\nprint({ask!r})\nfor l in sys.stdin:\n    if 'control_response' in l: print(l.strip())\n")
        p.stdout.readline()
        time.sleep(0.3)         # the relay notes the question just after it passes it on
        p.stdin.write(json.dumps({"type": "control_response", "response": {"subtype": "success", "request_id": "q1", "response": {
            "behavior": "allow", "updatedInput": {"answers": {"a\ud83d": "yes"}}}}}).encode() + b"\n")
        p.stdin.flush()
        back = json.loads(p.stdout.readline())["response"]["response"]
        self.assertEqual(back["updatedInput"]["answers"], {"a\ud83d": "yes"})

    def test_a_claude_that_does_not_end_when_told_is_killed(self):
        run = self.RUN.replace("sys.exit(", "r.KILL_AFTER = 0.5\nr.Gate.seen = lambda *a: 1 / 0\nsys.exit(")
        with patch.object(RunTest, "RUN", run):
            p = self.relay("import os, signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint(os.getpid())\n"
                           "print('{\"type\":\"control_request\"}')\ntime.sleep(60)\n")
        pid = int(p.stdout.readline())
        p.wait(10)
        self.assertFalse(os.path.exists(f"/proc/{pid}"))

    def test_another_holder_of_its_output_stops_it_too(self):
        run = self.RUN.replace("r.others_holding = lambda *a, **k: []", "r.others_holding = lambda keys, **k: [1] if len(keys) == 2 else []")
        with patch.object(RunTest, "RUN", run):
            p = self.relay("print('up')\n")
        self.assertEqual(p.wait(10), 3)

    def test_claude_is_stopped_when_its_output_cannot_be_passed_on(self):
        run = self.RUN.replace("sys.exit(", "r.Gate.seen = lambda *a: 1 / 0\nsys.exit(")
        with patch.object(RunTest, "RUN", run):
            p = self.relay("import time\nprint('{\"type\":\"control_request\"}')\ntime.sleep(60)\n")
        p.wait(10)
        self.assertIn(b"could not pass Claude's output on; stopping", p.stderr.read())


@unittest.skipUnless(shutil.which("gcc"), "no gcc")
class DoorTest(unittest.TestCase):
    """aiza-box-door: the pipes from outside are its own, closed to others from its exec on."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.door = cls.tmp.name + "/door"
        subprocess.run(["gcc", "-O2", "-static", "-Wall", "-Wextra", "-Werror", "-o", cls.door,
                        str(Path(__file__).resolve().parents[1] / "bin" / "aiza-box-door.c")], check=True)
        os.chmod(cls.door, 0o755)
        cls.readable = cls.tmp.name + "/readable"
        shutil.copy2(cls.door, cls.readable)
        os.chmod(cls.door, 0o111)       # its owner here, so not for the owner either (installed: root's, 0711)

    def start(self, *cmd, **kw):
        p = subprocess.Popen([self.door, *cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
        self.addCleanup(lambda: (p.kill(), p.wait(), [f.close() for f in (p.stdin, p.stdout, p.stderr)]))
        return p

    def test_a_readable_copy_does_not_start(self):
        p = subprocess.run([self.readable, "echo", "ran"], capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (2, b""))

    def test_bytes_both_ways_the_end_and_the_exit_code(self):
        data = os.urandom(12_000_000)
        out, err = self.start("sh", "-c", "cat; echo said >&2; exit 7").communicate(data, timeout=30)
        self.assertEqual((hashlib.sha256(out).digest(), err), (hashlib.sha256(data).digest(), b"said\n"))
        p = self.start("sh", "-c", "exit 7")
        self.assertEqual(p.wait(10), 7)
        self.assertEqual(self.start("/nonexistent/x").wait(10), 127)

    def test_a_slow_reader_does_not_hold_the_input(self):
        p = self.start("python3", "-u", "-c", "import sys, threading\n"
                       "threading.Thread(target=lambda: sys.stdout.write('x' * 3000000), daemon=True).start()\n"
                       "sys.stderr.write(sys.stdin.readline())\nsys.stdin.read()\n")
        p.stdin.write(b"in\n")
        p.stdin.flush()
        self.assertEqual(p.stderr.readline(), b"in\n")          # while 3 MB of output wait unread

    def test_a_signal_ends_the_command_and_what_it_left_does_not_keep_the_door(self):
        p = self.start("sleep", "60")
        time.sleep(0.3)
        p.terminate()
        self.assertEqual(p.wait(5), 128 + 15)
        p = self.start("sh", "-c", "sleep 30 & exit 3")
        self.assertEqual(p.wait(5), 3)

    def test_nothing_waiting_can_open_the_pipes_at_any_moment(self):
        # started by a process closed to others, as in the box; several others wait for it, trying all the while
        hunt = ("import os, stat, sys, time\nend = time.time() + 2.5\nhits = tries = 0\nboss = sys.argv[1]\nprint('on', flush=True)\n"
                "while time.time() < end:\n    todo, pids = [boss], []\n    while todo:\n        try: k = open(f'/proc/{(q := todo.pop())}/task/{q}/children').read().split()\n"
                "        except OSError: continue\n        pids += k; todo += k\n"
                "    for pid in pids:\n        for fd in (0, 1, 2):\n            tries += 1\n"
                "            try: got = os.open(f'/proc/{pid}/fd/{fd}', os.O_RDWR | os.O_NONBLOCK)\n"
                "            except OSError: continue\n            hits += stat.S_ISFIFO(os.fstat(got).st_mode); os.close(got)\n"   # (not Claude's /dev/null)
                "print(hits, tries)\n")
        boss = ("import ctypes, subprocess, sys, time\nassert ctypes.CDLL(None).prctl(4, 0, 0, 0, 0) == 0\nprint('up', flush=True)\n"
                "sys.stdin.readline()\nfor _ in range(4):\n    p = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)\n"
                "    time.sleep(0.4)\n    p.stdin.close(); p.wait()\n")
        relay = [str(Path(__file__).resolve().parents[1] / "bin" / "aiza-box-chat")]
        cmd = [*os.environ.get("AIZA_TEST_DOOR", self.door).split(), "python3", "-I", *relay, "--", "sleep", "60"]    # (env: see it fail without)
        b = subprocess.Popen(["python3", "-c", boss, *cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(lambda: (b.kill(), b.wait(), b.stdin.close(), b.stdout.close()))
        b.stdout.readline()
        hunters = [subprocess.Popen(["python3", "-c", hunt, str(b.pid)], stdout=subprocess.PIPE, text=True) for _ in range(2)]
        for h in hunters:
            h.stdout.readline()
        b.stdin.write(b"go\n")
        b.stdin.flush()
        for h in hunters:
            hits, tries = map(int, h.communicate(timeout=20)[0].split())
            self.assertEqual(hits, 0)
            self.assertGreater(tries, 1000)

    def test_the_relay_runs_behind_it(self):
        fake = "import sys\nprint('up', flush=True)\nfor l in sys.stdin:\n    if 'hi there' in l: print('got', flush=True)\n"
        p = self.start("python3", "-I", str(Path(__file__).resolve().parents[1] / "bin" / "aiza-box-chat"), "--", "python3", "-c", fake)
        self.assertEqual(p.stdout.readline(), b"up\n")          # (this test holds the door's pipes: not the relay's any more)
        p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": "hi there"}}).encode() + b"\n")
        p.stdin.flush()
        self.assertEqual(p.stdout.readline(), b"got\n")
        time.sleep(3.5)                                         # past the relay's next look round
        self.assertIsNone(p.poll())
        t0 = time.time()
        p.stdin.close()
        p.wait(10)
        self.assertLess(time.time() - t0, 3)


class ProbedListTest(unittest.TestCase):
    """The filter reads root's list of probed versions only when it and its folder are the owner's and
    writable by no one else (the tests own them: owner= is this uid; the filter itself passes 0)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name) / "aiza-compat"
        self.d.mkdir(mode=0o755)
        os.chmod(self.d, 0o755)
        self.p = self.d / "filter-versions.json"
        self.write({"versions": {"2.1.400": {"sha256": "x"}, "2.1.401": {}, "../x": {}, "2.1": {}, "1.2.3\n": {}}})
        self.me = os.getuid()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, obj, mode=0o644):
        self.p.write_text(json.dumps(obj))
        os.chmod(self.p, mode)

    def test_the_owners_list_well_formed_versions_only(self):
        self.assertEqual(F.probed_versions(str(self.p), owner=self.me), {"2.1.400", "2.1.401"})

    def test_anyone_elses_or_writable_by_others_is_not_read(self):
        self.assertEqual(F.probed_versions(str(self.p), owner=self.me + 1), set())
        os.chmod(self.p, 0o664)
        self.assertEqual(F.probed_versions(str(self.p), owner=self.me), set())
        os.chmod(self.p, 0o644)
        os.chmod(self.d, 0o775)
        self.assertEqual(F.probed_versions(str(self.p), owner=self.me), set())

    def test_a_link_or_bad_contents_is_not_read(self):
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps({"versions": {"2.1.500": {}}}))
        self.p.unlink()
        self.p.symlink_to(real)
        self.assertEqual(F.probed_versions(str(self.p), owner=self.me), set())
        self.p.unlink()
        for bad in ("[", "[]", '{"versions": ["2.1.500"]}', '{"versions": null}'):
            self.p.write_text(bad)
            self.assertEqual(F.probed_versions(str(self.p), owner=self.me), set(), bad)
        self.assertEqual(F.probed_versions(str(self.d / "none.json"), owner=self.me), set())

