// Time view of the received history. Only what the records prove is placed on the axis:
// an event is positioned by its own record.at, an interval needs both ends stamped, a request
// lane needs ordered, sent and closed events of the same request in time order. Everything else
// is listed as missing, never guessed. Source-derived strings reach the page through textContent only.
// mountTimeview(root,model,cursor,seek) renders once and returns update(model,cursor) with .destroy().
// The axis shows a window of at most WINDOW stamped events around the cursor. The index of one
// events array is kept across mounts by identity, so a seek costs the window, not the history.
const mountTimeview=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const stamp=r=>Number.isSafeInteger(r?.at)&&Math.abs(r.at)<=8.64e15?r.at:null
const codes={machine_started:'Старт',instance_pinned:'Закрепление',event_accepted:'Событие принято',request_ordered:'Запрос заказан',
  request_sent:'Запрос отправлен',snapshot_ordered:'Снимок',engine_resumed:'Возобновление',machine_finished:'Финиш',request_closed:'Запрос закрыт'}
  const codeName=c=>codes[c]||(/^[a-z_]{1,40}$/.test(c)?c:'событие без названия')
const stepOf=(e,n)=>{const s=obj(obj(e[n.i]).record).step;return Number.isInteger(s)?s:'—'}
const WINDOW=150,ROWS=12,LANES=30

function span(ms){
  if(ms<1000)return ms+' мс'
  if(ms<60000)return (ms/1000).toFixed(2).replace('.',',')+' с'
  return Math.floor(ms/60000)+' мин '+Math.round(ms%60000/1000)+' с'
}
function moment(at){
  const d=new Date(at)
  return Number.isNaN(d.getTime())?'—':d.toISOString().slice(0,23).replace('T',' ')+' UTC'
}

// Timed events in time order (history order breaks ties); the rest keep their places.
function split(events){
  const timed=[],missing=[]
  const at=e=>stamp(obj(obj(e).record))
  events.forEach((e,i)=>{(at(e)===null?missing:timed).push({i,at:at(e)})})
  timed.sort((a,b)=>a.at-b.at||a.i-b.i)
  return {timed,missing}
}

// ordered → sent → closed of one request, each later event not earlier in time than its predecessor.
function requests(events){
  const lanes=new Map(),open=new Map()
  let broken=0
  const lane=id=>{if(!lanes.has(id))lanes.set(id,[]);return lanes.get(id)}
  events.forEach((e,i)=>{
    const r=obj(obj(e).record),id=r.request,at=stamp(r),code=obj(e).code,prev=open.get(id)
    if(typeof id!=='string'||!id.trim())return
    if(code==='request_ordered'&&(!prev||prev.closed)){
      open.set(id,{ordered:{i,at},depth:1})
      return
    }
    if(!prev||!['request_ordered','request_sent','request_repeated','request_closed'].includes(code))return
    if(prev.closed){broken++;return}
    const closing=code==='request_closed'
    if(code==='request_ordered'||code==='request_repeated'||(!closing&&prev.seenSend)){
      // Remove only the provisional segment of this attempt. Earlier closed cycles stand.
      if(!prev.conflict&&prev.sent){
        const parts=lanes.get(id)
        parts.pop()
        if(!parts.length)lanes.delete(id)
      }
      prev.conflict=true
      if(code==='request_ordered')prev.depth++
      broken++
      return
    }
    if(closing)prev.closed=--prev.depth===0
    else prev.seenSend=true
    if(prev.conflict)return
    const from=closing?prev.sent:prev.ordered
    if(!from||at===null||from.at===null||at<from.at){broken++;return}
    const part={from,to:{i,at},kind:code}
    lane(id).push(part)
    if(!closing)prev.sent={i,at}
  })
  return {lanes,broken}
}

// Everything any window needs, built once per events array: places in time order, places of the
// unstamped events and the request parts touching each place.
function build(events){
  const {timed,missing}=split(events),{lanes,broken}=requests(events)
  const pos=new Int32Array(events.length).fill(-1),mpos=new Int32Array(events.length).fill(-1),partsAt=[]
  timed.forEach((n,k)=>{pos[n.i]=k})
  missing.forEach((n,k)=>{mpos[n.i]=k})
  for(const [id,parts] of lanes)for(const part of parts)for(const end of [part.from,part.to]){
    const k=pos[end.i]
    if(k>=0)(partsAt[k]??=[]).push({id,part})
  }
  return {events,length:events.length,cap:events.length,timed,missing,lanes,broken,pos,mpos,partsAt,win:null,mwin:null}
}
// An index belongs to exactly one events array, recognised by identity and length. A tail appended
// in place extends the index when every new event is stamped, in time order with its predecessor
// in the tail and the last stamped event, and names no request: time order and request lanes then
// cannot change. Anything else — a new array, a replaced record, a shorter array, an unstamped,
// unordered or requesting tail — is indexed again in full.
const indexed=new WeakMap()
function extend(ix,events){
  const n=events.length
  if(n<ix.length)return null
  const tail=events.slice(ix.length),last=ix.timed.at(-1)?.at
  const stamps=tail.map(e=>{const r=obj(obj(e).record);return typeof r.request==='string'&&r.request?null:stamp(r)})
  if(stamps.some((at,k)=>at===null||(k?at<stamps[k-1]:last!==undefined&&at<last)))return null
  if(n>ix.cap){
    const grown=new Int32Array(Math.max(n,ix.cap*2)).fill(-1)
    grown.set(ix.pos)
    ix.pos=grown
    ix.cap=grown.length
  }
  stamps.forEach((at,k)=>{const i=ix.length+k;ix.pos[i]=ix.timed.length;ix.timed.push({i,at})})
  ix.length=n
  return ix
}
function index(events){
  const hit=indexed.get(events)
  if(!hit)return indexed.set(events,build(events)),indexed.get(events)
  return hit.length===events.length?hit:extend(hit,events)||(indexed.set(events,build(events)),indexed.get(events))
}
// First place of the window around the cursor. A cursor inside the shown window keeps it where it
// is; without a cursor the window shows the latest events.
function place(saved,pos,n){
  const w=Math.min(WINDOW,n)
  if(pos<0)return n-w
  if(saved!==null&&pos>=saved&&pos<saved+w)return saved
  return Math.max(0,Math.min(n-w,pos-(w>>1)))
}

// Rows along one lane for items in nondecreasing order: a row is free once its last end lies
// pitch percent (a mark plus slack for a scrollbar) behind the item start. An item that fits none
// of the first cap rows gets tier -1.
function pack(items,pitch,cap){
  const occ=[]
  let head=0,made=0
  for(const it of items){
    if(head<occ.length&&it.a-occ[head].x>=pitch)it.tier=occ[head++].tier
    else if(occ.length-head>=cap)it.tier=-1
    else it.tier=made++
    if(it.tier>=0)occ.push({x:it.b,tier:it.tier})
  }
  return made
}

function mountTimeview(root,model,cursor,seek){
  const el=(p,t,v='',cls)=>{const e=document.createElement(t);e.textContent=v;if(cls)e.className=cls;p.append(e);return e}
  const share=(at,lo,hi)=>(at-lo)/(hi-lo||1)*100
  const label='min(28%, 10em)'
  const lane=(box,name)=>{
    const row=el(box,'div','','tv-row');row.style.display='flex';row.style.alignItems='center';row.style.gap='10px';row.style.minHeight='34px'
    const l=el(row,'span',name,'tv-name');l.style.flex='none';l.style.width=label;l.style.overflowWrap='anywhere'
    const t=el(row,'div','','tv-track');t.style.position='relative';t.style.flex='1';t.style.minWidth='0';t.style.height='100%'
    return t
  }
  const segment=(p,tier,a,b,title,i)=>{
    const seg=el(p,'button','','tv-span')
    for(const [k,v] of Object.entries({position:'absolute',top:(tier*30+9)+'px',height:'16px',padding:'0',minWidth:'2px',borderRadius:'4px',overflow:'visible'}))seg.style[k]=v
    seg.style.left=a+'%';seg.style.width=(b-a)+'%'
    seg.title=title;seg.onclick=()=>seek(i);seg.dataset.tv='span'
    return seg
  }
  let expanded=false
  function update(next,current=-1){
    model=next
    root.replaceChildren()
    const wrap=el(root,'div','','tv')
    const h=obj(obj(model).history)
    if(!Array.isArray(h.events)){el(wrap,'p','История не загружена: время событий не известно.','tv-note');return}
    const events=h.events
    if(!events.length){el(wrap,'p','Событий в истории нет.','tv-note');return}
    const ix=index(events),{timed,missing}=ix
    const w=Math.min(WINDOW,timed.length),mw=Math.min(WINDOW,missing.length)
    const pos=ix.pos[current]??-1,mpos=ix.mpos[current]??-1
    el(wrap,'p','С отметкой времени: '+timed.length+' из '+events.length+'. Отметки — record.at полученных записей; время этого экрана не используется.','tv-note')
    // One handler for every control of the view: the arrow keys move from the cursor in the order of
    // the list the focused control belongs to. The host remounts the view and refocuses the cursor.
    wrap.onkeydown=e=>{
      const key=e?.key,unstamped=e?.target?.dataset?.tv==='missing',seq=unstamped?missing:timed
      const here=unstamped?mpos:pos,step={ArrowRight:1,ArrowLeft:-1,PageDown:unstamped?mw:w,PageUp:-(unstamped?mw:w)}[key]
      let to=null
      if(key==='Home')to=0
      else if(key==='End')to=seq.length-1
      else if(step)to=here<0?(step>0?(unstamped?ix.mwin:ix.win):null):here+step
      if(to===null)return
      to=Math.max(0,Math.min(seq.length-1,to))
      if(to===here)return
      e.preventDefault();e.stopPropagation();seek(seq[to].i)
    }
    const missingList=()=>{
      if(!missing.length)return
      const start=mpos<0?(ix.mwin??0):place(ix.mwin,mpos,missing.length)
      ix.mwin=start
      el(wrap,'p','Без отметки времени ('+missing.length+'), в порядке истории — на оси не показаны'+
        (missing.length>mw?', показаны '+(start+1)+'–'+(start+mw)+' из '+missing.length+'; ← → и PageUp, PageDown листают этот список':'')+':','tv-note')
      const row=el(wrap,'div','','tv-missing');row.style.display='flex';row.style.flexWrap='wrap';row.style.gap='6px'
      for(const n of missing.slice(start,start+mw)){
        const b=el(row,'button','№'+(n.i+1)+' · '+codeName(obj(events[n.i]).code),'tv-missing-item')
        if(n.i===current){b.setAttribute('aria-current','step');b.style.background='#e2edff'}
        b.onclick=()=>seek(n.i);b.dataset.tv='missing';b.dataset.step=n.i
      }
    }
    if(!timed.length){el(wrap,'p','Ни одна запись не содержит отметки времени: ось не строится.','tv-note');missingList();return}
    const lo=timed[0].at,hi=timed.at(-1).at
    el(wrap,'p',moment(lo)+' → '+moment(hi)+' · '+span(hi-lo),'tv-note')
    const start=place(ix.win,pos,timed.length)
    ix.win=start
    const shown=timed.slice(start,start+w),wlo=shown[0].at,whi=shown.at(-1).at
    if(timed.length>w)el(wrap,'p','Окно по времени: №'+(shown[0].i+1)+' → №'+(shown.at(-1).i+1)+' из '+timed.length+
      ' с отметками. Клавиши: ← → соседнее событие, PageUp и PageDown на окно, Home и End к краям.','tv-note')
    const scroll=el(wrap,'div','','tv-scroll');scroll.style.overflow='auto'
    const box=el(scroll,'div','','tv-grid');box.style.padding='0 18px'
    const ticks=lane(box,'Время')
    for(const n of [shown[0],shown.at(-1)].filter((v,k)=>!k||whi!==wlo)){
      const t=el(ticks,'span',n.at===wlo?'0 с':span(whi-wlo),'tv-tick');t.style.position='absolute';t.style.top='0';t.style.fontSize='11px';t.style.whiteSpace='nowrap'
      t.style.transform=n.at===wlo?'none':'translateX(-100%)';t.style.left=share(n.at,wlo,whi)+'%'
      ticks.style.height='34px'
    }
    const marks=lane(box,'События')
    // Marks sit by time while times are told apart at this width; a dense or coincident run becomes
    // a grid in time order. Either way every mark owns a box that no other mark overlaps.
    // A mark is as wide as the widest number it has to show: 12px type, about 7px per digit.
    const width=Number(marks.clientWidth)||0,markW=Math.max(30,String(events.length).length*7+12),pitch=width?(markW+4)/width*100:22
    const items=shown.map(n=>{const x=share(n.at,wlo,whi);return {a:x,b:x,x}})
    const rows=pack(items,pitch,Infinity),cols=width?Math.max(1,Math.floor(width/markW)):Math.floor(900/markW)
    const grid=rows>ROWS
    if(grid){
      items.forEach((it,k)=>{it.tier=Math.floor(k/cols);it.x=(k%cols)*markW})
      el(wrap,'p','Отметки времени в окне тесные: события идут подряд по порядку, столбец не означает время.','tv-note')
    }
    const currentMark=shown.findIndex(n=>n.i===current)
    items.forEach((it,k)=>{
      const n=shown[k],e=events[n.i],code=obj(e).code
      const d=el(marks,'button','·','tv-mark')
      d.style.position='absolute';d.style.padding='0';d.style.minWidth='0';d.style.borderRadius='50%'
      d.style.background=k===currentMark?'#1749ad':'#9bb9eb'
      if(k===currentMark)d.setAttribute('aria-current','step')
      d.title='№'+(n.i+1)+' · шаг '+obj(e.record).step+' · '+codeName(code)
      d.onclick=()=>seek(n.i);d.dataset.tv='mark';d.dataset.step=n.i
      d.style.left=grid?it.x+markW/2+'px':'calc('+share(n.at,wlo,whi)+'% - 8px)'
      d.style.marginLeft=(grid?-markW/2:8-markW/2)+'px'
      d.style.top=(it.tier*30+4)+'px'
      d.textContent=String(n.i+1);d.style.fontSize='12px';d.style.lineHeight='18px';d.style.width=markW+'px';d.style.height='24px'
      d.style.color=k===currentMark?'white':'#102744'
      d.setAttribute('aria-label',d.title)
    })
    marks.style.height=(30*(grid?Math.ceil(w/cols):rows)+4)+'px'
    const gaps=lane(box,'Интервалы')
    const detail=el(wrap,'ul','','tv-gaps');detail.style.listStyle='none';detail.style.margin='6px 0 0';detail.style.padding='0'
    const segs=[]
    for(let k=1;k<shown.length;k++){
      const a=shown[k-1],b=shown[k],x0=share(a.at,wlo,whi)
      segs.push({a:x0,b:Math.max(x0,share(b.at,wlo,whi)),from:a,to:b})
    }
    const gapRows=pack(segs,pitch,ROWS),hidden=segs.filter(s=>s.tier<0).length
    for(const s of segs){
      const name='№'+(s.from.i+1)+' → №'+(s.to.i+1)+' · '+span(s.to.at-s.from.at)
      const li=el(detail,'li',name+' · шаг '+stepOf(events,s.from)+' → шаг '+stepOf(events,s.to));li.style.cursor='pointer';li.onclick=()=>seek(s.to.i)
      if(s.tier<0)continue
      const seg=segment(gaps,s.tier,s.a,s.b,name,s.to.i)
      seg.style.background='#c9dbfa';seg.style.borderColor='#9bb9eb'
    }
    gaps.style.height=Math.max(34,gapRows*30+4)+'px'
    if(shown.length===1)el(wrap,'p','Интервалов нет: отметка времени одна.','tv-note')
    else if(hidden)el(wrap,'p','На дорожке интервалов не уместились '+hidden+' из '+segs.length+': ниже перечислены все интервалы окна.','tv-note')
    const touching=new Map()
    for(let k=start;k<start+w;k++)for(const {id,part} of ix.partsAt[k]||[]){
      if(!touching.has(id))touching.set(id,[])
      if(!touching.get(id).includes(part))touching.get(id).push(part)
    }
    if(touching.size>LANES){
      const summary=expanded?'показаны все':'показано первых '+LANES
      el(wrap,'p','Дорожек запросов в окне: '+touching.size+', '+summary+'.','tv-note')
      const toggle=el(wrap,'button',expanded?'Свернуть дорожки':'Показать все дорожки окна','tv-expand')
      toggle.setAttribute('aria-expanded',String(expanded))
      toggle.onclick=()=>{
        expanded=!expanded
        update(model,current)
        root.querySelector?.('.tv-expand')?.focus({preventScroll:true})
      }
    }
    for(const [id,parts] of [...touching].slice(0,expanded?touching.size:LANES)){
      const t=lane(box,'Запрос '+id)
      const ps=parts.map(part=>{const a=share(Math.max(part.from.at,wlo),wlo,whi);return {part,a,b:Math.max(a,share(Math.min(part.to.at,whi),wlo,whi))}})
      const made=pack(ps,pitch,ROWS)
      for(const p of ps){
        const part=p.part,name=part.kind==='request_sent'?'заказан → отправлен':'отправлен → закрыт'
        el(detail,'li','Запрос '+id+': '+name+' · '+span(part.to.at-part.from.at))
        if(p.tier<0)continue
        const seg=segment(t,p.tier,p.a,p.b,name+' · '+span(part.to.at-part.from.at)+' · '+moment(part.from.at)+' → '+moment(part.to.at),part.to.i)
        seg.style.background=part.kind==='request_closed'?'#a7d8bd':'#f0cf8e';seg.style.borderColor=part.kind==='request_closed'?'#3d9a6a':'#c9932a'
      }
      t.style.height=Math.max(34,made*30+4)+'px'
    }
    if(ix.lanes.size)el(wrap,'p','Каждый отрезок соединяет две отметки одного запроса. Отправка без закрытия не подтверждает результат.'+
      (ix.broken?' Не согласовано пар: '+ix.broken+'.':''),'tv-note')
    else if(ix.broken)el(wrap,'p','Дорожек запросов нет: не согласовано пар — '+ix.broken+'.','tv-note')
    missingList()
    if(currentMark<0)return
    // Only the scroll box moves, never the page: the host refocuses the cursor without scrolling.
    const m=marks.children[currentMark],r=m?.getBoundingClientRect?.(),s=scroll.getBoundingClientRect?.()
    if(r&&s)scroll.scrollTop+=r.top+r.height/2-s.top-s.height/2
  }
  update(model,cursor)
  const api=(m,c)=>update(m,c)
  api.destroy=()=>root.replaceChildren()
  return api
}
return mountTimeview
})()
export {mountTimeview}
