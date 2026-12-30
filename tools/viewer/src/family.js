// Run family: the open run and its children, for the live and the autonomous screen alike.
// mountRunFamily(root,{onSelect}) returns update(model) with .destroy(). The model is read only:
// history.trace becomes an opaque stable key (the trace itself never reaches the page), history.events,
// meta.machine and children [{id,request,step,model}] recursively. Expansion is on request; selection
// and expansion survive repeats and appended history and are cleared when the run or its history is
// replaced. A child without a journal is named missing, never successful. Source strings reach the
// page through textContent only. mountTimeview of the surrounding module draws the selected run.
const mountRunFamily=(()=>{
const obj=v=>v&&typeof v==='object'&&!Array.isArray(v)?v:null
const list=v=>Array.isArray(v)?v:[]
const str=(v,max=80)=>typeof v==='string'&&v?Array.from(v).slice(0,max).join(''):''
const int=v=>Number.isSafeInteger(v)?v:null
let serial=0

// Two independent 32-bit mixes of the trace. Equal traces give equal keys; the trace is not shown.
function runKey(trace){
  if(typeof trace!=='string'||!trace)return null
  let a=0x811c9dc5,b=0x9e3779b9
  for(let i=0;i<trace.length;i++){
    const c=trace.charCodeAt(i)
    a=Math.imul(a^c,0x01000193)>>>0
    b=(Math.imul(b+c,0x85ebca6b)^i)>>>0
  }
  return 'k'+a.toString(16).padStart(8,'0')+b.toString(16).padStart(8,'0')
}
const plain=e=>({code:str(obj(e)?.code,40),step:int(obj(e)?.record?.step),state:str(obj(e)?.record?.state,80),
  request:str(obj(e)?.record?.request,160),at:int(obj(e)?.record?.at)})
// Cheap order-sensitive digest of a journal, so a changed event is noticed without keeping its text.
function digest(events){
  let d=events.length
  for(const e of events){
    d=(Math.imul(d,31)+(e.step??-1))>>>0
    d=(Math.imul(d,33)+[...e.code].reduce((n,c)=>n+c.charCodeAt(0),0))>>>0
  }
  return d.toString(16)
}
function prefix(before,after){
  if(after.length<before.length)return false
  return before.every((e,i)=>e.code===after[i].code&&e.step===after[i].step&&e.request===after[i].request&&e.at===after[i].at)
}

// One run of the model. attempts: request id → history indexes of its request_ordered events.
function read(model,depth){
  const m=obj(model)
  if(!m)return null
  const h=obj(m.history)||{},meta=obj(m.meta)||{}
  const events=list(h.events).map(plain),attempts=new Map()
  let finished=false
  events.forEach((e,i)=>{
    if(e.code==='machine_finished')finished=true
    if(e.code==='request_ordered'&&e.request){
      if(!attempts.has(e.request))attempts.set(e.request,[])
      attempts.get(e.request).push(i)
    }
  })
  const links=[],ids=new Set()
  for(const c of list(m.children)){
    const ch=obj(c),id=ch&&typeof ch.id==='string'?ch.id:''
    if(id)ids.add(id)
    links.push({id,request:ch?str(ch.request,160):'',step:ch?int(ch.step):null,ordered:id?attempts.get(id)||[]:[],
      child:depth>0?read(ch?.model,depth-1):null,cut:depth<=0&&!!obj(ch?.model)})
  }
  const missing=[...attempts].filter(([id])=>!ids.has(id)).map(([id,at])=>({id,attempts:at}))
  return {key:runKey(typeof h.trace==='string'?h.trace:''),name:str(meta.machine,120)||'Без имени',events,finished,links,missing}
}
// What the history of the parent proves about one link from the model; empty is nothing to warn about.
function linkNotes(run,l){
  const out=[],steps=l.ordered.map(i=>run.events[i].step)
  if(!l.id)out.push('Потомок без идентификатора запроса: связь не подтверждена.')
  else if(!l.ordered.length)out.push('Заказ потомка «'+l.id+'» не найден в истории родителя: связь не подтверждена.')
  else if(l.ordered.length>1)out.push('Попыток в истории родителя: '+l.ordered.length+' (шаги '+steps.join(', ')+'). С какой попыткой связан журнал, не известно.')
  if(l.step!=null&&l.ordered.length&&!steps.includes(l.step))out.push('Шаг родителя из модели ('+l.step+') не совпадает с историей ('+steps.join(', ')+').')
  if(l.cut)out.push('Вложение глубже не показано.')
  return out
}
// One parent step, or why a single one cannot be named.
const stepsOf=(run,l)=>{const s=l.ordered.map(i=>run.events[i].step);return s.length===1?s[0]:s.length?'неоднозначен ('+s.join(', ')+')':'не найден'}
const viaOf=(run,l)=>'шаг '+stepsOf(run,l)+' · запрос '+l.id
// Flat signature of the whole tree in one pass; a repeated or unchanged delivery redraws nothing.
function shape(run){
  const out=[]
  ;(function walk(r,cut){
    out.push(cut,r.key,r.name,r.finished,r.events.length,digest(r.events),r.missing)
    for(const l of r.links){
      out.push(l.id,l.step,!!l.child,l.cut,l.ordered,l.request)
      if(l.child)walk(l.child,l.cut)
    }
  })(run,false)
  return JSON.stringify(out)
}

function mountRunFamily(root,options){
  const onSelect=typeof options?.onSelect==='function'?options.onSelect:null
  const el=(p,t,v='',cls='')=>{const e=document.createElement(t);e.textContent=v;if(cls)e.className=cls;p.append(e);return e}
  const css=(e,rules)=>{for(const [k,v] of Object.entries(rules))e.style[k]=v}
  const note=(p,v)=>el(p,'p',v,'rf-note')
  const indent={paddingLeft:'clamp(8px,3vw,18px)',margin:'0'}
  const section=el(root,'section','','rf')
  section.setAttribute('aria-label','Дерево запусков')
  css(section,{overflowWrap:'anywhere',minWidth:'0'})
  const live=el(section,'span','','xp-live rf-live')
  live.setAttribute('aria-live','polite')
  const summary=el(section,'p','','rf-summary')
  const tree=el(section,'ul','','rf-tree')
  css(tree,{paddingLeft:'clamp(8px,3vw,18px)',margin:'6px 0 0'})
  const detail=el(section,'section','','rf-detail')
  css(detail,{overflow:'auto',marginTop:'10px'})
  const state={run:null,ident:null,open:new Set(),sel:null,shape:null,tv:null}
  let destroyed=false
  const idof=run=>run.key||'p:'+run.name+':'+run.events.length
  const stopTime=()=>{state.tv?.destroy();state.tv=null}
  const find=(n,test)=>{if(test(n))return n;for(const c of n.children){const hit=find(c,test);if(hit)return hit}return null}
  const locate=(run,key)=>!run?null:idof(run)===key?run:run.links.reduce((hit,l)=>hit||locate(l.child,key),null)
  const report=(run,index)=>{
    const e=run.events[index]
    onSelect?.({key:run.key,name:run.name,index:index>=0?index:null,code:e?.code??null,step:e?.step??null})
  }
  let time=null,eventLine=null
  const eventText=(run,index)=>{const e=run.events[index]
    return 'Выбрано событие №'+(index+1)+' из '+run.events.length+' · '+(e.code||'без названия')+' · шаг '+(e.step??'—')+' · '+(e.state||'состояние не записано')}
  function drawTime(box,run,index){
    if(!run.events.length)note(box,'История не загружена: время событий не известно.')
    else if(typeof mountTimeview!=='function')note(box,'Временная шкала недоступна.')
    else state.tv=mountTimeview(box,{history:{events:run.events.map(e=>({code:e.code,record:{step:e.step,state:e.state,request:e.request,at:e.at}}))}},Math.max(index,0),seek)
  }
  function seek(i){
    const run=locate(state.run,state.sel.key)
    if(!run||!run.events.length)return
    const index=Math.min(run.events.length-1,Math.max(int(i)??0,0))
    state.sel.index=index
    eventLine.textContent=eventText(run,index)
    stopTime()
    time.replaceChildren()
    drawTime(time,run,index)
    report(run,index)
  }
  function renderRun(box,run,via,seen){
    const id=idof(run),chosen=state.sel?.key===id
    const li=el(box,'li','','rf-run')
    css(li,{margin:'6px 0',overflowWrap:'anywhere'})
    const row=el(li,'div','','rf-row')
    css(row,{display:'flex',flexWrap:'wrap',alignItems:'center',gap:'6px'})
    const select=el(row,'button',run.name,'rf-select')
    css(select,{whiteSpace:'normal',maxWidth:'100%',minHeight:'44px',textAlign:'left'})
    select.dataset.rfFocus='s:'+id
    select.setAttribute('aria-pressed',String(chosen))
    el(select,'span',' · выбран','rf-mark').hidden=!chosen
    select.onclick=()=>{state.sel={key:id,index:run.events.length-1};render();report(run,run.events.length-1)}
    const status=el(row,'span',(run.finished?'финиш записан':'нет записи о финише')+' · событий: '+run.events.length,'rf-status')
    css(status,{fontSize:'13px'})
    if(via)note(li,'Родитель: '+via)
    if(seen.has(id)){note(li,'Повтор запуска внутри своей ветви: вложение не показано.');return}
    const content=run.links.length+run.missing.length
    if(!content)return
    const open=state.open.has(id),listId='rf-list-'+(++serial)
    const toggle=el(row,'button',(open?'▾':'▸')+' Потомки: '+content,'rf-toggle')
    css(toggle,{whiteSpace:'normal',maxWidth:'100%',minHeight:'44px',textAlign:'left'})
    toggle.dataset.rfFocus='t:'+id
    toggle.setAttribute('aria-expanded',String(open))
    toggle.setAttribute('aria-controls',listId)
    toggle.onclick=()=>{open?state.open.delete(id):state.open.add(id);render()}
    if(!open)return
    const kids=el(li,'ul','','rf-children')
    kids.id=listId
    css(kids,indent)
    for(const l of run.links){
      const item=el(kids,'li','','rf-link')
      for(const n of linkNotes(run,l))note(item,n)
      if(!l.child){
        if(!l.cut)note(item,(l.ordered.length?'Родитель: '+viaOf(run,l)+'. ':'')+'Журнал потомка не получен или не читается. Исход не известен.')
        continue
      }
      if(l.cut)continue
      const inner=el(item,'ul','','rf-children')
      css(inner,indent)
      renderRun(inner,l.child,viaOf(run,l),new Set([...seen,id]))
    }
    for(const m of run.missing)for(const i of m.attempts)
      note(el(kids,'li','','rf-missing'),'Шаг родителя '+(run.events[i].step??'—')+' → запрос '+m.id+': журнал потомка не доставлен. Исход не известен.')
  }
  function renderDetail(run,via){
    el(detail,'h3',run.name,'rf-heading')
    note(detail,'Ключ запуска: '+(run.key||'отсутствует, связь по трассе не проверена'))
    note(detail,via?'Родитель: '+via:'Корень показанного дерева')
    note(detail,run.finished?'Запись о финише есть. Она подтверждает завершение журнала, а не успех результата.'
      :'Записи о финише нет: запуск мог продолжаться или оборваться.')
    const index=state.sel.index
    if(!run.events.length)note(detail,'История не загружена: события и время не известны.')
    else{
      eventLine=note(detail,eventText(run,index))
    }
    time=el(detail,'div','','rf-time')
    drawTime(time,run,run.events.length?index:-1)
  }
  function render(){
    const active=document.activeElement
    const focus=active&&root.contains(active)?active.dataset?.rfFocus:null
    stopTime()
    tree.replaceChildren();detail.replaceChildren()
    summary.textContent=''
    const run=state.run
    if(!run)return
    const linked=run.links.filter(l=>l.child).length
    summary.textContent='Запуск «'+run.name+'» · потомков в модели: '+run.links.length+' · с журналом: '+linked+
      ' · не доставлено: '+(run.missing.length+run.links.length-linked)+'. Отсутствующий журнал потомка не означает успех.'
    renderRun(tree,run,'',new Set())
    const chosen=locate(run,state.sel.key)||run
    state.sel={key:idof(chosen),index:Math.min(Math.max(state.sel?.index??chosen.events.length-1,0),chosen.events.length-1)}
    const via=chosen===run?'':findVia(run,idof(chosen),'')
    renderDetail(chosen,via)
    if(focus)find(section,n=>n.dataset?.rfFocus===focus)?.focus?.()
  }
  // The path from the root to a run, as one line of parent steps and requests.
  function findVia(run,key,done){
    if(idof(run)===key)return done
    for(const l of run.links){
      if(!l.child)continue
      const hit=findVia(l.child,key,done+(done?' → ':'')+viaOf(run,l))
      if(hit)return hit
    }
    return ''
  }
  function update(model){
    if(destroyed)return
    const h=obj(obj(model)?.history),run=read(model,64)
    // Without a trace the artifact, or at least the machine name, separates deliveries of different runs.
    const ident=run?(run.key||(typeof h?.artifact==='string'&&h.artifact?'a:'+h.artifact:'n:'+run.name)):null
    const prev=state.run
    const lost=!run||!prev
    const other=!lost&&ident!==state.ident
    const rewritten=!lost&&!other&&!prefix(prev.events,run.events)
    const reset=lost||other||rewritten
    state.live=other?'Смена запуска: выбор и раскрытие сброшены.':rewritten?'История запуска заменена: выбор и раскрытие сброшены.':''
    if(reset){state.open.clear();state.sel=null}
    state.run=run;state.ident=ident
    if(run&&!state.sel)state.sel={key:idof(run),index:run.events.length-1}
    const next=run?shape(run):''
    if(next===state.shape&&!reset)return
    const fresh=state.shape!==null
    state.shape=next
    live.textContent=state.live||(fresh&&run&&!reset?'Дерево запусков обновлено.':'')
    render()
  }
  const api=m=>update(m)
  api.destroy=()=>{destroyed=true;stopTime();root.replaceChildren();state.run=null;state.shape=null;state.open.clear();state.sel=null}
  update(null)
  return api
}
return mountRunFamily
})()

// Local, independently selected engine journals. Do not mix with the open model.
export function executionForest(files){
  const runs=new Map()
  for(const file of files){
    if(!file.endsWith('\n'))throw Error('Незавершённая запись')
    const calls=new Map(),events=[]
    let trace,name,finished=false
    for(const line of file.slice(0,-1).split('\n')){
      const e=JSON.parse(line),code=e.event?.code
      if(!e.trace||typeof e.trace!=='string'||typeof code!=='string'||!Number.isSafeInteger(e.step))throw Error('Неверная запись')
      if(!trace)trace=e.trace
      if(trace!==e.trace)throw Error('Смешаны запуски')
      if(code==='machine_started'){
        if(name||!e.event.params?.machine||typeof e.event.params.machine!=='string')throw Error('Некорректный старт')
        name=e.event.params.machine
      }
      if(code==='request_ordered'){
        if(typeof e.request!=='string'||!e.request||calls.has(e.request))throw Error('Неоднозначный запрос')
        calls.set(e.request,e.step)
      }
      if(code==='machine_finished')finished=true
      events.push({code,record:{step:e.step,at:e.at,state:typeof e.state==='string'?e.state:'',request:typeof e.request==='string'?e.request:''}})
    }
    if(!name||runs.has(trace))throw Error('Нет старта или повтор трассы')
    runs.set(trace,{trace,name,calls,events,finished,children:[]})
  }
  const linked=new Set()
  for(const [trace,parent] of runs)for(const [id,step] of parent.calls){
    const child=runs.get(trace+'/'+id)
    if(!child)continue
    if(linked.has(child))throw Error('Два родителя')
    linked.add(child)
    parent.children.push({step,request:id,child})
  }
  return [...runs.values()].filter(r=>!linked.has(r))
}

// Local journals in the shape mountRunFamily reads: one model per root of the forest.
export function forestModels(roots){
  const model=r=>({meta:{machine:r.name},history:{trace:r.trace,events:r.events},
    children:r.children.map(({request,step,child})=>({id:request,request,step,model:model(child)}))})
  return roots.map(model)
}

function installFamily(nav){
  const add=(box,tag,value,cls='')=>{const item=document.createElement(tag);item.textContent=value;if(cls)item.className=cls;box.append(item);return item}
  const picker=document.createElement('input')
  picker.type='file';picker.multiple=true;picker.hidden=true
  const trigger=add(nav,'button','Дерево запусков')
  nav.append(picker)
  trigger.onclick=()=>picker.click()
  const modal=add(document.body,'dialog','','local-reader')
  add(modal,'button','Закрыть').onclick=()=>modal.close()
  add(modal,'h2','Связи по локальным журналам')
  add(modal,'p','Выберите файлы .events родителя и дочерних машин. Связь требует совпадения трассы и запроса. Отдельная вершина может означать, что журнал родителя отсутствует. Файлы не сверяются с текущим запуском.')
  const tree=add(modal,'section','')
  let family=null
  modal.onclose=()=>{family?.destroy();family=null}
  picker.onchange=async()=>{
    const files=[...picker.files];picker.value=''
    if(!files.length)return
    modal.showModal()
    family?.destroy();family=null
    tree.replaceChildren()
    try{
      if(files.length>128||files.reduce((n,f)=>n+f.size,0)>16777216)throw Error()
      const models=forestModels(executionForest(await Promise.all(files.map(f=>f.text()))))
      if(!modal.open)return
      const boxes=models.map(()=>add(tree,'div',''))
      const views=boxes.map(box=>mountRunFamily(box))
      views.forEach((view,i)=>view(models[i]))
      family={destroy(){views.forEach(view=>view.destroy())}}
    }catch{tree.replaceChildren();add(tree,'p','Нужны полные однозначные журналы Alula с событием старта. До 128 файлов, суммарно до 16 МиБ.')}
  }
}
export {mountRunFamily,installFamily}
