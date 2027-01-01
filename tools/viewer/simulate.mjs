// Build an offline case viewer using the real transition function. Never start a host.
import {execFileSync} from 'node:child_process'
import {readFileSync, mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {join, resolve, dirname} from 'node:path'
import {tmpdir} from 'node:os'
import assert from 'node:assert/strict'
import {createInterface} from 'node:readline'
import {validateBranch} from './inspect-branch.mjs'

const args = process.argv.slice(2)
assert.equal(args.length, 4, 'node simulate.mjs CLI VIEWER MACHINE.json (CASES.json | --interactive) > simulation.html')
const interactive = args[3] === '--interactive'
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
  const run = (binary, argv) => execFileSync(binary, argv, {
    cwd:root, encoding:'utf8', maxBuffer:16*1024*1024, timeout:30000, stdio:['ignore','pipe','ignore']
  })
  function inspect(state,e,i) {
    writeFileSync(snap, JSON.stringify(state))
    writeFileSync(event, JSON.stringify({id:'sim-'+i, trace:'simulation', step:i+1, at:1000+i, ...e}))
    try {
      const report = JSON.parse(run(cli, ['inspect', machine, snap, event, '--json']))
      assert.equal(report.machine, tree.machine)
      assert.deepEqual(report.before, state)
      return report
    } catch {
      // Neither CLI output nor a diff of the private snapshot belongs in a diagnostic.
      throw Error('Inspector rejected step '+(i+1))
    }
  }
  const examples = interactive ? [] : JSON.parse(readFileSync(cases))
  if (interactive) {
    const lines = createInterface({input:process.stdin, terminal:false, crlfDelay:Infinity})
    const it = lines[Symbol.asyncIterator]()
    const ask = async prompt => {
      process.stderr.write(prompt + '\n')
      const {value, done} = await it.next()
      if (done) throw Error('Simulation interrupted')
      return value
    }
    // Keep the accepted states in memory. Undo must not invoke the inspector.
    const history = []
    let input
    try {
      for (;;) {
        const line = await ask('Начальный вход JSON (пустая строка — без входа)')
        try {
          input = line === '' ? undefined : JSON.parse(line)
          validateBranch({title:'Начало',input})
          break
        } catch { process.stderr.write('Проверьте синтаксис и размер JSON.\n') }
      }
      function show({step}) {
        process.stderr.write(JSON.stringify(step)+'\n')
      }
      function apply(e,i) {
        const state = history.at(-1)?.state ?? {state:tree.initial, started:false, input:null, data:null}
        const report = inspect(state,e,i)
        const step = publicStep(report)
        history.push({step,state:report.after})
        show(history.at(-1))
      }
      apply({kind:'input',name:'start',input:JSON.stringify(input)},0)
      for (;;) {
        const line = await ask('Событие JSON или команда /back, /reset, /save')
        if (line === '/save') break
        if (line === '/back' || line === '/reset') {
          history.length = line === '/back' ? Math.max(history.length-1,1) : 1
          show(history.at(-1))
          continue
        }
        if (history.at(-1).step.orders.includes('finish') || history.length >= 64) {
          process.stderr.write('Путь завершён. Вернитесь назад или сохраните его.\n')
          continue
        }
        try {
          const e = JSON.parse(line)
          validateBranch({title:'Мой путь',events:[e]})
          apply(e,history.length)
        } catch { process.stderr.write('Событие не принято. Шаг не изменён.\n') }
      }
      examples.push({title:'Начало',steps:[history[0].step]},
        {title:'Мой путь',steps:history.map(item=>item.step)})
    } finally { lines.close() }
  }
  assert.ok(Array.isArray(examples) && examples.length && examples.length <= 64)
  const titles = new Set()
  function publicStep(report) {
    return {from:report.before.state,to:report.after.state,transition:report.transition,
      rows:report.matched_rows,orders:report.planned_orders.map(order=>order.kind)}
  }
  const results = interactive ? examples : examples.map(({title, input, events = [], expected}) => {
    assert.ok(typeof title === 'string' && title.trim() && title.length <= 120 && !titles.has(title))
    titles.add(title)
    assert.ok(Array.isArray(events) && events.length < 64)
    const start = {kind:'input', name:'start', input:JSON.stringify(input)}
    let state = {state:tree.initial, started:false, input:null, data:null}
    let finish
    const steps = [start, ...events].map((e, i) => {
      assert.ok(!finish, 'Event after finish')
      const report = inspect(state,e,i)
      finish = report.planned_orders.find(order => order.kind === 'finish')
      state = report.after
      return publicStep(report)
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
