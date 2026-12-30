// A document is local to this dialog. Never feed source-derived nodes into live state.
function mountReader(root,source,name,initialLine=null){
 const lines=source.split(/\r?\n/)
 const sections=[{title:name,line:1,items:[]}],states=new Map(),rules=new Map()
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
     else{table.rows.push({cells,line:i+1});rules.set(i+1,{state:section.id,headers:table.headers,row:cells})}
   }else{table=null;if(l.trim())section.items.push({text:l,line:i+1})}
 }
 const el=(p,t,v='')=>{const e=document.createElement(t);e.textContent=v;p.append(e);return e}
 const btn=(p,label,fn)=>{const b=el(p,'button',label);b.onclick=fn;return b}
 el(root,'h2',name)
 const nav=el(root,'nav'),search=el(root,'input'),body=el(root,'section')
 search.placeholder='Найти состояние или правило';search.setAttribute('aria-label',search.placeholder)
 let chart,mode='Документ',sel=null,node=null
 const modes=['Документ','Правила','Граф','Исходник']
 for(const label of modes)btn(nav,label,()=>show(label))
 // One selection is shared by every mode: sel is the source line of a rule
 // (or any clicked source line), node is the state it belongs to.
 const isTo=h=>/^(to|куда|переход)$/i.test(h)
 const target=rule=>{const j=rule?rule.headers.findIndex(isTo):-1
   return j<0||!rule?null:rule.row[j]==='@same'?rule.state:rule.row[j]}
 const stateAt=n=>{let found=null;for(const s of states.values())if(s.line<=n)found=s.id;return found}
 const pick=n=>{sel=n;node=rules.has(n)?rules.get(n).state:stateAt(n)}
 const mark=(e,on)=>{e.setAttribute('aria-current',String(on));e.style.background=on?'#ddeaff':'';if(on)e.scrollIntoView({block:'center'})}
 function go(n){search.value='';pick(n);show('Исходник')}
 function show(next,focus){
   mode=next;chart?.destroy();chart=null;body.replaceChildren()
   for(const b of nav.children)b.setAttribute('aria-pressed',String(b.textContent===mode))
   search.hidden=mode==='Граф'
   const q=search.value.toLowerCase(),fits=t=>t.toLowerCase().includes(q)
   if(mode==='Исходник'){
     const pre=el(body,'pre')
     lines.forEach((l,i)=>{
       if(!fits(l))return
       const e=el(pre,'div',(i+1)+'   '+l);e.dataset.line=i+1
       if(rules.has(i+1)){e.title='Выбрать правило';e.style.cursor='pointer';e.onclick=()=>{pick(i+1);show('Исходник')}}
       if(sel===i+1)mark(e,true)
     })
     return
   }
   let anchor
   if(mode==='Граф'){
     el(body,'p','Предварительный граф явных переходов. Динамические цели и общие правила проверяйте в документе.')
     const nodes=Array.from(states.keys(),id=>({id,label:id})),edges=[]
     for(const s of states.values())for(const t of s.items)if(t.rows){
       for(const r of t.rows){
         const to=target(rules.get(r.line))
         if(to&&states.has(to))edges.push({from:s.id,to,id:String(r.line),label:'№'+r.line})
       }
     }
     if(!nodes.length){el(body,'p','Нет распознанных заголовков состояний.');return}
     const box=el(body,'div');box.className='canvas'
     let restoring=false
     try{chart=mountGraph(box,{nodes,edges},{onSelect:item=>{
       if(!item||restoring)return
       search.value=''
       if(item.kind==='edge')go(Number(item.id));else{node=item.id;sel=null;show('Документ',item.id)}
     }})}catch{box.remove();el(body,'p','Схему не удалось разместить. Выберите состояние из списка.')}
     // A rule or state chosen elsewhere is restored on the graph.
     const rule=rules.get(sel),hit=rule&&states.has(target(rule))?box.querySelector('[data-kind=edge][data-id="'+sel+'"]'):[...box.querySelectorAll('[data-kind=node]')].find(e=>e.dataset.id===node)
     if(hit){restoring=true;try{hit.dispatchEvent(new MouseEvent('click',{bubbles:true}))}catch{}restoring=false}
     if(rule){const note=el(body,'p','Выбрано правило строки '+sel+(states.has(rule.state)?' в '+rule.state:'')+(target(rule)?' → '+target(rule):'')+' · ')
       btn(note,'Показать в источнике',()=>go(sel))}
     for(const n of nodes){const b=btn(body,n.id,()=>{search.value='';node=n.id;sel=null;show('Документ',n.id)});b.setAttribute('aria-pressed',String(n.id===node))}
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
         const tr=el(t,'tr')
         // A row click selects the rule everywhere; only its line number jumps to the source.
         tr.onclick=e=>{if(e.target.closest('button'))return;pick(r.line);show(mode)}
         btn(el(tr,'td'),String(r.line),()=>go(r.line))
         for(const v of r.cells)el(tr,'td',v).style.whiteSpace='pre-wrap'
         if(r.line===sel){mark(tr,true);anchor=tr}
       }
     }
     if(part.children.length>1||mode==='Документ'&&match){body.append(part);if(s.id===focus)anchor=part}
   }
   if(!body.children.length)el(body,'p','Ничего не найдено')
   if(anchor)anchor.scrollIntoView({block:'center'})
 }
 search.oninput=()=>show(mode)
 if(initialLine===null)show(mode)
 else go(initialLine)
 return ()=>chart?.destroy()
}

// Present only in a local export. Never persist or send the selected file.
function openBoundSource(root, binding, stateIndex, rowIndex) {
  const place = binding.places.find(([i,j]) => i === stateIndex && j === rowIndex)
  const text = add(root, 'p', place ? 'Место привязки в Markdown · строка ' + place[2] :
    'Компилятор не указал однозначную строку. Можно открыть весь документ.')
  const button = add(root, 'button', 'Выбрать и сверить Markdown', 'source-verify')
  const picker = add(root, 'input', '')
  picker.type = 'file'
  picker.accept = '.md'
  picker.hidden = true
  const status = add(root, 'p', '', 'source-result')
  status.setAttribute('role','status')
  button.onclick = () => picker.click()
  picker.onchange = async () => {
    const file = picker.files[0]
    picker.value = ''
    if (!file || button.disabled) return
    button.disabled = true
    try {
      if (file.size > 4194304) throw Error()
      const bytes = await file.arrayBuffer()
      const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
      const hex = Array.from(digest, n => n.toString(16).padStart(2,'0')).join('')
      if (hex !== binding.digest) {
        status.textContent = 'Файл отличается от сверенного документа. Переход отменён.'
        return
      }
      if (!button.isConnected) return
      const source = new TextDecoder('utf-8',{fatal:true}).decode(bytes)
      const box = add(document.body, 'dialog', '', 'local-reader')
      const close = add(box, 'button', 'Вернуться к правилу')
      add(box, 'p', text.textContent + '. Компиляция совпала с деревом. Для библиотеки это может быть строка подключения.')
      const body = add(box, 'div', '')
      let release
      close.onclick = () => box.close()
      box.onclose = () => {
        release?.()
        box.remove()
        if (button.isConnected) button.focus()
      }
      status.textContent = 'Содержимое файла совпало.'
      box.showModal()
      release = mountReader(body, source, 'Сверенный документ', place?.[2] ?? null)
    } catch {
      status.textContent = 'Не удалось сверить файл. Требуется локальный файл до 4 МиБ и доступ к Web Crypto.'
    } finally {
      button.disabled = false
    }
  }
}
