"""One order for aiza-backend's locks (2026-12-25): a delete held _wake_lock and wanted _folders_lock while a folder
change held that and wanted _wake_lock, and no chat could be made, deleted, shared or resumed until the backend was
started again. lock_order.py reads the whole source for such circles; the rest run the ones there were.

_wake_lock comes first of all: what takes it holds no other lock yet.

When test_the_backend_has_no_circle fails, it says where each lock is taken: take the two in the order the other
places do (`with _wake_lock, _folders_lock:`, _wake_and_op_lock), or do the second thing after the first lock is let go.

    python3 -m unittest test_lock_order -v
"""
import contextlib
import getpass
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from lock_order import Order
from test_shared_search import B

SID = "dddd00000001"
# (caller, callee): the lock never taken by that call, though the source reads so. With why.
NEVER = {
    ("desk_report", "share_session"): "_wake_lock",         # a devbox chat's report only; a card's answer sends an Email chat's
    # (one whose meta says another kind than its place is read as no chat at all)
    ("_btw_put", "btw_items"): "_btw_lock",                 # taken for an Email chat's only, and these have returned for one
    ("btw_close", "btw_items"): "_btw_lock",
    # whoever closes a machine's muxes holds that machine's lock already (re-entrant)
    ("_keys_mux_retry_pending", "_keys_ssh_cutover_receipt"): "_keys_machine_lock",
}


class ReadTest(unittest.TestCase):
    SOURCE = ("import threading\na_lock = threading.RLock()\nb_lock = threading.Lock()\n_ks = {}\n"
              "def _k_lock(key):\n    return _ks[key]\n"
              "def take_a():\n    with a_lock:\n        pass\n"
              "def take_b():\n    with b_lock:\n        pass\n"
              "def a_then_b():\n    with a_lock:\n        take_b()\n")

    def circles(self, more, **kw):
        return [ring for ring, _ in Order(self.SOURCE + more, **kw).circles()]

    def test_one_order_is_no_circle(self):
        self.assertEqual(self.circles("def again():\n    with a_lock, b_lock:\n        take_a()\n"), [])

    def test_the_other_order_is_one(self):
        two = [["a_lock", "b_lock"]]
        self.assertEqual(self.circles("def x():\n    with b_lock, a_lock:\n        pass\n"), two)
        self.assertEqual(self.circles("def y():\n    take_a()\ndef x():\n    with b_lock:\n        if 1:\n            y()\n"), two)
        self.assertEqual(self.circles("def x():\n    with b_lock:\n        a_lock.acquire()\n"), two)
        self.assertEqual(self.circles("class C:\n    def m(self):\n        take_a()\n"
                                      "    def x(self):\n        with b_lock:\n            self.m()\n"), two)
        self.assertEqual(self.circles("def x(k):\n    with b_lock, _k_lock(k):\n        pass\n"
                                      "def y(k):\n    with _k_lock(k), a_lock:\n        pass\n"),
                         [["_k_lock", "a_lock", "b_lock"]])

    def test_held_without_a_with_of_its_own(self):
        two = [["a_lock", "b_lock"]]
        for body in ("b_lock.acquire()\n    take_a()",
                     "x = b_lock\n    with x:\n        take_a()",
                     "x = b_lock\n    if not x.acquire(blocking=False):\n        return\n    try:\n        take_a()\n"
                     "    finally:\n        x.release()",
                     "with ExitStack() as s:\n        s.enter_context(b_lock)\n        take_a()"):
            self.assertEqual(self.circles(f"def x():\n    {body}\n"), two, body)
        self.assertEqual(self.circles("def x(k):\n    op = _k_lock(k)\n    op.acquire()\n    take_a()\n"
                                      "def y(k):\n    with a_lock, _k_lock(k):\n        pass\n"), [["_k_lock", "a_lock"]])
        # let go with its stack; and one the with around it has already
        self.assertEqual(self.circles("def x():\n    with ExitStack() as s:\n        s.enter_context(b_lock)\n    take_a()\n"), [])
        self.assertEqual(self.circles("def x():\n    with a_lock:\n        b_lock.acquire()\n        take_a()\n"), [])

    def test_a_lock_that_is_not_re_entrant_waits_for_itself(self):
        self.assertEqual(self.circles("def x():\n    with b_lock:\n        take_b()\n"), [["b_lock"]])
        self.assertEqual(self.circles("def x():\n    with a_lock:\n        take_a()\n"), [])

    def test_a_call_said_never_to_take_it(self):
        more = "def x():\n    with b_lock:\n        take_a()\n"
        self.assertEqual(self.circles(more, but={("x", "take_a"): "a_lock"}), [])
        self.assertEqual(self.circles(more + "def z():\n    with b_lock:\n        take_a()\n",
                                      but={("x", "take_a"): "a_lock"}), [["a_lock", "b_lock"]])


class BackendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(B.__file__).read_text()
        cls.order = Order(cls.source, but=NEVER)

    def test_the_backend_has_no_circle(self):
        self.assertEqual(self.order.told(), "")
        self.assertEqual(sorted(set(NEVER) - self.order.met), [], "no longer there: take them out of NEVER")

    def test_wake_lock_is_first(self):
        self.assertEqual({k: v for k, v in self.order.edges.items() if k[1] == "_wake_lock"}, {})
        for lock in ("_session_op_lock", "_folders_lock", "_spawn_lock", "_ask_action_lock", "_mail_delivery_lock"):
            self.assertIn(("_wake_lock", lock), self.order.edges)       # it does see them

    def test_a_new_place_in_the_other_order_is_seen(self):
        for one, name in (("with _folders_lock:\n        save_folders({})", "_folders_lock"),
                          ("with _spawn_lock:\n        create_session('claude-chat', '')", "_spawn_lock"),
                          ("with _session_op_lock(sid):\n        delete_session(sid)", "_session_op_lock"),
                          # as runtime_controls was: its own name for the lock, taken by acquire
                          ("lock = _session_op_lock(sid)\n    if not lock.acquire(blocking=False):\n        return\n"
                           "    try:\n        _runtime_change(sid)\n    finally:\n        lock.release()", "_session_op_lock")):
            told = Order(self.source + f"\n\ndef _new_place(sid):\n    {one}\n", but=NEVER).told(99)
            self.assertIn(f"holding {name}, takes _wake_lock", told)
            self.assertIn("_new_place", told)


class OverlapTest(unittest.TestCase):
    """The two at once: a delete (or whoever has _wake_lock) on its way to the second lock, when the other is in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.inside = threading.Event()         # the other one is where it held the second lock
        self.patch(STATE_DIR=root, GATE_DIR=root / "gate", ASK_ANSWERS_DIR=root, SPAWN_PATH=root / "spawned.json",
                   ROLE_SPAWN_PATH=root / "roles.json", _notice_ledger=mock.Mock(), _wake_lock=threading.RLock(),
                   _folders_lock=threading.Lock(), _spawn_lock=threading.Lock(), _session_op_locks={},
                   log=lambda *a: None)

    def patch(self, **new):
        for name, value in new.items():
            p = mock.patch.object(B, name, value)
            p.start()
            self.addCleanup(p.stop)

    def both(self, other, second):
        """delete_session, whose own part is `second`, with `other` at the same time."""
        deleting = threading.Event()

        def own_part(sid):
            deleting.set()
            self.inside.wait(.5)
            second(sid)
        self.patch(_notice_original_delete_session=own_part)

        def other_one():
            with contextlib.suppress(ValueError):
                other()
        threads = [threading.Thread(target=f, daemon=True) for f in (lambda: B.delete_session(SID), other_one)]
        threads[0].start()
        self.assertTrue(deleting.wait(5))
        threads[1].start()
        for t in threads:
            t.join(5)
        self.assertEqual([t.is_alive() for t in threads], [False, False])
        self.assertTrue(self.inside.is_set())

    def test_a_folder_change(self):
        load = B.load_folders
        B.save_folders({"folders": [{"id": "a", "name": "a"}], "assign": {SID: "a", "s2": "a"}})

        def loading():
            if threading.current_thread() is not deleter[0]:
                self.inside.set()
            return load()
        deleter = [None]

        def leftovers(sid):
            deleter[0] = threading.current_thread()
            B._delete_leftovers(sid)
        self.patch(load_folders=loading)
        self.both(lambda: B.apply_folder_ops([{"op": "assign", "session": "s2", "folder": ""}]), leftovers)
        self.assertEqual(B.load_folders()["assign"], {"s2": ""})        # each change kept

    def test_a_new_chat_put_in_its_folder(self):
        load = B.load_folders

        def loading():
            self.inside.set()
            return load()
        self.patch(load_folders=loading)
        B.save_folders({"folders": [{"id": "a", "name": "a"}], "assign": {}})
        self.both(lambda: B.file_new_session({"id": "s2"}, "claude-chat", "a"), B._delete_leftovers)
        self.assertEqual(B.load_folders()["assign"], {"s2": "a"})

    def test_a_child_being_made(self):
        def tmux(*a, **kw):
            self.inside.set()
            return []

        def make(preset, label, **kw):
            raise RuntimeError("far enough")
        self.patch(list_tmux_sessions=tmux, create_session=B._with_notice_registration(make),
                   role_users=lambda: {getpass.getuser(): {"kinds": ["devbox"]}})
        answers = []
        self.both(lambda: answers.append(B.role_spawn_create({"label": "x", "task": "y", "by": "root"})),
                  B._delete_leftovers)
        self.assertIn("far enough", answers[0][1]["error"])

    def test_a_new_chat_or_a_fork_from_the_panel(self):
        def make(*a, **kw):
            raise RuntimeError("far enough")

        def change(sid, *a):
            self.inside.set()
            return B.create_session("claude-chat", "")
        self.patch(create_session=B._with_notice_registration(make), _runtime_target=lambda sid: ("x", {}),
                   _runtime_change=change, _stop_session_locked=lambda sid: None, stability_count=lambda *a: None)
        for action in ("new", "fork"):
            self.inside.clear()
            with self.subTest(action=action):
                answers = []
                self.both(lambda: answers.append(B.runtime_controls(SID, {"action": action}, True)), B.stop_session)
                self.assertEqual(answers, [(409, {"error": "operation unconfirmed"})])

    def test_the_panel_is_busy_while_the_chats_lock_is_taken(self):
        self.patch(_runtime_target=lambda sid: ("x", {}), _runtime_change=lambda *a: (200, {}),
                   _runtime_read=lambda *a: (200, {}))
        taken, done = threading.Event(), threading.Event()

        def stopping():
            with B._session_op_lock(SID):
                taken.set()
                done.wait(5)
        t = threading.Thread(target=stopping, daemon=True)
        t.start()
        taken.wait(5)
        for args in (({"action": "new"}, True), ({"action": "effort"}, True), (None, False)):
            self.assertEqual(B.runtime_controls(SID, *args), (409, {"error": "busy"}))
        done.set()
        t.join(5)
        for args in (({"action": "new"}, True), ({"action": "effort"}, True), (None, False), ("x", True)):
            self.assertEqual(B.runtime_controls(SID, *args), (200, {}))
        # and one that makes nothing does not wait for another chat being made
        with B._wake_lock:
            out = []
            t = threading.Thread(target=lambda: out.append(B.runtime_controls(SID, {"action": "effort"}, True)), daemon=True)
            t.start()
            t.join(5)
            self.assertEqual(out, [(200, {})])

    def test_a_send_to_the_boxs_codex_and_a_chats_end(self):
        """The card's lock, then _mail_delivery_lock: the end's order, and now the send's."""
        ending = threading.Event()
        meta = {"preset": "mail-shell", "launch": "codex"}

        def ready(sid):                 # the send, both of its locks held
            self.inside.set()
            ending.wait(.5)
            return True

        def send(sid, *a, **kw):        # it ends the open cards
            with B._ask_action_lock(sid):
                pass

        def save(sid, m):
            ending.set()
            with B._mail_delivery_lock:
                pass
        self.patch(load_meta=lambda sid: dict(meta), _mail_run_for=lambda *a: "t", _input_ready=ready,
                   _mail_run_ready=lambda *a: True, send_message=send, save_meta=save, _win_close=lambda sid: None,
                   _cards_orphan_locked=lambda sid: None, _mail_delivery_lock=threading.RLock(),
                   _ask_action_locks=tuple(threading.RLock() for _ in range(64)))
        threads = [threading.Thread(target=f, daemon=True) for f in
                   (lambda: B.send_message_waking(SID, "x", talk_origin="s2"),
                    lambda: self.inside.wait(5) and B._record_session_end(SID, dict(meta)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        self.assertEqual([t.is_alive() for t in threads], [False, False])
        self.assertTrue(ending.is_set())

    def test_a_move_into_the_box_and_a_switch(self):
        """What holds the chat's own lock and then makes a chat."""
        def making(*a, **kw):
            self.inside.set()
            with B._wake_lock:
                raise ValueError("far enough")
        self.patch(_move_to_mailbox_locked=making, _move_codex_to_mailbox=making, _codex_migration_location=making,
                   _mail_private_target=making, _stop_session_locked=lambda sid: None, stability_count=lambda *a: None)
        for other in (B.move_to_mailbox, B._codex_migrate_chat, lambda sid: B._mail_codex_transition(sid, "resume")):
            self.inside.clear()
            with self.subTest(other=other):
                self.both(lambda: other(SID), B.stop_session)


if __name__ == "__main__":
    unittest.main()
