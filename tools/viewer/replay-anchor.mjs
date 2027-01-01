// Local-v1 only. The native viewer checks artifact, contract, trace and side files
// on this private copy before we inspect its committed history.
import {readFileSync, writeFileSync, lstatSync, mkdirSync, existsSync} from 'node:fs'
import {join,basename} from 'node:path'
import {isDeepStrictEqual} from 'node:util'
import {inspectSequence,LIMITS} from './inspect-branch.mjs'

const required=['machine.alula.json','registry.md','executor.toml','input.json','artifact','inst.snapshot','inst.events']
const optional=['prepared','environment','inst.journal','journal.md']
function check(ok) {
  if(!ok) throw Error('Несогласованный снимок local-v1')
}

export function copyInstance(source,root) {
  const id=basename(source)
  check(id && !existsSync(join(source,'viewer.history.json')))
  const dir=join(root,id)
  mkdirSync(dir)
  for(const name of [...required,...optional]) {
    const path=join(source,name)
    if(optional.includes(name)&&!existsSync(path)) continue
    const info=lstatSync(path)
    const limit=name==='machine.alula.json'?LIMITS.machine:name.startsWith('inst.')?LIMITS.output:LIMITS.side
    check(info.isFile()&&info.size<=limit)
    const data=readFileSync(path)
    check(data.length===info.size)
    writeFileSync(join(dir,name),data)
  }
  for(const name of [...required,...optional]) {
    const path=join(source,name),copy=join(dir,name)
    if(!existsSync(copy)) check(!existsSync(path))
    else {
      const expected=readFileSync(copy),info=lstatSync(path)
      check(info.isFile()&&info.size===expected.length&&expected.equals(readFileSync(path)))
    }
  }
  return dir
}

const read=path=>new TextDecoder('utf-8',{fatal:true}).decode(readFileSync(path))
const number=n=>Number.isSafeInteger(n)&&n>=0
export async function replayAnchors(cli,dir) {
  const machine=join(dir,'machine.alula.json')
  const tree=JSON.parse(read(machine))
  const frame=JSON.parse(read(join(dir,'inst.snapshot')))
  const saved=JSON.parse(frame.data)
  const raw=read(join(dir,'inst.events'))
  check(raw.endsWith('\n')&&number(tree.revision)&&number(saved.step)&&frame.step===saved.step)
  const rows=raw.slice(0,-1).split('\n').map(line=>JSON.parse(line))
  const accepted=[],points=[],states=[]
  const ids=new Set()
  let last=0
  for(const [index,row] of rows.entries()) {
    const {step,trace,cause,request,at,event:{code,params}}=row
    check(trace===saved.trace&&number(step)&&step>=last&&step<=saved.step&&number(at))
    check(!['reply_discarded','answer_edited','answer_replayed'].includes(code))
    if(code==='engine_resumed') check(step>last)
    last=step
    if(code==='event_accepted') {
      check((accepted.at(-1)?.step??0)<step&&typeof cause==='string'&&cause)
      check(!ids.has(cause)&&typeof request==='string')
      ids.add(cause)
      states.push(row.state)
      const {kind,name,input=''}=params
      check(typeof kind==='string'&&typeof name==='string'&&typeof input==='string')
      accepted.push({id:cause,trace,step,at,kind,name,input,...(request?{request}:{})})
    }
    if(code==='snapshot_ordered') {
      const current=accepted.at(-1)
      check(current?.step===step&&current.id===cause&&params.step===String(step))
      check(points.at(-1)?.step!==step)
      points.push({index,step,at,state:row.state,position:accepted.length-1})
    }
  }
  check(last===saved.step&&rows.at(-1).state===saved.state.state)
  if(!accepted.length)return new Map()
  check(accepted[0].kind==='input'&&accepted[0].name==='start')
  check(accepted[0].input===read(join(dir,'input.json')))
  const {steps,snapshots}=await inspectSequence(cli,machine,accepted)
  // Engine.commit stamps every entry of a step with the resulting state.
  check(snapshots.every((snapshot,i)=>snapshot.state===states[i]))
  check(isDeepStrictEqual(snapshots.at(-1),saved.state))
  const result=new Map()
  for(const {index,step,at,state,position} of points) {
    const snapshot=snapshots[position]
    check(snapshot.state===state&&steps[position].orders.includes('save'))
    if(steps[position].orders.includes('finish')||tree.states.some(s=>s.name===state&&s.kind==='end'))continue
    result.set(index,{step,at,snapshot,reference:steps.slice(position+1)})
  }
  return result
}
