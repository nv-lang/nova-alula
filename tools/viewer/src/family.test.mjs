import {executionForest,forestModels,mountRunFamily} from './family.js'
import {mountTimeview} from './timeview.js'
import assert from 'node:assert/strict'
import test from 'node:test'

function log(trace,...requests){
  return ['',...requests].map((request,step)=>JSON.stringify({trace,request,step,
    event:step?{code:'request_ordered'}:{code:'machine_started',params:{machine:'Probe',private:'NEVER_SHOW'}}
  })+'\n').join('')
}
test('association needs the whole trace and the exact opening',()=>{
  const [unrelated,parent]=executionForest([log('root/b'),log('root','a'),log('root/a/z'),log('root/a','z')])
  assert.equal(unrelated.children.length,0)
  assert.equal(parent.children[0].child.children.length,1)
  assert.equal(parent.children[0].step,1)
  assert(!JSON.stringify(parent).includes('NEVER_SHOW'))
})
test('reject mixed, duplicate, ambiguous and truncated evidence',()=>{
  for(const lines of [[log('x')+log('y')],[log('x'),log('x')],[log('x','a','a')],
    [log('x','a','a/b'),log('x/a','b'),log('x/a/b')],[log('x').trim()]])
    assert.throws(()=>executionForest(lines))
})

// A minimal document: text, children, attributes, focus. No markup is ever parsed.
class Node{
  constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.owner=null;this.attrs={};this.style={};this.dataset={};this.hidden=false;this.className='';this.id='';this.body=''}
  set textContent(v){this.replaceChildren();this.body=String(v)}
  get textContent(){return this.body+this.children.map(c=>c.textContent).join('')}
  append(...nodes){for(const n of nodes){if(n.owner)n.owner.children.splice(n.owner.children.indexOf(n),1);n.owner=this;this.children.push(n)}}
  replaceChildren(...nodes){for(const c of this.children)c.owner=null;this.children=[];this.body='';this.append(...nodes)}
  setAttribute(k,v){this.attrs[k]=String(v)} getAttribute(k){return this.attrs[k]??null}
  contains(n){for(let x=n;x;x=x.owner)if(x===this)return true;return false}
  focus(){document.activeElement=this}
}
globalThis.document={activeElement:null,createElement:tag=>new Node(tag)}
const frame=()=>{document.activeElement=null;return new Node('div')}
const all=root=>{const out=[];(function walk(n){out.push(n);n.children.forEach(walk)})(root);return out}
// Inline spans read as one line, as they do on the page.
const page=root=>all(root).map(n=>n.body+n.children.map(c=>c.tagName==='SPAN'?c.textContent:'\n'+c.textContent).join('')).join('\n')
const button=(root,part,cls='')=>all(root).find(n=>n.tagName==='BUTTON'&&n.className.includes(cls)&&n.textContent.includes(part))
// The last matching toggle or select button: the innermost run.
const toggle=(root,label)=>all(root).filter(n=>n.tagName==='BUTTON'&&n.className==='rf-toggle'&&n.body===label).at(-1)
const leaf=(root,name)=>all(root).filter(n=>n.tagName==='BUTTON'&&n.className==='rf-select'&&n.body.startsWith(name)).at(-1)
const line=(root,part)=>all(root).find(n=>n.tagName==='P'&&n.body.includes(part))
const count=(root,text)=>all(root).filter(n=>n.body===text).length

const hex=n=>n.repeat(64)
const ROOT=hex('a'),CHILD=hex('b'),OTHER=hex('c'),CHILD_ID=hex('d')
const ev=(code,step,extra={})=>({code,record:{step,state:'Run',at:1700000000000+step,...extra}})
const run=(trace,name,events,children=[])=>({meta:{machine:name},history:{trace,artifact:'art-'+name,events},children})
// The child id is an opaque identifier of the child trace; the link is request and step.
const link=(id,request,step,model)=>({id,request,step,model})
const rootEvents=()=>[ev('machine_started',0),ev('request_ordered',3,{request:'timer-1'}),ev('request_ordered',4,{request:'timer-2'}),ev('machine_finished',5)]
const childEvents=()=>[ev('machine_started',0),ev('request_closed',1,{request:'reply'})]
const family=()=>run(ROOT,'Parent',rootEvents(),[link(CHILD_ID,'timer-1',3,run(CHILD,'Child',childEvents())),link(hex('e'),'timer-2',4,null)])

test('live model: trace kept out of the page, root selected, children on request, nothing success-like',()=>{
  const stub=globalThis.mountTimeview,calls=[]
  globalThis.mountTimeview=(box,model,cursor)=>{calls.push({n:model.history.events.length,cursor});box.body='time';return{destroy(){calls.push('destroy')}}}
  try{
    const root=frame(),view=mountRunFamily(root)
    assert.equal(page(root).trim(),'','nothing is shown before the first delivery')
    view(family())
    for(const secret of [ROOT,CHILD,hex('e')]){
      assert.equal(page(root).includes(secret),false)
      assert.equal(all(root).some(n=>Object.values(n.attrs).includes(secret)),false)
    }
    assert.match(page(root),/Ключ запуска получен, в страницу не выводится/)
    assert.equal(button(root,'Parent','rf-select').attrs['aria-pressed'],'true')
    assert.equal(button(root,'▸ Потомки: 2','rf-toggle').attrs['aria-expanded'],'false')
    assert.equal(leaf(root,'Child'),undefined,'the child is not drawn in the tree before the request')
    assert.ok(button(root,'Child','rf-overview-select'),'the overview names every run before the request')
    assert.match(page(root),/Запуск «Parent» · потомков в модели: 2 · подтверждено историей: 1 · не доставлено: 1/)
    assert.doesNotMatch(page(root),/успешн|успеха|выполнено|заверш[её]н успешно/i)
    button(root,'▸ Потомки: 2','rf-toggle').onclick()
    const open=button(root,'▾ Потомки: 2','rf-toggle')
    assert.equal(open.attrs['aria-expanded'],'true')
    assert.ok(all(root).some(n=>n.id===open.attrs['aria-controls']&&n.tagName==='UL'))
    assert.ok(page(root).includes(CHILD_ID),'the model identifier of a child is shown with the link')
    assert.ok(line(root,'Родитель: шаг 4 · запрос timer-2'))
    assert.equal(count(root,'Журнал потомка не получен или не читается. Исход не известен.'),1)
    assert.equal(button(root,'Child','rf-select').attrs['aria-pressed'],'false')
    assert.match(leaf(root,'Child').owner.textContent,/нет записи о финише · событий: 2/)
    assert.equal(calls.at(-1).cursor,3)
    view.destroy()
    assert.equal(root.children.length,0)
    assert.equal(calls.filter(c=>c==='destroy').length,calls.filter(c=>c!=='destroy').length,'every mounted time view is released')
    root.append(new Node('p'))
    view(family())
    assert.equal(root.children.length,1,'update after destroy does nothing')
  }finally{globalThis.mountTimeview=stub}
})

test('selection, expansion and the chosen child event survive repeats, growth and redraws; another run clears them',()=>{
  const stub=globalThis.mountTimeview,cursors=[]
  globalThis.mountTimeview=(box,model,cursor)=>{cursors.push(cursor);return{destroy(){}}}
  try{
    const root=frame(),view=mountRunFamily(root)
    const first=family()
    view(first)
    button(root,'▸','rf-toggle').onclick()
    leaf(root,'Child').onclick()
    assert.equal(leaf(root,'Child').attrs['aria-pressed'],'true')
    assert.match(page(root),/Родители: шаг 3 · запрос timer-1/)
    const rowBefore=leaf(root,'Child'),runBefore=leaf(root,'Parent').owner,drawn=cursors.length
    view(first)
    assert.equal(leaf(root,'Child'),rowBefore,'a repeated delivery does not redraw')
    assert.equal(cursors.length,drawn)
    const reports=[],other=frame()
    const seen=mountRunFamily(other,{onSelect:s=>reports.push(s)})
    const model=family()
    model.children[0].model.history.events.push(ev('request_sent',2,{request:'reply'}))
    seen(model)
    button(other,'▸','rf-toggle').onclick()
    leaf(other,'Child').onclick()
    assert.equal(reports.at(-1).index,2)
    assert.equal(reports.at(-1).code,'request_sent')
    assert.equal(reports.at(-1).id,CHILD_ID)
    assert.equal(reports.at(-1).name,'Child')
    assert.equal(JSON.stringify(reports).includes(CHILD),false,'the trace is not reported')
    seen({...model})
    assert.equal(reports.length,1,'a repeat reports nothing')
    // Appended history after a break: same trace, longer prefix.
    const grown=family()
    grown.history.events.push(ev('request_ordered',6,{request:'timer-3'}))
    view(grown)
    assert.equal(leaf(root,'Child').attrs['aria-pressed'],'true')
    assert.equal(button(root,'▾','rf-toggle').attrs['aria-expanded'],'true')
    assert.notEqual(leaf(root,'Parent').owner,runBefore,'new history is drawn')
    assert.match(page(root),/не доставлено: 1/)
    assert.doesNotMatch(page(root),/сброшены/)
    // The same run with a rewritten history, state included, is not glued to the old one.
    const rewritten=family()
    rewritten.history.events[1].record.state='Other'
    view(rewritten)
    assert.equal(button(root,'▸ Потомки: 2','rf-toggle').attrs['aria-expanded'],'false')
    assert.equal(leaf(root,'Parent').attrs['aria-pressed'],'true')
    assert.match(page(root),/История запуска заменена/)
    // Another run: same shape, other trace.
    const next=family()
    next.history.trace=OTHER
    next.children[0].model.history.trace=hex('f')
    view(next)
    assert.equal(button(root,'▸ Потомки: 2','rf-toggle').attrs['aria-expanded'],'false')
    assert.match(page(root),/Смена запуска: выбор и раскрытие сброшены/)
    view(null)
    assert.equal(root.children[0].children[2].children.length,0,'the tree is released')
    assert.equal(root.children[0].children[3].children.length,0,'the details are released')
  }finally{globalThis.mountTimeview=stub}
})

test('the chosen child event is kept through a redraw of the tree',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=mountTimeview
  try{
    const root=frame(),view=mountRunFamily(root)
    view(family())
    button(root,'▸','rf-toggle').onclick()
    leaf(root,'Child').onclick()
    const marks=()=>all(root).filter(n=>n.tagName==='BUTTON'&&n.className==='tv-mark')
    marks()[0].onclick()
    assert.match(page(root),/Выбрано событие №1 из 2 · machine_started · шаг 0/)
    leaf(root,'Parent')           // the root keeps its own event
    assert.equal(leaf(root,'Parent').attrs['aria-pressed'],'false')
    leaf(root,'Parent').onclick() // another run becomes the selection at its latest event
    assert.match(page(root),/Выбрано событие №4 из 4 · machine_finished · шаг 5/)
    leaf(root,'Child').onclick()  // back to the child: its first event is still the one chosen
    assert.match(page(root),/Выбрано событие №1 из 2 · machine_started · шаг 0/)
    button(root,'▾','rf-toggle').onclick()
    button(root,'▸','rf-toggle').onclick()
    assert.match(page(root),/Выбрано событие №1 из 2 · machine_started · шаг 0/)
    assert.equal(marks()[0].attrs['aria-current'],'step')
    assert.equal(leaf(root,'Child').attrs['aria-pressed'],'true')
    assert.equal(all(root).filter(n=>n.className==='tv-scroll').length,1,'the old axis is released')
  }finally{globalThis.mountTimeview=stub}
})

test('links are confirmed by request and step only; attempts, gaps and garbage are named, not guessed',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const events=[ev('machine_started',0),ev('request_ordered',1,{request:'r'}),ev('request_ordered',5,{request:'r'}),ev('request_ordered',6,{request:'orphan'})]
    const model=run('t','<b>Name</b>',events,[link(hex('1'),'r',1,run(hex('2'),'Attempt',[])),link(hex('3'),'r',7,run(hex('4'),'Ghost',[ev('x_bad_code',1)])),
      link(hex('5'),'absent',1,null),{id:hex('6'),step:1,model:run(hex('7'),'NoRequest',[])},link(hex('8'),'r',null,run(hex('9'),'Loose',[])),link(hex('a'),'r',5,run('t','Name',[],[]))])
    view(model)
    assert.equal(all(root).filter(n=>n.tagName==='B').length,0)
    assert.ok(page(root).includes('Запуск «<b>Name</b>» · потомков в модели: 6 · подтверждено историей: 2 · не доставлено: 1'))
    button(root,'▸','rf-toggle').onclick()
    assert.ok(line(root,'Шаг родителя из модели (7) не совпадает с заказами в истории.'))
    assert.ok(line(root,'Заказ «absent» не найден в истории родителя: связь не подтверждена.'))
    assert.ok(line(root,'Потомок без запроса: связь не подтверждена.'))
    assert.ok(line(root,'Журнал потомка не получен или не читается. Исход не известен.'))
    assert.ok(line(root,'Попыток в истории родителя с этим запросом больше одной: с какой связан журнал, не известно.'))
    assert.doesNotMatch(page(root),/запрос orphan/,'ordinary orders are not missing children')
    assert.ok(line(root,'Родитель: шаг 5 · запрос r · идентификатор '+hex('a')))
    leaf(root,'Attempt').onclick()
    assert.match(page(root),/Родители: шаг 1 · запрос r/)
    leaf(root,'Loose').onclick()
    assert.match(page(root),/Родители: шаг не подтверждён · запрос r/)
    assert.match(page(root),/История не загружена: события и время не известны/)
    leaf(root,'Ghost').onclick()
    assert.match(page(root),/Выбрано событие №1 из 1 · x_bad_code · шаг 1/)
    assert.ok(line(root,'Повтор запуска внутри своей ветви: вложение не показано.'))
    for(const bad of [undefined,null,{},[],{history:5,children:5,meta:'x'}])assert.doesNotThrow(()=>view(bad))
    view(null)
    assert.equal(root.children[0].children[2].children.length,0)
    // Runs without a trace: no key, no identity, still a readable tree by position.
    view({meta:{machine:'M'},history:{events:'no'},children:[{id:'q',request:'q',step:1,model:'no'},{step:1,model:null}]})
    assert.match(page(root),/Ключ запуска отсутствует/)
    assert.equal(count(root,'Потомок без запроса: связь не подтверждена.'),0)
    view({meta:{machine:'M'},history:{},children:[{step:1,model:null}]})
    button(root,'▸','rf-toggle').onclick()
    assert.equal(count(root,'Потомок без запроса: связь не подтверждена.'),1)
    assert.equal(count(root,'Журнал потомка не получен или не читается. Исход не известен.'),1)
  }finally{globalThis.mountTimeview=stub}
})

test('the real time view seeks the chosen event; keyboard focus returns to the toggled button',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=mountTimeview
  try{
    const root=frame(),view=mountRunFamily(root)
    view(family())
    const open=button(root,'▸','rf-toggle')
    open.focus()
    open.onclick()
    assert.equal(document.activeElement.textContent,'▾ Потомки: 2')
    assert.equal(document.activeElement.dataset.rfFocus,open.dataset.rfFocus)
    leaf(root,'Child').onclick()
    const marks=all(root).filter(n=>n.tagName==='BUTTON'&&n.className==='tv-mark')
    assert.equal(marks.length,2)
    assert.equal(marks[1].attrs['aria-current'],'step')
    marks[0].onclick()
    assert.equal(all(root).filter(n=>n.className==='tv-mark')[0].attrs['aria-current'],'step')
    assert.equal(all(root).filter(n=>n.className==='rf-tree')[0].children.length,1,'the tree is not redrawn by a seek')
  }finally{globalThis.mountTimeview=stub}
})

test('local journals take the same path as the live model',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const [parent]=executionForest([log('root','a'),log('root/a','z'),log('root/a/z')])
    const models=forestModels([parent])
    assert.deepEqual(Object.keys(models[0]).sort(),['children','history','meta'])
    assert.equal(models[0].children[0].id,'','raw local traces are private')
    const root=frame(),view=mountRunFamily(root)
    view(models[0])
    assert.match(page(root),/Запуск «Probe» · потомков в модели: 1 · подтверждено историей: 1 · не доставлено: 0/)
    assert.doesNotMatch(page(root),/root|NEVER_SHOW/)
    button(root,'▸','rf-toggle').onclick()
    toggle(root,'▸ Потомки: 1').onclick()
    leaf(root,'Probe').onclick()
    assert.match(page(root),/Родители: шаг 1 · запрос a → шаг 1 · запрос z/)
    assert.doesNotMatch(page(root),/root\/a/)
    // The same runs as a live model with digest identifiers: the same path.
    const inner=parent.children[0].child,deep=inner.children[0].child
    const live=frame()
    mountRunFamily(live)(run(hex('1'),'Probe',parent.events,[link(hex('2'),'a',1,run(hex('3'),'Probe',inner.events,[link(hex('4'),'z',1,run(hex('5'),'Probe',deep.events))]))]))
    button(live,'▸','rf-toggle').onclick()
    toggle(live,'▸ Потомки: 1').onclick()
    leaf(live,'Probe').onclick()
    assert.match(page(live),/Родители: шаг 1 · запрос a → шаг 1 · запрос z/)
    assert.doesNotMatch(page(live),/root\/a/)
  }finally{globalThis.mountTimeview=stub}
})

const overview=root=>all(root).find(n=>n.className==='rf-overview')
const rows=root=>overview(root).children
const okey=(root,name)=>rows(root).find(n=>n.children[0]?.tagName==='BUTTON'&&n.children[0].body===name).children[0].dataset.rfFocus
const key=(root,from,k)=>{const e={key:k,target:{dataset:{rfFocus:from}},preventDefault(){e.stopped=true}}
  root.children[0].onkeydown(e);return e}

test('overview: one row per run and per undelivered link, the selected path marked, no outcome claimed',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),reports=[],view=mountRunFamily(root,{onSelect:s=>reports.push(s)})
    const model=family()
    model.children[0].model.children=[link(hex('f'),'reply',1,run(hex('9'),'Grand',[]))]
    model.history.events.push(ev('request_closed',6,{request:'timer-1'}),ev('request_sent',1,{request:'timer-2'}))
    view(model)
    assert.deepEqual(rows(root).map(n=>n.className),['rf-overview-row rf-selected rf-on-path','rf-overview-row',
      'rf-overview-row','rf-overview-row'])
        assert.match(rows(root)[1].children[1].textContent,/^связь подтверждена · шаг 3 · запрос timer-1 · нет записи о финише · событий: 2$/)
    assert.equal(rows(root)[2].children[0].dataset.rfFocus,'o:0.0.0')
    assert.equal(rows(root)[3].children[0].className,'rf-overview-gap')
    assert.match(rows(root)[3].textContent,/^связь с родителем подтверждена · шаг 4 · запрос timer-2 · журнал потомка не получен$/)
    assert.match(overview(root).attrs['aria-label'],/Все запуски/)
    // Only the selected row is a tab stop.
    assert.deepEqual(rows(root).filter(n=>n.children[0].tabIndex===0).length,1)
    for(const secret of [ROOT,CHILD,hex('f'),hex('9'),hex('e')])assert.equal(page(root).includes(secret),false)
    // The selected path as spans, the last hop marked.
        assert.equal(rows(root)[0].children[0].attrs['aria-current'],'true')
    key(root,'o:0','ArrowRight')
    assert.equal(document.activeElement.dataset.rfFocus,'o:0.0')
    assert.equal(document.activeElement.textContent,'Child · на пути к выбранному')
    assert.equal(rows(root)[1].className,'rf-overview-row rf-selected rf-on-path')
    assert.equal(rows(root)[1].children[0].attrs['aria-current'],'true')
    assert.match(page(root),/Родители: шаг 3 · запрос timer-1/)
    assert.deepEqual(all(root).filter(n=>n.className==='rf-hop rf-hop-last').map(n=>n.textContent),['шаг 3 · запрос timer-1'])
    assert.equal(reports.at(-1).id,CHILD_ID)
    key(root,'o:0.0','ArrowRight')
    key(root,'o:0.0.0','ArrowDown')
    assert.equal(document.activeElement.dataset.rfFocus,'o:0.0.0','a gap row is skipped')
    key(root,'o:0.0.0','ArrowLeft')
    assert.equal(document.activeElement.dataset.rfFocus,'o:0.0')
    key(root,'o:0.0','ArrowLeft')
    key(root,'o:0','ArrowLeft')
    assert.equal(document.activeElement.dataset.rfFocus,'o:0','left of the root stays')
    key(root,'o:0','End')
    key(root,'o:0.0.0','End')
    assert.equal(document.activeElement.dataset.rfFocus,'o:0.0.0','End stays on the last run')
    key(root,'o:0.0.0','Home')
    assert.equal(document.activeElement.dataset.rfFocus,'o:0')
    assert.equal(key(root,'o:0','Enter').stopped,undefined,'other keys are left alone')
    assert.equal(key(root,'t:0','ArrowDown').stopped,undefined,'the tree is left alone')
    const shifted={key:'ArrowDown',shiftKey:true,target:{dataset:{rfFocus:'o:0'}},preventDefault(){throw Error('shift')}}
    assert.doesNotThrow(()=>root.children[0].onkeydown(shifted))
    assert.equal(document.activeElement.dataset.rfFocus,'o:0')
  }finally{globalThis.mountTimeview=stub}
})

test('waits: only records with the same request are read; adjacency proves nothing',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    // timer-1: closed later; timer-2: a record before the order; timer-3: none, no child; timer-4: none, undelivered child.
    const events=[ev('machine_started',0),ev('request_sent',1,{request:'timer-2'}),ev('request_ordered',3,{request:'timer-1'}),
      ev('request_ordered',4,{request:'timer-2'}),ev('request_ordered',5,{request:'timer-3'}),ev('request_ordered',6,{request:'timer-4'}),
      ev('request_closed',7,{request:'timer-1'}),ev('other',8)]
    view(run(ROOT,'Parent',events,[link(CHILD_ID,'timer-1',3,run(CHILD,'Child',childEvents())),link(hex('e'),'timer-4',6,null)]))
    const waits=all(root).filter(n=>n.className.startsWith('rf-wait '))
    assert.deepEqual(waits.map(n=>n.textContent),[
      'Заказ «timer-1» · шаг 3 · дальше в истории есть запись request_closed с этим запросом · шаг 7 · журнал потомка доставлен',
      // request_sent at step 1 is earlier than the order: it is not taken as a record of it.
      'Заказ «timer-2» · шаг 4 · дальше в истории записей с этим запросом нет · потомка в модели нет',
      'Заказ «timer-3» · шаг 5 · дальше в истории записей с этим запросом нет · потомка в модели нет',
      'Заказ «timer-4» · шаг 6 · дальше в истории записей с этим запросом нет · журнал потомка не доставлен'])
    assert.deepEqual(waits.map(n=>n.className),['rf-wait rf-wait-recorded','rf-wait rf-wait-unrecorded','rf-wait rf-wait-unrecorded','rf-wait rf-wait-unrecorded'])
    assert.doesNotMatch(page(root),/успешн|удовлетвор|ожидает|открыт|закрыт|параллельн|причин/i)
    assert.match(page(root),/заказов без потомка в модели: 2\./)
    const before=page(root)
    leaf(root,'Parent').onclick()
    assert.equal(page(root),before,'choosing the current run redraws nothing new')
    button(root,'▸','rf-toggle').onclick()
    leaf(root,'Child').onclick()
    assert.equal(all(root).filter(n=>n.className.startsWith('rf-wait ')).length,0,'the child has no orders')
    assert.equal(rows(root)[2].children[0].className,'rf-overview-gap')
    // A request ordered twice is ambiguous: no row. Many orders: the list is bounded and says so.
    const many=run(ROOT,'Many',[ev('machine_started',0),ev('request_ordered',1,{request:'twice'}),ev('request_ordered',2,{request:'twice'}),
      ev('request_ordered',null,{request:'nostep'})])
    for(let n=0;n<1000;n++)many.history.events.push(ev('request_ordered',n+3,{request:'q'+n}))
    view(many)
    assert.equal(all(root).filter(n=>n.className.startsWith('rf-wait ')).length,200)
    assert.ok(line(root,'Показано заказов: 200 из 1000.'))
    assert.equal(all(root).filter(n=>n.textContent.includes('twice')).length,0)
    assert.doesNotMatch(page(root),/nostep/)
  }finally{globalThis.mountTimeview=stub}
})

test('overview names every unconfirmed link without guessing; a missing journal is never a result',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const events=[ev('machine_started',0),ev('request_ordered',1,{request:'r'}),ev('request_ordered',5,{request:'r'})]
    view(run('t','Name',events,[link(hex('3'),'r',7,run(hex('4'),'Ghost',[])),{id:hex('6'),step:1,model:run(hex('7'),'NoRequest',[])},
      link(hex('8'),'nope',null,null),link(hex('a'),'r',5,run('t','Name',[],[]))]))
    assert.deepEqual(rows(root).slice(1).map(n=>n.children[1]?.textContent||n.children[0].textContent),[
      'связь не подтверждена · шаг модели не совпадает с заказами · нет записи о финише · событий: 0',
      'связь не подтверждена · потомок без запроса · нет записи о финише · событий: 0',
      'связь с родителем не подтверждена · заказ не найден в истории родителя · журнал потомка не получен',
      'связь подтверждена · шаг 5 · запрос r · нет записи о финише · событий: 0'])
    assert.doesNotMatch(page(root),/успешн|выполнено|заверш[её]н успешно/i)
    for(const bad of [undefined,{},[],{history:5,children:5}])assert.doesNotThrow(()=>view(bad))
    view(null)
    assert.equal(overview(root).children.length,0)
  }finally{globalThis.mountTimeview=stub}
})
