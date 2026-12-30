// Public UI, local CLI, offline HTML. The old version below is a synthetic fixture.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdtempSync,readFileSync,writeFileSync,copyFileSync,renameSync,readdirSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

assert.ok(process.argv[3],'usage: check-routes-acceptance.mjs CLI VIEWER')
const [cli,viewer]=process.argv.slice(2).map(p=>resolve(p))
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE||'playwright')
const root=mkdtempSync(join(tmpdir(),'routes-'))
const dir=join(root,'.alula','route195')
const fixture=resolve('probes/deadline')
const run=(bin,...args)=>execFileSync(bin,args,{cwd:root,encoding:'utf8',timeout:60000,maxBuffer:16000000})
const read=file=>readFileSync(join(dir,file),'utf8')
const write=(file,data)=>writeFileSync(join(dir,file),data)
const hash=data=>createHash('sha256').update(data).digest('hex')

function archive(){
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  run(cli,'prepare',join(fixture,'deadline.alula.md'),'--id','route195','--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json')
  run(cli,'resume','route195')
  const events=read('inst.events').trimEnd().split('\n').map(s=>JSON.parse(s))
  const tree=JSON.parse(read('machine.alula.json'))
  assert.equal(tree.states[0].rows[0].to,'Done')
  tree.revision=77
  tree.states[0].rows[0].to='Wait'
  const previous=JSON.stringify(tree),registry=read('registry.md')
  const old=hash('test-only'),contract=hash(hash(previous)+hash(registry))
  const artifact=read('artifact')
  const prior=structuredClone(events.slice(0,2))
  prior[1].event.params={contract,artifact:old}
  for(let i=2;i<32;i++)prior.push({...events[2],at:prior[1].at+i})
  const lines=prior.map(e=>JSON.stringify(e)+'\n').join('')
  write('version-0.events',lines)
  write('version-0.json',previous)
  write('version-0.registry.md',registry)
  write('viewer.history.json',JSON.stringify({
    format:'alula-viewer-history-v1',children:[],receipts:[],artifact,trace_sha256:hash(events[0].trace),
    previous:[{artifact:old,contract,to_artifact:artifact,decision:'migrated',events_sha256:hash(lines)}]
  }))
  return {boundary:prior.length,total:prior.length+events.length,revision:JSON.parse(read('machine.alula.json')).revision}
}

// Relax explicit transitions independently of the viewer. Ties may use either chain.
function distances(tree,start){
  const dist=new Map([[start,0]]),states=new Map(tree.states.map(s=>[s.name,s]))
  for(let round=1;round<states.size;round++){
    for(const s of states.values()){
      if(!dist.has(s.name)||s.kind==='end')continue
      const length=dist.get(s.name)+1
      for(const row of s.rows||[]){
        if(states.has(row.to)&&length<(dist.get(row.to)??Infinity))dist.set(row.to,length)
      }
    }
  }
  return new Map([...dist].filter(([id])=>states.get(id).kind==='end'))
}

async function checkPlan(page,tree,origin=tree.initial){
  const plan=page.locator('details.route-plan')
  await plan.waitFor()
  if(!await plan.evaluate(p=>p.open))await plan.locator('summary').click()
  const start=(await plan.locator('.route-start').textContent()).trim()
  assert.equal(start,origin)
  const expected=distances(tree,start)
  const goals=plan.locator('select.route-goal')
  const targets=await goals.locator('option').evaluateAll(nodes=>nodes.map(n=>n.value))
  assert.deepEqual(targets.sort(),[...expected.keys()].sort(),tree.machine)
  for(const [target,length] of expected){
    await goals.selectOption(target)
    const steps=await plan.locator('.route-step').evaluateAll(nodes=>nodes.map(n=>n.dataset.rule))
    assert.equal(steps.length,length,tree.machine+' → '+target)
    let current=start
    for(const key of steps){
      const state=tree.states.find(s=>s.name===current)
      const row=state.rows?.find(r=>current+'#'+r.n===key)
      assert.ok(row,'disconnected step '+key)
      current=row.to
    }
    assert.equal(current,target)
    if(length){
      const step=plan.locator('.route-step').last()
      await step.press('Enter')
      assert.equal(await page.locator('.edge-summary small').textContent(),'Правило '+steps.at(-1))
      assert.equal(await page.locator('.route-proof').textContent(),'')
      await page.locator('.canvas [data-kind=node]').evaluateAll((nodes,id)=>{
        nodes.find(n=>n.dataset.id===id).dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))
      },origin)
    }
  }
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  return targets.length
}

async function checkHistory(page,{boundary,total,revision}){
  const button=page.locator('.replay')
  const proof=page.locator('.route-proof')
  const recorded=page.locator('.route-recorded')
  const position=async()=>Number((await page.locator('.number').textContent()).split('/')[0])
  const playing=async()=>await button.getAttribute('aria-pressed')==='true'
  async function jump(n){
    await page.locator('.event-no').fill(String(n))
    await page.locator('.event-no').press('Enter')
    assert.equal(await position(),n)
  }
  async function rule(rev,target,fromProof=false){
    if(fromProof)await proof.getByRole('button',{name:'Wait#1',exact:true}).click()
    else await page.locator('.canvas [data-kind=edge][data-id="Wait#1"]').press('Enter')
    const source=page.locator('.route-source')
    await source.locator('summary').click()
    const text=await source.innerText()
    assert.ok(text.includes('Deadline · ревизия '+rev+' · /states/0/rows/0'))
    assert.match(text,/Привязка к строке Markdown отсутствует/)
    assert.equal(await source.locator('a').count(),0)
    const row=JSON.parse(await source.locator('pre').innerText())
    assert.equal(row.n,1)
    assert.equal(row.to,target)
    return source.locator('code').innerText()
  }
  assert.equal(await position(),total)
  assert.match(await proof.innerText(),/Wait#1/)
  assert.match(await recorded.innerText(),/Done/)
  const current=await rule(revision,'Done',true)
  assert.match(current,/Done/)
  await jump(total-1)
  assert.equal(await proof.textContent(),'')
  assert.match(await recorded.innerText(),/Done/)
  await page.locator('.replay-speed').selectOption('2')
  await jump(boundary-1)
  assert.equal(await proof.textContent(),'')
  assert.doesNotMatch(await recorded.innerText(),/Done/)
  const old=await rule(77,'Wait')
  assert.match(old,/Wait/)
  assert.doesNotMatch(old,/Done/)
  assert.notEqual(current,old)

  await button.click()
  await page.waitForFunction(()=>document.querySelector('.replay').getAttribute('aria-pressed')==='false')
  assert.equal(await position(),boundary,'playback crossed a version boundary')
  assert.equal(await proof.textContent(),'')
  await button.click()
  assert.equal(await playing(),true)
  assert.ok(await position()<boundary,'restart selected the wrong version')
  await page.locator('.forward').click()
  assert.equal(await playing(),false)
  const stopped=await position()
  await page.waitForTimeout(1500)
  assert.equal(await position(),stopped,'a delayed timer moved the cursor')
  await jump(total)
  await button.click()
  assert.equal(await playing(),true)
  assert.ok(await position()>boundary&&await position()<total,'replay must restart inside the last segment')
  await page.locator('.canvas [data-kind=node][data-id="Wait"]').press('Enter')
  assert.equal(await playing(),false,'manual graph selection must pause playback')
  assert.equal(await proof.textContent(),'')
}

let browser
try{
  const history=archive()
  const files=readdirSync('examples').filter(n=>n.endsWith('.alula.json')).sort()
  assert.ok(files.length)
  const cases=files.map(name=>{
    const file=resolve('examples',name)
    const target=join(root,name+'.html')
    writeFileSync(target,run(viewer,file))
    return {tree:JSON.parse(readFileSync(file,'utf8')),url:pathToFileURL(target).href}
  })
  const historyPath=join(root,'history.html')
  writeFileSync(historyPath,run(viewer,dir))
  renameSync(join(dir,'version-0.json'),join(root,'withheld.json'))
  const missingPath=join(root,'missing.html')
  writeFileSync(missingPath,run(viewer,dir))
  const snapshot=()=>readdirSync(dir).sort().map(f=>[f,hash(readFileSync(join(dir,f)))])
  const before=snapshot()
  browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined})
  for(const width of [360,1360]){
    const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'})
    page.setDefaultTimeout(5000)
    const errors=[]
    page.on('pageerror',e=>errors.push(String(e)))
    await page.route('**/*',route=>{
      if(route.request().url().startsWith('file:'))return route.continue()
      errors.push('offline page attempted network access')
      return route.abort()
    })
    let paths=0
    for(const {tree,url} of cases){
      await page.goto(url)
      paths+=await checkPlan(page,tree)
      for(const state of tree.states){
        if(state.name===tree.initial)continue
        await page.locator('.canvas [data-kind=node][data-id="'+state.name+'"]').press('Enter')
        paths+=await checkPlan(page,tree,state.name)
      }
      assert.equal(await page.locator('.route-proof').textContent(),'')
      assert.equal(await page.locator('.route-recorded').textContent(),'')
    }
    console.log('PASS',width,cases.length,'trees',paths,'shortest paths')
    await page.goto(pathToFileURL(historyPath).href)
    await checkHistory(page,history)
    await page.goto(pathToFileURL(missingPath).href)
    await page.locator('.event-no').fill(String(history.boundary))
    await page.locator('.event-no').press('Enter')
    assert.equal(await page.locator('.replay').isDisabled(),true)
    assert.equal(await page.locator('.route-plan').isVisible(),false)
    assert.equal(await page.locator('.route-proof').textContent(),'')
    assert.equal(await page.locator('.route-source').count(),0)
    assert.deepEqual(errors,[])
    assert.deepEqual(snapshot(),before)
    console.log('PASS',width,'proof, records, version binding, replay, pause, read-only')
    await page.close()
  }
}finally{
  await browser?.close()
  rmSync(root,{recursive:true})
}
