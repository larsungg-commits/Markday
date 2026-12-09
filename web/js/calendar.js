// Calendar + Weighted Workload Heatmap + Sphere Filter & Bulk Overdue Defer (web/js/calendar.js)

const calendarController = (() => {
  let currentDate = new Date();
  let viewMode = 'month';
  let directionFilter = 'All';
  let calData = { days: {}, overdue: [], unscheduled: [] };
  let draggedTaskId = null;

  function matchesDir(t) {
    return directionFilter === 'All' || t.direction === directionFilter;
  }

  function computeHeat(count, weightSum) {
    if (count <= 0) return 0;
    if (count >= 4 || weightSum >= 5) return 3;
    if (count === 3 || weightSum >= 3) return 2;
    return 1;
  }

  function getAllActiveTasks() {
    const map = new Map();
    Object.values(calData.days || {}).forEach((b) => (b.tasks || []).forEach((t) => map.set(t.id, t)));
    (calData.overdue || []).forEach((t) => map.set(t.id, t));
    (calData.unscheduled || []).forEach((t) => map.set(t.id, t));
    return [...map.values()];
  }

  function getDayBucket(iso) {
    const raw = calData.days?.[iso];
    if (!raw) return { tasks: [], count: 0, weight_sum: 0, heat_level: 0 };
    if (directionFilter === 'All') return raw;
    const tasks = (raw.tasks || []).filter(matchesDir);
    const weightSum = tasks.reduce((acc, t) => acc + (parseInt(t.weight, 10) || 1), 0);
    return {
      tasks,
      count: tasks.length,
      weight_sum: weightSum,
      heat_level: computeHeat(tasks.length, weightSum)
    };
  }

  async function load(force = false, extra = null) {
    if (extra && extra.openDate) {
      const parsed = new Date(`${extra.openDate}T00:00:00`);
      if (!Number.isNaN(parsed.getTime())) currentDate = parsed;
    }
    const res = force ? await pyApi.callFresh('get_calendar_data') : await pyApi.call('get_calendar_data');
    if (res) calData = res;
    render();
    if (extra && extra.openDate) {
      openDayModal(extra.openDate);
    }
  }

  function setDirection(dir) {
    directionFilter = dir || 'All';
    render(true);
    const activeTabBtn = document.querySelector(`#calDirectionTabsBar .tasks-dir-tab[data-dir="${CSS.escape(directionFilter)}"]`);
    if (activeTabBtn && window.fx) {
      fx.popChip(activeTabBtn, dir && dir !== 'All' ? getDirectionColor(dir) : '#6366F1');
    }
  }

  function setMode(mode) {
    viewMode = mode;
    document.getElementById('calTabMonth')?.classList.toggle('active', mode === 'month');
    document.getElementById('calTabWeek')?.classList.toggle('active', mode === 'week');
    const headers = document.getElementById('calWeekHeaders');
    const mGrid = document.getElementById('calMonthGrid');
    const wGrid = document.getElementById('calWeekGrid');
    if (headers) headers.style.display = mode === 'month' ? 'grid' : 'none';
    if (mGrid) mGrid.style.display = mode === 'month' ? 'grid' : 'none';
    if (wGrid) wGrid.style.display = mode === 'week' ? 'grid' : 'none';
    render(true);
  }

  function navigate(dir) {
    if (dir === 'today') {
      currentDate = new Date();
    } else if (viewMode === 'month') {
      currentDate = new Date(currentDate.getFullYear(), currentDate.getMonth() + dir, 1);
    } else {
      currentDate.setDate(currentDate.getDate() + dir * 7);
    }
    render(true);
  }

  function bindGridEvents(container, acceptDrops = false) {
    if (!container) return;
    delegateActions(container, {
      'open-day': (el) => openDayModal(el.dataset.iso)
    });
    if (container.dataset.dndBound === '1') return;
    container.dataset.dndBound = '1';

    container.addEventListener('dragstart', (ev) => {
      const item = ev.target.closest('[data-task-id]');
      if (!item || !container.contains(item)) return;
      item.classList.add('fx-dragging');
      onDragStart(ev, item.dataset.taskId);
    });

    container.addEventListener('dragend', (ev) => {
      const item = ev.target.closest('[data-task-id]');
      if (item) item.classList.remove('fx-dragging');
    });

    if (!acceptDrops) return;

    container.addEventListener('dragover', (ev) => {
      const cell = ev.target.closest('[data-drop-iso]');
      if (!cell || !container.contains(cell)) return;
      ev.preventDefault();
      cell.classList.add('drag-over');
    });

    container.addEventListener('dragleave', (ev) => {
      const cell = ev.target.closest('[data-drop-iso]');
      if (cell && container.contains(cell) && (!ev.relatedTarget || !cell.contains(ev.relatedTarget))) {
        cell.classList.remove('drag-over');
      }
    });

    container.addEventListener('drop', (ev) => {
      const cell = ev.target.closest('[data-drop-iso]');
      if (!cell || !container.contains(cell)) return;
      cell.classList.remove('drag-over');
      onDrop(ev, cell.dataset.dropIso);
    });
  }

  function renderDirectionTabs() {
    const bar = document.getElementById('calDirectionTabsBar');
    if (!bar) return;
    delegateActions(bar, { 'set-dir': (el) => setDirection(el.dataset.dir) });
    bar.innerHTML = renderDirectionTabsHtml(getAllActiveTasks(), directionFilter);
  }

  function bindRailDropZone() {
    const rail = document.getElementById('calRailDropZone');
    if (!rail || rail.dataset.railDropBound === '1') return;
    rail.dataset.railDropBound = '1';

    rail.addEventListener('dragover', (ev) => {
      if (!draggedTaskId) return;
      ev.preventDefault();
      rail.classList.add('drag-over');
    });
    rail.addEventListener('dragleave', (ev) => {
      if (!ev.relatedTarget || !rail.contains(ev.relatedTarget)) {
        rail.classList.remove('drag-over');
      }
    });
    rail.addEventListener('drop', async (ev) => {
      ev.preventDefault();
      rail.classList.remove('drag-over');
      const id = draggedTaskId || ev.dataTransfer?.getData('text/plain');
      draggedTaskId = null;
      if (!id) return;
      const res = await pyApi.call('unassign_task_date', id);
      if (res && res.status === 'ok') {
        if (window.fx) {
          fx.burst(rail, '#6366F1', 14);
          fx.pulseEl(rail, 'fx-drop-land', 540);
        }
        showToast(i18n.t('cal.toast.unassigned'), 'info');
        await load(true);
        appController.refreshSidebarStats();
      }
    });
  }

  function render(animate = false) {
    renderDirectionTabs();
    if (viewMode === 'month') renderMonth();
    else renderWeek();
    renderRail();
    bindRailDropZone();
    if (animate && window.fx) {
      const targetGrid = viewMode === 'month' ? document.getElementById('calMonthGrid') : document.getElementById('calWeekGrid');
      fx.staggerList(targetGrid, viewMode === 'month' ? '.cal-day-cell' : '.cal-week-col', 14);
    }
  }

  function renderMonth() {
    const grid = document.getElementById('calMonthGrid');
    const titleEl = document.getElementById('calMonthTitle');
    if (!grid) return;
    bindGridEvents(grid, true);

    const year = currentDate.getFullYear();
    const month = currentDate.getMonth();
    if (titleEl) titleEl.textContent = `${i18n.monthsNom()[month]} ${year}`;

    const firstDay = new Date(year, month, 1);
    const firstIdx = firstDay.getDay() === 0 ? 6 : firstDay.getDay() - 1;
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const totalCells = (firstIdx + daysInMonth) > 35 ? 42 : 35;
    const rows = totalCells / 7;

    grid.style.gridTemplateRows = `repeat(${rows}, minmax(0, 1fr))`;

    const start = new Date(year, month, 1);
    start.setDate(start.getDate() - firstIdx);
    const todayIso = formatLocalIso(new Date());

    let html = '';
    for (let i = 0; i < totalCells; i++) {
      const cellDate = new Date(start);
      cellDate.setDate(start.getDate() + i);
      const iso = formatLocalIso(cellDate);
      const isCur = cellDate.getMonth() === month;
      const isToday = iso === todayIso;
      const bucket = getDayBucket(iso);

      const visible = bucket.tasks.slice(0, 3).map((t) => `
        <div class="cal-event-pill"
             draggable="true"
             data-task-id="${escapeHtml(t.id)}"
             data-action="open-day"
             data-iso="${iso}"
             data-stop="1"
             style="border-left-color: ${t.direction_color || 'var(--accent)'};"
             title="${escapeHtml(t.title)}">
          ${t.time ? `<span style="font-family:var(--font-mono);font-size:10px;opacity:.75;">${escapeHtml(t.time)}</span> ` : ''}${escapeHtml(t.title)}
        </div>
      `).join('');

      const more = bucket.count > 3 ? `<div class="cal-more-hint">${escapeHtml(i18n.t('cal.more', { count: bucket.count - 3 }))}</div>` : '';
      const loadBadge = bucket.count > 0 ? `<span class="cal-load-pill" title="${escapeHtml(i18n.t('cal.day_tip', { count: bucket.count, weight: bucket.weight_sum }))}">${bucket.count}</span>` : '';

      html += `
        <div class="cal-day-cell ${isCur ? '' : 'other-month'} ${isToday ? 'today' : ''}"
             data-heat="${bucket.heat_level}"
             data-drop-iso="${iso}"
             data-action="open-day"
             data-iso="${iso}">
          <div class="cal-day-top">
            <span class="cal-day-num">${cellDate.getDate()}</span>
            ${loadBadge}
          </div>
          <div class="cal-day-events">${visible}${more}</div>
        </div>
      `;
    }
    grid.innerHTML = html;
  }

  function renderTaskMetaHtml(t) {
    return `
      <div class="task-meta-line">
        <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
        ${t.time ? `<span class="tag tag-muted">${escapeHtml(t.time)}</span>` : ''}
        ${t.priority > 1 ? `<span class="tag tag-muted">${escapeHtml(i18n.t('cal.weight_tag', { n: t.priority }))}</span>` : ''}
      </div>`;
  }

  function renderWeek() {
    const grid = document.getElementById('calWeekGrid');
    const titleEl = document.getElementById('calMonthTitle');
    if (!grid) return;
    bindGridEvents(grid, true);

    const base = new Date(currentDate);
    const dayIdx = base.getDay() === 0 ? 6 : base.getDay() - 1;
    const monday = new Date(base);
    monday.setDate(base.getDate() - dayIdx);
    const sunday = new Date(monday);
    sunday.setDate(monday.getDate() + 6);

    if (titleEl) {
      titleEl.textContent = `${monday.toLocaleDateString(i18n.locale(), { day: 'numeric', month: 'short' })} — ${sunday.toLocaleDateString(i18n.locale(), { day: 'numeric', month: 'short' })}`;
    }

    const DAY_NAMES = i18n.weekdaysMon();
    const todayIso = formatLocalIso(new Date());

    let html = '';
    for (let i = 0; i < 7; i++) {
      const d = new Date(monday);
      d.setDate(monday.getDate() + i);
      const iso = formatLocalIso(d);
      const isToday = iso === todayIso;
      const bucket = getDayBucket(iso);

      const cards = bucket.tasks.map((t) => `
        <div class="cal-rail-item"
             draggable="true"
             data-task-id="${escapeHtml(t.id)}"
             data-action="open-day"
             data-iso="${iso}"
             data-stop="1">
          <div style="font-weight:600; color:var(--text-main);">${escapeHtml(t.title)}</div>
          ${renderTaskMetaHtml(t)}
        </div>
      `).join('');

      html += `
        <div class="cal-week-col ${isToday ? 'today' : ''}"
             data-heat="${bucket.heat_level}"
             data-drop-iso="${iso}"
             data-action="open-day"
             data-iso="${iso}">
          <div class="cal-week-col-head">
            <strong style="${isToday ? 'color:var(--accent);' : ''}">${DAY_NAMES[i]}, ${d.getDate()}</strong>
            <span class="cal-load-pill">${bucket.count}</span>
          </div>
          <div class="cal-week-list">${cards || `<div class="card-meta" style="text-align:center;padding-top:16px;">${escapeHtml(i18n.t('cal.free'))}</div>`}</div>
        </div>
      `;
    }
    grid.innerHTML = html;
  }

  function renderRail() {
    const listEl = document.getElementById('calRailList');
    const titleEl = document.getElementById('calRailTitle');
    const overdueBar = document.getElementById('calRailOverdueActions');
    const overdueLbl = document.getElementById('calOverdueCountLabel');
    if (!listEl) return;
    bindGridEvents(listEl, false);

    const overdue = (calData.overdue || []).filter(matchesDir);
    const unscheduled = (calData.unscheduled || []).filter(matchesDir);
    const items = [
      ...overdue.map((t) => ({ ...t, _tag: i18n.t('cal.tag.overdue', { date: t.due }) })),
      ...unscheduled.map((t) => ({ ...t, _tag: i18n.t('cal.tag.no_date') }))
    ];
    if (titleEl) titleEl.textContent = i18n.t('cal.rail.title_cnt', { count: items.length });

    if (overdueBar) overdueBar.style.display = overdue.length > 0 ? 'flex' : 'none';
    if (overdueLbl) overdueLbl.textContent = `${i18n.t('hub.stat.overdue')} ${overdue.length}`;

    if (!items.length) {
      listEl.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('cal.rail.empty'))}</div>`;
      return;
    }

    listEl.innerHTML = items.map((t) => `
      <div class="cal-rail-item" draggable="true" data-task-id="${escapeHtml(t.id)}">
        <div style="font-weight:600; color:var(--text-main);">${escapeHtml(t.title)}</div>
        <div class="task-meta-line">
          <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
          <span class="tag ${t.is_overdue ? 'tag-date overdue' : 'tag-muted'}">${escapeHtml(t._tag)}</span>
        </div>
      </div>
    `).join('');
  }

  async function deferOverdue(kind) {
    const overdue = (calData.overdue || []).filter(matchesDir);
    if (!overdue.length) return;
    const targetIso = resolveQuickDateIso(kind === 'today' ? 'today' : 'tomorrow');
    let moved = 0;
    for (const t of overdue) {
      const res = await pyApi.call('assign_task_time', t.id, targetIso, null);
      if (res && res.status === 'ok') moved += 1;
    }
    if (moved > 0) {
      showToast(i18n.t('cal.toast.moved', { count: moved }), 'success');
      await load(true);
      appController.refreshSidebarStats();
    } else {
      showToast(i18n.t('cal.toast.move_fail'), 'error');
    }
  }

  function onDragStart(ev, taskId) {
    draggedTaskId = taskId;
    ev.dataTransfer?.setData('text/plain', taskId);
  }

  function onDragOver(ev) {
    ev.preventDefault();
    ev.currentTarget?.classList.add('drag-over');
  }

  function onDragLeave(ev) {
    ev.currentTarget?.classList.remove('drag-over');
  }

  async function onDrop(ev, targetIso) {
    ev.preventDefault();
    ev.currentTarget?.classList.remove('drag-over');
    const id = draggedTaskId || ev.dataTransfer?.getData('text/plain');
    draggedTaskId = null;
    if (!id) return;

    const res = await pyApi.call('assign_task_time', id, targetIso, null);
    if (res && res.status === 'ok') {
      showToast(i18n.t('cal.toast.updated', { date: targetIso.split('-').reverse().join('.') }), 'success');
      await load(true);
      appController.refreshSidebarStats();
      if (window.fx) {
        const landed = document.querySelector(`[data-drop-iso="${CSS.escape(targetIso)}"]`);
        if (landed) {
          fx.pulseEl(landed, 'fx-drop-land', 540);
          fx.burst(landed, '#6366F1', 14);
        }
      }
    } else {
      showToast(res?.message || i18n.t('cal.toast.drop_err'), 'error');
    }
  }

  function openDayModal(iso) {
    const bucket = getDayBucket(iso);
    const dt = new Date(`${iso}T00:00:00`);
    const label = dt.toLocaleDateString(i18n.locale(), { weekday: 'long', day: 'numeric', month: 'long' });

    document.getElementById('calDaySelectedIso').value = iso;
    document.getElementById('calDayModalTitle').textContent = label.charAt(0).toUpperCase() + label.slice(1);
    const loadNames = i18n.t('cal.modal.load_names');
    document.getElementById('calDayModalLoad').textContent = i18n.t('cal.modal.load_fmt', {
      name: loadNames[bucket.heat_level] || '',
      count: bucket.count,
      weight: bucket.weight_sum
    });

    const tasksEl = document.getElementById('calDayModalTasks');
    delegateActions(tasksEl, {
      'complete-modal-task': (el) => completeFromModal(el.dataset.id, el.dataset.iso),
      'edit-modal-task': (el) => openEditTask(el.dataset.id)
    });
    if (!bucket.tasks.length) {
      tasksEl.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('cal.modal.empty'))}</div>`;
    } else {
      tasksEl.innerHTML = bucket.tasks.map((t) => `
        <div class="task-row">
          <button type="button" class="task-check" data-action="complete-modal-task" data-id="${escapeHtml(t.id)}" data-iso="${iso}" title="${escapeHtml(i18n.t('common.complete'))}">✓</button>
          <div class="task-main">
            <div class="task-title task-title-clickable" data-action="edit-modal-task" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('hub.cockpit.click_edit'))}">${escapeHtml(t.title)}</div>
            ${renderTaskMetaHtml(t)}
          </div>
          <button type="button" class="icon-btn" data-action="edit-modal-task" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('common.edit'))}">✎</button>
        </div>
      `).join('');
    }
    document.getElementById('calDayQuickTitle').value = '';
    if (directionFilter !== 'All') {
      const dirEl = document.getElementById('calDayQuickDirection');
      if (dirEl) dirEl.value = directionFilter;
    }
    openModal('calendarDayModal');
    setTimeout(() => document.getElementById('calDayQuickTitle')?.focus(), 60);
  }

  function openEditTask(id) {
    const t = getAllActiveTasks().find((x) => x.id === id);
    if (t && window.tasksController) {
      closeModal('calendarDayModal');
      tasksController.openEditModalWithObj(t);
    }
  }

  async function completeFromModal(taskId, iso) {
    await pyApi.call('complete_task', taskId, '');
    await load(true);
    appController.refreshSidebarStats();
    openDayModal(iso);
  }

  async function submitDayModalTask() {
    const iso = document.getElementById('calDaySelectedIso').value;
    const rawTitle = (document.getElementById('calDayQuickTitle').value || '').trim();
    if (!rawTitle) return;
    const parsed = parseSmartTaskInput(rawTitle);
    const dir = parsed.direction || document.getElementById('calDayQuickDirection').value;
    const time = parsed.time || document.getElementById('calDayQuickTime').value;
    const prio = parsed.priority || parseInt(document.getElementById('calDayQuickPriority').value || '1', 10);
    const rec = document.getElementById('calDayQuickRecurrence').value;

    const res = await pyApi.call('add_task', parsed.title, dir, parsed.due || iso, prio, null, rec, time);
    if (res && res.status === 'ok') {
      showToast(i18n.t('cal.modal.added'), 'success');
      await load(true);
      appController.refreshSidebarStats();
      openDayModal(iso);
    } else {
      showToast(res?.message || i18n.t('common.err_add'), 'error');
    }
  }

  return {
    load,
    setDirection,
    setMode,
    navigate,
    deferOverdue,
    onDragStart,
    onDragOver,
    onDragLeave,
    onDrop,
    openDayModal,
    openEditTask,
    completeFromModal,
    submitDayModalTask
  };
})();
window.calendarController = calendarController;
