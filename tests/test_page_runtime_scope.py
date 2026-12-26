"""⚙ 段3 範囲 (C・D) in Chromium with a synthetic runtime-controls backend (the design notes 段3):
the folders and the rules read back, only AI座's own additions removable, the managed deny shown, a widening
change confirmed as dangerous and sent with confirm, a narrowing one without; three languages, 390 and 1280."""
import unittest

import test_page_runtime_controls as R
from page_run import posted

SCOPE = {"mine": {"dirs": ["/work/extra"], "allow": ["Bash(ls)"], "ask": [], "deny": ["Bash(rm:*)"]},
         "in_force": {"dirs": ["/work/extra"], "allow": ["Bash(ls)"], "ask": [], "deny": []},
         "managed_deny": ["Read(~/.ssh/**)"]}
STATE = dict(R.STATE, can_scope=True, scope=SCOPE)
WORDS = {"ja": ("範囲", "広がります"), "en": ("Scope", "widens"), "zh-CN": ("范围", "扩大")}


@unittest.skipUnless(R.CHROME, "headless Chrome is needed")
class RuntimeScopePageTest(R.RuntimeControlsPageTest):
    def test_scope_section_languages_and_layout(self):
        for lang, (heading, widen) in WORDS.items():
            for width in (390, 1280):
                with self.subTest(lang=lang, width=width):
                    out = self.page([
                        self.own(), R.OPEN,
                        ("const box = runtimePanel().querySelector('.box').getBoundingClientRect();"
                         "const add = runtimePanel().querySelector('.runtime-scope-add').getBoundingClientRect();"
                         "out.layout = [box.left, box.right, add.left, add.right, innerWidth];"
                         "out.text = runtimePanel().textContent;"
                         "out.removable = [...runtimePanel().querySelectorAll('.runtime-scope-remove')]"
                         ".map(b => b.parentElement.querySelector('code').textContent);"
                         "out.off = [...runtimePanel().querySelectorAll('.runtime-scope-off')]"
                         ".map(x => x.parentElement.querySelector('code').textContent);"
                         "const input = runtimePanel().querySelector('[data-picker=\"runtime.scope_dir_placeholder\"]');"
                         "input.value = '/work/more'; input.nextElementSibling.click()", 0, R.CONFIRM),
                        ("out.warning = confirmRuntime().querySelector('.pop-text').textContent;"
                         "out.danger = !!confirmRuntime().querySelector('.pop-danger');"
                         "confirmRuntime().querySelector('.pop-cancel').click()", 100),
                    ], width=width, lang=lang, state=STATE)
                    self.assertIn(heading, out["text"])
                    self.assertNotIn("Read(~/.ssh/**)", out["text"])        # the managed deny: its count only
                    # only AI座's own words are listed, each removable; one not in force says so
                    self.assertEqual(sorted(out["removable"]), ["/work/extra", "Bash(ls)", "Bash(rm:*)"])
                    self.assertEqual(out["off"], ["Bash(rm:*)"])
                    self.assertIn(widen, out["warning"])
                    self.assertTrue(out["danger"])
                    left, right, add_left, add_right, viewport = out["layout"]
                    self.assertGreaterEqual(left, 0)
                    self.assertLessEqual(right, viewport)
                    self.assertGreaterEqual(add_left, left)
                    self.assertLessEqual(add_right, right)
                    self.assertEqual(posted(out, "POST " + R.PATH), [])

    def test_widening_sends_confirm_and_narrowing_does_not(self):
        states = [STATE, dict(STATE, view_id="next-view"), dict(STATE, view_id="third-view")]
        out = self.page([
            self.own(), R.OPEN,
            ("const input = runtimePanel().querySelector('[data-picker=\"runtime.scope_rule_placeholder\"]');"
             "runtimePanel().querySelector('select[data-picker=\"runtime.scope_list\"]').value = 'allow';"
             "input.value = 'Bash(npm test:*)'; input.nextElementSibling.click()", 0, R.CONFIRM),
            ("acceptRuntime()", 0, "!confirmRuntime() && runtimePanel()?.querySelector('.runtime-scope-remove')"),
            ("", 800, "runtimePanel()?.querySelector('.runtime-scope-remove') && "
                      "!runtimePanel().querySelector('[role=status]')"),
            ("[...runtimePanel().querySelectorAll('.runtime-scope-remove')].find(b => "
             "b.parentElement.textContent.includes('Bash(ls)')).click()", 0, R.CONFIRM),
            ("out.narrow = !!confirmRuntime().querySelector('.pop-danger'); acceptRuntime()", 0,
             "!confirmRuntime() && runtimePanel()?.querySelector('.runtime-scope-remove')"),
        ], state=STATE, routes={
            f"GET {R.PATH}": [{"body": s} for s in states],
            f"POST {R.PATH}": [{"body": {"ok": True}}] * 2,
        })
        self.assertFalse(out["narrow"])
        self.assertEqual(posted(out, "POST " + R.PATH), [
            {"view_id": "first-view", "action": "rule_add", "value": {"list": "allow", "rule": "Bash(npm test:*)"},
             "confirm": True},
            {"view_id": "next-view", "action": "rule_remove", "value": {"list": "allow", "rule": "Bash(ls)"}},
        ])

    def test_without_can_scope_it_says_where_it_works(self):
        out = self.page([self.own(), R.OPEN, ("out.text = runtimePanel().textContent", 0)])
        self.assertIn("新しく起動した会話から", out["text"])


# The inherited tests run in their own file
for name in [n for n in dir(R.RuntimeControlsPageTest) if n.startswith("test_")]:
    setattr(RuntimeScopePageTest, name, None)

if __name__ == "__main__":
    unittest.main()
