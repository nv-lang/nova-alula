// A free walk over answers that alula inspect computed in advance.
// Nothing is executed here: the page only follows the prepared steps.
export const ANSWERS_FORMAT='alula-answers-v1'
const LIMITS={answers:64,nodes:4096,title:120}
const CUTS={depth:'предел глубины',runs:'предел числа прогонов',nodes:'предел числа шагов'}
const KINDS={send:'отправить запрос',cancel:'отменить',save:'сохранить',journal:'записать в журнал',finish:'завершить',signal:'подать сигнал',refusal:'отказ'}
const NAMES={from:'исходное состояние',to:'новое состояние',transition:'обновление состояния',rows:'правила',orders:'план действий'}
const ENDINGS={terminal:'Конечное состояние',finish:'Завершение · успех',failure:'Завершение · отказ'}

// Every unknown field stays out of the page.
function stepOf(raw,where){
  const {from,to,transition,rows,orders}=raw??{}
  if(typeof from!=='string'||typeof to!=='string'||!Array.isArray(rows)||!Array.isArray(orders))
    throw Error('шаг узла '+where+' неполный')
  return {from,to,transition,rows,orders}
}

export function readAnswers(data){
  const bad=why=>Error('Данные симуляции повреждены: '+why)
  if(!data||typeof data!=='object'||Array.isArray(data)||data.format!==ANSWERS_FORMAT)
    throw Error('Данные симуляции не распознаны: ожидается формат '+ANSWERS_FORMAT+'.')
  const answers=data.answers,nodes=data.nodes
  if(!Array.isArray(answers)||!answers.length||answers.length>LIMITS.answers)throw bad('число ответов от 1 до '+LIMITS.answers)
  answers.forEach((title,i)=>{
    if(typeof title!=='string'||!title.trim()||title.length>LIMITS.title)throw bad('название ответа '+(i+1))
  })
  if(!Array.isArray(nodes)||!nodes.length||nodes.length>LIMITS.nodes)throw bad('число узлов от 1 до '+LIMITS.nodes)
  const done=[]
  nodes.forEach((node,i)=>{
    if(!node||typeof node!=='object')throw bad('узел '+(i+1))
    if(i?node.parent>=i||node.parent<0:node.parent!==-1)throw bad('узел '+(i+1)+' без предшествующего родителя')
    if(i?node.answer<0||node.answer>=answers.length:node.answer!==-1)throw bad('узел '+(i+1)+' без своего ответа')
    if(node.end!==null&&!(node.end in ENDINGS))throw bad('узел '+(i+1)+' с неизвестным завершением')
    if(node.cut!==null&&!(node.cut in CUTS))throw bad('узел '+(i+1)+' с неизвестной границей')
    if(node.same!==null&&(node.same===undefined||node.same>=i))throw bad('узел '+(i+1)+' ссылается вперёд')
    const own=nodes[node.same??i]
    if(node.same!==null&&(own.same!==null||own.end!==null))throw bad('узел '+(i+1)+' ссылается не на вычисленный узел')
    for(const [answer,target] of Object.entries(node.next??{})){
      if(!(answer in answers)||nodes[target]?.parent!==i||nodes[target]?.answer!==Number(answer))
        throw bad('узел '+(i+1)+' ведёт не к своему шагу')
    }
    if(own.end===null&&own.cut===null&&!Object.keys(own.next??{}).length)throw bad('узел '+(i+1)+' без ответов и без границы')
    done.push(node)
  })
  return {format:ANSWERS_FORMAT,
    answers:[...answers],
    nodes:nodes.map((node,i)=>({step:stepOf(node.step,i+1),answer:node.answer,parent:node.parent,
      next:node.same===null?{...(node.next??{})}:null,same:node.same,end:node.end,cut:node.cut}))}
}

// A node sharing a snapshot follows the steps of the first node with that snapshot.
const source=(index,nodes)=>nodes[nodes[index].same??index]

export function createWalk(lattice){
  const data=readAnswers(lattice)
  const spot=index=>source(index,data.nodes)
  let trail=[0]
  const check=path=>{
    if(!Array.isArray(path)||!path.length||path[0]!==0)return false
    // A shared snapshot continues from its source, so a visit need not be the previous node's own child.
    return path.every((node,i)=>!i||Object.values(source(path[i-1],data.nodes).next??{}).includes(node))
  }
  return {
    get node(){return trail.at(-1)},
    get depth(){return trail.length-1},
    path:()=>trail.map(node=>data.nodes[node].step),
    answers:()=>Object.keys(spot(trail.at(-1)).next??{}).map(Number).sort((a,b)=>a-b),
    state:()=>spot(trail.at(-1)),
    choose(answer){
      const target=Number.isInteger(answer)&&spot(trail.at(-1)).next?.[answer]
      if(!Number.isInteger(target))return false
      trail.push(target)
      return true
    },
    back(){return trail.length>1?(trail.pop(),true):false},
    reset(){trail=[0]},
    pin:()=>[...trail],
    go(path){if(check(path)){trail=[...path];return true}return false}
  }
}

// The view shares the page with the prepared variants: same chart, same rule links.
export function mountAnswers(box,data,showNode,findRule,add,{compare,differing}){
  const plan=step=>step.orders.map(k=>KINDS[k]||k).join(' → ')
  const pair=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i])
  let walk,lattice
  try{
    lattice=readAnswers(data)
    walk=createWalk(lattice)
  }catch(error){
    const note=add(box,'p','Симуляция недоступна. '+error.message,'branch-note')
    note.setAttribute('role','alert')
    return
  }
  const button=(parent,text,cls,action,label)=>{
    const el=add(parent,'button',text,cls)
    el.type='button'
    if(label)el.setAttribute('aria-label',label)
    el.onclick=action
    return el
  }
  add(box,'h3','Свободная симуляция')
  add(box,'p','Симуляция. Шаги вычислены Алулой заранее для подготовленных ответов, план действий не исполнялся. Свои события требуют пересборки страницы.','branch-note')
  add(box,'p','Клавиатура: 1–9 — выбрать ответ, Alt+← — назад, Alt+Home — сброс.','branch-note')
  const state=add(box,'p','','branch-result')
  state.setAttribute('role','status')
  state.tabIndex=-1
  const gap=add(box,'p','','branch-note')
  gap.setAttribute('role','note')
  const group=add(box,'div','','sim-buttons')
  group.setAttribute('role','group')
  group.setAttribute('aria-label','Ответы на этом шаге')
  const bar=add(box,'div','','branch-controls')
  const back=button(bar,'← Назад','branch-prev',()=>{walk.back();render()})
  const reset=button(bar,'Сброс','branch-reset',()=>{walk.reset();render()})
  let pinned=null,pos=0
  const pin=button(bar,'Закрепить путь как B','branch-pin',()=>{
    pinned=walk.pin()
    panel.hidden=false
    render()
  })
  const swap=button(bar,'Поменять A и B','branch-swap',()=>{
    const held=walk.pin()
    if(!walk.go(pinned))return
    pinned=held
    render(true)
  })
  const panel=add(box,'section','','branch-panel')
  panel.hidden=true
  const result=add(panel,'p','','branch-result')
  result.setAttribute('role','status')
  add(panel,'p','A — текущий путь, B — закреплённый. Сравниваем только видимые шаги. Скрытые данные могут отличаться. Причина расхождения здесь не проверяется.','branch-note')
  const cursor=add(panel,'div','','branch-controls')
  const prev=button(cursor,'← Назад','branch-prev',()=>move(pos-1))
  const position=add(cursor,'strong','','branch-position')
  position.setAttribute('aria-live','polite')
  position.tabIndex=-1
  const next=button(cursor,'Далее →','branch-next',()=>move(pos+1))
  const first=button(cursor,'К расхождению','branch-first',()=>move(comparison.index))
  const grid=add(panel,'div','','branch-grid')
  const cards=['a','b'].map(side=>{
    const card=add(grid,'section','','branch-side')
    card.dataset.side=side
    return card
  })
  const history=add(box,'details','','branch-history')
  history.open=true
  add(history,'summary','Путь A')
  const answerBox=add(history,'div','','sim-answer')
  let comparison
  function sides(){
    const left=walk.path()
    const right=pinned?pinned.map(node=>lattice.nodes[node].step):null
    return {left,right,comparison:right?compare({steps:left},{steps:right}):null}
  }
  function move(index){
    const {left,right,comparison:c}=sides()
    if(!c)return
    comparison=c
    const size=Math.max(left.length,right.length)
    pos=Math.max(0,Math.min(index,size-1))
    position.dataset.index=String(pos)
    position.textContent='Шаг '+(pos+1)+' из '+size
    prev.disabled=pos===0
    next.disabled=pos===size-1
    const steps=[left[pos],right[pos]]
    const changed=steps.every(Boolean)?differing(...steps):[]
    cards.forEach((card,i)=>{
      card.replaceChildren()
      const side=i?'B':'A',step=steps[i]
      add(card,'h4',side+' · путь из '+(i?right.length:left.length)+' шагов')
      if(!step){
        add(card,'p','Для этого пути шаг не задан.')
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
        add(line,'span',NAMES[key]+' · '+value)
      }
      for(const row of new Set(step.rows)){
        const reveal=findRule(row)
        if(reveal)button(card,'Правило '+row,'branch-rule',reveal)
      }
      button(card,'На схеме · '+step.to,'branch-show',()=>showNode(step.to,true),side+' · На схеме · '+step.to)
    })
  }
  function render(keep=false,focus='state'){
    const node=walk.node,last=walk.path().at(-1)
    const spot=source(node,lattice.nodes)
    state.textContent='Шаг '+walk.path().length+' · '+(spot.end?ENDINGS[spot.end]:'Состояние · '+last.to)
    gap.textContent=spot.cut?'Вычислены не все ответы на этом шаге: '+CUTS[spot.cut]+'. Остальные требуют пересборки страницы.':''
    group.replaceChildren()
    const chosen=walk.answers()
    chosen.forEach(answer=>{
      const el=button(group,(answer+1)+'. '+lattice.answers[answer],'',()=>{
        walk.choose(answer)
        render(false,answer)
      })
      el.setAttribute('aria-keyshortcuts',String(answer+1))
    })
    if(!chosen.length&&!spot.end)add(group,'span','Нет доступных ответов: продолжение не вычислено.')
    back.disabled=reset.disabled=!walk.depth
    swap.disabled=!pinned
    const {right,comparison:c}=sides()
    comparison=c
    pin.disabled=!!pinned&&pair(pinned,walk.pin())
    if(c){
      const {kind,index,fields}=c
      result.dataset.kind=kind
      result.dataset.index=String(index)
      result.textContent=kind==='equal'?'Видимые шаги совпадают · '+index:
        kind==='prefix'?'Общих шагов · '+index+'. Только '+(right.length>index?'B':'A')+' содержит шаг '+(index+1)+'.':
        'Первое различие на шаге '+(index+1)+' · '+fields.map(k=>NAMES[k]).join(', ')
      first.disabled=kind==='equal'
      first.textContent=kind==='prefix'?'К продолжению':'К расхождению'
      pos=keep?pos:walk.path().length-1
      move(pos)
    }
    answerBox.replaceChildren()
    for(const step of walk.path()){
      const line=add(answerBox,'div','','sim-step')
      add(line,'span',step.from===step.to?'Состояние · '+step.to:step.from+' → '+step.to)
      if(step.rows.length)add(line,'code',step.rows.join(' · '))
      if(step.orders.length)add(line,'span','План · '+plan(step))
    }
    showNode(last.to,false)
    if(focus==='state')state.focus({preventScroll:true})
    else if(Number.isInteger(focus))(group.children[focus]??state).focus({preventScroll:true})
  }
  box.addEventListener('keydown',event=>{
    if(event.altKey&&event.key==='ArrowLeft'&&walk.depth){event.preventDefault();walk.back();render(false)}
    else if(event.altKey&&event.key==='Home'&&walk.depth){event.preventDefault();walk.reset();render(false,'state')}
    else if(!event.altKey&&!event.ctrlKey&&!event.metaKey&&/^[1-9]$/.test(event.key)&&walk.answers()[Number(event.key)-1]!==undefined){
      event.preventDefault()
      walk.choose(Number(event.key)-1)
      render(false,Number(event.key)-1)
    }
  })
  render()
}
