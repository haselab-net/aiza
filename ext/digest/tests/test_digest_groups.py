"""Session groups (the deployment notes): the mailbox digest page's Email
sessions carry group "digest" -- recorded from POST /sessions, or inferred
for older ones -- and GET /sessions returns it. Without the extension the
same sessions are ordinary ones (tests/test_ext_contract.py).

    python3 -m unittest discover -s ext/digest/tests -v
"""
import json
import tempfile
from pathlib import Path

from digest_helpers import B, WithDigest


class SessionGroupTest(WithDigest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        stubs = {
            "session_roots": lambda: [self.root],
            "_unlockd_call": lambda verb, **fields: {"ok": True, "unlocked": True, "tier": "root"},
            "list_tmux_sessions": lambda: [],
            "list_host_tmux_sessions": lambda: [],
            "list_root_tmux_sessions": lambda: [],
            "ensure_watcher": lambda sid: None,
            "_load_links": lambda: {},
            "expire_links": lambda: None,
            "MAIL_PRESETS": {"mail-tui"},
        }
        self.saved = {name: getattr(B, name) for name in stubs}
        for name, value in stubs.items():
            setattr(B, name, value)

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(B, name, value)
        self.tmp.cleanup()
        super().tearDown()

    def make(self, sid, **meta):
        (self.root / sid).mkdir()
        m = {"id": sid, "label": sid, "preset": "mail-tui", "tmux_location": "host", "stopped": True, **meta}
        (self.root / sid / "meta.json").write_text(json.dumps(m))

    def test_inferred_and_recorded(self):
        self.assertEqual(B.session_group({"group": "digest"}), "digest")
        self.assertIsNone(B.session_group({"group": "other"}))
        old = {"preset": "mail-tui", "label": "digest: 会議の件", "cwd": "/home/u/mailbox/digest"}
        self.assertEqual(B.session_group(old), "digest")
        self.assertIsNone(B.session_group({**old, "label": "会議の件"}))
        self.assertIsNone(B.session_group({**old, "cwd": "/home/u/mailbox"}))
        self.assertIsNone(B.session_group({**old, "preset": "claude-tui"}))

    def test_list_returns_group(self):
        self.make("cccc00000001", label="digest: a", cwd="/m/digest")
        self.make("cccc00000002", label="mail", cwd="/m")
        self.make("cccc00000003", label="x", cwd="/m", group="digest")
        rows = {s["id"]: s.get("group") for s in B.list_sessions()}
        self.assertEqual(rows, {"cccc00000001": "digest", "cccc00000002": None, "cccc00000003": "digest"})

    def test_the_mark_is_recorded_only(self):
        # 📥 (2026-12-01): the group carries the core's mark; a session gets it (origin) from
        # the group recorded at its creation, never from one inferred from its title
        self.assertEqual(B._EXT["groups"]["digest"]["mark"], {"icon": "📥", "name": "新着", "hide_title": True,
                                                              "title_prefix": "digest: "})
        saved = B.STATE_DIR
        self.addCleanup(lambda: setattr(B, "STATE_DIR", saved))
        B.STATE_DIR = self.root / "state"
        self.make("cccc00000001", label="digest: a", cwd="/m/digest")
        self.make("cccc00000003", label="x", cwd="/m", group="digest")
        rows = {s["id"]: (s.get("origin"), s.get("origin_icon")) for s in B.list_sessions()}
        self.assertEqual(rows, {"cccc00000001": (None, None), "cccc00000003": ("digest", "📥")})

    def test_the_prefix_is_not_shown(self):
        # 2026-12-02 (the user): an older session keeps
        # "digest: " in its meta.json (its group is inferred from it), the list shows the rest
        saved = B.STATE_DIR
        self.addCleanup(lambda: setattr(B, "STATE_DIR", saved))
        B.STATE_DIR = self.root / "state"
        self.make("cccc00000001", label="digest: a", cwd="/m/digest")
        self.make("cccc00000003", label="digest: b", cwd="/m", group="digest")
        self.make("cccc00000004", label="c", cwd="/m", group="digest")
        self.make("cccc00000005", label="digest: d", cwd="/m")          # not the digest's: as it is
        self.make("cccc00000006", label="digest: ", cwd="/m/digest")    # nothing after it: as it is
        rows = {s["id"]: (s.get("label"), s.get("group")) for s in B.list_sessions()}
        self.assertEqual(rows, {"cccc00000001": ("a", "digest"), "cccc00000003": ("b", "digest"),
                                "cccc00000004": ("c", "digest"), "cccc00000005": ("digest: d", None),
                                "cccc00000006": ("digest: ", "digest")})
        self.assertEqual(json.loads((self.root / "cccc00000001" / "meta.json").read_text())["label"], "digest: a")
        self.assertEqual(B._label_of("cccc00000003"), "b")

    def test_group_accepted_by_create(self):
        # The name create_session(group=...) takes; an unknown one is refused
        # before anything is made (tests/test_session_groups.py).
        with self.assertRaises(ValueError):
            B.create_session("claude-tui", "x", group="nope")
        self.assertIn("digest", B._EXT["groups"])

    def test_counts_route_is_the_owners(self):
        h = B.ext_route("GET", ("tasks", "digest"))
        self.assertIsNotNone(h)
        saved = B.MAILBOX
        B.MAILBOX = None
        try:
            self.assertEqual(h(None, ("tasks", "digest"), {}, None), (200, {"digest": None, "mailbox": False, "running": False, "inbox": "", "box": False, "watches": {}}))
        finally:
            B.MAILBOX = saved

    def test_config_lists_the_page_files(self):
        conf = {e["name"]: e for e in B.ext_config()}
        self.assertEqual(conf["digest"]["js"], ["digest-setup.js", "digest.js"])
        self.assertEqual(conf["digest"]["css"], ["digest.css"])


if __name__ == "__main__":
    import unittest
    unittest.main()
