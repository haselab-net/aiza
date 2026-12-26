"""Demo login for the Docker demo (docker/README.md).

A real deployment logs people in with Google OAuth and maps the address to a
Unix account. The demo has neither, so GET /agents/demo-login logs whoever
asks in as the one account named by $AIZA_DEMO_USER. Anyone who can reach
the gateway is that user -- which is why the demo publishes the port on the
host's loopback only, and why this extension is installed by the demo image
and never by a real deployment. Without $AIZA_DEMO_USER it registers nothing.

The login is given only to a request whose Host is this machine's loopback
name (localhost, 127.0.0.1, [::1], any port) or one listed in
$AIZA_DEMO_HOSTS (comma-separated, for opening it under another name). A
page that points its own name at 127.0.0.1 (DNS rebinding) then gets a 403
instead of a session -- not merely a Secure cookie the browser happens to
drop on plain http.

It also stands in for what nginx does on a deployment for the 新着まとめ
(ext/digest; the Email box here is this same container, docker/sandbox's `box`):
  /email/...  to the digest's own page (127.0.0.1:9100), signed as the
              logged-in user by that user's backend (/container-ip?box=mail,
              the same X-Aiza-User/-Exp/-Sig nginx's auth_request passes); while
              the digest is not running, the setup page (email-off.html)
  /gdrive     Google's login coming back (a desktop OAuth client's loopback
              address, http://localhost:<port>/gdrive) to gmail.py/gcal.py's
              one-time listener on 127.0.0.1:8766
"""
import http.client
import json
import os
import pwd
from pathlib import Path


def host_name(host):
    """The Host header without its port, lower-cased ("[::1]:8878" -> "[::1]")."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[:host.find("]") + 1] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def register(api):
    user = os.environ.get("AIZA_DEMO_USER")
    if not user:
        return
    pwd.getpwnam(user)              # a missing account fails the load, loudly
    ctx = api.ctx
    allowed = {"localhost", "127.0.0.1", "[::1]"}
    allowed |= {x.strip().lower() for x in os.environ.get("AIZA_DEMO_HOSTS", "").split(",") if x.strip()}

    def demo_login(h, path, qs):
        if path != f"{ctx.base_path}/demo-login":
            return False
        if host_name(h.headers.get("Host", "")) not in allowed:
            h._send_json(403, {"error": "demo login only for localhost (or AIZA_DEMO_HOSTS)"})
            return True
        value, exp = ctx.make_session_cookie(user)
        h._send_redirect(f"{ctx.base_path}/",
                         {"Set-Cookie": ctx.session_set_cookie_header(value, exp)})
        return True

    api.get(f"{ctx.base_path}/demo-login", demo_login)

    box = os.environ.get("AIZA_DIGEST_BOX", "")
    if box:
        _digest_routes(api, ctx, box, allowed)
    api.log(f"demo login enabled for {user}")


DIGEST_PORT = 9100
LOGIN_CALLBACK = ("127.0.0.1", 8766)
BODY_MAX = 1_000_000
PASS = ("content-type", "cache-control", "location", "content-security-policy", "content-disposition")
EMAIL_OFF = "email-off.html"


def _digest_routes(api, ctx, box, allowed):
    def send(h, status, data, ctype, extra=None):
        h.send_response(status)
        h.send_header("Content-Type", ctype)
        h.send_header("Cache-Control", "no-store")
        h.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(data)
        return True

    def off(h):
        data = (Path(ctx.static_dir) / EMAIL_OFF).read_bytes()
        return send(h, 200, data, "text/html; charset=utf-8", {"Content-Security-Policy": ctx.page_csp(data)})

    def email(h, path, qs, method):
        if not (path == "/email" or path.startswith("/email/") or path.startswith("/email?")):
            return False
        if getattr(h, "_demo", None):
            return False                        # a public demo room's (ext/digest/gateway.py)
        if method == "GET" and (path == "/email/setup" or path.startswith("/email/setup?")):
            return off(h)                       # the digest's 「設定」: the setup page, as nginx's /email/setup on a host
        user = h._current_username()
        if user is None:
            if method == "POST":
                h.close_connection = True       # its body is not read
            h._send_redirect(f"{ctx.base_path}/", {"Connection": "close"} if method == "POST" else None)
            return True
        body = None
        if method == "POST":
            if h.headers.get("Transfer-Encoding"):
                h.close_connection = True
                h._send_json(411, {"error": "a body with Content-Length only"})
                return True
            n = int(h.headers.get("Content-Length") or 0)
            if not 0 <= n <= BODY_MAX:
                h._send_json(413, {"error": "too large"})
                return True
            body = h.rfile.read(n)
        try:
            sock = ctx.backend_socket_path_for(user)
            conn, resp = ctx.backend_request(sock, "GET", f"/container-ip?box={box}", timeout=15,
                                             headers={"X-Aiza-Requester": user})
            got = json.loads(resp.read())
            conn.close()
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            return off(h)
        if resp.status != 200 or not got.get("ip") or not got.get("sig"):
            return off(h)
        hdr = {"X-Aiza-User": str(got.get("user", "")), "X-Aiza-Exp": str(got.get("exp", "")), "X-Aiza-Sig": got["sig"]}
        if body is not None:
            hdr["Content-Type"] = h.headers.get("Content-Type") or "application/json"
        # the box is this container: never an address from elsewhere (the audit, 2026-11-29)
        c = http.client.HTTPConnection("127.0.0.1", DIGEST_PORT, timeout=60)
        try:
            c.request(method, h.path, body=body, headers=hdr)
            r = c.getresponse()
            data = r.read()
            heads = {k.lower(): v for k, v in r.getheaders()}
        except OSError:
            return off(h)                       # not running: the setup page, as nginx's @email_off
        finally:
            c.close()
        h.send_response(r.status)
        for k in PASS:
            if k in heads and k != "content-security-policy":
                h.send_header(k.title(), heads[k])
        if heads.get("content-type", "").startswith("text/html"):
            # The digest shows values made from mail: the page runs under aiza's own
            # CSP (its scripts by hash), as a public demo room's does (the audit, 2026-11-29).
            h.send_header("Content-Security-Policy", ctx.page_csp(data))
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)
        return True

    def gdrive(h, path, qs):
        if path != "/gdrive" and not path.startswith("/gdrive?"):
            return False
        if host_name(h.headers.get("Host", "")) not in allowed:
            return send(h, 403, b"only for localhost (or AIZA_DEMO_HOSTS)", "text/plain; charset=utf-8")
        c = http.client.HTTPConnection(*LOGIN_CALLBACK, timeout=30)
        try:
            c.request("GET", h.path)
            r = c.getresponse()
            data = r.read()
        except OSError:
            return send(h, 409, "No Google login is waiting (start it again from the 新着まとめ's setup).".encode(),
                        "text/plain; charset=utf-8")
        finally:
            c.close()
        return send(h, r.status, data, "text/plain; charset=utf-8")

    api.get("/email", lambda h, path, qs: email(h, path, qs, "GET"))
    api.post("/email", lambda h, path, qs: email(h, path, qs, "POST"))
    api.get("/gdrive", gdrive)
