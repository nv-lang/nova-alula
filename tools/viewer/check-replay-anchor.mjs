// Linux, Node 22+. Run from the repository root:
//   node tools/viewer/check-replay-anchor.mjs ABS_CLI ABS_VIEWER
// A real Deadline prepare and resume in a private copy, then the rehearsal server on it.
// No network except the server on IPv4 loopback. The run directory is only read.
import assert from 'node:assert/strict'
import {spawn,execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {createHash} from 'node:crypto'
import {cpSync,mkdirSync,mkdtempSync,readdirSync,readFileSync,rmSync,writeFileSync,appendFileSync} from 'node:fs'
import {createInterface} from 'node:readline'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const [cli,viewer] = process.argv.slice(2).map(p => resolve(p))
const fixture = resolve('probes/deadline')
const root = mkdtempSync(join(tmpdir(),'ra-check-'))
const run = join(root,'.alula','live195')
const cliRun = args => execFileSync(cli,args,{cwd:root,timeout:90000,encoding:'utf8'})
const digest = data => createHash('sha256').update(data).digest('hex')
const tree=dir=>readdirSync(dir).sort().map(name=>[name,digest(readFileSync(join(dir,name)))])
// The server and its inspect steps write only here. Nobody else's temporary directory is read.
const privateTmp = join(root,'tmp')
mkdirSync(privateTmp)
const temps = () => readdirSync(privateTmp).length
let server, reason = ''
// Resolves to the URL, or to null with the exit code and output when the viewer refuses the copy.
async function start(source) {
  reason = ''
  assert.equal(temps(),0,'a temporary copy stayed before the start')
  server = spawn(process.execPath,['tools/viewer/rehearse.mjs',cli,viewer,'--from',source],
    {env:{...process.env,TMPDIR:privateTmp},stdio:['ignore','pipe','pipe']})
  let err = ''
  server.stderr.on('data',d => { err += d })
  const line = once(createInterface({input:server.stdout}),'line',{signal:AbortSignal.timeout(60000)}).then(([url]) => url)
  const exit = once(server,'exit').then(([code]) => {
    reason = 'exit '+code+': '+err.trim()
    return null
  })
  const url = await Promise.race([line,exit])
  if (url === null) { server = null; return null }
  assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/)
  return url
}
// Only this script's own child is ever stopped.
async function stop() {
  if (server && server.exitCode === null && !server.signalCode) {
    const done = once(server,'exit')
    server.kill()
    await done
  }
  server = null
}
async function client(url) {
  const html = await (await fetch(url)).text()
  const [,key,points] = html.match(/id="simulation-cases"[^>]*data-key="([a-f0-9]{64})">([^<]*)</)
  const headers = {origin:new URL(url).origin,'x-rehearsal':key,'content-type':'application/json'}
  const post = body => fetch(url+'inspect',{method:'POST',headers,body})
  return {html,points:JSON.parse(points),key,post}
}
const answer = {title:'A',index:5,events:[{kind:'answered',name:'answer',request:'timer-1',input:'elapsed'}]}
const done = {title:'A',steps:[{from:'Wait',to:'Done',transition:'go',rows:['Wait#1','end:Done#1'],orders:['finish','save']}]}
let pass = false
try {
  for (const name of ['executor.toml','input.json']) cpSync(join(fixture,name),join(root,name))
  cliRun(['prepare',join(fixture,'deadline.alula.md'),'--id','live195','--registry',join(fixture,'registry.md'),
    '--config','executor.toml','--input','input.json'])
  assert.match(cliRun(['resume','live195']),/finished Done/)
  const source = tree(run)
  const rows = readFileSync(join(run,'inst.events'),'utf8').trimEnd().split('\n').map(line => JSON.parse(line))
  assert.equal(rows[5].event.code,'snapshot_ordered')
  assert.equal(rows[5].state,'Wait')
  assert.equal(rows[5].event.params.step,'3')
  assert.equal(rows.at(-1).event.code,'snapshot_ordered')
  const snapshot = JSON.parse(JSON.parse(readFileSync(join(run,'inst.snapshot'),'utf8')).data)
  assert.equal(snapshot.state.state,'Done')
  assert.equal(snapshot.state.data.fields.output,'elapsed')
  const pin = rows.find(row => row.event.code === 'instance_pinned').event.params
  assert.deepEqual({contract:pin.contract,artifact:pin.artifact},{contract:snapshot.pins.contract_id,artifact:snapshot.pins.artifact_id})
  // Hidden values that must never leave the server. The trace id and the contract and
  // artifact hashes are public journal facts and are not listed.
  const secrets = ['"event_counter"','"$record"',JSON.stringify(snapshot.state),JSON.stringify(snapshot.pins),
    '"open_requests"','"counters"','"final_text"']
  const branchTemp = temps()
  const url = await start(run)
  assert.ok(url,'intact run refused: '+reason)
  const c = await client(url)
  assert.deepEqual(c.points,[5])
  const editor = await (await fetch(url+'rehearsal-editor.mjs')).text()
  for (const text of [c.html,c.key,editor]) for (const s of secrets) assert.ok(!text.includes(s),'page leaks '+s)

  // The anchor replays the open Wait and the answer completes the run.
  const first = await c.post(JSON.stringify(answer))
  assert.equal(first.status,200)
  const body = await first.text()
  assert.deepEqual(JSON.parse(body),done)
  for (const s of secrets) assert.ok(!body.includes(s),'answer leaks '+s)
  assert.match(body,/Wait#1/)
  // A repeat gives the same calculation.
  const again = await c.post(JSON.stringify(answer))
  assert.equal(again.status,200)
  assert.equal(await again.text(),body)
  const other = await c.post(JSON.stringify({...answer,events:[{...answer.events[0],input:'later'}]}))
  assert.equal(other.status,200)
  assert.deepEqual(JSON.parse(await other.text()),done)
  // The journal replay after the point is public: the same steps without any snapshot.
  const journal = await c.post(JSON.stringify({index:5,reference:true}))
  assert.equal(journal.status,200)
  const recorded = await journal.text()
  assert.deepEqual(JSON.parse(recorded),{steps:done.steps})
  for (const s of secrets) assert.ok(!recorded.includes(s),'journal leaks '+s)
  const refused = async (value,step) => {
    const r = await c.post(typeof value === 'string' ? value : JSON.stringify(value))
    assert.equal(r.status,422)
    assert.deepEqual(await r.json(),{step})
  }
  // Wrong public positions: not a snapshot, the finished one, text and a non-number.
  for (const index of [0,4,6,10,rows.length,5.5]) await refused({...answer,index},null)
  for (const index of ['5',null]) await refused({...answer,index},null)
  // A continuation starts from the hidden snapshot: no own input, at least one event.
  await refused({...answer,input:{interval:1}},null)
  await refused({title:'A',index:5,events:[]},null)
  await refused({...answer,title:' '},null)
  await refused({...answer,extra:1},null)
  await refused({index:5,reference:true,title:'A'},null)
  await refused({index:5,reference:false},null)
  await refused({index:4,reference:true},null)
  // The event cannot bring its own coordinates or identity. The start is already
  // in the history, so the first event of a continuation is step 1.
  for (const key of ['step','trace','id']) await refused({...answer,events:[{...answer.events[0],[key]:'1'}]},1)
  await refused({...answer,events:[{...answer.events[0],at:-1}]},1)
  await refused({...answer,events:[{...answer.events[0],kind:'start'}]},1)
  await refused({...answer,events:[answer.events[0],{...answer.events[0],id:'sim-0'}]},2)
  await refused('{"title":"A","index":5,"events":[',null)
  await stop()
  assert.deepEqual(tree(run),source,'the run directory changed')
  assert.equal(temps(),branchTemp,'a temporary copy stayed')

  // A changed copy cannot serve its anchors. Each case starts from the intact run.
  const copyOf = name => {
    const dir = join(root,name)
    cpSync(run,dir,{recursive:true})
    return dir
  }
  const read = (dir,name) => readFileSync(join(dir,name),'utf8')
  const write = (dir,name,data) => writeFileSync(join(dir,name),data)
  const cases = [
    ['hidden snapshot',dir => {
      const frame = JSON.parse(read(dir,'inst.snapshot'))
      const saved = JSON.parse(frame.data)
      saved.state.data.fields.output = 'tampered'
      frame.data = JSON.stringify(saved)
      write(dir,'inst.snapshot',JSON.stringify(frame))
    }],
    ['unfinished line',dir => appendFileSync(join(dir,'inst.events'),'{"partial":')],
    ['wrong revision',dir => write(dir,'machine.alula.json',read(dir,'machine.alula.json').replace('"revision":1','"revision":2'))],
    ['wrong tree',dir => write(dir,'machine.alula.json',read(dir,'machine.alula.json').replace('"machine":"Deadline"','"machine":"Other"'))],
    ['wrong step',dir => {
      const lines = read(dir,'inst.events').trimEnd().split('\n').map(line => JSON.parse(line))
      lines[5].event.params.step = '2'
      write(dir,'inst.events',lines.map(line => JSON.stringify(line)).join('\n')+'\n')
    }],
    ['wrong trace',dir => {
      const lines = read(dir,'inst.events').trimEnd().split('\n').map(line => JSON.parse(line))
      lines[3].trace = 'other'
      write(dir,'inst.events',lines.map(line => JSON.stringify(line)).join('\n')+'\n')
    }],
    ['wrong journal',dir => {
      const lines = read(dir,'inst.events').trimEnd().split('\n').map(line => JSON.parse(line))
      lines.splice(7,1)
      write(dir,'inst.events',lines.map(line => JSON.stringify(line)).join('\n')+'\n')
    }],
    ['changed journal pin',dir => {
      const lines = read(dir,'inst.events').trimEnd().split('\n').map(line => JSON.parse(line))
      lines[1].event.params.artifact = '0'.repeat(64)
      write(dir,'inst.events',lines.map(line => JSON.stringify(line)).join('\n')+'\n')
    }],
    ['changed snapshot pin',dir => {
      const frame = JSON.parse(read(dir,'inst.snapshot'))
      const saved = JSON.parse(frame.data)
      saved.pins.artifact_id = '0'.repeat(64)
      frame.data = JSON.stringify(saved)
      write(dir,'inst.snapshot',JSON.stringify(frame))
    }],
    ['changed accepted state',dir => {
      const lines = read(dir,'inst.events').trimEnd().split('\n').map(line => JSON.parse(line))
      lines[3].state='Other'
      write(dir,'inst.events',lines.map(line => JSON.stringify(line)).join('\n')+'\n')
    }],
    ['changed artifact',dir => write(dir,'artifact','other')]
  ]
  const native=new Map([
    ['wrong revision','artifact mismatch'],['wrong tree','artifact mismatch'],['wrong trace','trace mismatch'],
    ['changed journal pin','event mismatch'],['changed snapshot pin','snapshot mismatch'],['changed artifact','artifact mismatch']
  ])
  const ways = []
  for (const [i,[label,mutate]] of cases.entries()) {
    // The instance keeps its id: the artifact is bound to the directory name.
    const dir = copyOf('case-'+i+'/live195')
    assert.equal(dir,join(root,'case-'+i,'live195'))
    mutate(dir)
    const before = tree(dir)
    const t = temps()
    const u = await start(dir)
    if (native.has(label)) {
      assert.equal(u,null,label)
      assert.equal(reason,'exit 1: rehearse: '+native.get(label),label)
      ways.push(label+' → '+reason)
    } else {
      assert.ok(u,label+' unexpectedly failed before replay')
      // The copy passed the native viewer: the anchor replay must still refuse it.
      const k = await client(u)
      assert.deepEqual(k.points,null,label+' exposes positions')
      const r = await k.post(JSON.stringify(answer))
      assert.equal(r.status,422,label)
      assert.deepEqual(await r.json(),{step:null},label)
      const module = await (await fetch(u+'rehearsal-editor.mjs')).text()
      for (const s of secrets) for (const t of [k.html,module]) assert.ok(!t.includes(s),label+' leaks '+s)
      ways.push(label+' → 422 without positions')
      await stop()
    }
    assert.deepEqual(tree(dir),before,label+' changed the copy')
    assert.equal(temps(),t,label+' left a temporary copy')
  }
  for (const way of ways) console.log('  '+way)
  // The intact run still serves after every refusal.
  const final = await client(await start(run))
  assert.ok(final,'intact run refused: '+reason)
  assert.deepEqual(final.points,[5])
  assert.equal(await (await final.post(JSON.stringify(answer))).text(),body)
  await stop()
  assert.deepEqual(tree(run),source)
  pass = true
  assert.equal(temps(),0)
  console.log('PASS',root,'Wait#1 Done, repeat, journal replay, index, input, step/trace/id,',cases.length,'changed copies')
} finally {
  await stop()
  if (pass) rmSync(root,{recursive:true,force:true})
  else console.error('FAIL, kept',root)
}
