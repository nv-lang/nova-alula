import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'

const [cli,viewer] = process.argv.slice(2)
assert.ok(cli && viewer, 'node tools/viewer/check-terminal.mjs CLI VIEWER')
const answer = {kind:'answered',name:'answer',request:'agent-1',input:'PRIVATE_REPLY'}
const event = JSON.stringify(answer)
function run(lines) {
  const result = spawnSync(process.execPath, ['tools/viewer/simulate.mjs',cli,viewer,
    'examples/retry.alula.json','--interactive'], {
    input:lines.join('\n')+'\n',encoding:'utf8',timeout:60000,maxBuffer:16*1024*1024
  })
  if(result.error) throw result.error
  assert.ok(!(result.stdout+result.stderr).includes('PRIVATE_REPLY'))
  return result
}
const saved = run(['',event,'/back',event,'/reset','{',
  ...['step','trace','id'].map(k=>JSON.stringify({...answer,[k]:k==='step'?99:'other'})),
  event,'/save'])
assert.equal(saved.status,0,saved.stderr)
assert.equal(saved.stderr.match(/Шаг не изменён/g)?.length,4)
const [,json] = saved.stdout.match(/id="simulation-cases">([^<]+)<\/script>/)
const [initial,path] = JSON.parse(json)
assert.equal(initial.steps.length,1)
assert.deepEqual(path.steps.slice(0,1),initial.steps)
assert.equal(path.steps.length,2)
assert.deepEqual(path.steps[1].rows,['Ask#1'])
assert.equal(path.steps[1].to,'Review')
const interrupted = run(['',event])
assert.notEqual(interrupted.status,0)
assert.equal(interrupted.stdout,'')
assert.match(interrupted.stderr,/Simulation interrupted/)
console.log('PASS terminal back, reset, invalid events, redaction, save, interrupted input')
