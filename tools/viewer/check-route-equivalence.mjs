// Compare the actual SVG produced by two local NovaUI clients in the same browser.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {openBrowser} from './browser.mjs'

const paths=process.argv.slice(2)
assert.equal(paths.length,2,'node check-route-equivalence.mjs BASE.js CANDIDATE.js')
const sources=paths.map(path=>readFileSync(path,'utf8'))
for(const src of sources)console.log(createHash('sha256').update(src).digest('hex'))
const browser=await openBrowser(process.env.CHROMIUM)
try{
  for(const [index,src] of sources.entries()){
    const url='data:text/javascript;base64,'+Buffer.from(src).toString('base64')
    await browser.evaluate(`import('${url}').then(m=>{globalThis.graph${index}=m.mountGraph})`)
  }
  function draw(index,direction,width,stride){
    const nodes=Array.from({length:24},(_,i)=>({id:'s'+i,label:'State '+i}))
    const edges=[]
    const link=(i,j)=>edges.push({from:nodes[i].id,to:nodes[j].id,id:'e'+edges.length})
    for(let i=1;i<nodes.length;i++){
      link(i-1,i)
      if(i%stride===0)link(i,Math.floor(i/3))
    }
    link(4,4)
    link(2,3)
    const root=document.createElement('div')
    root.style.cssText='height:700px;width:'+width+'px'
    document.body.append(root)
    const chart=globalThis['graph'+index](root,{nodes,edges},{direction})
    try{
      const groups=[...root.querySelectorAll('[data-kind=edge]')]
      return {count:edges.length,paths:groups.map(g=>[
        g.dataset.id,...[...g.querySelectorAll('path,polygon,text')].map(e=>
          ['d','points','x','y','transform'].map(k=>e.getAttribute(k)))
      ])}
    }finally{chart.destroy();root.remove()}
  }
  for(const direction of ['horizontal','vertical'])for(const width of [360,1360])for(const stride of [1,8]){
    const render=i=>browser.evaluate('('+draw+')('+[i,JSON.stringify(direction),width,stride].join(',')+')')
    const a=await render(0),b=await render(1)
    assert.equal(a.paths.length,a.count)
    assert.ok(a.paths.every(row=>row.slice(1).some(attrs=>attrs[0])))
    assert.deepEqual(b,a)
    console.log(direction,width,stride,a.count,'edges identical')
  }
}finally{await browser.close()}
