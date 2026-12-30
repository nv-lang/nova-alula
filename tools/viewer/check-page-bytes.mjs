// Linux. UTF-8 across 64 KiB read boundaries, a torn tail and an equal-length
// replacement on a real local-v1 instance without retaining prior responses.
import {createHash} from 'node:crypto'
import {utimesSync,openSync,closeSync,writeSync} from 'node:fs'
import assert from 'node:assert/strict'
import {spawn,execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {mkdtempSync,readFileSync,rmSync,copyFileSync,appendFileSync,writeFileSync,statSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'

const [cli,viewer]=process.argv.slice(2,4).map(p=>resolve(p))
const port=process.argv[4]||'41692'
const count=Number(process.argv[5]||3000)
assert.ok(cli && viewer && Number.isSafeInteger(count) && count>=1100 && count<=3000)
const CHUNK=64*1024
const CYR='а'
const fixed=1700000000
const root=mkdtempSync(join(tmpdir(),'pagebytes195-'))
const dir=join(root,'.alula','pagebytes195')
const log=join(dir,'inst.events')
const fixture=resolve('probes/deadline')
let server,closed
try {
  for(const name of ['executor.toml','input.json'])copyFileSync(join(fixture,name),join(root,name))
  execFileSync(cli,['prepare',join(fixture,'deadline.alula.md'),'--id','pagebytes195',
    '--registry',join(fixture,'registry.md'),'--config','executor.toml','--input','input.json'],{cwd:root,timeout:60000})

  const initialText=readFileSync(log,'utf8')
  const initial=initialText.trimEnd().split('\n').map(s=>JSON.parse(s))
  assert.equal(initial.length,2)
  const {trace,step,state,at}=initial[1]
  // One char must straddle every read boundary. The pad opens at a known
  // offset, so the filler ends one byte before the boundary and the next
  // Cyrillic char supplies both of its bytes there.
  const LIMIT=900
  function line(i,pos,torn=false){
    const base=JSON.stringify({trace,step,state,at:at+i,request:'',cause:'fixture',
      event:{code:'progress',params:{mark:torn?'MARKER-torn':'fixture',pad:''}}})+'\n'
    const k=base.indexOf('"pad":"')+7
    const start=pos+Buffer.byteLength(base.slice(0,k))
    let bound=Math.floor(start/CHUNK)*CHUNK+CHUNK
    if(bound-1<start)bound+=CHUNK
    const gap=bound-1-start
    if(!torn && gap>LIMIT)return {text:base}
    const fill=(gap%2?'x':'')+CYR.repeat(gap>>1)
    return {text:base.slice(0,k)+fill+CYR.repeat(torn?35000:3)+base.slice(k),gap,k,pad:fill+CYR.repeat(torn?35000:3)}
  }
  let pos=Buffer.byteLength(initialText)
  const lines=[]
  for(let i=2;i<count;i++){
    const made=line(i,pos)
    lines.push(made.text)
    pos+=Buffer.byteLength(made.text)
  }
  writeFileSync(log,lines.join(''),{flag:'a'})
  utimesSync(log,fixed,fixed)
  // Every read boundary splits one Cyrillic char between two chunks.
  const straddles=buf=>{
    const found=[]
    for(let b=CHUNK;b<buf.length;b+=CHUNK){
      assert.ok(buf[b-1]===0xd0 && buf[b]===0xb0,'no straddling char at '+b)
      found.push(b)
    }
    assert.ok(found.length>=2,'fixture too short for several boundaries')
    new TextDecoder('utf-8',{fatal:true}).decode(buf)
    return found
  }
  const boundaries=straddles(readFileSync(log))
  const torn=line(count,pos,true)
  assert.equal(typeof torn,'object')
  const head=Buffer.byteLength(torn.text.slice(0,torn.k))
  let p=0,cut=-1
  for(const ch of torn.pad){
    if(p>=torn.gap+2000){cut=head+p+1;break}
    p+=Buffer.byteLength(ch)
  }
  assert.ok(cut>head+torn.gap,'torn cut misses the straddling char')
  const whole=Buffer.from(torn.text)
  const opening=whole.subarray(0,cut),rest=whole.subarray(cut)
  const utf8=new TextDecoder('utf-8',{fatal:true})
  // Exactly one incomplete char at the very end, after the last LF.
  assert.throws(()=>utf8.decode(opening),TypeError)
  utf8.decode(opening.subarray(0,cut-1))
  assert.equal(opening.lastIndexOf(10),-1)
  assert.ok(rest[0]>=0x80 && rest[rest.length-1]===10)
  utf8.decode(whole)

  let warnings=0
  server=spawn(viewer,[dir,'--live',port],{cwd:root,stdio:['ignore','pipe','pipe']})
  closed=once(server,'close')
  createInterface({input:server.stderr}).on('line',s=>{
    if(/^GC Warning:/i.test(s))warnings++
    process.stderr.write(s+'\n')
  })
  const url='http://127.0.0.1:'+port
  const [ready]=await once(server.stdout,'data',{signal:AbortSignal.timeout(10000)})
  assert.equal(ready.toString().trim(),url+'/')
  async function get(cursor){
    const response=await fetch(url+'/page',{headers:{...(cursor?{'X-Viewer-Page':cursor}:{}),'X-Viewer-Timing':'1'},signal:AbortSignal.timeout(60000)})
    const body=await response.text()
    assert.equal(response.status,200)
    const value=JSON.parse(body)
    const phases=response.headers.get("server-timing")
    if(value?.kind==="page"){
      assert.match(phases,/^queue;dur=[0-9]+, read;dur=[0-9]+, project;dur=[0-9]+, encode;dur=[0-9]+, verify;dur=[0-9]+$/)
    }else assert.equal(phases,null)
    assert.ok(!body.includes('MARKER'),'torn payload leaked')
    return value
  }
  const hex=/^[a-f0-9]{64}$/
  const sha=s=>createHash('sha256').update(s).digest('hex')
  const historyTrace=sha(trace)
  async function walk(limit){
    let packet,generation,last,seen=0,cursor=''
    const issued=new Set()
    const tokens=[]
    do {
      packet=await get(cursor)
      assert.equal(packet?.kind,'page')
      assert.match(packet.generation,hex)
      generation??=packet.generation
      assert.equal(packet.generation,generation)
      assert.equal(packet.start,seen)
      assert.ok(packet.count>packet.start && packet.count<=limit && packet.count-packet.start<=(packet.start ? 50000 : 1024))
      const history=packet.model.history
      assert.equal(history.trace,historyTrace)
      assert.equal(history.events.length,packet.count-packet.start)
      if(!packet.complete){
        assert.deepEqual(history.journal,[])
        assert.match(packet.next,hex)
        assert.notEqual(packet.next,generation)
        assert.ok(!issued.has(packet.next))
        issued.add(packet.next)
        tokens.push(packet.next)
      }else assert.equal(packet.next,'')
      const first=packet.start
      for(const [j,e] of history.events.entries()){
        const n=first+j
        assert.equal(e.record.at,n<2?initial[n].at:at+n)
        assert.equal(e.record.state,n<2?initial[n].state:state)
        assert.equal(e.code,n<2?initial[n].event.code:'progress')
        seen=n+1
      }
      last=packet
      cursor=packet.next
    }while(cursor)
    return {generation,last,tokens}
  }
  const settled=await walk(count)
  assert.equal(settled.last.count,count)
  assert.equal(settled.last.complete,true)

  // An incomplete char after the last LF is pending, never a record.
  appendFileSync(log,opening)
  utimesSync(log,fixed,fixed)
  const pending=await walk(count)
  assert.notEqual(pending.generation,settled.generation)
  assert.equal(pending.last.count,count)
  assert.equal(pending.last.complete,true)
  assert.equal(pending.last.next,'')

  // The same bytes plus the missing ones complete it.
  appendFileSync(log,rest)
  utimesSync(log,fixed,fixed)
  assert.equal(await get(pending.generation),null)
  const more=straddles(readFileSync(log))
  assert.ok(more.length>boundaries.length,'torn line crosses no boundary')
  const recovered=await walk(count+1)
  assert.notEqual(recovered.generation,settled.generation)
  assert.equal(recovered.last.count,count+1)
  assert.equal(recovered.last.complete,true)
  console.log('PASS torn tail hidden, recovery',boundaries.length,'boundaries')

  // Equal inode, mtime and length: а -> я inside each straddling char.
  const original=statSync(log,{bigint:true})
  const image=readFileSync(log)
  for(const b of boundaries){
    assert.deepEqual([image[b-1],image[b]],[0xd0,0xb0])
    const f=openSync(log,'r+')
    try { assert.equal(writeSync(f,Buffer.from([0xd1,0x8f]),0,2,b-1),2) }
    finally { closeSync(f) }
  }
  utimesSync(log,fixed,fixed)
  const current=statSync(log,{bigint:true})
  for(const key of ['ino','mtimeNs','size'])assert.equal(current[key],original[key])
  for(const token of [...recovered.tokens,recovered.generation])assert.equal(await get(token),null)
  const replaced=await walk(count+1)
  assert.notEqual(replaced.generation,recovered.generation)
  assert.equal(replaced.last.count,count+1)
  assert.equal(replaced.last.complete,true)
  for(const token of recovered.tokens)assert.equal(await get(token),null)
  for(const b of boundaries){
    const f=openSync(log,'r+')
    try { assert.equal(writeSync(f,Buffer.from([0xd0,0xb0]),0,2,b-1),2) }
    finally { closeSync(f) }
  }
  utimesSync(log,fixed,fixed)
  const back=await walk(count+1)
  assert.equal(back.last.complete,true)
  assert.deepEqual(await get(back.generation),{kind:'unchanged',generation:back.generation})
  assert.equal(back.generation,recovered.generation)
  assert.equal(await get(replaced.generation),null)
  console.log('PASS equal-length replacement across',boundaries.length,'boundaries, stale cursors, GC warnings',warnings)
} finally {
  if(server?.pid && server.exitCode===null){
    server.kill('SIGKILL')
    await closed
  }
  rmSync(root,{recursive:true,force:true})
}
