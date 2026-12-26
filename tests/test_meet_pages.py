"""画面分け (the deployment notes, 2026-12-03): static/meet-pages.js, the one splitter the
room's screen and the phones use -- the first screen with the title, the 要点 and
up to 2 figures, then 4 figures a screen, many points alone on the first; the
presenter's own breaks when set.

    python3 -m unittest tests.test_meet_pages -v
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "static" / "meet-pages.js"
RUN = """
global.window = {};
require(process.argv[1]);
const P = window.aizaMeetPages;
const node = JSON.parse(process.argv[2]);
console.log(JSON.stringify(P.pages(node).map((p) => ({ figs: p.figs.map((f) => f.file), first: p.first, last: p.last }))));
"""


def pages(points=0, figs=0, docs=0, breaks=None):
    shows = [{"file": f"f{i}.png"} for i in range(figs)] + [{"file": f"d{i}.pdf"} for i in range(docs)]
    n = {"shows": shows, "summary": {"points": [f"p{i}" for i in range(points)]} if points else None}
    if breaks is not None:
        n["breaks"] = breaks
    out = subprocess.run(["node", "-e", RUN, str(JS), json.dumps(n)], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return [p["figs"] for p in json.loads(out.stdout)]


@unittest.skipUnless(shutil.which("node"), "node is needed")
class MeetPagesTest(unittest.TestCase):
    def test_by_itself(self):
        self.assertEqual(pages(), [[]])
        self.assertEqual(pages(points=3, figs=2), [["f0.png", "f1.png"]])
        self.assertEqual(pages(points=3, figs=7), [["f0.png", "f1.png"], ["f2.png", "f3.png", "f4.png", "f5.png"], ["f6.png"]])
        self.assertEqual(pages(figs=3, docs=2), [["f0.png", "f1.png"], ["f2.png"]])        # a file that is not a figure is no screen

    def test_many_points_alone(self):
        self.assertEqual(pages(points=5, figs=5), [[], ["f0.png", "f1.png", "f2.png", "f3.png"], ["f4.png"]])
        self.assertEqual(pages(points=5), [[]])

    def test_the_presenters_breaks(self):
        self.assertEqual(pages(points=2, figs=5, breaks=[1, 3]), [["f0.png"], ["f1.png", "f2.png"], ["f3.png", "f4.png"]])
        self.assertEqual(pages(points=2, figs=3, breaks=[0]), [[], ["f0.png", "f1.png", "f2.png"]])
        self.assertEqual(pages(points=2, figs=3, breaks=[]), [["f0.png", "f1.png", "f2.png"]])
        self.assertEqual(pages(points=2, figs=2, breaks=[1, 5, 1]), [["f0.png"], ["f1.png"]])   # beyond the figures: none


if __name__ == "__main__":
    unittest.main()
