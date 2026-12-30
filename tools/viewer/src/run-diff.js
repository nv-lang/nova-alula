// Local, independent captures. Keep the ordinal even for repeated events at one step.
const runDiff = (() => {
  const maxBytes = 128 * 1024 * 1024
  const name = s => typeof s === 'string' && /^[\p{L}_][\p{L}\p{M}\p{N}_.:-]{0,255}$/u.test(s)
  const natural = n => Number.isSafeInteger(n) && n >= 0
  function requireValid(ok) {
    if (!ok) throw new Error('Invalid run')
  }
  function exact(obj, keys) {
    requireValid(obj && Object.keys(obj).length === keys.length && keys.every(k => Object.hasOwn(obj, k)))
  }
  function validate(run) {
    exact(run, ['format', 'machine', 'versions', 'events', 'taken'])
    const {events, versions, taken} = run
    requireValid(run.format === 'alula-run-v1' && name(run.machine))
    requireValid(Array.isArray(events) && events.length && events.length <= 1100000)
    requireValid(Array.isArray(versions) && versions.length && versions[0].start === 0)
    let start = -1
    for (const v of versions) {
      exact(v, ['start', 'revision'])
      requireValid(natural(v.start) && v.start > start && v.start < events.length)
      requireValid(v.revision === null || natural(v.revision))
      start = v.start
    }
    let previous = 0
    for (const e of events) {
      exact(e, ['step', 'code', 'state', 'at'])
      requireValid(natural(e.step) && e.step >= Math.max(1, previous) && name(e.code))
      requireValid(e.state === null || name(e.state))
      requireValid(e.at === null || (natural(e.at) && e.at <= 8640000000000000))
      previous = e.step
    }
    if (taken !== null) {
      requireValid(events.at(-1).code === 'snapshot_ordered' && events.at(-1).state !== null)
      requireValid(Array.isArray(taken) && taken.length <= 4096)
      for (const id of taken) {
        requireValid(typeof id === 'string' && /^[\p{L}_][\p{L}\p{M}\p{N}_.:-]{0,255}#[0-9]{1,10}$/u.test(id))
      }
    }
    return run
  }

  function capture(model) {
    const h = model.history
    const events = h.events.map(({code, record:r}) => ({
      step:r.step, code, state:r.state || null, at:natural(r.at) ? r.at : null
    }))
    const segments = new Map()
    for (const v of model.versions || []) {
      if (!natural(v.start) || v.start >= events.length) continue
      segments.set(v.start, segments.has(v.start) ? null : v.tree?.meta?.revision ?? null)
    }
    if (!segments.has(0)) segments.set(0, model.versions?.length ? null : model.meta.revision)
    const versions = Array.from(segments, ([start, revision]) => ({start, revision})).sort((a,b) => a.start-b.start)
    const last = events.at(-1)
    const taken = last?.code === 'snapshot_ordered' && last.state && last.step === h.step &&
      last.state === h.state && Array.isArray(h.taken) ? h.taken.slice() : null
    return validate({format:'alula-run-v1', machine:model.meta.machine, versions, events, taken})
  }

  function compare(a, b) {
    if (a.machine !== b.machine) return {kind:'incompatible'}
    const count = Math.min(a.events.length, b.events.length)
    for (let i = 0; i < count; i++) {
      const x = a.events[i], y = b.events[i]
      if (x.step !== y.step || x.code !== y.code || x.state !== y.state) {
        return {kind:'different', index:i}
      }
    }
    return a.events.length === b.events.length ? {kind:'equal'} : {kind:'prefix', index:count}
  }

  function interval(events) {
    let longest = null
    for (let i = 1; i < events.length; i++) {
      const from = events[i-1].at, to = events[i].at
      if (from === null || to === null || to < from) continue
      if (!longest || to-from > longest.ms) longest = {ms:to-from, index:i}
    }
    return longest
  }

  function side(box, label, run, index) {
    const panel = add(box, 'section', '', 'rd-' + label.toLowerCase())
    const events = run.events
    add(panel, 'h3', label + ' · ' + run.machine + ' · записей ' + events.length)
    for (let i = Math.max(0, index-1); i <= Math.min(index+1, events.length-1); i++) {
      const e = events[i]
      const rev = run.versions.findLast(v => v.start <= i).revision
      add(panel, i === index ? 'strong' : 'p', '№' + (i+1) + ' · шаг ' + e.step + ' · ' +
        e.code + ' → ' + (e.state ?? 'состояние не указано') +
        (rev === null ? ' · без привязки' : ' · рев. ' + rev))
    }
    if (index >= events.length) add(panel, 'strong', 'Дальше нет записей')
    const last = events.at(-1)
    add(panel, 'p', 'Последняя запись · ' + (last.state ?? last.code))
    if (run.taken !== null) {
      add(panel, 'p', 'Снимок в конце · шаг ' + last.step + ' · ' +
        (run.taken.slice(0, 12).join(', ') || 'строки не отмечены') +
        (run.taken.length > 12 ? ' … всего ' + run.taken.length : ''))
    }
    const gap = interval(events)
    if (gap) add(panel, 'p', 'Максимальный интервал по меткам · ' + gap.ms +
      ' мс между №' + gap.index + ' и №' + (gap.index+1))
  }

  function mount(nav, current) {
    const open = add(nav, 'button', 'Сравнить запуски', 'rd-open')
    const dialog = add(document.body, 'dialog', '', 'compare-dialog run-diff')
    dialog.setAttribute('aria-label', 'Сравнить запуски')
    add(dialog, 'button', 'Закрыть').onclick = () => dialog.close()
    add(dialog, 'h2', 'Сравнить запуски')
    add(dialog, 'p', 'Откройте каждый запуск и сохраните его для сравнения. Выберите два файла здесь. Браузер обрабатывает файлы локально. Подлинность данных, включая строки снимка, не проверяется.')
    const save = add(dialog, 'button', 'Сохранить открытый запуск', 'rd-save')
    const notice = add(dialog, 'p', '')
    notice.setAttribute('role', 'status')
    const inputs = add(dialog, 'div', '', 'rd-columns')
    const swap = add(dialog, 'button', 'Поменять A и B', 'rd-swap')
    const result = add(dialog, 'div', '', 'rd-result')
    result.setAttribute('aria-live', 'polite')
    const slots = ['left','right'].map((cls, i) => {
      const label = add(inputs, 'label', i ? 'B' : 'A')
      const input = add(label, 'input', '', 'rd-' + cls)
      input.type = 'file'
      input.accept = '.json'
      const slot = {input, version:0}
      input.onchange = async () => {
        const version = ++slot.version
        const file = input.files[0]
        slot.run = null
        slot.invalid = false
        paint()
        if (!file) return
        try {
          requireValid(file.size <= maxBytes)
          const data = await file.arrayBuffer()
          if (slot.version !== version) return
          slot.run = validate(JSON.parse(new TextDecoder('utf-8', {fatal:true}).decode(data)))
        } catch {
          if (slot.version !== version) return
          slot.invalid = true
        }
        paint()
      }
      return slot
    })

    function paint() {
      result.replaceChildren()
      delete result.dataset.index
      const [a,b] = slots.map(s => s.run)
      swap.disabled = !a || !b
      const diff = slots.some(s => s.invalid) ? {kind:'invalid'} :
        swap.disabled ? {kind:'empty'} : compare(a,b)
      result.dataset.kind = diff.kind
      if (diff.index !== undefined) result.dataset.index = diff.index
      const titles = {
        empty:'Выберите обе записи для сравнения.',
        invalid:'Не удалось прочитать файл запуска. Проверьте формат и размер до 128 МиБ.',
        incompatible:'Выбраны разные машины. Выберите два запуска одной машины.',
        equal:'Шаги, события и состояния совпадают в доступных записях.',
        prefix:'Общее начало совпадает. Одна история короче, продолжение сравнить нельзя.',
        different:'Первое наблюдаемое различие · запись №' + (diff.index+1)
      }
      add(result, 'h3', titles[diff.kind])
      if (swap.disabled || diff.kind === 'incompatible') return
      if (a.versions.length !== b.versions.length || a.versions.some((v,i) =>
        v.start !== b.versions[i].start || v.revision !== b.versions[i].revision)) {
        add(result, 'p', 'Различаются ревизии или границы участков. Одинаковый номер строки может означать разные правила.')
      }
      if (a.taken && b.taken && JSON.stringify(a.taken) !== JSON.stringify(b.taken)) {
        add(result, 'p', 'Конечные снимки указывают разные списки строк.')
      }
      const box = add(result, 'div', '', 'rd-columns')
      side(box, 'A', a, diff.index ?? a.events.length-1)
      side(box, 'B', b, diff.index ?? b.events.length-1)
      add(result, 'p', 'Сравниваем по порядку записей. Время и ревизии показаны отдельно. ' +
        'Строки конечного снимка относятся только к его шагу. По этим данным нельзя установить причину выбора правила.')
    }
    swap.onclick = () => {
      const [a,b] = slots
      const files = a.input.files
      a.input.files = b.input.files
      b.input.files = files
      const run = a.run
      a.run = b.run
      b.run = run
      paint()
    }
    save.onclick = () => {
      try {
        const run = capture(current())
        const blob = new Blob([JSON.stringify(run)], {type:'application/json'})
        requireValid(blob.size <= maxBytes)
        const link = document.createElement('a')
        link.href = URL.createObjectURL(blob)
        link.download = 'alula-run.json'
        link.click()
        setTimeout(() => URL.revokeObjectURL(link.href), 10000)
        notice.textContent = 'Сохранено записей · ' + run.events.length
      } catch {
        notice.textContent = 'Не удалось сохранить историю в пределах формата сравнения.'
      }
    }
    dialog.onclose = () => {
      for (const s of slots) {
        s.version++
        s.input.value = ''
        s.run = null
        s.invalid = false
      }
      paint()
      open.focus()
    }
    open.onclick = () => {
      save.disabled = !current()?.history?.events?.length
      notice.textContent = save.disabled ? 'В открытой схеме нет истории для сохранения.' :
        'В файл войдут названия машины, событий, состояний, номера строк, ревизии и время.'
      paint()
      dialog.showModal()
    }
  }
  return {mount, validate, capture, compare, interval}
})()
export {runDiff}
