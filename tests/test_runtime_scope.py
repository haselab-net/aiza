"""⚙ 段3 範囲 (C・D, the design notes 段3, 監査の否の直し 2026-12-15): synthetic sessions and a
stubbed SDK whose flag layer is replaced whole by apply_flag_settings (the worst case), no Claude runs.
Shows: the managed settings (deny and hooks) written with AI座's additions, never in place of them; a
read-back without every managed deny or with fewer hooks rolled back; a removal still in force (another
layer) refused and rolled back; folders refused at the root, a system tree, above the homes, a hidden
top folder, the Email box (host); an allow equal to a managed deny refused; the log right after the write;
the output filter passing hashes and the hook count only; off until the audit (SCOPE_ON).

    python3 -m unittest test_runtime_scope -v
"""
import hashlib
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B

SID = "bbbbbbbbbb01"
MANAGED = {"permissions": {"deny": ["Read(~/.ssh/**)", "Bash(curl:*)"]},
           "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}],
                     "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "y"}]}]}}
USER_LAYER = {"allow": ["Bash(git:*)"], "deny": []}


def h(x):
    return hashlib.sha256(x.encode()).hexdigest()[:16]


class ScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rpc = []
        self.flag = json.loads(json.dumps(MANAGED))     # what --settings gave
        self.drop_hooks = False

        def rpc(sid, subtype, **args):
            self.rpc.append((subtype, args))
            if subtype == "apply_flag_settings":
                self.flag = json.loads(json.dumps(args["settings"]))      # replaced whole
                if self.drop_hooks:
                    self.flag.pop("hooks", None)
                return {}
            if subtype == "get_settings":
                perms = self.flag.get("permissions") or {}
                lists = {k: list(perms.get(k) or []) + list(USER_LAYER.get(k) or []) for k in ("allow", "ask", "deny")}
                lists["additionalDirectories"] = list(perms.get("additionalDirectories") or [])
                hooks_n = sum(len(x.get("hooks") or []) for v in (self.flag.get("hooks") or {}).values() for x in v)
                return {"applied": {"effort": "low"}, "effective": {
                    "fastMode": False, "hooks_n": hooks_n,
                    "permissions_h": {k: [h(x) for x in v] for k, v in lists.items()}}}
            if subtype == "get_context_usage":
                return {"totalTokens": 1, "maxTokens": 2}
            raise AssertionError(subtype)

        self.stack = patch.multiple(B, SCOPE_ON=True, _runtime_rpc=rpc, SCOPE_LOG=self.root / "scope.jsonl",
                                    scope_managed=lambda place: json.loads(json.dumps(MANAGED)),
                                    _chat_state_save=lambda sid: None, chat_mail=lambda sid: None,
                                    HOME=Path("/home/me"), MAILBOX={"dir": Path("/home/me/mailbox"), "container_name": "m"})
        self.stack.start()
        B._chat_mem[SID] = {"ino": 7, "runtime_filter": 7, "runtime_scope": 7, "pending": {}, "commands": []}

    def tearDown(self):
        self.stack.stop()
        B._chat_mem.pop(SID, None)
        self.tmp.cleanup()

    def applied(self):
        return [a["settings"] for s, a in self.rpc if s == "apply_flag_settings"]

    def log(self):
        p = self.root / "scope.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def test_managed_written_with_the_additions(self):
        B._runtime_claude(SID, "devbox", "dir_add", "/work/x/")
        B._runtime_claude(SID, "devbox", "rule_add", {"list": "deny", "rule": "Bash(rm:*)"})
        last = self.applied()[-1]
        self.assertEqual(last["hooks"], MANAGED["hooks"])
        self.assertEqual(last["permissions"]["deny"], ["Read(~/.ssh/**)", "Bash(curl:*)", "Bash(rm:*)"])
        self.assertEqual(last["permissions"]["additionalDirectories"], ["/work/x"])
        self.assertEqual(B.scope_state(SID)["deny"], ["Bash(rm:*)"])
        self.assertEqual([(x["action"], x["outcome"]) for x in self.log()], [("dir_add", "applied"), ("rule_add", "applied")])

    def test_hooks_or_deny_lost_rolls_back(self):
        self.drop_hooks = True
        with self.assertRaises(RuntimeError):
            B._runtime_claude(SID, "devbox", "rule_add", {"list": "deny", "rule": "Bash(rm:*)"})
        self.assertEqual(len(self.applied()), 2)                  # the write, then back
        self.assertEqual(self.applied()[-1]["permissions"]["deny"], ["Read(~/.ssh/**)", "Bash(curl:*)"])
        self.assertEqual(B.scope_state(SID)["deny"], [])
        self.assertEqual([x["outcome"] for x in self.log()], ["applied", "rollback_unconfirmed"])

    def test_a_removal_still_in_force_is_refused(self):
        B._runtime_claude(SID, "devbox", "rule_add", {"list": "allow", "rule": "Bash(git:*)"})   # the user layer has it too
        with self.assertRaises(ValueError):
            B._runtime_claude(SID, "devbox", "rule_remove", {"list": "allow", "rule": "Bash(git:*)"})
        self.assertEqual(B.scope_state(SID)["allow"], ["Bash(git:*)"])
        self.assertEqual([x["outcome"] for x in self.log()], ["applied", "applied", "rolled_back"])

    def test_refusals(self):
        with self.assertRaises(ValueError):
            B._runtime_claude(SID, "devbox", "rule_add", {"list": "allow", "rule": "Bash(curl:*)"})
        with self.assertRaises(ValueError):       # the managed deny is not AI座's: not removable
            B._runtime_claude(SID, "devbox", "rule_remove", {"list": "deny", "rule": "Read(~/.ssh/**)"})
        for place, path in ((None, "/"), (None, "/home"), (None, "/home/me"), (None, "/etc/x"), (None, "/home/me/.ssh"),
                            (None, "/home/me/.claude/x"), (None, "/home/me/mailbox/in"), (None, "/home/other/x"),
                            ("devbox", "/"), ("devbox", "/home"), ("devbox", "/etc"), ("devbox", "/root/x")):
            with self.assertRaises(ValueError, msg=(place, path)):
                B._runtime_claude(SID, place, "dir_add", path)
        self.assertFalse(self.applied())
        B._runtime_claude(SID, None, "dir_add", "/home/me/work")
        B._runtime_claude(SID, "devbox", "dir_add", "/home/me/w2")

    def test_a_single_slash_path_rule_is_refused(self):
        for rule in ("Read(/tmp/a)", "Edit(/etc/x)", "Write(/x/**)", "Glob(/a)"):
            with self.assertRaises(ValueError, msg=rule):
                B._runtime_claude(SID, "devbox", "rule_add", {"list": "deny", "rule": rule})
        self.assertFalse(self.applied())
        for rule in ("Read(//tmp/a)", "Read(~/x)", "Read(./x)", "Bash(ls /tmp)"):
            B._runtime_claude(SID, "devbox", "rule_add", {"list": "deny", "rule": rule})

    def test_a_link_on_the_host_is_judged_where_it_leads(self):
        with patch.object(B.os.path, "realpath", lambda p_: "/etc" if p_ == "/home/me/link" else p_):
            with self.assertRaises(ValueError):
                B._runtime_claude(SID, None, "dir_add", "/home/me/link")
        self.assertFalse(self.applied())

    def test_an_apply_with_no_answer_is_logged_and_read_back(self):
        real = B._runtime_rpc
        def slow(sid, subtype, **args):
            out = real(sid, subtype, **args)
            if subtype == "apply_flag_settings":
                raise RuntimeError("unconfirmed")        # it went in, the answer did not come
            return out
        with patch.object(B, "_runtime_rpc", slow):
            B._runtime_claude(SID, "devbox", "dir_add", "/work/x")
        self.assertEqual(B.scope_state(SID)["dirs"], ["/work/x"])
        self.assertEqual([x["outcome"] for x in self.log()], ["unconfirmed"])
        def lost(sid, subtype, **args):
            if subtype == "apply_flag_settings":
                raise RuntimeError("unconfirmed")        # it did not go in at all
            return real(sid, subtype, **args)
        with patch.object(B, "_runtime_rpc", lost):
            with self.assertRaises(RuntimeError):
                B._runtime_claude(SID, "devbox", "dir_add", "/work/y")
        self.assertEqual(B.scope_state(SID)["dirs"], ["/work/x"])

    def test_shapes_and_widening(self):
        for ok in (("dir_add", "/work/x"), ("rule_add", {"list": "allow", "rule": "Bash(npm test:*)"}),
                   ("rule_add", {"list": "ask", "rule": "mcp__srv__tool"})):
            self.assertTrue(B.scope_valid(*ok), ok)
        for bad in (("dir_add", "work/x"), ("dir_add", "/a/../etc"), ("dir_add", "/a/./b"), ("dir_add", "/a\nb"),
                    ("rule_add", {"list": "allow", "rule": "bash(ls)"}), ("rule_add", {"list": "nope", "rule": "Bash"}),
                    ("rule_add", "Bash")):
            self.assertFalse(B.scope_valid(*bad), bad)
        self.assertTrue(B.scope_widens("dir_add", "/x"))
        self.assertTrue(B.scope_widens("rule_remove", {"list": "deny"}))
        self.assertFalse(B.scope_widens("rule_remove", {"list": "allow"}))

    def test_read_gives_only_own_words(self):
        B._runtime_claude(SID, "devbox", "rule_add", {"list": "deny", "rule": "Bash(rm:*)"})
        data = B._runtime_claude(SID, "devbox", "read", None)
        self.assertEqual(data["scope"]["mine"]["deny"], ["Bash(rm:*)"])
        self.assertEqual(data["scope"]["in_force"]["deny"], ["Bash(rm:*)"])
        self.assertNotIn("Bash(git:*)", json.dumps(data))        # another layer's words never go out

    def test_widening_needs_confirm_and_off_until_audit(self):
        binding = (SID, "claude-chat")
        data = {"efforts": [], "can_fast": False, "can_compact": False, "can_new": False, "can_fork": False,
                "can_scope": True}
        done = []
        with patch.multiple(B, _runtime_views={}, _runtime_busy=lambda sid: False,
                            _runtime_target=lambda sid: (None, None, None, None, binding),
                            _runtime_control=lambda *a: (done.append(a[4:]), {"scope": {}})[1]):
            def post(action, value, **extra):
                B._runtime_views["v"] = (time.monotonic() + 60, binding, dict(data), {}, None)
                return B._runtime_change(SID, {}, "claude", False, "devbox", binding,
                                         {"view_id": "v", "action": action, "value": value, **extra})
            self.assertEqual(post("dir_add", "/work/x"), (409, {"error": "confirm", "need_confirm": True}))
            self.assertEqual(post("dir_add", "/work/x", confirm=True)[0], 200)
            self.assertEqual(post("rule_add", {"list": "deny", "rule": "Bash"})[0], 200)
            with patch.object(B, "SCOPE_ON", False):
                self.assertEqual(post("rule_add", {"list": "deny", "rule": "Bash"})[0], 409)
                self.assertNotIn("can_scope", B._runtime_claude(SID, "devbox", "read", None))
        self.assertEqual(done, [("dir_add", "/work/x"), ("rule_add", {"list": "deny", "rule": "Bash"})])
        self.assertIn("\nSCOPE_ON = True ", Path(B.__file__).read_text())

    def test_not_offered_elsewhere(self):
        for place in ("mail", "root", "ssh"):
            # the Email box's filter taken as current for both calls: where it is not (the test runner's
            # place), the refusal would be "filter not current" (RuntimeError) before "not here"
            with patch.object(B, "box_chat_filter_current", lambda: True):
                self.assertNotIn("can_scope", B._runtime_claude(SID, place, "read", None), place)
                with self.assertRaises(PermissionError):
                    B._runtime_claude(SID, place, "dir_add", "/x")
        B._chat_mem[SID]["runtime_scope"] = None       # a filter started before
        self.assertNotIn("can_scope", B._runtime_claude(SID, "devbox", "read", None))

    def test_filter_passes_hashes_and_the_hook_count_only(self):
        line = json.dumps({"type": "control_response", "response": {"request_id": "aiza-runtime-x", "subtype": "success",
                           "response": {"applied": {"effort": "high"}, "effective": {
                               "fastMode": True, "env": {"TOKEN": "secret"}, "hooks": MANAGED["hooks"],
                               "permissions": {"allow": ["Bash(ls)", 3], "deny": ["Read(a)"],
                                               "additionalDirectories": ["/w"], "defaultMode": "bypassPermissions"}}}}})
        r = subprocess.run(["python3", "-I", "-u", "-c", "exec(" + repr(B._RUNTIME_FILTER) + ")"],
                           input=line + "\n", capture_output=True, text=True, timeout=30)
        ready, out = [json.loads(l) for l in r.stdout.splitlines()]
        self.assertEqual(ready, {"type": "aiza_runtime_ready", "scope": 2})
        eff = out["response"]["response"]["effective"]
        for word in ("secret", "Bash(ls)", "Read(a)", "/w", "command"):
            self.assertNotIn(word, r.stdout)
        self.assertEqual(eff["permissions_h"], {"allow": [h("Bash(ls)")], "deny": [h("Read(a)")], "additionalDirectories": [h("/w")]})
        self.assertEqual(eff["hooks_n"], 2)


if __name__ == "__main__":
    unittest.main()
