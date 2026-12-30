// Why a transition was taken, by the data of the received projection only. Pure model: no DOM, no clock, no network.
// diagnose(model,cursor) reads the same fields as screen.js: meta, versions[].start/tree, history.{step,state,events,taken,journal,receipts}
// and explanation (the contract of viewer.nv: step, side, before, after, tree_pinned, matched_rows, checks, verification). Raw event
// parameters never reach the model. Every item carries a kind: 'fact' (a record says so), 'restored' (recomputed by the report,
// not read from the journal) or 'unknown'. The report is never attached to the open event: its contract carries no run, trace or
// event identity, so the binding says so for each field separately and the report stays aside.
// paintDiagnosis(root,diagnosis) renders it once into an empty root through textContent only.
// The event range of a request is the version segment of the cursor: an id may repeat in another version.
// partial(event,index) is the clean mode for one record of a still incomplete history: it receives the record alone
// (never the model), reads only what viewer.nv projects for an event row (code, record.{at,step,state,request}) and keeps
// the record apart from the unknown cause, condition and result and from the binding of the whole prefix, which stays
// unverified. paintPartial(root,result) renders a compact screen of it once into an empty root through textContent only.
const diagnosisTools=(()=>{
const list=v=>Array.isArray(v)?v:[]
const obj=v=>v&&typeof v==='object'?v:{}
const text=(v,max=80)=>typeof v==='string'?v.trim().slice(0,max):''
const has=(o,k)=>Object.hasOwn(obj(o),k)
// Row identifiers only: a string with a separator is never echoed to the page.
const rowId=r=>typeof r==='string'&&r&&!/[\/\\\s]/.test(r)?r:''
const safeWord=/^[A-Za-z0-9_-]{1,64}$/
// Guard results are not in the report: they are reconstructed from the check outcome, one meaning per outcome, never a value.
const guardOf=o=>({chosen:['matched','true'],guard_true:['matched','true'],guard_false:['matched','false'],guard_error:['matched','error'],
  pattern_false:['mismatch','not_evaluated'],skipped:['not_evaluated','not_evaluated']})[o]||['unknown','unknown']
const patternNames={matched:'событие подошло',mismatch:'событие не подошло',not_evaluated:'не вычислялось',unknown:'не известно'}
const guardNames={none:'нет отдельного условия',true:'условие истинно',false:'условие ложно',error:'ошибка вычисления условия',not_evaluated:'условие не вычислялось',unknown:'условие не известно'}
const outcomes={chosen:'выбрана',guard_true:'не выбрана',guard_false:'не выбрана',guard_error:'не выбрана',pattern_false:'не выбрана',
  skipped:'не выбрана',no_row:'не выбрана'}
const verdicts={match:['Совпадает','Запись состояния совпадает с повторным вычислением на сверённой части шагов.'],
  mismatch:['Расхождение','Хотя бы одно состояние до шага отчёта расходится с записью. Восстановленные строки записью не опровергнуты и не подтверждены.'],
  not_recorded:['Не сверено','Записи состояния для сверки нет: это не успех и не ошибка.'],
  partial:['Сверено частично','Состояние сверено с записью только для части шагов; итог не переносится на остальные.']}
const scopes={after_state:'Сверялись только состояния после шагов.',none:'Не сверено ничего.'}
const journalSteps={intend:'намерение',admit:'допуск',timer:'допуск таймера',due:'срок ожидания',done:'отметка исполнителя',resolved:'разрешение журнала'}
const eventLabels={machine_started:'Старт',instance_pinned:'Закрепление',event_accepted:'Событие принято',request_ordered:'Запрос',
  request_sent:'Отправка',request_repeated:'Отправка повторно',cancel_ordered:'Отмена заказана',cancel_sent:'Отмена отправлена',
  snapshot_ordered:'Сохранение',engine_resumed:'Возобновление',machine_finished:'Финиш',request_closed:'Закрытие'}
const eventName=c=>has(eventLabels,c)?eventLabels[c]:(/^[a-z_]{1,40}$/.test(c)?c:'событие без названия')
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
  // Every start ends the preceding version, including a disputed start.
  const from=starts.filter(s=>cursor>=s).pop()
  const to=starts.find(s=>s>cursor)??events.length
  const owner=found.get(from)
  if(!owner)return {tree:null,from:from??0,to,position:'gap',last:false}
  return {tree:owner.tree??null,from,to,position:'version',last:to===events.length}
}
// Rows of a tree by the identifiers explain uses: `State#n`, `common#n`, `end:State#n`, `accept:State#n`; a bare name is its end.
// The tree carries only the shape of a guard: its operators and the words literal, other, else; never operands.
// Anything else in the string is dropped; a word counts only as a whole word (not inside another one).
const shapeNames={and:'И',or:'ИЛИ',not:'НЕ',literal:'литерал',other:'иное',else:'иначе'}
const guardShape=g=>typeof g==='string'?[...new Set(g.match(/==|!=|<=|>=|<|>|&&|\|\||!|\b(?:literal|other|else|and|or|not)\b/g)||[])].map(t=>shapeNames[t]||t).join(' '):''
function index(tree){
  const rows=new Map(),add=(id,from,to,event,r)=>{
    // A repeated identifier is remembered and never resolved to one of its rows.
    if(!id)return
    if(rows.has(id)){(rows.dup??=new Set()).add(id);return}
    rows.set(id,{id,from,unconditional:r?.guard==='',to:to==='@same'&&from?from:to,event:text(event,80),guard:r?guardShape(obj(r).guard):'',restart:!!r&&obj(r).restart===true})
  }
  for(const s of list(obj(tree).states)){
    const from=text(obj(s.node).name)
    for(const r of list(s.rows))add(from+'#'+obj(r).n,from,text(obj(r).to),obj(r).event,r)
    // A row on acceptance is taken on entering the state: where from is not named by the tree.
    for(const r of list(s.accept))add('accept:'+from+'#'+obj(r).n,'',text(obj(r).to),obj(r).event,r)
    add(from,from,'','')
  }
  for(const [i,r] of list(obj(tree).common).entries())add('common#'+obj(r).n,'',text(obj(r).to),obj(r).event,r)
  for(const r of list(obj(tree).ends))add('end:'+text(obj(r).state)+'#'+obj(r).n,text(obj(r).state),'',obj(r).event,r)
  return rows
}
// What a row identifier means in the indexed tree: the reason it cannot be read is named exactly, never "no scheme" for
// a row that is merely absent, unnamed or twice present. `guard` is the shape of the condition, `known` says the row was read.
function meaningOf(rows,id){
  const fail=(reason,shape,text)=>({known:false,reason,shape,text})
  if(!rows)return fail('no_tree','форма условия не известна: схемы участка нет.','Схема участка не загружена: исход, цель, условие и событие строки не известны.')
  if(!id)return fail('no_id','форма условия не известна: идентификатор строки не назван.','Идентификатор строки не назван: строку в схеме найти нельзя.')
  if(rows.dup?.has(id))return fail('duplicate','форма условия не известна: строка в схеме не однозначна.','В схеме участка несколько строк с этим идентификатором: какая имеется в виду, не известно.')
  const r=rows.get(id)
  if(!r)return fail('absent','форма условия не известна: строки нет в схеме участка.','Строка отсутствует в схеме участка: исход, цель, условие и событие строки не известны.')
  return {known:true,reason:'read',row:r,guard:r.guard,
    shape:r.guard?'форма условия: '+r.guard+' (без значений).':'операторы условия не названы.',
    text:(r.from?r.from+' → ':'')+(r.to||'цель не названа')+(r.event?' по событию «'+r.event+'»':'')+(r.restart?' · строка с перезапуском':'')}
}

// Taken rows are data of the snapshot, read as screen.js reads them: only for the last event, when it is the Save of the snapshot's own step.
// run_work_row checks a fork/operation in array order. A selected row rules out
// earlier guards only in that invocation. Event matching and accept use different rules.
function inferSelection(tree, ids, index) {
  if (!tree || !index || index.dup?.size || new Set(ids).size !== ids.length) return []
  if (ids.some(id => !index.has(id))) return []
  const byState = new Map()
  for (const id of ids) {
    const {from} = index.get(id)
    if (!from || id.startsWith('end:')) continue
    if (byState.has(from)) return []
    byState.set(from, id)
  }
  const inferred = new Map()
  for (const state of list(tree.states)) {
    const node = obj(state.node)
    if (!['fork','operation'].includes(node.kind)) continue
    const id = byState.get(node.name)
    if (!id) continue
    const rows = list(state.rows)
    const at = rows.findIndex(row => node.name + '#' + row.n === id)
    if (at < 0) continue
    const steps = []
    for (let i = 0; i <= at; i++) {
      const row = rows[i]
      const key = node.name + '#' + row.n
      const op = row.guard
      if (!Number.isSafeInteger(row.n) || !['==','!=','<','<=','>','>=','and','or','not','&&','||','!','literal','other','else'].includes(op)) break
      if (op === 'else' && i !== at) break
      const reason = op === 'else' ? 'Выбрана ветвь «иначе». Отдельного условия нет.' :
        'Условие «' + guardShape(op) + '» ' + (i === at ? 'истинно.' : 'ложно.')
      steps.push({kind:'restored', label:key, text:reason})
    }
    if (steps.length === at + 1) inferred.set(id, steps)
  }
  return ids.flatMap(id => inferred.get(id) || [])
}

function takenOf(h,events,cursor,tree){
  if(!h)return {kind:'unknown',status:'no_history',rows:[],text:'История не загружена: отмеченные снимком строки не известны.'}
  const last=events.at(-1),ev=last?obj(last.record):{}
  if(cursor!==events.length-1)return {kind:'unknown',status:'unconfirmed',rows:[],text:'Открыто не последнее событие: строки снимка к нему не относятся, отмеченные строки не известны.'}
  if(!Number.isSafeInteger(h.step)||h.step<=0||typeof h.state!=='string'||!h.state.trim()||
     !last||last.code!=='snapshot_ordered'||ev.step!==h.step||ev.state!==h.state)return {kind:'unknown',status:'unconfirmed',rows:[],text:'Последнее событие не является сохранением снимка своего шага: отмеченные снимком строки не подтверждены.'}
  const rows=list(h.taken).map(rowId).filter(Boolean)
  // What a taken row means in the tree of this version; without the tree only the identifier is a fact.
  const known=tree?index(tree):null
  const details=rows.map(id=>{
    const m=meaningOf(known,id)
    return {row:id,kind:m.known?'restored':'unknown',reason:m.reason,guard:m.guard??'',shape:m.shape,
      text:m.known?m.text+' · '+m.shape+' (прочитано из схемы участка).':m.text}
  })
  const reasoning=rows.length===list(h.taken).length?inferSelection(tree,rows,known):[]
  return {kind:'fact',status:'confirmed',rows,details,reasoning,text:rows.length?'Снимок шага '+h.step+(rows.length===1?' отмечает пройденной 1 строку: ':' отмечает пройденными '+rows.length+' строк: ')+rows.join(', ')+'.':'Снимок шага '+h.step+' не отмечает пройденной ни одной строки.'}
}

// The report: facts of the report, fields checked against each other where the contract allows, and the binding that is missing.
function reportOf(x,model,cursor){
  if(!x||typeof x!=='object'||!Number.isInteger(x.step))return {kind:'unknown',present:false,text:'Отчёт разбора отсутствует: порядок проверок и причина выбора строки не известны.'}
  const {tree,position}=segmentOf(model,cursor)
  // No tree of the segment: the rows index stays null so a row is never called "absent" merely for lack of the scheme.
  const rows=tree?index(tree):null
  const before=text(x.before),after=text(x.after)
  const checks=list(x.checks).filter(c=>c&&typeof c==='object')
  const items=checks.map((c,n)=>{
    const id=rowId(c.row)
    const outcome=/^[a-z_]{1,40}$/.test(c.outcome)?c.outcome:'',[pattern,reported]=guardOf(outcome),m=meaningOf(rows,id),r=m.known?m.row:null
    let guard=reported
    if(outcome==='chosen'){
      if(!r?.guard)guard=r?.unconditional?'none':'unknown'
      if(r?.guard==='иначе')guard='none'
    }
    return {n:n+1,row:id||'—',outcome,known:!!r,target:r?r.to:'',pattern,guard,shape:m.shape,restart:!!r&&r.restart,reason:m.reason,
      kind:'restored',text:(outcomes[outcome]||'исход не распознан')+': '+patternNames[pattern]+', '+guardNames[guard]+(r&&r.to?' → '+r.to:'')+(r?' · '+m.shape:'')}
  })
  const chosen=items.filter(i=>i.outcome==='chosen')
  const matched=list(x.matched_rows).map(rowId).filter(Boolean)
  const v=obj(x.verification)
  const integrity=[]
  if(matched.length!==chosen.length||matched.some((r,i)=>r!==chosen[i].row))
    integrity.push('matched_rows расходится с проверками: отчёт называет выбранными '+matched.length+' строк, в порядке проверки отмечено '+chosen.length+'.')
  if(v.proves_row!==false)integrity.push('verification.proves_row не равен false: отчёт противоречит формату. Сверка состояния не доказывает выбор строки.')
  if(!verdicts[v.status])integrity.push('Статус сверки не распознан экраном, итог сверки не известен.')
  for(const i of chosen)if(!i.known)integrity.push('Выбранная строка '+i.row+' '+(i.reason==='duplicate'?'не однозначна в схеме':i.reason==='no_id'?'не названа отчётом, в схеме её не найти':
    i.reason==='no_tree'?'не проверена: схемы '+(position==='gap'?'участка нет':'машины нет'):'отсутствует в схеме '+(position==='gap'?'этого участка.':'машины.')))
  // Each binding field on its own: only the tree has a pin in the contract, and only as a flag the viewer verified.
  const binding={run:'unknown',event:'unknown',step:'unverified',tree:x.tree_pinned===true?'pinned':'unknown',attached:false,why:[]}
  binding.why.push(binding.tree==='pinned'?'Дерево: байты совпали с отпечатком отчёта.':'Дерево: отпечаток в отчёте отсутствует, совпадение не проверено.')
  binding.why.push('Запуск: отчёт не несёт идентификатора трассы или артефакта, связь с открытым запуском не проверена.')
  binding.why.push('Событие: отчёт не называет события истории, даже если шаг совпадает, выбор строки события им не доказан.')
  binding.why.push('Шаг: отчёт описывает шаг '+x.step+'; какой это шаг открытого запуска, по данным проекции не проверяется.')
  // Why the chosen row and not a neighbour with the same destination.
  const alternatives=[]
  const checksByRow=new Map(items.map(item=>[item.row,item]))
  const repeated=checksByRow.size!==items.length
  const ambiguous=!!rows?.dup?.size
  const unbound=chosen.some(c=>!c.known||!rows?.get(c.row)?.from)
  const uncertain=repeated||ambiguous||unbound||integrity.length>0
  for(const c of uncertain?[]:chosen){
    const own=rows?.get(c.row)
    if(!own||!own.to)continue
    for(const [id,r] of rows){
      if(id===c.row||r.from!==own.from||r.to!==own.to)continue
      const hit=checksByRow.get(id)
      const verdict=hit?.outcome==='guard_false'?'false':hit?.outcome||'unknown'
      alternatives.push({row:id,target:r.to,checked:hit?hit.n:0,verdict,
        text:hit?hit.text+' (проверка №'+hit.n+')':'Сведений о проверке строки в отчёте нет.'})
    }
  }
  const skipped=alternatives.some(a=>a.verdict==='skipped'),unknown=alternatives.some(a=>a.verdict==='unknown'),both=alternatives.some(a=>a.verdict==='chosen')
  let choice
  if(!chosen.length)choice='Отчёт не отмечает выбранной ни одной строки: причина перехода не известна.'
  else if(repeated)choice='Строка проверялась повторно. Без привязки к отдельным решениям исходы нельзя объединить. См. порядок проверок ниже.'
  else if(ambiguous)choice='В схеме есть неоднозначные идентификаторы строк. Сравнение соседних правил недоступно.'
  else if(unbound)choice='Не удалось однозначно определить исходное состояние выбранной строки. Сравнение соседних правил недоступно.'
  else if(integrity.length)choice='Сначала проверьте расхождения в отчёте. Объяснение выбора недоступно.'
  else if(!alternatives.length)choice='Соседних строк с тем же исходом и целью в схеме участка не найдено. Это не объясняет выбор строки.'
  else if(both)choice='Несколько строк '+before+' → '+after+' отмечены отчётом как выбранные: какая из них пройдена, не известно.'
  else if(alternatives.some(a=>!['false','skipped','unknown'].includes(a.verdict)))
    choice='К одной цели ведут несколько строк. Исход каждой проверки указан отдельно в порядке отчёта.'
  else if(skipped||unknown)choice='В '+after+' из '+before+' ведёт несколько строк. Одна цель не выбирает между ними: '+
    (skipped?'другая строка пропущена без вычисления, её ложь не доказана; ':'')+(unknown?'про другие строки отчёт проверок не содержит; ':'')+
    'выбор объяснён только порядком проверок отчёта (восстановлено).'
  else choice='Соседние строки с той же целью ложны по отчёту. Порядок и исходы восстановлены повторным вычислением, не прочитаны из журнала.'
  // The decision path in plain words: the step and its move, then every check in the order of the report, then the choice.
  const path=[{kind:'restored',label:'Шаг',text:'Шаг '+x.step+(typeof x.side==='string'&&x.side?' · сторона '+x.side:'')+': '+before+' → '+after+'.'},
    {kind:'restored',label:'Проверки',text:items.length?'Отчёт перечисляет проверки строк в таком порядке: '+
      items.map(i=>'№'+i.n+' '+i.row+' — '+(outcomes[i.outcome]||'исход не распознан')).join('; ')+'.':'Отчёт не содержит проверок: какие строки рассматривались, не известно.'},
    {kind:'restored',label:'Выбор',text:chosen.length?(chosen.length===1?'Выбрана строка '+chosen[0].row+'.':'Отмечены выбранными строки '+chosen.map(i=>i.row).join(', ')+'.'):'Выбранной строки отчёт не называет.'},
    {kind:chosen.length&&!uncertain?'restored':'unknown',label:'Почему она',text:choice}]
  const notes=['Отчёт относится к шагу '+x.step+(typeof x.side==='string'&&x.side?' · сторона '+x.side:'')+'.']
  return {kind:'restored',present:true,separate:true,step:x.step,side:text(x.side,40),before,after,position,
    binding,integrity,verification:{status:text(v.status,40),scope:text(v.scope,40),recognized:!!verdicts[v.status],kind:'fact',
      text:verdicts[v.status]?verdicts[v.status][0]+'. '+verdicts[v.status][1]:'Статус сверки не распознан экраном, итог сверки не известен.'},
    checks:items,matched,alternatives,choice,path,notes}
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
  const d={kind:'diagnosis',position:events.length?{n:at+1,total:events.length,code:text(events[at].code,40),step:Number.isSafeInteger(record.step)?record.step:null,
      state:text(record.state,80),request:typeof record.request==='string'&&safeWord.test(record.request)?record.request:''}:null,
    report:reportOf(m.explanation,model,at),taken:takenOf(h,events,at,segmentOf(model,at).tree),request:requestOf(h,events,segmentOf(model,at),at)}
  return {...d,...explainOf(d)}
}
// Plain words first: what is known about the taken row, about the choice, about the effect; then every gap that keeps it from being proof.
function explainOf(d){
  const summary=[{kind:d.taken.kind,label:'Пройденная строка',text:d.taken.text},...list(d.taken.details).map(x=>({kind:x.kind,label:x.row,text:x.text}))]
  const r=d.report
  summary.push(r.present?{kind:'restored',label:'Решение',text:'По отчёту: шаг '+r.step+', '+r.before+' → '+r.after+'. '+r.choice}:
    {kind:'unknown',label:'Решение',text:r.text})
  summary.push({kind:d.request.kind,label:'Эффект',text:d.request.text})
  const gaps=[]
  if(d.taken.kind!=='fact')gaps.push(d.taken.text)
  for(const x of list(d.taken.details))if(x.kind==='unknown')gaps.push(x.row+': '+x.text)
  if(!r.present)gaps.push(r.text)
  else{
    if(r.binding.tree!=='pinned')gaps.push(r.binding.why[0])
    gaps.push(r.binding.why[3])
    gaps.push(...r.integrity)
    for(const a of r.alternatives)if(a.verdict==='skipped'||a.verdict==='unknown')gaps.push('Строка '+a.row+' → '+a.target+' в ту же цель: '+a.text)
    if(r.verification.status!=='match')gaps.push('Сверка с записью: '+r.verification.text)
    if(!r.checks.length)gaps.push('Отчёт не содержит проверок: порядок, в котором строки отвергались, не известен.')
  }
  if(d.request.present){
    if(d.request.kind!=='fact')gaps.push(d.request.text.split(' Независимой квитанции')[0])
    gaps.push(d.request.receipt)
    gaps.push(...d.request.notes)
  }else gaps.push(d.request.text,'Независимой квитанции нет: разрыв между заказом и эффектом сохранён.')
  gaps.push('Снимок отмечает пройденность строки, отчёт — порядок проверок, журнал — записи эффектов: связь этих трёх записей друг с другом данными проекции не доказана.')
  return {summary,gaps}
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
  else p('Открытое событие №'+pos.n+' из '+pos.total+' · '+labelOf(pos.code)+' · шаг '+(pos.step??'—')+' · '+(pos.state||'—')+'.'+(!pos.request?' Идентификатор запроса не назван.':''))
  const say=(cls,label,lines)=>{const box=ul(root,cls,label);for(const x of lines||[])item(box,x.kind,x.label,x.text);return box}
  if(d.taken.reasoning?.length){
    const sequence=ul(root,'dg-inferred','По порядку правил')
    for(const entry of d.taken.reasoning)item(sequence,entry.kind,entry.label,entry.text)
    p('Вывод из строк конечного снимка и схемы. Первая подходящая строка завершает выбор. Значения и журнал вычислений не записаны.')
  }
  say('dg-summary','Коротко',d.summary)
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
  const path=ul(root,'dg-path','Путь решения по отчёту')
  for(const x of r.path)item(path,x.kind,x.label,x.text)
  item(head,'restored','Строки',r.matched.length?r.matched.join(' · '):'отчёт не называет выбранной строки')
  const checks=ul(root,'dg-checks','Проверки в порядке отчёта')
  for(const c of r.checks)item(checks,'restored','№'+c.n+' '+c.row+(c.outcome==='chosen'?' ✓':''),c.text)
  const guards=ul(root,'dg-guards','Условия строк · восстановлено из исхода проверки')
  for(const c of r.checks)item(guards,'restored','№'+c.n+' '+c.row,patternNames[c.pattern]+'; '+guardNames[c.guard]+(c.restart?' · строка с перезапуском':'')+' · '+c.shape)
  if(!r.checks.length)item(checks,'unknown','Проверки','отчёт не содержит проверенных строк')
  }
  const taken=ul(root,'dg-taken','Строки снимка')
  item(taken,d.taken.kind,'Снимок',d.taken.text)
  for(const x of d.taken.details||[])item(taken,x.kind,x.row,x.text)
  const req=ul(root,'dg-request','Заказ и эффект')
  if(!d.request.present)item(req,'unknown','Запрос',d.request.text)
  else{
    item(req,d.request.kind,'Запрос',d.request.text)
    for(const n of d.request.notes||[])item(req,'unknown','Журнал',n)
    for(const l of d.request.journal)item(req,'fact','Журнал №'+l.n+' · '+journalSteps[l.kind],l.outcomeName&&['done','resolved'].includes(l.kind)?l.outcomeName:'')
    for(const e of d.request.marks)item(req,'fact','Событие №'+e.n+' · '+eventName(e.code),'шаг '+(Number.isSafeInteger(e.step)?e.step:'—'))
    item(req,'unknown','Разрыв','Порядок журнала и событий двигателем не сравнивается. Отметка отправки не доказывает результат.')
  }
  say('dg-gaps','Чего не хватает до доказательства',d.gaps.map((text,n)=>({kind:'unknown',label:'Разрыв №'+(n+1),text})))
  root.append(el('p','dg-foot','Факты — записи снимка и журнала. Восстановленное — повторное вычисление по отчёту, не прочитанное из журнала. Неизвестное экран не доказывает и не предполагает.'))
}
// A name is shown only as a plain short word of the projection; control characters, markup and anything else make it unfit.
const plainName=(v,max=80)=>{const t=text(v,max);return t&&!/[\u0000-\u001f\u007f<>]/.test(t)?t:''}
const labelOf=code=>has(eventLabels,code)?eventLabels[code]:code
// One record of the history, by the real projection of viewer.nv: an event row is {code, record:{state, step, at, request}}.
// Nothing else of the record is read: params, payload and any other field stay out, so a raw value never reaches the result.
// A field is 'read', 'absent' (not named by the record) or 'damaged' (present in an unfit kind: never echoed).
function partial(event,index){
  const absent={code:'absent',time:'absent',step:'absent',state:'absent',request:'absent'}
  const fail=(reason,text)=>({kind:'partial',valid:false,reason,record:null,status:absent,fields:[],caveat:'',text})
  if(!Number.isSafeInteger(index)||index<0||index>=Number.MAX_SAFE_INTEGER)return fail('no_index','Номер записи не назван: запись для отдельного просмотра не выбрана.')
  if(!event||typeof event!=='object'||Array.isArray(event))return fail('no_event','Запись №'+(index+1)+' не получена: сведений о ней нет.')
  const r=obj(event.record)
  let code='',status={...absent}
  if(event.code!==null&&event.code!==undefined&&event.code!==''){
    if(typeof event.code==='string'&&/^[a-z_]{1,40}$/.test(event.code)){code=event.code;status.code='read'}else status.code='damaged'
  }
  let time=null
  if(Number.isSafeInteger(r.at)&&Math.abs(r.at)<=8.64e15){time=r.at;status.time='read'}else if(r.at!==null&&r.at!==undefined&&r.at!=='')status.time='damaged'
  let step=null
  if(Number.isSafeInteger(r.step)){step=r.step;status.step='read'}else if(r.step!==null&&r.step!==undefined&&r.step!=='')status.step='damaged'
  const state=plainName(r.state,80)
  status.state=r.state===null||r.state===undefined||r.state===''?'absent':state?'read':'damaged'
  // A damaged identifier is not an absent one: the record names something that this screen refuses to show.
  let request=''
  if(typeof r.request==='string'&&safeWord.test(r.request)){request=r.request;status.request='read'}
  else status.request=r.request===null||r.request===undefined||r.request===''?'absent':'damaged'
  // One line per projected field: what it says, or that it is not named, or that it is present but unfit to show.
  const field=(label,status,read)=>({label,status,text:status==='read'?read:label+(status==='damaged'?' · неверный формат':' · нет данных')})
  const fields=[
    field('время',status.time,'время: '+new Date(time).toISOString()+' ('+time+' мс)'),
    field('шаг',status.step,'шаг: '+step),
    field('состояние',status.state,'состояние: «'+state+'»'),
    field('запрос',status.request,'запрос: '+request)]
  const record={n:index+1,code,label:code?labelOf(code):'',time,step,state,request}
  // The record is kept apart from what it does not carry and this mode does not read, and from the unchecked whole.
  const caveat='История проверена не полностью. По одной записи нельзя установить причину, условия перехода и результат действия.'
  return {kind:'partial',valid:true,reason:'read',record,status,fields,caveat,text:'Запись №'+record.n+' · '+(code?labelOf(code):'код не назван')+' · '+fields.map(f=>f.text).join(' · ')+'.'}
}
// A compact screen of one record: the number and the code are shown by the page itself, so only the time, the step, the
// state, the request and one caveat are painted, as plain paragraphs through textContent only.
function paintPartial(root,result){
  if(!root||typeof root.replaceChildren!=='function')return
  const el=(tag,cls,value)=>{
    const item=document.createElement(tag)
    item.className=cls
    item.textContent=value
    return item
  }
  const r=obj(result)
  if(r.kind!=='partial'||r.valid!==true||typeof r.text!=='string'){
    root.replaceChildren(el('p','dg-foot',r.kind==='partial'&&typeof r.text==='string'?r.text:'Результат отдельного просмотра не распознан.'))
    return
  }
  root.replaceChildren()
  for(const x of list(r.fields)){
    if(!x||typeof x!=='object')continue
    const status=['read','damaged'].includes(x.status)?x.status:'absent'
    const line=el('p','dg-part dg-partial',typeof x.text==='string'?x.text:'')
    line.dataset.kind=status==='read'?'fact':'unknown'
    root.append(line)
  }
  root.append(el('p','dg-foot dg-partial-caveat',typeof r.caveat==='string'?r.caveat:''))
}
return {diagnose,paintDiagnosis,partial,paintPartial}
})()
