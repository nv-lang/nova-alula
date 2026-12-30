// The planner only sees projected, explicit state rows. Conditions are never run.
export function routePlan(states, edges, start) {
  const links = new Map(states.map(s => [s.node.name, []]))
  const ends = new Set(states.filter(s => s.node.kind === 'end').map(s => s.node.name))
  const previous = new Map()
  const queue = []
  if (links.has(start)) {
    previous.set(start, null)
    queue.push(start)
  }
  for (const edge of edges) {
    if (links.has(edge.to)) links.get(edge.from)?.push(edge)
  }
  for (let i = 0; i < queue.length; i++) {
    if (ends.has(queue[i])) continue
    for (const edge of links.get(queue[i])) {
      if (previous.has(edge.to)) continue
      previous.set(edge.to, edge)
      queue.push(edge.to)
    }
  }
  return {
    goals: queue.filter(id => ends.has(id)),
    path(goal) {
      if (!ends.has(goal) || !previous.has(goal)) return null
      const result = []
      for (let edge = previous.get(goal); edge; edge = previous.get(edge.from)) result.push(edge)
      return result.reverse()
    }
  }
}

export function replayBounds(model, cursor, version) {
  const size = model?.history?.events?.length || 0
  if (!Number.isSafeInteger(cursor) || cursor < 0 || cursor >= size) return null
  if (!model.versions?.length) return [0, size - 1]
  if (!version?.tree) return null
  const i = model.versions.indexOf(version)
  const start = version.start
  let end = size - 1
  for (const entry of model.versions) {
    if (Number.isSafeInteger(entry?.start) && entry.start > start) end = Math.min(end, entry.start - 1)
  }
  if (i < 0 || !Number.isSafeInteger(start) || start < 0 || cursor < start || cursor > end || end >= size) return null
  return [start, end]
}

function mountRouteTools() {
  const host = $('route-tools')
  const proof = add(host, 'div', '', 'route-proof')
  const observed = add(host, 'div', '', 'route-recorded')
  const panel = add(host, 'details', '', 'route-plan')
  add(panel, 'summary', 'Как дойти до результата?')
  const label = add(panel, 'label', 'Из ')
  const start = add(label, 'strong', '', 'route-start')
  label.append(' в ')
  const goal = add(label, 'select', '', 'route-goal')
  const note = add(panel, 'p', '')
  const steps = add(panel, 'div', '', 'route-steps')
  let marked = new Set()
  function highlightPath() {
    for (const g of viewport.querySelectorAll('[data-kind=edge]')) {
      g.classList.toggle('route-possible', panel.open && marked.has(g.dataset.id))
    }
  }
  panel.ontoggle = highlightPath
  function reset() {
    host.hidden = true
    panel.open = false
    marked.clear()
    goal.replaceChildren()
    steps.replaceChildren()
    start.textContent = proof.textContent = observed.textContent = note.textContent = ''
    goal.onchange = null
  }
  function show({states, edges, name, taken, index, history, bounds, select}) {
    host.hidden = false
    proof.hidden = !taken.size
    proof.replaceChildren()
    if (taken.size) {
      proof.append('Строки последнего снимка · ')
      const links = new Map(edges.map(e => [e.id, e]))
      for (const id of taken) {
        const edge = links.get(id)
        if (edge) add(proof, 'button', id).onclick = () => select(edge)
        else add(proof, 'span', id + ' ')
      }
    }
    const records = []
    if (bounds) {
      for (let n = Math.max(bounds[0], index - 7); n <= index; n++) {
        const id = history.events[n]?.record?.state
        if (!id) { records.length = 0; continue }
        if (id !== records.at(-1)) records.push(id)
      }
    }
    const visited = new Set(records)
    for (const node of viewport.querySelectorAll('[data-kind=node]')) {
      node.classList.toggle('route-visited', visited.has(node.dataset.id))
    }
    observed.hidden = !records.length
    observed.textContent = records.length ? 'Состояния в последних записях · ' + records.join(' → ') : ''
    const plan = routePlan(states, edges, name)
    const previous = start.textContent === name ? goal.value : ''
    start.textContent = name
    goal.replaceChildren()
    for (const target of plan.goals) add(goal, 'option', target).value = target
    if (plan.goals.includes(previous)) goal.value = previous
    label.hidden = !plan.goals.length
    function draw() {
      const selected = steps.contains(document.activeElement) ? document.activeElement.dataset.rule : null
      const path = plan.path(goal.value)
      steps.replaceChildren()
      marked = new Set(path?.map(e => e.id))
      highlightPath()
      note.textContent = !path ? 'Из «' + name + '» по стрелкам схемы нет пути к конечному состоянию.' :
        !path.length ? 'Выбрано конечное состояние.' :
        'Фиолетовым показан один из кратчайших путей по стрелкам. Условия не проверялись. Это возможный путь, а не история выполнения.'
      for (const edge of path || []) {
        const b = add(steps, 'button', edge.from + ' → ' + edge.to + ' · ' +
          transitionName(edge.rule) + ' · №' + edge.rule.n, 'route-step')
        b.dataset.rule = edge.id
        b.onclick = () => select(edge)
        if (edge.id === selected) b.focus({preventScroll:true})
      }
    }
    goal.onchange = draw
    draw()
  }
  return {show, reset}
}

function mountPlayback() {
  const button = $('replay')
  const speed = add($('replay-options'), 'select', '', 'replay-speed')
  speed.setAttribute('aria-label', 'Скорость воспроизведения событий')
  for (const n of [0.5, 1, 2, 4]) add(speed, 'option', n + '×').value = String(n)
  speed.value = '1'
  speed.title = 'При 1× показывается одно событие в секунду, независимо от времени в журнале'
  let clock = null
  let limit = -1
  const range = () => replayBounds(model, cursor, versionAt(model, cursor))
  function stop() {
    clearTimeout(clock)
    clock = null
    button.textContent = 'Воспроизвести'
    button.setAttribute('aria-pressed', 'false')
  }
  function update() {
    const span = range()
    button.disabled = !span || span[0] === span[1]
    speed.disabled = button.disabled
    button.title = button.disabled ? 'Нужны два события одной версии' :
      'Просмотр записанных событий без запуска машины. В конце начнём с начала этой версии.'
    if (button.disabled) stop()
  }
  function schedule() {
    clearTimeout(clock)
    if (cursor >= limit || document.hidden) return stop()
    clock = setTimeout(() => {
      const span = range()
      if (!span || cursor >= span[1] || cursor >= limit || document.hidden) return stop()
      seek(cursor + 1, true)
      schedule()
    }, 1000 / Number(speed.value))
  }
  button.onclick = () => {
    if (clock !== null) return stop()
    const span = range()
    if (!span || span[0] === span[1]) return
    limit = span[1]
    seek(cursor === limit ? span[0] : cursor, true)
    button.textContent = 'Пауза'
    button.setAttribute('aria-pressed', 'true')
    schedule()
  }
  speed.onchange = () => { if (clock !== null) schedule() }
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop() })
  window.addEventListener('pagehide', stop)
  stop()
  return {stop, update}
}

function graphSelection(viewport,selection){
  return selection && [...viewport.querySelectorAll('[data-kind]')].find(el=>el.dataset.id===selection.id&&el.dataset.kind===selection.kind)
}
function revealGraphTarget(target){
  const anchor=target?.querySelector('polygon')||target
  anchor?.scrollIntoView({block:'nearest',inline:'nearest',container:'nearest'})
}

function mountScenarioGraph(container, data, onSelect, vertical) {
  container.classList.toggle('map-vertical', vertical)
  return mountGraph(container, data, {
    onSelect, wheel:'scroll', search:true, minimap:true, minimapAxis:'main',
    label:'Состояния и переходы',
    direction:vertical ? 'vertical' : 'horizontal',
    texts:{
      search:'Состояние или переход',
      none:'Совпадений нет',
      minimap:vertical
        ? 'Мини-карта. Вверх и вниз для прокрутки, Enter вписывает схему'
        : 'Мини-карта. Влево и вправо для прокрутки, Enter вписывает схему'
    }
  })
}

function updateLocator(graph, active, available, recorded) {
  const button = $('locate-node')
  button.disabled = !available || !graph?.focusNode
  button.textContent = recorded ? 'К событию' : 'К старту'
  button.onclick = () => graph?.focusNode(active)
}
