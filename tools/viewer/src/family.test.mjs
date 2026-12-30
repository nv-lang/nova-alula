import {executionForest} from './family.js'
import assert from 'node:assert/strict'
import test from 'node:test'

function log(trace,...requests){
  return ['',...requests].map((request,step)=>JSON.stringify({trace,request,step,
    event:step?{code:'request_ordered'}:{code:'machine_started',params:{machine:'Probe',private:'NEVER_SHOW'}}
  })+'\n').join('')
}
test('association needs the whole trace and the exact opening',()=>{
  const [unrelated,parent]=executionForest([log('root/b'),log('root','a'),log('root/a/z'),log('root/a','z')])
  assert.equal(unrelated.children.length,0)
  assert.equal(parent.children[0].child.children.length,1)
  assert.equal(parent.children[0].step,1)
  assert(!JSON.stringify(parent).includes('NEVER_SHOW'))
})
test('reject mixed, duplicate, ambiguous and truncated evidence',()=>{
  for(const lines of [[log('x')+log('y')],[log('x'),log('x')],[log('x','a','a')],
    [log('x','a','a/b'),log('x/a','b'),log('x/a/b')],[log('x').trim()]])
    assert.throws(()=>executionForest(lines))
})
