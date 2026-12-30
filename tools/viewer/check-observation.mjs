// Linux. Synthetic fixtures only: node check-observation.mjs VIEWER PORT
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {createHash} from 'node:crypto'
import {mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'

const [binary, portText] = process.argv.slice(2, 4)
assert.ok(binary && Number(portText) > 0, 'usage: check-observation.mjs VIEWER PORT')
const port = Number(portText)
const origin = 'http://127.0.0.1:' + port
const root = mkdtempSync(join(tmpdir(), 'observation195-'))
const dir = join(root, 'dir')
const index = join(dir, 'index.json')
const alpha = join(dir, 'alpha.json')
const beta = join(dir, 'beta.json')
const catalog = {version: 1, projects: [{id: 'alpha', name: 'Sample Alpha'}, {id: 'beta', name: 'Beta'}]}

function source(project, scenario, machine, run) {
  return {version: 1, project, mode: 'live', sampled_at: 1798618375, ttl: 45, scenarios: [
    {id: scenario, name: 'Scenario', machines: [{id: machine, name: 'Machine', revision: 2}], runs: [
      {id: run, label: 'Run', status: 'waiting', stage: 'collect', detail: 'Waiting', metrics: [
        {name: 'Queued', value: 12}], events: [{seq: 1, label: 'Collect', at: 1798618360}]}]}]}
}
const good = source('alpha', 'review', 'audit', 'r1')
const goodBeta = source('beta', 'build', 'ci', 'b1')
const json = file => JSON.stringify(file === alpha ? good : goodBeta)

async function get(route, method = 'GET') {
  const r = await fetch(origin + route, {method, signal: AbortSignal.timeout(8000)})
  const text = await r.text()
  const exposed = [dir, root, tmpdir()].some(p => text.includes(p) || JSON.stringify([...r.headers]).includes(p))
  assert.equal(exposed, false, 'path exposed by ' + route)
  return {status: r.status, text, type: r.headers.get('content-type') || '', body: tryJson(text)}
}
const tryJson = text => {try {return JSON.parse(text)} catch {return undefined}}
async function observe(id) {
  const r = await get('/observe/' + id)
  assert.match(r.type, /json/)
  return r
}
async function catalogOf() {
  const r = await get('/catalog')
  assert.match(r.type, /json/)
  return r
}
const nullBody = r => assert.equal(r.text, 'null', 'expected null, got ' + r.text.slice(0, 200))

// With times: any write by the viewer. Without: names and contents only.
function snapshot(folder, times) {
  const out = []
  const walk = (p, rel) => {
    for (const name of readdirSync(p).sort()) {
      const full = join(p, name), key = rel + name, st = statSync(full, {bigint: true})
      if (st.isDirectory()) {out.push(key + '/'); walk(full, key + '/')} else
        out.push([key, st.size, ...(times ? [st.mtimeMs, st.ctimeMs, st.mode] : []),
          createHash('sha256').update(readFileSync(full)).digest('hex').slice(0, 16)].join(' '))
    }
  }
  walk(folder, '')
  return out.join('\n')
}
async function quiet(requests) {
  const before = snapshot(root, true)
  const replies = []
  for (let i=0; i<requests.length; i+=4) replies.push(...await Promise.all(requests.slice(i,i+4).map(f=>f())))
  assert.equal(snapshot(root, true), before, 'viewer touched the filesystem')
  return replies
}

async function untilReady() {
  for (let i = 0; i < 100; ++i) {
    if (server.exitCode !== null) throw Error('viewer exited: ' + server.exitCode)
    try {return await get('/')} catch {await wait(100)}
  }
  throw Error('viewer not ready on ' + origin)
}

let server, failed = false, log = ''
try {
  mkdirSync(dir)
  writeFileSync(index, JSON.stringify(catalog))
  writeFileSync(alpha, json(alpha))
  writeFileSync(beta, json(beta))
  writeFileSync(join(root, 'secret-sibling.json'), '{"token":"SECRET_SIBLING"}')
  const untouched = snapshot(root, false)
  const args = [dir, '--observe', String(port)]
  // A script without a shebang still runs when handed to this Node.
  const exec = readFileSync(binary).subarray(0, 2).toString() === '#!' || !/\.(m|c)?js$/.test(binary)
  server = spawn(exec ? resolve(binary) : process.execPath, exec ? args : [resolve(binary), ...args], {cwd: root, stdio: ['ignore', 'pipe', 'pipe']})
  server.stderr.on('data', d => {log += d})
  server.stdout.on('data', d => {log += d})
  await untilReady()

  // GET / is a page, loopback only, no source material.
  const page = await get('/')
  assert.equal(page.status, 200)
  assert.match(page.type, /html/)
  assert.match(page.text, /<html|<!doctype/i)
  for (const secret of ['SECRET_', 'Sample', '/tmp', root, 'index.json', 'alpha.json', 'sampled_at":1798618375'])
    assert.equal(page.text.includes(secret), false, 'page leaks ' + secret)
  assert.equal(log.includes(dir), false, 'log prints the source path')

  // Catalog and project sources come back sanitized, extra fields dropped everywhere.
  const clean = {...good, scenarios: [{id: 'review', name: 'Review', machines: [{id: 'audit', name: 'Audit', revision: 2}],
    runs: [{id: 'r1', label: 'Review 1', status: 'waiting', stage: 'collect', detail: 'Waiting',
      metrics: [{name: 'Queued', value: 12}], events: [{seq: 1, label: 'Collect', at: 1798618360}]}]}]}
  const noisy = {...clean, token: 'SECRET_TOP', path: '/etc/passwd', url: 'http://169.254.1.1/',
    scenarios: [{...clean.scenarios[0], owner: 'SECRET_SCENARIO', machines: [{...clean.scenarios[0].machines[0], host: 'SECRET_MACHINE', ip: '10.0.0.1'}],
      runs: [{...clean.scenarios[0].runs[0], token: 'SECRET_RUN', metrics: [{...clean.scenarios[0].runs[0].metrics[0], unit: 'SECRET_METRIC'}],
        events: [{...clean.scenarios[0].runs[0].events[0], raw: 'SECRET_EVENT'}]}]}]}
  writeFileSync(alpha, JSON.stringify(noisy))
  writeFileSync(index, JSON.stringify({...catalog, path: 'SECRET_CATALOG_PATH',
    projects: catalog.projects.map(p => ({...p, dir: 'SECRET_PROJECT_DIR'}))}))
  const [a, b, c] = await quiet([() => catalogOf(), () => observe('alpha'), () => observe('beta')])
  assert.deepEqual([a.status, b.status, c.status], [200, 200, 200])
  assert.deepEqual(a.body, catalog)
  assert.deepEqual(b.body, clean)
  assert.deepEqual(c.body, goodBeta)
  for (const r of [a, b, c]) assert.equal(/SECRET_|passwd|169\.254|10\.0\.0\.1/.test(r.text), false, 'extra field leaked')
  writeFileSync(alpha, json(alpha))
  writeFileSync(index, JSON.stringify(catalog))

  // Optional fields survive, boundaries of every range.
  const edge = {version: 1, project: 'alpha', mode: 'manual', sampled_at: 4102444800, ttl: 86400, scenarios: [
    {id: 's_1', name: 'é'.repeat(80), machines: [], runs: []}, {id: 's-2', name: 'Two', machines: [{id: 'm', name: 'M', revision: 2147483647}], runs: [
      {id: 'r', label: 'L', status: 'external', stage: '', detail: '', machine: 'm', issue: 'i', rule: 'Wait#1',
        metrics: [{name: 'A', value: 0}, {name: 'B', value: 2147483647}], events: [{seq: 1, label: 'E', at: 1, state: 'open'}, {seq: 2, label: 'F', at: 4102444800}]},
      {id: 'child', label: 'C', status: 'unknown', stage: 'st', detail: 'de', parent: 'r',
        metrics: [], events: []}]}]}
  const edgeClean = edge
  writeFileSync(alpha, JSON.stringify(edge))
  for (const r of await quiet([() => observe('alpha'), () => observe('alpha'), () => observe('alpha')])) {
    assert.equal(r.status, 200)
    assert.deepEqual(r.body, edgeClean)
  }
  const empty = {version: 1, project: 'alpha', mode: 'snapshot', sampled_at: 1, ttl: 1, scenarios: []}
  writeFileSync(alpha, JSON.stringify(empty))
  assert.deepEqual((await observe('alpha')).body, empty)
  for (const mode of ['live', 'snapshot', 'manual']) for (const status of ['running', 'waiting', 'finished', 'failed', 'unknown', 'external']) {
    const doc = source('alpha', 'review', 'audit', 'r1')
    doc.mode = mode; doc.scenarios[0].runs[0].status = status
    writeFileSync(alpha, JSON.stringify(doc))
    assert.deepEqual((await observe('alpha')).body, doc, mode + ' ' + status)
  }

  // Stale and future samples are returned as they are; the caller compares time.
  for (const sampled_at of [1, 1798618375, 4102444800]) {
    writeFileSync(alpha, JSON.stringify({...good, sampled_at}))
    const r = await observe('alpha')
    assert.equal(r.status, 200)
    assert.equal(r.body.sampled_at, sampled_at)
  }

  // Invalid sources: 200 null.
  const bad = [
    ['raw', '{'], ['raw', ''], ['raw', 'null'], ['raw', '[]'], ['raw', '"x"'], ['raw', '{"version":1,"project":"alpha",}'],
    ['version', d => {d.version = 2}], ['version', d => {d.version = '1'}], ['version', d => {delete d.version}],
    ['project', d => {d.project = 'beta'}], ['project', d => {delete d.project}],
    ['mode', d => {d.mode = 'Live'}], ['mode', d => {delete d.mode}],
    ['sampled_at', d => {d.sampled_at = 0}], ['sampled_at', d => {d.sampled_at = -1}], ['sampled_at', d => {d.sampled_at = 1.5}],
    ['sampled_at', d => {d.sampled_at = '1798618375'}], ['sampled_at', d => {d.sampled_at = 4102444801}], ['sampled_at', d => {delete d.sampled_at}],
    ['ttl', d => {d.ttl = 0}], ['ttl', d => {d.ttl = 86401}], ['ttl', d => {d.ttl = 45.5}], ['ttl', d => {d.ttl = '45'}], ['ttl', d => {delete d.ttl}],
    ['scenarios', d => {delete d.scenarios}], ['scenarios', d => {d.scenarios = {}}], ['scenarios', d => {d.scenarios = null}],
    ['scenario id', d => {d.scenarios[0].id = 'Review'}], ['scenario id', d => {d.scenarios[0].id = '1s'}], ['scenario id', d => {d.scenarios[0].id = ''}],
    ['scenario id', d => {d.scenarios[0].id = 'a'.repeat(49)}],
    ['scenario id', d => {delete d.scenarios[0].id}],
    ['scenario duplicate', d => {d.scenarios.push({...d.scenarios[0]})}],
    ['scenario name', d => {d.scenarios[0].name = '<b>x</b>'}], ['scenario name', d => {d.scenarios[0].name = 'a/b'}],
    ['scenario name', d => {d.scenarios[0].name = 'a\\b'}], ['scenario name', d => {d.scenarios[0].name = 'a\nb'}], ['scenario name', d => {d.scenarios[0].name = 'a\u0000b'}],
    ['scenario name', d => {d.scenarios[0].name = 'é'.repeat(81)}], ['scenario name', d => {d.scenarios[0].name = 5}], ['scenario name', d => {delete d.scenarios[0].name}],
    ['machines', d => {delete d.scenarios[0].machines}], ['runs', d => {delete d.scenarios[0].runs}],
    ['machine id', d => {d.scenarios[0].machines[0].id = 'Audit'}], ['machine duplicate', d => {d.scenarios[0].machines.push({id: 'audit', name: 'B', revision: 1})}],
    ['machine revision', d => {d.scenarios[0].machines[0].revision = -1}], ['machine revision', d => {d.scenarios[0].machines[0].revision = 2147483648}],
    ['machine revision', d => {d.scenarios[0].machines[0].revision = 1.5}], ['machine revision', d => {delete d.scenarios[0].machines[0].revision}],
    ['machine name', d => {d.scenarios[0].machines[0].name = '<i>'}],
    ['run id', d => {d.scenarios[0].runs[0].id = 'R1'}], ['run duplicate', d => {d.scenarios[0].runs.push({...d.scenarios[0].runs[0]})}],
    ['status', d => {d.scenarios[0].runs[0].status = 'done'}], ['status', d => {delete d.scenarios[0].runs[0].status}],
    ['label', d => {d.scenarios[0].runs[0].label = 'x'.repeat(161)}], ['label', d => {d.scenarios[0].runs[0].label = '<script>'}],
    ['label', d => {d.scenarios[0].runs[0].label = 'Wait#1/2'}], ['label', d => {d.scenarios[0].runs[0].label = 'a\tb'}], ['label', d => {delete d.scenarios[0].runs[0].label}],
    ['stage', d => {d.scenarios[0].runs[0].stage = 3}], ['detail', d => {d.scenarios[0].runs[0].detail = null}],
    ['metrics', d => {delete d.scenarios[0].runs[0].metrics}], ['events', d => {delete d.scenarios[0].runs[0].events}],
    ['metric value', d => {d.scenarios[0].runs[0].metrics[0].value = -1}], ['metric value', d => {d.scenarios[0].runs[0].metrics[0].value = 2147483648}],
    ['metric value', d => {d.scenarios[0].runs[0].metrics[0].value = 1.5}], ['metric value', d => {d.scenarios[0].runs[0].metrics[0].value = '12'}],
    ['metric value', d => {delete d.scenarios[0].runs[0].metrics[0].value}],
    ['metric name', d => {d.scenarios[0].runs[0].metrics[0].name = '<b>'}], ['metric name', d => {delete d.scenarios[0].runs[0].metrics[0].name}],
    ['seq', d => {d.scenarios[0].runs[0].events = [{seq: 0, label: 'A', at: 1}]}],
    ['seq', d => {d.scenarios[0].runs[0].events = [{seq: 1, label: 'A', at: 1}, {seq: 1, label: 'B', at: 2}]}],
    ['seq', d => {d.scenarios[0].runs[0].events = [{seq: 2, label: 'A', at: 1}, {seq: 1, label: 'B', at: 2}]}],
    ['seq', d => {d.scenarios[0].runs[0].events = [{seq: 1.5, label: 'A', at: 1}]}], ['seq', d => {delete d.scenarios[0].runs[0].events[0].seq}],
    ['at', d => {d.scenarios[0].runs[0].events[0].at = 4102444801}], ['at', d => {d.scenarios[0].runs[0].events[0].at = -1}],
    ['at', d => {delete d.scenarios[0].runs[0].events[0].at}],
    ['event label', d => {d.scenarios[0].runs[0].events[0].label = '<u>'}], ['event label', d => {delete d.scenarios[0].runs[0].events[0].label}],
    ['state', d => {d.scenarios[0].runs[0].events[0].state = '<b>'}],
    ['run.machine', d => {d.scenarios[0].runs[0].machine = 'nope'}], ['run.machine', d => {d.scenarios[0].runs[0].machine = 'Audit'}],
    ['run.issue', d => {d.scenarios[0].runs[0].issue = 'x'.repeat(161)}], ['run.issue', d => {d.scenarios[0].runs[0].issue = '<a href="x">y</a>'}],
    ['run.rule', d => {d.scenarios[0].runs[0].rule = 'a/b'}],
    ['parent self', d => {d.scenarios[0].runs[0].parent = 'r1'}], ['parent missing', d => {d.scenarios[0].runs[0].parent = 'nope'}],
    ['parent bad id', d => {d.scenarios[0].runs[0].parent = 'R1'}],
  ]
  for (const cp of [0x85,0x61c,0x200f,0x2028,0x202e,0x2066,0x2069]) bad.push(['control '+cp,d=>{d.scenarios[0].name='A'+String.fromCodePoint(cp)+'B'}])
  const twoRuns = f => d => {
    d.scenarios[0].runs.push({id: 'r2', label: 'Child', status: 'running', stage: '', detail: '', parent: 'r1', metrics: [], events: []})
    f(d)
  }
  bad.push(
    ['parent chain', twoRuns(d => {d.scenarios[0].runs.push({id: 'r3', label: 'G', status: 'running', stage: '', detail: '', parent: 'r2', metrics: [], events: []})})],
    ['parent cycle', twoRuns(d => {d.scenarios[0].runs[0].parent = 'r2'})],
    ['parent other scenario', twoRuns(d => {d.scenarios.push({id: 'other', name: 'O', machines: [], runs: [{id: 'r3', label: 'H', status: 'running', stage: '', detail: '', parent: 'r1', metrics: [], events: []}]})})],
    ['duplicate scenario', twoRuns(d => {d.scenarios.push({id: 'review', name: 'S', machines: [], runs: []})})],
  )
  for (const [name, change] of bad) {
    const d = source('alpha', 'review', 'audit', 'r1')
    if (typeof change === 'string') writeFileSync(alpha, change)
    else {change(d); writeFileSync(alpha, JSON.stringify(d))}
    const r = await observe('alpha')
    assert.equal(r.status, 200, name)
    nullBody(r)
    assert.equal(/Sample|Audit|Waiting|Queued|Collect/.test(r.text), false, name)
  }

  // Bad catalogs: 200 null, projects alone cannot be empty.
  const badCatalog = [
    ['raw', '{'], ['raw', 'null'], ['raw', '{}'], ['version', d => {d.version = 2}], ['projects', d => {d.projects = []}],
    ['projects', d => {delete d.projects}], ['projects', d => {d.projects = {}}],
    ['id', d => {d.projects[0].id = 'Alpha'}], ['id', d => {d.projects[0].id = 'p'.repeat(49)}], ['id', d => {d.projects[0].id = 'alpha/x'}],
    ['duplicate', d => {d.projects.push({id: 'alpha', name: 'Again'})}],
    ['name', d => {d.projects[0].name = '<b>Alpha</b>'}], ['name', d => {d.projects[0].name = 'x'.repeat(161)}],
    ['name', d => {d.projects[0].name = 'C:\\x'}], ['name', d => {delete d.projects[0].name}],
  ]
  for (const [name, change] of badCatalog) {
    const d = structuredClone(catalog)
    if (typeof change === 'string') writeFileSync(index, change)
    else {change(d); writeFileSync(index, JSON.stringify(d))}
    const r = await catalogOf()
    assert.equal(r.status, 200, name)
    nullBody(r)
  }
  rmSync(index)
  const orphan = await catalogOf()
  assert.equal(orphan.status, 200)
  nullBody(orphan)
  writeFileSync(index, JSON.stringify(catalog))

  // Isolation: each id answers with its own source, nothing else, nothing unlisted.
  writeFileSync(alpha, json(alpha))
  writeFileSync(beta, json(beta))
  writeFileSync(join(dir, 'orphan.json'), '{"version":1,"project":"orphan","mode":"live","sampled_at":1,"ttl":1,"scenarios":[]}')
  writeFileSync(join(dir, 'secret.json'), '{"token":"SECRET_FILE"}')
  mkdirSync(join(dir, 'alpha.d'))
  writeFileSync(join(dir, 'alpha.d', 'x.json'), '{"token":"SECRET_NESTED"}')
  const replies = await quiet([() => observe('alpha'), () => observe('beta'), () => catalogOf()])
  assert.deepEqual(replies.map(r => r.body), [good, goodBeta, catalog])
  for (const route of ['/observe/orphan', '/observe/secret', '/observe/index', '/observe/dir']) {
    const r = await get(route)
    assert.equal(r.status, 404, route)
    assert.equal(/SECRET_|Sample|Beta/.test(r.text), false, route)
  }
  for (const route of ['/observe/alpha%2Fr1', '/observe/alpha%5Cjson', '/observe/..%2Fsecret-sibling', '/observe/%2e%2e%2fsecret-sibling',
    '/observe/secret-sibling', '/observe/../secret-sibling.json']) {
    const r = await get(route)
    assert.ok(r.status === 400 || r.status === 403 || r.status === 404, route + ' ' + r.status)
    assert.equal(/SECRET_/.test(r.text), false, route)
  }
  for (const route of ['/observe', '/observe/', '/observe/ALPHA', '/observe/alpha1/x', '/observe/alpha/r1', '/observe/1alpha', '/observe/pi%20lot', '/observe/alpha.d/x', '/observe/beta.json', '/nope',
    '/observe/' + 'p'.repeat(49), '/observe/-alpha', '/observe/alpha.', '/observe/alpha.json', '/observe/alpha/r1/extra', '/observe/', '/observe']) {
    const r = await get(route)
    assert.ok([400,403].includes(r.status),route)
    assert.equal(/Sample|Waiting/.test(r.text), false, route)
  }
  // Well-formed but unlisted ids: 404; queries on a valid id are refused, not answered.
  for (const route of ['/observe/alpha_', '/observe/pi-lot', '/observe/' + 'ab'.repeat(24)])
    assert.equal((await get(route)).status, 404, route)
  for (const route of ['/catalog/', '/CATALOG', '/Observe/alpha', '/catalog.json', '/index.json', '/alpha.json', '/secret-sibling.json', '/dir/alpha.json'])
    assert.ok([403, 404].includes((await get(route)).status), route)
  for (const route of ['/catalog?x=1', '/observe/alpha?x=1', '/?x=1']) {
    const r = await get(route)
    assert.ok(r.status >= 400 && r.status < 500, route + ' ' + r.status)
    assert.equal(/Sample|Waiting|Queued|<html/.test(r.text), false, route)
  }
  for (const [route, method] of [['/observe/alpha', 'POST'], ['/observe/alpha', 'PUT'], ['/observe/alpha', 'DELETE'], ['/catalog', 'POST'], ['/', 'POST']])
    assert.equal([403, 404, 405].includes((await get(route, method)).status), true, method + ' ' + route)
  rmSync(join(dir, 'orphan.json')); rmSync(join(dir, 'secret.json')); rmSync(join(dir, 'alpha.d'), {recursive: true})
  assert.deepEqual((await quiet([() => observe('alpha'), () => observe('beta'), () => catalogOf()])).map(r => r.body), [good, goodBeta, catalog])

  // Independent availability: a broken source is null alone; it recovers when fixed.
  const others = async () => assert.deepEqual((await quiet([() => observe('alpha'), () => catalogOf()])).map(r => r.body), [good, catalog])
  const expired = {...goodBeta, ttl: 0}
  const damage = [[beta, '{'], [beta, ''], [beta, JSON.stringify(expired)]]
  for (const [file, text] of damage) {
    writeFileSync(file, text)
    nullBody(await observe('beta'))
    await others()
  }
  rmSync(beta)
  nullBody(await observe('beta'))
  await others()
  writeFileSync(beta, json(beta))
  assert.deepEqual((await observe('beta')).body, goodBeta)
  writeFileSync(alpha, '{')
  nullBody(await observe('alpha'))
  assert.deepEqual((await observe('beta')).body, goodBeta)
  assert.deepEqual((await catalogOf()).body, catalog)
  writeFileSync(alpha, json(alpha))

  // Repeats: stable, never a different shape, and no cache of replaced content.
  const first = await quiet(Array.from({length: 12}, () => () => observe('alpha')))
  assert.ok(first.every(r => r.status === 200 && r.text === JSON.stringify(good)))
  const fresh = {...good, sampled_at: good.sampled_at + 15, scenarios: [{...good.scenarios[0], runs: [{...good.scenarios[0].runs[0], status: 'finished', detail: 'Done'}]}]}
  for (let i = 0; i < 5; ++i) {
    writeFileSync(alpha, i % 2 ? JSON.stringify(fresh) : '{')
    const r = await observe('alpha')
    if (i % 2) assert.deepEqual(r.body, fresh)
    else nullBody(r)
  }
  writeFileSync(alpha, json(alpha))
  const again = await quiet(Array.from({length: 12}, () => () => observe('alpha')))
  assert.ok(again.every(r => r.text === JSON.stringify(good)))
  assert.equal(snapshot(root, false), untouched, 'fixtures changed underneath the checks')
  console.log('PASS observation: isolation, stale/missing, redaction, ids, links, availability, repeats, no writes')
} catch (error) {
  failed = true
  console.error(error)
  if (server) console.error('viewer ' + (server.exitCode === null ? 'running' : 'exited ' + server.exitCode) + ', log tail: ' + log.slice(-800))
} finally {
  if (server?.pid && server.exitCode === null && server.signalCode === null) {
    const closed = once(server, 'close')
    server.kill()
    await closed
  }
  rmSync(root, {recursive: true, force: true})
}
if (failed) process.exit(1)
