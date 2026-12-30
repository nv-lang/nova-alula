// Measure a synthetic long history on a real, isolated Deadline instance.
// Run from the repository root with absolute or relative CLI and viewer paths.
import assert from 'node:assert/strict'
import {execFileSync,spawn} from 'node:child_process'
import {mkdtempSync,readFileSync,writeFileSync,rmSync,appendFileSync,statSync,copyFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {openBrowser} from './browser.mjs'
import {setTimeout as wait} from 'node:timers/promises'
import {once} from 'node:events'

const [cli,viewer]=process.argv.slice(2,4).map(p=>resolve(p))
assert.ok(cli && viewer,'usage: node tools/viewer/check-long.mjs CLI VIEWER [PORT]')
const root=mkdtempSync(join(tmpdir(),'long195-'))
const dir=join(root,'.alula','long195'),log=join(dir,'inst.events')
const fixture=resolve('probes/deadline')
const port=process.argv[4]||'39985'
const url='http://127.0.0.1:'+port
let server
try{
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','long195',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],{cwd:root,timeout:60000})
  const initial=readFileSync(log,'utf8').trimEnd().split('\n').map(s=>JSON.parse(s))
  assert.equal(initial.length,2)
  const {trace,step,state,at}=initial[1]
  function line(i){
    return JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',event:{code:'progress',params:{}}})+'\n'
  }
  for(let i=2;i<100000;i+=1000){
    appendFileSync(log,Array.from({length:Math.min(1000,100000-i)},(_,k)=>line(i+k)).join(''))
  }
  console.log('journal bytes',statSync(log).size)
  // Linux only: the viewer's own /proc counters in kB, never this Node process.
  // VmHWM is the peak resident size since the viewer started. Sampled between
  // requests, so a short peak inside one response is visible only in VmHWM.
  function memory(pid,label){
    if(process.platform!=='linux')return
    try{
      const status=readFileSync(`/proc/${pid}/status`,'utf8')
      const kb=name=>Number(status.match(new RegExp('^'+name+':[ \\t]*(\\d+)','m'))[1])
      console.log('memory',label,'VmRSS kB',kb('VmRSS'),'VmHWM kB',kb('VmHWM'))
    }catch{console.log('memory',label,'unavailable')}
  }
  const checkpoint=label=>{if(server?.pid)memory(server.pid,label)}
  const start=performance.now()
  // The last sample is a lower bound if the process exits between samples.
  const offline=spawn(viewer,[dir],{cwd:root,stdio:['ignore','pipe','inherit'],timeout:90000,killSignal:'SIGKILL'})
  const chunks=[]
  let bytes=0
  offline.stdout.on('data',chunk=>{
    bytes+=chunk.length
    if(bytes>64*1024*1024){offline.kill('SIGKILL');return}
    chunks.push(chunk)
  })
  const timer=setInterval(()=>memory(offline.pid,'offline'),100)
  try{
    await new Promise((done,fail)=>{
      offline.once('error',fail)
      offline.once('close',code=>code===0?done():fail(Error('offline viewer exit '+code)))
    })
  }finally{clearInterval(timer)}
  const page=Buffer.concat(chunks)
  const events=JSON.parse(page.toString().match(/const initial=(.*),live=false/)[1]).history.events
  assert.equal(events.length,100000)
  console.log('offline bytes',page.length,'ms including parse',Math.round(performance.now()-start))
  server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','pipe','pipe']})
  // Viewer warnings (GC included) are counted and passed through unchanged.
  let warnings=0,partial=''
  server.stderr.setEncoding('utf8')
  server.stderr.on('data',chunk=>{
    process.stderr.write(chunk)
    const lines=(partial+chunk).split('\n')
    partial=lines.pop()
    warnings+=lines.filter(line=>/^GC Warning:/i.test(line)).length
  })
  async function get(path,count){
    const t=performance.now()
    const response=await fetch(url+path,{signal:AbortSignal.timeout(20000)})
    assert.ok(response.ok)
    const body=await response.text()
    const model=JSON.parse(body)
    assert.equal(model.history.events.length,count)
    console.log(path,count,'bytes',Buffer.byteLength(body),'ms',Math.round(performance.now()-t))
    return model
  }
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(5000)})
  assert.equal(ready.toString().trim(),url+'/')
  async function changes(revision,kind,limit){
    const t=performance.now()
    const r=await fetch(url+'/model',{headers:{'X-Viewer-Revision':revision},signal:AbortSignal.timeout(30000)})
    assert.ok(r.ok)
    const body=await r.text(),bytes=Buffer.byteLength(body)
    const packet=JSON.parse(body)
    console.log(kind??'unavailable',bytes,'bytes',Math.round(performance.now()-t),'ms')
    assert.ok(bytes<limit)
    assert.equal(packet?.kind,kind)
    if(kind==='unchanged')assert.equal(packet.revision,revision)
    if(kind==='append')assert.equal(packet.base,revision)
    if(kind==='reset')assert.equal(packet.base,'')
    return packet
  }
  checkpoint('live start')
  const first=await get('/model',100000)
  checkpoint('first full /model')
  function comparePrefix(model){
    for(let i=0;i<events.length;i++)assert.deepEqual(model.history.events[i],events[i],'event '+(i+1))
  }
  comparePrefix(first)
  const repeat=await get('/model',100000)
  checkpoint('second full /model')
  comparePrefix(repeat)
  const metadata=m=>({...m,history:{...m.history,events:undefined}})
  assert.deepEqual(metadata(repeat),metadata(first))
  const full=await changes('0'.repeat(64),'reset',16000000)
  checkpoint('reset 1')
  comparePrefix(full.model)
  const rev=full.revision
  assert.match(rev,/^[a-f0-9]{64}$/)
  await changes(rev,'unchanged',256)
  checkpoint('unchanged 1')
  appendFileSync(log,line(100000).slice(0,-1))
  await changes(rev,'unchanged',256)
  checkpoint('unchanged partial line')
  appendFileSync(log,'\n')
  const delta=await changes(rev,'append',65536)
  checkpoint('append 1')
  assert.equal(delta.count,100001)
  assert.equal(delta.model.history.events.length,1)
  assert.equal(delta.model.history.events[0].record.at,at+100000)
  await changes(delta.revision,'unchanged',256)
  const late=await changes(rev,'reset',16000000)
  checkpoint('reset 2 stale tab')
  assert.equal(late.revision,delta.revision)
  assert.equal(late.model.history.events.length,100001)
  const next=await get('/model',100001)
  checkpoint('full /model after append')
  comparePrefix(next)
  assert.equal(next.history.events.at(-1).record.at,at+100000)
  // A fresh snapshot invalidates the old projection even without an event.
  const snapshot=join(dir,'inst.snapshot'),rawSnapshot=readFileSync(snapshot,'utf8')
  const frame=JSON.parse(rawSnapshot),saved=JSON.parse(frame.data)
  assert.equal(saved.step,step)
  saved.state.state='ForeignState'
  frame.data=JSON.stringify(saved)
  writeFileSync(snapshot,JSON.stringify(frame))
  assert.equal(await changes(delta.revision,undefined,16),null)
  writeFileSync(snapshot,rawSnapshot)
  const recovered=await changes(delta.revision,'reset',16000000)
  checkpoint('reset 3 snapshot restored')
  assert.equal(recovered.revision,delta.revision)
  const original=readFileSync(log,'utf8')
  const middle=line(50000)
  assert.ok(original.includes(middle))
  writeFileSync(log,original.replace(middle,middle.replace('progress','rewritte')))
  const changed=await changes(delta.revision,'reset',16000000)
  checkpoint('reset 4 middle rewritten')
  assert.equal(changed.model.history.events[50000].code,'rewritte')
  writeFileSync(log,original.slice(0,-line(100000).length))
  const shorter=await changes(changed.revision,'reset',16000000)
  checkpoint('reset 5 truncated')
  comparePrefix(shorter.model)
  assert.equal(shorter.count,100000)
  writeFileSync(log,original.replace(middle,middle.replace(trace,'other-run')))
  assert.equal(await changes(shorter.revision,undefined,16),null)
  checkpoint('end')
  console.log('live GC warnings through final reset',warnings)
  if(process.env.CHROMIUM){
    writeFileSync(log,original)
    const {close,call,visit,evaluate}=await openBrowser(process.env.CHROMIUM)
    try{
      const waitFor=async expression=>{
        for(let i=0;i<200;i++){
          if(await evaluate(expression))return
          await wait(100)
        }
        throw Error('timeout '+expression)
      }
      const number=n=>"document.querySelector('.number').textContent==="+JSON.stringify(n)
      await visit(url+'/')
      await waitFor(number('100001 / 100001'))
      const key=async(name,code)=>{
        for(const type of ['keyDown','keyUp'])await call('Input.dispatchKeyEvent',{type,key:name,code:name,windowsVirtualKeyCode:code})
      }
      for(const width of [360,1360]){
        await call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width===360})
        await evaluate("document.querySelector('.time-panel').open=true")
        await waitFor("document.querySelector('.time-body button')!==null")
        const size=await evaluate("document.querySelectorAll('.time-body *').length")
        assert.ok(size>0&&size<3000,'timeline DOM '+size)
        assert.ok(await evaluate("document.documentElement.scrollWidth<=innerWidth"))
        const geometry=await evaluate(`(()=>{
          const marks=[...document.querySelectorAll('.tv-mark')]
          const boxes=marks.map(b=>b.getBoundingClientRect())
          return {count:marks.length,clipped:marks.filter(b=>b.scrollWidth>b.clientWidth+1).length,
            overlap:boxes.some((a,i)=>boxes.slice(0,i).some(b=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>.5&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>.5))}
        })()`)
        assert.ok(geometry.count>=1&&geometry.count<=200)
        assert.equal(geometry.overlap,false,'timeline marks overlap at '+width)
        assert.equal(geometry.clipped,0,'timeline labels clipped at '+width)
        await evaluate("document.querySelector('.tv-mark[aria-current]').focus()")
        await key('Home',36)
        await waitFor(number('1 / 100001'))
        await key('PageDown',34)
        await waitFor("document.querySelector('.number').textContent!=='1 / 100001'")
        await evaluate("document.querySelector('.event-no').value='50000';document.querySelector('.event-no').focus()")
        await key('Enter',13)
        await waitFor(number('50000 / 100001'))
        assert.equal(await evaluate('document.activeElement.dataset.step'),'49999')
        await evaluate("document.querySelector('.tv-mark[aria-current]').focus()")
        await key('End',35)
        await waitFor(number('100001 / 100001'))
        await evaluate("document.querySelector('.time-panel').open=false")
        await waitFor("!document.querySelector('.tv-mark')")
      }
      await evaluate("document.querySelector('.time-panel').open=false")
      await wait(200)
      await evaluate("document.querySelector('.back').click();document.querySelector('.closer').click();document.querySelector('.track .chosen').focus()")
      const view="[document.activeElement.dataset.step,document.querySelector('[data-kind=node] rect').getBoundingClientRect().width,document.querySelector('.track').scrollLeft]"
      const before=await evaluate(view)
      assert.equal(before[0],'99999')
      appendFileSync(log,line(100001))
      await waitFor(number('100000 / 100002'))
      assert.deepEqual(await evaluate(view),before)
      await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13})
      await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13})
      await evaluate("document.querySelector('.follow').click()")
      await waitFor(number('100002 / 100002'))
      await waitFor("performance.getEntriesByType('resource').some(r=>r.name.endsWith('/model')&&r.decodedBodySize>0&&r.decodedBodySize<256)")
      console.log('Chromium PASS window, focus, pause, zoom, scroll, resume, compact response')
    }finally{await close()}
  }
}finally{
  if(server?.pid && server.exitCode===null && server.signalCode===null){
    const closed=once(server,'close')
    server.kill()
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
