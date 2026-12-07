// wrapped.html → 直式 MP4（1080×1920、30fps、無聲；音樂他自己在抖音上配）
// 做法：慢動作錄影。頁面時間整個放慢 RATE 倍（performance.now／rAF 由注入的 shim 換算，CSS 動畫與轉場走
// Animation.setPlaybackRate），再全速連續截圖，每張記下當下的「頁面時間」，最後替每個 1/30 秒挑最近的一張。
// 不用 CDP 虛擬時間：那條路每格要等 2–3 秒（截圖在暫停的時間軸上等不到 frame），62 秒要錄一個多小時。
// 用法：先起 python3 -m http.server 8934 --bind 127.0.0.1
//   node docs/review/wrapped-record.mjs <framesDir> [秒數上限]     → <framesDir>/f00000.jpg…，印出最大取樣間隔
//   ffmpeg -framerate 30 -i <framesDir>/f%05d.jpg -c:v libx264 -pix_fmt yuv420p -crf 17 -movflags +faststart out.mp4
import { spawn } from 'node:child_process'
import { writeFileSync, mkdirSync } from 'node:fs'
const CH = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const PORT = 9361, OUT = process.argv[2], LIMIT = +(process.argv[3] || 0)
const W = 1080, H = 1920, FPS = 30, RATE = +(process.env.RATE || 0.2)
mkdirSync(OUT, { recursive: true })
const chrome = spawn(CH, ['--headless=new', '--no-sandbox', '--hide-scrollbars', '--force-device-scale-factor=1',
  `--remote-debugging-port=${PORT}`, `--user-data-dir=/tmp/wrapped-rec-${Date.now()}`, `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' })
const sleep = ms => new Promise(r => setTimeout(r, ms))
let wsUrl
for (let i = 0; i < 40 && !wsUrl; i++) { await sleep(250); try { wsUrl = (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find(t => t.type === 'page')?.webSocketDebuggerUrl } catch {} }
const ws = new WebSocket(wsUrl); await new Promise(r => ws.addEventListener('open', r))
let id = 0; const pending = new Map()
ws.addEventListener('message', ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) } })
const send = (method, params = {}) => new Promise(r => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })) })
const evalJs = async e => (await send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true })).result?.result?.value
await send('Page.enable'); await send('Runtime.enable'); await send('Animation.enable')
await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false })
// 時間 shim：__slow(rate) 之後 performance.now 與 rAF 的時間戳都照 rate 走
await send('Page.addScriptToEvaluateOnNewDocument', { source: `(() => {
  const pn = performance.now.bind(performance), raf = window.requestAnimationFrame.bind(window);
  let rate = 1, base = 0, realBase = 0;
  const now = () => base + (pn() - realBase) * rate;
  performance.now = now;
  window.requestAnimationFrame = cb => raf(() => cb(now()));
  window.__slow = r => { base = now(); realBase = pn(); rate = r; return base; };
})()` })
await send('Page.navigate', { url: `http://127.0.0.1:8934/wrapped.html?video=1&t=${Date.now()}` })
for (let i = 0; i < 80; i++) { await sleep(250); if (await evalJs(`document.documentElement.dataset.ready === '1'`)) break }
if (!(await evalJs(`document.documentElement.dataset.ready === '1'`))) { console.log('頁面沒載入（伺服器有開嗎？）'); chrome.kill(); process.exit(1) }
await evalJs('document.fonts.ready.then(() => 1)'); await sleep(800)

await send('Animation.setPlaybackRate', { playbackRate: RATE })
const start = await evalJs(`window.__slow(${RATE}); window.__wrapped.go(0); window.__wrapped.play(); performance.now()`)
const total = (LIMIT || (await evalJs('window.__wrapped.videoMs')) / 1000) + 0.4
const shots = []   // [pageTimeSec, jpegBuffer]
const t0 = Date.now()
for (;;) {
  const t = ((await evalJs('performance.now()')) - start) / 1000
  const shot = await send('Page.captureScreenshot', { format: 'jpeg', quality: 93 })
  shots.push([t, Buffer.from(shot.result.data, 'base64')])
  if (shots.length % 100 === 0) console.log(`  ${t.toFixed(1)}s / ${total.toFixed(1)}s  (real ${((Date.now() - t0) / 1000).toFixed(0)}s)`)
  if (t >= total) break
}
const n = Math.round(total * FPS)
let j = 0, maxGap = 0
for (let f = 0; f < n; f++) {
  const want = f / FPS
  while (j + 1 < shots.length && Math.abs(shots[j + 1][0] - want) <= Math.abs(shots[j][0] - want)) j++
  maxGap = Math.max(maxGap, Math.abs(shots[j][0] - want))
  writeFileSync(`${OUT}/f${String(f).padStart(5, '0')}.jpg`, shots[j][1])
}
console.log(`done ${n} frames from ${shots.length} shots, max offset ${(maxGap * 1000).toFixed(1)} ms`)
ws.close(); chrome.kill(); process.exit(0)
