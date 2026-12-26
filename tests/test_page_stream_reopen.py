"""A chat left open over the passkey window's end goes on by itself once the window is open again, and by a tap on it
in the list (2026-12-26, the desk: texts sent to it, and their answers, were not shown till the page was read again).

    python3 -m unittest discover -s tests -p test_page_stream_reopen.py -v
"""
import unittest

from test_page_drawer import CHROME, FIRST, HISTORY, NODE, PREPARE, SECOND
from test_page_folder_icon_alignment import FOLDERS, FolderPageDriver

FAKE = r"""(() => {
  const d = window.drawerTest;
  window.EventSource.CLOSED = 2;
  d.shut = false; d.open = false;                 // the window as the server has it; as /unlock/status says
  const real = window.fetch;
  const json = (o, status = 200) => Promise.resolve(new Response(JSON.stringify(o), {status, headers: {'Content-Type': 'application/json'}}));
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.includes('/unlock/status')) return json(d.open
      ? {ok: true, unlocked: true, enrolled: true, tier: 'host', expires_at: Date.now() / 1000 + 900}
      : {ok: true, unlocked: false, enrolled: true});
    if (d.shut && u.includes('/events/page')) return json({error: 'not unlocked', unlock_required: true, tier: 'host'}, 403);
    return real(url, opts);
  };
  // the server ends the stream, and refuses the browser's own try to go on
  d.end = () => { d.open = false; d.shut = true; const s = d.streams.at(-1); s.readyState = 2; s.onerror(); };
  d.top = () => { const e = document.querySelector('#messages .history-top'); return e.textContent; };
  d.live = () => { const s = d.streams.at(-1); return !s.closed && s.readyState !== 2; };
})()"""


@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class StreamReopenTest(FolderPageDriver, unittest.TestCase):
    def test_the_events_go_on(self):
        def until(cond, label):
            return {"eval": f"drawerTest.until(() => {cond}, {label!r})", "keep": False}
        ended = [{"eval": "drawerTest.end()", "keep": False}, until("/解錠が切れました/.test(drawerTest.top())", "not said that it ended")]
        look = {"eval": """(() => { const d = drawerTest, s = d.streams.at(-1);
          s.onmessage({data: JSON.stringify({seq: d.next = (d.next || 60) + 1, type: 'system', ts: Date.now() / 1000, text: 'after'})});
          return {n: d.streams.length, since: new URL(s.url, location.href).searchParams.get('since'), live: d.live(),
                  top: d.top(), shown: !!d.id('messages').querySelector(`[data-seq="${d.next}"]`),
                  kept: d.id('messages').querySelector('[data-seq="1"]') === d.line}; })()"""}
        out, _ = self.drive(1280, [
            {"eval": PREPARE, "keep": False}, {"eval": FAKE, "keep": False},
            until(f"drawerTest.row('{FIRST}')", "no rows"),
            {"eval": f"drawerTest.row('{FIRST}').click()", "keep": False},
            until("drawerTest.streams.length === 1", "not connected"),
            {"eval": "void (drawerTest.line = document.querySelector('#messages [data-seq=\"1\"]'))", "keep": False},
            *ended,
            # the window is open again (another tab's passkey, a send's): the same page goes on from where it was
            {"eval": "drawerTest.shut = false; drawerTest.open = true; 0", "keep": False},
            {"eval": "drawerTest.until(() => drawerTest.streams.length === 2, 'not gone on').catch(() => 0)", "keep": False},
            {"wait": 1000}, look,
            # ended again; the page not told that the window opened: a tap on the chat in the list opens it anew
            *ended,
            {"eval": "drawerTest.shut = false; drawerTest.was = drawerTest.streams.length", "keep": False},
            {"eval": f"drawerTest.row('{FIRST}').click()", "keep": False}, {"wait": 1000}, look,
        ], faults={f"GET /sessions/{FIRST}/events/page": [{"every": True, "body": {"events": HISTORY, "has_more": False}}]})
        first, tapped = out
        self.assertEqual((first["n"], first["since"], first["live"], first["shown"], first["kept"]), (2, "60", True, True, True), first)
        self.assertNotIn("解錠", first["top"])
        self.assertEqual((tapped["n"], tapped["live"], tapped["shown"]), (3, True, True), tapped)
        self.assertNotIn("解錠", tapped["top"])

    def test_a_refusal_that_comes_after_another_chat_was_opened_is_not_shown_there(self):
        def until(cond, label):
            return {"eval": f"drawerTest.until(() => {cond}, {label!r})", "keep": False}
        out, _ = self.drive(1280, [
            {"eval": PREPARE, "keep": False}, {"eval": FAKE, "keep": False},
            {"eval": """(() => {
              const d = drawerTest, before = window.fetch;
              const json = (o, status = 200) => new Response(JSON.stringify(o), {status, headers: {'Content-Type': 'application/json'}});
              const no = () => json({error: 'not unlocked', unlock_required: true, tier: 'host'}, 403);
              Object.defineProperty(navigator.credentials, 'get', {value: async () => ({toJSON: () => ({id: 'fake'})})});
              d.asked = 0;
              window.fetch = async (url, opts) => {
                const u = String(url);
                if (u.includes('begin-assertion')) return json({ok: true, options: {challenge: 'AAAA', allowCredentials: []}});
                if (u.includes('finish-assertion')) return json({ok: true, tier: 'host', expires_at: Date.now() / 1000 + 900});
                if (!u.includes('/sessions/%s/events/page')) return before(url, opts);
                if (++d.asked > 1) await new Promise(r => { d.release = r; });     // asked again after the passkey: slow
                return no();
              };
            })()""" % FIRST, "keep": False},
            until(f"drawerTest.row('{FIRST}') && drawerTest.row('{SECOND}')", "no rows"),
            {"eval": f"drawerTest.row('{FIRST}').click()", "keep": False},
            until("drawerTest.release", "the first chat was not asked for again"),
            {"eval": f"drawerTest.row('{SECOND}').click()", "keep": False},
            until("drawerTest.streams.length === 1", "the second chat did not connect"),
            {"eval": "drawerTest.release()", "keep": False}, {"wait": 500},
            {"eval": f"drawerTest.row('{SECOND}').click()", "keep": False}, {"wait": 500},   # shown already: left as it is
            {"eval": "({top: drawerTest.top(), n: drawerTest.streams.length, live: drawerTest.live()})"},
        ], folders={**FOLDERS, "assign": {}}, faults={f"GET /sessions/{SECOND}/events/page": [{"every": True, "body": {"events": HISTORY, "has_more": False}}]})
        self.assertNotIn("解錠", out[0]["top"])
        self.assertEqual((out[0]["n"], out[0]["live"]), (1, True), out)


if __name__ == "__main__":
    unittest.main()
