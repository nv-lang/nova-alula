import assert from 'node:assert/strict'
import test from 'node:test'
import {inspectBranch, LIMITS} from './inspect-branch.mjs'
import {mkdtempSync, writeFileSync, rmSync, readdirSync, readFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'

// ALULA_CLI=/absolute/alula node --test tools/viewer/inspect-branch.test.mjs (without it the real runs are skipped)
const cli = process.env.ALULA_CLI
const machine = resolve('examples/retry.alula.json')

const code = (expected, step) => error => {
  assert.equal(error.code, expected)
  assert.equal(error.step, step)
  assert.equal(error.cause, undefined)
  return true
}
const answer = {kind:'answered', name:'answer', request:'agent-1', input:'PRIVATE_REPLY'}

test('exact field validation refuses before any run', async () => {
  const bad = [
    [null, 'invalid_branch'], [[], 'invalid_branch'], ['x', 'invalid_branch'],
    [{title:'a', extra:1}, 'invalid_branch'],
    [{title:''}, 'invalid_title'], [{title:'  '}, 'invalid_title'], [{title:'x'.repeat(121)}, 'invalid_title'],
    [{title:'a', events:{}}, 'invalid_events'],
    [{title:'a', events:Array(64).fill({kind:'input', name:'x'})}, 'too_many_steps'],
    [{title:'a', input:'x'.repeat(64*1024)}, 'too_large', 1],
    [{title:'a', events:[null]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'bogus'}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'answered', request:''}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'answered', input:{payload:1}}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'answered'}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', at:-1}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', at:1.5}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', at:'1'}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', request:''}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', request:7}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', step:1}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', id:'e1'}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x', trace:'real'}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'answered', payload:1}]}, 'invalid_event', 2],
    [{title:'a', events:[{kind:'input', name:'x'}, {kind:'input', unknown:true}]}, 'invalid_event', 3],
    [{title:'a', events:[{kind:'answered', input:'x'.repeat(16*1024)}]}, 'too_large', 2]
  ]
  for (const [branch, expected, step] of bad) {
    await assert.rejects(inspectBranch('/nonexistent/alula', '/nonexistent/machine.json', branch), code(expected, step))
  }
})

test('input is optional; name, a string input and an optional at are accepted shapes', async () => {
  // The shape is checked first; a relative cli stops the run before any source is read.
  for (const events of [[], [{kind:'input', name:'x'}], [{kind:'answered', name:'a', request:'r', input:'{}', at:5}],
    [{kind:'input', name:'x', request:null}], [{kind:'input', name:'x', input:undefined}]]) {
    await assert.rejects(inspectBranch('alula', machine, {title:'a', events}), code('unsafe_path'))
  }
})

test('paths are preset: only absolute cli and machine are accepted', async () => {
  await assert.rejects(inspectBranch('alula', machine, {title:'a'}), code('unsafe_path'))
  await assert.rejects(inspectBranch('/x/alula', 'examples/retry.alula.json', {title:'a'}), code('unsafe_path'))
})

test('refusal carries no input and names only code and step', async () => {
  assert.equal(LIMITS.budget, 30000)
  await assert.rejects(inspectBranch('/nonexistent/alula', 'examples/retry.alula.json', {title:'a'}), code('unsafe_path'))
  const missing = await inspectBranch('/nonexistent/alula', '/nonexistent/machine.json', {title:'PRIVATE_TITLE'})
    .catch(error => error)
  assert.equal(missing.code, 'unreadable_source')
  assert.equal(missing.cause, undefined)
  assert.ok(!JSON.stringify(missing).includes('PRIVATE_'))
})

if (cli) {
  // Isolate cleanup assertions from simultaneous browser tests and CLI users.
  const sandbox = mkdtempSync(join(tmpdir(),'rh-tests-'))
  const saved = {TMPDIR:process.env.TMPDIR,TMP:process.env.TMP,TEMP:process.env.TEMP}
  for (const key of ['TMPDIR','TMP','TEMP']) process.env[key] = sandbox
  test.after(() => {
    for (const key of ['TMPDIR','TMP','TEMP']) {
      if (saved[key] === undefined) delete process.env[key]
      else process.env[key] = saved[key]
    }
    rmSync(sandbox,{recursive:true,force:true})
  })
  test('the copy is removed after success and after a refusal', async () => {
    const before = readdirSync(tmpdir()).filter(name => name.startsWith('alula-branch-')).length
    await inspectBranch(cli, machine, {title:'clean', input:{secret:'S1'}})
    await assert.rejects(inspectBranch(cli, machine, {title:'clean', events:[{kind:'bogus'}]}), code('invalid_event', 2))
    await assert.rejects(inspectBranch(cli, machine, {title:'clean', events:null}), code('invalid_events'))
    assert.equal(readdirSync(tmpdir()).filter(name => name.startsWith('alula-branch-')).length, before)
  })

  test('the first step is the initial input; the result has no input content', async () => {
    const result = await inspectBranch(cli, machine, {title:'Start </script>', input:{prompt:'PRIVATE_PROMPT'}})
    assert.deepEqual(result, {title:'Start </script>', steps:[
      {from:'Ask', to:'Ask', transition:'go', rows:[], orders:['send','save']}
    ]})
    assert.ok(!JSON.stringify(result).includes('PRIVATE_PROMPT'))
  })

  test('Retry runs to Review and completes with an answer, a refusal and a repeated timeout', async () => {
    const accepted = await inspectBranch(cli, machine, {title:'A', input:'p', events:[answer,
      {kind:'input', name:'note', request:'reviewer-1', input:'{"content":"PRIVATE_NOTE"}'},
      {kind:'input', name:'again'}, {kind:'input', name:'accept'}]})
    assert.deepEqual(accepted, {title:'A', steps:[
      {from:'Ask', to:'Ask', transition:'go', rows:[], orders:['send','save']},
      {from:'Ask', to:'Review', transition:'go', rows:['Ask#1'], orders:['journal','save']},
      {from:'Review', to:'Review', transition:'go', rows:['Review#1'], orders:['journal','save']},
      {from:'Review', to:'Review', transition:'go', rows:['Review#2'], orders:['journal','save']},
      {from:'Review', to:'Accepted', transition:'go', rows:['Review#3','end:Accepted#1'], orders:['journal','finish','save']}
    ]})
    assert.ok(!JSON.stringify(accepted).includes('PRIVATE_'))

    const rejected = await inspectBranch(cli, machine, {title:'R', events:[answer, {kind:'input', name:'reject'}]})
    assert.deepEqual(rejected.steps.at(-1), {from:'Review', to:'Stopped', transition:'go',
      rows:['Review#4','end:Stopped#1'], orders:['journal','finish','save']})

    // Every step starts from its own snapshot: the silent timeout repeats its restart.
    const timeout = {kind:'expired', name:'answer', request:'agent-1', input:'Timeout'}
    const silent = await inspectBranch(cli, machine, {title:'T', events:[timeout, timeout, answer,
      {kind:'input', name:'accept'}]})
    assert.deepEqual(silent.steps.map(step => [step.from, step.to, step.rows[0]]), [
      ['Ask','Ask',undefined], ['Ask','Ask','Ask#2'], ['Ask','Ask','Ask#2'], ['Ask','Review','Ask#1'],
      ['Review','Accepted','Review#3']])
    assert.deepEqual(silent.steps[1].orders, ['journal','send','save'])
    assert.equal(silent.steps.at(-1).orders.filter(kind => kind === 'finish').length, 1)
  })

  test('a step after a finish is refused with its number', async () => {
    await assert.rejects(inspectBranch(cli, machine, {title:'a', events:[answer,
      {kind:'input', name:'accept'}, {kind:'input', name:'accept'}]}), code('event_after_finish', 4))
    await assert.rejects(inspectBranch(cli, machine, {title:'a', events:[answer,
      {kind:'input', name:'accept'}, {kind:'input', name:'accept'}, {kind:'input', name:'accept'}]}),
      code('event_after_finish', 4))
    // A step without an event after it is a complete run, not an extra event.
    const done = await inspectBranch(cli, machine, {title:'a', events:[answer, {kind:'input', name:'reject'}]})
    assert.equal(done.steps.length, 3)
  })

  test('an unknown event and an unusable CLI are refused without details', async () => {
    const before = readdirSync(tmpdir()).filter(name => name.startsWith('alula-branch-')).length
    const ignored = await inspectBranch(cli, machine, {title:'a', events:[answer,
      {kind:'input', name:'no-such-signal', input:'PRIVATE_EVENT'}]})
    assert.deepEqual(ignored.steps[2], {from:'Review', to:'Review', transition:'stay', rows:[], orders:['journal']})
    assert.ok(!JSON.stringify(ignored).includes('PRIVATE_EVENT'))
    for (const [event, expected] of [[{kind:'refused', name:'x', step:'PRIVATE'}, 'invalid_event'],
      [{kind:'input', name:'x', input:{payload:'PRIVATE_EVENT'}}, 'invalid_event']]) {
      await assert.rejects(inspectBranch(cli, machine, {title:'a', events:[event]}), error => {
        assert.equal(error.code, expected)
        assert.equal(error.step, 2)
        assert.equal(error.cause, undefined)
        assert.ok(!JSON.stringify(error).includes('PRIVATE_'))
        return true
      })
    }
    const failed = await inspectBranch('/nonexistent/alula', machine, {title:'a'}).catch(error => error)
    assert.equal(failed.code, 'cli_failed')
    assert.equal(failed.step, 1)
    assert.equal(failed.cause, undefined)
    assert.equal(Object.keys(failed).sort().join(), 'code,step')
    assert.ok(!('stderr' in failed) && !JSON.stringify(failed).includes('nonexistent'))
    const large = await inspectBranch(cli, machine, {title:'a', events:[{kind:'input', name:'x', input:'y'.repeat(32*1024)}]})
      .catch(error => error)
    assert.deepEqual([large.code, large.step], ['too_large', 2])
    assert.equal(readdirSync(tmpdir()).filter(name => name.startsWith('alula-branch-')).length, before)
  })

  test('an unreadable or non-machine source is refused', async () => {
    const root = mkdtempSync(join(tmpdir(), 'alula-branch-source-'))
    try {
      writeFileSync(join(root, 'registry.md'), 'registry')
      writeFileSync(join(root, 'journal.md'), 'journal')
      // A source refusal has no step.
      const source = expected => error => {
        assert.equal(error.code, expected)
        assert.deepEqual(Object.keys(error).sort(), expected === 'cli_failed' ? ['code','step'] : ['code'])
        assert.equal(error.cause, undefined)
        return true
      }
      await assert.rejects(inspectBranch(cli, join(root, 'missing.json'), {title:'a'}), source('unreadable_source'))
      await assert.rejects(inspectBranch(cli, join(root, 'missing', 'x.json'), {title:'a'}), source('unreadable_source'))
      writeFileSync(join(root, 'bad.json'), 'not json')
      await assert.rejects(inspectBranch(cli, join(root, 'bad.json'), {title:'a'}), source('unreadable_source'))
      writeFileSync(join(root, 'list.json'), '[1]')
      await assert.rejects(inspectBranch(cli, join(root, 'list.json'), {title:'a'}), source('unreadable_source'))
      writeFileSync(join(root, 'tree.json'), '{"machine":"Retry","initial":"Ask"}')
      await assert.rejects(inspectBranch(cli, join(root, 'tree.json'), {title:'a'}), source('cli_failed'))
      writeFileSync(join(root, 'registry.md'), 'x'.repeat(4*1024*1024 + 1))
      await assert.rejects(inspectBranch(cli, join(root, 'tree.json'), {title:'a'}), source('too_large_source'))
      writeFileSync(join(root, 'registry.md'), 'registry')
      writeFileSync(join(root, 'big.json'), '{"machine":"Retry","initial":"Ask","pad":"'+'x'.repeat(32*1024*1024)+'"}')
      await assert.rejects(inspectBranch(cli, join(root, 'big.json'), {title:'a'}), source('too_large_source'))
      // The sources are only read: their bytes are the same after the runs.
      assert.equal(readFileSync(join(root, 'tree.json'), 'utf8'), '{"machine":"Retry","initial":"Ask"}')
      assert.equal(readFileSync(join(root, 'registry.md'), 'utf8'), 'registry')
    } finally {
      rmSync(root, {recursive:true, force:true})
    }
  })

  // About 30 seconds: the budget of one branch, spent on a hung CLI.
  test('a hung CLI is killed by the budget of the branch and leaves no copy', {timeout:60000,skip:process.platform==='win32'}, async () => {
    const root = mkdtempSync(join(tmpdir(), 'alula-branch-hang-'))
    try {
      const hang = join(root, 'alula')
      // exec keeps the pid, so the kill reaches the sleep itself.
      writeFileSync(hang, '#!/bin/sh\npwd > "$(dirname "$0")/cwd"\nexec sleep 40\n', {mode:0o755})
      const started = Date.now()
      await assert.rejects(inspectBranch(hang, machine, {title:'a'}), error => {
        assert.equal(error.code, 'cli_timeout')
        assert.equal(error.step, 1)
        assert.equal(error.cause, undefined)
        return true
      })
      const spent = Date.now() - started
      assert.ok(spent >= 29000 && spent < 40000, 'spent '+spent)
      const copy = readFileSync(join(root,'cwd'),'utf8').trimEnd()
      assert.match(copy, /\/alula-branch-[^/]+$/)
      assert.throws(() => readdirSync(copy), {code:'ENOENT'})
    } finally {
      rmSync(root, {recursive:true, force:true})
    }
  })
}
