"""The backend's routes that are the owner's own, asked for someone else (X-Aiza-On-Behalf-Of): the week's use, a
practice's screen and files, and removing a message someone else wrote.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from test_shared_search import B

SID, NODE = "0123456789ab", "n0123456789ab"


class OwnerOnlyTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        (self.top / "usage.json").write_text('{"users": {"alice": 1}}')
        self.lab, self.calls = True, []
        self.meta = {"id": SID, "label": "L", "preset": "claude-tui", "tmux_location": "container", "alive": False,
                     "shared_with": ["bob"], "shared_read": ["rita"]}
        self.events = {1: {"seq": 1, "type": "user_message", "text": "持ち主の文"},
                       2: {"seq": 2, "type": "user_message", "text": "bob の文", "from": "bob"},
                       3: {"seq": 3, "type": "agent_output", "text": "返事"}}
        said = lambda name, out: lambda *a, **k: self.calls.append(name) or out     # noqa: E731
        for name, v in (("USAGE_PATH", str(self.top / "usage.json")), ("_in_lab_group", lambda u: self.lab),
                        ("tree_call", lambda req: self.calls.append((req["op"], req.get("action"))) or
                         {"by": "x", "session": SID, "file": "f", "meeting": {}, "nodes": []}),
                        ("tree_translate", lambda *a: False),
                        ("load_meta", lambda sid: dict(self.meta) if sid == SID else None),
                        ("spawn_kind_of", lambda sid: None), ("_redact_alive", lambda m: False),
                        ("_redact_event_at", lambda sid, seq: self.events.get(seq)),
                        ("redact_session", said("removed", {"replaced": 1, "waiting": False})),
                        ("_redact_task_texts_of", lambda *a: None), ("drop_long_input", lambda *a: None),
                        ("redact_candidates", said("candidates", [])), ("redact_lines", said("lines", {"replaced": 1}))):
            p = mock.patch.object(B, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, path, body=None, who=None):
        """-> (status, answer, what it did)"""
        self.calls.clear()
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body),
                      {"X-Aiza-On-Behalf-Of": who} if who else {})
            r = c.getresponse()
            return r.status, json.loads(r.read()), list(self.calls)
        finally:
            c.close()

    # The gate of every shared request, and each route's own: either alone refuses.
    def behind_each_gate(self):
        yield "both"
        with mock.patch.object(B, "_shared_get_path_allowed", lambda parts: True):
            yield "the route's own"

    def test_the_weeks_use(self):
        self.assertEqual(self.ask("/usage")[:2], (200, {"users": {"alice": 1}}))
        for gate in self.behind_each_gate():
            self.assertEqual(self.ask("/usage", who="bob")[0], 403, gate)
        self.lab = False                                                   # not of the lab: not their own either
        code, got, _ = self.ask("/usage")
        self.assertEqual((code, "users" in got), (403, False))

    def test_a_practices_screen_and_files(self):
        screen, file = f"/meet/practice-screen?nodes={NODE}&cur={NODE}", f"/meet/practice-file?nodes={NODE}&node={NODE}&i=0"
        for path in (screen, file):
            self.assertEqual(self.ask(path)[0], 200)
            for gate in self.behind_each_gate():
                code, _, did = self.ask(path, who="bob")
                self.assertEqual((code, did), (403, []), gate)
        many = ",".join([NODE] * (B.MEET_PRACTICE_NODES + 1))
        for nodes in ("", "x", NODE + ",../x", many):
            for path in (screen, file):
                code, _, did = self.ask(path.replace(f"nodes={NODE}", f"nodes={nodes}"))
                self.assertEqual((code, did), (404, []), nodes)
        for e in (PermissionError("not theirs"), ValueError("no"), LookupError("no")):       # the tree's own no
            with mock.patch.object(B, "tree_call", side_effect=e):
                for path in (screen, file):
                    self.assertEqual(self.ask(path)[0], 404)

    def test_removing_a_message(self):
        path = f"/sessions/{SID}/redact"
        code, _, did = self.ask(path, {"seq": 2}, who="bob")               # their own words
        self.assertEqual((code, "removed" in did, "candidates" in did), (200, True, False))
        for seq in (1, 3):                                                 # the owner's, the AI's
            code, _, did = self.ask(path, {"seq": seq}, who="bob")
            self.assertEqual((code, did), (403, []), seq)
        none = self.ask("/sessions/ffffffffffff/redact", {"seq": 2}, who="mallory")
        for who in ("rita", "mallory"):                                    # a reader; a name it is not shared with
            code, got, did = self.ask(path, {"seq": 2}, who=who)
            self.assertEqual((code, "removed" in did), (403, False), who)
        self.assertEqual((code, got), none[:2])                            # and does not learn there is one
        for bad in (None, "2", True, 2.0):
            self.assertEqual(self.ask(path, {"seq": bad}, who="bob")[0::2], (400, []), bad)
        self.assertEqual(self.ask(path, {"seq": 9}, who="bob")[0::2], (404, []))

    def test_the_lines_after_it_are_the_owners_to_choose(self):
        for what in ("redact-candidates", "redact-lines"):
            body = {"seq": 2, "items": [{"seq": 3, "line": 0, "text": "返事"}]}
            self.assertEqual(self.ask(f"/sessions/{SID}/{what}", body)[0], 200)
            for opened in (B._shared_post_path_allowed, lambda parts: True):
                with mock.patch.object(B, "_shared_post_path_allowed", opened):
                    self.assertEqual(self.ask(f"/sessions/{SID}/{what}", body, who="bob")[0::2], (403, []), what)


if __name__ == "__main__":
    unittest.main()
