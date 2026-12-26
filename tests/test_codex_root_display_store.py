"""Protected in-memory owner/window binding for root Codex display fields."""
import os
import pathlib
import sys
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'lib'))

from codex_root_display_store import binding, clear_session, clear_all, clear_owner, read, register, report

OWNER = os.getuid() or 1000
SID = "aabb00112233"
GEN = "a" * 48
THREAD = "019a0000-0000-7000-8000-000000000001"


class RootDisplayStoreTest(unittest.TestCase):
    def setUp(self):
        clear_all()
        self.addCleanup(clear_all)
        self.assertTrue(register(OWNER, SID, GEN, "%42", "/dev/pts/42", 77, 123))

    def submit(self, peer=0, pane="%42", model="gpt-6-luna", mode=None):
        return report(peer, OWNER, SID, pane, 4242, 456, THREAD, model, mode)

    def test_owner_generation_gates_read_and_thread_is_not_returned(self):
        self.assertTrue(self.submit())
        self.assertEqual(read(OWNER, SID, GEN), {"model": "gpt-6-luna", "mode": None})
        self.assertIsNone(read(OWNER, SID, "b" * 48))

    def test_nonroot_report_wrong_pane_and_unregistered_thread_are_rejected(self):
        self.assertFalse(self.submit(peer=OWNER))
        self.assertFalse(self.submit(pane="%43"))
        self.assertFalse(report(0, OWNER, "cccccccccccc", "%42", 4242, 456, THREAD, "gpt-6-luna", None))
        self.assertIsNone(read(OWNER, SID, GEN))

    def test_resume_rejects_wrong_first_report_and_changed_process(self):
        self.assertTrue(register(OWNER, SID, GEN, "%42", "/dev/pts/42", 77, 123, expected_thread=THREAD))
        for foreign in [THREAD[:-1]+"2", "-" * 36]:
            self.assertFalse(report(0, OWNER, SID, "%42", 4242, 456, foreign, "other", "plan"))
        self.assertIsNone(read(OWNER, SID, GEN))
        self.assertTrue(self.submit())
        for pid, started in [(4243, 456), (4242, 457)]:
            self.assertFalse(report(0, OWNER, SID, "%42", pid, started, THREAD, "other", "plan"))
        self.assertEqual(read(OWNER, SID, GEN)["model"], "gpt-6-luna")

    def test_late_report_read_and_cleanup_do_not_cross_registrations(self):
        old = binding(OWNER, SID)["registration"]
        self.assertTrue(register(OWNER, SID, GEN, "%42", "/dev/pts/42", 77, 123))
        self.assertFalse(report(0, OWNER, SID, "%42", 4242, 456, THREAD, "old", None, registration=old))
        self.assertTrue(self.submit())
        self.assertFalse(report(0, OWNER, SID, "%42", 4242, 456, THREAD[:-1]+"2", "wrong", None))
        self.assertIsNone(read(OWNER, SID, GEN, registration=old))
        clear_session(OWNER, SID, registration=old)
        self.assertEqual(read(OWNER, SID, GEN)["model"], "gpt-6-luna")

    def test_clear_owner_removes_protected_status(self):
        self.assertTrue(self.submit())
        clear_owner(OWNER)
        self.assertIsNone(read(OWNER, SID, GEN))

    def test_invalid_mode_is_rejected_without_inference(self):
        self.assertFalse(self.submit(mode="approval_policy:never"))
        self.assertIsNone(read(OWNER, SID, GEN))


if __name__ == "__main__":
    unittest.main()
