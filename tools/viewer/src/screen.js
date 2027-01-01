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
const viewport=$('canvas')
let vertical=true, framing='read'
function frameGraph(mode){
  if(!chart)return
  framing=mode
  if(mode==='all')return chart.fit()
  if(mode==='manual')return
  chart.fitWidth()
  if(mode!=='read')return
  // Vertical reading must stay within the width left by the minimap.
  const initial=viewport.querySelector('[data-kind=node][data-active=true]')||
    viewport.querySelector('[data-kind=node]')
  const height=initial?.getBoundingClientRect().height
  if(!height)return
  if(height>63)chart.zoomBy(63/height)
  else if(!vertical&&height<45)chart.zoomBy(45/height)
  revealGraphTarget(graphSelection(viewport,selection) || initial)
}
function manualZoom(){framing='manual'}
function trackWheel(event){if(event.ctrlKey)manualZoom()}
function trackKey(event){
  if(event.ctrlKey||event.metaKey||event.altKey)return
  if(event.key==='0')framing='all'
  else if(['+','=','-'].includes(event.key))manualZoom()
}
viewport.addEventListener('wheel',trackWheel,{passive:true})
viewport.addEventListener('keydown',trackKey)
function describeTree(tree){
  const first=tree.states.find(s=>s.node.name===tree.meta.initial)
  const names=new Set(tree.states.map(s=>s.node.name))
  const targets=[...new Set((first?.rows||[]).map(row=>row.to).filter(name=>names.has(name)))]
  const ends=tree.states.filter(s=>s.node.kind==='end').map(s=>s.node.name)
  const brief=items=>items.slice(0,4).join(', ')+(items.length>4?' и ещё '+(items.length-4):'')
  const lines=['Старт — '+tree.meta.initial+'.']
  if(targets.length)lines.push('Возможные переходы из старта — '+brief(targets)+'.')
  if(ends.length)lines.push('Конечные состояния — '+brief(ends)+'.')
  lines.push('Состояний — '+tree.states.length+', правил — '+
    (tree.states.reduce((n,s)=>n+s.rows.length+s.accept.length,0)+tree.common.length+tree.ends.length)+'.')
  return lines.join(' ')
}

const frozen=live&&location.pathname==='/frozen'
const streaming=live&&!frozen
const state=createViewerState({live:streaming})
let model,chart,selection,cursor=-1,follow=true,journal=false,stamp
// Step report panel. Only the contract fields are read; anything else is ignored.
const outcomes={chosen:'выбрана',guard_true:'условие истинно',guard_false:'условие ложно',guard_error:'ошибка вычисления условия',
  pattern_false:'событие не подошло, условие не вычислялось',skipped:'пропущена, условие не вычислялось',
  no_row:'совпадений нет в просмотренном списке'}
const verdicts={
  match:['Совпадает','Состояние после шага совпадает с записью на сверённой части.'],
  mismatch:['Расхождение','Хотя бы одно состояние до указанного шага включительно расходится с записью. Восстановленные строки записью не подтверждены.'],
  not_recorded:['Не сверено','Записи состояния для сверки нет: сравнивать не с чем. Это не успех и не ошибка.'],
  partial:['Сверено частично','Состояние сверено с записью только для части шагов, для остальных записи нет. Итог проверенной части не переносится на остальные.']}
// Row identifiers only: a string with a separator is never echoed to the page.
const rowId=r=>typeof r==='string'&&r&&!/[\/\\\s]/.test(r)?r:'—'
const scopes={after_state:'Сверялись только состояния после шагов.',none:'Не сверено ничего.'}
const xp={}
let xpKey,xpPrev=null
const events=()=>model?.history?.events||[]
const current=()=>events()[cursor]?.record
// One polite region for the whole screen. receive() joins its parts into a single message and a
// message equal to the previous one is not repeated.
let parts=null,said='',saidStatus=''
function announce(text,force){
  if(!text)return
  if(parts){parts.push(text);return}
  if(force||text!==said){xp.live.textContent=text;said=text}
}
function flush(){
  if(!parts)return
  const text=[...new Set(parts)].join('. ')
  parts=null
  announce(text)
}
let replaced=false
const routeTools = mountRouteTools()
const playback = mountPlayback()
function seek(i, playing=false){
  if(!playing)playback.stop()
  if(!state.seek(i))return
  journal=false
  $('canvas').querySelector('svg')?.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))
  paint()
}
// Archive projections are immutable. Never reuse a slice across deliveries.
const portions=new WeakMap()
function segment(m,v){
  if(!m.versions?.length)return m
  if(!v)return {...m,history:null}
  let part=portions.get(m)
  if(part?.version!==v){
    const next=m.versions[m.versions.indexOf(v)+1]
    const events=m.history.events.slice(v.start,next?.start)
    part={version:v,model:{...m,history:{...m.history,events}}}
    portions.set(m,part)
  }
  return part.model
}
// The labels describe the definition. Only snapshot evidence may set data-active.
let nearbyOnly=false
const transitionNames={
  signal:'Сигнал',answer:'Ответ',answer_variant:'Вид ответа',failure:'Сбой',
  timeout:'Тайм-аут',progress:'Ход работы',now:'Сразу'
}
function transitionName(row){
  if(row.event==='now'&&row.guard)return row.guard==='else'?'Иначе':'Условие'
  return transitionNames[row.event]||'Переход'
}
function edgeDetails(area,edge,tree){
  const summary=add(area,'section','','edge-summary')
  add(summary,'small','Правило '+edge.id)
  add(summary,'h2',edge.from+' → '+edge.to)
  const {event,guard,restart}=edge.rule
  add(summary,'p',transitionName(edge.rule)+' · '+event)
  if(guard){
    const meaning={and:'И',or:'ИЛИ',not:'НЕ',else:'Иначе',other:'Оператор скрыт',literal:'Значение скрыто'}
    add(summary,'p','Условие · '+(meaning[guard]||'оператор '+guard))
  }
  if(restart)add(summary,'p','С перезапуском')
  if(edge.active)add(summary,'p','Отмечено последним снимком')
  const source=add(summary,'details','','route-source')
  add(source,'summary','Строка правила в схеме')
  add(source,'code',edge.from+' · №'+edge.rule.n+' · '+event+' → '+edge.rule.to)
  const i=tree.states.findIndex(s=>s.rows.includes(edge.rule))
  if(i>=0){
    const j=tree.states[i].rows.indexOf(edge.rule)
    add(source,'p',tree.meta.machine+' · ревизия '+tree.meta.revision+' · /states/'+i+'/rows/'+j)
    if(!live && typeof verifiedDocument!=="undefined")openBoundSource(source,verifiedDocument,i,j)
    add(source,'pre',JSON.stringify(edge.rule,null,2))
  }
  if(typeof verifiedDocument==='undefined')add(source,'p','Это проекция схемы. Привязка к строке Markdown отсутствует.')
  area.prepend(summary)
  area.scrollTop=0
}
function showEdges(edges,focus){
  const map=new Map(edges.map(edge=>[edge.id,edge]))
  const nodes=new Map()
  for(const g of viewport.querySelectorAll('[data-kind=node]')){
    const box=g.getBoundingClientRect()
    nodes.set(g.dataset.id,vertical?box.y:box.x)
  }
  const adjacent=new Set([focus])
  let count=0
  for(const g of viewport.querySelectorAll('[data-kind=edge]')){
    const e=map.get(g.dataset.id)
    if(!e)continue
    const near=e.from===focus||e.to===focus
    const hidden=nearbyOnly&&!near
    g.classList.toggle('edge-away',hidden)
    g.classList.toggle('edge-near',near)
    g.setAttribute('tabindex',hidden?'-1':'0')
    g.setAttribute('aria-hidden',String(hidden))
    if(near){
      adjacent.add(e.from)
      adjacent.add(e.to)
    }
    const back=nodes.get(e.to)<nodes.get(e.from)
    g.dataset.route=['failure','timeout'].includes(e.rule.event)?'failure':back?'back':'forward'
    if(!hidden)count++
  }
  for(const g of viewport.querySelectorAll('[data-kind=node]')){
    g.classList.toggle('node-away',nearbyOnly&&!adjacent.has(g.dataset.id))
    g.classList.toggle('node-near',g.dataset.id===focus)
  }
  put('edges-count',nearbyOnly?focus+' · показано '+count+' из '+edges.length:'Переходов · '+count)
  $('edges-near').setAttribute('aria-pressed',String(nearbyOnly))
  $('edges-all').setAttribute('aria-pressed',String(!nearbyOnly))
}

let refreshFork,selectedStart
function paint(delivery=false){
  refreshFork?.()
  // Whatever a repaint removes takes focus with it; the end of paint() decides where that focus goes.
  const held=document.activeElement
  const h=model.history
  const schemaOnly=!h && !model.explanation
  const v=versionAt(model,cursor)
  const tree=model.versions?.length?v?.tree:model
  const {meta,states,common,ends}=tree||{meta:{machine:model.meta.machine},states:[],common:[],ends:[]}
  if(selectedStart!==v?.start){
    routeTools.reset();playback.stop()
    chart?.destroy();chart=null;state.select(null)
    selectedStart=v?.start
  }
  // The focused version button keeps its node: same step, then same position. A replaced run owes nothing.
  const heldVersion=versionPanel.contains(held)?held.title:null
  const focus=heldVersion===null?-1:[...versionPanel.querySelectorAll('button')].indexOf(held)
  paintVersions(versionPanel,model,cursor,seek)
  if(!replaced){
    const buttons=[...versionPanel.querySelectorAll('button')]
    const again=heldVersion&&buttons.find(b=>b.title===heldVersion)
    if(again)again.focus({preventScroll:true})
    else if(focus>=0)buttons[focus]?.focus({preventScroll:true})
  }
  const ev=current()
  const confirmed=tree && Number.isSafeInteger(ev?.step) && !!ev?.state && cursor===events().length-1 && ev.step===h.step && ev.state===h.state &&
    events()[cursor].code==="snapshot_ordered"
  const proof=new Set(confirmed?h.taken:[])
  const active=ev?.state||(v?'—':h?.state||meta.initial)
  const ids=new Set(states.map(s=>s.node.name))
  const nodes=states.map(({node:{name}})=>({id:name,label:name,active:name===active}))
  const edges=[]
  const rows=[]
  for(const s of states){
    const from=s.node.name
    for(const row of s.rows){
      const id=from+'#'+row.n,to=row.to==='@same'?from:row.to
      const edge={id,from,to,rule:row,label:row.event+' · '+row.n,active:proof.has(id)}
      rows.push(edge)
      if(ids.has(to))edges.push({...edge,label:transitionName(row)+' · '+row.n})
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
        node.x=vertical?(node.id===fallback?198:0):rank*213
        node.y=vertical?rank*120:(node.id===fallback?116:0)
      }
    }
  }
  let routed=true
  const onSelect=item=>{playback.stop();state.select(item);journal=false;$('info').click()}
  if(!tree){
    routed=false
    $('canvas').replaceChildren()
    add($('canvas'),'p','Схема этой версии отсутствует. Доступны только события.')
  }else try{
    if(!chart){
      $('canvas').replaceChildren()
      chart=mountScenarioGraph(viewport,{nodes,edges},onSelect,vertical)
      resize.disconnect()
      resize.observe(viewport.firstElementChild)
      frameGraph('read')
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
  for(const key of ['fit','fit-width','closer','farther'])$(key).disabled=!routed
  put('meta',!tree?'СХЕМА ОТСУТСТВУЕТ':'АЛУЛА '+meta.alula_version+'   /   РЕВИЗИЯ '+meta.revision)
  put('title',meta.machine)
  put('status',(h?'Шаг '+(ev?.step??h.step):'Старт')+' · '+active)
  put('note',!h?'Выберите узел для разбора правил. Колесо — прокрутка, Ctrl + колесо — масштаб.':confirmed&&proof.size?'Строки снимка · '+[...proof].join(' · '):'Выбранная строка для этого события неизвестна')
  $('edge-tools').hidden=!routed
  updateLocator(chart,active,ids.has(active),!!h)
  function highlight(){
    const focus=selection?.kind==='edge'?rows.find(e=>e.id===selection.id)?.from:selection?.id
    if(routed)showEdges(edges,focus||active)
  }
  $('edges-near').onclick=()=>{nearbyOnly=true;highlight()}
  $('edges-all').onclick=()=>{nearbyOnly=false;highlight()}
  playback.update()
  function details(){
    highlight()
    const focus=selection?.kind==='node'?selection.id:selection?.kind==='edge'?
      rows.find(e=>e.id===selection.id)?.from:active
    if(!tree||!ids.has(focus))routeTools.reset()
    else routeTools.show({states,edges,name:focus,taken:proof,index:cursor,history:h,
      bounds:replayBounds(model,cursor,v),select(edge){
        nearbyOnly=false
        const link=[...viewport.querySelectorAll('[data-kind=edge]')].find(g=>g.dataset.id===edge.id)
        if(link?.getAttribute('aria-pressed')==='true')onSelect({kind:'edge',id:edge.id})
        else if(link)link.dispatchEvent(new MouseEvent('click',{bubbles:true}))
        else onSelect({kind:'edge',id:edge.id})
        const head=$('detail').querySelector('h2')
        if(head){head.tabIndex=-1;head.focus()}
      }})
    const area=$('detail')
    area.replaceChildren()
    if(journal){
      if(model.versions?.length&&v!==model.versions.at(-1))add(area,'p','Журнал эффектов для этого участка отсутствует.')
      else paintEffects(area,segment(model,v).history)
      return
    }
    const edge=selection?.kind==='edge'?rows.find(e=>e.id===selection.id):null
    const name=edge?.from||selection?.id||active
    const s=states.find(s=>s.node.name===name)
    if(!s)return
    if(schemaOnly){
      paintGuide(area,tree,name,target=>{
        if(!chart?.focusNode?.(target))onSelect({kind:'node',id:target})
        const head=area.querySelector('h2')
        if(head){head.tabIndex=-1;head.focus({preventScroll:true});area.scrollTop=0}
      })
      if(edge)edgeDetails(area,edge,tree)
      return
    }
    add(area,'small',[s.node.kind,s.node.party].filter(Boolean).join(' · '))
    add(area,'h2',name)
    for(const r of rows.filter(r=>r.from===name)){
      const line=add(area,'div','',r.active?'item chosen':'item')
      add(line,'code',r.id+(r.active?' ✓':''))
      add(line,'div',r.label+' → '+(r.to||'без цели'))
    }
    for(const r of [...common,...s.accept])add(area,'div',(common.includes(r)?'Общее':'При приёме')+' · '+r.event+' → '+(r.to||'—'),'item')
    for(const r of ends.filter(r=>r.state===name)){
      const id='end:'+name+'#'+r.n
      add(area,'div',id+(proof.has(id)?' ✓':''),proof.has(id)?'item chosen':'item')
    }
    if(edge)edgeDetails(area,edge,tree)
    if(!s.rows.length)add(area,'p','Нет исходящих переходов')
  }
  details()
  explain()
  paintTrail(trailRoot,model,cursor,seek)
  displayTime(delivery)
  displayDiagnosis()
  $('info').onclick=()=>{journal=false;details()}
  $('effects').onclick=()=>{journal=true;details()}
  const track=$('track')
  // The focused event button keeps its own event while the run is the same; it follows the cursor otherwise.
  const heldStep=!replaced&&track.contains(document.activeElement)?Number(document.activeElement.dataset.step):-1
  const keepFocus=heldStep>=0||(track.contains(document.activeElement)&&!replaced)
  const left=track.scrollLeft
  const previousStep=track.querySelector('.chosen')?.dataset.step
  if(replaced)track.replaceChildren()
  const total=events().length
  $('event-jump').hidden=total<=25
  if(replaced||total<=25)clearJump()
  put('number',total?(cursor+1)+' / '+total:'')
  $('back').disabled=cursor<=0
  $('forward').disabled=cursor>=total-1
  $('follow').disabled=!h
  put('follow',streaming&&follow?'Пауза':'К последнему')
  // Keep the focused event reachable even if a large delivery moves
  // the current window beyond it. The window still contains the cursor.
  const start=Math.max(0,Math.min(cursor-12,total-25))
  const positions=Array.from({length:Math.min(25,total)},(_,i)=>start+i)
  if(heldStep>=0&&heldStep<total&&!positions.includes(heldStep)){
    if(heldStep<start)positions.unshift(heldStep)
    else positions.push(heldStep)
  }
  // Keys are positions in a verified prefix, scoped to this run.
  // Removing only expired positions leaves a focused button mounted.
  const buttons=new Map()
  for(const node of [...track.children]){
    const n=Number(node.dataset.step)
    if(!positions.includes(n))node.remove()
    else buttons.set(n,node)
  }
  let previous=null
  for(const n of positions){
    let b=buttons.get(n)
    if(!b){
      const {record,code}=events()[n]
      b=add(track,'button',record.state||'—')
      add(b,'div','№'+(n+1)+' · '+(labels[code]||code))
      b.dataset.step=n
      b.onclick=()=>seek(n)
      const before=previous?previous.nextSibling:track.firstChild
      if(before!==b)track.insertBefore(b,before)
    }
    if(n&&model.versions?.some(v=>v.start===n)){
      const gap=add(track,'span',migrationBoundary(model,n)==='attested'?'Перенос · квитанция хозяина':'Разрыв · перенос не подтверждён','track-gap')
      b.before(gap)
    }
    b.classList.toggle('chosen',n===cursor)
    if(n===cursor)b.setAttribute('aria-current','step')
    else b.removeAttribute('aria-current')
    previous=b
  }
  const chosen=track.querySelector('.chosen')
  if(keepFocus)(heldStep>=0&&track.querySelector('[data-step="'+heldStep+'"]')||chosen)?.focus({preventScroll:true})
  if(!replaced&&!follow&&previousStep===String(cursor))track.scrollLeft=left
  else if(chosen){
    const target=keepFocus&&track.contains(document.activeElement)?document.activeElement:chosen
    track.scrollLeft=target.offsetLeft-(track.clientWidth-target.offsetWidth)/2
  }
  put('caption',ev?['Шаг '+ev.step,events()[cursor].code,ev.request].filter(Boolean).join(' · '):'Для истории откройте каталог экземпляра')
  // Focus that a replaced or vanished run took away lands on the persistent history control, never on a namesake.
  if(replaced)replaced=false
  if(held!==document.body&&document.activeElement===document.body&&!$('follow').disabled)$('follow').focus({preventScroll:true})
}
function mountExplanation(){
  const make=(tag,cls,value,place)=>{
    const item=add(place,tag,value,cls)
    if(cls)xp[cls.replace(/^xp-/,'')]=item
    return item
  }
  const card=make('section','xp','',$('timeline').parentElement)
  $('timeline').before(card)
  card.setAttribute('aria-labelledby','xp-title')
  make('h2','xp-title','Разбор шага',make('div','bar','',card)).id='xp-title'
  make('span','xp-status','',xp.bar)
  const full=make('div','xp-full','',card)
  make('span','xp-subject','',full)
  make('span','xp-change','',full)
  const body=make('div','xp-body','',full)
  const restored=make('div','xp-part','',body)
  make('small','','Восстановленные строки',restored)
  make('p','xp-rows','',restored)
  make('small','','Переход',restored)
  make('p','xp-move','',restored)
  const check=make('div','xp-part','',body)
  make('small','','Сверка состояния с записью',check)
  make('p','xp-verdict','',check)
  const bounds=make('ul','xp-bounds','',check)
  const checks=make('div','xp-part xp-part-wide','',full)
  make('small','','Почему эта строка · строки в порядке проверки',checks)
  const list=make('ul','xp-checks','',checks)
  list.tabIndex=0
  list.setAttribute('role','region')
  list.setAttribute('aria-label','Причины выбора строки')
  make('small','','Строки восстановлены повторным вычислением по отчёту, а не прочитаны из журнала.',full).className='xp-foot'
  const live=make('span','xp-live','',card)
  live.setAttribute('aria-live','polite')
}
// The panel never claims the open event: the report names only its own step.
function explain(){
  const x=model?.explanation
  const ok=!!x && Number.isInteger(x.step)
  const key=ok?JSON.stringify(x):'absent'
  if(key===xpKey)return
  const first=xpKey===undefined
  const v=ok?verdicts[x.verification?.status]||[]:[]
  const name=ok?v[0]||'Статус неизвестен: '+(x.verification?.status??'нет данных'):''
  const summary=ok?'шаг '+x.step+' · сторона '+x.side+' · '+name:null
  if(!first){
    // Without a run the panel is simply cleared; the loss of the run is announced by receive().
    if(model)announce(ok?(xpPrev?'Отчёт разбора обновлён: '+summary:'Получен отчёт разбора: '+summary):'Отчёт разбора больше недоступен')
    xp.change.textContent=xpPrev?'Предыдущий отчёт: '+xpPrev:ok?'Отчёт получен':''
  }
  xpKey=key
  xpPrev=summary
  xp.full.hidden=!ok
  xp.status.textContent=ok?'Сверка: '+name:'Отчёт отсутствует'
  xp.status.dataset.status=ok?x.verification?.status:'absent'
  if(!ok){
    for(const node of [xp.subject,xp.rows,xp.move,xp.verdict,xp.bounds,xp.checks])node.replaceChildren()
    return
  }
  put('xp-subject','Отчёт относится к шагу '+x.step+(typeof x.side==='string'&&x.side?' · сторона '+x.side:'')+'. Связь отчёта с открытым событием не проверяется.')
  const rows=Array.isArray(x.matched_rows)?x.matched_rows.map(rowId).filter(r=>r!=='—'):[]
  const checks=Array.isArray(x.checks)?x.checks.filter(c=>c&&typeof c==='object'):[]
  put('xp-rows',rows.length?rows.join(' · '):'Отчёт не называет выбранной строки')
  put('xp-move',[x.before,x.after].filter(Boolean).join(' → '))
  put('xp-verdict',v[1]||'Статус сверки не распознан экраном, итог сверки не известен.')
  xp.bounds.replaceChildren()
  add(xp.bounds,'li',x.tree_pinned===true?'Байты дерева совпали с отпечатком отчёта.':'Отпечаток дерева в отчёте отсутствует. Точное совпадение дерева не проверено.')
  if(v[0]){
    if(x.verification?.scope!=='none')add(xp.bounds,'li',scopes[x.verification?.scope]||('Сверено: '+(x.verification?.scope||'не указано')))
    add(xp.bounds,'li',x.verification?.proves_row===true?'Отчёт противоречит формату. Сверка состояния не доказывает выбор строки.'
      :'Выбор строки этим не доказан: тот же результат мог получиться другим путём.')
  }
  xp.checks.replaceChildren()
  for(const c of checks){
    const line=add(xp.checks,'li','',c.outcome==='chosen'?'item chosen':'item')
    add(line,'code',rowId(c.row)+(c.outcome==='chosen'?' ✓':''))
    add(line,'div',outcomes[c.outcome]||'исход не распознан'+(/^[a-z_]{1,40}$/.test(c.outcome)?': '+c.outcome:''))
  }
  if(!checks.length)add(xp.checks,'li','Причины выбора не известны: отчёт не содержит проверенных строк')
}
function connected(){
  if($('mode').textContent==='Обрыв · повтор')announce('Связь восстановлена',true)
  const mode=frozen?'Снимок':live?'В эфире':'Автономно'
  if($('mode').textContent!==mode)put('mode',mode)
}
// Only accepted appends keep the events array. A full delivery replaces it.
const finishCounts=new WeakMap()
function finishes(events){
  if(!events)return 0
  const saved=finishCounts.get(events)||{index:0,total:0}
  while(saved.index<events.length){
    if(events[saved.index++].code==='machine_finished')saved.total++
  }
  finishCounts.set(events,saved)
  return saved.total
}
function renderDelivery(next,key,reset){
  connected()
  if(stamp===key)return
  parts=[]
  const held=document.activeElement
  const latest=next&&segment(next,next.versions?.at(-1))
  const report=next?describeRun(latest,finishes(latest?.history?.events)):{title:'Источник недоступен',description:'Дождитесь подтверждения связи с экземпляром.'}
  overviewTitle.textContent=report.title
  const first=report.description.indexOf('. ')
  const boundary=next?.history?.events?.length?report.description.indexOf('. ',first+2):first
  overviewText.textContent=boundary<0?report.description:report.description.slice(0,boundary+1)
  moreText.textContent=boundary<0?'':report.description.slice(boundary+2)
  moreInfo.hidden=!moreText.textContent
  const history=!!next?.history
  updateWaits(history?next:null,reset)
  const reportOnly=!!next?.explanation
  for(const name of ['timeline','go-timeline','time-panel','effects'])$(name).hidden=!history
  $('diagnosis-panel').hidden=!history&&!reportOnly
  $('go-xp').hidden=!history&&!reportOnly
  $('xp').hidden=!reportOnly
  $('go-xp').onclick=()=>{
    const section=reportOnly?$('xp'):$('diagnosis-panel')
    if(!reportOnly)section.open=true
    section.tabIndex=-1
    section.focus({preventScroll:true})
    section.scrollIntoView({block:'start'})
  }
  put('go-workspace',history?'Исполнение':'Схема')
  if(next&&!history&&!reportOnly){
    overviewTitle.textContent='Старт и возможные переходы'
    overviewText.textContent=describeTree(next)
    moreInfo.hidden=true
  }
  familyPanel.hidden=!next?.children?.length
  // The family timeline is local to the last slice. Passing absolute version
  // boundaries here would cut valid request intervals in two a second time.
  const localFamily=latest?.versions?.length ? {...latest,versions:[]} : latest
  updateFamily(familyPanel.hidden?null:localFamily)
  if(!next||reset){playback.stop();routeTools.reset()}
  if(!next)$('replay').disabled=true
  if(!next){
    paintTrail(trailRoot,null,-1,seek)
    paintVersions(versionPanel,null,-1,seek);$('canvas').replaceChildren()
    chart?.destroy();chart=null;model=null;stamp=key;selection=null;journal=false
    xpKey=undefined;xpPrev=null;xp.change.textContent=''
    for(const k of ['detail','track','title','meta','caption','number','note'])$(k).replaceChildren()
    $('event-jump').hidden=true
    clearJump()
    $('edge-tools').hidden=true
    put('edges-count','')
    put('status','Нет подтверждённой привязки')
    explain()
    displayTime()
    displayDiagnosis()
    for(const k of ['back','forward','follow','effects','info'])$(k).disabled=true
    if(held!==document.body&&!held.isConnected)openDoc.focus({preventScroll:true})
    announce('Показанный запуск недоступен. '+$('status').textContent)
    flush()
    return
  }
  for(const k of ['effects','info'])$(k).disabled=false
  if(reset){
    chart?.destroy();chart=null;selection=null
    // The report of the previous run is not a "previous report" of this one.
    // Another trace or another pinned report is another run; a changed tail of the same trace is not.
    if(model){
      journal=false
      xpKey=undefined;xpPrev=null;xp.change.textContent='';announce('Показанный запуск заменён другим');replaced=true
    }
  }
  const firstModel=!model
  model=next
  paint(true)
  const status=$('status').textContent
  if(!firstModel&&status!==saidStatus)announce(status)
  saidStatus=status
  flush()
  stamp=key
}
for(const [key,factor,title] of [['closer',1.5,'Увеличить граф'],['farther',1/1.5,'Уменьшить граф']]){
  const button=$(key)
  button.setAttribute('aria-label',title)
  button.title=title
  button.onclick=()=>{manualZoom();chart?.zoomBy(factor)}
}
function bindJump(prefix,count,go){
  const input=$(prefix+'event-no')
  function resetError(){
    input.removeAttribute('aria-invalid')
    put(prefix+'jump-error','')
  }
  input.oninput=resetError
  function clear(){
    input.value=''
    resetError()
  }
  function jump(){
    const raw=input.value.trim(),n=Number(raw),limit=count()
    if(!/^[0-9]+$/.test(raw)||!Number.isSafeInteger(n)||n<1||n>limit){
      input.setAttribute('aria-invalid','true')
      put(prefix+'jump-error','Введите номер от 1 до '+limit)
      input.focus()
      return
    }
    clear()
    go(n-1)
  }
  $(prefix+'jump').onclick=jump
  input.onkeydown=e=>{
    if(e.key==='Enter'&&!e.isComposing){e.preventDefault();jump()}
  }
  return {clear,resetError}
}
const {clear:clearJump}=bindJump('',()=>events().length,i=>{
  seek(i)
  $('track').querySelector('.chosen')?.focus()
})
$('fit').onclick=()=>frameGraph('all')
$('fit-width').onclick=()=>frameGraph('width')
$('back').onclick=()=>seek(cursor-1)
$('forward').onclick=()=>seek(cursor+1)
$('follow').onclick=()=>{
  playback.stop()
  state.follow(!(streaming&&follow))
  paint()
}
const resize=new ResizeObserver(()=>frameGraph(framing))
function rotate(){if(model){
  const keepJournal=journal
  chart?.destroy();chart=null;paint()
  const target=graphSelection(viewport,selection)
  target?.dispatchEvent(new MouseEvent('click',{bubbles:true}))
  revealGraphTarget(target)
  if(keepJournal)$('effects').click()
}}
$('orientation').onclick=()=>{
  vertical=!vertical
  put('orientation',vertical?'Горизонтально':'Вертикально')
  rotate()
}
mountExplanation()
const trailRoot=add($('timeline'),'div','','event-trail')
$('track').before(trailRoot)
const overviewTitle=$('overview-title'),overviewText=$('overview-text')
const openDoc=$('open-doc'),pickDoc=document.createElement('input')
pickDoc.type='file';pickDoc.accept='.md';pickDoc.hidden=true
openDoc.onclick=()=>pickDoc.click()
const moreInfo=$('overview-more'),moreText=$('more-text')
const navigation=$('overview-nav')
for(const key of ['workspace','timeline','xp']){
  $('go-'+key).onclick=()=>{
    const section=$(key)
    section.tabIndex=-1
    section.focus({preventScroll:true})
    section.scrollIntoView({block:'start'})
  }
}
navigation.append(pickDoc)
installFamily(navigation)
compareReplay.mount(navigation)
runDiff.mount(navigation, () => model)
const versionPanel=$('version-panel'),familyPanel=$('family-panel')
const updateFamily=mountRunFamily($('family-body'))
const updateWaits=mountWaits($('wait-panel'),seek)
const timePanel=$('time-panel'),timeBody=$('time-body')
const diagnosisPanel=$('diagnosis-panel'),diagnosisBody=$('diagnosis-body')
function displayDiagnosis(){
  const focused=diagnosisBody.contains(document.activeElement)?document.activeElement:null
  const positions=new Map()
  if(!replaced)for(const list of diagnosisBody.querySelectorAll('ul'))positions.set(list.className,list.scrollTop)
  diagnosisBody.replaceChildren()
  if(model&&diagnosisPanel.open){
    diagnosisTools.paintDiagnosis(diagnosisBody,diagnosisTools.diagnose(model,cursor))
    for(const list of diagnosisBody.querySelectorAll('ul')){
      if(positions.has(list.className))list.scrollTop=positions.get(list.className)
      if(!replaced&&list.className===focused?.className)list.focus({preventScroll:true})
    }
  }
}
diagnosisPanel.ontoggle=displayDiagnosis
let timeline,offsetShown
function displayTime(delivery=false){
  const focused=timeBody.contains(document.activeElement)
  const keep=delivery===true&&!replaced&&focused?document.activeElement.dataset.step:null
  if(!timePanel.open||!model){
    timeline?.destroy();timeline=null;timeBody.replaceChildren()
    return
  }
  const v=versionAt(model,cursor),offset=v?.start||0
  if(!timeline||offsetShown!==v?.start||replaced){
    timeline?.destroy();timeBody.replaceChildren()
    if(v)add(timeBody,'p','Время только выбранного участка. Нумерация внутри участка с №1.')
    timeline=mountTimeview(add(timeBody,'div',''),segment(model,v),cursor-offset,i=>seek(i+offset))
    offsetShown=v?.start
  }else timeline(segment(model,v),cursor-offset)
  if(focused&&!replaced){
    const same=keep!=null&&timeBody.querySelector('[data-step="'+keep+'"]')
    const next=same||timeBody.querySelector('[aria-current]')||timePanel.querySelector('summary')
    next.focus({preventScroll:true})
  }
}
timePanel.ontoggle=displayTime
const dialog=document.createElement('dialog'),closeDoc=document.createElement('button'),localDoc=document.createElement('div')
dialog.className='local-reader'
closeDoc.textContent='Вернуться к запуску'
closeDoc.onclick=()=>dialog.close()
const warning=document.createElement('p')
warning.textContent='Локальный файл · события открытого запуска сюда не переносятся.'
dialog.append(closeDoc,warning,localDoc);document.body.append(dialog)
let disposeDoc
dialog.onclose=()=>{if(typeof disposeDoc==='function')disposeDoc();disposeDoc=null;localDoc.replaceChildren();openDoc.focus()}
pickDoc.onchange=async()=>{
 const file=pickDoc.files[0];pickDoc.value=''
 if(!file||disposed)return
 dialog.showModal()
 const target=document.createElement('div');localDoc.replaceChildren(target)
 try{
 if(file.size>4194304){target.textContent='Файл больше 4 МиБ';return}
 const source=await file.text()
 if(!disposed&&target.isConnected)disposeDoc=mountReader(target,source,file.name)
 }catch{target.textContent='Не удалось прочитать файл'}
}
let previousRun,revision='',timer,disposed=false,request
state.subscribe(snapshot=>{
  cursor=snapshot.cursor
  follow=snapshot.follow
  selection=snapshot.selection
})
function deliver(message){
  const key=message.revision||(!live?'offline':JSON.stringify(message.model))
  if(key===stamp&&message.kind==='full'){revision=message.revision||'';connected();return}
  const outcome=state.receive(message)
  if(outcome==='resync'||outcome==='reject'){
    revision=''
    throw Error('projection requires a full refresh')
  }
  revision=message.revision||''
  const snapshot=state.snapshot()
  renderDelivery(snapshot.model,key,previousRun!==snapshot.run)
  previousRun=snapshot.run
}
deliver({kind:'full',model:initial,revision:typeof liveRevision==='string'?liveRevision:''})
// Only /model advances the cursor. A notification, even with a matching
// Last-Event-ID, is never proof of a transition.
let channel, watchdog, pending = false
function wake(){
  if(disposed)return
  clearTimeout(timer)
  if(request)pending=true
  else poll()
}
function fallback(){
  clearTimeout(watchdog)
  channel?.close()
  channel=undefined
  wake()
}
function subscribe(){
  if(!revision || typeof EventSource==='undefined')return poll()
  try{
    channel=new EventSource('/events')
    const resetWatchdog=()=>{
      clearTimeout(watchdog)
      watchdog=setTimeout(fallback,6500)
    }
    const refresh=()=>{
      resetWatchdog()
      wake()
    }
    channel.addEventListener('change',refresh)
    channel.addEventListener('heartbeat',refresh)
    channel.onerror=()=>{
      // EOF after one frame reconnects automatically. A rejected endpoint
      // closes the channel permanently, so keep older viewers functional.
      if(channel?.readyState===EventSource.CLOSED)fallback()
    }
    resetWatchdog()
  }catch{fallback()}
}
async function poll(){
  if(disposed)return
  request=new AbortController()
  try{
    const headers={'X-Viewer-Revision':revision||'0'.repeat(64)}
    const signal=AbortSignal.any([request.signal,AbortSignal.timeout(25000)])
    const response=await fetch('/model',{headers,cache:'no-store',signal})
    if(!response.ok)throw Error()
    const value=await response.json()
    if(disposed||signal.aborted)return
    deliver(['append','reset','unchanged'].includes(value?.kind)?value:{kind:'full',model:value,revision:''})
  }catch{
    if(disposed)return
    clearTimeout(watchdog)
    channel?.close()
    channel=undefined
    const broke=$('mode').textContent!=='Обрыв · повтор'
    put('mode','Обрыв · повтор')
    if(broke)announce('Связь с экземпляром прервана. Повтор запроса',true)
  }finally{
    request=undefined
    if(!disposed && (pending || !channel))timer=setTimeout(poll,pending?0:400)
    pending=false
  }
}
function disposeViewer(event){
  if(event.persisted||disposed)return
  disposed=true
  clearTimeout(watchdog)
  channel?.close()
  clearTimeout(timer)
  request?.abort()
  resize.disconnect()
  viewport.removeEventListener('wheel',trackWheel)
  viewport.removeEventListener('keydown',trackKey)
  $('orientation').onclick=null
  state.destroy()
  chart?.destroy()
  timeline?.destroy()
  updateFamily.destroy()
  if(typeof disposeDoc==='function')disposeDoc()
}
window.addEventListener('pagehide',disposeViewer)
function openPages(){
  const pages=createPageReader({frozen}),panel=$('page-progress'),pause=$('page-pause')
  let selected=-1,paused=false,complete=false,attempt=0,restarts=0
  function snapshotNotice(){
    if(!frozen)return
    const bytes=pages.boundary()
    $('snapshot-note').hidden=false
    put('snapshot-note','Актуальность не проверяется. '+
      (bytes?'Граница копии по последней полной строке — '+bytes+' байт. ':'')+
      'Для нового снимка перезапустите просмотрщик.')
  }
  function stopSnapshot(message){
    paused=true
    selected=-1
    pages.clear()
    snapshotNotice()
    pause.hidden=true
    show(message)
  }
  let painted=-1
  const partialJump=bindJump('page-',pages.count,i=>{
    selected=i
    show($('page-phase').textContent)
    $('page-event-no').focus()
  })
  function show(message){
    if($('page-phase').textContent!==message)put('page-phase',message)
    panel.hidden=false
    $('app').classList.add('reading-pages')
    put('mode',frozen?'Снимок':paused?'Пауза':'Чтение')
    const count=pages.count()
    put('page-count',count?'Загружено событий: '+count+' · история неполная':'Полная история пока недоступна')
    for(const name of ['page-prev','page-next','page-tail','page-event-jump','page-current','page-detail'])$(name).hidden=!count
    if(!count){
      partialJump.clear()
      painted=-1
      $('page-detail').replaceChildren()
      put('page-code','')
      put('page-index','')
      return
    }
    const i=selected<0?count-1:selected
    const event=pages.event(i)
    $('page-prev').disabled=i===0
    $('page-next').disabled=i===count-1
    $('page-tail').disabled=selected<0
    if(painted===i)return
    painted=i
    put('page-index','№'+(i+1))
    const diagnosis=diagnosisTools.partial(event,i)
    put('page-code',diagnosis.record.code||'Код не распознан')
    const detail=$('page-detail')
    detail.replaceChildren()
    diagnosisTools.paintPartial(detail,diagnosis)
  }
  function move(delta){
    selected=delta===0?-1:(selected<0?pages.count()-1:selected)+delta
    show($('page-phase').textContent)
  }
  $('page-prev').onclick=()=>move(-1)
  $('page-next').onclick=()=>move(1)
  $('page-tail').onclick=()=>move(0)
  pause.onclick=()=>{
    paused=!paused
    attempt++
    clearTimeout(timer)
    request?.abort()
    put('page-pause',paused?'Продолжить':'Приостановить')
    show(paused?'Загрузка приостановлена':'Чтение истории')
    if(!paused){restarts=0;read()}
  }
  async function read(){
    if(disposed||paused)return
    const turn=++attempt,ticket=pages.ticket()
    request=new AbortController()
    let delay=1500
    try{
      const headers=ticket.token?{'X-Viewer-Page':ticket.token}:{}
      const signal=AbortSignal.any([request.signal,AbortSignal.timeout(25000)])
      const response=await fetch(frozen?'/snapshot':'/page',{headers,cache:'no-store',signal})
      if(disposed||turn!==attempt)return
      if(frozen&&response.status===413)return stopSnapshot('Снимок недоступен. Размер журнала превышает 160 МиБ.')
      if(response.status>=500)throw Error()
      const packet=response.status===200?await response.json().catch(()=>null):null
      if(disposed||turn!==attempt)return
      signal.throwIfAborted()
      const result=pages.receive(ticket,packet)
      if(frozen){
        if(result.kind==='clear')return stopSnapshot('Снимок недоступен. Привязка не подтверждена.')
        snapshotNotice()
      }
      if(result.kind==='partial'){
        partialJump.resetError()
        show('Чтение истории · итог ещё не проверен')
        delay=0
      }else if(result.kind==='full'){
        const focus=panel.contains(document.activeElement)
        const editing=focus&&$('page-event-jump').contains(document.activeElement)
        const draft=$('page-event-no').value
        partialJump.clear()
        $('app').classList.remove('reading-pages')
        panel.hidden=true
        $('page-detail').replaceChildren()
        deliver(result)
        complete=true
        restarts=0
        if(selected>=0)seek(selected)
        if(editing&&!$('event-jump').hidden){
          $('event-no').value=draft
          $('event-no').focus()
        }else if(focus)$('go-timeline').focus()
      }else if(result.kind==='unchanged'){
        connected()
      }else if(result.kind==='clear'){
        complete=false
        selected=-1
        deliver({kind:'full',model:null,revision:''})
        if(++restarts>=3){
          paused=true
          put('page-pause','Начать заново')
          show('Привязка не подтверждена после трёх попыток. Дождитесь стабильной версии журнала.')
        }else show('Привязка не подтверждена · читаем заново')
      }
    }catch{
      if(disposed||turn!==attempt)return
      if(frozen){
        paused=true
        put('page-pause','Повторить')
        show('Нет ответа. Повторите запрос для этой порции.')
      }else if(complete)put('mode','Обрыв · повтор')
      else show('Нет ответа · повторяем запрос')
    }finally{
      if(turn===attempt&&!disposed){
        request=undefined
        if(!paused&&!(frozen&&complete))timer=setTimeout(read,delay)
      }
    }
  }
  snapshotNotice()
  show('Чтение истории')
  read()
}
if(live){
  if(frozen||location.pathname==='/paged')openPages()
  else subscribe()
}

// The offline generator supplies only public names and verified expected answers.
function mountSimulationPanel(){
  const data=document.getElementById('simulation-cases')
  if(!data||live||!model)return
  const history=!!model.history
  if(history&&!data.dataset.key)return
  const examples=JSON.parse(data.textContent)
  const render=(target,variants)=>mountBranches(target,variants,(id,focus)=>{
    if(history&&!focus)return
    if(focus&&chart?.focusNode?.(id))return
    const node=[...viewport.querySelectorAll('[data-kind=node]')].find(el=>el.dataset.id===id)
    node?.dispatchEvent(new MouseEvent('click',{bubbles:true}))
    if(focus)node?.focus()
  },id=>{
    const edge=()=>[...viewport.querySelectorAll('[data-kind=edge]')].find(el=>el.dataset.id===id)
    if(!edge())return null
    return ()=>{
      const link=edge()
      if(!link)return
      if(link.getAttribute('aria-pressed')!=='true')link.dispatchEvent(new MouseEvent('click',{bubbles:true}))
      else {state.select({kind:'edge',id});journal=false;$('info').click()}
      const heading=$('detail').querySelector('.edge-summary h2')
      if(heading){heading.tabIndex=-1;heading.focus()}
    }
  })
  if(history){
    const panel=$('continuation'),jump=$('fork-jump'),open=$('fork-open'),close=$('fork-close'),box=$('fork-editor')
    const points=examples||[]
    const choices=document.createElement('select')
    choices.setAttribute('aria-label','Проверенные точки продолжения')
    choices.hidden=points.length<2
    for(const i of points){
      const record=events()[i].record
      add(choices,'option','№'+(i+1)+' · шаг '+record.step+' · '+record.state).value=String(i)
    }
    jump.before(choices)
    let active=-1,epoch=0
    panel.hidden=false
    function clear(){
      epoch++
      active=-1
      box.replaceChildren()
    }
    refreshFork=()=>{
      if(active>=0&&active!==cursor)clear()
      const record=events()[cursor]?.record
      const available=points.includes(cursor)
      open.hidden=!available||active>=0
      close.hidden=active<0
      choices.hidden=points.length<2||active>=0
      if(points.length)choices.value=String(available?cursor:points.at(-1))
      jump.hidden=!points.length||active>=0||(available&&points.length===1)
      if(points.length===1)jump.textContent='К событию №'+(points[0]+1)
      box.hidden=active<0
      put('fork-note',examples===null?'Не удалось сверить пересчёт истории со снимком. Причина выбора неизвестна.':
        available?'Событие №'+(cursor+1)+' · шаг '+record.step+' · '+record.state+' · версия '+model.meta.revision+
        '. Состояние восстановлено по журналу. Итог пересчёта совпал с сохранённым снимком.':
        points.length?'Для этого события нет проверенной точки продолжения. Выберите сохранение до завершения.':
        'В журнале нет сохранения, из которого можно продолжить расчёт.')
    }
    jump.onclick=()=>{seek(Number(choices.value));open.focus()}
    close.onclick=()=>{clear();seek(cursor);open.focus()}
    open.onclick=async()=>{
      playback.stop()
      active=cursor
      const ticket=++epoch
      refreshFork()
      close.focus()
      try{
        const {mountEditor}=await import('/rehearsal-editor.mjs')
        if(ticket!==epoch)return
        mountEditor(box,data.dataset.key,(target,variants)=>{
          if(ticket===epoch)render(target,variants)
        },{index:cursor,step:events()[cursor].record.step,valid:()=>ticket===epoch})
      }catch{
        if(ticket===epoch)add(box,'p','Не удалось открыть редактор. Вернитесь к истории и повторите.')
      }
    }
    refreshFork()
    return
  }
  const box=add($('overview-panel'),'section','','simulation')
  navigation.before(box)
  overviewTitle.textContent='Что если…'
  overviewText.textContent='Выберите входные данные. Шаги вычислены Алулой заранее, внешние действия не выполнялись.'
  if(!data.dataset.key)return render(box,examples)
  overviewText.textContent='Каждый вариант рассчитан с начала на одной копии машины. Запросы показаны как план, внешние действия не выполняются.'
  import('/rehearsal-editor.mjs').then(({mountEditor})=>mountEditor(box,data.dataset.key,render))
    .catch(()=>add(box,'p','Не удалось загрузить редактор. Откройте страницу заново.'))
}
mountSimulationPanel()
