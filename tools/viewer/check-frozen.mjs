// Linux. Exercise a static synthetic log on a real local-v1 instance without retaining prior responses.
import {renameSync,truncateSync,writeFileSync} from 'node:fs'
import assert from 'node:assert/strict'
import {spawn,execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {mkdtempSync,readFileSync,rmSync,copyFileSync,appendFileSync,statSync,statfsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const [cli,viewer]=process.argv.slice(2,4).map(p=>resolve(p))
const port=process.argv[4]||'41692'
const count=Number(process.argv[5]||1000000)
assert.ok(cli && viewer && Number.isSafeInteger(count) && count>=1025 && count<=1000000)
const disk=statfsSync(tmpdir())
assert.ok(disk.bavail*disk.bsize>count*256+512*1024*1024,'insufficient scratch space')
const root=mkdtempSync(join(tmpdir(),'pages195-'))
const dir=join(root,'.alula','pages195')
const log=join(dir,'inst.events')
const fixture=resolve('probes/deadline')
let server,closed
try {
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','pages195',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],{cwd:root,timeout:60000})

  const initialText=readFileSync(log,'utf8')
  const initial=initialText.trimEnd().split('\n').map(s=>JSON.parse(s))
  assert.equal(initial.length,2)
  const {trace,step,state,at}=initial[1]
  function line(i){
    return JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',event:{code:'progress',params:i===2?{note:'PRIVATE_PAYLOAD'}:{}}})+'\n'
  }
  let warnings=0
  server=spawn(viewer,[dir,'--snapshot',port],{cwd:root,stdio:['ignore','pipe','pipe']})
  closed=once(server,'close')
  createInterface({input:server.stderr}).on('line',s=>{
    if(/^GC Warning:/i.test(s))warnings++
    process.stderr.write(s+'\n')
  })
  const url='http://127.0.0.1:'+port
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),url+'/frozen')
  const request = (path, token) => fetch(url + path, {
    headers: {'X-Viewer-Timing':'1', ...(token ? {'X-Viewer-Page': token} : {})},
    signal: AbortSignal.timeout(25000)
  })
  let firstTiming
  async function get(token) {
    const response = await request('/snapshot', token)
    assert.equal(response.status, 200)
    firstTiming ??= response.headers.get('server-timing')
    const raw = await response.text()
    assert.ok(!raw.includes('PRIVATE_PAYLOAD'))
    const packet = JSON.parse(raw)
    if (packet !== null) {
      assert.equal(packet.snapshot, true)
      assert.equal(packet.source_current, null)
      assert.equal(packet.verified_bytes, length)
      assert.match(packet.generation, /^[a-f0-9]{64}$/)
    }
    return packet
  }
  for (const path of ['/', '/page', '/paged', '/events', '/model', '/snapshot?x=1']) {
    assert.equal((await request(path)).status, 403, path)
  }
  assert.equal((await request('/snapshot','bad')).status, 403)
  const shell = await request('/frozen')
  assert.equal(shell.status, 200)
  assert.ok((await shell.text()).includes('const initial=null'))
  const startLength = statSync(log).size
  truncateSync(log, 160*1024*1024 + 1)
  assert.equal((await request('/snapshot')).status, 413)
  truncateSync(log, startLength)
  for (let i=2; i<count; i+=1000) {
    appendFileSync(log, Array.from({length:Math.min(count-i,1000)}, (_,j)=>line(i+j)).join(''))
  }
  const length = statSync(log).size
  appendFileSync(log, Buffer.from([123,34,208]))
  const bytes = () => Number(readFileSync('/proc/'+server.pid+'/io','utf8').match(/^rchar: +([0-9]+)/m)[1])
  const before = bytes()
  const began = performance.now()
  const first = await get()
  const firstMs = Math.round(performance.now()-began)
  const afterFirst = bytes()
  assert.match(firstTiming, /read;dur=[0-9]+/ )
  assert.equal(first.count, 1024)
  assert.equal(first.complete, false)
  const original = first.generation
  // The writer's path can disappear or be reused. No later event may leak in.
  renameSync(log, log+'.old')
  let page = first
  let seen = 0
  while (true) {
    assert.equal(page.generation, original)
    assert.equal(page.start, seen)
    assert.ok(page.count>seen && page.count<=count)
    for (const item of page.model.history.events) {
      assert.equal(item.record.at, seen<2 ? initial[seen].at : at+seen)
      assert.equal(item.code, seen<2 ? initial[seen].event.code : 'progress')
      seen++
    }
    assert.equal(page.count, seen)
    if (page.complete) break
    assert.deepEqual(page.model.history.taken, [])
    assert.deepEqual(page.model.history.journal, [])
    assert.match(page.next,/^[a-f0-9]{64}$/)
    page = await get(page.next)
  }
  assert.equal(seen, count)
  assert.equal(page.next, '')
  const fullMs = Math.round(performance.now()-began)
  const after = bytes()
  const peakKiB = Number(readFileSync('/proc/'+server.pid+'/status','utf8').match(/VmHWM:\s+(\d+)/)[1])
  console.log({count,length,firstTiming,firstMs,fullMs,rchar:after-before,afterFirst:after-afterFirst,peakKiB,warnings})
  appendFileSync(log,'PRIVATE_PAYLOAD\n')
  assert.deepEqual(await get(), first)
  assert.equal((await get(original)).kind, 'unchanged')
  assert.equal((await get(first.next)).start, first.count)
  const file = join(dir,'inst.snapshot')
  const metadata = readFileSync(file)
  appendFileSync(file,' ')
  for(const cursor of [undefined,first.next,original]) assert.equal(await get(cursor),null)
  writeFileSync(file,metadata)
  assert.deepEqual(await get(),first)
  assert.equal((await get(original)).kind,'unchanged')
  console.log('PASS frozen copy, source replacement, binding loss, replay, cap, read-only routes')
} finally {
  if(server?.pid && server.exitCode===null){
    server.kill('SIGKILL')
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
