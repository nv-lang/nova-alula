// Run from the Alula root with Node 24, a real CLI and a compiled viewer.
import {openBrowser} from './browser.mjs'
import {pathToFileURL} from 'node:url'
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
import {spawn, spawnSync} from 'node:child_process'
import {once} from 'node:events'
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {createServer} from 'node:net'
import {tmpdir} from 'node:os'
import {dirname, join, resolve} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'

const [cli, viewer] = process.argv.slice(2).map(p => resolve(p))
assert.ok(cli && viewer, 'Expected CLI and viewer paths')
const fixture = 'examples/retry.alula.json'
const source = 'probes/compare/history.json'
const history = JSON.parse(readFileSync(source, 'utf8'))
for (const version of Object.values(history.versions)) {
  for (const item of [version, version.registry, version.journal])
    item.path = resolve(dirname(source), item.path)
}
const work = mkdtempSync(join(tmpdir(), 'viewer-report-'))
const machine = join(work,'retry.alula.json')
for(const name of ['retry.alula.md','registry.md','journal.md']){
  writeFileSync(join(work,name),readFileSync(join('examples',name)))
}
const fixtureBytes=readFileSync(fixture)
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const raw = join(work, 'history.json')
const report = join(work, 'report.json')

function run(binary, args, expected = 0) {
  const result = spawnSync(binary, args, {encoding:'utf8', timeout:30000})
  if (result.error) throw result.error
  assert.equal(result.status, expected, result.stderr || result.stdout.slice(0,120))
  return result.stdout
}

let browser
async function inspect(url, status, pinned) {
  const {call, visit, evaluate} = browser
  for (const width of [360, 1360]) {
    await call('Emulation.setDeviceMetricsOverride', {width,height:900,deviceScaleFactor:1,mobile:width===360})
    await visit(url+'#'+width)
    assert.equal(await evaluate('document.querySelector(".xp-status").dataset.status'), status)
    assert.equal(await evaluate('document.querySelector(".xp").ariaLabelledByElements?.[0]?.textContent'), 'Разбор шага')
    assert.equal(await evaluate('document.querySelector(".xp-bounds li").textContent'),
      pinned ? 'Байты дерева совпали с отпечатком отчёта.' : 'Отпечаток дерева в отчёте отсутствует. Точное совпадение дерева не проверено.')
    assert.match(await evaluate('document.querySelector(".xp-rows").textContent'), /Ask#1/)
    assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'), true)
  }
}

async function live(expected) {
  const probe = createServer()
  probe.listen(0, '127.0.0.1')
  await once(probe, 'listening')
  const port = String(probe.address().port)
  await new Promise(resolve => probe.close(resolve))
  const child = spawn(viewer, [machine, '--report', report, '--live', port])
  const exit = once(child, 'exit')
  try {
    for (let i=0; i<60; i++) {
      assert.equal(child.exitCode, null, 'viewer exited')
      try {
        const response = await fetch('http://127.0.0.1:'+port+'/model', {signal:AbortSignal.timeout(3000)})
        assert.ok(response.ok)
        const actual = await response.json()
        assert.deepEqual(actual, expected)
        // Keep the process alive through a replacement and recovery.
        if (browser) await inspect('http://127.0.0.1:'+port+'/', expected.explanation.verification.status, expected.explanation.tree_pinned)
        const saved = readFileSync(report)
        const poll = async () => (await fetch('http://127.0.0.1:'+port+'/model',
          {signal:AbortSignal.timeout(3000)})).json()
        writeFileSync(report, '{"incomplete":')
        assert.equal(await poll(), null)
        writeFileSync(report, saved)
        assert.deepEqual(await poll(), expected)
        return
      } catch (e) {
        if (e.cause?.code !== 'ECONNREFUSED') throw e
        await wait(50)
      }
    }
    throw Error('viewer unavailable')
  } finally {
    child.kill()
    await exit
  }
}

try {
  if (process.env.CHROMIUM) browser = await openBrowser(process.env.CHROMIUM)
  let data
  for (const [status, code] of Object.entries({not_recorded:0, partial:3, mismatch:1, match:0})) {
    const input = structuredClone(history)
    if (status !== 'not_recorded')
      input.events[1].recorded = {state:status === 'mismatch' ? 'PRIVATE_VALUE' : 'Review'}
    if (['mismatch','match'].includes(status)) input.events[0].recorded = {state:'Ask'}
    writeFileSync(raw, JSON.stringify(input))
    const json = run(cli, ['explain','examples/retry.alula.md','--history',raw,
      '--side','old','--step','1','--json'], code)
    data = JSON.parse(json)
    assert.equal(data.verification.status, status)
    // The checked-in export ends in LF. The CLI hashes the in-memory tree.
    assert.equal(fixtureBytes.at(-1),10)
    const exact=fixtureBytes.subarray(0,-1)
    assert.equal(data.tree_sha256,hash(exact))
    writeFileSync(machine,exact)
    writeFileSync(report, json)
    const html = run(viewer, [machine,'--report',report])
    const model = JSON.parse(html.split('const initial=')[1].split(',live=false;')[0])
    if (browser) {
      const file = join(work, status+'.html')
      writeFileSync(file, html)
      await inspect(pathToFileURL(file).href, status, true)
    }
    await live(model)
    const explanation = model.explanation
    assert.equal(explanation.tree_pinned,true)
    assert.deepEqual(explanation.matched_rows, ['Ask#1'])
    assert.deepEqual(explanation.checks, data.checks)
    assert.equal(explanation.verification.status, status)
    assert.equal(explanation.verification.proves_row, false)
    assert.doesNotMatch(JSON.stringify(model), /PRIVATE_VALUE|versions|causes|data\.reply|retry\.alula\.md/)
    console.log(status, 'offline/live OK')
  }
  run(viewer,[machine,'--report',raw],1)
  run(viewer,[machine,'--report',''],2)
  const tree = readFileSync(machine, 'utf8')
  const treeHash = createHash('sha256').update(tree).digest('hex')
  const pin = tree_sha256 => ({versions:{old:{...data.versions.old, tree_sha256}}})
  const {tree_sha256:top,...legacy}=data
  assert.equal(top,treeHash)
  function checkPins(value,expected){
    writeFileSync(report,JSON.stringify(value))
    const page=run(viewer,[machine,'--report',report],expected===null?1:0)
    if(expected!==null){
      const parsed=JSON.parse(page.split('const initial=')[1].split(',live=false;')[0])
      assert.equal(parsed.explanation.tree_pinned,expected)
      assert.equal(parsed.explanation.verification.proves_row,false)
      return parsed
    }
  }
  checkPins(data,true)
  checkPins({...legacy,...pin(treeHash)},true)
  const unpinned = structuredClone(legacy)
  delete unpinned.versions[unpinned.side].tree_sha256
  const unpinnedModel = checkPins(unpinned,false)
  if (browser) {
    const file = join(work,'no-digests.html')
    writeFileSync(file,run(viewer,[machine,'--report',report]))
    await inspect(pathToFileURL(file).href, 'match', false)
  }
  await live(unpinnedModel)
  checkPins({...data,...pin(treeHash)},true)
  const other=hash(fixtureBytes)
  checkPins({...data,tree_sha256:other},null)
  checkPins({...data,tree_sha256:null},null)
  checkPins({...data,tree_sha256:other,...pin(treeHash)},null)
  checkPins({...data,...pin(other)},null)
  writeFileSync(machine,fixtureBytes)
  checkPins(data,null)
  checkPins({...data,...pin(other)},null)
  writeFileSync(machine,tree)
  console.log('Tree identity PASS top, side, both, absent, conflicts and LF')
  writeFileSync(report, JSON.stringify({...data, ...pin(treeHash)}))
  run(viewer,[machine,'--report',report])
  for (const patch of [pin(createHash('sha256').update(tree.slice(0,-1)).digest('hex')), pin('0'.repeat(64)), pin(null), {machine:'Other'}, {version:2}, {matched_rows:['Ask#999']}, {matched_rows:[]},
    {versions:{old:{...data.versions.old, journal:{sha256:'0'.repeat(64)}}}},
    {versions:{old:{...data.versions.old, registry:{sha256:'0'.repeat(64)}}}},
    {verification:{...data.verification, compared_steps:[0,0]}},
    {verification:{...data.verification, status:'mismatch'}},
    {verification:{...data.verification, source:'recorded'}},
    {verification:{...data.verification, proves_row:true}}, {before:'Unknown'},
    {versions:{old:{...data.versions.old, sha256:'0'.repeat(64)}}}]) {
    writeFileSync(report, JSON.stringify({...data, ...patch}))
    run(viewer,[machine,'--report',report],1)
  }
  console.log('Invalid reports rejected')
} finally {
  await browser?.close()
  rmSync(work, {recursive:true, force:true})
}
