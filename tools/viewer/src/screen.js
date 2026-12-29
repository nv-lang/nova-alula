const $=key=>document.querySelector('.'+key)
const put=(key,value)=>$(key).textContent=value
function add(box,tag,value,cls=''){
  const item=document.createElement(tag)
  item.textContent=value
  item.className=cls
  box.append(item)
  return item
}
const labels={machine_started:'Старт',instance_pinned:'Закрепление',event_accepted:'Событие принято',request_ordered:'Запрос',request_sent:'Отправка',snapshot_ordered:'Сохранение',engine_resumed:'Возобновление',machine_finished:'Финиш',request_closed:'Закрытие'}
const portrait=matchMedia('(max-width:520px)')
let model,chart,selection,cursor=-1,follow=true,journal=false,stamp
const events=()=>model?.history?.events||[]
const current=()=>events()[cursor]?.record
function seek(i){
  cursor=Math.min(events().length-1,Math.max(i,0))
  follow=false
  journal=false
  $('canvas').querySelector('svg')?.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))
  selection=null
  paint()
}
function paint(){
  const {meta,history:h,states,common}=model
  const ev=current()
  const confirmed=ev && cursor===events().length-1 && ev.step===h.step
  const proof=new Set(confirmed?h.taken:[])
  const active=ev?.state||h?.state||meta.initial
  const ids=new Set(states.map(s=>s.node.name))
  const nodes=states.map(({node:{name}})=>({id:name,label:name,active:name===active}))
  const edges=[]
  const rows=[]
  for(const s of states){
    const from=s.node.name
    for(const row of s.rows){
      const id=from+'#'+row.n,to=row.to==='@same'?from:row.to
      const edge={id,from,to,label:row.event+' · '+row.n,active:proof.has(id)}
      rows.push(edge)
      if(ids.has(to))edges.push({...edge,label:'№'+row.n})
    }
  }
  // Lay out a short main path over a shared fallback, independent of names.
  if(nodes.length===4 && edges.length===4){
    const first=meta.initial
    const destinations=id=>edges.filter(e=>e.from===id).map(e=>e.to)
    const start=destinations(first)
    const mid=start.find(id=>destinations(id).length===2)
    const fallback=start.find(id=>id!==mid)
    const end=destinations(mid).find(id=>id!==fallback)
    if(mid && end && fallback && destinations(mid).includes(fallback) &&
        new Set([first,mid,end,fallback]).size===4){
      for(const node of nodes){
        const rank=node.id===first?0:node.id===end?2:1
        node.x=portrait.matches?(node.id===fallback?198:0):rank*213
        node.y=portrait.matches?rank*120:(node.id===fallback?116:0)
      }
    }
  }
  let routed=true
  const onSelect=item=>{selection=item;journal=false;$('info').click()}
  try{
    if(!chart){
      $('canvas').replaceChildren()
      chart=mountGraph($('canvas'),{nodes,edges},{onSelect,direction:portrait.matches?'vertical':'horizontal'})
    }else chart.update({nodes,edges})
  }catch(error){
    if(!(error instanceof RangeError))throw error
    routed=false
    chart?.destroy()
    chart=null
    const canvas=$('canvas')
    canvas.replaceChildren()
    const list=add(canvas,'div','','fallback')
    add(list,'p','Не удалось проложить все стрелки. Выберите состояние для просмотра переходов.')
    for(const n of nodes){
      const b=add(list,'button',n.label+(n.active?' · текущее':''),n.active?'chosen':'')
      b.onclick=()=>onSelect({kind:'node',id:n.id})
    }
  }
  for(const key of ['fit','closer','farther'])$(key).disabled=!routed
  put('meta','АЛУЛА '+meta.alula_version+'   /   РЕВИЗИЯ '+meta.revision)
  put('title',meta.machine)
  put('status',(h?'Шаг '+(ev?.step??h.step):'Старт')+' · '+active)
  put('note',!h?'Схема · история не загружена':confirmed&&proof.size?'Строки снимка · '+[...proof].join(' · '):'Выбранная строка для этого события неизвестна')
  function details(){
    const area=$('detail')
    area.replaceChildren()
    if(journal){
      add(area,'small','ВЕСЬ ЖУРНАЛ · ДОПУСК НЕ ДОКАЗЫВАЕТ ЭФФЕКТ')
      if(!h?.journal.length)add(area,'p','Нет записей')
      for(const entry of h?.journal||[]){
        add(area,'div',[entry.id,entry.kind,entry.outcome].join(' · ').replace(/ · $/,''),'item')
      }
      return
    }
    const edge=selection?.kind==='edge'?rows.find(e=>e.id===selection.id):null
    const name=edge?.from||selection?.id||active
    const s=states.find(s=>s.node.name===name)
    if(!s)return
    add(area,'small',[s.node.kind,s.node.party].filter(Boolean).join(' · '))
    add(area,'h2',name)
    for(const r of rows.filter(r=>r.from===name)){
      const line=add(area,'div','',r.active?'item chosen':'item')
      add(line,'code',r.id+(r.active?' ✓':''))
      add(line,'div',r.label+' → '+(r.to||'без цели'))
    }
    for(const r of [...common,...s.accept])add(area,'div',(common.includes(r)?'Общее':'При приёме')+' · '+r.event+' → '+(r.to||'—'),'item')
    for(const r of model.ends.filter(r=>r.state===name)){
      const id='end:'+name+'#'+r.n
      add(area,'div',id+(proof.has(id)?' ✓':''),proof.has(id)?'item chosen':'item')
    }
    if(!s.rows.length)add(area,'p','Нет исходящих переходов')
  }
  details()
  $('info').onclick=()=>{journal=false;details()}
  $('effects').onclick=()=>{journal=true;details()}
  const track=$('track')
  track.replaceChildren()
  const total=events().length
  put('number',total?(cursor+1)+' / '+total:'')
  $('back').disabled=cursor<=0
  $('forward').disabled=cursor>=total-1
  $('follow').disabled=!h
  put('follow',live&&follow?'Пауза':'К последнему')
  const start=Math.max(0,Math.min(cursor-12,total-25))
  events().slice(start,start+25).forEach(({record,code},i)=>{
    const n=start+i
    const b=add(track,'button',record.state||'—',cursor===n?'chosen':'')
    add(b,'div','№'+(n+1)+' · '+(labels[code]||code))
    b.onclick=()=>seek(n)
    if(n===cursor)b.setAttribute('aria-current','step')
  })
  const chosen=track.querySelector('.chosen')
  if(chosen)track.scrollLeft=chosen.offsetLeft-(track.clientWidth-chosen.offsetWidth)/2
  put('caption',ev?['Шаг '+ev.step,events()[cursor].code,ev.request].filter(Boolean).join(' · '):'Для истории откройте каталог экземпляра')
}
function receive(next){
  const key=JSON.stringify(next)
  put('mode',live?'В эфире':'Автономно')
  if(stamp===key)return
  if(!next){
    chart?.destroy();chart=null;model=null;stamp=null;selection=null
    for(const k of ['detail','track','title','meta','caption','number','note'])$(k).replaceChildren()
    put('status','Нет подтверждённой привязки')
    for(const k of ['back','forward','follow','effects','info'])$(k).disabled=true
    return
  }
  for(const k of ['effects','info'])$(k).disabled=false
  const reset=!model||model.history?.artifact!==next.history?.artifact||
    events().some((e,i)=>JSON.stringify(e)!==JSON.stringify(next.history?.events[i]))
  if(reset){chart?.destroy();chart=null;selection=null;follow=true}
  model=next
  if(follow)cursor=events().length-1
  paint()
  stamp=key
}
for(const [key,factor,title] of [['closer',1.5,'Увеличить граф'],['farther',1/1.5,'Уменьшить граф']]){
  const button=$(key)
  button.setAttribute('aria-label',title)
  button.title=title
  button.onclick=()=>chart?.zoomBy(factor)
}
$('fit').onclick=()=>chart?.fit()
$('back').onclick=()=>seek(cursor-1)
$('forward').onclick=()=>seek(cursor+1)
$('follow').onclick=()=>{
  follow=!(live&&follow)
  if(follow)cursor=events().length-1
  paint()
}
new ResizeObserver(()=>chart?.fit()).observe($('canvas'))
portrait.addEventListener('change',()=>{if(model){
  const keepJournal=journal
  chart?.destroy();chart=null;paint()
  if(selection){
    const target=[...$('canvas').querySelectorAll('[data-kind]')].find(el=>el.dataset.id===selection.id&&el.dataset.kind===selection.kind)
    target?.dispatchEvent(new MouseEvent('click',{bubbles:true}))
  }
  if(keepJournal)$('effects').click()
  chart?.fit()
}})
receive(initial)
async function poll(){
  try{
    const response=await fetch('/model',{cache:'no-store',signal:AbortSignal.timeout(6000)})
    if(!response.ok)throw Error()
    receive(await response.json())
  }catch{put('mode','Обрыв · повтор')}
  setTimeout(poll,400)
}
if(live)poll()
