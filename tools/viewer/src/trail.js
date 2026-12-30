// Trail of the selected event: the recorded event before, the selected one and the one after, in
// the order of the journal. Only what a record proves is shown: its state, step, time and code.
// Payloads, inputs and anything else a record may carry are never read. Source strings reach the
// page through textContent only. paintTrail(root,model,cursor,seek) touches nothing but root.
// A neighbour is shown only when versionAt() binds it to the version of the selected event, so the
// trail stops at every boundary of a version segment. paint()/update() stay inside the closure:
// embedded in the shared module scope with other viewer parts, only trailTools and the exported
// name are visible to the host.
const trailTools=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const list=v=>Array.isArray(v)?v:[]
const codes={machine_started:'Старт',instance_pinned:'Закрепление',event_accepted:'Событие принято',request_ordered:'Запрос заказан',
  request_sent:'Запрос отправлен',snapshot_ordered:'Снимок',engine_resumed:'Возобновление',machine_finished:'Финиш',request_closed:'Запрос закрыт'}
const codeName=c=>Object.hasOwn(codes,c)?codes[c]:(/^[a-z_]{1,40}$/.test(typeof c==='string'?c:'')?c:'событие без названия')
const text=(v,fallback)=>typeof v==='string'&&v.trim()?v:fallback
const whole=v=>Number.isSafeInteger(v)?v:null
const stateOf=e=>{const r=obj(obj(e).record);return text(r.state,text(obj(e).state,'—'))}
const stepOf=e=>{const s=whole(obj(obj(e).record).step);return s===null?'—':String(s)}
const stamp=e=>{const at=obj(obj(e).record).at;return Number.isSafeInteger(at)&&Math.abs(at)<=8.64e15?at:null}
const NONE='—'

function moment(at){
  const d=new Date(at)
  return at===null||Number.isNaN(d.getTime())?NONE:d.toISOString().slice(0,23).replace('T',' ')+' UTC'
}
function span(ms){
  const abs=Math.abs(ms)
  if(abs<1000)return abs+' мс'
  if(abs<60000)return (abs/1000).toFixed(2).replace('.',',')+' с'
  const seconds=Math.round(abs/1000)
  return Math.floor(seconds/60)+' мин '+seconds%60+' с'
}
// Difference to the selected event: only when both records carry a stamp.
function between(selected,other){
  const a=stamp(selected),b=stamp(other)
  if(a===null||b===null)return NONE
  if(a===b)return 'в тот же момент'
  return b<a?'на '+span(a-b)+' раньше':'на '+span(b-a)+' позже'
}

const roles=['Предыдущее событие','Выбранное событие','Следующее событие']
const roleClass=['tr-slot--prev','tr-slot--current','tr-slot--next']
// What a repaint keeps: the structure follows the history and the versions, the rest is text.
const saved=new WeakMap()

function paint(root,model,cursor,seek){
  const doc=root.ownerDocument||document
  const el=(p,t,v='',cls='')=>{
    const e=doc.createElement(t)
    if(cls)e.className=cls
    if(v)e.textContent=v
    p.append(e)
    return e
  }
  const events=list(obj(obj(model).history).events),versions=list(obj(model).versions),n=events.length
  if(!n){root.hidden=true;root.replaceChildren();saved.delete(root);return}
  root.hidden=false
  let slots=saved.get(root)
  if(!slots||slots.events!==events||slots.versions!==model.versions){
    root.replaceChildren()
    el(root,'p','Соседние события выбранного','tr-title')
    const ul=el(root,'ol','','tr-list')
    slots={events,versions:model.versions,ul,items:roles.map((role,k)=>{
      const li=el(ul,'li','','tr-slot '+roleClass[k])
      const head=el(li,'p',role,'tr-head'),go=k===1?null:el(li,'button','','tr-go')
      const current=k===1?el(li,'p','','tr-current'):null
      return {role,li,go,current,head,state:el(li,'p','','tr-state'),
        time:el(li,'p','','tr-time'),code:el(li,'p','','tr-code')}
    }),note:el(root,'p','','tr-note'),version:el(root,'p','','tr-version')}
    saved.set(root,slots)
  }
  // From here on nothing is created or removed: the focused button keeps its node.
  const here=Number.isSafeInteger(cursor)&&cursor>=0&&cursor<n
  const one=!versions.length
  const v=versionAt(model,cursor)
  // Without versions the whole history is one segment; otherwise a neighbour must be bound to the
  // same version as the selected event. An unconfirmed position proves no neighbour.
  const bound=i=>{
    if(i<0||i>=n)return 'history'
    if(one)return null
    return v&&versionAt(model,i)===v?null:'segment'
  }
  const order=i=>'Событие №'+(i+1)+' из '+n+(v?' · в участке №'+(i-v.start+1):'')+' · индекс '+i
  const put=(e,label,value)=>{e.textContent=label+': '+value}
  const hidden=(item,why)=>{item.li.hidden=true;if(item.go)item.go.onclick=null;if(why)item.head.textContent=why}
  const show=(item,i,selected)=>{
    const e=events[i]
    item.li.hidden=false
    item.head.textContent=item.role
    const lead=item.go||item.current
    lead.textContent=order(i)
    if(item.go){lead.title='Перейти к событию №'+(i+1);lead.setAttribute('data-index',String(i));lead.onclick=()=>seek(i)}
    else lead.setAttribute('aria-current','step')
    put(item.state,'Состояние',stateOf(e))
    const gap=i===cursor||!selected?NONE:between(selected,e)
    put(item.time,'Время',moment(stamp(e))+(gap===NONE?'':' · '+gap))
    put(item.code,'Код',codeName(e.code)+' · шаг '+stepOf(e))
  }
  // The selected event is the anchor; a missing anchor leaves no trail.
  if(!here){
    slots.items.forEach(item=>hidden(item))
    slots.items[1].li.hidden=false
    slots.items[1].head.textContent=roles[1]
    slots.items[1].current.textContent=n?'Событие не выбрано':''
    slots.items[1].state.textContent=slots.items[1].time.textContent=slots.items[1].code.textContent=''
    slots.version.textContent=''
    slots.note.textContent='Курсор вне истории: событие не выбрано.'
    return
  }
  const selected=events[cursor]
  const middle=slots.items[1]
  middle.k=1;middle.role=roles[1]
  show(middle,cursor,null)
  ;[cursor-1,cursor+1].forEach((i,k)=>{
    const item=slots.items[k===0?0:2]
    item.k=k===0?0:2;item.role=roles[item.k]
    const why=bound(i)
    if(why)hidden(item,why==='history'?(i<0?'Начало истории: предыдущего события нет':'История заканчивается на событии №'+n):'Событие №'+(i+1)+' относится к другому участку')
    else show(item,i,selected)
  })
  slots.version.textContent=one
    ?'История не разделена на версии: соседние события берутся из всей истории.'
    :v?'Участок версии · артефакт '+(text(v.artifact,'не указан'))+' · с события №'+(v.start+1)
      :'Версия выбранного события не подтверждена: соседи не привязаны к тому же участку и не показаны.'
  slots.note.textContent=''
}
return {paintTrail:paint}
})()
const {paintTrail}=trailTools
export {paintTrail}
