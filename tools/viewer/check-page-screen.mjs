// Linux, real Chromium over private pipes. JS heap samples are not browser RSS.
import {watchReads} from './read-volume.mjs'
import assert from 'node:assert/strict'
import {execFileSync,spawn} from 'node:child_process'
import {once} from 'node:events'
import {appendFileSync,copyFileSync,mkdtempSync,readFileSync,rmSync,statfsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'
import {openBrowser} from './browser.mjs'

const [cli,viewer]=process.argv.slice(2,4).map(s=>resolve(s))
const port=process.argv[4]||'41696'
const count=Number(process.argv[5]||100000)
assert.ok(cli&&viewer&&process.env.CHROMIUM,'set CHROMIUM and supply CLI VIEWER [PORT] [COUNT]')
assert.ok(Number.isInteger(count)&&count>=100000&&count<=1000000)
const disk=statfsSync(tmpdir())
assert.ok(disk.bavail*disk.bsize>count*256+512*1024*1024)
const root=mkdtempSync(join(tmpdir(),'paged-screen-'))
const dir=join(root,'.alula','screen')
const log=join(dir,'inst.events')
const fixture=resolve('probes/deadline')
let browser,server,closed
try{
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','screen',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],
    {cwd:root,timeout:60000})
  const rows=readFileSync(log,'utf8').trimEnd().split('\n')
  assert.equal(rows.length,2)
  const {trace,step,state,at}=JSON.parse(rows[1])
  let batch=''
  for(let i=2;i<count;i++){
    batch+=JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',event:{code:'progress',params:{}}})+'\n'
    if(i%1000===999){appendFileSync(log,batch);batch=''}
  }
  if(batch)appendFileSync(log,batch)
  browser=await openBrowser(process.env.CHROMIUM)
  const {call,evaluate}=browser
  await call('Emulation.setDeviceMetricsOverride',{width:360,height:800,deviceScaleFactor:1,mobile:false})
  server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','pipe','inherit']})
  closed=once(server,'close')
  const url='http://127.0.0.1:'+port
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),url+'/')
  const volume=watchReads(server.pid,log)
  const start=performance.now()
  const elapsed=()=>Math.round(performance.now()-start)
  async function screen(selector,value,limit){
    while(elapsed()<limit){
      const visible=await evaluate(`Array.from(document.querySelectorAll('${selector}')).some(e=>e.getClientRects().length&&e.textContent.trim()===${JSON.stringify(value)})`)
      if(visible)return
      await wait(100)
    }
    assert.fail('timed out waiting for '+selector)
  }
  async function sample(phase){
    const ms=elapsed()
    const status=readFileSync('/proc/'+server.pid+'/status','utf8')
    const heap=await call('Runtime.getHeapUsage')
    const peakKiB=Number(status.match(/VmHWM:\s+(\d+)/)[1])
    assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth'),true)
    console.log(JSON.stringify({phase,count,ms,peakKiB,jsHeapBytes:heap.usedSize,...volume()}))
  }
  await call('Page.navigate',{url:url+'/paged'})
  await screen('.page-code','progress',25000)
  await sample('first')
  assert.equal(await evaluate('document.querySelector(".workspace").getClientRects().length'),0)
  await screen('.number',count+' / '+count,300000)
  await sample('full')
  assert.deepEqual(await evaluate('performance.getEntriesByType("resource").map(r=>new URL(r.name).pathname).filter(p=>p==="/model"||p==="/events")'),[])
  console.log('PASS partial to full on a 360px screen')
} finally {
  if(server?.pid&&server.exitCode===null&&server.signalCode===null){server.kill('SIGKILL');await closed}
  if(browser)await browser.close()
  rmSync(root,{recursive:true,force:true})
}
