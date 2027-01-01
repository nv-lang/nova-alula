// Waits of requests in the received history. Pure analysis of model.history.events, where an
// event row is {code, record:{at, step, state, request}}: analyze(model) reads nothing else and
// returns numbers and event places. paint(root,model,seek) draws one panel into root through
// textContent only; a click calls seek(absolute 0-based index of the event).
// A cycle is one request of one version segment: ordered → first sent → closed, each later mark
// not earlier in time. Its waits are two differences of record.at: before the send (ordered → sent)
// and after the send (sent → closed). They are distances between journal marks of one run, not the
// time of any party, and cycles that overlap are never added up. A cycle with a caveat is shown
// with its caveat and keeps out of the top and the comparison. A second order before the close,
// a mark without an order, a close without a send and an unclosed request are named as such and
// never given a duration. A missing or decreasing mark leaves its wait undefined; zero is a wait.
// at()/paint() stay inside the closure: embedded in the shared module scope with other viewer
// parts, only waitTools and the exported name are visible to the host. One pass over the events,
// DOM and memory bounded by the number of requests.
const waitTools=(()=>{
const obj=v=>v&&typeof v==='object'?v:{}
const list=v=>Array.isArray(v)?v:[]
const stamp=r=>Number.isSafeInteger(r?.at)&&Math.abs(r.at)<=8.64e15?r.at:null
const word=v=>typeof v==='string'&&v?v:''
const TOP=5
const acts={request_ordered:'order',request_sent:'send',request_repeated:'resend',request_closed:'close'}
const reasonText={
  reorder:'заказ повторён до закрытия: отправка может относиться к любому из заказов',
  repeats:'запрос отправлен более одного раза',
  unstamped:'нет отметки времени, задержка не определена',
  decreasing:'отметка времени убывает, задержка не определена',
  unsent:'закрыт без отправки: задержек нет'}
const reasonOrder=['reorder','repeats','unstamped','decreasing','unsent']

function plural(n,[one,few,many]){
  const m=n%10,h=n%100
  return m===1&&h!==11?one:m>=2&&m<=4&&(h<12||h>14)?few:many
}
function span(ms){
  if(ms===null||ms===undefined)return 'не определена'
  if(ms<1000)return ms+' мс'
  if(ms<60000)return (ms/1000).toFixed(2).replace('.',',')+' с'
  return Math.floor(Math.round(ms/1000)/60)+' мин '+Math.round(ms/1000)%60+' с'
}

// Same layout as versions.js: a version owns its start up to the next valid start; an unclaimed
// or twice claimed start is a gap, neighbouring gaps are one segment. A request id means one
// request inside its segment only.
function layout(model){
  const events=list(obj(obj(model).history).events),owner=new Int32Array(events.length)
  const found=new Map()
  for(const v of list(obj(model).versions)){
    const start=obj(v).start
    if(!Number.isSafeInteger(start)||start<0||start>=events.length)continue
    found.set(start,found.has(start)?null:v)
  }
  const starts=[...found.keys()].sort((a,b)=>a-b)
  if(events.length&&starts[0]!==0)starts.unshift(0)
  for(const [k,from] of starts.entries())owner.fill(list(model.versions).length&&!found.get(from)?-1:k,from,(starts[k+1]??events.length))
  return {events,owner,loaded:Array.isArray(obj(obj(model).history).events)}
}

function analyze(model){
  const out={loaded:false,total:0,requests:0,clean:0,cycles:[],open:[],broken:[],
    issues:{reorder:0,repeats:0,skips:0,unstamped:0,decreasing:0},top:{before:[],after:[]},compare:null}
  const {events,owner,loaded}=layout(model)
  out.loaded=loaded
  out.total=events.length
  if(!loaded)return out
  const live=new Map(),all=[]
  const debt=new Map()
  let segment=-1
  const drop=a=>{live.get(a.seg).delete(a.id);out.broken.push(a)}
  // Both marks must be usable and not decreasing for the wait between them to exist.
  const between=(from,at,a,reason)=>{
    if(at===null||from.at===null){a.reasons.unstamped=true;return null}
    if(at<from.at){a.reasons.decreasing=true;out.issues.decreasing++;return null}
    return at-from.at
  }
  events.forEach((e,i)=>{
    const r=obj(obj(e).record),id=word(r.request),act=acts[obj(e).code]
    if(!id.trim()||!Object.hasOwn(acts,e.code))return
    const at=stamp(r),seg=owner[i]
    if(seg<0){out.gaps=(out.gaps||0)+1;return}
    if(at===null)out.issues.unstamped++
    if(!live.has(seg))live.set(seg,new Map())
    const ids=live.get(seg),a=ids.get(id)
    if(segment!==seg){debt.clear();segment=seg}
    const depth=debt.get(id)||0
    if(act==='order'){
      debt.set(id,depth+1)
      // The open attempt is not bound to the new order: it is reported, the new one starts apart.
      if(depth)out.issues.reorder++
      if(a){a.reasons.reorder=true;drop(a)}
      const n={seg,id,stage:1,o:{i,at},s:null,c:null,before:null,after:null,reasons:{reorder:depth>0,unstamped:at===null}}
      all.push(n)
      ids.set(id,n)
      return
    }
    if(act==='close'&&depth)debt.set(id,depth-1)
    if(a&&at===null)a.reasons.unstamped=true
    // A mark without an open order of the same request is bound to nothing.
    if(!a){out.issues.skips++;return}
    if(act==='close'){
      if(a.stage===2){a.after=between(a.s,at,a);a.kind='cycle'}
      else{a.reasons.unsent=true;a.kind='unsent'}
      a.c={i,at}
      ids.delete(id)
      out.cycles.push(a)
      return
    }
    // A send mark after a send, or a resend mark without a recorded first send, is several sends.
    if(a.stage===2||(a.reasons.repeats&&act==='resend')){a.reasons.repeats=true;out.issues.repeats++;return}
    if(act==='resend'){a.reasons.repeats=true;out.issues.repeats++}
    // The send of a repeated order may belong to either order: its wait before the send is undefined.
    a.before=a.reasons.reorder?null:between(a.o,at,a)
    a.s={i,at}
    a.stage=2
  })
  // What is left has no close in the received history: open, unless its own sequence is damaged.
  for(const ids of live.values())for(const a of ids.values()){a.kind=Object.values(a.reasons).some(Boolean)?'damaged':'open';out.open.push(a)}
  all.forEach((a,k)=>{a.n=k+1;a.reasons=reasonOrder.filter(r=>a.reasons[r]);if(a.reasons.length)a.before=a.after=null})
  // The top keeps at most TOP clean cycles by their wait; ties keep the earlier cycle.
  const top=(key,val,cycle)=>{
    const row=out.top[key]
    let k=row.length
    while(k>0&&val>row[k-1].val)k--
    if(k<TOP){row.splice(k,0,{val,cycle});if(row.length>TOP)row.pop()}
  }
  const cmp={count:0,afterLonger:0,beforeLonger:0,equal:0,maxBefore:null,maxAfter:null}
  for(const a of out.cycles){
    if(a.kind!=='cycle'||a.reasons.length||a.before===null||a.after===null)continue
    out.clean++
    cmp.count++
    if(a.after>a.before)cmp.afterLonger++
    else if(a.after<a.before)cmp.beforeLonger++
    else cmp.equal++
    cmp.maxBefore=cmp.maxBefore===null?a.before:Math.max(cmp.maxBefore,a.before)
    cmp.maxAfter=cmp.maxAfter===null?a.after:Math.max(cmp.maxAfter,a.after)
    top('before',a.before,a)
    top('after',a.after,a)
  }
  out.requests=all.length
  out.compare=cmp
  return out
}

function paint(root,model,seek){
  const doc=root.ownerDocument||document
  const el=(p,t,v='',cls)=>{
    const e=doc.createElement(t)
    if(v)e.textContent=v
    if(cls)e.className=cls
    p.append(e)
    return e
  }
  const num=i=>'№'+(i+1)
  // A row of one request: what is known about it and a way to its first and last known event.
  const row=(box,text,first,last,what,kind)=>{
    const li=el(box,'li','','wt-item'),line=el(li,'p',text,'wt-line')
    li.dataset.kind=kind
    li.dataset.first=String(first)
    li.dataset.last=String(last)
    const go=(name,i)=>{
      if(typeof seek!=='function')return
      const b=el(li,'button',name,'wt-go')
      b.dataset.index=String(i)
      b.title='Перейти к '+(name==='Конец'?'концу':what)+': событие '+num(i)
      b.setAttribute('aria-label',b.title)
      b.onclick=()=>seek(i)
    }
    go('Начало',first)
    if(last!==first)go('Конец',last)
  }
  const section=(name,count,cls)=>{const s=el(root,'section','','wt-part '+(cls||'wt-top'));el(s,'p',name+(count>TOP?' · показано первые '+TOP+' из '+count:''),'wt-head');return s}
  const list=(box,items,draw)=>{
    const ul=el(box,'ul','','wt-list')
    for(const it of items)draw(ul,it)
  }

  root.replaceChildren()
  el(root,'p','Задержки запросов','wt-title')
  const a=analyze(model)
  if(!a.loaded){el(root,'p','История не загружена: задержки запросов не известны.','wt-note');return}
  if(!a.total){el(root,'p','Событий в истории нет.','wt-note');return}
  el(root,'p','Задержка до отправки — от заказа до первой отправки, после отправки — от первой отправки до закрытия, '+
    'по отметкам времени полученных записей. Это расстояния между записями одного запуска, а не время работы стороны. '+
    'Запросы могут идти одновременно: их задержки не складываются.','wt-note')
  if(a.gaps)el(root,'p','Нет однозначной версии для записей: '+a.gaps,'wt-gap')
  if(!a.requests&&!a.gaps&&!a.issues.skips){el(root,'p','Запросов в истории нет.','wt-note');return}
  el(root,'p','Запросов: '+a.requests+'. Полных циклов заказ → отправка → закрытие: '+a.cycles.filter(c=>c.kind==='cycle').length+
    ', из них без оговорок и с обеими задержками: '+a.clean+'.','wt-stats')
  if(a.open.length)el(root,'p','Не закрыто в полученной истории: '+a.open.length+' — без признаков повреждения '+
    a.open.filter(c=>c.kind==='open').length+', с повреждённой последовательностью '+a.open.filter(c=>c.kind==='damaged').length+
    '. Длительность незакрытого запроса не определена.','wt-open-note')
  const i=a.issues,problems=[]
  if(i.reorder)problems.push('повторный заказ до закрытия — '+i.reorder)
  if(i.repeats)problems.push('несколько отправок — '+i.repeats)
  if(i.skips)problems.push(i.skips+' '+plural(i.skips,['отметка','отметки','отметок'])+' отправки или закрытия без заказа: ни к чему не относятся')
  if(i.unstamped)problems.push(i.unstamped+' '+plural(i.unstamped,['отметка','отметки','отметок'])+' времени отсутствует или непригодна')
  if(i.decreasing)problems.push('время убывает — '+i.decreasing)
  if(problems.length)el(root,'p','Требует внимания: '+problems.join('; ')+'.','wt-issues')
  const c=a.compare
  if(!c.count)el(root,'p','Сравнить задержки не с чем: полных циклов без оговорок и с обеими отметками нет.','wt-compare')
  else el(root,'p','В '+c.count+' '+plural(c.count,['цикле','циклах','циклах'])+' без оговорок после отправки дольше — '+c.afterLonger+
    ', до отправки дольше — '+c.beforeLonger+(c.equal?', одинаково — '+c.equal:'')+'. Наибольшая задержка до отправки — '+span(c.maxBefore)+
    ', после отправки — '+span(c.maxAfter)+'.','wt-compare')
  const top=(key,name)=>{
    if(!a.top[key].length)return
    const box=section(name,a.top[key].length)
    list(box,a.top[key],(ul,{val,cycle})=>{
      const first=key==='before'?cycle.o.i:cycle.s.i
      const last=key==='before'?cycle.s.i:cycle.c.i
      row(ul,span(val)+' · запрос '+cycle.n+' · '+num(first)+' → '+num(last),first,last,'началу','clean')
    })
  }
  top('before','Самая долгая задержка до отправки')
  top('after','Самая долгая задержка после отправки')
  const flagged=a.cycles.filter(c=>c.kind!=='cycle'||c.reasons.length)
  if(flagged.length){
    const box=section('Циклы с оговорками: последовательность повреждена',flagged.length,'wt-flagged')
    list(box,flagged.slice(0,TOP),(ul,c)=>row(ul,'запрос '+c.n+' · '+num(c.o.i)+' → '+num(c.c.i)+' · '+c.reasons.map(r=>reasonText[r]).join('; ')+
      (c.kind==='cycle'?' · до отправки '+span(c.before)+' · после отправки '+span(c.after):''),c.o.i,c.c.i,'началу','flagged'))
  }
  if(a.broken.length){
    const box=section('Заказы, оставленные повторным заказом: последовательность повреждена',a.broken.length,'wt-broken')
    list(box,a.broken.slice(0,TOP),(ul,c)=>row(ul,'запрос '+c.n+' · '+num(c.o.i)+' · повторный заказ, привязка закрытия неоднозначна'+
      '',c.o.i,(c.s||c.o).i,'заказу','reorder'))
  }
  // An open request is confirmed only by a clean sequence: its marks exist and none contradicts another.
  const open=a.open.filter(c=>c.kind==='open'),damaged=a.open.filter(c=>c.kind==='damaged')
  if(open.length){
    const box=section('Открытые запросы: закрытие в полученной истории отсутствует',open.length,'wt-open')
    list(box,open.slice(0,TOP),(ul,c)=>row(ul,'запрос '+c.n+' · '+num(c.o.i)+' · '+(c.stage===1?'заказан и не отправлен':'отправлен и не закрыт · задержка до отправки '+span(c.before)),
      c.o.i,(c.s||c.o).i,'началу',c.stage===1?'open':'open-sent'))
  }
  if(damaged.length){
    const box=section('Не закрытые запросы с повреждённой последовательностью',damaged.length,'wt-open-damaged')
    list(box,damaged.slice(0,TOP),(ul,c)=>row(ul,'запрос '+c.n+' · '+num(c.o.i)+' · не закрыт · '+c.reasons.map(r=>reasonText[r]).join('; '),
      c.o.i,(c.s||c.o).i,'началу','open-damaged'))
  }
}
// span, plural and reasonText are shared with the delays of the run family (delays.js, family.js).
return {analyze,paint,span,plural,reasonText}
})()

// Refresh only on delivery or opening. A cursor movement must not rebuild the list.
function mountWaits(panel, seek) {
  const root = panel.querySelector('.wait-body')
  let current
  function render(reset) {
    const focused = root.contains(document.activeElement)
    const previous = focused && !reset ? document.activeElement.dataset.index : null
    root.replaceChildren()
    if (current && panel.open) waitTools.paint(root, current, seek)
    if (focused && !panel.hidden) {
      const match = previous && [...root.querySelectorAll('button')].find(b => b.dataset.index === previous)
      const target = match || panel.querySelector('summary')
      target.focus({preventScroll:true})
    }
  }
  panel.ontoggle = () => render(false)
  return (model, reset) => {
    current = model
    panel.hidden = !model
    render(reset)
  }
}

export {waitTools}
