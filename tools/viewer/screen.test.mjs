// Screen acceptance for the step report panel. Drives a private headless Chromium.
import {spawn} from 'node:child_process'
import {mkdtempSync,readFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {createServer} from 'node:http'
import {join} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'
import assert from 'node:assert/strict'

import {fileURLToPath} from 'node:url'
const here=fileURLToPath(new URL('.',import.meta.url))
const binary=process.argv[2]||process.env.CHROMIUM
assert.ok(binary,'usage: node screen.test.mjs /absolute/chrome')
const css=readFileSync(join(here,'src','screen.css'),'utf8')
const app=['reader.js','brief.js','family.js','timeview.js','versions.js','effects.js','state.js','diagnosis.js','screen.js'].map(f=>readFileSync(join(here,'src',f),'utf8')).join('\n')
const host=readFileSync(join(here,'src','viewer.nv'),'utf8')

// The HTML skeleton mirrors App() in viewer.nv; the NovaUI graph client is replaced by a stub.
const panel=`<div class="app">
<div class="head"><span class="brand">Alula UI</span><span class="mode">Просмотр</span><span class="status"></span></div>
<span class="meta"></span><span class="title"></span>
<section class="card overview-panel">
<strong class="overview-title"></strong><p class="overview-text"></p>
<details class="overview-more"><summary>Что подтверждено и чего мы не знаем</summary><p class="more-text"></p></details>
<nav class="overview-nav" aria-label="Разделы просмотра"><button class="go-workspace">Исполнение</button><button class="go-timeline">История</button><button class="go-xp">Диагностика</button><button class="open-doc">Открыть файл машины</button></nav>
<section class="version-panel"></section><section class="family-panel"><div class="family-body"></div></section>
<details class="time-panel"><summary>Временная шкала</summary><section class="time-body"></section></details>
<details class="diagnosis-panel"><summary>Почему выбран переход</summary><section class="diagnosis-body"></section></details></section>
<div class="workspace"><div class="card diagram"><div class="bar"><span class="heading">Граф состояний</span><button class="farther">−</button><button class="closer">+</button><button class="fit">Вписать</button></div>
<div class="canvas"></div><span class="note"></span></div>
<div class="card aside"><div class="bar"><button class="info">Состояние</button><button class="effects">Эффекты</button></div><div class="detail"></div></div></div>
<div class="card timeline"><div class="bar"><span class="heading">История событий</span><span class="number"></span><button class="back">←</button><button class="forward">→</button><button class="follow">К последнему</button></div>
<div class="event-jump"><label for="event-no">Событие №</label><input id="event-no" class="event-no" inputmode="numeric"><button class="jump">Перейти</button><span class="jump-error" role="status"></span></div>
<div class="track"></div><span class="caption"></span></div></div>`
const stub=`const mountGraph=(box,data,{onSelect})=>{box.innerHTML='<svg></svg>';return{update(){},destroy(){box.replaceChildren()},fit(){},zoomBy(){}}}`
const page=(model,live)=>`<!doctype html><html lang='ru'><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>Alula UI</title><style>${css}</style><body>${panel}<script type='module'>\n${stub}\nconst initial=${JSON.stringify(model).replace(/</g,'\\u003c')},live=${live};\n${app}\n</script></body></html>`

const rows=(name,list)=>list.map(([n,to])=>({n,to,event:'answered',state:name}))
const machine={
  meta:{alula_version:'0.1',revision:'r',machine:'Retry',initial:'Ask'},
  states:[{node:{name:'Ask',kind:'request',party:'agent'},rows:rows('Ask',[[1,'Review'],[2,'Ask'],[3,'Done']]),accept:[]},
    {node:{name:'Review'},rows:rows('Review',[[1,'Done']]),accept:[]},{node:{name:'Done'},rows:[],accept:[]}],
  ends:[],common:[],history:null,explanation:null}
const events=[
  {record:{state:'Ask',step:0,request:'r0'},code:'event_accepted'},
  {record:{state:'Review',step:1},code:'event_accepted'},
  {record:{state:'Done',step:2},code:'machine_finished'}]
const history={artifact:'a',step:2,state:'Done',events,taken:['Review#1'],journal:[]}
const checks=[{row:'common',outcome:'no_row'},{row:'accept:Ask',outcome:'no_row'},{row:'Ask#1',outcome:'chosen'},
  {row:'Ask#2',outcome:'skipped'},{row:'Ask#3',outcome:'skipped'}]
const report=(status,step=1,extra={})=>({step,side:'old',before:'Ask',after:'Review',matched_rows:['Ask#1'],checks,
  verification:{status,scope:status==='not_recorded'?'none':'after_state',proves_row:false},...extra})
const withReport=(x,historyValue=history)=>({...machine,history:historyValue,explanation:x})

const names={match:'Совпадает',mismatch:'Расхождение',partial:'Сверено частично',not_recorded:'Не сверено'}
const secrets=['/home/','sha256','check4f','journal.md','registry.md','alula.md']

const profile=mkdtempSync(join(tmpdir(),'screen-test-'))
// Only for hosts without a usable browser sandbox: the pages are generated here and served on loopback.
const noSandbox=process.env.SCREEN_TEST_NO_SANDBOX==='1'?['--no-sandbox']:[]
const child=spawn(binary,['--headless','--disable-gpu','--no-first-run',...noSandbox,'--remote-debugging-pipe','--user-data-dir='+profile,'about:blank'],
  {stdio:['ignore','ignore','inherit','pipe','pipe']})
const exited=new Promise(resolve=>child.once('exit',resolve))
let id=0,sessionId,buffer='',failure
const queue=new Map()
child.once('error',e=>{failure=e})
for(const pipe of child.stdio.slice(3))pipe.on('error',()=>{})
child.stdio[4].setEncoding('utf8').on('data',data=>{
  buffer+=data
  let pos
  while((pos=buffer.indexOf('\0'))>=0){
    const packet=JSON.parse(buffer.slice(0,pos))
    buffer=buffer.slice(pos+1)
    if(packet.method==='Runtime.exceptionThrown')failure=Error(packet.params.exceptionDetails.exception?.description||packet.params.exceptionDetails.text)
    queue.get(packet.id)?.(packet)
  }
})
function call(method,params={}){
  if(failure)throw failure
  return new Promise((ok,fail)=>{
    const seq=++id
    const timer=setTimeout(()=>{queue.delete(seq);fail(failure||Error(method+' timed out'))},10000)
    queue.set(seq,p=>{
      clearTimeout(timer)
      queue.delete(seq)
      if(p.error)fail(Error(p.error.message))
      else ok(p.result)
    })
    child.stdio[3].write(JSON.stringify({id:seq,method,params,sessionId})+'\0')
  })
}
const evaluate=async expression=>{
  const value=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(value.exceptionDetails)throw Error(value.exceptionDetails.exception?.description||expression)
  return value.result.value
}
async function until(test,reason){
  for(let n=0;n<100;n++){
    if(await test())return
    await wait(100)
  }
  throw Error(reason)
}

// Live source: the model changes between polls, as the executor would deliver it.
const served={model:null}
const server=createServer((req,res)=>{
  const live=new URL(req.url,'http://x').searchParams.has('live')
  const body=req.url==='/model'?JSON.stringify(served.model):page(JSON.parse(JSON.stringify(served.model)),live)
  res.writeHead(200,{'content-type':req.url==='/model'?'application/json':'text/html; charset=utf-8','cache-control':'no-store'})
  if(req.url==='/model'&&served.hold){
    served.release=()=>res.end(body)
    return
  }
  res.end(body)
})
await new Promise(ok=>server.listen(0,'127.0.0.1',ok))
const origin='http://127.0.0.1:'+server.address().port

const text=cls=>evaluate('document.querySelector(".'+cls+'").textContent')
const rowsOf=()=>evaluate('[...document.querySelectorAll(".xp-checks li")].map(li=>li.querySelector("code").textContent+"|"+li.querySelector("div").textContent)')
const fits=()=>evaluate(`(()=>{const box=e=>e.getBoundingClientRect()
  const panel=box(document.querySelector('.xp'))
  return document.documentElement.scrollWidth<=innerWidth && panel.left>=0 && panel.right<=innerWidth &&
    [...document.querySelectorAll('.xp li,.xp p,.xp-status')].every(e=>box(e).right<=innerWidth+1)})()`)
async function visit(url){
  const nav=await call('Page.navigate',{url})
  assert.ok(!nav.errorText,nav.errorText)
  await until(()=>evaluate('!!document.querySelector(".xp-status")'),'load '+url)
  await evaluate('document.fonts.ready.then(()=>true)')
}
async function open(model,live=false){
  served.model=model
  await visit(origin+(live?'/?live=1':'/'))
  if(live)await until(async()=>/В эфире/.test(await text('mode')),'live')
}
async function enter(key){
  for(const type of ['keyDown','keyUp'])await call('Input.dispatchKeyEvent',{type,key,code:key,windowsVirtualKeyCode:13,nativeVirtualKeyCode:13,
    ...(type==='keyDown'?{text:'\r',unmodifiedText:'\r'}:{})})
}

try{
  const {targetId}=await call('Target.createTarget',{url:'about:blank'})
  ;({sessionId}=await call('Target.attachToTarget',{targetId,flatten:true}))
  await call('Runtime.enable')
  if(process.argv[3]){
    const {pathToFileURL}=await import('node:url')
    await visit(pathToFileURL(process.argv[3]).href)
    await call('DOM.enable')
    const {root}=await call('DOM.getDocument')
    const {nodeId}=await call('DOM.querySelector',{nodeId:root.nodeId,selector:'.overview-panel input[accept]'})
    await call('DOM.setFileInputFiles',{nodeId,files:[join(here,'../../examples/batch.alula.md')]})
    await until(()=>evaluate("!!document.querySelector('dialog table')"),'batch tables')
    const clickTab=i=>evaluate("document.querySelectorAll('dialog nav button')["+i+"].click()")
    await clickTab(1)
    assert.ok(await evaluate("document.querySelectorAll('dialog table').length>0"))
    await clickTab(2)
    await until(()=>evaluate("!!document.querySelector('dialog svg [data-kind=edge]')"),'batch graph')
    await evaluate("document.querySelector('dialog svg [data-kind=edge]').dispatchEvent(new MouseEvent('click',{bubbles:true}))")
    await until(()=>evaluate("!!document.querySelector('dialog [data-line][aria-current=true]')"),'edge to source')
    const line=await evaluate("document.querySelector('dialog [data-line][aria-current=true]').dataset.line")
    await clickTab(1)
    assert.ok(await evaluate("!!document.querySelector('dialog tr[aria-current=true]')"))
    await clickTab(2)
    assert.ok(await evaluate("document.querySelector('dialog[open]').textContent.includes('строки "+line+"')"))
    await evaluate("document.querySelector('dialog[open]').close()")
    await evaluate(`(()=>{
      const input=document.querySelector('input[multiple]'),files=new DataTransfer()
      for(const trace of ['root','root/child']){
        const lines=['machine_started','request_ordered','request_sent','request_closed'].map((code,step)=>
          JSON.stringify({trace,step,at:100+step,request:'child',event:{code,params:{machine:'Batch'}}}))
        files.items.add(new File([lines.join('\\n')+'\\n'],trace.replace('/','-')+'.events'))
      }
      input.files=files.files;input.dispatchEvent(new Event('change'))
    })()`)
    await until(()=>evaluate("!!document.querySelector('dialog[open] .rf-toggle')"),'parent request')
    await evaluate("document.querySelector('dialog[open] .rf-toggle[aria-expanded=false]')?.click()")
    await until(()=>evaluate("!!document.querySelector('dialog[open] li li button')"),'nested request')
    await evaluate("document.querySelector('dialog[open] li li button').click()")
    assert.equal(await evaluate("Array.from(document.querySelectorAll('dialog[open] .tv-row')).at(-1).querySelectorAll('.tv-span').length"),2)
    await evaluate("document.querySelector('dialog[open]').close()")
    console.log('Batch reader PASS')
  }
  await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'},{name:'forced-colors',value:'active'}]})
  let views=0
  for(const width of [1360,360]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width===360})
    await open(withReport(report('match')))
    const before=await text('status')
    await evaluate(`(()=>{
      const input=document.querySelector('.overview-panel input')
      const files=new DataTransfer()
      files.items.add(new File(['# Machine: LocalProbe\\n\\n### Start — operation\\n\\n| Actions | To |\\n|---|---|\\n| <img src=x> | Done |'],'local.alula.md'))
      input.files=files.files
      input.dispatchEvent(new Event('change'))
    })()`)
    await until(()=>evaluate("document.querySelector('dialog[open]')?.textContent.includes('LocalProbe')"),'local document')
    assert.equal(await evaluate("document.querySelectorAll('dialog img').length"),0)
    await evaluate("document.querySelector('dialog[open]').close()")
    assert.equal(await text('status'),before)
    for(const status of Object.keys(names)){
      await open(withReport(report(status)))
      assert.equal(await text('xp-status'),'Сверка: '+names[status],width+' '+status)
      assert.equal(await evaluate('document.querySelector(".xp-status").dataset.status'),status)
      assert.equal(await text('xp-title'),'Разбор шага')
      assert.equal(await text('xp-rows'),'Ask#1')
      assert.equal(await text('xp-move'),'Ask → Review')
      assert.deepEqual(await rowsOf(),['common|совпадений нет в просмотренном списке','accept:Ask|совпадений нет в просмотренном списке',
        'Ask#1 ✓|выбрана','Ask#2|пропущена, условие не вычислялось','Ask#3|пропущена, условие не вычислялось'])
      assert.equal(await evaluate('document.querySelectorAll(".xp-checks li.chosen").length'),1)
      const xp=await text('xp')
      const [identity,...bounds]=await evaluate('[...document.querySelectorAll(".xp-bounds li")].map(li=>li.textContent)')
      assert.equal(identity,'Отпечаток дерева в отчёте отсутствует. Точное совпадение дерева не проверено.')
      if(status==='not_recorded'){
        assert.deepEqual(bounds,['Выбор строки этим не доказан: тот же результат мог получиться другим путём.'])
        assert.match(xp,/Записи состояния для сверки нет/)
        assert.doesNotMatch(xp,/прогон/i)
        assert.doesNotMatch(xp,/Сверено только состояние/)
      }else{
        assert.equal(bounds[0],'Сверялись только состояния после шагов.')
        assert.match(bounds[1],/не доказан/)
        assert.doesNotMatch(xp,/прогон/i)
      }
      for(const other of Object.values(names))if(other!==names[status])assert.ok(!xp.includes(other),status+' names only '+other)
      // The report never passes for the open event, whatever the cursor step is.
      assert.match(await text('xp-subject'),/^Отчёт относится к шагу 1 · сторона old\. Связь отчёта с открытым событием не проверяется\.$/)
      assert.equal(await text('xp-change'),'')
      assert.equal(await fits(),true,width+' '+status+' overflow')
      assert.equal(await evaluate('document.querySelector(".xp").getAttribute("aria-labelledby")'),'xp-title')
      await evaluate("document.querySelector('.diagnosis-panel summary').click()")
      await until(async()=>!!await text('diagnosis-body'),'diagnosis')
      assert.match(await text('diagnosis-body'),/отдельно от события/i)
      assert.match(await text('diagnosis-body'),/Ask#1/)
      assert.equal(await fits(),true,width+' diagnosis overflow')
      views++
    }
    // Unchanged report: seeking never rebuilds the list; the checks region is keyboard focusable.
    await open(withReport(report('match')))
    await evaluate("document.querySelector('.xp-checks li').dataset.probe='kept'")
    await evaluate("document.querySelector('.xp-checks').focus()")
    assert.equal(await evaluate('document.activeElement.classList.contains("xp-checks")'),true)
    await evaluate("document.querySelector('.back').focus()")
    await enter('Enter')
    assert.match(await text('status'),/^Шаг 1/)
    await evaluate("document.querySelector('.back').click()")
    assert.match(await text('status'),/^Шаг 0/)
    assert.equal(await evaluate("document.querySelector('.xp-checks li').dataset.probe"),'kept')
    assert.equal(await text('xp-live'),'')
    await open(withReport(report('partial',2)))
    assert.match(await text('xp-subject'),/^Отчёт относится к шагу 2 /)
    assert.match(await text('xp-status'),/Сверено частично/)
    // Absent report: the panel shrinks to one line.
    await open(withReport(null))
    assert.equal(await text('xp-status'),'Отчёт отсутствует')
    assert.equal(await evaluate('document.querySelector(".xp-full").hidden'),true)
    assert.equal(await text('xp-title')+await text('xp-status')+await text('xp-live'),'Разбор шагаОтчёт отсутствует')
    assert.equal(await evaluate('getComputedStyle(document.querySelector(".xp-full")).display'),"none")
    assert.equal(await fits(),true,width+' absence overflow')
    // Machine without history: the report still names only its own step.
    await open(withReport(report('match'),null))
    assert.match(await text('xp-subject'),/^Отчёт относится к шагу 1 · сторона old\./)
    // Unbound instance hides everything but keeps the panel honest.
    await open(null)
    assert.equal(await text('xp-status'),'Отчёт отсутствует')
    assert.equal(await evaluate('document.querySelector(".xp-full").hidden'),true)
    assert.equal(await evaluate('document.querySelector(".xp-full").hidden'),true)
  }
  // Negative: raw reports, history and paths never reach the page, malformed or unknown reports are labelled.
  await call('Emulation.setDeviceMetricsOverride',{width:1360,height:900,deviceScaleFactor:1,mobile:false})
  const raw={...report('match'),versions:{old:{source:'/home/example/check4f/examples/retry.alula.md',
    sha256:'9137345ac8e3440e51b836ff58a0ff8d61bcbe6d942cd71bd746a1be6bb0bff4',journal:{path:'/home/example/check4f/examples/journal.md'}}},
    causes:[{fact:'data.reply',origin:0}],event:{kind:'answered'},history:{events:[{raw:'/home/example/check4f/inst.events'}]},
    matched_rows:['Ask#1',{path:'/home/example/check4f/inst.snapshot'},3],checks:[...checks,{row:'/home/example/check4f/registry.md',outcome:'guard_true'}]}
  await open(withReport(raw,{...history,artifact:'/home/example/check4f/artifact'}))
  const body=await text('app')
  for(const secret of secrets){
    const leaks=await evaluate(`[...document.querySelectorAll('.app *')].filter(e=>!e.children.length&&e.textContent.includes(${JSON.stringify(secret)})).map(e=>e.className)`)
    assert.deepEqual(leaks,[],'leak '+secret)
  }
  assert.equal(await text('xp-rows'),'Ask#1')
  assert.equal((await rowsOf()).length,6)
  assert.equal((await rowsOf()).pop(),'—|условие истинно')
  await open(withReport(report('match',1,{checks:[{row:'Ask#1',outcome:'https://x/y'}]})))
  assert.deepEqual(await rowsOf(),['Ask#1|исход не распознан'])
  await open(withReport(report('weird')))
  assert.equal(await text('xp-status'),'Сверка: Статус неизвестен: weird')
  assert.match(await text('xp-verdict'),/не распознан/)
  assert.equal(await text('xp-bounds'),'Отпечаток дерева в отчёте отсутствует. Точное совпадение дерева не проверено.')
  await open(withReport(report('match',1,{verification:{status:'match',scope:'after_state',proves_row:true}})))
  assert.match(await text('xp-bounds'),/противоречит формату/)
  await open(withReport({step:'1',side:'old'}))
  assert.equal(await text('xp-status'),'Отчёт отсутствует')
  assert.equal(await evaluate('document.querySelector(".xp-full").hidden'),true)
  await open(withReport({...report('match'),matched_rows:[],checks:'nope'}))
  assert.match(await text('xp-rows'),/не называет выбранной строки/)
  assert.match(await text('xp-checks'),/не известны/)

  // Live: report change, then loss, are announced and the previous report stays named.
  await open(withReport(report('match')),'live')
  const first=await text('xp-status')
  assert.equal(first,'Сверка: Совпадает')
  await wait(900)
  assert.equal(await text('xp-status'),first)
  assert.equal(await text('xp-live'),'')
  served.model=withReport(report('mismatch'))
  await until(async()=>/Расхождение/.test(await text('xp-status')),'change')
  assert.equal(await text('xp-change'),'Предыдущий отчёт: шаг 1 · сторона old · Совпадает')
  assert.match(await text('xp-live'),/^Отчёт разбора обновлён: шаг 1 · сторона old · Расхождение$/)
  served.model=withReport(report('partial',2))
  await until(async()=>/Сверено частично/.test(await text('xp-status')),'change 2')
  assert.match(await text('xp-change'),/^Предыдущий отчёт: шаг 1 .*Расхождение$/)
  assert.match(await text('xp-live'),/^Отчёт разбора обновлён: шаг 2 /)
  served.model=withReport(null)
  await until(async()=>/Отчёт отсутствует/.test(await text('xp-status')),'loss')
  assert.match(await text('xp-change'),/^Предыдущий отчёт: шаг 2 /)
  assert.equal(await text('xp-live'),'Отчёт разбора больше недоступен')
  assert.equal(await text('xp-rows'),'')
  assert.deepEqual(await rowsOf(),[])
  served.model=null
  await until(async()=>/Нет подтверждённой привязки/.test(await text('status')),'unbind')
  assert.equal(await text('xp-status'),'Отчёт отсутствует')
  assert.equal(await evaluate('document.querySelector(".xp-full").hidden'),true)
  assert.equal(await evaluate("document.querySelector('.canvas').childElementCount"),0)
  assert.equal(await evaluate("document.querySelector('.track').childElementCount"),0)
  assert.equal(await text('detail'),'')
  assert.equal(await text('xp-change'),'')
  await evaluate("window.changes=0;new MutationObserver(()=>window.changes++).observe(document.querySelector('.xp-live'),{childList:true})")
  await wait(920)
  assert.equal(await evaluate('window.changes'),0,'repeated loss announced twice')
  const historyA={...history,trace:'one',events:events.slice(0,2),state:'Review',step:1}
  served.model=withReport(null,historyA)
  await until(async()=>await text('number')==='2 / 2','restore')
  await evaluate("window.focusedEvent=document.querySelector('.track button');window.focusedEvent.focus()")
  served.model=withReport(null,{...history,trace:'one'})
  await until(async()=>await text('number')==='3 / 3','append')
  assert.equal(await evaluate("document.activeElement===document.querySelector('.track button')"),true,'append stole keyboard focus')
  await evaluate("document.querySelector('.track button').click()")
  assert.equal(await text('number'),'1 / 3')
  served.model=withReport(null,{...history,trace:'two'})
  await until(async()=>await text('number')==='3 / 3','new trace resets selection')
  assert.equal(await evaluate("document.querySelector('.track').contains(document.activeElement)"),false,'focus crossed trace')
  await evaluate("window.focusedEvent=document.querySelector('.track button');window.focusedEvent.focus()")
  const batch=[...events,...Array.from({length:60},()=>events[2])]
  served.model=withReport(null,{...history,trace:'two',events:batch})
  await until(async()=>await text('number')==='63 / 63','batch')
  assert.equal(await evaluate('document.activeElement.dataset.step'),'0')
  assert.equal(await evaluate('document.activeElement===window.focusedEvent'),true,'focused button was remounted')
  assert.ok(await evaluate("document.querySelectorAll('.track button').length<=26"))
  await enter('Enter')
  assert.equal(await text('number'),'1 / 63')
  await evaluate("document.querySelector('.event-no').value='64';document.querySelector('.jump').click()")
  assert.equal(await text('number'),'1 / 63')
  assert.match(await text('jump-error'),/1 до 63/)
  served.hold=true
  served.model=null
  await until(()=>!!served.release,'pending delivery before disposal')
  await evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
  served.hold=false
  served.release()
  await wait(900)
  assert.equal(await text('number'),'1 / 63','delivery after unmount')
  for(const tree of [machine,{...machine,history:undefined}]){
    await open(tree)
    assert.equal(await text('title'),'Retry')
    assert.equal(await text('number'),'')
    assert.ok(await evaluate("document.querySelector('.follow').disabled"))
  }
  console.log('Screen PASS',views,'views, no event binding, stable list, keyboard, absence, leaks, live change and loss')
  await call('Browser.close').catch(()=>{})
}catch(error){
  console.error('Screen FAIL',error.message)
  console.error(await evaluate('document.querySelector(".xp")?.textContent').catch(()=>'no panel'))
  process.exitCode=1
  child.kill()
}finally{
  server.closeAllConnections()
  server.close()
  await exited
  rmSync(profile,{recursive:true,force:true,maxRetries:3})
}
