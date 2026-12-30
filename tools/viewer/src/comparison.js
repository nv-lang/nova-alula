// A local compare report describes one replay, never the active instance.
// Retain only public, bounded fields. Never render paths, arguments or payloads.
const compareReplay = (() => {
  const labels = new Map([
    ['transition', 'Переход'], ['matched_rows', 'Выбор правила'],
    ['planned_orders', 'Запланированные действия'], ['after', 'Состояние после шага']
  ])
  const actions = new Map([
    ['send', 'Отправка'], ['cancel', 'Отмена'], ['journal', 'Журнал'],
    ['save', 'Сохранение'], ['signal', 'Сигнал'], ['finish', 'Завершение'],
    ['refusal', 'Отказ']
  ])
  function requireField(condition) {
    if (!condition) throw Error('Некорректный отчёт сравнения')
  }
  function display(field, value) {
    if (field === 'planned_orders') {
      requireField(Array.isArray(value))
      const names = value.slice(0, 20).map(order => {
        const name = actions.get(order?.kind) ?? 'Действие'
        const term = order?.idle_term
        return order?.kind === 'send' && Number.isSafeInteger(term) && term >= 0
          ? name + ' · ожидание ' + term + ' мс' : name
      })
      if (value.length > names.length) names.push('Ещё ' + (value.length - names.length))
      return names.join(' → ') || 'Нет действий'
    }
    if (field === 'matched_rows') {
      requireField(Array.isArray(value))
      const rows = value.slice(0, 20).map(id =>
        typeof id === 'string' && /^[\p{L}\p{N}_:.-]{1,100}#\d{1,8}$/u.test(id) ? id : 'Строка скрыта')
      return rows.join(' → ') || 'Строк нет'
    }
    if (field === 'transition') return value === 'go' ? 'Переход' : value === 'stay' ? 'Остались' : 'Скрыто'
    return 'Данные состояния скрыты'
  }
  function project(report) {
    requireField(report?.format === 'alula-compare-report' && report.version === 1 && report.values === 'digested')
    const {steps, summary} = report
    requireField(Array.isArray(steps) && steps.length === summary?.steps && typeof summary.truncated === 'boolean')
    const pins = ['old', 'new'].map(side => {
      const pin = report.versions?.[side]?.sha256
      requireField(typeof pin === 'string' && /^[a-f0-9]{64}$/.test(pin))
      return pin
    })
    const counts = {same: 0, divergent: 0, incomplete: 0}
    let first, gap
    for (const [i, step] of steps.entries()) {
      requireField(step?.index === i && typeof step.status === 'string' && Object.hasOwn(counts, step.status))
      counts[step.status]++
      if (step.status === 'incomplete') gap ??= i
      if (step.status !== 'divergent') continue
      requireField(Array.isArray(step.fields) && step.fields.length > 0 &&
        new Set(step.fields).size === step.fields.length && step.fields.every(key => labels.has(key)))
      first ??= step
    }
    requireField(Object.keys(counts).every(key => counts[key] === summary[key]))
    requireField(summary.compared === counts.same + counts.divergent)
    const diff = summary.first_divergence
    requireField(first ? first.index === diff?.step && JSON.stringify(first.fields) === JSON.stringify(diff.fields)
      : diff === null)
    const changes = (first?.fields || []).map(field => {
      const pair = diff[field]
      requireField(pair && Object.hasOwn(pair, 'old') && Object.hasOwn(pair, 'new'))
      return [labels.get(field), display(field, pair.old), display(field, pair.new)]
    })
    return {pins, counts, changes, step: first?.index, gap, truncated: summary.truncated}
  }
  function mount(nav) {
    const button = add(nav, 'button', 'Сравнить версии', 'compare-open')
    const panel = add(document.body, 'dialog', '', 'compare-dialog')
    panel.setAttribute('aria-label', 'Сравнение версий на одной истории')
    add(panel, 'button', 'Закрыть', 'compare-close').onclick = () => panel.close()
    add(panel, 'h2', 'Две версии · одна история')
    add(panel, 'p', 'Откройте JSON от alula compare без --values. Файл остаётся в браузере. Отчёт не привязывается к открытому запуску.')
    const file = add(panel, 'input', '', 'compare-input')
    file.type = 'file'
    file.accept = '.json'
    file.setAttribute('aria-label', 'Отчёт alula compare')
    const result = add(panel, 'section', '', 'compare-result')
    result.setAttribute('aria-live', 'polite')
    let generation = 0
    panel.onclose = () => {
      generation++
      file.value = ''
      result.replaceChildren()
      button.focus()
    }
    button.onclick = () => panel.showModal()
    file.onchange = async () => {
      const token = ++generation
      result.replaceChildren()
      try {
        const source = file.files[0]
        if (!source || source.size > 16 * 1024 * 1024) throw Error()
        const data = project(JSON.parse(await source.text()))
        if (token !== generation) return
        const partial = data.gap !== undefined || data.truncated
        const title = data.step !== undefined ? 'Первое найденное расхождение · шаг ' + data.step
          : partial ? 'Сравнение неполное' : data.counts.same ? 'Сравнённые шаги совпадают' : 'Нет шагов для сравнения'
        add(result, 'h3', title)
        add(result, 'p', 'По отчёту CLI. Совпало ' + data.counts.same + ' · различаются ' +
          data.counts.divergent + ' · не сопоставлены ' + data.counts.incomplete)
        if (data.gap !== undefined) add(result, 'p', 'Первый пробел · шаг ' + data.gap, 'compare-gap')
        if (data.truncated) add(result, 'p', 'История оборвана', 'compare-gap')
        const sides = add(result, 'div', '', 'compare-sides')
        for (const [i, pin] of data.pins.entries()) {
          const box = add(sides, 'section', '', 'compare-side')
          add(box, 'strong', i ? 'Новая версия' : 'Прежняя версия')
          add(box, 'code', pin)
          for (const row of data.changes) {
            add(box, 'h4', row[0])
            add(box, 'p', row[i + 1])
          }
        }
        if (data.changes.some(row => row[1] === row[2]))
          add(result, 'p', 'Отчёт указывает на различие в скрытых полях. Показаны только безопасные части.')
      } catch {
        if (token === generation) result.textContent = 'Отчёт не принят. Проверьте формат, сводку и размер до 16 МиБ.'
      }
    }
  }
  return {project, mount}
})()
export {compareReplay}
