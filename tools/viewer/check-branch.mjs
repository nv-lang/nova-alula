import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {openBrowser} from './browser.mjs'

const [cli, viewer] = process.argv.slice(2).map(p => resolve(p))
const root = mkdtempSync(join(tmpdir(), 'branch-check-'))
let browser
try {
  const cases = join(root, 'cases.json')
  const file = join(root, 'branch.html')
  const machine = 'examples/retry.alula.json'
  const args = ['tools/viewer/simulate.mjs', cli, viewer, machine, cases]
  const answer = {title:'Answer </script><b>escaped</b>',events:[
    {kind:'answered',name:'answer',request:'agent-1',input:'PRIVATE_REPLY'}
  ]}
  // Case 0 and case 2 are the same run, case 1 shares only its first step.
  writeFileSync(cases,JSON.stringify([{title:'Start'},answer,{title:'Start again'}]))
  const html = execFileSync(process.execPath,args,{encoding:'utf8'})
  assert.ok(!html.includes('PRIVATE_REPLY') && !html.includes('<b>escaped</b>'))
  console.log('PASS real cases, redaction')
  if (process.env.CHROMIUM) {
    writeFileSync(file,html)
    browser = await openBrowser(process.env.CHROMIUM)
    const {call,visit,evaluate} = browser
    const q = s => "document.querySelector("+JSON.stringify(s)+")"
    const has = s => evaluate('!!'+q(s)+' && !'+q(s)+'.disabled')
    const count = s => evaluate('document.querySelectorAll('+JSON.stringify(s)+').length')
    const click = s => evaluate(q(s)+".click()")
    const kind = () => evaluate(q('.branch-result')+'.dataset.kind')
    const index = () => evaluate(q('.branch-result')+'.dataset.index')
    const cursor = () => evaluate("document.querySelectorAll('.branch-position').length===1?document.querySelector('.branch-position').dataset.index:null")
    const pick = async (s,value) => {
      await evaluate(q(s)+".value="+JSON.stringify(value)+";"+q(s)+".dispatchEvent(new Event('change',{bubbles:true}))")
    }
    const fits = async () => {
      assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'),true,'page overflow')
      assert.equal(await evaluate('Array.from(document.querySelectorAll(".branch-side")).every(e=>e.scrollWidth<=e.clientWidth+1 && e.innerText.trim())'),true,'side overflow or empty')
    }
    for (const width of [360,1360]) {
      await call('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:false})
      await visit(pathToFileURL(file).href+"?width="+width)
      assert.equal(await evaluate("document.querySelectorAll('.sim-buttons button').length"),3)
      // Default A=0, B=1: Start is a prefix of Answer.
      assert.equal(await evaluate("document.querySelectorAll('select.branch-b').length"),1)
      assert.equal(await evaluate(q('select.branch-b')+'.value'),'1')
      assert.equal(await cursor(),'0')
      assert.equal(await kind(),'prefix')
      assert.equal(await index(),'1')
      assert.equal(await evaluate("document.querySelectorAll('.branch-side').length"),2)
      assert.equal(await has('.branch-prev'),false)
      await fits()
      // One shared cursor: step 0 exists on both sides.
      assert.equal(await count('.branch-side button.branch-show'),2)
      await click('.branch-next')
      assert.equal(await cursor(),'1')
      assert.equal(await has('.branch-next'),false)
      assert.equal(await count('.branch-side[data-side=a] button.branch-show'),0)
      assert.equal(await count('.branch-side[data-side=b] button.branch-show'),1)
      await click('.branch-side[data-side=b] .branch-rule')
      assert.equal(await evaluate(q('.edge-summary small')+'.textContent'),'Правило Ask#1')
      assert.equal(await evaluate("document.activeElement.matches('.edge-summary h2')"),true)
      await fits()
      await click('.branch-prev')
      assert.equal(await cursor(),'0')
      assert.equal(await has('.branch-prev'),false)
      // To the divergence and back by the keyboard-reachable controls.
      await evaluate(q('.branch-first')+'.focus()')
      await click('.branch-first')
      assert.equal(await cursor(),'1')
      assert.equal(await has('.branch-prev'),true)
      await fits()
      await click('.branch-prev')
      assert.equal(await cursor(),'0')
      await click('.branch-first')
      await click('.branch-first')
      assert.equal(await cursor(),'1')
      // Swap keeps the verdict and the cursor, focus stays on the control.
      await evaluate(q('.branch-swap')+'.focus()')
      await click('.branch-swap')
      assert.equal(await evaluate(q('select.branch-b')+'.value'),'0')
      assert.equal(await kind(),'prefix')
      assert.equal(await index(),'1')
      assert.equal(await cursor(),'1')
      assert.equal(await count('.branch-side[data-side=a] button.branch-show'),1)
      assert.equal(await count('.branch-side[data-side=b] button.branch-show'),0)
      assert.equal(await evaluate('document.activeElement.classList.contains("branch-swap")'),true)
      await fits()
      await click('.branch-swap')
      assert.equal(await evaluate(q('select.branch-b')+'.value'),'1')
      // Same run twice: Start vs Start again, chosen from both controls.
      await pick('select.branch-b','2')
      assert.equal(await kind(),'equal')
      assert.equal(await index(),'1')
      assert.equal(await cursor(),'0')
      await click('.sim-buttons button:last-child')
      assert.equal(await kind(),'equal')
      assert.equal(await index(),'1')
      await pick('select.branch-b','0')
      assert.equal(await kind(),'equal')
      assert.equal(await index(),'1')
      assert.equal(await has('.branch-first'),false)
      assert.equal(await has('.branch-next'),false)
      assert.equal(await has('.branch-prev'),false)
      assert.equal(await count('.branch-side button.branch-show'),2)
      await fits()
      assert.equal(await count('.branch-option'),1)
      await click('.branch-option')
      assert.equal(await cursor(),'1')
      assert.equal(await kind(),'prefix')
      assert.equal(await evaluate(q('select.branch-b')+'.value'),'1')
      assert.equal(await evaluate('document.activeElement.matches(".branch-position")'),true)
      assert.equal(await count('.branch-option'),0)
      // Selecting A from the buttons, B by index, on the result of the swap.
      await click('.sim-buttons button:first-child')
      await pick('select.branch-b','1')
      assert.equal(await kind(),'prefix')
      assert.equal(await index(),'1')
      assert.equal(await cursor(),'0')
      await click('.branch-next')
      assert.equal(await evaluate("document.body.innerText.includes('PRIVATE_REPLY')"),false)
      assert.equal(await evaluate("document.body.innerHTML.includes('<b>escaped</b>')"),false)
      assert.equal(await evaluate("Array.from(document.querySelectorAll('.branch-swap,.branch-first,.branch-next,.branch-prev,button.branch-show,select.branch-b')).every(e=>e.tabIndex>=0 && (e.matches('.branch-next') ? e.disabled : !e.disabled))"),true)
      await fits()
    }
    console.log('PASS 360/1360, prefix, equal, swap, shared cursor, focus, secrets and no overflow')
  }
} finally {
  await browser?.close()
  rmSync(root,{recursive:true,force:true})
}
