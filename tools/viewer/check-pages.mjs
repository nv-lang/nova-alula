// Linux. Exercise a static synthetic log on a real local-v1 instance without retaining prior responses.
import {createHash} from 'node:crypto'
import {openSync,closeSync,writeSync} from 'node:fs'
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
assert.ok(cli && viewer && Number.isSafeInteger(count) && count>=10 && count<=1000000)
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
    return JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',event:{code:'progress',params:{}}})+'\n'
  }
  let warnings=0
  server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','pipe','pipe']})
  closed=once(server,'close')
  createInterface({input:server.stderr}).on('line',s=>{
    if(/^GC Warning:/i.test(s))warnings++
    process.stderr.write(s+'\n')
  })
  const url='http://127.0.0.1:'+port
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),url+'/')
  async function get(cursor,timed=true){
    const t=performance.now()
    const response=await fetch(url+'/page',{headers:{...(cursor?{'X-Viewer-Page':cursor}:{}),...(timed?{'X-Viewer-Timing':'1'}:{})},signal:AbortSignal.timeout(60000)})
    const body=await response.text()
    assert.equal(response.status,200)
    const proc=readFileSync('/proc/'+server.pid+'/status','utf8')
    const kb=name=>Number(proc.match(new RegExp(name+':\\s+(\\d+)'))[1])
    const value=JSON.parse(body)
    const phases=response.headers.get("server-timing")
    if(timed && value?.kind==="page"){
      assert.match(phases,/^queue;dur=[0-9]+, read;dur=[0-9]+, project;dur=[0-9]+, encode;dur=[0-9]+, verify;dur=[0-9]+$/)
    }else assert.equal(phases,null)
    const request={phases,ms:Math.round(performance.now()-t),bytes:Buffer.byteLength(body),
      rssKiB:kb('VmRSS'),peakKiB:kb('VmHWM'),warnings,start:value?.start,count:value?.count,kind:value?.kind}
    console.log(JSON.stringify(request))
    return value
  }
  for(let i=2;i<count;i+=1000){
    appendFileSync(log,Array.from({length:Math.min(1000,count-i)},(_,k)=>line(i+k)).join(''))
  }
  const began=performance.now()
  const hex=/^[a-f0-9]{64}$/
  let generation,seen=0,cursor='',firstNext
  const sha=s=>createHash('sha256').update(s).digest('hex')
  const issued=new Set()
  do {
    const packet=await get(cursor)
    assert.equal(packet?.kind,'page')
    assert.match(packet.generation,hex)
    generation??=packet.generation
    assert.equal(packet.generation,generation)
    assert.equal(packet.start,seen)
    assert.ok(packet.count>seen && packet.count<=count && packet.count-seen<=(seen ? 50000 : 1024))
    const history=packet.model.history
    assert.equal(history.trace,sha(trace))
    assert.equal(history.events.length,packet.count-seen)
    assert.equal(packet.complete,packet.count===count)
    if(!packet.complete){
      assert.deepEqual(history.journal,[])
      assert.deepEqual(history.taken,[])
      assert.match(packet.next,hex)
      assert.notEqual(packet.next,generation)
      assert.ok(!issued.has(packet.next))
      issued.add(packet.next)
    }else assert.equal(packet.next,'')
    for(const e of history.events){
      assert.equal(e.record.at,seen<2?initial[seen].at:at+seen)
      assert.equal(e.record.state,seen<2?initial[seen].state:state)
      assert.equal(e.code,seen<2?initial[seen].event.code:'progress')
      seen++
    }
    cursor=packet.next
    firstNext??=cursor
  }while(cursor)
  assert.equal(seen,count)
  console.log('PASS page sequence',seen,'ms',Math.round(performance.now()-began))
  assert.deepEqual(await get(generation),{kind:'unchanged',generation})
  const first=await get('',false)
  assert.equal(first.next,firstNext)
  assert.equal(first.generation,generation)
  if(firstNext){
    const repeat=await get(firstNext)
    assert.equal(repeat.start,first.count)
    assert.equal(repeat.generation,generation)
  }
  const size=statSync(log).size
  const pos=Buffer.byteLength(initialText)+Buffer.byteLength(line(2).split(trace)[0])
  const fd=openSync(log,'r+')
  try {
    assert.equal(writeSync(fd,Buffer.from(trace[0]==='x'?'y':'x'),0,1,pos),1)
  } finally { closeSync(fd) }
  assert.equal(statSync(log).size,size)
  if(firstNext)assert.equal(await get(firstNext),null)
  assert.equal(await get(generation),null)
  assert.equal(await get(''),null)
  console.log('PASS replay, rewrite and stale generation, GC warnings',warnings)
} finally {
  if(server?.pid && server.exitCode===null){
    server.kill('SIGKILL')
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
