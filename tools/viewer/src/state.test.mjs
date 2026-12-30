// Unit tests for the one owner of the screen position. Pure Node, no browser: node --test tools/viewer/src/state.test.mjs
// The file is read the way the page embeds it: without the export line, in one shared module scope.
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const source=readFileSync(new URL('./state.js',import.meta.url),'utf8')
assert.match(source,/^export \{createViewerState\}\s*$/m,'the module ends with a single export line')
assert.match(source,/^const \{createViewerState\}=viewerState$/m,'the exported name is declared in the module scope')
assert.equal(/\bimport\b/.test(source.replace(/^\/\/.*$/gm,'')),false,'no imports: the file joins one script module')
// The page keeps its own `let revision` below this file: nothing of the page may be read while a state is created.
const {createViewerState}=runInNewContext(source.replace(/export \{createViewerState\}\s*$/,'')+'\n;({createViewerState})',{})
// The same text, this time inside a scope that declares the names of the page after it.
{
 const page=source.replace(/export \{createViewerState\}\s*$/,'')+'\nlet revision,model;({createViewerState,after:()=>[typeof revision,typeof model]})'
 const embedded=runInNewContext(page,{})
 assert.equal(typeof embedded.createViewerState,'function')
 assert.equal(typeof embedded.createViewerState({model:{},revision:''}).snapshot(),'object','no outer name is touched')
}

// Objects come from another realm, so they are compared by content.
const deeq=(a,b,message)=>assert.equal(JSON.stringify(a),JSON.stringify(b),message)
const hex=c=>c.repeat(64)
const ev=(state,step)=>({code:'step',record:{state,step}})
const states=['Ask','Run','Done']
const ask=ev('Ask',0),run=ev('Run',1),done=ev('Done',2)
const askRun=[ask,run],all=[ask,run,done]
// A projection. history true is the journal of `events`, null or 'absent' is a tree; an object is a patch over the journal.
// Every other option lies in the model itself (meta, versions, migration, explanation).
const model=(events,{trace='run/a',artifact='art',contract='c1',history=true,...rest}={})=>{
 // The controller grows the delivered array in place, so every projection owns a copy of the lines.
 const journal={trace,artifact,contract,step:events.length,state:events.at(-1)?.record?.state,events:[...events]}
 return {meta:{machine:'Probe',revision:1},...rest,...(history===true?{history:journal}:history==='absent'?{}:history&&typeof history==='object'?{history:{...journal,...history}}:{history})}
}
const full=(events,revision,extra={})=>({kind:'full',model:events===null?null:model(events,extra),revision})
const reset=(revision,count,events,extra={})=>({kind:'reset',base:'',revision,count,model:events===null?null:model(events,extra)})
// The server answer: the whole projection, with only the tail in history.events.
const append=(base,revision,count,tail,extra={})=>({kind:'append',base,revision,count,model:model(tail,extra)})
const watch=s=>{const log=[];const off=s.subscribe((snap,change)=>log.push({snap,change}));return{log,off}}
const kinds=w=>w.log.map(x=>x.change.kind)
const last=w=>w.log.at(-1).snap
const open=(events=askRun,revision=hex('1'))=>createViewerState({live:true,model:model(events),revision})

test('offline: a tree opens on no event with and without history, an instance on the last one; seek pauses, follow returns',()=>{
 for(const history of [null,'absent']){
  const tree=createViewerState({model:model([],{history})}),h=tree.snapshot().model.history
  deeq([tree.live,tree.snapshot().cursor,tree.snapshot().follow,tree.snapshot().events.length,Object.hasOwn(tree.snapshot().model,'history')?h:'absent'],
   [false,-1,true,0,history],'history '+history)
  assert.equal(tree.seek(0),false)
  assert.equal(tree.receive(append('',hex('1'),1,[ask])),'resync','an empty base continues nothing')
  assert.equal(tree.open(null,''),'cleared')
  deeq([tree.snapshot().model,tree.snapshot().cursor,tree.revision],[null,-1,''])
 }
 const lost=createViewerState({model:null})
 deeq([lost.snapshot().model,lost.snapshot().link,lost.snapshot().cursor,lost.run],[null,'idle',-1,1])
 const none=createViewerState()
 deeq([none.snapshot().model,none.run,none.revision,none.snapshot().link],[null,0,'','idle'])
 const s=createViewerState({model:model(all)}),w=watch(s)
 assert.equal(s.revision,'','an archive has no revision')
 deeq([s.snapshot().cursor,s.snapshot().follow,s.snapshot().run,s.snapshot().link,s.snapshot().events.length],[2,true,1,'idle',3])
 assert.equal(s.seek(1),true)
 deeq([s.snapshot().cursor,s.snapshot().follow],[1,false])
 assert.equal(s.seek(99),true);assert.equal(s.snapshot().cursor,2)
 assert.equal(s.seek(-4),true);assert.equal(s.snapshot().cursor,0)
 assert.equal(s.seek('1'),false);assert.equal(s.seek(1.5),false)
 assert.equal(s.follow(false),false,'already paused: nothing is declared again')
 assert.equal(s.follow(true),true)
 deeq([s.snapshot().cursor,s.snapshot().follow],[2,true])
 deeq([...new Set(kinds(w))],['cursor','follow'])
})

test('live: the tail moves a following cursor and leaves a paused position, choice and local view alone',()=>{
 const s=open(),w=watch(s)
 deeq([s.revision,s.snapshot().link,s.snapshot().cursor,s.run],[hex('1'),'idle',1,1],'the first page proves no link')
 assert.equal(s.receive(append(hex('1'),hex('2'),3,[done],{history:{step:3,state:'Done'}})),'appended')
 deeq([s.snapshot().cursor,s.snapshot().events.length,s.snapshot().model.history.state,s.snapshot().model.history.step,s.revision,s.snapshot().link],
  [2,3,'Done',3,hex('2'),'ok'])
 deeq(s.snapshot().events,all,'the tail is attached after the open lines')
 deeq(kinds(w),['link','append'],'the first answer restores the link and declares the tail')
 const w2=watch(s)
 s.seek(1);s.select({kind:'edge',id:'Ask#1'});s.setLocal({zoom:1.5,scroll:120})
 const before=s.snapshot().events,selection=s.snapshot().selection
 assert.equal(s.receive(append(hex('2'),hex('3'),4,[ev('End',3)],{history:{step:4,state:'End'}})),'appended')
 const now=s.snapshot()
 assert.equal(now.events,before,'the same array grows: nothing is copied')
 deeq([now.cursor,now.follow,now.selection,now.local,now.model.history.state,now.model.history.step],[1,false,selection,{zoom:1.5,scroll:120},'End',4])
 deeq(kinds(w2),['cursor','select','local','append'])
 assert.equal(w2.log.at(-1).change.added,1)
 assert.equal(s.follow(true),true)
 assert.equal(s.snapshot().cursor,3,'back to the last event')
})

test('a tail without lines (the snapshot changed) renews the projection and keeps the position',()=>{
 const s=open();s.seek(0);s.select({kind:'node',id:'Ask'});s.setLocal('zoom',2)
 const before=s.snapshot().events,w=watch(s)
 assert.equal(s.receive(append(hex('1'),hex('4'),2,[],{history:{step:7,state:'Run'}})),'appended')
 assert.equal(s.snapshot().events,before)
 deeq([s.snapshot().cursor,s.snapshot().selection,s.snapshot().local,s.snapshot().model.history.step,s.revision],[0,{kind:'node',id:'Ask'},{zoom:2},7,hex('4')])
 deeq(kinds(w),['link','append'])
 assert.equal(w.log.at(-1).change.added,0)
})

test('an unchanged journal declares nothing while the link stands; the same tail twice stands once',()=>{
 const s=open([ask]),w=watch(s)
 assert.equal(s.receive({kind:'unchanged',revision:hex('1')}),'unchanged')
 deeq(kinds(w),['link'],'only the restored link is announced')
 s.setLocal('x',1)
 assert.equal(s.receive(append(hex('1'),hex('2'),2,[run])),'appended')
 assert.equal(s.receive(append(hex('1'),hex('2'),2,[run])),'unchanged','the same tail delivered twice')
 assert.equal(s.snapshot().events.length,2,'the second line stands once')
 assert.equal(s.receive({kind:'unchanged',revision:hex('2')}),'unchanged')
 deeq(kinds(w),['link','local','append'])
})

test('an append that does not continue the open journal asks for the server reset',()=>{
 const cases=[
  ['middle replaced at the same length',append(hex('f'),hex('2'),3,[done])],
  ['a late reader',append(hex('0'),hex('2'),3,[run,done])],
  ['count beyond the tail',append(hex('1'),hex('2'),4,[done])],
  ['count shorter',append(hex('1'),hex('2'),2,[done])],
  ['other trace',append(hex('1'),hex('2'),3,[done],{trace:'other/run'})],
  ['other contract',append(hex('1'),hex('2'),3,[done],{contract:'c2'})],
  ['other artifact',append(hex('1'),hex('2'),3,[done],{artifact:'art-2'})],
  ['revision equal to its base',append(hex('1'),hex('1'),3,[done])],
  ['base is not a string',append(undefined,hex('2'),3,[done])]]
 for(const [name,m] of cases){
  const s=open(),w=watch(s)
  assert.equal(s.receive(m),'resync',name+' '+JSON.stringify(m).slice(0,90))
  deeq([s.snapshot().events.length,s.snapshot().revision,s.snapshot().model.history.step],[2,hex('1'),2],'nothing is attached: '+name)
  deeq([s.snapshot().link,kinds(w)],['resync',['resync']],name)
  assert.equal(w.log.length,1,'one resync is announced once: '+name)
  // The open revision confirmed by name is enough to stand again: it is the host that waits for the reset.
  assert.equal(s.receive({kind:'unchanged',revision:hex('1')}),'unchanged',name)
  deeq(kinds(w),['resync','link'],name)
  assert.equal(s.receive(reset(hex('1'),2,askRun)),'opened')
  deeq([s.snapshot().link,s.snapshot().run,s.snapshot().cursor,s.snapshot().events.length,s.snapshot().events===undefined],
   ['ok',1,1,2,false],'the reset restores the link: '+name)
  deeq(w.log.map(x=>x.change.kind),['resync','link','full'],name)
 }
})

test('a reset of the same run keeps the position, the pause and the local view; another binding resets them',()=>{
 const s=open()
 s.seek(1);s.follow(false);s.select({kind:'edge',id:'Run#1'});s.setLocal('zoom',2)
 const w=watch(s)
 assert.equal(s.receive(reset(hex('9'),2,askRun)),'opened')
 deeq([s.snapshot().cursor,s.snapshot().follow,s.snapshot().selection,s.snapshot().local,s.snapshot().run,s.revision],[1,false,{kind:'edge',id:'Run#1'},{zoom:2},1,hex('9')])
 deeq(w.log.at(-1).change,{kind:'full',run:1,changed:false,joined:true})
 for(const change of [{trace:'run/b'},{artifact:'art-2'},{contract:'c2'},{versions:[{start:0}]},{migration:{report_sha256:hex('e')}},
  {meta:{machine:'Other',revision:1}},{meta:{machine:'Probe',revision:2}}]){
  const t=open(),tw=watch(t)
  t.seek(0);t.follow(false);t.select({kind:'edge',id:'Ask#1'});t.setLocal('zoom',2)
  const before=t.snapshot().events
  assert.equal(t.receive(reset(hex('1'),2,askRun,change)),'opened',JSON.stringify(change))
  deeq([t.snapshot().run,t.snapshot().cursor,t.snapshot().follow,t.snapshot().selection,t.snapshot().local,t.snapshot().events===before],
   [2,1,true,null,{},false],JSON.stringify(change))
  deeq(tw.log.at(-1).change,{kind:'full',run:2,changed:true,joined:false})
  assert.equal(t.receive(append(hex('1'),hex('3'),3,[done],change)),'appended','the tail continues the new run: '+JSON.stringify(change))
 }
})

test('a reset whose count is not the length of its projection is refused; only the server sends one, with an empty base',()=>{
 const s=open(),w=watch(s)
 assert.equal(s.receive(reset(hex('9'),3,askRun)),'resync')
 assert.equal(s.receive({...reset(hex('9'),2,askRun),base:hex('1')}),'reject')
 for(const m of [reset('zz',2,askRun),reset(hex('9'),-1,[ask]),reset(hex('9'),2.5,askRun),reset(hex('9'),0,[ev('x',0)],{history:{events:'x'}})])
  assert.equal(s.receive(m),'reject',JSON.stringify(m))
 deeq([s.revision,kinds(w),s.snapshot().link],[hex('1'),['resync'],'resync'])
 assert.equal(s.receive(reset('',2,askRun)),'opened','an archive has no revision')
 deeq([s.revision,s.snapshot().link],['','ok'])
 assert.equal(s.receive(reset(hex('9'),5,null)),'cleared','a lost model is cleared whatever the count')
 deeq([s.snapshot().model,s.revision],[null,''])
})

test('a whole projection: the same revision keeps the open array, more lines keep the choice, other lines start another run',()=>{
 const s=open(),w=watch(s)
 s.seek(1);s.follow(false);s.select({kind:'node',id:'Run'});s.setLocal('zoom',2)
 const events=s.snapshot().events
 assert.equal(s.receive(full(askRun,hex('1'),{explanation:{step:1}})),'opened')
 assert.equal(s.snapshot().events,events,'a confirmed revision spares the walk over the journal')
 deeq([s.snapshot().selection,s.snapshot().model.explanation.step,w.log.at(-1).change],[{kind:'node',id:'Run'},1,{kind:'full',run:1,changed:false,joined:true}])
 // The same run grew while this reader was away: a whole answer with the lines it missed.
 assert.equal(s.receive(full(all,hex('c'))),'opened')
 deeq([s.snapshot().events.length,s.snapshot().cursor,s.snapshot().selection,s.snapshot().local,s.snapshot().run,w.log.at(-1).change],
  [3,1,{kind:'node',id:'Run'},{zoom:2},1,{kind:'full',run:1,changed:false,joined:false}])
 // The same trace over other lines is another run, also when the lines only became fewer.
 for(const [index,other] of [[ask,ev('Other',1),done],[ask]].entries()){
  assert.equal(s.receive(full(other,hex('d'))),'opened')
  deeq([s.snapshot().run,s.snapshot().cursor,s.snapshot().follow,s.snapshot().selection,s.snapshot().local,s.snapshot().events.length,w.log.at(-1).change],
   [2+index,other.length-1,true,null,{},other.length,{kind:'full',run:2+index,changed:true,joined:false}])
 }
 // An archive has no revision, so the lines themselves are compared.
 assert.equal(s.receive(full([ask],'')),'opened')
 deeq([s.snapshot().run,s.revision,w.log.at(-1).change],[3,'',{kind:'full',run:3,changed:false,joined:true}])
 assert.equal(s.receive(full([ask,run],hex('e'))),'opened','other revision, same lines and more: the position stands')
 deeq([s.snapshot().run,s.snapshot().cursor,s.snapshot().events.length,w.log.at(-1).change.joined],[3,1,2,false],'following reads the new last event')
})

test('a tree keeps its position through whole projections of the same binding, with history null or without events',()=>{
 for(const history of [null,'absent']){
  const s=createViewerState({live:true,model:model([],{history})}),w=watch(s)
  assert.equal(s.seek(0),false,'no events, no cursor')
  assert.equal(s.select({kind:'node',id:'Ask'}),true);s.setLocal('zoom',2)
  assert.equal(s.receive({kind:'full',model:model([],{history}),revision:hex('1')}),'opened')
  assert.equal(s.receive(reset(hex('2'),0,[],{history})),'opened')
  deeq([s.snapshot().selection,s.snapshot().local,s.snapshot().events.length,Object.hasOwn(s.snapshot().model,'history')?s.snapshot().model.history:'absent'],
   [{kind:'node',id:'Ask'},{zoom:2},0,history])
  assert.equal(s.receive({kind:'full',model:{meta:{machine:'Other'}},revision:hex('3')}),'opened')
  deeq([s.snapshot().selection,s.snapshot().run],[null,2],'another binding is another run')
  assert.equal(s.receive({kind:'full',model:{history:{events:'x'}},revision:hex('4')}),'reject')
  deeq(kinds(w),['select','local','link','full','full','full'])
 }
})

test('a lost model clears everything; a late answer after destroy changes nothing',()=>{
 const s=createViewerState({live:true,model:null}),w=watch(s)
 deeq([s.snapshot().model,s.snapshot().cursor,s.revision,s.run],[null,-1,'',1])
 s.receive(full([ask],hex('1')))
 s.seek(0);s.setLocal('zoom',2)
 assert.equal(s.receive(full([ask],hex('1'))),'opened')
 assert.equal(s.receive(full(null,hex('1'))),'cleared')
 deeq([last(w).model,last(w).events.length,last(w).cursor,last(w).follow,last(w).selection,last(w).local,last(w).run,last(w).revision],
  [null,0,-1,true,null,{},3,''])
 deeq(kinds(w),['link','full','cursor','local','full','clear'])
 s.receive(reset(hex('1'),1,[ask]))
 const r=s.run
 assert.equal(s.destroy(),true)
 assert.equal(s.destroy(),false)
 for(const answer of [full([ev('Nope',0)],hex('1')),append(hex('1'),hex('2'),2,[run]),{kind:'unchanged',revision:hex('1')},reset(hex('2'),2,askRun)])
  assert.equal(s.receive(answer,r),'destroyed',answer.kind)
 assert.equal(s.open(model([ask]),hex('1')),'destroyed')
 deeq([s.seek(0),s.follow(true),s.select({}),s.setLocal('a',1),s.disconnect()],[false,false,false,false,false])
 assert.equal(typeof s.subscribe(()=>{}),'function')
 deeq([s.snapshot().model,s.snapshot().events.length,s.snapshot().cursor,s.revision],[null,0,-1,''])
 deeq(kinds(w),['link','full','cursor','local','full','clear','full','destroy'],'a cleared screen keeps its link')
})

test('a stale answer of a run left behind is refused by its run number',()=>{
 const s=open(),w=watch(s)
 const old=s.run
 s.receive(full([ask],hex('1'),{trace:'run/b'}))
 for(const answer of [append(hex('1'),hex('2'),2,[run]),{kind:'unchanged',revision:hex('1')},reset(hex('2'),2,askRun),full(askRun,hex('1'))])
  assert.equal(s.receive(answer,old),'stale',answer.kind)
 deeq([kinds(w),s.snapshot().events.length,s.snapshot().run],[['link','full'],1,2])
 assert.equal(s.receive({kind:'unchanged',revision:hex('1')}),'unchanged')
})

test('a broken link keeps the last frame and is announced once each way',()=>{
 const s=open(),w=watch(s)
 assert.equal(s.disconnect(),true)
 assert.equal(s.disconnect(),false)
 deeq([s.snapshot().link,kinds(w)],[ 'lost',['link']])
 assert.equal(s.receive(append(hex('9'),hex('a'),3,[done])),'resync')
 assert.equal(s.receive({kind:'unchanged',revision:hex('1')}),'unchanged')
 deeq([s.snapshot().link,kinds(w)],[ 'ok',['link','resync','link']])
})

test('a message of another shape is refused without touching the state',()=>{
 const s=open(),w=watch(s)
 const before=JSON.stringify(s.snapshot())
 const shaped=[null,undefined,42,'x',{},model([ask]),{kind:'delta'},{kind:'append'},{kind:'full'},{kind:'full',model:model([])},
  {kind:'full',model:model([]),revision:7},{kind:'full',model:model([]),revision:'abc'},{kind:'full',model:7,revision:hex('1')},
  {kind:'full',model:{history:{events:'x'}},revision:hex('1')},
  {kind:'append',base:hex('1'),revision:hex('2'),count:'3',model:model([done])},
  {kind:'append',base:hex('1'),revision:hex('2'),count:3,model:{history:{events:'not a list'}}},
  {kind:'append',base:hex('1'),revision:'zz',count:3,model:model([done])},{kind:'append',base:hex('1'),revision:'',count:3,model:model([done])},
  {kind:'append',base:hex('1'),revision:hex('2'),count:-1,model:model([done])}]
 for(const m of shaped){
  assert.equal(s.receive(m),'reject',JSON.stringify(m))
  assert.equal(JSON.stringify(s.snapshot()),before,'untouched by '+JSON.stringify(m))
 }
 // Shaped like an answer, but not continuing the open journal.
 for(const m of [{kind:'append',base:hex('1'),revision:hex('2'),count:3,model:{meta:{}}},append(hex('1'),hex('2'),3,[done],{history:null})])
  assert.equal(s.receive(m),'resync',JSON.stringify(m))
 deeq(kinds(w),['resync'],'only the refusals that look like answers ask for a reset')
 // Losing the machine binding must never update the graph.
 assert.equal(s.receive(append(hex('1'),hex('2'),3,[done],{meta:null})),'resync')
})

test('subscribers leave, a repeated choice is not declared, and a long tail is not spread',()=>{
 const s=open([ask]),a=watch(s),b=watch(s)
 b.off()
 assert.equal(s.select({kind:'node',id:'Ask'}),true)
 assert.equal(s.select({kind:'node',id:'Ask'}),false)
 assert.equal(s.select(null),true);assert.equal(s.select(null),false)
 assert.equal(s.setLocal('k',1),true);assert.equal(s.setLocal({k:1}),false);assert.equal(s.setLocal({}),false)
 deeq([kinds(a).join(),kinds(b).join()],['select,select,local',''])
 const many=Array.from({length:100000},(_,i)=>ev('S'+i,i+1))
 assert.equal(s.receive(append(hex('1'),hex('b'),100001,many)),'appended')
 deeq([s.snapshot().events.length,s.snapshot().cursor,a.log.at(-1).change.added,s.revision],[100001,100000,100000,hex('b')])
 assert.equal(s.snapshot().live,true)
})

test('the trace stays a comparison only: it is not copied into the position outside the model',()=>{
 const s=open([ask])
 s.receive(append(hex('1'),hex('2'),2,[run]))
 const {model:m,events,...position}=s.snapshot()
 assert.equal(JSON.stringify(position).includes('run/a'),false)
 deeq(Object.keys(m.history).sort(),['artifact','contract','events','state','step','trace'])
})

test('two viewers of the same initial projection own independent arrays',()=>{
 const first=model([ask])
 Object.freeze(first.history.events)
 const left=createViewerState({model:first,revision:hex('1')})
 const right=createViewerState({model:first,revision:hex('1')})
 assert.equal(left.receive(append(hex('1'),hex('2'),2,[run])),'appended')
 assert.equal(right.snapshot().events.length,1)
 assert.equal(first.history.events.length,1)
})
