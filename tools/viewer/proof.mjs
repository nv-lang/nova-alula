// Linux, Node 22+. No network except the viewer on IPv4 loopback.
import {spawn,execFileSync,spawnSync} from 'node:child_process'
import {mkdtempSync,readFileSync,writeFileSync,readdirSync,copyFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve,join} from 'node:path'
import {createHash} from 'node:crypto'
import {setTimeout as wait} from 'node:timers/promises'
import assert from 'node:assert/strict'
const [cli,viewer]=process.argv.slice(2).map(p=>resolve(p))
const root=mkdtempSync(join(tmpdir(),'alula195-'))
const fixture=resolve('probes/deadline')
const dir=join(root,'.alula','live195')
const run=(bin,...args)=>execFileSync(bin,args,{cwd:root,timeout:90000,encoding:'utf8'})
const capture=()=>readdirSync(dir).sort().map(f=>[f,createHash('sha256').update(readFileSync(join(dir,f))).digest('hex')])
for(const f of ['executor.toml','input.json'])copyFileSync(join(fixture,f),join(root,f))
run(cli,'prepare',join(fixture,'deadline.alula.md'),'--id','live195','--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json')
const port=process.argv[4]||'39751'
const endpoint='http://127.0.0.1:'+port
const server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','inherit','inherit']})
async function model(){
  for(let i=0;i<60;i++){
    assert.equal(server.exitCode,null)
    try{
      const data=await (await fetch(endpoint+'/model',{signal:AbortSignal.timeout(3000)})).json()
      assert.equal(server.exitCode,null)
      return data
    }catch(e){if(e.cause?.code!=='ECONNREFUSED')throw e}
    await wait(100)
  }
  throw Error('viewer unavailable')
}
let browser
try{
  async function changes(revision){
    const r=await fetch(endpoint+'/model',{headers:{'X-Viewer-Revision':revision},signal:AbortSignal.timeout(6000)})
    assert.equal(r.status,200)
    return r.json()
  }
  const before=capture()
  const a=await model()
  assert.equal(a.history.state,'Wait')
  if(process.env.CHROMIUM){
    const {inspectBrowser}=await import('./browser.mjs')
    browser=await inspectBrowser(process.env.CHROMIUM,viewer,root,endpoint,process.env.PILOT_INSTANCE)
  }
  const source=await (await fetch(endpoint+'/')).text()
  const revision=source.match(/const liveRevision='([a-f0-9]{64})'/)?.[1]
  assert.ok(revision,'live HTML carries revision')
  assert.deepEqual(await changes(revision),{kind:'unchanged',revision})
  assert.deepEqual(capture(),before)
  assert.match(run(cli,'resume','live195'),/finished Done/)
  const after=capture()
  const delta=await changes(revision)
  assert.equal(delta.kind,'append')
  assert.equal(delta.base,revision)
  const b=await model()
  const next=delta.model
  assert.equal(delta.count,b.history.events.length)
  assert.equal(next.history.events.length,delta.count-a.history.events.length)
  next.history.events=a.history.events.concat(next.history.events)
  assert.deepEqual(next,b)
  assert.deepEqual(await changes(delta.revision),{kind:'unchanged',revision:delta.revision})
  assert.equal(b.history.state,'Done')
  assert.deepEqual(b.history.events.slice(0,a.history.events.length),a.history.events)
  assert.equal(b.history.journal.filter(x=>x.kind==='resolved'&&x.outcome==='applied').length,1)
  await browser?.reconnect(b.history.events.length)
  assert.deepEqual(await model(),b)
  const html=run(viewer,dir)
  assert.ok(html.includes('const initial='+JSON.stringify(b)+',live=false'))
  assert.deepEqual(capture(),after)
  writeFileSync(join(root,'done.html'),html)
  const events=join(dir,'inst.events')
  const original=readFileSync(events,'utf8')
  const rows=original.trimEnd().split('\n').map(line=>JSON.parse(line))
  const change=async mutate=>{
    const draft=structuredClone(rows)
    mutate(draft)
    writeFileSync(events,draft.map(e=>JSON.stringify(e)).join('\n')+'\n')
    const result=spawnSync(viewer,[dir],{encoding:'utf8',timeout:30000})
    const live=await model()
    if(live===null){
      assert.equal(result.status,1)
    }else{
      assert.equal(result.status,0)
      assert.ok(result.stdout.includes('const initial='+JSON.stringify(live)+',live=false'))
    }
    return live
  }
  assert.ok(b.history.taken.includes('Wait#1'))
  const snapshot=join(dir,'inst.snapshot')
  const originalFrame=readFileSync(snapshot,'utf8'),frame=JSON.parse(originalFrame),saved=JSON.parse(frame.data)
  saved.state.taken=[]
  frame.data=JSON.stringify(saved)
  writeFileSync(snapshot,JSON.stringify(frame))
  const metadata=await changes(delta.revision)
  assert.equal(metadata.kind,'append')
  assert.deepEqual(metadata.model.history.events,[])
  assert.deepEqual(metadata.model.history.taken,[])
  writeFileSync(snapshot,originalFrame)
  const restore=await changes(metadata.revision)
  assert.equal(restore.revision,delta.revision)
  assert.deepEqual(restore.model.history.taken,b.history.taken)
  assert.equal(await change(es=>{for(const e of es)e.trace='unrelated'}),null)
  assert.equal(await change(es=>{es.at(-1).state='Wait'}),null)
  for(const mutate of [
    es=>{es.at(-1).event={code:'engine_resumed',params:{}}},
    es=>{es.at(-1).event.params.step='0'},
    es=>{es.pop()}
  ]){
    const value=await change(mutate)
    assert.deepEqual(value.history.taken,[])
  }
  writeFileSync(events,original)
  assert.deepEqual(await model(),b)
  writeFileSync(events,'{"partial":',{flag:'a'})
  assert.deepEqual(await model(),b)
  writeFileSync(join(dir,'input.json'),' ',{flag:'a'})
  assert.equal(await model(),null)
  console.log('PASS',root,a.history.events.length,b.history.events.length)
}finally{server.kill();await browser?.close()}
