// Run from the Alula root with Node 24, a real CLI and a compiled viewer.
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
const machine = 'examples/retry.alula.json'
const source = 'probes/compare/history.json'
const history = JSON.parse(readFileSync(source, 'utf8'))
for (const version of Object.values(history.versions)) {
  for (const item of [version, version.registry, version.journal])
    item.path = resolve(dirname(source), item.path)
}
const work = mkdtempSync(join(tmpdir(), 'viewer-report-'))
const raw = join(work, 'history.json')
const report = join(work, 'report.json')

function run(binary, args, expected = 0) {
  const result = spawnSync(binary, args, {encoding:'utf8', timeout:30000})
  if (result.error) throw result.error
  assert.equal(result.status, expected, result.stderr || result.stdout.slice(0,120))
  return result.stdout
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
    writeFileSync(report, json)
    const html = run(viewer, [machine,'--report',report])
    const model = JSON.parse(html.split('const initial=')[1].split(',live=false;')[0])
    await live(model)
    const explanation = model.explanation
    assert.deepEqual(explanation.matched_rows, ['Ask#1'])
    assert.deepEqual(explanation.checks, data.checks)
    assert.equal(explanation.verification.status, status)
    assert.equal(explanation.verification.proves_row, false)
    assert.doesNotMatch(JSON.stringify(model), /PRIVATE_VALUE|versions|causes|data\.reply|retry\.alula\.md/)
    console.log(status, 'offline/live OK')
  }
  run(viewer,[machine,'--report',raw],1)
  for (const patch of [{machine:'Other'}, {version:2}, {matched_rows:['Ask#999']},
    {verification:{...data.verification, proves_row:true}}, {before:'Unknown'},
    {versions:{old:{...data.versions.old, sha256:'0'.repeat(64)}}}]) {
    writeFileSync(report, JSON.stringify({...data, ...patch}))
    run(viewer,[machine,'--report',report],1)
  }
  console.log('Invalid reports rejected')
} finally {
  rmSync(work, {recursive:true, force:true})
}
