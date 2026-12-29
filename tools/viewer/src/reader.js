// A document is local to this dialog. Never feed source-derived nodes into live state.
function mountReader(root,source,name){
 const lines=source.split(/\r?\n/)
 const sections=[{title:name,line:1,items:[]}],states=new Map()
 let fence=false,table
 for(const [i,l] of lines.entries()){
   if(/^\s*```/.test(l)){fence=!fence;table=null;continue}
   const head=!fence&&l.match(/^(#{1,6})\s+(.+)/)
   if(head){
     const title=head[2],section={title,line:i+1,items:[]}
     const state=title.match(/^([^\s]+)\s+—\s+(.+)/)
     if(state&&head[1]==='###'){section.id=state[1];states.set(section.id,section)}
     sections.push(section);table=null;continue
   }
   const section=sections.at(-1)
   if(!fence&&/^\s*\|/.test(l)){
     if(/^\s*\|[-: |]+$/.test(l))continue
     const cells=l.trim().slice(1).replace(/\|$/,'').split(/(?<!\\)\|/).map(x=>x.trim().replaceAll('\\|','|').replace(/<br\s*\/?>/gi,'\n'))
     if(!table){table={headers:cells,rows:[]};section.items.push(table)}
     else table.rows.push({cells,line:i+1})
   }else{table=null;if(l.trim())section.items.push({text:l,line:i+1})}
 }
 const el=(p,t,v='')=>{const e=document.createElement(t);e.textContent=v;p.append(e);return e}
 const btn=(p,label,fn)=>{const b=el(p,'button',label);b.onclick=fn;return b}
 el(root,'h2',name)
 const nav=el(root,'nav'),search=el(root,'input'),body=el(root,'section')
 search.placeholder='Найти состояние или правило';search.setAttribute('aria-label',search.placeholder)
 let chart,mode='Документ'
 const modes=['Документ','Правила','Граф','Исходник']
 for(const label of modes)btn(nav,label,()=>show(label))
 function go(n){
   search.value='';show('Исходник')
   const line=body.querySelector('[data-line="'+n+'"]')
   if(line){line.style.background='#ddeaff';line.scrollIntoView({block:'center'})}
 }
 function show(next,focus){
   mode=next;chart?.destroy();chart=null;body.replaceChildren()
   for(const b of nav.children)b.setAttribute('aria-pressed',String(b.textContent===mode))
   search.hidden=mode==='Граф'
   const q=search.value.toLowerCase(),fits=t=>t.toLowerCase().includes(q)
   if(mode==='Исходник'){
     const pre=el(body,'pre')
     lines.forEach((l,i)=>{if(fits(l))el(pre,'div',(i+1)+'   '+l).dataset.line=i+1})
     return
   }
   let target
   if(mode==='Граф'){
     el(body,'p','Предварительный граф явных переходов. Динамические цели и общие правила проверяйте в документе.')
     const nodes=Array.from(states.keys(),id=>({id,label:id})),edges=[]
     for(const s of states.values())for(const t of s.items)if(t.rows){
       const j=t.headers.findIndex(h=>/^(to|куда|переход)$/i.test(h))
       for(const r of t.rows){
         const to=r.cells[j]==='@same'?s.id:r.cells[j]
         if(states.has(to))edges.push({from:s.id,to,id:String(r.line),label:'№'+r.line})
       }
     }
     if(!nodes.length){el(body,'p','Нет распознанных заголовков состояний.');return}
     const box=el(body,'div');box.className='canvas'
     try{chart=mountGraph(box,{nodes,edges},{onSelect:item=>{
       if(!item)return
       search.value=''
       if(item.kind==='edge')go(Number(item.id));else show('Документ',item.id)
     }})}catch{box.remove();el(body,'p','Схему не удалось разместить. Выберите состояние из списка.')}
     for(const n of nodes)btn(body,n.id,()=>{search.value='';show('Документ',n.id)})
     return
   }
   for(const s of sections){
     const part=document.createElement('section')
     el(part,'h3',s.title)
     const match=fits(s.title)
     for(const item of s.items){
       if(!item.rows){if(mode==='Документ'&&(match||fits(item.text)))el(part,'pre',item.text);continue}
       if(mode==='Правила'&&!item.headers.some(h=>/^(to|куда|переход|actions|действия|condition|условие|event|событие)$/i.test(h)))continue
       const rows=item.rows.filter(r=>match||r.cells.some(fits))
       if(!rows.length)continue
       const wrap=el(part,'div');wrap.style.overflow='auto'
       const t=el(wrap,'table'),head=el(t,'tr')
       for(const h of ['Строка',...item.headers])el(head,'th',h)
       for(const r of rows){
         const tr=el(t,'tr');btn(el(tr,'td'),String(r.line),()=>go(r.line))
         for(const v of r.cells)el(tr,'td',v).style.whiteSpace='pre-wrap'
       }
     }
     if(part.children.length>1||mode==='Документ'&&match){body.append(part);if(s.id===focus)target=part}
   }
   if(!body.children.length)el(body,'p','Ничего не найдено')
   if(focus)target?.scrollIntoView()
 }
 search.oninput=()=>show(mode)
 show(mode)
 return ()=>chart?.destroy()
}
