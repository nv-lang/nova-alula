// One immutable machine per process. The HTTP client supplies only inspect inputs.
import {createServer} from 'node:http'
import {randomBytes} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {statSync, copyFileSync, mkdtempSync, readFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {dirname, join, resolve} from 'node:path'
import {inspectBranch,LIMITS} from './inspect-branch.mjs'
import {copyInstance,replayAnchors} from './replay-anchor.mjs'

const fromRun = process.argv[4] === '--from'
if (process.argv.length !== (fromRun ? 6 : 5)) throw Error('node rehearse.mjs CLI VIEWER (MACHINE.json | --from DIR)')
const [cli, viewer] = process.argv.slice(2,4).map(p => resolve(p))
const source = resolve(process.argv.at(-1))
const root = mkdtempSync(join(tmpdir(), 'rehearse-'))
process.once('exit', () => rmSync(root, {recursive:true, force:true}))
const instance = fromRun ? copyInstance(source,root) : null
const machine = join(instance ?? root, 'machine.alula.json')
function copy(path,target,limit) {
  const stat = statSync(path)
  if (!stat.isFile() || stat.size > limit) throw Error('Invalid machine package')
  copyFileSync(path,target)
}
if (!fromRun) copy(source,machine,LIMITS.machine)
if (!fromRun) for (const name of ['registry.md','journal.md']) {
  try { copy(join(dirname(source),name), join(root,name), LIMITS.side) }
  catch (error) { if (error.code !== 'ENOENT') throw error }
}
let shell
try {
  shell = execFileSync(viewer, [instance ?? machine], {
    cwd:root, stdio:['ignore','pipe','ignore'], encoding:'utf8', maxBuffer:16*1024*1024, timeout:30000
  })
} catch (error) {
  const reason=error.stdout?.trim()
  const known=['artifact mismatch','trace mismatch','snapshot mismatch','event mismatch','snapshot state mismatch']
  console.error('rehearse: '+(known.includes(reason)?reason:'viewer недоступен или отверг копию'))
  process.exit(1)
}
if (!shell.includes('<body>') || !shell.includes('rehearsal-editor.mjs')) {
  throw Error('Rebuild viewer with the rehearsal editor')
}
const editor = readFileSync(new URL('./rehearsal-editor.mjs',import.meta.url))
const token = randomBytes(32).toString('hex')
// Only public event positions reach the browser. The snapshots stay here.
const anchors = instance ? await replayAnchors(cli,instance).catch(() => null) : null
const points = instance ? JSON.stringify(anchors ? [...anchors.keys()] : null) : '[]'
const html = shell.replace('<body>', '<body><script id="simulation-cases" type="application/json" data-key="'+token+'">'+points+'</script>')
const maxBytes = 128*1024
let host
let busy = false
const server = createServer({requestTimeout:10000,headersTimeout:5000}, async (req,res) => {
  const send = (status,body='',type='text/plain') => {
    res.writeHead(status, {
      'Content-Type': type+'; charset=utf-8', 'Cache-Control':'no-store',
      'X-Content-Type-Options':'nosniff', 'Referrer-Policy':'no-referrer',
      'Content-Security-Policy':"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    })
    res.end(body)
  }
  if (req.headers.host !== host) return send(403)
  if (req.method === 'GET' && req.url === '/') return send(200,html,'text/html')
  if (req.method === 'GET' && req.url === '/rehearsal-editor.mjs') return send(200,editor,'text/javascript')
  if (req.method !== 'POST' || req.url !== '/inspect') return send(404)
  if (req.headers.origin !== 'http://'+host || req.headers['x-rehearsal'] !== token ||
      req.headers['content-type'] !== 'application/json') return send(403)
  if (busy) return send(503)
  const length = Number(req.headers['content-length'])
  if (!Number.isSafeInteger(length) || length < 1 || length > maxBytes) return send(413)
  try {
    const chunks = []
    for await (const chunk of req) chunks.push(chunk)
    const input = JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks)))
    if (busy) return send(503)
    busy = true
    try {
      let anchor = null
      if (instance) {
        anchor = anchors?.get(input.index)
        if (!anchor) return send(422, '{"step":null}', 'application/json')
        if (input.reference === true && Object.keys(input).length === 2) {
          return send(200,JSON.stringify({steps:anchor.reference}),'application/json')
        }
        delete input.index
      }
      const result = await inspectBranch(cli,machine,input,anchor)
      return send(200,JSON.stringify(result),'application/json')
    } finally { busy = false }
  } catch (error) {
    const step = Number.isSafeInteger(error?.step) ? error.step : null
    if (!res.destroyed) send(422,JSON.stringify({step}),'application/json')
  }
})
server.listen(0,'127.0.0.1',() => {
  host = '127.0.0.1:'+server.address().port
  console.log('http://'+host+'/')
})
for (const signal of ['SIGINT','SIGTERM']) process.once(signal, () => server.close())
