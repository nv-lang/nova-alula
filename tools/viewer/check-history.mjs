// Real prepared run plus explicitly synthetic, independently mutated archive.
import assert from 'node:assert/strict'
import {execFileSync,spawnSync,spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdtempSync,readFileSync,writeFileSync,copyFileSync,unlinkSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {setTimeout as wait} from 'node:timers/promises'
import {openBrowser} from './browser.mjs'

const cli=resolve(process.argv[2]),viewer=resolve(process.argv[3])
const root=mkdtempSync(join(tmpdir(),'history195-')),dir=join(root,'.alula','history195')
const fixture=resolve('probes/deadline')
const run=(bin,...args)=>execFileSync(bin,args,{cwd:root,encoding:'utf8',timeout:60000,maxBuffer:16000000})
const read=f=>readFileSync(join(dir,f),'utf8')
const write=(f,data)=>writeFileSync(join(dir,f),typeof data==='string'?data:JSON.stringify(data))
const sha=s=>createHash('sha256').update(s).digest('hex')
const lines=items=>items.map(x=>JSON.stringify(x)+'\n').join('')
const html=()=>run(viewer,dir)
const data=()=>JSON.parse(html().match(/const initial=(.*),live=false/)[1])
let browser,server
try{
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  run(cli,'prepare',join(fixture,'deadline.alula.md'),'--id','history195','--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json')
  run(cli,'resume','history195')
  const original=read('inst.events').trimEnd().split('\n').map(s=>JSON.parse(s))
  const {trace}=original[0],artifact=read('artifact')
  const order=original.findIndex(e=>e.event.code==='request_ordered')
  const extra=request=>({...original[order],request,event:{code:'request_ordered',params:{party:'fixture'}}})
  original.splice(order,0,extra('branch'),extra('delivery'))
  write('inst.events',lines(original))
  const machine=JSON.parse(read('machine.alula.json'))
  machine.revision=77
  machine.states[0].rows[0].to='Wait'
  write('inst.journal',read('inst.journal')+'intend delivery\nadmit delivery\ndone delivery lost unknown\n')
  const tree=JSON.stringify(machine),registry=read('registry.md')
  write('version-0.json',tree)
  write('version-0.registry.md',registry)
  const contract=sha(sha(tree)+sha(registry)),old=sha('fixture')
  const archive=structuredClone(original.slice(0,2))
  archive[1].event.params={contract,artifact:old}
  for(let i=2;i<105;i++)archive.push({...original[2],state:i===4?'Done':'Wait',at:archive[1].at+Math.floor(i/4)})
  const child=[{...original[0],trace:trace+'/branch',event:{code:'machine_started',params:{machine:'Worker'}}}]
  const item={attempt:1,authority:'fixture',batch:'demo',identity:'private-attempt',intent:'private-intent',key:'k',owner:'fixture',revision:1,scope:'demo'}
  const response={attempt:1,identity:item.identity,key:item.key,intent:item.intent,receipt:'secret-receipt',result:'secret-result'}
  write('outbox-0.json',item)
  const manifest={format:'alula-viewer-history-v1',artifact,trace_sha256:sha(trace),
    previous:[{artifact:old,contract,to_artifact:artifact,decision:'migrated',events_sha256:sha(lines(archive))}],
    children:[{index:0,request:'branch',machine:'Worker',events_sha256:sha(lines(child)),children:[]}],
    receipts:[{request:'delivery',outbox_sha256:sha(JSON.stringify(item))}]}
  const index='viewer.history.json'
  const restore=()=>{
    write(index,manifest)
    write('version-0.events',lines(archive))
    write('child-0.events',lines(child))
    write('version-0.json',tree)
  }
  restore()
  assert.equal(data().history.receipts[0].status,'missing')
  for(const [k,v] of Object.entries({identity:'other',key:'other',attempt:2,intent:'other',receipt:'',result:'x\ny',extra:true})){
    write('receipt-0.json',{...response,[k]:v})
    assert.equal(data().history.receipts[0].status,'conflict',k)
  }
  write('receipt-0.json',response)
  const good=data()
  assert.equal(good.history.receipts[0].status,'matched')
  assert.deepEqual(good.versions.map(v=>v.tree.states[0].rows[0].to),['Wait','Done'])
  assert.equal(good.children[0].model.meta.machine,'Worker')
  assert.deepEqual(good.versions.map(v=>v.start),[0,105])
  assert.equal(good.history.events.length,105+original.length)
  for(const value of [trace,item.intent,item.identity,response.receipt,response.result])assert.ok(!html().includes(value))
  for(const mutate of [
    m=>m.trace_sha256=sha('foreign'),m=>m.previous[0].to_artifact=old,m=>m.previous={},
    m=>m.children.push(m.children[0]),m=>m.children[0].request='unknown',
    m=>m.receipts[0].request='unknown',m=>m.receipts[0].outbox_sha256=old,
    ()=>write('version-0.json',tree+'\n'),()=>write('version-0.events',lines(archive)+' '),
    m=>{const s=lines([{...child[0],trace}]);write('child-0.events',s);m.children[0].events_sha256=sha(s)},
    m=>{const s=lines([...archive,{...archive.at(-1),trace:'other'}]);write('version-0.events',s);m.previous[0].events_sha256=sha(s)}
  ]){
    const copy=structuredClone(manifest)
    mutate(copy);write(index,copy)
    assert.equal(spawnSync(viewer,[dir],{timeout:10000}).status,1,String(mutate))
    restore()
  }
  const journal=read('inst.journal')
  for(const bad of ['resolved delivery applied hidden','timer timer-1 75 other','admit delivery extra','done delivery http1 invalid']){
    write('inst.journal',journal+bad+'\n')
    assert.equal(spawnSync(viewer,[dir],{timeout:10000}).status,1,bad)
  }
  write('inst.journal',journal)
  const page=join(root,'history.html')
  writeFileSync(page,html())
  unlinkSync(join(dir,'version-0.json'))
  assert.equal(data().versions[0].tree,null)
  const gap=join(root,'gap.html')
  writeFileSync(gap,html())
  restore()
  if(process.env.CHROMIUM){
    browser=await openBrowser(process.env.CHROMIUM)
    const {call,visit,evaluate}=browser
    for(const width of [360,1440]){
      await call('Emulation.setDeviceMetricsOverride',{width,height:850,deviceScaleFactor:1,mobile:false})
      await visit(pathToFileURL(page).href+'?w='+width)
      assert.match(await evaluate("document.querySelector('.version-panel').innerText"),/Разрыв/i)
      await evaluate("document.querySelector('.effects').click()")
      assert.match(await evaluate("document.querySelector('.detail').innerText"),/подлинность и выполнение не доказаны/i)
      assert.ok(await evaluate("document.querySelector('.fx-item[data-group=unknown]')!==null"))
      assert.match(await evaluate("document.querySelector('.rf-toggle').textContent"),/Потомки: 1$/)
      await evaluate("document.querySelector('.rf-toggle').click()")
      const family=await evaluate("document.querySelector('.family-panel').innerText")
      assert.match(family,/Worker/)
      assert.match(family,/шаг 3 · запрос branch/i)
      assert.doesNotMatch(family,/не найден в истории|журнал потомка не доставлен/)
      await evaluate("document.querySelector('.vx-go').click();document.querySelector('.time-panel').open=true")
      await evaluate("new Promise(r=>setTimeout(r,80))")
      assert.match(await evaluate("document.querySelector('.meta').innerText"),/77/)
      assert.equal(await evaluate(`(()=>{
        const marks=[...document.querySelectorAll('.time-panel .tv-mark')]
        const boxes=marks.map(b=>b.getBoundingClientRect())
        return boxes.length===105&&boxes.every((a,i)=>a.left>=0&&a.right<=innerWidth&&
          boxes.slice(i+1).every(b=>a.right<=b.left||b.right<=a.left||a.bottom<=b.top||b.bottom<=a.top))
      })()`),true)
      await evaluate("document.querySelectorAll('.time-panel .tv-mark')[99].focus()")
      for(const type of ['keyDown','keyUp'])await call('Input.dispatchKeyEvent',{type,key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13,...(type==='keyDown'?{text:'\r',unmodifiedText:'\r'}:{})})
      assert.match(await evaluate("document.querySelector('.detail').innerText"),/→ Wait/)
      assert.equal(await evaluate('document.activeElement.textContent'),'100')
      assert.match(await evaluate("document.querySelector('.number').textContent"),/^100 /)
      await visit(pathToFileURL(gap).href+'?w='+width)
      await evaluate("document.querySelector('.vx-go').click()")
      assert.equal(await evaluate("!!document.querySelector('.canvas svg')"),false)
      assert.match(await evaluate("document.querySelector('.canvas').innerText"),/отсутствует/)
      await evaluate("document.querySelector('.follow').click()")
      assert.ok(await evaluate("!!document.querySelector('.canvas svg')"))
      assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'))
    }
    const port=process.argv[4]||'39883',url='http://127.0.0.1:'+port+'/'
    server=spawn(viewer,[dir,'--live',port],{cwd:root})
    const until=async fn=>{for(let i=0;i<60;i++){assert.equal(server.exitCode,null);if(await fn())return;await wait(100)}assert.fail(String(fn))}
    await until(()=>fetch(url+'model').then(r=>r.ok,()=>false))
    assert.deepEqual(await (await fetch(url+'model')).json(),good)
    await visit(url)
    await evaluate("document.querySelector('.rf-toggle').click();document.querySelectorAll('.rf-select')[1].click()")
    assert.match(await evaluate("document.querySelector('.rf-heading').textContent"),/Worker/)
    await call('Network.setBlockedURLs',{urls:[url+'model']})
    await until(()=>evaluate("document.querySelector('.mode').innerText.includes('Обрыв')"))
    await call('Network.setBlockedURLs',{urls:[]})
    await until(()=>evaluate("document.querySelector('.mode').innerText.includes('эфире')"))
    assert.match(await evaluate(`document.querySelector('.rf-select[aria-pressed=true]').innerText`),/Worker/)
    write(index,{...manifest,trace_sha256:old})
    await until(()=>evaluate("document.querySelector('.status').textContent.includes('Нет подтверждённой')"))
    assert.equal(await evaluate("document.querySelector('.vx-go')"),null)
    restore()
    await until(()=>evaluate("!!document.querySelector('.vx-go')&&!!document.querySelector('.canvas svg')"))
  }
  console.log('Archive, family, receipt controls PASS'+(browser?' · 360/1440, keyboard and reconnect PASS':' · browser skipped'))
}finally{
  server?.kill()
  await browser?.close()
  rmSync(root,{recursive:true,force:true})
}
