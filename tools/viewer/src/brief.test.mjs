// Unit tests for the run brief. Pure Node, no browser: node --test tools/viewer/src/brief.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'
import {describeRun} from './brief.js'

const machine={meta:{alula_version:'0.1',revision:'r',machine:'Retry',initial:'Ask'},
  states:[{node:{name:'Ask',kind:'request',party:'agent'},rows:[],accept:[]},{node:{name:'Done'},rows:[],accept:[]}],ends:[],common:[]}
const event=(state,step,code)=>({record:{state,step,request:'r'+step},code})
const history=(events,extra={})=>({artifact:'a',step:events.at(-1)?.record.step??0,state:events.at(-1)?.record.state??'',
  events,taken:[],journal:[],...extra})
const run=(h,explanation=null,extra={})=>describeRun({...machine,history:h,explanation,...extra})
const checks=[{row:'Ask#1',outcome:'chosen'},{row:'Ask#2',outcome:'skipped'}]
const report=(status,extra={})=>({step:1,side:'old',before:'Ask',after:'Review',matched_rows:['Ask#1'],checks,
  verification:{status,scope:'after_state',proves_row:false},...extra})
const secrets=['/home/','sha256','local-v1','journal.md','registry.md','alula.md','artifact','undefined','NaN','null']
const plain=b=>{for(const s of secrets)assert.ok(!b.description.includes(s)&&!b.title.includes(s),'leak '+s)}

test('no model claims nothing',()=>{
  for(const m of [null,undefined,'x']){const b=describeRun(m)
    assert.equal(b.title,'Нет подтверждённых данных')
    assert.match(b.description,/ничего не известно/)}
})
test('history absent leaves step and state unknown',()=>{
  const b=run(null)
  assert.equal(b.title,'Retry · история не загружена')
  assert.match(b.description,/начальное состояние «Ask»/)
  assert.match(b.description,/текущий шаг и состояние не известны/)
  assert.match(b.description,/Отчёт разбора шага на экране отсутствует/)
  plain(b)
})
test('finished run reports the last event and no knowledge after it',()=>{
  const b=run(history([event('Ask',0,'event_accepted'),event('Review',1,'event_accepted'),event('Done',2,'machine_finished')]))
  assert.equal(b.title,'Retry · шаг 2 · Done')
  assert.match(b.description,/3 события\. Последнее записанное событие — финиш на шаге 2 в состоянии «Done»/)
  assert.match(b.description,/О событиях после него экран не знает/)
  assert.doesNotMatch(b.description,/завершён|успешн/)
  plain(b)
})
test('no finish event does not say the run is running',()=>{
  const b=run(history([event('Ask',0,'event_accepted'),event('Review',1,'engine_resumed')]))
  assert.equal(b.title,'Retry · шаг 1 · Review')
  assert.match(b.description,/Событие финиша .* отсутствует\. Это не означает, что запуск идёт сейчас/)
  assert.match(b.description,/Последнее записанное событие — возобновление/)
})
test('events after a finish keep the last one current',()=>{
  const b=run(history([event('Done',2,'machine_finished'),event('Ask',3,'engine_resumed')]))
  assert.equal(b.title,'Retry · шаг 3 · Ask')
  assert.match(b.description,/Событие финиша записано \(1\), но после него есть другие события/)
})
test('taken rows are shown only for a confirming snapshot event',()=>{
  const h=history([event('Review',1,'event_accepted'),event('Review',1,'snapshot_ordered')],{taken:['Ask#1','bad row','a/b']})
  const b=run(h)
  assert.match(b.description,/отмеченные как пройденные \(1\): Ask#1\./)
  const h2=history([event('Review',1,'snapshot_ordered'),event('Review',2,'event_accepted')],{taken:['Ask#1']})
  assert.match(run(h2).description,/Какие строки отмечены как пройденные, не подтверждено/)
  assert.doesNotMatch(run(h2).description,/Ask#1/)
  const empty=run(history([event('Review',1,'snapshot_ordered')]))
  assert.match(empty.description,/не отмечает пройденной ни одну строку/)
})
test('journal is counted and never called an effect',()=>{
  const h=history([event('Review',1,'event_accepted')],{journal:[{id:'1',kind:'intend'},{id:'2',kind:'admit'},{id:'3',kind:'done',outcome:'applied'},
    {id:'4',kind:'done',outcome:'applied'},{id:'5',kind:'x'},{id:'6',kind:'done',outcome:'weird value'}]})
  const b=run(h)
  assert.match(b.description,/за весь запуск: 6 записей \(намерение — 1, допуск — 1, отметка выполнения — 3; с исходом applied — 2\)/)
  assert.match(b.description,/не доказывает сам эффект/)
  assert.doesNotMatch(b.description,/weird/)
  assert.match(run(history([event('Review',1,'event_accepted')])).description,/Журнал эффектов пуст/)
  assert.match(run(history([event('Review',1,'event_accepted')],{journal:[{id:'1',kind:'timer'}]})).description,/1 запись \(фиксация таймера — 1\)/)
})
test('report verdicts are quoted with their limits',()=>{
  const h=history([event('Review',1,'event_accepted')])
  const b=run(h,report('match',{tree_pinned:true}))
  assert.match(b.description,/Отчёт разбора описывает шаг 1, сторона «old», переход «Ask» → «Review»\. Сверка состояния с записью: Совпадает\./)
  assert.match(b.description,/Отчёт называет строку Ask#1; в порядке проверки отмечена выбранной 1 строка\./)
  assert.match(b.description,/Выбор строки этим не доказан.*не привязан к событию истории/)
  assert.match(b.description,/Отпечаток дерева совпал/)
  plain(b)
  for(const [status,name] of [['mismatch','Расхождение'],['partial','Сверено частично'],['not_recorded','Не сверено']]){
    const r=run(h,report(status))
    assert.match(r.description,new RegExp('Сверка состояния с записью: '+name+'\\.'))
    assert.match(r.description,/Отпечаток дерева в отчёте отсутствует/)
    assert.equal(r.title,b.title,'report never changes the run title')}
  const unknown=run(h,report('<img>'))
  assert.match(unknown.description,/Статус сверки не распознан экраном/)
  assert.doesNotMatch(unknown.description,/<img>/)
  assert.match(run(h,{step:'1'}).description,/Отчёт разбора шага на экране отсутствует/)
})
test('broken and hostile fields stay plain',()=>{
  const b=describeRun({meta:{machine:' <b>X</b> '+'y'.repeat(200),alula_version:{},initial:null},states:null,history:{},explanation:{}})
  assert.equal(b.title,'<b>X</b> '+'y'.repeat(71)+' · история не загружена')
  const r=describeRun({...machine,history:{events:[{record:null,code:'<script>'},{record:{state:42,step:'a'},code:'event_accepted'}],journal:'x',taken:{}}})
  assert.match(r.description,/2 события\. Последнее записанное событие — приём события\./)
  assert.doesNotMatch(r.description,/script|undefined/)
  const empty=describeRun({...machine,history:{events:[],state:'Done',step:0}})
  assert.match(empty.description,/событий в ней нет\. Снимок относит экземпляр к состоянию «Done»\./)
  assert.equal(empty.title,'Retry · шаг 0 · Done')
})
test('output shape and purity',()=>{
  const m={...machine,history:history([event('Done',1,'machine_finished')]),explanation:report('partial')}
  const before=JSON.stringify(m)
  const b=describeRun(m)
  assert.deepEqual(Object.keys(b),['title','description'])
  assert.equal(JSON.stringify(m),before)
  assert.deepEqual(describeRun(JSON.parse(before)),b)
})
