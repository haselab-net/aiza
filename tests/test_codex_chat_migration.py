"""The root migration preserves ended Codex sessions and only switches idle live sessions."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from test_shared_search import B


DEV = Path("/devbox-test")
HOST = Path("/host-test")
MAIL = Path("/mail-test")
STOPPED_DEV = "a00000000001"
STOPPED_HOST = "a00000000002"
IDLE = "a00000000003"
BUSY = "a00000000004"
EMAIL = "a00000000005"
ROOT = "a00000000006"
THREAD = "01234567-89ab-cdef-0123-456789abcdef"


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.paths = {
            STOPPED_DEV: DEV, STOPPED_HOST: HOST, IDLE: DEV, BUSY: DEV, EMAIL: MAIL, ROOT: HOST,
        }
        self.meta = {
            STOPPED_DEV: {"preset": "codex-tui", "stopped": True, "archived": True, "ended_ts": 3},
            STOPPED_HOST: {"preset": "host-shell", "tmux_location": "host", "launch": "codex", "stopped": True},
            IDLE: {"preset": "codex-tui", "stopped": False},
            BUSY: {"preset": "codex-tui", "stopped": False},
            EMAIL: {"preset": "mail-shell", "tmux_location": "host", "launch": "codex", "stopped": True},
            ROOT: {"preset": "root-shell", "tmux_location": "root", "launch": "codex", "stopped": True},
        }
        self.chats = set()
        self.watch = Mock(side_effect=lambda location, command: SimpleNamespace(
            returncode=0, stdout="› Ask Codex\n  100% context left\n"))
        self.stop = Mock()
        self.create = Mock()
        self.scope = patch.multiple(
            B, SESSIONS_DIR=DEV, HOST_SESSIONS_DIR=HOST, CODEX_CHAT_BIN=__file__,
            iter_session_dirs=lambda: (self.paths[sid] / sid for sid in self.paths),
            session_dir=lambda sid: self.paths[sid] / sid,
            load_meta=lambda sid: dict(self.meta[sid]) if sid in self.meta else None,
            save_meta=lambda sid, meta: self.meta.update({sid: dict(meta)}),
            chat_is=self.chats.__contains__, chat_record_add=self.chats.add,
            spawn_kind_of=lambda sid: "devbox" if self.paths[sid] == DEV else None,
            _codex_conv_of=lambda sid: THREAD,
            list_tmux_sessions=lambda strict: {IDLE, BUSY},
            list_host_tmux_sessions=lambda strict: set(),
            _runtime_busy=lambda sid: sid == BUSY,
            _ask_open_closable=lambda sid: [],
            tmux_query=self.watch, stop_session=self.stop, create_session=self.create,
        )
        self.scope.start()
        self.addCleanup(self.scope.stop)

    def test_candidates_and_one_stopped_trial(self):
        self.assertEqual(B._codex_migration_candidates(), [STOPPED_DEV, STOPPED_HOST, IDLE, BUSY])
        self.assertEqual(B._codex_migrate_chat(STOPPED_DEV), "switched")
        self.assertEqual(self.meta[STOPPED_DEV], {
            "preset": "codex-chat", "chat": True, "stopped": True, "archived": True, "ended_ts": 3})
        self.assertIn(STOPPED_DEV, self.chats)
        self.assertEqual(B._codex_migrate_chat(STOPPED_DEV), "skipped")
        self.assertEqual(B._codex_migrate_chat(STOPPED_HOST), "switched")
        self.assertIn(STOPPED_HOST, self.chats)
        self.assertTrue(self.meta[STOPPED_HOST]["stopped"])
        self.assertTrue(self.meta[STOPPED_HOST]["chat"])
        self.assertEqual(B._codex_migrate_chat(STOPPED_HOST), "skipped")
        self.stop.assert_not_called()
        self.create.assert_not_called()

    def test_stopped_session_without_a_codex_thread_converts_without_starting(self):
        with patch.object(B, "_codex_conv_of", return_value=None):
            for sid in (STOPPED_DEV, STOPPED_HOST):
                with self.subTest(sid=sid):
                    self.assertEqual(B._codex_migrate_chat(sid), "switched")
                    self.assertTrue(self.meta[sid]["stopped"])
                    self.assertTrue(self.meta[sid]["chat"])
            self.assertEqual(B._codex_migrate_chat(IDLE), "failed")
        self.assertTrue(self.meta[STOPPED_DEV]["archived"])
        self.stop.assert_not_called()
        self.create.assert_not_called()

    def test_retries_stopped_chat_after_metadata_write_fails(self):
        with patch.object(B, "save_meta", side_effect=OSError):
            for sid in (STOPPED_DEV, STOPPED_HOST):
                self.assertEqual(B._codex_migrate_chat(sid), "failed")
                self.assertIn(sid, self.chats)
        for sid in (STOPPED_DEV, STOPPED_HOST):
            self.assertEqual(B._codex_migrate_chat(sid), "switched")
            self.assertTrue(self.meta[sid]["chat"])
        self.stop.assert_not_called()
        self.create.assert_not_called()

    def test_live_busy_and_excluded_sessions_are_skipped(self):
        for sid in (BUSY, EMAIL, ROOT):
            self.assertEqual(B._codex_migrate_chat(sid), "skipped")
        self.watch.assert_not_called()
        self.stop.assert_not_called()
        self.create.assert_not_called()
        self.assertEqual(B._codex_migrate_chat(IDLE), "switched")
        self.stop.assert_called_once_with(IDLE)
        self.create.assert_called_once_with("codex-chat", None, cwd=None, resume=THREAD,
                                            replace_session=IDLE, _attach=None, skip_permissions=True)

    def test_uncertain_liveness_or_busy_screen_is_skipped(self):
        with patch.object(B, "list_tmux_sessions", return_value=None):
            self.assertEqual(B._codex_migrate_chat(STOPPED_DEV), "skipped")
        self.watch.side_effect = None
        self.watch.return_value = SimpleNamespace(returncode=0, stdout="› Ask Codex\n  esc to interrupt\n")
        self.assertEqual(B._codex_migrate_chat(IDLE), "skipped")
        self.stop.assert_not_called()
        self.create.assert_not_called()

    def test_route_requires_root_cli_and_never_returns_metadata(self):
        handler = SimpleNamespace(path="/codex-chat-migration", headers={}, _on_behalf_of=lambda: None,
                                  _json=lambda status, body: (status, body), _read_json_body=lambda: {"dry_run": True})
        with patch.object(B, "_REQ", SimpleNamespace()), patch.object(B, "_root_cli_ok", return_value=False):
            self.assertEqual(B.Handler._do_POST(handler), (403, {"error": "forbidden"}))
        with patch.object(B, "_REQ", SimpleNamespace()), patch.object(B, "_root_cli_ok", return_value=True):
            self.assertEqual(B.Handler._do_POST(handler), (200, {"ids": [STOPPED_DEV, STOPPED_HOST, IDLE, BUSY]}))
            handler._read_json_body = lambda: {"id": STOPPED_DEV}
            self.assertEqual(B.Handler._do_POST(handler), (200, {"result": "switched"}))


class MigrationCliTest(unittest.TestCase):
    def setUp(self):
        self.main = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/aiza-codex-chat-migrate"))["main"]

    def test_dry_run_and_single_id_print_only_counts_and_ids(self):
        request = Mock(side_effect=[{"ids": [STOPPED_DEV]}, {"result": "switched"}])
        env = self.main.__globals__
        with patch.dict(env, {"request": request, "KEY_PATH": Mock(read_text=lambda: "test")}), \
                patch.object(env["os"], "geteuid", return_value=0), patch.object(env["pwd"], "getpwnam"):
            for args, expected in ((["--dry-run"], f"対象 1\n{STOPPED_DEV}\n"),
                                   (["--id", STOPPED_DEV], f"切り替えた 1\n{STOPPED_DEV}\n飛ばした 0\n失敗 0\n")):
                output = io.StringIO()
                with patch("sys.argv", ["migration", "--user", "test-user", *args]), redirect_stdout(output):
                    self.assertEqual(self.main(), 0)
                self.assertEqual(output.getvalue(), expected)
        self.assertEqual([call.args[2] for call in request.call_args_list],
                         [{"dry_run": True}, {"id": STOPPED_DEV}])
