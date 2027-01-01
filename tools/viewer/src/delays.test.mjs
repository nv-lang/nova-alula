// Unit tests for the delays of the run family. Pure Node: node --test tools/viewer/src/delays.test.mjs
// delays.js reads waitTools and runDiff from the shared scope of the bundle, so the three modules
// are loaded here in the bundle order from one source, without imports.
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
const dir=new URL('.',import.meta.url)
const source=['waits.js','run-diff.js','delays.js'].map(f=>readFileSync(new URL(f,dir),'utf8').replace(/^export .*$/gm,'')).join('\n')+'\nexport {delayTools}'
const {delayTools:t}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))

const ev=(code,at,request='r',step=1)=>({code,step,state:'Run',request,at})
const other=at=>({code:'event_accepted',step:1,state:'Run',request:'',at})
const clean=(id,o,s,c,step=1)=>[ev('request_ordered',o,id,step),ev('request_sent',s,id,step),ev('request_closed',c,id,step)]

test('union counts every stretch once: overlap, nesting, touching, zero; nothing confirmed is null',()=>{
  const u=t.union([{from:0,to:10},{from:5,to:20},{from:30,to:35}])
  assert.deepEqual([u.ms,u.sum,u.count,u.overlaps],[25,30,3,1])
  assert.deepEqual(u.parts,[{from:0,to:20},{from:30,to:35}])
  assert.equal(t.union([{from:0,to:10},{from:2,to:5}]).ms,10,'nested is not added')
  assert.equal(t.union([{from:0,to:5},{from:5,to:9}]).ms,9,'touching joins')
  assert.equal(t.union([{from:7,to:7}]).ms,0,'zero is a measured wait')
  assert.equal(t.union([]).ms,null)
  assert.equal(t.union([{from:null,to:3}]).ms,null,'no stamp, no interval')
})

test('one run: confirmed intervals by phase, the unknown part named and counted',()=>{
  const d=t.ofEvents([other(0),...clean('a',100,300,900),...clean('b',200,250,400),ev('request_ordered',1000,'open'),...clean('c',500,505,505,2)])
  assert.deepEqual([d.requests,d.clean],[4,3])
  // a 100–900 covers b 200–400 and c 500–505: once.
  assert.deepEqual([d.wait.ms,d.wait.sum,d.wait.overlaps,d.wait.count],[800,1005,5,6])
  assert.deepEqual([d.before.ms,d.before.sum],[205,255])
  assert.deepEqual([d.after.ms,d.after.sum],[650,750])
  assert.deepEqual(t.gaps(d),['закрытия в полученной истории нет — 1'])
  const broken=t.ofEvents([ev('request_ordered',10,'x'),ev('request_sent',50,'x'),ev('request_ordered',100,'x'),ev('request_closed',200,'x'),ev('request_closed',300,'x')])
  assert.deepEqual(t.gaps(broken),['заказ оставлен повторным заказом — 1','закрыт без отправки'==='x'?'':'не закрыто и последовательность повреждена — 0'].filter(s=>!s.endsWith('— 0')))
  assert.equal(broken.wait.ms,null,'a cycle with a caveat and a broken order have no duration')
  const uns=t.ofEvents([ev('request_ordered',10,'u'),ev('request_sent',null,'u'),ev('request_closed',30,'u')])
  assert.equal(uns.wait.ms,null)
  assert.ok(t.gaps(uns).some(s=>s.includes('отметок времени')))
  assert.deepEqual(t.gaps(t.ofEvents([])),[])
  assert.equal(t.ofEvents([]).loaded,true)
  assert.equal(t.ofEvents([ev('event_accepted',5,'')]).requests,0)
})

test('comparison against a saved run: bound by position only where the request is alone',()=>{
  const events=[other(0),...clean('a',100,300,900),...clean('b',1000,1100,1200,2),...clean('c',1300,1400,1500,3)]
  const d=t.ofEvents(events)
  const saved=e=>({format:'alula-run-v1',machine:'M',versions:[{start:0,revision:null}],taken:null,
    events:e.map(x=>({step:x.step,code:x.code,state:'Run',at:x.at===undefined?null:x.at}))})
  const nested=[ev('request_ordered',0,'a'),...clean('b',1,2,3),ev('request_sent',4,'a'),ev('request_closed',5,'a')]
  const ambiguous=t.against(t.ofEvents(nested),saved(nested),'M')
  assert.deepEqual([ambiguous.unmatched,ambiguous.rows],[2,[]])
  const later=[...nested,...clean('c',6,7,8)]
  assert.deepEqual(t.against(t.ofEvents(later),saved(later),'M').rows.map(r=>r.cycle.id),['c'])
  const pending=[ev('request_ordered',0,'a'),ev('request_ordered',1,'a'),...clean('b',2,3,4)]
  assert.deepEqual(t.against(t.ofEvents(pending),saved(pending),'M').rows,[])
  // the same records, other waits: a before 150 (+50), after 700 (−100); b equal; c a hundred longer
  const far=saved([other(0),...clean('a',100,250,950),...clean('b',1000,1100,1200,2),...clean('c',1300,1300,1500,3)])
  const boundary=[{start:0},{start:2}]
  assert.equal(t.ofEvents(events,boundary).parts.some(p=>p.cycle.id==='a'),false)
  assert.equal(t.against(d,{...far,versions:boundary},'M').boundary,3)
  assert.deepEqual(t.against(t.ofEvents(events,boundary),{...far,versions:boundary.toReversed()},'M').rows.map(row=>row.cycle.id),['b','c'])
  const r=t.against(d,far,'M')
  assert.equal(r.kind,'equal')
  assert.deepEqual(r.rows.map(x=>[x.cycle.id,x.delta.before,x.delta.after]),[['a',50,-100],['b',0,0],['c',100,-100]])
  assert.deepEqual(t.tally(r.rows),{count:3,before:{longer:2,shorter:0,same:1,unknown:0},after:{longer:0,shorter:2,same:1,unknown:0}})
  assert.match(t.tallyText(t.tally(r.rows)),/До отправки: дольше — 2, короче — 0, без изменения — 1, изменение не определено — 0\. После отправки: дольше — 0, короче — 2, без изменения — 1, изменение не определено — 0\./)
  // the same records with the requests interwoven: no identifiers in the file, nothing is bound
  const wovenLive=t.ofEvents([ev('request_ordered',100,'a'),ev('request_ordered',150,'b'),ev('request_sent',300,'a'),ev('request_sent',350,'b'),
    ev('request_closed',900,'a'),ev('request_closed',950,'b')])
  const woven=saved([ev('request_ordered',100,'a'),ev('request_ordered',150,'a'),ev('request_sent',300,'a'),ev('request_sent',350,'a'),
    ev('request_closed',900,'a'),ev('request_closed',950,'a')])
  const w=t.against(wovenLive,woven,'M')
  assert.equal(w.kind,'equal')
  assert.deepEqual([w.rows.length,w.unmatched],[0,2])
  // records diverge inside the first cycle: nothing before the divergence is compared
  const split=saved([other(0),...clean('a',100,300,900),ev('event_accepted',950,'',2),...clean('b',1000,1100,1200,2)])
  const s=t.against(d,split,'M')
  assert.equal(s.kind,'different')
  assert.deepEqual([s.limit,s.rows.map(x=>x.cycle.id)],[4,['a']])
  const short=saved([other(0),...clean('a',100,300,900)])
  assert.deepEqual([t.against(d,short,'M').kind,t.against(d,short,'M').rows.length],['prefix',1])
  // the same records under another machine, or without a name of the run: refused, nothing compared
  for(const m of ['Other','other','M '])assert.deepEqual(t.against(d,{...far,machine:m},'M'),{kind:'incompatible',limit:0,rows:[],unmatched:0,boundary:0,revision:0})
  for(const m of ['',undefined,null,5])assert.deepEqual(t.against(d,far,m),{kind:'unnamed',limit:0,rows:[],unmatched:0,boundary:0,revision:0})
  assert.equal(t.against(d,{...far,machine:'M'},'M').rows.length,3)
  assert.equal(t.against(d,null).kind,'none')
  // unstamped saved marks: the change is undefined, never a number
  const bare=saved([other(0),ev('request_ordered',100,'a'),ev('request_sent',null,'a'),ev('request_closed',900,'a')])
  const b=t.against(d,bare,'M').rows[0]
  assert.deepEqual([b.before,b.after,b.delta.before,b.delta.after],[null,null,null,null])
})

test('change, relation and the journal of a child',()=>{
  assert.deepEqual([t.change(null),t.change(0),t.change(1500),t.change(-5)],['изменение не определено','без изменения','дольше на 1,50 с','короче на 5 мс'])
  const span={from:400,to:600,first:2,last:3}
  assert.deepEqual(['inside','before','after','overlap','unknown'].map(k=>t.relation([100,900],{inside:span,before:{from:0,to:50},after:{from:1000,to:1100},overlap:{from:800,to:950},unknown:{from:null,to:5}}[k])),
    ['inside','before','after','overlap','unknown'])
  assert.equal(t.relation([null,900],span),'unknown')
  assert.equal(t.relation([100,900],null),'unknown')
  assert.equal(t.relation([900,100],span),'unknown')
  assert.equal(t.relation([100,900],{from:600,to:400}),'unknown')
  assert.match(t.childNote([other(400),other(300),other(600)],[100,900]),/идёт назад/)
  const events=[ev('machine_started',400,'',0),other(500),ev('machine_finished',600,'',2)]
  assert.equal(t.childNote(events,[100,900]),'журнал потомка №1 → №3 · 200 мс · внутри интервала родителя')
  assert.equal(t.childNote(events,[100,450]),'журнал потомка №1 → №3 · 200 мс · пересекает границу интервала родителя')
  assert.equal(t.childNote(events,[0,300]),'журнал потомка №1 → №3 · 200 мс · позже закрытия у родителя')
  assert.equal(t.childNote(events,[700,900]),'журнал потомка №1 → №3 · 200 мс · раньше заказа родителя')
  assert.equal(t.childNote([other(null)],[0,1]),'журнал потомка без отметок времени: положение не известно')
  assert.equal(t.childNote([],[0,1]),'журнал потомка пуст: положение не известно')
  assert.equal(t.childSpan(events).first,0)
})

test('read accepts a saved run and refuses what run-diff refuses',async()=>{
  const file=text=>({size:Buffer.byteLength(text),arrayBuffer:async()=>new TextEncoder().encode(text).buffer})
  const good=JSON.stringify({format:'alula-run-v1',machine:'M',versions:[{start:0,revision:1}],events:[{step:2,code:'accepted',state:null,at:5}],taken:null})
  assert.equal((await t.read(file(good))).events.length,1)
  for(const bad of [good.replace('"M"','"<x>"'),good.slice(0,-1),'{}'])await assert.rejects(t.read(file(bad)))
  await assert.rejects(t.read({size:t.MAX_BYTES+1}))
  await assert.rejects(t.read(null))
})

test('versions: a request is not joined across a border or a gap, and is not compared across an incompatible border',()=>{
  const events=[other(0),ev('request_ordered',100,'a'),ev('request_sent',300,'a'),other(350),ev('request_closed',400,'a'),
    ...clean('b',500,600,700),...clean('c',800,850,900)]
  const two=[{start:0,revision:1},{start:3,revision:2}]
  const d=t.ofEvents(events,two)
  assert.deepEqual(d.cycles.map(c=>c.id),['b','c'],'the close of a lies in the next segment: not its close')
  assert.deepEqual(d.open.map(c=>[c.id,c.kind,c.before]),[['a','open',200]],'a stays open in its own segment')
  assert.equal(d.issues.skips,1,'the close of a in the next segment belongs to nothing there')
  assert.deepEqual(d.versions,two)
  const plain=t.ofEvents(events)
  assert.deepEqual(plain.cycles.map(c=>c.id),['a','b','c'],'without versions there is one segment')
  const saved=versions=>({format:'alula-run-v1',machine:'M',versions,taken:null,events:events.map(x=>({step:x.step,code:x.code,state:'Run',at:x.at===undefined?null:x.at}))})
  // b: 5 → 6 → 7; c: 8 → 9 → 10
  const same=t.against(d,saved(two),'M')
  assert.deepEqual([same.rows.map(r=>r.cycle.id),same.boundary,same.revision],[['b','c'],0,0])
  const flat=t.against(d,saved([{start:0,revision:1}]),'M')
  assert.deepEqual([flat.rows.length,flat.boundary,flat.revision],[0,2,0],'the border of the live run is not in the file')
  const moved=t.against(d,saved([{start:0,revision:1},{start:6,revision:2}]),'M')
  assert.deepEqual([moved.rows.length,moved.boundary],[0,2],'a border inside b in the file, and the segment of c starts elsewhere')
  const otherRev=t.against(d,saved([{start:0,revision:1},{start:3,revision:5}]),'M')
  assert.deepEqual([otherRev.rows.length,otherRev.revision],[0,2])
  const unknown=t.against(d,saved([{start:0,revision:null},{start:3,revision:null}]),'M')
  assert.deepEqual(unknown.rows.map(r=>r.cycle.id),['b','c'],'an unknown revision on either side is no contradiction')
  // a gap of segments: records 0–4 belong to no version, b and c are in the segment after it
  const gap=t.ofEvents(events,[{start:0},{start:0},{start:5,revision:2}])
  assert.deepEqual([gap.cycles.map(c=>c.id),gap.open.length,gap.issues.skips],[['b','c'],0,0],'the records of a belong to no version: neither a cycle nor a countable skip')
  assert.deepEqual(t.against(gap,saved([{start:0,revision:1},{start:5,revision:2}]),'M').rows.map(r=>r.cycle.id),['b','c'])
  assert.equal(t.against(gap,saved([{start:0,revision:1},{start:5,revision:2}]),'M').rows.length,2,'what lies before the gap does not reach b and c')
  const rev=t.against(gap,saved([{start:0,revision:1},{start:5,revision:1}]),'M')
  assert.deepEqual([rev.rows.length,rev.revision],[0,2])
  // the run starts without a claimed version at 0
  const late=t.ofEvents(events,[{start:3,revision:2}])
  assert.deepEqual([late.cycles.map(c=>c.id),late.open.length],[['b','c'],0])
})
