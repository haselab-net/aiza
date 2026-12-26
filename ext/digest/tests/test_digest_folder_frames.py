"""Compare expanded folder frames with the nested Digest archive open."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from page_harness import sessions  # noqa: E402
from test_page_folder_icon_alignment import CHROME, NODE, FolderPageDriver  # noqa: E402
from test_page_list import FOLDERS  # noqa: E402

FRAMES = r"""(() => {
  const [normal, shared, archive] = folderRows();
  const rect = element => element.getBoundingClientRect();
  const frame = [...document.querySelectorAll('.folder-frames:has(+ #sessions) > .folder-frame')]
    .find(candidate => Math.abs(rect(candidate).top - rect(normal).top) < 0.1);
  const measure = (header, first, last, outline) => {
    if (!outline || !outline.getClientRects().length) return null;
    const style = getComputedStyle(outline);
    return {before: rect(first).top - rect(header).bottom,
            after: rect(outline).bottom - rect(last).bottom,
            indent: rect(first).left - rect(header).left,
            radius: style.borderTopLeftRadius,
            line: style.borderLeftWidth + " " + style.borderLeftStyle,
            color: style.borderTopColor};
  };
  const fold = (header, panel) => {
    if (panel.hidden) return null;
    const tail = panel.lastElementChild;
    const end = tail.id === 'ext-archives'
      ? (tail.querySelector('.ext-archived-list > :last-child') || tail.lastElementChild)
      : tail;
    return measure(header, panel.firstElementChild, end,
                   header.parentElement.querySelector(':scope > .folder-frame'));
  };
  return {width: innerWidth,
    frames: [
      frame ? measure(normal, normal.nextElementSibling,
                      document.querySelector('#sessions > [data-session-id=aaaaaaaaaa01]'), frame) : null,
      fold(shared, document.getElementById('shared-list')),
      fold(archive, document.getElementById('archived-list'))
    ],
    icons: folderRows().map(row => rect(row.querySelector('.ficon')).left),
    digestShown: !!document.querySelector('.ext-archive-toggle-btn'),
    digestSession: !!document.querySelector('.ext-archived-list [data-session-id=dddddddddd09]')
  };
})()"""

DIGEST_READY = r"""new Promise((resolve, reject) => {
  const deadline = Date.now() + 8000;
  const ready = () => {
    if (document.querySelector('.ext-archive-toggle-btn')) resolve(true);
    else if (Date.now() >= deadline) reject(new Error('Digest archive did not render'));
    else setTimeout(ready, 50);
  };
  ready();
})"""

@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class DigestFolderFramesTest(FolderPageDriver, unittest.TestCase):
    def test_waiting_session_in_nested_folder(self):
        sid = "dddddddddd09"
        waiting = dict(sessions({"rev": 0})[-4], id=sid, label="test", archived=False, stopped=True,
                       alive=False, group="digest")
        fixture = {"ext": ["digest"], "folders": {"folders": FOLDERS["folders"] + [
            {"id": "digest", "name": "新着まとめ"}, {"id": "digest-wait", "name": "待ち", "parent": "digest"}],
            "assign": {**FOLDERS["assign"], sid: "digest-wait"}}, "gets": {"/sessions": {"sessions": sessions({"rev": 0}) + [waiting]}}}
        out, _ = self.drive(1280, [
            {"eval": """document.querySelector('[data-folder-id="digest"]').click()""", "keep": False},
            {"eval": """document.querySelector('[data-folder-id="digest-wait"]').click()""", "keep": False},
            {"eval": """[...document.querySelectorAll('#sessions [data-folder-id^=digest],#sessions [data-session-id=dddddddddd09]')].map(e=>e.innerText)"""},
        ], **fixture)
        self.assertIn("新着まとめ", out[0][0])
        self.assertIn("待ち", out[0][1])
        self.assertIn("test", out[0][2])

    def test_open_folds_match_the_folder_frame_and_keep_nested_contents(self):
        digest = dict(sessions({"rev": 0})[-4], id="dddddddddd09", label="Archived digest",
                      archived=True, stopped=True, alive=False, group="digest")
        fixture = {
            "ext": ["digest"],
            "folders": dict(FOLDERS, folders=FOLDERS["folders"] + [{"id": "digest", "name": "Digest"}]),
            "gets": {"/sessions": {"sessions": sessions({"rev": 0}) + [digest]}},
        }
        for width, resized in ((390, 1280), (1280, 390)):
            with self.subTest(width=width):
                measure = {"eval": FRAMES}
                out, _ = self.drive(width, [
                    measure,
                    {"eval": "folderRows().forEach(row => row.click())", "keep": False},
                    {"eval": DIGEST_READY, "keep": False},
                    measure,
                    {"eval": "document.querySelector('.ext-archive-toggle-btn').click()", "keep": False},
                    measure,
                    {"emulate": {"width": resized, "height": 900, "mobile": resized == 390, "touch": resized == 390}},
                    {"eval": "window.aizaExt.app.refreshSessions()", "keep": False},
                    measure,
                    {"eval": "folderRows()[2].click()", "keep": False},
                    measure,
                ], **fixture)
                closed, opened, nested, redrawn, archive_closed = out
                self.assertEqual(closed["frames"], [None, None, None])
                self.assertFalse(closed["digestShown"])
                for state in (opened, nested, redrawn):
                    folder, shared, archive = state["frames"]
                    self.assertEqual((shared, archive), (folder, folder))
                    self.assertGreater(folder["before"], 0)
                    self.assertEqual((folder["after"], folder["radius"], folder["line"]), (4, "0px", "1px solid"))   # a line at its left, no frame (sidebar-11, 2026-12-16)
                    self.assertEqual(len(set(state["icons"])), 1)
                self.assertEqual((opened["width"], redrawn["width"]), (width, resized))
                self.assertTrue(opened["digestShown"])
                self.assertFalse(opened["digestSession"])
                self.assertTrue(nested["digestSession"] and redrawn["digestSession"])
                self.assertIsNotNone(archive_closed["frames"][1])
                self.assertIsNone(archive_closed["frames"][2])
                self.assertFalse(archive_closed["digestShown"])
