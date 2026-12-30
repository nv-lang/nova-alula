// Linux. Exercise a static synthetic log on a real local-v1 instance without retaining prior responses.
import {createHash} from 'node:crypto'
import {truncateSync,renameSync,utimesSync,openSync,closeSync,writeSync} from 'node:fs'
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
  const fixed=1700000000
  utimesSync(log,fixed,fixed)
  const readBytes=()=>Number(readFileSync('/proc/'+server.pid+'/io','utf8').match(/^rchar: +([0-9]+)/m)[1])
  const before=readBytes()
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
  console.log('PASS page sequence',seen,'ms',Math.round(performance.now()-began),'rchar',readBytes()-before)
  assert.deepEqual(await get(generation),{kind:'unchanged',generation})
  const first=await get('',false)
  assert.equal(first.next,firstNext)
  assert.equal(first.generation,generation)
  if(firstNext){
    const repeat=await get(firstNext)
    assert.equal(repeat.start,first.count)
    assert.equal(repeat.generation,generation)
  }
  // A missed observation must invalidate the byte witness. A later
  // request must still check a previously read byte, even with fixed metadata.
  const original=statSync(log,{bigint:true})
  const probe=firstNext || generation
  const offset=Buffer.byteLength(initialText)+Buffer.byteLength(line(2).split('"at":')[0]+'"at":')
  const digit=String(at+2)[0]
  const change=value=>{
    const f=openSync(log,'r+')
    try { assert.equal(writeSync(f,Buffer.from(value),0,1,offset),1) }
    finally { closeSync(f) }
    utimesSync(log,fixed,fixed)
    const current=statSync(log,{bigint:true})
    for(const key of ['ino','mtimeNs','size'])assert.equal(current[key],original[key])
  }
  for(const gap of [false,true]){
    if(gap){
      renameSync(log,log+'.held')
      try { assert.equal(await get(probe),null) }
      finally { renameSync(log+'.held',log) }
    }
    change(digit==='1'?'2':'1')
    assert.equal(await get(probe),null)
    change(digit)
    const startRead=readBytes()
    const restored=await get(probe)
    assert.ok(readBytes()-startRead>=Number(original.size),'incomplete revalidation')
    assert.equal(restored.generation,generation)
    assert.equal(restored.kind,firstNext?'page':'unchanged')
  }
  console.log('PASS equal inode, mtime and length, including lost observation')
  const size=statSync(log).size
  appendFileSync(log,'{')
  assert.equal(await get(probe),null)
  if(count===1024){
    const torn=await get('')
    assert.equal(torn.complete,true)
    assert.equal(torn.next,'')
    assert.equal(torn.count,1024)
    assert.notEqual(torn.generation,generation)
  }
  truncateSync(log,size)
  if(count===1024)assert.equal((await get('')).generation,generation)
  assert.equal((await get(generation)).kind,'unchanged')
  const pos=Buffer.byteLength(initialText)+Buffer.byteLength(line(2).split(trace)[0])
  const fd=openSync(log,'r+')
  try {
    assert.equal(writeSync(fd,Buffer.from(trace[0]==='x'?'y':'x'),0,1,pos),1)
  } finally { closeSync(fd) }
  assert.equal(statSync(log).size,size)
  if(firstNext)assert.equal(await get(firstNext),null)
  assert.equal(await get(generation),null)
  assert.equal(await get(''),null)
  const restoredFd=openSync(log,'r+')
  try { assert.equal(writeSync(restoredFd,Buffer.from(trace[0]),0,1,pos),1) }
  finally { closeSync(restoredFd) }
  let prior=generation
  for(const [label,value] of [['B',digit==='1'?'2':'1'],['A',digit]]){
    change(value)
    const begin=performance.now()
    const startBytes=readBytes()
    const replacement=await get('')
    console.log('first replacement',label,'ms',Math.round(performance.now()-begin),'rchar',readBytes()-startBytes)
    assert.notEqual(replacement.generation,prior)
    if(label==='A')assert.equal(replacement.generation,generation)
    const expected=Number(value+String(at+2).slice(1))
    assert.equal(replacement.model.history.events[2].record.at,expected)
    assert.equal(await get(prior),null)
    let current=replacement
    while(current.next){
      const following=await get(current.next)
      assert.equal(following.start,current.count)
      assert.ok(following.count>following.start)
      assert.equal(following.generation,replacement.generation)
      current=following
    }
    assert.equal(current.count,count)
    assert.equal(current.complete,true)
    console.log('complete replacement',label,'ms',Math.round(performance.now()-begin),'rchar',readBytes()-startBytes)
    prior=replacement.generation
    for(let i=0;i<2;i++){
      assert.deepEqual(await get(prior),{kind:'unchanged',generation:prior})
    }
    console.log('PASS replacement',label,'ms',Math.round(performance.now()-begin),'rchar',readBytes()-startBytes)
  }
  console.log('PASS valid replacement, replay, rewrite and stale generation, GC warnings',warnings)
} finally {
  if(server?.pid && server.exitCode===null){
    server.kill('SIGKILL')
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
