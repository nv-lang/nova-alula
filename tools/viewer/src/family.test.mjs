import {executionForest,forestModels,mountRunFamily} from './family.js'
import {mountTimeview} from './timeview.js'
import {waitTools as realWaits} from './waits.js'
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
// The delays of the family come from delays.js, which reads waitTools and runDiff from the bundle
// scope: the three are loaded here in the bundle order, as for the delays tests.
const bundle=['waits.js','run-diff.js','delays.js'].map(f=>readFileSync(new URL(f,import.meta.url),'utf8').replace(/^export .*$/gm,''))
  .join('\n')+'\nexport {delayTools}'
globalThis.delayTools=(await import('data:text/javascript;base64,'+Buffer.from(bundle).toString('base64'))).delayTools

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
    assert.match(rows(root)[3].textContent,/^связь с родителем подтверждена · шаг 4 · запрос timer-2 · журнал потомка не получен · задержки потомка не известны: журнал не получен$/)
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
    // The list of orders itself says nothing about open or closed; the delays block below it may.
    const orders=page(root).slice(0,page(root).indexOf('Задержки запуска'))
    assert.doesNotMatch(orders,/успешн|удовлетвор|ожидает|открыт|закрыт|параллельн|причин/i)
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
    assert.equal(all(root).filter(n=>n.className.startsWith('rf-wait ')&&n.textContent.includes('twice')).length,0)
    // the delays block names the same request as damaged, with no duration
    assert.ok(all(root).some(n=>n.className==='rf-delay rf-delay-unknown'&&n.textContent.includes('twice')&&!/\d+ мс/.test(n.textContent)))
    // an order without a step stays out of the list of orders; the delays name it only as an open request
    assert.doesNotMatch(page(root).slice(0,page(root).indexOf('Задержки запуска')),/nostep/)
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

// Delays of the family: the waits of every run on the map, counted once, the unknown apart.
const T=1700000000000
const timed=(code,at,request='',step=1)=>({code,record:{step,state:'Run',at:at===null?null:T+at,request}})
const parentWaits=()=>[timed('machine_started',0,'',1),timed('request_ordered',100,'timer-1',2),timed('request_sent',300,'timer-1',3),timed('request_ordered',400,'timer-2',4),
  timed('request_sent',450,'timer-2',5),timed('request_closed',500,'timer-2',6),timed('request_closed',900,'timer-1',7)]
const delaysBox=root=>all(root).find(n=>n.className.split(' ').includes('rf-delays'))
const delayRows=root=>delaysBox(root)?delaysBox(root).children:[]
const delayText=root=>page(root).slice(page(root).indexOf('Задержки запуска'))

test('delays on the map: where the run waited, how much once, the child inside the order, and the unknown apart',()=>{
  const stub=globalThis.mountTimeview,sought=[]
  globalThis.mountTimeview=(box,model,cursor,seek)=>({seek,destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const child=run(CHILD,'Child',[timed('machine_started',400,'',1),timed('machine_finished',600,'',2)])
    const undelivered=run(ROOT,'Parent',[...parentWaits(),timed('request_ordered',950,'timer-3',8),timed('request_sent',null,'timer-3',9)],[link(CHILD_ID,'timer-1',2,child),link(hex('e'),'timer-3',8,null)])
    view(undelivered)
    // the overview: every run with its union, nothing summed
    assert.match(rows(root)[0].textContent,/ожидание 800 мс \(объединение\)/)
    assert.match(rows(root)[1].textContent,/задержек не измерено/,'the child has no requests')
    const text=delayText(root)
    assert.match(text,/Полных циклов без оговорок: 2\. Ожидание до отправки \(объединение\): 250 мс, после отправки \(объединение\): 600 мс, всего: 800 мс\. Пересекающиеся и вложенные интервалы учтены один раз; сложение по отдельности дало бы 900 мс\./)
    assert.match(text,/Заказ «timer-1» · №2 → №3 → №7 · до отправки 200 мс · после отправки 600 мс/)
    assert.match(text,/журнал потомка №1 → №2 · 200 мс · внутри интервала родителя/)
    assert.match(text,/Заказ «timer-2» · №4 → №5 → №6 · до отправки 50 мс · после отправки 50 мс/)
    // unknown: an open order and an unstamped record are named, never given a duration
    assert.match(text,/Неизвестно: не закрыто и последовательность повреждена — 1; отметок времени нет или они непригодны — 1\. Длительность этих запросов не определена\./)
    assert.match(text,/Заказ «timer-3» · №8 → №9 · закрытия в полученной истории нет: задержка после отправки не определена · до отправки не определена · нет отметки времени, задержка не определена/)
    assert.doesNotMatch(delayRows(root).find(n=>n.textContent.includes('timer-3')).textContent,/\d+ мс/,'no duration for a damaged request')
    assert.ok(text.includes('Ожидание всей семьи: 800 мс — объединение интервалов всех запусков, если часы запусков сопоставимы (это не проверяется).'),'the family total is conditional on comparable clocks')
    for(const bad of ['undefined','NaN','null',ROOT,CHILD])assert.equal(text.includes(bad),false,bad)
    // the buttons seek the events of the chosen run: order, send, close
    const buttons=all(delaysBox(root)).filter(n=>n.tagName==='BUTTON')
    assert.deepEqual(buttons.map(b=>b.textContent),['Заказ','Отправка','Закрытие','Заказ','Отправка','Закрытие','Заказ','Отправка'])
    assert.deepEqual(buttons.map(b=>b.dataset.index),['3','4','5','1','2','6','7','8'])
    assert.match(buttons[4].title,/отправке: событие №3/)
    for(const b of buttons){b.onclick();assert.ok(page(root).includes('Выбрано событие №'+(Number(b.dataset.index)+1)+' из 9'),'the button moves the cursor of the chosen run: '+b.dataset.index)}
    // rows are bounded
    const many=run(ROOT,'Many',[timed('machine_started',0,'',1)])
    for(let n=0;n<globalThis.delayTools.LIMIT+20;n++)many.history.events.push(timed('request_ordered',n+1,'q'+n,n+2))
    view(many)
    assert.equal(delayRows(root).length,globalThis.delayTools.LIMIT)
    assert.match(delayText(root),/Показано запросов: 200 из 220\./)
    assert.equal(delaysBox(root).owner,detail(root),'the block lives in the detail of the chosen run')
    // the chosen child: the order of the parent around it, its own journal inside
    view(undelivered)
    button(root,'▸','rf-toggle').onclick()
    leaf(root,'Child').onclick()
    assert.match(delayText(root),/История не загружена|Запросов в истории этого запуска нет: задержки не измерены\./)
    assert.match(page(root),/Ожидание родителя по этому запуску: заказ «timer-1» · №2 → №7 · до отправки 200 мс · после отправки 600 мс · весь интервал 800 мс\. журнал потомка №1 → №2 · 200 мс · внутри интервала родителя\./)
    assert.doesNotMatch(page(root),/Ожидание всей семьи/,'the family number is shown with the root')
    // a child whose parent's order never closed in the parent's history: unknown, not zero
    const open=[timed('machine_started',0,'',1),timed('request_ordered',100,'timer-1',2)]
    view(run(ROOT,'Parent',open,[link(CHILD_ID,'timer-1',2,run(CHILD,'Child',[timed('machine_started',400,'',1)]))]))
    button(root,'▸','rf-toggle').onclick()
    leaf(root,'Child').onclick()
    assert.match(page(root),/Ожидание родителя: заказ «timer-1» · закрытия без оговорок в истории родителя нет: длительность не известна\./)
    assert.match(rows(root)[0].textContent,/ожидание не определено/)
    // no history, no requests, no delays block text that would invent a number
    view({meta:{machine:'M'},history:{events:'no'}})
    assert.match(delayText(root),/История не загружена: задержки не известны\./)
  }finally{globalThis.mountTimeview=stub}
})
function detail(root){return all(root).find(n=>n.className==='rf-detail')}

test('delays against a saved run: the change per cycle and in total, unmatched named, reset with the run',async()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const model=run(ROOT,'Parent',parentWaits())
    view(model)
    assert.match(page(root),/Сравнить задержки с файлом запуска/)
    assert.doesNotMatch(page(root),/Сравнение с сохранённым запуском/)
    const picker=all(root).find(n=>n.tagName==='INPUT')
    const file=text=>({size:Buffer.byteLength(text),arrayBuffer:async()=>new TextEncoder().encode(text).buffer})
    const saved=(one,send,close,last)=>JSON.stringify({format:'alula-run-v1',machine:'Parent',versions:[{start:0,revision:null}],taken:null,
      events:[['machine_started',0],['request_ordered',100],['request_sent',one],['request_ordered',400],['request_sent',send],['request_closed',close],['request_closed',last]]
        .map(([code,at],i)=>({step:i+1,code,state:'Run',at:T+at}))})
    // No IDs in the saved file. Neither of the nested requests is attributable.
    const slow=()=>{
      let resolve,reject
      const promise=new Promise((yes,no)=>{resolve=yes;reject=no})
      picker.files=[{size:10,arrayBuffer:()=>promise}]
      return {done:picker.onchange(),resolve,reject}
    }
    const a=slow(),b=slow()
    picker.files=[file(saved(300,400,560,900))]
    await picker.onchange()
    const text=delayText(root)
    assert.match(text,/Сопоставленных циклов нет.*Не сопоставлено: 2/)
    assert.equal(all(delaysBox(root)).filter(n=>n.className==='rf-delay-change').length,0)
    const previous=page(root)
    a.resolve(await file(saved(300,400,560,900).replace('Parent','Other')).arrayBuffer())
    b.reject(Error('stale'))
    await Promise.all([a.done,b.done])
    assert.equal(page(root),previous)
    leaf(root,'Parent').onclick()
    view({...model,history:{...model.history,events:[...model.history.events]}})
    assert.match(page(root),/Сравнение с сохранённым запуском/)
    const stale=slow()
    const other=family()
    other.history.trace=OTHER
    view(other)
    stale.resolve(await file(saved(300,400,560,900)).arrayBuffer())
    await stale.done
    assert.doesNotMatch(page(root),/Сравнение с сохранённым запуском/)
    // an unreadable file says so and changes nothing
    view(model)
    picker.files=[file('{')]
    await picker.onchange()
    assert.match(page(root),/Не удалось прочитать файл запуска/)
    assert.doesNotMatch(page(root),/к записи сравнения/)
    // nothing to bind: the records diverge at once
    picker.files=[file(JSON.stringify({format:'alula-run-v1',machine:'Parent',versions:[{start:0,revision:null}],taken:null,
      events:[{step:1,code:'other',state:null,at:5}]}))]
    await picker.onchange()
    assert.match(delayText(root),/Записи совпадают до расхождения в №1: сопоставлены только циклы до него\./)
    assert.match(delayText(root),/Сопоставленных циклов нет\./)
    // the same records under another machine, and a run without a machine name: refused
    picker.files=[file(saved(300,400,560,900).replace('"machine":"Parent"','"machine":"Other"'))]
    await picker.onchange()
    assert.match(delayText(root),/Файл сравнения другой машины: задержки не сопоставлены\./)
    assert.doesNotMatch(page(root),/к записи сравнения/)
    // another run: the chosen file is dropped, so it is chosen again for the run without a name
    view(run('t','',parentWaits()))
    assert.doesNotMatch(page(root),/Сравнение с сохранённым/)
    picker.files=[file(saved(300,400,560,900))]
    await picker.onchange()
    assert.match(delayText(root),/У запуска нет имени машины: задержки не сопоставлены\./)
    assert.doesNotMatch(page(root),/к записи сравнения/)
    view.destroy()
    assert.equal(root.children.length,0)
  }finally{globalThis.mountTimeview=stub}
})

test('without delays.js in the bundle the map is the same and says nothing about delays',()=>{
  const stub=globalThis.mountTimeview,tool=globalThis.delayTools
  globalThis.mountTimeview=()=>({destroy(){}})
  delete globalThis.delayTools
  try{
    const root=frame(),view=mountRunFamily(root)
    view(run(ROOT,'Parent',parentWaits(),[link(CHILD_ID,'timer-1',2,run(CHILD,'Child',[timed('machine_started',400,'',1)]))]))
    assert.doesNotMatch(page(root),/Задержки запуска|объединение|Сравнить задержки|задержки потомка/)
    assert.match(page(root),/Запуск «Parent» · потомков в модели: 1/)
  }finally{globalThis.mountTimeview=stub;globalThis.delayTools=tool}
})

test('two versions on the map: a request is not joined across the border and not compared across an incompatible one',async()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const events=[timed('machine_started',0,'',1),timed('request_ordered',100,'a',2),timed('request_sent',300,'a',3),timed('version_start',350,'',4),timed('request_closed',400,'a',5),
      timed('request_ordered',500,'b',6),timed('request_sent',600,'b',7),timed('request_closed',700,'b',8),timed('request_ordered',800,'c',9),timed('request_sent',850,'c',10),timed('request_closed',900,'c',11)]
    const model=run(ROOT,'Parent',events)
    model.versions=[{start:0,tree:{meta:{revision:1}}},{start:3,tree:{meta:{revision:2}}}]
    view(model)
    const text=delayText(root)
    assert.match(text,/Участки версий запуска: 2; запрос не соединяется через границу или разрыв участка\./)
    assert.match(text,/Заказ «a» · №2 → №3 · закрытия в полученной истории нет: задержка после отправки не определена · до отправки 200 мс/)
    assert.doesNotMatch(text,/Заказ «a» · №2 → №3 → №5/,'the close after the border is not the close of a')
    assert.match(text,/Заказ «b» · №6 → №7 → №8 · до отправки 100 мс · после отправки 100 мс/)
    assert.match(text,/Ожидание до отправки \(объединение\): 150 мс, после отправки \(объединение\): 150 мс, всего: 300 мс\./)
    // the file has no border where the run has one: b and c are not compared
    const picker=all(root).find(n=>n.tagName==='INPUT')
    const file=text=>({size:Buffer.byteLength(text),arrayBuffer:async()=>new TextEncoder().encode(text).buffer})
    const saved=v=>JSON.stringify({format:'alula-run-v1',machine:'Parent',versions:v,taken:null,
      events:events.map(e=>({step:e.record.step,code:e.code,state:'Run',at:e.record.at}))})
    picker.files=[file(saved([{start:0,revision:2}]))]
    await picker.onchange()
    assert.match(delayText(root),/Сопоставленных циклов нет\. Не сопоставлено: 2 — граница версий внутри цикла или на другом месте, чем в записи сравнения\./)
    assert.doesNotMatch(page(root),/к записи сравнения/)
    // the same borders in the file: compared; the request across the border still takes no part
    picker.files=[file(saved([{start:0,revision:1},{start:3,revision:2}]))]
    await picker.onchange()
    assert.match(delayText(root),/Сопоставлено циклов: 2\./)
    assert.equal(all(delaysBox(root)).filter(n=>n.className==='rf-delay-change').length,2)
    // appended history keeps the versions; the same run with other borders is drawn anew
    const grown=run(ROOT,'Parent',[...events,timed('machine_finished',1000,'',12)])
    grown.versions=model.versions
    view(grown)
    assert.match(delayText(root),/Сопоставлено циклов: 2\./)
    view(null)
  }finally{globalThis.mountTimeview=stub}
})

const lw=root=>all(root).find(n=>n.className==='rf-link-waits')
const lwRows=root=>all(lw(root)).filter(n=>n.className.startsWith('rf-lw '))
const lwText=root=>lwRows(root).map(n=>n.children.map(c=>c.textContent).join(' | '))
// A parent history: order → sent → closed for each request, at 10 ms per step; ids and the id are the same string.
const cycleEvents=(...ids)=>[ev('machine_started',0),...ids.flatMap((id,n)=>[ev('request_ordered',n*3+1,{request:id}),ev('request_sent',n*3+2,{request:id}),ev('request_closed',n*3+3,{request:id})])].map(e=>({...e,record:{...e.record,at:1700000000000+e.record.step*10}}))
const withWaits=fn=>{const stub=globalThis.waitTools;globalThis.waitTools=realWaits;try{return fn()}finally{globalThis.waitTools=stub}}

test('link delays: a clean cycle of the parent by the confirmed order event; phases, comparison, jumps to parent events',()=>withWaits(()=>{
  const stub=globalThis.mountTimeview,sought=[]
  globalThis.mountTimeview=(box,model,cursor)=>{box.body='time';return{destroy(){}}}
  try{
    const root=frame(),view=mountRunFamily(root)
    const events=cycleEvents('a','b','c')
    events.find(e=>e.code==='request_sent'&&e.record.request==='b').record.at+=20 // sent late: 30 ms before, 10 ms after
    events.find(e=>e.code==='request_closed'&&e.record.request==='b').record.at+=20
    events.find(e=>e.code==='request_closed'&&e.record.request==='c').record.at+=10           // 10 ms before, 20 ms after
    view(run(ROOT,'Parent',events,[link(CHILD_ID,'a',1,run(CHILD,'Child',childEvents())),link(hex('e'),'b',4,run(hex('f'),'Second',[])),link(hex('9'),'c',7,null)]))
    assert.equal(lw(root).attrs['aria-label'],'Задержки по связям с потомками')
    assert.deepEqual(lwRows(root).map(n=>n.className),['rf-lw rf-lw-clean','rf-lw rf-lw-clean','rf-lw rf-lw-clean'])
    const rows=lwRows(root)
    assert.match(rows[0].children[0].textContent,/^Шаг 1 · запрос a$/)
    assert.match(rows[0].children[1].textContent,/^заказ №2 → отправка №3 · до отправки 10 мс → конец №4 · после отправки 10 мс$/)
    assert.match(rows[0].children[3].textContent,/^до отправки 10 мс, после отправки 10 мс: фазы одинаковы по длительности$/)
    assert.match(rows[1].children[1].textContent,/^заказ №5 → отправка №6 · до отправки 30 мс → конец №7 · после отправки 10 мс/)
    assert.match(rows[1].children[3].textContent,/^до отправки 30 мс, после отправки 10 мс: после отправки короче, чем до отправки$/)
    assert.match(rows[2].children[3].textContent,/^до отправки 10 мс, после отправки 20 мс: после отправки дольше, чем до отправки$/,'a link without a delivered journal still has its delay on the parent')
    // Jumps: the events of the parent, absolute indexes, through the same seek as the time axis.
    const jumps=all(rows[1]).filter(n=>n.className==='rf-lw-go')
    assert.deepEqual(jumps.map(n=>[n.textContent,n.dataset.index]),[['Начало','4'],['Отправка','5'],['Конец','6']])
    assert.ok(jumps.every(n=>n.attrs['aria-label']&&n.attrs['aria-label'].includes('родителя')),'every jump has an accessible name')
    jumps[2].onclick()
    assert.match(page(root),/Выбрано событие №7 из 10 · request_closed · шаг 6/,'the exact event of the end, not the one before')
    assert.equal(lwRows(root).length,3,'a seek redraws the details and keeps the delays')
    assert.match(page(root),/По запуску чистых циклов 3: после отправки дольше в 1, до отправки дольше в 1, одинаково в 1\./)
    assert.match(page(root),/что вызвало задержку, из них не следует/)
    assert.equal(lw(root).tagName,'SECTION','a landmark region')
    for(const secret of [ROOT,CHILD,hex('e'),hex('f')])assert.equal(page(root).includes(secret),false)
    // No analysis module: said so, nothing invented.
    const off=globalThis.waitTools;globalThis.waitTools=undefined
    try{view(run(ROOT,'Parent',events,[link(CHILD_ID,'a',1,null)]));assert.ok(line(root,'Анализ задержек недоступен.'));assert.equal(lwRows(root).length,0)}
    finally{globalThis.waitTools=off}
    // History not loaded: known to be unknown.
    view({meta:{machine:'M'},history:{},children:[{step:1,model:null}]})
    assert.ok(line(root,'История не загружена: задержки по связям не известны.'))
  }finally{globalThis.mountTimeview=stub}
}))

test('link delays: nothing gets a number unless the link and the cycle are unambiguous',()=>withWaits(()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    // two orders of 'twice'; 'reord' ordered again before its end; 'again' sent twice; 'stray' ends unsent; 'lost' never ends;
    // 'past' has a decreasing mark; 'blind' has no marks; 'orphan' has a send without an order.
    const events=[ev('machine_started',0),
      ev('request_ordered',1,{request:'twice'}),ev('request_ordered',2,{request:'twice'}),ev('request_sent',3,{request:'twice'}),ev('request_closed',4,{request:'twice'}),
      ev('request_ordered',1,{request:'reord'}),ev('request_sent',2,{request:'reord'}),ev('request_ordered',3,{request:'reord'}),ev('request_sent',3,{request:'reord'}),ev('request_closed',4,{request:'reord'}),
      ev('request_ordered',1,{request:'again'}),ev('request_sent',2,{request:'again'}),ev('request_sent',3,{request:'again'}),ev('request_closed',4,{request:'again'}),
      ev('request_ordered',1,{request:'stray'}),ev('request_closed',2,{request:'stray'}),ev('request_repeated',2,{request:'stray'}),
      ev('request_ordered',1,{request:'lost'}),ev('request_sent',2,{request:'lost'}),
      ev('request_ordered',1,{request:'past'}),ev('request_sent',2,{request:'past',at:1700000000000}),ev('request_closed',3,{request:'past'}),
      ev('request_ordered',1,{request:'blind'}),ev('request_sent',2,{request:'blind',at:undefined}),ev('request_closed',3,{request:'blind'}),
      ev('request_sent',9,{request:'orphan'})]
    view(run(ROOT,'Parent',events,[link(hex('1'),'twice',1,null),link(hex('2'),'reord',1,null),link(hex('3'),'reord',3,null),link(hex('4'),'again',1,null),
      link(hex('5'),'stray',1,null),link(hex('6'),'lost',1,null),link(hex('7'),'past',1,null),link(hex('8'),'blind',1,null),
      link(hex('9'),'nope',1,null),link(hex('a'),'lost',null,null),{id:hex('b'),step:1,model:null}]))
    const rows=lwRows(root),text=lwText(root)
    assert.deepEqual(rows.map(n=>n.className),['rf-lw rf-lw-flagged','rf-lw rf-lw-flagged','rf-lw rf-lw-flagged','rf-lw rf-lw-flagged','rf-lw rf-lw-flagged',
      'rf-lw rf-lw-flagged','rf-lw rf-lw-flagged','rf-lw rf-lw-flagged','rf-lw rf-lw-unconfirmed','rf-lw rf-lw-unconfirmed','rf-lw rf-lw-unconfirmed'])
    assert.match(text[0],/Заказ оставлен повторным заказом/,'the first order left by the repetition has no number')
    assert.match(text[1],/Заказ оставлен повторным заказом/,'the first order left by the repetition has no number')
    assert.match(text[2],/заказ повторён до конца/,'the second order of a repeated request is flagged')
    assert.match(text[3],/запрос отправлен более одного раза/)
    assert.match(text[4],/Конец записан без отправки: интервалы неизвестны/)
    assert.ok(!text.join('\n').includes('задержек нет'),'an unsent end claims nothing')
    assert.match(text[5],/Шаг 1 · запрос lost .*Конец не записан/,'a missing step cannot claim another link’s order')
    assert.match(text[6],/отметка времени убывает/)
    assert.match(text[7],/нет отметки времени/)
    assert.match(text[8],/Связь с родителем не подтверждена · заказ не найден в истории родителя · задержка не определена\./)
    assert.match(text[9],/Шаг — · запрос lost .*не указан шаг родителя/,'a link must name its step')
    assert.match(text[10],/потомок без запроса/)
    assert.ok(line(root,'Чистых циклов по связям нет: числа задержек не показаны.'))
    const single=frame()
    mountRunFamily(single)(run(ROOT,'Parent',events,[link(hex('6'),'lost',1,null)]))
    assert.match(lwText(single)[0],/Конец не записан в полученной истории: длительность не определена\./)
    assert.match(page(root),/По истории запуска: повторный заказ до конца — 2; несколько отправок — 1; 2 отметки отправки или конца без заказа; 1 отметка времени отсутствует или непригодна; время убывает — 1\. Эти записи в задержки не входят\./)
    assert.equal(lw(root).dataset.clean,'0')
    const jumpsOf=li=>all(li).filter(n=>n.className==='rf-lw-go').map(n=>n.textContent).join(',')
    assert.equal(jumpsOf(rows[4]),'Начало,Конец','no jump to a send that is not recorded')
    assert.equal(jumpsOf(rows[0]),'Начало','the order left by a repetition has no send of its own')
    assert.equal(jumpsOf(rows[3]),'Начало,Отправка,Конец','the first recorded send is the one to jump to')
    assert.doesNotMatch(text.join('\n'),/\d+ мс|\d,\d+ с/,'no duration anywhere')
    // A child without a step and a matching request: the only order of the request is not its order.
    const loose=frame()
    mountRunFamily(loose)(run(ROOT,'Parent',cycleEvents('a'),[link(hex('1'),'a',null,null)]))
    assert.deepEqual(lwRows(loose).map(n=>n.className),['rf-lw rf-lw-unconfirmed'])
    assert.match(lwText(loose)[0],/^Шаг — · запрос a \| Связь с родителем не подтверждена · не указан шаг родителя · задержка не определена\.$/)
    assert.equal(lw(loose).dataset.clean,'0')
    // Numbers of the marks are the places in the chosen run's own history: the same event is sought.
    const nums=frame()
    mountRunFamily(nums)(run(ROOT,'Parent',cycleEvents('a','b'),[link(hex('1'),'b',4,null)]))
    assert.match(lwText(nums)[0],/^Шаг 4 · запрос b \| заказ №5 → отправка №6 · до отправки 10 мс → конец №7 · после отправки 10 мс/)
    const toEnd=all(lwRows(nums)[0]).filter(n=>n.className==='rf-lw-go')
    assert.deepEqual(toEnd.map(n=>n.dataset.index),['4','5','6'])
    toEnd[0].onclick()
    assert.match(page(nums),/Выбрано событие №5 из 7 · request_ordered · шаг 4/)
    toEnd[2].onclick()
    assert.match(page(nums),/Выбрано событие №7 из 7 · request_closed · шаг 6/)
    // One order, two descendants: shared, not split.
    const shared=frame()
    mountRunFamily(shared)(run(ROOT,'Parent',cycleEvents('a'),[link(hex('1'),'a',1,null),link(hex('2'),'a',1,null)]))
    assert.deepEqual(lwRows(shared).map(n=>n.className),['rf-lw rf-lw-unconfirmed','rf-lw rf-lw-unconfirmed'])
    assert.match(lwText(shared)[0],/Несколько потомков указывают на один заказ/)
    assert.equal(lw(shared).dataset.clean,'0')
    // Versions: the same events inside an unambiguous segment are clean; a claimed start over the order is a gap.
    const versions=starts=>({meta:{machine:'Parent'},history:{trace:ROOT,events:cycleEvents('a','b')},versions:starts.map(start=>({start})),
      children:[link(hex('1'),'a',1,null),link(hex('2'),'b',4,null)]})
    const ver=frame(),v=mountRunFamily(ver)
    v(versions([0,4]))
    assert.deepEqual(lwRows(ver).map(n=>n.className),['rf-lw rf-lw-clean','rf-lw rf-lw-clean'])
    assert.equal(lw(ver).dataset.clean,'2')
    // A version start between the order and its send leaves the order without one version: open, no number.
    v(versions([0,2]))
    assert.deepEqual(lwRows(ver).map(n=>n.className),['rf-lw rf-lw-flagged','rf-lw rf-lw-clean'])
    assert.match(lwText(ver)[0],/Конец не записан в полученной истории: длительность не определена\./)
    assert.equal(lw(ver).dataset.clean,'1')
    // A start claimed twice is a gap: nothing inside it belongs to one version.
    v(versions([0,4,4]))
    assert.deepEqual(lwRows(ver).map(n=>n.className),['rf-lw rf-lw-clean','rf-lw rf-lw-flagged'])
    assert.match(lwText(ver)[1],/вне однозначного участка версии/)
    assert.equal(lw(ver).dataset.clean,'1')
    v(versions([0,4]))
    assert.equal(lw(ver).dataset.clean,'2','the delays follow the versions back')
    // Nothing to compare: no links, no panel; many links: bounded.
    v({meta:{machine:'M'},history:{trace:ROOT,events:cycleEvents('a')},children:[]})
    assert.equal(lw(ver),undefined)
    const many=[ev('machine_started',0)],kids=[]
    for(let n=0;n<300;n++){many.push(ev('request_ordered',n*3+1,{request:'q'+n}),ev('request_sent',n*3+2,{request:'q'+n}),ev('request_closed',n*3+3,{request:'q'+n}));kids.push(link(hex('8'),'q'+n,n*3+1,null))}
    v(run(ROOT,'Many',many,kids))
    assert.equal(lwRows(ver).length,200)
    assert.equal(lw(ver).dataset.clean,'200')
    const more=all(ver).find(n=>n.className==='rf-lw-more')
    assert.equal(more.textContent,'Показать ещё связи (100)')
    more.onclick()
    assert.equal(lwRows(ver).length,300,'the rest is one press away')
    assert.equal(all(ver).filter(n=>n.className==='rf-lw-more').length,0)
    assert.ok(lwText(ver).at(-1).includes('q299'))
    v(null)
    assert.equal(ver.children[0].children[3].children.length,0,'the delays are released with the details')
  }finally{globalThis.mountTimeview=stub}
}))

test('link delays follow the history: growth updates the numbers, no leak of analysis between runs',()=>withWaits(()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const events=[ev('machine_started',0),ev('request_ordered',1,{request:'a'}),ev('request_sent',2,{request:'a'})]
    const model=()=>run(ROOT,'Parent',events,[link(CHILD_ID,'a',1,run(CHILD,'Child',childEvents()))])
    view(model())
    assert.deepEqual(lwRows(root).map(n=>n.className),['rf-lw rf-lw-flagged'])
    assert.match(lwText(root)[0],/Конец не записан/)
    events.push(ev('request_closed',3,{request:'a'}))
    view(model())
    assert.deepEqual(lwRows(root).map(n=>n.className),['rf-lw rf-lw-clean'])
    assert.equal(lw(root).dataset.clean,'1')
    assert.match(page(root),/Дерево запусков обновлено/)
    // A repeated delivery keeps the drawn rows; a replace drops them with the details.
    const before=lw(root)
    view(model())
    assert.equal(lw(root),before)
    view(null)
    assert.equal(root.children[0].children[3].children.length,0)
    view(model())
    assert.equal(lw(root).dataset.clean,'1')
    view.destroy()
    assert.equal(root.children.length,0)
    // A cycle in the model: a run linked to itself. The delays are read for the chosen run only, once.
    const loop=run(ROOT,'Loop',cycleEvents('a'),[])
    loop.children=[link(hex('1'),'a',1,loop)]
    const cyc=frame()
    mountRunFamily(cyc)(loop)
    assert.equal(lwRows(cyc).length,1)
    assert.equal(lw(cyc).dataset.clean,'1')
    assert.equal(count(cyc,'Повтор запуска внутри своей ветви: вложение не показано.'),0,'the tree is collapsed')
    button(cyc,'▸','rf-toggle').onclick()
    assert.equal(count(cyc,'Повтор запуска внутри своей ветви: вложение не показано.'),1)
    assert.equal(lw(cyc).dataset.clean,'1')
  }finally{globalThis.mountTimeview=stub}
}))
