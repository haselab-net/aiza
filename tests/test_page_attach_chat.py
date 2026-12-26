"""📎 in every chat (2026-12-10, the user): a 会話だけ chat
(no key row) has its own 📎 by the composer, picking and dropping files send them to /attach and put their paths
in the box as a screen chat's do; a screen chat keeps the key row's 📎 and shows no second one. In headless Chrome
against the stand-in backend (devbox, host and root 会話だけ).

    python3 -m unittest discover -s tests -v
"""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor

import page_harness as H
import test_page_folders as PF
from page_run import posted
from test_page_flow import CHROME

DEV, HOST, ROOT, SCREEN = "aaaaaaaaaa02", "aaaaaaaaaa0e", "aaaaaaaaaa0f", "aaaaaaaaaa00"


def listed():
    out = H.sessions({"rev": 0})
    for s in out:
        if s["id"] == DEV:
            s["preset"] = "claude-chat"
    out.append({"id": HOST, "label": "hostchat", "alive": True, "created_ts": H.T0 - 30, "preset": "host-shell",
                "tmux_location": "host", "launch": "claude", "chat": True})
    out.append({"id": ROOT, "label": "rootchat", "alive": True, "created_ts": H.T0 - 31, "preset": "root-shell",
                "tmux_location": "root", "launch": "claude", "chat": True})
    return out


SETTINGS = {"faults": {"GET /sessions": [{"every": True, "body": {"sessions": listed()}}]}}
PICK = ("const i = document.getElementById('attach-file-input');"
        " i.click = () => { const dt = new DataTransfer(); dt.items.add(new File(['hi'], '%s')); i.files = dt.files;"
        " i.dispatchEvent(new Event('change')); };")
DROP = ("const dt = new DataTransfer(); dt.items.add(new File(['yo'], '%s'));"
        " document.getElementById('view-chat').dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }))")
SEEN = "{ btn: !document.getElementById('attach-chat-btn').hidden, keys: document.getElementById('key-toolbar').classList.contains('visible') }"


def chat_case(sid):
    return (SETTINGS, [
        (f"location.hash = '#{sid}'", 2500),
        (f"out.seen = {SEEN}; " + PICK % "a.txt" + " document.getElementById('attach-chat-btn').click()", 1000),
        ("out.text1 = document.getElementById('text').value; " + DROP % "b.txt", 4500),
        ("out.text = document.getElementById('text').value", 100),
    ])


CASES = {
    "devbox 会話だけ": chat_case(DEV),
    "host 会話だけ": chat_case(HOST),
    "root 会話だけ": chat_case(ROOT),
    "a screen chat": (SETTINGS, [(f"location.hash = '#{SCREEN}'", 2500), (f"out.seen = {SEEN}", 100)]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageAttachChatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: PF.run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, name)
        self.assertEqual(out["errors"], [], name)
        return out

    def test_a_headless_chat_attaches_by_its_own_clip_and_by_a_drop(self):
        for name, sid in (("devbox 会話だけ", DEV), ("host 会話だけ", HOST), ("root 会話だけ", ROOT)):
            with self.subTest(name):
                out = self.got(name)
                self.assertEqual(out["seen"], {"btn": True, "keys": False})
                sent = [b["filename"] for b in posted(out, f"POST /sessions/{sid}/attach")]
                self.assertEqual(sent, ["a.txt", "b.txt"])
                self.assertEqual(out["text"].split(), ["/inbox/upload", "/inbox/upload"], out.get("text1"))

    def test_a_screen_chat_keeps_the_key_rows_clip_only(self):
        self.assertEqual(self.got("a screen chat")["seen"], {"btn": False, "keys": True})


if __name__ == "__main__":
    unittest.main()
