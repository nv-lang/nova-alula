// The browser side of the free simulation, under a small hand-made DOM.
import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {compareBranches,differing} from './branch-compare.js'
import {readAnswers,createWalk,mountAnswers} from './simulation.js'
import {buildLattice} from '../simulate-answers.mjs'

const step=(from,to,rows=[],orders=[])=>({from,to,transition:'go',rows,orders})
const node=(parent,answer,extra={})=>({step:step('Ask','Ask'),parent,answer,next:null,same:null,end:null,cut:null,...extra})
const lattice=()=>{
  const s=(from,to,rows=[],orders=[])=>({from,to,transition:'go',rows,orders})
  return {format:'alula-answers-v1',answers:['Да','Нет','Таймер'],nodes:[
    {...node(-1,-1),step:s('Ask','Ask'),next:{0:1,1:2,2:3}},
    {...node(0,0),step:s('Ask','Review',['Ask#1']),next:{0:4}},
    {...node(0,1),step:s('Ask','Ask',['Ask#2']),same:0},
    {...node(0,2),step:s('Ask','Ask',['Ask#3']),cut:'runs',next:{1:5}},
    {...node(1,0),step:s('Review','Done',['Review#1'],['finish']),end:'finish'},
    {...node(3,1),step:s('Ask','Ask',['Ask#2']),same:0}
  ]}
}
const walk=()=>createWalk(lattice())

test('the walk follows the lattice, keeps visits and refuses what is not there',()=>{
  const w=walk()
  assert.deepEqual([w.node,w.depth,w.path().length,w.answers()],[0,0,1,[0,1,2]])
  assert.equal(w.choose(9),false)
  assert.equal(w.choose('0'),false)
  assert.equal(w.choose(1),true)
  assert.equal(w.choose(1),true)
  assert.equal(w.choose(0),true)
  assert.equal(w.choose(0),true)
  assert.deepEqual(w.path().map(s=>s.rows),[[],['Ask#2'],['Ask#2'],['Ask#1'],['Review#1']])
  assert.deepEqual(w.answers(),[])
  assert.equal(w.back(),true)
  assert.equal(w.state().end,null)
  const pin=w.pin()
  w.reset()
  assert.equal(w.go(pin),true)
  assert.equal(w.path().length,pin.length)
  assert.equal(w.go([0,4]),false,'a step that is not the next one of its predecessor')
  assert.equal(w.go([0,1,5]),false)
  assert.equal(w.path().length,pin.length,'a refused path changes nothing')
  assert.equal(w.go([0,1,4]),true)
  assert.equal(w.back(),true)
  assert.equal(w.back(),true)
  assert.equal(w.back(),false,'the start has nothing behind it')
})

test('a twin follows the steps of its source and a cut is named',()=>{
  const w=walk()
  w.choose(2)
  assert.deepEqual(w.answers(),[1],'only the computed answer is offered')
  assert.equal(w.state().cut,'runs')
  w.back()
  w.choose(1)
  assert.deepEqual(w.answers(),[0,1,2])
})

test('damaged or foreign data is refused with a reason',()=>{
  const good=lattice()
  assert.deepEqual(readAnswers(good).answers,['Да','Нет','Таймер'])
  assert.deepEqual(readAnswers(good).nodes[2].next,null)
  assert.deepEqual(Object.keys(readAnswers(good).nodes[0].next),['0','1','2'])
  const broken=(change,pattern)=>{
    const data=lattice()
    change(data)
    assert.throws(()=>readAnswers(data),pattern)
    assert.throws(()=>createWalk(data),pattern)
  }
  for(const bad of [null,undefined,[],{}, {format:'other',answers:[],nodes:[]}])
    assert.throws(()=>readAnswers(bad),/не распознаны: ожидается формат alula-answers-v1/)
  broken(d=>d.answers=[],/число ответов от 1 до 64/)
  broken(d=>d.answers.push(''),/название ответа 4/)
  broken(d=>d.answers[1]=42,/название ответа 2/)
  broken(d=>d.nodes=[],/число узлов от 1 до 4096/)
  broken(d=>d.nodes[0].parent=0,/узел 1 без предшествующего родителя/)
  broken(d=>d.nodes[2].parent=3,/узел 1 ведёт не к своему шагу/)
  // The parent's link is checked before the child's own answer.
  broken(d=>d.nodes[1].answer=-1,/узел 1 ведёт не к своему шагу/)
  broken(d=>d.nodes[1].answer=3,/узел 1 ведёт не к своему шагу/)
  broken(d=>d.nodes[4].end='ok',/узел 5 с неизвестным завершением/)
  broken(d=>d.nodes[3].cut='soon',/узел 4 с неизвестной границей/)
  broken(d=>d.nodes[2].same=2,/узел 3 ссылается вперёд/)
  broken(d=>d.nodes[2].same=undefined,/узел 3 ссылается вперёд/)
  broken(d=>{d.nodes[1].same=0;d.nodes[2].same=1},/узел 3 ссылается не на вычисленный узел/,'a twin is not a source')
  // A partially computed source is a valid target: its cut is shown in place of the missing answers.
  assert.equal(readAnswers({...lattice(),nodes:lattice().nodes.map((n,i)=>i===5?{...n,same:3}:n)}).nodes[5].same,3)
  broken(d=>d.nodes[0].next[2]=2,/узел 1 ведёт не к своему шагу/)
  broken(d=>d.nodes[0].next[3]=3,/узел 1 ведёт не к своему шагу/)
  broken(d=>d.nodes[0].next[0]=1.5,/узел 1 ведёт не к своему шагу/)
  broken(d=>{d.nodes[0].next={};d.nodes[0].cut=null},/узел 1 без ответов и без границы/)
  broken(d=>d.nodes[1].step={from:'Ask'},/шаг узла 2 неполный/)
  // Unknown fields are not copied into the page model.
  const extra=lattice()
  extra.nodes[1].step.secret='HIDDEN'
  extra.nodes[1].snapshot={input:'HIDDEN'}
  assert.equal(JSON.stringify(readAnswers(extra)).includes('HIDDEN'),false)
})

// Only what the view uses: text nodes, attributes, focus and listeners. No markup is ever parsed.
function fake(){
  let active
  class El{
    constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.attrs={};this.listeners={}}
    set textContent(value){this.text=String(value);this.children=[]}
    get textContent(){return (this.text??'')+this.children.map(c=>c.textContent).join('')}
    set innerHTML(value){throw Error('innerHTML must not be used')}
    get className(){return this.attrs.class??''}
    set className(value){this.attrs.class=value}
    get classList(){const self=this;return {add:(...names)=>{self.attrs.class=(self.className+' '+names.join(' ')).trim()}}}
    append(...els){for(const el of els){el.parentNode=this;this.children.push(el)}}
    replaceChildren(...els){this.children=[];this.text='';this.append(...els)}
    setAttribute(name,value){this.attrs[name]=String(value)}
    getAttribute(name){return this.attrs[name]??null}
    addEventListener(type,listen){(this.listeners[type]??=[]).push(listen)}
    dispatch(type,event={}){let prevented=false;(this.listeners[type]||[]).forEach(fn=>fn({...event,preventDefault(){prevented=true}}));return prevented}
    focus(){active=this}
    get childElementCount(){return this.children.length}
    all(selector){const parts=selector.trim().split(/\s+/),out=[]
      const fits=(el,part)=>{const [kind,name]=part.split('.'),cls=(name||'').split('.').filter(Boolean)
        return (!kind||el.tagName===kind)&&cls.every(c=>el.className.split(' ').includes(c))}
      const under=(el,rest)=>{if(!rest.length)return true;for(let p=el.parentNode;p;p=p.parentNode)if(fits(p,rest[0])&&under(p,rest.slice(1)))return true;return false}
      const visit=el=>{if(fits(el,parts.at(-1))&&under(el,parts.slice(0,-1)))out.push(el);el.children.forEach(visit)}
      this.children.forEach(visit);return out}
    one(selector){return this.all(selector)[0]}
    click(){assert.notEqual(this.disabled,true,'a disabled control is not clicked');this.onclick?.()}
  }
  const document={body:new El('body'),get activeElement(){return active}}
  const add=(box,tag,value,cls='')=>{const el=new El(tag);el.textContent=value;el.className=cls;box.append(el);return el}
  return {El,document,add}
}
const tree={kind:'machine',machine:'Toy',initial:'Ask'}
const spec={input:{n:1},answers:[
  {title:'Ответить да',event:{kind:'answered',name:'answer',input:'yes'}},
  {title:'Ответить нет',event:{kind:'answered',name:'answer',input:'no'}},
  {title:'Таймер',event:{kind:'expired',name:'tick'}}]}
// The toy inspect is not Alula: yes leads Ask → Review → Done, ticks end the run by the third one.
const inspect=(snapshot,event)=>{
  const key=event.input??event.name
  const data={...(snapshot.data??{})}
  if(event.kind==='expired')data.ticks=(data.ticks??0)+1
  if(event.kind==='input')return {machine:'Toy',before:snapshot,after:{...snapshot,state:'Ask',started:true,data},transition:'stay',matched_rows:[],planned_orders:[]}
  const state=snapshot.state==='Ask'&&key==='yes'?'Review':snapshot.state==='Review'&&key==='yes'?'Done':
    data.ticks===3?'Done':snapshot.state
  return {machine:'Toy',before:snapshot,after:{...snapshot,state,data},transition:'go',matched_rows:rows[key]??[],
    planned_orders:state==='Done'?[{kind:'finish',failure:null,text:'PRIVATE_RESULT'}]:key==='tick'?[{kind:'save',args:['SECRET_ARG']}]:[]}
}
const rows={yes:['Ask#1'],no:['Ask#2'],tick:['Ask#3']}
function mounted(data=buildLattice(tree,{...spec,depth:4},inspect)){
  const {El,document,add}=fake()
  const box=new El('section'),shown=[],rules=[]
  mountAnswers(box,data,id=>shown.push(id),id=>{rules.push(id);return ()=>rules.push('open:'+id)},add,{compare:compareBranches,differing})
  return {box,shown,rules,document,one:s=>box.one(s),all:s=>box.all(s),
    q:s=>box.one(s)?.textContent,
    key:(key,altKey=false)=>box.dispatch('keydown',{key,altKey}),
    click:s=>box.one(s).click()}
}

test('the view walks, goes back, resets and follows the chart',()=>{
  const v=mounted()
  // Three answers, back, reset, pin, swap, and the three cursor buttons of the hidden panel.
  assert.equal(v.all('button').length,10)
  assert.deepEqual(v.all('.sim-buttons button').map(b=>b.textContent),['1. Ответить да','2. Ответить нет','3. Таймер'])
  assert.equal(v.q('.branch-result'),'Шаг 1 · Состояние · Ask')
  assert.equal(v.one('.branch-prev').disabled,true)
  assert.equal(v.one('.branch-reset').disabled,true)
  assert.equal(v.one('.branch-swap').disabled,true)
  assert.equal(v.one('.branch-panel').hidden,true)
  assert.deepEqual(v.shown,['Ask'])
  assert.equal(v.all('.sim-step').length,1)
  v.click('.sim-buttons button')
  assert.equal(v.q('.branch-result'),'Шаг 2 · Состояние · Review')
  assert.equal(v.one('.branch-prev').disabled,false)
  assert.deepEqual(v.shown.at(-1),'Review')
  assert.equal(v.all('.sim-step').length,2)
  assert.equal(v.all('.sim-step code').at(-1).textContent,'Ask#1')
  v.click('.sim-buttons button')
  assert.equal(v.q('.branch-result'),'Шаг 3 · Завершение · успех')
  assert.equal(v.all('.sim-buttons button').length,0,'a finished run offers no answer')
  assert.equal(JSON.stringify(v.box.textContent).includes('PRIVATE_RESULT'),false,'the result text stays out')
  v.click('.branch-prev')
  assert.equal(v.q('.branch-result'),'Шаг 2 · Состояние · Review')
  assert.equal(v.all('.sim-step').length,2)
  v.click('.branch-reset')
  assert.equal(v.q('.branch-result'),'Шаг 1 · Состояние · Ask')
  assert.equal(v.one('.branch-prev').disabled,true)
  assert.equal(v.document.activeElement,v.one('.branch-result'),'reset moves the focus to the status')
})

test('the keyboard chooses, goes back and resets only inside the simulation',()=>{
  const v=mounted()
  assert.equal(v.key('9'),false,'no ninth answer: the key is left to the page')
  assert.equal(v.key('4'),false)
  assert.equal(v.key('0'),false)
  assert.equal(v.key('ArrowLeft',true),false,'nothing to go back to at the start')
  assert.equal(v.key('2'),true)
  assert.equal(v.q('.branch-result'),'Шаг 2 · Состояние · Ask')
  assert.equal(v.all('.sim-step').length,2,'a repeat visit is kept')
  assert.equal(v.document.activeElement,v.all('.sim-buttons button')[1],'focus stays on the chosen answer')
  for(let n=0;n<3;n++)v.key('3')
  assert.equal(v.q('.branch-result'),'Шаг 5 · Завершение · успех')
  assert.equal(v.key('1'),false,'a finished run ignores answer keys')
  assert.equal(v.key('ArrowLeft',true),true)
  assert.equal(v.q('.branch-result'),'Шаг 4 · Состояние · Ask')
  assert.equal(v.key('Home',true),true)
  assert.equal(v.q('.branch-result'),'Шаг 1 · Состояние · Ask')
})

test('a pinned path is compared with the current one, in both directions',()=>{
  const v=mounted()
  v.click('.sim-buttons button')
  v.click('.branch-pin')
  assert.equal(v.one('.branch-panel').hidden,false)
  assert.equal(v.q('.branch-panel .branch-result'),'Видимые шаги совпадают · 2')
  assert.equal(v.one('.branch-first').disabled,true)
  assert.equal(v.one('.branch-pin').disabled,true,'the same path is not pinned twice')
  assert.equal(v.one('.branch-swap').disabled,false)
  v.click('.branch-prev')
  assert.equal(v.q('.branch-panel .branch-result'),'Общих шагов · 1. Только B содержит шаг 2.')
  v.all('.sim-buttons button')[1].click()
  assert.equal(v.q('.branch-panel .branch-result'),'Первое различие на шаге 2 · новое состояние, правила')
  assert.equal(v.one('.branch-panel .branch-result').dataset.kind,'different')
  assert.equal(v.one('.branch-first').disabled,false)
  assert.equal(v.all('.branch-changed').length,4,'two differing fields on each side')
  assert.equal(v.all('.branch-side')[0].textContent.includes('B · путь из 2 шагов'),false)
  assert.equal(v.all('.branch-side')[0].textContent.includes('A · путь из 2 шагов'),true)
  assert.equal(v.one('.branch-prev').disabled,false)
  v.click('.branch-swap')
  assert.equal(v.q('.branch-result'),'Шаг 2 · Состояние · Review','the walk now follows the former B')
  assert.equal(v.q('.branch-panel .branch-result'),'Первое различие на шаге 2 · новое состояние, правила')
  assert.equal(v.one('.branch-panel .branch-result').dataset.index,'1')
  v.click('.branch-swap')
  assert.equal(v.q('.branch-result'),'Шаг 2 · Состояние · Ask')
  v.click('.branch-prev')
  assert.equal(v.q('.branch-result'),'Шаг 1 · Состояние · Ask')
  assert.equal(v.all('.branch-controls button')[0].disabled,true)
  assert.equal(v.q('.branch-panel .branch-result'),'Общих шагов · 1. Только B содержит шаг 2.')
  assert.equal(v.one('.branch-first').textContent,'К продолжению')
  v.click('.branch-first')
  assert.equal(v.one('.branch-position').textContent,'Шаг 2 из 2')
  assert.equal(v.all('.branch-side button.branch-show').length,1,'A has no second step')
  assert.equal(v.one('.branch-next').disabled,true)
  v.click('.branch-side button.branch-show')
  assert.deepEqual(v.shown.at(-1),'Review')
  v.one('.branch-side .branch-rule').click()
  assert.deepEqual(v.rules.slice(-1),['open:Ask#1'])
  assert.equal(v.one('.branch-panel').hidden,false)
})

test('an uncomputed continuation is named, not shown as an ending',()=>{
  const v=mounted(buildLattice(tree,{...spec,depth:1},inspect))
  assert.equal(v.all('.sim-buttons button').length,3)
  const note=()=>v.all('p').find(p=>p.attrs.role==='note')
  assert.equal(note().textContent,'','the start is computed completely')
  v.all('.sim-buttons button')[2].click()
  assert.match(note().textContent,/^Вычислены не все ответы на этом шаге: предел глубины\. Остальные требуют пересборки страницы\.$/)
  assert.equal(v.all('.sim-buttons button').length,0,'the cut answers are not offered')
  assert.match(v.q('.branch-result'),/Состояние · Ask$/)
  assert.match(note().textContent,/предел глубины/)
  assert.equal(v.q('.branch-result').includes('Завершение'),false,'a cut is not an ending')
  // A cut node without a single computed answer says so in place of the buttons.
  const empty=lattice()
  empty.nodes[3].next={}
  const cuts=mounted(empty)
  cuts.all('.sim-buttons button')[2].click()
  assert.equal(cuts.all('.sim-buttons button').length,0)
  assert.equal(cuts.all('.sim-buttons span')[0].textContent,'Нет доступных ответов: продолжение не вычислено.')
  assert.match(cuts.all('p').find(p=>p.attrs.role==='note').textContent,/предел числа прогонов/)
})

test('bad data gives a clear message and no controls',()=>{
  for(const [data,pattern] of [[[],/не распознаны/],[null,/не распознаны/],[{format:'alula-answers-v1',answers:['a'],nodes:[]},/повреждены: число узлов/]]){
    const v=mounted(data)
    assert.equal(v.all('button').length,0)
    const note=v.all('p').find(p=>p.attrs.role==='alert')
    assert.match(note.textContent,/^Симуляция недоступна\. /)
    assert.match(note.textContent,pattern)
  }
  const fresh=lattice()
  fresh.nodes[1].parent=5
  const v=mounted(fresh)
  assert.match(v.all('p').find(p=>p.attrs.role==='alert').textContent,/узел 1 ведёт не к своему шагу/)
})

test('the page code has no way to run text as a program or to parse markup',()=>{
  for(const file of ['simulation.js','branches.js','branch-compare.js']){
    const text=readFileSync(new URL(file,import.meta.url),'utf8')
    for(const word of ['eval(','new Function','innerHTML','outerHTML','insertAdjacentHTML','document.write','setTimeout(\'','import('])
      assert.equal(text.includes(word),false,file+' uses '+word)
  }
})
