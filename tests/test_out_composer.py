"""aiza-out's check of the box before sending (the deployment notes): the text read
back from a made-up Discord box (a Slate editor) must equal the prepared one.
Discord shows a typed Unicode emoji as an image in a void part (2026-12-02:
a text with 🗄 / 🤖 / 🌳 stopped as 「入力欄の文が用意したものと違う」); the
check puts back only images whose alt is an emoji, so another text still
differs. The page is local; nothing is sent anywhere.

    python3 -m unittest tests.test_out_composer -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = shutil.which("google-chrome") or shutil.which("chromium")

# The definitions from bin/aiza-out (the same code the check runs).
PICK = r"""
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const pick = (n) => (src.match(new RegExp('^const ' + n + ' = [\\s\\S]*?;\\n(?=const |//)', 'm')) || [''])[0];
process.stdout.write(['MARK', 'MENTION_RE', 'EMOJI_ALT', 'composerText', 'norm'].map(pick).join(''));
"""

# A void part as Discord's Slate editor makes it for an emoji / a custom emoji / a mention.
VOID = '<span data-slate-void="true" contenteditable="false"><span data-slate-spacer="true">﻿</span>{in}</span>'
EMOJI = lambda alt: VOID.replace("{in}", f'<img class="emoji" alt="{alt}" src="data:,">')
TEXT = lambda t: f'<span data-slate-string="true">{t}</span>'
# name: (prepared text, the box's paragraph, equal?)
CASES = {
    "emojis, one with FE0F": ("整理 🗄 アーカイブ 🤖 と 🌳 です", TEXT("整理 ") + EMOJI("🗄️") + TEXT(" アーカイブ ") + EMOJI("🤖") + TEXT(" と ") + EMOJI("🌳") + TEXT(" です"), True),
    "a flag and a ZWJ family": ("🇯🇵 👨‍👩‍👧", EMOJI("🇯🇵") + TEXT(" ") + EMOJI("👨‍👩‍👧"), True),
    "no emoji": ("こんにちは\n二行目", TEXT("こんにちは") + "<br>" + TEXT("二行目"), True),
    "a custom emoji and a mention stay marks": ("見て <:ok:123> <@456>", TEXT("見て ") + VOID.replace("{in}", '<img alt=":ok:" src="data:,">') + TEXT(" ") + VOID.replace("{in}", "@someone"), True),
    "another emoji": ("整理 🗄", TEXT("整理 ") + EMOJI("🤖"), False),
    "an emoji missing": ("整理 🗄 です", TEXT("整理  です"), False),
    "an emoji too many": ("整理です", TEXT("整理") + EMOJI("🗄") + TEXT("です"), False),
    "an image of words is no emoji": ("x です", EMOJI("x") + TEXT(" です"), False),
    "a digit's image is no emoji": ("1 です", EMOJI("1") + TEXT(" です"), False),
    "other words": ("整理 🗄", TEXT("削除 ") + EMOJI("🗄"), False),
}

PAGE = """<!doctype html><meta charset="utf-8"><body>%s<pre id="out"></pre><script>
%s
const cases = %s, out = {};
for (const [name, [text]] of Object.entries(cases)) {
  const typed = eval(composerText('document.getElementById(' + JSON.stringify(name) + ')'));
  out[name] = norm(typed) === norm(text);
}
document.getElementById('out').textContent = JSON.stringify(out);
</script>"""


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class ComposerCheckTest(unittest.TestCase):
    def test_the_box_is_read_back_with_its_emojis(self):
        defs = subprocess.run(["node", "-e", PICK, str(ROOT / "bin" / "aiza-out")], capture_output=True, text=True, check=True).stdout
        boxes = "".join(f'<div id="{n}" role="textbox" data-slate-editor="true" contenteditable="true"><div data-slate-node="element">{html}</div></div>'
                        for n, (_, html, _) in CASES.items())
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "box.html"
            page.write_text(PAGE % (boxes, defs, json.dumps({n: [t] for n, (t, _, _) in CASES.items()}, ensure_ascii=False)), encoding="utf-8")
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={d}/prof",
                                "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120)
        m = re.search(r'<pre id="out">(.*?)</pre>', r.stdout, re.S)
        self.assertIsNotNone(m, r.stderr[-500:])
        got = json.loads(m.group(1))
        self.assertEqual(got, {n: want for n, (_, _, want) in CASES.items()})
