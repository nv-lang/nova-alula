// One sequential reader per tab. Only a terminal packet can enter createViewerState.
function createPageReader({frozen=false}={}){
  const hex=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value)
  let epoch=0, generation='', next='', binding='', events=[], finished=false
  let boundary=0
  const seen=new Set()
  function clear(){
    epoch++
    boundary=0
    generation=next=binding=''
    events=[]
    seen.clear()
    finished=false
    return {kind:'clear'}
  }
  function ticket(){return {epoch,token:finished?generation:next}}
  function receive(t,p){
    if(t.epoch!==epoch||t.token!==ticket().token)return {kind:'stale'}
    if(!p||!hex(p.generation)||(generation&&generation!==p.generation))return clear()
    if(frozen){
      const size=p.verified_bytes
      if(finished||p.snapshot!==true||p.source_current!==null||
         !Number.isSafeInteger(size)||size<=0||size>160*1024*1024||
         (boundary&&boundary!==size))return clear()
      boundary=size
    }else if('snapshot' in p||'source_current' in p||'verified_bytes' in p)return clear()
    if(finished)return p.kind==='unchanged'?{kind:'unchanged'}:clear()
    const h=p.model?.history, rows=h?.events
    const id=JSON.stringify([h?.trace,h?.artifact,h?.contract])
    if(p.kind!=='page'||!hex(h?.trace)||!hex(h.artifact)||!hex(h.contract)||(binding&&binding!==id)||
       !Array.isArray(rows)||!rows.length||rows.length>50000||
       p.start!==events.length||!Number.isSafeInteger(p.count)||p.count!==events.length+rows.length||
       typeof p.complete!=='boolean'||(p.complete?p.next!=='':!hex(p.next)||seen.has(p.next)||p.next===p.generation)||
       !Array.isArray(h.taken)||!Array.isArray(h.journal)||(!p.complete&&(h.taken.length||h.journal.length))||
       !rows.every(e=>typeof e?.code==='string'&&e.code&&e.record&&typeof e.record==='object'&&!Array.isArray(e.record)))return clear()
    binding=id
    generation=p.generation
    next=p.next
    for(const row of rows)events.push(row)
    if(!p.complete){
      seen.add(next)
      return {kind:'partial',count:events.length}
    }
    finished=true
    const model={...p.model,history:{...h,events}}
    events=[]
    seen.clear()
    return {kind:'full',revision:generation,model}
  }
  return {ticket,receive,clear,boundary:()=>boundary,event:i=>events[i],count:()=>events.length}
}
