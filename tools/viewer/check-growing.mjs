// Linux. Exercise a growing real local-v1 instance without retaining prior responses.
import {createViewerState} from './src/state.js'
import {openSync,closeSync,writeSync,writeFileSync} from 'node:fs'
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
const root=mkdtempSync(join(tmpdir(),'grow195-'))
const dir=join(root,'.alula','grow195')
const log=join(dir,'inst.events')
const fixture=resolve('probes/deadline')
let server,closed
try {
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','grow195',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],{cwd:root,timeout:60000})
  const tab=createViewerState({live:true})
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
  let revision='0'.repeat(64),seen=0
  async function check(kind,total){
    const t=performance.now()
    const response=await fetch(url+'/model',{headers:{'X-Viewer-Revision':revision},signal:AbortSignal.timeout(45000)})
    const body=await response.text()
    const elapsed=Math.round(performance.now()-t)
    const proc=readFileSync('/proc/'+server.pid+'/status','utf8')
    const kb=name=>Number(proc.match(new RegExp(name+':\\s+(\\d+)'))[1])
    console.log(JSON.stringify({kind,total,status:response.status,bytes:Buffer.byteLength(body),ms:elapsed,
      rssKiB:kb('VmRSS'),peakKiB:kb('VmHWM'),warnings}))
    assert.equal(response.status,200)
    const packet=JSON.parse(body)
    if(kind==='unbound'){
      assert.equal(packet,null)
      tab.receive({kind:'full',model:null,revision:''})
      return
    }
    assert.equal(packet?.kind,kind)
    assert.equal(tab.receive(packet),kind==='reset'?'opened':kind==='append'?'appended':'unchanged')
    assert.equal(tab.snapshot().events.length,total)
    if(kind==='unchanged'){
      assert.equal(packet.revision,revision)
      assert.ok(body.length<256)
      return
    }
    assert.equal(packet.base,seen?revision:'')
    assert.match(packet.revision,/^[0-9a-f]{64}$/)
    assert.notEqual(packet.revision,revision)
    assert.equal(packet.count,total)
    const events=packet.model.history.events
    assert.equal(events.length,total-seen)
    for(const e of events){
      if(seen>=2){
        assert.equal(e.record.at,at+seen)
        assert.equal(e.record.state,state)
        assert.equal(e.code,'progress')
      }
      seen++
    }
    revision=packet.revision
  }
  await check('reset',2)
  while(seen<count){
    const target=Math.min(count,seen===2?100000:seen+100000)
    for(let i=seen;i<target;i+=1000){
      appendFileSync(log,Array.from({length:Math.min(1000,target-i)},(_,k)=>line(i+k)).join(''))
    }
    await check('append',target)
  }
  appendFileSync(log,line(count).slice(0,-1))
  await check('unchanged',count)
  appendFileSync(log,'\n')
  await check('append',count+1)
  await check('unchanged',count+1)
  const journalSize=statSync(log).size
  console.log('PASS growing history',seen,'journal bytes',journalSize,'GC warnings',warnings)
  // Rewrite an early trace byte in place. A length-only cache would return unchanged.
  const prior=tab.run
  const stale={kind:'unchanged',revision}
  const pos=Buffer.byteLength(initialText)+Buffer.byteLength(line(2).split(trace)[0])
  const fd=openSync(log,'r+')
  try {
    assert.equal(writeSync(fd,Buffer.from(trace[0]==='x'?'y':'x'),0,1,pos),1)
  } finally { closeSync(fd) }
  assert.equal(statSync(log).size,journalSize)
  await check('unbound',0)
  assert.equal(tab.snapshot().model,null)
  assert.equal(tab.snapshot().events.length,0)
  // A fresh tab after truncation receives a reset even with the old revision.
  writeFileSync(log,initialText)
  seen=0
  await check('reset',2)
  tab.seek(0)
  tab.follow(false)
  tab.select({kind:'node',id:state})
  const oldRun=tab.run
  const before=tab.snapshot().model.history.trace
  const snap=join(dir,'inst.snapshot')
  const frame=JSON.parse(readFileSync(snap))
  const data=JSON.parse(frame.data)
  assert.equal(data.trace,trace)
  data.trace='replacement-run'
  frame.data=JSON.stringify(data)
  writeFileSync(snap,JSON.stringify(frame))
  writeFileSync(log,initial.map(e=>JSON.stringify({...e,trace:data.trace})+'\n').join(''))
  seen=0
  await check('reset',2)
  const after=tab.snapshot()
  assert.notEqual(after.run,oldRun)
  assert.notEqual(after.model.history.trace,before)
  assert.equal(after.follow,true)
  assert.equal(after.cursor,1)
  assert.equal(after.selection,null)
  assert.equal(tab.receive(stale,prior),'stale')
  assert.equal(tab.revision,revision)
  console.log('PASS prefix rewrite, clear, reset, new trace and stale generation')
} finally {
  if(server?.pid && server.exitCode===null){
    server.kill('SIGKILL')
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
