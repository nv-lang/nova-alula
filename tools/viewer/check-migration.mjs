// Run from the repository root with a CLI supporting migration-evidence.
import assert from 'node:assert/strict'
import {spawnSync,spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdtempSync,mkdirSync,readFileSync,writeFileSync,rmSync,unlinkSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve,join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {setTimeout as wait} from 'node:timers/promises'
import {openBrowser} from './browser.mjs'

const cli=resolve(process.argv[2]),viewer=resolve(process.argv[3])
const root=mkdtempSync(join(tmpdir(),'migration195-'))
const fixture=resolve('probes/deadline')
const sha=s=>createHash('sha256').update(s).digest('hex')
const run=(bin,args,status=0,cwd=root)=>{
  const p=spawnSync(bin,args,{cwd,encoding:'utf8',timeout:30000,maxBuffer:16000000})
  assert.equal(p.status,status,p.stderr+p.stdout.slice(0,120))
  return p.stdout
}
const source=readFileSync(join(fixture,'deadline.alula.md'),'utf8')
function prepare(name,doc){
  const dir=join(root,name)
  mkdirSync(dir)
  writeFileSync(join(dir,'deadline.alula.md'),doc)
  run(cli,['prepare','deadline.alula.md','--id','cross','--registry',join(fixture,'registry.md'),
    '--config',join(fixture,'executor.toml'),'--input',join(fixture,'input.json')],0,dir)
  return join(dir,'.alula','cross')
}
let browser,server
try{
  const old=prepare('old',source)
  const next=prepare('new',source.replace('revision: 1','revision: 2').replace('| Done |\n| failure','| Failed |\n| failure').replace('| Failed |\n\n### Done','| Done |\n\n### Done'))
  const evidence=['migration-evidence',old,next]
  const gap=run(cli,evidence,3)
  const {boundary}=JSON.parse(gap)
  assert.notEqual(boundary.from.trace_sha256,boundary.to.trace_sha256)
  const receipt=JSON.stringify({format:'alula-migration-receipt-v1',decision:'migrated',commit:'private-fixture-commit',boundary})
  writeFileSync(join(root,'receipt'),receipt)
  const good=run(cli,[...evidence,'--receipt','receipt','--trusted-sha256',sha(receipt)])
  const report=join(root,'report.json')
  const args=[next,'--previous',old,'--evidence',report,'--trusted-report-sha256']
  const view=(raw,status=0,pin=sha(raw))=>{
    writeFileSync(report,raw)
    return run(viewer,[...args,pin],status)
  }
  const parse=html=>JSON.parse(html.match(/const initial=(.*),live=false/)[1])
  const broken=view(gap)
  assert.equal(parse(broken).migration.status,'gap')
  view(good,1,sha(receipt))
  view(good+' ',1,sha(good))
  for(const name of ['from','to'])for(const key of Object.keys(boundary[name])){
    const copy=JSON.parse(good)
    copy.boundary[name][key]=typeof boundary[name][key]==='number'?999:sha('foreign')
    view(JSON.stringify(copy),1)
  }
  for(const dir of [old,next])for(const file of ['inst.events','inst.snapshot','machine.alula.json']){
    const path=join(dir,file),bytes=readFileSync(path)
    writeFileSync(path,Buffer.concat([bytes,Buffer.from('\n')]))
    view(good,1)
    writeFileSync(path,bytes)
  }
  for(const change of [{format:'other'},{status:'invalid'},{receipt_sha256:'?'},{extra:true},{boundary:{...boundary,instance:'another'}}]){
    view(JSON.stringify({...JSON.parse(good),...change}),1)
  }
  writeFileSync(join(old,'viewer.history.json'),'{}')
  view(good,1)
  unlinkSync(join(old,'viewer.history.json'))
  const page=view(good)
  assert.ok(!page.includes('private-fixture-commit'))
  const model=parse(page)
  assert.equal(model.migration.status,'attested')
  assert.deepEqual(model.versions.map(v=>v.tree.states[0].rows[0].to),['Done','Failed'])
  if(process.env.CHROMIUM){
    browser=await openBrowser(process.env.CHROMIUM)
    const {evaluate,visit}=browser
    const path=join(root,'view.html')
    writeFileSync(path,broken)
    await visit(pathToFileURL(path).href)
    assert.match(await evaluate("document.querySelector('.vx-bound').innerText"),/Разрыв/)
    const port=process.argv[4]||'39894',url='http://127.0.0.1:'+port+'/'
    server=spawn(viewer,[...args,sha(good),'--live',port],{cwd:root})
    const until=async fn=>{for(let i=0;i<60;i++){assert.equal(server.exitCode,null);if(await fn())return;await wait(100)}assert.fail(String(fn))}
    await until(()=>fetch(url+'model').then(r=>r.ok,()=>false))
    assert.deepEqual(await (await fetch(url+'model')).json(),model)
    await visit(url)
    assert.match(await evaluate("document.querySelector('.vx-cmp').textContent"),/Wait#1[^]*Done[^]*Wait#1[^]*Failed/)
    assert.match(await evaluate("document.querySelector('.vx-bound').innerText"),/засвидетельствован/)
    for(const i of [1,0,1]){
      await evaluate("document.querySelectorAll('.vx-go')["+i+"].click()")
      assert.match(await evaluate("document.querySelector('.detail').innerText"),i?/Wait#1[^]*?→ Failed/:/Wait#1[^]*?→ Done/)
    }
    writeFileSync(report,gap)
    await until(()=>evaluate("!document.querySelector('.canvas svg')&&!document.querySelector('.vx-bound')"))
    writeFileSync(report,good)
    await until(()=>evaluate("!!document.querySelector('.canvas svg')&&!!document.querySelector('.vx-bound')"))
  }
  console.log('Migration report, exact pins, distinct traces PASS'+(browser?' · Chromium offline/live PASS':' · browser skipped'))
}finally{
  server?.kill()
  await browser?.close()
  rmSync(root,{recursive:true,force:true})
}
