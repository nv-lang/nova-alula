// Chromium UI contract test of /frozen. Intercept transport only, using the rendered App and pinned graph.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
const read=name=>readFileSync(new URL('./src/'+name,import.meta.url),'utf8')
const script='graph reader brief family timeview versions effects state diagnosis comparison guide trail paging screen'
  .split(' ').map(name=>read(name+'.js')).join('\n')
const html='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>'+
  read('screen.css')+'</style>'+read('shell.html')+'<script type="module">const live=true,initial=null;\n'+script+'</script>'
const generation='a'.repeat(64),next='b'.repeat(64),bytes=12345
// `snapshot` is permanent here: every packet carries it with a fixed size and an unchecked source.
const packet=(complete=false,extra={})=>({
  kind:'page',generation,start:complete?2:0,count:complete?3:2,complete,next:complete?'':next,
  snapshot:true,source_current:null,verified_bytes:bytes,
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
  },...extra
})
const opened=async tab=>{
  const note=tab.locator('.snapshot-note')
  await note.waitFor({state:'visible'})
  assert.match(await tab.locator('.mode').innerText(),/Снимок/)
  const text=await note.innerText()
  assert.match(text,/Актуальность не проверяется/)
  assert.ok(text.includes(String(bytes)),'note names the verified size')
}
const quiet=async (tab,tokens)=>{
  const before=tokens.length
  await tab.waitForTimeout(1700)
  assert.equal(tokens.length,before,'no polling')
}
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined})
try{
  for(const width of [360,1360]){
    // One tab per case: every case ends with its own route and its own tokens.
    const open=async answer=>{
      const tab=await browser.newPage({viewport:{width,height:800}})
      tab.setDefaultTimeout(6000)
      const errors=[],tokens=[]
      tab.on('pageerror',e=>errors.push(String(e)))
      await tab.route('**/*',async route=>{
        const req=route.request(),path=new URL(req.url()).pathname
        if(path==='/frozen')return route.fulfill({contentType:'text/html',body:html})
        if(path!=='/snapshot'){errors.push(path);return route.abort()}
        const token=req.headers()['x-viewer-page']||''
        tokens.push(token)
        return answer(route,token,tokens.length)
      })
      await tab.goto('http://127.0.0.1/frozen')
      return {tab,errors,tokens}
    }
    const finish=async({tab,errors,tokens})=>{
      assert.deepEqual(errors,[],'only /snapshot is requested')
      assert.equal(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'no horizontal scroll')
      await tab.close()
      console.log('PASS',width,tokens.join('|')||'-')
    }

    { // Open: note before and after the full history, no polling and no live endpoints after it.
      const gate=Promise.withResolvers(),second=Promise.withResolvers()
      const run=await open(async(route,token,number)=>{
        if(number===1)return route.fulfill({json:packet()})
        second.resolve()
        await gate.promise
        return route.fulfill({json:packet(true)}).catch(()=>{})
      })
      const {tab,tokens}=run
      await tab.locator('.page-code:text-is("event_accepted")').waitFor({state:'visible'})
      await Promise.race([second.promise,tab.waitForTimeout(6000)])
      await opened(tab)
      assert.equal(await tab.locator('.workspace').isVisible(),false)
      assert.doesNotMatch(await tab.locator('body').innerText(),/DO_NOT_SHOW|Done|Ask#1/)
      gate.resolve()
      await tab.locator('.number:text-is("3 / 3")').waitFor({state:'visible'})
      await opened(tab)
      assert.deepEqual(tokens,['',next])
      await quiet(tab,tokens)
      assert.deepEqual(tokens,['',next],'no request after complete')
      await finish(run)
    }

    for(const [name,change] of [
      ['wrong source_current',{source_current:'f'.repeat(64)}],
      ['changed verified_bytes',{verified_bytes:bytes+1}],
      ['null body','null']]){
      { // A broken second page clears the selection and the record and stops the network.
        const gate=Promise.withResolvers(),second=Promise.withResolvers()
        const run=await open(async(route,token,number)=>{
          if(number===1)return route.fulfill({json:packet()})
          second.resolve()
          await gate.promise
          return route.fulfill(change==='null'?{body:'null',contentType:'application/json'}:{json:packet(true,change)})
        })
        const {tab,tokens}=run
        await tab.locator('.page-prev').click()
        await tab.locator('.page-event-no').fill('2')
        await tab.locator('.page-code:text-is("machine_started")').waitFor({state:'visible'})
        await Promise.race([second.promise,tab.waitForTimeout(6000)])
        assert.deepEqual(tokens,['',next])
        gate.resolve()
        await tab.locator('.page-phase:has-text("Снимок недоступен")').waitFor({state:'visible'})
        assert.equal(await tab.locator('.page-code').innerText(),'')
        assert.equal(await tab.locator('.page-index').innerText(),'')
        assert.equal(await tab.locator('.page-event-no').inputValue(),'')
        assert.equal(await tab.locator('.workspace').isVisible(),false)
        await quiet(tab,tokens)
        assert.deepEqual(tokens,['',next],'no retry after '+name)
        await finish(run)
      }
    }

    { // 503: a repeat only by the explicit button, with the same token.
      const failed=Promise.withResolvers()
      const run=await open(async(route,token,number)=>{
        if(number===1)return route.fulfill({json:packet()})
        if(number===2){failed.resolve();return route.fulfill({status:503})}
        return route.fulfill({json:packet(true)})
      })
      const {tab,tokens}=run
      await tab.locator('.page-code:text-is("event_accepted")').waitFor({state:'visible'})
      await Promise.race([failed.promise,tab.waitForTimeout(6000)])
      await quiet(tab,tokens)
      assert.deepEqual(tokens,['',next],'503 is not repeated by itself')
      await tab.locator('.page-pause').click()
      await tab.locator('.number:text-is("3 / 3")').waitFor({state:'visible'})
      await opened(tab)
      assert.deepEqual(tokens,['',next,next],'repeat of the same token')
      await quiet(tab,tokens)
      assert.deepEqual(tokens,['',next,next])
      await finish(run)
    }

    { // Size is checked before any record is delivered. Never truncate or poll.
      const run=await open(route=>route.fulfill({status:413}))
      const {tab,tokens}=run
      await tab.locator('.page-phase:has-text("Снимок недоступен")').waitFor({state:'visible'})
      assert.match(await tab.locator('.page-phase').innerText(),/160 МиБ/)
      assert.equal(await tab.locator('.page-pause').isVisible(),false)
      await quiet(tab,tokens)
      assert.deepEqual(tokens,[''])
      await finish(run)
    }
    console.log('PASS',width,'frozen open, broken pages, 503 and 413')
  }
}finally{await browser.close()}
