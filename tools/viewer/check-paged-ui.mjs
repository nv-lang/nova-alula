// Chromium UI contract test. Intercept transport only, using the rendered App and pinned graph.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
const read=name=>readFileSync(new URL('./src/'+name,import.meta.url),'utf8')
const script='graph reader brief family timeview versions effects state diagnosis comparison guide trail paging screen'
  .split(' ').map(name=>read(name+'.js')).join('\n')
const html='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>'+
  read('screen.css')+'</style>'+read('shell.html')+'<script type="module">const live=true,initial=null;\n'+script+'</script>'
const generation='a'.repeat(64),next='b'.repeat(64)
const packet=(complete=false)=>({
  kind:'page',generation,start:complete?2:0,count:complete?3:2,complete,next:complete?'':next,
  model:{
    meta:{alula_version:'0.1',revision:'r',machine:'Retry',initial:'Ask'},
    states:[{node:{name:'Ask'},rows:[{n:1,to:'Done',event:'ok',state:'Ask'}],accept:[]},
      {node:{name:'Done'},rows:[],accept:[]}],
    common:[],ends:[],explanation:null,
    history:{trace:'c'.repeat(64),artifact:'d'.repeat(64),contract:'e'.repeat(64),state:'Done',step:2,
      taken:complete?['Ask#1']:[],journal:[],events:complete?
        [{code:'machine_finished',record:{state:'Done',step:2}}]:
        [{code:'machine_started',record:{state:'Ask',step:0}},
         {code:'event_accepted',record:{state:'Ask',step:1,params:'DO_NOT_SHOW'}}]}
  }
})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined})
try{
  for(const width of [360,1360]){
    const tab=await browser.newPage({viewport:{width,height:800}})
    tab.setDefaultTimeout(6000)
    const errors=[],tokens=[]
    tab.on('pageerror',e=>errors.push(String(e)))
    const gate=Promise.withResolvers(),pending=Promise.withResolvers()
    const lastPage=Promise.withResolvers(),more='f'.repeat(64)
    let last=false
    await tab.route('**/*',async route=>{
      const req=route.request(),path=new URL(req.url()).pathname
      if(path==='/paged')return route.fulfill({contentType:'text/html',body:html})
      if(path!=='/page'){errors.push(path);return route.abort()}
      tokens.push(req.headers()['x-viewer-page']||'')
      if(tokens.length===1)return route.fulfill({json:packet()})
      if(tokens.length===2){
        pending.resolve()
        await gate.promise
        return route.fulfill({json:packet(true)}).catch(()=>{})
      }
      if(tokens.length===3)return route.fulfill({status:503})
      if(tokens.length===4){
        const middle=packet()
        middle.model.history.events=Array.from({length:25},()=>({code:'progress',record:{state:'Ask',step:1}}))
        return route.fulfill({json:{...middle,start:2,count:27,next:more}})
      }
      if(tokens.length===5){
        await lastPage.promise
        return route.fulfill({json:{...packet(true),start:27,count:28}})
      }
      if(tokens.length===6)return route.fulfill({json:{kind:'unchanged',generation}})
      last=true
      return route.fulfill({body:'null',contentType:'application/json'})
    })
    await tab.goto('http://127.0.0.1/paged')
    const visible=selector=>tab.locator(selector).waitFor({state:'visible'})
    await visible('.page-code:text-is("event_accepted")')
    await Promise.race([pending.promise,tab.waitForTimeout(6000)])
    assert.equal(tokens.length,2)
    assert.equal(await tab.locator('.workspace').isVisible(),false)
    assert.doesNotMatch(await tab.locator('body').innerText(),/DO_NOT_SHOW|Done|Ask#1/)
    assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
    await tab.locator('.page-pause').press('Enter')
    gate.resolve()
    await tab.locator('.page-prev').press('Enter')
    await visible('.page-code:text-is("machine_started")')
    const input=tab.locator('.page-event-no')
    const held=await tab.locator('.page-detail p').first().elementHandle()
    for(const invalid of ['0','3','2.0','+1','9007199254740993']){
      await input.fill(invalid)
      await input.press('Enter')
      assert.equal(await input.getAttribute('aria-invalid'),'true')
      assert.equal(await tab.locator('.page-index').innerText(),'№1')
      assert.ok(await held.evaluate(e=>e.isConnected))
    }
    await input.fill('2')
    await input.press('Enter')
    assert.equal(await input.getAttribute('aria-invalid'),null)
    await visible('.page-code:text-is("event_accepted")')
    await input.fill('1')
    await tab.locator('.page-jump').click()
    await visible('.page-code:text-is("machine_started")')
    await input.fill('2')
    const firstLine=await tab.locator('.page-detail p').first().elementHandle()
    await tab.locator('.page-pause').press('Enter')
    await visible('.page-phase:has-text("Нет ответа")')
    assert.ok(await firstLine.evaluate(e=>e.isConnected),'retry recreated the selected record')
    await input.focus()
    await visible('.page-count:has-text("27")')
    assert.ok(await firstLine.evaluate(e=>e.isConnected),'new page recreated the selected record')
    assert.equal(await input.inputValue(),'2')
    assert.equal(await tab.locator('.page-index').innerText(),'№1')
    lastPage.resolve()
    await visible('.number:text-is("1 / 28")')
    const fullInput=tab.locator('.event-no')
    assert.equal(await fullInput.inputValue(),'2')
    assert.ok(await fullInput.evaluate(e=>document.activeElement===e))
    await fullInput.press('Enter')
    await visible('.number:text-is("2 / 28")')
    await visible('.page-phase:has-text("Привязка")')
    assert.ok(last)
    assert.equal(await input.inputValue(),'')
    assert.equal(await tab.locator('.canvas svg,.track button').count(),0)
    assert.doesNotMatch(await tab.locator('body').innerText(),/machine_started|Done|Ask#1/)
    assert.deepEqual(tokens.slice(0,7),['',next,next,next,more,generation,generation])
    await visible('.page-pause:text-is("Начать заново")')
    assert.equal(tokens.length,9)
    await tab.waitForTimeout(1600)
    assert.equal(tokens.length,9)
    assert.deepEqual(errors,[])
    await tab.close()
    console.log('PASS',width,'pause, delayed reply, retry, selection, unchanged and clear')
  }
}finally{await browser.close()}
