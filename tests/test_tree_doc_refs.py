"""Synthetic work-tree reference and viewer checks, without live documents."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from site_ext import needs_site
from test_tree_store import load

ROOT = Path(__file__).resolve().parent.parent
REF = {"provider": "tooldoc", "id": "demo#setup"}


class References(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = load(d.name)
        self.s.in_lab = lambda u: True
        self.s.lab_names = lambda: set()
        self.s.notify_members = lambda *args: None
        self.n = self.s.handle("alice", dict(op="add", title="Test", visibility="lab"))["node"]["id"]

    def change(self, refs, before=None, actor="alice"):
        return self.s.handle(actor, dict(op="update", id=self.n, doc_refs=refs, previous_refs=before or []))

    def test_legacy(self):
        for action in ("list", "create", "edit", "convert", "remove", "download"):
            with self.assertRaises(ValueError):
                self.s.handle(self.s.GATEWAY_USER, dict(op="library", action=action, actor="alice"))
        for op in ("add", "update"):
            with self.assertRaises(ValueError):
                self.s.handle("alice", dict(op=op, id=self.n, title="x", library_kind="procedure"))
        nodes = self.s.load()
        nodes[self.n].update(library_kind="memory", desc={"by":"alice", "text":"old"})
        self.s.save(nodes)
        self.change([REF])
        n = self.s.load()[self.n]
        self.assertEqual((n["library_kind"], n["desc"]["text"]), ("memory", "old"))

    def test_permissions_and_conflict(self):
        self.change([REF])
        self.assertEqual(self.s.load()[self.n]["doc_refs"], [REF])
        with self.assertRaises(PermissionError):
            self.change([], [REF], "bob")
        with self.assertRaises(ValueError):
            self.change([])
        self.change([], [REF])
        self.assertEqual(self.s.load()[self.n]["doc_refs"], [])
        self.s.handle("alice", dict(op="update", id=self.n, visibility="self"))
        with self.assertRaises(LookupError):
            self.change([REF], actor="bob")

    def test_validation(self):
        bad = [None, 1, "-a#b", "a#-b", "a#", "a/b#b", "a#b#", "a#b\n", "a#%23", "a#..", "a#"+"x"*81]
        for value in [None, {}, [None], [REF, REF], [dict(REF, provider="x")], [dict(REF, text="y")],
                      [dict(REF, id="a#b"+str(i)) for i in range(13)]] + [[dict(REF, id=x)] for x in bad]:
            with self.assertRaises(ValueError):
                self.change(value)


@needs_site
class Viewer(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("test_ref_site", ROOT/"ext/site/backend.py")
        self.b = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.b)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.b.SECTION_ROOTS = {k: d.name for k in ("tooldoc","labdoc")}
        self.file = self.root/"demo.md"
        self.file.write_text("# Demo\n## Step {#setup}\nExample\n## More {#other}\nExcluded\n")

    def get(self, **kwargs):
        return self.b.route_section(None, (), {k:[v] for k,v in dict(REF, **kwargs).items()}, None)

    def test_section(self):
        if os.geteuid() == 0:
            self.assertEqual(self.get()[0],403)
            return
        for provider in self.b.SECTION_ROOTS:
            code, data = self.get(provider=provider)
            self.assertEqual(code, 200)
            self.assertIn("Example", data["text"])
            self.assertNotIn("Excluded", data["text"])
        self.assertEqual(self.get(id="demo#missing")[0],404)

    def test_invalid(self):
        for kwargs in [dict(id="a%23b"), dict(id="-a#b"), dict(provider="doc"), dict(cmd="log")]:
            self.assertEqual(self.get(**kwargs)[0],400)
        with patch.object(self.b.os,"access",return_value=False):
            self.assertIn(self.get()[0],(403,404))

    def test_reject_links(self):
        self.file.rename(self.root/"other")
        self.file.symlink_to(self.root/"other")
        self.assertIn(self.get()[0],(403,404))
        self.file.unlink()
        os.link(self.root/"other",self.file)
        self.assertIn(self.get()[0],(403,404))
