// From repository root: node tools/viewer/check-navigation.mjs tools/viewer/viewer
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {readFileSync} from 'node:fs'

const file = 'examples/batch.alula.json'
const tree = JSON.parse(readFileSync(file, 'utf8'))
const html = execFileSync(process.argv[2], [file], {encoding:'utf8', maxBuffer:16*1024*1024})
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')

// A selected edge may be longer than the viewport. Test the actual hit target.
function inspectTips() {
  const view = document.querySelector('.canvas > div')
  const box = view.getBoundingClientRect()
  const x = box.left + view.clientLeft
  const y = box.top + view.clientTop
  return [...document.querySelectorAll('.canvas .nova-graph [data-kind=edge]')].map(edge => {
    const tip = edge.querySelector('polygon')
    const r = tip.getBoundingClientRect()
    const p = new DOMPoint(-7, 0).matrixTransform(tip.getScreenCTM())
    return {
      id:edge.dataset.id,
      selected:edge.getAttribute('aria-pressed') === 'true',
      hit:document.elementFromPoint(p.x,p.y)?.closest('[data-kind]') === edge,
      margin:Math.min(r.left-x, x+view.clientWidth-r.right, r.top-y, y+view.clientHeight-r.bottom)
    }
  })
}

async function check(page, horizontal, mode) {
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.setDefaultTimeout(4000)
  await page.route('**/*', route => route.abort())
  await page.setContent(html)
  await page.evaluate(() => document.fonts.ready)
  const bounds = page.viewportSize()
  for (const width of [bounds.width, 860, bounds.width]) {
    await page.setViewportSize({ ...bounds, width })
    const size = await page.evaluate(async () => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      const view = document.querySelector('.canvas > div')
      return [view.scrollWidth, view.clientWidth, view.offsetHeight - view.clientHeight]
    })
    assert.equal(size[2], 0, 'unexpected scrollbar at ' + width)
    assert.equal(size[0], size[1], 'vertical graph overflows at ' + width)
  }
  const rotate = page.locator('.orientation')
  if (horizontal) await rotate.click()
  await page.locator(mode).click()
  await page.locator('.fit-width').click()
  for (let n=0; n<3; n++) await page.locator('.closer').click()
  const tips = await page.evaluate(inspectTips)
  const target = tips.sort((a,b) => a.margin-b.margin)
    .find(t => tips.filter(other => other.id.includes(t.id)).length === 1)
  assert.ok(target?.margin < -12, 'expected an offscreen arrow')
  const [from,n] = target.id.split('#')
  const row = tree.states.find(s => s.name === from).rows.find(r => r.n === Number(n))
  const to = row.to === '@same' ? from : row.to
  const search = page.locator('.nova-graph-search input')
  await search.fill(target.id)
  await search.press('Enter')
  for (let turn=0; turn<3; turn++) {
    if (turn) await rotate.click()
    await page.locator('.canvas > div').first().scrollIntoViewIfNeeded()
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
    const tip = (await page.evaluate(inspectTips)).find(t => t.id === target.id)
    assert.deepEqual(errors, [])
    assert.ok(tip?.selected && tip.hit && tip.margin >= -1, JSON.stringify({turn,tip}))
    assert.equal(await page.locator('.edge-summary small').innerText(), 'Правило ' + target.id)
    assert.equal(await page.locator('.edge-summary h2').innerText(), from + ' → ' + to)
  }
}

const browser = await chromium.launch({
  executablePath:process.env.CHROMIUM,
  ignoreDefaultArgs:['--hide-scrollbars'],
  args:['--disable-features=OverlayScrollbar']
})
try {
  for (const width of [360,1360]) for (const horizontal of [false,true]) {
    for (const mode of ['.edges-near','.edges-all']) {
      const page = await browser.newPage({viewport:{width,height:900}, reducedMotion:'reduce'})
      try {
        await check(page, horizontal, mode)
        console.log('PASS',width,horizontal ? 'horizontal' : 'vertical',mode)
      } finally {
        await page.close()
      }
    }
  }
} finally {
  await browser.close()
}
