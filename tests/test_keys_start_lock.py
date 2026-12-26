"""keyshare_prepare's server start must never hang the backend (2026-12-14,
the deployment notes): a start that failed once used to call _keys_forward
while holding _keys_lock (not reentrant), so the request hung for good and
every later start of that user, on every keyshare machine, waited behind it.
The machine is faked here (no ssh). Checked:
  - a start that keeps failing gives up by its deadline with the reason, and
    _keys_forward (which takes _keys_lock) still works afterwards;
  - a start that hangs on one machine does not hold up another machine;
  - a second start on the machine that hangs is refused after KEYS_START_WAIT,
    not left waiting.

    python3 -m unittest tests.test_keys_start_lock -v
"""
import threading
import time
import unittest
from unittest import mock

from test_shared_search import B


class KeysStartLockTest(unittest.TestCase):
    def setUp(self):
        self.up = set()
        self.hang = threading.Event()
        self.forward_calls = 0
        real_sleep = time.sleep

        def forward(machine):     # what _keys_forward does with the lock: take it briefly
            with B._keys_lock:
                self.forward_calls += 1

        def start(machine, pw, timeout=90):
            if machine == "m-fail":
                raise RuntimeError(f"{machine}: could not start (rc=41)")
            if machine == "m-hang":
                self.hang.wait(30)
                raise RuntimeError(f"{machine}: hung")
            self.up.add(machine)

        patches = [
            mock.patch.object(B, "_keyshare_open", lambda: "pw"),
            mock.patch.object(B, "_keys_migrate", lambda m: None),
            mock.patch.object(B, "_keys_seed", lambda m: None),
            mock.patch.object(B, "_keys_forward", forward),
            mock.patch.object(B, "keyshare_desktop", lambda m: False),
            mock.patch.object(B, "_keys_server_up", lambda m: m in self.up),
            mock.patch.object(B, "_keys_share_ok", lambda m: True),
            mock.patch.object(B, "_keys_start_server", start),
            mock.patch.object(B, "_keys_servers_mark", lambda up: None),
            mock.patch.object(B, "keys_unc", lambda: "//share"),
            mock.patch.object(B, "KEYS_SERVER_START_TIMEOUT", 5),
            mock.patch.object(B, "KEYS_START_WAIT", 1),
            mock.patch.object(B, "_keys_start_note", lambda *a, **k: None),
            mock.patch.object(B.time, "sleep", lambda s: real_sleep(min(s, 0.05))),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.hang.set)
        B._keys_start_locks.clear()

    def run_bg(self, machine):
        out = {}

        def go():
            try:
                out["ok"] = B.keyshare_prepare(machine)
            except RuntimeError as e:
                out["err"] = str(e)
        t = threading.Thread(target=go, daemon=True)
        t.start()
        return t, out

    def test_failing_start_gives_up_and_lock_stays_free(self):
        t, out = self.run_bg("m-fail")
        t.join(10)
        self.assertFalse(t.is_alive(), "keyshare_prepare hung after a failed start")
        self.assertIn("rc=41", out.get("err", ""))
        self.assertIn("gave up", out["err"])
        self.assertGreater(self.forward_calls, 1)            # retried, forward re-made each time
        self.assertTrue(B._keys_lock.acquire(timeout=1))     # not left held
        B._keys_lock.release()
        self.assertEqual(B.keyshare_prepare("m-ok"), "//share")   # the user can start again

    def test_hang_on_one_machine_does_not_hold_another(self):
        t, _ = self.run_bg("m-hang")
        time.sleep(0.2)
        t0 = time.time()
        self.assertEqual(B.keyshare_prepare("m-ok"), "//share")
        self.assertLess(time.time() - t0, 2)

    def test_second_start_on_hanging_machine_is_refused_quickly(self):
        t, _ = self.run_bg("m-hang")
        time.sleep(0.2)
        t0 = time.time()
        with self.assertRaises(RuntimeError) as cm:
            B.keyshare_prepare("m-hang")
        self.assertIn("ほかの要求", str(cm.exception))
        self.assertLess(time.time() - t0, 3)


if __name__ == "__main__":
    unittest.main()
