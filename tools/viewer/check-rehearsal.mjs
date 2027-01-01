import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {copyFileSync,mkdtempSync,readFileSync,rmSync,writeFileSync,readdirSync} from 'node:fs'
import {createInterface} from 'node:readline'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const [cli,viewer] = process.argv.slice(2).map(p=>resolve(p))
const root = mkdtempSync(join(tmpdir(),'rh-check-'))
const machine = join(root,'retry.alula.json')
const snapshot = () => readdirSync(root).sort().map(name => [name,readFileSync(join(root,name))])
let browser, server
try {
  for (const name of ['registry.md','journal.md','retry.alula.json']) copyFileSync('examples/'+name,join(root,name))
  const before = snapshot()
  server = spawn(process.execPath,['tools/viewer/rehearse.mjs',cli,viewer,machine],{stdio:['ignore','pipe','inherit']})
  const [url] = await once(createInterface({input:server.stdout}),'line',{signal:AbortSignal.timeout(10000)})
  assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/)
  assert.deepEqual(snapshot(),before)
  writeFileSync(machine,'changed after startup')
  const changed = snapshot()
  assert.equal((await fetch(url+'inspect',{method:'POST',body:'{}'})).status,403)
  const html = await (await fetch(url)).text()
  const [,key] = html.match(/id="simulation-cases"[^>]*data-key="([a-f0-9]{64})"/)
  const headers = {origin:new URL(url).origin,'x-rehearsal':key,'content-type':'application/json'}
  const post = (body,override={}) => fetch(url+'inspect',{method:'POST',headers:{...headers,...override},body})
  assert.equal((await post('{}',{origin:'null'})).status,403)
  assert.equal((await post('{}',{'x-rehearsal':key+'0'})).status,403)
  assert.equal((await post('{}',{'content-type':'text/plain'})).status,403)
  assert.equal((await post(' '.repeat(128*1024+1))).status,413)
  for (const body of [Buffer.from([0xff]),JSON.stringify({title:'A',machine:'other.json'})]) {
    const invalid = await post(body)
    assert.equal(invalid.status,422)
    assert.deepEqual(await invalid.json(),{step:null})
  }
  assert.equal((await fetch(url+'events')).status,404)
  browser = await chromium.launch({executablePath:process.env.CHROMIUM})
  for (const width of [360,1360]) {
    const p = await browser.newPage({viewport:{width,height:820}})
    p.setDefaultTimeout(6000)
    const errors = []
    p.on('pageerror',e=>errors.push(e.message))
    p.on('request',r=>{if(!r.url().startsWith(url)) errors.push(r.url())})
    await p.goto(url)
    const click = name=>p.getByRole('button',{name,exact:true}).click()
    const run = async slot=>{
      const response = p.waitForResponse(url+'inspect')
      await click('Рассчитать '+slot)
      const r = await response
      assert.ok(!(await r.text()).includes('PRIVATE_195'))
      await p.waitForFunction(()=>!document.querySelector('.rehearsal').disabled)
      return r.status()
    }
    await click('Добавить событие')
    const fields = p.locator('.rh-list fieldset')
    await fields.first().locator('select').selectOption('answered')
    await fields.first().getByLabel('Имя события').fill('answer')
    await fields.first().getByLabel(/Идентификатор/).fill('agent-1')
    await fields.first().locator('textarea').fill('PRIVATE_195')
    await click('Добавить событие')
    await fields.nth(1).getByLabel('Имя события').fill('accept')
    assert.equal(await run('A'),200)
    assert.match(await p.locator('.sim-answer').textContent(),/Accepted/)
    await fields.nth(1).getByLabel('Имя события').fill('reject')
    assert.equal(await run('B'),200)
    const result = p.locator('.branch-result')
    assert.equal(await result.getAttribute('data-index'),'2')
    assert.equal(await result.getAttribute('data-kind'),'different')
    await p.locator('.branch-first').click()
    assert.match(await p.locator('[data-side=b].branch-side').innerText(),/Review#4/)
    await click('Добавить событие')
    await fields.last().getByLabel('Имя события').fill('accept')
    assert.equal(await run('B'),422)
    assert.match(await p.locator('.rh-status').innerText(),/шаг 4/)
    assert.match(await p.locator('[data-side=b].branch-side').innerText(),/Review#4/)
    await click('Вернуть ввод A')
    assert.equal(await fields.count(),2)
    assert.equal(await fields.last().getByLabel('Имя события').inputValue(),'accept')
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    assert.deepEqual(errors,[])
    await p.reload()
    await p.locator('.rehearsal').waitFor()
    assert.equal(await fields.count(),0)
    assert.equal(await result.count(),0)
    await p.close()
    assert.deepEqual(snapshot(),changed)
    console.log('PASS',width,'independent inputs, locked machine, finish, restore, reload')
  }
} finally {
  await browser?.close()
  if(server && server.exitCode===null && !server.signalCode) {
    const done = once(server,'exit')
    server.kill()
    await done
  }
  rmSync(root,{recursive:true,force:true})
}
