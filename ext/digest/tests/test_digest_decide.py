"""「既決にしてアーカイブ」 (POST /digest/decide, 2026-12-02): a digest session's
items become 既決 at the box's server (POST /status, as the digest's page does
it) and, once the page has archived the session, the box hears it is gone
(POST /session-deleted). Only a session of the digest; only its own items.

    python3 -m unittest discover -s ext/digest/tests -v
"""
from digest_helpers import WithDigest

SID, OTHER = "a1b2c3d4e5f6", "0f0f0f0f0f0f"


class DigestDecideTest(WithDigest):
    def setUp(self):
        super().setUp()
        B = self.B = __import__("test_shared_search").B
        self.saved = (self.D.has_digest, self.D.digest_counts, self.D.box_post, B.load_meta, B.MAILBOX)
        self.posts = []
        self.code = 200
        self.metas = {SID: {"id": SID, "group": "digest", "preset": "mail-tui", "claude_session_id": "c-1"},
                      OTHER: {"id": OTHER, "preset": "claude-tui"}}
        self.items = {"mail:t1": {"session": SID, "claude": "c-1"}, "mail:t2": {"session": "x", "claude": "c-1"},
                      "mail:t3": {"session": OTHER, "claude": ""}}
        self.D.has_digest = lambda: True
        self.D.digest_counts = lambda: {"unread": 0, "undecided": 0, "fired": 0, "items": self.items}

        def post(path, payload):
            self.posts.append((path, payload))
            return self.code
        self.D.box_post = post
        B.load_meta = lambda sid: self.metas.get(sid)
        B.MAILBOX = {"container_name": "mailbox-u", "dir": None}

    def tearDown(self):
        B = self.B
        self.D.has_digest, self.D.digest_counts, self.D.box_post, B.load_meta, B.MAILBOX = self.saved
        super().tearDown()

    def decide(self, body):
        return self.D.route_decide(None, (), {}, body)

    def test_decide_makes_the_sessions_items_decided(self):
        code, out = self.decide({"session": SID, "step": "decide"})
        self.assertEqual((code, out), (200, {"items": 2}))   # by its id, and by its conversation
        self.assertEqual(self.posts, [("/status", {"id": "mail:t1", "status": "既決"}),
                                      ("/status", {"id": "mail:t2", "status": "既決"})])

    def test_archived_tells_the_box_the_session_is_gone(self):
        self.assertEqual(self.decide({"session": SID, "step": "archived"})[0], 200)
        self.assertEqual([p for p, _ in self.posts], ["/session-deleted", "/session-deleted"])
        self.assertEqual(self.posts[0][1], {"id": "mail:t1", "archived": True})

    def test_only_a_session_of_the_digest(self):
        self.assertEqual(self.decide({"session": OTHER, "step": "decide"})[0], 404)
        self.assertEqual(self.decide({"session": "ffffffffffff", "step": "decide"})[0], 404)
        self.assertEqual(self.posts, [])

    def test_bad_requests(self):
        for body in (None, {}, {"session": SID}, {"session": SID, "step": "delete"}, {"session": "../x", "step": "decide"}):
            self.assertEqual(self.decide(body)[0], 400, body)
        self.assertEqual(self.posts, [])

    def test_a_session_with_no_item(self):
        self.items = {}
        self.assertEqual(self.decide({"session": SID, "step": "decide"})[0], 404)

    def test_the_box_refusing_is_said(self):
        self.code = 404
        code, out = self.decide({"session": SID, "step": "decide"})
        self.assertEqual((code, out["failed"]), (502, 2))

    def test_no_box_answer(self):
        self.D.digest_counts = lambda: None
        self.assertEqual(self.decide({"session": SID, "step": "decide"})[0], 502)

    def test_no_digest_here(self):
        self.D.has_digest = lambda: False
        self.assertEqual(self.decide({"session": SID, "step": "decide"})[0], 404)
