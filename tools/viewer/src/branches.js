// Inputs are independent offline inspector traces from one machine file.
function mountBranches(box,examples,showNode,findRule){
  // A prepared lattice of own answers opens the free walk instead of fixed variants.
  if(!Array.isArray(examples))return mountAnswers(box,examples,showNode,findRule,add,{compare:compareBranches,differing})
  const kinds={send:'отправить запрос',cancel:'отменить',save:'сохранить',journal:'записать в журнал',finish:'завершить',signal:'подать сигнал',refusal:'отказ'}
  const names={from:'исходное состояние',to:'новое состояние',transition:'обновление состояния',rows:'правила',orders:'план действий'}
  const plan=step=>step.orders.map(k=>kinds[k]||k).join(' → ')
  const pair=examples.length>1
  let a=0,b=pair?1:0,pos=0,comparison
  const button=(parent,text,cls,action)=>{
    const el=add(parent,'button',text,cls)
    el.type='button'
    el.onclick=action
    return el
  }
  add(box,'h3',pair?'Вариант A':'Вариант')
  const group=add(box,'div','','sim-buttons')
  const buttons=examples.map((example,index)=>button(group,example.title,'',()=>{
    summary.open=true
    a=index
    reset()
    buttons[index].focus({preventScroll:true})
  }))
  const panel=add(box,'section','','branch-panel')
  panel.hidden=!pair
  const controls=add(panel,'div','','branch-controls')
  const label=add(controls,'label','Вариант B ')
  const select=add(label,'select','','branch-b')
  examples.forEach(({title},i)=>{add(select,'option',title).value=String(i)})
  select.onchange=()=>{b=select.selectedIndex;reset()}
  button(controls,'Поменять A и B','branch-swap',()=>{
    const previous=a
    a=b
    b=previous
    reset(true)
  })
  const result=add(panel,'p','','branch-result')
  result.setAttribute('role','status')
  add(panel,'p','Сравниваем только видимые шаги. Скрытые данные могут отличаться. Причина расхождения здесь не проверяется.','branch-note')
  const bar=add(panel,'div','','branch-controls')
  const prev=button(bar,'← Назад','branch-prev',()=>move(pos-1))
  const position=add(bar,'strong','','branch-position')
  position.setAttribute('aria-live','polite')
  const next=button(bar,'Далее →','branch-next',()=>move(pos+1))
  const first=button(bar,'К расхождению','branch-first',()=>move(comparison.index))
  const alternatives=add(panel,'div','','branch-options')
  // An option shares all visible steps through the cursor and diverges immediately after it.
  // Never reuse state between cases. Each side is still its own CLI calculation.
  function continuations(){
    alternatives.replaceChildren()
    const left=examples[a]
    if(!left.steps[pos])return
    examples.forEach((candidate,i)=>{
      if(i===a||!candidate.steps[pos+1])return
      if(compareBranches(left,candidate).index!==pos+1)return
      if(!alternatives.childElementCount)
        add(alternatives,'p','Другие продолжения после шага '+(pos+1)+' с тем же видимым началом A')
      const option=button(alternatives,candidate.title,'branch-option',()=>{
        b=i
        pos++
        reset(true)
        position.focus()
      })
      option.setAttribute('aria-label','Показать продолжение в B · '+candidate.title)
    })
  }
  position.tabIndex=-1
  const grid=add(panel,'div','','branch-grid')
  const cards=['a','b'].map(side=>{
    const card=add(grid,'section','','branch-side')
    card.dataset.side=side
    return card
  })
  const summary=add(box,'details','','branch-history')
  summary.open=!pair
  add(summary,'summary','Все шаги варианта A')
  const answer=add(summary,'div','','sim-answer')
  function move(index){
    const size=Math.max(examples[a].steps.length,examples[b].steps.length)
    pos=Math.max(0,Math.min(index,size-1))
    position.dataset.index=String(pos)
    position.textContent='Шаг '+(pos+1)+' из '+size
    prev.disabled=pos===0
    next.disabled=pos===size-1
    continuations()
    const steps=[examples[a].steps[pos],examples[b].steps[pos]]
    const changed=steps.every(Boolean)?differing(...steps):[]
    cards.forEach((card,i)=>{
      card.replaceChildren()
      const side=i?'B':'A'
      add(card,'h4',side+' · '+examples[i?b:a].title)
      const step=steps[i]
      if(!step){
        add(card,'p','Для этого варианта шаг не задан.')
        return
      }
      const fields={from:step.from,to:step.to,transition:step.transition==='go'?'да':'нет',
        rows:step.rows.join(' → ')||'нет',orders:plan(step)||'нет'}
      for(const [key,value] of Object.entries(fields)){
        const line=add(card,'div','','branch-field')
        if(changed.includes(key)){
          line.classList.add('branch-changed')
          add(line,'strong','Различие · ')
        }
        add(line,'span',names[key]+' · '+value)
      }
      for(const row of new Set(step.rows)){
        const reveal=findRule(row)
        if(reveal)button(card,'Правило '+row,'branch-rule',reveal)
      }
      button(card,'На схеме · '+step.to,'branch-show',()=>showNode(step.to,true))
        .setAttribute('aria-label',side+' · На схеме · '+step.to)
    })
  }
  function reset(keep=false){
    buttons.forEach((el,i)=>el.setAttribute('aria-pressed',String(i===a)))
    select.selectedIndex=b
    const left=examples[a],right=examples[b]
    comparison=compareBranches(left,right)
    const {index,kind,fields}=comparison
    result.dataset.kind=kind
    result.dataset.index=String(index)
    result.textContent=kind==='equal'?'Видимые шаги совпадают · '+index:
      kind==='prefix'?'Общих шагов · '+index+'. Только '+(left.steps.length>index?'A':'B')+' содержит шаг '+(index+1)+'.':
      'Первое различие на шаге '+(index+1)+' · '+fields.map(k=>names[k]).join(', ')
    first.disabled=kind==='equal'
    first.textContent=kind==='prefix'?'К продолжению':'К расхождению'
    move(keep?pos:0)
    answer.replaceChildren()
    const last=left.steps.at(-1)
    add(answer,'strong',left.expected!==undefined?'Результат · '+left.expected:'Состояние · '+last.to)
    for(const step of left.steps){
      const line=add(answer,'div','','sim-step')
      add(line,'span',step.from===step.to?'Состояние · '+step.to:step.from+' → '+step.to)
      if(step.rows.length)add(line,'code',step.rows.join(' · '))
      if(step.orders.length)add(line,'span','План · '+plan(step))
    }
    const held=document.activeElement
    showNode(keep?(left.steps[pos]||last).to:last.to,false)
    if(held!==document.body)held?.focus({preventScroll:true})
  }
  reset()
}
