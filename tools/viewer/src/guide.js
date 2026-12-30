const paintGuide = (()=>{
// Static guide of the outgoing transitions of one state. Reads the projection of viewer.nv only:
// states[].node{name,kind,party}, states[].rows/accept, ends, common_events — rows {n,to,event,guard,restart,state}.
// A guard is the outer operator alone; arguments and literals are not in the projection and are never guessed.
// Everything is text: no markup is built from the model. Classes for the CSS:
//   .gd (section) .gd-head (h2) .gd-kind (small) .gd-section .gd-section-title .gd-list
//   .gd-row .gd-row-n (code) .gd-row-event .gd-row-guard .gd-row-target .gd-row-restart
//   .gd-link (button to a state of the schema) .gd-target (a target that is not clickable)
//   .gd-empty (a section without rows) .gd-note (one sentence about the projection) .gd-missing (no state chosen)
const list=v=>Array.isArray(v)?v:[]
const obj=v=>v!==null&&typeof v==='object'?v:{}
const text=v=>typeof v==='string'?v.trim():''
const q=s=>'«'+s+'»'
const guards={
  and:'условие · И',or:'условие · ИЛИ',not:'условие · НЕ',
  'else':'иначе · строка без условия',
  'literal':'условие · литерал, значение скрыто',
  'other':'условие · оператор вне проекции'}
const guardText=g=>!g?'':guards[g]||'условие · внешний оператор '+g
function paintGuide(root,tree,stateName,selectState){
  root.replaceChildren()
  const add=(place,tag,value,cls='')=>{
    const item=document.createElement(tag)
    item.textContent=value
    item.className=cls
    place.append(item)
    return item
  }
  const states=list(obj(tree).states)
  const names=new Set(states.map(s=>text(obj(s.node).name)).filter(Boolean))
  const chosen=text(stateName)
  const s=states.find(x=>text(obj(x.node).name)===chosen)
  if(!s){
    add(root,'p',chosen?'Состояние '+q(chosen)+' отсутствует в схеме этой версии.':'Выберите состояние на схеме.','gd-missing')
    return
  }
  add(root,'h2',chosen,'gd-head')
  const kinds={appeal:'Обращение',operation:'Операция',fork:'Ветвление',end:'Завершение'}
  const kind=[kinds[s.node.kind]||text(s.node.kind),text(s.node.party)].filter(Boolean).join(' · ')
  if(kind)add(root,'small',kind,'gd-kind')
  const section=(title,rows,lead)=>{
    if(!rows.length)return
    const box=add(root,'div','','gd-section')
    add(box,'h3',title,'gd-section-title')
    if(lead)add(box,'p',lead,'gd-lead')

    for(const r of rows){
      const line=add(box,'div','','gd-row')
      add(line,'code','№'+(Number.isInteger(r.n)?r.n:'—'),'gd-row-n')
      add(line,'span',text(r.event)||(title==='Правила завершения'?'Завершение':'Переход'),'gd-row-event')
      const g=guardText(text(r.guard))
      if(g)add(line,'span',g,'gd-row-guard')
      if(r.restart===true)add(line,'span','restart','gd-row-restart')
      const to=text(r.to)
      const target=to==='@same'?chosen:to
      if(target&&names.has(target)&&typeof selectState==='function'){
        const b=add(line,'button','→ '+q(target),'gd-link')
        b.type='button'
        b.dataset.state=target
        b.onclick=()=>selectState(target)
      }else{
        const value=to==='@previous'?'→ предыдущее состояние':to==='@prepare_return'?'→ подготовка возврата':!to&&title==='Правила завершения'?'Завершение машины':!to?'→ без цели':names.has(target)?'→ '+q(target):'→ '+q(target)+' · нет в схеме этой версии'
        add(line,'span',value,'gd-target')
      }
    }
  }
  section('Свои строки',list(s.rows))
  section('При приёме',list(s.accept))
  section('Общие строки',list(tree.common),'Действуют во всех состояниях.')
  section('Правила завершения',list(obj(tree).ends).filter(r=>text(r.state)===chosen))
  if([...list(s.rows),...list(s.accept),...list(tree.common),...list(tree.ends).filter(r=>r.state===chosen)].some(r=>r.guard&&r.guard!=='else'))add(root,'p','Значения внутри условий скрыты.','gd-note')
}
return paintGuide
})()
export {paintGuide}
