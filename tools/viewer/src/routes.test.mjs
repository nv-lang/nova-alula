import test from 'node:test'
import assert from 'node:assert/strict'
import {routePlan, replayBounds} from './routes.js'

const states = ['Start', 'Review', 'Retry', 'Done', 'Cancel', 'Outside'].map((name, i) => ({
  node: {name, kind: i < 3 ? 'fork' : 'end'}
}))
const links = [
  ['Start','Review'], ['Review','Start'], ['Start','Retry'], ['Retry','Review'],
  ['Review','Done'], ['Retry','Done'], ['Retry','Cancel'], ['Done','Outside'],
  ['Review','Review'], ['Start','Missing']
].map(([from,to], i) => ({from,to,id:String(i)}))

test('shortest paths preserve rule identity, order and terminal boundaries', () => {
  const plan = routePlan(states, links, 'Start')
  assert.deepEqual(plan.goals, ['Done','Cancel'])
  assert.deepEqual(plan.path('Done'), [links[0],links[4]])
  assert.deepEqual(plan.path('Cancel'), [links[2],links[6]])
  assert.equal(plan.path('Outside'), null)
  assert.equal(plan.path('Retry'), null)
  assert.equal(plan.path('Missing'), null)
  assert.deepEqual(routePlan(states, links, 'Done').path('Done'), [])
  assert.deepEqual(routePlan(states, links, 'Missing').goals, [])
})

test('long cyclic graph uses an iterative search', () => {
  const chain = Array.from({length:20001}, (_,i) => ({node:{name:String(i),kind:i===20000?'end':'fork'}}))
  const edges = chain.slice(1).map((s,i) => ({from:String(i),to:s.node.name}))
  edges.unshift({from:'10000',to:'0'})
  assert.equal(routePlan(chain, edges, '0').path('20000').length, 20000)
})

test('replay stays inside the selected version even with unordered boundaries', () => {
  const history = {events:Array(8)}
  const a = {start:1,tree:{}}, b = {start:5,tree:{}}
  const model = {history,versions:[b,a]}
  assert.deepEqual(replayBounds(model,3,a), [1,4])
  assert.deepEqual(replayBounds(model,6,b), [5,7])
  assert.equal(replayBounds(model,6,a), null)
  assert.equal(replayBounds(model,0,null), null)
  assert.equal(replayBounds(model,1,{...a}), null)
  assert.deepEqual(replayBounds({history},7,null), [0,7])
  assert.equal(replayBounds({history},8,null), null)
  assert.equal(replayBounds(null,0,null), null)
  assert.equal(replayBounds({history,versions:[{start:1}]},1,null), null)
})
