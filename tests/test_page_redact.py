"""「この発言を消す」 of a key pasted alone (one long unbroken word), the whole way (2026-12-26): the button in the
actual page in Chrome, the request it makes, the backend's own route, Claude Code's log after it.

    python3 -m unittest test_page_redact -v
"""
import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import test_page_chat as C
import test_page_failures as F
import test_redact as TR
from test_page_flow import CHROME


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageRedactTest(unittest.TestCase):
    setUp = TR.BackendTest.setUp
    iso = staticmethod(TR.BackendTest.iso)

    def test_a_key_pasted_alone_from_the_page_to_the_conversations_log(self):
        """The whole way: the button in the chat, the request it makes, given to the backend's own route, and
        Claude Code's log after it."""
        body = {"seq": 2}
        page = {"events": [C.ev(1, "user_message", text="前の話"), C.ev(2, "user_message", text=TR.KEY)], "has_more": False}
        meta = dict(id=C.S0, preset="claude-chat", tmux_location="container", label="x", alive=False)
        out = F.PageFailureTest.run_case({
            "GET " + C.FIRST[4:]: [{"every": True, "body": page}],
            f"POST /sessions/{C.S0}/redact": [{"every": True, "body": {"replaced": 1, "waiting": False}}],
        }, [("window.__popManual = true; window.aizaExt.app.openSession(" + json.dumps(meta) + ")", 1200),
            ("document.querySelector('#messages [data-seq=\"2\"] .bubble-more').click()", 400),
            ("document.querySelector('.bubble-menu:not([hidden]) button.risky').click()", 500),
            ("document.querySelector('.aiza-pop-confirm .pop-actions button:last-child').click()", 800)])
        sent = [b for m, u, b in out["log"] if m == "POST" and u == f"/sessions/{C.S0}/redact"]
        self.assertEqual(sent, [body], out)
        sid, T = "0123456789ab", self.T
        (self.sdir / "meta.json").write_text(json.dumps(dict(self.meta, stopped=True)))
        (self.sdir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in (
            {"seq": 1, "ts": T, "type": "user_message", "text": "前の話"}, {"seq": 2, "ts": T + 10, "type": "user_message", "text": TR.KEY})))
        self.transcript.write_text("".join(json.dumps(e) + "\n" for e in (
            {"type": "user", "uuid": self.conv, "timestamp": self.iso(T), "message": {"role": "user", "content": "前の話"}},
            {"type": "queue-operation", "operation": "enqueue", "timestamp": self.iso(T + 10), "content": TR.KEY},
            {"type": "user", "timestamp": self.iso(T + 10), "message": {"role": "user", "content": [{"type": "text", "text": TR.KEY}]}},
            {"type": "last-prompt", "lastPrompt": TR.KEY, "leafUuid": self.conv},
            {"type": "assistant", "timestamp": self.iso(T + 15), "message": {"content": [{"type": "thinking", "thinking": "", "signature": TR.SIG}]}})))
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.B.Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.object(self.B, "list_sessions", lambda *a, **k: []):
            req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/sessions/{sid}/redact", method="POST",
                                         data=json.dumps(body).encode())
            with urllib.request.urlopen(req) as res:
                self.assertFalse(json.load(res)["waiting"])
        log = self.transcript.read_text()
        self.assertNotIn(TR.KEY, log)
        self.assertNotIn(TR.KEY, (self.sdir / "events.jsonl").read_text())
        self.assertEqual((log.count(self.conv), TR.SIG in log), (2, True))
        self.assertEqual(self.tree[0]["match"]["whole"], [TR.KEY])


if __name__ == "__main__":
    unittest.main()
