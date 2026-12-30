// Only a separately pinned host report can attest a boundary. A fixture always shows gaps. The
// host replaces the scheme from versionAt(). Only what the projection states is shown: a segment
// without a tree keeps its events and says the lines are not bound. Source strings reach the page
// through textContent only. paintVersions(root,model,cursor,seek) touches nothing but root.
// at()/paint() stay inside the closure: embedded in the shared module scope with other viewer
// parts, only versionTools and the two exported names are visible to the host.
function migrationBoundary(model,index){
  const m=model?.migration
  const sha=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
  if(!m)return 'gap'
  if(!sha(m.report_sha256))return 'invalid'
  if(m.status==='gap'&&m.receipt_sha256==null)return 'gap'
  if(m.status!=='attested'||!sha(m.receipt_sha256))return 'invalid'
  return index>0&&versionAt(model,index-1)&&versionAt(model,index)?.start===index?'attested':'gap'
}
const versionTools=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const list=v=>Array.isArray(v)?v:[]
const stateOf=e=>{const r=obj(obj(e).record),s=r.state??obj(e).state;return typeof s==='string'&&s?s:''}
const label=(v,fallback)=>{const s=typeof v==='string'?v.trim():'';return s||fallback}
const here=(cursor,n)=>Number.isSafeInteger(cursor)&&cursor>=0&&cursor<n

// A version owns every event from its start up to the next boundary, the tail included.
// Journal order of versions: valid starts only, ascending. Positions nobody claims stay a gap.
// Two records claiming one start are not a confirmed binding, so that start becomes a gap too.
function layout(model){
  const events=list(obj(obj(model).history).events)
  const found=new Map()
  for(const v of list(obj(model).versions)){
    const start=obj(v).start
    if(!Number.isSafeInteger(start)||start<0||start>=events.length)continue
    found.set(start,found.has(start)?null:v)
  }
  const starts=[...found.keys()].sort((a,b)=>a-b)
  const out=[]
  if(events.length&&starts[0]!==0)starts.unshift(0)
  for(const [i,from] of starts.entries()){
    const version=found.get(from)
    const to=(starts[i+1]??events.length)-1
    if(version)out.push({kind:'version',from,to,version})
    else if(out.at(-1)?.kind==='gap')out.at(-1).to=to
    else out.push({kind:'gap',from,to})
  }
  return {events,out}
}

function at(model,cursor){
  const {events,out}=layout(model)
  if(!here(cursor,events.length))return null
  const seg=out.find(s=>cursor>=s.from&&cursor<=s.to)
  return seg?.kind==='version'?seg.version:null
}

// Everything the track shows except the cursor marks: [term, value, note for visit titles].
function factsOf(seg){
  const range='события №'+(seg.from+1)+'–№'+(seg.to+1)
  if(seg.kind==='gap')return [['Участок',range+'. События показаны из журнала, строки не привязаны ни к одному дереву.',' · версия не подтверждена']]
  const v=obj(seg.version),tree=obj(v.tree),hasTree=!!v.tree&&typeof v.tree==='object'
  return [
    ['Артефакт',label(v.artifact,'не указан'),''],
    ['Контракт',label(v.contract,'не указан'),''],
    ['Дерево',!v.tree?'отсутствует: события сохранены, строки к другой версии не привязаны':hasTree?'закреплено · состояний: '+(Array.isArray(tree.states)?tree.states.length:'неизвестно'):'неизвестного вида: строки не привязаны',hasTree?'':' · дерево отсутствует'],
    ['Участок',range,'']]
}

// Consecutive events of one state form a visit [state, first, last, entry]; returning to the state
// later counts as a new entry. Events without a state stay in their segment and are no visit.
function visitsOf(events,from,to){
  const out=[],seen=new Map()
  let s='',a=from
  const close=b=>{if(s)out.push([s,a,b,seen.get(s)])}
  for(let i=from;i<=to;i++){
    const cur=stateOf(events[i])
    if(cur===s)continue
    close(i-1)
    if(cur)seen.set(cur,(seen.get(cur)??0)+1)
    s=cur;a=i
  }
  close(to)
  return out
}

// The same plan for a new cursor means the same structure: only the cursor marks move and the
// focused button keeps its node. Any other change rebuilds the container.
function observed(events,seg){
  const seq=visitsOf(events,seg.from,seg.to).map(v=>v[0])
  let unnamed=0
  for(let i=seg.from;i<=seg.to;i++)if(!stateOf(events[i]))unnamed++
  const last=events[seg.to]
  return {seq,unnamed,last:label(obj(last).code,'')}
}
// Compare only the public projection, in rule order. A revision number alone
// cannot explain a different transition. Never infer equality of operands.
function rules(tree) {
  const values = []
  const ids = new Set()
  let ambiguous = false
  function group(prefix, rows) {
    for (const row of list(rows)) {
      if (!Number.isSafeInteger(row?.n)) { ambiguous = true; continue }
      const id = (prefix || 'end:' + row.state) + '#' + row.n
      if (ids.has(id)) ambiguous = true
      ids.add(id)
      const op = ['==','!=','<','<=','>','>=','&&','||','!','literal','other','else'].includes(row.guard)
        ? row.guard : ''
      const guard = op ? ' · условие ' + op : ''
      const restart = row.restart === true ? ' · перезапуск' : ''
      const target = label(row.to, 'цель не указана')
      values.push([id, label(row.event, '—') + ' → ' + target + guard + restart])
    }
  }
  group('common', tree.common)
  for (const state of list(tree.states)) {
    const name = label(state?.node?.name, '')
    if (!name) { ambiguous = true; continue }
    values.push(['Состояние ' + name, label(state.node.kind,'—') + ' · ' + label(state.node.party,'—')])
    group('accept:' + name, state.accept)
    group(name, state.rows)
  }
  group('', tree.ends)
  return ambiguous ? null : values
}

function comparison(prev, next, events) {
  const left = prev.version?.tree, right = next.version?.tree
  if (prev.kind !== 'version' || next.kind !== 'version') return {gap:'gap'}
  const sides = 'до и после события №' + (next.from + 1)
  if (!left || !right) return {gap: !left && !right ? 'both' : 'one', sides}
  const rows = []
  const a = rules(left), b = rules(right)
  if (!a || !b) {
    rows.push(['Определение', 'Нельзя однозначно определить строки схемы'])
  } else {
    let i = 0
    while (i < a.length && i < b.length && a[i][0] === b[i][0] && a[i][1] === b[i][1]) i++
    const describe = row => row ? row.join(' · ') : 'Нет строки в этой позиции'
    if (left.meta?.initial !== right.meta?.initial)
      rows.push(['Начало', label(left.meta?.initial,'—') + ' → ' + label(right.meta?.initial,'—')])
    if (i < a.length || i < b.length) {
      rows.push(['До границы', describe(a[i])], ['После границы', describe(b[i])])
    } else {
      rows.push(['Определение', 'В показанных строках различий не найдено'])
    }
    rows.push(['Ограничение', 'Значения условий и параметры действий в схеме скрыты.'])
  }
  const old = observed(events, prev), current = observed(events, next)
  let k = 0
  while (k < old.seq.length && k < current.seq.length && old.seq[k] === current.seq[k]) k++
  const observedText = k < old.seq.length || k < current.seq.length
    ? 'Вход №' + (k + 1) + ' · ' + (old.seq[k] || 'нет записи') + ' → ' + (current.seq[k] || 'нет записи')
    : 'В показанных входах в состояния различий не найдено'
  rows.push(['Наблюдение', observedText + '. Участки истории могли получить разные входные данные.'])
  if (old.last !== current.last)
    rows.push(['Последнее событие', (old.last || '—') + ' → ' + (current.last || '—')])
  return {rows, gap: old.unnamed || current.unnamed ? 'stateless' : 'none',
    stateless:[old.unnamed,current.unnamed], sides}
}

const painted=new WeakMap()
const visitName=v=>v[0]+' · вход '+v[3]+(v[2]>v[1]?' · №'+(v[1]+1)+'–№'+(v[2]+1):' · №'+(v[1]+1))

// The comparison of neighbouring versions follows the segments in reading order.
function paintComparison(root,plan,el,style){
  if(!plan.some(s=>s.cmp))return
    // Two confirmed neighbours compared at their boundary; a neighbour that is a gap says so.
    const box=el(root,'section','','vx-cmp')
    style(box,{margin:'8px 0 0',padding:'8px',border:'1px solid currentColor',overflowWrap:'anywhere'})
    style(el(box,'p','Сравнение версий на границе','vx-cmp-title'),{margin:'0',fontWeight:'700'})
    for(const seg of plan){
      if(!seg.cmp)continue
      if(seg.cmp.gap==='both'||seg.cmp.gap==='one'||seg.cmp.gap==='gap'){
        style(el(box,'p',seg.cmp.gap==='both'?'Граница с '+seg.cmp.sides+': дерево отсутствует с обеих сторон, сравнить определения нельзя.':seg.cmp.gap==='one'?'Граница с '+seg.cmp.sides+': дерево отсутствует с одной стороны, сравнить определения нельзя.':'Перед событием №'+(seg.from+1)+' участок не подтверждён: сравнение с ним невозможно.','vx-cmp-gap'),{margin:'4px 0',fontWeight:'700'})
        continue
      }
      style(el(box,'p','До события №'+seg.from+' и с события №'+(seg.from+1)+' · '+seg.cmp.sides,'vx-cmp-head'),{margin:'4px 0 0'})
      const dl=el(box,'dl','','vx-cmp-facts')
      style(dl,{margin:'2px 0',fontSize:'13px'})
      seg.cmp.rows.forEach(([term,value])=>{
        const pair=el(dl,'div','','vx-cmp-fact')
        style(pair,{display:'flex',flexWrap:'wrap',gap:'6px'})
        el(pair,'dt',term).style.fontWeight='700'
        el(pair,'dd',value,term==='Определение'?'vx-cmp-def':term==='Условия строк'?'vx-cmp-rows':'vx-cmp-seen').style.margin='0'
      })
      if(seg.cmp.gap==='stateless')style(el(box,'p','События без состояния не входят в наблюдение: до границы '+seg.cmp.stateless[0]+', после '+seg.cmp.stateless[1]+'.','vx-cmp-gap'),{margin:'4px 0'})
    }
}

function paint(root,model,cursor,seek){
  const doc=root.ownerDocument||document
  const el=(p,t,v='',cls)=>{
    const e=doc.createElement(t)
    if(v)e.textContent=v
    if(cls)e.className=cls
    p.append(e)
    return e
  }
  const style=(e,rules)=>{for(const [k,v] of Object.entries(rules))e.style[k]=v}
  const {events,out}=layout(model)
  const versions=list(obj(model).versions).filter(v=>Number.isSafeInteger(obj(v).start))
  root.hidden=!versions.length
  if(!versions.length){root.replaceChildren();painted.delete(root);return}
  const inside=(a,b)=>here(cursor,events.length)&&cursor>=a&&cursor<=b
  const plan=out.map((seg,i)=>({kind:seg.kind,bound:i>0,from:seg.from,to:seg.to,
    facts:factsOf(seg),visits:visitsOf(events,seg.from,seg.to),
    cmp:i>0?comparison(out[i-1],seg,events,seg.from):null}))
  // A report is pinned by its hash; without one nothing can attest. The receipt needs its own.
  const migration=obj(obj(model).migration)
  const proof=migrationBoundary(model,plan[1]?.from)
  const key=JSON.stringify([events.length>0,plan,migration])

  if(painted.get(root)===key){
    const boxes=[...root.getElementsByClassName('vx-seg')],buttons=[...root.getElementsByClassName('vx-go')]
    let n=0
    plan.forEach((seg,i)=>{
      const active=inside(seg.from,seg.to)
      if(seg.kind==='version'){
        if(active)boxes[i].setAttribute('data-active','true');else boxes[i].removeAttribute('data-active')
        boxes[i].getElementsByClassName('vx-range')[0].textContent=seg.facts[3][1]+(active?' · курсор здесь':'')
      }
      for(const v of seg.visits){
      const b=buttons[n++],current=inside(v[1],v[2])
      b.textContent=(current?'● ':'◇ ')+visitName(v)
      if(current)b.setAttribute('aria-current','step');else b.removeAttribute('aria-current')
      b.onclick=()=>seek(v[1])
      }
    })
    return
  }
  root.replaceChildren()
  painted.set(root,key)

  const notes={fontSize:'13px',overflowWrap:'anywhere'}
  const listStyle={listStyle:'none',margin:'6px 0 0',padding:'0',display:'flex',flexWrap:'wrap',gap:'6px'}
  const itemStyle={minWidth:'0',maxWidth:'100%'}
  const goStyle={minHeight:'44px',minWidth:'0',maxWidth:'100%',overflowWrap:'anywhere',textAlign:'left'}
  el(root,'p','Версии сценария','vx-title').style.fontWeight='700'
  // The migration object is always present here: an empty one names the source as the fixture.
  if(Object.keys(migration).length){
    style(el(root,'p','Закреплённый отчёт migration-evidence · SHA256 '+(typeof migration.report_sha256==='string'&&/^[0-9a-f]{64}$/.test(migration.report_sha256)?migration.report_sha256:'не указан'),'vx-note'),notes)
    if(proof==='invalid')el(root,'p','Некорректное свидетельство переноса','vx-note')
    if(proof==='attested')style(el(root,'p','Квитанция хозяина · SHA256 '+migration.receipt_sha256,'vx-note'),notes)
  }else style(el(root,'p',events.length
    ?'Внешняя фикстура. Каждый участок относится к событиям своей версии. Вход в состояние считается заново при каждом возвращении; повторный вход не стирает предыдущий.'
    :'Внешняя фикстура. Событий в истории нет: участки версий не построены.','vx-note'),notes)
  const row=el(root,'div','','vx-row')
  style(row,{display:'flex',flexWrap:'wrap',gap:'8px',alignItems:'stretch'})
  plan.forEach(seg=>{
    // Nobody claims the start of a gap, so the migration has no boundary to attest there.
    if(seg.bound)style(el(row,'p',migrationBoundary(model,seg.from)==='attested'?'Перенос состояния засвидетельствован хозяином после события №'+seg.from+'.':'│ Разрыв · перенос состояния не подтверждён · до события №'+seg.from+' и с события №'+(seg.from+1)+'.','vx-bound'),
      {flexBasis:'100%',minWidth:'0',margin:'0',fontWeight:'700',borderTop:'2px solid currentColor',paddingTop:'6px',overflowWrap:'anywhere'})
    const box=el(row,'div','','vx-seg')
    style(box,{flex:'1 1 260px',minWidth:'0',padding:'8px',border:'1px solid currentColor',borderStyle:seg.kind==='version'?'solid':'dashed',overflowWrap:'anywhere'})
    const active=inside(seg.from,seg.to)
    if(seg.kind==='version'){
      if(active)box.setAttribute('data-active','true')
      style(el(box,'p','Версия · события №'+(seg.from+1)+'–№'+(seg.to+1),'vx-head'),{margin:'0',fontWeight:'700'})
    }else el(box,'p','Версия не подтверждена','vx-gap').style.fontWeight='700'
    const facts=el(box,'dl','','vx-facts')
    style(facts,{margin:'4px 0',fontSize:'13px'})
    seg.facts.forEach(([term,value,note],k)=>{
      const pair=el(facts,'div','','vx-fact')
      style(pair,{display:'flex',flexWrap:'wrap',gap:'6px'})
      el(pair,'dt',term).style.fontWeight='700'
      const dd=el(pair,'dd',k===3&&seg.kind==='version'&&active?value+' · курсор здесь':value,k===3?'vx-range':'')
      dd.style.margin='0'
    })
    const ul=el(box,'ul','','vx-visits')
    style(ul,listStyle)
    for(const v of seg.visits){
      const current=inside(v[1],v[2]),li=el(ul,'li'),b=el(li,'button',(current?'● ':'◇ ')+visitName(v),'vx-go')
      style(li,itemStyle)
      style(b,goStyle)
      b.title='№'+(v[1]+1)+' · '+v[0]+' · вход '+v[3]+(seg.facts[2]||seg.facts[0])[2]
      b.onclick=()=>seek(v[1])
      if(current)b.setAttribute('aria-current','step')
    }
    if(!seg.visits.length)style(el(box,'p','Входов в состояние в участке нет.','vx-note'),notes)
    })
  paintComparison(root,plan,el,style)
}
return {versionAt:at,paintVersions:paint}
})()
const {versionAt,paintVersions}=versionTools
export {versionAt,paintVersions}
