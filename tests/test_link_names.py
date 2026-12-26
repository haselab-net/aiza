"""A session's name in a link is shown only to a session of the same kind
or higher; a lower one sees the kind and the ID (the deployment notes, 2026-11-30,
the leak review beyond aiza-spawn; the user). Why
these tests: an Email session's name can carry a mail's subject, and a
devbox (or an ssh machine) reads its own chat file and the talkto texts --
so the names must not reach it by any of the link's ways: the joined /
left notes, `talkto --list`, the sender's name on a talkto, the refusals
that list the members, nor by guessing a name for `--to`. The kind is
decided by where the session's directory is, not by its meta's label.

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

R, M, D = "aaaaaaaaaab1", "aaaaaaaaaab2", "aaaaaaaaaab3"
NAMES = {R: "root-name", M: "mail-subject-name", D: "devbox-name"}


def talk(text, to=None):
    t = B.TalktoText(text)
    if to:
        t.to = to
    else:
        t.all = True
    return t


class LinkNamesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        names = ("LINKS_PATH", "STATE_DIR", "SESSIONS_DIR", "MAIL_SESSIONS_DIR", "HOST_SESSIONS_DIR",
                 "session_dir", "send_message", "append_event")
        self.saved = {n: getattr(B, n) for n in names}
        self.saved_presets = dict(B.TMUX_PRESETS)
        B.TMUX_PRESETS["root-test"] = {"command": ["bash"], "location": "root"}
        B.STATE_DIR = r
        B.LINKS_PATH = r / "links.json"
        dirs = {R: r / "host", M: r / "mail", D: r / "dev"}
        B.HOST_SESSIONS_DIR, B.MAIL_SESSIONS_DIR, B.SESSIONS_DIR = dirs[R], dirs[M], dirs[D]
        B.session_dir = lambda sid: dirs.get(sid, r / "dev") / sid
        for sid, root in dirs.items():
            (root / sid).mkdir(parents=True)
            preset = {R: "root-test", M: "mail-tui", D: "claude-tui"}[sid]
            loc = {R: "root", M: "host", D: "container"}[sid]
            # M is one an extension's route made, in its marked group: its title is outside text
            (root / sid / "meta.json").write_text(json.dumps({"id": sid, "label": NAMES[sid], "preset": preset,
                                                              "tmux_location": loc, **({"group": "feed"} if sid == M else {})}))
            (root / sid / "events.jsonl").write_text(json.dumps({"seq": 1, "type": "user_message", "text": "x"}) + "\n")
        # a group an extension marks (api.session_group(mark=...)): 📥, its titles kept from lower kinds
        self.saved_groups = dict(B._EXT["groups"])
        B._EXT["groups"]["feed"] = {"infer": None, "folder": None, "ext": "t",
                                    "mark": {"icon": "📥", "name": "新着", "hide_title": True}}
        self.sent = []
        B.send_message = lambda sid, text, submit=True, from_user=None, **kw: self.sent.append((sid, text, from_user))
        self.events = []
        B.append_event = lambda sid, ev: self.events.append((sid, ev["text"]))

    def tearDown(self):
        B._EXT["groups"].clear()
        B._EXT["groups"].update(self.saved_groups)
        for n, v in self.saved.items():
            setattr(B, n, v)
        B.TMUX_PRESETS.clear()
        B.TMUX_PRESETS.update(self.saved_presets)
        self.tmp.cleanup()

    def seen_by(self, sid):
        return "\n".join([t for s, t in self.events if s == sid] + [f"{f} {t}" for s, t, f in self.sent if s == sid])

    def test_the_kinds_by_place(self):
        self.assertEqual([B._link_tier(x) for x in (R, M, D)], ["root", "mail", "devbox"])
        self.assertEqual(B._label_for(D, M), f"📥 新着のmailboxのチャット {M}")
        self.assertEqual(B._label_for(M, D), NAMES[D])      # downwards the name is shown
        self.assertEqual(B._label_for(None, M), NAMES[M])   # the owner's own view

    def test_notes_list_and_talkto(self):
        B.create_link(M, D, forever=True)
        B.create_link(R, M)
        B._relay_to_partner(M, talk("hello"))
        B._relay_to_partner(R, talk("from root"))
        dev = self.seen_by(D) + B.link_list_from_session(D)[1]
        self.assertNotIn(NAMES[M], dev)
        self.assertIn(NAMES[R], dev)          # root's name shows (2026-12-02)
        self.assertIn(f"📥 新着のmailboxのチャット {M}", dev)
        self.assertIn(f"[🔗 連携「📥 新着のmailboxのチャット {M}」から] hello", dev)
        self.assertIn("📥 新着の Email", dev)            # talkto --list: its kind
        mail = self.seen_by(M) + B.link_list_from_session(M)[1]
        self.assertIn(NAMES[D], mail)
        self.assertIn(NAMES[R], mail)
        root = self.seen_by(R) + B.link_list_from_session(R)[1]
        self.assertIn(NAMES[M], root)
        self.assertIn(NAMES[D], root)

    def test_a_lower_one_cannot_name_a_higher_one(self):
        B.create_link(M, D, forever=True)
        B.create_link(R, M)
        st, msg = B._relay_to_partner(D, talk("x", to=NAMES[M]))
        self.assertEqual(st, "no_target")
        self.assertNotIn(NAMES[M], msg.split("という相手はいません")[1])    # only its own guess comes back
        st, msg = B._relay_to_partner(D, talk("y"))
        self.assertNotIn(NAMES[M], msg)
        self.sent.clear()
        st, msg = B._relay_to_partner(D, talk("by id", to=M))
        self.assertEqual(st, "delivered")
        self.assertEqual([s for s, _, _ in self.sent], [M])
        self.assertNotIn(NAMES[M], msg)

    def test_a_plain_email_sessions_name_is_shown(self):
        # 2026-12-01, the user
        meta = json.loads((B.session_dir(M) / "meta.json").read_text())
        meta.pop("group")
        (B.session_dir(M) / "meta.json").write_text(json.dumps(meta))
        self.assertEqual(B._label_for(D, M), NAMES[M])
        self.assertEqual(B._label_for(D, R), NAMES[R])
        B.create_link(M, D, forever=True)
        self.assertIn(NAMES[M], B.link_list_from_session(D)[1])
        self.assertNotIn("📥", B.link_list_from_session(D)[1])

    def test_the_box_cannot_wipe_the_mark(self):
        # the leak review: the backend keeps the 新着まとめ's sessions
        # (origins.json, filled from the groups once); the box wiping its meta's
        # origin/group does not show the title
        self.assertEqual(B._label_for(D, M), f"📥 新着のmailboxのチャット {M}")
        meta = json.loads((B.session_dir(M) / "meta.json").read_text())
        meta.pop("group")
        (B.session_dir(M) / "meta.json").write_text(json.dumps(meta))
        self.assertEqual(B._label_for(D, M), f"📥 新着のmailboxのチャット {M}")
        self.assertEqual(json.loads((B.STATE_DIR / "origins.json").read_text()), {M: "feed"})

    def test_leaving(self):
        B.create_link(M, D, forever=True)
        B.create_link(R, M)
        self.events.clear()
        B.break_link(R)
        self.assertIn(NAMES[R], self.seen_by(D))
        self.assertIn(NAMES[R], self.seen_by(R))

    def test_a_sent_talkto_is_in_the_senders_own_chat(self):
        # the deployment notes (2026-12-02): the page folds it to one line; the
        # owner's names (the sender's own chat is the owner's to read)
        full = []
        B.append_event = lambda sid, ev: full.append((sid, ev))
        self.assertEqual(B._relay_to_partner(D, talk("まだ誰もいない"))[0], "no_link")
        self.assertEqual([e for s, e in full if e.get("type") == "talkto_sent"], [])
        B.create_link(M, D, forever=True)
        full.clear()
        self.sent.clear()
        self.assertEqual(B._relay_to_partner(D, talk("配備しました"))[0], "delivered")
        sent = [(s, e) for s, e in full if e.get("type") == "talkto_sent"]
        # only the receivers' IDs are kept (the leak review, 2026-12-04):
        # the hidden title of M must not land in the lower kind D's record
        self.assertEqual(sent, [(D, {"type": "talkto_sent", "text": "配備しました", "to_ids": [M], "to_roles": ["peer"]})])
        self.assertNotIn(NAMES[M], json.dumps(sent, ensure_ascii=False))
        self.assertEqual([s for s, _, _ in self.sent], [M])   # what goes to the other side is unchanged
        ev = sent[0][1]
        # named when looked at: the owner sees the name, one it is shared with no name of a chat not shared with them
        self.assertEqual(B.event_for_viewer(D, ev, None)["to"], [NAMES[M]])
        self.assertEqual(B.event_for_viewer(D, ev, "someone")["to"], ["別のチャット"])
        self.assertNotIn("to", ev)   # the record itself is not changed

    def test_names_kept_before_become_ids(self):
        # the leak review: what talkto_sent kept as names (12/02..12/04) becomes IDs
        by_name = {NAMES[M]: {M}, "same": {R, D}}
        old = [{"seq": 1, "type": "talkto_sent", "text": "x", "to": [NAMES[M], "same", "gone"]},
               {"seq": 2, "type": "user_message", "text": NAMES[M]},
               {"seq": 3, "type": "talkto_sent", "text": "y", "to_ids": [D]}]
        data = ("\n".join(json.dumps(e, ensure_ascii=False) for e in old) + "\n").encode()
        new, n = B.talkto_sent_to_ids(data, by_name)
        self.assertEqual(n, 1)
        got = [json.loads(l) for l in new.decode().splitlines() if l]
        self.assertEqual(got[0], {"seq": 1, "type": "talkto_sent", "text": "x", "to_ids": [M]})
        self.assertEqual(got[1:], old[1:])
        self.assertEqual(B.talkto_sent_to_ids(new, by_name)[1], 0)


if __name__ == "__main__":
    unittest.main()
