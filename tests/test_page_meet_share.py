"""画面共有 (the deployment notes 段2) in headless Chrome: the room's screen
page (meet-screen.html with meet-share.js, as they are) receives a stream
over WebRTC with no STUN/TURN, its signalling through a stand-in of the
gateway's /agents/meet/screen/share. The sending side here is a small page
that speaks the presenter's half of the same exchange (meet.js's shareStep:
an offer per screen that says it is ready, the answer applied), with a
canvas's stream for a screen.

    python3 -m unittest discover -s tests -v
"""
import http.server
import json
import re
import subprocess
import tempfile
import time
import signal
import shutil
import os
import threading
import unittest
from pathlib import Path

from test_page_flow import CHROME

STATIC = Path(__file__).resolve().parents[1] / "static"
STATE = {"paired": True, "meeting": {"id": "m0000000000e1", "title": "会", "state": "live", "presenter": "v", "cur": None, "open": [],
                                     "mode": "share", "turn": 0, "roots": [], "rev": 1,
                                     "agenda": [{"who": "v", "minutes": 10, "nodes": [], "state": "now", "started": 1, "extra": 0, "links": []}]},
         "nodes": []}
SENDER = r"""<!doctype html><meta charset="utf-8"><canvas id="c" width="320" height="240"></canvas><script>
const c = document.getElementById("c"), g = c.getContext("2d");
setInterval(() => { g.fillStyle = `hsl(${Date.now() / 10 % 360},80%,50%)`; g.fillRect(0, 0, 320, 240); }, 50);
const stream = c.captureStream(10);
const pcs = new Map();
const gathered = (pc) => new Promise((r) => { if (pc.iceGatheringState === "complete") return r();
  pc.addEventListener("icegatheringstatechange", () => { if (pc.iceGatheringState === "complete") r(); }); setTimeout(r, 3000); });
async function step() {
  const r = await fetch("/sender/share").then((x) => x.json());
  for (const p of r.peers) {
    let pc = pcs.get(p.peer);
    if (!p.offered) {
      pc = new RTCPeerConnection({ iceServers: [] });
      for (const t of stream.getTracks()) pc.addTrack(t, stream);
      pcs.set(p.peer, pc);
      await pc.setLocalDescription(await pc.createOffer());
      await gathered(pc);
      await fetch("/sender/share", { method: "POST", body: JSON.stringify({ action: "offer", peer: p.peer, sdp: pc.localDescription.sdp }) });
    } else if (p.answer && pc && !pc.answered) { pc.answered = true; await pc.setRemoteDescription({ type: "answer", sdp: p.answer }); }
  }
}
setInterval(step, 500);
</script>"""
PROBE = ("const t0=Date.now();const iv=setInterval(()=>{const v=document.getElementById('share-video');"
         "if((v.videoWidth&&!v.hidden)||Date.now()-t0>20000){clearInterval(iv);"
         "fetch('/result',{method:'POST',body:JSON.stringify({hidden:v.hidden,w:v.videoWidth,h:v.videoHeight})});}},300);")


def serve():
    sig = {"share": "s1", "peers": {}}
    result = {}
    done = threading.Event()
    lock = threading.Lock()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_POST(self):
            b = self.body()
            if self.path == "/result":
                result.update(b)
                done.set()
                return self.send(200, b"{}", "application/json")
            with lock:
                if self.path == "/agents/meet/screen/share":
                    p = sig["peers"].setdefault("peer1", {"offer": None, "answer": None})
                    if b.get("action") == "want":
                        p.update(offer=None, answer=None)
                    elif b.get("action") == "answer":
                        p["answer"] = b.get("sdp")
                elif self.path == "/sender/share" and b.get("action") == "offer":
                    sig["peers"][b["peer"]].update(offer=b["sdp"], answer=None)
            self.send(200, b'{"ok":true}', "application/json")

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/agents/meet/screen":
                html = (STATIC / "meet-screen.html").read_text().replace("</body>", '<script src="/agents/probe.js"></script></body>')
                return self.send(200, html.encode(), "text/html; charset=utf-8")
            if p == "/agents/probe.js":
                return self.send(200, PROBE.encode(), "application/javascript")
            if p == "/agents/meet/screen/state":
                return self.send(200, json.dumps(STATE).encode(), "application/json")
            if p == "/agents/meet/screen/share":
                with lock:
                    peer = sig["peers"].get("peer1") or {}
                    out = {"share": sig["share"], "offer": peer.get("offer")}
                return self.send(200, json.dumps(out).encode(), "application/json")
            if p == "/sender":
                return self.send(200, SENDER.encode(), "text/html; charset=utf-8")
            if p == "/sender/share":
                with lock:
                    out = {"share": sig["share"], "peers": [{"peer": k, "offered": bool(v["offer"]), "answer": v["answer"]}
                                                            for k, v in sig["peers"].items()]}
                return self.send(200, json.dumps(out).encode(), "application/json")
            f = STATIC / p[len("/agents/"):] if p.startswith("/agents/") else None
            if f and f.is_file():
                return self.send(200, f.read_bytes(), "application/javascript")
            self.send(404, b"", "text/plain")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever,
                     kwargs={"poll_interval": 0.05}, daemon=True).start()
    srv.result, srv.done = result, done
    return srv


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class MeetShareTest(unittest.TestCase):
    def test_the_screen_receives_the_shared_screen(self):
        srv = serve()
        port = srv.server_address[1]
        flags = ["--headless=new", "--no-sandbox", "--disable-gpu", "--autoplay-policy=no-user-gesture-required"]
        procs = []
        # Chrome's own helpers outlive its main process and write into the profile: each Chrome in its own
        # process group, the whole group ended and waited for before its profile goes
        p1, p2 = tempfile.mkdtemp(prefix="aiza-meet-"), tempfile.mkdtemp(prefix="aiza-meet-")
        try:
            for prof, page in ((p1, "/sender"), (p2, "/agents/meet/screen")):
                procs.append(subprocess.Popen([CHROME, *flags, f"--user-data-dir={prof}", "--remote-debugging-port=0",
                                               f"http://127.0.0.1:{port}{page}"], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, start_new_session=True))
            srv.done.wait(40)
        finally:
            for pr in procs:
                for sig in (signal.SIGTERM, signal.SIGKILL):
                    try:
                        os.killpg(pr.pid, sig)
                    except ProcessLookupError:
                        break
                    try:
                        pr.wait(timeout=10)
                        time.sleep(0.5)          # (its helpers, in the same group, after it)
                    except subprocess.TimeoutExpired:
                        pass
            srv.shutdown()
            srv.server_close()
            for prof in (p1, p2):
                shutil.rmtree(prof, ignore_errors=True)
        out = srv.result
        self.assertTrue(out, "the screen page sent nothing")
        self.assertFalse(out["hidden"], out)
        self.assertEqual((out["w"], out["h"]), (320, 240), out)


if __name__ == "__main__":
    unittest.main()
