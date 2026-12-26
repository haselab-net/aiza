"""Tool history must stay readable and tappable in a scrolling chat."""
import unittest

from test_page_chat import CHROME, F, FIRST, ev


@unittest.skipUnless(CHROME, "needs Chromium")
class ToolHistory(unittest.TestCase):
    def test_long_chat_tool_summary(self):
        events = [ev(i, "agent_output", text="説明文 " * 60) for i in range(1, 30)]
        events += [ev(i, "tool", text="exec " + str(i) + ("x" * 180 if i == 30 else "")) for i in range(30, 38)]
        events += [ev(38, "agent_output", text="続き"), ev(39, "tool", text="exec 39")]
        measure = """
        const group = document.querySelector("#messages .toolgroup");
        const summary = group.querySelector("summary");
        const single = document.querySelector("#messages > .toolline");
        const rect = e => e.getBoundingClientRect();
        summary.scrollIntoView({block:"center", behavior:"instant"});
        const r = rect(summary);
        const hit = document.elementFromPoint(r.x+r.width/2, r.y+r.height/2);
        out.visible = [rect(group).height, r.height, rect(single).height];
        out.hit = summary.contains(hit);
        hit.click();
        out.expanded = group.open;
        const rows = group.querySelectorAll(".tg-body .toolline");
        out.count = rows.length;
        out.wrap = rect(rows[0]).height > rect(rows[1]).height && rows[0].scrollWidth <= rows[0].clientWidth + 1;
        out.clipped = rect(rows[rows.length-1]).bottom - rect(group).bottom;
        summary.click();
        out.closed = !group.open;
        """
        out = F.PageFailureTest.run_case(
            {FIRST: [{"body": {"events": events, "has_more": False}}]}, [(measure, 200)])
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        group, summary, single = out["visible"]
        self.assertGreaterEqual(group, summary)
        self.assertGreaterEqual(single, 14)
        self.assertTrue(out["hit"] and out["expanded"] and out["closed"])
        self.assertEqual(out["count"], 8)
        self.assertTrue(out["wrap"])
        self.assertLessEqual(out["clipped"], 1)
