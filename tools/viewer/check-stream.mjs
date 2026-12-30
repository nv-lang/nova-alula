// Linux, real Deadline instance. Set CHROMIUM for native EventSource checks.
import assert from 'node:assert/strict'
import {execFileSync, spawn} from 'node:child_process'
import {once} from 'node:events'
import {copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'
import {openBrowser} from './browser.mjs'

const [cli, viewer] = process.argv.slice(2, 4).map(p => resolve(p))
const port = process.argv[4] || '41582'
const origin = 'http://127.0.0.1:' + port
const root = mkdtempSync(join(tmpdir(), 'stream195-'))
const fixture = resolve('probes/deadline')
const run = (...args) => execFileSync(cli, args, {cwd: root, encoding: 'utf8', timeout: 60000})
let server, browser

async function frame(id) {
  const headers = id ? {'Last-Event-ID': id} : {}
  const r = await fetch(origin + '/events', {headers, signal: AbortSignal.timeout(8000)})
  assert.equal(r.status, 200)
  assert.match(r.headers.get('content-type'), /^text\/event-stream/)
  assert.equal(r.headers.get('cache-control'), 'no-store')
  const data = await r.text()
  const match = /^retry: 400\nid: ([a-f0-9]{64})\nevent: (change|heartbeat)\ndata: \{\}\n\n$/.exec(data)
  assert.ok(match, 'unexpected frame')
  return {id: match[1], kind: match[2]}
}

async function until(expression) {
  for (let i = 0; i < 100; ++i) {
    if (await browser.evaluate(expression)) return
    await wait(100)
  }
  throw Error('timeout: ' + expression)
}

try {
  for (const f of ['executor.toml', 'input.json']) copyFileSync(join(fixture, f), join(root, f))
  run('prepare', join(fixture, 'deadline.alula.md'), '--id', 'live195',
    '--registry', join(fixture, 'registry.md'), '--config', 'executor.toml', '--input', 'input.json')
  const dir = join(root, '.alula', 'live195')
  server = spawn(viewer, [dir, '--live', port], {cwd: root, stdio: ['ignore', 'pipe', 'inherit']})
  const [banner] = await once(server.stdout, 'data', {signal: AbortSignal.timeout(5000)})
  assert.equal(banner.toString().trim(), origin + '/')
  for (const [route, method] of [['/events?x', 'GET'], ['/events', 'POST']]) {
    const r = await fetch(origin + route, {method})
    assert.ok(r.status >= 400 && r.status < 500)
  }
  const first = await frame()
  assert.equal(first.kind, 'change')
  const start = Date.now()
  assert.deepEqual(await frame(first.id), {...first, kind: 'heartbeat'})
  assert.ok(Date.now() - start >= 2500)
  if (process.env.CHROMIUM) {
    browser = await openBrowser(process.env.CHROMIUM)
    await browser.call('Page.enable')
    await browser.call('Page.addScriptToEvaluateOnNewDocument', {source: `
      window.framesSeen = []
      window.EventSource = class extends EventSource {
        constructor(url) {
          super(url)
          for (const type of ['change', 'heartbeat'])
            this.addEventListener(type, e => framesSeen.push([type, e.lastEventId]))
        }
      }`})
    await browser.visit(origin + '/')
    await until('framesSeen.length >= 2 && framesSeen[1][0] === "heartbeat"')
    await browser.evaluate('document.querySelector(".follow").click()')
  }
  const waiting = frame(first.id)
  await wait(350)
  assert.match(run('resume', 'live195'), /finished Done/)
  const next = await waiting
  assert.equal(next.kind, 'change')
  assert.notEqual(next.id, first.id)
  const model = await (await fetch(origin + '/model')).json()
  assert.equal(model.history.state, 'Done')
  if (browser) {
    const total = model.history.events.length
    await until('document.querySelector(".number").textContent === "2 / ' + total + '"')
    await browser.evaluate('document.querySelector(".follow").click()')
    await until('document.querySelector(".number").textContent === "' + total + ' / ' + total + '"')
    const snapshot = join(dir, 'inst.snapshot')
    const good = readFileSync(snapshot)
    writeFileSync(snapshot, '{')
    await until('document.querySelector(".number").textContent === ""')
    writeFileSync(snapshot, good)
    await until('document.querySelector(".number").textContent.endsWith("/ ' + total + '")')
    console.log('PASS native reconnect, pause, recovery after binding loss')
  }
  console.log('PASS bounded SSE, heartbeat, change, real timer')
} finally {
  await browser?.close()
  if (server?.pid && server.exitCode === null && server.signalCode === null) {
    const closed = once(server, 'close')
    server.kill()
    await closed
  }
  rmSync(root, {recursive: true, force: true})
}
