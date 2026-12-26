"""Synthetic checks for exact-process rollout selection and fixed fields."""
import json
import runpy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "lib"
sys.path.insert(0, str(LIB))
from codex_root_display import _event, observe_process_rollout

THREAD = "019a0000-0000-7000-8000-000000000001"


class RootDisplayParserTest(unittest.TestCase):
    def test_observer_matches_management_model_filter(self):
        import codex_root_display as observer
        import codex_root_display_store as store
        self.assertEqual(observer._MODEL.pattern, store._MODEL.pattern)
        for value in ("gpt-5.2-codex", "gpt-6[1m]", "vendor/path", "X", "a"*50):
            model, _ = _event(json.dumps({"type":"turn_context","payload":{"model":value}}))
            self.assertEqual(model, value if store._MODEL.fullmatch(value) else None)


    def test_absent_mode_stays_unknown_and_policy_effort_are_not_mode(self):
        self.assertEqual(_event(json.dumps({"type": "turn_context", "payload": {
            "model": "gpt-5.2-codex", "approval_policy": "never", "permission_mode": "plan", "effort": "high"}})),
            ("gpt-5.2-codex", None))

    def test_reads_only_rollout_fd_open_by_target_process_and_thread_in_same_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / ".codex" / "sessions" / "synthetic"
            root.mkdir(parents=True)
            path = root / f"rollout-2026-12-13-{THREAD}.jsonl"
            path.write_text("".join(json.dumps(row) + "\n" for row in (
                {"type": "session_meta", "payload": {"id": THREAD, "source": "cli"}},
                {"type": "turn_context", "payload": {"model": "gpt-5.2-codex"}},
                {"type": "response_item", "payload": {"text": "SYNTHETIC_PRIVATE_TEXT"}},
            )))
            # The child itself holds the rollout fd; unrelated files are ignored.
            code = "import os,sys,time; f=open(sys.argv[1],'rb'); print(os.getpid(),flush=True); time.sleep(5)"
            child = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE, text=True)
            try:
                pid = int(child.stdout.readline())
                stat_fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
                start = int(stat_fields[19])
                with patch.dict(os.environ, {"CODEX_HOME": str(Path(tmp) / ".codex")}):
                    got = observe_process_rollout(pid, start, baseline={})
                self.assertEqual(got[:3], (THREAD, "gpt-5.2-codex", None))
                self.assertNotIn("SYNTHETIC_PRIVATE_TEXT", repr(got))
            finally:
                child.terminate()
                child.wait(timeout=3)
                child.stdout.close()

    def test_resume_uses_only_turn_context_appended_after_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / ".codex" / "sessions" / "synthetic"
            root.mkdir(parents=True)
            path = root / f"rollout-old-{THREAD}.jsonl"
            with path.open("w") as stream:
                stream.write(json.dumps({"type": "session_meta", "payload": {"id": THREAD}}) + "\n")
                stream.write(json.dumps({"type": "turn_context", "payload": {"model": "old-model", "permission_mode": "default"}}) + "\n")
            before = path.stat()
            baseline = {(before.st_dev, before.st_ino): before.st_size}
            with path.open("a") as stream, patch.dict(os.environ, {"CODEX_HOME": str(Path(tmp) / ".codex")}):
                stream.write(json.dumps({"type": "turn_context", "payload": {"model": "new-model", "collaboration_mode": {"mode": "plan"}}}) + "\n")
                stream.flush()
                fields = Path(f"/proc/{os.getpid()}/stat").read_text().rsplit(")", 1)[1].split()
                self.assertIsNone(observe_process_rollout(os.getpid(), int(fields[19]),
                                                          expected_thread=THREAD[:-1]+"2", baseline=baseline))
                got = observe_process_rollout(os.getpid(), int(fields[19]), expected_thread=THREAD, baseline=baseline)
            self.assertEqual(got[:3], (THREAD, "new-model", "plan"))

    def test_observer_checks_the_selected_thread_on_every_poll(self):
        main = runpy.run_path(str(LIB.parent / "bin/aiza-codex-root-observe"))["main"]
        args = ["--session", "aaaaaaaaaa01", "--user", "fixture", "--", "/usr/local/bin/codex"]
        other = THREAD[:-1] + "2"
        flags = ["--no-daemon", "--sandbox", "workspace-write", "--ask-for-approval", "on-request"]
        for bad in (["--no-daemon"], [*flags[:-1], "never"], ["resume", "--last", *flags]):
            with self.assertRaises(SystemExit):
                main(args + bad)
        for command, expected in ((["resume", THREAD, *flags], THREAD), (flags, None)):
            seen, reports = [], []
            def observed(pid, starttime, *, expected_thread, baseline):
                seen.append(expected_thread)
                return (THREAD if len(seen) == 1 else other, "fixture", None)
            with patch.dict(os.environ, TMUX_PANE="%1"), patch.object(subprocess, "Popen") as popen, patch.dict(
                    main.__globals__, rollout_snapshot=lambda home: {}, _starttime=lambda pid: 5,
                    observe_process_rollout=observed, report=lambda *a: reports.append(a[-1][0])), patch.object(time, "sleep"):
                popen.return_value.poll.side_effect = [None, None, 0]
                main(args + command)
            self.assertEqual(seen, [expected, THREAD])
            self.assertEqual(reports, [THREAD])
        with self.assertRaises(SystemExit):
            main(args + ["resume", "--last", "--no-daemon"])

    def test_wrong_thread_is_unknown(self):
        self.assertIsNone(observe_process_rollout(99999999, 1, expected_thread=THREAD))


if __name__ == "__main__":
    unittest.main()
