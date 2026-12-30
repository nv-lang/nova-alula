import assert from 'node:assert/strict'
import {spawnSync, execFileSync} from 'node:child_process'
import {mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {setTimeout as wait} from 'node:timers/promises'
import {compareReplay} from './src/comparison.js'
import {openBrowser} from './browser.mjs'

const [cli, viewer] = process.argv.slice(2).map(p => resolve(p))
const args = ['compare', 'examples/retry.alula.md', 'probes/compare/retry-idle-6000.alula.md',
  '--history', 'probes/compare/history.json']
const result = spawnSync(cli, args, {encoding:'utf8', timeout:30000})
assert.equal(result.status, 1, result.stderr)
const report = JSON.parse(result.stdout)
const safe = compareReplay.project(report)
assert.equal(safe.step, 0)
assert.match(safe.changes[0][1], /5000/)
assert.match(safe.changes[0][2], /6000/)
assert.equal(safe.counts.same, 3)
for (const mutate of [
  r => r.values = 'plain',
  r => r.summary.first_divergence.step++,
  r => r.versions.old.sha256 = 'not a digest',
  r => r.steps[1].index = 0,
  r => r.summary.compared++,
  r => r.summary.first_divergence.fields = ['transition']
]) {
  const copy = structuredClone(report)
  mutate(copy)
  assert.throws(() => compareReplay.project(copy))
}
const privateText = 'SENSITIVE_TEST_MARKER'
report.versions.new.source = privateText
report.summary.first_divergence.planned_orders.new[0].input = privateText
assert.ok(!JSON.stringify(compareReplay.project(report)).includes(privateText))
console.log('PASS real compare, first divergence, pins, summary and redaction')

if (process.env.CHROMIUM) {
  const root = mkdtempSync(join(tmpdir(), 'cmp195-'))
  let browser
  try {
    const page = join(root, 'view.html')
    const source = join(root, 'compare.json')
    writeFileSync(page, execFileSync(viewer, ['examples/retry.alula.json']))
    writeFileSync(source, JSON.stringify(report))
    browser = await openBrowser(process.env.CHROMIUM)
    const {call, evaluate, visit} = browser
    await visit(pathToFileURL(page).href)
    for (const width of [360, 1360]) {
      await call('Emulation.setDeviceMetricsOverride', {width,height:800,deviceScaleFactor:1,mobile:false})
      await evaluate('document.querySelector(".compare-open").click()')
      const {root:doc} = await call('DOM.getDocument')
      const {nodeId} = await call('DOM.querySelector', {nodeId:doc.nodeId,selector:'.compare-input'})
      await call('DOM.setFileInputFiles', {nodeId,files:[source]})
      const content = 'document.querySelector(".compare-result").innerText'
      for (let i=0; i<60 && !(await evaluate(content)); i++) await wait(50)
      const text = await evaluate(content)
      assert.match(text, /шаг 0/)
      assert.match(text, /5000[\s\S]*6000/)
      assert.ok(!text.includes(privateText))
      assert.ok(await evaluate('Array.from(document.querySelectorAll(".compare-dialog,.compare-side")).every(e=>e.scrollWidth<=e.clientWidth+1)'))
      await evaluate('document.querySelector(".compare-close").click()')
      await wait(100)
      assert.ok(await evaluate('document.activeElement.classList.contains("compare-open")'))
    }
    console.log('PASS local report, 360/1360, focus and no overflow')
  } finally {
    await browser?.close()
    rmSync(root,{recursive:true,force:true})
  }
}
