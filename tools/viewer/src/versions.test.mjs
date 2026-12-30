// Unit tests for the version track. Pure Node, no browser: node --test tools/viewer/src/versions.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'

// Smallest document stub: elements with text, children, style and attributes. No HTML parsing at all.
function element(tag){
  const kids=[],attrs={}
  const e={tagName:tag,children:kids,style:new Proxy({},{set:(o,k,v)=>{o[k]=String(v);return true}}),onclick:null,hidden:false,parent:null,
    get textContent(){return (e._text||'')+kids.map(k=>k.textContent).join('')},
    set textContent(v){e._text=String(v);kids.length=0},
    append(...n){for(const x of n){x.parent=e;kids.push(x)}},
    replaceChildren(...n){for(const x of kids)x.parent=null;kids.length=0;e._text='';e.append(...n)},
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,
    get title(){return attrs.title??''},set title(v){attrs.title=String(v)},
    get className(){return attrs.class??''},set className(v){attrs.class=String(v)}}
  return e
}
const source=readFileSync(new URL('./versions.js',import.meta.url),'utf8')
const walk=e=>[e,...e.children.flatMap(walk)]
const text=e=>walk(e).filter(x=>x._text).map(x=>x._text).join(' | ')
const find=(e,cls)=>walk(e).filter(x=>x.className===cls)

function paint(model,cursor=-1){
  const root=element('div'),sibling=element('p');sibling.textContent='сосед'
  const holder=element('div');holder.append(root,sibling)
  const sought=[]
  globalThis.document={createElement:element}
  const view=model
  paintVersions(root,view,cursor,i=>sought.push(i))
  return {root,sought,sibling,holder}
}
const ev=(state,code='event_accepted',extra={})=>({record:{state,step:0,...extra},code})
const flat=state=>({record:{},code:'machine_started',state})
const version=(start,extra={})=>({start,artifact:'art-'+start,contract:'c-'+start,tree:{meta:{},states:['a'],ends:[],common:{}},...extra})
const model=(events,versions,extra={})=>({meta:{},states:[],history:{events,step:0,state:'',taken:[],journal:[]},versions,...extra})
const {versionAt,paintVersions}=await import('./versions.js')

test('ordinary mode: no versions means null and an emptied hidden container',()=>{
  for(const m of [{},model([ev('A')]),model([ev('A')],[]),model([ev('A')],null),model([ev('A')],'v1'),model([ev('A')],[{artifact:'x'}]),model([ev('A')],[version('x')])]){
    assert.equal(versionAt(m,0),null)
    const {root,sibling}=paint(m,0)
    assert.equal(root.hidden,true)
    assert.equal(root.children.length,0)
    assert.equal(root.textContent,'')
    assert.equal(sibling.textContent,'сосед','the sibling is not touched')
  }
})

test('versions that start outside the journal bind nothing and say so',()=>{
  const m=model([ev('A')],[version(3),version(9)])
  assert.equal(versionAt(m,0),null)
  const {root}=paint(m,0)
  assert.equal(root.hidden,false,'versions are declared, so the track stays visible')
  assert.equal(find(root,'vx-seg').length,1)
  assert.match(text(root),/Версия не подтверждена/)
  assert.equal(find(root,'vx-bound').length,0)
  assert.deepEqual(find(root,'vx-go').map(b=>b.textContent),['● A · вход 1 · №1'])
})

test('the container is shown again after a paint without versions',()=>{
  const m=model([ev('A'),ev('B')],[version(0)])
  const {root}=paint({history:{events:[]}},0)
  assert.equal(root.hidden,true)
  paintVersions(root,m,1,()=>{})
  assert.equal(root.hidden,false)
  assert.match(root.textContent,/Версия с события №1/)
})

test('versionAt follows journal order across the confirmed boundary',()=>{
  const events=[ev('A'),ev('B'),ev('C'),ev('A'),ev('B')]
  const v0=version(0),v1=version(3,{artifact:'new',contract:'c2'}),v2=version(4,{artifact:'third'})
  const m=model(events,[v1,v0,v2].reverse())
  assert.equal(versionAt(m,0),v0)
  assert.equal(versionAt(m,2),v0)
  assert.equal(versionAt(m,3),v1)
  assert.equal(versionAt(m,4),v2)
})

test('versionAt is null outside the history and for a cursor nobody claims',()=>{
  const v=version(2)
  const m=model([ev('A'),ev('A'),ev('B')],[v])
  for(const c of [-1,-5,m.history.events.length,m.history.events.length+4,1.5,'2',null,undefined,NaN])assert.equal(versionAt(m,c),null)
  assert.equal(versionAt(m,2),v,'the claimed position is still returned')
  assert.equal(versionAt(m,0),null,'events before the first start are not bound to any version')
  assert.equal(versionAt(model([],[version(0)]),0),null,'no events, no version at any cursor')
})

test('two records claiming one start are not a confirmed binding',()=>{
  const a=version(1),b=version(1,{artifact:'other'}),c=version(3)
  const m=model([ev('A'),ev('A'),ev('A'),ev('A')],[a,b,c])
  assert.equal(versionAt(m,1),null)
  assert.equal(versionAt(m,2),null)
  assert.equal(versionAt(m,3),c)
  const {root}=paint(m,1)
  assert.match(root.textContent,/Версия не подтверждена/)
  assert.equal(find(root,'vx-seg').length,2,'one merged gap, one version')
  assert.equal(find(root,'vx-bound').length,0,'a gap is not a migration boundary')
  assert.match(text(find(root,'vx-seg')[0]),/события №1–№3/,'events 1–3 are one unconfirmed stretch')
})

test('paint shows segments, boundary, visits and repeated entries in journal order',()=>{
  const events=[ev('A'),ev('A'),ev('B'),flat('A'),ev('B'),ev('A'),{record:{step:3},code:'snapshot_ordered'},ev('C')]
  const {root,sought}=paint(model(events,[version(0),version(3,{artifact:'v2'})]),5)
  assert.equal(root.hidden,false)
  const segs=find(root,'vx-seg')
  assert.equal(segs.length,2)
  assert.equal(segs[0].getAttribute('data-active'),null)
  assert.equal(segs[1].getAttribute('data-active'),'true')
  const bounds=find(root,'vx-bound')
  assert.equal(bounds.length,1)
  assert.match(bounds[0].textContent,/Граница смены версии: после события №3/)
  assert.equal(bounds[0].parent,segs[0].parent,'the boundary is between segments in reading order')
  const visits=find(root,'vx-go')
  const names=visits.map(v=>v.textContent)
  assert.deepEqual(names,[
    '◇ A · вход 1 · №1–№2','◇ B · вход 1 · №3','◇ A · вход 1 · №4','◇ B · вход 1 · №5',
    '● A · вход 2 · №6','◇ C · вход 1 · №8'])
  assert.deepEqual(visits.map(v=>v.getAttribute('aria-current')),[null,null,null,null,'step',null])
  assert.match(text(segs[0]),/Артефакт \| art-0 .* Контракт \| c-0/s)
  assert.match(text(segs[1]),/Артефакт \| v2 .* Участок \| события №4–№8 · текущая версия/s)
  assert.match(text(root),/Версия с события №1 .* Версия с события №4/)
  visits[3].onclick()
  visits[4].onclick()
  assert.deepEqual(sought,[4,5],'a visit seeks its first event and later entries do not replace earlier ones')
})

test('a missing tree keeps events and refuses to bind lines to another version',()=>{
  const events=[ev('A'),ev('B'),ev('A')]
  const {root}=paint(model(events,[version(0,{tree:null,artifact:'old'})]),2)
  assert.match(text(root),/Дерево \| отсутствует: события сохранены, строки к другой версии не привязаны/s)
  assert.match(text(root),/Артефакт \| old/)
  const visits=find(root,'vx-go')
  assert.deepEqual(visits.map(v=>v.textContent),['◇ A · вход 1 · №1','◇ B · вход 1 · №2','● A · вход 2 · №3'])
  assert.match(visits[2].title,/· дерево отсутствует$/)
})

test('unknown identifiers and shapes are stated as unknown, never invented',()=>{
  const events=[ev('A')]
  for(const [tree,expected] of [[undefined,/Дерево \| отсутствует/],[{meta:{}},/закреплено · состояний: неизвестно/],['x',/неизвестного вида/],[{states:'x'},/состояний: неизвестно/],[{states:[]},/состояний: 0/]]){
    const {root}=paint(model(events,[{start:0,tree}]),0)
    assert.match(text(root),expected)
    assert.match(text(root),/Артефакт \| не указан \| Контракт \| не указан/)
  }
  const {root}=paint(model(events,[version(0,{artifact:'  ',contract:7})]),0)
  assert.match(text(root),/Артефакт \| не указан \| Контракт \| не указан/)
})

test('a segment without a state entry says so; stateless events are not visits',()=>{
  const {root}=paint(model([{code:'machine_started'},{code:'x',record:{state:''}}],[version(0)]),1)
  assert.match(text(root),/Входов в состояние в участке нет/)
  assert.equal(find(root,'vx-go').length,0)
})

test('an unconfirmed lead is a gap that offers its events without a tree claim',()=>{
  const events=[ev('X'),ev('Y'),ev('A'),ev('Y')]
  const {root,sought}=paint(model(events,[version(2)]),1)
  const segs=find(root,'vx-seg')
  assert.equal(segs.length,2)
  assert.match(text(segs[0]),/Версия не подтверждена .* строки не привязаны ни к одному дереву\. события №1–№2/s)
  assert.equal(segs[0].getAttribute('data-active'),null)
  assert.equal(find(root,'vx-bound').length,0,'a gap is not a migration boundary')
  assert.deepEqual(segs[0].children.at(-1).children.map(b=>b.textContent),['◇ X · вход 1 · №1','● Y · вход 1 · №2'])
  assert.match(text(segs[1]),/Y · вход 1/s,'entry count restarts inside the version')
  find(segs[1],'vx-go')[0].onclick()
  assert.deepEqual(sought,[2])
})

test('one event per version still draws one visit per segment',()=>{
  const {root}=paint(model([ev('A'),ev('A')],[version(0,{artifact:'one'}),version(1,{artifact:'two'})]),0)
  assert.deepEqual(find(root,'vx-go').map(b=>b.textContent),['● A · вход 1 · №1','◇ A · вход 1 · №2'])
  assert.equal(find(root,'vx-bound').length,1)
})

test('only textContent carries model strings and the model is never changed',()=>{
  const poison='<img src=x onerror=alert(1)>"\'&'
  const events=Object.freeze([Object.freeze(ev(poison)),Object.freeze(ev('B'))])
  const versions=Object.freeze([Object.freeze(version(0,{artifact:poison,contract:poison,tree:null})),Object.freeze(version(1,{artifact:'n'}))])
  const m=Object.freeze(model(events,versions))
  const before=JSON.stringify(m)
  const {root,holder}=paint(m,1)
  assert.equal(JSON.stringify(m),before)
  assert.equal(holder.parent,null)
  assert.match(root.textContent,/<img src=x onerror=alert\(1\)>"'&/)
  for(const x of walk(root))assert.ok(x.tagName==='title'||!('innerHTML' in x))
  assert.doesNotMatch(source,/\binnerHTML\b|\bouterHTML\b|insertAdjacentHTML|document\.write|eval\(|new Function|setTimeout|setInterval|fetch\(|querySelector|getElementById/)
  const go=find(root,'vx-go')
  assert.equal(go.length,2)
  assert.ok(go.every(b=>b.tagName==='button'&&typeof b.onclick==='function'&&b.title))
})

test('layout rules keep the track inside narrow and wide screens',()=>{
  const events=Array.from({length:12},(_,i)=>ev('S'+i))
  const {root}=paint(model(events,[version(0),version(3),version(9)]),11)
  const row=find(root,'vx-row')[0]
  assert.equal(row.style.flexWrap,'wrap')
  assert.equal(row.style.display,'flex')
  for(const s of find(root,'vx-seg')){
    assert.equal(s.style.minWidth,'0')
    assert.equal(s.style.overflowWrap,'anywhere')
    assert.match(s.style.flex,/^1 1 /)
  }
  for(const b of find(root,'vx-go')){
    assert.equal(b.style.minHeight,'44px')
    assert.equal(b.style.minWidth,'0')
    assert.equal(b.style.maxWidth,'100%')
    assert.equal(b.style.overflowWrap,'anywhere')
  }
  assert.equal(find(root,'vx-bound')[0].style.flexBasis,'100%')
  const widths=walk(root).filter(x=>x.style.width).map(x=>x.style.width)
  assert.deepEqual(widths,[],'no fixed widths that could overflow a 360px screen')
})

test('painting into the same root replaces the previous content and keeps one cursor mark',()=>{
  const root=element('div')
  const m=model([ev('A'),ev('B'),ev('C')],[version(0),version(1)])
  globalThis.document={createElement:element}
  paintVersions(root,m,0,()=>{})
  paintVersions(root,m,2,()=>{})
  assert.equal(find(root,'vx-go').filter(b=>b.getAttribute('aria-current')==='step').length,1)
  assert.equal(find(root,'vx-seg').length,2)
  assert.equal(root.children.length,3)
})
