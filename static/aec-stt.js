"use strict";
const BASE = location.pathname.replace(/\/[^/]*$/, "");
const $ = (id) => document.getElementById(id);
const SAY = "これは読み上げの試験です。りんごとみかんとバナナを食べました。今日は天気がよく、散歩に行きたいと思います。";
const ua = navigator.userAgent;
$("env").textContent = "android=" + ((/Android (\d+)/.exec(ua) || [])[1] || "-") + " chrome=" + ((/Chrome\/(\d+)/.exec(ua) || [])[1] || "-");
function log(msg, cls) { const d = document.createElement("div"); d.className = cls || ""; d.textContent = new Date().toLocaleTimeString() + " " + msg; $("log").prepend(d); }
window.addEventListener("error", (e) => log("JS エラー: " + e.message, "leak"));
window.addEventListener("unhandledrejection", (e) => log("例外: " + (e.reason && (e.reason.name + " " + e.reason.message)), "leak"));
let gen = 0, stream = null, ctx = null, proc = null, on = false, playing = false, lastPlayEnd = 0, sttReady = false;
const RATE = 16000;
// energy VAD: a piece starts when the level passes the floor, ends after HANG ms below it
let chunks = [], inSpeech = false, quietMs = 0, speechMs = 0, floor = 0.01, sent = 0;
const HANG = 450, MIN = 300, MAXMS = 20000, LEAD = 6;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function ensureReady(my) {
  const t0 = Date.now(); let n = 0;
  const cur = () => on && my === gen;
  for (;;) {
    if (!cur()) return false;
    let j = null, status = 0;
    try { const r = await fetch(BASE + "/stt/status", { credentials: "same-origin" }); status = r.status; j = await r.json(); } catch (e) { j = { ready: false }; }
    if (!cur()) return false;                       // stopped or restarted while we waited
    if (status === 401) { log("ログインしていません", "leak"); return false; }
    if (status && status !== 200) { log("研究室 Whisper に繋がりません(" + status + " " + ((j && j.error) || "") + ")", "leak"); return false; }
    if (j && j.ready) { sttReady = true; log("研究室 Whisper 準備完了(待ち " + ((Date.now() - t0) / 1000).toFixed(1) + " 秒、問い合わせ " + (n + 1) + " 回)", "dim"); return true; }
    if (n % 20 === 0) {                              // asleep: ask to wake it (a POST), now and every minute
      let w = null, ws = 0;
      try { const r = await fetch(BASE + "/stt/wake", { method: "POST", credentials: "same-origin" }); ws = r.status; w = await r.json(); } catch (e) { ws = -1; }
      if (!cur()) return false;
      if (ws !== 200 || !w || !w.waking) { log("GPU 機を起こせません(" + ws + " " + ((w && w.error) || "") + ")", "leak"); return false; }
    }
    $("state").textContent = "GPU 機を起こしています… " + ((Date.now() - t0) / 1000).toFixed(0) + " 秒";
    if (++n > 40) { log("研究室 Whisper が起きませんでした", "leak"); return false; }
    await sleep(3000);
  }
}
function release() { stopSay(); on = false; gen++; sttReady = false; chunks = []; inSpeech = false; quietMs = 0; speechMs = 0; try { proc && proc.disconnect(); } catch (e) {} if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; if (ctx) ctx.close().catch(() => {}); ctx = null; }
function wav16(f32, rate) {
  const ratio = rate / RATE, n = Math.floor(f32.length / ratio), out = new DataView(new ArrayBuffer(44 + n * 2));
  const w = (o, s) => { for (let i = 0; i < s.length; i++) out.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); out.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
  out.setUint32(24, RATE, true); out.setUint32(28, RATE * 2, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true); w(36, "data"); out.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) { let a = 0; const k0 = Math.floor(i * ratio), k1 = Math.max(k0 + 1, Math.floor((i + 1) * ratio)); for (let k = k0; k < k1 && k < f32.length; k++) a += f32[k]; const s = Math.max(-1, Math.min(1, a / (k1 - k0))); out.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true); }
  return out.buffer;
}
async function sendPiece(f32, rate, endedAt, leakNow, my) {
  if (my !== gen || !on) return;
  const id = ++sent, tSend = Date.now();
  try {
    const r = await fetch(BASE + "/stt?lang=ja", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "audio/wav" }, body: wav16(f32, rate) });
    const j = await r.json();
    if (my !== gen || !on) return;                  // stopped meanwhile: nothing is added to the screen
    const dt = ((Date.now() - endedAt) / 1000).toFixed(1), up = ((Date.now() - tSend) / 1000).toFixed(1);
    if (!r.ok) return log("#" + id + " 失敗 " + r.status + " " + JSON.stringify(j), "leak");
    const hit = /りんご|みかん|バナナ|読み上げ|散歩|天気/.test(j.text || "");
    log("#" + id + " [" + (f32.length / rate).toFixed(1) + "秒の音 → 区切りから " + dt + "秒(送って返るまで " + up + "秒)] " + (j.text || "(空)") + (leakNow && hit ? "  ← 混入(読み上げの声)" : leakNow ? "  (読み上げ中)" : ""), leakNow && hit ? "leak" : "");
  } catch (e) { if (my === gen && on) log("#" + id + " 例外 " + e.name + " " + e.message, "leak"); }
}
$("go").onclick = async () => {
  if (on) return;
  on = true; sttReady = false; const my = ++gen;
  chunks = []; inSpeech = false; quietMs = 0; speechMs = 0;   // nothing from before a stop
  $("state").textContent = "マイクを開いています…";
  let st;
  try { st = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
  catch (e) { log("getUserMedia 失敗: " + e.name + " " + e.message, "leak"); if (my === gen) on = false; return; }
  // stopped (or restarted) while the permission was pending: the grant must not leave a recording open
  if (my !== gen || !on) { st.getTracks().forEach((t) => t.stop()); return; }
  stream = st;
  const s = stream.getAudioTracks()[0].getSettings();
  log("マイク: echoCancellation=" + JSON.stringify(s.echoCancellation), "dim");
  try { ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: RATE }); }
  catch (e) { ctx = new (window.AudioContext || window.webkitAudioContext)(); }
  const rate = ctx.sampleRate;
  log("音声処理 " + rate + " Hz" + (rate === RATE ? "(ブラウザが16kHzに変換)" : "(自前で間引き: 精度が落ちるかも)"), "dim");
  const src = ctx.createMediaStreamSource(stream);
  proc = ctx.createScriptProcessor(4096, 1, 1);
  const mute = ctx.createGain(); mute.gain.value = 0;
  proc.onaudioprocess = (e) => {
    if (!on || my !== gen) return;
    const d = new Float32Array(e.inputBuffer.getChannelData(0));
    let sum = 0; for (let i = 0; i < d.length; i++) sum += d[i] * d[i];
    const lvl = Math.sqrt(sum / d.length), ms = d.length / rate * 1000;
    $("fill").style.width = Math.min(100, lvl * 400) + "%";
    if (lvl > Math.max(floor * 3, 0.015)) { inSpeech = true; quietMs = 0; speechMs += ms; chunks.push(d); }
    else {
      if (!inSpeech) { floor = floor * 0.95 + lvl * 0.05; chunks = chunks.slice(-LEAD); chunks.push(d); }   // keep a little lead-in
      else { quietMs += ms; chunks.push(d); }
    }
    const total = chunks.length * d.length / rate * 1000;
    if (inSpeech && (quietMs >= HANG || total >= MAXMS)) {
      const all = new Float32Array(chunks.reduce((a, c) => a + c.length, 0)); let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
      const ok = speechMs >= MIN; const leakNow = playing || Date.now() - lastPlayEnd < 1500;
      chunks = []; inSpeech = false; quietMs = 0; speechMs = 0;
      if (ok && sttReady) sendPiece(all, rate, Date.now(), leakNow, my);
    }
  };
  src.connect(proc); proc.connect(mute); mute.connect(ctx.destination);
  $("state").textContent = "聞き取り中";
  const ready = await ensureReady(my);
  if (my !== gen) return;                           // a newer start or a stop owns the state now
  if (ready) $("state").textContent = "聞き取り中(Whisper 準備完了)";
  else { release(); $("state").textContent = "停止(研究室 Whisper が使えません)"; }
};
$("stop").onclick = () => { release(); stopSay(); $("state").textContent = "停止"; };
const audio = new Audio();
let sayGen = 0;
function stopSay() { sayGen++; playing = false; try { audio.pause(); } catch (e) {} }
$("say").onclick = async () => {
  const mine = ++sayGen; playing = true; log("読み上げ開始", "dim");
  const live = () => mine === sayGen;
  const done = () => { if (!live()) return; playing = false; lastPlayEnd = Date.now(); log("読み上げ終わり", "dim"); };
  try {
    audio.muted = true; audio.play().catch(() => {}); audio.pause(); audio.muted = false;
    const vr = await fetch(BASE + "/tts/voices", { credentials: "same-origin" });
    const vj = await vr.json();
    if (!live()) return;                            // stopped while waiting: nothing is spoken
    const v = (vj.voices || []).filter((x) => x.lang === "ja-JP"); const vv = v.find((x) => x.kind === "Wavenet") || v[0];
    const r = await fetch(BASE + "/tts", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ voice: vv.name, text: SAY }) });
    const blob = await r.blob();
    if (!live()) return;
    audio.src = URL.createObjectURL(blob); audio.onended = done; audio.onerror = done;
    await audio.play();
    if (!live()) audio.pause();
  } catch (e) { if (live()) { log("読み上げ例外 " + e.name + " " + e.message, "leak"); done(); } }
};
