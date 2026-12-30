// Version track of one instance: segments of the journal bound to a pinned version, with the visits
// of each segment and a break mark at every segment start. The data is an external fixture: the track
// claims no confirmed migration and no confirmed state carry-over across a break. The graph is not drawn; the
// host replaces the scheme from versionAt(). Only what the projection states is shown: a segment
// without a tree keeps its events and says the lines are not bound. Source strings reach the page
// through textContent only. paintVersions(root,model,cursor,seek) touches nothing but root.
// at()/paint() stay inside the closure: embedded in the shared module scope with other viewer
// parts, only versionTools and the two exported names are visible to the host.
const versionTools=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const list=v=>Array.isArray(v)?v:[]
const stateOf=e=>{const r=obj(obj(e).record),s=r.state??obj(e).state;return typeof s==='string'&&s?s:''}
const label=(v,fallback)=>{const s=typeof v==='string'?v.trim():'';return s||fallback}
const here=(cursor,n)=>Number.isSafeInteger(cursor)&&cursor>=0&&cursor<n

// A version owns every event from its start up to the next boundary, the tail included.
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
  if(!here(cursor,events.length))return null
  const seg=out.find(s=>cursor>=s.from&&cursor<=s.to)
  return seg?.kind==='version'?seg.version:null
}

// Everything the track shows except the cursor marks: [term, value, note for visit titles].
function factsOf(seg){
  const range='события №'+(seg.from+1)+'–№'+(seg.to+1)
  if(seg.kind==='gap')return [['Участок',range+'. События показаны из журнала, строки не привязаны ни к одному дереву.',' · версия не подтверждена']]
  const v=obj(seg.version),tree=obj(v.tree),hasTree=!!v.tree&&typeof v.tree==='object'
  return [
    ['Артефакт',label(v.artifact,'не указан'),''],
    ['Контракт',label(v.contract,'не указан'),''],
    ['Дерево',!v.tree?'отсутствует: события сохранены, строки к другой версии не привязаны':hasTree?'закреплено · состояний: '+(Array.isArray(tree.states)?tree.states.length:'неизвестно'):'неизвестного вида: строки не привязаны',hasTree?'':' · дерево отсутствует'],
    ['Участок',range,'']]
}

// Consecutive events of one state form a visit [state, first, last, entry]; returning to the state
// later counts as a new entry. Events without a state stay in their segment and are no visit.
function visitsOf(events,from,to){
  const out=[],seen=new Map()
  let s='',a=from
  const close=b=>{if(s)out.push([s,a,b,seen.get(s)])}
  for(let i=from;i<=to;i++){
    const cur=stateOf(events[i])
    if(cur===s)continue
    close(i-1)
    if(cur)seen.set(cur,(seen.get(cur)??0)+1)
    s=cur;a=i
  }
  close(to)
  return out
}

// The same plan for a new cursor means the same structure: only the cursor marks move and the
// focused button keeps its node. Any other change rebuilds the container.
const painted=new WeakMap()
const visitName=v=>v[0]+' · вход '+v[3]+(v[2]>v[1]?' · №'+(v[1]+1)+'–№'+(v[2]+1):' · №'+(v[1]+1))

function paint(root,model,cursor,seek){
  const doc=root.ownerDocument||document
  const el=(p,t,v='',cls)=>{
    const e=doc.createElement(t)
    if(v)e.textContent=v
    if(cls)e.className=cls
    p.append(e)
    return e
  }
  const style=(e,rules)=>{for(const [k,v] of Object.entries(rules))e.style[k]=v}
  const {events,out}=layout(model)
  const versions=list(obj(model).versions).filter(v=>Number.isSafeInteger(obj(v).start))
  root.hidden=!versions.length
  if(!versions.length){root.replaceChildren();painted.delete(root);return}
  const inside=(a,b)=>here(cursor,events.length)&&cursor>=a&&cursor<=b
  const plan=out.map((seg,i)=>({kind:seg.kind,bound:i>0,from:seg.from,to:seg.to,
    facts:factsOf(seg),visits:visitsOf(events,seg.from,seg.to)}))
  const key=JSON.stringify([events.length>0,plan])

  if(painted.get(root)===key){
    const boxes=[...root.getElementsByClassName('vx-seg')],buttons=[...root.getElementsByClassName('vx-go')],ranges=[...root.getElementsByClassName('vx-range')]
    let n=0
    plan.forEach((seg,i)=>{
      const active=inside(seg.from,seg.to)
      if(seg.kind==='version'){
        if(active)boxes[i].setAttribute('data-active','true');else boxes[i].removeAttribute('data-active')
        ranges[i].textContent=seg.facts[3][1]+(active?' · курсор здесь':'')
      }
      for(const v of seg.visits){
        const b=buttons[n++],current=inside(v[1],v[2])
        b.textContent=(current?'● ':'◇ ')+visitName(v)
        if(current)b.setAttribute('aria-current','step');else b.removeAttribute('aria-current')
      }
    })
    return
  }
  root.replaceChildren()
  painted.set(root,key)

  const notes={fontSize:'13px',overflowWrap:'anywhere'}
  const listStyle={listStyle:'none',margin:'6px 0 0',padding:'0',display:'flex',flexWrap:'wrap',gap:'6px'}
  const itemStyle={minWidth:'0',maxWidth:'100%'}
  const goStyle={minHeight:'44px',minWidth:'0',maxWidth:'100%',overflowWrap:'anywhere',textAlign:'left'}
  el(root,'p','Версии сценария','vx-title').style.fontWeight='700'
  style(el(root,'p',events.length
    ?'Источник: Внешняя фикстура. Каждый участок относится к событиям своей версии. Вход в состояние считается заново при каждом возвращении; повторный вход не стирает предыдущий.'
    :'Источник: Внешняя фикстура. Событий в истории нет: участки версий не построены.','vx-note'),notes)
  const row=el(root,'div','','vx-row')
  style(row,{display:'flex',flexWrap:'wrap',gap:'8px',alignItems:'stretch'})
  plan.forEach(seg=>{
    if(seg.bound)style(el(row,'p','│ Разрыв · перенос состояния не подтверждён · до события №'+seg.from+' и с события №'+(seg.from+1)+'.','vx-bound'),
      {flexBasis:'100%',minWidth:'0',margin:'0',fontWeight:'700',borderTop:'2px solid currentColor',paddingTop:'6px',overflowWrap:'anywhere'})
    const box=el(row,'div','','vx-seg')
    style(box,{flex:'1 1 260px',minWidth:'0',padding:'8px',border:'1px solid currentColor',borderStyle:seg.kind==='version'?'solid':'dashed',overflowWrap:'anywhere'})
    const active=inside(seg.from,seg.to)
    if(seg.kind==='version'){
      if(active)box.setAttribute('data-active','true')
      style(el(box,'p','Версия · события №'+(seg.from+1)+'–№'+(seg.to+1),'vx-head'),{margin:'0',fontWeight:'700'})
    }else el(box,'p','Версия не подтверждена','vx-gap').style.fontWeight='700'
    const facts=el(box,'dl','','vx-facts')
    style(facts,{margin:'4px 0',fontSize:'13px'})
    seg.facts.forEach(([term,value,note],k)=>{
      const pair=el(facts,'div','','vx-fact')
      style(pair,{display:'flex',flexWrap:'wrap',gap:'6px'})
      el(pair,'dt',term).style.fontWeight='700'
      const dd=el(pair,'dd',k===3&&seg.kind==='version'&&active?value+' · курсор здесь':value,k===3?'vx-range':'')
      dd.style.margin='0'
    })
    const ul=el(box,'ul','','vx-visits')
    style(ul,listStyle)
    for(const v of seg.visits){
      const current=inside(v[1],v[2]),li=el(ul,'li'),b=el(li,'button',(current?'● ':'◇ ')+visitName(v),'vx-go')
      style(li,itemStyle)
      style(b,goStyle)
      b.title='№'+(v[1]+1)+' · '+v[0]+' · вход '+v[3]+seg.facts[2]?.[2]
      b.onclick=()=>seek(v[1])
      if(current)b.setAttribute('aria-current','step')
    }
    if(!seg.visits.length)style(el(box,'p','Входов в состояние в участке нет.','vx-note'),notes)
  })
}
return {versionAt:at,paintVersions:paint}
})()
const {versionAt,paintVersions}=versionTools
export {versionAt,paintVersions}
