import test from 'node:test'
import assert from 'node:assert/strict'
import {runDiff as d} from './run-diff.js'

const event = (code, state, at) => ({code, record:{state, step:2, at, request:'secret'}})
function sample() {
  return {
    meta:{machine:'Probe', revision:2},
    history:{state:'Done', step:2, taken:['Wait#1','end:Done#1'], trace:'secret',
      events:[event('start','Wait',100),event('accepted','Done',120),event('snapshot_ordered','Done',130)]}
  }
}

test('capture strips private fields and detaches the snapshot', () => {
  const m = sample(), a = d.capture(m)
  m.history.taken.pop()
  m.history.events[0].record.state = 'Changed'
  assert.equal(a.events[0].state,'Wait')
  assert.equal(a.taken.length,2)
  assert.ok(!JSON.stringify(a).includes('secret'))
  for (const change of [{step:3},{state:'Wait'},{events:[event('accepted','Done',100)]}]) {
    assert.equal(d.capture({...m, history:{...m.history,...change}}).taken,null)
  }
})

test('repeated step, swap, shorter side and different machine', () => {
  const a = d.capture(sample()), b = d.capture(sample())
  b.events[0].at = 999
  b.versions[0].revision = 4
  assert.equal(d.compare(a,b).kind,'equal')
  b.events[1].state = 'Failed'
  for (const args of [[a,b],[b,a]]) assert.deepEqual(d.compare(...args),{kind:'different',index:1})
  b.events.length = 1
  assert.deepEqual(d.compare(a,b),{kind:'prefix',index:1})
  b.machine = 'Other'
  assert.equal(d.compare(a,b).kind,'incompatible')
})

test('unclaimed, ambiguous and missing trees stay unbound', () => {
  const m = sample()
  m.versions = [{start:1,tree:m},{start:1,tree:m},{start:2}]
  assert.deepEqual(d.capture(m).versions.map(v => v.revision),[null,null,null])
})

test('reject malformed fields, extra data and backwards steps', () => {
  for (const mutate of [x=>x.events[1].step=1,x=>x.events[0].params={},x=>x.machine='<script>',
    x=>x.versions[0].start=1,x=>x.taken=['../file'],x=>x.events.at(-1).code='other']) {
    const a = d.capture(sample())
    mutate(a)
    assert.throws(()=>d.validate(a))
  }
})

test('never bridge missing clocks or count negative time', () => {
  assert.equal(d.interval([{at:7},{at:null},{at:20},{at:9}]),null)
  assert.deepEqual(d.interval(d.capture(sample()).events),{ms:20,index:1})
})
