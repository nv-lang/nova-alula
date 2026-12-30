// Linux. Measure the real Chromium path separately from check-pages.mjs (server)
import {watchReads} from './read-volume.mjs'
// and check-paged-ui.mjs (deterministic interruption of transport).
import {execFileSync,spawn} from 'node:child_process'
import {readFileSync,appendFileSync,mkdtempSync,copyFileSync,rmSync,statfsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve} from 'node:path'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import assert from 'node:assert/strict'
const [cli,viewer]=process.argv.slice(2,4).map(p=>resolve(p))
const port=Number(process.argv[4]||41796),count=Number(process.argv[5]||100000)
assert.ok(cli&&viewer&&Number.isInteger(port)&&port>0&&port<=65535)
assert.ok(Number.isInteger(count)&&count>=100000&&count<=1000000)
const space=statfsSync(tmpdir())
assert.ok(space.bavail*space.bsize>count*256+512*1024*1024,'insufficient scratch space')
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=mkdtempSync(resolve(tmpdir(),'paged-viewer-'))
const dir=root+'/.alula/million',fixture=resolve('probes/deadline')
let browser,server,warnings=0
try{
  for(const name of ['executor.toml','input.json'])copyFileSync(fixture+'/'+name,root+'/'+name)
  execFileSync(cli,['prepare',fixture+'/deadline.alula.md','--id','million',
    '--registry',fixture+'/registry.md','--config','executor.toml','--input','input.json'],{cwd:root,timeout:60000})
  const log=dir+'/inst.events'
  const first=readFileSync(log,'utf8').trim().split('\n')
  assert.equal(first.length,2)
  const {trace,step,state,at}=JSON.parse(first[1])
  let batch=''
  for(let i=2;i<count;i++){
    batch+=JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',event:{code:'progress',params:{}}})+'\n'
    if(i%10000===0){appendFileSync(log,batch);batch=''}
  }
  appendFileSync(log,batch)
  browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined})
  const tab=await browser.newPage({viewport:{width:360,height:800}})
  const errors=[]
  tab.on('pageerror',e=>errors.push(e.message))
  tab.on('response',r=>{
    if(r.status()!==200||!['/page','/paged'].includes(new URL(r.url()).pathname)){
      errors.push([r.status(),r.url()])
      console.error(errors.at(-1))
    }
  })
  server=spawn(viewer,[dir,'--live',String(port)],{stdio:['ignore','pipe','pipe']})
  await once(server,'spawn')
  createInterface({input:server.stderr}).on('line',line=>{if(line.includes('GC Warning'))warnings++})
  const url='http://127.0.0.1:'+port+'/paged'
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),'http://127.0.0.1:'+port+'/')
  // Start after listener readiness. No model or page data have been requested.
  // Page-local times from navigation. Frame callbacks precede paint, the next
  // callback is a second observation, not a timestamp from the compositor.
  await tab.addInitScript(target=>{
    const frames=window.__pagedFrames={}
    const find=key=>document.querySelector('.'+key)
    const laidOut=el=>!!el&&el.checkVisibility({opacityProperty:true,visibilityProperty:true})&&
      el.getClientRects().length>0
    const inViewport=el=>{
      if(!laidOut(el))return false
      const r=el.getBoundingClientRect()
      return r.width>0&&r.height>0&&r.left<innerWidth&&r.right>0&&r.top<innerHeight&&r.bottom>0
    }
    const now=()=>Math.round(performance.now())
    function mark(key){
      const entry=frames[key]={ms:now()}
      requestAnimationFrame(()=>{entry.afterMs=now()})
    }
    let pending=false
    const observer=new MutationObserver(()=>{
      if(pending)return
      pending=true
      requestAnimationFrame(()=>{
        pending=false
        const progress=find('page-progress'),number=find('number'),workspace=find('workspace')
        if(!progress||!workspace)return
        if(laidOut(number)&&number.textContent===target+' / '+target&&
           !laidOut(progress)&&laidOut(workspace)){
          observer.disconnect()
          mark('full')
          return
        }
        if(frames.first||laidOut(workspace))return
        const code=find('page-code'),index=find('page-index'),count=find('page-count')
        if(![code,index,count].every(inViewport)||code.textContent!=='progress')return
        const n=Number(index.textContent.slice(1))
        if(!Number.isSafeInteger(n)||n<=0||n>=target||index.textContent!=='№'+n||
           count.textContent!=='Загружено событий: '+n+' · история неполная')return
        mark('first')
        frames.first.index=n
      })
    })
    observer.observe(document,{subtree:true,childList:true,attributes:true,characterData:true})
  },count)
  const volume=watchReads(server.pid,log)
  const start=performance.now()
  const stats=()=>({...volume(),ms:Math.round(performance.now()-start),
    viewerPeakKiB:Number(readFileSync('/proc/'+server.pid+'/status','utf8').match(/VmHWM:\s+(\d+)/)[1]),warnings})
  await tab.goto(url)
  await tab.locator('.page-code:text-is("progress")').waitFor({timeout:25000})
  console.log('first',await tab.locator('.page-index').innerText(),stats())
  assert.equal(await tab.locator('.workspace').isVisible(),false)
  await tab.locator('.number:text-is("'+count+' / '+count+'")').waitFor({timeout:240000})
  console.log('full',stats())
  await tab.waitForFunction(()=>window.__pagedFrames.full?.afterMs,undefined,{timeout:5000})
  const frames=await tab.evaluate(()=>{
    const firstPage=performance.getEntriesByName(location.origin+'/page','resource')[0]
    return {...window.__pagedFrames,responseEndMs:Math.round(firstPage?.responseEnd)}
  })
  console.log('frames',frames)
  assert.ok(frames.first,'partial frame missing before full delivery')
  assert.ok(frames.responseEndMs>0&&frames.responseEndMs<=frames.first.ms)
  assert.ok(frames.first.afterMs>=frames.first.ms&&frames.first.afterMs<=frames.full.ms)
  assert.ok(frames.full.afterMs>=frames.full.ms)
  assert.deepEqual(errors,[])
  assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
}finally{
  await browser?.close()
  if(server?.pid&&server.exitCode===null&&server.kill())await once(server,'exit')
  rmSync(root,{recursive:true})
}
