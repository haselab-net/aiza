"""「同じ件にまとめる」 (GET /digest/merge-cands, POST /digest/merge, 2026-12-04):
a digest session's item merged into another item of the same box. The box
ranks the candidates (by the items' keywords, which stay in the box); only
ids, titles, times, statuses and the "same" mark pass here. Only a session of
the digest; the box checks both items are its own.

    python3 -m unittest discover -s ext/digest/tests -v
"""
from digest_helpers import WithDigest

SID, OTHER = "a1b2c3d4e5f6", "0f0f0f0f0f0f"


class DigestMergeTest(WithDigest):
    def setUp(self):
        super().setUp()
        B = self.B = __import__("test_shared_search").B
        self.saved = (self.D.has_digest, self.D.digest_counts, self.D._box_request, B.load_meta, B.MAILBOX)
        self.asked = []
        self.answer = (200, {"items": [{"id": "mail:t9", "title": "見学のご案内", "from": "佐藤", "time": "2026-12-01T09:00",
                                        "status": "未決", "same": True, "kw": ["秘密"]},
                                       {"id": "mail:t8", "title": "別の件", "time": "2026-11-01T09:00", "status": "未読"}]})
        self.metas = {SID: {"id": SID, "group": "digest", "preset": "mail-tui", "claude_session_id": "c-1"},
                      OTHER: {"id": OTHER, "preset": "claude-tui"}}
        self.items = {"misc:noaction": {"session": SID}, "mail:t1": {"session": SID, "claude": "c-1"}}
        self.D.has_digest = lambda: True
        self.D.digest_counts = lambda: {"unread": 0, "undecided": 0, "fired": 0, "items": self.items}

        def ask(path, payload=None):
            self.asked.append((path, payload))
            return self.answer
        self.D._box_request = ask
        B.load_meta = lambda sid: self.metas.get(sid)
        B.MAILBOX = {"container_name": "mailbox-u", "dir": None}

    def tearDown(self):
        B = self.B
        self.D.has_digest, self.D.digest_counts, self.D._box_request, B.load_meta, B.MAILBOX = self.saved
        super().tearDown()

    def test_candidates_of_the_sessions_item_without_names_or_keywords(self):
        code, out = self.D.route_merge_cands(None, (), {"session": [SID]}, None)
        self.assertEqual(code, 200)
        self.assertEqual(self.asked, [("/merge-cands?id=mail%3At1", None)])          # its item, not the summary item
        self.assertEqual(out["items"][0], {"id": "mail:t9", "title": "見学のご案内", "time": "2026-12-01T09:00", "status": "未決", "same": True})
        self.assertFalse(out["items"][1]["same"])
        self.assertNotIn("佐藤", str(out))
        self.assertNotIn("秘密", str(out))

    def test_merge_asks_the_box_with_the_sessions_item(self):
        self.answer = (200, {"ok": True, "wake": True})
        self.assertEqual(self.D.route_merge(None, (), {}, {"session": SID, "to": "mail:t9"}), (200, {"ok": True}))
        self.assertEqual(self.asked, [("/merge", {"from": "mail:t1", "to": "mail:t9"})])

    def test_the_box_refusing(self):
        self.answer = (400, None)
        self.assertEqual(self.D.route_merge(None, (), {}, {"session": SID, "to": "mail:t1"})[0], 400)
        self.answer = (500, None)
        self.assertEqual(self.D.route_merge(None, (), {}, {"session": SID, "to": "mail:t9"})[0], 502)

    def test_only_a_session_of_the_digest(self):
        self.assertEqual(self.D.route_merge_cands(None, (), {"session": [OTHER]}, None)[0], 404)
        self.assertEqual(self.D.route_merge(None, (), {}, {"session": OTHER, "to": "mail:t9"})[0], 404)
        self.assertEqual(self.D.route_merge_cands(None, (), {"session": ["../x"]}, None)[0], 400)
        for body in (None, {}, {"session": SID}, {"session": SID, "to": ""}, {"session": SID, "to": 3}):
            self.assertEqual(self.D.route_merge(None, (), {}, body)[0], 400, body)
        self.assertEqual(self.asked, [])

    def test_no_digest_here(self):
        self.D.has_digest = lambda: False
        self.assertEqual(self.D.route_merge_cands(None, (), {"session": [SID]}, None)[0], 404)
