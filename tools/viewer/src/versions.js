// Version track of one instance: segments of the journal bound to a pinned version, with the visits
// of each segment and the confirmed boundaries between versions. The graph is not drawn here; the
// host replaces the scheme from versionAt(). Only what the projection states is shown: a segment
// without a tree keeps its events and says the lines are not bound. Source strings reach the page
// through textContent only. paintVersions(root,model,cursor,seek) touches nothing but root.
// at()/paint() stay inside the closure: embedded in the shared module scope with other viewer
// parts, only versionTools and the two exported names are visible to the host.
const versionTools=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const list=v=>Array.isArray(v)?v:[]
const record=e=>obj(obj(e).record)
const stateOf=e=>{const r=record(e),s=r.state??obj(e).state;return typeof s==='string'&&s?s:''}
const label=(v,fallback)=>{const s=typeof v==='string'?v.trim():'';return s||fallback}

// Journal order of versions: valid starts only, ascending. Positions nobody claims stay a gap.
// Two records claiming one start are not a confirmed binding, so that start becomes a gap too.
function layout(model){
  const events=list(obj(obj(model).history).events)
  const found=new Map()
  for(const v of list(obj(model).versions)){
    const start=obj(v).start
    if(!Number.isSafeInteger(start)||start<0||start>=events.length)continue
    found.set(start,found.has(start)?null:v)
  }
  const starts=[...found.keys()].sort((a,b)=>a-b)
  const out=[]
  let at=0
  for(const start of starts){
    const v=found.get(start)
    if(v){
      if(start>at)out.push({kind:'gap',from:at,to:start})
      out.push({kind:'version',from:start,version:v})
      at=Infinity
      continue
    }
    out.push({kind:'gap',from:Math.min(at,start),to:start})
    at=start+1
  }
  if(events.length&&at<events.length)out.push({kind:'gap',from:at})
  out.forEach((s,i)=>{s.to=(out[i+1]?.from??events.length)-1})
  // Neighbouring gaps form one unconfirmed stretch.
  for(let i=out.length-1;i>0;i--)if(out[i].kind==='gap'&&out[i-1].kind==='gap'){out[i-1].to=out[i].to;out.splice(i,1)}
  return {events,out}
}

function at(model,cursor){
  const {events,out}=layout(model)
  if(!Number.isSafeInteger(cursor)||cursor<0||cursor>=events.length)return null
  const seg=out.find(s=>cursor>=s.from&&cursor<=s.to)
  return seg?.kind==='version'?seg.version:null
}

function paint(root,model,cursor,seek){
  const doc=root.ownerDocument||document
  const el=(p,t,v='',cls)=>{
    const e=doc.createElement(t)
    if(v)e.textContent=v
    if(cls)e.className=cls
    p.append(e)
    return e
  }
  const {events,out}=layout(model)
  root.replaceChildren()
  const versions=list(obj(model).versions).filter(v=>Number.isSafeInteger(obj(v).start))
  root.hidden=!versions.length
  if(!versions.length)return
  const style=(e,rules)=>{for(const [k,v] of Object.entries(rules))e.style[k]=v}
  const here=Number.isSafeInteger(cursor)&&cursor>=0&&cursor<events.length
  const inside=(a,b)=>here&&cursor>=a&&cursor<=b
  const segment=out.find(s=>inside(s.from,s.to))

  el(root,'p','Версии сценария','vx-title').style.fontWeight='700'
  const note=el(root,'p',events.length
    ?'Каждый участок относится к событиям своей версии. Вход в состояние считается заново при каждом возвращении; повторный вход не стирает предыдущий.'
    :'Событий в истории нет: участки версий не построены.','vx-note')
  style(note,{fontSize:'13px',overflowWrap:'anywhere'})

  const row=el(root,'div','','vx-row')
  style(row,{display:'flex',flexWrap:'wrap',gap:'8px',alignItems:'stretch'})
  const button=(p,name,title,current,go)=>{
    const b=el(p,'button',(current?'● ':'◇ ')+name,'vx-go')
    style(b,{minHeight:'44px',minWidth:'0',maxWidth:'100%',overflowWrap:'anywhere',textAlign:'left'})
    b.title=title
    b.onclick=()=>go()
    if(current)b.setAttribute('aria-current','step')
    return b
  }
  for(const seg of out){
    if(seg.kind==='version'&&out[out.indexOf(seg)-1]?.kind==='version'){
      const line=el(row,'p','│ Граница смены версии: после события №'+seg.from+' действует следующая версия.','vx-bound')
      style(line,{flexBasis:'100%',minWidth:'0',margin:'0',fontWeight:'700',borderTop:'2px solid currentColor',paddingTop:'6px',overflowWrap:'anywhere'})
    }
    const box=el(row,'div','','vx-seg')
    style(box,{flex:'1 1 260px',minWidth:'0',padding:'8px',border:'1px solid currentColor',borderStyle:seg.kind==='version'?'solid':'dashed',overflowWrap:'anywhere'})
    const n=seg.from+1,k=seg.to+1,range='события №'+n+'–№'+k
    if(seg.kind==='gap'){
      el(box,'p','Версия не подтверждена','vx-gap').style.fontWeight='700'
      el(box,'p','События показаны из журнала, строки не привязаны ни к одному дереву. '+range+'.','vx-note').style.fontSize='13px'
      const ul=el(box,'ul','','vx-visits')
      visits(events,seg.from,seg.to,(s,a,b,entry)=>{
        button(ul,s+' · вход '+entry+(b>a?' · №'+(a+1)+'–№'+(b+1):' · №'+(a+1)),'№'+a+' · '+s+' · вход '+entry+' · версия не подтверждена',inside(a,b),()=>seek(a))
      })
      style(ul,{listStyle:'none',margin:'6px 0 0',padding:'0',display:'flex',flexWrap:'wrap',gap:'6px'})
      continue
    }
    const v=obj(seg.version),tree=obj(v.tree),hasTree=!!v.tree&&typeof v.tree==='object'
    const current=segment===seg
    if(current)box.setAttribute('data-active','true')
    const head=el(box,'p','Версия с события №'+n,'vx-head')
    style(head,{margin:'0',fontWeight:'700'})
    const facts=el(box,'dl','','vx-facts')
    style(facts,{margin:'4px 0',fontSize:'13px'})
    for(const [name,value] of [
      ['Артефакт',label(v.artifact,'не указан')],
      ['Контракт',label(v.contract,'не указан')],
      ['Дерево',!v.tree?'отсутствует: события сохранены, строки к другой версии не привязаны':hasTree?'закреплено · состояний: '+(Array.isArray(tree.states)?tree.states.length:'неизвестно'):'неизвестного вида: строки не привязаны'],
      ['Участок',range+(current?' · текущая версия':'')]]){
      const pair=el(facts,'div','','vx-fact')
      style(pair,{display:'flex',flexWrap:'wrap',gap:'6px'})
      el(pair,'dt',name).style.fontWeight='700'
      el(pair,'dd',value).style.margin='0'
    }
    const ul=el(box,'ul','','vx-visits')
    style(ul,{listStyle:'none',margin:'6px 0 0',padding:'0',display:'flex',flexWrap:'wrap',gap:'6px'})
    visits(events,seg.from,seg.to,(s,a,b,entry)=>{
      button(ul,s+' · вход '+entry+(b>a?' · №'+(a+1)+'–№'+(b+1):' · №'+(a+1)),'№'+a+' · '+s+' · вход '+entry+(hasTree?'':' · дерево отсутствует'),inside(a,b),()=>seek(a))
    })
    if(!ul.children.length)el(box,'p','Входов в состояние в участке нет.','vx-note').style.fontSize='13px'
  }
}

// Consecutive events of one state form a visit; returning to the state later counts as a new entry.
// Events without a state stay in their segment and are not a visit of their own.
function visits(events,from,to,put){
  const seen=new Map()
  let s='',a=from
  const close=b=>{if(s)put(s,a,b,seen.get(s))}
  for(let i=from;i<=to;i++){
    const cur=stateOf(events[i])
    if(cur===s)continue
    close(i-1)
    if(cur)seen.set(cur,(seen.get(cur)??0)+1)
    s=cur;a=i
  }
  close(to)
}
return {versionAt:at,paintVersions:paint}
})()
const {versionAt,paintVersions}=versionTools
export {versionAt,paintVersions}
