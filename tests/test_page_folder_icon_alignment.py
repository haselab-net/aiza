"""Measure the folder icons, arrows and first label characters in Chrome."""

import errno
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from page_harness import serve
from test_page_flow import CHROME
from test_page_list import FOLDERS

NODE = shutil.which("node")
DRIVER = Path(__file__).with_name("cdp_drive.mjs")

PREPARE = r"""new Promise((resolve, reject) => {
  const rows = () => [
    document.querySelector('#sessions > [data-folder-id=fa]'),
    document.getElementById('shared-toggle-btn'),
    document.getElementById('archive-toggle-btn')
  ];
  const deadline = Date.now() + 8000;
  const ready = () => {
    if (rows().every(row => row && !row.hidden && row.querySelector('.folder-name, .fold-name'))) {
      window.folderRows = rows;
      resolve(true);
    } else if (Date.now() >= deadline) {
      reject(new Error('folder rows did not render'));
    } else setTimeout(ready, 50);
  };
  ready();
})"""

MEASURE = r"""(() => {
  // the left of the first letter, or of the first icon (icons.js: a mark drawn as a .ic span's svg)
  const firstX = element => {
    const text = [...element.childNodes].find(node => node.nodeType === Node.TEXT_NODE
                                                     && node.textContent.trim()
                                                     || node.nodeType === Node.ELEMENT_NODE && node.matches('.ic'));
    if (text.nodeType === Node.ELEMENT_NODE) return text.querySelector('svg').getBoundingClientRect().left;
    const start = text.textContent.search(/\S/u);
    const first = [...new Intl.Segmenter().segment(text.textContent.slice(start))][0].segment;
    const range = document.createRange();
    range.setStart(text, start);
    range.setEnd(text, start + first.length);
    return range.getBoundingClientRect().left;
  };
  return {
    width: innerWidth,
    rows: folderRows().map(row => {
      const icon = row.querySelector('.ficon');
      const frame = icon.getBoundingClientRect();
      const name = row.querySelector('.folder-name, .fold-name');
      const arrow = row.querySelector('.ftog');
      return {icon: frame.left, width: frame.width, glyph: firstX(icon),
              name: firstX(name), arrow: firstX(arrow), direction: arrow.textContent};
    })
  };
})()"""


RESTORE = r"""(async () => {
  const notices = [];
  window.alert = message => notices.push(String(message));
  document.getElementById('archive-toggle-btn').click();
  document.querySelector('#archived-list [data-folder-id=fd]').click();
  const row = document.querySelector('#archived-list [data-session-id=aaaaaaaaaa09]');
  row.querySelector('.row-more').click();
  const button = row.querySelector('[data-act=patrol-unarchive]');
  const icon = button.querySelector('[aria-hidden=true]').textContent;
  const text = [...button.childNodes].filter(node => node.nodeType === Node.TEXT_NODE)
                                    .map(node => node.textContent).join('').trim();
  button.click();
  const deadline = Date.now() + 1500;
  while (!notices.length && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  const toast = document.querySelector('.aiza-toast span')?.textContent;
  return {icon, text, toast, notices};
})()"""


class FolderPageDriver:
    def drive(self, width, steps, *, folders=FOLDERS, **settings):
        server = serve("", folders=folders, **settings)
        try:
            profile = tempfile.mkdtemp(prefix="aiza-chrome-folder-icons-")
            chrome = None
            try:
                chrome = subprocess.Popen(
                    [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu",
                     f"--user-data-dir={profile}", "--remote-debugging-port=0", "about:blank"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                try:
                    port_file = Path(profile) / "DevToolsActivePort"
                    deadline = time.monotonic() + 60
                    while not port_file.is_file() or not port_file.read_text().strip():
                        if chrome.poll() is not None or time.monotonic() >= deadline:
                            self.fail("Chrome did not publish its DevTools port")
                        time.sleep(0.05)
                    phone = width == 390
                    actions = [
                        {"emulate": {"width": width, "height": 900, "mobile": phone, "touch": phone}},
                        {"nav": True},
                        {"eval": PREPARE, "keep": False},
                    ] + steps
                    url = f"http://127.0.0.1:{server.server_address[1]}/agents/"
                    run = subprocess.run(
                        [NODE, str(DRIVER), port_file.read_text().split()[0], url],
                        input=json.dumps(actions), capture_output=True, text=True, check=True, timeout=30,
                    )
                    result = json.loads(run.stdout)
                    self.assertTrue(result["ok"], result)
                    return result["out"], server.state["log"]
                finally:
                    if chrome.poll() is None:
                        chrome.terminate()
                    try:
                        chrome.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        chrome.kill()
                        chrome.wait(timeout=10)
            finally:
                if chrome is None or chrome.poll() is not None:
                    # A Chrome child can finish a write just after the browser process exits.
                    for attempt in range(5):
                        try:
                            shutil.rmtree(profile)
                        except OSError as error:
                            if error.errno != errno.ENOTEMPTY or attempt == 4:
                                raise
                            time.sleep(0.05)
                        else:
                            break
        finally:
            server.shutdown()
            server.server_close()


@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class FolderIconAlignmentTest(FolderPageDriver, unittest.TestCase):
    def measure(self, width):
        out, _ = self.drive(width, [
            {"eval": MEASURE},
            {"eval": "folderRows().forEach(row => row.click())", "keep": False},
            {"eval": MEASURE},
        ])
        return out

    def test_icon_arrow_and_first_letter_align_open_and_closed(self):
        for width in (390, 1280):
            with self.subTest(width=width):
                closed, opened = self.measure(width)
                for result, direction in ((closed, "▶"), (opened, "▼")):
                    self.assertEqual(result["width"], width)
                    rows = result["rows"]
                    self.assertEqual(len(rows), 3)
                    self.assertEqual([row["direction"] for row in rows], [direction] * 3)
                    for key in ("icon", "width", "glyph", "name", "arrow"):
                        self.assertGreater(rows[0][key], 0)
                        self.assertEqual([row[key] for row in rows], [rows[0][key]] * 3, (key, rows))
                self.assertEqual(opened["rows"][0]["name"], closed["rows"][0]["name"])

    def test_restore_menu_words_and_request_in_three_languages(self):
        for lang, words in (("ja", "アーカイブから戻す"), ("en", "Restore from the archive"),
                            ("zh-CN", "从归档恢复")):
            with self.subTest(lang=lang):
                locale = json.dumps(lang)
                out, log = self.drive(390, [
                    {"eval": f"localStorage.setItem('aiza-lang', {locale})", "keep": False},
                    {"nav": True},
                    {"eval": PREPARE, "keep": False},
                    {"eval": "window.aizaI18n.lang()"},
                    {"eval": RESTORE},
                    {"wait": 300},
                ])
                self.assertEqual(out.pop(0), lang)
                menu, = out
                self.assertEqual((menu["icon"], menu["text"]), ("⤴️", words))
                self.assertEqual(menu["notices"], [menu["toast"]])
                self.assertIn("archived", menu["toast"])
                self.assertEqual(sum(m == "POST" and path == "/sessions/aaaaaaaaaa09/unarchive"
                                     for m, path, _ in log), 1)
