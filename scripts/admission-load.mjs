// Load one compiled machine with the Alula.js API of a checkout and report the outcome. The release check compiles
// `choose` natively, so what is judged is the loader of the API, not the comparison of the sources.
//   node scripts/admission-load.mjs <alula-js checkout> <tree.json>
// prints `accepted <alula_version>`, or `refused <Error name>: <message>` and exits 2.
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'

const [js, tree] = process.argv.slice(2)
const api = await import(pathToFileURL(resolve(js, 'src/index.mjs')).href)
try {
  const decide = api.loadDecision(JSON.parse(readFileSync(tree, 'utf8')))
  console.log(`accepted ${decide.describe().alula_version}`)
} catch (error) {
  console.log(`refused ${error?.constructor?.name}: ${error?.message}`)
  process.exit(2)
}
