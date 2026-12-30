// Build an offline case viewer using the real transition function. Never start a host.
import {execFileSync} from 'node:child_process'
import {readFileSync, mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {join, resolve, dirname} from 'node:path'
import {tmpdir} from 'node:os'
import assert from 'node:assert/strict'

const args = process.argv.slice(2)
assert.equal(args.length, 4, 'node simulate.mjs CLI VIEWER MACHINE.json CASES.json > simulation.html')
const [cli, viewer, file, cases] = args.map(p => resolve(p))
const root = mkdtempSync(join(tmpdir(), 'alula-cases-'))
try {
  const machine = join(root, 'machine.alula.json')
  const snap = join(root, 'snapshot.json')
  const event = join(root, 'event.json')
  const bytes = readFileSync(file)
  const tree = JSON.parse(bytes)
  writeFileSync(machine, bytes)
  for (const name of ['registry.md', 'journal.md']) {
    try {
      writeFileSync(join(root, name), readFileSync(join(dirname(file), name)))
    } catch (error) {
      if (error.code !== 'ENOENT') throw error
    }
  }
  const examples = JSON.parse(readFileSync(cases))
  assert.ok(Array.isArray(examples) && examples.length && examples.length <= 64)
  const titles = new Set()
  const run = (binary, argv) => execFileSync(binary, argv, {
    cwd:root, encoding:'utf8', maxBuffer:16*1024*1024, timeout:30000, stdio:['ignore','pipe','ignore']
  })
  const results = examples.map(({title, input, events = [], expected}) => {
    assert.ok(typeof title === 'string' && title.trim() && title.length <= 120 && !titles.has(title))
    titles.add(title)
    assert.ok(Array.isArray(events) && events.length < 64)
    const start = {kind:'input', name:'start', input:JSON.stringify(input)}
    let state = {state:tree.initial, started:false, input:null, data:null}
    let finish
    const steps = [start, ...events].map((e, i) => {
      assert.ok(!finish, 'Event after finish')
      writeFileSync(snap, JSON.stringify(state))
      writeFileSync(event, JSON.stringify({id:'sim-'+i, trace:'simulation', step:i+1, at:1000+i, ...e}))
      const report = JSON.parse(run(cli, ['inspect', machine, snap, event, '--json']))
      assert.equal(report.machine, tree.machine)
      assert.deepEqual(report.before, state)
      finish = report.planned_orders.find(order => order.kind === 'finish')
      const from = state.state
      state = report.after
      return {from, to:state.state, transition:report.transition, rows:report.matched_rows,
        orders:report.planned_orders.map(order => order.kind)}
    })
    if (expected !== undefined) {
      assert.ok(typeof expected === 'string' && expected.length <= 120)
      assert.ok(finish && finish.failure === null && finish.text === expected, 'Unexpected result')
    }
    return {title, steps, expected}
  })
  const html = run(viewer, [machine])
  const marker = '<body>'
  assert.ok(html.includes(marker))
  const safe = JSON.stringify(results).replaceAll('<', '\\u003c')
  process.stdout.write(html.replace(marker, () =>
    marker + '<script type="application/json" id="simulation-cases">' + safe + '</script>'))
} finally {
  rmSync(root, {recursive:true, force:true})
}
