// From repository root with CHROMIUM and PLAYWRIGHT_MODULE set. No running service needed.
import {waitTools} from './src/waits.js'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {copyFileSync,mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const [cli,viewer]=process.argv.slice(2).map(p=>resolve(p))
const fixture=resolve('probes/deadline')
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root=mkdtempSync(join(tmpdir(),'wait-accept-'))
const dir=join(root,'.alula','wait195')
const run=(bin,...args)=>execFileSync(bin,args,{cwd:root,encoding:'utf8',timeout:30000,maxBuffer:16000000})
function makeRun(){
  copyFileSync(join(fixture,'executor.toml'),join(root,'executor.toml'))
  writeFileSync(join(root,'input.json'),'{"interval":100}')
  run(cli,'prepare',join(fixture,'deadline.alula.md'),'--id','wait195','--registry',
    join(fixture,'registry.md'),'--config','executor.toml','--input','input.json')
  run(cli,'resume','wait195')
  const rows=readFileSync(join(dir,'inst.events'),'utf8').trimEnd().split('\n').map(line=>JSON.parse(line))
  const indices=['request_ordered','request_sent','request_closed'].map(code=>{
    const i=rows.findIndex(r=>r.event.code===code)
    assert.ok(i>=0,code)
    return i
  })
  const [a,b,c]=indices.map(i=>rows[i])
  assert.ok(a.request && a.request===b.request && b.request===c.request)
  assert.ok(a.at<=b.at && b.at<=c.at)
  const html=run(viewer,dir)
  const model=JSON.parse(html.match(/const initial=(.*),live=false/)[1])
  assert.equal(model.history.events.length,rows.length)
  return {html,model,indices,deltas:[b.at-a.at,c.at-b.at],id:a.request}
}

async function visit(page,html){
  const file=join(root,'screen.html')
  writeFileSync(file,html)
  await page.goto('about:blank')
  await page.goto(pathToFileURL(file).href)
  await page.locator('.number').waitFor()
}
async function open(page,name){
  const panel=page.locator('details.'+name+'-panel')
  if(!await panel.evaluate(el=>el.open))await panel.locator('summary').click()
  await panel.locator('.'+name+'-body > *').first().waitFor({state:'attached'})
  return panel.locator('.'+name+'-body')
}

const codes={o:'request_ordered',s:'request_sent',r:'request_repeated',c:'request_closed'}
// Synthetic inputs are confined to the browser. Do not edit the saved instance.
async function control(page,run,sequence,boundary){
  const {html,model}=run
  const events=sequence.map(([code,at,request='r'],i)=>({
    code:codes[code], record:{request,at,state:'Wait',step:i+1}
  }))
  const m=structuredClone(model)
  m.history={...m.history,state:'Wait',step:events.length,events,taken:[],journal:[]}
  if(boundary!==undefined){
    const {meta,states,ends,common}=m
    m.versions=[0,boundary].map(start=>({start,tree:{meta,states,ends,common}}))
  }
  await visit(page,html.replace(/const initial=(.*),live=false/,()=> 'const initial='+JSON.stringify(m)+',live=false'))
  const time=await open(page,'time')
  return time.locator('.tv-span').evaluateAll(nodes=>nodes.map(el=>el.title.split(' · ').slice(0,2).join(' · '))
    .filter(s=>s.startsWith('заказан →') || s.startsWith('отправлен →')))
}

function verifyAnalysis(run,analyze){
  const real=analyze(run.model)
  assert.equal(real.clean,1)
  assert.deepEqual([real.compare.maxBefore,real.compare.maxAfter],run.deltas)
  const probe=(seq,starts=[])=>analyze({
    versions:starts.map(start=>({start})),
    history:{events:seq.map(([code,at,request='r'],i)=>({
      code:codes[code],request:'NOT_A_BINDING',record:{step:i+1,request,at}
    }))}
  })
  const triplet=[['o',10],['s',20],['c',40]]
  for(const marks of ['osrc','orc','ossc']){
    const repeated=probe([...marks].map((code,i)=>[code,i*10]))
    assert.equal(repeated.clean,0,marks)
    assert.equal(repeated.compare.count,0,marks)
    assert.deepEqual(repeated.top,{before:[],after:[]},marks)
    for(const cycle of repeated.cycles){
      assert.equal(cycle.before,null,marks)
      assert.equal(cycle.after,null,marks)
    }
  }
  const repeat=[['o',1],['o',2],['s',3],['c',4]]
  for(const sample of [
    probe(triplet,[0,1]),probe(triplet,[0,2]),probe(triplet,[0,0]),
    probe([['o',1],['s',2,'other'],['c',3]]),
    probe([['o',1,''],['s',2,''],['c',3,'']]),
    probe([['o',3],['s',2],['c',4]]),
    probe([['o',1],['s',undefined],['c',4]]),
    probe([['o',1],['s',2],['s',3],['c',4]]),
    probe([...repeat,...triplet])
  ]){
    assert.equal(sample.clean,0)
    assert.deepEqual(sample.top,{before:[],after:[]})
  }
  assert.equal(probe(triplet.slice(0,2)).open.length,1)
  const zero=probe([['o',10],['s',10],['c',10]])
  assert.equal(zero.clean,1)
  assert.deepEqual([zero.compare.maxBefore,zero.compare.maxAfter],[0,0])
  for(const sample of [
    probe([...repeat,['c',5],...triplet]),
    probe([...repeat,...triplet],[0,repeat.length])
  ]){
    assert.equal(sample.clean,1)
    assert.deepEqual([sample.compare.maxBefore,sample.compare.maxAfter],[10,20])
  }
  const both=probe([['o',1,'x'],['o',2,'xx'],['s',3,'xx'],['s',20,'x'],['c',30,'x'],['c',40,'xx']])
  assert.equal(both.clean,2)
  assert.deepEqual([both.compare.maxBefore,both.compare.maxAfter],[19,37])
}

async function checkLinks(page,[ordered,sent,closed],total,deltas){
  const panel=await open(page,'wait')
  const rows=panel.locator('.wt-top li.wt-item[data-kind="clean"]')
  assert.equal(await rows.count(),2)
  assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1))
  for(const [first,last,ms] of [[ordered,sent,deltas[0]],[sent,closed,deltas[1]]]){
    const item=panel.locator('.wt-top li.wt-item[data-kind="clean"][data-first="'+first+'"][data-last="'+last+'"]')
    assert.equal(await item.count(),1)
    const label=await item.locator('.wt-line').innerText()
    assert.ok(label.includes('№'+(first+1)+' → №'+(last+1)))
    if(ms<1000)assert.ok(label.startsWith(ms+' мс'),label)
    assert.equal(await item.locator('button.wt-go').count(),2)
    for(const i of [first,last]){
      const button=item.locator('button.wt-go[data-index="'+i+'"]')
      const name=await button.getAttribute('aria-label')
      assert.ok(name.endsWith('№'+(i+1)))
      assert.match(name,i===first?/началу/:/концу/)
      await button.press('Enter')
      assert.equal(await page.locator('.number').textContent(),(i+1)+' / '+total)
      assert.ok(await button.evaluate(el=>el===document.activeElement))
    }
  }
}

// Keep the real appeal as a negative control. All fork and operation models below
// are synthetic, with rule numbers deliberately out of order.
async function decisions(page,{html,model}){
  for(const name of ['event','fork','operation','repeat','duplicate','missing step','missing state','old cursor']){
    const m=structuredClone(model)
    const table=m.states.find(s=>s.node.name==='Wait')
    if(name!=='event'){
      table.node.kind=name==='operation'?'operation':'fork'
      table.rows=[{...table.rows[1],event:'now',guard:'>=',n:9},
        {...table.rows[0],event:'now',guard:name==='operation'?'and':'else'}]
    }
    const last=m.history.events.length-1
    if(name==='repeat')m.history.taken.unshift('Wait#1')
    if(name==='duplicate'){
      const {meta,states,ends,common}=m
      const tree={meta,states,ends,common}
      m.versions=[{start:0,tree},{start:last,tree},{start:last,tree}]
    }
    if(name.startsWith('missing')){
      const field=name.split(' ')[1]
      delete m.history[field]
      delete m.history.events[last].record[field]
    }
    await visit(page,html.replace(/const initial=(.*),live=false/,()=> 'const initial='+JSON.stringify(m)+',live=false'))
    if(name==='old cursor')await page.locator('.back').click()
    const body=await open(page,'diagnosis')
    await body.locator('.dg-summary').waitFor({state:'attached'})
    const result=(await body.locator('.dg-inferred').allTextContents()).join('')
    if(name==='fork'||name==='operation'){
      assert.match(result,/Wait#9.*ложно.*Wait#1/)
      assert.match(result,name==='fork'?/иначе/:/истинно/)
    }else assert.equal(result,'',name)
  }
}

// A synthetic parent with one attached child. Absolute event positions include the
// unlinked request so a local offset cannot accidentally pass for a parent index.
async function familyWaits(page,run){
  const show=async (overrides={})=>{
    const m=structuredClone(run.model)
    const events=['request_ordered','request_ordered','request_sent','request_closed'].map((code,i)=>({
      code,record:{request:i?'worker':'other',at:[1,10,20,45][i],state:'Wait',step:i+1}
    }))
    m.history={...m.history,state:'Wait',step:4,events,taken:[],journal:[]}
    m.children=[{id:'a'.repeat(64),request:'worker',step:2,model:{
      meta:{machine:'Worker'},history:{trace:'worker-private',events:[]},children:[]
    }}]
    if(overrides.split || overrides.local)m.versions=[0,overrides.local?1:2].map(start=>({start,tree:{meta:m.meta,states:m.states,ends:m.ends,common:m.common}}))
    if(overrides.repeat)events[2].code='request_repeated'
    if(overrides.missing)delete m.children[0].step
    if(overrides.duplicate)m.children.push({...m.children[0],id:'b'.repeat(64)})
    await visit(page,run.html.replace(/const initial=(.*),live=false/,()=> 'const initial='+JSON.stringify(m)+',live=false'))
    return page.locator('.family-body')
  }
  const panel=await show()
  const row=panel.locator('.rf-lw-clean')
  assert.match(await row.innerText(),/10 мс[^]*25 мс/)
  assert.match(await panel.locator('.rf-lw-longest').innerText(),/35 мс[^]*Worker/)
  for(const i of [1,2,3]){
    await row.locator('[data-index="'+i+'"]').press('Enter')
    assert.ok((await panel.innerText()).includes('Выбрано событие №'+(i+1)+' из 4'))
  }
  assert.ok(!(await panel.innerText()).includes('worker-private'))
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  const local=await show({local:true})
  assert.equal(await local.locator('.rf-lw-clean').count(),1)
  await local.locator('.rf-lw-go').first().press('Enter')
  assert.ok((await local.innerText()).includes('Выбрано событие №1 из 3'))
  for(const key of ['split','repeat','duplicate','missing']){
    const bad=await show({[key]:true})
    assert.ok(await bad.locator('.rf-lw').count(),key)
    assert.equal(await bad.locator('.rf-lw-clean').count(),0,key)
  }
}

async function test(page,run){
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(4000)
  await visit(page,run.html)
  await checkLinks(page,run.indices,run.model.history.events.length,run.deltas)
  const time=await open(page,'time')
  assert.equal(await time.locator('.tv-row').filter({hasText:run.id}).locator('.tv-span').count(),2)
  const valid=[['o',0],['s',10],['c',30]]
  const expected=['заказан → отправлен · 10 мс','отправлен → закрыт · 20 мс']
  assert.deepEqual(await control(page,run,valid),expected)
  assert.deepEqual(await control(page,run,valid,1),[])
  const panel=await open(page,'wait')
  assert.equal(await panel.locator('.wt-top').count(),0)
  await control(page,run,valid.slice(0,2))
  await open(page,'wait')
  const note=await panel.locator('.wt-open-note').innerText()
  assert.match(note,/закры/i)
  assert.doesNotMatch(note,/подтвержд[её]нно открыт|всё ещё актив|выполняется сейчас/i)
  assert.equal(await panel.locator('.wt-open [data-kind="open-sent"][data-first="0"][data-last="1"]').count(),1)
  assert.equal(await panel.locator('.wt-top').count(),0)
  await control(page,run,[['o',40],['s',30],['c',50]])
  await open(page,'wait')
  assert.equal(await panel.locator('.wt-issues').count(),1)
  assert.equal(await panel.locator('.wt-top').count(),0)
  for(const pattern of ['osrc','orc','ossc']){
    const series=[...pattern].map((code,i)=>[code,i*10])
    assert.deepEqual(await control(page,run,series),[],pattern)
    await open(page,'wait')
    assert.equal(await panel.locator('.wt-issues').count(),1)
    assert.equal(await panel.locator('.wt-top').count(),0)
  }
  assert.deepEqual(await control(page,run,[['o',0],['s',0],['c',0]]),
    ['заказан → отправлен · 0 мс','отправлен → закрыт · 0 мс'])
  await checkLinks(page,[0,1,2],3,[0,0])
  const conflict=[['o',0],['s',5],['o',10],['s',15],['c',25]]
  assert.deepEqual(await control(page,run,conflict),[])
  await open(page,'wait')
  assert.equal(await panel.locator('.wt-top').count(),0)
  assert.equal(await panel.locator('.wt-issues').count(),1)
  assert.deepEqual(await control(page,run,[...conflict,['c',30],['o',40],['s',50],['c',70]]),expected)
  assert.deepEqual(await control(page,run,[...conflict,...valid],conflict.length),expected)
  await checkLinks(page,valid.map((_,i)=>conflict.length+i),conflict.length+valid.length,[10,20])
  await familyWaits(page,run)
  await decisions(page,run)
  assert.deepEqual(errors,[])
}

let browser
try {
  const data=makeRun()
  console.log('Deadline',data.indices.map(i=>i+1),data.deltas)
  verifyAnalysis(data,waitTools.analyze)
  browser=await chromium.launch({executablePath:process.env.CHROMIUM})
  for(const width of [360,1360]){
    const page=await browser.newPage({viewport:{width,height:900}})
    try { await test(page,data) } finally { await page.close() }
    console.log('PASS',width)
  }
} finally {
  await browser?.close()
  rmSync(root,{recursive:true,force:true})
}
