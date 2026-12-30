// Time view of the received history. Only what the records prove is placed on the axis:
// an event is positioned by its own record.at, an interval needs both ends stamped, a request
// lane needs ordered, sent and closed events of the same request in time order. Everything else
// is listed as missing, never guessed. Source-derived strings reach the page through textContent only.
// mountTimeview(root,model,cursor,seek) renders once and returns update(model,cursor) with .destroy().
const mountTimeview=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const list=v=>Array.isArray(v)?v:[]
const stamp=r=>Number.isSafeInteger(r?.at)&&Math.abs(r.at)<=8.64e15?r.at:null
const codes={machine_started:'Старт',instance_pinned:'Закрепление',event_accepted:'Событие принято',request_ordered:'Запрос заказан',
  request_sent:'Запрос отправлен',snapshot_ordered:'Снимок',engine_resumed:'Возобновление',machine_finished:'Финиш',request_closed:'Запрос закрыт'}
  const codeName=c=>codes[c]||(/^[a-z_]{1,40}$/.test(c)?c:'событие без названия')
  const stepOf=(e,n)=>{const s=obj(obj(e[n.i]).record).step;return Number.isInteger(s)?s:'—'}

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
  const at=e=>stamp(obj(obj(e.record)))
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
    if(typeof id!=='string'||!id)return
    if(code==='request_ordered'){open.set(id,{ordered:{i,at}});if(prev?.ordered&&!prev.closed)broken++;return}
    if(code!=='request_sent'&&code!=='request_closed')return
    if(prev?.closed||(code==='request_sent'&&prev?.sent)){broken++;return}
    const from=code==='request_sent'?prev?.ordered:prev?.sent
    if(!prev)return
    if(!from||at===null||from.at===null||at<from.at){broken++;return}
    const part={from,to:{i,at},kind:code}
    lane(id).push(part)
    if(code==='request_sent')prev.sent={i,at};else prev.closed={i,at}
  })
  return {lanes,broken}
}

function mountTimeview(root,model,cursor,seek){
  const el=(p,t,v='',cls)=>{const e=document.createElement(t);e.textContent=v;if(cls)e.className=cls;p.append(e);return e}
  const share=(at,lo,hi)=>(at-lo)/(hi-lo||1)*100
  const dot=(p,at,lo,hi)=>{p.style.left='calc('+share(at,lo,hi)+'% - 8px)'}
  const bar=(p,a,b,lo,hi)=>{const x=share(a,lo,hi);p.style.left=x+'%';p.style.width=Math.max(0,share(b,lo,hi)-x)+'%'}
  const lane=(box,name,width)=>{
    const row=el(box,'div','','tv-row');row.style.display='flex';row.style.alignItems='center';row.style.gap='10px';row.style.minHeight='34px'
    const l=el(row,'span',name,'tv-name');l.style.flex='none';l.style.width=width
    const t=el(row,'div','','tv-track');t.style.position='relative';t.style.flex='1';t.style.minWidth='0';l.style.overflowWrap='anywhere';t.style.height='100%'
    return t
  }
  const dotStyle=(d,i,active,title)=>{
    d.style.position='absolute';d.style.width=d.style.height='16px';d.style.padding='0';d.style.minWidth='0'
    d.style.borderRadius='50%';d.style.background=active?'#1749ad':'#9bb9eb'
    if(active)d.setAttribute('aria-current','step')
    d.title=title;d.onclick=()=>seek(i)
  }
  function update(next,current=-1){
    model=next
    root.replaceChildren()
    const h=obj(obj(model).history)
    if(!Array.isArray(h.events)){el(root,'p','История не загружена: время событий не известно.','tv-note');return}
    const events=list(h.events)
    const {timed,missing}=split(events),{lanes,broken}=requests(events)
    if(!events.length){el(root,'p','Событий в истории нет.','tv-note');return}
    const lo=timed[0]?.at??0,hi=timed.at(-1)?.at??0
    const label='min(28%, 10em)'
    el(root,'p','С отметкой времени: '+timed.length+' из '+events.length+'. Отметки — record.at полученных записей; время этого экрана не используется.','tv-note')
    if(!timed.length){el(root,'p','Ни одна запись не содержит отметки времени: ось не строится.','tv-note')}
    else{
      el(root,'p',moment(lo)+' → '+moment(hi)+' · '+span(hi-lo),'tv-note')
      const scroll=el(root,'div','','tv-scroll');scroll.style.overflow='auto'
      const box=el(scroll,'div','','tv-grid');box.style.padding='0 18px'
      const ticks=lane(box,'Время',label)
      for(const n of [timed[0],timed.at(-1)].filter((v,k)=>!k||hi!==lo)){
        const t=el(ticks,'span',n.at===lo?'0 с':span(hi-lo),'tv-tick');t.style.position='absolute';t.style.top='0';t.style.fontSize='11px';t.style.whiteSpace='nowrap'
        t.style.transform=n.at===lo?'none':'translateX(-100%)';t.style.left=share(n.at,lo,hi)+'%'
        ticks.style.height='34px'
      }
      const marks=lane(box,'События',label)
      // Times are sorted. A queue recycles the oldest available row even
      // when thousands of events share one timestamp.
      const occupied=[]
      let head=0,rows=0
      for(const n of timed){
        const r=obj(obj(events[n.i]).record),code=obj(events[n.i]).code
        const d=el(marks,'button','·','tv-mark');dotStyle(d,n.i,n.i===current,'№'+(n.i+1)+' · шаг '+r.step+' · '+codeName(code))
        dot(d,n.at,lo,hi)
        const x=share(n.at,lo,hi)
        const tier=head<occupied.length&&x-occupied[head].x>=22?occupied[head++].tier:rows++
        occupied.push({x,tier})
        d.style.top=(tier*30+4)+'px'
        d.textContent=String(n.i+1);d.style.fontSize='12px';d.style.lineHeight='18px';d.style.width='30px';d.style.height='24px';d.style.marginLeft='-7px'
        d.style.color=n.i===current?'white':'#102744'
        d.setAttribute('aria-label',d.title)
      }
      marks.style.height=(30*rows+4)+'px'
      const gaps=lane(box,'Интервалы',label)
      const detail=el(root,'ul','','tv-gaps');detail.style.listStyle='none';detail.style.margin='6px 0 0';detail.style.padding='0'
      for(let k=1;k<timed.length;k++){
        const a=timed[k-1],b=timed[k],ms=b.at-a.at,name='№'+(a.i+1)+' → №'+(b.i+1)+' · '+span(ms)
        const seg=el(gaps,'button','','tv-span');seg.style.position='absolute';seg.style.top='9px';seg.style.height='16px';seg.style.padding='0'
        seg.style.minWidth='2px';seg.style.borderRadius='4px';seg.style.background='#c9dbfa';seg.style.borderColor='#9bb9eb';seg.style.overflow='visible'
        bar(seg,a.at,b.at,lo,hi);seg.title=name;seg.onclick=()=>seek(b.i)
        const li=el(detail,'li',name+' · шаг '+stepOf(events,a)+' → шаг '+stepOf(events,b));li.style.cursor='pointer';li.onclick=()=>seek(b.i)
      }
      if(timed.length===1)el(root,'p','Интервалов нет: отметка времени одна.','tv-note')
      for(const [id,parts] of lanes){
        const t=lane(box,'Запрос '+id,label)
        t.style.height='34px'
        for(const part of parts){
          const seg=el(t,'button','','tv-span')
          for(const [k,v] of Object.entries({position:'absolute',top:'9px',height:'16px',padding:'0',minWidth:'2px',borderRadius:'4px',overflow:'visible'}))seg.style[k]=v
          bar(seg,part.from.at,part.to.at,lo,hi)
          seg.style.background=part.kind==='request_closed'?'#a7d8bd':'#f0cf8e';seg.style.borderColor=part.kind==='request_closed'?'#3d9a6a':'#c9932a'
          const name=part.kind==='request_sent'?'заказан → отправлен':'отправлен → закрыт'
          seg.title=name+' · '+span(part.to.at-part.from.at)+' · '+moment(part.from.at)+' → '+moment(part.to.at)
          seg.onclick=()=>seek(part.to.i)
          el(detail,'li','Запрос '+id+': '+name+' · '+span(part.to.at-part.from.at))
        }
      }
      if(lanes.size)el(root,'p','Каждый отрезок соединяет две отметки одного запроса. Отправка без закрытия не подтверждает результат.'+
        (broken?' Не согласовано пар: '+broken+'.':''),'tv-note')
      else if(broken)el(root,'p','Дорожек запросов нет: не согласовано пар — '+broken+'.','tv-note')
    }
    if(missing.length){
      el(root,'p','Без отметки времени ('+missing.length+'), в порядке истории — на оси не показаны:','tv-note')
      const row=el(root,'div','','tv-missing');row.style.display='flex';row.style.flexWrap='wrap';row.style.gap='6px'
      for(const n of missing){
        const e=events[n.i],b=el(row,'button','№'+(n.i+1)+' · '+codeName(obj(e).code),'tv-missing-item')
        if(n.i===current)b.setAttribute('aria-current','step');if(n.i===current)b.style.background='#e2edff'
        b.onclick=()=>seek(n.i)
      }
    }
  }
  update(model,cursor)
  const api=(m,c)=>update(m,c)
  api.destroy=()=>root.replaceChildren()
  return api
}
return mountTimeview
})()
export {mountTimeview}
