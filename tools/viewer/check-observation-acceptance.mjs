// Independent black-box checks. Only synthetic files and this test's own loopback server.
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdtempSync,readFileSync,writeFileSync,readdirSync,rmSync,renameSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const [binary,port='41991',mode]=process.argv.slice(2)
assert.ok(binary,'usage: node tools/viewer/check-observation-acceptance.mjs VIEWER [PORT]')
assert.ok(mode===undefined||mode==='--api-only')
const origin='http://127.0.0.1:'+port
const root=mkdtempSync(join(tmpdir(),'obs-local-'))
const marker='PRIVATE_TEST_SENTINEL'
const projects=[{id:'east',name:'Восток'},{id:'west',name:'Запад'}]
const index={version:1,projects}
const sample=(id,mode='live',ago=0)=>({
  version:1,project:id,mode,sampled_at:Math.floor(Date.now()/1000)-ago,ttl:3600,
  scenarios:[{id:'review',name:'Review',machines:[{id:'audit',name:'Retry',revision:1}],
    runs:[{id:'shared',label:id==='east'?'Янтарь':'Океан',machine:'audit',status:'waiting',
      stage:'Review',detail:id==='east'?'AmberDetail':'OceanDetail',
      metrics:[{name:'Queued',value:id==='east'?17:29}],
      events:[{seq:1,label:'Seen',at:1700000000}]}]}]
})
function put(name,value){
  // Non-public fields at every level must be dropped before serialization.
  const data=JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)
    ?{...v,private_note:marker,raw_input:marker}:v)
  writeFileSync(join(root,name+'.json'),data)
}
function files(){
  return readdirSync(root).sort().map(name=>[name,readFileSync(join(root,name),'utf8')])
}
async function get(path,status=200){
  const res=await fetch(origin+path,{signal:AbortSignal.timeout(6000),redirect:'manual'})
  assert.equal(res.status,status,path)
  const text=await res.text()
  assert.ok(!text.includes(marker)&&!text.includes(root),'unexpected private fields in '+path)
  return text
}
const json=async path=>JSON.parse(await get(path))
const machine=id=>'/machine/'+id+'/review/audit'
const tree=JSON.parse(readFileSync(new URL('../../examples/retry.alula.json',import.meta.url)))
const treePath=join(root,'east.review.audit.alula.json')
const writeTree=data=>writeFileSync(treePath,JSON.stringify({...data,private_note:marker}))
async function checkApi(){
  const east=sample('east'),west=sample('west','snapshot')
  put('east',east)
  put('west',west)
  const before=files()
  assert.deepEqual(await json('/catalog'),index)
  assert.deepEqual(await Promise.all(['/observe/east','/observe/west'].map(json)),[east,west])
  await get('/observe/other',404)
  assert.match(await get(machine('east')),/Retry/)
  await get(machine('west'),404)
  assert.deepEqual(files(),before,'reading changed a source')
  for(const mismatch of [{machine:'retry'},{revision:2},{revision:'1'},{revision:undefined},{revision:1.5}]){
    writeTree({...tree,...mismatch})
    await get(machine('east'),404)
  }
  writeTree(tree)
  const invalid=structuredClone(east)
  invalid.scenarios[0].runs[0].detail='one\u0085two'
  put('east',invalid)
  assert.equal(await json('/observe/east'),null,'control character in a public label')
  assert.deepEqual(await json('/observe/west'),west)
  put('east',west)
  assert.equal(await json('/observe/east'),null,'file belongs to the other project')
  await get(machine('east'),404)
  assert.deepEqual(await json('/observe/west'),west)
  renameSync(join(root,'east.json'),join(root,'east.off'))
  assert.equal(await json('/observe/east'),null)
  assert.deepEqual(await json('/observe/west'),west)
  assert.deepEqual(await json('/catalog'),index)
  renameSync(join(root,'east.off'),join(root,'east.json'))
  put('east',east)
  put('index',{...index,projects:[projects[1]]})
  await get('/observe/east',404)
  await get(machine('east'),404)
  assert.deepEqual(await json('/observe/west'),west)
  put('index',{...index,projects:[...projects,projects[0]]})
  assert.equal(await json('/catalog'),null)
  await get(machine('east'),404)
  put('index',index)
  assert.deepEqual(files(),before)
  console.log('PASS public projection, independent availability, identity, tree binding, catalog removal')
}
let server,browser,closed
try{
  put('index',index)
  put('east',sample('east'))
  put('west',sample('west'))
  writeTree(tree)
  server=spawn(resolve(binary),[root,'--observe',port],{cwd:root,stdio:['ignore','pipe','inherit']})
  closed=once(server,'close')
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),origin+'/')
  await checkApi()
  if(!mode){
    const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
    browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined})
    for(const width of [360,1360])await checkTab(width)
  }
}finally{
  await browser?.close()
  if(server?.pid&&server.exitCode===null&&server.signalCode===null){server.kill();await closed}
  rmSync(root,{recursive:true})
}

async function checkTab(width){
  const tab=await browser.newPage({viewport:{width,height:800}})
  tab.setDefaultTimeout(6000)
  const errors=[]
  tab.on('pageerror',e=>errors.push(String(e)))
  // No external calls. Inject a network failure at one source only.
  let unavailable=false
  await tab.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url())
    if(req.method()!=='GET'||url.origin!==origin){
      errors.push('unexpected request')
      return route.abort()
    }
    if(unavailable&&url.pathname==='/observe/west')return route.abort('failed')
    return route.continue()
  })
  // Hold a fully received response in the tab so cancelling an in-flight HTTP
  // request alone cannot make the cross-project test pass.
  await tab.addInitScript(()=>{
    const request=window.fetch.bind(window)
    let release
    window.late={armed:false,held:false,done:false,resume:()=>release()}
    window.fetch=async(...args)=>{
      const response=await request(...args)
      if(!window.late.armed||new URL(response.url).pathname!=='/observe/east')return response
      window.late.armed=false
      const copy=new Response(await response.text(),{status:response.status,headers:response.headers})
      await new Promise(resolve=>{release=resolve;window.late.held=true})
      window.late.done=true
      return copy
    }
  })
  const content=tab.locator('#content')
  const visible=text=>content.getByText(text,{exact:false}).first().waitFor({state:'visible'})
  const refresh=()=>tab.locator('#refresh').press('Enter')
  const display=()=>tab.locator('body').innerText()
  const west=()=>tab.locator('#projects a').filter({hasText:'Запад'}).press('Enter')
  const select=async id=>{
    await tab.evaluate(name=>{location.hash=name+'/review/shared'},id)
    await visible(id==='west'?'OceanDetail':'AmberDetail')
  }
  put('east',sample('east'))
  put('west',sample('west'))
  try{
    await tab.goto(origin+'/#east/review/shared')
    await visible('AmberDetail')
    assert.doesNotMatch(await display(),/OceanDetail|PRIVATE_TEST_SENTINEL/)
    await tab.evaluate(()=>{window.late.armed=true})
    await refresh()
    await tab.waitForFunction(()=>window.late.held)
    await west()
    await visible('Океан')
    await select('west')
    await tab.evaluate(()=>{
      window.mixed=false
      const watch=new MutationObserver(()=>{
        if(document.querySelector('#content').textContent.includes('AmberDetail'))window.mixed=true
      })
      window.late.watch=watch
      watch.observe(document.body,{subtree:true,childList:true,characterData:true})
      window.late.resume()
    })
    await tab.waitForFunction(()=>window.late.done)
    await tab.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))))
    assert.equal(await tab.evaluate(()=>window.mixed),false)
    await visible('OceanDetail')
    assert.doesNotMatch(await display(),/AmberDetail|PRIVATE_TEST_SENTINEL/)
    assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
    await tab.evaluate(()=>window.late.watch.disconnect())
    await checkDiagnosis(tab,refresh)
    await checkFreshness({tab,refresh,visible,display,select,disconnect:v=>{unavailable=v}})
    await checkCards(tab)
    assert.deepEqual(errors,[])
    console.log('PASS',width,'card hover, click, Enter, back focus, keyboard project switch, late response, source loss, recovery and freshness')
  }finally{await tab.close()}
}

async function checkFreshness({tab,refresh,visible,display,select,disconnect}){
  const current=tab.locator('#projects [aria-current=page]')
  assert.match(await current.innerText(),/Запад/)
  const freshness=value=>tab.waitForFunction(expected=>
    document.querySelector('#connection')?.dataset.freshness===expected, value)
  const status=async pattern=>{
    await tab.waitForFunction(source=>{
      const text=['#connection','#projects [aria-current=page]','#content']
        .map(id=>document.querySelector(id)?.innerText||'').join(' ')
      return new RegExp(source,'i').test(text)
    },pattern.source)
  }
  async function replace(data,label){
    data.scenarios[0].runs[0].detail=label
    data.scenarios[0].runs[0].status='running'
    put('west',data)
    await refresh()
    await visible(label)
  }
  await replace({...sample('west'),ttl:2},'ShortValidity')
  await freshness('fresh')
  await visible('Идёт')
  await freshness('stale')
  await visible('Выполнялся на момент записи')
  await status(/устар|просроч/)
  await replace(sample('west','live',-600),'FutureSample')
  await freshness('stale')
  await visible('Выполнялся на момент записи')
  await status(/будущ|вперед|вперёд|устар/)
  await replace(sample('west','snapshot'),'FrozenSample')
  await status(/снимок/)
  await visible('Выполнялся на момент записи')
  await replace(sample('west','manual'),'ManualSample')
  await status(/вручную|ручн/)
  put('east',{...sample('east'),ttl:2})
  disconnect(true)
  await refresh()
  await freshness('missing')
  await status(/недоступ|нет связи|потеря|ошибка связи/)
  const east=tab.locator('#projects a[href="#east"]')
  await east.and(tab.locator('[data-availability=fresh]')).waitFor()
  await east.and(tab.locator('[data-availability=stale]')).waitFor()
  for(const [link,expected] of [[east,/устар/],[current,/недоступ/]]){
    const label=await link.evaluate(a=>a.innerText+' '+getComputedStyle(a,'::after').content)
    assert.match(label,expected,'availability should be visible without hover')
  }
  assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  assert.equal(await tab.locator('#connection').getAttribute('data-freshness'),'missing')
  await select('east')
  assert.doesNotMatch(await display(),/ManualSample/)
  disconnect(false)
  const recovered=sample('west')
  recovered.scenarios[0].runs[0].detail='RecoveredDetail'
  put('west',recovered)
  await tab.evaluate(()=>{location.hash='west/review/shared'})
  await refresh()
  await visible('RecoveredDetail')
  await freshness('fresh')
  assert.match(await current.innerText(),/Запад/)
  assert.doesNotMatch(await display(),/ManualSample|AmberDetail|PRIVATE_TEST_SENTINEL/)
  put('index',{...index,projects:[projects[0]]})
  try{
    await refresh()
    await tab.locator('#projects a[href="#west"]').waitFor({state:'detached'})
    await freshness('missing')
    assert.doesNotMatch(await display(),/RecoveredDetail|Океан/)
    assert.equal(await tab.locator('#content').innerText(),'')
  }finally{put('index',index)}
}

async function checkDiagnosis(tab,refresh){
  const source=sample('west','live',4000)
  const run=source.scenarios[0].runs[0]
  run.stage='QuotaWait'
  run.metrics=[{name:'Passes',value:0},{name:'Queued',value:27}]
  // Wall clock went backwards. Sequence still defines the last reported event.
  run.events.push({seq:7,label:'QuotaCheck',state:'Paused',at:1699999900})
  put('west',source)
  await refresh()
  const box=tab.locator('#content .surface')
  await box.getByText('QuotaWait',{exact:true}).waitFor()
  await tab.getByRole('button',{name:'Диагностика',exact:true}).press('Enter')
  const text=await box.innerText()
  assert.match(text,/QuotaWait/)
  assert.match(text,/Passes\D*0\b/)
  assert.match(text,/Queued\D*27\b/)
  assert.match(text,/Последнее событие №7.*QuotaCheck.*Paused/)
  assert.match(text,/01:11:40 МСК/)
  assert.match(text,/Причина не указана/)
  assert.equal(await tab.locator('#connection').getAttribute('data-freshness'),'stale')
  assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  run.events=[]
  run.stage='AwaitProfile'
  run.metrics=[]
  put('west',source)
  await refresh()
  await box.getByText(/AwaitProfile/).first().waitFor()
  assert.doesNotMatch(await box.innerText(),/МСК|QuotaCheck|Passes|Queued/)
  await tab.getByRole('button',{name:'Обзор',exact:true}).press('Enter')
}

async function checkCards(tab){
  const source=sample('east')
  const runs=source.scenarios[0].runs
  runs.push({...runs[0],id:'second',label:'Second',detail:'SecondDetail'})
  put('east',source)
  await tab.goto(origin+'/#east/review')
  await tab.reload()
  const cards=tab.locator('#content .grid a')
  await cards.nth(1).waitFor()
  const style=a=>a.evaluate(node=>{
    const css=getComputedStyle(node)
    return [css.backgroundColor,css.borderColor,css.boxShadow,css.transform]
  })
  for(const i of [0,1]){
    const card=cards.nth(i)
    await tab.mouse.move(0,0)
    const normal=await style(card)
    await card.hover()
    assert.notDeepEqual(await style(card),normal,'no hover feedback for card '+i)
    const url=origin+'/#east/review/'+runs[i].id+'/execution'
    if(i===0)await card.locator('strong').click()
    else await card.press('Enter')
    await tab.waitForURL(url)
    await tab.locator('.surface').getByText(runs[i].detail,{exact:true}).waitFor()
    await tab.locator('.tabs [data-focus=execution][aria-pressed=true]').waitFor()
    if(i===1){
      await tab.reload()
      await tab.locator('.tabs [data-focus=execution][aria-pressed=true]').waitFor()
      await tab.getByRole('button',{name:'Диагностика',exact:true}).press('Enter')
      await tab.waitForURL(url.replace('/execution','/diagnosis'))
    }
    await tab.goBack()
    await tab.waitForURL(origin+'/#east/review')
    await card.waitFor()
    await tab.waitForFunction(index=>document.querySelectorAll('#content .grid a')[index]===document.activeElement,i)
    assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  }
  await tab.locator('.graph-link').press('Enter')
  await tab.locator('.surface a[href="/machine/east/review/audit"]').waitFor()
}
