// Browser acceptance only. Communicate with Chromium over private pipes.
import {spawn,execFileSync} from 'node:child_process'
import {mkdtempSync,writeFileSync,readdirSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {setTimeout as wait} from 'node:timers/promises'
import assert from 'node:assert/strict'

async function until(test,reason){
  for(let n=0;n<100;n++){
    if(await test())return
    await wait(100)
  }
  throw Error(reason)
}

export async function openBrowser(binary){
  const profile=mkdtempSync(join(tmpdir(),'viewer-browser-'))
  const child=spawn(binary,['--headless','--disable-gpu','--disable-background-networking',
    '--remote-debugging-pipe','--user-data-dir='+profile,'about:blank'],
    {stdio:['ignore','ignore','inherit','pipe','pipe']})
  let id=0,sessionId,buffer='',failure
  const queue=new Map()
  const exited=new Promise(resolve=>{
    child.once('error',e=>{failure=e;resolve()})
    child.once('exit',()=>{failure=Error('Chromium exited');resolve()})
  })
  for(const pipe of child.stdio.slice(3)){
    pipe.on('error',e=>{failure=e})
  }
  child.stdio[4].setEncoding('utf8').on('data',data=>{
    buffer+=data
    let pos
    while((pos=buffer.indexOf('\0'))>=0){
      const packet=JSON.parse(buffer.slice(0,pos))
      buffer=buffer.slice(pos+1)
      if(packet.method==='Runtime.exceptionThrown')failure=Error(packet.params.exceptionDetails.text)
      queue.get(packet.id)?.(packet)
    }
  })
  function call(method,params={}){
    if(failure)throw failure
    return new Promise((ok,fail)=>{
      const seq=++id
      const timer=setTimeout(()=>{queue.delete(seq);fail(failure||Error(method+' timed out'))},10000)
      queue.set(seq,p=>{
        clearTimeout(timer)
        queue.delete(seq)
        if(p.error)fail(Error(p.error.message))
        else ok(p.result)
      })
      child.stdio[3].write(JSON.stringify({id:seq,method,params,sessionId})+'\0')
    })
  }
  async function evaluate(expression){
    const value=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
    if(value.exceptionDetails)throw Error(value.exceptionDetails.exception?.description||expression)
    return value.result.value
  }
  async function visit(url){
    const nav=await call('Page.navigate',{url})
    assert.ok(!nav.errorText,nav.errorText)
    await until(()=>evaluate('location.href==='+JSON.stringify(url)+' && document.readyState==="complete" && !!document.querySelector(".canvas svg")'),'load '+url)
    await evaluate('document.fonts.ready.then(()=>true)')
  }
  async function close(){
    child.kill()
    await exited
    rmSync(profile,{recursive:true,force:true,maxRetries:3})
  }
  try{
    const {targetId}=await call('Target.createTarget',{url:'about:blank'})
    ;({sessionId}=await call('Target.attachToTarget',{targetId,flatten:true}))
    await call('Runtime.enable')
    await call('Network.enable')
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]})
    return {close,call,visit,evaluate}
  }catch(e){await close();throw e}
}

export async function inspectBrowser(binary,viewer,root,endpoint,pilot,cases){
  const {close,call,visit,evaluate}=await openBrowser(binary)
  try{
    const files=cases?readdirSync(cases).filter(x=>x.endsWith('.html')).map(x=>join(cases,x)):readdirSync('examples').filter(x=>x.endsWith('.alula.json')).map(x=>resolve('examples',x))
    assert.ok(files.length)
    if(pilot&&!cases)files.push(resolve(pilot))
    if(!cases)files.push(join(root,'.alula','live195'))
    const exportPath=join(root,'case.html')
    const summary=[]
    for(const width of [1360,360]){
      await call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width===360})
      for(const [index,file] of files.entries()){
        if(!cases)writeFileSync(exportPath,execFileSync(viewer,[file],{timeout:30000,maxBuffer:16000000}))
        await visit(pathToFileURL(cases?file:exportPath).href+'?case='+index+'&width='+width)
        const geometry=await evaluate('('+measure.toString()+')()')
        assert.deepEqual(geometry.issues,[],width+' '+file+' '+JSON.stringify(geometry.issues))
        const zoom=await evaluate('('+measureZoom.toString()+')()')
        assert.ok(zoom.larger>zoom.start && Math.abs(zoom.back-zoom.start)<0.1,'zoom round trip')
        assert.ok(zoom.native && Math.abs(zoom.plain-zoom.start)<0.1,'ordinary wheel stays native')
        assert.ok(zoom.handled && zoom.ctrl>zoom.plain,'Ctrl + wheel zooms')
        assert.ok(zoom.widthOverflow<=1,'fit width')
        assert.ok(zoom.overflow<=1 && Math.abs(zoom.fit-zoom.reset)<0.1,'fit entire graph '+width+' '+index+' '+JSON.stringify(zoom))
        summary.push({width,index,...geometry})
        await evaluate("document.querySelector('[data-kind=node]').focus()")
        for(const type of ['keyDown','keyUp'])await call('Input.dispatchKeyEvent',{type,key:'Enter',code:'Enter',windowsVirtualKeyCode:13})
        assert.equal(await evaluate("document.querySelector('[data-kind=node][aria-pressed=true]')?.dataset.id===document.querySelector('.detail h2')?.textContent"),true)
        assert.equal(await evaluate('document.getAnimations().length'),0)
      }
    }
    writeFileSync(join(root,'geometry.json'),JSON.stringify(summary,null,2))
    console.log('Geometry PASS',summary.length,'views, labels',summary.reduce((n,r)=>n+r.labels,0))
    await visit(endpoint+'/')
    const text=cls=>evaluate('document.querySelector(".'+cls+'").textContent')
    assert.match(await text('status'),/Wait/)
    await evaluate('document.querySelector(".follow").click()')
    const cursor=await text('status')
    await call('Network.setBlockedURLs',{urls:['*/model']})
    await until(async()=>/Обрыв/.test(await text('mode')),'disconnect')
    return {close,async reconnect(expected){
      await call('Network.setBlockedURLs',{urls:[]})
      await until(async()=>/В эфире/.test(await text('mode'))&&(await text('number')).endsWith('/ '+expected),'reconnect')
      assert.equal(await text('status'),cursor)
      await evaluate('document.querySelector(".follow").click()')
      assert.match(await text('status'),/Done/)
      await wait(950)
      assert.equal(await text('number'),expected+' / '+expected)
      assert.equal(await evaluate('document.querySelectorAll(".track button").length'),expected)
      console.log('Browser PASS Wait, pause, disconnect, resume, reconnect, Done')
    }}
  }catch(e){await close();throw e}
}

function measure(){
  const all=q=>[...document.querySelectorAll(q)]
  const nodes=all('[data-kind=node] rect'),labels=all('[data-kind=edge] text')
  const box=e=>e.getBoundingClientRect()
  const view=box(document.querySelector('.canvas svg'))
  const issues=[]
  if(!nodes.length||labels.length!==all('[data-kind=edge]').length)issues.push('missing elements')
  if(document.documentElement.scrollWidth>innerWidth)issues.push('page overflow')
  for(const [i,l] of labels.entries()){
    const b=box(l)
    if(!b.width||b.left<view.left||b.right>view.right||b.top<view.top||b.bottom>view.bottom)issues.push('clip '+i)
    for(const other of [...labels.slice(i+1),...nodes]){
      const o=box(other)
      if(Math.min(b.right,o.right)>Math.max(b.left,o.left)&&Math.min(b.bottom,o.bottom)>Math.max(b.top,o.top))issues.push('collision '+i)
    }
  }
  return {nodes:nodes.length,labels:labels.length,minHeight:Math.min(...labels.map(x=>box(x).height)),issues}
}

// Reading mode can scroll. Only the explicit fit commands constrain the viewport.
function measureZoom(){
  const view=document.querySelector('.canvas > div')
  const width=()=>view.querySelector('[data-kind=node] rect').getBoundingClientRect().width
  function press(key){
    document.querySelector('.'+key).click()
    return width()
  }
  const start=width(),larger=press('closer'),back=press('farther')
  const target=view.querySelector('[data-kind=node] rect')
  const box=target.getBoundingClientRect()
  const wheel=ctrlKey=>target.dispatchEvent(new WheelEvent('wheel',{
    bubbles:true,cancelable:true,ctrlKey,deltaY:-90,clientX:box.left,clientY:box.top,
  }))
  const native=wheel(false),plain=width()
  const handled=!wheel(true),ctrl=width()
  press('fit-width')
  const widthOverflow=view.scrollWidth-view.clientWidth
  const fit=press('fit')
  press('closer')
  const reset=press('fit')
  const overflow=Math.max(view.scrollHeight-view.clientHeight,view.scrollWidth-view.clientWidth)
  return {start,larger,back,native,plain,handled,ctrl,widthOverflow,fit,reset,overflow}
}
