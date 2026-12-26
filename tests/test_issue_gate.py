"""The AI's drafts and candidates for 論点 and the passkey window (the deployment notes, the deployment notes):
what was made from root's or the host's chats is not read, published or answered by a browser without their
window, through the real HTTP entrance -- the user's browser with the window open, closed and lower, a devbox
browser, someone else.

    python3 -m unittest discover -s tests -v
"""
import json
import time
import unittest
from unittest.mock import patch

import test_voice_gate as vg
from test_issues import J
from test_voice_gate import B, BOX, HOST, MAIL, OWN, ROOT, SHARED

ISSUE, GONE = "n0000000000i1", "bbbbbbbbbbb1"


def src(sid):
    return [{"kind": "session", "ref": f"{sid}#1"}]


class IssueGateTest(unittest.TestCase):
    unlockd, model, call, closed, assert_none_of = (
        getattr(vg.VoiceGateTest, k) for k in ("unlockd", "model", "call", "closed", "assert_none_of"))

    def setUp(self):
        vg.VoiceGateTest.setUp(self)
        d = B.STATE_DIR
        self.ai, self.host_ai, self.sent, self.refuse, self.ready = [], [], [], False, True

        def claude(system, text, schema, host=False):
            (self.host_ai if host else self.ai).append(text)
            return self.said
        for k, v in {"ISSUE_DRAFTS": d / "drafts.json", "ISSUE_CANDIDATES": d / "cands.json", "ISSUE_ASSIST": d / "assist.json",
                     "_issue_claude": claude,
                     "claude_auth_status_host": lambda: {"loggedIn": True} if self.ready else {"error": "x"}, "tree_call": self.tree, "send_push_notification": lambda *a, **k: None,
                     "tree_node_of_session": lambda sid, nodes=None: None}.items():
            p = patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def tree(self, req):
        if req["op"] == "issue":
            if self.refuse:
                raise ValueError("no")
            self.sent.append(req)
        return {"nodes": [], "node": {"id": ISSUE, "title": req.get("title")}}

    def texts(self, headers=OWN):
        status, out = self.call("GET", "/issue-drafts", headers)
        self.assertEqual(status, 200)
        return [d["text"] for d in out["drafts"].get(ISSUE, [])], out.get("locked")

    def titles(self, headers=OWN):
        status, out = self.call("GET", "/issue-candidates", headers)
        self.assertEqual(status, 200)
        return [c["title"] for c in out["candidates"]], out.get("locked")

    def drafts(self, *items):
        B._issue_write(B.ISSUE_DRAFTS, {ISSUE: [dict({"id": f"d{i}", "session": None, "ts": 1, "sources": []}, **x) for i, x in enumerate(items)]})

    def cands(self, *items):
        B._issue_write(B.ISSUE_CANDIDATES, {"criteria": 2, "items": [
            dict({"id": f"c{i}", "ts": 1, "why": "w", "state": "open"}, **x) for i, x in enumerate(items)]})

    def press(self, headers, path, **body):
        return self.call("POST", path, headers, body)

    def make_draft(self, *sids, cite=BOX):
        self.said = {"useful": True, "text": "意見", "sources": [{"session": cite, "seq": 1}]}
        n = {"id": ISSUE, "title": "論点", "kind": "issue", "issue": {}, "held": [{"owner": "me", "session": s} for s in sids]}
        self.assertTrue(B.issue_draft_for(n, [n], "me"))
        return B.issue_drafts()[ISSUE][-1]

    def to_the_devbox(self):
        """Nothing of root's, the host's or the Email box's chats went to the devbox's Claude; nor the devbox's to the host's."""
        self.assert_none_of((MAIL, ROOT, HOST), self.ai)
        self.assert_none_of((MAIL, BOX), self.host_ai)

    def make_cands(self, *sids, about=0):
        rows = [{"id": s, "label": vg.secret(s)[0], "task": {"state": "you", "ts": time.time(), "text": vg.secret(s)[1]}} for s in sids]
        self.said = {"judgments": [J(about, "候補", "w", 0.9)]}
        with patch.object(B, "list_sessions", lambda *a, **k: rows):
            self.assertEqual(B.issue_candidates_tick("me", {}), 1)
        return B.issue_candidates()["items"][-1]

    # ---- drafts

    def test_a_draft_is_kept_with_the_window_of_all_it_was_made_from(self):
        for sids, cite, tier in (((BOX,), BOX, None), ((HOST,), HOST, "host"), ((BOX, MAIL, HOST, ROOT), HOST, "root")):
            d = self.make_draft(*sids, cite=cite)                # the last names the host's only: root's was read too
            for sid in set(sids) - {MAIL}:
                self.assertIn(vg.secret(sid)[2], (self.ai if sid == BOX else self.host_ai)[-1])
            self.assertEqual((d["sources"], d["tier"]), (src(cite)[:1], tier))
        self.to_the_devbox()
        # the devbox's own is kept beside it, each replaced by the next of its kind
        for headers in self.closed():
            self.assertEqual(self.texts(headers), (["意見"], {ISSUE: {"n": 1, "tier": "root"}}))
        self.tier = "root"
        self.assertEqual(self.texts(), (["意見"] * 2, None))
        self.make_draft(BOX)
        self.assertEqual(self.texts(), (["意見"] * 2, None))

    def test_without_a_claude_on_the_host(self):
        """root's and the host's chats go to nobody: not to the devbox's Claude in its place."""
        self.ready = False
        self.assertEqual(self.make_draft(BOX, HOST, ROOT)["tier"], None)
        n = {"id": ISSUE, "title": "論点", "kind": "issue", "issue": {}, "held": [{"owner": "me", "session": ROOT}]}
        self.assertFalse(B.issue_draft_for(n, [n], "me"))
        self.assertEqual(self.make_cands(BOX, HOST, ROOT)["tier"], None)
        self.assertEqual(self.host_ai, [])
        self.to_the_devbox()
        seen = B._issue_state()["seen"]
        self.assertEqual([k.split(":")[1] for k in seen], [BOX])      # the others wait for one

    def test_drafts_by_window(self):
        self.drafts({"text": "box", "tier": None, "sources": src(BOX)}, {"text": "host", "tier": "host"}, {"text": "root", "tier": "root"},
                    {"text": "moved", "tier": None, "sources": src(ROOT)}, {"text": "odd", "tier": ["x"]},
                    {"text": "gone", "tier": None, "sources": src(GONE)},      # it was the devbox's when it was written
                    {"text": "mail", "tier": None, "session": MAIL})
        for headers in self.closed():
            self.assertEqual(self.texts(headers), (["box", "gone"], {ISSUE: {"n": 5, "tier": "root"}}))
        self.tier = "host"
        self.assertEqual(self.texts(), (["box", "host", "gone", "mail"], {ISSUE: {"n": 3, "tier": "root"}}))
        self.tier = "root"
        self.assertEqual(len(self.texts()[0]), 7)

    def test_old_drafts_by_the_chats_they_name(self):
        self.drafts({"text": "box", "sources": src(BOX)}, {"text": "host", "sources": src(BOX) + src(HOST)},
                    {"text": "root", "session": ROOT, "sources": src(BOX)}, {"text": "gone", "sources": src(GONE)},
                    {"text": "link", "session": BOX, "sources": [{"kind": "url", "ref": "https://example.org/"}]})
        for headers in self.closed():
            self.assertEqual(self.texts(headers), (["box", "link"], {ISSUE: {"n": 3, "tier": "root"}}))
        self.tier = "host"
        self.assertEqual(self.texts(), (["box", "host", "link"], {ISSUE: {"n": 2, "tier": "root"}}))

    def test_a_chats_own_draft(self):
        for sid, tier in ((BOX, None), (HOST, "host"), (ROOT, "root"), (MAIL, "host")):
            B.issue_draft_add(ISSUE, sid, [{"kind": "session", "ref": sid}], sid)
            self.assertEqual(B.issue_drafts()[ISSUE][-1]["tier"], tier)
        B.issue_draft_add(ISSUE, "x", src(HOST) + src(GONE), BOX)          # a devbox chat that names the host's
        self.assertEqual(B.issue_drafts()[ISSUE][-1]["tier"], "host")

    def test_a_draft_not_read_is_not_published(self):
        self.drafts({"text": "root", "tier": "root"}, {"text": "host", "tier": "host"}, {"text": "box", "tier": None})
        for headers in self.closed():
            for did, tier in (("d0", "root"), ("d1", "host")):
                for action in ("publish", "discard"):
                    status, out = self.press(headers, "/issue-drafts", issue=ISSUE, draft=did, action=action)
                    self.assertEqual((status, out["unlock_required"], out["tier"]), (403, True, tier))
        self.assertEqual((self.sent, len(B.issue_drafts()[ISSUE])), ([], 3))
        self.tier = "host"
        self.assertEqual(self.press(OWN, "/issue-drafts", issue=ISSUE, draft="d0", action="publish")[0], 403)
        self.assertEqual(self.press(OWN, "/issue-drafts", issue=ISSUE, draft="d1", action="publish")[0], 200)
        self.tier = None
        self.assertEqual(self.press(OWN, "/issue-drafts", issue=ISSUE, draft="d2", action="publish")[0], 200)
        self.assertEqual([r["text"] for r in self.sent], ["host", "box"])
        self.assertEqual(self.press(OWN, "/issue-drafts", issue=ISSUE, draft="d9", action="publish")[0], 404)
        self.tier, self.refuse = "root", True                    # the tree says no: kept, with its window
        self.assertEqual(self.press(OWN, "/issue-drafts", issue=ISSUE, draft="d0", action="publish")[0], 400)
        self.assertEqual(B.issue_drafts()[ISSUE][-1]["tier"], "root")

    # ---- candidates

    def test_a_candidate_is_kept_with_the_window_of_all_read_with_it(self):
        self.assertEqual(self.make_cands(BOX)["tier"], None)
        self.assertEqual(self.make_cands(HOST)["tier"], "host")
        c = self.make_cands(HOST, ROOT)
        self.assertEqual((c["source"]["ref"], c["tier"]), (HOST, "root"))   # said to be about the host's: root's was read too
        self.assertIn(vg.secret(ROOT)[2], self.host_ai[-1])
        self.to_the_devbox()
        for headers in self.closed():
            self.assertEqual(self.titles(headers), (["候補"], {"n": 2, "tier": "root"}))
        self.tier = "host"
        self.assertEqual(self.titles(), (["候補"] * 2, {"n": 1, "tier": "root"}))
        self.tier = "root"
        self.assertEqual(self.titles(), (["候補"] * 3, None))

    def test_old_candidates_by_their_chat(self):
        self.cands(*({"title": t, "source": {"kind": k, "ref": r}} for t, k, r in (
            ("box", "session", BOX), ("host", "session", HOST), ("root", "session", ROOT), ("gone", "session", GONE),
            ("inbox", "inbox", "/email/#1"))))
        for headers in self.closed():
            self.assertEqual(self.titles(headers), (["box"], {"n": 3, "tier": "root"}))
            for cid, tier in (("c1", "host"), ("c2", "root"), ("c3", "root")):
                for action in ("adopt", "dismiss"):
                    status, out = self.press(headers, "/issue-candidates", id=cid, action=action)
                    self.assertEqual((status, out["unlock_required"], out["tier"]), (403, True, tier))
        self.assertEqual(self.sent, [])
        self.tier = "host"
        self.assertEqual(self.titles(), (["box", "host"], {"n": 2, "tier": "root"}))
        self.assertEqual(self.press(OWN, "/issue-candidates", id="c1", action="adopt")[0], 200)
        self.assertEqual(self.press(OWN, "/issue-candidates", id="c2", action="adopt")[0], 403)
        self.tier = None
        self.assertEqual(self.press(OWN, "/issue-candidates", id="c0", action="dismiss")[0], 200)
        self.assertEqual(self.press(OWN, "/issue-candidates", id="c0", action="dismiss")[0], 404)

    def test_the_examples_do_not_come_down(self):
        """A title that needs a window is no example for what will need less."""
        self.cands({"title": "root の題", "state": "dismissed", "tier": "root", "place": "host", "source": {"kind": "session", "ref": HOST}},
                   {"title": "host の題", "state": "adopted", "place": "host", "source": {"kind": "session", "ref": HOST}},
                   {"title": "box の題", "state": "dismissed", "place": "devbox", "source": {"kind": "session", "ref": BOX}},
                   # nobody's: not marked (made before the places were read apart), or the mark does not agree
                   *({"title": "前の題", "state": "dismissed", "source": {"kind": "session", "ref": s}} for s in (BOX, HOST, ROOT)),
                   {"title": "前の題", "state": "adopted", "tier": None, "place": "x", "source": {"kind": "session", "ref": BOX}},
                   {"title": "前の題", "state": "adopted", "tier": "root", "place": "devbox", "source": {"kind": "session", "ref": BOX}},
                   {"title": "前の題", "state": "adopted", "tier": None, "place": "devbox", "source": {"kind": "session", "ref": ROOT}},
                   {"title": "前の題", "state": "adopted", "tier": "root", "place": "host", "source": {"kind": "session", "ref": BOX}})
        for sid, want in ((BOX, ["box"]), (HOST, ["host"]), (ROOT, ["root", "host"])):
            self.make_cands(sid)
            asked = (self.ai if sid == BOX else self.host_ai)[-1]
            self.assertEqual([k for k in ("root", "host", "box") if f"{k} の題" in asked], want)
            self.assertNotIn("前の題", asked)
        self.assertEqual([c["place"] for c in B.issue_candidates()["items"][-3:]], ["devbox", "host", "host"])

    def test_one_that_says_it_is_the_hosts_from_a_box(self):
        """A devbox's chat whose record says root's or the host's: no words of it to the host's Claude, nor anywhere
        (load_meta gives none for such a one already, _meta_fits_root; here as if it did)."""
        load, meta = B.load_meta, B.load_meta(BOX)
        for preset, loc in (("root-shell", "root"), ("host-shell", "host"), ("claude-tui", "root")):
            m = dict(meta, preset=preset, tmux_location=loc)
            self.assertIn(B.locked_kind(BOX, m), ("root", "host"))
            self.assertIsNone(B._issue_place(BOX, m))
            row = dict(m, id=BOX, task={"state": "you", "ts": time.time(), "text": vg.secret(BOX)[1]})
            n = {"id": ISSUE, "title": "論点", "kind": "issue", "issue": {}, "held": [{"owner": "me", "session": BOX}]}
            with patch.object(B, "list_sessions", lambda *a, **k: [row]), patch.object(B, "load_meta", lambda s: dict(m) if s == BOX else load(s)):
                self.assertEqual(B.issue_material("me", []), [])
                self.assertFalse(B.issue_draft_for(n, [n], "me"))
        self.assertEqual((self.ai, self.host_ai), ([], []))
        self.assertEqual([B._issue_place(s, B.load_meta(s)) for s in (HOST, ROOT, MAIL)], ["host", "host", None])

    def test_both_places_judged_apart_and_the_surest_taken(self):
        rows = [{"id": s, "label": vg.secret(s)[0], "task": {"state": "you", "ts": time.time(), "text": vg.secret(s)[1]}}
                for s in (BOX, MAIL, HOST, ROOT)]
        answers = {False: [J(0, "箱", "w", 0.8), J(1, "無い番号", "w", 1.0)], True: [J(1, "ルート", "w", 0.95), J(0, "ホスト", "w", 0.75)]}

        def claude(system, text, schema, host=False):
            (self.host_ai if host else self.ai).append(text)
            return {"judgments": answers[host]}
        with patch.object(B, "list_sessions", lambda *a, **k: rows), patch.object(B, "_issue_claude", claude), \
                patch.object(B, "ISSUE_CANDIDATES_PER_DAY", 2):
            self.assertEqual(B.issue_candidates_tick("me", {}), 2)
        self.assertEqual([(c["title"], c["source"]["ref"], c["tier"]) for c in B.issue_candidates()["items"]],
                         [("ルート", ROOT, "root"), ("箱", BOX, None)])
        self.assertEqual((len(self.ai), len(self.host_ai)), (1, 1))
        self.to_the_devbox()

    def test_a_chat_gone_while_it_is_judged(self):
        """Its window is root's then; the devbox's Claude still gets no example of the host's."""
        self.cands({"title": "root の題", "state": "dismissed", "tier": "root", "place": "host", "source": {"kind": "session", "ref": ROOT}})
        with patch.object(B, "_meet_words_tier", lambda sids, theirs=(): "root"):
            self.make_cands(BOX)
        self.assertNotIn("root の題", self.ai[-1])

    def test_judged_again_all_together(self):
        self.cands({"title": "a", "place": "devbox", "source": {"kind": "session", "ref": BOX}},
                   {"title": "b", "place": "host", "source": {"kind": "session", "ref": HOST}})
        d = B.issue_candidates()
        d.pop("criteria")
        B._issue_write(B.ISSUE_CANDIDATES, d)
        self.said = {"judgments": [J(0, "", "", 0.9)]}           # each by its own place's Claude
        B.issue_candidates_rejudge("me", [])
        self.assertEqual([c.get("tier", "-") for c in B.issue_candidates()["items"]], [None, "host"])
        self.assertEqual((len(self.ai), len(self.host_ai)), (1, 1))
        self.to_the_devbox()

    def test_those_not_marked_are_not_judged_again(self):
        """Made before the places were read apart: nobody reads them again, and they stay on the page."""
        self.cands({"title": "c", "source": {"kind": "session", "ref": BOX}, "tier": "root"}, {"title": "d", "source": {"kind": "session", "ref": BOX}})
        d = B.issue_candidates()
        d.pop("criteria")
        B._issue_write(B.ISSUE_CANDIDATES, d)
        self.said = {"judgments": [J(0, "", "", 0.9)]}
        self.assertEqual(B.issue_candidates_rejudge("me", []), (0, 0))
        self.assertEqual((self.ai, self.host_ai), ([], []))
        self.tier = "root"
        self.assertEqual(self.titles(), (["c", "d"], None))

    def test_judged_again_without_a_claude_on_the_host(self):
        self.ready = False
        self.cands({"title": "a", "place": "devbox", "source": {"kind": "session", "ref": BOX}},
                   {"title": "b", "place": "host", "source": {"kind": "session", "ref": ROOT}},
                   {"title": "c", "source": {"kind": "session", "ref": BOX}, "tier": "root"})     # not marked
        d = B.issue_candidates()
        d.pop("criteria")
        B._issue_write(B.ISSUE_CANDIDATES, d)
        self.said = {"judgments": [J(0, "", "", 0.9)]}
        self.assertEqual(B.issue_candidates_rejudge("me", []), (1, 0))
        self.assertEqual(self.host_ai, [])
        self.assertNotIn("c(w)", self.ai[0])
        self.to_the_devbox()
        self.assertEqual([("judge" in c, c["state"]) for c in B.issue_candidates()["items"]], [(True, "open"), (False, "open"), (False, "open")])

    def test_the_email_boxs_chats_are_no_material(self):
        rows = [{"id": s, "label": vg.secret(s)[0], "preset": json.loads((self.dirs[s] / "meta.json").read_text())["preset"],
                 "task": {"state": "you", "ts": time.time(), "text": vg.secret(s)[1]}} for s in (MAIL, BOX)]
        rows.append(dict(rows[0], preset="claude-tui"))           # in the box by where it is, whatever its preset says
        with patch.object(B, "list_sessions", lambda *a, **k: rows):
            mat = B.issue_material("me", [])
            self.assertEqual([x["ref"] for x in mat], [BOX])
            self.assert_none_of([MAIL], mat)
            self.said = {"judgments": [J(0, "候補", "w", 0.9)]}
            self.assertEqual(B.issue_candidates_tick("me", {}), 1)
        self.assert_none_of([MAIL], self.ai)

    def test_those_made_from_the_email_box_are_taken_out(self):
        mail, box = ({"kind": "session", "ref": s} for s in (MAIL, BOX))
        self.cands({"title": "開いた秘密", "source": mail}, {"title": "例の秘密", "why": "秘密", "state": "dismissed", "source": mail},
                   {"title": "採った秘密", "state": "adopted", "judge": {"reason": "秘密"}, "source": mail, "tier": "host"},
                   {"title": "box", "source": box}, {"title": "不明", "state": "dismissed", "source": {"kind": "session", "ref": GONE}})
        for tier in (None, "host", "root"):
            self.tier = tier
            self.assertEqual(self.titles(), (["box"], None))
            self.assertEqual(self.press(OWN, "/issue-candidates", id="c0", action="adopt")[0], 404)
        self.make_cands(ROOT)                                     # the widest window: still no example
        self.make_cands(BOX)
        for asked in (self.host_ai[-1], self.ai[-1]):
            self.assertNotIn("秘密", asked)
            self.assertNotIn("不明", asked)                       # gone, and not known whose it was
        self.cands({"title": "開いた秘密", "source": mail}, {"title": "例の秘密", "state": "dismissed", "source": mail}, {"title": "box", "source": box})
        B.issue_candidates_tidy()
        kept = B.ISSUE_CANDIDATES.read_text()
        self.assertNotIn("秘密", json.dumps(json.loads(kept), ensure_ascii=False))
        self.assertEqual([(c["id"], c["state"]) for c in json.loads(kept)["items"]], [("c1", "dismissed"), ("c2", "open")])
        B.issue_candidates_tidy()
        self.assertEqual(B.ISSUE_CANDIDATES.read_text(), kept)    # once

    def test_the_new_items_titles_are_no_material(self):
        """From the mails' subjects (2026-12-24): not taken, whoever offers them; those made from them go."""
        with patch.dict(B._EXT, {"issue_material": [lambda: [{"title": "件名の秘密", "link": "/email/#i1"}]]}):
            self.make_cands(BOX)
        self.assertNotIn("件名の秘密", self.ai[-1])
        self.assertFalse(hasattr(B._ExtBackendAPI, "issue_material"))
        inbox = {"kind": "inbox", "ref": "/email/#i1"}
        old = ({"title": "開いた秘密", "source": inbox, "tier": None}, {"title": "例の秘密", "why": "秘密", "state": "dismissed", "source": inbox},
               {"title": "採った秘密", "state": "adopted", "judge": {"reason": "秘密"}, "source": inbox}, {"title": "box", "source": src(BOX)[0]})
        self.cands(*old)
        self.assertEqual(self.titles(), (["box"], None))
        self.make_cands(BOX)
        self.assertNotIn("秘密", self.ai[-1])
        self.cands(*old)
        B.issue_candidates_tidy()
        kept = json.loads(B.ISSUE_CANDIDATES.read_text())["items"]
        self.assertNotIn("秘密", json.dumps(kept, ensure_ascii=False))
        self.assertEqual([(c["id"], c["state"]) for c in kept], [("c1", "dismissed"), ("c2", "adopted"), ("c3", "open")])

    def test_not_for_someone_else(self):
        self.drafts({"text": "box", "tier": None})
        self.cands({"title": "box", "tier": None, "source": {"kind": "session", "ref": BOX}})
        for path, body in (("/issue-drafts", {"issue": ISSUE, "draft": "d0", "action": "publish"}), ("/issue-candidates", {"id": "c0", "action": "adopt"})):
            self.assertEqual(self.call("GET", path, SHARED)[0], 403)
            self.assertEqual(self.call("POST", path, SHARED, body)[0], 403)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
