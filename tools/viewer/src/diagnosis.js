// Why a transition was taken, by the data of the received projection only. Pure model: no DOM, no clock, no network.
// diagnose(model,cursor) reads the same fields as screen.js: meta, versions[].start/tree, history.{step,state,events,taken,journal,receipts}
// and explanation (the contract of viewer.nv: step, side, before, after, tree_pinned, matched_rows, checks, verification). Raw event
// parameters never reach the model. Every item carries a kind: 'fact' (a record says so), 'restored' (recomputed by the report,
// not read from the journal) or 'unknown'. The report is never attached to the open event: its contract carries no run, trace or
// event identity, so the binding says so for each field separately and the report stays aside.
// paintDiagnosis(root,diagnosis) renders it once into an empty root through textContent only.
// The event range of a request is the version segment of the cursor: an id may repeat in another version.
const diagnosisTools=(()=>{
const list=v=>Array.isArray(v)?v:[]
const obj=v=>v&&typeof v==='object'?v:{}
const text=(v,max=80)=>typeof v==='string'?v.trim().slice(0,max):''
const has=(o,k)=>Object.hasOwn(obj(o),k)
// Row identifiers only: a string with a separator is never echoed to the page.
const rowId=r=>typeof r==='string'&&r&&!/[\/\\\s]/.test(r)?r:''
const safeWord=/^[A-Za-z0-9_-]{1,64}$/
const outcomes={chosen:'выбрана',guard_true:'условие истинно',guard_false:'ложь: условие ложно',
  guard_error:'ошибка вычисления условия',pattern_false:'событие не подошло, условие не вычислялось',
  skipped:'пропущена без вычисления',no_row:'совпадений нет в просмотренном списке'}
const verdicts={match:['Совпадает','Запись состояния совпадает с повторным вычислением на сверённой части шагов.'],
  mismatch:['Расхождение','Хотя бы одно состояние до шага отчёта расходится с записью. Восстановленные строки записью не опровергнуты и не подтверждены.'],
  not_recorded:['Не сверено','Записи состояния для сверки нет: это не успех и не ошибка.'],
  partial:['Сверено частично','Состояние сверено с записью только для части шагов; итог не переносится на остальные.']}
const scopes={after_state:'Сверялись только состояния после шагов.',none:'Не сверено ничего.'}
const journalSteps={intend:'намерение',admit:'допуск',timer:'допуск таймера',due:'срок ожидания',done:'отметка исполнителя',resolved:'разрешение журнала'}
const eventLabels={machine_started:'Старт',instance_pinned:'Закрепление',event_accepted:'Событие принято',request_ordered:'Запрос',
  request_sent:'Отправка',request_repeated:'Отправка повторно',cancel_ordered:'Отмена заказана',cancel_sent:'Отмена отправлена',
  snapshot_ordered:'Сохранение',engine_resumed:'Возобновление',machine_finished:'Финиш',request_closed:'Закрытие'}
const eventName=c=>eventLabels[c]||(/^[a-z_]{1,40}$/.test(c)?c:'событие без названия')
const outcomeName=o=>({lost:'ответ потерян',applied:'подтверждение',refused:'отказ',http1:'ответ HTTP',exit1:'выход процесса'})[o]||'исход не распознан'

// Same layout as versions.js: a version owns its start up to the next valid start; an unclaimed or twice claimed start is a gap.
function segmentOf(model,cursor){
  const events=list(obj(obj(model).history).events)
  if(!list(obj(model).versions).length)return {tree:model,from:0,to:events.length,position:'whole',last:true}
  const found=new Map()
  for(const v of list(model.versions)){
    const start=obj(v).start
    if(!Number.isSafeInteger(start)||start<0||start>=events.length)continue
    found.set(start,found.has(start)?null:v)
  }
  const starts=[...found.keys()].sort((a,b)=>a-b)
  let owner=null
  for(const s of starts)if(cursor>=s)owner=found.get(s)
  // The gap runs from the end of the last claimed version before the cursor to the next claimed start.
  const claimed=starts.filter(s=>found.get(s))
  const from=claimed.filter(s=>cursor>=s).pop()??-1
  if(from<0)return {tree:null,from:0,to:claimed.find(s=>s>cursor)??events.length,position:'gap',last:false}
  const to=claimed.find(s=>s>from)??events.length
  // `last`: the segment whose journal and receipts the history carries.
  return cursor<to?{tree:obj(found.get(from).tree)||null,from,to,position:'version',last:!claimed.includes(to)}:
    {tree:null,from:to,to:claimed.find(s=>s>to)??events.length,position:'gap',last:!claimed.some(s=>s>to)}
}
// Rows of a tree by the identifiers explain uses: `State#n`, `common#n`, `end:State#n`, `accept:State#n`; a bare name is its end.
function index(tree){
  const rows=new Map(),add=(id,from,to,event)=>{
    if(!id||rows.has(id))return
    rows.set(id,{id,from,to:to==='@same'&&from?from:to,event:text(event,80)})
  }
  for(const s of list(obj(tree).states)){
    const from=text(obj(s.node).name)
    for(const r of list(s.rows))add(from+'#'+obj(r).n,from,text(obj(r).to),obj(r).event)
    // A row on acceptance is taken on entering the state: where from is not named by the tree.
    for(const r of list(s.accept))add('accept:'+from+'#'+obj(r).n,'',text(obj(r).to),obj(r).event)
    add(from,from,'','')
  }
  for(const [i,r] of list(obj(tree).common).entries())add('common#'+obj(r).n,'',text(obj(r).to),obj(r).event)
  for(const r of list(obj(tree).ends))add('end:'+text(obj(r).state)+'#'+obj(r).n,text(obj(r).state),'',obj(r).event)
  return rows
}

// Taken rows are data of the snapshot, read as screen.js reads them: only for the last event, when it is the Save of the snapshot's own step.
function takenOf(h,events,cursor){
  if(!h)return {kind:'unknown',status:'no_history',rows:[],text:'История не загружена: отмеченные снимком строки не известны.'}
  const last=events.at(-1),ev=last?obj(last.record):{}
  if(cursor!==events.length-1)return {kind:'unknown',status:'unconfirmed',rows:[],text:'Открыто не последнее событие: строки снимка к нему не относятся, отмеченные строки не известны.'}
  if(!last||last.code!=='snapshot_ordered'||ev.step!==h.step||ev.state!==h.state)return {kind:'unknown',status:'unconfirmed',rows:[],text:'Последнее событие не является сохранением снимка своего шага: отмеченные снимком строки не подтверждены.'}
  const rows=list(h.taken).map(rowId).filter(Boolean)
  return {kind:'fact',status:'confirmed',rows,text:rows.length?'Данные снимка шага '+h.step+' отмечают пройденными '+rows.length+' строк.':'Снимок шага '+h.step+' не отмечает пройденной ни одной строки.'}
}

// The report: facts of the report, fields checked against each other where the contract allows, and the binding that is missing.
function reportOf(x,model,cursor){
  if(!x||typeof x!=='object'||!Number.isInteger(x.step))return {kind:'unknown',present:false,text:'Отчёт разбора отсутствует: порядок проверок и причина выбора строки не известны.'}
  const {tree,position}=segmentOf(model,cursor)
  const rows=tree?index(tree):new Map()
  const before=text(x.before),after=text(x.after)
  const checks=list(x.checks).filter(c=>c&&typeof c==='object')
  const items=checks.map((c,n)=>{
    const id=rowId(c.row),r=rows.get(id)
    return {n:n+1,row:id||'—',outcome:/^[a-z_]{1,40}$/.test(c.outcome)?c.outcome:'',known:!!r,target:r?r.to:'',
      kind:'restored',text:(outcomes[c.outcome]||'исход не распознан')+(r&&r.to?' → '+r.to:'')}
  })
  const chosen=items.filter(i=>i.outcome==='chosen')
  const matched=list(x.matched_rows).map(rowId).filter(Boolean)
  const v=obj(x.verification)
  const integrity=[]
  if(matched.length!==chosen.length||matched.some((r,i)=>r!==chosen[i].row))
    integrity.push('matched_rows расходится с проверками: отчёт называет выбранными '+matched.length+' строк, в порядке проверки отмечено '+chosen.length+'.')
  if(v.proves_row!==false)integrity.push('verification.proves_row не равен false: отчёт противоречит формату. Сверка состояния не доказывает выбор строки.')
  if(!verdicts[v.status])integrity.push('Статус сверки не распознан экраном, итог сверки не известен.')
  for(const i of chosen)if(!i.known)integrity.push('Выбранная строка '+i.row+' отсутствует в схеме '+(position==='gap'?'этого участка.':'машины.'))
  // Each binding field on its own: only the tree has a pin in the contract, and only as a flag the viewer verified.
  const binding={run:'unknown',event:'unknown',step:'unverified',tree:x.tree_pinned===true?'pinned':'unknown',attached:false,why:[]}
  binding.why.push(binding.tree==='pinned'?'Дерево: байты совпали с отпечатком отчёта.':'Дерево: отпечаток в отчёте отсутствует, совпадение не проверено.')
  binding.why.push('Запуск: отчёт не несёт идентификатора трассы или артефакта, связь с открытым запуском не проверена.')
  binding.why.push('Событие: отчёт не называет события истории, даже если шаг совпадает, выбор строки события им не доказан.')
  binding.why.push('Шаг: отчёт описывает шаг '+x.step+'; какой это шаг открытого запуска, по данным проекции не проверяется.')
  // Why the chosen row and not a neighbour with the same destination.
  const alternatives=[]
  for(const c of chosen){
    const own=rows.get(c.row)
    if(!own||!own.to)continue
    for(const [id,r] of rows){
      if(id===c.row||r.from!==own.from||r.to!==own.to)continue
      const hit=items.find(i=>i.row===id)
      const verdict=hit?.outcome==='guard_false'?'false':hit?.outcome||'unknown'
      alternatives.push({row:id,target:r.to,checked:hit?hit.n:0,verdict,
        text:hit?hit.text+' (проверка №'+hit.n+')':'Сведений о проверке строки в отчёте нет.'})
    }
  }
  const skipped=alternatives.some(a=>a.verdict==='skipped'),unknown=alternatives.some(a=>a.verdict==='unknown'),both=alternatives.some(a=>a.verdict==='chosen')
  let choice
  if(!chosen.length)choice='Отчёт не отмечает выбранной ни одной строки: причина перехода не известна.'
  else if(!alternatives.length)choice='Соседних строк с тем же исходом и целью в схеме участка не найдено. Это не объясняет выбор строки.'
  else if(both)choice='Несколько строк '+before+' → '+after+' отмечены отчётом как выбранные: какая из них пройдена, не известно.'
  else if(alternatives.some(a=>!['false','skipped','unknown'].includes(a.verdict)))
    choice='К одной цели ведут несколько строк. Исход каждой проверки указан отдельно в порядке отчёта.'
  else if(skipped||unknown)choice='В '+after+' из '+before+' ведёт несколько строк. Одна цель не выбирает между ними: '+
    (skipped?'другая строка пропущена без вычисления, её ложь не доказана; ':'')+(unknown?'про другие строки отчёт проверок не содержит; ':'')+
    'выбор объяснён только порядком проверок отчёта (восстановлено).'
  else choice='Соседние строки с той же целью ложны по отчёту. Порядок и исходы восстановлены повторным вычислением, не прочитаны из журнала.'
  const notes=['Отчёт относится к шагу '+x.step+(typeof x.side==='string'&&x.side?' · сторона '+x.side:'')+'.']
  return {kind:'restored',present:true,separate:true,step:x.step,side:text(x.side,40),before,after,position,
    binding,integrity,verification:{status:text(v.status,40),scope:text(v.scope,40),recognized:!!verdicts[v.status],kind:'fact',
      text:verdicts[v.status]?verdicts[v.status][0]+'. '+verdicts[v.status][1]:'Статус сверки не распознан экраном, итог сверки не известен.'},
    checks:items,matched,alternatives,choice,notes}
}

// Request ids by position, kept per events array: repeated seeks and an appended tail never walk the whole journal again.
// Each projection replaces the effect journal and receipts. Build the
// lookup lazily on the first request selected in that projection.
const ledgers=new WeakMap()
function matching(rows,id){
  let index=ledgers.get(rows)
  if(!index){
    index=new Map()
    for(let n=0;n<rows.length;n++){
      const key=rows[n]?.id
      if(typeof key!=='string'||!safeWord.test(key))continue
      if(!index.has(key))index.set(key,[])
      index.get(key).push(n)
    }
    ledgers.set(rows,index)
  }
  return index.get(id)||[]
}
const indexes=new WeakMap()
function requestIndex(events){
  let idx=indexes.get(events)
  if(!idx){idx=new Map();indexes.set(events,idx);idx.tail=0}
  // The array only grows in place; a shorter one is a new history and starts over.
  if(idx.tail>events.length){idx.clear();idx.tail=0}
  for(let n=idx.tail;n<events.length;n++){
    const request=obj(obj(events[n]).record).request
    if(typeof request!=='string'||!safeWord.test(request))continue
    if(!idx.has(request))idx.set(request,[])
    idx.get(request).push(n)
  }
  idx.tail=events.length
  return idx
}

// The order of the open event: engine events by the request id, inside the version segment of the cursor. The journal and the
// receipts belong to the last segment only, so they are read by the id for the last segment alone. An admission, a timer, an
// executor mark or a receipt of a fixture never becomes a performed effect: the gap between the order and the effect stays open.
function requestOf(h,events,range,cursor){
  const record=cursor>=0&&cursor<events.length?obj(events[cursor].record):{}
  const id=typeof record.request==='string'&&safeWord.test(record.request)?record.request:''
  if(!id)return {kind:'unknown',present:false,gap:true,text:'Открытое событие не называет идентификатора запроса: связи заказа с эффектом нет.'}
  const marks=[]
  for(const n of requestIndex(events).get(id)||[]){
    if(n<range.from||n>=range.to)continue
    const r=obj(obj(events[n]).record)
    marks.push({n:n+1,code:obj(events[n]).code,step:Number.isSafeInteger(r.step)?r.step:null})
  }
  const own=[],notes=[]
  let journal=[]
  if(range.last){
    const raw=list(obj(h).journal)
    for(const n of matching(raw,id)){
      const l=obj(raw[n])
      if(journalSteps[l.kind]&&l.id===id)journal.push({n:n+1,kind:l.kind,outcomeName:outcomeName(l.outcome)})
    }
    if(Array.isArray(obj(h).receipts))for(const n of matching(h.receipts,id)){
      const o=obj(h.receipts[n])
      if(o.id===id)own.push({status:o.status,attempt:Number.isSafeInteger(o.attempt)?o.attempt:null})
    }
  }else notes.push('Журнал и квитанции относятся к последнему участку: для этого участка связь по одинаковому идентификатору не проверяется.')
  let state,kind='unknown'
  if(!range.last)state='Записи журнала для этого участка не читаются.'
  else if(!h)state='История не загружена.'
  else if(!journal.length)state='В журнале эффектов строк с этим идентификатором нет. Отсутствие записи — не отсутствие эффекта.'
  else{
    const last=journal.at(-1),has=k=>journal.some(l=>l.kind===k)
    if(last.kind==='done'||last.kind==='resolved'){
      kind='fact'
      state='Запись журнала: '+journalSteps[last.kind]+', '+last.outcomeName+'. Чем она установлена, модель не передаёт: выполнение не доказано.'
    }else if(has('admit')||has('timer')){
      kind='fact'
      state='Записан '+[has('admit')?'допуск':'',has('timer')?'допуск таймера':'',has('due')?'срок ожидания':''].filter(Boolean).join(' и ')+
        '. Допуск — не отправка: сама отправка и её результат не доказаны.'
    }else{
      state='Среди записей по этому идентификатору допуска нет. Что было дальше, журнал не говорит.'
    }
  }
  const receipt='Независимой квитанции нет: разрыв между заказом и эффектом сохранён.'+
    (own.length?' Квитанция фикстуры по этому идентификатору: '+(own.some(o=>o.status==='missing')?'квитанция отсутствует':own.every(o=>o.status==='matched')?'поля совпадают с записью':'поля расходятся с записью')+'. Что устанавливает эта квитанция, модель не передаёт.':'')
  const chain=journal.map(l=>'№'+l.n+' '+journalSteps[l.kind]+(['done','resolved'].includes(l.kind)?': '+l.outcomeName:'')).join(' → ')
  return {kind,present:true,id,gap:true,range:{from:range.from+1,to:Math.min(range.to,events.length)},journal,marks,receipt,notes,
    text:state+' '+receipt,chain:'Путь по журналу: '+(chain||'строк нет')+'.'}
}

function diagnose(model,cursor=-1){
  const m=obj(model),h=m.history&&typeof m.history==='object'&&Array.isArray(m.history.events)?m.history:null
  const events=list(h?.events)
  const at=Number.isSafeInteger(cursor)&&cursor>=0&&cursor<events.length?cursor:events.length-1
  const record=events[at]?obj(events[at].record):{}
  return {kind:'diagnosis',position:events.length?{n:at+1,total:events.length,code:text(events[at].code,40),step:Number.isSafeInteger(record.step)?record.step:null,
      state:text(record.state,80),request:typeof record.request==='string'&&safeWord.test(record.request)?record.request:''}:null,
    report:reportOf(m.explanation,model,at),taken:takenOf(h,events,at),request:requestOf(h,events,segmentOf(model,at),at)}
}

function paintDiagnosis(root,d){
  if(!root||typeof root.replaceChildren!=='function')return
  const el=(tag,cls,value)=>{
    const item=document.createElement(tag)
    item.className=cls
    item.textContent=value
    return item
  }
  const item=(parent,kind,label,value)=>{
    const line=el('li','item dg-item','')
    line.dataset.kind=kind
    line.append(el('code','dg-kind',kind==='fact'?'факт':kind==='restored'?'восстановлено':'неизвестно'),el('span','dg-label',label),el('span','dg-value',value))
    parent.append(line)
  }
  const ul=(parent,cls,label)=>{
    if(label)parent.append(el('h3','dg-title',label))
    const box=el('ul',cls,'')
    box.tabIndex=0
    box.setAttribute('role','region')
    if(label)box.setAttribute('aria-label',label)
    parent.append(box)
    return box
  }
  root.replaceChildren(el('small','dg-head','ПОЧЕМУ ЭТА СТРОКА · ФАКТ, ВОССТАНОВЛЕНО, НЕИЗВЕСТНО'))
  const p=m=>root.append(el('p','dg-part',m))
  const pos=d.position
  if(!pos){p('История не загружена: открытое событие отсутствует, разбор относится только к отчёту и снимку.')}
  else p('Открытое событие №'+pos.n+' из '+pos.total+' · '+(eventLabels[pos.code]||pos.code)+' · шаг '+(pos.step??'—')+' · '+(pos.state||'—')+'.'+(!pos.request?' Идентификатор запроса не назван.':''))
  const r=d.report
  const head=ul(root,'dg-report','Отчёт разбора · отдельно от события')
  if(!r.present)item(head,'unknown','Отчёт','отсутствует: порядок проверок и причины не известны')
  else{
  if(r.integrity.length){const box=ul(root,'dg-integrity','Расхождения в отчёте');for(const s of r.integrity)item(box,'unknown','Формат',s)}
  const binding=ul(root,'dg-binding','Привязка отчёта')
  for(const s of r.binding.why)item(binding,'unknown','Не прикреплено',s)
  item(binding,'restored','Шаг отчёта','Отчёт описывает шаг '+r.step+' (сторона '+(r.side||'—')+')')
  item(binding,'restored','Переход',r.before+' → '+r.after)
  item(binding,'restored','Дерево','схема '+(r.position==='gap'?'участка отсутствует':'доступна'))
  item(binding,'restored','Сверка',r.verification.text)
  const alt=ul(root,'dg-alt','Почему эта строка, а не соседняя')
  alt.append(el('li','dg-note',r.choice))
  for(const a of r.alternatives)item(alt,'restored',a.row+' → '+a.target,a.text)
  item(head,'restored','Строки',r.matched.length?r.matched.join(' · '):'отчёт не называет выбранной строки')
  const checks=ul(root,'dg-checks','Проверки в порядке отчёта')
  for(const c of r.checks)item(checks,'restored','№'+c.n+' '+c.row+(c.outcome==='chosen'?' ✓':''),c.text)
  if(!r.checks.length)item(checks,'unknown','Проверки','отчёт не содержит проверенных строк')
  }
  const taken=ul(root,'dg-taken','Строки снимка')
  item(taken,d.taken.kind,'Снимок',d.taken.text)
  for(const row of d.taken.rows)item(taken,'fact','Пройдена',row)
  const req=ul(root,'dg-request','Заказ и эффект')
  if(!d.request.present)item(req,'unknown','Запрос',d.request.text)
  else{
    item(req,d.request.kind,'Запрос',d.request.text)
    for(const n of d.request.notes||[])item(req,'unknown','Журнал',n)
    for(const l of d.request.journal)item(req,'fact','Журнал №'+l.n+' · '+journalSteps[l.kind],l.outcomeName&&['done','resolved'].includes(l.kind)?l.outcomeName:'')
    for(const e of d.request.marks)item(req,'fact','Событие №'+e.n+' · '+eventName(e.code),'шаг '+(Number.isSafeInteger(e.step)?e.step:'—'))
    item(req,'unknown','Разрыв','Порядок журнала и событий двигателем не сравнивается. Отметка отправки не доказывает результат.')
  }
  root.append(el('p','dg-foot','Факты — записи снимка и журнала. Восстановленное — повторное вычисление по отчёту, не прочитанное из журнала. Неизвестное экран не доказывает и не предполагает.'))
}
return {diagnose,paintDiagnosis}
})()
