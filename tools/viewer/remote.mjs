// Run on a browser host with a loopback tunnel to a prepared deadline probe.
import {inspectBrowser} from './browser.mjs'
import {resolve} from 'node:path'
import {createInterface} from 'node:readline/promises'
import assert from 'node:assert/strict'
const [binary,folder,port]=process.argv.slice(2)
assert.ok(binary&&folder&&Number(port)>0)
const endpoint='http://127.0.0.1:'+Number(port)
const terminal=createInterface({input:process.stdin,output:process.stdout})
let browser
try{
  browser=await inspectBrowser(binary,null,process.cwd(),endpoint,null,resolve(folder))
  await terminal.question('Browser disconnected. Resume the test instance separately, then press Enter. ')
  const {history}=await (await fetch(endpoint+'/model')).json()
  assert.equal(history.state,'Done')
  assert.equal(history.journal.filter(x=>x.kind==='resolved'&&x.outcome==='applied').length,1)
  await browser.reconnect(history.events.length)
}finally{
  terminal.close()
  await browser?.close()
}
