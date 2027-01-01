// Run family: the open run and its children, for the live and the autonomous screen alike.
// mountRunFamily(root,{onSelect}) returns update(model) with .destroy(). The model is read only:
// history.trace is the identity of a run (compared exactly, never shown), history.events and
// meta.machine describe it, children [{id,request,step,model}] name child runs whose id is an opaque
// identifier of the child trace. A link is confirmed only when the parent history holds exactly one
// request_ordered with the same request and step. Expansion is on request; selection and expansion
// survive repeated delivery and appended history and are cleared when the run or its history is
// replaced. A child without a journal is named missing, never successful. Source strings reach the
// page through textContent only. mountTimeview of the surrounding module draws the selected run.
// With delays.js in the bundle every run carries its request waits: the overview names the union of
// the confirmed intervals, the chosen run lists each order with its two waits, its child and the
// unknown part, and optionally the change against a run saved by run-diff. Overlapping intervals
// are counted once; a number across two runs is marked as conditional on comparable clocks.
const mountRunFamily=(()=>{
const obj=v=>v&&typeof v==='object'&&!Array.isArray(v)?v:null
const list=v=>Array.isArray(v)?v:[]
const str=v=>typeof v==='string'?v:''
const int=v=>Number.isSafeInteger(v)?v:null
let serial=0

const plain=e=>({code:str(obj(e)?.code),step:int(obj(e)?.record?.step),state:str(obj(e)?.record?.state),
  request:str(obj(e)?.record?.request),at:int(obj(e)?.record?.at)})
const same=(a,b)=>a.code===b.code&&a.step===b.step&&a.state===b.state&&a.request===b.request&&a.at===b.at
const prefix=(before,after)=>after.length>=before.length&&before.every((e,i)=>same(e,after[i]))

// One run of the model. attempts: the request_ordered events of its history. A link is confirmed
// by request and step together; the verdict says why it is not, when it is not.
function read(model,depth,path){
  const m=obj(model)
  if(!m)return null
  const h=obj(m.history)||{},meta=obj(m.meta)||{}
  // Version segments as the model states them: start and, when bound, the revision of the tree.
  const versions=list(m.versions).map(v=>({start:int(obj(v)?.start),revision:int(obj(v)?.tree?.meta?.revision)})).filter(v=>v.start!==null)
  const events=list(h.events).map(plain),attempts=[]
  let finished=false
  events.forEach((e,i)=>{
    if(e.code==='machine_finished')finished=true
    if(e.code==='request_ordered'&&e.request)attempts.push({i,request:e.request,step:e.step})
  })
  const links=list(m.children).map((c,n)=>{
    const ch=obj(c),request=ch?str(ch.request):'',step=ch?int(ch.step):null
    const found=request?attempts.filter(a=>a.request===request):[]
    const at=step==null?found:found.filter(a=>a.step===step)
    const verdict=!request?'no-request':!found.length?'no-order':!at.length?'other-step':at.length>1?'ambiguous':step==null||step<0?'no-step':'confirmed'
    return {id:ch&&typeof ch.id==='string'?str(ch.id):'',request,step,attempt:verdict==='confirmed'?at[0]:null,verdict,used:0,
      child:depth>0?read(ch?.model,depth-1,path+'.'+n):null,cut:depth<=0&&!!obj(ch?.model)}
  })
  for(const l of links)if(l.attempt)l.used=links.filter(o=>o.attempt===l.attempt).length
  for(const l of links)if(l.child)l.child.id=l.id
  const trace=typeof h.trace==='string'&&h.trace?h.trace:null
  return {raw:m,key:trace,path,name:str(meta.machine)||'Без имени',machine:str(meta.machine),events,versions,finished,links}
}
// The same tree as plain data: an exact comparison decides whether anything must be redrawn.
function shape(run){
  const copy=r=>[r.key,r.id,r.name,r.machine,r.finished,r.events,r.versions,
    r.links.map(l=>[l.id,l.request,l.step,l.verdict,l.used,l.attempt?l.attempt.i:-1,l.cut,l.child?copy(l.child):null])]
  return JSON.stringify(copy(run))
}
function linkNotes(l){
  const out=[]
  if(l.verdict==='no-request')out.push('Потомок без запроса: связь не подтверждена.')
  else if(l.verdict==='no-step')out.push('Не указан шаг заказа в истории родителя.')
  else if(l.verdict==='no-order')out.push('Заказ «'+l.request+'» не найден в истории родителя: связь не подтверждена.')
  else if(l.verdict==='other-step')out.push('Шаг родителя из модели ('+l.step+') не совпадает с заказами в истории.')
  else if(l.verdict==='ambiguous')out.push('Попыток в истории родителя с этим запросом больше одной: с какой связан журнал, не известно.')
  if(l.used>1)out.push('Несколько потомков модели указывают на один заказ: связь не однозначна.')
  if(l.cut)out.push('Вложение глубже не показано.')
  else if(!l.child)out.push('Журнал потомка не получен или не читается. Исход не известен.')
  return out
}
const via=l=>l.attempt?'шаг '+(l.attempt.step??'—')+' · запрос '+l.request:'связь с родителем не подтверждена'
// Why a link is not confirmed, in one short phrase for the overview.
const why=l=>({'no-step':'не указан шаг родителя','no-request':'потомок без запроса','no-order':'заказ не найден в истории родителя','other-step':'шаг модели не совпадает с заказами',
  'ambiguous':'заказ неоднозначен'})[l.verdict]||''
// One line of the overview for a link: what is known about it, and nothing about outcome.
const linkState=l=>!l.child||l.cut
  ?'связь с родителем '+(l.attempt&&l.used===1?'подтверждена · '+via(l):'не подтверждена'+(why(l)?' · '+why(l):''))+' · '+(l.cut?'вложение глубже не показано':'журнал потомка не получен')
  :l.attempt&&l.used===1?'связь подтверждена · '+via(l):'связь не подтверждена · '+why(l)
// Delays over the links of the chosen run to its descendants. The correlation is waitTools.analyze
// of the run's own history: a link takes the cycle whose order is the event of its confirmed
// attempt. A number is given only for a clean cycle: ordered → first sent → closed, no caveat, both
// marks usable, inside one unambiguous version segment, and a link with a step of its own. Everything else is named and left without
// a number: an unconfirmed link, a link shared by several descendants, a cycle with a caveat, a
// request without a close, an order left by a repeated order, a record outside any version. The
// numbers are distances between the records of the parent; they say nothing about the descendant
// or about a cause. DOM and memory bounded by WAIT_ROWS rows at a time, the rest behind a button.
const reasonWords={reorder:'заказ повторён до конца: отправка может относиться к любому из заказов',repeats:'запрос отправлен более одного раза',
  unstamped:'нет отметки времени, задержка не определена',decreasing:'отметка времени убывает, задержка не определена',
  unsent:'конец без отправки: интервалы неизвестны'}
const plural=(n,[one,few,many])=>{const m=n%10,h=n%100;return m===1&&h!==11?one:m>=2&&m<=4&&(h<12||h>14)?few:many}
const spanText=ms=>ms<1000?ms+' мс':ms<60000?(ms/1000).toFixed(2).replace('.',',')+' с':Math.floor(Math.round(ms/1000)/60)+' мин '+Math.round(ms/1000)%60+' с'
// Orders of a run and what its own history and model hold for each. One pass over the
// events of this version: for an order, only records with the same request at a later position are
// counted. A request ordered more than once is ambiguous and skipped, as for links; an order without
// a step is skipped. Nothing here says that an order is open, closed, progressing or done: a record
// with the same request is a record, and its absence is an absence. At most WAIT_ROWS rows are returned.
// Delays of each run for the map: the request waits of waits.js through delays.js, counted once per
// run object. Without that module in the bundle the map shows no delays and says nothing about them.
const delayTool=()=>typeof delayTools==='undefined'?globalThis.delayTools:delayTools
const WAIT_ROWS=200
function waitRows(run){
  const orders = new Map()
  const linked = new Map()
  for (const link of run.links) {
    if (!link.attempt || link.used !== 1) continue
    linked.set(link.attempt.i, !!link.child)
  }
  for (const [i, event] of run.events.entries()) {
    if (!event.request) continue
    if (event.code === 'request_ordered') {
      const ambiguous = orders.has(event.request) || int(event.step) == null
      orders.set(event.request, ambiguous ? null : {i, step:event.step, record:null})
    } else {
      const order = orders.get(event.request)
      if (order && !order.record) order.record = event
    }
  }
  const rows = []
  let total = 0
  for (const [request, order] of orders) {
    if (!order) continue
    total++
    if (rows.length >= WAIT_ROWS) continue
    const child = !linked.has(order.i) ? 'потомка в модели нет'
      : linked.get(order.i) ? 'журнал потомка доставлен' : 'журнал потомка не доставлен'
    rows.push({request, step:order.step, record:order.record, child})
  }
  return {rows, total}
}
function mountRunFamily(root,options){
  const onSelect=typeof options?.onSelect==='function'?options.onSelect:null
  const el=(p,t,v='',cls='')=>{const e=document.createElement(t);e.textContent=v;if(cls)e.className=cls;p.append(e);return e}
  const css=(e,rules)=>{for(const [k,v] of Object.entries(rules))e.style[k]=v}
  const note=(p,v)=>el(p,'p',v,'rf-note')
  const indent={paddingLeft:'clamp(8px,3vw,18px)',margin:'0'}
  const press=e=>css(e,{whiteSpace:'normal',maxWidth:'100%',minHeight:'44px',textAlign:'left'})
  const section=el(root,'section','','rf')
  section.setAttribute('aria-label','Дерево запусков')
  css(section,{overflowWrap:'anywhere',minWidth:'0'})
  const live=el(section,'span','','rf-live')
  live.setAttribute('aria-live','polite')
  const summary=el(section,'p','','rf-summary')
  // The overview: every run and every undelivered link of the family, one row each, whatever
  // is expanded in the tree. Keyboard moves over its rows.
  const overview=el(section,'ul','','rf-overview')
  overview.setAttribute('aria-label','Все запуски семьи')
  css(overview,{paddingLeft:'0',margin:'6px 0 0',listStyle:'none'})
  const tree=el(section,'ul','','rf-tree')
  css(tree,{paddingLeft:'clamp(8px,3vw,18px)',margin:'6px 0 0'})
  const detail=el(section,'section','','rf-detail')
  css(detail,{overflow:'auto',marginTop:'10px'})
  // events: the chosen event of every run met so far, by run key; a run keeps it while the family lives.
  const state={run:null,open:new Set(),events:new Map(),sel:null,shape:null,tv:null,order:[],more:new Map(),saved:null}
  // A run saved by run-diff, chosen by the user, for the change of the delays of the chosen run.
  // Built with the first run when delays.js is in the bundle; it comes after the tree (2) and the
  // detail (3), whose places the tests and the keyboard rely on.
  let generation=0,savedRow=null,savedNote=null,picker=null
  function mountSource(){
    if(savedRow||!delayTool())return
    savedRow=el(section,'div','','rf-delay-source')
    savedNote=el(savedRow,'span','','rf-delay-source-note')
    savedNote.setAttribute('role','status')
    picker=el(savedRow,'input','','rf-delay-file')
    picker.type='file';picker.accept='.json';picker.hidden=true
    const pick=el(savedRow,'button','Сравнить задержки с файлом запуска','rf-delay-pick')
    press(pick)
    pick.onclick=()=>picker.click()
    picker.onchange=async()=>{
      const file=picker.files?.[0],tool=delayTool()
      picker.value=''
      if(!file)return
      const ticket=++generation
      try{
        const run=await tool.read(file)
        if(destroyed||ticket!==generation)return
        state.saved=run
        savedNote.textContent='Файл запуска прочитан · записей '+run.events.length+'. Соответствие запросов — реконструкция.'
        live.textContent='Задержки сопоставлены с сохранённым запуском.'
        render()
      }catch{
        if(!destroyed&&ticket===generation)savedNote.textContent='Не удалось прочитать файл запуска. Нужна запись сравнения до 128 МиБ.'
      }
    }
  }
  let destroyed=false,time=null,eventLine=null
  const analysed=new WeakMap()
  const stats=run=>{const t=delayTool();if(!t||!run)return null;if(!analysed.has(run))analysed.set(run,t.ofEvents(run.events,run.versions));return analysed.get(run)}
  // The family keeps an unloaded history as no events: both leave the delays unknown.
  const brief=(d,r)=>!d.loaded||!r.events.length?'задержки не известны':!d.requests?'задержек не измерено':d.wait.ms===null?'ожидание не определено':'ожидание '+delayTool().span(d.wait.ms)+' (объединение)'
  const idof=run=>run.key||'p:'+run.path
  // The runs from the root to the one with this id, or nothing.
  const chain=(run,id,done=[])=>{if(idof(run)===id)return[...done,run]
    for(const l of run.links){if(!l.child)continue;const hit=chain(l.child,id,[...done,run]);if(hit)return hit}return null}
  const choose=run=>{const id=idof(run);if(state.sel.id!==id){state.sel={id};render();report(locate(state.run,id)||run)}}
  const stopTime=()=>{state.tv?.destroy();state.tv=null}
  const find=(n,test)=>{if(test(n))return n;for(const c of n.children){const hit=find(c,test);if(hit)return hit}return null}
  const locate=(run,id)=>!run?null:idof(run)===id?run:run.links.reduce((hit,l)=>hit||locate(l.child,id),null)
  const eventText=(run,index)=>{const e=run.events[index]
    return 'Выбрано событие №'+(index+1)+' из '+run.events.length+' · '+(e.code||'без названия')+' · шаг '+(e.step??'—')+' · '+(e.state||'состояние не записано')}
  const report=run=>{
    const e=run.events[state.sel.index]
    onSelect?.({id:run.id||null,name:run.name,index:e?state.sel.index:null,code:e?.code??null,step:e?.step??null})
  }
  function drawTime(box,run,index){
    if(!run.events.length)note(box,'История не загружена: время событий не известно.')
    else if(typeof mountTimeview!=='function')note(box,'Временная шкала недоступна.')
    else state.tv=mountTimeview(box,{history:{events:run.events.map(e=>({code:e.code,record:{step:e.step,state:e.state,request:e.request,at:e.at}}))}},index,seek)
  }
  // A step on the time axis of the selected run; the tree is not touched.
  function seek(i){
    const run=locate(state.run,state.sel.id)
    if(!run||!run.events.length)return
    const index=Math.min(run.events.length-1,Math.max(int(i)??0,0))
    state.sel.index=index
    state.events.set(state.sel.id,index)
    eventLine.textContent=eventText(run,index)
    const focused=time.contains(document.activeElement)
    stopTime()
    time.replaceChildren()
    drawTime(time,run,index)
    if(focused)find(time,n=>n.getAttribute?.('aria-current')==='step')?.focus?.()
    report(run)
  }
  function select(run){
    const id=idof(run)
    state.sel={id,index:Math.min(Math.max(state.events.has(id)?state.events.get(id):run.events.length-1,0),Math.max(run.events.length-1,0))}
    state.events.set(id,state.sel.index)
  }
  function renderRun(box,run,parent,seen){
    const id=idof(run),chosen=state.sel.id===id
    const li=el(box,'li','','rf-run')
    css(li,{margin:'6px 0',overflowWrap:'anywhere'})
    const row=el(li,'div','','rf-row')
    css(row,{display:'flex',flexWrap:'wrap',alignItems:'center',gap:'6px'})
    const pick=el(row,'button',run.name,'rf-select')
    press(pick)
    pick.dataset.rfFocus='s:'+run.path
    pick.setAttribute('aria-pressed',String(chosen))
    el(pick,'span',' · выбран','rf-mark').hidden=!chosen
    // Another run becomes the selection at its latest event; the same run keeps its event.
    pick.onclick=()=>choose(run)
    el(row,'span',(run.finished?'финиш записан':'нет записи о финише')+' · событий: '+run.events.length,'rf-status').style.fontSize='13px'
    if(parent)note(li,'Родитель: '+(parent.attempt?via(parent):'связь не подтверждена')+(run.id?' · идентификатор '+run.id:''))
    if(seen.has(id)){note(li,'Повтор запуска внутри своей ветви: вложение не показано.');return}
    const content=run.links.length
    if(!content)return
    const open=state.open.has(id),listId='rf-list-'+(++serial)
    const toggle=el(row,'button',(open?'▾':'▸')+' Потомки: '+content,'rf-toggle')
    press(toggle)
    toggle.dataset.rfFocus='t:'+run.path
    toggle.setAttribute('aria-expanded',String(open))
    toggle.setAttribute('aria-controls',listId)
    toggle.onclick=()=>{open?state.open.delete(id):state.open.add(id);render()}
    if(!open)return
    const kids=el(li,'ul','','rf-children')
    kids.id=listId
    css(kids,indent)
    for(const l of run.links){
      const item=el(kids,'li','','rf-link')
      if(!l.child||l.cut)note(item,l.attempt?'Родитель: '+via(l):'связь с родителем не подтверждена')
      for(const n of linkNotes(l))note(item,n)
      if(!l.child||l.cut)continue
      const inner=el(item,'ul','','rf-children')
      css(inner,indent)
      renderRun(inner,l.child,l,new Set([...seen,id]))
    }
  }
  // The path from the root to a run, one hop per span; the last hop is the run itself.
  function pathLine(box,run,chosen){
    const line=el(box,'p','','rf-path '+(chosen===run?'rf-path-root':'rf-path-child'))
    line.setAttribute('aria-label','Путь к выбранному запуску')
    if(chosen===run){line.textContent='Корень показанного дерева';return}
    el(line,'span','Родители: ','rf-path-lead')
    const line0=chain(run,idof(chosen))||[]
    line0.slice(0,-1).forEach((r,n)=>{
      const l=r.links.find(x=>x.child&&idof(x.child)===idof(line0[n+1]))
      el(line,'span',(n?' → ':'')+(l?.attempt&&l.used===1?via(l):'шаг не подтверждён · запрос '+(l?.request||'—')),'rf-hop'+(n===line0.length-2?' rf-hop-last':''))
    })
    return line
  }
  // Rows of the overview, in drawing order: a run, then for each of its links a gap or a subtree.
  function orderOf(run){
    const out=[]
    const walk=(r,parent)=>{out.push({run:r,parent});for(const l of r.links)!l.child||l.cut?out.push({gap:l}):walk(l.child,l)}
    walk(run,null)
    return out
  }
  function renderOverview(run,chosen,path){
    for(const row of state.order){
      const id=row.run?idof(row.run):null,selected=id!==null&&state.sel.id===id,on=id!==null&&path.has(id)
      const li=el(overview,'li','','rf-overview-row'+(selected?' rf-selected':'')+(on?' rf-on-path':''))
      if(row.gap){
        el(li,'p',linkState(row.gap),'rf-overview-gap')
        if(row.gap.attempt&&row.gap.used===1)el(li,'p',' · задержки потомка не известны: журнал не получен','rf-overview-delay').style.fontSize='13px'
        continue
      }
      const r=row.run,pick=el(li,'button',r.name,'rf-select rf-overview-select')
      press(pick)
      pick.dataset.rfFocus='o:'+r.path
      pick.tabIndex=selected?0:-1
      pick.setAttribute('aria-pressed',String(selected))
      if(selected)pick.setAttribute('aria-current','true')
      pick.onclick=()=>choose(r)
      if(on)el(pick,'span',' · на пути к выбранному','rf-mark')
      el(li,'span',(row.parent?linkState(row.parent):'корень')+' · '+(r.finished?'финиш записан':'нет записи о финише')+' · событий: '+r.events.length,'rf-overview-status').style.fontSize='13px'
    const d=stats(r)
    if(d)el(li,'span',' · '+brief(d,r),'rf-overview-delay').style.fontSize='13px'
    }
  }
  // Delays of the chosen run and of its place in the family: confirmed intervals and their union,
  // the unknown part, the child of each order and, when a run is saved for comparison, the change
  // against it. Rows seek the chosen run's time axis; nothing here claims an outcome.
  function renderDelays(box,chosen,run){
    const tool=delayTool()
    if(!tool)return
    const d=stats(chosen),span=v=>tool.span(v)
    note(box,'Задержки запуска «'+chosen.name+'»').className='rf-note rf-delays-title'
    if(!d.loaded||!chosen.events.length){note(box,'История не загружена: задержки не известны.');return}
    // The link of the chosen run in its parent, and the parent itself.
    const lineage=chain(run,idof(chosen)),parentRun=lineage.at(-2)
    const parent=parentRun?parentRun.links.find(l=>l.child&&idof(l.child)===idof(chosen))||null:null
    // The order of the parent around the chosen run, with this run's journal inside it.
    const parentWait=()=>{
      if(!parent)return
      const line=parent.attempt&&parent.used===1?stats(parentRun).cycles.filter(c=>c.id===parent.request):[]
      if(line.length===1&&line[0].kind==='cycle'&&!line[0].reasons.length){
        const c=line[0]
        note(box,'Ожидание родителя по этому запуску: заказ «'+c.id+'» · №'+(c.o.i+1)+' → №'+(c.c.i+1)+' · до отправки '+span(c.before)+' · после отправки '+span(c.after)+
          ' · весь интервал '+span(c.o.at===null||c.c.at===null||c.c.at<c.o.at?null:c.c.at-c.o.at)+'. '+tool.childNote(chosen.events,[c.o.at,c.c.at])+'.')
      }else note(box,'Ожидание родителя: заказ «'+parent.request+'» · закрытия без оговорок в истории родителя нет: длительность не известна.')
    }
    if(!d.requests){note(box,'Запросов в истории этого запуска нет: задержки не измерены.');parentWait();return}
    note(box,'Задержка до отправки — от заказа до первой отправки, после отправки — от первой отправки до закрытия, по отметкам '+
      'времени записей одного запуска. Полных циклов без оговорок: '+d.clean+'. Ожидание до отправки (объединение): '+span(d.before.ms)+
      ', после отправки (объединение): '+span(d.after.ms)+', всего: '+span(d.wait.ms)+'. Пересекающиеся и вложенные интервалы учтены один раз'+
      (d.wait.overlaps?'; сложение по отдельности дало бы '+span(d.wait.sum)+'.':'.'))
    const unknown=tool.gaps(d)
    if(unknown.length)note(box,'Неизвестно: '+unknown.join('; ')+'. Длительность этих запросов не определена.')
    if(chosen.versions.length)note(box,'Участки версий запуска: '+chosen.versions.length+'; запрос не соединяется через границу или разрыв участка. Сравнение с файлом — только внутри участка с той же границей и ревизией.')
    const saved=state.saved,cmp=tool.against(d,saved,chosen.machine)
    if(saved){
      const head={unnamed:'У запуска нет имени машины: задержки не сопоставлены.',
        incompatible:'Файл сравнения другой машины: задержки не сопоставлены.',invalid:'Файл сравнения не читается как запуск: задержки не сопоставлены.',
        different:'Записи совпадают до расхождения в №'+(cmp.limit+1)+': сопоставлены только циклы до него.',
        prefix:'Запись сравнения короче: сопоставлены только циклы до №'+(cmp.limit+1)+'.',equal:'Коды, шаги и состояния записей совпадают.'}[cmp.kind]
      if(head)note(box,'Сравнение с сохранённым запуском: '+head)
      const why=[]
      if(cmp.unmatched)why.push(cmp.unmatched+' — запросы в записи сравнения идут впереплет, привязка без идентификаторов неоднозначна')
      if(cmp.boundary)why.push(cmp.boundary+' — граница версий внутри цикла или на другом месте, чем в записи сравнения')
      if(cmp.revision)why.push(cmp.revision+' — ревизия участка отличается от записи сравнения')
      if(!['invalid','unnamed','incompatible'].includes(cmp.kind))note(box,(cmp.rows.length?'Сопоставлено циклов: '+cmp.rows.length+'. '+tool.tallyText(tool.tally(cmp.rows)):'Сопоставленных циклов нет.')+
        (why.length?' Не сопоставлено: '+why.join('; ')+'.':'.'))
      if(cmp.rows.length)note(box,'В файле сравнения нет идентификаторов запросов: отправка и закрытие привязаны к заказу по порядку записей '+
        'и только там, где между ними нет других запросов. Это реконструкция по равным записям, не записанный факт.')
    }
    const list=el(box,'ul','','rf-waits rf-delays')
    list.setAttribute('aria-label','Задержки запросов запуска')
    css(list,{paddingLeft:'clamp(8px,3vw,18px)',margin:'6px 0 0'})
    const byCycle=new Map(cmp.rows.map(r=>[r.cycle,r]))
    const go=(li,name,i,what)=>{const b=el(li,'button',name,'rf-delay-go');b.dataset.index=String(i)
      b.title='Перейти к '+what+': событие №'+(i+1);b.setAttribute('aria-label',b.title);b.onclick=()=>seek(i)}
    const marks=(li,c,what)=>{go(li,'Заказ',c.o.i,'заказу');if(c.s)go(li,'Отправка',c.s.i,'отправке');if(c.c)go(li,'Закрытие',c.c.i,'закрытию');li.dataset.kind=what}
    const linkOf=c=>chosen.links.filter(l=>l.attempt&&l.used===1&&l.request===c.id)
    for(const c of d.cycles.slice(0,tool.LIMIT)){
      const r=byCycle.get(c)
      if(c.kind!=='cycle'||c.reasons.length){
        const li=el(list,'li','','rf-delay rf-delay-unknown')
        el(li,'span','Заказ «'+c.id+'» · №'+(c.o.i+1)+' → №'+(c.c.i+1)+' · '+(c.kind==='unsent'?'закрыт без отправки: задержек нет':c.reasons.map(x=>tool.reasonText[x]).join('; ')+' · задержка не определена'),'rf-delay-line')
        marks(li,c,'unknown')
        continue
      }
      const li=el(list,'li','','rf-delay rf-delay-cycle')
      el(li,'span','Заказ «'+c.id+'» · №'+(c.o.i+1)+' → №'+(c.s.i+1)+' → №'+(c.c.i+1)+' · до отправки '+span(c.before)+' · после отправки '+span(c.after),'rf-delay-line')
      const l=linkOf(c)
      if(l.length===1)el(li,'span',' · '+(l[0].cut?'вложение глубже не показано':!l[0].child?'потомок не доставлен: задержки потомка не известны':tool.childNote(l[0].child.events,[c.o.at,c.c.at])),'rf-delay-child')
      if(r)el(li,'span',' · к записи сравнения: до отправки '+tool.change(r.delta.before)+' (там '+span(r.before)+'), после отправки '+tool.change(r.delta.after)+' (там '+span(r.after)+')','rf-delay-change')
      marks(li,c,'cycle')
    }
    for(const c of d.broken.slice(0,tool.LIMIT)){
      const li=el(list,'li','','rf-delay rf-delay-unknown')
      el(li,'span','Заказ «'+c.id+'» · №'+(c.o.i+1)+(c.s?' → №'+(c.s.i+1):'')+' · повторный заказ до закрытия: привязка закрытия неоднозначна, задержка не определена','rf-delay-line')
      marks(li,{...c,c:null},'broken')
    }
    for(const c of d.open.slice(0,tool.LIMIT)){
      const li=el(list,'li','','rf-delay rf-delay-unknown')
      const why=c.reasons.length?' · '+c.reasons.map(x=>tool.reasonText[x]).join('; '):''
      el(li,'span',c.stage===1?'Заказ «'+c.id+'» · №'+(c.o.i+1)+' · заказан и не отправлен: задержка не определена'+why
        :'Заказ «'+c.id+'» · №'+(c.o.i+1)+' → №'+(c.s.i+1)+' · закрытия в полученной истории нет: задержка после отправки не определена · до отправки '+span(c.before)+why,'rf-delay-line')
      marks(li,{...c,c:null},'open')
    }
    const more=d.cycles.length+d.broken.length+d.open.length-list.children.length
    if(more>0)note(box,'Показано запросов: '+list.children.length+' из '+(d.cycles.length+d.broken.length+d.open.length)+'.')
    parentWait()
    // Across runs the stamps belong to different journals: the number holds only if their clocks are comparable.
    const parts=[],walkAll=r=>{for(const p of stats(r)?.parts||[])parts.push(p);for(const l of r.links)if(l.child&&!l.cut)walkAll(l.child)}
    parts.length=0;walkAll(run)
    note(box,'Ожидание всей семьи: '+span(tool.union(parts).ms)+' — объединение интервалов всех запусков, если часы запусков сопоставимы (это не проверяется). '+
      'Положение журнала потомка относительно интервала родителя верно при том же условии.')
  }
  // Arrow keys on a row of the overview: up and down along the rows, left to the parent,
  // right to the first child with a journal. The selection follows the focus.
  function onKey(e){
    if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return
    const key=e.target?.dataset?.rfFocus
    if(typeof key!=='string'||!key.startsWith('o:'))return
    const at=state.order.findIndex(r=>r.run&&'o:'+r.run.path===key)
    if(at<0||!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Home','End'].includes(e.key))return
    e.preventDefault?.()
    const pathOf=state.order[at].run.path
    let next=null
    if(e.key==='ArrowDown')next=state.order.slice(at+1).find(r=>r.run)
    else if(e.key==='ArrowUp')next=state.order.slice(0,at).reverse().find(r=>r.run)
    else if(e.key==='Home')next=state.order[0]
    else if(e.key==='End')next=state.order.slice().reverse().find(r=>r.run)
    // The path of the parent: everything before the last position; '' is the root.
    else if(e.key==='ArrowLeft')next=state.order.find(r=>r.run&&r.run.path===(pathOf.lastIndexOf('.')<0?'':pathOf.slice(0,pathOf.lastIndexOf('.'))))
    else next=state.order.find(r=>r.run&&r.run.path.startsWith(pathOf+'.')&&r.run.path.slice(pathOf.length+1).indexOf('.')<0)
    if(!next||!next.run)return
    state.sel={id:idof(next.run)}
    render()
    report(next.run)
    find(section,n=>n.dataset?.rfFocus==='o:'+next.run.path)?.focus?.()
  }
  section.onkeydown=onKey
  function linkDelays(box,run,seek){
    const part=el(box,'section','','rf-link-waits')
    part.setAttribute('aria-label','Задержки по связям с потомками')
    el(part,'h4','Задержки по связям с потомками','rf-link-waits-title')
    note(part,'До отправки — от заказа родителя до первой отправки, после отправки — от первой отправки до конца. '+
      'Это расстояния между записями родителя по их отметкам времени, а не время потомка: что вызвало задержку, из них не следует. Запросы могут идти одновременно.')
    if(typeof waitTools!=='object'||!waitTools||typeof waitTools.analyze!=='function'){note(part,'Анализ задержек недоступен.');return}
    const a=waitTools.analyze(run.raw)
    if(!a.loaded){note(part,'История не загружена: задержки по связям не известны.');return}
    if(!run.links.length){note(part,'Потомков в модели нет: связей для сравнения нет.');return}
    // The cycle of an order by its event; an order left by a repeated order has no kind and is known by its place.
    const cycle=new Map(),left=new Set()
    for(const c of a.cycles)cycle.set(c.o.i,c)
    for(const c of a.open)cycle.set(c.o.i,c)
    for(const c of a.broken){cycle.set(c.o.i,c);left.add(c.o.i)}
    // Rows are drawn WAIT_ROWS at a time; the rest are behind a button, never hidden for good.
    const id=idof(run),limit=WAIT_ROWS*(1+(state.more.get(id)||0)),shown=run.links.slice(0,limit)
    let clean=0
    const valid=c=>c?.kind==='cycle'&&!c.reasons.length&&c.before!==null&&c.after!==null
    let longest=null
    for(const link of run.links){
      if(!link.attempt||link.used!==1)continue
      const c=cycle.get(link.attempt.i)
      if(!valid(c))continue
      const elapsed=c.c.at-c.o.at
      if(!longest||elapsed>longest.elapsed)longest={link,c,elapsed}
    }
    if(longest){
      const {link,elapsed}=longest
      const summary=el(part,'p','','rf-lw-longest')
      el(summary,'strong','Самое долгое ожидание среди подтверждённых связей · '+spanText(elapsed))
      el(summary,'span',' · '+(link.child?.name||'потомок без журнала')+' · запрос '+link.request+' · шаг '+link.step)
    }
    const list=el(part,'ul','','rf-lw-list')
    function go(li,name,i){
      const b=el(li,'button',name,'rf-lw-go')
      b.dataset.index=String(i)
      b.title='Перейти к событию №'+(i+1)+' родителя'
      b.setAttribute('aria-label',name+' · '+b.title)
      b.onclick=()=>seek(i)
    }
    for(const l of shown){
      // A link without a step is bound to no order of its own, whatever its request: no numbers.
      const bound=l.attempt&&l.used===1,c=bound?cycle.get(l.attempt.i):null
      const lead='Шаг '+(l.step??'—')+' · запрос '+(l.request||'—'),li=el(list,'li','','rf-lw')
      el(li,'p',lead,'rf-lw-lead')
      if(!bound){
        li.className='rf-lw rf-lw-unconfirmed'
        el(li,'p',l.attempt?'Несколько потомков указывают на один заказ: связь неоднозначна, задержка не относится к одному потомку.'
          :'Связь с родителем не подтверждена'+(why(l)?' · '+why(l):'')+' · задержка не определена.','rf-lw-note')
        continue}
      if(valid(c)){
        li.className='rf-lw rf-lw-clean'
        const marks=el(li,'p','','rf-lw-marks'),jumps=el(li,'p','','rf-lw-jumps')
        el(marks,'span','заказ №'+(c.o.i+1),'rf-lw-mark');el(marks,'span',' → ','rf-lw-arrow')
        el(marks,'span','отправка №'+(c.s.i+1)+' · до отправки '+spanText(c.before),'rf-lw-mark');el(marks,'span',' → ','rf-lw-arrow')
        el(marks,'span','конец №'+(c.c.i+1)+' · после отправки '+spanText(c.after),'rf-lw-mark')
        el(li,'p','до отправки '+spanText(c.before)+', после отправки '+spanText(c.after)+': '+
          (c.before===c.after?'фазы одинаковы по длительности':'после отправки '+(c.after>c.before?'дольше':'короче')+', чем до отправки'),'rf-lw-compare')
        go(jumps,'Начало',c.o.i);go(jumps,'Отправка',c.s.i);go(jumps,'Конец',c.c.i)
        if(l.child)el(li,'p',l.child.name,'rf-lw-child')
        clean++
        continue
      }
      li.className='rf-lw rf-lw-flagged'
      el(li,'p',!c?'Записи заказа вне однозначного участка версии: задержка не определена.'
        :c.kind==='unsent'?'Конец записан без отправки: интервалы неизвестны.'
        :left.has(c.o.i)?'Заказ оставлен повторным заказом: привязка дальнейших записей неоднозначна, задержка не определена.'
        :a.open.includes(c)?'Конец не записан в полученной истории: длительность не определена'+(c.reasons.length?' · '+c.reasons.map(r=>reasonWords[r]).join('; '):'')+'.'
        :'Последовательность повреждена: '+c.reasons.map(r=>reasonWords[r]).join('; ')+'.','rf-lw-note')
      // Without numbers there is still a way to the records of the order.
      if(c){const j=el(li,'p','','rf-lw-jumps');go(j,'Начало',c.o.i);if(c.s)go(j,'Отправка',c.s.i);if(c.c)go(j,'Конец',c.c.i)}
    }
    if(run.links.length>shown.length){
      const rest=run.links.length-shown.length,more=el(part,'button','Показать ещё связи ('+rest+')','rf-lw-more')
      press(more);more.dataset.rfFocus='w:'+run.path
      more.onclick=()=>{state.more.set(id,(state.more.get(id)||0)+1);render()}
    }
    // What the history of the run holds in general, so that the rows can be read against it.
    const i=a.issues,problems=[]
    if(i.reorder)problems.push('повторный заказ до конца — '+i.reorder)
    if(i.repeats)problems.push('несколько отправок — '+i.repeats)
    if(i.skips)problems.push(i.skips+' '+plural(i.skips,['отметка','отметки','отметок'])+' отправки или конца без заказа')
    if(i.unstamped)problems.push(i.unstamped+' '+plural(i.unstamped,['отметка','отметки','отметок'])+' времени отсутствует или непригодна')
    if(i.decreasing)problems.push('время убывает — '+i.decreasing)
    if(problems.length)note(part,'По истории запуска: '+problems.join('; ')+'. Эти записи в задержки не входят.')
    const cmp=a.compare
    if(cmp.count)note(part,'По запуску чистых циклов '+cmp.count+': после отправки дольше в '+cmp.afterLonger+', до отправки дольше в '+cmp.beforeLonger+
      (cmp.equal?', одинаково в '+cmp.equal:'')+'. Сравнение по записям родителя, не по потомкам.')
    if(!longest)note(part,'Чистых циклов по связям нет: числа задержек не показаны.')
    part.dataset.clean=String(clean)
  }
  function render(){
    const active=document.activeElement
    const focus=active&&root.contains(active)?active.dataset?.rfFocus:null
    stopTime()
    overview.replaceChildren();tree.replaceChildren();detail.replaceChildren()
    summary.textContent=''
    const run=state.run
    if(savedRow)savedRow.hidden=true
    if(!run)return
    mountSource()
    if(savedRow)savedRow.hidden=false
    const confirmed=run.links.filter(l=>l.attempt&&l.used===1&&l.child).length
    const claimed=new Set(run.links.map(l=>l.attempt?.i)),unclaimed=run.events.filter((e,i)=>e.code==='request_ordered'&&e.request&&!claimed.has(i)).length
    summary.textContent='Запуск «'+run.name+'» · потомков в модели: '+run.links.length+' · подтверждено историей: '+confirmed+
      ' · не доставлено: '+(run.links.length-run.links.filter(l=>l.child).length)+' · заказов без потомка в модели: '+unclaimed+'. Отсутствующий журнал потомка не означает успех.'
    const chosen=locate(run,state.sel.id)||run,id=idof(chosen)
    select(chosen)
    state.order=orderOf(run)
    const path=new Set((chain(run,id)||[]).map(idof))
    renderOverview(run,chosen,path)
    renderRun(tree,run,null,new Set())
    el(detail,'h3',chosen.name,'rf-heading')
    note(detail,chosen.key?'Ключ запуска получен, в страницу не выводится.':'Ключ запуска отсутствует: смена и повтор запуска не различаются.')
    if(chosen.id)note(detail,'Идентификатор: '+chosen.id)
    pathLine(detail,run,chosen)
    // Orders of the chosen run: a record with the same request, or the absence of one.
    const {rows:waits,total}=waitRows(chosen)
    if(total){
      const list=el(detail,'ul','','rf-waits')
      list.setAttribute('aria-label','Заказы запуска и записи о них')
      css(list,{paddingLeft:'clamp(8px,3vw,18px)',margin:'6px 0 0'})
      for(const w of waits){
        const li=el(list,'li','','rf-wait '+(w.record?'rf-wait-recorded':'rf-wait-unrecorded'))
        el(li,'span','Заказ «'+w.request+'» · шаг '+w.step+' · ','rf-wait-order')
        el(li,'span',w.record?'дальше в истории есть запись '+w.record.code+' с этим запросом · шаг '+(w.record.step??'—')
          :'дальше в истории записей с этим запросом нет','rf-wait-state')
        el(li,'span',' · '+w.child,'rf-wait-child')
      }
      if(total>waits.length)note(detail,'Показано заказов: '+waits.length+' из '+total+'.')
    }
    if(chosen.links.length)linkDelays(detail,chosen,seek)
    note(detail,chosen.finished?'Запись о финише есть. Она подтверждает завершение журнала, а не успех результата.'
      :'Записи о финише нет: запуск мог продолжаться или оборваться.')
    if(!chosen.events.length)note(detail,'История не загружена: события и время не известны.')
    else eventLine=note(detail,eventText(chosen,state.sel.index))
    renderDelays(detail,chosen,run)
    time=el(detail,'div','','rf-time')
    drawTime(time,chosen,chosen.events.length?state.sel.index:-1)
    if(focus)find(section,n=>n.dataset?.rfFocus===focus)?.focus?.()
  }
  function update(model){
    if(destroyed)return
    const run=read(model,64,'0'),prev=state.run
    const lost=!run||!prev
    const other=!lost&&run.key!==prev.key
    const changed=r=>{
      const before=locate(prev,idof(r))
      return before&&!prefix(before.events,r.events)||r.links.some(l=>l.child&&changed(l.child))
    }
    const rewritten=!lost&&!other&&changed(run)
    const reset=lost||other||rewritten
    const news=other?'Смена запуска: выбор и раскрытие сброшены.':rewritten?'История запуска заменена: выбор и раскрытие сброшены.':''
    if(reset){generation++;state.open.clear();state.events.clear();state.more.clear();state.sel=null;state.saved=null;if(savedNote)savedNote.textContent=''}
    state.run=run
    const next=run?shape(run):''
    if(next===state.shape&&!reset)return
    const fresh=state.shape!==null
    state.shape=next
    live.textContent=news||(fresh&&run&&!reset?'Дерево запусков обновлено.':'')
    if(run&&!state.sel)state.sel={id:idof(run),index:run.events.length-1}
    render()
  }
  const api=m=>update(m)
  api.destroy=()=>{destroyed=true;stopTime();root.replaceChildren();state.run=null;state.shape=null;state.open.clear();state.events.clear();state.more.clear();state.sel=null;state.saved=null;if(picker)picker.onchange=null}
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
// The trace of a journal is its identifier here; no digest of it is computed.
export function forestModels(roots){
  const model=r=>({meta:{machine:r.name},history:{trace:r.trace,events:r.events},
    children:r.children.map(({request,step,child})=>({id:'',request,step,model:model(child)}))})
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
