"""@@ in the box (static/compose.js): the sessions offered are those the chat's AI may read by reference --
root's and the host's not from a box, root's not from the host (aiza-session, tests/test_session_ref.py).
In headless Chrome against the stand-in backend.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_failures as F
from test_page_flow import CHROME

STEP = """
  const row = (id, preset, tmux_location, x) => Object.assign({ id, label: id, preset, tmux_location }, x || {});
  const rows = [row('dev', 'claude-tui', 'container'), row('ssh', 'claude-tui-winbox-a', 'ssh:winbox-a'), row('host', 'host-shell', 'host'),
    row('root', 'root-shell', 'root'), row('home', 'claude-tui-home1', 'ssh:home1'), row('mail', 'mail-tui', 'host'),
    row('v-root', 'claude-tui', 'container', { owner: 'v', locked_kind: 'root' }), row('v-host', 'host-shell', 'host', { owner: 'v', locked_kind: 'host' }),
    row('v-dev', 'claude-tui', 'container', { owner: 'v', locked_kind: null }), row('v-mail', 'mail-tui', 'host', { owner: 'v', mail: true, locked_kind: 'email' })];
  const kept = lastSessions, meta = Object.getOwnPropertyDescriptor(chatNow, 'meta');
  out.offered = {};
  try {
    lastSessions = rows;
    for (const here of rows.slice(0, 6)) {
      Object.defineProperty(chatNow, 'meta', { value: here, configurable: true });
      out.offered[here.id] = [...refCandidates(''), ...refCandidates('v-')].map((s) => s.id).filter((x, i, a) => a.indexOf(x) === i);
    }
    out.tokens = ['dev', 'host', 'mail', 'v-root'].map((id) => sessionRefToken(rows.find((r) => r.id === id)).split('—')[1].trim());
  } finally { lastSessions = kept; if (meta) Object.defineProperty(chatNow, 'meta', meta); else delete chatNow.meta; }
"""


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageSessionRefTest(unittest.TestCase):
    def test_offered_by_where_the_chat_is(self):
        out = F.PageFailureTest.run_case({}, [(STEP, 100)])
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        box = ["dev", "ssh", "v-dev"]
        self.assertEqual({k: sorted(v) for k, v in out["offered"].items()}, {
            "dev": box, "ssh": box, "home": box, "mail": sorted(box + ["mail"]),
            "host": sorted(box + ["host", "v-host"]), "root": sorted(box + ["host", "root", "v-host", "v-root"])})
        self.assertEqual(out["tokens"], ["aiza-session show dev で読める]", "aiza-session show host --tail で読める]",
                                         "aiza-session show mail --tail で読める]", "aiza-session show v/v-root --tail で読める]"])


if __name__ == "__main__":
    unittest.main()
