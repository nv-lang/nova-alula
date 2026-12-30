// Observation v1 dashboard. Fills the NovaUI markup and creates the rest of the DOM itself:
// main#obs, nav#projects, section#content, span#connection, h1#project, button#refresh.
export const POLL_SECONDS = 15
export const TABS = [['overview', 'Обзор'], ['execution', 'Исполнение'], ['history', 'История'], ['diagnosis', 'Диагностика'], ['machines', 'Машины']]
export const STATUS = {
  running: ['Идёт', 'running'], waiting: ['Ожидает', 'waiting'], finished: ['Завершён', 'finished'],
  failed: ['Остановлено', 'failed'], unknown: ['Последний этап', 'unknown'], external: ['Внешняя задача', 'external'],
}
export const MODE = { live: 'Автообновление', snapshot: 'Снимок', manual: 'Внесено вручную' }
export const AVAILABILITY = { fresh: 'доступен', stale: 'устарел', missing: 'недоступен', pending: 'загружается' }

const ID = /^[a-z][a-z0-9_-]{0,47}$/
const isId = value => typeof value === 'string' && ID.test(value)
const isText = value => typeof value === 'string' && Buffer_bytes(value) <= 160 && !/[\p{Cc}/\\]/u.test(value)
function Buffer_bytes(value) {
  let n = 0
  for (const ch of value) n += ch.codePointAt(0) < 128 ? 1 : ch.codePointAt(0) < 2048 ? 2 : ch.codePointAt(0) < 65536 ? 3 : 4
  return n
}
const isCount = value => Number.isInteger(value) && value >= 0 && value <= 2147483647
const isStamp = value => Number.isInteger(value) && value > 0 && value <= 4102444800
const list = value => Array.isArray(value) ? value : []
const obj = value => value !== null && typeof value === 'object' && !Array.isArray(value) ? value : {}
const text = value => isText(value) ? value : ''

// --- contract checks: anything malformed is dropped, never guessed ------------------------------
export function cleanCatalog(body) {
  if (!body || body.version !== 1 || !Array.isArray(body.projects) || body.projects.length === 0) return null
  const seen = new Set()
  const projects = []
  for (const item of body.projects) {
    const row = obj(item)
    if (!isId(row.id) || seen.has(row.id)) continue
    seen.add(row.id)
    projects.push({ id: row.id, name: text(row.name) || row.id })
  }
  return projects.length ? { projects } : null
}

export function cleanProject(body, expected) {
  if (!body || body.version !== 1 || body.project !== expected) return null
  if (!isStamp(body.sampled_at) || !isCount(body.ttl) || body.ttl < 1) return null
  const seen = new Set()
  const scenarios = []
  for (const item of list(body.scenarios)) {
    const row = obj(item)
    if (!isId(row.id) || seen.has(row.id)) continue
    seen.add(row.id)
    scenarios.push({ id: row.id, name: text(row.name) || row.id, machines: cleanMachines(row.machines), runs: cleanRuns(row.runs) })
  }
  return { project: body.project, mode: Object.hasOwn(MODE, body.mode) ? body.mode : 'manual', sampled_at: body.sampled_at, ttl: body.ttl, scenarios }
}

function cleanMachines(items) {
  const seen = new Set(), machines = []
  for (const item of list(items)) {
    const row = obj(item)
    if (!isId(row.id) || seen.has(row.id)) continue
    seen.add(row.id)
    machines.push({ id: row.id, name: text(row.name) || row.id, revision: isCount(row.revision) ? row.revision : 0 })
  }
  return machines
}

function cleanRuns(items) {
  const seen = new Set(), runs = []
  for (const item of list(items)) {
    const row = obj(item)
    if (!isId(row.id) || seen.has(row.id)) continue
    seen.add(row.id)
    const events = []
    let last = 0
    for (const raw of list(row.events)) {
      const event = obj(raw)
      if (!Number.isInteger(event.seq) || event.seq <= last || !isStamp(event.at)) break
      last = event.seq
      events.push({ seq: event.seq, at: event.at, label: text(event.label), state: text(event.state) })
    }
    runs.push({
      id: row.id, label: text(row.label) || row.id, status: Object.hasOwn(STATUS, row.status) ? row.status : 'unknown',
      stage: text(row.stage), detail: text(row.detail), machine: isId(row.machine) ? row.machine : null,
      parent: isId(row.parent) ? row.parent : null, issue: text(row.issue), rule: text(row.rule),
      metrics: list(row.metrics).map(obj).filter(m => text(m.name) && isCount(m.value)).map(m => ({ name: m.name, value: m.value })),
      events,
    })
  }
  return runs
}
const el = (tag, parent, value, cls) => {
  const node = document.createElement(tag)
  if (value) node.textContent = value
  if (cls) node.className = cls
  parent.append(node)
  return node
}
const byId = id => document.getElementById(id)
const nav = byId('projects'), content = byId('content'), connection = byId('connection')
const clock = seconds => new Date(seconds * 1000).toLocaleString('ru-RU', {timeZone:'Europe/Moscow'}) + ' МСК'
let epoch = 0, projects = [], selected = '', tab = 'overview', previous = ''
const sources = new Map()
const freshness = data => {
  if (!data) return 'missing'
  const age = Math.floor(Date.now()/1000) - data.sampled_at
  return age >= 0 && age <= data.ttl ? 'fresh' : 'stale'
}
function link(box, name, href, active) {
  const a = el('a', box, name)
  a.href = href
  if (active) a.setAttribute('aria-current','page')
  return a
}
let lastRoute = null
function draw() {
  const [id, scenarioId, runId, view] = location.hash.slice(1).split('/')
  const item = id ? projects.find(p => p.id === id) : projects[0]
  const key = item?.id
  if (selected !== key || lastRoute !== location.hash) {
    tab = TABS.some(([name])=>name===view) ? view : 'overview'
    selected = key
    lastRoute = location.hash
  }
  const nowFocused = document.activeElement
  const restore = nowFocused?.dataset.focus || nowFocused?.getAttribute('href')
  for (const [index,p] of projects.entries()) {
    const a = nav.children[index]
    a.dataset.availability = sources.has(p.id) ? freshness(sources.get(p.id)) : 'pending'
    if (p === item) a.setAttribute('aria-current','page')
    else a.removeAttribute('aria-current')
    a.title = AVAILABILITY[a.dataset.availability]
  }
  const data = sources.get(key)
  const status = item && !sources.has(key) ? 'pending' : freshness(data)
  byId('project').textContent = item?.name || 'Проект недоступен'
  const info = data ? MODE[data.mode] + ' · ' + (status === 'fresh' ? 'данные источника' : 'данные устарели или часы расходятся') + ' · ' + clock(data.sampled_at)
    : status === 'pending' ? 'Загрузка…' : 'Источник недоступен. Повторите обновление.'
  connection.dataset.freshness = status
  if (connection.textContent !== info) connection.textContent = info
  const signature = JSON.stringify([key, scenarioId, runId, tab, status, data])
  if (previous === signature) return
  previous = signature
  content.replaceChildren()
  if (!data) return
  const statusLabel = run => run.status === 'running' && (status !== 'fresh' || data.mode !== 'live')
    ? 'Выполнялся на момент записи' : STATUS[run.status][0]
  const scenarios = el('nav',content,null,'scenarios')
  scenarios.setAttribute('aria-label','Сценарии')
  const s = scenarioId ? data.scenarios.find(v=>v.id===scenarioId) : data.scenarios[0]
  for (const v of data.scenarios) link(scenarios,v.name,'#'+key+'/'+v.id,v===s)
  if (!s) { el('p',content,'Сценарий недоступен'); return }
  const r = runId ? s.runs.find(v=>v.id===runId) : s.runs[0]
  const base = '#'+key+'/'+s.id+'/'
  const tabs = el('nav',content,null,'tabs')
  tabs.setAttribute('aria-label','Представления')
  for (const [value,name] of TABS) {
    const b = el('button',tabs,name)
    b.dataset.focus = value
    b.setAttribute('aria-pressed',String(tab===value))
    b.onclick = () => {
      if (view) history.replaceState(null,'',base+(runId||'')+'/'+value)
      tab = value
      draw()
      tabsFocus()
    }
  }
  const box = el('section',content,null,'surface')
  if (s.machines.length && tab!=='machines') {
    const browse = link(box,'Схемы и правила переходов · '+s.machines.length,base+(runId||'')+'/machines')
    browse.className = 'graph-link'
  }
  if (tab==='machines') {
    el('h2',box,'Справочные схемы · '+s.machines.length)
    el('p',box,s.machines.length?'Откройте схему для изучения состояний и правил. Отметки исполнения здесь не выводятся.':'Источник передаёт только сводку без схем.')
    const grid = el('div',box,null,'grid')
    for (const m of s.machines) link(grid,m.name+' · r'+m.revision,'/machine/'+key+'/'+s.id+'/'+m.id)
  } else if (tab==='overview') {
    el('h2',box,'Запуски и задачи · '+s.runs.length)
    const grid = el('div',box,null,'grid')
    for (const v of s.runs) {
      const card = link(grid,'',base+v.id+'/execution',v===r)
      card.className = 'run-card'
      el('small',card,statusLabel(v),v.status)
      el('strong',card,v.label)
      el('span',card,v.stage)
      el('span',card,v.detail,'detail')
      if (v.metrics.length) {
        const metrics = el('div',card,null,'metrics')
        for (const m of v.metrics) el('span',metrics,m.name+' · '+m.value)
      }
    }
    if (runId && !r) el('p',box,'Выбранный запуск больше не передаётся.')
    if (r) {
      const open = el('button',box,'Исполнение · '+r.label)
      open.dataset.focus='open'
      open.onclick=()=>{location.hash=base+r.id+'/execution'}
    }
  } else {
    const runs = el('nav',box,null,'runs')
    runs.setAttribute('aria-label','Запуски')
    for (const v of s.runs) link(runs,v.label,base+v.id+'/'+tab,v===r)
    if (!r) el('p',box,'Запуск недоступен')
    else {
      el('h2',box,r.label)
      if (tab==='execution') {
        el('strong',box,[statusLabel(r),r.stage].filter(Boolean).join(' · '))
        el('p',box,r.detail)
        const parent = s.runs.find(v=>v.id===r.parent)
        if (parent) link(box,'Группа · '+parent.label,base+parent.id)
        const m = s.machines.find(v=>v.id===r.machine)
        if (m) link(box,'Схема · '+m.name,'/machine/'+key+'/'+s.id+'/'+m.id)
        for (const metric of r.metrics) el('p',box,metric.name+' · '+metric.value)
      } else if (tab==='history') {
        if (!r.events.length) el('p',box,'Источник не передаёт историю этого запуска.')
        const ordered = el('ol',box)
        for (const e of r.events) el('li',ordered,[clock(e.at), e.label,e.state].filter(Boolean).join(' · '))
      } else {
        if (r.issue) el('p',box,'Проблема · '+r.issue)
        if (r.rule) el('p',box,'Правило источника · '+r.rule)
        if (!r.issue && !r.rule) {
          if (r.stage) el('strong',box,r.stage)
          if (r.detail) el('p',box,r.detail)
          const last = r.events.at(-1)
          if (last) el('p',box,['Последнее событие №'+last.seq,clock(last.at),last.label,last.state].filter(Boolean).join(' · '))
          if (r.metrics.length) {
            const facts = el('div',box,null,'metrics')
            for (const metric of r.metrics) el('span',facts,metric.name+' · '+metric.value)
          }
          el('p',box,'Причина не указана. Источник не передал правило или пояснение.','detail')
        }
      }
    }
  }
  if (restore) Array.from(content.querySelectorAll('button,a')).find(n=>(n.dataset.focus || n.getAttribute('href'))===restore)?.focus({preventScroll:true})
}
function tabsFocus() { content.querySelector('[aria-pressed=true]')?.focus() }
async function read(path) {
  try {
    const response = await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(6000)})
    return response.ok ? await response.json() : null
  } catch { return null }
}
async function poll() {
  const ticket = ++epoch
  const catalog = cleanCatalog(await read('/catalog'))
  if (ticket !== epoch) return
  const next = catalog?.projects || []
  if (JSON.stringify(projects)!==JSON.stringify(next)) {
    projects = next
    sources.clear()
    nav.replaceChildren()
    for (const p of projects) link(nav,p.name,'#'+p.id)
  }
  draw()
  let offset = 0
  async function load() {
    while (ticket===epoch && offset<projects.length) {
      const p = projects[offset++]
      const value = await read('/observe/'+p.id)
      if (ticket !== epoch) return
      sources.set(p.id,cleanProject(value,p.id))
      draw()
    }
  }
  await Promise.all(Array.from({length:4},load))
}
byId('refresh').onclick = poll
window.addEventListener('hashchange',event=>{
  // A tab change replaces the view in history but keeps the same run.
  const before = new URL(event.oldURL).hash.split('/')
  if (before.length === 4 && TABS.some(([name])=>name===before[3])) before[3] = 'execution'
  const cardHash = before.join('/')
  draw()
  const originCard = Array.from(content.querySelectorAll('.run-card')).find(a=>a.hash===cardHash)
  if (originCard) originCard.focus()
  else if (location.hash.split('/').length===4) tabsFocus()
  poll()
})
setInterval(poll,POLL_SECONDS*1000)
setInterval(() => {
  const expired = projects.some(({id},index) =>
    sources.has(id) && freshness(sources.get(id)) !== nav.children[index].dataset.availability)
  if (expired) draw()
},1000)
poll()
