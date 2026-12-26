"""root の会話の @ のファイル名の候補 (2026-12-15, 担当; 漏洩対策's 4 conditions and the audit).

The names come from the root chat's own aiza-chat-relay (files.sock), never from a root terminal:
its folder is where it was started, strictly below /root, opened from "/" by fd without a link or a mount;
this browser's root window (unlock_key + generation) is asked before the walk and before the answer;
key places and odd names are left out; limits on depth, count, time and one at a time; 30 s per window,
dropped when it closes. The backend asks only for the owner's own root chat, with AIZA_ROOT_AT_FILES=1.

    python3 -m unittest tests.test_root_at_files -v
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

_path = str(Path(__file__).resolve().parent.parent / "bin" / "aiza-chat-relay")
_spec = importlib.util.spec_from_loader("aiza_chat_relay_files",
                                        importlib.machinery.SourceFileLoader("aiza_chat_relay_files", _path))
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)


def tree(top, names):
    for n in names:
        p = os.path.join(top, n)
        if n.endswith("/"):
            os.makedirs(p, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").close()


class TopTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "work", "proj"))

    def test_only_strictly_below_root(self):
        got = R.files_top(self.root + "/work/proj", root=self.root)
        self.assertIsNotNone(got)
        os.close(got[0])
        self.assertEqual(got[1], self.root + "/work/proj")
        for bad in (self.root, self.root + "/", "/", "", None, "work", self.root + "/../x",
                    self.root + "/work/../work", self.root + "/nothere", self.root + "x/work", "/etc"):
            self.assertIsNone(R.files_top(bad, root=self.root), bad)

    def test_a_link_on_the_way_is_not_followed(self):
        os.symlink(self.root + "/work", self.root + "/ln")
        self.assertIsNone(R.files_top(self.root + "/ln/proj", root=self.root))
        os.symlink("/etc", self.root + "/work/etc")
        self.assertIsNone(R.files_top(self.root + "/work/etc", root=self.root))

    def test_a_keys_place_itself_is_no_top(self):
        # 監査: a conversation started in /root/.ssh would offer the names in it
        for rel in (".ssh", ".ssh/sub", "work/.gnupg", ".codex", ".config/gcloud", ".config/gcloud/x",
                    ".local/share/keyrings", ".config/gh", "work/kubeconfig", "my_secret_dir"):
            os.makedirs(os.path.join(self.root, rel), exist_ok=True)
            self.assertIsNone(R.files_top(self.root + "/" + rel, root=self.root), rel)
        for rel in (".config", ".local/share", "work/proj"):
            os.makedirs(os.path.join(self.root, rel), exist_ok=True)
            got = R.files_top(self.root + "/" + rel, root=self.root)
            self.assertIsNotNone(got, rel)
            os.close(got[0])

    def test_a_mount_below_root_is_not_entered(self):
        real = os.fstat
        mounted = self.root + "/work/proj"

        def fake(fd):
            st = real(fd)
            if os.readlink(f"/proc/self/fd/{fd}") == mounted:
                return os.stat_result((st.st_mode, st.st_ino, st.st_dev + 1) + tuple(st)[3:])
            return st
        with patch.object(R.os, "fstat", fake):
            self.assertIsNone(R.files_top(mounted, root=self.root))
            got = R.files_top(self.root + "/work", root=self.root)
        self.assertIsNotNone(got)
        os.close(got[0])


class WalkTest(unittest.TestCase):
    def setUp(self):
        self.top = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top, True)
        self.fd = os.open(self.top, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)

    def walk(self, **kw):
        return sorted(R.files_walk(self.fd, time.monotonic() + 5, **kw))

    def test_names_only_and_the_key_places_left_out(self):
        tree(self.top, ["README.md", "src/main.py", "src/lib/util.py", "node_modules/x/i.js", ".git/config",
                        ".ssh/id_ed25519", ".gnupg/x", ".aws/config", ".docker/config.json", ".netrc",
                        ".config/gh/hosts.yml", ".config/other/a", "server.key", "cert.pem", "id_rsa",
                        ".env", ".env.local", "credentials.json", "my_secret.txt", "keep.txt"])
        self.assertEqual(self.walk(), [".config/", ".config/other/", ".config/other/a", "README.md", "keep.txt",
                                       "src/", "src/lib/", "src/lib/util.py", "src/main.py"])

    def test_the_added_key_places(self):
        # 監査
        tree(self.top, [".codex/auth.json", ".config/gcloud/credentials.db", ".local/share/keyrings/login.keyring",
                        ".local/share/other/a", "kubeconfig", "prod.kubeconfig", "keep.txt"])
        self.assertEqual(self.walk(), [".config/", ".local/", ".local/share/", ".local/share/other/",
                                       ".local/share/other/a", "keep.txt"])

    def test_from_a_top_below_root_the_path_counts_from_root(self):
        # a conversation in /root/.config: its gcloud is still /root/.config/gcloud
        tree(self.top, ["gcloud/credentials.db", "gh/hosts.yml", "other/a"])
        got = sorted(R.files_walk(self.fd, time.monotonic() + 5, base=".config/"))
        self.assertEqual(got, ["other/", "other/a"])

    def test_links_and_odd_names(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        tree(outside, ["hidden.txt"])
        os.symlink(outside, os.path.join(self.top, "out"))
        os.symlink(os.path.join(outside, "hidden.txt"), os.path.join(self.top, "h.txt"))
        tree(self.top, ["ok.txt", "bad\nname", "esc\x1b[31m", "rtl‮txt", "x" * 250 + ".txt"])
        self.assertEqual(self.walk(), ["ok.txt", "x" * 250 + ".txt"])

    def test_depth_count_and_time_are_limited(self):
        tree(self.top, ["a/b/c/d/e.txt"])
        self.assertEqual(self.walk(max_depth=2), ["a/", "a/b/"])
        tree(self.top, [f"big/{i:04d}" for i in range(500)])
        self.assertLessEqual(len(self.walk(max_seen=60)), 60)
        self.assertEqual(R.files_walk(self.fd, time.monotonic() - 1), [])

    def test_a_folder_swapped_for_a_link_while_open_is_not_followed(self):
        """The walk holds the folder's fd: putting a link where it was does not lead elsewhere."""
        tree(self.top, ["sub/mine.txt"])
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        tree(outside, ["theirs.txt"])
        fd = os.open(os.path.join(self.top, "sub"), os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        os.rename(os.path.join(self.top, "sub"), os.path.join(self.top, "gone"))
        os.symlink(outside, os.path.join(self.top, "sub"))
        self.assertEqual(R.files_walk(fd, time.monotonic() + 5), ["mine.txt"])
        self.assertNotIn("sub/theirs.txt", self.walk())

    def test_the_match_is_as_the_backends(self):
        files = ["a/", "a/readme.md", "readme.md", "src/", "src/read.py", "b.txt"]
        self.assertEqual(R.files_match(files, ""), ["a/", "b.txt", "readme.md", "src/"])
        got = R.files_match(files, "rea")
        self.assertEqual(set(got), {"readme.md", "a/readme.md", "src/read.py"})
        self.assertEqual(len(R.files_match([f"f{i}" for i in range(99)], "f")), 40)


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        tree(self.root, ["work/a.txt", "work/b/c.txt"])
        self.top = R.files_top(self.root + "/work", root=self.root)
        self.addCleanup(os.close, self.top[0])
        self.asked = []
        self.answers = []
        self.f = R.Files("alice", os.getuid(), self.top, authz=self.authz)

    def authz(self, user, key, gen):
        self.asked.append((user, key, gen))
        return self.answers.pop(0) if self.answers else True

    def req(self, q="", gen="g1", top=None, key="k1"):
        return {"q": q, "top": self.top[1] if top is None else top, "unlock_key": key, "generation": gen}

    def test_asked_before_and_after_with_this_browsers_key(self):
        self.assertEqual(self.f.answer(self.req()), {"files": ["a.txt", "b/"]})
        self.assertEqual(self.asked, [("alice", "k1", "g1")] * 2)

    def test_closed_before_or_during_gives_nothing_and_drops_the_names(self):
        self.answers = [False]
        self.assertEqual(self.f.answer(self.req()), {"files": [], "locked": True})
        self.assertIsNone(self.f.cache)
        self.answers = [True, False]                      # closed while walking
        self.assertEqual(self.f.answer(self.req()), {"files": [], "locked": True})
        self.assertIsNone(self.f.cache)

    def test_kept_per_window_and_walked_anew_for_another(self):
        self.f.answer(self.req())
        first = self.f.cache
        tree(self.root, ["work/new.txt"])
        self.assertEqual(self.f.answer(self.req("new"))["files"], [])          # same window: 30 s memory
        self.assertEqual(self.f.answer(self.req("new", gen="g2"))["files"], ["new.txt"])
        self.assertIsNot(self.f.cache, first)
        self.f.drop()
        self.assertIsNone(self.f.cache)

    def test_another_folder_or_a_bad_request_gives_nothing(self):
        self.assertEqual(self.f.answer(self.req(top=self.root)), {"files": []})
        self.assertEqual(self.f.answer(self.req(top=self.root + "/work/b")), {"files": []})
        for bad in ({}, {"q": ""}, dict(self.req(), extra=1), dict(self.req(), q=5), dict(self.req(), key=""),
                    dict(self.req(), unlock_key=""), dict(self.req(), generation=""), dict(self.req(), q="a\nb"),
                    dict(self.req(), q="x" * 201), "text", None):
            self.assertEqual(self.f.answer(bad), {"error": "bad request"}, bad)
        self.assertEqual(self.asked, [])
        none = R.Files("alice", os.getuid(), None, authz=self.authz)          # not below /root when started
        self.assertEqual(none.answer(self.req()), {"files": []})

    def test_one_walk_at_a_time(self):
        self.f.lock.acquire()
        try:
            self.assertEqual(self.f.answer(self.req()), {"files": [], "busy": True})
        finally:
            self.f.lock.release()

    def test_the_socket_answers_only_its_user(self):
        a, b = socket.socketpair()
        a.sendall((json.dumps(self.req()) + "\n").encode())
        threading.Thread(target=self.f.serve, args=(b,)).start()
        a.settimeout(5)
        self.assertEqual(json.loads(a.makefile("rb").readline()), {"files": ["a.txt", "b/"]})
        a.close()
        other = R.Files("alice", os.getuid() + 1, self.top, authz=self.authz)
        a, b = socket.socketpair()
        a.sendall((json.dumps(self.req()) + "\n").encode())
        t = threading.Thread(target=other.serve, args=(b,))
        t.start()
        t.join(5)
        a.settimeout(2)
        try:
            got = a.recv(100)
        except ConnectionResetError:          # closed with our line unread: no answer either
            got = b""
        self.assertEqual(got, b"")
        a.close()

    def test_an_unlockd_not_roots_is_not_believed(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "u.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        srv.listen(1)
        self.addCleanup(srv.close)

        def serve():
            c, _ = srv.accept()
            with c:
                c.recv(4096)
                c.sendall(b'{"ok": true, "authorized": true}\n')
        threading.Thread(target=serve, daemon=True).start()
        self.assertFalse(R.window_authz("alice", "k", "g", connect=path))


_backend = None


def backend():
    global _backend
    if _backend is None:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_shared_search import load_backend
        _backend = load_backend()
    return _backend


class BackendRootAtFilesTest(unittest.TestCase):
    SID = "rrrrrrrrrr01"

    def setUp(self):
        self.B = B = backend()
        self.meta = {"preset": "root-shell", "launch": "claude", "tmux_location": "root", "cwd": "/root/work"}
        self.sent = []
        self.reply = {"files": ["a.txt", "b/"]}
        self.snap = {"tier": "root", "generation": "g" * 48, "expires_at": int(time.time()) + 600}
        self.still = True
        self.relay_calls = 0
        p = [patch.object(B, "ROOT_AT_FILES", True),
             patch.object(B, "load_meta", lambda sid: self.meta),
             patch.object(B, "spawn_kind_of", lambda sid: "root"),
             patch.object(B, "chat_is", lambda sid: True),
             patch.object(B, "chat_root", lambda sid: Path("/run/aigw-root-chat/u") / sid),
             patch.object(B, "_unlock_window_snapshot", lambda tier: self.snap if tier == "root" else None),
             patch.object(B, "_window_still_authorized", lambda tier, gen: self.still and tier == "root"),
             patch.object(B, "_chat_root_sock", self.sock)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)
        B._REQ.unlock_key = "browser-key"
        self.addCleanup(lambda: [delattr(B._REQ, n) for n in ("unlock_key", "talkto_relay") if hasattr(B._REQ, n)])

    def sock(self, sid, name, timeout=10):
        self.assertEqual(name, "files.sock")
        self.relay_calls += 1
        a, b = socket.socketpair()

        def answer():
            with b:
                self.sent.append(json.loads(b.makefile("rb").readline()))
                b.sendall((json.dumps(self.reply) + "\n").encode())
        threading.Thread(target=answer, daemon=True).start()
        return a

    def test_the_owners_root_chat_with_this_browsers_window(self):
        self.assertEqual(self.B.at_files(self.SID, "a"), ["a.txt", "b/"])
        self.assertEqual(self.sent, [{"q": "a", "top": "/root/work", "unlock_key": "browser-key",
                                      "generation": "g" * 48}])

    def test_off_until_the_per_browser_windows_are_in(self):
        with patch.object(self.B, "ROOT_AT_FILES", False):
            self.assertEqual(self.B.at_files(self.SID, ""), [])
        self.assertEqual(self.relay_calls, 0)

    def test_not_chosen_or_root_itself_or_not_the_owners_gives_nothing(self):
        for k, v in (("cwd", None), ("cwd", "/root"), ("cwd", "/root/"), ("cwd", "/"), ("cwd", "/etc"),
                     ("cwd", "/root/../etc"), ("cwd", "work"), ("read_only", True), ("share_mode", "read"),
                     ("remote_owner", "bob"), ("archived", True), ("owner", "someone-else"), ("launch", "codex")):
            m = dict(self.meta)
            m[k] = v
            self.meta = m
            self.assertEqual(self.B.at_files(self.SID, ""), [], (k, v))
            self.meta = {"preset": "root-shell", "launch": "claude", "tmux_location": "root", "cwd": "/root/work"}
        with patch.object(self.B, "chat_is", lambda sid: False):               # the TUI: no relay to ask
            self.assertEqual(self.B.at_files(self.SID, ""), [])
        self.B._REQ.talkto_relay = True
        self.assertEqual(self.B.at_files(self.SID, ""), [])
        self.assertEqual(self.relay_calls, 0)

    def test_no_window_of_this_browser_is_locked(self):
        self.snap = None
        with self.assertRaises(self.B.UnlockRequired):
            self.B.at_files(self.SID, "")
        self.assertEqual(self.relay_calls, 0)

    def test_closed_while_asking_is_locked(self):
        self.reply = {"files": [], "locked": True}
        with self.assertRaises(self.B.UnlockRequired):
            self.B.at_files(self.SID, "")
        self.reply = {"files": ["a.txt"]}
        self.still = False
        with self.assertRaises(self.B.UnlockRequired):
            self.B.at_files(self.SID, "")

    def test_the_relays_names_are_checked(self):
        self.reply = {"files": ["ok.txt", "/etc/passwd", "../up", "a/../../b", "esc\x1b[0m", "", 5, "d/"]}
        self.assertEqual(self.B.at_files(self.SID, ""), ["ok.txt", "d/"])
        self.reply = {"files": "nope"}
        self.assertEqual(self.B.at_files(self.SID, ""), [])

    def test_a_closed_socket_is_locked_and_a_gone_relay_nothing(self):
        def closed(*a, **k):
            raise self.B.ChatNotSent("x")

        def gone(*a, **k):
            raise self.B.ChatGone("x")
        with patch.object(self.B, "_chat_root_sock", closed), self.assertRaises(self.B.UnlockRequired):
            self.B.at_files(self.SID, "")
        with patch.object(self.B, "_chat_root_sock", gone):
            self.assertEqual(self.B.at_files(self.SID, ""), [])


if __name__ == "__main__":
    unittest.main()
