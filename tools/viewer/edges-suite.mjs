// Offline graph acceptance. Supply a directory of public *.alula.json trees.
// No project names or fixtures are bundled. Report case indexes in sorted order.
import {execFileSync} from 'node:child_process'
import {readFileSync,readdirSync} from 'node:fs'
import assert from 'node:assert/strict'
import {join} from 'node:path'
const [viewer,root,expected='36']=process.argv.slice(2)
assert.ok(viewer&&root&&Number.isSafeInteger(+expected)&&+expected>0,'usage: edges-suite.mjs VIEWER DIRECTORY [COUNT]')
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
const files=readdirSync(root).filter(x=>x.endsWith('.alula.json')).sort()
assert.equal(files.length,+expected)
let views=0,clicks=0,failed=0
const b=await chromium.launch({executablePath:process.env.CHROMIUM})
try{
for(const [i,name] of files.entries()){
 const file=join(root,name)
 const tree=JSON.parse(readFileSync(file))
 const names=new Set(tree.states.map(s=>s.name))
 const rules={}
 for(const state of tree.states){
  for(const row of state.rows||[]){
   const to=row.to==='@same'?state.name:row.to
   if(!names.has(to))continue
   const id=state.name+'#'+row.n
   assert.ok(!Object.hasOwn(rules,id),'duplicate rule at case '+i)
   rules[id]={from:state.name,to,n:row.n,kind:row.event.kind,
    op:row.else?'else':row.cond?.op||row.when?.op||''}
  }
 }
 const html=execFileSync(viewer,[file],{encoding:'utf8',maxBuffer:16000000})
 for(const width of [360,1360]){
  const page=await b.newPage({viewport:{width,height:900},reducedMotion:'reduce'})
  page.setDefaultTimeout(3000)
  await page.route('**/*',r=>r.abort())
  const errors=[]
  page.on('pageerror',e=>errors.push(String(e)))
  try{
   await page.setContent(html)
   await page.locator('.canvas [data-kind=node]').first().waitFor()
   for(const orientation of [0,1]){
    if(orientation)await page.locator('.orientation').click()
    await page.locator('.fit').click()
    const result=await page.evaluate(({rules,names})=>{
     const nodes=[...document.querySelectorAll('.canvas [data-kind=node]')]
     const edges=[...document.querySelectorAll('.canvas [data-kind=edge]')]
     const matrix=()=>JSON.stringify(nodes.map(n=>{const m=n.getCTM();return [m.a,m.e,m.f]}))
     const before=matrix()
     const failures=[],tips=new Set(),hidden={}
     const test=(ok,x)=>{if(!ok)failures.push(x)}
     test(nodes.length===names.length&&names.every(id=>nodes.some(n=>n.dataset.id===id)),'nodes')
     test(edges.length===Object.keys(rules).length&&new Set(edges.map(e=>e.dataset.id)).size===edges.length,'count')
     function select(e){e.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))}
     for(const near of [true,false]){
      document.querySelector(near?'.edges-near':'.edges-all').click()
      for(const node of nodes){
       select(node)
       const id=node.dataset.id,adj=new Set([id])
       test(matrix()===before,'moved')
       test(node.getAttribute('aria-pressed')==='true','selection')
       for(const edge of edges){
        const rule=rules[edge.dataset.id]
        const lit=rule.from===id||rule.to===id
        if(lit){adj.add(rule.from);adj.add(rule.to)}
        const show=!near||lit
        test(edge.classList.contains('edge-near')===lit,'highlight')
        test((getComputedStyle(edge).visibility!=='hidden')===show&&edge.tabIndex===(show?0:-1)&&edge.getAttribute('aria-hidden')===String(!show),'visibility')
       }
       for(const n of nodes)test(n.classList.contains('node-away')===(near&&!adj.has(n.dataset.id))&&n.tabIndex===0,'node')
      }
     }
     for(const e of edges){
      const key=e.dataset.id,r=rules[key]
      const m=e.querySelector('polygon').getCTM()
      tips.add([m.e,m.f].map(x=>x.toFixed(3)).join(','))
      const label=r.kind==='now'?(r.op==='else'?'Иначе':r.op?'Условие':'Сразу'):({answer:'Ответ',failure:'Сбой',answer_variant:'Вид ответа',signal:'Сигнал',timeout:'Тайм-аут',progress:'Ход работы'})[r.kind]||'Переход'
      test(e.querySelector('text').textContent===label+' · '+r.n,'label')
      select(e)
      const area=document.querySelector('.edge-summary'),text=area?.innerText||''
      test(area?.querySelector('small')?.textContent==='Правило '+key&&area?.querySelector('h2')?.textContent===r.from+' → '+r.to&&text.includes(label+' · '+r.kind),'summary')
      const logical={and:'И',or:'ИЛИ',not:'НЕ',else:'Иначе',lit:'Значение скрыто'}
      const operator=['==','!=','<','>','<=','>=','&&','||','!'].includes(r.op)
      const meaning=operator?'оператор '+r.op:Object.hasOwn(logical,r.op)?logical[r.op]:'Оператор скрыт'
      const [event,...details]=area.querySelectorAll('p')
      test(event?.textContent===label+' · '+r.kind,'event')
      const condition=details.filter(p=>p.textContent.startsWith('Условие ·'))
      test(r.op?condition.length===1&&condition[0].textContent==='Условие · '+meaning:!condition.length,'guard '+r.op)
      if(text.includes('Оператор скрыт'))hidden[r.op]=(hidden[r.op]||0)+1
      test(matrix()===before,'moved on edge')
     }
     test(tips.size===edges.length,'overlapping tips')
     test(document.documentElement.scrollWidth<=innerWidth,'overflow')
     return {nodes:nodes.length,edges:edges.length,tips:tips.size,hidden,failures:[...new Set(failures)]}
    },{rules,names:[...names]})
    const misses=[]
    const arrows=page.locator('.canvas [data-kind=edge] polygon')
    for(let n=0;n<result.edges;n++){
     const [x,y,id,hit]=await arrows.nth(n).evaluate(e=>{
      e.scrollIntoView({block:'center',inline:'center'})
      const p=new DOMPoint(-7,0).matrixTransform(e.getScreenCTM())
      return [p.x,p.y,e.closest('[data-kind]').dataset.id,document.elementFromPoint(p.x,p.y)?.closest('[data-kind]')?.dataset.id]
     })
     await page.mouse.click(x,y)
     const actual=await page.locator('.edge-summary small').allTextContents()
     if(id!==hit||actual[0]!=='Правило '+id)misses.push([id,hit,actual[0]])
    }
    views++
    clicks+=result.edges
    if(misses.length||errors.length||result.failures.length)failed++
    console.log(JSON.stringify({i,width,orientation,...result,misses,errors}))
   }
  }catch(e){failed++;console.log(JSON.stringify({i,width,error:String(e).slice(0,130)}))}finally{await page.close()}
 }
}
}finally{await b.close()}
console.error({views,clicks,failed})
assert.equal(views,files.length*4,'missing views')
assert.ok(clicks>0,'no transitions tested')
assert.equal(failed,0,'graph acceptance failed')
