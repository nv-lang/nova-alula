// Unit tests for the request waits. Pure Node, no browser: node --test tools/viewer/src/waits.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'
import {waitTools} from './waits.js'

// Smallest document stub: elements with text, children, style, attributes and dataset. No HTML parsing.
function element(tag){
  const kids=[],attrs={}
  const e={tagName:tag,children:kids,dataset:{},hidden:false,
    get textContent(){return (e._text||'')+kids.map(k=>k.textContent).join('')},
    set textContent(v){e._text=String(v);kids.length=0},
    append(...n){for(const x of n){x.parent=e;kids.push(x)}},
    replaceChildren(...n){kids.length=0;e._text='';e.append(...n)},
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,removeAttribute(k){delete attrs[k]},
    get title(){return attrs.title??''},set title(v){attrs.title=String(v)},
    get className(){return attrs.class??''},set className(v){attrs.class=String(v)}}
  e.style=new Proxy({},{set:(o,k,v)=>{e[k]=String(v);return true}})
  return e
}
const walk=e=>[e,...e.children.flatMap(walk)]
const text=e=>walk(e).filter(x=>x._text).map(x=>x._text).join(' | ')
const byClass=(e,cls)=>walk(e).filter(x=>x.className.split(' ').includes(cls))
const click=b=>b.onclick()
const {analyze,paint}=waitTools

const ev=(code,at,request='r')=>({record:{state:'S',step:1,request,...(at===undefined?{}:{at})},code})
const other=at=>({record:{state:'S',step:1,...(at===undefined?{}:{at})},code:'event_accepted'})
const model=(events,versions)=>({meta:{machine:'M',initial:'S'},versions:versions??[],history:{events,taken:[],journal:[]}})
const doc={createElement:tag=>{const e=element(tag);e.ownerDocument=doc;return e}}
const paints=m=>{const root=doc.createElement('div'),sought=[];paint(root,m,i=>sought.push(i));return {root,sought}}
const leak=(t,...words)=>{for(const w of words)assert.ok(!t.includes(w),'leak '+w)}
const numbers=t=>t.match(/-+\d/g)||[]

test('no model, no history and no events say so and draw no controls',()=>{
  for(const m of [null,undefined,'x',{},{...model([]),history:{events:'x'}}]){const p=paints(m)
    assert.match(text(p.root),/История не загружена/)
    assert.equal(analyze(m).loaded,false)
    assert.equal(byClass(p.root,'wt-go').length,0)}
  assert.match(text(paints(model([])).root),/Событий в истории нет/)
  assert.deepEqual(analyze(model([])).cycles,[])
})

test('history without requests has nothing to compare',()=>{
  const p=paints(model([other(0),ev('event_accepted',5,'r'),other(9)]))
  assert.match(text(p.root),/Запросов в истории нет/)
  assert.equal(analyze(model([other(0)])).requests,0)
  assert.equal(byClass(p.root,'wt-go').length,0)
})

test('a clean cycle reports two waits between its own marks, zero included',()=>{
  const events=[other(0),ev('request_ordered',100),ev('request_sent',300),ev('request_closed',900),ev('request_ordered',900,'q'),ev('request_sent',900,'q'),ev('request_closed',900,'q')]
  const a=analyze(model(events))
  assert.equal(a.requests,2)
  assert.deepEqual(a.cycles.map(c=>[c.kind,c.before,c.after,c.reasons]),[['cycle',200,600,[]],['cycle',0,0,[]]])
  assert.equal(a.clean,2)
  assert.deepEqual(a.issues,{reorder:0,repeats:0,skips:0,unstamped:0,decreasing:0})
  assert.deepEqual(a.top.before.map(t=>t.val),[200,0])
  assert.deepEqual(a.top.after.map(t=>t.val),[600,0])
})

test('zero waits are valid waits and are compared as equal',()=>{
  const a=analyze(model([ev('request_ordered',5),ev('request_sent',5),ev('request_closed',5)]))
  assert.equal(a.clean,1)
  assert.deepEqual([a.cycles[0].before,a.cycles[0].after],[0,0])
  assert.deepEqual([a.compare.equal,a.compare.afterLonger,a.compare.beforeLonger],[1,0,0])
  const p=paints(model([ev('request_ordered',5),ev('request_sent',5),ev('request_closed',5)]))
  assert.match(text(p.root),/до отправки — 0 мс, после отправки — 0 мс/)
  assert.doesNotMatch(text(p.root),/не определена/)
})

test('buttons seek the absolute 0-based places of each interval, never ids or codes',()=>{
  const events=[other(0),ev('request_ordered',100,'secret-id-1'),ev('request_sent',300,'secret-id-1'),ev('request_closed',900,'secret-id-1'),other(950)]
  const p=paints(model(events))
  const rows=byClass(p.root,'wt-item')
  assert.equal(rows.length,2)  // the cycle is in both tops
  for(const r of rows){
    assert.equal(r.dataset.kind,'clean')
    assert.equal(r.dataset.first,String(rows.indexOf(r)+1))
    assert.equal(r.dataset.last,String(rows.indexOf(r)+2))
    const [start,end]=r.children.slice(1)
    assert.equal(start.textContent,'Начало');assert.equal(end.textContent,'Конец')
    assert.ok(start.title.includes('№'+(rows.indexOf(r)+2)));assert.match(end.title,/концу/)
    click(start);click(end)
  }
  assert.deepEqual(p.sought,[1,2,2,3])
  leak(text(p.root),'secret','request_','undefined','NaN','null')
})

test('tops are separate per wait, ordered by the wait, ties keep the earlier cycle, DOM stays at TOP',()=>{
  const events=[]
  const add=(n,b,c,to=events)=>to.push(ev('request_ordered',0,'r'+n),ev('request_sent',b,'r'+n),ev('request_closed',b+c,'r'+n))
  add(0,900,100);add(1,800,900);add(2,700,200);add(3,300,800);add(4,100,700);add(5,50,50);add(6,800,10)
  const a=analyze(model(events)),p=paints(model(events))
  assert.deepEqual(a.top.before.map(t=>t.cycle.id),['r0','r1','r6','r2','r3'])
  assert.deepEqual(a.top.after.map(t=>t.cycle.id),['r1','r3','r4','r2','r0'])
  const heads=byClass(p.root,'wt-head').map(h=>h.textContent)
  assert.equal(heads[0],'Самая долгая задержка до отправки')
  assert.equal(heads[1],'Самая долгая задержка после отправки')
  assert.equal(byClass(p.root,'wt-item').length,10)
  assert.equal(byClass(p.root,'wt-go').length,20)
  // Many requests: still TOP rows per list.
  const many=[]
  for(let n=0;n<400;n++)add(n,n,n,many)
  const big=paints(model(many))
  assert.equal(byClass(big.root,'wt-item').length,10)
  assert.equal(analyze(model(many)).clean,400)
})

test('a second order before the close binds nothing: the first order is left, the new one has no wait before the send',()=>{
  const events=[ev('request_ordered',10),ev('request_sent',50),ev('request_ordered',100),ev('request_sent',150),ev('request_closed',200)]
  const a=analyze(model(events))
  assert.equal(a.issues.reorder,1)
  assert.equal(a.broken.length,1)
  assert.deepEqual([a.broken[0].stage,a.broken[0].before],[2,null])
  assert.equal(a.cycles.length,1)
  assert.deepEqual(a.cycles[0].reasons,['reorder'])
  assert.equal(a.cycles[0].before,null)
  assert.equal(a.cycles[0].after,null)
  assert.equal(a.clean,0)
  assert.deepEqual(a.top,{before:[],after:[]})
  const p=paints(model(events))
  assert.match(text(p.root),/повторный заказ до закрытия — 1/)
  assert.match(text(p.root),/Сравнить задержки не с чем/)
  assert.match(text(p.root),/к любому из заказов · до отправки не определена · после отправки не определена/)
  assert.match(text(p.root),/привязка закрытия неоднозначна/)
  assert.deepEqual(byClass(p.root,'wt-item').map(r=>r.dataset.kind),['flagged','reorder'])
  assert.match(byClass(p.root,'wt-broken')[0].textContent,/последовательность повреждена/)
})

test('several sends keep the first one: the cycle is flagged and stays out of the top',()=>{
  for(const code of ['request_repeated','request_sent']){
    const events=[ev('request_ordered',0),ev('request_sent',100),ev(code,120),ev('request_closed',400)]
    const a=analyze(model(events))
    assert.deepEqual([a.issues.repeats,a.issues.skips],[1,0])
    assert.deepEqual([a.cycles[0].before,a.cycles[0].after],[null,null])
    assert.deepEqual(a.cycles[0].reasons,['repeats'])
    assert.equal(a.clean,0)
    assert.deepEqual(a.top,{before:[],after:[]})
  }
  // A resend mark without a recorded first send is still a close bound to that one send.
  const a=analyze(model([ev('request_ordered',0),ev('request_repeated',100),ev('request_closed',400)]))
  assert.deepEqual([a.cycles[0].before,a.cycles[0].after,a.cycles[0].reasons],[null,null,['repeats']])
  // A resend after a send with no close: open and damaged, never a confirmed opening.
  const b=analyze(model([ev('request_ordered',0),ev('request_sent',100),ev('request_repeated',120)]))
  assert.deepEqual([b.open[0].kind,b.open[0].reasons],['damaged',['repeats']])
  const p=paints(model([ev('request_ordered',0),ev('request_sent',100),ev('request_repeated',120)]))
  assert.match(text(p.root),/без признаков повреждения 0, с повреждённой последовательностью 1/)
  assert.equal(byClass(p.root,'wt-open').length,0)
  assert.equal(byClass(p.root,'wt-open-damaged').length,1)
})

test('a mark without an order belongs to nothing and gets no duration',()=>{
  const a=analyze(model([ev('request_sent',100),ev('request_closed',900),ev('request_closed',950),other(0)]))
  assert.deepEqual([a.requests,a.cycles.length,a.open.length,a.issues.skips],[0,0,0,3])
  const p=paints(model([ev('request_sent',100),ev('request_closed',900)]))
  assert.doesNotMatch(text(p.root),/800|отправки [1-9]/)
  // After a close the same id is free: the next sent is again without an order.
  const b=analyze(model([ev('request_ordered',0),ev('request_sent',10),ev('request_closed',20),ev('request_sent',30),ev('request_closed',40)]))
  assert.deepEqual([b.cycles.length,b.issues.skips,b.cycles[0].after],[1,2,10])
})

test('a close without a send is a cycle without waits',()=>{
  const a=analyze(model([ev('request_ordered',0),ev('request_closed',50)]))
  assert.deepEqual([a.cycles[0].kind,a.cycles[0].before,a.cycles[0].after,a.cycles[0].reasons],['unsent',null,null,['unsent']])
  assert.equal(a.clean,0)
  const p=paints(model([ev('request_ordered',0),ev('request_closed',50)]))
  assert.match(text(p.root),/закрыт без отправки: задержек нет/)
  assert.doesNotMatch(text(p.root),/\d+ мс/)
})

test('a missing mark leaves both waits undefined',()=>{
  const a=analyze(model([ev('request_ordered',undefined),ev('request_sent',300),ev('request_closed',900)]))
  assert.equal(a.issues.unstamped,1)
  assert.deepEqual([a.cycles[0].before,a.cycles[0].after,a.cycles[0].reasons],[null,null,['unstamped']])
  const b=analyze(model([ev('request_ordered',100),ev('request_sent','x'),ev('request_closed',900)]))
  assert.deepEqual([b.cycles[0].before,b.cycles[0].after,b.cycles[0].reasons],[null,null,['unstamped']])
  assert.equal(b.issues.unstamped,1)
  const c=analyze(model([ev('request_ordered',100),ev('request_sent',300),ev('request_closed',8.64e15+1)]))
  assert.deepEqual([c.cycles[0].after,c.cycles[0].reasons],[null,['unstamped']])
  const p=paints(model([ev('request_ordered',100),ev('request_sent',undefined),ev('request_closed',900)]))
  assert.match(text(p.root),/до отправки не определена · после отправки не определена/)
  assert.match(text(p.root),/отметка времени отсутствует или непригодна/)
})

test('a decreasing mark is named and never shown as a duration',()=>{
  const a=analyze(model([ev('request_ordered',100),ev('request_sent',50),ev('request_closed',40)]))
  assert.deepEqual([a.issues.decreasing,a.cycles[0].before,a.cycles[0].after],[2,null,null])
  assert.deepEqual(a.cycles[0].reasons,['decreasing'])
  const p=paints(model([ev('request_ordered',100),ev('request_sent',50),ev('request_closed',40)]))
  assert.match(text(p.root),/время убывает — 2/)
  assert.match(text(p.root),/отметка времени убывает, задержка не определена/)
  assert.deepEqual(numbers(text(p.root)),[])
  assert.deepEqual(a.top,{before:[],after:[]})
})

test('an open request is confirmed only with a clean sequence',()=>{
  const a=analyze(model([ev('request_ordered',10),ev('request_sent',20)]))
  assert.deepEqual(a.open.map(c=>[c.id,c.kind,c.stage,c.reasons]),[['r','open',2,[]]])
  assert.equal(a.cycles.length,0)
  assert.equal(a.requests,1)
  const events=[ev('request_ordered',10),ev('request_sent',20,'r'),ev('request_ordered',30,'q'),ev('request_sent',25,'q')]
  const b=analyze(model(events))
  assert.deepEqual(b.open.map(c=>[c.id,c.kind,c.reasons]),[['r','open',[]],['q','damaged',['decreasing']]])
  const p=paints(model(events))
  assert.match(text(p.root),/без признаков повреждения 1, с повреждённой последовательностью 1/)
  assert.match(text(p.root),/отправлен и не закрыт · задержка до отправки 10 мс/)
  assert.deepEqual(byClass(p.root,'wt-open').flatMap(x=>byClass(x,'wt-item')).map(r=>[r.dataset.kind,r.dataset.first,r.dataset.last]),[['open-sent','0','1']])
  assert.deepEqual(byClass(p.root,'wt-open-damaged').flatMap(x=>byClass(x,'wt-item')).map(r=>[r.dataset.kind,r.dataset.first,r.dataset.last]),[['open-damaged','2','3']])
  byClass(p.root,'wt-go').slice(2).forEach(click)
  assert.deepEqual(p.sought,[2,3])
  // A clean open order still has no duration of its own.
  const one=paints(model([ev('request_ordered',10)]))
  assert.match(text(one.root),/запрос 1 · №1 · заказан и не отправлен/)
  assert.match(text(one.root),/без признаков повреждения 1, с повреждённой последовательностью 0/)
  assert.equal(byClass(one.root,'wt-go').length,1)
})

test('a request id means one request inside its version segment only',()=>{
  const events=[ev('request_ordered',0),ev('request_sent',10),other(20),ev('request_closed',30),ev('request_sent',40),ev('request_closed',50)]
  const versions=[{start:0,artifact:'a'},{start:3,artifact:'b'}]
  const a=analyze(model(events,versions))
  assert.deepEqual([a.requests,a.cycles.length,a.open.length,a.issues.skips],[1,0,1,3])
  assert.deepEqual(a.open[0].reasons,[])
  const same=analyze(model(events))
  assert.equal(same.cycles.length,1)
  assert.equal(same.open.length,0)
  // A twice claimed start is a gap boundary, as in versions.js: nothing is bound across it.
  const dup=analyze(model(events,[{start:0},{start:3},{start:3}]))
  assert.equal(dup.cycles.length,0)
  assert.equal(dup.open.length,1)
  // An invalid start claims nothing.
  assert.deepEqual(analyze(model(events,[{start:0},{start:99},{start:-1}])).cycles.length,1)
})

test('the comparison counts cycles, never adds their waits, and names no party time',()=>{
  // Three cycles overlap in time; their waits differ.
  const events=[ev('request_ordered',0,'a'),ev('request_ordered',10,'b'),ev('request_ordered',20,'c'),
    ev('request_sent',100,'a'),ev('request_sent',20,'b'),ev('request_sent',500,'c'),
    ev('request_closed',110,'a'),ev('request_closed',120,'b'),ev('request_closed',600,'c')]
  const a=analyze(model(events))
  assert.deepEqual(a.compare,{count:3,afterLonger:1,beforeLonger:2,equal:0,maxBefore:480,maxAfter:100})
  const p=paints(model(events))
  assert.match(text(p.root),/В 3 циклах без оговорок после отправки дольше — 1, до отправки дольше — 2\. Наибольшая задержка до отправки — 480 мс, после отправки — 100 мс\./)
  assert.match(text(p.root),/не складываются/)
  assert.match(text(p.root),/а не время работы стороны/)
  leak(text(p.root),'сервис','сумм','всего —')
  // Equal waits are counted as such.
  const eq=analyze(model([ev('request_ordered',0,'a'),ev('request_sent',10,'a'),ev('request_closed',20,'a')]))
  assert.match(text(paints(model([ev('request_ordered',0,'a'),ev('request_sent',10,'a'),ev('request_closed',20,'a')])).root),/одинаково — 1\./)
  assert.equal(eq.compare.equal,1)
})

test('requests without a usable id are ignored; paint is pure against source strings',()=>{
  const weird=[{record:{step:1,request:'<img src=x>'},code:'request_ordered'},{record:{step:1,request:''},code:'request_sent'},
    {record:{step:1,request:7},code:'request_closed'},null,'x',{code:'request_ordered'},{record:{request:'ok'},code:'request_ordered'}]
  const a=analyze(model(weird))
  assert.equal(a.requests,2)
  const p=paints(model(weird))
  leak(text(p.root),'<img','ok')
  assert.match(text(p.root),/запрос 2 · №7/)
})

test('repaint replaces the panel and a paint without seek draws no dead buttons',()=>{
  const m=model([ev('request_ordered',0),ev('request_sent',10),ev('request_closed',20)])
  const root=doc.createElement('div')
  paint(root,m,()=>{})
  paint(root,m)
  assert.equal(byClass(root,'wt-title').length,1)
  assert.equal(root.children.filter(c=>c.className==='wt-title').length,1)
  assert.equal(byClass(root,'wt-go').length,0)
  paint(root,null)
  assert.equal(root.children.length,2)
})

test('overlapping orders require one close per order before reuse',()=>{
  const codes={o:'ordered',s:'sent',r:'repeated',c:'closed'}
  const run=(s,v)=>analyze(model([...s].map((c,i)=>ev('request_'+codes[c],i)),v))
  for(const s of ['ooscosc','ososc','osrc','orc','ossc']){
    const a=run(s)
    assert.equal(a.clean,0)
    for(const c of [...a.cycles,...a.broken])assert.deepEqual([c.before,c.after],[null,null])
  }
  assert.equal(run('oosccosc').clean,1)
  assert.equal(run('osc',[{start:0},{start:0}]).clean,0)
  assert.equal(run('osc',[{start:3}]).clean,0)
})
