// Unit tests for the transition diagnosis. Pure Node, no browser: node --test tools/viewer/src/diagnosis.test.mjs
// The source is embedded as one script without imports or exports and is loaded through vm the same way.
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

// Values cross the vm boundary: the model is compared as plain data.
const plain=v=>JSON.parse(JSON.stringify(v))
const source=readFileSync(new URL('./diagnosis.js',import.meta.url),'utf8')
assert.doesNotMatch(source,/^\s*(import|export)\s/m)
const context=vm.createContext({})
vm.runInContext(source+'\nglobalThis.out=diagnosisTools',context,{filename:'diagnosis.js'})
const {diagnose,paintDiagnosis,partial,paintPartial}=context.out
const D=(...a)=>plain(diagnose(...a))
assert.equal(typeof diagnose,'function')

// Smallest document stub: text, children, dataset and attributes. No markup is ever parsed.
function element(tag){
  const kids=[],attrs={}
  const e={tagName:tag.toUpperCase(),children:kids,dataset:{},
    get textContent(){return (e._text||'')+kids.map(k=>k.textContent).join('')},
    set textContent(v){e._text=String(v);kids.length=0},
    append(...n){for(const x of n){x.parent=e;kids.push(x)}},
    replaceChildren(...n){kids.length=0;e._text='';e.append(...n)},
    setAttribute(k,v){attrs[k]=String(v)},getAttribute:k=>attrs[k]??null,
    set className(v){attrs.class=String(v)},get className(){return attrs.class??''}}
  return e
}
const walk=e=>[e,...e.children.flatMap(walk)]
const text=e=>walk(e).filter(x=>x._text).map(x=>x._text).join(' | ')
const kinds=e=>walk(e).filter(x=>x.className.split(' ').includes('dg-item')).map(x=>x.dataset.kind)
const paint=d=>{
  const root=element('div')
  context.document={createElement:element}
  paintDiagnosis(root,d)
  return root
}
const paintP=r=>{
  const root=element('div')
  context.document={createElement:element}
  paintPartial(root,r)
  return root
}
const P=(...a)=>plain(partial(...a))

const row=(n,to,event,guard)=>({n,to,event:{kind:'event',secret:'RAW'},state:'Mid',guard,restart:n===1})
const tree=()=>({meta:{machine:'Probe',initial:'Ask',revision:'r1'},states:[
  {node:{name:'Ask',kind:'plain'},rows:[row(1,'Mid','e','Ask#1 == 9 || !(x < 2)'),row(0,'x','e')],accept:[]},
  {node:{name:'Mid',kind:'plain'},rows:[row(1,'Done','e','n >= 1 && str != zzz'),row(2,'Done','e',''),row(3,'Ask','e','bad guard')],accept:[{n:0,to:'Done',event:{kind:'a'}}]},
  {node:{name:'Done',kind:'final'},rows:[],accept:[]}],common:[{n:1,to:'Done',event:{kind:'c'}}],ends:[{n:1,state:'Done'}]})
const ev=(code,step,state='Mid',request)=>({code,record:{step,state,request,params:{secret:'RAW'}}})
const history=(events,extra={})=>({trace:'t',artifact:'a',step:2,state:'Mid',events,taken:[],journal:[],...extra})
const check=(row,outcome)=>({row,outcome,params:{secret:'RAW'}})
const report=(checks,extra={})=>({step:2,side:'new',before:'Mid',after:'Done',tree_pinned:true,
  matched_rows:checks.filter(c=>c.outcome==='chosen').map(c=>c.row),checks,
  verification:{status:'match',scope:'after_state',proves_row:false},...extra})
const model=(explanation,events,extra={})=>({meta:{machine:'Probe'},...tree(),history:history(events,extra),explanation})
const saved=[ev('machine_started',0,'Ask'),ev('snapshot_ordered',2,'Mid')]

test('model without report: taken bound exactly as screen.js binds it, nothing else claimed',()=>{
  const d=D(model(null,saved))
  // Plain summary first, then the gaps; the taken row is explained by the tree without inventing anything.
  assert.deepEqual(d.summary.map(x=>[x.kind,x.label]),[['fact','Пройденная строка'],['unknown','Решение'],['unknown','Эффект']])
  assert.match(d.summary[1].text,/причина выбора строки не известны/)
  assert.match(d.gaps.at(-1),/связь этих трёх записей/)
  const full=D(model(report([check('Mid#1','chosen'),check('Mid#2','guard_false')]),saved,{taken:['Mid#1']}))
  assert.deepEqual(full.summary.map(x=>x.kind),['fact','restored','restored','unknown'])
  assert.match(full.summary[0].text,/1 строку: Mid#1\.$/)
  assert.match(full.summary[1].text,/^Mid → Done · строка с перезапуском · форма условия: >= && != \(без значений\)\. \(прочитано из схемы участка\)\.$/)
  assert.match(full.summary[2].text,/По отчёту: шаг 2, Mid → Done\. .*ложны по отчёту/)
  assert.deepEqual(full.report.path.map(x=>x.kind),['restored','restored','restored','restored'])
  assert.match(full.report.path[1].text,/проверки строк в таком порядке: №1 Mid#1 — выбрана; №2 Mid#2 — не выбрана\.$/)
  assert.deepEqual(full.report.path[2],{kind:'restored',label:'Выбор',text:'Выбрана строка Mid#1.'})
  assert.deepEqual(full.report.checks.map(c=>[c.pattern,c.guard,c.shape,c.restart]),[['matched','true','форма условия: >= && != (без значений).',true],['matched','false','операторы условия не названы.',false]])
  assert.equal(full.gaps.some(g=>/Шаг: отчёт описывает шаг 2/.test(g)),true)
  assert.equal(full.gaps.some(g=>/Независимой квитанции нет/.test(g)),true)
  const page2=paint(full)
  assert.match(text(page2),/Коротко/)
  assert.match(text(page2),/Путь решения по отчёту/)
  assert.match(text(page2),/событие подошло; условие истинно · строка с перезапуском · форма условия: >= && != \(без значений\)\./)
  assert.match(text(page2),/Чего не хватает до доказательства/)
  assert.doesNotMatch(text(page2),/secret|RAW/)
  const noTree=D({...model(report([check('Mid#1','chosen')]),saved,{taken:['Mid#1']}),versions:[{start:2,tree:tree()}]})
  assert.equal(noTree.summary[1].kind,'unknown')
  assert.equal(noTree.report.checks[0].shape,'форма условия не известна: схемы участка нет.')
  assert.match(noTree.gaps.join(),/Mid#1: Схема участка не загружена/)
  const shape=D(model(report([check('Mid#1','chosen'),{row:'Mid#2',outcome:'skipped'}]),saved,{taken:['Mid#3']})).report.checks
  assert.deepEqual(shape.map(c=>[c.pattern,c.guard]),[['matched','true'],['not_evaluated','not_evaluated']])
  assert.equal(d.taken.kind,'fact')
  assert.equal(d.taken.status,'confirmed')
  assert.equal(d.report.present,false)
  assert.equal(d.request.present,false)
  for(const events of [[ev('snapshot_ordered',3,'Mid'),ev('machine_started',0,'Ask')],[ev('snapshot_ordered',1,'Mid'),ev('machine_started',0,'Ask')],
    [ev('snapshot_ordered',2,'Done'),ev('machine_started',0,'Ask')],[ev('request_sent',2,'Mid'),ev('machine_started',0,'Ask')]]){
    const t=D(model(null,events)).taken
    assert.equal(t.status,'unconfirmed')
    assert.equal(t.kind,'unknown')
    assert.deepEqual(t.rows,[])
  }
  const bound=D(model(null,saved,{taken:['Mid#1','bad row','x/y']})).taken
  assert.deepEqual(bound.rows,['Mid#1'])
  assert.doesNotMatch(bound.text,/журнал/)
  const earlier=D(model(null,saved,{taken:['Mid#1']}),0).taken
  assert.equal(earlier.status,'unconfirmed')
  assert.deepEqual(earlier.rows,[])
  assert.match(earlier.text,/не последнее событие/)
  assert.equal(D({meta:{}}).taken.status,'no_history')
  const page=paint(d)
  assert.equal(kinds(page)[0],'fact')
  assert.match(text(page),/отсутствует: порядок проверок и причины не известны/)
  assert.doesNotMatch(text(page),/RAW/)
})

test('two rows into Done: one Done does not choose, false, skipped and no information are told apart',()=>{
  const both=model(report([check('Mid#1','chosen'),check('Mid#2','guard_false')]),saved)
  let r=D(both).report
  assert.equal(r.kind,'restored')
  assert.equal(r.separate,true)
  assert.deepEqual(r.matched,['Mid#1'])
  assert.deepEqual(r.checks.map(c=>[c.n,c.row,c.outcome,c.kind]),[[1,'Mid#1','chosen','restored'],[2,'Mid#2','guard_false','restored']])
  assert.deepEqual(r.alternatives.map(a=>[a.row,a.verdict]),[['Mid#2','false']])
  assert.match(r.choice,/ложны по отчёту/)
  const skipped=model(report([check('Mid#1','chosen'),check('Mid#2','skipped')]),saved)
  assert.match(D(skipped).report.choice,/пропущена без вычисления, её ложь не доказана/)
  assert.doesNotMatch(D(skipped).report.choice,/ложны по отчёту/)
  const silent=model(report([check('Mid#1','chosen')]),saved)
  const s=D(silent).report
  assert.deepEqual(s.alternatives.map(a=>a.verdict),['unknown'])
  assert.match(s.choice,/Одна цель не выбирает между ними/)
  assert.match(s.choice,/сведений нет|не содержит/)
  const double=model(report([check('Mid#1','chosen'),check('Mid#2','chosen')]),saved)
  assert.match(D(double).report.choice,/какая из них пройдена, не известно/)
  assert.equal(D(model(report([check('Mid#3','chosen'),check('Mid#1','guard_false'),check('Mid#2','guard_false')]),saved)).report.alternatives.length,0)
  assert.equal(D(model(report([check('Mid#1','guard_false')]),saved)).report.checks.filter(c=>c.outcome==='chosen').length,0)
  assert.match(D(model(report([check('Mid#1','guard_false')]),saved)).report.choice,/не отмечает выбранной/)
  const alone=D(model(report([check('Mid#3','chosen'),check('Mid#1','guard_false'),check('Mid#2','guard_false')]),saved)).report
  assert.equal(alone.alternatives.length,0)
  assert.match(alone.choice,/не объясняет выбор/)
  assert.doesNotMatch(alone.choice,/единственная|не требовал/)
})

test('report stays aside: every binding field is named on its own and nothing is attached',()=>{
  const d=D(model(report([check('Mid#1','chosen')]),saved,{taken:['Mid#1']}))
  const b=d.report.binding
  assert.equal(b.attached,false)
  assert.equal(b.run,'unknown')
  assert.equal(b.event,'unknown')
  assert.equal(b.step,'unverified')
  assert.equal(b.tree,'pinned')
  assert.equal(b.why.length,4)
  assert.equal(D(model(report([check('Mid#1','chosen')],{tree_pinned:false}),saved)).report.binding.tree,'unknown')
  assert.equal(d.taken.rows[0],'Mid#1')
  // A taken row and a chosen row are two different statements and are never merged.
  assert.equal(d.report.checks[0].kind,'restored')
  assert.equal(d.taken.kind,'fact')
  assert.match(d.report.verification.text,/Совпадает/)
  assert.equal(d.report.verification.kind,'fact')
  const page=paint(d)
  assert.match(text(page),/Связь|не проверена/)
  assert.match(text(page),/Дерево: байты совпали/)
  assert.equal(kinds(page).filter(k=>k==='unknown').length>=5,true)
})

test('each tampered contract field is either caught or stays unknown, never a claim',()=>{
  const base=[check('Mid#1','chosen'),check('Mid#2','guard_false')]
  const tampered={
    matched_rows:model(report(base,{matched_rows:['Mid#2']}),saved),
    proves_row:model(report(base,{verification:{status:'match',scope:'after_state',proves_row:true}}),saved),
    status:model(report(base,{verification:{status:'success',scope:'after_state',proves_row:false}}),saved),
    tree_pinned:model(report(base,{tree_pinned:false}),saved),
    step:model(report(base,{step:99}),saved),
    side:model(report(base,{side:'old'}),saved),
    before:model(report(base,{before:'Ask'}),saved),
    after:model(report(base,{after:'Ask'}),saved),
    checks:model({...report(base),checks:[check('Mid#2','chosen'),{row:'a/b',outcome:'weird thing'},null,check('Mid#1','chosen')]},saved),
  }
  for(const [name,m] of Object.entries(tampered)){
    const r=D(m).report
    assert.equal(r.binding.attached,false,name)
    assert.equal(r.kind,'restored',name)
    assert.doesNotMatch(JSON.stringify(r),/RAW|weird thing|a\/b/,name)
  }
  assert.match(D(tampered.matched_rows).report.integrity.join(),/matched_rows расходится/)
  assert.match(D(tampered.proves_row).report.integrity.join(),/proves_row/)
  assert.match(D(tampered.status).report.integrity.join(),/Статус сверки не распознан/)
  assert.equal(D(tampered.status).report.verification.recognized,false)
  assert.equal(D(tampered.tree_pinned).report.integrity.length,0)
  assert.equal(D(tampered.step).report.step,99)
  assert.equal(D(tampered.side).report.side,'old')
  assert.deepEqual(D(tampered.before).report.alternatives.map(a=>a.verdict),['false'])
  assert.deepEqual(D(tampered.checks).report.checks.map(c=>c.row),['Mid#2','—','Mid#1'])
  for(const bad of [null,undefined,'x',{},{step:'2'},{step:2,checks:'x',matched_rows:5,verification:5}]){
    const r=D(model(bad,saved)).report
    assert.equal(r.present,Number.isInteger(bad?.step))
    assert.doesNotMatch(JSON.stringify(r),/undefined|\[object/)
  }
})

test('order of the open event: admission and marks never become a performed effect, gap stays without receipt',()=>{
  const journal=[{kind:'intend',id:'q1',outcome:''},{kind:'admit',id:'q1',outcome:''},{kind:'intend',id:'other',outcome:''}]
  const events=[ev('machine_started',0,'Ask'),ev('request_ordered',1,'Ask','q1'),ev('request_sent',2,'Mid','q1')]
  const d=D(model(null,events,{journal}))
  assert.equal(d.position.n,3)
  assert.equal(d.request.gap,true)
  assert.match(d.request.text,/Записан допуск\. Допуск — не отправка: сама отправка и её результат не доказаны/)
  assert.match(d.request.receipt,/Независимой квитанции нет/)
  assert.deepEqual(d.request.journal.map(l=>[l.n,l.kind]),[[1,'intend'],[2,'admit']])
  assert.deepEqual(d.request.marks.map(e=>e.n),[2,3])
  const intend=D(model(null,events,{journal:journal.slice(0,1)})).request
  assert.equal(intend.kind,'unknown')
  assert.match(intend.text,/допуска нет\. Что было дальше, журнал не говорит/)
  assert.doesNotMatch(intend.text,/намерение|не разрешалась/)
  assert.match(D(model(null,events,{journal:[{kind:'intend',id:'q1',outcome:''},{kind:'timer',id:'q1',outcome:''}]})).request.text,/допуск таймера\. Допуск — не отправка: сама отправка и её результат не доказаны/)
  const lost=D(model(null,events,{journal:[...journal.slice(0,2),{kind:'done',id:'q1',outcome:'lost'}]})).request
  assert.match(lost.text,/ответ потерян/)
  assert.doesNotMatch(lost.text,/выполнено|успешн/)
  const resolved=D(model(null,events,{journal:[...journal.slice(0,2),{kind:'resolved',id:'q1',outcome:'applied'}]})).request
  assert.equal(resolved.kind,'fact')
  assert.match(resolved.text,/Чем она установлена, модель не передаёт: выполнение не доказано/)
  assert.equal(resolved.gap,true)
  const receipt=D(model(null,events,{journal,receipts:[{id:'q1',attempt:1,status:'matched'}]})).request
  assert.equal(receipt.gap,true)
  assert.match(receipt.text,/фикстуры по этому идентификатору: поля совпадают/)
  assert.doesNotMatch(receipt.text,/независимая квитанция получена|подлинность/)
  const conflict=D(model(null,events,{journal,receipts:[{id:'q1',status:'conflict'}]})).request
  assert.equal(conflict.gap,true)
  assert.equal(D(model(null,[...events,ev('request_closed',3,'Mid','bad id')],{journal}),3).request.present,false)
  assert.doesNotMatch(JSON.stringify(d),/RAW|other/)
  const page=paint(d)
  assert.match(text(page),/Журнал №1 · намерение/)
  assert.match(text(page),/Событие №2 · Запрос/)
})

test('tree comes from the version of the cursor; a gap has no rows',()=>{
  const versions=[{start:0,tree:tree()},{start:2,tree:{...tree(),states:[{node:{name:'Mid'},rows:[row(1,'Done','e'),row(2,'Done','e')]}]}}]
  const events=[ev('machine_started',0,'Ask'),ev('request_ordered',1,'Mid','q'),ev('request_sent',2,'Mid','q')]
  const x=report([check('Mid#1','chosen'),check('Mid#2','skipped')])
  assert.equal(D({...model(x,events),versions},0).report.position,'version')
  assert.deepEqual(D({...model(x,events),versions},0).report.checks.map(c=>c.known),[true,true])
  assert.equal(D({...model(x,events),versions:[{start:2,tree:tree()}]},0).report.position,'gap')
  assert.deepEqual(D({...model(x,events),versions:[{start:2,tree:tree()}]},0).report.checks.map(c=>c.known),[false,false])
  assert.equal(D(model(x,events)).report.position,'whole')
  assert.equal(D(model(x,events),99).position.n,3)
  // The same request id in two versions: events of the other version are not neighbours of the open one.
  const twice=[ev('machine_started',0,'Ask'),ev('request_ordered',1,'Mid','q'),ev('machine_started',0,'Ask'),ev('request_sent',2,'Mid','q'),ev('request_closed',3,'Mid','q')]
  const split={...model(null,twice),versions:[{start:0,tree:tree()},{start:2,tree:tree()}]}
  assert.deepEqual(D(split,1).request.marks.map(e=>e.n),[2])
  assert.deepEqual(D(split,1).request.range,{from:1,to:2})
  // The journal and the receipts belong to the last segment: an equal id in an earlier one binds nothing.
  const full={...split,history:{...split.history,journal:[{kind:'admit',id:'q',outcome:''}],receipts:[{id:'q',status:'matched'}]}}
  assert.deepEqual(D(full,1).request.journal,[])
  assert.doesNotMatch(D(full,1).request.receipt,/фикстуры/)
  assert.equal(D(full,1).request.kind,'unknown')
  assert.deepEqual(D(full,3).request.journal,[{n:1,kind:'admit',outcomeName:'исход не распознан'}])
  assert.match(D(full,3).request.receipt,/фикстуры/)
  assert.equal(D(full,3).request.kind,'fact')
  // Appending to the same array reuses the index and adds the tail only.
  assert.deepEqual(D(model(null,twice,{journal:[{kind:'intend',id:'q',outcome:''}]}),1).request.journal,[{n:1,kind:'intend',outcomeName:'исход не распознан'}])
  assert.deepEqual(D(split,3).request.marks.map(e=>e.n),[4,5])
  assert.deepEqual(D(split,3).request.range,{from:3,to:5})
  assert.deepEqual(D(split,3).request.range,{from:3,to:5})
  assert.deepEqual(D(model(null,twice),3).request.marks.map(e=>e.n),[2,4,5])
  // An unclaimed head is a gap up to the first version: its events only, no journal of the last segment.
  const gap={...model(x,twice),versions:[{start:4,tree:tree()}]}
  const g=D(gap,3)
  assert.equal(g.report.position,'gap')
  assert.deepEqual(g.request.marks.map(e=>e.n),[2,4])
  assert.deepEqual(g.request.range,{from:1,to:4})
  assert.equal(g.request.notes.length,1)
  assert.deepEqual(D(gap,4).request.marks.map(e=>e.n),[5])
  assert.equal(D(gap,4).request.notes.length,0)
  assert.deepEqual(D(gap,4).request.range,{from:5,to:5})
  // A growing events array is indexed once: the tail is added, the head is not walked again.
  const growing=[ev('machine_started',0,'Ask'),ev('request_ordered',1,'Mid','q')]
  const live=model(null,growing,{journal:[]}),before=D(live,1).request.marks.map(e=>e.n)
  growing.push(ev('request_sent',2,'Mid','q'),ev('request_closed',3,'Mid','q'))
  assert.deepEqual(before,[2])
  assert.deepEqual(D(live,1).request.marks.map(e=>e.n),[2,3,4])
  // Unfit request ids are neither indexed nor shown.
  assert.equal(D(model(null,[...events,ev('request_closed',3,'Mid','bad id')],[]),3).request.present,false)
  assert.equal(D(model(x,[])).position,null)
  paintDiagnosis(null,D(model(x,events)))
  paintDiagnosis({},D(model(x,events)))
  paintDiagnosis({replaceChildren:5},D(model(x,events)))
})

test('projected end rows are an array and a missing receipt is not a conflict',()=>{
  const model={
    ends:[{state:'Done',n:1}],history:{events:[{record:{request:'timer-1'}}],
      receipts:[{id:'timer-1',status:'missing'}]},
    explanation:{step:2,checks:[{row:'end:Done#1',outcome:'chosen'}]}
  }
  const d=D(model,0)
  assert.equal(d.report.checks[0].known,true)
  assert.match(d.request.receipt,/отсутствует/)
  assert.doesNotMatch(d.request.receipt,/расходятся/)
})

test('a guard error, a true guard and a pattern mismatch are not skipped checks',()=>{
  for(const outcome of ['guard_error','guard_true','pattern_false','no_row']){
    const r=D(model(report([check('Mid#1','chosen'),check('Mid#2',outcome)]),saved)).report
    assert.equal(r.alternatives[0].verdict,outcome)
    assert.doesNotMatch(r.choice,/пропущена|ложны/)
  }
})

test('seeking a request reuses the journal index until a new delivery replaces the journal',()=>{
  let reads=0
  const other={get id(){reads++;return 'other'},kind:'intend'}
  const history={events:[{record:{request:'q'}}],journal:[other,{id:'q',kind:'intend'}]}
  assert.equal(D({history},0).request.journal[0].n,2)
  const first=reads
  assert.ok(first>0)
  D({history},0)
  assert.equal(reads,first)
  history.journal=[other]
  assert.equal(D({history},0).request.journal.length,0)
  assert.ok(reads>first)
})

test('guard shape keeps operators and the words literal, other, else; operands and raw values never reach the page',()=>{
  const shaped=()=>({...tree(),states:[{node:{name:'Mid'},rows:[row(1,'Done','e','x == secret42 && literal'),row(2,'Done','e','!(n < 2) || other'),row(3,'Done','e','else'),row(4,'Done','e','RAW secret')]}]})
  const m=model(report([check('Mid#1','chosen')],{matched_rows:['Mid#1']}),saved)
  const alt=D({...m,...shaped()}).report.checks
  assert.deepEqual(alt.map(c=>c.shape),['форма условия: == && литерал (без значений).'])
  const all=D({...m,...shaped(),explanation:report([1,2,3,4].map(n=>check('Mid#'+n,'chosen')))}).report.checks
  assert.deepEqual(all.map(c=>c.shape),['форма условия: == && литерал (без значений).','форма условия: ! < || иное (без значений).','форма условия: иначе (без значений).','операторы условия не названы.'])
  assert.equal(all[0].restart,true)
  assert.equal(all[1].restart,false)
  const page=paint(D({...m,...shaped()}))
  assert.doesNotMatch(text(page),/secret42|RAW/)
})

test('why a row is not read is named exactly: no scheme, absent row, duplicate identifier, unnamed identifier',()=>{
  const base=model(report([check('Mid#1','chosen'),check('Mid#9','chosen'),check('end:Ask#7','chosen')],{matched_rows:['Mid#1']}),saved,{taken:['Mid#1','Mid#9']})
  const twice={...base,ends:[...base.ends,{state:'Ask',n:7},{state:'Ask',n:7}],states:[...base.states,{node:{name:'Other'},rows:[row(1,'Done','e','x > 1')]}]}
  const r=D(twice).report
  assert.deepEqual(r.checks.map(c=>[c.known,c.reason,c.shape]),[[true,'read','форма условия: >= && != (без значений).'],
    [false,'absent','форма условия не известна: строки нет в схеме участка.'],[false,'duplicate','форма условия не известна: строка в схеме не однозначна.']])
  // The duplicated row keeps the first meaning but is never read as one certain row.
  assert.doesNotMatch(r.checks[2].text,/> 1/)
  assert.match(r.integrity.join(),/Выбранная строка Mid#9 отсутствует в схеме машины/)
  assert.match(r.integrity.join(),/Выбранная строка end:Ask#7 не однозначна в схеме/)
  const t=D(twice).taken
  assert.equal(t.status,'confirmed')
  assert.deepEqual(t.details.map(x=>[x.row,x.kind,x.reason]),[['Mid#1','restored','read'],['Mid#9','unknown','absent']])
  assert.match(t.details[0].text,/строка с перезапуском · форма условия: >= && != \(без значений\)\./)
  assert.match(t.details[1].text,/^Строка отсутствует в схеме участка/)
  assert.doesNotMatch(t.details[1].text,/не загружена|схемы нет/)
  const page=paint(D(twice))
  assert.equal(kinds(page).filter(k=>k==='unknown').length>4,true)
  const unnamed=D(model(report([{row:'a/b',outcome:'chosen'}],{matched_rows:[]}),saved)).report
  assert.equal(unnamed.checks[0].reason,'no_id')
  assert.equal(unnamed.checks[0].shape,'форма условия не известна: идентификатор строки не назван.')
  assert.match(unnamed.integrity.join(),/Выбранная строка — не названа отчётом/)
  const whole=D({...model(report([check('Mid#1','chosen')],{matched_rows:['Mid#1']}),saved),
    states:[{node:{name:'Mid'},rows:[row(1,'Done','e','elsewhere x != otherness literalness')]}]}).report.checks[0]
  assert.equal(whole.shape,'форма условия: != (без значений).')
  assert.doesNotMatch(JSON.stringify(D(twice)),/RAW|secret/)
})

test('the paint shows the guard shape for a confirmed taken row in every place the row is listed',()=>{
  const d=D(model(report([check('Mid#1','chosen')],{matched_rows:['Mid#1']}),saved,{taken:['Mid#1']}))
  const page=paint(d)
  const wanted=['Коротко','Строки снимка','Условия строк · восстановлено из исхода проверки']
  const lines=walk(page).filter(x=>x.className.split(' ').includes('dg-item')&&walk(x).some(k=>k.textContent.includes('Mid#1'))&&wanted.includes(x.parent.getAttribute('aria-label'))&&!walk(x).some(k=>['Пройденная строка','Снимок'].includes(k.textContent)))
  const owners=lines.map(l=>l.parent.getAttribute('aria-label'))
  assert.deepEqual([...new Set(owners)].sort(),[...wanted].sort())
  for(const l of lines)assert.match(l.textContent,/форма условия: >= && != \(без значений\)/)
})

// The clean mode: one record of an incomplete history, by the projection of viewer.nv ({code, record:{state, step, at, request}}).
const rec=(code,record)=>({code,record})
const lines=root=>walk(root).filter(x=>x.className.split(' ').includes('dg-partial')).map(x=>[x.dataset.kind,x.textContent])
const caveat=root=>walk(root).filter(x=>x.className.split(' ').includes('dg-partial-caveat')).map(x=>x.textContent)
const paintLines=r=>lines(paintP(r))

test('partial reads one record only: time, step, state and the explicit request; a damaged value is not an absent one',()=>{
  const e=rec('request_sent',{at:1700000000000,step:7,state:'Mid',request:'q-1'})
  Object.freeze(e);Object.freeze(e.record)
  const r=P(e,4)
  assert.equal(r.kind,'partial')
  assert.equal(r.valid,true)
  assert.equal(r.reason,'read')
  assert.deepEqual(r.record,{n:5,code:'request_sent',label:'Отправка',time:1700000000000,step:7,state:'Mid',request:'q-1'})
  assert.deepEqual(r.status,{code:'read',time:'read',step:'read',state:'read',request:'read'})
  assert.deepEqual(r.fields.map(f=>[f.label,f.status,f.text]),[['время','read','время: 2023-11-14T22:13:20.000Z (1700000000000 мс)'],
    ['шаг','read','шаг: 7'],['состояние','read','состояние: «Mid»'],['запрос','read','запрос: q-1']])
  assert.match(r.text,/^Запись №5 · Отправка · время: .* · шаг: 7 · состояние: «Mid» · запрос: q-1\.$/)
  // One short caveat: the cause, the conditions and the result are unknown, the whole is unchecked. It is kept apart from the fields.
  assert.match(r.caveat,/История проверена не полностью.*причину, условия перехода и результат/)
  for(const f of r.fields)assert.doesNotMatch(f.text,/не известны|не проверено/)
  // No report, snapshot, journal, tree or summary of the full diagnosis: only the keys of the clean mode.
  assert.deepEqual(Object.keys(r).sort(),['caveat','fields','kind','reason','record','status','text','valid'])
  for(const k of ['report','taken','journal','receipts','versions','tree','summary','gaps','position','explanation','payload','params','unknown','binding','facts'])
    assert.equal(Object.hasOwn(r,k),false,k)
  assert.doesNotMatch(JSON.stringify(r),/RAW|secret|undefined|\[object/)
  const started=P(rec('machine_started',{at:0,step:0,state:'Ask'}),0)
  assert.deepEqual(started.record,{n:1,code:'machine_started',label:'Старт',time:0,step:0,state:'Ask',request:''})
  assert.deepEqual(started.status,{code:'read',time:'read',step:'read',state:'read',request:'absent'})
  assert.equal(started.fields[3].text,'запрос · нет данных')
  assert.equal(P(rec('machine_started',{}),0).record.time,null)
  // A damaged identifier is named as damaged, never as absent and never echoed.
  const damaged=P(rec('request_sent',{at:5,step:1,state:'Mid',request:'bad id'}),0)
  assert.equal(damaged.status.request,'damaged')
  assert.equal(damaged.record.request,'')
  assert.match(damaged.fields[3].text,/запрос · неверный формат/)
  assert.doesNotMatch(damaged.fields[3].text,/не названо|bad id/)
  assert.match(damaged.text,/запрос · неверный формат/)
  assert.equal(P(rec('e',{request:''}),0).status.request,'absent')
  assert.equal(P(rec('e',{}),0).status.request,'absent')
})

test('partial is the clean mode: no raw payload, no other field of the record, no access to the rest of the model',()=>{
  const seen=[]
  const trap=name=>({get(){seen.push(name);throw new Error('read '+name)}})
  // Every field outside the projection refuses to be read; the clean mode must not touch any of them.
  const record={get at(){seen.push('at');return 5},get step(){seen.push('step');return 1},get state(){seen.push('state');return 'Mid'},
    get request(){seen.push('request');return 'q'},params:trap('params'),payload:trap('payload'),body:trap('body'),secret:trap('secret'),
    contract:trap('contract'),artifact:trap('artifact'),result:trap('result'),guard:trap('guard')}
  const event={code:'request_ordered',record,payload:trap('payload'),raw:trap('raw'),meta:trap('meta')}
  const r=P(event,0)
  assert.deepEqual([...new Set(seen)].sort(),['at','request','state','step'])
  assert.equal(r.valid,true)
  assert.equal(r.record.request,'q')
  assert.equal(r.record.state,'Mid')
  assert.doesNotMatch(JSON.stringify(r),/RAW|secret|params|payload/)
  // Only the four projected keys are named anywhere in the result.
  const whole=JSON.stringify(r)
  for(const k of ['body','contract','artifact','result','guard'])assert.equal(whole.includes('"'+k+'"'),false,k)
  // Unfit values are damaged or absent, never an echo: separators, markup, control characters, overlong words, wrong kinds.
  const unfit=[
    [{at:'5',step:'1',state:'Mid',request:'q'},['time','step']],
    [{at:1.5,step:1.5,state:'Mid',request:'q'},['time','step']],
    [{at:NaN,step:NaN,state:'Mid',request:'q'},['time','step']],
    [{at:9e15,step:Number.MAX_SAFE_INTEGER+1,state:'Mid',request:'q'},['time','step']],
    [{at:5,step:1,state:'Mid',request:'a/b'},['request']],
    [{at:5,step:1,state:'Mid',request:'bad id'},['request']],
    [{at:5,step:1,state:'Mid',request:'x'.repeat(65)},['request']],
    [{at:5,step:1,state:'Mid',request:'q\n'},['request']],
    [{at:5,step:1,state:'<b>RAW</b>',request:'q'},['state']],
    [{at:5,step:1,state:'RAW\u0000',request:'q'},['state']],
    [{at:5,step:1,state:{secret:'RAW'},request:{id:'q'}},['state','request']],
    [{at:null,step:null,state:null,request:null},[]],
    [{at:true,step:true,state:true,request:true},['time','step','state','request']],
    [{params:{secret:'RAW'},at:5,step:1,state:'Mid',request:'q'},[]]]
  for(const [record,damaged] of unfit){
    const r=P({code:'request_sent',record,params:{secret:'RAW'},secret:'RAW'},2)
    assert.equal(r.valid,true)
    assert.deepEqual(Object.keys(r.record).sort(),['code','label','n','request','state','step','time'])
    assert.deepEqual(Object.keys(r.status).sort(),['code','request','state','step','time'])
    assert.equal(r.record.n,3)
    assert.equal(r.record.code,'request_sent')
    assert.doesNotMatch(JSON.stringify(r),/RAW|secret|<b>|a\/b|bad id/)
    for(const [k,v] of [['time',record.at],['step',record.step],['state',record.state],['request',record.request]]){
      const absent=v===null||v===undefined||v===''
      assert.equal(r.status[k],damaged.includes(k)?'damaged':absent?'absent':'read',JSON.stringify(record)+' '+k)
      if(damaged.includes(k)||absent)assert.equal([null,''].includes(r.record[k]),true,k+' '+JSON.stringify(r.record[k]))
    }
    const source={'время':'at','шаг':'step','состояние':'state','запрос':'request'}
    for(const f of r.fields){
      const key=source[f.label],v=record[key],absent=v===null||v===undefined||v===''
      const expect=damaged.includes(f.label)?f.label+' · неверный формат':absent?f.label+' · нет данных':null
      if(expect)assert.equal(f.text,expect,JSON.stringify(record)+' '+f.label)
    }
  }
  const empty=P({code:'request_sent',record:null},0)
  assert.deepEqual([empty.record.time,empty.record.step,empty.record.state,empty.record.request],[null,null,'',''])
  assert.deepEqual(empty.fields.map(f=>f.text),['время · нет данных','шаг · нет данных','состояние · нет данных','запрос · нет данных'])
  assert.equal(P({code:'request_sent'},0).record.step,null)
  assert.equal(P({code:'request_sent',record:'RAW'},0).valid,true)
  assert.doesNotMatch(JSON.stringify(P({code:'request_sent',record:'RAW'},0)),/RAW/)
  assert.equal(P({code:'request_sent',record:'RAW'},0).status.state,'absent')
  // A code is shown only as the projection's word; anything else is a damaged code and never echoed.
  for(const code of ['Request Sent','request sent','<script>','x'.repeat(41),'request_sent\nRAW',5,{},['request_sent']]){
    const r=P({code,record:{step:1}},0)
    assert.equal(r.record.code,'')
    assert.equal(r.record.label,'')
    assert.equal(r.status.code,'damaged')
    assert.doesNotMatch(JSON.stringify(r),/RAW|script|Request/)
    assert.match(r.text,/код не назван/)
  }
  for(const code of [null,undefined,''])assert.equal(P({code,record:{step:1}},0).status.code,'absent')
  const odd=P({code:'some_new_code',record:{}},0)
  assert.equal(odd.record.label,'some_new_code')
  assert.match(odd.text,/№1 · some_new_code/)
  // The label is read by an own key of the table: an inherited name never becomes a label.
  assert.equal(P({code:'valueOf',record:{}},0).status.code,'damaged')
  for(const code of ['constructor','tostring','__proto__','hasownproperty','valueof']){
    const r=P({code,record:{}},0)
    assert.equal(typeof r.record.label,'string')
    assert.equal(r.record.label,code)
  }
  // Time is shown as recorded, negative and far values included, without a clock of the screen.
  assert.equal(P(rec('e',{at:-1}),0).record.time,-1)
  assert.match(P(rec('e',{at:-1}),0).fields[0].text,/1969-12-31T23:59:59\.999Z/)
  // The input is never changed.
  const source={code:'request_sent',record:{at:5,step:1,state:'Mid',request:'q',params:{secret:'RAW'}}}
  const copy=JSON.stringify(source)
  P(source,0)
  assert.equal(JSON.stringify(source),copy)
})

test('partial refuses what it cannot show: the reason is named and nothing is claimed',()=>{
  const bad=[null,undefined,'x',5,true,()=>{},[]]
  for(const event of bad){
    const r=P(event,0)
    assert.equal(r.kind,'partial')
    assert.equal(r.valid,false)
    assert.equal(r.reason,'no_event')
    assert.equal(r.record,null)
    assert.deepEqual([r.fields,r.caveat,r.status.time,r.status.request],[[],'','absent','absent'])
    assert.match(r.text,/Запись №1 не получена/)
    assert.doesNotMatch(JSON.stringify(r),/undefined|\[object/)
  }
  for(const index of [-1,1.5,0.5,'0','',null,undefined,NaN,Infinity,Number.MAX_SAFE_INTEGER+1,{},[],true]){
    const r=P(rec('request_sent',{at:5,step:1,state:'Mid',request:'q'}),index)
    assert.equal(r.valid,false)
    assert.equal(r.reason,'no_index')
    assert.equal(r.record,null)
    assert.deepEqual([r.fields,r.caveat],[[],''])
    assert.match(r.text,/Номер записи не назван/)
    assert.doesNotMatch(JSON.stringify(r),/Mid|request_sent|"q"/)
  }
  const zero=P(rec('request_sent',{step:1}),0)
  assert.equal(zero.record.n,1)
  assert.equal(P(rec('request_sent',{step:1}),Number.MAX_SAFE_INTEGER).valid,false)
})

test('paintPartial is a compact screen: four lines and one caveat, no number, no code, no lists, text only',()=>{
  const r=P(rec('request_sent',{at:1700000000000,step:7,state:'Mid',request:'q-1'}),4)
  const page=paintP(r)
  // The page already shows the number and the code: neither is repeated here, and there are no lists, regions or caps.
  assert.deepEqual(walk(page).map(x=>x.tagName),['DIV','P','P','P','P','P'])
  assert.deepEqual(lines(page),[['fact','время: 2023-11-14T22:13:20.000Z (1700000000000 мс)'],['fact','шаг: 7'],['fact','состояние: «Mid»'],['fact','запрос: q-1']])
  assert.deepEqual(caveat(page),[r.caveat])
  const shown=text(page)
  assert.doesNotMatch(shown,/№5|№|request_sent|Отправка/)
  assert.doesNotMatch(shown,/[А-ЯЁ]{4,}/)
  assert.equal(walk(page).some(x=>['UL','H3','SMALL'].includes(x.tagName)||x.tabIndex!==undefined&&x.tabIndex===0||x.getAttribute?.('role')),false)
  assert.equal(walk(page).filter(x=>x.className.split(' ').includes('dg-item')).length,0)
  // Damaged and absent fields are painted as such, never as their values.
  const sparse=paintP(P({code:'<b>RAW</b>',record:{step:'x',state:'<b>RAW</b>',request:'bad id'}},0))
  assert.deepEqual(lines(sparse),[['unknown','время · нет данных'],['unknown','шаг · неверный формат'],['unknown','состояние · неверный формат'],['unknown','запрос · неверный формат']])
  assert.equal(caveat(sparse).length,1)
  assert.doesNotMatch(text(sparse),/RAW|<b>|bad id|undefined/)
  // A refused record says why and claims nothing: no fields, no caveat.
  for(const [event,index,why] of [[null,3,/Запись №4 не получена/],[rec('e',{}),-1,/Номер записи не назван/]]){
    const page=paintP(P(event,index))
    assert.deepEqual(walk(page).map(x=>[x.tagName,x.className]),[['DIV',''],['P','dg-foot']])
    assert.match(text(page),why)
    assert.deepEqual([lines(page),caveat(page)],[[],[]])
  }
  // A result that is not the clean mode, or not a valid record, is not painted as a record.
  for(const bad of [null,undefined,5,'x',{},[],{kind:'diagnosis',summary:[]},{kind:'partial',valid:'yes',text:'x',fields:[{text:'RAW'}]},
    {valid:true,text:'x',fields:[{text:'RAW'}]},{kind:'partial',text:'x',fields:[{text:'RAW'}]},{kind:'partial',valid:true,reason:'no_event',fields:null},
    {kind:'partial',valid:true,fields:[{status:'read',text:{secret:'RAW'}}]}]){
    const page=paintP(bad)
    assert.deepEqual(walk(page).map(x=>[x.tagName,x.className]),[['DIV',''],['P','dg-foot']])
    assert.equal(lines(page).length,0)
    assert.doesNotMatch(text(page),/undefined|\[object/)
  }
  // Values of a wrong kind in a result never reach the page as text.
  const hostile=paintP({kind:'partial',valid:true,text:'x',fields:[{status:'fact',label:{},text:{secret:'RAW'}},{status:'read',label:'a',text:'RAW'},null,5],caveat:{a:'RAW'}})
  assert.deepEqual(lines(hostile),[['unknown',''],['fact','RAW']])
  assert.deepEqual(caveat(hostile),[''])
  // Hostile roots are left alone, and painting does not change the result.
  paintPartial(null,r)
  paintPartial({},r)
  paintPartial({replaceChildren:5},r)
  const copy=JSON.stringify(r)
  paintP(r)
  assert.equal(JSON.stringify(r),copy)
})

test('the clean mode leaves the full diagnosis as it was',()=>{
  assert.equal(typeof partial,'function')
  assert.equal(typeof paintPartial,'function')
  assert.deepEqual(Object.keys(context.out).sort(),['diagnose','paintDiagnosis','paintPartial','partial'])
  const m=model(report([check('Mid#1','chosen'),check('Mid#2','guard_false')]),saved,{taken:['Mid#1']})
  const d=D(m)
  assert.deepEqual(Object.keys(d).sort(),['gaps','kind','position','report','request','summary','taken'])
  assert.equal(d.kind,'diagnosis')
  const page=paint(d)
  assert.match(text(page),/ПОЧЕМУ ЭТА СТРОКА/)
  assert.doesNotMatch(text(page),/История проверена не полностью/)
  // The same event in the clean mode says less on purpose: no restored item, no report, no journal, no taken rows.
  const r=P(m.history.events[1],1)
  assert.equal(r.kind,'partial')
  assert.equal(r.record.step,2)
  assert.equal(r.record.state,'Mid')
  assert.deepEqual(kinds(paintP(r)),[])
  assert.deepEqual(paintLines(r).map(x=>x[0]),['unknown','fact','fact','unknown'])
})

test('full and partial labels ignore inherited names',()=>{
  for(const code of ['constructor','__proto__']){
    const row=ev(code,2,'Mid')
    const shown=text(paint(D(model(null,[row]))))
    assert.ok(shown.includes(code))
    assert.doesNotMatch(shown,/native code|object Object/)
    assert.equal(P(row,0).record.label,code)
  }
})

test('repeated checks cannot be collapsed to the first rejection',()=>{
  const checks=[check('Mid#2','guard_false'),check('Mid#1','chosen'),check('Mid#2','chosen')]
  const r=D(model(report(checks),saved)).report
  assert.match(r.choice,/повторно/)
  assert.doesNotMatch(r.choice,/ложны/)
  assert.deepEqual(r.checks.map(x=>x.outcome),['guard_false','chosen','chosen'])
  assert.deepEqual(r.alternatives,[])
})

test('ambiguous neighbours and accept rows cannot explain a choice',()=>{
  const m=model(report([check('Mid#1','chosen'),check('Mid#2','guard_false')]),saved)
  const state=m.states.find(s=>s.node.name==='Mid')
  state.rows.push({...state.rows[1],to:'Other'})
  const r=D(m).report
  assert.deepEqual(r.alternatives,[])
  assert.match(r.choice,/неоднознач/)
  const a=model(report([check('accept:Mid#1','chosen')]),saved)
  a.states.find(s=>s.node.name==='Mid').accept=[{n:1,to:'Done'}]
  assert.deepEqual(D(a).report.alternatives,[])
})

test('infer ordered conditions from a terminal snapshot only in its own decision table',()=>{
  const m=model(null,[saved[0],ev('snapshot_ordered',2,'Done')],{state:'Done',taken:['Mid#2']})
  const table=m.states[1]
  table.node.kind='fork'
  table.rows=[{n:9,guard:'>=',to:'Ask'},{n:2,guard:'else',to:'Done'}]
  const at=()=>D(m,1).taken.reasoning
  assert.equal(at()[0].label,'Mid#9')
  assert.match(at()[0].text,/>=/)
  assert.match(at()[0].text,/ложно/)
  assert.match(at()[1].text,/иначе/)
  assert.match(text(paint(D(m,1))),/По порядку правил/)
  assert.equal(D(m,0).taken.reasoning,undefined)
  m.versions=[{start:0,tree:{states:m.states}},{start:1},{start:1,tree:tree()}]
  assert.deepEqual(at(),[])
  delete m.versions
  table.node.kind='appeal'
  assert.deepEqual(at(),[])
  table.node.kind='operation'
  table.rows[1].guard='and'
  assert.match(at()[1].text,/И.*истинно/)
  m.history.taken.push('Mid#2')
  assert.deepEqual(at(),[])
  m.history.taken.pop()
  table.rows.push(table.rows[1])
  assert.deepEqual(at(),[])
})

test('an accepted event with no guard does not imply a true guard',()=>{
  const m=model(report([check('Mid#2','chosen')]),saved)
  m.states[1].node.kind='appeal'
  assert.equal(D(m).report.checks[0].guard,'none')
  assert.doesNotMatch(text(paint(D(m))),/условие истинно/)
})

test('missing or malformed matching snapshot keys cannot confirm a step',()=>{
  for(const [key,value] of [['step',undefined],['state',undefined],['step',0],['step',1.5],['state','  ']]){
    const events=structuredClone(saved)
    events[1].record[key]=value
    assert.equal(D(model(null,events,{[key]:value}),1).taken.status,'unconfirmed')
  }
})
