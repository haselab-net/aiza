// 画面共有を受ける (the deployment notes 段2): the room's screen receives the
// presenter's screen over WebRTC. The offer comes through the gateway
// (/agents/meet/screen/share, this screen's cookie); the answer goes back the
// same way, its ICE candidates in it (no trickle, no STUN/TURN: the room's
// PC and the presenter's are on the same campus net). meet-screen.js calls
// show() while the meeting's mode is 画面共有 and stop() when it is not.
(function () {
  const t = window.aizaI18n.t;
  const base = window.aizaBase || "";
  const $ = (id) => document.getElementById(id);
  const URL_ = `${base}/agents/meet/screen/share`;
  let pc = null;
  let share = null;
  let busy = false;

  const post = (body) => fetch(URL_, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const gathered = (c) => new Promise((resolve) => {
    if (c.iceGatheringState === "complete") return resolve();
    const done = () => { if (c.iceGatheringState === "complete") { c.removeEventListener("icegatheringstatechange", done); resolve(); } };
    c.addEventListener("icegatheringstatechange", done);
    setTimeout(resolve, 3000);
  });

  function stop() {
    if (pc) { try { pc.close(); } catch (e) { /* closed */ } }
    pc = null;
    share = null;
    const v = $("share-video");
    if (v) { v.srcObject = null; v.hidden = true; }
  }

  async function step() {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch(URL_, { credentials: "same-origin" }).then((x) => x.json());
      if (!r.share) {
        if (share) stop();
        $("share-note").textContent = t("meet.screen_share_waiting");
        return;
      }
      if (r.share !== share) {             // a new share: ready to receive
        stop();
        share = r.share;
        await post({ action: "want", share });
        return;
      }
      if (r.offer && !pc) {
        pc = new RTCPeerConnection({ iceServers: [] });
        pc.ontrack = (ev) => {
          const v = $("share-video");
          v.srcObject = ev.streams[0];
          v.hidden = false;
          $("share-note").textContent = "";
        };
        pc.onconnectionstatechange = () => {
          if (pc && ["failed", "closed"].includes(pc.connectionState)) { const s = share; stop(); share = s; post({ action: "want", share: s }); }
        };
        await pc.setRemoteDescription({ type: "offer", sdp: r.offer });
        await pc.setLocalDescription(await pc.createAnswer());
        await gathered(pc);
        await post({ action: "answer", share, sdp: pc.localDescription.sdp });
      }
    } catch (e) {
      /* the next step tries again */
    } finally {
      busy = false;
    }
  }

  let timer = null;
  window.aizaMeetShare = {
    show() {
      if (!timer) { step(); timer = setInterval(step, 1000); }
    },
    stop() {
      clearInterval(timer);
      timer = null;
      stop();
    },
  };
})();
