window.addEventListener("unhandledrejection", (e) => report("error", "unhandled", e.reason));
window.addEventListener("error", (e) => { try { report("error", "window", { name: "Error", message: e.message + " @" + (e.lineno || "?") }); } catch (x) {} const d = document.createElement("pre"); d.style.color = "#f88"; d.textContent = "JS エラー: " + e.message + " (" + (e.lineno || "?") + ")"; document.body.prepend(d); });
"use strict";
const BASE = location.pathname.replace(/\/[^/]*$/, "");
const SAY = "これは読み上げの試験です。りんごとみかんとバナナを食べました。今日は天気がよく、散歩に行きたいと思います。";
const $ = (id) => document.getElementById(id);
// Numbers and exception text only go to the backend log (no transcript, no audio).
const UAINFO = (() => {
  const u = navigator.userAgent;
  const a = /Android (\d+)/.exec(u), c = /(?:Chrome|CriOS)\/(\d+)/.exec(u);
  return "android=" + (a ? a[1] : "-") + " chrome=" + (c ? c[1] : "-") + " mobile=" + /Mobile/.test(u);
})();
function report(kind, stage, e, extra) {
  try {
    const body = JSON.stringify({
      kind, stage, name: e && e.name || "", msg: String((e && e.message) || e || "").slice(0, 200),
      ua: UAINFO, mode: typeof mode === "string" ? mode : "", sr: !!(window.SpeechRecognition || window.webkitSpeechRecognition),
      start_len: (window.SpeechRecognition || window.webkitSpeechRecognition) ? (window.SpeechRecognition || window.webkitSpeechRecognition).prototype.start.length : -1,
      extra: extra || "",
    });
    fetch(BASE + "/aec-test-log", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => {});
  } catch (x) {}
}
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let mode = "A", rec = null, stream = null, playing = false, on = false;
const env = [];
env.push("UA: " + navigator.userAgent);
env.push("SpeechRecognition: " + (SR ? "あり" : "なし"));
env.push("start.length: " + (SR ? SR.prototype.start.length : "-") + "(1 なら track を受ける形)");
env.push("echoCancellation 対応: " + (navigator.mediaDevices && navigator.mediaDevices.getSupportedConstraints().echoCancellation));
$("env").textContent = env.join("\n");
function log(msg, cls) {
  const d = document.createElement("div");
  d.className = cls || "";
  d.textContent = new Date().toLocaleTimeString() + " " + msg;
  $("log").prepend(d);
}
function setState() {
  $("state").textContent = (on ? "聞き取り中" : "停止中") + " / 方式 " + mode + (playing ? " / 読み上げ中" : "");
}
function setMode(m) {
  mode = m; $("mA").classList.toggle("on", m === "A"); $("mB").classList.toggle("on", m === "B");
  if (on) { stopAll(); startListen(); }
  setState();
}
$("mA").onclick = () => setMode("A");
$("mB").onclick = () => setMode("B");
async function startListen() {
  if (!SR) return log("SpeechRecognition がありません", "leak");
  on = true;
  rec = new SR();
  rec.lang = "ja-JP"; rec.continuous = true; rec.interimResults = true;
  rec.onresult = (e) => {
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i], tx = r[0].transcript;
      if (!r.isFinal) continue;
      const leak = playing || (Date.now() - lastPlayEnd < 1500);
      const hit = /りんご|みかん|バナナ|読み上げ|散歩|天気/.test(tx);
      log("[" + mode + "] " + tx + (leak ? (hit ? "  ← 混入(読み上げの声)" : "  (読み上げ中に聞こえた)") : ""), leak && hit ? "leak" : "ok");
    }
  };
  rec.onerror = (e) => { log("error: " + e.error, "leak"); report("error", "recognition", { name: e.error, message: e.message || "" }); };
  rec.onend = () => { if (on && rec) setTimeout(() => { try { rec.start(...(startArgs)); } catch (e) {} }, 250); };
  startArgs = [];
  if (mode === "B") {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      const tr = stream.getAudioTracks()[0];
      const s = tr.getSettings();
      log("track 設定: echoCancellation=" + s.echoCancellation + " noiseSuppression=" + s.noiseSuppression + " autoGainControl=" + s.autoGainControl, "dim");
      startArgs = [tr];
    } catch (e) { log("getUserMedia 失敗: " + e.name + " " + e.message, "leak"); report("error", "getUserMedia", e); on = false; setState(); return; }
  }
  try {
    rec.start(...startArgs);
    log(mode === "B" ? "start(track) を受け付けた(例外なし)" : "start() 開始", "ok");
    report("info", "start-" + mode, null, "accepted");
  } catch (e) { log("start 失敗: " + e.name + " " + e.message, "leak"); report("error", "start-" + mode, e); on = false; }
  setState();
}
let startArgs = [];
function stopAll() {
  on = false;
  try { rec && rec.abort(); } catch (e) {}
  rec = null;
  if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
  setState();
}
$("go").onclick = () => { stopAll(); startListen(); };
$("stop").onclick = () => { stopAll(); speechSynthesis.cancel(); audio.pause(); };
const audio = new Audio();
audio.preload = "auto";
let lastPlayEnd = 0, ttsDone = false;
function ended() { if (ttsDone) return; ttsDone = true; playing = false; lastPlayEnd = Date.now(); setState(); log("読み上げ終わり", "dim"); }
function deviceVoice(why) {
  log("端末の声に切替: " + why, "dim");
  try {
    if (!window.speechSynthesis) throw new Error("speechSynthesis なし");
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(SAY); u.lang = "ja-JP";
    u.onend = ended;
    u.onerror = (ev) => { log("端末の声の例外: " + ev.error, "leak"); report("error", "tts-device", { name: ev.error, message: "" }); ended(); };
    speechSynthesis.speak(u);
    // Android often never reports the end: give up after a while
    setTimeout(ended, 600 + SAY.length * 150);
  } catch (e) { log("端末の声が使えない: " + e.message, "leak"); report("error", "tts-device", e); ended(); }
}
// A play() after an await can lose the tap's permission: unlock the element inside the tap itself.
function unlockAudio() {
  try {
    audio.muted = true;
    const p = audio.play();
    if (p && p.catch) p.catch(() => {});
    audio.pause(); audio.muted = false;
  } catch (e) {}
}
$("say").onclick = async () => {
  ttsDone = false; playing = true; setState(); log("読み上げ開始", "dim");
  unlockAudio();
  let stage = "voices";
  try {
    const vr = await fetch(BASE + "/tts/voices", { credentials: "same-origin" });
    if (!vr.ok) throw new Error("voices " + vr.status);
    const vs = ((await vr.json()).voices || []).filter((v) => v.lang === "ja-JP");
    const v = vs.find((x) => x.kind === "Wavenet") || vs[0];
    if (!v) throw new Error("no ja-JP voice");
    stage = "tts-fetch";
    const r = await fetch(BASE + "/tts", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ voice: v.name, text: SAY }),
    });
    if (!r.ok) throw new Error("tts " + r.status);
    const blob = await r.blob();
    stage = "tts-play";
    audio.src = URL.createObjectURL(blob);
    audio.onended = ended;
    audio.onerror = () => { const er = audio.error; report("error", "tts-audio-element", { name: "MediaError", message: er ? er.code + " " + er.message : "" }); deviceVoice("audio 要素の例外"); };
    await audio.play();
    log("Google の声で再生", "dim");
    report("info", "tts-play", null, "ok");
  } catch (e) {
    log("例外(" + stage + "): " + e.name + " " + e.message, "leak");
    report("error", stage, e);
    deviceVoice(stage);
  }
};
setState();
