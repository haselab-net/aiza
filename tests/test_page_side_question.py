"""Side-question completion and submission through the ordinary composer."""
import unittest

from page_harness import T0
from page_run import posted
from test_page_flow import CHROME
import test_page_share as page


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class SideQuestionTest(unittest.TestCase):
    def test_side_question(self):
        for preset, width, name, extra in [
            ("codex-chat", 390, "side", {}),
            ("codex-tui", 1280, "side", {}),
            ("root-shell", 390, "side", dict(launch="codex", chat=True, tmux_location="root", owner="u")),
            ("claude-chat", 1280, "btw", {}),
        ]:
            with self.subTest(preset=preset):
                sid = "aaaaaaaaaa00"
                path = f"/sessions/{sid}"
                session = dict(id=sid, preset=preset, label="Trial", alive=True,
                               created_ts=T0, tmux_location="container")
                session.update(extra)
                settings = {"gets": {"/sessions": {"sessions": [session]},
                                     path + "/slash": {"commands": [{"name": "btw"}]}},
                            "faults": {"POST " + path + "/messages": [{"body": {"ok": True, "btw": {
                                "id": "answer", "q": "why?", "a": "separate", "state": "done"}}}]}}
                steps = [
                    (f"location.hash = '#{sid}'", 900),
                    ("window.typeSide = v => {const el=document.getElementById('text'); el.value=v;"
                     "el.setSelectionRange(v.length,v.length); el.dispatchEvent(new Event('input'));};"
                     "window.picks = () => [...document.querySelectorAll('#slash-pick .slash-name')].map(n=>n.textContent);"
                     "typeSide('/')", 500),
                    ("out.all=picks();typeSide(' /" + name[:2] + "')", 100),
                    ("out.filtered=picks();document.querySelector('#slash-pick button')?.click()", 100),
                    ("out.chosen=document.getElementById('text').value;"
                     "typeSide(out.chosen+'why?');document.getElementById('run-btn').click()", 600),
                    ("out.answer=document.querySelector('.btw-a')?.textContent", 100),
                ]
                out = page.run_case(settings, steps, width=width, height=850)
                self.assertNotIn("thrown", out)
                self.assertEqual(out["errors"], [])
                self.assertEqual(out["all"].count("/btw"), 1)
                self.assertEqual("/side" in out["all"], name == "side")
                self.assertEqual(out["filtered"][0], "/" + name)
                self.assertEqual(out["chosen"], " /" + name + " ")
                self.assertEqual([x["text"] for x in posted(out, "POST " + path + "/messages")], ["/btw why?"])
                self.assertEqual(out.get("answer"), "separate")
