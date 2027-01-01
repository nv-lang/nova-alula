// The toy inspect here is not Alula. It only exercises how the lattice is built.
import assert from 'node:assert/strict'
import test from 'node:test'
import {mkdtempSync,writeFileSync,readFileSync,rmSync,chmodSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {buildLattice,renderPage,readSpec} from './simulate-answers.mjs'
import {readAnswers,createWalk} from './src/simulation.js'

const tree={kind:'machine',machine:'Toy',initial:'Ask'}
const spec={input:{n:1},answers:[
  {title:'Ответить да',event:{kind:'answered',name:'answer',input:'yes'}},
  {title:'Ответить нет',event:{kind:'answered',name:'answer',input:'no'}},
  {title:'Таймер',event:{kind:'expired',name:'tick'}}]}
const rowsOf={yes:['Ask#1'],no:['Ask#2'],tick:[]}
// yes: Ask → Review → Done (finish). no: Ask → Ask, ticks add up in data and end by 3.
const inspect=(snapshot,event,step)=>{
  const key=event.input??event.name
  const data={...(snapshot.data??{})}
  if(event.kind==='input')return {machine:'Toy',before:snapshot,after:{...snapshot,state:'Ask',started:true,data},transition:'stay',matched_rows:[],planned_orders:[]}
  const last=event.kind==='expired'?(data.ticks??0)+1:null
  if(last)data.ticks=last
  const state=snapshot.state==='Ask'&&key==='yes'?'Review':snapshot.state==='Review'&&key==='yes'?'Done':
    last===3?'Done':snapshot.state
  const orders=snapshot.state==='Done'?[]:state==='Done'?[{kind:'finish',failure:null,text:'PRIVATE_RESULT'}]:
    key==='tick'?[{kind:'save',args:['SECRET_ARG']}] :[]
  return {machine:'Toy',before:JSON.parse(JSON.stringify(snapshot)),after:{...snapshot,state,data},transition:'go',
    matched_rows:rowsOf[key]??[],planned_orders:orders}
}
const build=(extra={},run=inspect)=>buildLattice(tree,{...spec,...extra},run)

test('start, answers, sharing at one depth only, and finish',()=>{
  const lattice=build({depth:3})
  assert.equal(lattice.format,'alula-answers-v1')
  assert.deepEqual(lattice.answers,['Ответить да','Ответить нет','Таймер'])
  const nodes=lattice.nodes
  const start=nodes[0]
  assert.deepEqual(start.step,{from:'Ask',to:'Ask',transition:'stay',rows:[],orders:[]})
  assert.deepEqual([start.answer,start.parent,start.same,start.end,start.cut],[-1,-1,null,null,null])
  assert.deepEqual(Object.keys(start.next),['0','1','2'])
  const yes=nodes[start.next[0]],no=nodes[start.next[1]]
  assert.deepEqual(yes.step,{from:'Ask',to:'Review',transition:'go',rows:['Ask#1'],orders:[]})
  assert.deepEqual(no.step,{from:'Ask',to:'Ask',transition:'go',rows:['Ask#2'],orders:[]})
  // An equal snapshot one step deeper keeps its own continuation: its next events carry other step and time.
  assert.equal(no.same,null,'no returns to the start snapshot at another depth and is not a twin of the start')
  assert.ok(nodes[no.next[0]].step.to==='Review')
  assert.deepEqual([nodes[no.next[0]].step.to,nodes[no.next[0]].same],['Review',nodes[1].next[1]],'the same state at the same depth follows its first visit')
  assert.equal(nodes[no.next[1]].same,null,'Ask at depth two is not Ask at depth one')
  // A step is never computed twice for an equal snapshot at one depth.
  assert.ok(nodes.some(node=>node.same!==null))
  const done=nodes[yes.next[0]]
  assert.equal(done.step.to,'Done')
  assert.equal(done.end,'finish')
  assert.deepEqual(done.next,{},'a finished step opens no answers')
  // Snapshots, arguments and results never reach the page.
  const text=JSON.stringify(lattice)
  for(const secret of ['SECRET_ARG','PRIVATE_RESULT','snapshot','data','ticks'])assert.equal(text.includes(secret),false,secret)
  // The ending through ticks is its own node: a different snapshot, no twin of the finish above.
  let ticks=1
  for(let node=0;nodes[node].end===null;){node=nodes[node].next[2];ticks++}
  assert.equal(nodes[0].next[2]>0,true)
  assert.equal(ticks,4,'the start and three ticks')
  assert.equal(nodes.length,28)
})

test('a continuation that branches by step number, time or event id is not merged across depths',()=>{
  // The snapshot is the same before every "yes" here. Only the coordinates of the event tell the steps apart.
  const timed=key=>(snapshot,event)=>{
    const data={}
    if(event.kind==='input')return {machine:'Toy',before:snapshot,after:{state:'Ask',started:true,data},transition:'stay',matched_rows:[],planned_orders:[]}
    const late=key(event)
    const state=event.input==='yes'?(late?'Late':'Review'):'Ask'
    return {machine:'Toy',before:snapshot,after:{state,started:true,data},transition:'go',matched_rows:[],planned_orders:[]}
  }
  const two={input:null,depth:3,answers:[{title:'да',event:{kind:'answered',name:'a',input:'yes'}},{title:'нет',event:{kind:'answered',name:'a',input:'no'}}]}
  const walkTo=(lattice,path)=>{const walk=createWalk(lattice);for(const answer of path)walk.choose(answer);return lattice.nodes[walk.node]}
  for(const [key,why] of [[event=>event.step>=4,'step'],[event=>event.at>=1003,'time'],[event=>event.id!=='sim-1'&&event.id!=='sim-2','id']]){
    const lattice=buildLattice(tree,two,timed(key))
    assert.equal(walkTo(lattice,[1,0]).step.to,'Review',why+': yes at step three')
    assert.equal(walkTo(lattice,[1,1,0]).step.to,'Late',why+': the same snapshot, yes one step later')
    assert.equal(walkTo(lattice,[0]).step.to,'Review',why+': yes at step two')
    // Only a visit at the same depth can supply a continuation.
    const ask1=walkTo(lattice,[1]),ask2=walkTo(lattice,[1,1])
    assert.deepEqual([ask1.same,ask2.same],[null,lattice.nodes.indexOf(walkTo(lattice,[0,1]))],why)
    assert.equal(lattice.nodes.filter(node=>node.step.to==='Late').length,2,why+': two incoming paths at the late step')
  }
})

test('depth, run and node limits name their cut and stop the walk there',()=>{
  const deep=build({depth:1})
  assert.deepEqual(deep.nodes.map(node=>node.cut),[null,'depth','depth','depth'])
  assert.equal(deep.nodes.length,4)
  let calls=0
  const few=build({runs:5},(...args)=>{calls++;return inspect(...args)})
  assert.equal(calls,6,'the start spends one run, five are left for answers')
  assert.equal(few.nodes[0].cut,null)
  assert.deepEqual(Object.keys(few.nodes[0].next),['0','1','2'])
  // Review spends two runs and is cut before its third answer; its children are never expanded.
  assert.equal(few.nodes[1].cut,'runs')
  assert.deepEqual(Object.keys(few.nodes[1].next),['0','1'])
  assert.deepEqual([few.nodes[2].cut,few.nodes[3].cut],['runs','runs'])
  calls=0
  const small=build({nodes:5,depth:4},(...args)=>{calls++;return inspect(...args)})
  assert.equal(small.nodes.length,5,'the cap counts steps, shared or not')
  assert.equal(calls,5,'nothing is computed beyond the cap')
  assert.deepEqual(small.nodes.map(node=>node.cut),[null,'nodes','nodes','nodes',null])
  assert.equal(small.nodes[4].end,'finish')
  const walk=createWalk(small)
  walk.choose(1)
  assert.deepEqual(walk.answers(),[])
})

test('a failed or inconsistent inspect refuses the whole page without printing a snapshot, an input or a report',()=>{
  const secrets=['PRIVATE_SNAPSHOT','PRIVATE_INPUT','PRIVATE_REPORT']
  const clean=error=>{for(const secret of secrets)assert.equal(error.message.includes(secret),false,secret+' leaked: '+error.message)}
  let run=(snapshot,event,step)=>{if(step===3&&event.kind==='expired')throw Error('boom');return inspect(snapshot,event,step)}
  assert.throws(()=>build({depth:2},run),error=>{clean(error);return /inspect failed for answer "Таймер" at step 3: boom/.test(error.message)})
  run=()=>{throw new SyntaxError('x PRIVATE_REPORT "SECRET" is not valid JSON')}
  assert.throws(()=>build({},run),/inspect failed for answer "start" at step 1: отчёт не JSON/)
  run=()=>{const e=Error('x');e.code='ENOENT';e.path='/PRIVATE_SNAPSHOT';throw e}
  assert.throws(()=>build({},run),error=>{clean(error);return /file unavailable/.test(error.message)})

  const tweak=change=>(snapshot,event)=>{
    const report=inspect(snapshot,event)
    return event.kind==='input'?report:change(report,JSON.parse(JSON.stringify(snapshot)))
  }
  const refuses=(change,why)=>assert.throws(()=>build({},tweak(change)),error=>{clean(error);return error.message==='inspect failed for answer "Ответить да" at step 2: '+why})
  refuses(report=>({...report,machine:'PRIVATE_REPORT'}),'отчёт называет другую машину')
  refuses((report,snapshot)=>({...report,before:{...snapshot,state:'PRIVATE_SNAPSHOT',input:'PRIVATE_INPUT'}}),'отчёт называет другой снимок до шага')
  refuses(report=>({...report,planned_orders:'PRIVATE_REPORT'}),'отчёт неполный')
  refuses(report=>({...report,after:null}),'отчёт неполный')
  refuses(report=>({...report,matched_rows:1}),'отчёт неполный')
  refuses(()=>'PRIVATE_REPORT','отчёт не объект')
  for(const key of ['id','trace','step'])assert.throws(()=>readSpec({answers:[{title:'x',event:{kind:'answered',name:'ok',[key]:1}}]}),/invalid_event/)
  assert.throws(()=>readSpec({answers:[]}),/от 1 до 64/)
  assert.throws(()=>readSpec({answers:[{title:' ',event:{}}]}),/название 1/)
  assert.throws(()=>readSpec({answers:[{title:'a',event:{}},{title:'a',event:{}}]}),/название 2/)
  assert.throws(()=>readSpec({answers:[{title:'a',event:[]}]}),/событие 1/)
  assert.throws(()=>readSpec({answers:[{title:'a',event:{kind:"progress",name:"step"}}],depth:65}),/depth/)
  assert.throws(()=>readSpec({answers:[{title:'a',event:{kind:"progress",name:"step"}}],runs:0}),/runs/)
})

test('page keeps the viewer markup and escapes the data',()=>{
  const html=renderPage(tree,{...spec,answers:[{title:'</script><b>x</b>',event:{kind:'expired',name:'t'}}]},inspect,
    ()=>'<html><body><p>Viewer</p></body></html>')
  assert.match(html,/^<html><body><script type="application\/json" id="simulation-cases">/)
  assert.equal(html.includes('</script><b>'),false)
  assert.ok(html.includes('\\u003c/script>'))
  const data=JSON.parse(html.match(/id="simulation-cases">([^<]+)<\/script>/)[1])
  assert.deepEqual(readAnswers(data).answers,['</script><b>x</b>'])
})

test('the command writes nothing on a refusal and names the failing answer',()=>{
  const root=mkdtempSync(join(tmpdir(),'answers-cli-'))
  try{
    const w=(name,text)=>{const file=join(root,name);writeFileSync(file,name.endsWith('.mjs')?'#!/usr/bin/env node\n'+text:text);chmodSync(file,0o755);return file}
    const machine=w('m.alula.json',JSON.stringify(tree))
    const answers=w('a.json',JSON.stringify({...spec,depth:2}))
    const cli=w('cli.mjs',`import {readFileSync} from 'node:fs'
      const [event]=process.argv.slice(5)
      const e=JSON.parse(readFileSync(event,'utf8'))
      if(e.kind!=='input'){console.error('refused PRIVATE_STDERR');process.exit(3)}
      const tree=JSON.parse(readFileSync(process.argv[3],'utf8')),snapshot=JSON.parse(readFileSync(process.argv[4],'utf8'))
      process.stdout.write(JSON.stringify({machine:tree.machine,before:snapshot,after:snapshot,transition:'stay',matched_rows:[],planned_orders:[]}))`)
    const viewer=w('viewer.mjs',`import {resolve} from 'node:path'
      if(process.argv[2]!==resolve('machine.alula.json'))process.exit(4)
      process.stdout.write('<html><body></body></html>')`)
    const args=[fileURLToPath(new URL('./simulate-answers.mjs',import.meta.url)),cli,viewer,machine,answers]
    const bad=spawnSync(process.execPath,args,{encoding:'utf8'})
    assert.equal(bad.status,1)
    assert.equal(bad.stdout,'')
    assert.match(bad.stderr,/inspect failed for answer "Ответить да" at step 2: код 3\n$/)
    assert.equal(bad.stderr.includes('PRIVATE_STDERR'),false,'the CLI stderr stays out of the message')
    w('cli.mjs',`import {readFileSync} from 'node:fs'
      const tree=JSON.parse(readFileSync(process.argv[3],'utf8')),snapshot=JSON.parse(readFileSync(process.argv[4],'utf8')),e=JSON.parse(readFileSync(process.argv[5],'utf8'))
      const after={...snapshot,state:e.kind==='input'?'Ask':e.input==='yes'&&snapshot.state==='Ask'?'Review':snapshot.state}
      process.stdout.write(JSON.stringify({machine:tree.machine,before:snapshot,after,transition:e.kind==='input'?'stay':'go',matched_rows:[],planned_orders:[]}))`)
    const good=spawnSync(process.execPath,args,{encoding:'utf8'})
    assert.equal(good.status,0,good.stderr)
    assert.throws(()=>readFileSync(join(root,'registry.md')),/ENOENT/)
    assert.throws(()=>readFileSync(join(root,'snapshot.json')),/ENOENT/,'the temp folder is removed')
    assert.ok(good.stdout.endsWith('</script></body></html>'))
    const data=JSON.parse(good.stdout.match(/id="simulation-cases">([^<]+)<\/script>/)[1])
    // Start, three answers from Ask (two back to Ask are twins), and Review with two more visits that share its snapshot.
    assert.equal(data.nodes.length,10)
    assert.deepEqual(data.nodes.map(node=>node.same),[null,null,null,2,null,4,4,4,null,8])
    writeFileSync(answers,'PRIVATE_REPLY invalid')
    const broken=spawnSync(process.execPath,args,{encoding:'utf8'})
    assert.equal(broken.status,1)
    assert.equal(broken.stdout,'')
    assert.ok(!broken.stderr.includes('PRIVATE_REPLY'))
  }finally{
    rmSync(root,{recursive:true,force:true})
  }
})

test('start coordinates match the live editor and terminal states stop expansion',()=>{
  let calls=0
  const lattice=buildLattice({...tree,states:[{kind:'end',name:'Ask'}]},spec,(before,event)=>{
    calls++
    assert.deepEqual([event.id,event.trace,event.step,event.at],['sim-0','simulation',1,1000])
    return inspect(before,event)
  })
  assert.equal(calls,1)
  assert.equal(lattice.nodes[0].end,'terminal')
  for(const extra of [{matched_rows:[{value:'PRIVATE'}]},{transition:{value:'PRIVATE'}},{planned_orders:[{kind:{value:'PRIVATE'}}]}])
    assert.throws(()=>build({},(before,event)=>({...inspect(before,event),...extra})),e=>!e.message.includes('PRIVATE')&&e.message.includes('неполный'))
})
