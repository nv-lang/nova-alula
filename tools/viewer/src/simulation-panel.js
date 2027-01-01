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
