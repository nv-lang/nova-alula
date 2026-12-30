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

// pixel is the width of every track the stub reports; 0 is a track that cannot be measured.
function mount(model,cursor=-1,pixel=0){
  const root=element('div')
  const sought=[]
  globalThis.document={createElement:tag=>{const e=element(tag);e.clientWidth=pixel;return e}}
  const view=mountTimeview(root,model,cursor,i=>sought.push(i))
  return {root,sought,view,box:root.children[0]}
}
const key=(target,key)=>({target,key,prevented:0,stopped:0,preventDefault(){this.prevented++},stopPropagation(){this.stopped++}})
// Boxes of the marks in track pixels, from the styles the view wrote.
const boxes=(root,width)=>find(root,'tv-mark').map(m=>{
  const left=m.style.left,ml=parseFloat(m.style.marginLeft)
  const x=left.startsWith('calc')?width*parseFloat(left.slice(5))/100-8+ml:parseFloat(left)+ml
  return {x,y:parseFloat(m.style.top),w:parseFloat(m.style.width),h:parseFloat(m.style.height)}
})
const disjoint=b=>b.every((a,i)=>b.slice(i+1).every(c=>a.x+a.w<=c.x||c.x+c.w<=a.x||a.y+a.h<=c.y||c.y+c.h<=a.y))
const firstMark=root=>find(root,'tv-mark')[0].textContent
// The host mounts the view again for every seek with the new cursor; keys go through that cycle.
function driver(events,cursor=-1,pixel=0){
  const root=element('div'),sought=[]
  globalThis.document={createElement:tag=>{const e=element(tag);e.clientWidth=pixel;return e}}
  const draw=()=>{mountTimeview(root,model(events),cursor,i=>{sought.push(i);cursor=i});return root.children[0]}
  return {sought,draw,press:(k,from='mark')=>{const box=draw();box.onkeydown(key({dataset:{tv:from}},k));return box}}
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
  const {root,sought,box}=mount(model(Array.from({length:105},(_,i)=>ev(i,42,'event_accepted'))))
  const marks=find(root,'tv-mark')
  assert.equal(marks.length,105)
  assert.equal(find(root,'tv-tick').length,1)
  assert.ok(new Set(marks.map(m=>m.style.top)).size<=12,'a coincident run becomes a grid, not a row per event')
  assert.equal(marks[99].textContent,'100')
  assert.match(marks[99].getAttribute('aria-label'),/^№100 · шаг 99/)
  marks[99].onclick()
  assert.deepEqual(sought,[99])
  const keys=driver(Array.from({length:105},(_,i)=>ev(i,42,'event_accepted')),99)
  keys.press('End')
  assert.deepEqual(keys.sought,[104])
  const beyond=keys.press('ArrowRight')
  assert.deepEqual(keys.sought,[104],'the last event has no next one')
  assert.equal(find(beyond,'tv-mark')[104].getAttribute('aria-current'),'step','the cursor mark is there to refocus')
})

test('every mark owns a box: sparse times sit by time, dense and equal times become a grid',()=>{
  const sparse=Array.from({length:60},(_,i)=>ev(i,i*1000,'event_accepted'))
  const burst=Array.from({length:150},(_,i)=>ev(i,1000+Math.floor(i/30),'event_accepted'))
  const equal=Array.from({length:150},(_,i)=>ev(i,7,'event_accepted'))
  for(const width of [230,1200])for(const [events,byTime] of [[sparse,true],[burst,false],[equal,false]]){
    const {root}=mount(model(events),-1,width)
    assert.equal(find(root,'tv-mark').length,events.length,width+'px')
    assert.ok(disjoint(boxes(root,width)),'no two marks overlap at '+width+'px')
    assert.ok(boxes(root,width).every(b=>b.x>=-(byTime?15:0.01)&&b.x+b.w<=width+(byTime?15:0.01)),
      'marks stay inside the track at '+width+'px (a timed mark may reach 15px past the last instant)')
    assert.equal(find(root,'tv-note').some(n=>n.textContent.startsWith('Отметки времени в окне тесные')),!byTime,width+'px')
  }
  const {root}=mount(model(sparse),-1,1200)
  assert.deepEqual(find(root,'tv-mark').slice(0,3).map(m=>m.style.left),['calc(0% - 8px)','calc(1.694915254237288% - 8px)','calc(3.389830508474576% - 8px)'])
})

test('six-digit numbers get wider marks in the grid, by pitch and when sparse',()=>{
  const equal=Array.from({length:100000},(_,i)=>ev(i,7,'event_accepted'))
  const sparse=Array.from({length:100000},(_,i)=>ev(i,i*7,'event_accepted'))
  for(const width of [230,1200])for(const events of [equal,sparse]){
    const {root}=mount(model(events),-1,width)
    const marks=find(root,'tv-mark')
    assert.equal(marks.length,150)
    assert.ok(marks.every(m=>m.style.width==='54px'),'width '+width)
    assert.ok(disjoint(boxes(root,width)),'no two marks overlap at '+width+'px')
    assert.ok(boxes(root,width).every(b=>b.x>=-(events===sparse?27:0.01)&&b.x+b.w<=width+(events===sparse?27:0.01)),'inside the track at '+width+'px')
  }
  const chosen=mount(model([...equal.slice(0,99850),ev(99850,undefined,'progress')]),99850).root
  assert.equal(find(chosen,'tv-mark').at(-1).textContent,'99850')
  assert.equal(find(chosen,'tv-mark').at(-1).dataset.step,99849)
  assert.equal(find(chosen,'tv-missing-item')[0].getAttribute('aria-current'),'step')
  assert.equal(find(chosen,'tv-missing-item')[0].dataset.step,99850)
  assert.equal(find(chosen,'tv-mark')[0].dataset.step,99700,'the window shows the latest events; the unstamped cursor is listed below')
})

test('a long journal is indexed once and a seek costs the window, not the history',()=>{
  const measure=(n,cursor)=>{
    let reads=0
    const events=Array.from({length:n},(_,i)=>ev(i,1000+Math.floor(i/50),'event_accepted',i%3?'r'+(i%3):undefined))
    const proxy=new Proxy(events,{get(t,p){if(/^\d+$/.test(p))reads++;return t[p]}})
    const opening=mount(model(proxy),-1).root
    const first={reads,nodes:walk(opening).length}
    reads=0
    const again=mount(model(proxy),cursor)
    return {first,seek:{reads,nodes:walk(again.root).length,marks:find(again.root,'tv-mark').length},root:again.root}
  }
  const small=measure(1000,500),large=measure(100000,50000)
  for(const m of [small,large]){
    assert.ok(m.first.reads>=1000,'the first mount reads the history')
    assert.equal(m.seek.marks,150)
    assert.ok(m.seek.reads<=6*150,'a seek reads only its window, read '+m.seek.reads)
    assert.ok(m.seek.nodes<900,'a seek builds a bounded number of nodes, built '+m.seek.nodes)
  }
  assert.deepEqual(large.seek,small.seek,'the cost of a seek does not depend on the length of the history')
  assert.match(text(large.root),/Окно по времени: №49926 → №50075 из 100000 с отметками/)
})

test('the keyboard reaches every event of a long journal in time order',()=>{
  const events=Array.from({length:2000},(_,i)=>ev(i,i*10,'event_accepted'))
  const {press,sought}=driver(events,0)
  press('ArrowRight');assert.equal(sought.at(-1),1)
  press('End');assert.equal(sought.at(-1),1999)
  press('Home');assert.equal(sought.at(-1),0)
  const hops=[]
  for(let k=0;k<16;k++)press('PageDown'),hops.push(sought.at(-1))
  assert.deepEqual(hops,[150,300,450,600,750,900,1050,1200,1350,1500,1650,1800,1950,1999,1999,1999],'a page is the window, clamped at the end')
  press('PageUp');assert.equal(sought.at(-1),1849)
  press('ArrowLeft');assert.equal(sought.at(-1),1848)
  press('End','span')
  assert.equal(sought.at(-1),1999,'the same keys work from an interval')
  const late=driver(events)
  late.press('ArrowRight')
  assert.equal(late.sought.length,1,'without a cursor the right arrow enters the shown window')
  assert.equal(late.sought[0],1850)
})

test('the window stays while the cursor is inside it and recentres otherwise',()=>{
  const events=Array.from({length:1000},(_,i)=>ev(i,i*10,'event_accepted'))
  assert.equal(firstMark(mount(model(events),400).root),'326')
  assert.equal(firstMark(mount(model(events),330).root),'326','still inside: the window does not slide')
  assert.equal(firstMark(mount(model(events),100).root),'26')
  assert.equal(firstMark(mount(model(events),-1).root),'851','without a cursor the window shows the latest events')
})

test('the index belongs to one array: a new array is indexed again even when one record differs',()=>{
  const events=Array.from({length:1000},(_,i)=>ev(i,i*10,'event_accepted'))
  assert.equal(firstMark(mount(model(events),400).root),'326')
  assert.equal(firstMark(mount(model(events.slice()),330).root),'256','the same records in a new array do not inherit the window')
  const swapped=events.slice()
  swapped[500]=ev(500,-1000,'event_accepted')
  const other=mount(model(swapped),-1).root
  assert.match(text(other),/1969-12-31 23:59:59\.000 UTC → /,'a single replaced record outside any window is not missed')
  assert.equal(find(other,'tv-mark').at(-1).textContent,'1000')
})

test('a monotonic tail without requests extends the index; any other tail is indexed again',()=>{
  let reads=0
  const events=Array.from({length:1000},(_,i)=>ev(i,i*10,'event_accepted'))
  const proxy=new Proxy(events,{get(t,p){if(/^\d+$/.test(p))reads++;return t[p]}})
  mount(model(proxy),-1)
  for(let k=0;k<10;k++)events.push(ev(1000+k,1e6+k,'event_accepted'))
  reads=0
  const grown=mount(model(proxy),-1).root
  assert.equal(find(grown,'tv-mark').at(-1).textContent,'1010')
  assert.match(text(grown),/из 1010/)
  assert.ok(reads<=6*150+10,'the tail costs the tail, read '+reads)
  for(let k=0;k<40;k++){
    events.push(ev(2000+k,2e6+k,'event_accepted',''))
    reads=0
    const root=mount(model(proxy),-1).root
    assert.equal(find(root,'tv-mark').at(-1).textContent,String(events.length),'append '+k)
    assert.ok(reads<=6*150+1,'append '+k+' costs one event, read '+reads)
  }
  events.length=500
  assert.match(text(mount(model(proxy),-1).root),/из 500\./,'a shorter array is indexed again')
  for(const tail of [[ev(1000,undefined,'progress')],[ev(1000,5,'event_accepted')],[ev(1000,1e9,'request_sent','r')],[ev(1000,1e9,'request_closed')]]){
    const copy=[...events,...tail],[last]=tail,late=last.record.at
    const root=mount(model(copy),-1).root
    assert.match(text(root),new RegExp('из '+copy.length+'\\.'))
    assert.equal(find(root,'tv-missing-item').length,late===undefined?1:0)
    assert.equal(find(root,'tv-mark').at(-1).textContent,late===undefined||late===5?String(copy.length-1):String(copy.length))
    assert.equal(find(mount(model(copy),0).root,'tv-mark')[1].textContent,late===5?String(copy.length):'2','only an event earlier than the whole rest comes second in time after №1')
  }
})

test('a tail out of order inside itself is indexed again, history order breaking ties',()=>{
  const events=Array.from({length:1000},(_,i)=>ev(i,i*10,'event_accepted'))
  let reads=0
  const proxy=new Proxy(events,{get(t,p){if(/^\d+$/.test(p))reads++;return t[p]}})
  mount(model(proxy),1)
  events.push(ev(1000,10,'event_accepted'),ev(1001,9,'event_accepted'))
  reads=0
  const marks=find(mount(model(proxy),1).root,'tv-mark')
  assert.ok(reads>2000,'[10, 9] is not a monotonic tail')
  assert.deepEqual(marks.slice(0,5).map(m=>m.textContent),['1','1002','2','1001','3'])
  events.push(ev(1002,3e6,'event_accepted'),ev(1003,2e6,'event_accepted'))
  assert.deepEqual(find(mount(model(proxy),1).root,'tv-mark').slice(0,5).map(m=>m.textContent),['1','1002','2','1001','3'])
})

test('unstamped events are windowed too and take the same keys',()=>{
  const events=Array.from({length:400},(_,i)=>i%7===3?ev(i,undefined,'progress'):ev(i,i*10,'event_accepted'))
  const unstamped=events.flatMap((e,i)=>e.record.at===undefined?[i]:[]),stamped=events.flatMap((e,i)=>e.record.at!==undefined?[i]:[])
  assert.equal(unstamped.length,57)
  const {root}=mount(model(events),353)
  assert.equal(find(root,'tv-missing-item').length,57)
  assert.match(text(root),/Без отметки времени \(57\), в порядке истории — на оси не показаны:/)
  assert.equal(find(root,'tv-missing-item').filter(b=>b.getAttribute('aria-current')==='step').length,1)
  const grown=[...events,...Array.from({length:400},(_,i)=>ev(400+i,undefined,'progress'))]
  const many=mount(model(grown),753)
  assert.equal(find(many.root,'tv-missing-item').length,150)
  assert.match(text(many.root),/показаны 308–457 из 457; ← → и PageUp, PageDown листают этот список/)
  assert.equal(find(many.root,'tv-missing-item')[410-307].getAttribute('aria-current'),'step','the 410th unstamped event is the cursor')
  assert.equal(find(many.root,'tv-missing-item').filter(b=>b.getAttribute('aria-current')==='step').length,1)
  const {press,sought}=driver(grown,353)
  press('PageDown','missing');press('PageDown','missing');press('PageDown','missing')
  assert.deepEqual(sought,[543,693,799],'pages of 150 unstamped events, the last page stops at the end')
  press('Home','missing');assert.equal(sought.at(-1),unstamped[0])
  press('ArrowRight','missing');assert.equal(sought.at(-1),unstamped[1])
  press('End','missing');assert.equal(sought.at(-1),799)
  press('ArrowRight')
  assert.equal(sought.at(-1),stamped[stamped.length-150],'with the cursor outside the stamped events the right arrow enters their shown window')
  const timed=driver(grown,396)
  timed.press('ArrowRight')
  assert.equal(timed.sought.at(-1),397,'from a mark the keys follow time order')
  timed.press('PageUp')
  assert.equal(timed.sought.at(-1),stamped[stamped.indexOf(397)-150])
})

test('request lanes are drawn for the window only and are capped',()=>{
  const events=[ev(0,0,'machine_started')]
  for(let r=0;r<60;r++)for(const [c,dt] of [['request_ordered',0],['request_sent',1],['request_closed',2]])events.push(ev(1,r*10+dt,c,'r'+r))
  events.push(ev(2,1000,'machine_finished'))
  const {root}=mount(model(events),-1)
  assert.equal(find(root,'tv-name').length,33,'the three axis lanes and at most 30 request lanes')
  assert.match(text(root),/Окно по времени: №33 → №182 из 182 с отметками/)
  assert.match(text(root),/Дорожек запросов в окне: 50, показано первых 30\./)
  find(root,'tv-expand')[0].onclick()
  assert.equal(find(root,'tv-name').length,53,'every request in this window is reachable')
  assert.equal(find(root,'tv-expand')[0].getAttribute('aria-expanded'),'true')
  find(root,'tv-expand')[0].onclick()
  assert.equal(find(root,'tv-name').length,33)
  const few=mount(model(events.slice(0,4)),1).root
  assert.equal(find(few,'tv-name').length,4,'lanes outside the window are not drawn')
  assert.doesNotMatch(text(few),/Дорожек запросов в окне/)
})
