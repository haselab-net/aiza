"""Formatting for bounded diagnostics emitted by the isolated GPU-machine smoke script."""
import json
import subprocess
import unittest

from gpu_smoke_support import format_migration_tmux_diagnostic


class SmokeDiagnosticTest(unittest.TestCase):
    def test_tmux_diagnostic_is_one_json_record_with_separate_outputs(self):
        query = subprocess.CompletedProcess(
            [], 1, "", "GPU usage: see the GPU notes\nno server running on /run/user/1027/tmux-1027/default\n")
        output = format_migration_tmux_diagnostic(query, fixture_socket_absent=True)
        self.assertNotIn("\n", output)
        record = json.loads(output)
        self.assertEqual(record["returncode"], 1)
        self.assertTrue(record["fixture_socket_absent"])
        self.assertEqual(record["stdout_repr"], "")
        self.assertIn("GPU usage", record["stderr_repr"])
        self.assertIn("no server running", record["stderr_repr"])

    def test_tmux_diagnostic_bounds_output(self):
        query = subprocess.CompletedProcess([], 255, "x" * 400, "y" * 400)
        record = json.loads(format_migration_tmux_diagnostic(query, fixture_socket_absent=False))
        self.assertEqual(len(record["stdout_repr"]), 200)
        self.assertEqual(len(record["stderr_repr"]), 240)
        self.assertFalse(record["fixture_socket_absent"])


if __name__ == "__main__":
    unittest.main()
