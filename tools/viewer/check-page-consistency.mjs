// Black-box acceptance for two independent readers of a frozen local-v1 run.
import assert from 'node:assert/strict'
import {execFileSync,spawn} from 'node:child_process'
import {once} from 'node:events'
import {copyFileSync,mkdtempSync,readFileSync,renameSync,rmSync,statSync,utimesSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const [cli,viewer]=process.argv.slice(2,4).map(s=>resolve(s))
const port=process.argv[4]||'41695'
assert.ok(cli&&viewer,'usage: node tools/viewer/check-page-consistency.mjs CLI VIEWER [PORT]')
const url='http://127.0.0.1:'+port
const fixture=resolve('probes/deadline')
const root=mkdtempSync(join(tmpdir(),'two-readers-'))
const dir=join(root,'.alula','readers')
const log=join(dir,'inst.events')
const hex=/^[0-9a-f]{64}$/
const total=50003
let server,closed

async function get(token){
  const headers=token===undefined?{}:{'X-Viewer-Page':token}
  const response=await fetch(url+'/page',{headers,signal:AbortSignal.timeout(45000)})
  assert.equal(response.status,200)
  return response.json()
}

function check(packet,start,generation){
  assert.equal(packet.kind,'page')
  assert.match(packet.generation,hex)
  if(generation)assert.equal(packet.generation,generation)
  assert.equal(packet.start,start)
  const history=packet.model.history
  const rows=history.events
  assert.ok(rows.length>0&&rows.length<=(start===0?1024:50000))
  assert.equal(packet.count,start+rows.length)
  assert.ok(packet.count<=total)
  assert.equal(packet.complete,packet.count===total)
  if(packet.complete)assert.equal(packet.next,'')
  else {
    assert.match(packet.next,hex)
    assert.notEqual(packet.next,packet.generation)
    assert.deepEqual(history.taken,[])
    assert.deepEqual(history.journal,[])
  }
  return rows
}

try {
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','readers',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],
    {cwd:root,timeout:60000})
  const initial=readFileSync(log,'utf8')
  const first=initial.trimEnd().split('\n').map(s=>JSON.parse(s))
  assert.equal(first.length,2)
  const {trace,step,state,at}=first[1]
  const lines=first.map(e=>JSON.stringify(e))
  function line(i,time){
    return JSON.stringify({trace,step,state,at:time,request:'',cause:'fixture',event:{code:'progress',params:{}}})
  }
  for(let i=2;i<total;i++)lines.push(line(i,at+i))
  // Use whole seconds so the restored mtime is exact even through Node's Date interface.
  const stamp=Math.floor(Date.now()/1000)-10
  function publish(){
    writeFileSync(log,initial+lines.slice(2).join('\n')+'\n')
    utimesSync(log,stamp,stamp)
    return statSync(log,{bigint:true})
  }
  const before=publish()
  server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','pipe','inherit']})
  closed=once(server,'close')
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),url+'/')
  const a=await get()
  const b=await get()
  check(a,0)
  check(b,0,a.generation)
  assert.ok(a.count>5&&!a.complete&&!b.complete)
  const second=await get(a.next)
  check(second,a.count,a.generation)
  assert.deepEqual(await get(a.next),second,'retry after lost response')
  assert.deepEqual(await get(b.next),second,'second reader')
  const index=Math.floor(a.count/2)
  assert.equal(a.model.history.events[index].record.at,at+index)
  const changed=at+index+1
  lines[index]=line(index,changed)
  const after=publish()
  assert.equal(after.size,before.size)
  assert.equal(after.mtimeNs,before.mtimeNs)
  assert.equal(after.ino,before.ino)
  assert.equal(await get(a.next),null,'reader A must discard the prefix')
  assert.equal(await get(b.next),null,'reader B must discard the prefix')
  let packet=await get()
  const generation=packet.generation
  assert.notEqual(generation,a.generation)
  let offset=0
  for(;;){
    const rows=check(packet,offset,generation)
    for(const row of rows){
      const expected=offset<2?first[offset].at:offset===index?changed:at+offset
      assert.equal(row.record.at,expected)
      assert.equal(row.code,offset<2?first[offset].event.code:'progress')
      offset++
    }
    if(packet.complete)break
    packet=await get(packet.next)
  }
  assert.equal(offset,total)
  const poll=await get(generation)
  assert.equal(poll.kind,'unchanged')
  assert.equal(poll.generation,generation)
  lines[index]=line(index,at+index)
  publish()
  assert.equal(await get(generation),null,'completed reader must notice a prefix change')
  // The old handle still points to a consistent run when the name is replaced.
  // Change only a timestamp in the already delivered prefix of the new file.
  const current=await get()
  check(current,0)
  assert.equal(current.model.history.events[index].record.at,at+index)
  const prior=statSync(log,{bigint:true})
  const replacement=log+'.replacement'
  lines[index]=line(index,changed)
  writeFileSync(replacement,initial+lines.slice(2).join('\n')+'\n')
  utimesSync(replacement,stamp,stamp)
  renameSync(replacement,log)
  const replaced=statSync(log,{bigint:true})
  assert.notEqual(replaced.ino,prior.ino)
  assert.equal(replaced.size,prior.size)
  assert.equal(replaced.mtimeNs,prior.mtimeNs)
  assert.equal(await get(current.next),null,'cursor must not follow a replaced path')
  const fresh=await get()
  check(fresh,0)
  assert.notEqual(fresh.generation,current.generation)
  assert.equal(fresh.model.history.events[index].record.at,changed)
  // The cut at the first page must distinguish 1024 complete lines from 1025.
  // An unfinished line, including an incomplete UTF-8 character, participates
  // in the generation but must not be shown or counted.
  const prefix=initial+lines.slice(2,1024).join('\n')+'\n'
  writeFileSync(log,prefix)
  const exact=await get()
  assert.equal(exact.complete,true)
  assert.equal(exact.count,1024)
  assert.equal(exact.next,'')
  const broken=Buffer.concat([Buffer.from(prefix+'{"partial":"'),Buffer.from([0xd0])])
  writeFileSync(log,broken)
  assert.equal(await get(exact.generation),null)
  const incomplete=await get()
  assert.equal(incomplete.complete,true)
  assert.equal(incomplete.count,1024)
  assert.notEqual(incomplete.generation,exact.generation)
  assert.deepEqual(incomplete.model.history.events,exact.model.history.events)
  writeFileSync(log,prefix+lines[1024]+'\n')
  assert.equal(await get(incomplete.generation),null)
  const expanded=await get()
  assert.equal(expanded.count,1024)
  assert.equal(expanded.complete,false)
  const last=await get(expanded.next)
  assert.equal(last.generation,expanded.generation)
  assert.equal(last.start,1024)
  assert.equal(last.count,1025)
  assert.equal(last.complete,true)
  assert.equal(last.model.history.events.length,1)
  assert.equal(last.model.history.events[0].record.at,at+1024)
  console.log('PASS exact first page, incomplete UTF-8 tail and 1025th line')
  console.log('PASS atomic replacement with same size and mtime')
  console.log('PASS two readers, lost response, same-size rewrite, reload and completed revision')
} finally {
  if(server?.pid&&server.exitCode===null&&server.signalCode===null){
    server.kill('SIGKILL')
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
