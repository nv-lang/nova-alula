import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {copyFileSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const [cli, viewer] = process.argv.slice(2).map(p => resolve(p))
assert.ok(viewer, 'node tools/viewer/check-branch-acceptance.mjs CLI VIEWER')
const dir = mkdtempSync(join(tmpdir(), 'branch-check-'))
const file = name => join(dir, name)
const snapshot = () => readdirSync(dir).sort().map(name => [name, readFileSync(file(name))])
const args = [resolve('tools/viewer/simulate.mjs'), cli, viewer, file('tree.json'), file('cases.json')]
const run = () => spawnSync(process.execPath, args, {
  cwd:dir, encoding:'utf8', timeout:60000, maxBuffer:16*1024*1024
})
let browser
try {
  for (const name of ['registry.md','journal.md']) copyFileSync('examples/'+name, file(name))
  const tree = JSON.parse(readFileSync('examples/retry.alula.json','utf8'))
  // Same target, transition and orders. Only the matched rule distinguishes the two paths.
  const rows = tree.states.find(s => s.name === 'Review').rows
  const i = rows.findIndex(r => r.event.name === 'again')
  rows[i] = {...rows.find(r => r.event.name === 'accept'), n:rows[i].n, event:rows[i].event}
  writeFileSync(file('tree.json'), JSON.stringify(tree))
  const reply = {kind:'answered',name:'answer',request:'agent-1',input:'PRIVATE_REPLY_195'}
  const signal = name => ({kind:'input', name, input:'{}'})
  const a = {title:'Alpha', events:[reply,signal('again')]}
  const b = {title:'Beta', events:[reply,signal('accept')]}
  writeFileSync(file('cases.json'), JSON.stringify([a,{...b,events:[...b.events,signal('reject')]}]))
  const refused = run()
  assert.equal(refused.status,1)
  assert.match(refused.stderr,/Event after finish/)
  assert.equal(refused.stdout,'')
  writeFileSync(file('cases.json'), JSON.stringify([a,b,{title:'Short',events:[reply]},{...a,title:'Twin'}]))
  const before = snapshot()
  const result = run()
  assert.equal(result.status,0,result.stderr)
  assert.deepEqual(snapshot(),before)
  assert.ok(!result.stdout.includes(reply.input))
  const data = JSON.parse(result.stdout.match(/id="simulation-cases">([^<]+)<\/script>/)[1])
  const [left,right] = data.map(c => c.steps)
  assert.deepEqual(left[2].rows,['Review#2','end:Accepted#1'])
  assert.deepEqual(right[2].rows,['Review#3','end:Accepted#1'])
  assert.equal(left[2].to,'Accepted')
  assert.deepEqual(left,[...right.slice(0,2),{...right[2],rows:left[2].rows}])
  console.log('PASS real inspect, rows only, redaction, refusal after finish')
  const path = file('offline.html')
  writeFileSync(path,result.stdout)
  const saved = snapshot()
  const url = pathToFileURL(path).href
  const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
  browser = await chromium.launch({executablePath:process.env.CHROMIUM})
  for (const width of [360,1360]) {
    const context = await browser.newContext({viewport:{width,height:820},serviceWorkers:'block'})
    const leaks = []
    context.on('request', r => { if (r.url() !== url) leaks.push(r.url()) })
    await context.route('**/*', route => route.request().url() === url ? route.continue() : route.abort())
    await context.addInitScript(() => {
      window.writes = []
      for (const [obj, method] of [[Storage.prototype,'setItem'],[Storage.prototype,'clear'],
        [Storage.prototype,'removeItem'],[IDBFactory.prototype,'open'],[IDBFactory.prototype,'deleteDatabase'],
        [Navigator.prototype,'sendBeacon'],[window,'fetch'],[XMLHttpRequest.prototype,'send']]) {
        obj[method] = () => { window.writes.push(method); throw Error(method) }
      }
    })
    const page = await context.newPage()
    page.setDefaultTimeout(4000)
    page.on('pageerror', err => leaks.push(err.message))
    page.on('download', () => leaks.push('download'))
    page.on('websocket', () => leaks.push('websocket'))
    await page.goto(url)
    const el = selector => page.locator(selector)
    const check = async (kind,index) => {
      assert.equal(await el('.branch-result').getAttribute('data-kind'),kind)
      assert.equal(await el('.branch-result').getAttribute('data-index'),String(index))
    }
    const cursor = async n => assert.equal(await el('.branch-position').getAttribute('data-index'),String(n))
    const choose = n => el('select.branch-b').selectOption(String(n))
    await el('.sim-buttons button').first().click()
    assert.ok(await el('.branch-history').evaluate(d => d.open))
    await choose(3)
    await check('equal',3)
    await el('.branch-next').click()
    await cursor(1)
    assert.deepEqual(await el('.branch-option').allTextContents(),['Beta'])
    await el('.branch-option').press('Enter')
    assert.equal(await el('.branch-b').inputValue(),'1')
    await cursor(2)
    assert.equal(await el('.branch-option').count(),0)
    await el('.branch-prev').click()
    await check('different',2)
    await el('.branch-first').click()
    await cursor(2)
    const side = id => el('.branch-side[data-side="'+id+'"]')
    const pair = async (x,y) => {
      assert.ok((await side('a').innerText()).includes('Review#'+x))
      assert.ok((await side('b').innerText()).includes('Review#'+y))
    }
    await pair(2,3)
    for (const [id,n] of [['a',2],['b',3],['b',3]]) {
      const rule = 'Правило Review#'+n
      await side(id).getByRole('button',{name:rule,exact:true}).press('Enter')
      assert.equal(await el('.edge-summary small').textContent(),rule)
      assert.ok(await page.evaluate(() => document.activeElement.matches('.edge-summary h2')))
      await cursor(2)
    }
    assert.equal(await el('.branch-changed').count(),2)
    assert.ok((await side('a').locator('.branch-changed').innerText()).includes('Review#2'))
    assert.ok((await side('b').locator('.branch-changed').innerText()).includes('Review#3'))
    await el('.branch-swap').click()
    await check('different',2)
    await pair(3,2)
    await el('.branch-prev').click()
    await cursor(1)
    await side('a').locator('.branch-show').click()
    assert.equal(await el('.detail h2').textContent(),'Review')
    await el('.branch-next').click()
    await cursor(2)
    await side('b').locator('.branch-show').click()
    assert.equal(await el('.detail h2').textContent(),'Accepted')
    await el('.branch-swap').click()
    await choose(2)
    await check('prefix',2)
    await el('.branch-first').click()
    await cursor(2)
    assert.equal(await side('b').locator('.branch-show').count(),0)
    assert.equal(await side('a').locator('.branch-show').count(),1)
    await choose(3)
    await check('equal',3)
    assert.ok(await el('.branch-first').isDisabled())
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    assert.deepEqual(await page.evaluate(() => [window.writes,localStorage.length,sessionStorage.length]),[[],0,0])
    await context.close()
    assert.deepEqual(leaks,[])
    assert.deepEqual(snapshot(),saved)
    console.log('PASS',width,'rows, swap, cursor, prefix, equal, offline, storage and files')
  }
} finally {
  await browser?.close()
  rmSync(dir,{recursive:true,force:true})
}
