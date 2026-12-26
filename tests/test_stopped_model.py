"""Synthetic history-cache tests; do not import the backend or read session data."""
import ast
import getpass
import re
import threading
import types
import unittest
from pathlib import Path

TREE = ast.parse((Path(__file__).resolve().parents[1] / "bin/aiza-backend").read_text())
NAMES = {"_last_model_key", "_remember_display_model", "_stopped_model_display"}

class StoppedModelTest(unittest.TestCase):
    def setUp(self):
        self.meta = dict(created_ts=1, tmux_location="root", launch="codex")
        self.window = dict(generation="g1")
        self.ns = dict(getpass=getpass, _REQ=types.SimpleNamespace(unlock_key="browser1"),
                       _unlock_window_snapshot=lambda loc: self.window,
                       _chat_state=lambda sid: {"gen": 1}, chat_is=lambda sid: True,
                       chat_mail=lambda sid: None, spawn_kind_of=lambda sid: "devbox",
                       load_meta=lambda sid: self.meta, CC_MODEL_RE=re.compile(r"[a-zA-Z0-9.-]+"),
                       _last_display_models={}, _last_display_models_lock=threading.Lock())
        exec(compile(ast.Module(body=[n for n in TREE.body if isinstance(n, ast.FunctionDef)
                                     and n.name in NAMES], type_ignores=[]), "<synthetic>", "exec"), self.ns)

    def remember(self, model="gpt-5.4"):
        key = self.ns["_last_model_key"]("s", self.meta)
        self.ns["_remember_display_model"]("s", self.meta, {"model": model}, key)
        self.meta["stopped"] = True

    def read(self):
        return self.ns["_stopped_model_display"]("s", self.meta)

    def test_root_host_devbox(self):
        for loc in ("root", "host", "container"):
            self.setUp()
            self.meta["tmux_location"] = loc
            self.remember()
            self.assertEqual(self.read()["model"], "gpt-5.4")
            self.assertEqual(self.read()["models"], [])
            self.assertTrue(self.read()["model_last_confirmed"])

    def test_generation_browser_launch_and_sharing(self):
        for change in ("generation", "browser", "launch", "read_only", "share_mode", "owner", "expired"):
            self.setUp()
            self.remember()
            if change == "generation":
                self.window = dict(generation="g2")
            elif change == "browser":
                self.ns["_REQ"].unlock_key = "browser2"
            elif change == "launch":
                self.meta["created_ts"] = 2
            elif change == "expired":
                self.window = None
            else:
                self.meta[change] = "other"
            self.assertIsNone(self.read()["model"], change)

    def test_unknown_and_default(self):
        for model in (None, "default", "bad\nmodel"):
            self.setUp()
            self.remember(model)
            self.assertTrue(self.read()["model_unknown"])

    def test_read_does_not_recover_prior_generation(self):
        self.remember()
        self.window = dict(generation="g2")
        self.assertIsNone(self.read()["model"])
        self.assertEqual(len(self.ns["_last_display_models"]), 1)

if __name__ == "__main__":
    unittest.main()
