"""新着の状態を AI座 に揃える(2026-12-04, the user):
- whether an item's session is put away: AI-za's meta is the truth. Where the box's view differs,
  the box is told (/session-deleted, /session-restored); the to-do list shows the items whose
  session is not put away (by the meta).
- the one way to wake a digest session: POST /digest/continue from the page (the passkey as for any
  session started from the page) goes the way the box's continue and a watch go.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import threading
import time

from digest_helpers import WithDigest

SID, ARCH, GONE, OTHER = "a1b2c3d4e5f6", "a1b2c3d4e5f7", "a1b2c3d4e5f8", "0f0f0f0f0f0f"


class DigestStatesTest(WithDigest):
    def setUp(self):
        super().setUp()
        B = self.B = __import__("test_shared_search").B
        self.saved = (self.D.has_digest, self.D.box_post, B.load_meta, B.MAILBOX, self.D.wake_digest_session,
                      B.require_unlock_if_outside_sandbox, B.session_unlock_location)
        self.metas = {SID: {"id": SID, "group": "digest", "preset": "mail-tui", "claude_session_id": "c-1"},
                      ARCH: {"id": ARCH, "group": "digest", "preset": "mail-tui", "archived": True},
                      OTHER: {"id": OTHER, "preset": "claude-tui"}}
        B.load_meta = lambda sid: self.metas.get(sid)
        B.MAILBOX = {"container_name": "mailbox-u", "dir": None}
        self.D.has_digest = lambda: True
        self.posts = []
        self.done = threading.Event()

        def post(path, payload):
            self.posts.append((path, payload))
            self.done.set()
            return 200
        self.D.box_post = post

    def tearDown(self):
        B = self.B
        (self.D.has_digest, self.D.box_post, B.load_meta, B.MAILBOX, self.D.wake_digest_session,
         B.require_unlock_if_outside_sandbox, B.session_unlock_location) = self.saved
        super().tearDown()

    def test_the_meta_is_the_truth_and_the_box_is_told(self):
        items = {"mail:t1": {"session": SID, "archived": True},     # restored in AI-za
                 "mail:t2": {"session": ARCH, "archived": False},   # archived in AI-za
                 "mail:t3": {"session": GONE, "archived": False},   # gone: put away
                 "mail:t4": {"session": SID, "archived": False}}    # the same: nothing
        self.D._sync_archived(items)
        for _ in range(50):
            if len(self.posts) >= 3:
                break
            time.sleep(0.05)
        key = lambda x: (x[0], x[1]["id"])
        self.assertEqual(sorted(self.posts, key=key), sorted([
            ("/session-restored", {"id": "mail:t1", "session": SID}),
            ("/session-deleted", {"id": "mail:t2", "session": ARCH}),
            ("/session-deleted", {"id": "mail:t3", "session": GONE})], key=key))

    def test_the_to_do_list_shows_what_is_not_put_away_by_the_meta(self):
        c = {"unread": 1, "items": {"mail:t1": {"title": "a", "session": SID, "archived": True},
                                    "mail:t2": {"title": "b", "session": ARCH, "archived": False}}}
        out = self.D.counts_for_page(c)
        self.assertEqual(list(out["items"]), ["mail:t1"])
        self.assertNotIn("archived", out["items"]["mail:t1"])

    def test_continue_from_the_page_is_the_one_way_with_the_passkey(self):
        got = []
        self.D.wake_digest_session = lambda sid, msg, meta=None, by="page": got.append((sid, msg, by)) or (201, {"id": sid, "continued": "resumed"})
        B = self.B
        B.session_unlock_location = lambda meta: "host"
        asked = []

        def need(loc):
            asked.append(loc)
            raise B.UnlockRequired("unlock the host", "host")
        B.require_unlock_if_outside_sandbox = need
        with self.assertRaises(B.UnlockRequired):           # the core turns it into 403 unlock_required
            self.D.route_continue(None, (), {}, {"session": SID, "message": "続き"})
        self.assertEqual((asked, got), (["host"], []))
        B.require_unlock_if_outside_sandbox = lambda loc: None
        self.assertEqual(self.D.route_continue(None, (), {}, {"session": SID, "message": "続き"})[0], 201)
        self.assertEqual(got, [(SID, "続き", "page")])
        self.assertEqual(self.D.route_continue(None, (), {}, {"session": OTHER})[0], 404)     # not the digest's
        self.assertEqual(self.D.route_continue(None, (), {}, {"session": "../x"})[0], 400)
