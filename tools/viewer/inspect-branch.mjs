// Calculate one "what if" variant: every step is a real inspect in a temporary copy. Never start a host.
import {execFile} from 'node:child_process'
import {readFileSync, mkdtempSync, writeFileSync, rmSync} from 'node:fs'
import {join, dirname, isAbsolute} from 'node:path'
import {tmpdir} from 'node:os'
import {isDeepStrictEqual} from 'node:util'

export const LIMITS = Object.freeze({title:120, steps:64, input:64*1024, event:16*1024,
  machine:32*1024*1024, side:4*1024*1024, budget:30000, output:16*1024*1024})
const KINDS = new Set(['input','progress','answered','refused','expired'])
const KEYS = new Set(['kind','name','request','input','at'])
const TRANSITIONS = new Set(['go','stay'])

// The error carries only a safe code and the 1-based number of the step: no input, stderr, cause or path.
function refuse(code, step) {
  const error = new Error('inspect-branch: '+code)
  error.code = code
  if (step) error.step = step
  throw error
}

const size = value => Buffer.byteLength(JSON.stringify(value))
const integer = n => Number.isSafeInteger(n) && n >= 0

export function validateBranch(branch, continuation=false) {
  if (!branch || typeof branch !== 'object' || Array.isArray(branch)) refuse('invalid_branch')
  if (Object.keys(branch).some(key => !['title','input','events'].includes(key))) refuse('invalid_branch')
  if (typeof branch.title !== 'string' || !branch.title.trim() || branch.title.length > LIMITS.title) {
    refuse('invalid_title')
  }
  const events = branch.events === undefined ? [] : branch.events
  if (!Array.isArray(events)) refuse('invalid_events')
  if (events.length + 1 > LIMITS.steps) refuse('too_many_steps')
  if (branch.input !== undefined && size(branch.input) > LIMITS.input) refuse('too_large', 1)
  events.forEach((event, i) => {
    const step = i + (continuation ? 1 : 2)
    if (size(event) > LIMITS.event) refuse('too_large', step)
    if (!event || typeof event !== 'object' || Array.isArray(event)
      || Object.keys(event).some(key => !KEYS.has(key))) refuse('invalid_event', step)
    if (typeof event.kind !== 'string' || !KINDS.has(event.kind) || typeof event.name !== 'string' || !event.name) {
      refuse('invalid_event', step)
    }
    if ((event.input !== undefined && typeof event.input !== 'string')
      || (event.request != null && typeof event.request !== 'string') || event.request === ''
      || (event.at !== undefined && !integer(event.at))) refuse('invalid_event', step)
  })
  return events
}

// Read the sources once. The originals are only read; the copy keeps their names beside the machine.
function sources(machine) {
  let source
  try {
    source = readFileSync(machine)
  } catch { refuse('unreadable_source') }
  if (source.length > LIMITS.machine) refuse('too_large_source')
  let tree
  try { tree = JSON.parse(source) } catch { refuse('unreadable_source') }
  if (!tree || typeof tree !== 'object' || typeof tree.machine !== 'string' || !tree.machine) refuse('unreadable_source')
  const sides = []
  for (const name of ['registry.md', 'journal.md']) {
    let data
    try {
      data = readFileSync(join(dirname(machine), name))
    } catch (error) {
      if (error.code === 'ENOENT') continue
      refuse('unreadable_source')
    }
    if (data.length > LIMITS.side) refuse('too_large_source')
    sides.push([name, data])
  }
  return {source, tree, sides}
}

export async function inspectBranch(cli, machine, branch, anchor=null) {
  const events = validateBranch(branch, !!anchor)
  if (anchor && (branch.input !== undefined || !events.length)) refuse('invalid_continuation')
  const start = {kind:'input', name:'start', input:JSON.stringify(branch.input)}
  const inputs = anchor ? events : [start, ...events]
  const incoming = inputs.map((e,i) => {
    const step = (anchor?.step ?? 0) + i + 1
    const at = e.at ?? (anchor ? anchor.at + i + 1 : 1000+i)
    if (!integer(at) || !integer(step)) refuse('invalid_event', i+1)
    return {id:'sim-'+i, trace:'simulation', step, at, ...e}
  })
  const {steps} = await inspectSequence(cli, machine, incoming, anchor?.snapshot, false)
  return {title:branch.title, steps}
}

// Internal replay API. The caller must never send snapshots to the browser.
export async function inspectSequence(cli, machine, incoming, initial, retain=true) {
  if (!incoming.length || incoming.length > LIMITS.steps) refuse('invalid_sequence')
  if (typeof cli !== 'string' || !isAbsolute(cli) || typeof machine !== 'string' || !isAbsolute(machine)) {
    refuse('unsafe_path')
  }
  const {source, tree, sides} = sources(machine)
  const ends = new Set((Array.isArray(tree.states) ? tree.states : [])
    .filter(state => state?.kind === 'end' && typeof state.name === 'string').map(state => state.name))
  const deadline = performance.now() + LIMITS.budget
  const root = mkdtempSync(join(tmpdir(), 'alula-branch-'))
  try {
    const file = join(root, 'machine.alula.json')
    const snap = join(root, 'snapshot.json')
    const event = join(root, 'event.json')
    writeFileSync(file, source)
    for (const [name, data] of sides) writeFileSync(join(root, name), data)
    const run = argv => new Promise((ok, fail) => {
      const left = deadline - performance.now()
      if (left <= 0) return fail(Object.assign(new Error(), {budget:true}))
      execFile(cli, argv, {cwd:root, encoding:'utf8', maxBuffer:LIMITS.output, timeout:Math.ceil(left), killSignal:'SIGKILL'},
        (error, stdout) => error ? fail(error) : ok(stdout))
    })
    let state = initial ?? {state:tree.initial, started:false, input:null, data:null}
    if (initial && ends.has(state.state)) refuse('event_after_finish', 1)
    const steps = [], snapshots = []
    let bytes = 0
    for (const [i, e] of incoming.entries()) {
      const step = i + 1
      writeFileSync(snap, JSON.stringify(state))
      writeFileSync(event, JSON.stringify(e))
      let report
      try {
        report = JSON.parse(await run(['inspect', file, snap, event, '--json']))
      } catch (error) {
        refuse(error.budget || error.killed || error.signal ? 'cli_timeout' : 'cli_failed', step)
      }
      const {planned_orders:orders} = report ?? {}
      if (!report || typeof report !== 'object' || Array.isArray(report) || report.machine !== tree.machine
        || !isDeepStrictEqual(report.before, state) || typeof report.after?.state !== 'string'
        || typeof report.transition !== 'string' || !TRANSITIONS.has(report.transition)
        || !Array.isArray(report.matched_rows) || report.matched_rows.some(row => typeof row !== 'string')
        || !Array.isArray(orders) || orders.some(order => typeof order?.kind !== 'string')) {
        refuse('invalid_report', step)
      }
      const from = state.state
      state = report.after
      if (retain) {
        bytes += size(state)
        if (bytes > LIMITS.output) refuse('too_large', step)
        snapshots.push(state)
      }
      steps.push({from, to:state.state, transition:report.transition, rows:report.matched_rows,
        orders:orders.map(order => order.kind)})
      // An end state completes the run: the next event, when present, is the extra one.
      if (step < incoming.length && (ends.has(state.state) || orders.some(order => order.kind === 'finish'))) refuse('event_after_finish', step + 1)
    }
    return {steps, snapshots}
  } finally {
    rmSync(root, {recursive:true, force:true})
  }
}
