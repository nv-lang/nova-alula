import assert from 'node:assert/strict'
import {execFileSync, spawnSync} from 'node:child_process'
import {mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {openBrowser} from './browser.mjs'

const [cli, viewer] = process.argv.slice(2).map(p => resolve(p))
const root = mkdtempSync(join(tmpdir(), 'sim-check-'))
let browser
try {
  const cases = join(root, 'cases.json')
  const file = join(root, 'simulation.html')
  const machine = 'examples/retry.alula.json'
  const args = ['tools/viewer/simulate.mjs', cli, viewer, machine, cases]
  const move = {title:'Answer </script><b>escaped</b>',events:[
    {kind:'answered',name:'answer',request:'agent-1',input:'PRIVATE_REPLY'}
  ]}
  writeFileSync(cases,JSON.stringify([{title:'Start'},move]))
  const html = execFileSync(process.execPath,args,{encoding:'utf8'})
  assert.ok(!html.includes('PRIVATE_REPLY') && !html.includes('<b>escaped</b>'))
  assert.ok(html.includes('Ask#1'))
  writeFileSync(file,html)
  writeFileSync(cases,JSON.stringify([{...move,expected:'not a finish'}]))
  const refused = spawnSync(process.execPath,args)
  assert.equal(refused.status,1)
  assert.equal(refused.stdout.length,0)
  console.log('PASS real inspect, refusal without partial output, redaction')
  if (process.env.CHROMIUM) {
    browser = await openBrowser(process.env.CHROMIUM)
    const {call,visit,evaluate} = browser
    await visit(pathToFileURL(file).href)
    for (const width of [360,1360]) {
      await call('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:false})
      assert.equal(await evaluate("document.querySelectorAll('.sim-buttons button').length"),2)
      assert.equal(await evaluate("['.time-panel','.diagnosis-panel','.timeline','.effects','.xp'].every(s=>!document.querySelector(s).getClientRects().length)"),true)
      await evaluate("document.querySelector('.sim-buttons button:last-child').click()")
      assert.match(await evaluate("document.querySelector('.sim-answer').innerText"),/Ask → Review[^]*Ask#1/)
      assert.equal(await evaluate("document.querySelector('.detail h2').textContent"),'Review')
      assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'),true)
      await evaluate("document.querySelector('.sim-buttons button').click()")
      assert.equal(await evaluate("document.querySelector('.detail h2').textContent"),'Ask')
      assert.equal(await evaluate("document.querySelector('.sim-answer').innerText.includes('Ask#1')"),false)
    }
    console.log('PASS 360/1360, schema mode, forward and back')
  }
} finally {
  await browser?.close()
  rmSync(root,{recursive:true,force:true})
}
