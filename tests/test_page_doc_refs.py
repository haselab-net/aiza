"""Exercise branch completion and document references on the work page."""
import unittest
import test_page_tree as tree


@unittest.skipUnless(tree.CHROME, "headless Chrome required")
class BranchReferencesTest(unittest.TestCase):
    def test_open_from_work_tree(self):
        result = tree.PageTreeTest.run_case([
            ("""out.old = document.body.innerText.includes('共有の覚え・手順');
            const node = treeData.nodes.find(n => n.owner === treeData.user && n.state !== "done");
            out.node = !!node;
            treeDoneNotice(node, () => {out.undo=true;});
            const buttons = document.querySelectorAll('.undo-toast button');
            [...buttons].find(b => b.textContent === '手順にする？').click();
            out.dialog = document.body.innerText.includes("tooldoc note");
            [...buttons].find(b => b.textContent === '取り消す').click();""", 600),
        ])
        self.assertEqual(result.get("errors"), [])
        self.assertFalse(result["old"])
        self.assertTrue(result["dialog"] and result["undo"])
