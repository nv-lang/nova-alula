// Node HTTP functional acceptance of the candidate viewer host: offline export and the --live server.
// Run from the repository root. Linux, Node 22+. No network except the viewer on IPv4 loopback.
//   node tools/viewer/transport.test.mjs /absolute/alula /absolute/viewer [PORT]
import {spawn,spawnSync,execFileSync} from 'node:child_process'
import {mkdtempSync,readFileSync,readdirSync,copyFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {createConnection,createServer} from 'node:net'
import {resolve,join} from 'node:path'
import {createHash} from 'node:crypto'
import {setTimeout as wait} from 'node:timers/promises'
import {once} from 'node:events'
import assert from 'node:assert/strict'

const [cli,viewer]=process.argv.slice(2,4).map(p=>resolve(p))
assert.ok(cli&&viewer,'usage: node tools/viewer/transport.test.mjs CLI VIEWER [PORT]')
const port=Number(process.argv[4]||39986)
const root=mkdtempSync(join(tmpdir(),'transport195-'))
const fixture=resolve('probes/deadline')
const dir=join(root,'.alula','live195')
const run=(bin,...args)=>execFileSync(bin,args,{cwd:root,timeout:90000,encoding:'utf8'})
const offline=(...args)=>spawnSync(viewer,args,{cwd:root,encoding:'utf8',timeout:60000,maxBuffer:64000000})
const capture=()=>readdirSync(dir).sort().map(f=>[f,createHash('sha256').update(readFileSync(join(dir,f))).digest('hex')])
const origin='http://127.0.0.1:'+port
const hostLine='Host: 127.0.0.1:'+port+'\r\n'
const CSP="default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"

// The port must be free beforehand, otherwise every bind assertion below is void.
await new Promise((ok,fail)=>{
  const probe=createServer()
  probe.once('error',()=>fail(Error('port '+port+' is busy')))
  probe.listen(port,'127.0.0.1',()=>probe.close(ok))
})
for(const f of ['executor.toml','input.json'])copyFileSync(join(fixture,f),join(root,f))
run(cli,'prepare',join(fixture,'deadline.alula.md'),'--id','live195','--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json')

let server,exited,stdout=''
async function launch(args){
  stdout=''
  server=spawn(viewer,args,{cwd:root,stdio:['ignore','pipe','inherit']})
  exited=once(server,'close')
  exited.catch(()=>{})
  server.stdout.setEncoding('utf8').on('data',d=>{stdout+=d})
  for(let n=0;n<100;n++){
    assert.equal(server.exitCode,null,'viewer exited before the banner: '+stdout)
    if(stdout.includes('\n'))return
    await wait(100)
  }
  throw Error('viewer printed no banner')
}
async function stop(){
  if(server && server.exitCode===null&&server.signalCode===null){server.kill();await exited}
}
async function get(path,options={}){
  const response=await fetch(origin+path,{...options,signal:AbortSignal.timeout(20000)})
  return {status:response.status,head:response.headers,body:await response.text()}
}
// Every answer carries the same transport contract; anything else fails the run.
function guarded(status,head,body,mime){
  const h=name=>head.get?.(name)??head[name.toLowerCase()]
  assert.equal(status,200)
  assert.equal(h('content-type'),mime+'; charset=utf-8')
  assert.equal(h('content-length'),String(Buffer.byteLength(body)))
  assert.equal(h('cache-control'),'no-store')
  assert.equal(h('x-content-type-options'),'nosniff')
  assert.equal(h('content-security-policy'),CSP)
  assert.equal(h('connection'),'close')
  return body
}
const json=r=>JSON.parse(guarded(r.status,r.head,r.body,'application/json'))
const html=r=>guarded(r.status,r.head,r.body,'text/html')

// Raw sockets. A reply ends with the host closing the connection; `error` records a reset or refused write.
function open(){
  const socket=createConnection({host:'127.0.0.1',port})
  const chunks=[]
  let error
  socket.on('error',e=>{error=e})
  const done=new Promise(ok=>socket.on('close',()=>ok({bytes:Buffer.concat(chunks).toString('latin1'),error})))
  socket.on('data',c=>chunks.push(c))
  const ready=new Promise((ok,fail)=>{socket.once('connect',ok);socket.once('error',fail)})
  return {socket,ready,done}
}
async function raw(request,limit=12000){
  const c=open()
  await c.ready
  c.socket.write(request)
  return await withLimit(c.done,limit)
}
async function withLimit(promise,ms){
  let timer
  try{return await Promise.race([promise,new Promise((_,fail)=>{timer=setTimeout(()=>fail(Error('raw exchange not finished in '+ms+' ms')),ms)})])}
  finally{clearTimeout(timer)}
}
try {
  const before = capture()
  const file = offline(dir)
  assert.equal(file.status, 0)
  await launch([dir, '--live', String(port)])
  assert.equal(stdout, origin + '/\n')
  const busy = offline(dir, '--live', String(port))
  assert.equal(busy.status, 1)
  assert.match(busy.stdout, /bind failed/)
  const page = html(await get('/'))
  const revision = page.match(/const liveRevision='([a-f0-9]{64})'/)?.[1]
  assert.ok(revision)
  assert.equal(page.replace("live=true;const liveRevision='" + revision + "'", "live=false;const liveRevision=''").trimEnd(), file.stdout.trimEnd())
  const model = json(await get('/model'))
  assert.ok(model.history.events.length)
  const poll = async () => json(await get('/model', {headers: {'X-Viewer-Revision': revision}}))
  for (const result of await Promise.all([poll(), poll(), poll()])) {
    assert.deepEqual(result, {kind: 'unchanged', revision})
  }
  const line = 'GET /model HTTP/1.1\r\n'
  for (const request of [
    line + 'Host: other.invalid\r\n',
    line + hostLine + 'Host: other.invalid\r\n',
    line + hostLine + 'X-Viewer-Revision: a\r\nX-Viewer-Revision: b\r\n',
    line + hostLine + 'Content-Length: 1\r\n\r\nx',
    line + hostLine + 'X-Padding: ' + 'x'.repeat(17000) + '\r\n',
    ...['POST /model', 'GET /missing', 'GET /model?x=1', 'HEAD /'].map(x => x + ' HTTP/1.1\r\n' + hostLine)
  ]) {
    const {bytes} = await raw(request + '\r\n')
    assert.match(bytes.slice(0, 40), /^HTTP\/1\.1 4\d\d /, request.slice(0, 55))
    assert.doesNotMatch(bytes, /const initial=|"history":/)
  }
  const slow = open()
  await slow.ready
  const started = performance.now()
  slow.socket.write(line)
  assert.deepEqual(json(await get('/model')), model)
  assert.ok(performance.now() - started < 2500, 'unfinished headers blocked another tab')
  await withLimit(slow.done, 8000)
  assert.ok(performance.now() - started >= 2400)
  const lost = open()
  await lost.ready
  lost.socket.destroy()
  assert.deepEqual(await poll(), {kind: 'unchanged', revision})
  assert.deepEqual(capture(), before)
  console.log('PASS Polaris viewer, offline parity, parallel tabs, policy, timeout, reconnect, read-only')
} finally {
  await stop()
  rmSync(root, {recursive: true, force: true})
}
