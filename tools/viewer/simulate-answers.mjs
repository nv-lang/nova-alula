// Build an offline lattice of own answers using the real transition function. Never start a host.
import {spawnSync} from 'node:child_process'
import {readFileSync, mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {join, resolve, dirname} from 'node:path'
import {tmpdir} from 'node:os'
import {pathToFileURL} from 'node:url'
import {validateBranch} from './inspect-branch.mjs'
import assert from 'node:assert/strict'
import {canonical} from './src/branch-compare.js'
import {ANSWERS_FORMAT, readAnswers} from './src/simulation.js'

const LIMITS={answers:64,depth:64,runs:4096,nodes:4096,title:120}
const hint='node simulate-answers.mjs CLI VIEWER MACHINE.json ANSWERS.json > simulation.html'

export function readSpec(spec){
  assert.ok(spec&&typeof spec==='object'&&Array.isArray(spec.answers),'answers: массив answers обязателен')
  assert.ok(spec.answers.length&&spec.answers.length<=LIMITS.answers,'answers: от 1 до '+LIMITS.answers+' ответов')
  const titles=new Set()
  spec.answers.forEach(({title,event},i)=>{
    assert.ok(typeof title==='string'&&title.trim()&&title.length<=LIMITS.title&&!titles.has(title),
      'answers: название '+(i+1)+' пустое, длинное или повторяется')
    titles.add(title)
    assert.ok(event&&typeof event==='object'&&!Array.isArray(event),'answers: событие '+(i+1)+' не объект')
  })
  const bound=(name,fallback)=>{
    const value=spec[name]??fallback
    assert.ok(Number.isInteger(value)&&value>=1&&value<=LIMITS[name],'answers: '+name+' от 1 до '+LIMITS[name])
    return value
  }
  validateBranch({title:'Start',input:spec.input})
  for(const {title,event} of spec.answers)validateBranch({title,events:[event]})
  return {input:spec.input,answers:spec.answers,depth:bound('depth',16),runs:bound('runs',256),nodes:bound('nodes',LIMITS.nodes)}
}

// run(snapshot,event,step) is one call of alula inspect. Equal snapshots at one depth share the future:
// the next events carry the step number and time of that depth, so another depth is another continuation.
export function buildLattice(tree,spec,run){
  const {input,answers,depth,runs,nodes:cap}=readSpec(spec)
  const stepOf=report=>({from:report.before.state,to:report.after.state,transition:report.transition,rows:report.matched_rows,
    orders:report.planned_orders.map(order=>order.kind)})
  const finish=report=>report.planned_orders.find(order=>order.kind==='finish')
  const inspect=(snapshot,event,step,title)=>{
    let report
    // Messages name the place only: a report, a snapshot or an input never enters them.
    const refuse=why=>{throw Error('inspect failed for answer "'+title+'" at step '+step+': '+why)}
    try{
      report=run(snapshot,event,step)
    }catch(error){
      // A parse error of Node quotes the text it read: it is replaced by a fixed reason.
      const why=error.code==='ENOENT'?'file unavailable':error instanceof SyntaxError?'отчёт не JSON':error.message
      throw Error('inspect failed for answer "'+title+'" at step '+step+': '+why)
    }
    if(!report||typeof report!=='object')refuse('отчёт не объект')
    if(report.machine!==tree.machine)refuse('отчёт называет другую машину')
    if(canonical(report.before)!==canonical(snapshot))refuse('отчёт называет другой снимок до шага')
    if(typeof report.after?.state!=='string'||!['stay','go'].includes(report.transition)
      ||!Array.isArray(report.matched_rows)||report.matched_rows.some(row=>typeof row!=='string')
      ||!Array.isArray(report.planned_orders)||report.planned_orders.some(order=>typeof order?.kind!=='string'))
      refuse('отчёт неполный')
    return report
  }
  const before={state:tree.initial,started:false,input:null,data:null}
  const first=inspect(before,{id:'sim-0',trace:'simulation',step:1,at:1000,kind:'input',name:'start',input:JSON.stringify(input)},1,'start')
  const ends=new Set((tree.states??[]).filter(s=>s?.kind==='end').map(s=>s.name))
  const end=report=>{const f=finish(report);return f?(f.failure===null?'finish':'failure'):ends.has(report.after.state)?'terminal':null}
  const nodes=[{step:stepOf(first),answer:-1,parent:-1,next:null,same:null,end:end(first),cut:null,snapshot:first.after,depth:0}]
  const keyOf=(after,depth)=>depth+'\n'+canonical(after)
  const seen=new Map([[keyOf(first.after,0),0]])
  const queue=[0]
  let left=runs
  while(queue.length){
    const index=queue.shift(),node=nodes[index]
    if(node.end)continue
    if(node.depth>=depth){node.cut='depth';continue}
    node.next={}
    for(const [answer,{title,event}] of answers.entries()){
      if(!left){node.cut='runs';break}
      // The cap counts every step, a shared one too, before it is computed.
      if(nodes.length>=cap){node.cut='nodes';break}
      left--
      const step=node.depth+2
      const report=inspect(node.snapshot,{id:'sim-'+(step-1),trace:'simulation',step,at:999+step,...event},step,title)
      const key=keyOf(report.after,node.depth+1)
      const shared=seen.get(key)
      // A finished twin keeps its own ending: its orders may differ from this step.
      const follow=end(report)||shared===undefined||nodes[shared].end!==null?undefined:shared
      const child={step:stepOf(report),answer,parent:index,next:null,same:follow??null,end:end(report),cut:null,
        snapshot:report.after,depth:node.depth+1}
      const target=nodes.push(child)-1
      node.next[answer]=target
      if(follow===undefined){
        seen.set(key,target)
        queue.push(target)
      }
    }
  }
  const lattice={format:ANSWERS_FORMAT,answers:answers.map(({title})=>title),
    nodes:nodes.map(({snapshot,depth,...node})=>node)}
  return readAnswers(lattice)
}

export function renderPage(tree,spec,run,view){
  const lattice=buildLattice(tree,spec,run)
  const html=view()
  const marker='<body>'
  assert.ok(html.includes(marker))
  const safe=JSON.stringify(lattice).replaceAll('<','\\u003c')
  return html.replace(marker,()=>marker+'<script type="application/json" id="simulation-cases">'+safe+'</script>')
}

if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
  const args=process.argv.slice(2)
  const root=mkdtempSync(join(tmpdir(),'alula-answers-'))
  let out=''
  try{
    assert.equal(args.length,4,hint)
    const [cli,viewer,file,answers]=args.map(p=>resolve(p))
    const bytes=readFileSync(file)
    const tree=JSON.parse(bytes)
    const machine=join(root,'machine.alula.json')
    const snapFile=join(root,'snapshot.json')
    const eventFile=join(root,'event.json')
    writeFileSync(machine,bytes)
    for(const name of ['registry.md','journal.md']){
      try{
        writeFileSync(join(root,name),readFileSync(join(dirname(file),name)))
      }catch(error){
        if(error.code!=='ENOENT')throw error
      }
    }
    const call=(binary,argv)=>spawnSync(binary.endsWith('.mjs')?process.execPath:binary,binary.endsWith('.mjs')?[binary,...argv]:argv,{cwd:root,encoding:'utf8',maxBuffer:16*1024*1024,timeout:30000})
    const run=(snapshot,event,step)=>{
      writeFileSync(snapFile,JSON.stringify(snapshot))
      writeFileSync(eventFile,JSON.stringify(event))
      const done=call(cli,['inspect',machine,snapFile,eventFile,'--json'])
      if(done.error)throw Error(done.error.message)
      // The CLI stderr may quote inputs and snapshots: it stays out of the message.
      if(done.status!==0)throw Error('код '+done.status)
      if(!done.stdout.trim())throw Error('пустой ответ inspect')
      return JSON.parse(done.stdout)
    }
    out=renderPage(tree,JSON.parse(readFileSync(answers,'utf8')),run,()=>{
      const done=call(viewer,[machine])
      if(done.error||done.status!==0)throw Error('viewer: код '+done.status)
      return done.stdout
    })
  }catch(error){
    console.error('simulate-answers: '+(error instanceof SyntaxError?'ошибка JSON':error.code==='ENOENT'?'файл недоступен: '+error.path:error.message))
    process.exitCode=1
  }finally{
    rmSync(root,{recursive:true,force:true})
  }
  if(out)process.stdout.write(out)
}
