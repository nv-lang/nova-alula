import {execFileSync} from 'node:child_process'
import {strict as assert} from 'node:assert'
import {readFileSync, mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {exactPlaces} from './export-source.mjs'

const [helper,viewer] = process.argv.slice(2)
const tree = {states:[{rows:[{}]}]}
const sample = Buffer.from('### Library\n- File: library.md\n| event |')
const prefix = '$.states[0].rows[0]\t'
assert.deepEqual(exactPlaces([prefix+'2'],tree,sample),[])
assert.deepEqual(exactPlaces([prefix+'3',prefix+'3'],tree,sample),[])
assert.deepEqual(exactPlaces(['$.states[0]\t3'],tree,sample),[])
assert.deepEqual(exactPlaces([prefix+'3'],tree,sample),[[0,0,3]])
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser = await chromium.launch({executablePath:process.env.CHROMIUM})
const dir = mkdtempSync(join(tmpdir(),'source-check-'))
try {
  const page = await browser.newPage()
  page.setDefaultTimeout(3000)
  const requests = []
  page.on('request',r=>{if (!r.url().startsWith('file:')) requests.push(r.url())})
  const md = join(dir,'private-never-export.alula.md')
  const output = join(dir,'offline.html')
  const generate = (name, doc=md) => execFileSync(process.execPath,[
    'tools/viewer/export-source.mjs',helper,viewer,doc,'examples/'+name+'.alula.json',
    'examples/registry.md','examples/journal.md'
  ],{encoding:'utf8',stdio:['ignore','pipe','pipe']})
  const raw = readFileSync('examples/retry.alula.md','utf8').replaceAll('\r\n','\n')
  for (const name of ['batch','callee','caller','echo','fan','keeper','pausable','retry','router','verdict']) {
    const deps = ['libs/pause.alula.md','libs/pause.en.alula.md']
    if (['batch','caller','fan'].includes(name)) deps.push('callee.alula.md')
    const result = execFileSync(process.execPath,['tools/viewer/export-source.mjs',helper,viewer,
      'examples/'+name+'.alula.md','examples/'+name+'.alula.json','examples/registry.md','examples/journal.md',
      ...deps.flatMap(key=>[key,'examples/'+key])], {encoding:'utf8'})
    assert.ok(result.includes('const verifiedDocument='))
  }
  for (const width of [360,1360]) {
    const shift = width===360 ? 2 : 0
    const source = (shift ? raw.replace('## States','Юникод ё 🧪\n\n## States') : raw).replaceAll('\n',width===360?'\r\n':'\n')
    writeFileSync(md,source)
    assert.throws(()=>generate('batch'))
    const html = generate('retry')
    assert.ok(!html.includes('the question') && !html.includes(dir) && !html.includes('private-never-export'))
    writeFileSync(output,html)
    await page.setViewportSize({width,height:900})
    await page.goto(pathToFileURL(output).href)
    for (const [id,line] of [['Ask#1',43],['Review#1',52]]) {
      await page.locator('.canvas [data-kind=edge][data-id="'+id+'"]').press('Enter')
      await page.locator('.route-source summary').click()
      const input = page.locator('.route-source input')
      writeFileSync(md,shift ? source.replace('ё','е') : source+'\nЧужой текст')
      await input.setInputFiles(md)
      await page.waitForFunction(()=>document.querySelector('.source-result').textContent.includes('отличается'))
      assert.equal(await page.locator('dialog[open]').count(),0)
      writeFileSync(md,source)
      await input.setInputFiles(md)
      const row = page.locator('dialog[open] [data-line][aria-current=true]')
      await row.waitFor()
      assert.equal(await row.getAttribute('data-line'),String(line+shift))
      await page.keyboard.press('Escape')
      await page.locator('dialog[open]').waitFor({state:'hidden'})
    }
    console.log('PASS',width,'exact lines, mismatch, retry')
  }
  assert.deepEqual(requests,[])
} finally {
  await browser.close()
  rmSync(dir,{recursive:true,force:true})
}
