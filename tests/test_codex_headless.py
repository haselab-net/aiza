"""Codex without a screen (会話だけ): aiza-codex-chat puts `codex app-server` behind claude-chat's stream-json
lines. Its in and out against a stand-in app-server (no network): the turn, a word into the running turn,
⏹, a request it shows as a card -- answered only through the request id it made itself, cancelled when the
turn ends otherwise --, the flags. The hook takes app-server's rollout only for this session's own relay.
The backend: codex-chat is a chat, resumed by its thread, and ☰ switches it with codex-tui.

    python3 -m unittest tests.test_codex_headless -v
"""
import io
import json
import os
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RELAY = ROOT / "bin/aiza-codex-chat"
CHAT_FILTER = ROOT / "bin/aiza-chat-relay"

# A stand-in app-server: answers the calls, logs what it was sent, and plays a turn.
FAKE = r'''
import json, sys
log = open(sys.argv[1], "a")
turn = 0
def out(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    m = json.loads(line)
    log.write(json.dumps(m) + "\n"); log.flush()
    meth, p, i = m.get("method"), m.get("params") or {}, m.get("id")
    if meth == "initialize":
        out({"id": i, "result": {}})
    elif meth == "account/rateLimits/read":
        out({"id": i, "result": {"accountId": "PRIVATE", "rateLimits": {"limitId": "codex",
             "primary": {"usedPercent": 12, "windowDurationMins": 300}}}})
    elif meth == "model/list":
        out({"id": i, "result": {"data": [{"model": "m1", "displayName": "Model One"},
                                           {"model": "m2", "displayName": "Model Two"}]}})
    elif meth in ("thread/start", "thread/resume"):
        out({"id": i, "result": {"thread": {"id": p.get("threadId") or "th-new"}, "model": p.get("model", "m1"),
                                   "collaborationMode": {"mode": "default"}}})
    elif meth == "turn/start":
        turn += 1
        tid = "tu-%d" % turn
        out({"id": i, "result": {"turn": {"id": tid}}})
        out({"method": "turn/started", "params": {"turn": {"id": tid}}})
        out({"method": "item/started", "params": {"item": {"type": "agentMessage"}}})
        out({"method": "item/agentMessage/delta", "params": {"delta": "hi"}})
        text = p["input"][0]["text"]
        if "ASK" in text:
            out({"id": 900, "method": "item/commandExecution/requestApproval",
                 "params": {"command": "touch x", "reason": "write", "threadId": "th", "turnId": tid, "itemId": "i"}})
        if "QUESTION" in text:
            out({"id": 901, "method": "item/tool/requestUserInput", "params": {}})
        if "DONE" in text:
            out({"method": "turn/completed", "params": {"turn": {"id": tid, "status": "completed"}}})
    elif meth in ("turn/steer",):
        out({"id": i, "result": {"turnId": p.get("expectedTurnId")}})
    elif meth == "turn/interrupt":
        out({"id": i, "result": {}})
        out({"method": "serverRequest/resolved", "params": {"requestId": 900}})
        out({"method": "turn/completed", "params": {"turn": {"id": p["turnId"], "status": "interrupted"}}})
'''


class MailReplayTest(unittest.TestCase):
    def test_echo_matches_existing_box_filter_once(self):
        import hashlib
        relay = runpy.run_path(str(RELAY))["Relay"]
        box = runpy.run_path(str(ROOT / "bin/aiza-box-chat-filter"))
        text = "連携からの入力"
        obj = {"type": "user", "message": {"role": "user", "content": text}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chat.sent"
            path.write_text(hashlib.sha256(text.encode()).hexdigest() + "\n")
            sent = box["Sent"](path)
            for args in ([], ["--model", "--replay-user-messages"], ["--replay-user-messages"]):
                output = io.StringIO()
                chat = relay(args, out=output)
                with patch.object(chat, "start_turn") as start:
                    chat.user(obj)
                    start.assert_called_once_with([{"type": "text", "text": text}])
                echo = json.loads(output.getvalue())
                self.assertNotIn("isReplay", obj)
                if len(args) != 1:
                    self.assertEqual(echo, obj)
                    continue
                self.assertIs(echo["isReplay"], True)
                self.assertEqual(box["shown"](echo, sent), (None, None))
                self.assertEqual(box["shown"](echo, sent)[1], "a user line aiza did not send")


class ServerResponseTest(unittest.TestCase):
    def test_bad_responses_never_confirm_or_stop_the_reader(self):
        relay = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        bad = [
            '{"id":9,"id":1,"result":{}}',
            '{"id":2,"result":null,"result":{}}',
            r'{"id":3,"result":{"thread":{"model":"a","mo\u0064el":"b"}}}',
            '{"id":4.0,"result":{}}',
            '{"id":[],"result":{}}',
            '{"id":true,"result":{}}',
            '{"id":5,"result":' + '[' * 2000 + '0' + ']' * 1999 + '}',
        ]
        slots = {i: [threading.Event(), None] for i in range(1, 7)}
        relay.calls = slots.copy()
        with patch.object(relay, "proc", create=True) as proc:
            proc.stdout = bad + ['{"id":6,"result":{}}']
            relay.read_server()
        for i in range(1, 6):
            self.assertIn("error", slots[i][1])
        self.assertEqual(slots[6][1], {"id": 6, "result": {}})


class RuntimeControlsTest(unittest.TestCase):
    def relay(self):
        relay = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        relay.thread = "019a0000-0000-7000-8000-000000000001"
        relay.control_generation = "a" * 48
        relay.model = relay.display_model = "m1"
        relay.models = [{"value": "m1", "displayName": "Model 1"}]
        relay.model_capabilities = {"m1": {
            "supportedReasoningEfforts": [
                {"reasoningEffort": value} for value in ("low", "medium", "high")],
            "serviceTiers": [{"id": "priority"}],
            "additionalSpeedTiers": []}}
        return relay

    def response(self, relay):
        return json.loads(relay.out.getvalue().splitlines()[-1])["response"]

    def test_nonroot_effort_fast_compact_are_narrow_and_apply_to_next_turn(self):
        relay = self.relay()
        calls = []
        def raw(method, params, timeout=120):
            calls.append((method, params, timeout))
            return {"id": len(calls), "result": {}}
        relay.call_raw = raw
        with patch("os.geteuid", return_value=1000):
            for request_id, action, value in (("eff", "effort", "low"),
                                               ("fast", "fast", True),
                                               ("compact", "compact", None)):
                relay.control({"type": "control_request", "request_id": request_id,
                               "request": {"subtype": "runtime_controls", "action": action,
                                           "value": value}})
                self.assertEqual(self.response(relay)["subtype"], "success")
        self.assertEqual(calls, [
            ("thread/settings/update", {"threadId": relay.thread, "effort": "low"}, 8),
            ("thread/settings/update", {"threadId": relay.thread, "serviceTier": "priority"}, 8),
            ("thread/compact/start", {"threadId": relay.thread}, 30)])
        self.assertEqual((relay.effort, relay.service_tier), ("low", "priority"))
        sent = []
        ready = threading.Event()
        def turn(method, params, timeout=120):
            sent.append((method, params)); ready.set(); return {"turn": {"id": "t-next"}}
        relay.call = turn
        with patch("os.geteuid", return_value=1000):
            relay.start_turn([{"type": "text", "text": "synthetic"}])
        self.assertTrue(ready.wait(1))
        self.assertEqual(sent[0][1]["effort"], "low")
        self.assertEqual(sent[0][1]["serviceTier"], "priority")
        self.assertNotIn("approvalPolicy", sent[0][1])
        self.assertNotIn("sandboxPolicy", sent[0][1])

    def test_fork_keeps_parent_and_checks_the_requested_boundary(self):
        relay = self.relay()
        turns = [{"id": key, "items": [{"type": "userMessage", "id": "user-" + key}]} for key in ("a", "b")]
        calls = []

        def call(method, params, timeout):
            calls.append((method, params))
            if method == "thread/read":
                return {"thread": {"id": relay.thread, "turns": turns}}
            return {"thread": {"id": "branch", "forkedFromId": relay.thread, "turns": turns[:1]}}

        relay.call = call
        rid = "aiza-runtime-" + "a"*32
        req = {"subtype": "runtime_fork", "thread": relay.thread, "item": "user-b"}
        with patch("os.geteuid", return_value=1000):
            relay.control({"request_id": rid, "request": req})
            self.assertEqual(self.response(relay)["response"], {"parent": req["thread"], "thread": "branch", "item": "user-b"})
            self.assertEqual(calls[-1], ("thread/fork", {"threadId": req["thread"], "beforeTurnId": "b"}))
            relay.control({"request_id": rid, "request": dict(req, thread="other")})
            self.assertEqual(self.response(relay)["subtype"], "error")
        with patch("os.geteuid", return_value=0):
            relay.control({"request_id": rid, "request": req})
            self.assertEqual(self.response(relay)["subtype"], "error")
        self.assertEqual(len(calls), 2)

    def test_existing_nonroot_launch_mode_preserved(self):
        relay = self.relay()
        relay.bypass = True
        calls = []
        relay.call_raw = lambda method, params, timeout: calls.append(params) or {"id": 1, "result": {}}
        with patch("os.geteuid", return_value=1000):
            relay.control({"request_id": "test", "request": {"subtype": "runtime_controls", "action": "effort", "value": "low"}})
        self.assertEqual(calls, [{"threadId": relay.thread, "effort": "low"}])
        self.assertEqual(relay.runtime_control("fast", True, root=True)[0], "not_sent")
        self.assertTrue(relay.bypass)

    def test_runtime_context_without_account_limits_is_bound_to_active_turn(self):
        relay = self.relay()
        relay.usage_turn = "current"
        def context():
            return relay.runtime_control("read", None, root=False)[1]["context"]

        def observe(thread, turn, used):
            relay.usage_notification("thread/tokenUsage/updated", {
                "threadId": thread, "turnId": turn,
                "tokenUsage": {"last": {"totalTokens": used}, "modelContextWindow": 258400}})

        self.assertFalse(relay.usage_ready)
        observe("other", "current", 5)
        observe(relay.thread, "previous", 6)
        self.assertIsNone(context())
        observe(relay.thread, "current", 10)
        relay.usage_turn = None
        observe(relay.thread, "current", 30)
        self.assertEqual(context(), {"used": 10, "limit": 258400})
        self.assertFalse(relay.usage_ready)
        self.assertEqual(relay.out.getvalue(), "")
        relay.usage_notification("account/updated", {})
        self.assertIsNone(context())

    def test_runtime_read_reports_only_measured_capabilities_and_usage(self):
        relay = self.relay()
        relay.usage_context = {"used": 400, "size": 1000}
        status, state = relay.runtime_control("read", None, root=False)
        self.assertEqual(status, "ok")
        self.assertEqual(state, {"effort": None, "efforts": ["low", "medium", "high"],
                                 "fast": False, "can_fast": True, "can_compact": True,
                                 "context": {"used": 400, "limit": 1000}})
        relay.model_capabilities = {"m1": {"supportedReasoningEfforts": [], "serviceTiers": []}}
        relay.service_tier = "unrecognized-tier"
        status, state = relay.runtime_control("read", None, root=False)
        self.assertEqual(status, "ok")
        self.assertEqual((state["efforts"], state["can_fast"], state["fast"]), ([], False, None))

    def test_root_runtime_is_dedicated_fd_only_and_has_exact_success_shape(self):
        relay = self.relay()
        relay.root_control_api = True
        relay.root_control_receiver = object()
        relay.effort, relay.service_tier = "high", "priority"
        relay.usage_context = {"used": 20, "size": 80}
        relay.call_raw = lambda *args, **kwargs: self.fail("read must not send an app-server RPC")
        rid = "aiza-root-runtime-" + "b" * 32
        req = {"subtype": "root_codex_runtime", "thread": relay.thread,
               "control_generation": relay.control_generation, "action": "read", "value": None}
        relay.control({"type": "control_request", "request_id": rid, "request": req})
        self.assertEqual(self.response(relay)["status"], "not_sent")
        with patch("os.geteuid", return_value=0):
            relay.control({"type": "control_request", "request_id": rid, "request": req},
                          from_root_control=True)
        reply = self.response(relay)
        self.assertEqual(reply["subtype"], "success")
        self.assertEqual(reply["response"], {
            "thread": relay.thread, "control_generation": "a" * 48, "action": "read",
            "effort": "high", "efforts": ["low", "medium", "high"], "fast": True,
            "can_fast": True, "can_compact": True, "context": {"used": 20, "limit": 80}})

    def test_root_generation_replacement_while_queued_sends_no_rpc(self):
        relay = self.relay()
        relay.root_control_api = True
        relay.root_control_receiver = object()
        calls = []
        relay.call_raw = lambda *a, **kw: calls.append((a, kw))
        class Gate:
            def __init__(self):
                self.inner = threading.Lock()
                self.waiting = threading.Event()
            def __enter__(self):
                self.waiting.set(); self.inner.acquire(); return self
            def __exit__(self, *_): self.inner.release()
        gate = Gate(); gate.inner.acquire(); relay.root_setting_lock = gate
        req = {"subtype": "root_codex_runtime", "thread": relay.thread,
               "control_generation": relay.control_generation, "action": "effort", "value": "low"}
        worker = threading.Thread(target=relay.control, kwargs={
            "obj": {"type": "control_request", "request_id": "aiza-root-runtime-" + "c" * 32,
                    "request": req}, "from_root_control": True})
        with patch("os.geteuid", return_value=0):
            worker.start(); self.assertTrue(gate.waiting.wait(1))
            relay.control_generation = "d" * 48
            gate.inner.release(); worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(calls, [])
        self.assertEqual(self.response(relay)["status"], "not_sent")

    def test_root_runtime_request_id_is_single_use(self):
        relay = self.relay()
        relay.root_control_api = True
        relay.root_control_receiver = object()
        calls = []
        relay.call_raw = lambda method, params, timeout=120: (
            calls.append((method, params)) or {"id": len(calls), "result": {}})
        req = {"subtype": "root_codex_runtime", "thread": relay.thread,
               "control_generation": relay.control_generation, "action": "effort", "value": "low"}
        rid = "aiza-root-runtime-" + "e" * 32
        with patch("os.geteuid", return_value=0):
            relay.control({"type": "control_request", "request_id": rid, "request": req},
                          from_root_control=True)
            first = self.response(relay)
            relay.control({"type": "control_request", "request_id": rid, "request": req},
                          from_root_control=True)
            second = self.response(relay)
        self.assertEqual(first["subtype"], "success")
        self.assertEqual(second["status"], "not_sent")
        self.assertEqual(calls, [("thread/settings/update", {"threadId": relay.thread,
                                                              "effort": "low"})])

    def test_invalid_effort_and_active_turn_are_rejected_without_rpc(self):
        relay = self.relay()
        calls = []
        relay.call_raw = lambda *a, **kw: calls.append((a, kw))
        self.assertEqual(relay.runtime_control("effort", "ultra", root=False)[0], "not_sent")
        relay.turn = "turn-running"
        self.assertEqual(relay.runtime_control("compact", None, root=False)[0], "not_sent")
        self.assertEqual(calls, [])

    def test_ambiguous_settings_rpc_is_unknown_and_old_values_are_not_replayed(self):
        relay = self.relay()
        relay.effort, relay.service_tier = "high", "priority"
        relay.call_raw = lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("synthetic"))
        self.assertEqual(relay.runtime_control("effort", "low", root=False)[0], "unknown")
        state = relay.runtime_control("read", None, root=False)[1]
        self.assertIsNone(state["effort"])
        self.assertIsNone(state["fast"])
        sent = []
        ready = threading.Event()
        def turn(method, params, timeout=120):
            sent.append((method, params)); ready.set(); return {"turn": {"id": "t-unknown"}}
        relay.call = turn
        with patch("os.geteuid", return_value=1000):
            relay.start_turn([{"type": "text", "text": "synthetic"}])
        self.assertTrue(ready.wait(1))
        self.assertNotIn("effort", sent[0][1])
        self.assertNotIn("serviceTier", sent[0][1])
        self.assertNotIn("collaborationMode", sent[0][1])


class RelayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.log = d / "server.jsonl"
        fake = d / "fake-codex"
        fake.write_text(f"#!{sys.executable}\n" + "import sys\nsys.argv = [sys.argv[0], %r]\n" % str(self.log) + FAKE)
        fake.chmod(0o755)
        self.fake = fake
        self.p = None
        self.out = []

    def tearDown(self):
        if self.p:
            self.p.kill()
            self.p.wait()
        self.tmp.cleanup()

    def start(self, *flags, reviewer=None):
        # the stand-in app-server is put in for the test only: the installed relay has no flag for it
        boot = ("import runpy, sys; m = runpy.run_path(%r, run_name='relay'); "
                "m['main'].__globals__['CODEX'] = %r; sys.argv = [%r] + sys.argv[1:]; sys.exit(m['main']())"
                % (str(RELAY), str(self.fake), str(RELAY)))
        if reviewer:
            boot = boot.replace("sys.argv =", f"m['main'].__globals__['root_reviewer'] = lambda: {reviewer!r}; sys.argv =")
        self.p = subprocess.Popen([sys.executable, "-c", boot, *flags],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
                                  cwd=self.tmp.name)

        def rd():
            for line in self.p.stdout:
                self.out.append(json.loads(line))
        threading.Thread(target=rd, daemon=True).start()
        self.wait(lambda o: o.get("subtype") == "init")

    def put(self, obj):
        self.p.stdin.write(json.dumps(obj) + "\n")
        self.p.stdin.flush()

    def say(self, text):
        self.put({"type": "user", "session_id": "", "parent_tool_use_id": None,
                  "message": {"role": "user", "content": text}})

    def wait(self, pred, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            for o in list(self.out):
                if pred(o):
                    return o
            time.sleep(0.02)
        self.fail("not seen")

    def sent(self, method=None, where=None):
        """What the app-server was sent (that method's, or what `where` takes), once there is some."""
        end = time.time() + 3
        while True:
            try:
                got = [json.loads(x) for x in self.log.read_text().splitlines()]
            except FileNotFoundError:
                got = []
            got = [m for m in got if (method is None or m.get("method") == method) and (where is None or where(m))]
            if got or time.time() > end:
                return got
            time.sleep(0.02)

    def answer_to(self, rid):
        return self.sent(where=lambda m: m.get("id") == rid and "result" in m)

    def test_startup_and_internal_recovery_read_usage_without_starting_a_turn(self):
        self.start()
        usage = self.wait(lambda o: o.get("type") == "aiza_codex_usage")
        self.assertEqual(usage["windows"], [{"used": 12, "minutes": 300}])
        rid = "aiza-usage-" + "a" * 32
        self.put({"type": "control_request", "request_id": rid, "request": {"subtype": "read_codex_usage"}})
        restored = self.wait(lambda o: o.get("request_id") == rid)
        self.assertEqual(restored["usage_run"], usage["usage_run"])
        self.assertEqual(restored["session_id"], usage["session_id"])
        self.assertNotIn("PRIVATE", str(restored))
        self.assertEqual(len(self.sent("account/rateLimits/read")), 2)
        self.assertNotIn("turn/start", [row.get("method") for row in self.sent()])

    def test_a_turn_streams_and_ends_with_a_result(self):
        self.start()
        self.put({"type": "control_request", "request_id": "aiza-init", "request": {"subtype": "initialize"}})
        self.wait(lambda o: o.get("type") == "control_response"
                  and o["response"]["request_id"] == "aiza-init" and o["response"]["subtype"] == "success")
        self.say("DONE please")
        self.wait(lambda o: o.get("type") == "result" and o["subtype"] == "success")
        deltas = [o["event"]["delta"]["text"] for o in self.out
                  if o.get("type") == "stream_event" and o["event"]["type"] == "content_block_delta"]
        self.assertEqual(deltas, ["hi"])
        self.assertTrue(any(o.get("type") == "user" for o in self.out))     # replayed, as claude's
        start = self.sent("thread/start")[0]["params"]
        # its confirmations and sandbox said here, never left to config.toml (approval_policy=never there)
        self.assertEqual((start["approvalPolicy"], start["sandbox"]), ("on-request", "workspace-write"))

    def test_a_word_while_it_runs_goes_into_that_turn(self):
        self.start()
        self.say("first")
        self.wait(lambda o: o.get("type") == "stream_event")
        self.say("second")
        steer = self.sent("turn/steer")
        self.assertEqual(len(steer), 1)
        self.assertEqual(steer[0]["params"]["expectedTurnId"], "tu-1")
        self.assertEqual(len(self.sent("turn/start")), 1)

    def test_stop_interrupts_the_running_turn(self):
        self.start()
        self.say("first")
        self.wait(lambda o: o.get("type") == "stream_event")
        self.put({"type": "control_request", "request_id": "aiza-3", "request": {"subtype": "interrupt"}})
        self.wait(lambda o: o.get("type") == "result" and o["is_error"])
        self.assertEqual(self.sent("turn/interrupt")[0]["params"]["turnId"], "tu-1")

    def test_a_request_is_a_card_answered_only_by_its_own_id(self):
        self.start()
        self.say("ASK")
        ask = self.wait(lambda o: o.get("type") == "control_request")
        self.assertEqual(ask["request"]["subtype"], "can_use_tool")
        self.assertEqual(ask["request"]["tool_name"], "Bash")
        self.assertEqual(ask["request"]["input"]["command"], "touch x")
        self.assertRegex(ask["request_id"], r"^cx-[0-9a-f]{24}$")
        # an answer under any other id (one the box could have written) does nothing
        for rid in ("cx-forged", "aiza-init", 900):
            self.put({"type": "control_response", "response": {"subtype": "success", "request_id": rid,
                                                              "response": {"behavior": "allow"}}})
        time.sleep(0.3)
        self.assertEqual([m for m in self.sent() if m.get("id") == 900], [])
        self.put({"type": "control_response", "response": {"subtype": "success", "request_id": ask["request_id"],
                                                          "response": {"behavior": "allow", "updatedInput": {}}}})
        self.assertEqual(self.answer_to(900)[0]["result"], {"decision": "accept"})
        # once only
        self.put({"type": "control_response", "response": {"subtype": "success", "request_id": ask["request_id"],
                                                          "response": {"behavior": "allow"}}})
        time.sleep(0.3)
        self.assertEqual(len([m for m in self.sent() if m.get("id") == 900]), 1)

    def test_a_denial_and_a_dismissal(self):
        for resp, decision in (({"behavior": "deny", "message": "no"}, "decline"),
                               ({"behavior": "deny", "interrupt": True}, "cancel")):
            with self.subTest(decision=decision):
                self.setUp()
                try:
                    self.start()
                    self.say("ASK")
                    ask = self.wait(lambda o: o.get("type") == "control_request")
                    self.put({"type": "control_response", "response": {
                        "subtype": "success", "request_id": ask["request_id"], "response": resp}})
                    self.assertEqual(self.answer_to(900)[0]["result"]["decision"], decision)
                finally:
                    self.tearDown()
        self.p = None
        self.tmp = tempfile.TemporaryDirectory()

    def test_a_card_left_open_is_cancelled_when_the_turn_is_stopped(self):
        self.start()
        self.say("ASK")
        ask = self.wait(lambda o: o.get("type") == "control_request")
        self.put({"type": "control_request", "request_id": "aiza-4", "request": {"subtype": "interrupt"}})
        self.wait(lambda o: o.get("type") == "control_cancel_request" and o["request_id"] == ask["request_id"])
        # and an answer after that goes nowhere
        self.put({"type": "control_response", "response": {"subtype": "success", "request_id": ask["request_id"],
                                                          "response": {"behavior": "allow"}}})
        time.sleep(0.3)
        self.assertEqual([m for m in self.sent() if m.get("id") == 900], [])

    def test_what_it_cannot_show_is_refused_not_left_waiting(self):
        self.start()
        self.say("QUESTION")
        got = self.sent(where=lambda m: m.get("id") == 901)
        self.assertIn("error", got[0])

    def test_root_review_resume_overrides_previous_user(self):
        self.start("--resume", "th-old", reviewer="auto_review")
        self.wait(lambda o: o.get("subtype") == "init")
        p = self.sent("thread/resume")[0]["params"]
        self.assertEqual((p["threadId"], p["approvalsReviewer"], p["approvalPolicy"], p["sandbox"]),
                         ("th-old", "auto_review", "on-request", "workspace-write"))

    def test_root_reviewer_source(self):
        read = runpy.run_path(str(RELAY))["root_reviewer"]
        with patch("os.geteuid", return_value=1000), patch("builtins.open") as op:
            self.assertIsNone(read())
            op.assert_not_called()
        with patch("os.geteuid", return_value=0):
            for raw, expected in [(b'approvals_reviewer="auto_review"', "auto_review"),
                                  (b'approvals_reviewer="user"', "user"), (b'bad=', "user")]:
                with patch("builtins.open", return_value=io.BytesIO(raw)) as op:
                    self.assertEqual(read(), expected)
                    op.assert_called_once_with("/root/.codex/config.toml", "rb")

    def test_resume_mismatch_stops_before_init_and_before_input(self):
        self.fake.write_text(self.fake.read_text().replace('p.get("threadId") or "th-new"', '"different"'))
        boot = ("import runpy,sys; m=runpy.run_path(%r); "
                "m['main'].__globals__['CODEX'] = %r; sys.exit(m['main']())"
                % (str(RELAY), str(self.fake)))
        result = subprocess.run([sys.executable, "-c", boot, "--resume", "expected"],
                                input='{"type":"user","message":{"content":"early"}}\n',
                                text=True, capture_output=True, timeout=8)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('"subtype": "init"', result.stdout)
        self.assertNotIn("early", result.stdout)
        self.assertIn("thread/resume", self.log.read_text())
        self.assertNotIn("turn/start", self.log.read_text())

    def test_flags_resume_bypass_model(self):
        self.start("--resume", "th-old", "--bypass", "--model", "m1")
        init = self.wait(lambda o: o.get("subtype") == "init")
        self.assertEqual(init["session_id"], "th-old")
        r = self.sent("thread/resume")[0]["params"]
        self.assertEqual((r["threadId"], r["approvalPolicy"], r["sandbox"], r["model"]),
                         ("th-old", "never", "danger-full-access", "m1"))
        self.put({"type": "control_request", "request_id": "aiza-init", "request": {"subtype": "initialize"}})
        init = self.wait(lambda o: o.get("type") == "control_response" and o["response"]["request_id"] == "aiza-init")
        self.assertEqual(init["response"]["response"]["model"], "m1")
        self.put({"type": "control_request", "request_id": "aiza-5", "request": {"subtype": "set_model", "model": "m2"}})
        time.sleep(0.1)
        self.assertFalse(any(o.get("type") == "control_response" and o.get("response", {}).get("request_id") == "aiza-5"
                             for o in self.out))
        self.say("DONE")
        changed = self.wait(lambda o: o.get("type") == "control_response" and o["response"]["request_id"] == "aiza-5")
        self.assertEqual(changed["response"]["response"]["model"], "m2")
        self.assertEqual(changed["response"]["response"]["turn_id"], "tu-1")
        self.assertEqual(self.sent("turn/start")[0]["params"]["model"], "m2")

    def test_read_display_reports_live_thread_model_mode_and_start_generation_without_app_call(self):
        self.start("--resume", "thread-display")
        self.wait(lambda o: o.get("type") == "system" and o.get("subtype") == "init")
        # init precedes the startup model/list. Include it in the baseline
        # while still detecting any second request caused by the display read.
        self.assertEqual(len(self.sent("model/list")), 1)

        def relevant_calls():
            return [json.loads(line) for line in self.log.read_text().splitlines()
                    if json.loads(line).get("method") != "account/rateLimits/read"]
        before = relevant_calls()
        rid = "aiza-display-" + "a" * 32
        self.put({"type": "control_request", "request_id": rid,
                  "request": {"subtype": "read_codex_display"}})
        response = self.wait(lambda o: o.get("type") == "control_response"
                             and o["response"].get("request_id") == rid)
        body = response["response"]["response"]
        self.assertEqual((body["thread"], body["model"], body["mode"]),
                         ("thread-display", "m1", "default"))
        self.assertRegex(body["control_generation"], r"^[0-9a-f]{48}$")
        self.assertEqual(relevant_calls(), before)

    def test_live_settings_notification_flows_through_wrapper_and_root_chat_filter(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        with wrapped.selection_lock:
            wrapped.thread = thread_id
            wrapped.control_generation = "a" * 48
            wrapped.model = "gpt-6-luna"
            wrapped.mode = None
            wrapped.display_model = "gpt-6-luna"
            wrapped.display_mode = None
        wrapped.notification({"method": "thread/settings/updated", "params": {
            "threadId": "019a0000-0000-7000-8000-000000000002",
            "threadSettings": {"model": "gpt-6-foreign", "collaborationMode": {"mode": "plan"}}}})
        self.assertIsNone(wrapped.mode)
        wrapped.notification({"method": "thread/settings/updated", "params": {
            "threadId": thread_id,
            "threadSettings": {"model": "gpt-6-sol", "collaborationMode": {"mode": "plan"}}}})
        self.assertEqual((wrapped.model, wrapped.mode), ("gpt-6-luna", None))
        self.assertEqual((wrapped.display_model, wrapped.display_mode), ("gpt-6-sol", "plan"))
        # An older same-thread A notification arriving after B is observation-only too.
        wrapped.notification({"method": "thread/settings/updated", "params": {
            "threadId": thread_id, "threadSettings": {
                "model": "gpt-6-old", "effort": "high", "reasoningEffort": "untrusted",
                "collaborationMode": {"mode": "default", "extra": "ignored"}, "extra": "ignored"}}})
        self.assertEqual((wrapped.display_model, wrapped.display_mode), ("gpt-6-old", "default"))
        self.assertEqual((wrapped.model, wrapped.mode, wrapped.effort), ("gpt-6-luna", None, None))
        wrapped.notification({"method": "thread/settings/updated", "params": {
            "threadId": thread_id,
            "threadSettings": {"model": "bad model!", "collaborationMode": {"mode": "bypass"},
                               "effort": ["invalid"], "reasoningEffort": "untrusted"}}})
        self.assertEqual((wrapped.display_model, wrapped.display_mode), (None, None))
        self.assertEqual((wrapped.model, wrapped.mode, wrapped.effort), ("gpt-6-luna", None, None))
        wrapped.notification({"method": "thread/settings/updated", "params": {
            "threadId": "019a0000-0000-7000-8000-000000000003",
            "threadSettings": {"model": "gpt-6-foreign", "collaborationMode": {"mode": "plan"}}}})
        self.assertEqual((wrapped.display_model, wrapped.display_mode), (None, None))
        with wrapped.selection_lock:
            wrapped.display_model, wrapped.display_mode = "gpt-6-sol", "plan"
        sent = []
        ready = threading.Event()
        def capture_call(method, params, timeout=120):
            sent.append((method, params)); ready.set()
            return {"turn": {"id": "synthetic-turn"}}
        wrapped.call = capture_call
        wrapped.start_turn([{"type": "text", "text": "synthetic"}])
        self.assertTrue(ready.wait(1))
        self.assertEqual(sent[0][0], "turn/start")
        self.assertEqual(sent[0][1]["model"], "gpt-6-luna")
        self.assertNotIn("collaborationMode", sent[0][1])

        filt = runpy.run_path(str(CHAT_FILTER))["Relay"]("synthetic-user", 1234)
        filt.window = lambda: True
        rid = "aiza-display-" + "b" * 32
        request = filt.take({"type": "control_request", "request_id": rid,
                             "request": {"subtype": "read_codex_display"}})
        self.assertEqual(request["request"]["subtype"], "read_codex_display")
        wrapped.control(request)
        wrapper_line = json.loads(wrapped.out.getvalue().splitlines()[-1])
        public = filt.out(wrapper_line)
        self.assertEqual(public["response"]["response"], {
            "thread": thread_id, "control_generation": "a" * 48,
            "model": "gpt-6-sol", "mode": "plan"})

    def test_root_setting_control_is_rejected_from_normal_stdin(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        wrapped.thread = "019a0000-0000-7000-8000-000000000001"
        wrapped.control_generation = "a" * 48
        wrapped.root_control_api = True
        wrapped.models = [{"value": "gpt-6-sol"}]
        wrapped.call_raw = lambda *args, **kwargs: self.fail("stdin must not reach app-server")
        wrapped.control({"type": "control_request", "request_id": "aiza-root-control-" + "b" * 32,
                         "request": {"subtype": "set_root_codex_control", "thread": wrapped.thread,
                                     "control_generation": wrapped.control_generation,
                                     "field": "model", "value": "gpt-6-sol"}})
        reply = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]
        self.assertEqual(reply["status"], "not_sent")
        self.assertEqual(reply["subtype"], "error")

    def test_root_legacy_generic_model_and_mode_setters_stay_disabled(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        wrapped.model, wrapped.mode = "gpt-6-luna", "default"
        wrapped.models = [{"value": "gpt-6-luna"}, {"value": "gpt-6-sol"}]
        wrapped.call_raw = lambda *args, **kwargs: self.fail("legacy root setter must not reach app-server")
        with patch("os.geteuid", return_value=0):
            for index, request in enumerate((
                    {"subtype": "set_model", "model": "gpt-6-sol"},
                    {"subtype": "set_codex_mode", "mode": "plan"}), 1):
                wrapped.control({"type": "control_request", "request_id": f"legacy-{index}",
                                 "request": request})
        replies = [json.loads(line)["response"] for line in wrapped.out.getvalue().splitlines()]
        self.assertEqual([row["subtype"] for row in replies], ["error", "error"])

    def test_root_control_rejects_generation_change_while_settings_rpc_is_pending(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        wrapped.thread = thread_id
        wrapped.control_generation = "a" * 48
        wrapped.root_control_api = True
        wrapped.root_control_receiver = object()
        wrapped.models = [{"value": "gpt-6-sol"}]
        raw_calls = []
        def change_generation_during_update(method, params, timeout=120):
            raw_calls.append(method)
            if method == "thread/settings/update":
                wrapped.control_generation = "b" * 48
                return {"id": 1, "result": {}}
            self.fail("generation change test must not start a readback")
        wrapped.call_raw = change_generation_during_update
        wrapped.root_codex_control("aiza-root-control-" + "c" * 32, {
            "subtype": "set_root_codex_control", "thread": thread_id,
            "control_generation": "a" * 48, "field": "model", "value": "gpt-6-sol"})
        reply = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]
        self.assertEqual(reply["status"], "unknown")
        self.assertEqual(raw_calls, ["thread/settings/update"])
        self.assertIsNone(wrapped.model)

    def test_root_control_rejects_same_thread_restart_while_waiting_for_operation_lock(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        wrapped.thread = thread_id
        wrapped.control_generation = "a" * 48
        wrapped.root_control_api = True
        wrapped.root_control_receiver = object()
        wrapped.models = [{"value": "gpt-6-sol"}]
        raw_calls = []
        wrapped.call_raw = lambda *args, **kwargs: raw_calls.append(args[0])
        class ObservedLock:
            def __init__(self):
                self.inner = threading.Lock()
                self.waiting = threading.Event()
            def __enter__(self):
                self.waiting.set()
                self.inner.acquire()
                return self
            def __exit__(self, *_):
                self.inner.release()
        gate = ObservedLock()
        gate.inner.acquire()
        wrapped.root_setting_lock = gate
        req = {"subtype": "set_root_codex_control", "thread": thread_id,
               "control_generation": "a" * 48, "field": "model", "value": "gpt-6-sol"}
        worker = threading.Thread(target=wrapped.root_codex_control,
                                  args=("aiza-root-control-" + "c" * 32, req))
        worker.start()
        self.assertTrue(gate.waiting.wait(1))
        # The same logical thread was restarted while this operation queued;
        # its new opaque generation must invalidate the old frame before RPC.
        wrapped.control_generation = "b" * 48
        gate.inner.release()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        reply = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]
        self.assertEqual(reply["status"], "not_sent")
        self.assertEqual(raw_calls, [])

    def test_confirmed_model_readback_and_unconfirmed_mode_do_not_reuse_old_turn_values(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        wrapped.thread = thread_id
        wrapped.control_generation = "a" * 48
        wrapped.root_control_api = True
        wrapped.root_control_receiver = object()
        wrapped.models = [{"value": "gpt-6-luna"}, {"value": "gpt-6-sol"}]
        wrapped.model, wrapped.display_model = "gpt-6-luna", "gpt-6-luna"
        wrapped.mode, wrapped.display_mode, wrapped.effort = "default", "default", "high"
        calls = []
        def call_raw(method, params, timeout=120):
            calls.append((method, params))
            if method == "thread/read":
                return {"id": len(calls), "result": {"thread": {"id": thread_id, "model": "gpt-6-sol"}}}
            return {"id": len(calls), "result": {}}
        wrapped.call_raw = call_raw
        rid = "aiza-root-control-" + "c" * 32
        wrapped.root_codex_control(rid, {"subtype": "set_root_codex_control", "thread": thread_id,
                                        "control_generation": "a" * 48, "field": "model", "value": "gpt-6-sol"})
        reply = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]
        self.assertEqual(reply["subtype"], "success")
        self.assertEqual(reply["response"], {"operation_id": "c" * 32, "thread": thread_id,
                            "control_generation": "a" * 48, "field": "model", "model": "gpt-6-sol", "mode": "default"})
        self.assertEqual(wrapped.model, "gpt-6-sol")

        def mode_call(method, params, timeout=120):
            if method == "thread/read":
                return {"id": 20, "result": {"thread": {"id": thread_id, "model": "gpt-6-sol"}}}
            wrapped.notification({"method": "thread/settings/updated", "params": {
                "threadId": thread_id, "threadSettings": {"model": "gpt-6-sol",
                    "collaborationMode": {"mode": "plan"}}}})
            return {"id": 21, "result": {}}
        wrapped.call_raw = mode_call
        wrapped.root_codex_control("aiza-root-control-" + "d" * 32, {
            "subtype": "set_root_codex_control", "thread": thread_id,
            "control_generation": "a" * 48, "field": "mode", "value": "plan"})
        reply = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]
        self.assertEqual((reply["subtype"], reply["status"]), ("error", "sent_unconfirmed"))
        self.assertEqual(wrapped.mode, None)
        sent = []
        ready = threading.Event()
        def next_turn(method, params, timeout=120):
            sent.append((method, params)); ready.set(); return {"turn": {"id": "next"}}
        wrapped.call = next_turn
        with patch("os.geteuid", return_value=0):
            wrapped.start_turn([{"type": "text", "text": "synthetic"}])
        self.assertTrue(ready.wait(1))
        self.assertEqual(sent[0][1]["model"], "gpt-6-sol")
        self.assertNotIn("collaborationMode", sent[0][1])

    def test_root_mode_notifications_invalidate_but_resume_readback_reobserves(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        wrapped.thread = thread_id
        wrapped.control_generation = "a" * 48
        wrapped.root_control_api = True
        wrapped.root_mode_unconfirmed = True
        wrapped.mode = None
        wrapped.display_mode = None
        for mode in ("plan", "default", "plan"):
            wrapped.notification({"method": "thread/settings/updated", "params": {
                "threadId": thread_id, "threadSettings": {"model": "gpt-6-sol",
                    "collaborationMode": {"mode": mode}}}})
            self.assertTrue(wrapped.root_mode_unconfirmed)
            self.assertIsNone(wrapped.display_mode)
            self.assertIsNone(wrapped.mode)

        wrapped.root_resume_policy = dict(cwd="/tmp", approvalPolicy="on-request",
                                          sandbox="workspace-write", approvalsReviewer="auto_review")

        def resume(method, params, timeout=120):
            self.assertEqual(method, "thread/resume")
            self.assertEqual(params, dict(threadId=thread_id, excludeTurns=True, cwd="/tmp",
                                          approvalPolicy="on-request", sandbox="workspace-write",
                                          approvalsReviewer="auto_review"))
            return {"id": 7, "result": {"thread": {"id": thread_id, "turns": []},
                    "model": "gpt-6-sol", "collaborationMode": {"mode": "plan"},
                    "reasoningEffort": "high"}}
        wrapped.call_raw = resume
        wrapped._refresh_root_settings()
        self.assertFalse(wrapped.root_mode_unconfirmed)
        self.assertEqual((wrapped.model, wrapped.display_model), ("gpt-6-sol", "gpt-6-sol"))
        self.assertEqual((wrapped.mode, wrapped.display_mode, wrapped.effort), ("plan", "plan", "high"))

        wrapped.root_mode_unconfirmed = True
        wrapped.display_mode = None
        wrapped.call_raw = lambda *args, **kwargs: {"id": 8, "result": {
            "thread": {"id": "019a0000-0000-7000-8000-000000000099", "turns": []},
            "model": "gpt-6-sol", "collaborationMode": {"mode": "default"}}}
        wrapped._refresh_root_settings()
        self.assertTrue(wrapped.root_mode_unconfirmed)
        self.assertIsNone(wrapped.display_mode)
        self.assertEqual(wrapped.mode, "plan")

    def test_root_first_turn_recovers_missing_mode_with_launch_policy(self):
        from unittest.mock import Mock, patch
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        wrapped.root_control_receiver = object()
        wrapped.send = Mock()
        wrapped.refresh_usage_async = Mock()
        wrapped.call = Mock(side_effect=[{}, {"thread": {"id": "th"}, "model": "m1"}, {}])
        wrapped.refresh_root_settings_async = Mock()
        with patch("subprocess.Popen"), patch("threading.Thread"), patch.dict(
                wrapped.start.__globals__, root_reviewer=lambda: "auto_review"):
            wrapped.start()
        self.assertEqual(wrapped.root_resume_policy, wrapped.call.call_args_list[1].args[1])
        self.assertEqual(wrapped.root_resume_policy["approvalsReviewer"], "auto_review")
        self.assertIsNone(wrapped.display_mode)
        wrapped.refresh_root_settings_async.assert_not_called()
        for event in ("turn/started", "turn/completed"):
            wrapped.notification({"method": event, "params": {"threadId": "th",
                                  "turn": {"id": "first", "status": "completed"}}})
        wrapped.refresh_root_settings_async.assert_called_once_with()

    def test_root_display_poll_does_not_resume_and_completed_turn_requests_readback(self):
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        wrapped.thread = thread_id
        wrapped.control_generation = "a" * 48
        wrapped.root_control_api = True
        wrapped.root_mode_unconfirmed = True
        wrapped.mode = wrapped.display_mode = None
        wrapped.call_raw = lambda *args, **kwargs: self.fail("display polling must not call thread/resume")
        wrapped.refresh_root_settings_async = lambda: self.fail("display polling must not queue a readback")
        wrapped.control({"type": "control_request", "request_id": "aiza-display-" + "a" * 32,
                         "request": {"subtype": "read_codex_display"}})
        body = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]["response"]
        self.assertIsNone(body["mode"])
        self.assertTrue(wrapped.root_mode_unconfirmed)

        requested = []
        wrapped.refresh_root_settings_async = lambda: requested.append(wrapped.root_mode_refresh_retry_at)
        wrapped.root_mode_refresh_retry_at = time.monotonic() + 60
        wrapped.turn = wrapped.usage_turn = "turn-1"
        for source, turn in ((thread_id[:-1] + "2", "turn-1"), (thread_id, "old-turn")):
            wrapped.notification({"method": "turn/completed", "params": {
                "threadId": source, "turn": {"id": turn, "status": "completed"}}})
        self.assertEqual(requested, [])
        wrapped.notification({"method": "turn/completed", "params": {
            "threadId": thread_id, "turn": {"id": "turn-1", "status": "completed"}}})
        self.assertEqual(requested, [0.0])

    def test_dedicated_seqpacket_receiver_reaches_only_the_root_control_handler(self):
        helper = runpy.run_path(str(ROOT / "lib/codex_root_control_input.py"))
        wrapped = runpy.run_path(str(RELAY))["Relay"]([], out=io.StringIO())
        thread_id = "019a0000-0000-7000-8000-000000000001"
        wrapped.thread, wrapped.control_generation = thread_id, "a" * 48
        wrapped.models = [{"value": "gpt-6-luna"}, {"value": "gpt-6-sol"}]
        wrapped.model, wrapped.display_model, wrapped.mode = "gpt-6-luna", "gpt-6-luna", "default"
        wrapped.call_raw = lambda method, params, timeout=120: (
            {"id": 1, "result": {"thread": {"id": thread_id, "model": "gpt-6-luna"}}}
            if method == "thread/read" and not hasattr(wrapped, "did_update") else
            {"id": 2, "result": {}} if method == "thread/settings/update" else
            {"id": 3, "result": {"thread": {"id": thread_id, "model": "gpt-6-sol"}}})
        original_call = wrapped.call_raw
        def call_raw(method, params, timeout=120):
            result = original_call(method, params, timeout)
            if method == "thread/settings/update":
                wrapped.did_update = True
            return result
        wrapped.call_raw = call_raw
        dispatcher, relay_side = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        receiver = helper["_RootControlReceiver"](
            dispatcher, lambda frame: wrapped.control(frame, from_root_control=True),
            os.getpid(), os.getuid())
        wrapped.root_control_receiver = receiver
        wrapped.root_control_api = True
        operation_read, operation_write = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        try:
            deadline = time.monotonic_ns() + 1_000_000_000
            relay_side.sendmsg([struct.pack("!Q", deadline)], [
                (socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", operation_read.fileno()))])
            frame = {"type": "control_request", "request_id": "aiza-root-control-" + "c" * 32,
                     "request": {"subtype": "set_root_codex_control", "thread": thread_id,
                                 "control_generation": "a" * 48, "field": "model", "value": "gpt-6-sol"}}
            operation_write.send(json.dumps(frame, separators=(",", ":")).encode() + b"\n")
            end = time.monotonic() + 1
            while time.monotonic() < end and not wrapped.out.getvalue():
                time.sleep(0.01)
            reply = json.loads(wrapped.out.getvalue().splitlines()[-1])["response"]
            self.assertEqual(reply["subtype"], "success")
            self.assertEqual(reply["response"]["model"], "gpt-6-sol")
        finally:
            receiver.close()
            relay_side.close()
            operation_read.close()
            operation_write.close()

    def test_pending_model_has_no_early_ack_and_a_second_request_cannot_steal_its_turn(self):
        self.start("--resume", "th-old", "--model", "m1")
        self.put({"type": "control_request", "request_id": "aiza-5", "request": {"subtype": "set_model", "model": "m2"}})
        self.put({"type": "control_request", "request_id": "aiza-6", "request": {"subtype": "set_model", "model": "m1"}})
        rejected = self.wait(lambda o: o.get("type") == "control_response"
                             and o["response"].get("request_id") == "aiza-6")
        self.assertEqual(rejected["response"]["subtype"], "error")
        time.sleep(0.1)
        self.assertFalse(any(o.get("type") == "control_response" and o["response"].get("request_id") == "aiza-5"
                             for o in self.out))
        self.say("DONE")
        ack = self.wait(lambda o: o.get("type") == "control_response"
                        and o["response"].get("request_id") == "aiza-5")
        self.assertEqual((ack["response"]["response"]["model"], ack["response"]["response"]["turn_id"]),
                         ("m2", "tu-1"))
        self.assertEqual(self.sent("turn/start")[0]["params"]["model"], "m2")

    def test_stale_turn_completion_cannot_confirm_a_later_model_request(self):
        Relay = runpy.run_path(str(RELAY))["Relay"]
        relay = Relay([])
        seen = []
        relay.emit = seen.append
        relay.turn_request_generation = 1
        with relay.selection_lock:
            relay.pending_model_request = "old-request"
            relay.pending_model = "m1"
        # Simulate the next request taking ownership before a delayed prior turn reply arrives.
        with relay.selection_lock:
            relay.pending_model_request = "new-request"
            relay.pending_model = "m2"
        relay.turn_request_generation = 2
        relay.finish_model_request("old-request", "m1", "plan", "turn-old", turn_generation=1)
        self.assertEqual(seen, [])
        self.assertEqual((relay.pending_model_request, relay.pending_model), ("new-request", "m2"))
        relay.finish_model_request("new-request", "m2", "plan", "turn-new", turn_generation=2)
        self.assertEqual(seen[0]["response"]["request_id"], "new-request")
        self.assertEqual(seen[0]["response"]["response"]["turn_id"], "turn-new")
        self.assertEqual(relay.model, "m2")

    def test_no_flag_chooses_what_runs(self):
        self.start("--codex", "/bin/sh")
        self.say("DONE")
        self.wait(lambda o: o.get("type") == "result")                    # still the stand-in (CODEX)
        self.assertNotIn("--codex", RELAY.read_text())

    def test_a_file_changes_card_has_its_paths_and_diff_head(self):
        R = runpy.run_path(str(RELAY))["Relay"]
        r = R([])
        got = []
        r.emit = got.append
        r.notification({"method": "item/started", "params": {"item": {
            "type": "fileChange", "id": "f1", "changes": [{"path": "/w/a.py", "kind": {"type": "update"}, "diff": "@@ -1 +1 @@\n-a\n+b\n"}]}}})
        r.server_request({"id": 7, "method": "item/fileChange/requestApproval",
                          "params": {"itemId": "f1", "threadId": "t", "turnId": "u", "startedAtMs": 1}})
        inp = got[-1]["request"]["input"]
        self.assertEqual((inp["file_path"], inp["files"]), ("/w/a.py", ["/w/a.py"]))
        self.assertTrue(inp["diff_head"].startswith("@@ -1 +1 @@"))
        r.server_request({"id": 8, "method": "item/permissions/requestApproval", "params": {
            "reason": "need net", "permissions": {"network": {"enabled": True},
                                                  "fileSystem": {"write": [{"path": "/srv/x"}]}}}})
        d = got[-1]["request"]["input"]["description"]
        self.assertIn("need net", d)
        self.assertIn("/srv/x", d)
        self.assertIn("ネットワーク", d)

    def approval(self, changes, params=None):
        R = runpy.run_path(str(RELAY))["Relay"]
        r = R([])
        got = []
        r.emit = got.append
        if changes is not None:
            r.notification({"method": "item/started", "params": {"item": {"type": "fileChange", "id": "f1", "changes": changes}}})
        r.server_request({"id": 7, "method": "item/fileChange/requestApproval", "params": dict({"itemId": "f1"}, **(params or {}))})
        return got[-1]["request"]["input"]

    def test_the_whole_change_rides_on_the_approval_or_not_at_all(self):
        one = {"path": "/w/a.py", "kind": {"type": "update", "move_path": "/w/b.py"}, "diff": "@@ -1 +1 @@\n-a\n+b\n"}
        two = {"path": "/w/c", "kind": {"type": "add"}, "diff": "hello\n"}
        inp = self.approval([one, two])
        self.assertEqual(inp["diff"], "*** update /w/a.py -> /w/b.py\n| @@ -1 +1 @@\n| -a\n| +b\n| \n*** add /w/c\n| hello\n| ")
        self.assertNotIn("diff", self.approval([dict(two, diff="x" * 50000)]))          # too long: no whole change
        self.assertNotIn("diff", self.approval([one, {"path": "/w/bin", "kind": {"type": "add"}}]))   # no text diff
        self.assertNotIn("diff", self.approval([one, {"kind": {"type": "add"}, "diff": "x"}]))        # no path
        self.assertNotIn("diff", self.approval([]))

    def test_a_diff_cannot_imitate_a_header_line(self):
        evil = {"path": "/w/a", "kind": {"type": "add"}, "diff": "x\n*** update /etc/passwd\n+root::0:0"}
        lines = self.approval([evil])["diff"].split("\n")
        self.assertEqual([l for l in lines if l.startswith("*** ")], ["*** add /w/a"])    # the only header
        self.assertTrue(all(l.startswith("| ") or l.startswith("*** ") or l == "|" for l in lines))

    def test_a_path_that_is_not_one_plain_line_has_no_whole_change(self):
        for bad in ("/w/a\n*** add /etc/x", "/w/a\r", "/w/a\u202eb", "/w/a\x00", "/w/a\u2028", ""):
            ch = {"path": bad, "kind": {"type": "add"}, "diff": "x"}
            self.assertNotIn("diff", self.approval([ch]), repr(bad))
        self.assertNotIn("diff", self.approval([{"path": "/w/a", "kind": {"type": "add\n*** x"}, "diff": "x"}]))
        self.assertNotIn("diff", self.approval([{"path": "/w/a", "kind": {"type": "update", "move_path": "/b\nx"}, "diff": "x"}]))

    def test_a_grant_root_is_at_the_head_and_on_the_card(self):
        two = {"path": "/w/c", "kind": {"type": "add"}, "diff": "hello"}
        inp = self.approval([two], {"grantRoot": "/srv/all"})
        self.assertEqual(inp["grant_root"], "/srv/all")
        self.assertTrue(inp["diff"].startswith("*** 次のフォルダ全体への書き込みを許す: /srv/all\n*** add /w/c"))
        only = self.approval(None, {"grantRoot": "/srv/all"})          # the grant alone
        self.assertEqual(only["diff"], "*** 次のフォルダ全体への書き込みを許す: /srv/all")
        self.assertNotIn("diff", self.approval(None, {"grantRoot": "/srv/a\nb"}))
        # a grant with a change that cannot be shown whole is not shown half
        self.assertNotIn("diff", self.approval([{"path": "/w/x", "kind": {"type": "add"}}], {"grantRoot": "/srv/all"}))

    def test_a_long_diff_says_there_is_more(self):
        r = runpy.run_path(str(RELAY))["Relay"]([])
        got = []
        r.emit = got.append
        r.notification({"method": "item/started", "params": {"item": {
            "type": "fileChange", "id": "f1", "changes": [{"path": "/w/a", "kind": {"type": "add"}, "diff": "x" * 5000}]}}})
        r.server_request({"id": 7, "method": "item/fileChange/requestApproval", "params": {"itemId": "f1"}})
        self.assertTrue(got[-1]["request"]["input"]["diff_head"].endswith("…(続きあり)"))

    def test_an_updated_codex_is_told_once(self):
        m = runpy.run_path(str(RELAY))
        r = m["Relay"]([])
        got = []
        r.emit = got.append
        r.proc = subprocess.Popen(["sleep", "5"])
        try:
            for _ in range(2):
                r.notification({"method": "turn/started", "params": {"turn": {"id": "t"}}})
            notes = [o for o in got if o.get("type") == "assistant"]
            self.assertEqual(len(notes), 1)                                   # sleep is not the shared Codex
            self.assertIn("Codex が更新されました", notes[0]["message"]["content"][0]["text"])
        finally:
            r.proc.kill()
            r.proc.wait()

    def test_the_app_server_goes_with_a_killed_relay(self):
        self.start()
        self.say("first")
        self.wait(lambda o: o.get("type") == "stream_event")
        kids = subprocess.run(["pgrep", "-P", str(self.p.pid)], capture_output=True, text=True).stdout.split()
        self.assertEqual(len(kids), 1)
        self.p.kill()
        self.p.wait()
        end = time.time() + 5
        while time.time() < end and os.path.exists(f"/proc/{kids[0]}"):
            time.sleep(0.05)
        self.assertFalse(os.path.exists(f"/proc/{kids[0]}") and
                         Path(f"/proc/{kids[0]}/stat").read_text().split(") ")[1][0] != "Z")
        self.p = None

    def test_the_app_server_gets_the_relays_binding(self):
        self.assertIn('env[RELAY_ENV] = f"{os.getpid()}:{starttime(os.getpid())}"', RELAY.read_text())


HOOK = ROOT / "bin/aiza-codex-hook"


class HookBindingTest(unittest.TestCase):
    def setUp(self):
        self.H = runpy.run_path(str(HOOK))
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.session = d / "abcdef012345"
        self.session.mkdir()
        os.mkfifo(self.session / "chat.in", 0o600)
        os.mkfifo(d / "other.in", 0o600)
        self.bin = d / "bin"
        self.bin.mkdir()
        self.procs = []

    def tearDown(self):
        for p, fd in self.procs:
            p.kill()
            p.wait()
            os.close(fd)
        self.tmp.cleanup()

    def relay(self, name="aiza-codex-chat", fifo=None, argv=None):
        prog = self.bin / name
        prog.write_text(f"#!{sys.executable} -I\nimport time\ntime.sleep(60)\n")
        prog.chmod(0o755)
        g = self.H["chat_relay"].__globals__
        g["PYTHON"], g["CODEX_CHAT_BIN"] = sys.executable, str(self.bin / "aiza-codex-chat").encode()
        fd = os.open(fifo or (self.session / "chat.in"), os.O_RDWR)
        p = subprocess.Popen(argv or [str(prog)], stdin=fd)
        self.procs.append((p, fd))
        time.sleep(0.2)
        return p.pid, self.H["process_info"](p.pid)["starttime"]

    def env(self, pid, start):
        return patch.dict(os.environ, AIZA_TALKTO=str(self.session / "talkto_out.jsonl"),
                          AIZA_CODEX_CHAT_RELAY=f"{pid}:{start}")

    def test_only_this_sessions_own_relay(self):
        fn = self.H["chat_relay"]
        pid, start = self.relay()
        with self.env(pid, start):
            self.assertEqual(fn(), pid)
        with self.env(pid, start + 1):                       # a reused pid
            self.assertIsNone(fn())
        with patch.dict(os.environ, AIZA_TALKTO=str(self.session / "talkto_out.jsonl"), AIZA_CODEX_CHAT_RELAY="x"):
            self.assertIsNone(fn())
        pid, start = self.relay(name="something-else")        # another program
        with self.env(pid, start):
            self.assertIsNone(fn())
        pid, start = self.relay(fifo=Path(self.tmp.name) / "other.in")   # reading another session's input
        with self.env(pid, start):
            self.assertIsNone(fn())
        prog = str(self.bin / "aiza-codex-chat")
        for argv, ok in (([sys.executable, "-I", prog, "--resume", "t1", "--bypass"], True),
                         ([sys.executable, prog], False),                          # not as its #! runs it
                         ([sys.executable, "-I", prog, "--codex", "/bin/sh"], False),   # a flag it has not
                         ([sys.executable, "-I", prog, "--resume"], False),
                         (["/bin/sh", "-c", "sleep 60", prog], False)):             # another program
            with self.subTest(argv=argv):
                pid, start = self.relay(argv=argv)
                with self.env(pid, start):
                    self.assertEqual(fn(), pid if ok else None)

    def test_never_in_the_email_box(self):
        fn = self.H["chat_relay"]
        pid, start = self.relay()
        with self.env(pid, start):
            with patch.dict(fn.__globals__, mailbox_session=lambda: True):
                self.assertIsNone(fn())
            with patch.dict(os.environ, AIZA_CODEX_MAILBOX_PROCESS="1:2:3"):
                self.assertIsNone(fn())

    def test_the_box_guard_does_not_care_for_a_forged_binding(self):
        guard = runpy.run_path(str(ROOT / "bin/aiza-codex-mailbox-guard"))
        self.assertNotIn("AIZA_CODEX_CHAT_RELAY", (ROOT / "bin/aiza-codex-mailbox-guard").read_text())
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                              "tool_input": {"command": "cat x/.local-only/y"}})
        outs = []
        for extra in ({}, {"AIZA_CODEX_CHAT_RELAY": "1:2"}):
            out = io.StringIO()
            with patch.dict(os.environ, extra), patch("sys.stdin", io.StringIO(payload)), patch("sys.stdout", out), \
                    patch("sys.argv", ["guard"]):
                try:
                    guard["main"]()
                except SystemExit:
                    pass
            outs.append(out.getvalue())
        self.assertEqual(outs[0], outs[1])
        self.assertIn("deny", outs[0])

    def test_its_app_server_counts_as_the_pane_and_nothing_else(self):
        fn = self.H["codex_parent"]
        info = {"name": "codex", "ppid": 4242, "tty": 0, "pgrp": 1, "tpgid": -1, "starttime": 10}
        with patch.dict(fn.__globals__, process_info=lambda pid: info, chat_relay=lambda: 4242, codex_exe=lambda pid: True):
            self.assertEqual(fn(), (os.getppid(), 10))
        with patch.dict(fn.__globals__, process_info=lambda pid: info, chat_relay=lambda: 4242, codex_exe=lambda pid: False):
            self.assertIsNone(fn())                           # named codex, but not the shared Codex
        with patch.dict(fn.__globals__, process_info=lambda pid: dict(info, ppid=1), chat_relay=lambda: 4242):
            self.assertIsNone(fn())                           # the shared daemon, or any other codex
        with patch.dict(fn.__globals__, process_info=lambda pid: info, chat_relay=lambda: None):
            self.assertIsNone(fn())

    def test_app_servers_rollout_only_with_the_relay(self):
        path = Path(self.tmp.name) / "rollout-x.jsonl"
        path.write_text(json.dumps({"type": "session_meta", "payload": {"id": "t1", "source": "vscode"}}) + "\n")
        fn = self.H["transcript"]
        with patch.dict(fn.__globals__, chat_relay=lambda: None):
            self.assertIsNone(fn(str(path), "t1"))
        with patch.dict(fn.__globals__, chat_relay=lambda: 4242):
            src = fn(str(path), "t1")
            self.assertIsNotNone(src)
            src.close()
            path.write_text(json.dumps({"type": "session_meta", "payload": {"id": "t1", "source": "exec"}}) + "\n")
            self.assertIsNone(fn(str(path), "t1"))


class RootHookBindingTest(unittest.TestCase):
    """root's: the relay's stdin is root's aiza-chat-relay's pipe; that process stands for chat.in."""
    def setUp(self):
        self.H = runpy.run_path(str(HOOK))

    def check(self, argv, uid=0, euid=0, sid="abcdef012345"):
        from types import SimpleNamespace
        fn = self.H["root_chat_relay"]
        with patch("os.geteuid", return_value=euid), patch("os.stat", return_value=SimpleNamespace(st_uid=uid)), \
                patch("pathlib.Path.read_bytes", return_value=b"\0".join(argv)):
            return fn(77, sid)

    def test_root_relay_for_this_session_only(self):
        good = [b"/usr/bin/python3", b"-I", b"/usr/local/sbin/aiza-chat-relay", b"alice", b"abcdef012345", b"--",
                b"/opt/sandbox-shared/tools/bin/aiza-codex-chat"]
        self.assertTrue(self.check(good))
        self.assertFalse(self.check(good, sid="012345abcdef"))            # another session's
        self.assertFalse(self.check(good, uid=1001))                       # not root's process
        self.assertFalse(self.check(good, euid=1001))                      # the hook is not root's
        self.assertFalse(self.check([b"/usr/bin/python3", b"/home/x/aiza-chat-relay", b"alice", b"abcdef012345", b"--"]))
        self.assertFalse(self.check(good[:5]))
        self.assertFalse(self.check(good, sid="../x"))


from test_shared_search import B   # noqa: E402


class BackendTest(unittest.TestCase):
    def test_codex_chat_is_a_chat_of_the_devbox(self):
        self.assertIn("codex-chat", B.CHAT_PRESETS)
        self.assertIn("codex-chat", B.CODEX_TUI_PRESETS)
        self.assertNotIn("codex-chat", B.CLAUDE_TUI_PRESETS)
        spec = B.TMUX_PRESETS["codex-chat"]
        self.assertEqual(spec["location"], "container")
        self.assertEqual(spec["command"][:4], ["sh", "-c", B.CHAT_RUN, "aiza-chat"])
        self.assertTrue(spec["command"][4].endswith("/aiza-codex-chat"))
        self.assertIn("AIZA_CHAT=1", spec["env"])

    def switch(self, preset, to, conv="th-1", place="devbox", location="container", chat=None):
        made = {}
        meta = {"id": "abcdef012345", "preset": preset, "label": "L", "cwd": "w", "tmux_location": location,
                "stopped": True}

        def create(p, label, **kw):
            made.update(preset=p, **kw)
            return {"id": "abcdef012345"}
        with patch("os.path.isfile", return_value=True), \
                patch.multiple(B, load_meta=lambda sid: dict(meta), save_meta=lambda *a: None,
                            chat_is=lambda sid: preset == "codex-chat" if chat is None else chat,
                            spawn_kind_of=lambda sid: place, _codex_conv_of=lambda sid: conv,
                            stop_session=lambda sid: None, create_session=create):
            B.chat_switch("abcdef012345", to)
        return made

    def test_switch_takes_the_same_thread_to_the_other_kind(self):
        m = self.switch("codex-chat", "tui")
        self.assertEqual((m["preset"], m["resume"], m["replace_session"]), ("codex-tui", "th-1", "abcdef012345"))
        m = self.switch("codex-tui", "chat")
        self.assertEqual((m["preset"], m["resume"]), ("codex-chat", "th-1"))

    def test_not_stopped_when_the_relay_is_not_installed(self):
        stopped = []
        meta = {"id": "abcdef012345", "preset": "codex-tui", "tmux_location": "container"}
        with patch("os.path.isfile", return_value=False), \
                patch.multiple(B, load_meta=lambda sid: dict(meta), chat_is=lambda sid: False,
                               spawn_kind_of=lambda sid: "devbox", _codex_conv_of=lambda sid: "th-1",
                               stop_session=lambda sid: stopped.append(sid)):
            with self.assertRaises(ValueError):
                B.chat_switch("abcdef012345", "chat")
        self.assertEqual(stopped, [])

    def test_switch_refused(self):
        for kw in ({"preset": "codex-tui", "to": "tui"}, {"preset": "codex-chat", "to": "chat"},
                   {"preset": "codex-tui", "to": "chat", "conv": None},
                   {"preset": "codex-tui", "to": "chat", "place": "mail"},
                   {"preset": "codex-chat", "to": "tui", "chat": False}):
            with self.subTest(**kw), self.assertRaises(ValueError):
                self.switch(**kw)

    def test_a_card_left_by_a_stopped_run_is_kept_for_a_text_answer(self):
        st = {"pending": {"c1": {"rid": "cx-1"}, "c2": {"rid": "cx-2"}}, "commands": []}
        kept = []
        with patch.multiple(B, _chat_state=lambda sid: st, _chat_state_save=lambda sid: None, chat_is=lambda sid: True,
                            _ask_open_closable=lambda sid: [], _ask_store_load=lambda sid, strict=False: {},
                            ask_orphan=lambda sid, a: kept.append(a)):
            B._cards_orphan("abcdef012345")
        self.assertEqual(sorted(kept), ["c1", "c2"])
        self.assertEqual(st["pending"], {})          # its request ids died with the run

    def test_host_and_root_lines(self):
        root = B.codex_chat_line("abcdef012345", "root-shell", "th-1", True)
        self.assertTrue(root.startswith(f"{B.CHAT_RELAY} "))
        self.assertIn(" abcdef012345 -- /opt/sandbox-shared/tools/bin/aiza-codex-chat --resume ", root)
        self.assertIn("th-1", root)
        self.assertNotIn("--bypass", root)                                  # root's confirmations stay
        host = B.codex_chat_line("abcdef012345", "host-shell", None, True)
        self.assertIn("AIZA_CHAT=1 /opt/sandbox-shared/tools/bin/aiza-codex-chat --bypass <&3", host)
        self.assertNotIn("stream-json", host)                               # not claude's flags
        self.assertNotIn("--bypass", B.codex_chat_line("abcdef012345", "host-shell", None, False))

    def test_a_codex_card_closes_when_roots_relay_denied_it(self):
        st = {"pending": {"c1": {"rid": "cx-0123456789abcdef01234567"}}, "commands": []}
        closed = []
        with patch.multiple(B, chat_root=lambda sid: "/run/x", _chat_state_save=lambda sid: None,
                            ask_close=lambda sid, a, how, text=None: closed.append((a, how))):
            B._chat_line("abcdef012345", {"type": "aiza_relay_denied", "request_id": "cx-0123456789abcdef01234567"}, st)
        self.assertEqual(closed, [("c1", "terminal")])
        self.assertEqual(st["pending"], {})

    def test_no_codex_chat_in_the_email_box(self):
        with patch.dict(B.LAUNCH_PRESETS, {"codex-mail": ("mail-shell", "codex")}):
            B._REQ.chat_shell = True
            try:
                with self.assertRaises(ValueError) as e:
                    B.create_session("codex-mail", "x")
            finally:
                B._REQ.chat_shell = None
        self.assertIn("ホスト・root の Codex だけ", str(e.exception))

    def test_codex_chat_takes_only_model(self):
        with patch.multiple(B, _chat_state=lambda sid: {"commands": []},
                            load_meta=lambda sid: {"preset": "codex-chat"}):
            self.assertEqual([c["name"] for c in B.chat_commands("abcdef012345")], ["model"])


if __name__ == "__main__":
    unittest.main()
