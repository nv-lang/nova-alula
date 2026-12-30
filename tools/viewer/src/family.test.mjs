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
const page=root=>all(root).map(n=>n.body).join('\n')
const button=(root,part,cls='')=>all(root).find(n=>n.tagName==='BUTTON'&&n.className.includes(cls)&&n.textContent.includes(part))
// The last matching toggle: the innermost run of that size.
const toggle=(root,label)=>all(root).filter(n=>n.tagName==='BUTTON'&&n.className==='rf-toggle'&&n.body===label).at(-1)
const line=(root,part)=>all(root).find(n=>n.tagName==='P'&&n.body.includes(part))

const ev=(code,step,extra={})=>({code,record:{step,state:'Run',at:1700000000000+step,...extra}})
const run=(trace,name,events,children=[])=>({meta:{machine:name},history:{trace,artifact:'art-'+name,events},children})
const link=(id,step,model)=>({id,request:id,step,model})
const ROOT='trace/of/parent-0',CHILD='trace/of/parent-0/alpha'
const rootEvents=()=>[ev('machine_started',0),ev('request_ordered',1,{request:'alpha'}),ev('request_ordered',2,{request:'beta'}),ev('machine_finished',3)]
const childEvents=()=>[ev('machine_started',0),ev('request_closed',1,{request:'alpha'})]
const family=()=>run(ROOT,'Parent',rootEvents(),[link('alpha',1,run(CHILD,'Child',childEvents())),link('beta',2,null)])

test('live model: opaque key, root selected, children on request, nothing success-like',()=>{
  const stub=globalThis.mountTimeview
  const calls=[]
  globalThis.mountTimeview=(box,model,cursor,seek)=>{calls.push({n:model.history.events.length,cursor});box.body='time';return{destroy(){calls.push('destroy')}}}
  try{
    const root=frame(),view=mountRunFamily(root)
    view(family())
    assert.match(page(root),/Ключ запуска: k[0-9a-f]{16}/)
    assert.doesNotMatch(page(root),/trace\/of/)
    assert.equal(button(root,'Parent','rf-select').attrs['aria-pressed'],'true')
    assert.equal(button(root,'▸ Потомки: 2','rf-toggle').attrs['aria-expanded'],'false')
    assert.equal(button(root,'Child','rf-select'),undefined,'child is not drawn before the request')
    assert.match(page(root),/Запуск «Parent» · потомков в модели: 2 · с журналом: 1 · не доставлено: 1/)
    assert.equal(button(root,'Parent','rf-select').attrs['aria-pressed'],'true')
    assert.doesNotMatch(page(root),/успешн|успеха|выполнено|заверш[её]н успешно|OK/i)
    button(root,'▸ Потомки: 2','rf-toggle').onclick()
    const toggle=button(root,'▾ Потомки: 2','rf-toggle')
    assert.equal(toggle.attrs['aria-expanded'],'true')
    assert.ok(all(root).some(n=>n.id===toggle.attrs['aria-controls']&&n.tagName==='UL'))
    assert.ok(line(root,'Родитель: шаг 2 · запрос beta. Журнал потомка не получен или не читается. Исход не известен.'))
    assert.ok(line(root,'Родитель: шаг 1 · запрос alpha'))
    assert.match(button(root,'Child','rf-select').owner.textContent,/нет записи о финише · событий: 2/)
    assert.equal(button(root,'Child','rf-select').attrs['aria-pressed'],'false')
    assert.equal(calls.at(-1).cursor,3)
    // The request to the time view carries the journal only, not the trace.
    view.destroy()
    assert.equal(root.children.length,0)
    assert.equal(calls.filter(c=>c==='destroy').length,calls.filter(c=>c!=='destroy').length,'every mounted time view is released')
    root.append(new Node('p'))
    view(family())
    assert.equal(root.children.length,1,'update after destroy does nothing')
  }finally{globalThis.mountTimeview=stub}
})

test('selection, expansion and event survive repeats, growth and a break; run change clears them',()=>{
  const stub=globalThis.mountTimeview
  const cursors=[]
  globalThis.mountTimeview=(box,model,cursor)=>{cursors.push(cursor);return{destroy(){}}}
  try{
    const root=frame(),view=mountRunFamily(root)
    const first=family()
    view(first)
    button(root,'▸','rf-toggle').onclick()
    button(root,'Child','rf-select').onclick()
    assert.equal(button(root,'Child','rf-select').attrs['aria-pressed'],'true')
    assert.match(page(root),/Родитель: шаг 1 · запрос alpha/)
    const rowBefore=button(root,'Child','rf-select'),runBefore=button(root,'Parent','rf-select').owner
    const drawn=cursors.length
    view(first)
    assert.equal(button(root,'Child','rf-select'),rowBefore,'a repeated delivery does not redraw')
    assert.equal(cursors.length,drawn)
    // Appended history after a break: same trace, longer prefix.
    const grown=family()
    grown.history.events.push(ev('request_ordered',4,{request:'gamma'}))
    view(grown)
    assert.equal(button(root,'Child','rf-select').attrs['aria-pressed'],'true')
    assert.equal(button(root,'▾','rf-toggle').attrs['aria-expanded'],'true')
    assert.notEqual(button(root,'Parent','rf-select').owner,runBefore,'new history is drawn')
    assert.match(page(root),/не доставлено: 2/)
    assert.doesNotMatch(page(root),/сброшены/)
    // The same run with a rewritten history is not glued to the old one either.
    const rewritten=family()
    rewritten.history.events[1]=ev('request_ordered',9,{request:'other'})
    view(rewritten)
    assert.equal(button(root,'▸ Потомки: 3','rf-toggle').attrs['aria-expanded'],'false')
    assert.equal(button(root,'Parent','rf-select').attrs['aria-pressed'],'true')
    assert.match(page(root),/История запуска заменена/)
    // onSelect reports the chosen run and event; the trace stays inside the model.
    const reports=[],other=frame()
    const seen=mountRunFamily(other,{onSelect:s=>reports.push(s)})
    const model=family()
    model.children[0].model.history.events.push(ev('request_sent',2,{request:'alpha'}))
    seen(model)
    button(other,'▸','rf-toggle').onclick()
    button(other,'Child','rf-select').onclick()
    assert.equal(reports.at(-1).index,2)
    assert.equal(reports.at(-1).code,'request_sent')
    assert.notEqual(reports.at(-1).key,model.children[0].model.history.trace)
    assert.equal(reports.at(-1).name,'Child')
    // Another run: same shape, other trace.
    const next=family()
    next.history.trace='trace/of/parent-1'
    next.children[0].model.history.trace='trace/of/parent-1/alpha'
    view(next)
    assert.equal(button(root,'Parent','rf-select').attrs['aria-pressed'],'true')
    assert.equal(button(root,'▸ Потомки: 2','rf-toggle').attrs['aria-expanded'],'false')
    assert.match(page(root),/Смена запуска: выбор и раскрытие сброшены/)
    view(null)
    assert.equal(root.children[0].children[2].children.length,0,'the tree is released')
    assert.equal(root.children[0].children[3].children.length,0,'the details are released')
  }finally{globalThis.mountTimeview=stub}
})

test('attempts, unconfirmed links, garbage and missing history are named, not guessed',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const root=frame(),view=mountRunFamily(root)
    const events=[ev('machine_started',0),ev('request_ordered',1,{request:'r'}),ev('request_ordered',5,{request:'r'}),ev('request_ordered',6,{request:'orphan'})]
    const model=run('t','<b>Name</b>',events,[link('r',7,run('t/r','Attempt',[])),{id:'no-order',step:null,model:run('t/x','Ghost',[ev('x_bad_code',1)])},null,7,'text'])
    model.children[0].model.children=[link('loop',1,model)]
    view(model)
    assert.equal(all(root).filter(n=>n.tagName==='B').length,0)
    button(root,'▸','rf-toggle').onclick()
    assert.ok(line(root,'Попыток в истории родителя: 2 (шаги 1, 5). С какой попыткой связан журнал, не известно.'))
    assert.ok(line(root,'Шаг родителя из модели (7) не совпадает с историей (1, 5).'))
    assert.ok(line(root,'Заказ потомка «no-order» не найден в истории родителя: связь не подтверждена.'))
    assert.ok(line(root,'Потомок без идентификатора запроса: связь не подтверждена.'))
    assert.ok(line(root,'Шаг родителя 6 → запрос orphan: журнал потомка не доставлен. Исход не известен.'))
    assert.equal(button(root,'Attempt','rf-select').attrs['aria-pressed'],'false')
    toggle(root,'▸ Потомки: 1').onclick()
    assert.ok(line(root,'Повтор запуска внутри своей ветви: вложение не показано.'))
    button(root,'Attempt','rf-select').onclick()
    assert.match(page(root),/Родитель: шаг неоднозначен \(1, 5\) · запрос r/)
    assert.match(page(root),/История не загружена: события и время не известны/)
    button(root,'Ghost','rf-select').onclick()
    assert.match(page(root),/Выбрано событие №1 из 1 · x_bad_code · шаг 1/)
    for(const bad of [undefined,null,{},[],{history:5,children:5,meta:'x'}])assert.doesNotThrow(()=>view(bad))
    view(null)
    assert.equal(root.children[0].children[2].children.length,0)
    assert.equal(root.children[0].children[3].children.length,0)
    view({children:[null,1,'a',{id:{},model:{}}]})
    assert.match(page(root),/Запуск «Без имени» · потомков в модели: 4 · с журналом: 1 · не доставлено: 3/)
    button(root,'▸','rf-toggle').onclick()
    assert.equal(all(root).filter(n=>n.body==='Потомок без идентификатора запроса: связь не подтверждена.').length,4)
    // A child declared without a readable journal.
    view({meta:{machine:'M'},history:{events:'no'},children:[{id:'q',step:1,model:'no'}]})
    assert.match(page(root),/Ключ запуска: отсутствует/)
    assert.match(page(root),/Смена запуска: выбор и раскрытие сброшены/)
    assert.equal(button(root,'▸ Потомки: 1','rf-toggle').attrs['aria-expanded'],'false')
    button(root,'▸','rf-toggle').onclick()
    assert.ok(line(root,'Журнал потомка не получен или не читается. Исход не известен.'))
  }finally{globalThis.mountTimeview=stub}
})

test('the real time view seeks the selected event; keyboard focus returns to the toggled button',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=mountTimeview
  try{
    const root=frame(),view=mountRunFamily(root)
    view(family())
    const toggle=button(root,'▸','rf-toggle')
    toggle.focus()
    toggle.onclick()
    assert.equal(document.activeElement.textContent,'▾ Потомки: 2')
    assert.equal(document.activeElement.dataset.rfFocus,toggle.dataset.rfFocus)
    button(root,'Child','rf-select').onclick()
    assert.match(page(root),/Выбрано событие №2 из 2 · request_closed · шаг 1/)
    const marks=all(root).filter(n=>n.tagName==='BUTTON'&&n.className==='tv-mark')
    assert.equal(marks.length,2)
    assert.equal(marks[1].attrs['aria-current'],'step')
    marks[0].onclick()
    assert.match(page(root),/Выбрано событие №1 из 2 · machine_started · шаг 0/)
    assert.equal(all(root).filter(n=>n.className==='tv-mark')[0].attrs['aria-current'],'step')
    assert.equal(button(root,'Child','rf-select').attrs['aria-pressed'],'true')
    assert.equal(all(root).filter(n=>n.className==='tv-scroll').length,1,'the old axis is released')
    assert.equal(all(root).filter(n=>n.className==='rf-tree')[0].children.length,1)
  }finally{globalThis.mountTimeview=stub}
})

test('local journals take the same path as the live model',()=>{
  const stub=globalThis.mountTimeview
  globalThis.mountTimeview=()=>({destroy(){}})
  try{
    const [parent]=executionForest([log('root','a'),log('root/a','z'),log('root/a/z')])
    const models=forestModels([parent])
    assert.deepEqual(Object.keys(models[0]).sort(),['children','history','meta'])
    const root=frame(),view=mountRunFamily(root)
    view(models[0])
    assert.match(page(root),/Запуск «Probe» · потомков в модели: 1 · с журналом: 1 · не доставлено: 0/)
    assert.doesNotMatch(page(root),/root\/a|NEVER_SHOW/)
    button(root,'▸','rf-toggle').onclick()
    assert.ok(line(root,'Родитель: шаг 1 · запрос a'))
    toggle(root,'▸ Потомки: 1').onclick()
    all(root).filter(n=>n.className==='rf-select').at(-1).onclick()
    assert.match(page(root),/Родитель: шаг 1 · запрос a → шаг 1 · запрос z/)
    // The same runs as a live model: the same path line and the same opaque key.
    const inner=parent.children[0].child,leaf=inner.children[0].child
    const model=run('root','Probe',parent.events,[link('a',1,run('root/a','Probe',inner.events,[link('z',1,run('root/a/z','Probe',leaf.events))]))])
    const live=frame()
    mountRunFamily(live)(model)
    button(live,'▸','rf-toggle').onclick()
    toggle(live,'▸ Потомки: 1').onclick()
    all(live).filter(n=>n.className==='rf-select').at(-1).onclick()
    assert.match(page(live),/Родитель: шаг 1 · запрос a → шаг 1 · запрос z/)
    assert.equal(page(root).match(/Ключ запуска: k[0-9a-f]+/)[0],page(live).match(/Ключ запуска: k[0-9a-f]+/)[0])
  }finally{globalThis.mountTimeview=stub}
})
