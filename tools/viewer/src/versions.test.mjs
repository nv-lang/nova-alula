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
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,removeAttribute(k){delete attrs[k]},
    getElementsByClassName(c){return walk(e).filter(x=>x!==e&&x.className===c)},
    get title(){return attrs.title??''},set title(v){attrs.title=String(v)},
    get className(){return attrs.class??''},set className(v){attrs.class=String(v)}}
  return e
}
const source=readFileSync(new URL('./versions.js',import.meta.url),'utf8')
// Descendants first so a method on the element itself can use it.
function walk(e){return [e,...e.children.flatMap(walk)]}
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
  assert.match(root.textContent,/события №1–№1\. События показаны из журнала, строки не привязаны/s)
})

test('the container is shown again after a paint without versions',()=>{
  const m=model([ev('A'),ev('B')],[version(0)])
  const {root}=paint({history:{events:[]}},0)
  assert.equal(root.hidden,true)
  paintVersions(root,m,1,()=>{})
  assert.equal(root.hidden,false)
  assert.match(root.textContent,/Версия · события №1–№2/)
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
  assert.equal(find(root,'vx-bound').length,1,'every segment after the first starts with a break mark')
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
  assert.match(bounds[0].textContent,/│ Разрыв · перенос состояния не подтверждён · до события №3 и с события №4\./)
  assert.equal(bounds[0].parent,segs[0].parent,'the boundary is between segments in reading order')
  const visits=find(root,'vx-go')
  const names=visits.map(v=>v.textContent)
  assert.deepEqual(names,[
    '◇ A · вход 1 · №1–№2','◇ B · вход 1 · №3','◇ A · вход 1 · №4','◇ B · вход 1 · №5',
    '● A · вход 2 · №6','◇ C · вход 1 · №8'])
  assert.deepEqual(visits.map(v=>v.getAttribute('aria-current')),[null,null,null,null,'step',null])
  assert.match(text(segs[0]),/Артефакт \| art-0 .* Контракт \| c-0/s)
  assert.match(text(segs[1]),/Артефакт \| v2 .* Участок \| события №4–№8 · курсор здесь/s)
  assert.match(text(root),/Версия · события №1–№3 .* Версия · события №4–№8/)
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
  assert.match(text(segs[0]),/Версия не подтверждена .* события №1–№2\. События показаны из журнала, строки не привязаны ни к одному дереву\./s)
  assert.equal(segs[0].getAttribute('data-active'),null)
  assert.equal(find(root,'vx-bound').length,1,'every segment after the first starts with a break mark')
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
  assert.equal(find(root,'vx-cmp').length,1)
  assert.equal(root.children.length,4)
})

test('review: starts [0,3] on 14 events own the tail without gaps',()=>{
  const events=Array.from({length:14},(_,i)=>ev('AB'[(i/4|0)%2]))
  const v0=version(0,{artifact:'old'}),v3=version(3,{artifact:'new'})
  const m=model(events,[v3,v0])
  assert.deepEqual([0,1,2,3,4,12,13].map(c=>versionAt(m,c)?.artifact),['old','old','old','new','new','new','new'])
  const {root}=paint(m,13)
  const segs=find(root,'vx-seg')
  assert.equal(segs.length,2)
  assert.equal(find(root,'vx-gap').length,0,'no unconfirmed stretch')
  assert.match(text(segs[0]),/Участок \| события №1–№3/)
  assert.match(text(segs[1]),/Участок \| события №4–№14 · курсор здесь/)
  assert.equal(find(root,'vx-bound').length,1)
})

test('seeking keeps the same buttons so the focused one is not replaced',()=>{
  const root=element('div')
  const m=model([ev('A'),ev('B'),ev('A'),ev('C')],[version(0),version(2)])
  const sought=[]
  paintVersions(root,m,0,i=>sought.push(i))
  const before=find(root,'vx-go'),boxes=find(root,'vx-seg'),children=[...root.children]
  assert.deepEqual(before.map(b=>b.getAttribute('aria-current')),['step',null,null,null])
  before[1].onclick()
  paintVersions(root,m,1,i=>sought.push(i))
  const after=find(root,'vx-go')
  assert.deepEqual(after,before,'same button nodes after the repaint')
  assert.deepEqual([...root.children],children,'nothing outside the segments is rebuilt')
  assert.deepEqual(boxes.map(b=>b.getAttribute('data-active')),['true',null])
  assert.deepEqual(after.map(b=>b.getAttribute('aria-current')),[null,'step',null,null])
  assert.deepEqual(after.map(b=>b.textContent),['◇ A · вход 1 · №1','● B · вход 1 · №2','◇ A · вход 1 · №3','◇ C · вход 1 · №4'])
  paintVersions(root,m,3,i=>sought.push(i))
  assert.deepEqual(find(root,'vx-go'),before)
  assert.deepEqual(boxes.map(b=>b.getAttribute('data-active')),[null,'true'])
  assert.deepEqual(after.map(b=>b.getAttribute('aria-current')),[null,null,null,'step'])
  assert.match(text(boxes[1]),/события №3–№4 · курсор здесь/)
  assert.doesNotMatch(text(boxes[0]),/курс здесь/)
  after[3].onclick()
  assert.deepEqual(sought,[1,3],'the kept buttons still seek through the latest seek')
  paintVersions(root,m,-1,()=>{})
  assert.deepEqual(find(root,'vx-go'),before)
  assert.equal(find(root,'vx-go').filter(b=>b.getAttribute('aria-current')==='step').length,0)
  assert.equal(sought.length,2,'the other seek of the last paint is used from now on')
})

test('a changed history or version rebuilds the container and drops the stale plan',()=>{
  const root=element('div')
  const a=model([ev('A'),ev('B')],[version(0)])
  paintVersions(root,a,0,()=>{})
  const first=find(root,'vx-go')[0]
  paintVersions(root,model([ev('A'),ev('B'),ev('C')],[version(0)]),0,()=>{})
  const grown=find(root,'vx-go')
  assert.notEqual(grown[0],first,'a new event is a new structure')
  assert.equal(grown.length,3)
  paintVersions(root,model([ev('A'),ev('B'),ev('C')],[version(0,{artifact:'renamed'})]),0,()=>{})
  assert.notEqual(find(root,'vx-go')[0],grown[0],'a changed version record is a new structure')
  assert.match(text(root),/Артефакт \| renamed/)
  paintVersions(root,{},0,()=>{})
  assert.equal(root.hidden,true)
  assert.equal(root.children.length,0)
  paintVersions(root,a,0,()=>{})
  assert.equal(root.hidden,false)
  assert.equal(find(root,'vx-go').length,2)
})

test('the fixture is named as the source and no migration is claimed as confirmed',()=>{
  const m=model([ev('A'),ev('B'),ev('A')],[version(0),version(1),version(2)])
  const {root}=paint(m,1)
  assert.match(text(root),/^Версии сценария \| Внешняя фикстура\./)
  assert.doesNotMatch(root.textContent,/миграц|Граница смены версии|действует следующая версия/i)
  const bounds=find(root,'vx-bound')
  assert.equal(bounds.length,2,'one break mark before each segment after the first')
  for(const b of bounds){
    assert.match(b.textContent,/│ Разрыв · перенос состояния не подтверждён · до события №\d+ и с события №\d+\./)
    assert.equal(b.parent,bounds[0].parent)
  }
  assert.match(paint(model([], [version(0)])).root.textContent,/Внешняя фикстура\./)
})

test('a kept button seeks through the seek of the latest paint, not a stale one',()=>{
  const root=element('div')
  const m=model([ev('A'),ev('B')],[version(0)])
  paintVersions(root,m,0,()=>{throw new Error('stale seek was called')})
  const button=find(root,'vx-go')[1]
  const sought=[]
  paintVersions(root,m,1,i=>sought.push(i))
  assert.equal(find(root,'vx-go')[1],button,'same structure keeps the node')
  button.onclick()
  assert.deepEqual(sought,[1])
})

const migration=(extra={})=>({status:'attested',report_sha256:'a'.repeat(64),receipt_sha256:'b'.repeat(64),...extra})

test('an attested migration confirms only boundaries a version claims; a gap stays a break',()=>{
  // Starts cover the journal from 0; only a doubled claim opens a gap between versions.
  const m=model([ev('A'),ev('B'),ev('C'),ev('D')],[version(0,{artifact:'old'}),version(1),version(1,{artifact:'dup'}),version(3)],{migration:migration()})
  const {root}=paint(m,1)
  assert.match(text(root),/Закреплённый отчёт migration-evidence · SHA256 a{64}/)
  assert.doesNotMatch(text(root),/Квитанция хозяина · SHA256 b{64}/)
  const segs=find(root,'vx-seg')
  assert.equal(segs.length,3,'version, gap, version')
  assert.match(text(segs[1]),/Версия не подтверждена/)
  const bounds=find(root,'vx-bound')
  assert.equal(bounds.length,2,'one break mark before each segment after the first')
  assert.match(bounds[0].textContent,/│ Разрыв · перенос состояния не подтверждён · до события №1 и с события №2\./)
  assert.match(bounds[1].textContent,/Разрыв/)
  assert.doesNotMatch(bounds[1].textContent,/засвидетельствован/)
  const full=paint(model([ev('A'),ev('B')],[version(0),version(1)],{migration:migration()}),1).root
  assert.equal(find(full,'vx-bound').length,1)
  assert.match(find(full,'vx-bound')[0].textContent,/Перенос состояния засвидетельствован хозяином/)
  const plain=paint(model([ev('A'),ev('B')],[version(0),version(1)],{migration:{status:'failed',report_sha256:'a'.repeat(64)}}),1).root
  assert.match(find(plain,'vx-bound')[0].textContent,/│ Разрыв/)
})

test('an attestation is not drawn from an unpinned report and no hash is invented',()=>{
  const events=[ev('A'),ev('B')]
  for(const bad of [{status:'attested'},{status:'attested',receipt_sha256:'b'.repeat(64)},{status:'attested',report_sha256:'  '}]){
    const {root}=paint(model(events,[version(0),version(1)],{migration:bad}),1)
    assert.match(find(root,'vx-bound')[0].textContent,/│ Разрыв/,'no pinned report, no attestation')
    assert.doesNotMatch(root.textContent,/Квитанция хозяина|засвидетельствован/)
  }
  const noReceipt=paint(model(events,[version(0),version(1)],{migration:migration({receipt_sha256:undefined})}),1).root
  assert.doesNotMatch(find(noReceipt,'vx-bound')[0].textContent,/засвидетельствован/)
  assert.doesNotMatch(noReceipt.textContent,/Квитанция хозяина/)
  for(const bad of [null,7,{}].map(v=>({report_sha256:v,receipt_sha256:v}))){
    const {root}=paint(model(events,[version(0)],{migration:bad}),0)
    assert.doesNotMatch(root.textContent,/undefined|null|NaN|\[object/)
    assert.match(root.textContent,/migration-evidence · SHA256 не указан/)
  }
  const odd=paint(model(events,[version(0)],{migration:{report_sha256:'x'}}),0).root
  assert.match(odd.textContent,/Некорректное свидетельство/)
  assert.doesNotMatch(odd.textContent,/Квитанция хозяина/)
})

test('visits are list items of buttons and titles count events from one',()=>{
  const {root}=paint(model([ev('A'),ev('B'),ev('A'),ev('C')],[version(0)]),0)
  for(const b of find(root,'vx-go')){
    assert.equal(b.tagName,'button')
    assert.equal(b.parent.tagName,'li')
    assert.equal(b.parent.parent.tagName,'ul')
    assert.equal(b.parent.parent.className,'vx-visits')
    assert.equal(b.parent.style.minWidth,'0')
    assert.match(b.title,/^№\d+ · /)
  }
  const titles=find(root,'vx-go').map(b=>b.title)
  assert.deepEqual(titles,['№1 · A · вход 1','№2 · B · вход 1','№3 · A · вход 2','№4 · C · вход 1'])
  assert.equal(find(root,'vx-go')[2].textContent,'◇ A · вход 2 · №3','the visible number matches the title')
})

function boundary(before, after) {
  const tree = rows => ({meta:{initial:'Wait'}, states:[{node:{name:'Wait'}, rows}], common:[], ends:[]})
  const m = model([ev('A'),ev('B')],[version(0,{tree:tree(before)}),version(1,{tree:tree(after)})])
  return text(find(paint(m,0).root,'vx-cmp')[0])
}
test('real projected node and rule number identify changed targets and restart',()=>{
  const row = {n:1,event:'answer',to:'Done',guard:'>=',restart:false}
  const out = boundary([row],[{...row,to:'Failed',guard:'<',restart:true}])
  assert.match(out,/Wait#1.*Done.*>=.*Wait#1.*Failed.*перезапуск/)
  assert.match(out,/разные входные данные/)
  assert.match(boundary([row,row],[row]),/Нельзя однозначно/)
  assert.doesNotMatch(boundary([row],[{...row,guard:'SECRET'}]),/SECRET/)
})
