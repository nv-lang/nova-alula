// Delays of the runs of a family, on top of the request waits. Pure analysis for family.js: no DOM.
// ofEvents(events) reads one run's plain events [{code,step,state,request,at}] through
// waitTools.analyze and adds what the map of child runs needs: the confirmed intervals, their
// union and the unknown part. Overlapping and nested intervals are never added up: the union counts
// every stretch of time once, and the plain sum is shown only next to it as what it would have been.
// against(summary,saved,machine) sets the waits against a run saved by run-diff (alula-run-v1),
// only for the machine named by the run itself; no name or another name is a refusal, not a guess.
// That file
// holds no request identifiers, so a send and a close are bound to an order there only when no
// other request lies between them in the records; anything else is left unmatched, not guessed.
// The result is a reconstruction from equal records, never a recorded fact. relation() places a
// child's journal inside the parent's order interval; it is true only if the clocks of the two runs
// are comparable, which nothing here checks. In the bundle waits.js and run-diff.js come before.
const delayTools=(()=>{
const LIMIT=200
const MAX_BYTES=128*1024*1024
const REQUEST=/^request_/
const modelOf=(events,versions)=>({versions:(versions||[]).map(v=>({start:v.start})),history:{events:events.map(e=>({code:e.code,record:{step:e.step,state:e.state,request:e.request,at:e.at}}))}})
const runOf=events=>({machine:'family',events:events.map(e=>({step:e.step,code:e.code,state:e.state||null}))})
const gap=(x,y)=>x.at===null||y.at===null||y.at<x.at?null:y.at-x.at
const REL={unknown:'положение не известно',inside:'внутри интервала родителя',before:'раньше заказа родителя',
  after:'позже закрытия у родителя',overlap:'пересекает границу интервала родителя'}

// The union of intervals with both stamps: every stretch once. ms is null when nothing is confirmed.
function union(parts){
  const spans=parts.map(p=>[p.from,p.to]).filter(([a,b])=>Number.isSafeInteger(a)&&Number.isSafeInteger(b)&&b>=a).sort((x,y)=>x[0]-y[0]||x[1]-y[1])
  const merged=[]
  for(const s of spans){const last=merged.at(-1);if(last&&s[0]<=last[1])last[1]=Math.max(last[1],s[1]);else merged.push([s[0],s[1]])}
  return {ms:spans.length?merged.reduce((n,[a,b])=>n+b-a,0):null,parts:merged.map(([from,to])=>({from,to})),
    sum:spans.reduce((n,[a,b])=>n+b-a,0),count:spans.length,overlaps:spans.length-merged.length}
}
// versions: [{start, revision|null}] of the run. A request is one request inside its segment only
// (the layout of waits.js); across a version border or a gap of segments it is not joined.
function ofEvents(events,versions){
  const a=waitTools.analyze(modelOf(events,versions))
  const parts=[]
  for(const c of a.cycles)if(c.kind==='cycle'&&!c.reasons.length){
    if(c.before!==null)parts.push({from:c.o.at,to:c.s.at,phase:'before',cycle:c})
    if(c.after!==null)parts.push({from:c.s.at,to:c.c.at,phase:'after',cycle:c})
  }
  return {loaded:a.loaded,total:a.total,requests:a.requests,clean:a.clean,events,versions:versions||[],cycles:a.cycles,broken:a.broken,open:a.open,issues:a.issues,
    parts,before:union(parts.filter(p=>p.phase==='before')),after:union(parts.filter(p=>p.phase==='after')),wait:union(parts)}
}
// What has no duration, named and counted; empty when everything is measured.
function gaps(d){
  const out=[],add=(n,label)=>{if(n)out.push(label+' — '+n)}
  add(d.open.filter(c=>c.kind==='open').length,'закрытия в полученной истории нет')
  add(d.open.filter(c=>c.kind==='damaged').length,'не закрыто и последовательность повреждена')
  add(d.broken.length,'заказ оставлен повторным заказом')
  add(d.cycles.filter(c=>c.kind==='cycle'&&c.reasons.length).length,'цикл с оговорками')
  add(d.issues.unstamped,'отметок времени нет или они непригодны')
  return out
}
// machine is the name of the chosen run as its model states it (meta.machine). Without a name,
// or with another name than the saved run, nothing is compared: the records decide only inside
// one machine.
function against(d,saved,machine){
  const out={kind:'none',limit:0,rows:[],unmatched:0,boundary:0,revision:0}
  if(!saved)return out
  if(typeof machine!=='string'||!machine)return {...out,kind:'unnamed',revision:0}
  const live={...runOf(d.events),machine},diff=runDiff.compare(live,saved)
  out.kind=diff.kind
  if(diff.kind==='incompatible')return out
  out.limit=diff.kind==='equal'?live.events.length:diff.index
  const b=saved.events
  const left=indexRun(d.versions,d.events,out.limit),right=indexRun(saved.versions,b,out.limit)
  for(const c of d.cycles){
    if(c.kind!=='cycle'||c.reasons.length||c.c.i>=out.limit)continue
    // The segment of the order on both sides: the same start, no border inside the cycle, and the
    // revision, when both know it, the same. Anything else is not compared.
    const start=c.o.i,end=c.c.i
    const seg=left.at[start],other=right.at[start]
    if(!seg||!other||seg.start!==other.start||seg!==left.at[end]||other!==right.at[end]){out.boundary++;continue}
    if(seg.revision!==null&&other.revision!==null&&seg.revision!==other.revision){out.revision++;continue}
    if(right.pending[start]||right.requests[end]-right.requests[start]!==2){out.unmatched++;continue}
    const before=gap(b[c.o.i],b[c.s.i]),after=gap(b[c.s.i],b[c.c.i])
    out.rows.push({cycle:c,before,after,
      delta:{before:before===null||c.before===null?null:c.before-before,after:after===null||c.after===null?null:c.after-after}})
  }
  return out
}
function tally(rows){
  const one=()=>({longer:0,shorter:0,same:0,unknown:0})
  const out={count:rows.length,before:one(),after:one()}
  for(const r of rows)for(const phase of ['before','after']){
    const v=r.delta[phase]
    out[phase][v===null?'unknown':v>0?'longer':v<0?'shorter':'same']++
  }
  return out
}
const change=v=>v===null?'изменение не определено':v===0?'без изменения':v>0?'дольше на '+waitTools.span(v):'короче на '+waitTools.span(-v)
const tallyText=t=>{const side=n=>'дольше — '+n.longer+', короче — '+n.shorter+', без изменения — '+n.same+', изменение не определено — '+n.unknown
  return 'До отправки: '+side(t.before)+'. После отправки: '+side(t.after)+'.'}
// A saved record has no request ID. Count outstanding orders, including
// repeats, rather than assuming a nested close belongs to the newest one.
function indexRun(versions,events,limit){
  const starts=new Map()
  for(const v of versions)if(Number.isSafeInteger(v.start)&&v.start>=0)
    starts.set(v.start,starts.has(v.start)?null:{start:v.start,revision:v.revision??null})
  const at=[],pending=new Uint8Array(limit),requests=new Uint32Array(limit)
  let segment={start:0,revision:null},open=0,count=0
  for(let i=0;i<limit;i++){
    if(starts.has(i)){segment=starts.get(i);open=0}
    at.push(segment)
    pending[i]=open>0
    const code=events[i].code
    if(code==='request_ordered')open++
    if(code==='request_closed'&&open)open--
    if(REQUEST.test(code))count++
    requests[i]=count
  }
  return {at,pending,requests}
}
// The stretch of a journal: from its first to its last stamped record, or null.
function childSpan(events){
  let first=null,last=null
  for(const [i,e] of events.entries()){
    if(!Number.isSafeInteger(e.at))continue
    if(last!==null&&e.at<events[last].at)return null
    if(first===null)first=i
    last=i
  }
  return first===null?null:{from:events[first].at,to:events[last].at,first,last}
}
// Where a child's journal lies relative to the parent's order interval [order, close].
function relation(a,b){
  if(!a||!b||!Number.isSafeInteger(a[0])||!Number.isSafeInteger(a[1])||!Number.isSafeInteger(b.from)||!Number.isSafeInteger(b.to))return 'unknown'
  if(a[1]<a[0]||b.to<b.from)return 'unknown'
  if(b.to<a[0])return 'before'
  if(b.from>a[1])return 'after'
  if(b.from>=a[0]&&b.to<=a[1])return 'inside'
  return 'overlap'
}
function childNote(events,parentInterval){
  const s=childSpan(events)
  if(!s&&events.some(e=>Number.isSafeInteger(e.at)))return 'время в журнале потомка идёт назад: положение не известно'
  if(!s)return events.length?'журнал потомка без отметок времени: положение не известно':'журнал потомка пуст: положение не известно'
  return 'журнал потомка №'+(s.first+1)+' → №'+(s.last+1)+' · '+waitTools.span(s.to-s.from)+' · '+REL[relation(parentInterval,s)]
}
async function read(file){
  if(!file||!(file.size<=MAX_BYTES))throw Error('size')
  const data=await file.arrayBuffer()
  return runDiff.validate(JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(data)))
}
return {LIMIT,MAX_BYTES,union,reasonText:waitTools.reasonText,ofEvents,gaps,against,tally,tallyText,change,childSpan,relation,childNote,read,span:v=>waitTools.span(v)}
})()
export {delayTools}
