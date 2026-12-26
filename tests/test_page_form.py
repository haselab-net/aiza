"""The new-session form's pickers (the deployment notes, the deployment notes)
and what /capabilities adds to it, in headless Chrome against the stand-in
backend: which folder each tap asks for (GET /workdirs), what a new folder
posts, what a listing that fails falls back to, which programs and places
the form offers, and the label a resumed conversation brings.

    python3 -m unittest discover -s tests -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_links as K
from page_harness import CAPS, T0, sessions
from test_page_failures import CHROME

W = "GET /workdirs?scope="
EVERY = lambda body: [{"every": True, "body": body}]
SHELL = "const k = document.getElementById('kind'); k.value = 'shell'; k.dispatchEvent(new Event('change'))"
HOST = "const p = document.getElementById('place'); p.value = 'host'; p.dispatchEvent(new Event('change'))"
PICK = lambda sel, v: f"const c = document.getElementById('{sel}'); c.value = '{v}'; c.dispatchEvent(new Event('change'))"
STATE = lambda pre: (f"out.{pre}crumb = document.getElementById('shell-cwd-crumb').textContent;"
                     f" out.{pre}up = document.getElementById('shell-cwd-up').disabled;"
                     f" out.{pre}kids = [...document.getElementById('shell-cwd-child').options].map((o) => o.textContent);"
                     f" out.{pre}off = document.getElementById('shell-cwd-child').disabled")
HOME_CAPS = dict(CAPS, home_pc=True, home_machines=[{"machine": "home1", "drives": True, "label": None, "connected": False}])
HOME_SKIP = ("const b = document.getElementById('skip-permissions'); out.%s = [b.checked,"
             " document.getElementById('home-skip-note').hidden, document.getElementById('skip-row').hidden, document.getElementById('home-mode-row').hidden,"
             " document.getElementById('preset').value, document.getElementById('home-screen-row').hidden]")
ROOT_MAIL = dict(CAPS, root_shell=True, mailbox={"label": "Email", "codex": False})

# a Linux ssh machine with the user's own account: its home ("") and what is under it
LINUX = "GET /ssh-workdirs?machine=gpu&dir="
LINUX_AT = lambda d, *subs: EVERY({"dir": d, "drives": [], "home": "/home/me", "subdirs": list(subs)})
SSH_STATE = lambda pre: (f"out.{pre} = [document.getElementById('ssh-cwd-crumb').textContent, document.getElementById('ssh-cwd-up').disabled,"
                         " document.getElementById('ssh-cwd-new').disabled,"
                         " [...document.getElementById('ssh-cwd-child').options].map((o) => o.textContent),"
                         " [...document.getElementById('ssh-resume').options].slice(1).map((o) => o.value)]")
SSH_UP = "document.getElementById('ssh-cwd-up').click()"

# name: (faults, [(js, wait ms)])
CASES = {
    "a Linux ssh machine: its home and below": ({
        "GET /capabilities": EVERY(dict(CAPS, ssh_machines=["winbox", "gpu"], ssh_machines_folders=["gpu"])),
        LINUX: LINUX_AT("", "work"), LINUX + "%2Fhome%2Fme%2Fwork": LINUX_AT("/home/me/work", "sub"),
        LINUX + "%2Fhome%2Fme%2Fwork%2Fsub": LINUX_AT("/home/me/work/sub"),
        "GET /claude-conversations?machine=gpu&dir=": EVERY({"conversations": [{"id": "c1" * 8, "mtime": T0, "summary": "家で"}]}),
        "GET /claude-conversations?machine=gpu&dir=%2Fhome%2Fme%2Fwork": EVERY({"conversations": [{"id": "c2" * 8, "mtime": T0, "summary": "w"}]}),
        "GET /sessions": EVERY({"sessions": [dict(sessions({"rev": 0})[2], id="aaaaaaaaaa0c", label="ended", preset="claude-tui-gpu", alive=False,
                                                  stopped=True, tmux_location="ssh:gpu", cwd=None, claude_session_id="c" * 36)]}),
        }, [
        ("const s = lastSessions.find((x) => x.id === 'aaaaaaaaaa0c'); out.why = ui.resumeBlockedReason(s);"
         " out.menu = [...document.querySelectorAll('#machine-select option')].map((o) => o.value); ui.start.open({})", 350),
        (PICK("place", "ssh:gpu"), 400), (SSH_STATE("top") + ";" + PICK("ssh-cwd-child", "work"), 400),
        (SSH_STATE("work") + ";" + PICK("ssh-cwd-child", "sub"), 400), (SSH_STATE("sub") + ";" + SSH_UP, 400), (SSH_UP, 400),
        (SSH_STATE("home") + ";" + PICK("ssh-cwd-child", "work"), 400),
        (PICK("ssh-resume", "c2" * 8) + "; document.getElementById('create-btn').click()", 1000),
    ]),
    "Windows login": ({"GET /capabilities": EVERY(dict(CAPS, windows_codex=["winbox"], windows_codex_login=True)),
                       "POST /sessions": [{"status":409, "body":{"windows_login_required":True}}],
                       "POST /codex-auth/login": [{"status":201, "body":{"id":"abcdef012345",
                          "preset":"codex-login-windows","pty_login":True,"alive":True}}]}, [
        ("ui.start.open({})",350), (PICK("place","ssh:winbox"),300), (PICK("kind","codex"),250),
        ('window.__popManual=true;out.preset=document.getElementById("preset").value;document.getElementById("create-btn").click()',500),
        ('const b=document.querySelector(".aiza-pop-confirm .pop-ok");out.offer=b?.getBoundingClientRect().height>0;b?.click()',1400),
        ('out.closed=document.getElementById("start-modal").hidden;out.login=chatNow.meta?.preset',300),
    ]),
    # the deployment notes: 自動 first there, whatever the box said before; back elsewhere, the box's own choice.
    "home PC: its mode": ({"GET /capabilities": EVERY(HOME_CAPS)}, [
        ("ui.start.open({})", 350),
        ("const b = document.getElementById('skip-permissions'); out.before = b.checked;"
         " out.places = [...document.querySelectorAll('#place optgroup.home option')].map((o) => o.textContent)", 50),
        (PICK("place", "ssh:home1"), 400),
        (HOME_SKIP % "home", 50),
        (PICK("place", "dev"), 300), (HOME_SKIP % "dev", 50),
        (PICK("place", "ssh:home1"), 400),
        ("document.getElementById('home-screen').click(); document.getElementById('label').value = 'pc'; document.getElementById('create-btn').click()", 1200),
        *[x for v in ("default", "skip") for x in (
            ("ui.start.open({})", 350), (PICK("place", "ssh:home1"), 400),
            (f"(out.first = out.first || []).push(document.getElementById('home-mode').value); {PICK('home-mode', v)}; document.getElementById('create-btn').click()", 1200))],
    ]),
    # a chat there: its menu has no 共有 or 窓口, and no ＋ 接続 or 協力; another chat's has 共有
    "home PC: a chat's menu": ({"GET /capabilities": EVERY(HOME_CAPS),
                                "GET /sessions": EVERY({"sessions": [
                                    dict(sessions({"rev": 0})[0], id="aaaaaaaaaa00", link=None),
                                    dict(sessions({"rev": 0})[0], id="aaaaaaaaaa0b", label="pc", link=None, preset="claude-tui-home1",
                                         tmux_location="ssh:home1", claude_session_id="c" * 36)]})}, [
        ("const menu = (id) => { const row = [...document.querySelectorAll('#sessions .session-row')].find((r) => r.textContent.includes(id));"
         " row.querySelector('.row-more').click(); return row.querySelector('.row-acts').textContent; };"
         " const s = lastSessions.find((x) => x.id === 'aaaaaaaaaa0b'), o = lastSessions.find((x) => x.id === 'aaaaaaaaaa00');"
         " out.home = menu('pc'); out.other = menu(o.label); out.make = [ui.helper.canMake(s), ui.helper.canMake(o)]", 300),
    ]),
    "home PC: registered in settings": ({"GET /capabilities": EVERY(HOME_CAPS),
        "GET /home-pc": EVERY({"available": True, "locked": False, "max": 3, "ready": True, "error": None, "slots": [
            {"slot": 1, "state": "active", "label": "<img src=x onerror=window.__pwned=1>", "machine": "home1", "connected": True},
            {"slot": 2, "state": "pending", "label": "机", "machine": "home2"},
            {"slot": 3, "state": "unreadable"}]}),
        "POST /home-pc/register": [{"status": 200, "body": {"confirm": {"slot": 2, "label": "机", "os": "windows",
                                                                       "account": "someone", "admin": True}}},
                                   {"status": 200, "body": {"slot": 2, "state": "active"}}],
        "POST /home-pc/check": EVERY({"connected": False}),
        "POST /home-pc/revoke": EVERY({"state": "revoked", "left": [], "stopped": False})}, [
        ("window.__popManual = true; ui.pages.settings()", 300, "document.querySelector('.home-pc-text')"),
        ("const x = document.querySelector('.home-pc-text'); x.value = 'AIZAHOME1.x';"
         " x.dispatchEvent(new Event('input')); document.querySelector('.home-pc-register').click()", 200, "document.querySelector('.aiza-pop-confirm .pop-ok')"),
        ("out.words = document.querySelector('.aiza-pop-confirm .pop-text')?.textContent;"
         " document.querySelector('.aiza-pop-confirm .pop-ok').click()", 300, "document.querySelector('[data-slot=\"2\"] .home-pc-said')"),
        ("document.querySelector('.home-pc-check').click()", 300, "document.querySelector('[data-slot=\"1\"] .home-pc-said')"),
        ("out.said = [...document.querySelectorAll('.home-pc-said')].map((e) => e.textContent);"
         " document.querySelector('[data-slot=\"1\"] .home-pc-end').click()", 200, "document.querySelector('.aiza-pop-confirm .pop-danger')"),
        ("document.querySelector('.aiza-pop-confirm .pop-danger').click()", 300, "document.querySelector('.aiza-toasts')?.textContent"),
        ("out.seen = document.querySelector('.home-pc-seen')?.textContent; out.usage = document.querySelector('.home-pc-usage')?.textContent; out.admin = document.querySelector('.home-pc-admin').textContent;"
         " const l = homePcState.list; setHomePc({ list: { ...l, slots: [{ slot: 1, state: 'revoking' }] } });"
         " out.ending = document.querySelector('[data-slot=\"1\"]').textContent; setHomePc({ list: l });"
         " out.broken = document.querySelector('[data-slot=\"3\"]').textContent; out.pwned = window.__pwned || null; out.shown = !document.getElementById('set-homepc').hidden;"
         " out.toast = document.querySelector('.aiza-toasts')?.textContent", 50),
    ]),
    # Its login button looks first: what is said, whether it asks, whether a login starts.
    "home PC login": ({"GET /capabilities": EVERY(HOME_CAPS),
        "GET /home-pc": EVERY({"available": True, "locked": False, "max": 3, "ready": True, "error": None, "slots": [
            {"slot": 1, "state": "active", "label": "PC", "machine": "home1", "connected": True}]}),
        "POST /home-pc/check": EVERY({"connected": True, "same": True, "tmux": True, "logged_in": True})}, [
        ("window.__popManual = true; out.logins = []; ui.authLogin = async (...a) => { out.logins.push(a.join(' ')); }; ui.pages.settings()",
         300, "document.querySelector('.home-pc-login')"),
        ("document.querySelector('.home-pc-login').click()", 300, "document.querySelector('.aiza-pop-confirm .pop-ok')"),
        ("out.asked = document.querySelector('.aiza-pop-confirm .pop-text')?.textContent; out.before = out.logins.length;"
         " document.querySelector('.aiza-pop-confirm .pop-ok').click()", 300, "out.logins.length"),
        ("const said = (r) => homePcChecked({ connected: true, same: true, tmux: true, ...r });"
         " out.words = [said({ logged_in: true }), said({ logged_in: false }), said({ logged_in: null }), said({ tmux: false })]", 50),
    ]),
    "pages others can open, in settings": ({
        "GET /apps-ports": EVERY({"available": True, "ports": [
            {"port": 3000, "exp": 4102444800, "for": None, "url": "https://b.example.test/sandbox/me/port3000/"},
            {"port": 5173, "exp": 4102444800, "for": ["<img src=x onerror=window.__pwned=1>", "bob"], "url": "https://b.example.test/sandbox/me/port5173/"}]}),
        "POST /apps-ports/close": EVERY({"available": True, "ports": []})}, [
        ("out.before = document.getElementById('set-appsports').hidden; ui.pages.settings()", 300, "document.querySelector('.apps-port-close')"),
        ("out.shown = !document.getElementById('set-appsports').hidden; out.rows = [...document.querySelectorAll('.apps-port')].map((e) => e.textContent);"
         " document.querySelector('[data-port=\"3000\"] .apps-port-close').click()", 300, "document.querySelector('.apps-ports-none')"),
        ("out.left = document.querySelectorAll('.apps-port').length; out.pwned = window.__pwned || null", 50),
    ]),
    # A public demo's room (the deployment notes): only the AI the demo offers.
    "demo: only the AI": ({"GET /capabilities": EVERY(dict(CAPS, demo=True, presets=["agent"], root_shell=True,
                                                          mailbox={"label": "Email", "codex": False}))}, [
        ("out.kinds = [...document.getElementById('kind').options].map((o) => o.value);"
         " out.places = [...document.getElementById('place').options].map((o) => o.value);"
         " out.presets = [...document.getElementById('preset').options].map((o) => o.value);"
         " out.loginsHidden = ['claude-auth-rows', 'codex-auth-rows'].every((id) =>"
         " document.getElementById(id).closest('.set-card').hidden);"
         " out.machines = [...document.getElementById('machine-select').options].map((o) => o.value)", 100),
    ]),
    # agent outside the demo too (2026-11-29, the user): after Shell, devbox only
    "agent in a deployment": ({"GET /capabilities": EVERY(ROOT_MAIL)}, [
        ("out.kinds = [...document.getElementById('kind').options].map((o) => o.value);"
         " const k = document.getElementById('kind'); k.value = 'agent'; k.dispatchEvent(new Event('change'))", 300),
        ("out.places = [...document.getElementById('place').options].map((o) => [o.value, o.disabled]);"
         " out.preset = document.getElementById('preset').value;"
         " document.getElementById('label').value = 'エージェント'; document.getElementById('create-btn').click()", 1500),
    ]),
    "shell on devbox: down, up": ({W + "sandhome&dir=": EVERY({"dir": "", "subdirs": ["a", "b"]}),
                                   W + "sandhome&dir=a": EVERY({"dir": "a", "subdirs": []})}, [
        (SHELL, 600),
        (STATE("top_") + "; " + PICK("shell-cwd-child", "a"), 600),
        (STATE("a_") + "; document.getElementById('shell-cwd-up').click()", 600),
        (STATE("back_"), 100),
    ]),
    "shell on the host: absolute paths": ({W + "host&dir=": EVERY({"dir": "/home/u", "subdirs": ["x"]}),
                                           W + "host&dir=%2Fhome%2Fu%2Fx": EVERY({"dir": "/home/u/x", "subdirs": []}),
                                           W + "host&dir=%2Fhome%2Fu": EVERY({"dir": "/home/u", "subdirs": ["x"]}),
                                           W + "host&dir=%2Fhome": EVERY({"dir": "/home", "subdirs": ["u"]}),
                                           W + "host&dir=%2F": EVERY({"dir": "/", "subdirs": ["home"]})}, [
        (SHELL + "; " + HOST, 600),
        (STATE("top_") + "; " + PICK("shell-cwd-child", "x"), 600),
        (STATE("x_") + "; document.getElementById('shell-cwd-up').click()", 600),
        ("document.getElementById('shell-cwd-up').click()", 600),
        ("document.getElementById('shell-cwd-up').click()", 600),
        (STATE("root_"), 100),
    ]),
    "a folder that cannot be read: back to the default": ({W + "sandhome&dir=": EVERY({"dir": "", "subdirs": ["gone"]}),
                                                           W + "sandhome&dir=gone": [{"status": 404, "body": {"error": "no"}}]}, [
        (SHELL, 600),
        (PICK("shell-cwd-child", "gone"), 800),
        (STATE(""), 100),
    ]),
    "not even the default: said in the picker": ({W + "sandhome&dir=": [{"every": True, "status": 500, "body": {"error": "x"}}]}, [
        (SHELL, 800),
        (STATE(""), 100),
    ]),
    "＋ in the shell picker": ({W + "sandhome&dir=": EVERY({"dir": "", "subdirs": []}),
                               W + "sandhome&dir=%E6%96%B0": EVERY({"dir": "新", "subdirs": []}),
                               "POST /workdirs": EVERY({"dir": "新"})}, [
        (SHELL, 600),
        ("window.prompt = () => ' 新 '; document.getElementById('shell-cwd-new').click()", 800),
        (STATE(""), 100),
    ]),
    "＋ in Claude's picker, refused": ({"POST /workdirs": [{"status": 409, "body": {"error": "exists"}}]}, [
        ("window.prompt = () => '新'; document.getElementById('cwd-new').click()", 800),
    ]),
    "＋ with no name: nothing": ({}, [
        ("window.prompt = () => '  '; document.getElementById('cwd-new').click(); document.getElementById('shell-cwd-new').click()", 600),
    ]),
    "capabilities: root and Email": ({"GET /capabilities": EVERY(ROOT_MAIL)}, [
        ("", 300),
        ("out.places = [...document.getElementById('place').options].map((o) => [o.value, o.disabled]);"
         " out.presets = [...document.getElementById('preset').options].map((o) => o.value);"
         " const k = document.getElementById('kind'); k.value = 'codex'; k.dispatchEvent(new Event('change'))", 300),
        ("out.codexPlaces = [...document.getElementById('place').options].map((o) => [o.value, o.disabled]);"
         " out.skipDev = document.getElementById('skip-row').hidden;"
         " const p = document.getElementById('place'); p.value = 'root'; p.dispatchEvent(new Event('change'))", 300),
        ("out.preset = document.getElementById('preset').value; out.skipRoot = document.getElementById('skip-row').hidden", 100),
    ]),
    # 2026-11-29, the user.
    "an ssh machine, then this host's places": ({"GET /capabilities": EVERY(ROOT_MAIL)}, [
        ("", 300),
        ("const p = document.getElementById('place'); p.value = 'ssh:winbox'; p.dispatchEvent(new Event('change'))", 300),
        ("out.onSsh = [...document.getElementById('place').options].map((o) => [o.value, o.disabled]);"
         " out.sshPreset = document.getElementById('preset').value;"
         " const p = document.getElementById('place'); p.value = 'host'; p.dispatchEvent(new Event('change'))", 300),
        ("out.backPreset = document.getElementById('preset').value; out.backPlace = document.getElementById('place').value;"
         " const p = document.getElementById('place'); p.value = 'ssh:winbox'; p.dispatchEvent(new Event('change'))", 300),
        ("ui.start.open({ node: 'n1', title: '項目' })", 300),
        ("out.treePlace = document.getElementById('place').value; out.treePreset = document.getElementById('preset').value", 100),
    ]),
    # 2026-11-29, the user.
    "the tabs' row stays while the tree scrolls": ({}, [
        ("", 300),
        ("out.before = Math.round(document.getElementById('work-views').getBoundingClientRect().top);"
         " const v = document.getElementById('view-list'); const f = document.createElement('div');"
         " f.style.height = '4000px'; f.textContent = 'filler'; f.id = 'filler'; v.appendChild(f);"
         " v.scrollTop = 1500", 300),
        ("const v = document.getElementById('view-list'); const r = document.getElementById('work-views').getBoundingClientRect();"
         " out.scrolled = v.scrollTop;"
         " out.tabsTop = Math.round(r.top); out.tabsBottom = Math.round(r.bottom);"
         " const hit = document.elementFromPoint(r.left + 20, r.top + r.height / 2);"
         " out.hit = !!(hit && hit.closest('#work-views a'));"
         " out.overTop = 'row';"
         " out.bg = getComputedStyle(document.getElementById('work-views')).backgroundColor", 100),
    ]),
    "resume: the conversation's name as the label": ({"GET /claude-conversations?scope=sandhome&cwd=": EVERY({"conversations": [
        {"id": "c1" * 8, "mtime": T0, "aiza_label": "前の名前", "summary": "要約"},
        {"id": "c2" * 8, "mtime": T0 - 60, "summary": ""}]})}, [
        ("", 300),
        ("out.options = [...document.getElementById('resume').options].map((o) => o.textContent.replace(/^.*?(\\[|\\()/, '$1'));"
         + PICK("resume", "c1" * 8), 100),
        ("out.label1 = document.getElementById('label').value; " + PICK("resume", "c2" * 8), 100),
        ("out.label2 = document.getElementById('label').value; document.getElementById('label').value = '自分の名前'; "
         + PICK("resume", "c1" * 8), 100),
        ("out.label3 = document.getElementById('label').value", 100),
    ]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageFormTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: K.run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    @staticmethod
    def asked(out, scope):
        return [p.split("dir=")[1] for m, p, _ in out["log"] if m == "GET" and p.startswith(f"/workdirs?scope={scope}&")]

    def test_windows_login(self):
        out = self.got("Windows login")
        self.assertEqual(out["preset"], "codex-win-winbox")
        self.assertTrue(out["offer"])
        self.assertTrue(out["closed"])
        self.assertEqual(out["login"], "codex-login-windows")
        self.assertEqual([p for m,p,_ in out["log"] if m == "POST" and p in ("/sessions", "/codex-auth/login")],
                         ["/sessions", "/codex-auth/login"])

    def test_a_linux_ssh_machines_folders(self):
        out = self.got("a Linux ssh machine: its home and below")
        opened, c1, c2 = "サブディレクトリを開く…", ["c1" * 8], ["c2" * 8]
        self.assertEqual(out["top"], ["~", True, False, [opened, "work"], c1])
        self.assertEqual(out["work"], ["~/work", False, False, [opened, "sub"], c2])
        self.assertEqual(out["sub"][0], "~/work/sub")
        self.assertEqual(out["home"], out["top"])       # nothing above it is offered
        (made,) = [b for m, p, b in out["log"] if m == "POST" and p == "/sessions"]
        self.assertEqual((made["preset"], made["cwd"], made["resume"]), ("claude-tui-gpu", "/home/me/work", "c2" * 8))
        self.assertEqual(out["menu"], ["local", "gpu", "auth"])     # in the menu itself: not one of the blackboard's
        self.assertIsNone(out["why"])                   # a chat stopped there, no folder chosen: ↻ is offered

    def test_the_shell_picker_on_devbox(self):
        out = self.got("shell on devbox: down, up")
        self.assertEqual((out["top_crumb"], out["top_up"]), ("sandhome", True))
        self.assertEqual(out["top_kids"], ["サブディレクトリを開く…", "a", "b"])
        self.assertEqual((out["a_crumb"], out["a_up"], out["a_kids"], out["a_off"]), ("sandhome/a", False, ["(サブディレクトリなし)"], True))
        self.assertEqual(out["back_crumb"], "sandhome")
        self.assertEqual(self.asked(out, "sandhome")[-2:], ["a", ""])

    def test_the_shell_picker_on_the_host_walks_absolute_paths(self):
        out = self.got("shell on the host: absolute paths")
        self.assertEqual((out["top_crumb"], out["top_up"]), ("/home/u", False))
        self.assertEqual(out["x_crumb"], "/home/u/x")
        self.assertEqual(self.asked(out, "host"), ["", "%2Fhome%2Fu%2Fx", "%2Fhome%2Fu", "%2Fhome", "%2F"])
        self.assertEqual((out["root_crumb"], out["root_up"]), ("/", True))   # nothing above /

    def test_a_folder_that_cannot_be_read_goes_back_to_the_default(self):
        out = self.got("a folder that cannot be read: back to the default")
        self.assertEqual(self.asked(out, "sandhome")[-2:], ["gone", ""])
        self.assertEqual(out["crumb"], "sandhome")
        self.assertEqual(out["kids"], ["サブディレクトリを開く…", "gone"])

    def test_no_default_folder_is_said_in_the_picker(self):
        out = self.got("not even the default: said in the picker")
        self.assertEqual((out["crumb"], out["up"], out["kids"], out["off"]), ("", True, ["(一覧を取得できません)"], True))

    def test_a_new_folder_in_the_shell_picker(self):
        out = self.got("＋ in the shell picker")
        posts = [b for m, p, b in out["log"] if m == "POST" and p == "/workdirs"]
        self.assertEqual(posts, [{"scope": "sandhome", "dir": "", "name": "新"}])
        self.assertEqual(out["crumb"], "sandhome/新")

    def test_a_refused_new_folder_is_said(self):
        out = self.got("＋ in Claude's picker, refused")
        posts = [b for m, p, b in out["log"] if m == "POST" and p == "/workdirs"]
        self.assertEqual(posts, [{"scope": "sandhome", "dir": "", "name": "新"}])
        self.assertEqual(out["alerts"], ["ディレクトリを作れませんでした: exists"])

    def test_a_new_folder_with_no_name_posts_nothing(self):
        out = self.got("＋ with no name: nothing")
        self.assertEqual([p for m, p, _ in out["log"] if m == "POST" and p == "/workdirs"], [])

    def test_root_and_email_from_the_capabilities(self):
        out = self.got("capabilities: root and Email")
        # Email first; the ssh machines after this host's places (the deployment notes 段3)
        self.assertEqual([v for v, _ in out["places"]], ["mail", "dev", "host", "root", "ssh:winbox"])
        for p in ("root-shell", "claude-root", "codex-root", "mail-tui", "mail-shell"):
            self.assertIn(p, out["presets"])
        self.assertNotIn("codex-mail", out["presets"])                  # Email's Codex not ready
        self.assertEqual(dict(out["codexPlaces"])["mail"], True)        # so not offered
        self.assertEqual(out["preset"], "codex-root")
        self.assertTrue(out["skipDev"])      # devbox's Codex: no checkbox (no confirmation mode)
        self.assertTrue(out["skipRoot"])     # root's: none (2026-11-24, the user)

    def test_this_hosts_places_from_an_ssh_machine(self):
        out = self.got("an ssh machine, then this host's places")
        self.assertEqual(out["sshPreset"], "claude-tui-winbox")
        # every place stays choosable on the ssh machine
        self.assertEqual([v for v, off in out["onSsh"] if off], [])
        # picking ホスト goes back to this host
        self.assertEqual((out["backPlace"], out["backPreset"]), ("host", "claude-host"))
        # a tree item's ▶ (no place): this host, not the ssh machine looked at last
        self.assertFalse(out["treePlace"].startswith("ssh:"), out["treePlace"])
        self.assertFalse(out["treePreset"].endswith("-winbox"), out["treePreset"])

    def test_the_tabs_row_stays_while_the_tree_scrolls(self):
        out = self.got("the tabs' row stays while the tree scrolls")
        self.assertGreater(out["scrolled"], 1000)
        self.assertTrue(out["hit"], out)                  # a tab is what is there, not a row of the tree
        # held at the scroller's top (the filter's own label line above the tabs), not scrolled away
        self.assertEqual(out["tabsTop"], out["before"], out)   # 上のタブ is outside the scroller: it does not move
        self.assertEqual(out["overTop"], "row", out)      # nothing of the tree shows above it
        self.assertNotIn(out["bg"], ("rgba(0, 0, 0, 0)", "transparent"))

    def test_a_resumed_conversation_brings_its_name_unless_one_was_typed(self):
        out = self.got("resume: the conversation's name as the label")
        self.assertEqual(out["options"][1:], ["[前の名前] 要約", "(c2c2c2c2)"])
        self.assertEqual(out["label1"], "前の名前")
        self.assertEqual(out["label2"], "")         # its own name went with it
        self.assertEqual(out["label3"], "自分の名前")

    def test_a_home_pc_has_a_mode_of_its_own_auto_first(self):
        out = self.got("home PC: its mode")
        self.assertTrue(out["before"])
        self.assertEqual(out["places"], ["自宅の PC 1(つながっていません)"])
        self.assertEqual(out["home"], [True, False, True, False, "claude-tui-home1", False])
        self.assertEqual((out["dev"][:4], out["dev"][5]), ([True, True, False, True], True))
        self.assertEqual(out["first"], ["auto", "auto"])        # asked anew each time
        made = [b for m, p, b in out["log"] if m == "POST" and p == "/sessions"]
        self.assertEqual([(b["preset"], b["skip_permissions"], b.get("home_mode"), b["screen"]) for b in made],
                         [("claude-tui-home1", False, "auto", True), ("claude-tui-home1", False, "default", True), ("claude-tui-home1", True, None, True)])

    def test_a_home_pcs_chat_is_not_offered_what_is_refused(self):
        out = self.got("home PC: a chat's menu")
        for word in ("共有", "窓口"):
            self.assertIn(word, out["other"])
            self.assertNotIn(word, out["home"])
        self.assertNotIn("＋ 接続", out["home"])       # its own way (addHomeTie), and only without a screen
        self.assertIn("画面なしのチャットだけが連携できます", out["home"])
        self.assertNotIn("下のボタンで足せます", out["home"])
        self.assertIn("アーカイブ", out["home"])
        self.assertIn("画面を外す", out["home"])
        self.assertEqual(out["make"], [False, True])

    def test_a_home_pc_is_registered_and_ended_in_settings(self):
        out = self.got("home PC: registered in settings")
        self.assertTrue(out["shown"])
        self.assertIsNone(out["pwned"])                # a name is text
        self.assertIn("記録が読めない", out["broken"])
        self.assertIn("まだ終わっていません", out["ending"])
        self.assertIn("もう一度", out["ending"])
        self.assertIn("管理者の権限で動く", out["admin"])
        self.assertIn("登録をやめる", out["broken"])
        self.assertIn("このサーバーへの接続は、サーバーにログインできる人なら一覧で見られます", out["seen"])
        self.assertIn("利用の表の数に入ります", out["usage"])
        self.assertIn("someone", out["words"])
        self.assertIn("このアカウントは管理者です", out["words"])
        posts = [(p, b) for m, p, b in out["log"] if m == "POST" and p.startswith("/home-pc/")]
        self.assertEqual(posts, [("/home-pc/register", {"text": "AIZAHOME1.x"}),
                                 ("/home-pc/register", {"text": "AIZAHOME1.x", "understood": True}),
                                 ("/home-pc/check", {"slot": 1}), ("/home-pc/revoke", {"slot": 1})])
        self.assertTrue(any("つながりません" in s for s in out["said"]), out["said"])
        self.assertIn("止まっていないかもしれません", out["toast"])

    def test_a_home_pcs_login_button_looks_first(self):
        out = self.got("home PC login")
        self.assertIn("もうログイン済み", out["asked"])
        self.assertEqual((out["before"], out["logins"]), (0, ["claude ssh:home1"]))
        for words, said in zip(("使えます", "Claude にログイン」を押して", "分かりませんでした", "ログオンしていない"), out["words"]):
            self.assertIn(words, said)

    def test_pages_others_can_open_are_closed_in_settings(self):
        out = self.got("pages others can open, in settings")
        self.assertEqual((out["before"], out["shown"], out["left"], out["pwned"]), (True, True, 0, None))      # a name is text
        self.assertIn("全員", out["rows"][0])
        self.assertIn("<img src=x onerror=window.__pwned=1>, bob", out["rows"][1])
        self.assertEqual([b for m, p, b in out["log"] if m == "POST" and p == "/apps-ports/close"], [{"port": 3000}])

    def test_agent_in_a_deployment(self):
        out = self.got("agent in a deployment")
        self.assertEqual(out["kinds"], ["claude", "codex", "shell", "agent"])
        self.assertEqual([v for v, off in out["places"] if not off], ["dev"])   # only the devbox
        self.assertEqual(out["preset"], "agent")
        made = [b for m, p, b in out["log"] if m == "POST" and p == "/sessions"]
        self.assertEqual(len(made), 1)
        self.assertEqual((made[0]["preset"], made[0]["label"]), ("agent", "エージェント"))

    def test_a_demo_room_offers_only_its_ai(self):
        out = self.got("demo: only the AI")
        self.assertEqual((out["kinds"], out["places"], out["presets"]), (["agent"], ["dev"], ["agent"]))
        self.assertTrue(out["loginsHidden"])
        self.assertEqual(out["machines"], ["local", "auth"])   # no ssh machines, no Email, no root


if __name__ == "__main__":
    unittest.main()
