"""Codex usage counts only token_count counters from the rollout."""
import json
from importlib.machinery import SourceFileLoader
import importlib.util
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

COLLECTOR_PATH = Path(__file__).parents[1] / "bin" / "aiza-usage-collect"
spec = importlib.util.spec_from_loader("aiza_usage_collect", SourceFileLoader("aiza_usage_collect", str(COLLECTOR_PATH)))
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)


def record(kind, payload):
    return json.dumps({"type": kind, "payload": payload}) + "\n"


class CodexUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.sid = "cdx000000001"
        (self.root / self.sid).mkdir()
        self.saved = B.session_dir
        B.session_dir = lambda sid: self.root / sid

    def tearDown(self):
        B.session_dir = self.saved
        self.tmp.cleanup()

    def test_cumulative_token_counts_are_added_once_without_reading_text(self):
        p = self.root / "rollout.jsonl"
        p.write_text(
            record("turn_context", {"model": "gpt-6-luna"})
            + record("response_item", {"type": "message", "content": [{"text": "untrusted content"}]})
            + record("event_msg", {"type": "token_count", "info": {"total_token_usage": {
                "input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 30,
                "reasoning_output_tokens": 7}}})
            + record("event_msg", {"type": "token_count", "info": {"total_token_usage": {
                "input_tokens": 160, "cached_input_tokens": 50, "output_tokens": 45,
                "reasoning_output_tokens": 9}}})
        )
        B._consume_codex_usage(self.sid, p)
        B._consume_codex_usage(self.sid, p)
        data = json.loads((self.root / self.sid / "usage.json").read_text())
        row = data["by_model"]["gpt-6-luna"]
        self.assertEqual((row["input"], row["cached_input"], row["output"], row["reasoning_output"]),
                         (160, 50, 45, 9))
        self.assertEqual(B.usage_summary(self.sid)["tokens"], 205)

    def test_root_collector_keeps_claude_and_codex_breakdown(self):
        self.assertEqual(B.usage_cost({"gpt-6-luna": {"input": 1_000_000, "cached_input": 600_000,
                                                       "output": 20_000}}), 0.056)
        stats = collector.tokens_and_cost({
            "claude-opus-5-5": {"input": 100, "output": 1000, "cache_read": 50},
            "gpt-6-luna": {"input": 1_000_000, "cached_input": 600_000,
                           "output": 20_000, "reasoning_output": 5_000},
        })
        self.assertEqual((stats["claude_tokens"], stats["codex_tokens"], stats["tokens"]),
                         (1150, 1_020_000, 1_021_150))
        self.assertEqual(stats["codex_cost"], 0.056)
        self.assertEqual(stats["cost"], round(stats["claude_cost"] + stats["codex_cost"], 4))

    def test_root_chat_relay_counts_token_usage_deltas_per_turn(self):
        binding = ["a" * 32, "thread_123456"]
        st = {"codex_usage_binding": binding}
        old_conv = B._codex_conv_of
        B._codex_conv_of = lambda sid: None
        try:
            def notice(turn, inp, cached, out, reasoning):
                B._codex_chat_usage_line(self.sid, st, {
                    "usage_run": binding[0], "session_id": binding[1], "request_id": None,
                    "turn_id": turn, "model": "gpt-6-luna", "windows": [], "context": None, "limit": None,
                    "token_usage": {"input_tokens": inp, "cached_input_tokens": cached,
                                    "output_tokens": out, "reasoning_output_tokens": reasoning},
                })
            notice("1", 100, 10, 20, 5)
            notice("1", 100, 10, 20, 5)
            notice("1", 150, 20, 25, 6)
            notice("2", 50, 10, 10, 2)
        finally:
            B._codex_conv_of = old_conv
        row = json.loads((self.root / self.sid / "usage.json").read_text())["by_model"]["gpt-6-luna"]
        self.assertEqual((row["input"], row["cached_input"], row["output"], row["reasoning_output"]),
                         (200, 30, 35, 8))


if __name__ == "__main__":
    unittest.main()
