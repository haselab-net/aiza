"use strict";
const BASE = location.pathname.replace(/\/[^/]*$/, "");
const $ = (id) => document.getElementById(id);
const SAY = "これは読み上げの試験です。りんごとみかんとバナナを食べました。今日は天気がよく、散歩に行きたいと思います。";
window.addEventListener("error", (e) => { const d = document.createElement("pre"); d.style.color = "#f88"; d.textContent = "JS エラー: " + e.message + " (" + (e.lineno || "?") + ")"; document.body.prepend(d); report("error", "window", { name: "Error", message: e.message }); });
window.addEventListener("unhandledrejection", (e) => report("error", "unhandled", e.reason));
const ua = navigator.userAgent;
const UAINFO = "android=" + ((/Android (\d+)/.exec(ua) || [])[1] || "-") + " chrome=" + ((/Chrome\/(\d+)/.exec(ua) || [])[1] || "-");
function report(kind, stage, e, extra) {
  try { fetch(BASE + "/aec-test-log", { method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true,
    body: JSON.stringify({ kind, stage, name: (e && e.name) || "", msg: String((e && e.message) || e || "").slice(0, 200), ua: UAINFO, mode: aecMode + "/" + playMode, sr: false, start_len: -1, extra: extra || "" }) }).catch(() => {}); } catch (x) {}
}
let aecMode = "true", playMode = "direct", stream = null, ctx = null, an = null, buf = null, timer = null, level = 0;
$("env").textContent = UAINFO + "\nsupported echoCancellation: " + (navigator.mediaDevices && navigator.mediaDevices.getSupportedConstraints().echoCancellation) + "\n" + ua;
function pick(attr, val, set) {
  document.querySelectorAll("[data-" + attr + "]").forEach((b) => b.classList.toggle("on", b.dataset[attr] === val));
  set(val);
}
document.querySelectorAll("[data-aec]").forEach((b) => b.onclick = () => { pick("aec", b.dataset.aec, (v) => aecMode = v); if (stream) closeMic().then(openMic); });
document.querySelectorAll("[data-play]").forEach((b) => b.onclick = () => pick("play", b.dataset.play, (v) => playMode = v));
async function closeMic() { clearInterval(timer); if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; if (ctx) { try { await ctx.close(); } catch (e) {} ctx = null; } }
async function openMic() {
  const ec = aecMode === "off" ? false : aecMode === "all" ? "all" : true;
  const c = { audio: { echoCancellation: ec, noiseSuppression: aecMode !== "off", autoGainControl: aecMode !== "off" } };
  try { stream = await navigator.mediaDevices.getUserMedia(c); }
  catch (e) { $("now").textContent = "getUserMedia 失敗: " + e.name + " " + e.message; report("error", "getUserMedia", e, aecMode); return; }
  const s = stream.getAudioTracks()[0].getSettings();
  $("now").textContent = "マイク開いた: echoCancellation=" + JSON.stringify(s.echoCancellation) + "(指定 " + aecMode + ")";
  ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = ctx.createMediaStreamSource(stream);
  an = ctx.createAnalyser(); an.fftSize = 1024; buf = new Float32Array(an.fftSize); src.connect(an);
  timer = setInterval(() => {
    an.getFloatTimeDomainData(buf);
    let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    level = Math.sqrt(sum / buf.length);
    $("fill").style.width = Math.min(100, level * 400) + "%";
  }, 50);
  report("info", "mic-open", null, "ec=" + JSON.stringify(s.echoCancellation));
}
$("talk").onclick = async () => {
  if (!stream) return $("res").textContent += "\n先に①でマイクを開いてください";
  const tr = stream.getAudioTracks()[0], a = [];
  $("now").textContent = "今から3秒、声を出してください";
  const t0 = Date.now(); while (Date.now() - t0 < 3000) { a.push(level); await sleep(50); }
  const line = aecMode + " 声のみ: 平均" + (a.reduce((x, y) => x + y, 0) / a.length).toFixed(4) + " 最大" + a.reduce((x, y) => Math.max(x, y), 0).toFixed(4) + " / track muted=" + tr.muted + " state=" + tr.readyState + " ctx=" + (ctx && ctx.state);
  $("res").textContent += "\n" + line; report("info", "talk", null, line);
};
$("go").onclick = async () => { await closeMic(); await openMic(); };
$("stop").onclick = async () => { await closeMic(); audio.pause(); speechSynthesis.cancel(); };
const audio = new Audio();
let pc1 = null, pc2 = null, outEl = null;
async function loopback(el) {
  const st = el.captureStream ? el.captureStream() : el.mozCaptureStream();
  pc1 = new RTCPeerConnection(); pc2 = new RTCPeerConnection();
  pc1.onicecandidate = (e) => e.candidate && pc2.addIceCandidate(e.candidate);
  pc2.onicecandidate = (e) => e.candidate && pc1.addIceCandidate(e.candidate);
  outEl = new Audio();
  pc2.ontrack = (e) => { outEl.srcObject = new MediaStream([e.track]); outEl.play().catch((x) => report("error", "loop-out-play", x)); };
  st.getAudioTracks().forEach((t) => pc1.addTrack(t, st));
  if (!st.getAudioTracks().length) { await new Promise((r) => { st.onaddtrack = r; setTimeout(r, 1500); }); st.getAudioTracks().forEach((t) => pc1.addTrack(t, st)); }
  const off = await pc1.createOffer(); await pc1.setLocalDescription(off);
  await pc2.setRemoteDescription(off); const ans = await pc2.createAnswer(); await pc2.setLocalDescription(ans); await pc1.setRemoteDescription(ans);
}
function closeLoop() { try { pc1 && pc1.close(); pc2 && pc2.close(); outEl && outEl.pause(); } catch (e) {} pc1 = pc2 = outEl = null; }
var sleep = (ms) => new Promise((r) => setTimeout(r, ms));
$("say").onclick = async () => {
  if (!stream) return $("res").textContent = "先に①でマイクを開いてください";
  const label = aecMode + "/" + playMode;
  let stage = "base";
  try {
    // 1.5 s of silence as the baseline
    const base = []; const t0 = Date.now(); while (Date.now() - t0 < 1500) { base.push(level); await sleep(50); }
    stage = "tts-fetch";
    const vr = await fetch(BASE + "/tts/voices", { credentials: "same-origin" });
    const vs = ((await vr.json()).voices || []).filter((v) => v.lang === "ja-JP");
    const v = vs.find((x) => x.kind === "Wavenet") || vs[0];
    const r = await fetch(BASE + "/tts", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ voice: v.name, text: SAY }) });
    if (!r.ok) throw new Error("tts " + r.status);
    audio.src = URL.createObjectURL(await r.blob());
    stage = "play-" + playMode;
    let ended = false; audio.onended = () => { ended = true; };
    if (playMode === "loop") { audio.muted = true; await audio.play(); await loopback(audio); } else { audio.muted = false; await audio.play(); }
    const during = []; let stalled = false, lastT = -1, still = 0;
    while (!ended && during.length < 600) {
      during.push(level); await sleep(50);
      if (audio.currentTime === lastT) { if (++still > 30) { stalled = true; break; } } else { still = 0; lastT = audio.currentTime; }
    }
    closeLoop(); audio.pause();
    const avg = (a) => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0, mx = (a) => a.reduce((x, y) => Math.max(x, y), 0);
    const line = label + ": 無音 平均" + avg(base).toFixed(4) + " / 読み上げ中 平均" + avg(during).toFixed(4) + " 最大" + mx(during).toFixed(4)
      + " / 再生" + (stalled ? "が止まった" : "は最後まで進んだ") + "(" + audio.currentTime.toFixed(1) + "秒)";
    $("res").textContent += "\n" + line;
    report("info", "result", null, line);
  } catch (e) {
    closeLoop();
    $("res").textContent += "\n" + label + " 例外(" + stage + "): " + e.name + " " + e.message;
    report("error", stage, e, label);
  }
};
