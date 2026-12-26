"""ext/digest, the gateway part: the 新着まとめ page in a room of the public
demo (the deployment notes, 2026-11-28, the user).

On a deployment nginx sends /email/ to the person's Email box and this
gateway never sees it. In a demo room there is no box: each seat demo<n>
runs the digest's own server inside the room (127.0.0.1:22000+n, on sample
items, no mail), and this route passes /email/... to that seat's server,
signed as that seat (X-Aiza-User/-Exp/-Sig with the seat's viewer key, which
the room's entrypoint writes for the seat and for this gateway). Only for a
request the door signed (h._demo); anything else is not this route's.

Rule (the review): this route passes the digest server's own answers
(its page, its scripts, JSON) with their types as they are; it must never
serve files people or sessions made -- those go through the backend's route,
which turns other types into attachments.
"""
import hashlib
import hmac
import html
import http.client
import json
import re
import time
import urllib.parse

PREFIX = "/email"
PORT0 = 22000
KEY_DIR = "/etc/aiza/demo-viewer"
USER_RE = re.compile(r"^demo([1-9][0-9]?)$")
BODY_MAX = 1_000_000
PASS_HEADERS = ("content-type", "cache-control", "location")


def _key(user):
    with open(f"{KEY_DIR}/{user}.key") as f:
        return f.read().strip().encode()


SAMPLE = "/opt/aiza-digest-sample/items.json"
STYLE = ("body{font-family:-apple-system,system-ui,sans-serif;margin:0 auto;max-width:760px;padding:12px 16px;"
         "background:#0b0f14;color:#e6e6e6;color-scheme:dark;line-height:1.6}a{color:#7cb7ff}h1{font-size:1.2em}"
         "h2{font-size:1.05em;border-bottom:2px solid #3a4654;margin-top:1.4em}.note{background:#2a2410;border:1px solid #6b5a1e;"
         "border-radius:8px;padding:8px 12px}.hd{color:#9aa5b1;font-size:.9em}pre{white-space:pre-wrap;font:inherit;"
         "background:#141b23;border:1px solid #2a3440;border-radius:8px;padding:12px}label{display:block;margin:6px 0}"
         "fieldset{border:1px solid #2a3440;border-radius:8px;margin:10px 0}button,select,input,textarea{font:inherit}"
         "textarea{width:100%;box-sizing:border-box}")


def _page(title, body):
    return (f'<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>{STYLE}</style>'
            f"</head><body>{body}</body></html>").encode()


def mail_page(qs):
    """/email/mail?id=<item>: the sample mail of that item (the room has no real mail)."""
    want = (qs.get("id") or [""])[0]
    try:
        with open(SAMPLE, encoding="utf-8") as f:
            items = json.load(f).get("items", [])
    except (OSError, ValueError):
        items = []
    it = next((i for i in items if i.get("id") == want and isinstance(i.get("mail"), dict)), None)
    if not it:
        return 404, _page("メールが見つかりません", '<p>このメールは見つかりません。</p><p><a href="./">新着まとめへ</a></p>')
    e = lambda v: html.escape(str(v or ""))
    return 200, _page(it.get("title") or "メール", f"""<p class="note">これは見本のメールです(本物のメールではありません)。</p>
<h1>{e(it.get("title"))}</h1>
<div class="hd">差出人: {e(it.get("from"))}<br>宛先: {e(it["mail"].get("to"))}<br>日時: {e(str(it.get("time") or "").replace("T", " "))}</div>
<pre>{e(it["mail"].get("body"))}</pre>
<p><a href="./">新着まとめへ</a></p>""")


def settings_page():
    """/email/settings: what the digest's settings look like, none of it can be changed here."""
    src = "".join(f'<label><input type="checkbox" disabled{" checked" if on else ""}> {n}<span class="hd"> — {w}</span></label>'
                  for n, on, w in (("メール(Gmail)", True, "見本の受信箱につないでいる、という見立て"),
                                   ("Google カレンダー", True, "予定と締切を項目に合わせる")))
    return 200, _page("新着まとめの設定(見本)", f"""<p class="note">デモの見本です。ここでは設定を変えられません。
実際の AI座 では、ここで読むものを選び、Google などへのログインを済ませると、新着を AI が定期的に読んでまとめます。</p>
<h1>新着まとめの設定</h1>
<form>
<fieldset disabled><legend>読むもの</legend>{src}</fieldset>
<fieldset disabled><legend>確かめる間隔</legend><label><select><option>30 分ごと</option><option>1 時間ごと</option><option>朝と夕方だけ</option></select></label>
<label><input type="checkbox" checked> 夜(23 時〜7 時)は確かめない</label></fieldset>
<fieldset disabled><legend>決まり(AI に渡す前の振り分け)</legend>
<textarea rows="5">- 差出人が「見本 図書室」のものは「既読」にする
- 件名に「締切」があるものは締切を項目に付ける
- 知らない差出人の添付は AI に渡さず保留にする</textarea></fieldset>
<fieldset disabled><legend>知らせ</legend><label><input type="checkbox" checked> 未決が増えたらスマホに知らせる</label>
<label><input type="checkbox"> 待っていた返事が来たら知らせる</label></fieldset>
<fieldset disabled><legend>ログイン</legend><label><button type="button">Google にログインし直す</button></label></fieldset>
<p><button type="button" disabled>保存</button> <span class="hd">(デモでは保存できません)</span></p>
</form>
<p><a href="./">新着まとめへ</a></p>""")


def _send_page(h, ctx, demo, status, data):
    data = ctx.seat_links(data, demo.get("base") or "")
    h.send_response(status)
    h.send_header("Content-Type", "text/html; charset=utf-8")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Content-Security-Policy", ctx.page_csp(data))
    h.end_headers()
    h.wfile.write(data)
    return True


def handle(h, ctx, method):
    demo = getattr(h, "_demo", None)
    if not demo or demo.get("role") not in ("owner", "guest"):
        return False
    m = USER_RE.match(demo.get("user") or "")
    if not m:
        return False
    path = h.path   # the seat's prefix is off already (demo_gate)
    if not (path == PREFIX or path.startswith(PREFIX + "/") or path.startswith(PREFIX + "?")):
        return False
    user = m.group(0)
    sub, _, query = path.partition("?")
    if method == "GET" and sub == PREFIX + "/mail":
        return _send_page(h, ctx, demo, *mail_page(urllib.parse.parse_qs(query)))
    if method == "GET" and sub == PREFIX + "/settings":
        return _send_page(h, ctx, demo, *settings_page())
    body = None
    if method == "POST":
        n = int(h.headers.get("Content-Length") or 0)
        if n < 0 or n > BODY_MAX:
            h._send_json(413, {"error": "too large"})
            return True
        body = h.rfile.read(n) if n else b""
    exp = int(time.time()) + 120
    sig = hmac.new(_key(user), f"{user}\n{exp}".encode(), hashlib.sha256).hexdigest()
    hdr = {"X-Aiza-User": user, "X-Aiza-Exp": str(exp), "X-Aiza-Sig": sig}
    if body is not None:
        hdr["Content-Type"] = h.headers.get("Content-Type") or "application/json"
    conn = http.client.HTTPConnection("127.0.0.1", PORT0 + int(m.group(1)), timeout=60)
    try:
        conn.request(method, path, body=body, headers=hdr)
        r = conn.getresponse()
        data = r.read()
        status, heads = r.status, {k.lower(): v for k, v in r.getheaders()}
    except OSError:
        h._send_json(502, {"error": "the digest is not running"})
        return True
    finally:
        conn.close()
    ctype = heads.get("content-type", "application/octet-stream")
    csp = None
    if ctype.startswith("text/html"):
        data = ctx.seat_links(data, demo.get("base") or "")
        csp = ctx.page_csp(data)
    h.send_response(status)
    for k in PASS_HEADERS:
        if k in heads and k != "location":
            h.send_header(k.title(), heads[k])
    h.send_header("Content-Length", str(len(data)))
    if csp:
        h.send_header("Content-Security-Policy", csp)
    h.end_headers()
    h.wfile.write(data)
    return True


def register(api):
    ctx = api.ctx
    api.get(PREFIX, lambda h, path, qs: handle(h, ctx, "GET"))
    api.post(PREFIX, lambda h, path, qs: handle(h, ctx, "POST"))
