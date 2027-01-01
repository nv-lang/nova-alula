// Inputs stay in this tab. The server returns only the public projection of one calculation.
export function mountEditor(root,key,render,origin=null) {
  function add(parent,tag,text='',cls='') {
    const node = document.createElement(tag)
    node.textContent = text
    node.className = cls
    parent.append(node)
    return node
  }
  const editor = add(root,'fieldset','','rehearsal')
  add(editor,'legend','Новый расчёт')
  if(origin)add(editor,'p','Продолжение после шага '+origin.step+'. Шаги вариантов нумеруются с 1. Внешние действия остаются планом. При смене события черновики удаляются.')
  else add(editor,'p','Введите данные и рассчитайте A. Измените одно событие и рассчитайте B. Изменения черновика не меняют готовые расчёты.')
  const controls = add(editor,'div','','sim-buttons')
  function button(parent,text,action) {
    const el = add(parent,'button',text)
    el.type = 'button'
    el.onclick = action
    return el
  }
  const restore = ['A','B'].map((name,i) => button(controls,'Вернуть ввод '+name,() => load(i)))
  if(origin)button(controls,'Взять за A пересчёт журнала',()=>calculate(0,true))
  const input = add(add(editor,'label','Стартовые данные (JSON, необязательно)'),'textarea','','rh-input')
  input.rows = 2
  if(origin)input.parentElement.remove()
  const list = add(editor,'div','','rh-list')
  const more = button(editor,'Добавить событие',() => appendEvent().focus())
  const actions = add(editor,'div','','sim-buttons')
  const run = ['A','B'].map((name,i) => button(actions,'Рассчитать '+name,() => calculate(i)))
  const status = add(root,'p','','rh-status')
  status.setAttribute('role','status')
  const comparison = add(root,'div')
  const slots = []
  const events = []
  const types = {input:'Сигнал',answered:'Ответ',progress:'Ход работы',refused:'Отказ',expired:'Истечение срока'}

  function update() {
    restore.forEach((b,i) => { b.disabled = !slots[i]?.draft })
    run[0].disabled = !!origin && !events.length
    run[1].disabled = !slots[0] || run[0].disabled
    more.disabled = events.length >= 63
    events.forEach(({title},i) => { title.textContent = 'Событие '+(i+1)+' · шаг '+(i+(origin?1:2)) })
  }
  function appendEvent(initial={}) {
    const block = add(list,'fieldset')
    const title = add(block,'legend')
    const field = (name,tag='input') => add(add(block,'label',name),tag)
    const kind = field('Тип','select')
    for (const [value,text] of Object.entries(types)) add(kind,'option',text).value = value
    const name = field('Имя события')
    const request = field('Идентификатор запроса (если есть)')
    const payload = field('Данные события (текст)','textarea')
    const at = field('Отметка времени в мс (необязательно)')
    at.inputMode = 'numeric'
    const fields = {kind,name,request,input:payload,at}
    for (const [k,v] of Object.entries(initial)) fields[k].value = v
    const item = {title,fields}
    events.push(item)
    button(block,'Удалить событие',() => {
      events.splice(events.indexOf(item),1)
      block.remove()
      update()
      more.focus()
    })
    update()
    return name
  }
  function load(i) {
    const draft = slots[i].draft
    input.value = draft.input
    events.length = 0
    list.replaceChildren()
    for (const e of draft.events) appendEvent(e)
    update()
    status.textContent = 'Восстановлен ввод '+(i ? 'B' : 'A')
    if(origin)list.querySelector('select')?.focus()
    else input.focus()
  }
  function read({fields}) {
    const event = {}
    for (const [k,el] of Object.entries(fields)) {
      if (!el.value && k !== 'name') continue
      if (k === 'at' && (!/^\d+$/.test(el.value) || !Number.isSafeInteger(Number(el.value)))) {
        throw Error('Для времени укажите целое число миллисекунд.')
      }
      event[k] = k === 'at' ? Number(el.value) : el.value
    }
    return event
  }
  async function calculate(i,reference=false) {
    if (editor.disabled) return
    const title = i ? 'B' : 'A'
    let draft, body
    try {
      if(reference)body = JSON.stringify({index:origin.index,reference:true})
      else {
        draft = {input:input.value,events:events.map(read)}
        body = JSON.stringify({title,index:origin?.index,events:draft.events,input:input.value.trim() ? JSON.parse(input.value) : undefined})
      }
    } catch (error) {
      status.textContent = error instanceof SyntaxError ? 'Проверьте JSON стартовых данных.' : error.message
      return
    }
    editor.disabled = true
    status.textContent = 'Вычисляем '+title+'…'
    try {
      const response = await fetch('/inspect',{
        method:'POST',headers:{'Content-Type':'application/json','X-Rehearsal':key},body
      })
      if (origin && !origin.valid()) return
      if (!response.ok) {
        const step = response.status === 422 ? (await response.json()).step : null
        status.textContent = response.status === 503 ? 'Расчёт занят. Повторите позже.' :
          response.status === 413 ? 'Слишком большой ввод.' :
          'Вариант '+title+' не рассчитан. Проверьте '+(step ? 'шаг '+step : 'ввод или подключение')+'.'
        return
      }
      const result = await response.json()
      if (origin && !origin.valid()) return
      if(reference && !result.steps.length) {
        status.textContent = 'После этой точки нет принятых событий. Введите продолжение для A.'
        return
      }
      result.title = reference ? 'Пересчёт журнала' : 'Расчёт '+title
      slots[i] = {draft,result}
      comparison.replaceChildren()
      render(comparison,slots.map(s => s.result))
      status.textContent = reference ? 'A восстановлен по принятым событиям. Введите альтернативу для B.' :
        'Рассчитан вариант '+title+' · шагов '+result.steps.length
      update()
    } catch {
      status.textContent = 'Расчёт недоступен. Проверьте локальный процесс.'
    } finally {
      editor.disabled = false
      if (!origin || origin.valid()) run[i].focus()
    }
  }
  if(origin)appendEvent().focus()
  update()
}
