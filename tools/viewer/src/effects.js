// What happened outside the machine, by the lines of inst.journal only (the protocol of src/durable/admit.nv) and the
// engine events that carry the same request id (src/standard_executor/link.nv passes the request id as the journal id).
// Every line is replayed in the order the protocol allows; the first line that breaks it makes the whole id unproven.
// An admission, a lost reply or the finish of the machine never become a performed effect. Pure: no clock, no network.
// A `resolved` line is a record of the executor like any other: it proves that the journal says so, never a receipt
// nor a performed effect. Optional fields the model may carry: status (the HTTP status or the exit code of http1/exit1),
// at (the moment of `due`/`timer`). Without them the panel names what is not passed.
// effectEvidence(history) is the model; paintEffects(root,history) renders it once into an empty root through textContent only.
const {effectEvidence,paintEffects}=(()=>{
const list=v=>Array.isArray(v)?v:[]
const obj=v=>v&&typeof v==='object'?v:{}
const safeWord=/^[A-Za-z0-9_-]{1,64}$/
const outcomes=['lost','applied','refused','http1','exit1']
const settled=['applied','refused','http1','exit1']
const stepNames={intend:'намерение',admit:'допуск',timer:'допуск таймера',due:'срок ожидания',done:'отметка исполнителя',resolved:'разрешение журнала'}
const outcomeNames={lost:'ответ потерян',applied:'подтверждение',refused:'отказ',http1:'ответ HTTP',exit1:'выход процесса'}
const eventNames={request_ordered:'Запрос заказан',request_sent:'Запрос отправлен',request_repeated:'Запрос отправлен повторно',
  request_closed:'Запрос закрыт',cancel_ordered:'Отмена заказана',cancel_sent:'Отмена отправлена'}
const eventName=c=>eventNames[c]||(/^[a-z_]{1,40}$/.test(c)?c:'событие без названия')
const order=['none','unknown','recorded','resolved','refused','conflict']
const groups={none:'только намерение',unknown:'результат неизвестен',recorded:'результат записан исполнителем',
  resolved:'неизвестный исход разрешён записью журнала',refused:'отказ',conflict:'противоречивых записей'}
// [sign, label, group, what the lines prove]. The sign tells the states apart without color.
const states={
  intended:['○','Намерение','none','Записано намерение отправки, допуска нет: по журналу отправка не разрешалась. О том, что будет дальше, журнал не говорит.'],
  admitted:['?','Допуск · результат неизвестен','unknown','Записан допуск на отправку. Сама отправка и её результат не доказаны: отметки о результате нет.'],
  waiting:['?','Ожидание срока · результат неизвестен','unknown','Записан срок ожидания. Наступление срока и результат не доказаны.'],
  lost:['?','Результат неизвестен','unknown','Исполнитель записал потерю ответа. Это не отказ и не успех: дошла ли отправка, журнал не говорит.'],
  applied:['■','Подтверждение получателя · запись исполнителя','recorded','Исполнитель записал, что получатель подтвердил выполнение. Это запись исполнителя, а не квитанция получателя.'],
  refused:['×','Отказ получателя · запись исполнителя','refused','Исполнитель записал отказ получателя. Исполнения по этой записи нет.'],
  http:['■','Внешний результат · запись исполнителя','recorded','Исполнитель записал ответ HTTP.'],
  exit:['■','Внешний результат · запись исполнителя','recorded','Исполнитель записал выход процесса.'],
  'r-applied':['■','Разрешение: подтверждение · запись журнала','resolved','В журнал записано разрешение неизвестного исхода: подтверждение. Это только запись исполнителя: чем она установлена, модель не передаёт, выполнение не доказано.'],
  'r-refused':['×','Разрешение: отказ · запись журнала','refused','В журнал записано разрешение неизвестного исхода: отказ. Это запись исполнителя: чем она установлена, модель не передаёт, выполнения по этой записи нет.'],
  'r-http':['■','Разрешение: ответ HTTP · запись журнала','resolved','В журнал записано разрешение неизвестного исхода: ответ HTTP. Это только запись исполнителя, выполнение не доказано.'],
  'r-exit':['■','Разрешение: выход процесса · запись журнала','resolved','В журнал записано разрешение неизвестного исхода: выход процесса. Это только запись исполнителя, выполнение не доказано.'],
  'r-due':['■','Разрешение срока · запись журнала','resolved','Для ожидания записано разрешение: подтверждение. Это только запись исполнителя: наступление срока и тем более выполнение не доказаны, это не ответ получателя.'],
  conflict:['!','Журнал противоречив','conflict','']}
function moment(at){
  const d=new Date(at)
  return Number.isNaN(d.getTime())?'':d.toISOString().slice(0,23).replace('T',' ')+' UTC'
}
// Why the line may not stand now, or '' when it may: the conditions of apply_line of the protocol.
function fault(l,s){
  switch(l.kind){
    case 'intend':return s.intended?'намерение записано повторно':''
    case 'admit':return !s.intended?'допуску не предшествует намерение':s.admitted?'допуск записан повторно':''
    case 'timer':return !s.intended?'допуску таймера не предшествует намерение':s.admitted?'допуск записан повторно':''
    case 'due':return !s.admitted?'срок записан без допуска':s.armed?'срок записан повторно':s.kind?'срок записан после результата':''
    case 'done':return !s.admitted?'результат записан без допуска':s.kind?'после результата записан ещё один результат':
      outcomes.includes(l.outcome)?'':'исход отметки не распознан'
    case 'resolved':return !s.admitted?'разрешение записано без допуска':s.kind!==''&&s.kind!=='lost'?'разрешение записано после известного результата':
      settled.includes(l.outcome)?'':'исход разрешения не распознан'
    default:return 'строка не относится к протоколу журнала'
  }
}
const stepName=l=>l.kind==='done'||l.kind==='resolved'?stepNames[l.kind]+': '+(outcomeNames[l.outcome]||'исход не распознан'):
  stepNames[l.kind]||'неизвестная строка'
const short=k=>k==='http1'?'http':k==='exit1'?'exit':k

function reduce(entry){
  const s={intended:false,admitted:false,armed:false,kind:''}
  let broken=null
  for(const step of entry.steps){
    if(!entry.id){step.mark='bad';continue}
    if(broken){step.mark='untested';continue}
    const why=fault(step.l,s)
    if(why){step.mark='bad';broken={step,why};continue}
    step.mark='ok'
    switch(step.l.kind){
      case 'intend':s.intended=true;break
      case 'admit':s.admitted=true;break
      case 'timer':s.admitted=true;s.armed=true;break
      case 'due':s.armed=true;break
      case 'done':s.kind=step.l.outcome;break
      case 'resolved':s.kind=step.l.outcome;entry.resolved=true
    }
  }
  if(!entry.id){
    entry.text='Строк журнала без распознанного идентификатора: '+entry.steps.length+'. Что они описывают, не показывается.'
    return
  }
  const last=entry.steps.at(-1).l,parts=[]
  if(broken){
    entry.state='conflict';entry.group='conflict';entry.resolved=false
    parts.push('Запись №'+broken.step.l.n+' («'+stepName(broken.step.l)+'») '+broken.why+'. По протоколу журнала исполнитель не читает его до проверки человеком; шаги этого идентификатора не доказаны.')
  }else{
    const k=s.kind,timer=entry.steps.some(x=>x.l.kind==='timer')
    entry.state=!s.admitted?'intended':!k?(s.armed?'waiting':'admitted'):k==='lost'?'lost':entry.resolved?(timer&&k==='applied'?'r-due':'r-'+short(k)):short(k)
    parts.push(states[entry.state][3])
    if(k==='http1'||k==='exit1'){
      const word=k==='http1'?'состояния':'выхода'
      parts.push(last.status!==null?'Код '+word+' '+last.status+'.':'Код '+word+' в модель не передан.')
    }
    if(entry.state==='waiting'){
      const arm=entry.steps.find(x=>x.l.kind==='due'||x.l.kind==='timer').l
      if(arm.at!==null)parts.push('Срок: '+moment(arm.at)+'.')
    }
  }
  entry.group=states[entry.state][2]
  entry.label=states[entry.state][0]+' '+states[entry.state][1]
  entry.text=parts.join(' ')
  entry.chain=entry.steps.map(x=>x.mark==='ok'?stepName(x.l):(x.mark==='bad'?'✗ ':'· ')+stepName(x.l)+(x.mark==='untested'?' (не проверено)':'')).join(' → ')
  entry.source='Источник: записи журнала №'+entry.lines.join(', №')
}
// Engine events are bound to a journal id by exact equality of the request id alone; their order against the journal is not compared.
function bind(entry,events){
  if(!entry.id)return
  if(!events){entry.bound='События двигателя не переданы.';return}
  const found=events.get(entry.id)||[]
  if(!found.length){entry.bound='События двигателя по этому идентификатору не найдены.';return}
  entry.bound='События двигателя по этому идентификатору: '+found.map(f=>eventName(f.code)+' (шаг '+(Number.isInteger(f.step)?f.step:'—')+')').join(' → ')+'.'+
    (found.some(f=>f.code==='request_sent'||f.code==='request_repeated')?' Отметка отправки двигателем не доказывает результат.':'')
}

// history.receipts of an outside fixture: [{id,attempt,status}]. `matched` says the fields of a separate receipt equal the
// outbox. That is a comparison of fields only: neither authenticity nor performance is proven, and it never changes
// what the journal lines prove.
const receipts={matched:'поля отдельной квитанции совпадают с outbox; это только сверка полей, подлинность и выполнение не доказаны',
  missing:'отдельная квитанция не найдена',conflict:'поля отдельной квитанции расходятся с outbox'}
function outer(entry,items){
  if(!entry.id)return
  if(!items){entry.outer='';return}
  const own=items.filter(r=>obj(r).id===entry.id)
  if(!own.length){entry.outer='';return}
  entry.outer='Отдельная квитанция (внешняя фикстура): '+own.map(r=>{
    const attempt=Number.isInteger(r.attempt)?'попытка '+r.attempt:'попытка не указана'
    return attempt+' — '+(Object.hasOwn(receipts,r.status)?receipts[r.status]:'статус не распознан')
  }).join('; ')+'.'
}

function effectEvidence(history){
  const h=obj(history),loaded=Array.isArray(h.journal)
  const events=Array.isArray(h.events)?new Map():null
  for(const raw of list(h.events)){
    const e=obj(raw),{request,step}=obj(e.record)
    if(!request)continue
    if(!events.has(request))events.set(request,[])
    events.get(request).push({code:e.code,step})
  }
  const checks=Array.isArray(h.receipts)?h.receipts.map(obj).filter(r=>typeof r.id==='string'&&safeWord.test(r.id)):null
  // One entry per id in order of first appearance; lines without a recognized id share one entry.
  const entries=[],byId=new Map()
  const lines=list(h.journal).map(obj)
  lines.forEach((raw,n)=>{
    const id=typeof raw.id==='string'&&safeWord.test(raw.id)?raw.id:''
    let entry=byId.get(id)
    if(!entry){
      entry={id,state:'conflict',group:'conflict',resolved:false,steps:[],lines:[],label:'',text:'',chain:'',source:'',bound:'',outer:''}
      byId.set(id,entry);entries.push(entry)
    }
    entry.steps.push({l:{kind:raw.kind,outcome:typeof raw.outcome==='string'?raw.outcome:'',
      status:Number.isInteger(raw.status)?raw.status:null,at:Number.isSafeInteger(raw.at)&&raw.at>=0?raw.at:null,n:n+1},mark:'ok'})
    entry.lines.push(n+1)
  })
  for(const entry of entries){reduce(entry);bind(entry,events);outer(entry,checks)}
  const loose=checks?checks.filter(r=>!byId.has(r.id)).length:0
  const looseNote=loose?' Отдельных квитанций без записи в журнале — '+loose+'. Подлинность и выполнение не доказаны.':''
  const known=entries.filter(e=>e.id),counts={}
  for(const e of known)counts[e.group]=(counts[e.group]||0)+1
  let summary
  if(!loaded)summary='История не загружена: об эффектах ничего не известно.'
  else if(!entries.length)summary='Журнал эффектов пуст: ни одного допуска не записано. Это не ноль эффектов: модель не сообщает, существует ли файл журнала и все ли его строки прочитаны.'
  else if(!known.length)summary='Записей в журнале: '+lines.length+'. Ни одна не отнесена к распознанному идентификатору.'
  else{
    const parts=order.filter(g=>counts[g]).map(g=>groups[g]+' — '+counts[g])
    const unnamed=byId.has('')?byId.get('').steps.length:0
    summary='Записей в журнале: '+lines.length+'. Идентификаторов: '+known.length+(parts.length?' ('+parts.join(', ')+')':'')+'.'+
      (unnamed?' Без распознанного идентификатора — '+unnamed+'.':'')
  }
  summary+=looseNote
  return {loaded,entries,summary,notes:['Допуск, потеря ответа, разрешение журнала и финиш машины не доказывают исполнение. Отсутствие записи — не отсутствие эффекта.']}
}

function paintEffects(root,history){
  if(!root||typeof root.replaceChildren!=='function')return
  const m=effectEvidence(history)
  const el=(tag,cls,value)=>{
    const item=document.createElement(tag)
    item.className=cls
    item.textContent=value
    return item
  }
  // One column at any width; the list is one keyboard stop with an accessible name. Source strings reach it as text only.
  const list=document.createElement('ul')
  list.className='fx-list'
  list.setAttribute('role','region')
  list.setAttribute('aria-label','Что произошло снаружи')
  list.setAttribute('tabindex','0')
  if(!m.entries.length)list.append(el('li','item fx-item','Записей для показа нет.'))
  for(const entry of m.entries){
    const item=document.createElement('li')
    item.className='item fx-item'
    item.setAttribute('data-state',entry.state)
    item.setAttribute('data-group',entry.group)
    const line=document.createElement('div')
    line.className='fx-line'
    line.append(el('code','fx-id',entry.id||'идентификатор не распознан'),el('strong','fx-state',entry.label||'! Журнал противоречив'))
    item.append(line,el('div','fx-why',entry.text))
    if(entry.id){
      item.append(el('div','fx-chain','Путь: '+entry.chain),el('small','fx-src',entry.source),el('small','fx-events',entry.bound))
      if(entry.outer)item.append(el('small','fx-outer',entry.outer))
    }
    list.append(item)
  }
  root.replaceChildren(el('small','fx-head','ЧТО ПРОИЗОШЛО СНАРУЖИ · ТОЛЬКО ДОКАЗАННЫЕ СВЯЗИ ПО ИДЕНТИФИКАТОРУ'),el('p','fx-summary',m.summary),
    list,el('p','fx-foot',m.notes.join(' ')))
}
return {effectEvidence,paintEffects}
})()
export {effectEvidence,paintEffects}
