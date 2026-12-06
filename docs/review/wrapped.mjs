// wrapped.html 的 CDP 截圖：每張卡進場後等動畫跑完再截（--screenshot 的 virtual-time 跑不完 CSS 動畫，數字會停在 0）
// 用法：先起 python3 -m http.server 8934 --bind 127.0.0.1
//   node docs/review/wrapped.mjs <outdir>                 手機 390×844
//   W=1080 H=1920 node docs/review/wrapped.mjs <outdir>   影片尺寸
//   CARDS=1,11 只截這幾張；WAIT=ms 覆寫每張的等待
import { spawn } from 'node:child_process'
import { writeFileSync } from 'node:fs'
const CH = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const PORT = +(process.env.PORT || 9341), OUT = process.argv[2]
const W = +(process.env.W || 390), H = +(process.env.H || 844), DPR = +(process.env.DPR || (W < 600 ? 2 : 1))
const chrome = spawn(CH, ['--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
  `--remote-debugging-port=${PORT}`, `--user-data-dir=/tmp/wrapped-shoot-${Date.now()}`, `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' })
const sleep = ms => new Promise(r => setTimeout(r, ms))
let wsUrl = null
for (let i = 0; i < 40 && !wsUrl; i++) { await sleep(250); try { const j = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); const pg = j.find(t => t.type === 'page'); if (pg) wsUrl = pg.webSocketDebuggerUrl } catch (e) {} }
if (!wsUrl) { console.log('no target'); chrome.kill(); process.exit(1) }
const ws = new WebSocket(wsUrl)
await new Promise(r => ws.addEventListener('open', r))
let id = 0; const pending = new Map()
ws.addEventListener('message', ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) } })
const send = (method, params = {}) => new Promise(r => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })) })
const evalJs = async expr => { const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true }); return r.result && r.result.result ? r.result.result.value : null }
await send('Page.enable'); await send('Runtime.enable')
await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: DPR, mobile: W < 600 })
await send('Page.navigate', { url: `http://127.0.0.1:8934/wrapped.html?auto=0&t=${Date.now()}` })
for (let i = 0; i < 80; i++) { await sleep(250); if (await evalJs(`document.documentElement.dataset.ready === '1'`)) break }
await evalJs(`document.fonts.ready.then(() => 1)`)
const n = await evalJs('window.__wrapped.cards')
const only = process.env.CARDS ? process.env.CARDS.split(',').map(Number) : Array.from({ length: n }, (_, i) => i + 1)
const WAIT = { 11: 8500, 3: 4200, 4: 4600, 10: 4200 }
for (const c of only) {
  await evalJs(`window.__wrapped.go(${c - 1})`)
  await sleep(+(process.env.WAIT || WAIT[c] || 3600))
  // 溢位檢查：卡片內容不該超出舞台
  const ov = await evalJs(`(() => { const card = document.querySelectorAll('.card')[${c - 1}], s = document.getElementById('stage').getBoundingClientRect();
    const bad = [...card.querySelectorAll('*')].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > s.right + 1 || r.bottom > s.bottom + 1 || r.left < s.left - 1) && !e.closest('.wheel,.climbsvg') });
    return bad.slice(0, 4).map(e => e.className || e.tagName).join(' | ') })()`)
  const shot = await send('Page.captureScreenshot', { format: 'png' })
  writeFileSync(`${OUT}/card${String(c).padStart(2, '0')}.png`, Buffer.from(shot.result.data, 'base64'))
  console.log(`card ${c}`, ov ? `OVERFLOW: ${ov}` : 'ok')
}
ws.close(); chrome.kill(); process.exit(0)
