// Unit tests for the trail of the selected event. Pure Node, no browser:
//   node --test tools/viewer/src/trail.test.mjs
// trail.js is loaded the way the host serves it: concatenated after versions.js in one module.
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'

// Smallest document stub: elements with text, children, style and attributes. No HTML parsing.
function element(tag){
  const kids=[],attrs={}
  const e={tagName:tag,children:kids,style:{},onclick:null,hidden:false,parent:null,
    get textContent(){return (e._text||'')+kids.map(k=>k.textContent).join('')},
    set textContent(v){e._text=String(v);kids.length=0},
    append(...n){for(const x of n){x.parent=e;kids.push(x)}},
    replaceChildren(...n){for(const x of kids)x.parent=null;kids.length=0;e._text='';e.append(...n)},
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,removeAttribute(k){delete attrs[k]},
    get title(){return attrs.title??''},set title(v){attrs.title=String(v)},
    get className(){return attrs.class??''},set className(v){attrs.class=String(v)}}
  return e
}
const walk=e=>[e,...e.children.flatMap(walk)]
const find=(root,cls)=>walk(root).filter(x=>x.className.split(' ').includes(cls))
const text=e=>walk(e).filter(x=>x._text).map(x=>x._text).join(' | ')

const part=f=>readFileSync(new URL('./'+f,import.meta.url),'utf8')
const combined=part('versions.js')+'\n'+part('trail.js')
assert.equal(/\bimport\b/.test(part('trail.js')),false,'trail.js has no imports: it shares the module scope')
const {versionAt}=await import('data:text/javascript;base64,'+Buffer.from(part('versions.js')).toString('base64'))
const {paintTrail}=await import('data:text/javascript;base64,'+Buffer.from(combined).toString('base64'))
assert.equal(typeof paintTrail,'function')

let made=0
function paint(model,cursor=-1){
  const root=element('div'),sibling=element('p');sibling.textContent='сосед'
  const holder=element('div');holder.append(root,sibling)
  const sought=[]
  made=0
  globalThis.document={createElement:t=>{made++;return element(t)}}
  paintTrail(root,model,cursor,i=>sought.push(i))
  return {root,sought,sibling,holder}
}
const T0=1767225600123
const ev=(state,code='event_accepted',extra={},top={})=>({code,record:{state,step:0,at:T0,...extra},...top})
const version=(start,extra={})=>({start,artifact:'art-'+start,contract:'c-'+start,tree:{meta:{},states:['a'],ends:[],common:{}},...extra})
const model=(events,versions=[],extra={})=>({meta:{},states:[],history:{events,step:0,state:'',taken:[],journal:[]},versions,...extra})
const slots=root=>find(root,'tr-slot')
const go=root=>find(root,'tr-go')

test('no history leaves the trail empty and hidden, and a repaint creates nothing',()=>{
  const {root,sibling}=paint(model([]))
  assert.equal(root.hidden,true)
  assert.equal(root.children.length,0)
  assert.equal(sibling.textContent,'сосед','the sibling is untouched')
  paintTrail(root,model([]),0,()=>{})
  assert.equal(root.children.length,0)
  const bare=element('div')
  paintTrail(bare,{},0,()=>{})
  assert.equal(bare.hidden,true)
  assert.equal(bare.children.length,0)
})

test('the selected event shows its recorded state, time and code in Russian',()=>{
  const events=[ev('A'),ev('B','request_sent',{at:T0+1500,step:7})]
  const {root}=paint(model(events),1)
  assert.equal(root.hidden,false)
  const [prev,cur]=slots(root)
  assert.equal(cur.className,'tr-slot tr-slot--current')
  assert.equal(cur.hidden,false)
  assert.match(text(cur),/^Выбранное событие \| Событие №2 из 2/)
  assert.match(text(cur),/Состояние: B/)
  assert.match(text(cur),/Время: 2026-01-01 00:00:01\.623 UTC/)
  assert.match(text(cur),/Код: Запрос отправлен · шаг 7/)
  assert.equal(cur.children[1].getAttribute('aria-current'),'step')
  assert.doesNotMatch(text(root),/request_sent/,'a known code is named, not echoed')
  assert.match(text(prev),/^Предыдущее событие \| Событие №1 из 2/)
  assert.match(text(prev),/Состояние: A/)
  assert.match(text(prev),/Время: .* на 1,50 с раньше/)
  assert.match(text(prev),/Код: Событие принято · шаг 0/)
  assert.equal(prev.children[1].tagName,'button')
  assert.equal(slots(root)[2].hidden,true,'no event after the last one')
  assert.match(text(slots(root)[2]),/^История заканчивается на событии №2/)
})

test('the neighbours seek by absolute index of the journal',()=>{
  const events=[ev('A'),ev('A'),ev('B'),ev('B','snapshot_ordered'),ev('C')]
  const {root,sought}=paint(model(events),2)
  const buttons=go(root)
  assert.deepEqual(buttons.map(b=>b.getAttribute('data-index')),['1','3'])
  assert.match(buttons[0].title,/№2/)
  buttons[0].onclick();buttons[1].onclick()
  assert.deepEqual(sought,[1,3])
})

test('a version segment boundary stops the trail',()=>{
  const events=[ev('A'),ev('A'),ev('B'),ev('B'),ev('B'),ev('C')]
  const m=model(events,[version(0),version(2,{artifact:'v2'}),version(5,{artifact:'v3'})])
  assert.equal(versionAt(m,2)?.artifact,'v2')
  const {root,sought}=paint(m,2)
  let [prev,cur,next]=slots(root)
  assert.equal(prev.hidden,true,'event №2 belongs to the previous version')
  assert.match(text(prev),/Событие №2 относится к другому участку/)
  assert.match(text(cur),/Событие №3 из 6 · в участке №1 · индекс 2/)
  assert.equal(next.hidden,false)
  assert.match(text(next),/Состояние: B/)
  assert.match(text(root),/Участок версии · артефакт v2 · с события №3/)
  go(root).filter(b=>b.onclick).forEach(b=>b.onclick())
  assert.deepEqual(sought,[3],'only the neighbour inside the segment is reachable')
  paintTrail(root,m,4,()=>{})
  ;[prev,cur,next]=slots(root)
  assert.equal(prev.hidden,false)
  assert.equal(next.hidden,true,'event №6 starts the next version')
  assert.match(text(next),/Событие №6 относится к другому участку/)
})

test('an unconfirmed position proves no neighbour',()=>{
  const events=[ev('A'),ev('A'),ev('B'),ev('B')]
  const m=model(events,[version(2)])  // events №1–№2 are a gap
  assert.equal(versionAt(m,1),null)
  const {root,sought}=paint(m,1)
  const [prev,cur,next]=slots(root)
  assert.equal(prev.hidden,true);assert.equal(next.hidden,true)
  assert.equal(cur.hidden,false)
  assert.match(text(cur),/Состояние: A/)
  assert.doesNotMatch(text(cur),/в участке/)
  assert.match(text(root),/Версия выбранного события не подтверждена/)
  assert.equal(go(root).filter(b=>b.onclick).length,0)
  assert.deepEqual(sought,[])
})

test('a history without versions is one segment',()=>{
  const events=[ev('A'),ev('B')]
  const {root}=paint(model(events),0)
  const [prev,cur,next]=slots(root)
  assert.equal(prev.hidden,true)
  assert.match(text(prev),/^Начало истории/)
  assert.equal(next.hidden,false)
  assert.match(text(next),/Событие №2 из 2 · индекс 1/)
  assert.match(text(root),/История не разделена на версии/)
})

test('a cursor outside the history selects nothing and seeks nowhere',()=>{
  const events=[ev('A'),ev('B')]
  for(const c of [-1,2,5,1.5,'1',null,undefined,NaN]){
    const {root,sought}=paint(model(events),c)
    assert.equal(root.hidden,false)
    const [prev,cur,next]=slots(root)
    assert.equal(prev.hidden,true);assert.equal(next.hidden,true)
    assert.match(text(cur),/Событие не выбрано/)
    assert.doesNotMatch(text(cur),/Состояние|Код|Время/)
    assert.equal(go(root).some(b=>b.onclick),false)
    assert.deepEqual(sought,[])
  }
})

test('a new cursor keeps every node and creates none',()=>{
  const events=[ev('A'),ev('B'),ev('C'),ev('D')]
  const m=model(events,[version(0)])
  const {root}=paint(m,1)
  made=0
  const before=walk(root)
  paintTrail(root,m,2,()=>{})
  assert.equal(made,0,'a repaint of the same structure creates no element')
  assert.deepEqual(walk(root),before)
  const [prev,cur,next]=slots(root)
  assert.match(text(cur),/Состояние: C/)
  assert.match(text(prev),/Состояние: B/)
  assert.match(text(next),/Состояние: D/)
  assert.deepEqual(go(root).map(b=>b.getAttribute('data-index')),['1','3'])
  const moved=go(root)[1];moved.onclick()
  // A new history is a new structure; a new version layout of the same events too.
  made=0
  paintTrail(root,model(events,[version(0),version(2)]),2,()=>{})
  assert.ok(made>0,'another version layout rebuilds the container')
})

test('records without a state, time or step show a dash, payloads never reach the page',()=>{
  const marker='PAYLOAD-8b1e'
  const events=[
    {code:'snapshot_ordered',record:{state:'A',step:2,at:T0,payload:{input:marker}}},
    {code:'snapshot_ordered',record:{step:1,at:T0+10,payload:marker,taken:['r#1']}},
    {code:'weird code\n'+marker,record:{state:marker,at:'yesterday',step:'1',data:marker}},
    ev('C')]
  const {root}=paint(model(events),1)
  const [prev,cur,next]=slots(root)
  // State and step are the record's own: a marker put there is a stated value, not a payload.
  assert.doesNotMatch(text(root),/yesterday|taken|\[object|"state"/)
  assert.match(text(cur),/Состояние: —/)
  assert.match(text(cur),/Время: 2026-01-01 00:00:00\.133 UTC/)
  assert.match(text(cur),/Код: Снимок · шаг 1/)
  assert.match(text(prev),/Состояние: A/)
  assert.match(text(prev),/на 10 мс раньше/)
  assert.match(text(next),/Состояние: PAYLOAD-8b1e/,'a state is read where the record states it')
  assert.match(text(next),/Время: —(?= \||$)/)
  assert.match(text(next),/Код: событие без названия · шаг —/,'an unknown code is not echoed')
  assert.doesNotMatch(text(root),/Событие №4 из 4 · индекс 3/)
  assert.match(text(next),/Событие №3 из 4 · индекс 2/)
})

test('a flat record outside record and an unstamped neighbour are read without guessing',()=>{
  const events=[{code:'machine_started',state:'S0'},{code:'event_accepted',record:{state:'S1',step:1}},ev('S2')]
  const {root}=paint(model(events),1)
  const [prev,cur,next]=slots(root)
  assert.match(text(prev),/Состояние: S0/)
  assert.match(text(prev),/Код: Старт · шаг —/)
  assert.match(text(prev),/Время: —(?= \||$)/)
  assert.match(text(cur),/Время: —(?= \||$)/)
  assert.match(text(next),/Время: 2026-01-01 00:00:00\.123 UTC(?= \||$)/,'a stamped neighbour states its own time; no difference without both stamps')
  paintTrail(root,model([ev('A',{at:T0},{at:T0}),ev('B')]),0,()=>{})
  assert.match(text(slots(root)[2]),/в тот же момент/)
})

test('rounded seconds carry into the next minute on both sides',()=>{
  const events=[ev('A'),ev('B','event_accepted',{at:T0+119500}),ev('C','event_accepted',{at:T0+238999})]
  const [prev,,next]=slots(paint(model(events),1).root)
  assert.match(text(prev),/на 2 мин 0 с раньше/)
  assert.match(text(next),/на 1 мин 59 с позже/)
})
