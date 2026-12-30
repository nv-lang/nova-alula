import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser = await chromium.launch({executablePath:process.env.CHROMIUM})
try {
  const page = await browser.newPage()
  await page.setContent('<section class="diagram"><div id="host" style="width:640px;height:420px"></div></section>')
  await page.addStyleTag({path:'tools/viewer/src/screen.css'})
  const client = readFileSync('tools/viewer/src/graph.js','utf8')
  await page.addScriptTag({type:'module',content:client + `
    mountGraph(document.querySelector('#host'), {
      nodes:[{id:'A',active:true},{id:'B'}],
      edges:[{from:'A',to:'B',id:'A#1',active:true}]
    }, {direction:'vertical',wheel:'scroll',minimap:true})
  `})
  await page.locator('[data-mini-node-id="A"]').waitFor()
  const colors = () => page.evaluate(() => {
    const node = document.querySelector('[data-mini-node-id="A"]')
    const edge = document.querySelector('[data-mini-edge-id="A#1"]')
    return [getComputedStyle(node).fill, getComputedStyle(edge).stroke]
  })
  const green = 'rgb(8, 114, 75)'
  const purple = 'rgb(104, 45, 179)'
  assert.deepEqual(await colors(), [green,green])
  for (const [kind,id,expected] of [
    ['node','A',[purple,green]],
    ['edge','A#1',[green,purple]],
    ['node','B',[green,green]]
  ]) {
    await page.locator(`[data-kind="${kind}"][data-id="${id}"]`).press('Enter')
    assert.deepEqual(await colors(), expected)
    assert.equal(await page.locator('.nova-graph-minimap [aria-pressed]').count(), 0)
  }
  console.log('PASS minimap active and selected colors')
} finally {
  await browser.close()
}
