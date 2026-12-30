// From repository root: node tools/viewer/check-run-diff-acceptance.mjs CLI VIEWER
import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {mkdtempSync,readFileSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const [cli,viewer] = process.argv.slice(2).map(p=>resolve(p))
const fixture = resolve('probes/deadline')
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = mkdtempSync(join(tmpdir(),'run-diff-'))
const run = (binary,...args)=>execFileSync(binary,args,{cwd:root,timeout:30000,maxBuffer:16000000})
const save = (name,bytes)=>{
  const path = join(root,name)
  writeFileSync(path,bytes)
  return path
}
function capture(id,name,revision,end) {
  const dir = join(root,'.alula',id)
  const rows = readFileSync(join(dir,'inst.events'),'utf8').trimEnd().split('\n').map(s=>JSON.parse(s))
  const events = rows.map(r=>({step:r.step,code:r.event.code,state:r.state,at:r.at}))
  assert.equal(events.at(-1).state,end || 'Wait')
  const expected = {format:'alula-run-v1',machine:'Deadline',versions:[{start:0,revision}],events,
    taken:end ? ['Wait#1','end:'+end+'#1'] : null}
  return {name,url:pathToFileURL(save(name+'.html',run(viewer,dir))).href,expected}
}
function prepare(id,file) {
  run(cli,'prepare',file,'--id',id,'--registry',join(fixture,'registry.md'),
    '--config','executor.toml','--input','input.json')
}
function histories() {
  save('executor.toml',readFileSync(join(fixture,'executor.toml')))
  save('input.json','{"interval":10}')
  const original = join(fixture,'deadline.alula.md')
  const changed = readFileSync(original,'utf8').replace('revision: 1','revision: 2')
    .replace(/^(\| response\(value\).*?)Done/m,'$1Failed')
    .replace(/^(\| failure\(reason\).*?)Failed/m,'$1Done')
  prepare('left',original)
  const prefix = capture('left','prefix',1,null)
  run(cli,'resume','left')
  const left = capture('left','left',1,'Done')
  prepare('right',save('changed.alula.md',changed))
  const refusal = spawnSync(cli,['resume','right'],{cwd:root,timeout:30000,encoding:'utf8'})
  assert.equal(refusal.status,1)
  assert.match(refusal.stdout,/finished Failed/)
  const right = capture('right','right',2,'Failed')
  prepare('repeat',original)
  run(cli,'resume','repeat')
  const repeat = capture('repeat','repeat',1,'Done')
  const shape = r=>r.expected.events.map(({step,code,state})=>[step,code,state])
  assert.deepEqual(shape(prefix),shape(left).slice(0,2))
  assert.deepEqual(shape(repeat),shape(left))
  assert.notDeepEqual(repeat.expected.events,left.expected.events)
  const first = shape(left).findIndex((row,i)=>row.some((v,j)=>v!==shape(right)[i][j]))
  assert.equal(first,7)
  return {left,right,repeat,prefix,first}
}
async function check(page,{left,right,repeat,prefix,first}) {
  const errors = []
  page.on('pageerror',e=>errors.push(e.message))
  page.on('request',r=>{if(!r.url().startsWith('file:')) errors.push('unexpected request')})
  page.setDefaultTimeout(4000)
  const dialog = page.locator('dialog.run-diff')
  const result = dialog.locator('.rd-result')
  for (const item of [prefix,right,repeat,left]) {
    await page.goto(item.url)
    await page.locator('.rd-open').click()
    await dialog.waitFor()
    const download = page.waitForEvent('download')
    await dialog.locator('.rd-save').click()
    item.file = join(root,item.name+'.json')
    await (await download).saveAs(item.file)
    assert.deepEqual(JSON.parse(readFileSync(item.file,'utf8')),item.expected,item.name)
  }
  async function expect(kind,index) {
    await dialog.locator('.rd-result[data-kind="'+kind+'"]'+
      (index===undefined?'':'[data-index="'+index+'"]')).waitFor()
    assert.ok(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1),'dialog overflow')
  }
  const load = (side,file)=>dialog.locator('.rd-'+side).setInputFiles(file)
  const revisions = /Различаются ревизии или границы участков/
  const taken = /Конечные снимки указывают разные списки строк/
  assert.match(await dialog.innerText(),/Подлинность данных, включая строки снимка, не проверяется/)
  await load('left',left.file)
  await load('right',repeat.file)
  await expect('equal')
  assert.doesNotMatch(await result.innerText(),revisions)
  assert.doesNotMatch(await result.innerText(),taken)
  await load('right',prefix.file)
  await expect('prefix',prefix.expected.events.length)
  assert.doesNotMatch(await result.locator('.rd-b').innerText(),/Снимок в конце/)
  await load('right',right.file)
  await expect('different',first)
  const sides = async()=>Promise.all(['a','b'].map(s=>result.locator('.rd-'+s+' strong').innerText()))
  assert.match(await result.innerText(),revisions)
  assert.match(await result.innerText(),taken)
  const [a,b] = await sides()
  assert.match(a,/№8 .*Done .*рев. 1/)
  assert.match(b,/№8 .*Failed .*рев. 2/)
  assert.match(await result.innerText(),/По этим данным нельзя установить причину выбора правила/)
  await dialog.locator('.rd-swap').click()
  await expect('different',first)
  assert.deepEqual(await sides(),[b,a])
  const modified = (name,change)=>save(name+'.json',JSON.stringify({...left.expected,...change}))
  // Only the following controls edit a copy of the exported data.
  await load('left',modified('gap',{versions:[{start:0,revision:1},{start:first,revision:null}]}))
  await expect('equal')
  assert.match(await result.locator('.rd-a strong').innerText(),/без привязки/)
  assert.match(await result.innerText(),revisions)
  assert.doesNotMatch(await result.innerText(),taken)
  await load('left',modified('taken',{taken:['Wait#2','end:Done#1']}))
  await result.getByText(taken).waitFor()
  await expect('equal')
  assert.doesNotMatch(await result.innerText(),revisions)
  await load('left',modified('keyorder',{versions:[{revision:1,start:0}]}))
  await expect('equal')
  assert.doesNotMatch(await result.innerText(),revisions)
  const reordered = structuredClone(left.expected.events)
  // Two entries at step 3 have the same state but different codes.
  assert.equal(reordered[3].step,reordered[4].step)
  assert.equal(reordered[3].state,reordered[4].state)
  ;[reordered[3],reordered[4]] = [reordered[4],reordered[3]]
  await load('left',modified('reordered',{events:reordered}))
  await expect('different',3)
  const steps = structuredClone(left.expected.events)
  steps[2].step = 1
  await load('left',modified('step',{events:steps}))
  await expect('different',2)
  await load('left',modified('other',{machine:'Other'}))
  await expect('incompatible')
  await load('left',modified('invalid',{events:[{step:-1,code:'PRIVATE_MARKER'}]}))
  await expect('invalid')
  assert.doesNotMatch(await result.innerText(),/PRIVATE_MARKER|Done|Failed/)
  await page.keyboard.press('Escape')
  await dialog.waitFor({state:'hidden'})
  await page.locator('.rd-open:focus').waitFor()
  await page.locator('.rd-open').click()
  await expect('empty')
  assert.deepEqual(errors,[])
}
let browser
try {
  const runs = histories()
  console.log('PASS real CLI runs, first difference at event',runs.first+1)
  browser = await chromium.launch({executablePath:process.env.CHROMIUM})
  for (const width of [360,1360]) {
    const page = await browser.newPage({viewport:{width,height:900}})
    try {
      await check(page,runs)
      console.log('PASS',width,'exports, repeat, prefix, difference, swap, gap, order, step, incompatible, invalid')
    } finally { await page.close() }
  }
} finally {
  await browser?.close()
  rmSync(root,{recursive:true,force:true})
}
