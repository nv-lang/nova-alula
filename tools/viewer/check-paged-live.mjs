// Linux. Measure the real Chromium path separately from check-pages.mjs (server)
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
  const start=performance.now()
  const stats=()=>({ms:Math.round(performance.now()-start),
    viewerPeakKiB:Number(readFileSync('/proc/'+server.pid+'/status','utf8').match(/VmHWM:\s+(\d+)/)[1]),warnings})
  await tab.goto(url)
  await tab.locator('.page-code:text-is("progress")').waitFor({timeout:25000})
  console.log('first',await tab.locator('.page-index').innerText(),stats())
  assert.equal(await tab.locator('.workspace').isVisible(),false)
  await tab.locator('.number:text-is("'+count+' / '+count+'")').waitFor({timeout:240000})
  console.log('full',stats())
  assert.deepEqual(errors,[])
  assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
}finally{
  await browser?.close()
  if(server?.pid&&server.exitCode===null&&server.kill())await once(server,'exit')
  rmSync(root,{recursive:true})
}
