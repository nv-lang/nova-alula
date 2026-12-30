// Trusted local binaries, explicit input files. No directory discovery or server.
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {mkdtempSync, lstatSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'

const hash = data => createHash('sha256').update(data).digest('hex')
const hex = /^[a-f0-9]{64}$/
const limit = 4 * 1024 * 1024
function input(path) {
  const stat = lstatSync(path)
  if (!stat.isFile() || stat.size > limit) throw Error()
  const data = readFileSync(path)
  if (data.length > limit) throw Error()
  return data
}

export function exactPlaces(lines, tree, source) {
  const result = []
  const counts = new Map()
  const text = source.toString('utf8').split(/\r?\n/)
  for (const entry of lines) {
    const m = /^\$\.states\[(0|[1-9]\d*)\]\.rows\[(0|[1-9]\d*)\]\t([1-9]\d*)$/.exec(entry)
    if (!m) continue
    const [i,j,line] = m.slice(1).map(Number)
    const key = i + '/' + j
    counts.set(key, (counts.get(key) || 0) + 1)
    if (!tree.states[i]?.rows?.[j] || !text[line-1]?.trimStart().startsWith('|')) continue
    result.push([i,j,line])
  }
  return result.filter(([i,j]) => counts.get(i + '/' + j) === 1)
}

function render([helper, viewer, md, json, registry = '-', journal = '-', ...libraries]) {
  const dir = mkdtempSync(join(tmpdir(), 'viewer-source-'))
  try {
    const save = (name, data) => {
      const file = join(dir, name)
      writeFileSync(file, data, {flag:'wx',mode:0o600})
      return file
    }
    const source = input(md)
    const tree = input(json)
    const host = (file, name) => file === '-' ? '-' : save(name, input(file))
    const run = (binary, args) => execFileSync(resolve(binary), args, {
      cwd:dir, encoding:'utf8', stdio:['ignore','pipe','ignore'], maxBuffer:32*1024*1024
    })
    const files = []
    const names = new Set()
    for (let i=0; i<libraries.length; i+=2) {
      const key = libraries[i]
      if (!key || key.startsWith('-') || names.has(key) || !libraries[i+1]) throw Error()
      names.add(key)
      files.push(key,save('lib-'+i,input(libraries[i+1])))
    }
    const [digest, compiled, ...lines] = run(helper, [save('input.md', source),
      host(registry,'registry.md'),host(journal,'journal.md'),...files]).split(/\r?\n/)
    const body = tree.at(-1) === 10 ? tree.subarray(0,-1) : tree
    if (!hex.test(digest) || digest !== hash(source) || compiled !== hash(body)) throw Error()
    const places = exactPlaces(lines, JSON.parse(body), source)
    const html = run(viewer,[save('tree.alula.json',tree)])
    const marker = '\nconst initial='
    if (html.split(marker).length !== 2 || !html.includes('function openBoundSource(')) throw Error()
    return html.replace(marker, '\nconst verifiedDocument=' + JSON.stringify({digest,places}) + ';' + marker)
  } finally {
    rmSync(dir,{recursive:true,force:true})
  }
}

if (process.argv[1] && import.meta.url === (await import('node:url')).pathToFileURL(process.argv[1]).href) {
  try {
    if (process.argv.length < 6 || process.argv.length > 72) throw Error()
    process.stdout.write(render(process.argv.slice(2)))
  } catch {
    console.error('Нет экспорта. Проверьте сборки, файлы и совпадение дерева. Ожидается ROWMAP VIEWER MD JSON [REGISTRY [JOURNAL [NAME FILE]…]].')
    process.exitCode = 1
  }
}
