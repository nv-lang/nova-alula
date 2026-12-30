import assert from 'node:assert/strict'
import test from 'node:test'
import {compareBranches} from './branch-compare.js'

function step(overrides={}){
  return {from:'A',to:'B',transition:{code:'request_ordered',params:{machine:'Probe'}},
    rows:[{id:'r1',state:'open'}],orders:['o1'],...overrides}
}
function run(...steps){
  return {title:'run',steps}
}

test('equal results ignore title, expected and extra step fields',()=>{
  const a=run(step(),step())
  assert.deepEqual(compareBranches(a,{...a,title:'other',expected:'x'}),{kind:'equal',index:2,fields:[]})
  assert.deepEqual(compareBranches(run(step()),{...run(step()),title:'other'}),
    {kind:'equal',index:1,fields:[]})
  assert.deepEqual(compareBranches(run(),run()),{kind:'equal',index:0,fields:[]})
  const extra=step({cause:'network',note:1})
  assert.deepEqual(compareBranches(run(extra),run(step({cause:'timer',note:2}))),
    {kind:'equal',index:1,fields:[]})
})

test('shorter result is a prefix of the longer one',()=>{
  assert.deepEqual(compareBranches(run(step(),step()),run(step())),{kind:'prefix',index:1,fields:[]})
  assert.deepEqual(compareBranches(run(step()),run(step(),step())),{kind:'prefix',index:1,fields:[]})
  assert.deepEqual(compareBranches(run(),run(step())),{kind:'prefix',index:0,fields:[]})
  assert.deepEqual(compareBranches(run(step()),run()),{kind:'prefix',index:0,fields:[]})
})

test('first differing step is reported with its fields in canonical order',()=>{
  const b=step({to:'C',orders:['o2'],rows:[],transition:null})
  assert.deepEqual(compareBranches(run(step(),b),run(step(),step())),
    {kind:'different',index:1,fields:['to','transition','rows','orders']})
  assert.deepEqual(compareBranches(run(step({from:'Z'})),run(step())),
    {kind:'different',index:0,fields:['from']})
  assert.deepEqual(compareBranches(run(step({transition:{}})),run(step())),
    {kind:'different',index:0,fields:['transition']})
})

test('step order and repeats are exact',()=>{
  const x=step({to:'X'}),y=step({to:'Y'})
  assert.deepEqual(compareBranches(run(x,y,x),run(x,x,y)),
    {kind:'different',index:1,fields:['to']})
  assert.deepEqual(compareBranches(run(x,x),run(x)),{kind:'prefix',index:1,fields:[]})
  assert.deepEqual(compareBranches(run(y,x),run(x,y)),
    {kind:'different',index:0,fields:['to']})
})

test('rows and orders are compared deep and in order',()=>{
  assert.deepEqual(compareBranches(run(step({rows:[{id:'r1',state:'open'},{id:'r2'}]})),
    run(step({rows:[{id:'r2'},{id:'r1',state:'open'}]}))),
    {kind:'different',index:0,fields:['rows']})
  assert.deepEqual(compareBranches(run(step({orders:['b','a']})),run(step({orders:['a','b']}))),
    {kind:'different',index:0,fields:['orders']})
  assert.deepEqual(compareBranches(run(step({orders:[]})),run(step({orders:undefined}))),
    {kind:'different',index:0,fields:['orders']})
  assert.deepEqual(compareBranches(run(step()),run(step())),{kind:'equal',index:1,fields:[]})
})

test('transition objects are compared regardless of key order, nesting and array order',()=>{
  const nested={code:'e',params:{machine:['b','a'],mode:{x:1,y:[2,{z:3}]}}}
  const same={params:{mode:{y:[2,{z:3}],x:1},machine:['b','a']},code:'e'}
  const other={code:'e',params:{machine:['a','b'],mode:{x:1,y:[2,{z:3}]}}}
  assert.deepEqual(compareBranches(run(step({transition:nested})),run(step({transition:same}))),
    {kind:'equal',index:1,fields:[]})
  assert.deepEqual(compareBranches(run(step({transition:nested})),run(step({transition:other}))),
    {kind:'different',index:0,fields:['transition']})
})

test('missing steps are treated as empty and inputs are not mutated',()=>{
  assert.deepEqual(compareBranches({},run()),{kind:'equal',index:0,fields:[]})
  assert.deepEqual(compareBranches({},run(step())),{kind:'prefix',index:0,fields:[]})
  const transition={b:1,a:2},a=run(step({transition}))
  compareBranches(a,a)
  assert.deepEqual(Object.keys(transition),['b','a'])
  assert.deepEqual(Object.keys(a.steps[0]),['from','to','transition','rows','orders'])
})
