import {paintGuide} from './guide.js'
// Unit tests for the static guide. Pure Node, no browser: node --test tools/viewer/src/guide.test.mjs
import assert from 'node:assert/strict'
import test from 'node:test'

// A tiny DOM: text only, no markup is ever parsed.
function makeDocument(){
  const mk=tag=>({tag,children:[],className:'',textContent:'',dataset:{},append(...n){this.children.push(...n)},
    replaceChildren(){this.children=[]}})
  globalThis.document={createElement:mk}
  return mk('section')
}
const walk=n=>[n,...n.children.flatMap(walk)]
const texts=(root,cls)=>walk(root).filter(e=>e.className===cls).map(e=>e.textContent)
const row=r=>walk(r).map(e=>e.textContent).filter(Boolean).join(' | ')
const tree={meta:{machine:'Retry',initial:'Ask'},common:[{n:1,to:'Ask',event:'reset',guard:'',restart:false,state:''},{n:2,to:'',event:'stop',guard:'!',restart:false,state:''}],
  states:[{node:{name:'Ask',kind:'request',party:'agent'},rows:[
    {n:1,to:'Review',event:'ok',guard:'==',restart:false,state:''},
    {n:2,to:'@same',event:'again',guard:'else',restart:true,state:''},
    {n:3,to:'',event:'fail',guard:'literal',restart:false,state:''},
    {n:4,to:'Nowhere',event:'x',guard:'other',restart:false,state:''}],
    accept:[{n:5,to:'Ask',event:'resume',guard:'&&',restart:false,state:''}]},
   {node:{name:'Review'},rows:[],accept:[]}],
  ends:[{n:1,to:'@same',event:'end',guard:'',restart:false,state:'Ask'},{n:2,to:'Ask',event:'end',guard:'',restart:false,state:'Review'}]}

test('no state and an unknown state claim nothing',()=>{
  const root=makeDocument()
  for(const name of [undefined,null,'','  ',42]){paintGuide(root,tree,name);assert.deepEqual(texts(root,'gd-missing'),['Выберите состояние на схеме.'])}
  paintGuide(root,tree,'Ghost')
  assert.deepEqual(texts(root,'gd-missing'),['Состояние «Ghost» отсутствует в схеме этой версии.'])
  paintGuide(root,null,'Ask');assert.equal(walk(root).length,2)
  paintGuide(root,{},'Ask');assert.equal(walk(root).length,2)
})
test('own rows name event, outer operator, target and restart',()=>{
  const root=makeDocument();paintGuide(root,tree,'Ask')
  assert.deepEqual(texts(root,'gd-head'),['Ask'])
  assert.deepEqual(texts(root,'gd-kind'),['request · agent'])
  const rows=root.children.find(c=>c.className==='gd-section').children.filter(c=>c.className==='gd-row')
  assert.equal(rows.length,4)
  assert.match(row(rows[0]),/№1 \| ok \| условие · внешний оператор == .* → «Review»/)
  assert.match(row(rows[1]),/№2 \| again \| иначе · строка без условия \| restart .* → «Ask»/)
  assert.match(row(rows[2]),/№3 \| fail \| условие · литерал, значение скрыто \| → без цели/)
  assert.match(row(rows[3]),/№4 \| x \| условие · оператор вне проекции \| → «Nowhere» · нет в схеме/)
  assert.equal(walk(root).filter(e=>e.className==='gd-lead').length,1)
})
test('accept, common and end rows follow; the other end rule is left out',()=>{
  const root=makeDocument();paintGuide(root,tree,'Ask')
  const titles=texts(root,'gd-section-title')
  assert.deepEqual(titles,['Свои строки','При приёме','Общие строки','Правила завершения'])
  const section=t=>root.children.find(c=>c.className==='gd-section'&&c.children[0].textContent===t)
  assert.match(row(section('При приёме').children.find(c=>c.className==='gd-row')),/№5 \| resume .* → «Ask»/)
  const common=section('Общие строки').children.filter(c=>c.className==='gd-row')
  assert.equal(common.length,2)
  assert.match(row(common[1]),/№2 \| stop \| условие · внешний оператор ! \| → без цели/)
  const ends=section('Правила завершения').children.filter(c=>c.className==='gd-row')
  assert.equal(ends.length,1)
  assert.match(row(ends[0]),/№1 \| end .* → «Ask»/)
})
test('a target is clickable only when it is a state of the schema',()=>{
  const root=makeDocument();const clicked=[];paintGuide(root,tree,'Ask',n=>clicked.push(n))
  const links=walk(root).filter(e=>e.tag==='button')
  assert.deepEqual(links.map(b=>b.dataset.state),['Review','Ask','Ask','Ask','Ask'])
  links[0].onclick();links.at(-1).onclick()
  assert.deepEqual(clicked,['Review','Ask'])
  assert.equal(walk(root).filter(e=>e.tag==='button'&&e.className!=='gd-link').length,0)
  const bare=makeDocument();paintGuide(bare,tree,'Ask');assert.equal(walk(bare).some(e=>e.tag==='button'),false)
  // Without a callback every target is plain text, in the order of the sections.
  assert.deepEqual(texts(bare,'gd-target'),['→ «Review»','→ «Ask»','→ без цели','→ «Nowhere» · нет в схеме этой версии','→ «Ask»','→ «Ask»','→ без цели','→ «Ask»'])
})
test('a state without rows says so and never invents values',()=>{
  const root=makeDocument();paintGuide(root,tree,'Review')
  assert.deepEqual(texts(root,'gd-head'),['Review'])
  assert.deepEqual(texts(root,'gd-empty'),[])
  assert.equal(texts(root,'gd-row').length,3)
  const all=walk(root).map(e=>e.textContent).join('|')
  for(const invented of ['undefined','null','NaN','ok','«Nowhere»'])assert.ok(!all.includes(invented),invented)
})
test('the guide replaces what it painted before',()=>{
  const root=makeDocument();paintGuide(root,tree,'Ask');paintGuide(root,tree,'Review')
  assert.equal(texts(root,'gd-head').length,1)
})
