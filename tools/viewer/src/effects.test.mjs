// Unit tests for the outside-effects panel. Pure Node, no browser: node --test tools/viewer/src/effects.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {effectEvidence,paintEffects} from './effects.js'

// Smallest document stub: elements with text, children and attributes. No HTML parsing at all.
function element(tag){
  const kids=[],attrs={}
  const e={tagName:tag,children:kids,dataset:{},hidden:false,
    get textContent(){return (e._text||'')+kids.map(k=>k.textContent).join('')},
    set textContent(v){e._text=String(v);kids.length=0},
    append(...n){for(const x of n){x.parent=e;kids.push(x)}},
    replaceChildren(...n){kids.length=0;e._text='';e.append(...n)},
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,
    get className(){return attrs.class??''},set className(v){attrs.class=String(v)}}
  return e
}
const walk=e=>[e,...e.children.flatMap(walk)]
const text=e=>walk(e).filter(x=>x._text).map(x=>x._text).join(' | ')
const has=(root,cls)=>walk(root).filter(x=>x.className.split(' ').includes(cls))
function paint(h){
  const root=element('div')
  globalThis.document={createElement:element}
  paintEffects(root,h)
  return root
}
// Journal lines as viewer.nv hands them over: {kind,id,outcome}; events as {code,record:{state,step,request}}.
const line=(kind,id,outcome='',extra={})=>({kind,id,outcome,...extra})
const ev=(code,request,step=1)=>({code,record:{state:'Ask',step,request}})
const history=(journal,events=[],extra={})=>({artifact:'a',step:1,state:'Ask',events,journal,taken:[],...extra})
const one=(journal,events=[])=>effectEvidence(history(journal,events)).entries[0]
const label=(journal,events=[])=>one(journal,events).label
const finished=[ev('machine_finished',undefined,4)]

test('missing or empty journal claims nothing',()=>{
  for(const h of [null,undefined,'x',{},{events:[]},{events:[],journal:'x'},{events:[],journal:{}}]){
    const m=effectEvidence(h)
    assert.equal(m.loaded,false)
    assert.equal(m.summary,'История не загружена: об эффектах ничего не известно.')
    assert.deepEqual(m.entries,[])
  }
  const empty=effectEvidence(history([]))
  assert.equal(empty.loaded,true)
  assert.match(empty.summary,/Журнал эффектов пуст: ни одного допуска не записано\. Это не ноль эффектов/)
  assert.doesNotMatch(empty.summary,/0 эффектов|эффектов нет/)
  const root=paint(null)
  assert.equal(has(root,'fx-item').length,1)
  assert.match(text(root),/ничего не известно/)
  paintEffects(null,history([]))
  paintEffects({},history([]))
  paintEffects({replaceChildren:5},history([]))
})

test('a lost reply stays unknown; a resolution is a journal record, not a receipt',()=>{
  const lost=one([line('intend','spawn-9'),line('admit','spawn-9'),line('done','spawn-9','lost')],[...finished,ev('request_sent','spawn-9')])
  assert.equal(lost.state,'lost')
  assert.equal(lost.label,'? Результат неизвестен')
  assert.match(lost.text,/потерю ответа\. Это не отказ и не успех/)
  assert.doesNotMatch(lost.text,/подтвержд|выполнен|исполнено/)
  assert.equal(lost.resolved,false)
  assert.equal(lost.chain,'намерение → допуск → отметка исполнителя: ответ потерян')
  assert.equal(lost.source,'Источник: записи журнала №1, №2, №3')
  assert.equal(lost.bound,'События двигателя по этому идентификатору: Запрос отправлен (шаг 1). Отметка отправки двигателем не доказывает результат.')
  const done=one([line('intend','spawn-9'),line('admit','spawn-9'),line('done','spawn-9','lost'),line('resolved','spawn-9','applied',{evidence:'agent=7f3a'})])
  assert.equal(done.state,'r-applied')
  assert.equal(done.label,'■ Разрешение: подтверждение · запись журнала')
  assert.equal(done.group,'resolved')
  assert.equal(done.resolved,true)
  assert.match(done.text,/В журнал записано разрешение неизвестного исхода: подтверждение\. Это только запись исполнителя: .* выполнение не доказано\./)
  assert.doesNotMatch(done.text+done.label,/квитанци|сверк|выполнение подтверждено|agent=|7f3a/)
  assert.equal(done.chain,'намерение → допуск → отметка исполнителя: ответ потерян → разрешение журнала: подтверждение')
  const refusal=one([line('intend','spawn-9'),line('admit','spawn-9'),line('resolved','spawn-9','refused')])
  assert.equal(refusal.label,'× Разрешение: отказ · запись журнала')
  assert.match(refusal.text,/чем она установлена, модель не передаёт/)
})

test('admission and finish never become a performed effect',()=>{
  const intend=one([line('intend','tell_3')])
  assert.equal(intend.state,'intended')
  assert.equal(intend.label,'○ Намерение')
  assert.equal(intend.group,'none')
  assert.match(intend.text,/допуска нет: по журналу отправка не разрешалась/)
  const admit=one([line('intend','tell_3'),line('admit','tell_3')],[...finished,ev('request_sent','tell_3')])
  assert.equal(admit.label,'? Допуск · результат неизвестен')
  assert.equal(admit.group,'unknown')
  assert.match(admit.text,/Сама отправка и её результат не доказаны/)
  assert.doesNotMatch(admit.label+admit.text,/подтвержд|выполнен|исполнено/)
  const wait=one([line('intend','tell_3'),line('admit','tell_3'),line('due','tell_3','',{at:1700000000123})])
  assert.equal(wait.label,'? Ожидание срока · результат неизвестен')
  assert.match(wait.text,/Срок: .* UTC\./)
  assert.equal(wait.chain,'намерение → допуск → срок ожидания')
})

test('a done line and a resolved line are both only what the executor recorded',()=>{
  const applied=one([line('intend','job-2'),line('admit','job-2'),line('done','job-2','applied')])
  assert.equal(applied.label,'■ Подтверждение получателя · запись исполнителя')
  assert.equal(applied.group,'recorded')
  assert.equal(applied.resolved,false)
  assert.match(applied.text,/Исполнитель записал, что получатель подтвердил выполнение\. Это запись исполнителя, а не квитанция получателя\./)
  const refused=one([line('intend','job-2'),line('admit','job-2'),line('done','job-2','refused')])
  assert.equal(refused.label,'× Отказ получателя · запись исполнителя')
  assert.equal(refused.group,'refused')
  assert.match(refused.text,/Исполнения по этой записи нет/)
  for(const [outcome,state,cls] of [['http1','http','состояния'],['exit1','exit','выхода']]){
    const bare=one([line('intend','job-2'),line('admit','job-2'),line('done','job-2',outcome)])
    assert.equal(bare.state,state)
    assert.equal(bare.label,'■ Внешний результат · запись исполнителя')
    assert.match(bare.text,new RegExp('Код '+cls+' в модель не передан'))
    const coded=one([line('intend','job-2'),line('admit','job-2'),line('done','job-2',outcome,{status:503})])
    assert.match(coded.text,new RegExp('Код '+cls+' 503'))
    const lookup=one([line('intend','job-2'),line('admit','job-2'),line('resolved','job-2',outcome,{status:200,evidence:'lookup=i-9'})])
    assert.equal(lookup.group,'resolved')
    assert.equal(lookup.label,'■ Разрешение: '+(outcome==='http1'?'ответ HTTP':'выход процесса')+' · запись журнала')
    assert.doesNotMatch(lookup.text+lookup.label,/квитанци|сверк|lookup=/)
  }
})

test('a resolved timer is a journal record that proves neither the term nor an outside effect',()=>{
  const armed=one([line('intend','wait-1'),line('timer','wait-1')])
  assert.equal(armed.state,'waiting')
  assert.equal(armed.chain,'намерение → допуск таймера')
  const elapsed=one([line('intend','wait-1'),line('timer','wait-1'),line('resolved','wait-1','applied',{evidence:'due=1700000000123'})])
  assert.equal(elapsed.state,'r-due')
  assert.equal(elapsed.label,'■ Разрешение срока · запись журнала')
  assert.equal(elapsed.group,'resolved')
  assert.match(elapsed.text,/Для ожидания записано разрешение: подтверждение\. .*наступление срока и тем более выполнение не доказаны/)
  assert.doesNotMatch(elapsed.text,/сверк|наступил|due=/)
})

test('the real timer journal: intend, timer, resolved applied',()=>{
  // As the executor leaves a timer party: three lines, only the outcome word reaches the model.
  const real=[{kind:'intend',id:'timer-1',outcome:''},{kind:'timer',id:'timer-1',outcome:''},{kind:'resolved',id:'timer-1',outcome:'applied'}]
  const m=effectEvidence({events:[],journal:real})
  assert.equal(m.entries.length,1)
  const [timer]=m.entries
  assert.equal(timer.id,'timer-1')
  assert.equal(timer.state,'r-due')
  assert.equal(timer.group,'resolved')
  assert.equal(timer.label,'■ Разрешение срока · запись журнала')
  assert.equal(timer.chain,'намерение → допуск таймера → разрешение журнала: подтверждение')
  assert.equal(timer.source,'Источник: записи журнала №1, №2, №3')
  assert.equal(timer.bound,'События двигателя по этому идентификатору не найдены.')
  assert.ok(timer.steps.every(s=>s.mark==='ok'))
  assert.equal(m.summary,'Записей в журнале: 3. Идентификаторов: 1 (неизвестный исход разрешён записью журнала — 1).')
  const page=text(paint({events:[],journal:real}))
  assert.doesNotMatch(page,/квитанци|сверк|✓|наступил|выполнение подтверждено/)
  assert.match(page,/наступление срока и тем более выполнение не доказаны/)
})

test('lines out of protocol order make the id unproven',()=>{
  const cases=[
    [[line('admit','a-1')],'допуску не предшествует намерение',1],
    [[line('done','a-1','applied')],'результат записан без допуска',1],
    [[line('resolved','a-1','applied')],'разрешение записано без допуска',1],
    [[line('intend','a-1'),line('due','a-1')],'срок записан без допуска',2],
    [[line('intend','a-1'),line('admit','a-1'),line('admit','a-1')],'допуск записан повторно',3],
    [[line('intend','a-1'),line('admit','a-1'),line('timer','a-1')],'допуск записан повторно',3],
    [[line('intend','a-1'),line('timer','a-1'),line('due','a-1')],'срок записан повторно',3],
    [[line('intend','a-1'),line('admit','a-1'),line('due','a-1'),line('due','a-1')],'срок записан повторно',4],
    [[line('intend','a-1'),line('admit','a-1'),line('done','a-1','applied'),line('done','a-1','applied')],'после результата записан ещё один результат',4],
    [[line('intend','a-1'),line('admit','a-1'),line('done','a-1','refused'),line('resolved','a-1','applied')],'разрешение записано после известного результата',4],
    [[line('intend','a-1'),line('admit','a-1'),line('due','a-1'),line('done','a-1','applied'),line('resolved','a-1','refused')],'разрешение записано после известного результата',5],
    [[line('intend','a-1'),line('admit','a-1'),line('done','a-1','weird value')],'исход отметки не распознан',3],
    [[line('intend','a-1'),line('admit','a-1'),line('resolved','a-1','x')],'исход разрешения не распознан',3],
    [[line('intend','a-1'),line('admit','a-1'),line('done','a-1','')],'исход отметки не распознан',3],
    [[line('intend','a-1'),line('zzz','a-1')],'строка не относится к протоколу журнала',2],
    [[line('intend','a-1'),line('intend','a-1')],'намерение записано повторно',2]]
  for(const [journal,why,n] of cases){
    const entry=one(journal)
    assert.equal(entry.state,'conflict',JSON.stringify(journal))
    assert.equal(entry.label,'! Журнал противоречив')
    assert.equal(entry.group,'conflict')
    assert.equal(entry.resolved,false)
    assert.match(entry.text,new RegExp('Запись №'+n+' \\(.*\\) '+why+'\\. .*шаги этого идентификатора не доказаны'))
    assert.equal(entry.steps[n-1].mark,'bad')
    assert.ok(entry.steps.slice(n).every(s=>s.mark==='untested'))
    assert.match(entry.chain,/✗ /)
    assert.doesNotMatch(entry.text,/weird|zzz/)
  }
  // A lost reply is the one result a resolution may follow; nothing may follow a done line.
  assert.equal(label([line('intend','a-1'),line('admit','a-1'),line('done','a-1','lost'),line('resolved','a-1','applied')]),'■ Разрешение: подтверждение · запись журнала')
  assert.equal(one([line('intend','a-1'),line('admit','a-1'),line('done','a-1','applied'),line('admit','a-1')]).state,'conflict')
})

test('identifiers are joined only by an exact safe word',()=>{
  const bad=one([line('intend','x/y'),line('admit','a b'),line('intend',''),line('intend','x'.repeat(65)),line('admit','<img>')])
  assert.equal(bad.id,'')
  assert.equal(bad.state,'conflict')
  assert.match(bad.text,/Строк журнала без распознанного идентификатора: 5\./)
  assert.ok(bad.steps.every(s=>s.mark==='bad'))
  assert.equal(bad.bound,'')
  const m=effectEvidence(history([line('intend','x/y'),line('admit','<img>')]))
  assert.equal(m.summary,'Записей в журнале: 2. Ни одна не отнесена к распознанному идентификатору.')
  const mixed=effectEvidence(history([line('intend','a-1'),line('intend','?'),line('admit','a-1')]))
  assert.match(mixed.summary,/Идентификаторов: 1 \(результат неизвестен — 1\)\. Без распознанного идентификатора — 1\./)
})

test('engine events bind by the same request id and nothing else',()=>{
  const events=[ev('request_ordered','agent-1',0),ev('request_sent','agent-10',1),ev('request_closed','agent-1',2),{code:'<b>',record:{request:'agent-1'}},null,{code:'request_sent'}]
  const entry=one([line('intend','agent-1'),line('admit','agent-1')],events)
  assert.equal(entry.bound,'События двигателя по этому идентификатору: Запрос заказан (шаг 0) → Запрос закрыт (шаг 2) → событие без названия (шаг —).')
  assert.equal(entry.state,'admitted','a closing event does not settle the journal')
  assert.equal(one([line('intend','agent-1')],[ev('request_sent','agent-1',1)]).bound,'События двигателя по этому идентификатору: Запрос отправлен (шаг 1). Отметка отправки двигателем не доказывает результат.')
  assert.equal(one([line('intend','agent-1')],[ev('request_sent','agent-10')]).bound,'События двигателя по этому идентификатору не найдены.')
  assert.equal(effectEvidence(history([line('intend','agent-1')],null)).entries[0].bound,'События двигателя не переданы.')
})

test('ids are independent and keep the order of the journal',()=>{
  const m=effectEvidence(history([line('intend','b-2'),line('intend','a-1'),line('admit','b-2'),line('admit','a-1'),line('done','a-1','applied'),line('done','a-1','applied'),
    line('done','b-2','lost'),line('resolved','b-2','applied')]))
  assert.deepEqual(m.entries.map(e=>e.id),['b-2','a-1'])
  assert.deepEqual(m.entries.map(e=>e.state),['r-applied','conflict'])
  assert.equal(m.summary,'Записей в журнале: 8. Идентификаторов: 2 (неизвестный исход разрешён записью журнала — 1, противоречивых записей — 1).')
  const many=effectEvidence(history([line('intend','n-1'),line('intend','u-1'),line('admit','u-1'),line('intend','r-1'),line('admit','r-1'),line('done','r-1','applied'),
    line('intend','t-1'),line('timer','t-1'),line('resolved','t-1','applied',{evidence:'due=5'}),line('intend','f-1'),line('admit','f-1'),line('done','f-1','refused')]))
  assert.equal(many.summary,'Записей в журнале: 12. Идентификаторов: 5 (только намерение — 1, результат неизвестен — 1, результат записан исполнителем — 1, неизвестный исход разрешён записью журнала — 1, отказ — 1).')
})

const readEffects=()=>readFileSync(new URL('./effects.js',import.meta.url),'utf8')
test('nothing raw or private reaches the page',()=>{
  const journal=[line('intend','<img src=x>',{outcome:'/home/karkas'}),line('intend','job-2'),line('admit','job-2'),line('resolved','job-2','applied',{evidence:'/home/karkas/runs/r1',status:'<script>'}),
    line('intend','job-3'),line('admit','job-3'),line('done','job-3','exit1',{status:'1; rm -rf /'})]
  const root=paint(history(journal,[{code:'<script>alert(1)</script>',record:{request:'job-2'}}]))
  const shown=text(root)
  for(const s of ['<img','<script','/home/','karkas','rm -rf','sha256','undefined','NaN','artifact','journal.md','null'])assert.ok(!shown.includes(s),'leak '+s)
  assert.match(shown,/чем она установлена, модель не передаёт/)
  assert.doesNotMatch(shown,/runs|job=/)
  assert.match(shown,/Код выхода в модель не передан/)
  assert.match(shown,/идентификатор не распознан/)
  const src=readEffects()
  assert.doesNotMatch(src,/innerHTML|insertAdjacentHTML|outerHTML|document\.write|eval\(|fetch\(|setTimeout|setInterval/)
})

test('the panel is one accessible list of labelled entries',()=>{
  const root=paint(history([line('intend','job-2'),line('admit','job-2'),line('done','job-2','lost'),line('resolved','job-2','applied',{evidence:'job=2'}),
    line('intend','job-3'),line('admit','job-3'),line('done','job-3','applied')],[ev('machine_finished',undefined,9)]))
  assert.deepEqual(root.children.map(c=>c.tagName),['small','p','ul','p'])
  const [head,summary,list,foot]=root.children
  assert.match(head.textContent,/ЧТО ПРОИЗОШЛО СНАРУЖИ/)
  assert.match(summary.textContent,/Записей в журнале: 7\. Идентификаторов: 2/)
  assert.match(foot.textContent,/Допуск, потеря ответа, разрешение журнала и финиш машины не доказывают исполнение\. Отсутствие записи — не отсутствие эффекта\./)
  assert.equal(list.getAttribute('role'),'region')
  assert.equal(list.getAttribute('aria-label'),'Что произошло снаружи')
  assert.equal(list.getAttribute('tabindex'),'0')
  const items=has(root,'fx-item')
  assert.equal(items.length,2)
  assert.equal(items[0].getAttribute('data-state'),'r-applied')
  assert.equal(items[0].getAttribute('data-group'),'resolved')
  assert.equal(items[1].getAttribute('data-group'),'recorded')
  assert.deepEqual(has(root,'fx-state').map(x=>x.textContent),['■ Разрешение: подтверждение · запись журнала','■ Подтверждение получателя · запись исполнителя'])
  assert.deepEqual(has(root,'fx-id').map(x=>x.textContent),['job-2','job-3'])
  assert.equal(has(root,'fx-events')[0].textContent,'События двигателя по этому идентификатору не найдены.')
  assert.ok(walk(root).every(x=>!('onclick' in x)),'the panel sends nothing and opens nothing')
})

test('an outside receipt is reported beside the lines and proves nothing',()=>{
  const journal=[line('intend','job-2'),line('admit','job-2'),line('done','job-2','applied'),line('intend','job-3')]
  const bare=effectEvidence(history(journal))
  const receipts=[{id:'job-2',attempt:1,status:'matched'},{id:'job-3',attempt:2,status:'conflict'},{id:'job-9',attempt:1,status:'missing'},
    {id:'job-2',status:'weird'},{id:'x/y',status:'matched'},{id:'job-3',status:'missing'}]
  const m=effectEvidence(history(journal,[],{receipts}))
  assert.deepEqual(m.entries.map(e=>[e.state,e.group,e.label]),bare.entries.map(e=>[e.state,e.group,e.label]))
  assert.equal(m.entries[0].resolved,false,'a fixture never marks a request as resolved')
  assert.equal(m.entries[0].outer,'Отдельная квитанция (внешняя фикстура): попытка 1 — поля отдельной квитанции совпадают с outbox; это только сверка полей, подлинность и выполнение не доказаны; попытка не указана — статус не распознан.')
  assert.equal(m.entries[1].outer,'Отдельная квитанция (внешняя фикстура): попытка 2 — поля отдельной квитанции расходятся с outbox; попытка не указана — отдельная квитанция не найдена.')
  assert.match(m.summary,/ Отдельных квитанций без записи в журнале — 1\. Подлинность и выполнение не доказаны\./)
  const page=paint(history(journal,[],{receipts}))
  assert.doesNotMatch(m.summary+text(page),/weird|job-9|x\/y/)
  assert.equal(has(page,'fx-outer').length,2)
  assert.equal(has(paint(history(journal)),'fx-outer').length,0)
  assert.equal(effectEvidence(history(journal,[],{receipts:'x'})).summary,bare.summary)
  const lost=effectEvidence(history([line('intend','a-1'),line('admit','a-1')],[],{receipts:[{id:'a-1',attempt:1,status:'matched'}]}))
  assert.equal(lost.entries[0].state,'admitted','matched alone does not settle an admitted request')
  assert.match(lost.summary,/Идентификаторов: 1 \(результат неизвестен — 1\)\./)
})

test('output is pure and redelivery does not double it',()=>{
  const h=history([line('intend','job-2'),line('admit','job-2'),line('done','job-2','lost'),line('resolved','job-2','applied')],[ev('request_sent','job-2')])
  const before=JSON.stringify(h),m=effectEvidence(h)
  assert.equal(JSON.stringify(h),before)
  assert.deepEqual(Object.keys(m).sort(),['entries','loaded','notes','summary'])
  assert.deepEqual(effectEvidence(JSON.parse(before)),m)
  const first=paint(h),again=paint(h)
  assert.equal(first.children.length,again.children.length)
  assert.equal(has(first,'fx-item').length,1)
  assert.equal(text(first),text(again))
})

test('a refused timer never turns into a positive resolution',()=>{
  const {entries}=effectEvidence({journal:[line('intend','t'),line('timer','t'),line('resolved','t','refused')]})
  assert.equal(entries[0].state,'r-refused')
  assert.equal(entries[0].group,'refused')
})
