// Run from the repository root with CLI and viewer. Only the local test timer is executed.
import assert from 'node:assert/strict'
import {spawn,execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {copyFileSync,mkdtempSync,readFileSync,rmSync,readdirSync} from 'node:fs'
import {createInterface} from 'node:readline'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
const [cli,viewer]=process.argv.slice(2).map(p=>resolve(p))
const root=mkdtempSync(join(tmpdir(),'continuation-'))
const dir=join(root,'.alula','test195')
const fixture=resolve('probes/deadline')
const capture=()=>readdirSync(dir).sort().map(f=>[f,readFileSync(join(dir,f))])
let browser,server
try{
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  const run=(...args)=>execFileSync(cli,args,{cwd:root,timeout:60000})
  run('prepare',join(fixture,'deadline.alula.md'),'--id','test195','--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json')
  run('resume','test195')
  const before=capture()
  server=spawn(process.execPath,['tools/viewer/rehearse.mjs',cli,viewer,'--from',dir],{stdio:['ignore','pipe','inherit']})
  const [url]=await once(createInterface({input:server.stdout}),'line',{signal:AbortSignal.timeout(15000)})
  browser=await chromium.launch({executablePath:process.env.CHROMIUM})
  for(const width of [360,1360]){
    const p=await browser.newPage({viewport:{width,height:820}})
    p.setDefaultTimeout(5000)
    const errors=[]
    p.on('pageerror',e=>errors.push(String(e)))
    p.on('request',r=>{if(![url,url+'rehearsal-editor.mjs',url+'inspect'].includes(r.url()))errors.push(r.url())})
    const el=css=>p.locator(css)
    const enter=css=>el(css).press('Enter')
    await p.goto(url)
    await enter('.fork-jump')
    const point=await el('.number').innerText()
    assert.match(await el('.fork-note').innerText(),/шаг 3 · Wait · версия 1/)
    await enter('.fork-open')
    const fields=el('.rh-list fieldset')
    await fields.getByLabel('Имя события').fill('answer')
    await fields.getByLabel('Идентификатор запроса',{exact:false}).fill('timer-1')
    await fields.getByLabel('Данные события').fill('PRIVATE_CONTINUATION')
    const submit=async(side,kind)=>{
      await fields.locator('select').selectOption(kind)
      await fields.getByLabel('Имя события').fill(kind==='answered'?'answer':'failure')
      const response=p.waitForResponse(url+'inspect')
      await p.getByRole('button',{name:'Рассчитать '+side,exact:true}).click()
      const r=await response
      assert.equal(r.status(),200)
      assert.doesNotMatch(await r.text(),/PRIVATE_CONTINUATION|\$record/)
    }
    await submit('A','answered')
    await submit('B','refused')
    await el('.branch-result[data-kind=different]').waitFor()
    assert.match(await el('.branch-side[data-side=a]').innerText(),/Wait#1/)
    assert.match(await el('.branch-side[data-side=b]').innerText(),/Wait#2/)
    await p.getByRole('button',{name:'Взять за A пересчёт журнала'}).click()
    await p.getByText('A восстановлен по принятым событиям.',{exact:false}).waitFor()
    assert.match(await el('.branch-side[data-side=a]').innerText(),/Пересчёт журнала/)
    assert.equal(await el('.number').innerText(),point)
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await enter('.fork-close')
    assert.ok(await el('.fork-open').evaluate(e=>e===document.activeElement))
    assert.equal(await el('.number').innerText(),point)
    await enter('.fork-open')
    await fields.waitFor()
    assert.equal(await fields.getByLabel('Данные события').inputValue(),'')
    // A reply in flight belongs only to its original editor, even at the same cursor.
    await p.evaluate(()=>{
      const previous=window.fetch
      window.fetch=async(...args)=>{
        const response=await previous(...args)
        await new Promise(resolve=>{window.releaseReply=resolve})
        return response
      }
    })
    await p.getByRole('button',{name:'Взять за A пересчёт журнала'}).click()
    await p.waitForFunction(()=>!!window.releaseReply)
    await enter('.forward')
    assert.equal(await fields.count(),0)
    await enter('.fork-jump')
    await enter('.fork-open')
    await fields.waitFor()
    await p.evaluate(()=>window.releaseReply())
    await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
    assert.equal(await el('.rh-status').innerText(),'')
    assert.equal(await el('.branch-result').count(),0)
    await enter('.forward')
    assert.equal(await fields.count(),0)
    assert.deepEqual(errors,[])
    await p.close()
    assert.deepEqual(capture(),before)
    console.log('PASS',width,'step 3, A/B, focus, reset, immutable instance')
  }
}finally{
  await browser?.close()
  if(server&&server.exitCode===null){const done=once(server,'exit');server.kill();await done}
  rmSync(root,{recursive:true,force:true})
}
