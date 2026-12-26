"""🧳 段3a 同期 through aiza-gateway (the deployment notes; the 漏洩対策 audit): a PC is
added and taken off only on the person's own page (cookie and Origin); its key is shown once, kept as sha256
only, read before the list's body, five wrong ones stop the device; the list goes to the person's own backend
with the device and comes back as text lines; a receiver for what is wanted is made for that device; what
arrives is put in (/movein/sync/apply) only after its sha256 is the one sent; manifest, apply and forget are
never a client's; the key is in no log line.

    python3 -m unittest tests.test_gateway_sync -v
"""
import contextlib
import getpass
import hashlib
import http.client
import io
import json
import socketserver
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import load_gateway
from test_gateway_session import Clock

G = load_gateway()
ME = getpass.getuser()


class FakeBackend(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, seen, answers):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def address_string(self):
                return "backend"

            def answer(self, obj, status=200):
                out = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_GET(self):
                if self.path.startswith("/movein/sync/down-file"):
                    seen.append((self.path, dict(self.headers), b""))
                    out = answers.get("file", b"aiza a\n")
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                    return
                self.answer({"ok": True})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                seen.append((self.path, dict(self.headers), body))
                if self.path.startswith("/movein/sync/manifest"):
                    return self.answer(answers.get("manifest") or {"want": [], "say": ["同じ物 3"]})
                if self.path.startswith("/movein/receive"):
                    sha = "0" * 64 if answers.get("bad_sha") else hashlib.sha256(body).hexdigest()
                    return self.answer({"id": "x", "files": 1, "sha256": sha})
                if self.path.startswith("/movein/sync/apply"):
                    return self.answer({"say": "入れた物 1"})
                self.answer({"ok": True})
        super().__init__(path, H)


class GatewaySyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "secret").write_bytes(b"s" * 32)
        names = ("COOKIE_SECRET_FILE", "SESSION_STORE_PATH", "SESSION_STORE_LOCK_PATH", "time", "backend_socket_path_for",
                 "SYNC_PATH")
        self.saved = {k: getattr(G, k) for k in names}
        self.saved_unlocked = G.Handler._box_view_unlocked
        self.unlocked = True
        G.Handler._box_view_unlocked = lambda h, user: self.unlocked
        G.COOKIE_SECRET_FILE = str(d / "secret")
        G.SESSION_STORE_PATH = d / "sessions.json"
        G.SESSION_STORE_LOCK_PATH = d / ".lock"
        G.SYNC_PATH = d / "movein-sync.json"
        G.time = Clock()
        G._movein.clear()
        G._movein_ips.clear()
        self.seen, self.answers = [], {}
        self.backend = FakeBackend(str(d / "me.sock"), self.seen, self.answers)
        threading.Thread(target=self.backend.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        G.backend_socket_path_for = lambda user: self.backend.server_address
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.cookie, _ = G.make_session_cookie(ME)
        self.err = io.StringIO()
        self.redirect = contextlib.redirect_stderr(self.err)
        self.redirect.__enter__()

    def tearDown(self):
        self.redirect.__exit__(None, None, None)
        self.server.shutdown()
        self.server.server_close()
        self.backend.shutdown()
        self.backend.server_close()
        for k, v in self.saved.items():
            setattr(G, k, v)
        G.Handler._box_view_unlocked = self.saved_unlocked
        G._movein.clear()
        G._movein_ips.clear()
        self.tmp.cleanup()

    def req(self, path, body=b"", headers=None, method="POST", text=False):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.putrequest(method, G.BASE_PATH + path, skip_accept_encoding=True)
        h = {"Content-Length": str(len(body))} if method == "POST" else {}
        h.update(headers or {})
        for k, v in h.items():
            if v is not None:
                c.putheader(k, v)
        c.endheaders()
        if body:
            c.send(body)
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, (raw.decode() if text else json.loads(raw or b"{}"))

    def page(self, path, obj, origin=None, cookie=True):
        h = {"Origin": origin if origin is not None else f"https://{self.host}", "Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = f"{G.SESSION_COOKIE}={self.cookie}"
        return self.req(path, json.dumps(obj).encode(), h)

    def manifest(self, dev, key, body=b"V\t1\nF\t" + b"a" * 64 + b"\t3\tCLAUDE.md\n", ip="192.0.2.1"):
        return self.req(f"/sync/{dev}/manifest", body, {"Authorization": f"Bearer {key}", "Content-Type": "text/plain",
                                                         "X-Real-IP": ip}, text=True)

    def test_a_device_only_on_ones_own_page(self):
        self.assertEqual(self.page("/movein/sync-device", {"name": "mac"}, cookie=False)[0], 401)
        self.assertEqual(self.page("/movein/sync-device", {"name": "mac"}, origin="https://evil.example")[0], 403)
        self.assertEqual(self.page("/movein/sync-device", {"name": "<x>"})[0], 400)
        st, r = self.page("/movein/sync-device", {"name": "mac"})
        self.assertEqual(st, 200)
        self.assertRegex(r["id"], r"^[0-9a-f]{32}$")
        kept = G.SYNC_PATH.read_text()
        self.assertNotIn(r["key"], kept)                               # sha256 only
        self.assertIn(hashlib.sha256(r["key"].encode()).hexdigest(), kept)
        self.assertEqual([x["name"] for x in r["devices"]], ["mac"])
        self.assertNotIn("key", json.dumps(r["devices"]))
        st, lst = self.req("/movein/sync-devices", method="GET", headers={"Cookie": f"{G.SESSION_COOKIE}={self.cookie}"})
        self.assertEqual((st, [x["id"] for x in lst["devices"]]), (200, [r["id"]]))
        for i in range(4):
            self.page("/movein/sync-device", {"name": f"pc{i}"})
        self.assertEqual(self.page("/movein/sync-device", {"name": "six"})[0], 400)    # five at most
        st, d = self.page("/movein/sync-device-delete", {"id": r["id"]})
        self.assertEqual(st, 200)
        self.assertNotIn(r["id"], [x["id"] for x in d["devices"]])
        self.assertTrue(any(p.startswith(f"/movein/sync/forget?dev={r['id']}") and h.get("X-Aiza-Movein-Sync") == r["id"]
                            for p, h, _ in self.seen))
        self.assertEqual(self.manifest(r["id"], r["key"])[0], 403)       # gone
        self.assertNotIn(r["key"], self.err.getvalue())

    def test_adding_needs_the_host_window(self):
        self.unlocked = False
        st, r = self.page("/movein/sync-device", {"name": "mac"})
        self.assertEqual((st, r.get("unlock_required"), r.get("tier")), (403, True, "host"))
        self.assertFalse(G.SYNC_PATH.exists())
        self.unlocked = True
        self.assertEqual(self.page("/movein/sync-device", {"name": "mac"})[0], 200)

    def test_the_list_goes_on_and_comes_back_as_lines(self):
        _, r = self.page("/movein/sync-device", {"name": "mac"})
        self.answers["manifest"] = {"want": ["CLAUDE.md", "bad\tname"], "say": ["送ってほしい物 1"]}
        st, text = self.manifest(r["id"], r["key"])
        self.assertEqual(st, 200)
        lines = text.splitlines()
        self.assertIn("WANT\tCLAUDE.md", lines)
        self.assertNotIn("bad", text)
        self.assertIn("SAY\t送ってほしい物 1", lines)
        recv = next(x for x in lines if x.startswith("RECV\t")).split("\t")[1]
        rkey = next(x for x in lines if x.startswith("KEY\t")).split("\t")[1]
        self.assertTrue(recv.startswith(f"https://{self.host}{G.BASE_PATH}/movein/"))
        path, headers, body = self.seen[-1]
        self.assertEqual(path, f"/movein/sync/manifest?dev={r['id']}")
        self.assertEqual(headers["X-Aiza-Movein-Sync"], r["id"])
        self.assertNotIn("Authorization", headers)
        # the upload: received with the device, then put in
        rid = recv.rsplit("/", 1)[1]
        tgz = b"\x1f\x8b" + b"x" * 100
        st, out = self.req(f"/movein/{rid}", tgz, {"Authorization": f"Bearer {rkey}", "Content-Type": "application/gzip",
                                                    "X-Real-IP": "192.0.2.1"}, text=True)
        self.assertEqual((st, out), (200, f"OK\t{hashlib.sha256(tgz).hexdigest()[:8]}\nSAY\t入れた物 1\n"))
        rec = [s for s in self.seen if s[0].startswith("/movein/receive")][-1]
        self.assertEqual((rec[1]["X-Aiza-Movein-Source"], rec[1]["X-Aiza-Movein-Sync"]), ("sync", r["id"]))
        self.assertEqual(self.seen[-1][0], f"/movein/sync/apply?dev={r['id']}&id={rid}")
        self.assertNotIn(r["key"], self.err.getvalue())
        self.assertNotIn(rkey, self.err.getvalue())

    def test_a_different_count_is_never_put_in(self):
        _, r = self.page("/movein/sync-device", {"name": "mac"})
        self.answers["manifest"] = {"want": ["CLAUDE.md"], "say": []}
        _, text = self.manifest(r["id"], r["key"])
        recv = next(x for x in text.splitlines() if x.startswith("RECV\t")).split("\t")[1]
        rkey = next(x for x in text.splitlines() if x.startswith("KEY\t")).split("\t")[1]
        self.answers["bad_sha"] = True
        st, out = self.req(f"/movein/{recv.rsplit('/', 1)[1]}", b"\x1f\x8bxx",
                           {"Authorization": f"Bearer {rkey}", "X-Real-IP": "192.0.2.1"}, text=True)
        self.assertEqual(st, 502)
        self.assertTrue(out.startswith("ERR\t"))
        self.assertFalse(any(p.startswith("/movein/sync/apply") or p.startswith("/movein/discard") for p, _, _ in self.seen))

    def test_files_going_down_once_each_with_the_runs_key(self):
        _, r = self.page("/movein/sync-device", {"name": "mac"})
        sha = hashlib.sha256(b"aiza a\n").hexdigest()
        self.answers["manifest"] = {"want": [], "say": [], "down": [
            {"path": "skills/a/SKILL.md", "sha": sha, "size": 7, "old": "b" * 64},
            {"path": "rules/n.md", "sha": sha, "size": 7, "old": None},
            {"path": "../x", "sha": sha, "size": 7, "old": None},            # never a shape like this
            {"path": "rules/big.md", "sha": sha, "size": G.SYNC_GET_MAX + 1, "old": None}]}
        st, text = self.manifest(r["id"], r["key"])
        lines = text.splitlines()
        self.assertIn(f"GET\t0\t{sha}\t7\t{'b' * 64}\tskills/a/SKILL.md", lines)
        self.assertIn(f"GET\t1\t{sha}\t7\t-\trules/n.md", lines)
        self.assertEqual(sum(x.startswith("GET\t") for x in lines), 2)
        url = next(x for x in lines if x.startswith("GETURL\t")).split("\t")[1]
        gkey = next(x for x in lines if x.startswith("GETKEY\t")).split("\t")[1]
        self.assertTrue(url.startswith(f"https://{self.host}{G.BASE_PATH}/sync/{r['id']}/file/"))
        rel = url.split(self.host, 1)[1][len(G.BASE_PATH):]

        def get(n, key):
            c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            c.request("GET", G.BASE_PATH + f"{rel}/{n}", headers={"Authorization": f"Bearer {key}"})
            res = c.getresponse()
            out = res.status, res.read()
            c.close()
            return out
        self.assertEqual(get(0, "wrong")[0], 403)
        self.assertEqual(get(0, gkey), (200, b"aiza a\n"))
        p, h, _ = next(x for x in self.seen if x[0].startswith("/movein/sync/down-file"))
        self.assertEqual(p, f"/movein/sync/down-file?dev={r['id']}&path=skills%2Fa%2FSKILL.md&sha={sha}")
        self.assertEqual(h["X-Aiza-Movein-Sync"], r["id"])
        self.assertEqual(get(0, gkey)[0], 403)                      # once
        self.answers["file"] = b"changed\n"
        self.assertEqual(get(1, gkey)[0], 409)                      # not the sha approved: not sent
        self.assertEqual(get(2, gkey)[0], 403)
        self.assertNotIn(gkey, self.err.getvalue())

    def test_five_wrong_keys_end_a_ticket(self):
        rid, key = G.sync_get_new(ME, "c" * 32, [{"path": "rules/n.md", "sha": "a" * 64, "size": 1, "old": None}])
        for _ in range(5):
            self.assertIsNone(G.sync_get_take("c" * 32, rid, 0, "wrong"))
        self.assertIsNone(G.sync_get_take("c" * 32, rid, 0, key))

    def test_nothing_wanted_no_receiver(self):
        _, r = self.page("/movein/sync-device", {"name": "mac"})
        st, text = self.manifest(r["id"], r["key"])
        self.assertEqual(st, 200)
        self.assertNotIn("RECV", text)
        self.assertEqual(G._movein, {})

    def test_a_wrong_key_before_the_body_and_five_stop_it(self):
        _, r = self.page("/movein/sync-device", {"name": "mac"})
        n = len(self.seen)
        for i in range(5):
            self.assertEqual(self.manifest(r["id"], "wrong", ip=f"192.0.2.{10 + i}")[0], 403)
        self.assertEqual(len(self.seen), n)
        self.assertEqual(self.manifest(r["id"], r["key"], ip="192.0.2.30")[0], 403)    # stopped
        self.assertTrue(json.loads(G.SYNC_PATH.read_text())["devices"][r["id"]]["stopped"])

    def test_length_only_and_a_megabyte_at_most(self):
        _, r = self.page("/movein/sync-device", {"name": "mac"})
        st, _ = self.req(f"/sync/{r['id']}/manifest", b"", {"Authorization": f"Bearer {r['key']}",
                                                             "Content-Length": str(G.SYNC_MANIFEST_MAX + 1)}, text=True)
        self.assertEqual(st, 413)

    def test_the_scripts_for_anyone_with_their_sha(self):
        d = Path(self.tmp.name) / "static"
        d.mkdir()
        (d / "aiza-sync.sh").write_bytes(b"#!/bin/sh\necho hi\n")
        keep = G.STATIC_DIR
        G.STATIC_DIR = d
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            c.request("GET", G.BASE_PATH + "/movein/aiza-sync.sh")
            r = c.getresponse()
            self.assertEqual((r.status, r.read()), (200, b"#!/bin/sh\necho hi\n"))
            self.assertTrue(r.getheader("Content-Type").startswith("text/plain"))
            c.close()
            st, lst = self.req("/movein/sync-devices", method="GET", headers={"Cookie": f"{G.SESSION_COOKIE}={self.cookie}"})
            self.assertEqual(lst["scripts"], {"aiza-sync.sh": hashlib.sha256(b"#!/bin/sh\necho hi\n").hexdigest(),
                                              "aiza-sync.ps1": None})
            self.assertEqual(self.req("/movein/sync-devices", method="GET")[0], 401)
        finally:
            G.STATIC_DIR = keep

    def test_the_backends_sync_routes_are_never_a_clients(self):
        h = {"Cookie": f"{G.SESSION_COOKIE}={self.cookie}", "Origin": f"https://{self.host}",
             "X-Aiza-Movein-Sync": "a" * 32}
        n = len(self.seen)
        for p in ("/api/movein/sync/manifest?dev=" + "a" * 32, "/api/movein/sync/apply?dev=" + "a" * 32,
                  "//api//movein/sync/forget?dev=" + "a" * 32, "/api/./movein/sync/apply"):
            self.assertEqual(self.req(p, b"{}", h)[0], 404, p)
        for p in ("/api/movein/sync/down-file?dev=" + "a" * 32 + "&path=CLAUDE.md&sha=" + "0" * 64, "/api//movein/sync/down-file"):
            self.assertEqual(self.req(p, method="GET", headers=h)[0], 404, p)
        self.assertEqual(len(self.seen), n)



class PeerSyncDeviceTest(unittest.TestCase):
    """試験用: the peer socket's sync-device (段3a's e2e): the same gate as movein-ticket -- closed without root's
    file, only the users written there (never root or a role's user), always for the caller itself."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = {k: getattr(G, k) for k in ("_movein_peer_conf", "_role_users", "SYNC_PATH", "sync_forget_backend")}
        G.SYNC_PATH = Path(self.tmp.name) / "movein-sync.json"
        self.forgot = []
        G.sync_forget_backend = lambda u, d: self.forgot.append((u, d))

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(G, k, v)
        self.tmp.cleanup()

    def test_closed_without_roots_file(self):
        G._movein_peer_conf = lambda: None
        self.assertEqual(G.peer_handle(ME, {"op": "sync-device"}), {"ok": False, "error": "not open for this user"})
        self.assertFalse(G.SYNC_PATH.exists())

    def test_only_the_users_written_and_for_themselves(self):
        G._movein_peer_conf = lambda: {"users": {ME, "root", "rolebot"}, "host": "h.example"}
        G._role_users = lambda: {"rolebot": {}}
        r = G.peer_handle(ME, {"op": "sync-device", "user": "someone"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["host"], "h.example")
        self.assertEqual(G.sync_device_open(r["id"], r["key"])[0], ME)
        for u in ("root", "rolebot", "stranger"):
            self.assertFalse(G.peer_handle(u, {"op": "sync-device"})["ok"], u)
            self.assertFalse(G.peer_handle(u, {"op": "sync-device-delete", "id": r["id"]})["ok"], u)
        self.assertEqual(G.peer_handle(ME, {"op": "sync-device-delete", "id": r["id"]}), {"ok": True})
        self.assertEqual(self.forgot, [(ME, r["id"])])
        self.assertIsNone(G.sync_device_open(r["id"], r["key"]))


if __name__ == "__main__":
    unittest.main()
