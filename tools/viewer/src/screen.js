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
function seek(i){
  cursor=Math.min(events().length-1,Math.max(i,0))
  follow=false
  journal=false
  $('canvas').querySelector('svg')?.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))
  selection=null
  paint()
}
function segment(m,v){
  if(!m.versions?.length)return m
  if(!v)return {...m,history:null}
  const next=m.versions[m.versions.indexOf(v)+1]
  return {...m,history:{...m.history,events:m.history.events.slice(v.start,next?.start)}}
}
let selectedStart
function paint(){
  // Whatever a repaint removes takes focus with it; the end of paint() decides where that focus goes.
  const held=document.activeElement
  const h=model.history
  const v=versionAt(model,cursor)
  const tree=model.versions?.length?v?.tree:model
  const {meta,states,common,ends}=tree||{meta:{machine:model.meta.machine},states:[],common:[],ends:[]}
  if(selectedStart!==v?.start){
    chart?.destroy();chart=null;selection=null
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
  const confirmed=ev && cursor===events().length-1 && ev.step===h.step && ev.state===h.state &&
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
  if(!tree){
    routed=false
    $('canvas').replaceChildren()
    add($('canvas'),'p','Схема этой версии отсутствует. Доступны только события.')
  }else try{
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
  put('meta',!tree?'СХЕМА ОТСУТСТВУЕТ':'АЛУЛА '+meta.alula_version+'   /   РЕВИЗИЯ '+meta.revision)
  put('title',meta.machine)
  put('status',(h?'Шаг '+(ev?.step??h.step):'Старт')+' · '+active)
  put('note',!h?'Схема · история не загружена':confirmed&&proof.size?'Строки снимка · '+[...proof].join(' · '):'Выбранная строка для этого события неизвестна')
  function details(){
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
    if(!s.rows.length)add(area,'p','Нет исходящих переходов')
  }
  details()
  explain()
  displayTime()
  $('info').onclick=()=>{journal=false;details()}
  $('effects').onclick=()=>{journal=true;details()}
  const track=$('track')
  // The focused event button keeps its own event while the run is the same; it follows the cursor otherwise.
  const heldStep=!replaced&&track.contains(document.activeElement)?Number(document.activeElement.dataset.step):-1
  const keepFocus=heldStep>=0||(track.contains(document.activeElement)&&!replaced)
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
    if(n&&model.versions?.some(v=>v.start===n))add(track,'span',migrationBoundary(model,n)==='attested'?'Перенос · квитанция хозяина':'Разрыв · перенос не подтверждён','track-gap')
    const b=add(track,'button',record.state||'—',cursor===n?'chosen':'')
    add(b,'div','№'+(n+1)+' · '+(labels[code]||code))
    b.dataset.step=n
    b.onclick=()=>seek(n)
    if(n===cursor)b.setAttribute('aria-current','step')
  })
  const chosen=track.querySelector('.chosen')
  if(keepFocus)(heldStep>=0&&track.querySelector('[data-step="'+heldStep+'"]')||chosen)?.focus({preventScroll:true})
  if(chosen)track.scrollLeft=chosen.offsetLeft-(track.clientWidth-chosen.offsetWidth)/2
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
function receive(next){
  const key=JSON.stringify(next)
  const restored=$('mode').textContent==='Обрыв · повтор'
  if(restored)announce('Связь восстановлена',true)
  if(stamp!==key||restored)put('mode',live?'В эфире':'Автономно')
  if(stamp===key)return
  parts=[]
  const held=document.activeElement
  const latest=next&&segment(next,next.versions?.at(-1))
  const report=next?describeRun(latest):{title:'Источник недоступен',description:'Дождитесь подтверждения связи с экземпляром.'}
  overviewTitle.textContent=report.title
  const first=report.description.indexOf('. ')
  const boundary=next?.history?.events?.length?report.description.indexOf('. ',first+2):first
  overviewText.textContent=boundary<0?report.description:report.description.slice(0,boundary+1)
  moreText.textContent=boundary<0?'':report.description.slice(boundary+2)
  moreInfo.hidden=!moreText.textContent
  familyPanel.hidden=!next?.children?.length
  updateFamily(familyPanel.hidden?null:latest)
  if(!next){
    paintVersions(versionPanel,null,-1,seek);$('canvas').replaceChildren()
    chart?.destroy();chart=null;model=null;stamp=key;selection=null;journal=false
    xpKey=undefined;xpPrev=null;xp.change.textContent=''
    for(const k of ['detail','track','title','meta','caption','number','note'])$(k).replaceChildren()
    put('status','Нет подтверждённой привязки')
    explain()
    displayTime()
    for(const k of ['back','forward','follow','effects','info'])$(k).disabled=true
    if(held!==document.body&&!held.isConnected)openDoc.focus({preventScroll:true})
    announce('Показанный запуск недоступен. '+$('status').textContent)
    flush()
    return
  }
  for(const k of ['effects','info'])$(k).disabled=false
  const reset=!model||model.migration?.report_sha256!==next.migration?.report_sha256||model.history?.trace!==next.history?.trace||JSON.stringify(model.versions)!==JSON.stringify(next.versions)||model.history?.artifact!==next.history?.artifact||
    events().some((e,i)=>JSON.stringify(e)!==JSON.stringify(next.history?.events[i]))
  if(reset){
    chart?.destroy();chart=null;selection=null;follow=true
    // The report of the previous run is not a "previous report" of this one.
    // Another trace or another pinned report is another run; a changed tail of the same trace is not.
    if(model){
      journal=false
      xpKey=undefined;xpPrev=null;xp.change.textContent='';announce('Показанный запуск заменён другим');replaced=true
    }
  }
  const firstModel=!model
  model=next
  if(follow)cursor=events().length-1
  paint()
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
mountExplanation()
const overviewPanel=document.createElement('section')
overviewPanel.className='card overview-panel'
$('workspace').before(overviewPanel)
const overviewTitle=document.createElement('strong'),overviewText=document.createElement('p')
const openDoc=document.createElement('button'),pickDoc=document.createElement('input')
openDoc.textContent='Открыть файл машины'
pickDoc.type='file';pickDoc.accept='.md';pickDoc.hidden=true
openDoc.onclick=()=>pickDoc.click()
const moreInfo=document.createElement('details'),moreLabel=document.createElement('summary'),moreText=document.createElement('p')
moreLabel.textContent='Что подтверждено и чего мы не знаем'
moreInfo.append(moreLabel,moreText)
overviewPanel.append(overviewTitle,overviewText,moreInfo)
const navigation=document.createElement('nav')
navigation.setAttribute('aria-label','Разделы просмотра')
overviewPanel.append(navigation)
for(const [key,label] of [['workspace','Исполнение'],['timeline','История'],['xp','Диагностика']]){
 const jump=document.createElement('button')
 jump.textContent=label
 jump.onclick=()=>{
   const section=$(key)
   section.tabIndex=-1
   section.focus({preventScroll:true})
   section.scrollIntoView({block:'start'})
 }
 navigation.append(jump)
}
navigation.append(openDoc,pickDoc)
installFamily(navigation)
const versionPanel=add(overviewPanel,'section','','version-panel')
const familyPanel=add(overviewPanel,'section','','family-panel')
add(familyPanel,'p','Внешняя фикстура · связанные запуски текущей версии')
const updateFamily=mountRunFamily(add(familyPanel,'div',''))
const timePanel=add(overviewPanel,'details','','time-panel')
add(timePanel,'summary','Временная шкала')
const timeBody=add(timePanel,'section','')
function displayTime(){
  const focused=timeBody.contains(document.activeElement)
  timeBody.replaceChildren()
  if(!timePanel.open||!model)return
  const v=versionAt(model,cursor),offset=v?.start||0
  if(v)add(timeBody,'p','Время только выбранного участка. Нумерация внутри участка с №1.')
  mountTimeview(timeBody,segment(model,v),cursor-offset,i=>seek(i+offset))
  if(focused)timeBody.querySelector('[aria-current]')?.focus({preventScroll:true})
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
 if(!file)return
 dialog.showModal()
 const target=document.createElement('div');localDoc.replaceChildren(target)
 try{
 if(file.size>4194304){target.textContent='Файл больше 4 МиБ';return}
 const source=await file.text()
 if(target.isConnected)disposeDoc=mountReader(target,source,file.name)
 }catch{target.textContent='Не удалось прочитать файл'}
}
receive(initial)
async function poll(){
  try{
    const response=await fetch('/model',{cache:'no-store',signal:AbortSignal.timeout(6000)})
    if(!response.ok)throw Error()
    receive(await response.json())
  }catch{
    const broke=$('mode').textContent!=='Обрыв · повтор'
    put('mode','Обрыв · повтор')
    if(broke)announce('Связь с экземпляром прервана. Повтор запроса',true)
  }
  setTimeout(poll,400)
}
if(live)poll()
