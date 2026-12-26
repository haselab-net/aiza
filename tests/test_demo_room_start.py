"""A demo room's per-person starter and entrypoint (docker/room). Why this
test: (1) the starter takes a lock (fd 9) while it starts the person's
backend; a backend that inherits that fd holds the lock for as long as it
runs, and then every later connection of that person -- any two of the page's
requests at once -- waits at flock forever (2026-11-28: the room's page never
finished opening: the lock bar stayed, the start screen did not switch to the
demo's agent, nothing could be made). (2) the work tree needs its store in
the room (else "the work tree does not run on this host"). Both are shell
run only inside the room's image, so they are read here as text; the real
check on the demo host is docker/demo-host/aiza-demo-check.

    python3 -m unittest discover -s tests -v
"""
import re
import unittest
from pathlib import Path

ROOM = Path(__file__).resolve().parent.parent / "docker" / "room"


class RoomStartTest(unittest.TestCase):
    def test_the_backend_does_not_keep_the_start_lock(self):
        s = (ROOM / "start-backend").read_text()
        self.assertIn("flock 9", s)
        self.assertIn(') 9>"/run/aiza-room-lock/', s)
        launch = [l for l in s.splitlines() if "/usr/local/sbin/aiza-backend" in l and l.rstrip().endswith("&")]
        self.assertEqual(len(launch), 1, launch)
        self.assertRegex(launch[0], r"9>&-\s*&\s*$")

    def test_the_room_runs_the_work_trees_store(self):
        s = (ROOM / "entrypoint.sh").read_text()
        self.assertTrue(re.search(r"^/usr/local/sbin/aiza-start-tree-store .*&$", s, re.M))


class AgentStatusRuleTest(unittest.TestCase):
    def test_the_demo_agent_is_told_to_end_with_a_status_line(self):
        # Without it every reply was "要判断 (no line)": the list's mark but no
        # card to answer (2026-11-28, the user).
        s = (ROOM.parent / "box" / "agent-turn.py").read_text()
        # the rule goes in always; the work tree's only where the room has one (2026-11-29)
        self.assertIn("system_prompt=system_prompt()", s)
        self.assertIn("return STATUS_RULE + (TREE_RULE if os.environ.get(\"AIZA_TREE\") else \"\")", s)
        self.assertIn("状態: 要判断 — ", s)
        self.assertIn("状態: 済み — ", s)


if __name__ == "__main__":
    unittest.main()
