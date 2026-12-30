// Local, independently selected engine journals. Do not mix with the open model.
export function executionForest(files){
  const runs=new Map()
  for(const file of files){
    if(!file.endsWith('\n'))throw Error('Незавершённая запись')
    const calls=new Map(),events=[]
    let trace,name,finished=false
    for(const line of file.slice(0,-1).split('\n')){
      const e=JSON.parse(line),code=e.event?.code
      if(!e.trace||typeof e.trace!=='string'||typeof code!=='string'||!Number.isSafeInteger(e.step))throw Error('Неверная запись')
      if(!trace)trace=e.trace
      if(trace!==e.trace)throw Error('Смешаны запуски')
      if(code==='machine_started'){
        if(name||!e.event.params?.machine||typeof e.event.params.machine!=='string')throw Error('Некорректный старт')
        name=e.event.params.machine
      }
      if(code==='request_ordered'){
        if(typeof e.request!=='string'||!e.request||calls.has(e.request))throw Error('Неоднозначный запрос')
        calls.set(e.request,e.step)
      }
      if(code==='machine_finished')finished=true
      events.push({code,record:{step:e.step,at:e.at,state:typeof e.state==='string'?e.state:'',request:typeof e.request==='string'?e.request:''}})
    }
    if(!name||runs.has(trace))throw Error('Нет старта или повтор трассы')
    runs.set(trace,{name,calls,events,finished,children:[]})
  }
  const linked=new Set()
  for(const [trace,parent] of runs)for(const [id,step] of parent.calls){
    const child=runs.get(trace+'/'+id)
    if(!child)continue
    if(linked.has(child))throw Error('Два родителя')
    linked.add(child)
    parent.children.push({step,child})
  }
  return [...runs.values()].filter(r=>!linked.has(r))
}

function installFamily(nav){
  const picker=document.createElement('input')
  picker.type='file';picker.multiple=true;picker.hidden=true
  const trigger=add(nav,'button','Дерево запусков')
  nav.append(picker)
  trigger.onclick=()=>picker.click()
  const modal=add(document.body,'dialog','','local-reader')
  add(modal,'button','Закрыть').onclick=()=>modal.close()
  add(modal,'h2','Связи по локальным журналам')
  add(modal,'p','Выберите файлы .events родителя и дочерних машин. Связь требует совпадения трассы и запроса. Отдельная вершина может означать, что журнал родителя отсутствует. Файлы не сверяются с текущим запуском.')
  const tree=add(modal,'section',''),detail=add(modal,'section','')
  modal.onclose=()=>{tree.replaceChildren();detail.replaceChildren()}
  picker.onchange=async()=>{
    const files=[...picker.files];picker.value=''
    if(!files.length)return
    modal.showModal()
    try{
      if(files.length>128||files.reduce((n,f)=>n+f.size,0)>16777216)throw Error()
      const roots=executionForest(await Promise.all(files.map(f=>f.text())))
      if(!modal.open)return
      function branch(parent,r,step){
        const node=add(parent,'li','')
        const label=(step==null?'':'Шаг родителя '+step+' → ')+r.name
        const b=add(node,'button',label)
        add(node,'span',r.finished?' · финиш записан':' · нет записи о финише')
        b.onclick=()=>{
          detail.replaceChildren()
          add(detail,'h3',label)
          const panel=add(detail,'div','')
          function select(i){panel.replaceChildren();mountTimeview(panel,{history:{events:r.events}},i,select)}
          select(r.events.length-1)
        }
        if(r.children.length){
          const list=add(node,'ul','')
          for(const link of r.children)branch(list,link.child,link.step)
        }
      }
      const list=add(tree,'ul','')
      for(const root of roots)branch(list,root,null)
    }catch{tree.replaceChildren();add(tree,'p','Нужны полные однозначные журналы Alula с событием старта. До 128 файлов, суммарно до 16 МиБ.')}
  }
}
