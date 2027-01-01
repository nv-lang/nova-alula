// Acceptance with the native inspector and the actual viewer binary.
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {mkdtempSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {openBrowser} from './browser.mjs'

const [cli,viewer]=process.argv.slice(2).map(p=>resolve(p))
assert.ok(viewer,'node tools/viewer/check-custom-replies.mjs CLI VIEWER')
const dir=mkdtempSync(join(tmpdir(),'alula-replies-'))
const event={kind:'answered',name:'answer',request:'agent-1',input:'PRIVATE_REPLY_195</script>'}
const run=(script,file,input='')=>spawnSync(process.execPath,[
  'tools/viewer/'+script,cli,viewer,'examples/retry.alula.json',file
],{input,encoding:'utf8',timeout:60000,maxBuffer:16000000})
function publicReport(result){
  assert.equal(result.status,0,result.stderr)
  assert.ok(!(result.stdout+result.stderr).includes('PRIVATE_REPLY_195'))
  return JSON.parse(result.stdout.split('id="simulation-cases">')[1].split('</script>')[0])
}
let browser
try{
  const reply=JSON.stringify(event)
  const result=run('simulate.mjs','--interactive',
    ['', '{',reply,'/back',reply,'/reset',reply,'/save',''].join('\n'))
  const [start,path]=publicReport(result)
  assert.match(result.stderr,/Событие не принято/)
  assert.deepEqual(path.steps.slice(0,1),start.steps)
  assert.equal(path.steps.length,2)
  assert.deepEqual(path.steps[1].rows,['Ask#1'])
  assert.equal(path.steps[1].to,'Review')
  const aborted=run('simulate.mjs','--interactive','\n'+reply+'\n')
  assert.equal(aborted.status,1)
  assert.equal(aborted.stdout,'')
  assert.ok(!aborted.stderr.includes('PRIVATE_REPLY_195'))
  const spec=join(dir,'answers.json')
  writeFileSync(spec,JSON.stringify({depth:2,answers:[{title:'Ответить',event}]}))
  const prepared=run('simulate-answers.mjs',spec)
  publicReport(prepared)
  if(process.env.CHROMIUM){
    const file=join(dir,'index.html')
    writeFileSync(file,prepared.stdout)
    browser=await openBrowser(process.env.CHROMIUM)
    for(const width of [360,1360]){
      await browser.call('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:false})
      await browser.visit(pathToFileURL(file).href+'?width='+width)
      const read=()=>browser.evaluate("document.querySelector('.simulation').innerText")
      await browser.evaluate("document.querySelector('.simulation .sim-buttons button').click()")
      assert.match(await read(),/Review/)
      await browser.evaluate("document.querySelector('.simulation .branch-reset').click()")
      assert.doesNotMatch(await read(),/Review/)
    }
  }
  console.log('PASS custom replies, undo, reset, interrupted input, offline export')
}finally{
  if(browser)await browser.close()
  rmSync(dir,{recursive:true,force:true})
}
