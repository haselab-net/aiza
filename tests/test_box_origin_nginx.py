"""etc/nginx/aiza-apps*.conf and aiza-box-go*.conf in a real nginx, with the gateway behind it and an app in a box:
the way in from the old address, what the app gets, what other names' pages cannot do (2026-12-24). The same in a real
Chrome: test_box_origin_chrome.

AIZA_TEST_NGINX=<path of an nginx> (else the one on PATH); skipped where there is none.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_box_origin import BASE, ME, OTHER, PAGE, ROOT, SITE, Boxes, G
from free_port import free_port

NGINX = os.environ.get("AIZA_TEST_NGINX") or shutil.which("nginx") or shutil.which("nginx", path="/usr/sbin")
SITE_CONF = """
server {
    listen 443 ssl;
    server_name %(site)s;
    ssl_certificate %(d)s/c; ssl_certificate_key %(d)s/k;
    include %(snip)s/aiza-box-go-location.conf;
    location ~ ^/sandbox/port(?<sbport>[0-9]+)(?:/.*)?$ {
        include %(snip)s/aiza-box-go.conf;
        proxy_pass http://$remote_addr:$sbport$request_uri;       # as before, for the box itself
        proxy_set_header Cookie $aiza_sandbox_cookie;
    }
    location ~ ^/sandbox/(?<sbowner>[a-z][a-z0-9_-]*)/port(?<sbport>[0-9]+)(?:/.*)?$ {
        include %(snip)s/aiza-box-go.conf;
        return 403;
    }
    location ~ ^/sandbox-box/(?<sbbox>[a-z0-9][a-z0-9_.-]*)/port(?<sbport>[0-9]+)(?:/.*)?$ {
        include %(snip)s/aiza-box-go.conf;
        return 403;
    }
    location / { proxy_pass http://127.0.0.1:8878; proxy_set_header Host $host; proxy_set_header X-Box-View-Internal ""; }
}
"""


@unittest.skipUnless(NGINX and shutil.which("openssl"), "no nginx here (AIZA_TEST_NGINX)")
class Front(Boxes):
    def setUp(self):
        super().setUp()
        d = self.d = Path(self.tmp.name)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", d / "k", "-out", d / "c", "-days", "2",
                        "-subj", "/CN=test", "-addext", f"subjectAltName=DNS:{SITE},DNS:*.{BASE}"], check=True, capture_output=True)
        self.app_seen = []
        test = self

        class App(BaseHTTPRequestHandler):
            """An app in the box: tells what it got; its pages are test.pages."""
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def one(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                test.app_seen.append((self.command, self.path, dict(self.headers.items()), body))
                if self.headers.get("Upgrade"):
                    self.send_response(101)
                    self.send_header("Upgrade", "websocket")
                    self.send_header("Connection", "Upgrade")
                    self.end_headers()
                    self.wfile.write(b"hello")
                    self.close_connection = True
                    return
                page = test.pages.get(self.path.split("?")[0])
                out = (page or json.dumps({"path": self.path, "headers": dict(self.headers.items())})).encode()
                self.send_response(200)
                js = self.path.endswith(".js")
                self.send_header("Content-Type", "text/javascript" if js else "text/html" if page else "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.send_header("Service-Worker-Allowed", "/")
                self.send_header("Content-Security-Policy", "img-src *")
                self.send_header("Clear-Site-Data", '"cookies"')
                if "accel" in self.path:
                    self.send_header("X-Accel-Redirect", "/internal/box-static-auth")
                for c in test.app_cookies:
                    self.send_header("Set-Cookie", c)
                self.end_headers()
                self.wfile.write(out)
            do_GET = do_POST = one
        self.pages, self.app_cookies = {}, []
        self.app = ThreadingHTTPServer(("127.0.0.1", 0), App)
        threading.Thread(target=self.app.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.port = self.app.server_port
        self.start_nginx()

    def start_nginx(self, from_box=0):
        d, src = self.d, ROOT / "etc" / "nginx"
        self.tls = free_port()
        (d / "snip").mkdir(exist_ok=True)
        (d / "novnc").mkdir(exist_ok=True)
        (d / "novnc" / "x.js").write_text("novnc")
        def fit(text):
            """The file, with the test's places in it."""
            for a, b in (("__APPS_BASE_RE__", re.escape(BASE)), ("/etc/letsencrypt/live/aiza-apps/fullchain.pem", f"{d}/c"),
                         ("/etc/letsencrypt/live/aiza-apps/privkey.pem", f"{d}/k"), ("/etc/nginx/snippets", f"{d}/snip"), ("/var/log/nginx", str(d)),
                         ("/usr/share/novnc/", f"{d}/novnc/"), ("127.0.0.1:8878", f"127.0.0.1:{self.server.server_port}"),
                         ("127.0.0.1     1;", f"127.0.0.1     {from_box};")):
                text = text.replace(a, b)
            text = re.sub(r"(?m)^\s*listen (\[::\]:|8443|80;).*\n", "", text)
            return text.replace("listen 443 ssl;", f"listen 127.0.0.1:{self.tls} ssl;")
        for n in ("aiza-apps-proxy.conf", "aiza-box-go.conf", "aiza-box-go-location.conf"):
            (d / "snip" / n).write_text(fit((src / n).read_text()))
        http_ = "\n".join(fit((src / n).read_text()) for n in ("aiza-apps-needs.conf", "aiza-apps-maps.conf", "aiza-apps.conf"))
        (d / "nginx.conf").write_text(f"""daemon off; master_process off; pid {d}/pid; error_log {d}/error.log warn;
events {{ worker_connections 128; }}
http {{ access_log off; client_body_temp_path {d}/t1; proxy_temp_path {d}/t2; fastcgi_temp_path {d}/t3; uwsgi_temp_path {d}/t4; scgi_temp_path {d}/t5;
{http_}
{fit(SITE_CONF % {"site": SITE, "d": d, "snip": f"{d}/snip"})}
}}""")
        cmd = [NGINX, "-p", str(d), "-e", str(d / "error.log"), "-c", str(d / "nginx.conf")]
        r = subprocess.run([*cmd, "-t"], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.terminate)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.tls), 1).close()
                return
            except OSError:
                time.sleep(0.05)
        self.fail((d / "error.log").read_text())

    def tls_socket(self, host):
        ctx = ssl._create_unverified_context()
        return ctx.wrap_socket(socket.create_connection(("127.0.0.1", self.tls), 10), server_hostname=host)

    def web(self, url, headers=None, method="GET", body=None):
        u = urllib.parse.urlsplit(url)
        c = http.client.HTTPSConnection("127.0.0.1", self.tls, timeout=10)
        c.sock = self.tls_socket(u.hostname)
        try:
            c.request(method, u.path + (f"?{u.query}" if u.query else ""), body=body, headers={"Host": u.hostname, **(headers or {})})
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def follow(self, url, jar=None):
        """A browser's way from this address -> (the last address, status, headers, body, its cookies)."""
        jar = jar if jar is not None else {SITE: {G.SESSION_COOKIE: self.cookie}}
        for _ in range(8):
            host = urllib.parse.urlsplit(url).hostname
            ck = jar.setdefault(host, {})
            st, h, body = self.web(url, {**PAGE, "Cookie": "; ".join(f"{k}={v}" for k, v in ck.items())})
            for v in h.get_all("Set-Cookie") or []:
                k, _, val = v.split(";")[0].partition("=")
                ck[k] = val
            if st != 302:
                return url, st, h, body, jar
            url = urllib.parse.urljoin(url, h["Location"])
        self.fail("too many redirects")


class NginxTest(Front):
    def test_from_the_old_address_to_the_app(self):
        path = f"/sandbox/port{self.port}/a%20b?x=%2F&y=1&token=SECRET1&z=SECRET2"
        self.app_cookies = ["s=1; Domain=example.test; Path=/", "t=2; Path=/"]
        url, st, h, body, jar = self.follow(f"https://{SITE}{path}")
        self.assertEqual((url, st), (f"https://{self.mine}.{BASE}{path}", 200))
        got = json.loads(body)
        self.assertEqual((got["path"], got["headers"]["X-Aiza-User"], got["headers"]["X-Aiza-Sig"]), (path, ME, f"{ME}-signed"))
        self.assertNotIn("Cookie", got["headers"])
        self.assertEqual(h.get_all("Content-Security-Policy"), ["img-src *", "frame-ancestors 'self'"])
        self.assertIsNone(h["Service-Worker-Allowed"])
        self.assertEqual([re.sub("(?i)domain", "domain", c) for c in h.get_all("Set-Cookie")], [f"s=1; domain={self.mine}.{BASE}; Path=/", "t=2; Path=/"])
        ck = "; ".join(f"{k}={v}" for k, v in jar[f"{self.mine}.{BASE}"].items())        # the app's own cookies reach it, the login does not
        got = json.loads(self.web(url, {**PAGE, "Cookie": ck, "X-Aiza-User": "root", "X-Aiza-Sig": "forged", "X-Aiza-Route": "x"})[2])["headers"]
        self.assertEqual((got["Cookie"], got["X-Aiza-User"], got["X-Aiza-Sig"], "X-Aiza-Route" in got), ("s=1; t=2", ME, f"{ME}-signed", False))
        log = (self.d / "access.log").read_text()
        self.assertIn("/_box/login?t=***&next=***", log)
        self.assertNotRegex("\n".join(x.split('" ')[0] for x in log.splitlines() if "next=" in x), "SECRET")
        self.assertNotIn("SECRET1", re.sub(r'"[^"]*" "[^"]*"$', "", log, flags=re.M))

    def test_the_page_before_in_the_log(self):
        at, h = self.way_in()
        self.web(f"{at}/part.js", {**h, "Referer": f"{at}/lab?token=SECRET&x=1"})
        self.web(f"{at}/part2.js", {**h, "Referer": f"{at}/lab"})
        log = (self.d / "access.log").read_text()
        self.assertNotIn("SECRET", log)
        self.assertIn(f'"{at}/lab?***"', log)
        self.assertIn(f'"{at}/lab"', log)

    def test_headers_an_app_may_not_say(self):
        at, h = self.way_in()
        st, got, body = self.web(f"{at}/accel", h)
        self.assertEqual((st, json.loads(body)["path"].endswith("/accel")), (200, True))
        self.assertEqual((got["Clear-Site-Data"], got["X-Accel-Redirect"]), (None, None))

    def way_in(self):
        ck = self.enter(self.mine, f"/sandbox/port{self.port}/")
        return f"https://{self.mine}.{BASE}/sandbox/port{self.port}", {**PAGE, "Cookie": ck}

    def test_a_post_and_a_websocket(self):
        at, h = self.way_in()
        me = f"https://{self.mine}.{BASE}"
        own = {**h, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty", "Origin": me}
        self.assertEqual(self.web(f"{at}/x", own, "POST", "body")[0], 200)
        self.assertEqual((self.app_seen[-1][0], self.app_seen[-1][3]), ("POST", "body"))
        def ws(origin):
            s = self.tls_socket(f"{self.mine}.{BASE}")
            s.sendall((f"GET /sandbox/port{self.port}/ws HTTP/1.1\r\nHost: {self.mine}.{BASE}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Origin: {origin}\r\nCookie: {h['Cookie']}\r\n\r\n").encode())
            data = b""
            while b"hello" not in data:
                got = s.recv(4096)
                if not got:
                    break
                data += got
                if b"HTTP/1.1 101" not in data:
                    break
            s.close()
            return data
        self.assertRegex(ws(me), rb"(?s)^HTTP/1.1 101 .*hello$")
        n = len(self.app_seen)
        for origin in (f"https://{SITE}", f"https://{self.theirs}.{BASE}", "null"):
            self.assertRegex(ws(origin), rb"^HTTP/1.1 403 ")
        other = {**h, "Sec-Fetch-Site": "same-site", "Origin": f"https://{SITE}"}
        self.assertEqual(self.web(f"{at}/x", other, "POST", "body")[0], 403)
        self.assertEqual(self.web(f"{at}/x", {**h, "Sec-Fetch-Site": "same-site", "Sec-Fetch-Dest": "iframe"})[0], 403)
        self.assertEqual(self.web(f"{at}/x", {"Sec-Fetch-Mode": "cors"})[0], 401)
        self.assertEqual(self.web(f"{at}/x", {"Sec-Fetch-Mode": "cors"}, "POST", "body")[0], 401)
        self.assertEqual(len(self.app_seen), n)

    def test_another_port_by_a_trick_of_the_address(self):
        """What is checked is what is reached."""
        ck = self.enter(self.theirs, f"/sandbox/port{self.port}/") if self.open_port(OTHER, self.port) else ""
        h = {**PAGE, "Cookie": ck}
        self.assertEqual(self.web(f"https://{self.theirs}.{BASE}/sandbox/port{self.port}/", h)[0], 200)
        n = len(self.app_seen)
        for path in (f"/sandbox/port{self.port}/../port{self.port + 1}/", f"/sandbox/port{self.port}/%2e%2e/port{self.port + 1}/",
                     f"/sandbox/port{self.port}/..%2fport{self.port + 1}/", "/internal/box-auth", "/_box/say", "/_box/other", "/agents/api/me", "/agents/", "/",
                     f"/sandbox/{ME}/port{self.port}/"):
            self.assertIn(self.web(f"https://{self.theirs}.{BASE}{path}", h)[0], (302, 403, 404, 502), path)
        self.assertEqual(len(self.app_seen), n)

    def test_why_not(self):
        at, h = self.way_in()
        st, got, body = self.web(f"https://{self.mine}.{BASE}/sandbox/port{free_port()}/", h)
        self.assertEqual((st, "つながりません" in body.decode()), (502, True))
        url, st, _, body, _ = self.follow(f"https://{SITE}/sandbox/{OTHER}/port{self.port}/")
        self.assertEqual((st, f"aiza-port open {self.port}" in body.decode()), (403, True))
        self.open_port(OTHER, self.port)
        url, st, _, body, jar = self.follow(f"https://{SITE}/sandbox/{OTHER}/port{self.port}/")
        self.assertEqual((st, json.loads(body)["headers"]["X-Aiza-Sig"]), (200, f"{OTHER}-signed"))
        G.peer_handle(OTHER, {"op": "apps_port", "do": "close", "port": self.port})
        st, _, body = self.web(url, {**PAGE, "Cookie": f"{G.BOX_COOKIE}={jar[f'{self.theirs}.{BASE}'][G.BOX_COOKIE]}"})
        self.assertEqual((st, f"aiza-port open {self.port}" in body.decode()), (403, True))
        self.get(SITE, f"{G.BASE_PATH}/logout", self.login_cookie(), "POST")
        self.assertEqual(self.web(at + "/", h)[0], 302)              # to a login

    def test_the_novnc_files(self):
        at, h = self.way_in()
        u = f"https://{self.mine}.{BASE}/novnc-static/x.js"
        own = {**h, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "script"}
        self.assertEqual((self.web(u, own)[2], self.web(u, {})[0], self.web(u, {**own, "Sec-Fetch-Site": "same-site"})[0]), (b"novnc", 401, 403))

    def test_from_the_box_itself(self):
        path = f"/sandbox/port{self.port}/x"
        self.assertEqual(self.web(f"https://{SITE}{path}")[0], 401)                    # from outside: a fetch, not logged in
        self.start_nginx(from_box=1)
        st, _, body = self.web(f"https://{SITE}{path}")                                # curl in the box: as before
        self.assertEqual((st, json.loads(body)["path"]), (200, path))
        st, h, _ = self.web(f"https://{SITE}{path}", {**PAGE, **self.login_cookie()})  # a browser there, logged in here
        self.assertEqual((st, h["Location"]), (302, f"https://{self.mine}.{BASE}{path}"))


if __name__ == "__main__":
    unittest.main()
