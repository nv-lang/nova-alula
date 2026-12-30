// Memory benchmark: a synthetic 100000-event history on a real CLI, then a fresh live server
// answering four concurrent resets. Read-only after the fixture: file digests must not change.
// Run from the repository root: node tools/viewer/check-memory.mjs CLI VIEWER [PORT]
// Prints Linux VmHWM (peak RSS) and VmRSS in bytes, latency in ms, and GC warning counts.
import assert from 'node:assert/strict'
import {spawn,execFileSync} from 'node:child_process'
import {mkdtempSync,readFileSync,readdirSync,rmSync,appendFileSync,copyFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {once} from 'node:events'

const [cli,viewer]=process.argv.slice(2,4).map(p=>resolve(p))
assert.ok(cli&&viewer,'usage: node tools/viewer/check-memory.mjs CLI VIEWER [PORT]')
assert.equal(process.platform,'linux','VmHWM needs /proc')
const port=process.argv[4]||'39986',url='http://127.0.0.1:'+port
const root=mkdtempSync(join(tmpdir(),'mem195-')),dir=join(root,'.alula','mem195'),log=join(dir,'inst.events')
const fixture=resolve('probes/deadline')

// Linux VmHWM (peak RSS) and current VmRSS of a live process, in bytes.
function memory(pid){
  const text=readFileSync('/proc/'+pid+'/status','utf8')
  const get=k=>Number(text.match(new RegExp('^'+k+':\\s+(\\d+)','m'))[1])*1024
  return {hwm:get('VmHWM'),rss:get('VmRSS')}
}
// Path to sha256 of every file under the instance directory.
function digests(){
  const out={}
  for(const name of readdirSync(dir).sort()){
    const file=join(dir,name)
    try{out[name]=createHash('sha256').update(readFileSync(file)).digest('hex')}catch{out[name]='directory'}
  }
  return out
}
function row(phase,key,value,ms){
  console.log(phase.padEnd(8),key.padEnd(30),String(value).padEnd(12),ms===undefined?'':Math.round(ms)+' ms')
}

let server
try{
  // Same fixture as check-long: real CLI prepare, then a journal of exactly 100000 lines.
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','mem195',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],{cwd:root,timeout:60000})
  const initial=readFileSync(log,'utf8').trimEnd().split('\n').map(s=>JSON.parse(s))
  assert.equal(initial.length,2)
  const {trace,step,state,at}=initial[1]
  const line=i=>JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',event:{code:'progress',params:{}}})+'\n'
  for(let i=2;i<100000;i+=1000){
    appendFileSync(log,Array.from({length:Math.min(1000,100000-i)},(_,k)=>line(i+k)).join(''))
  }
  const expected=readFileSync(log,'utf8')
  assert.equal(expected.trimEnd().split('\n').length,100000)
  const before=digests()

  // Fresh server process; its stderr carries runtime GC warnings.
  server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','pipe','pipe']})
  const warnings=[]
  server.stderr.setEncoding('utf8').on('data',text=>{
    for(const l of text.split('\n'))if(/GC Warning/i.test(l))warnings.push(l.trim())
  })
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(5000)})
  assert.equal(ready.toString().trim(),url+'/')
  const sample=label=>{const m=memory(server.pid);row('server',label+' VmHWM',m.hwm);row('server',label+' VmRSS',m.rss)}
  sample('start')
  row('start','GC warnings so far',warnings.length)

  // Four concurrent cold resets, then each tab's unchanged check against its own revision.
  const reset=async(_,index)=>{
    const t=performance.now()
    const revision = String(process.env.DIVERSE === '1' ? index : 0).repeat(64)
    const r=await fetch(url+'/model',{headers:{'X-Viewer-Revision':revision},signal:AbortSignal.timeout(60000)})
    assert.ok(r.ok,'reset '+r.status)
    const body=await r.text(),packet=JSON.parse(body)
    return {packet,bytes:Buffer.byteLength(body),ms:performance.now()-t}
  }
  const t=performance.now()
  const four=await Promise.all(Array.from({length:4},reset))
  row('reset x4','wall time',four.length+' resets',performance.now()-t)
  four.forEach((r,i)=>{
    assert.equal(r.packet.kind,'reset')
    assert.equal(r.packet.base,'')
    assert.equal(r.packet.model.history.events.length,100000)
    assert.match(r.packet.revision,/^[a-f0-9]{64}$/)
    row('reset x4','response '+(i+1)+' bytes / ms',r.bytes,r.ms)
  })
  // Exact same reset responses.
  for(const r of four.slice(1)){
    assert.deepEqual(r.packet,four[0].packet)
    assert.equal(r.bytes,four[0].bytes)
  }
  assert.ok(four[0].bytes<16000000,'reset '+four[0].bytes)
  sample('after resets')

  const unchanged=async revision=>{
    const t=performance.now()
    const r=await fetch(url+'/model',{headers:{'X-Viewer-Revision':revision},signal:AbortSignal.timeout(30000)})
    assert.ok(r.ok)
    const body=await r.text(),packet=JSON.parse(body)
    return {packet,bytes:Buffer.byteLength(body),ms:performance.now()-t}
  }
  const steady=await Promise.all(four.map(r=>unchanged(r.packet.revision)))
  for(const [i,s] of steady.entries()){
    assert.equal(s.packet.kind,'unchanged')
    assert.equal(s.packet.revision,four[i].packet.revision)
    assert.ok(s.bytes<256,'unchanged '+s.bytes)
    row('unchanged','response '+(i+1)+' bytes / ms',s.bytes,s.ms)
  }
  sample('after unchanged')
  row('final','GC warnings total',warnings.length)
  warnings.slice(0,5).forEach(w=>console.log('         '+w))
  // No writes: every file under the instance directory keeps its digest.
  assert.deepEqual(digests(),before,'instance files changed')
  console.log('PASS')
}finally{
  if(server?.pid&&server.exitCode===null&&server.signalCode===null){
    const closed=once(server,'close')
    server.kill()
    await Promise.race([closed,new Promise(r=>setTimeout(r,5000))])
  }
}
rmSync(root,{recursive:true,force:true})
