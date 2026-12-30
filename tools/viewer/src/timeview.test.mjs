// Unit tests for the time view. Pure Node, no browser: node --test tools/viewer/src/timeview.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'

// Smallest document stub: elements with text, children, style and attributes. No HTML parsing at all.
function element(tag){
  const kids=[],attrs={}
  const e={tagName:tag,children:kids,style:new Proxy({},{set:(o,k,v)=>{o[k]=String(v);return true}}),dataset:{},onclick:null,hidden:false,
    get textContent(){return (e._text||'')+kids.map(k=>k.textContent).join('')},
    set textContent(v){e._text=String(v);kids.length=0},
    append(...n){for(const x of n){x.parent=e;kids.push(x)}},
    replaceChildren(...n){kids.length=0;e._text='';e.append(...n)},
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,
    get title(){return attrs.title??''},set title(v){attrs.title=String(v)},
    get className(){return attrs.class??''},set className(v){attrs.class=String(v)}}
  return e
}
const source=readFileSync(new URL('./timeview.js',import.meta.url),'utf8')
const walk=e=>[e,...e.children.flatMap(walk)]
const text=e=>walk(e).filter(x=>x._text).map(x=>x._text).join(' | ')
const find=(e,cls)=>walk(e).filter(x=>x.className===cls)
const near=(a,b)=>assert.ok(Math.abs(parseFloat(a)-b)<0.01,a+' ≉ '+b)

function mount(model,cursor=-1){
  const root=element('div')
  const sought=[]
  globalThis.document={createElement:element}
  const view=mountTimeview(root,model,cursor,i=>sought.push(i))
  return {root,sought,view}
}
const ev=(step,at,code,request)=>({record:{state:'S',step,...(request?{request}:{}),...(at===undefined?{}:{at})},code})
const model=(events,extra={})=>({meta:{machine:'M',initial:'S'},states:[],history:{artifact:'a',step:0,state:'S',events,taken:[],journal:[],...extra}})
const {mountTimeview}=await import('./timeview.js')

test('no history or no events says so and draws no axis',()=>{
  for(const m of [{meta:{}},model([],{events:null})]){
    const {root}=mount(m)
    assert.match(text(root),/История не загружена/)
    assert.equal(find(root,'tv-mark').length,0)
  }
  assert.match(mount(model([])).root.textContent,/Событий в истории нет/)
})

test('events are placed by record.at in time order, not by history order',()=>{
  const {root,sought}=mount(model([ev(0,1000,'machine_started'),ev(2,5000,'machine_finished'),ev(1,3000,'event_accepted')]),2)
  const marks=find(root,'tv-mark')
  assert.equal(marks.length,3)
  assert.deepEqual(marks.map(m=>m.style.left),['calc(0% - 8px)','calc(50% - 8px)','calc(100% - 8px)'])
  assert.equal(marks[1].getAttribute('aria-current'),'step','cursor follows the history index')
  assert.equal(marks.map(m=>m.getAttribute('aria-current')).filter(Boolean).length,1)
  marks[1].onclick()
  assert.deepEqual(sought,[2])
  assert.match(marks[0].title,/шаг 0 · Старт/)
  assert.match(text(root),/1970-01-01 00:00:01\.000 UTC → 1970-01-01 00:00:05\.000 UTC · 4,00 с/)
})

test('events without a usable time are listed, never placed',()=>{
  const {root}=mount(model([ev(0,1000,'machine_started'),ev(1,undefined,'event_accepted'),ev(2,'x','engine_resumed'),
    ev(3,0,'snapshot_ordered'),ev(4,-40000,'machine_finished')]),1)
  assert.equal(find(root,'tv-mark').length,3)
  assert.match(text(root),/Без отметки времени \(2\)/)
  assert.deepEqual(find(root,'tv-missing-item').map(b=>b.textContent),['№2 · Событие принято','№3 · Возобновление'])
  assert.match(text(root),/1969-12-31 23:59:20\.000 UTC → 1970-01-01 00:00:01\.000 UTC/,'negative stamps are valid instants')
  assert.match(text(root),/№5 → №4 · 40,00 с · шаг 4 → шаг 3 \| №4 → №1 · 1,00 с/,'gaps follow time order')
  assert.equal(find(root,'tv-missing-item')[0].getAttribute('aria-current'),'step')
})

test('intervals join neighbours in time and report real durations',()=>{
  const {root,sought}=mount(model([ev(0,0,'machine_started'),ev(1,250,'event_accepted'),ev(2,61250,'machine_finished')]))
  const spans=find(root,'tv-span').filter(s=>s.parent.className==='tv-track'&&find(root,'tv-row')[2].children.includes(s.parent))
  const near=(a,b)=>assert.ok(Math.abs(parseFloat(a)-b)<0.01,a+' ≉ '+b)
  near(spans[0].style.left,0);near(spans[0].style.width,0.408);near(spans[1].style.left,0.408);near(spans[1].style.width,99.592)
  assert.match(text(root),/№1 → №2 · 250 мс · шаг 0 → шаг 1/)
  assert.match(text(root),/№2 → №3 · 1 мин 1 с · шаг 1 → шаг 2/)
  spans[1].onclick();assert.deepEqual(sought,[2])
  const one=mount(model([ev(0,7,'machine_started')])).root
  assert.equal(find(one,'tv-span').length,0);assert.match(one.textContent,/Интервалов нет/)
})

test('request lanes appear only for correlated ordered, sent and closed',()=>{
  const events=[ev(0,0,'machine_started'),
    ev(1,100,'request_ordered','r1'),ev(2,300,'request_sent','r1'),ev(3,900,'request_closed','r1'),
    ev(1,100,'request_ordered','r2'),ev(2,200,'request_sent','r2'),ev(4,150,'request_closed','r2'),
    ev(1,100,'request_ordered','r3'),ev(2,undefined,'request_sent','r3'),ev(4,400,'request_closed','r3'),
    ev(1,100,'request_ordered','r4'),ev(4,400,'request_closed','r4'),
    ev(2,300,'request_sent','r5'),ev(4,400,'request_closed','r5')]
  const {root,sought}=mount(model(events))
  const names=find(root,'tv-name').map(n=>n.textContent)
  assert.deepEqual(names.slice(3),['Запрос r1','Запрос r2'],'r2 keeps its proven ordered→sent segment; its early close draws nothing')
  const lane=find(root,'tv-row')[3].children[1]
  const segs=lane.children
  assert.equal(find(root,'tv-row')[4].children[1].children.length,1)
  assert.match(find(root,'tv-row')[4].children[1].children[0].title,/заказан → отправлен · 100 мс/)
  near(segs[0].style.left,11.111);near(segs[0].style.width,22.222);near(segs[1].style.left,33.333);near(segs[1].style.width,66.667)
  assert.match(segs[1].title,/отправлен → закрыт · 600 мс/)
  segs[1].onclick();assert.deepEqual(sought,[3])
  assert.match(text(root),/Запрос r1: заказан → отправлен · 200 мс/)
  assert.match(text(root),/Запрос r1: отправлен → закрыт · 600 мс/)
  assert.match(text(root),/Не согласовано пар: 4\./)
})

test('progress never closes a request and two closes do not duplicate the interval',()=>{
  const {root}=mount(model(['request_ordered','request_sent','progress','request_closed','request_closed'].map((code,i)=>ev(i,i*10,code,'r'))))
  const parts=find(root,'tv-row').at(-1).children[1].children
  assert.equal(parts.length,2)
  assert.match(parts[1].title,/20 мс/)
})
test('a repeated order of the same request starts a new attempt',()=>{
  const events=[ev(0,0,'machine_started'),ev(1,10,'request_ordered','r'),ev(2,50,'request_sent','r'),ev(1,100,'request_ordered','r'),
    ev(2,150,'request_sent','r'),ev(3,200,'request_closed','r')]
  const {root}=mount(model(events))
  const segs=find(root,'tv-row')[3].children[1].children
  assert.equal(segs.length,3)
  assert.match(segs[0].title,/заказан → отправлен · 40 мс/);assert.match(segs[2].title,/отправлен → закрыт · 50 мс/)
})

test('a duplicate order fails closed: nothing attaches to either order',()=>{
  const events=[ev(0,0,'machine_started'),ev(1,10,'request_ordered','r'),ev(2,50,'request_sent','r'),ev(1,100,'request_ordered','r'),
    ev(3,200,'request_closed','r'),ev(2,300,'request_sent','r'),ev(3,400,'request_closed','r')]
  const {root}=mount(model(events))
  const rows=find(root,'tv-row')
  const segs=rows[3].children[1].children
  assert.equal(segs.length,3,'first ordered→sent, second ordered→sent, second sent→closed')
  assert.match(segs[0].title,/заказан → отправлен · 40 мс/);assert.match(segs[1].title,/заказан → отправлен · 200 мс/)
  assert.match(segs[2].title,/отправлен → закрыт · 100 мс/)
  assert.match(text(root),/Не согласовано пар: 2\./,'duplicate order and its orphan close')
  const orphan=model([ev(1,10,'request_ordered','r'),ev(1,20,'request_ordered','r'),ev(3,30,'request_closed','r')])
  const o=mount(orphan).root
  assert.equal(find(o,'tv-name').length,3,'no request lane: a lone close after a duplicate order draws nothing')
})

test('request identity is exact: untrimmed and untruncated',()=>{
  const id='x'.repeat(300)+'<b>'
  const spaced=' r '
  const events=[ev(1,0,'request_ordered',id),ev(2,10,'request_sent',id),ev(3,20,'request_closed',id),
    ev(1,0,'request_ordered',spaced),ev(2,10,'request_sent','r'),ev(3,20,'request_closed',spaced)]
  const {root}=mount(model(events))
  assert.equal(find(root,'tv-name').length,4,'long id gets a lane; the trimmed look-alike gets none')
  assert.ok(find(root,'tv-name')[3].textContent==='Запрос '+id)
})

test('update redraws in place, destroy empties the root, model stays untouched',()=>{
  const m=model([ev(0,1000,'machine_started'),ev(1,2000,'event_accepted')])
  const before=JSON.stringify(m)
  const {root,view}=mount(m,0)
  view(m,1)
  assert.equal(find(root,'tv-mark')[1].getAttribute('aria-current'),'step')
  assert.equal(find(root,'tv-mark')[0].getAttribute('aria-current'),null)
  view(model([ev(0,undefined,'machine_started')]),0)
  assert.equal(find(root,'tv-mark').length,0);assert.equal(find(root,'tv-missing-item').length,1)
  assert.equal(JSON.stringify(m),before)
  view.destroy();assert.equal(root.children.length,0);assert.equal(root.textContent,'')
})

test('hostile fields stay text and never reach markup',()=>{
  const {root}=mount(model([ev(0,1000,'<img src=x onerror=1>'),ev(1,2000,'event_accepted','<b>r</b>'),ev(2,3000,'request_sent','<b>r</b>'),
    ev(3,4000,'request_closed','<b>r</b>'),ev(4,5000,'request_ordered','<b>r</b>'),ev(5,6000,'request_sent','<b>r</b>')]))
  assert.ok(!source.includes('innerHTML')&&!source.includes('insertAdjacentHTML')&&!source.includes('outerHTML'))
  assert.match(text(root),/Запрос <b>r<\/b>/)
  assert.match(text(root),/Запрос <b>r<\/b>: заказан → отправлен · 1,00 с/)
  assert.equal(find(root,'tv-name').filter(n=>n.textContent.includes('r</b>')||n.textContent.includes('onerror')).length,1,'the id is text, not markup')
  assert.match(text(root),/Запрос <b>r<\/b>/)
  assert.match(find(root,'tv-mark')[0].title,/№1 · шаг 0 · событие без названия/)
  assert.ok(!find(root,'tv-mark')[0].title.includes('<img'),'hostile code is not echoed')
  const bad=mount(model([{record:{step:'a',at:{}},code:'request_sent'},{record:null,code:'request_closed'}])).root
  assert.equal(find(bad,'tv-mark').length,0);assert.equal(find(bad,'tv-name').length,0)
  assert.match(bad.textContent,/Без отметки времени \(2\)/)
})

test('coincident timestamps share one tick and leave every three-digit mark selectable',()=>{
  const {root,sought}=mount(model(Array.from({length:105},(_,i)=>ev(i,42,'event_accepted'))))
  const marks=find(root,'tv-mark')
  assert.equal(find(root,'tv-tick').length,1)
  assert.equal(new Set(marks.map(m=>m.style.top)).size,105)
  assert.equal(marks[99].textContent,'100')
  assert.match(marks[99].getAttribute('aria-label'),/^№100 · шаг 99/)
  marks[99].onclick()
  assert.deepEqual(sought,[99])
})
