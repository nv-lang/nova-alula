import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
const reader=runInNewContext(readFileSync(new URL('./paging.js',import.meta.url),'utf8')+'\ncreatePageReader')
const generation='a'.repeat(64),next='b'.repeat(64),trace='c'.repeat(64)
const page=(start=0,complete=false)=>({
  kind:'page',start,count:start+1,complete,generation,next:complete?'':next,
  model:{history:{trace,artifact:'d'.repeat(64),contract:'e'.repeat(64),taken:[],journal:[],events:[{code:'progress',record:{step:start}}]}}
})
test('only the final page publishes the projection, in order, once',()=>{
  const r=reader(),first=r.ticket()
  assert.equal(first.token,'')
  assert.equal(r.receive(first,page()).kind,'partial')
  assert.equal(r.ticket().token,next)
  assert.equal(r.receive(first,page()).kind,'stale')
  const last=page(1,true)
  last.model.history.taken=['Ready#1']
  const result=r.receive(r.ticket(),last)
  assert.equal(result.kind,'full')
  assert.equal(result.model.history.taken[0],'Ready#1')
  assert.equal(result.model.history.events.map(e=>e.record.step).join(','),'0,1')
  assert.equal(r.count(),0)
  assert.equal(r.ticket().token,generation)
  assert.equal(r.receive(r.ticket(),{kind:'unchanged',generation}).kind,'unchanged')
  assert.equal(r.receive(r.ticket(),null).kind,'clear')
  assert.equal(r.ticket().token,'')
})
test('old first response cannot replace a restarted reader even with the same token',()=>{
  const r=reader(),t=r.ticket()
  r.clear()
  assert.equal(r.receive(t,page(0,true)).kind,'stale')
  assert.equal(r.receive(r.ticket(),page(0,true)).kind,'full')
})
for(const [reason,breakPage] of Object.entries({
  generation:p=>p.generation=trace,trace:p=>p.model.history.trace=generation,
  artifact:p=>p.model.history.artifact=next,contract:p=>p.model.history.contract=next,
  overlap:p=>p.start=0,gap:p=>p.start=2,count:p=>p.count++,cursor:p=>p.next=next,
  cycle:p=>{p.complete=false;p.next=next},missing:p=>p.complete=false,
  boolean:p=>p.complete=1,empty:p=>p.model.history.events=[],
  malformed:p=>p.model.history.events=[null],oversize:p=>{
    p.model.history.events=Array(50001).fill(p.model.history.events[0]);p.count=50002
  },
  premature:p=>{p.complete=false;p.next=trace;p.model.history.taken=['A#1']},
  journal:p=>{p.complete=false;p.next=trace;p.model.history.journal=[{}]},
  unchanged:p=>p.kind='unchanged'
}))test('discard buffered rows on '+reason,()=>{
  const r=reader(),last=page(1,true)
  r.receive(r.ticket(),page())
  breakPage(last)
  assert.equal(r.receive(r.ticket(),last).kind,'clear')
  assert.equal(r.event(0),undefined)
  assert.equal(r.ticket().token,'')
})

const snapshot=(start=0,complete=false)=>({...page(start,complete),
  snapshot:true,source_current:null,verified_bytes:12345})

test('snapshot boundary survives publication but not a reset',()=>{
  const r=reader({frozen:true})
  const first=r.ticket()
  assert.equal(r.receive(first,snapshot()).kind,'partial')
  assert.equal(r.boundary(),12345)
  assert.equal(r.receive(first,null).kind,'stale')
  assert.equal(r.receive(r.ticket(),snapshot(1,true)).kind,'full')
  assert.equal(r.boundary(),12345)
  r.clear()
  assert.equal(r.boundary(),0)
  assert.equal(r.receive(r.ticket(),{...snapshot(0,true),verified_bytes:160*1024*1024}).kind,'full')
})
test('active and frozen packets never mix',()=>{
  const active=reader(),copy=reader({frozen:true})
  assert.equal(active.receive(active.ticket(),snapshot(0,true)).kind,'clear')
  assert.equal(copy.receive(copy.ticket(),page(0,true)).kind,'clear')
  assert.equal(copy.receive(copy.ticket(),null).kind,'clear')
})
for(const [name,invalid] of Object.entries({
  marker:{snapshot:1},missing:{source_current:undefined},live:{source_current:true},
  old:{source_current:false},zero:{verified_bytes:0},changed:{verified_bytes:12346},
  fraction:{verified_bytes:0.25},string:{verified_bytes:'12345'},limit:{verified_bytes:160*1024*1024+1}
}))test('reject snapshot '+name+' before publishing any rows',()=>{
  const r=reader({frozen:true})
  assert.equal(r.receive(r.ticket(),snapshot()).kind,'partial')
  assert.equal(r.receive(r.ticket(),{...snapshot(1,true),...invalid}).kind,'clear')
  assert.equal(r.boundary(),0)
  assert.equal(r.count(),0)
  assert.equal(r.event(0),undefined)
})
