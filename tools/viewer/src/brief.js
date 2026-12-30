// Plain-language summary of one received model. Pure: no DOM, no clock, no live flag.
// Only what the model proves is stated; everything else is named as unknown.
const describeRun=(()=>{
const list=v=>Array.isArray(v)?v:[]
const obj=v=>v&&typeof v==='object'?v:{}
const text=(v,max=80)=>typeof v==='string'?v.trim().slice(0,max):''
const count=(items,code)=>items.filter(e=>obj(e).code===code).length
const rowId=r=>typeof r==='string'&&r&&!/[\/\\\s]/.test(r)?r:''
function plural(n,[one,few,many]){
  const m=n%10,h=n%100
  return m===1&&h!==11?one:m>=2&&m<=4&&(h<12||h>14)?few:many
}
const labels={machine_started:'старт',instance_pinned:'закрепление экземпляра',event_accepted:'приём события',request_ordered:'заказ запроса',
  request_sent:'отправка запроса',snapshot_ordered:'сохранение снимка',engine_resumed:'возобновление',machine_finished:'финиш',
  request_closed:'закрытие запроса'}
const kinds={intend:'намерение',admit:'допуск',timer:'фиксация таймера',due:'наступление срока',done:'отметка выполнения',resolved:'разрешение'}
const verdicts={
  match:['Совпадает','Состояние после шага совпадает с записью на сверённой части.'],
  mismatch:['Расхождение','Хотя бы одно состояние до указанного шага включительно расходится с записью.'],
  not_recorded:['Не сверено','Записи состояния для сверки нет: это не успех и не ошибка.'],
  partial:['Сверено частично','Состояние сверено с записью только для части шагов, для остальных записи нет.']}
const quotes=s=>'«'+s+'»'

function describeRun(model,finishCount){
  if(!model||typeof model!=='object')return {title:'Нет подтверждённых данных',
    description:'Модель не получена или привязка экземпляра не подтверждена. О запуске ничего не известно.'}
  const meta=obj(model.meta)
  const name=text(meta.machine)||'Машина без имени'
  const initial=text(meta.initial)
  const machine=text(meta.alula_version)?name+' (АЛУЛА '+text(meta.alula_version,20)+')':name
  const candidate=model.history
  // Loaded history always carries an events array; anything else counts as not loaded.
  const h=candidate&&typeof candidate==='object'&&Array.isArray(candidate.events)?candidate:null
  const out=[]
  const unknown='Показаны только полученные данные: есть ли более новые события, этот экран не знает.'

  if(!h){
    out.push('Схема машины загружена'+(initial?', начальное состояние '+quotes(initial):'')+'. История событий не загружена: текущий шаг и состояние не известны.')
    out.push(unknown)
    out.push(briefExplanation(model.explanation))
    return {title:name+' · история не загружена',description:out.filter(Boolean).join(' ')}
  }
  const events=list(h.events)
  const last=events.at(-1)?obj(events.at(-1).record):{}
  const step=Number.isInteger(last.step)?last.step:Number.isInteger(h.step)?h.step:null
  const state=text(last.state)||text(h.state)
  const saved=events.length>0&&obj(events.at(-1)).code==='snapshot_ordered'&&Number.isInteger(last.step)&&last.step===h.step&&last.state===h.state

  if(events.length===0)out.push('История загружена, событий в ней нет.'+(state?' Снимок относит экземпляр к состоянию '+quotes(state)+'.':''))
  else{
    const code=obj(events.at(-1)).code
    const label=labels[code]||(/^[a-z_]{1,40}$/.test(code)?'неизвестное событие':'событие без названия')
    out.push('В полученной истории '+events.length+' '+plural(events.length,['событие','события','событий'])+'. Последнее записанное событие — '+label+
      (step!==null?' на шаге '+step:'')+(state?' в состоянии '+quotes(state):'')+'.')
    const finished=finishCount??count(events,'machine_finished')
    if(finished===0)out.push('Событие финиша в полученной истории отсутствует. Это не означает, что запуск идёт сейчас.')
    else if(code==='machine_finished')out.push('Финиш — последнее полученное событие. О событиях после него экран не знает.')
    else out.push('Событие финиша записано ('+finished+'), но после него есть другие события; текущим считается последнее.')
  }
  out.push(unknown)

  const taken=saved?list(h.taken).map(rowId).filter(Boolean):[]
  if(saved)out.push(taken.length?('Снимок перечисляет строки, отмеченные как пройденные ('+taken.length+'): '+taken.join(' · ')+'.'):
    'Снимок не отмечает пройденной ни одну строку.')
  else out.push('Какие строки отмечены как пройденные, не подтверждено: последнее событие шага не является сохранением снимка.')

  const journal=list(h.journal)
  if(journal.length===0)out.push('Журнал эффектов пуст.')
  else{
    const byKind={},byOutcome={}
    for(const entry of journal.map(obj)){
      if(kinds[entry.kind])byKind[entry.kind]=(byKind[entry.kind]||0)+1
      if((entry.kind==='done'||entry.kind==='resolved')&&entry.outcome)byOutcome[entry.outcome]=(byOutcome[entry.outcome]||0)+1
    }
    const parts=Object.keys(kinds).filter(k=>byKind[k]).map(k=>kinds[k]+' — '+byKind[k])
    const outcomes=Object.keys(byOutcome).filter(o=>/^[a-z0-9_]{1,20}$/.test(o)).map(o=>'с исходом '+o+' — '+byOutcome[o])
    out.push('Журнал эффектов за весь запуск: '+journal.length+' '+plural(journal.length,['запись','записи','записей'])+' ('+parts.join(', ')+
      (outcomes.length?'; '+outcomes.join(', '):'')+'). Запись журнала подтверждает допуск или отметку, но не доказывает сам эффект.')
  }
  out.push(briefExplanation(model.explanation))
  return {title:name+(step!==null?' · шаг '+step:'')+(state?' · '+state:''),description:out.filter(Boolean).join(' ')}
}

function briefExplanation(x){
  const ok=!!x&&typeof x==='object'&&Number.isInteger(x.step)
  if(!ok)return 'Отчёт разбора шага на экране отсутствует: сверка состояния с записью не показана.'
  const v=verdicts[obj(x.verification).status]
  const side=text(x.side,40)
  const rows=list(x.matched_rows).map(rowId).filter(Boolean)
  const chosen=list(x.checks).filter(c=>obj(c).outcome==='chosen').length
  const parts=['Отчёт разбора описывает шаг '+x.step+(side?', сторона '+quotes(side):'')+
    (text(x.before)&&text(x.after)?', переход '+quotes(text(x.before))+' → '+quotes(text(x.after)):'')+'.']
  if(v)parts.push('Сверка состояния с записью: '+v[0]+'. '+v[1])
  else parts.push('Статус сверки не распознан экраном, итог сверки не известен.')
  if(rows.length)parts.push('Отчёт называет строк'+(rows.length===1?'у':'и')+' '+rows.join(' · ')+
    (chosen?'; в порядке проверки отмечена выбранной '+chosen+' '+plural(chosen,['строка','строки','строк'])+'.':'.'))
  parts.push('Выбор строки этим не доказан: тот же результат мог получиться другим путём. Отчёт не привязан к событию истории, даже если номер шага совпадает.')
  parts.push(x.tree_pinned===true?'Отпечаток дерева совпал с отпечатком отчёта.':
    'Отпечаток дерева в отчёте отсутствует: точное совпадение дерева не проверено.')
  return parts.join(' ')
}

return describeRun
})()
export {describeRun}
