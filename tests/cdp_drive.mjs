// Drives a headless Chrome page with real input events over the DevTools protocol (the page tests'
// --dump-dom runs cannot: their events are synthetic, and a window is at least 500 wide).
//   node cdp_drive.mjs <devtools port> <url>  < actions.json  > results.json
// actions: [{emulate: {width, height, mobile, touch}}, {nav: true}, {wait: ms}, {eval: "js"} (its value is kept, unless keep: false),
//           {shot: "file.png"} (the window as a PNG),
//           {touch: [[x, y], [x, y], ...]} (a finger down at the first point, moved through the rest, lifted),
//           {mouse: [[x, y], ...]} (the left button, the same way), {key: "ArrowUp"}]
// a point may be {eval: "js"} giving [x, y] at that moment
import { writeFileSync } from "node:fs";
const [port, url] = process.argv.slice(2);
const actions = JSON.parse(await new Promise((ok) => { let s = ""; process.stdin.on("data", (d) => (s += d)); process.stdin.on("end", () => ok(s)); }));
const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const ws = new WebSocket(list.find((x) => x.type === "page").webSocketDebuggerUrl);
await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
let seq = 0;
const waiting = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && waiting.has(d.id)) { waiting.get(d.id)(d); waiting.delete(d.id); } };
const send = (method, params = {}) => new Promise((ok, no) => {
  const id = ++seq;
  waiting.set(id, (d) => (d.error ? no(new Error(method + ": " + d.error.message)) : ok(d.result)));
  ws.send(JSON.stringify({ id, method, params }));
});
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const evaluate = async (js) => {
  const r = await send("Runtime.evaluate", { expression: js, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error("eval: " + (r.exceptionDetails.exception?.description || r.exceptionDetails.text) + " in " + js.slice(0, 120));
  return r.result.value;
};
const point = async (p) => (Array.isArray(p) ? p : evaluate(p.eval));
const out = [];
try {
  for (const a of actions) {
    if (a.emulate) {
      const e = a.emulate;
      await send("Emulation.setDeviceMetricsOverride", { width: e.width, height: e.height, deviceScaleFactor: 1, mobile: !!e.mobile });
      await send("Emulation.setTouchEmulationEnabled", { enabled: !!e.touch, maxTouchPoints: e.touch ? 5 : 1 });
    } else if (a.nav) {
      await send("Page.enable");
      await send("Page.navigate", { url });
    } else if (a.wait) await sleep(a.wait);
    else if (a.shot) writeFileSync(a.shot, Buffer.from((await send("Page.captureScreenshot", { format: "png" })).data, "base64"));
    else if (a.eval) { const v = await evaluate(a.eval); if (a.keep !== false) out.push(v); }
    else if (a.touch || a.mouse) {
      const pts = [];
      for (const p of a.touch || a.mouse) pts.push(await point(p));
      const [x0, y0] = pts[0];
      if (a.touch) {
        await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: x0, y: y0 }] });
        for (const [x, y] of pts.slice(1)) { await sleep(30); await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y }] }); }
        await sleep(30);
        await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      } else {
        await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: x0, y: y0 });
        await send("Input.dispatchMouseEvent", { type: "mousePressed", x: x0, y: y0, button: "left", buttons: 1, clickCount: 1 });
        for (const [x, y] of pts.slice(1)) { await sleep(30); await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y, button: "left", buttons: 1 }); }
        const [x1, y1] = pts[pts.length - 1];
        await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: x1, y: y1, button: "left", buttons: 0, clickCount: 1 });
      }
    } else if (a.key) {
      await send("Input.dispatchKeyEvent", { type: "keyDown", key: a.key, code: a.key, windowsVirtualKeyCode: { ArrowUp: 38, ArrowDown: 40 }[a.key] || 0 });
      await send("Input.dispatchKeyEvent", { type: "keyUp", key: a.key, code: a.key, windowsVirtualKeyCode: { ArrowUp: 38, ArrowDown: 40 }[a.key] || 0 });
    }
  }
  process.stdout.write(JSON.stringify({ ok: true, out }));
} catch (e) {
  process.stdout.write(JSON.stringify({ ok: false, error: e.message, out }));
}
ws.close();
process.exit(0);
