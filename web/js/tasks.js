// Unified Tasks & Archive Controller (web/js/tasks.js)

const tasksController = (() => {
  let activeTab = 'active'; // 'active' | 'completed'
  let sectionsData = [];
  let allTasks = [];
  let tasksById = new Map();
  let archBaseItems = [];
  let visibleArchiveItems = [];
  let archMonths = [];

  let viewMode = 'timeline'; // 'timeline' | 'direction' | 'recurring'
  let archiveSub = 'all'; // 'all' | 'on_time' | 'late'
  let directionFilter = 'All';
  let archMonthFilter = 'All';
  let searchQuery = '';
  let quickDirection = 'Работа';
  let expandedSubtasks = new Set();
  let hotkeysBound = false;
  const pendingRemovals = new Map(); // id -> { timer, commit }

  function bindHotkeys() {
    if (hotkeysBound) return;
    document.addEventListener('keydown', (e) => {
      const page = document.getElementById('page-tasks');
      if (!page || !page.classList.contains('active')) return;
      const input = document.getElementById('tasksSearchInput');
      if (!input) return;
      const tag = (document.activeElement?.tagName || '').toUpperCase();
      if (e.key === '/' && tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') {
        e.preventDefault();
        input.focus();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
        e.preventDefault();
        input.focus();
      }
    });
    hotkeysBound = true;
  }

  function renderQuickDirectionChips() {
    const el = document.getElementById('tasksQuickDirectionChips');
    if (!el) return;
    delegateActions(el, { 'set-quick-dir': (btn) => setQuickDirection(btn.dataset.dir, btn) });
    el.innerHTML = DIRECTIONS.map((d) => `
      <button type="button" class="sphere-chip ${quickDirection === d.id ? 'active' : ''}" style="--sphere-color:${d.color};" data-action="set-quick-dir" data-dir="${escapeHtml(d.id)}">
        <span class="pill-dot" style="background:${d.color};"></span>
        <span>${escapeHtml(i18n.dirLabel(d.id))}</span>
      </button>`).join('');
  }

  function onQuickTitleInput(val) {
    const el = document.getElementById('tasksSmartPreview');
    if (!el) return;
    const html = renderSmartPreviewHtml(val);
    el.innerHTML = html;
    el.classList.toggle('visible', Boolean(html));
  }

  function getActiveSource() {
    return allTasks.filter((t) => !pendingRemovals.has(t.id));
  }

  function updateHeaderCount() {
    const countEl = document.getElementById('tasksCountLabel');
    if (countEl) countEl.textContent = i18n.t('tasks.count', { count: getActiveSource().length });
  }

  function renderDirectionTabs() {
    const bar = document.getElementById('tasksDirectionTabsBar');
    if (!bar) return;
    delegateActions(bar, { 'set-dir': (btn) => setDirection(btn.dataset.dir) });
    const source = activeTab === 'completed' ? archBaseItems : getActiveSource();
    bar.innerHTML = renderDirectionTabsHtml(source, directionFilter);
  }

  function updateArchiveSubFilters() {
    const base = directionFilter === 'All'
      ? archBaseItems
      : archBaseItems.filter((t) => t.direction === directionFilter);

    const total = base.length;
    const withPlan = base.filter((t) => Boolean(t.due_raw));
    const onTimeCount = withPlan.filter((t) => !t.is_late).length;
    const onTimePct = withPlan.length ? Math.round((onTimeCount / withPlan.length) * 100) : 100;
    const lateCount = base.filter((t) => Boolean(t.is_late)).length;

    const btnAll = document.getElementById('tasksArchSubAllBtn');
    const btnOnTime = document.getElementById('tasksArchSubOnTimeBtn');
    const btnLate = document.getElementById('tasksArchSubLateBtn');

    if (btnAll) btnAll.textContent = i18n.t('tasks.arch.all', { count: total });
    if (btnOnTime) {
      btnOnTime.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="#10B981" stroke-width="2.8" style="width:11px; height:11px;"><polyline points="20 6 9 17 4 12"/></svg><span>${escapeHtml(i18n.t('tasks.arch.on_time', { pct: onTimePct }))}</span>`;
    }
    if (btnLate) {
      btnLate.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="#EF4444" stroke-width="2.4" style="width:11px; height:11px;"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg><span>${escapeHtml(i18n.t('tasks.arch.late', { count: lateCount }))}</span>`;
    }
  }

  function syncChromeState() {
    const isCompleted = activeTab === 'completed';
    document.getElementById('taskTabActive')?.classList.toggle('active', !isCompleted);
    document.getElementById('taskTabCompleted')?.classList.toggle('active', isCompleted);

    const quickCard = document.getElementById('tasksQuickAddCard');
    if (quickCard) quickCard.style.display = isCompleted ? 'none' : 'flex';

    const activeSubEl = document.getElementById('tasksActiveSubFilters');
    const archSubEl = document.getElementById('tasksArchiveSubFilters');
    const monthEl = document.getElementById('tasksArchiveMonthSelect');
    if (activeSubEl) activeSubEl.style.display = isCompleted ? 'none' : 'inline-flex';
    if (archSubEl) archSubEl.style.display = isCompleted ? 'inline-flex' : 'none';
    if (monthEl) monthEl.style.display = isCompleted ? 'inline-block' : 'none';

    const searchEl = document.getElementById('tasksSearchInput');
    if (searchEl) {
      searchEl.placeholder = i18n.t(isCompleted ? 'tasks.search_archive' : 'tasks.search_active');
    }

    document.getElementById('tasksViewTimeBtn')?.classList.toggle('active', viewMode === 'timeline');
    document.getElementById('tasksViewDirBtn')?.classList.toggle('active', viewMode === 'direction');
    document.getElementById('tasksViewRecBtn')?.classList.toggle('active', viewMode === 'recurring');

    document.getElementById('tasksArchSubAllBtn')?.classList.toggle('active', archiveSub === 'all');
    document.getElementById('tasksArchSubOnTimeBtn')?.classList.toggle('active', archiveSub === 'on_time');
    document.getElementById('tasksArchSubLateBtn')?.classList.toggle('active', archiveSub === 'late');
  }

  async function flushPending() {
    if (!pendingRemovals.size) return;
    const jobs = [...pendingRemovals.values()];
    pendingRemovals.clear();
    jobs.forEach((j) => clearTimeout(j.timer));
    for (const j of jobs) {
      await j.commit();
    }
  }

  async function load(force = false, extra = null) {
    bindHotkeys();
    if (extra && extra.tab === 'completed') {
      activeTab = 'completed';
      directionFilter = extra.direction || 'All';
      archiveSub = 'all';
    } else if (extra && extra.direction) {
      activeTab = 'active';
      directionFilter = extra.direction;
    } else if (extra && extra.tab === 'active') {
      activeTab = 'active';
    }

    if (extra && typeof extra.search === 'string') {
      searchQuery = extra.search.trim().toLowerCase();
      const sEl = document.getElementById('tasksSearchInput');
      if (sEl) sEl.value = extra.search;
    }

    renderQuickDirectionChips();
    syncChromeState();

    // Always fetch active tasks so header count badge stays up to date across modes
    const sections = force
      ? await pyApi.callFresh('get_tasks', 'All', '')
      : await pyApi.call('get_tasks', 'All', '');

    sectionsData = Array.isArray(sections) ? sections : [];
    allTasks = [];
    tasksById = new Map();
    sectionsData.forEach((sec) => {
      (sec.tasks || []).forEach((t) => {
        allTasks.push(t);
        tasksById.set(t.id, t);
      });
    });

    updateHeaderCount();

    if (activeTab === 'completed') {
      await loadArchiveData(force);
    } else {
      renderDirectionTabs();
      renderActiveList();
    }

    if (extra && extra.highlightTitle) {
      highlightMatchedItem('tasksListContainer', '.task-row', '.task-title', extra.highlightTitle);
    }

    if (force) appController.refreshSidebarStats();
  }

  async function loadArchiveData(force = false) {
    const res = force
      ? await pyApi.callFresh('get_archived_tasks', archMonthFilter, 'All', '')
      : await pyApi.call('get_archived_tasks', archMonthFilter, 'All', '');

    if (!res) return;
    archBaseItems = res.tasks || [];
    archMonths = res.months || [];

    const monthSel = document.getElementById('tasksArchiveMonthSelect');
    if (monthSel) {
      const prev = archMonthFilter;
      monthSel.innerHTML = `<option value="All">${escapeHtml(i18n.t('tasks.arch.months_all'))}</option>` +
        archMonths.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(i18n.formatMonthHeader(m))}</option>`).join('');
      monthSel.value = archMonths.includes(prev) ? prev : 'All';
    }

    renderDirectionTabs();
    updateArchiveSubFilters();
    renderArchiveList();
  }

  async function switchTab(tab) {
    const nextTab = tab === 'completed' ? 'completed' : 'active';
    const hadPending = pendingRemovals.size > 0;
    if (nextTab === 'completed') await flushPending();
    activeTab = nextTab;
    syncChromeState();
    if (activeTab === 'completed') {
      if (hadPending) {
        await load(true, { tab: 'completed' });
      } else {
        await loadArchiveData(false);
      }
    } else {
      renderDirectionTabs();
      renderActiveList();
    }
  }

  function setQuickDirection(dir, triggerEl = null) {
    quickDirection = dir || 'Работа';
    renderQuickDirectionChips();
    const activeBtn = triggerEl || document.querySelector(`#tasksQuickDirectionChips .sphere-chip[data-dir="${CSS.escape(quickDirection)}"]`);
    if (activeBtn && window.fx) {
      fx.popChip(activeBtn, getDirectionColor(quickDirection));
    }
  }

  function setQuickDate(kind) {
    const dueEl = document.getElementById('tasksQuickDue');
    if (dueEl) dueEl.value = resolveQuickDateIso(kind);
  }

  function setViewMode(mode) {
    viewMode = mode || 'timeline';
    syncChromeState();
    renderActiveList(true);
  }

  function setArchiveSub(sub) {
    archiveSub = sub || 'all';
    syncChromeState();
    renderArchiveList(true);
  }

  function setDirection(dir) {
    directionFilter = dir || 'All';
    if (dir && dir !== 'All') {
      quickDirection = dir;
      renderQuickDirectionChips();
    }
    renderDirectionTabs();
    const activeTabBtn = document.querySelector(`#tasksDirectionTabsBar .tasks-dir-tab[data-dir="${CSS.escape(directionFilter)}"]`);
    if (activeTabBtn && window.fx) {
      fx.popChip(activeTabBtn, dir && dir !== 'All' ? getDirectionColor(dir) : '#6366F1');
    }
    if (activeTab === 'completed') {
      updateArchiveSubFilters();
      renderArchiveList(true);
    } else {
      renderActiveList(true);
    }
  }

  function setArchiveMonth(val) {
    archMonthFilter = val || 'All';
    loadArchiveData(true);
  }

  const onSearch = debounce((val) => {
    searchQuery = (val || '').trim().toLowerCase();
    if (activeTab === 'completed') renderArchiveList();
    else renderActiveList();
  }, 180);

  function getFilteredTasks() {
    return getActiveSource().filter((t) => {
      if (viewMode === 'recurring' && !t.is_recurring) return false;
      if (directionFilter !== 'All' && t.direction !== directionFilter) return false;
      if (searchQuery && !t.title.toLowerCase().includes(searchQuery)) return false;
      return true;
    });
  }

  function bindListActions(container) {
    delegateActions(container, {
      complete: (el) => complete(el.dataset.id, el),
      'toggle-subtasks': (el) => toggleSubtasks(el.dataset.id),
      'toggle-in-progress': (el) => toggleInProgress(el.dataset.id),
      'defer-tomorrow': (el) => deferTomorrow(el.dataset.id, el),
      'open-edit': (el) => openEditById(el.dataset.id),
      'move-to-media': (el) => moveToMedia(el.dataset.id),
      remove: (el) => remove(el.dataset.id, el),
      'open-folder': (el) => openTaskFolder(el.dataset.folderPath),
      'delete-subtask': (el) => deleteSubtask(el.dataset.id, el.dataset.subId),
      'toggle-subtask': (el) => toggleSubtask(el.dataset.id, el.dataset.subId),
      'add-subtask': (el) => addSubtask(el.dataset.id, el),
      'restore-archived': (el) => restoreArchived(parseInt(el.dataset.idx, 10)),
      'remove-archived': (el) => removeArchived(parseInt(el.dataset.idx, 10), el)
    });
  }

  function formatDayGroupMeta(iso, todayIso, tomorrowIso) {
    const m = (iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!m) return { title: iso || '', subtitle: '' };
    const y = parseInt(m[1], 10);
    const mon = parseInt(m[2], 10);
    const d = parseInt(m[3], 10);
    const dt = new Date(y, mon - 1, d);
    const todayYear = new Date().getFullYear();
    const monLbl = i18n.monthsGen()[mon - 1];
    const dateText = i18n.getLang() === 'en'
      ? `${monLbl} ${d}${y !== todayYear ? ', ' + y : ''}`
      : `${d} ${monLbl}${y !== todayYear ? ' ' + y : ''}`;
    const wd = i18n.weekdaysShort()[dt.getDay()];
    if (iso === todayIso) return { title: i18n.t('common.today'), subtitle: `${dateText} · ${wd}` };
    if (iso === tomorrowIso) return { title: i18n.t('common.tomorrow'), subtitle: `${dateText} · ${wd}` };
    return { title: dateText, subtitle: wd };
  }

  function sortDayTasks(items, byDateAsc = false) {
    return [...items].sort((a, b) => {
      if (a.is_in_progress !== b.is_in_progress) return a.is_in_progress ? -1 : 1;
      if (byDateAsc) {
        const da = a.due_iso || '9999-99-99';
        const db = b.due_iso || '9999-99-99';
        if (da !== db) return da.localeCompare(db);
      }
      const ta = a.time || '99:99';
      const tb = b.time || '99:99';
      if (ta !== tb) return ta.localeCompare(tb);
      const pa = a.priority || 1;
      const pb = b.priority || 1;
      if (pa !== pb) return pb - pa;
      return (a.title || '').localeCompare(b.title || '', i18n.getLang());
    });
  }

  function buildDayGroups(list, includeEmptyCore = true) {
    const todayIso = resolveQuickDateIso('today');
    const tomorrowIso = resolveQuickDateIso('tomorrow');
    const groups = [];

    const overdue = list.filter((t) => t.is_overdue);
    if (overdue.length) {
      groups.push({
        title: i18n.t('tasks.group.overdue'),
        subtitle: i18n.t('tasks.group.overdue_sub'),
        color: 'var(--color-danger)',
        items: sortDayTasks(overdue, true)
      });
    }

    const todayItems = list.filter((t) => !t.is_overdue && t.due_iso === todayIso);
    if (todayItems.length || includeEmptyCore) {
      const meta = formatDayGroupMeta(todayIso, todayIso, tomorrowIso);
      groups.push({
        title: meta.title,
        subtitle: meta.subtitle,
        color: 'var(--color-warning)',
        dropIso: todayIso,
        emptyText: i18n.t('tasks.group.today_empty'),
        items: sortDayTasks(todayItems)
      });
    }

    const tomorrowItems = list.filter((t) => !t.is_overdue && t.due_iso === tomorrowIso);
    if (tomorrowItems.length || includeEmptyCore) {
      const meta = formatDayGroupMeta(tomorrowIso, todayIso, tomorrowIso);
      groups.push({
        title: meta.title,
        subtitle: meta.subtitle,
        color: 'var(--accent)',
        dropIso: tomorrowIso,
        emptyText: i18n.t('tasks.group.tomorrow_empty'),
        items: sortDayTasks(tomorrowItems)
      });
    }

    const byFutureIso = new Map();
    list.forEach((t) => {
      if (!t.is_overdue && t.due_iso && t.due_iso > tomorrowIso) {
        if (!byFutureIso.has(t.due_iso)) byFutureIso.set(t.due_iso, []);
        byFutureIso.get(t.due_iso).push(t);
      }
    });

    [...byFutureIso.keys()].sort().forEach((iso) => {
      const items = byFutureIso.get(iso);
      const meta = formatDayGroupMeta(iso, todayIso, tomorrowIso);
      const minDelta = items.reduce((acc, it) => (it.days_delta !== null ? Math.min(acc, it.days_delta) : acc), 999);
      groups.push({
        title: meta.title,
        subtitle: meta.subtitle,
        color: minDelta <= 7 ? 'var(--accent)' : '#3B82F6',
        dropIso: iso,
        items: sortDayTasks(items)
      });
    });

    const undated = list.filter((t) => !t.due_iso);
    if (undated.length || includeEmptyCore) {
      groups.push({
        title: i18n.t('tasks.group.nodate'),
        subtitle: i18n.t('tasks.group.nodate_sub'),
        color: '#64748B',
        dropAction: 'unassign',
        emptyText: i18n.t('tasks.group.nodate_empty'),
        items: sortDayTasks(undated)
      });
    }

    return groups;
  }

  function renderQuickDropBar(currentDueIso) {
    const bar = document.getElementById('tasksQuickDropBar');
    if (!bar) return;
    const now = new Date();
    const base = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const wdShort = i18n.weekdaysShort();
    const pills = [];
    for (let offset = 0; offset < 7; offset++) {
      const dt = new Date(base.getFullYear(), base.getMonth(), base.getDate() + offset);
      const iso = formatLocalIso(dt);
      const label = offset === 0 ? i18n.t('common.today') : (offset === 1 ? i18n.t('common.tomorrow') : wdShort[dt.getDay()]);
      const ddMm = `${String(dt.getDate()).padStart(2, '0')}.${String(dt.getMonth() + 1).padStart(2, '0')}`;
      const isCur = currentDueIso === iso ? ' is-current' : '';
      pills.push(`
        <div class="quick-drop-pill${isCur}" data-drop-iso="${escapeHtml(iso)}">
          <span class="quick-drop-label">${escapeHtml(label)}</span>
          <span class="quick-drop-date">${escapeHtml(ddMm)}</span>
        </div>`);
    }
    const noDateCur = !currentDueIso ? ' is-current' : '';
    pills.push(`
      <div class="quick-drop-pill${noDateCur}" data-drop-action="unassign">
        <span class="quick-drop-label">${escapeHtml(i18n.t('tasks.group.nodate'))}</span>
        <span class="quick-drop-date">${escapeHtml(i18n.t('tasks.dropbar.clear'))}</span>
      </div>`);
    bar.innerHTML = pills.join('');
    bar.classList.add('visible');
    bar.setAttribute('aria-hidden', 'false');
  }

  function hideQuickDropBar() {
    const bar = document.getElementById('tasksQuickDropBar');
    if (bar) {
      bar.classList.remove('visible');
      bar.setAttribute('aria-hidden', 'true');
    }
  }

  async function handleDropOnTarget(dropIso, dropAction, taskId) {
    hideQuickDropBar();
    if (!taskId) return;
    const t = tasksById.get(taskId);
    if (!t) return;

    if (dropAction === 'unassign') {
      if (!t.due_iso) return;
      const res = await pyApi.call('unassign_task_date', taskId);
      if (res && res.status === 'ok') {
        showToast(i18n.t('tasks.toast.unassigned'), 'info');
        await load(true);
        if (window.fx) {
          const landed = document.querySelector('#tasksListContainer [data-drop-action="unassign"]');
          if (landed) {
            fx.pulseEl(landed, 'fx-drop-land', 540);
            fx.burst(landed, '#64748B', 14);
          }
        }
      } else {
        showToast(res?.message || i18n.t('tasks.toast.unassign_err'), 'error');
      }
      return;
    }

    if (!dropIso || t.due_iso === dropIso) return;
    const res = await pyApi.call('assign_task_time', taskId, dropIso, null);
    if (res && res.status === 'ok') {
      const todayIso = resolveQuickDateIso('today');
      const tomorrowIso = resolveQuickDateIso('tomorrow');
      const msg = dropIso === todayIso
        ? i18n.t('hub.toast.moved_today')
        : (dropIso === tomorrowIso
          ? i18n.t('hub.toast.moved_tomorrow')
          : i18n.t('hub.toast.moved_date', { date: `${dropIso.slice(8, 10)}.${dropIso.slice(5, 7)}` }));
      showToast(msg, 'success');
      await load(true);
      if (window.fx) {
        const landed = document.querySelector(`#tasksListContainer [data-drop-iso="${CSS.escape(dropIso)}"]`);
        if (landed) {
          fx.pulseEl(landed, 'fx-drop-land', 540);
          fx.burst(landed, '#6366F1', 14);
        }
      }
    } else {
      showToast(res?.message || i18n.t('tasks.toast.drop_err'), 'error');
    }
  }

  function bindDragAndDrop(container) {
    window.tasksDnd?.bind({
      container,
      getQuickBar: () => document.getElementById('tasksQuickDropBar'),
      getTaskById: (id) => tasksById.get(id),
      onDragStart: (id) => renderQuickDropBar(tasksById.get(id)?.due_iso || ''),
      onDragEnd: () => hideQuickDropBar(),
      onDrop: (id, dropIso, dropAction) => handleDropOnTarget(dropIso, dropAction, id)
    });
  }

  function renderActiveList(animate = false) {
    const container = document.getElementById('tasksListContainer');
    if (!container) return;
    bindListActions(container);
    bindDragAndDrop(container);

    preserveScroll(container, () => {
      const list = getFilteredTasks();
      if (!list.length) {
        container.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('tasks.empty_active'))}</div>`;
        return;
      }

      let groups = [];
      let draggable = true;
      if (viewMode === 'direction') {
        draggable = false;
        DIRECTIONS.forEach((d) => {
          const items = list.filter((t) => t.direction === d.id);
          if (items.length) groups.push({ title: i18n.dirLabel(d.id), color: d.color, items });
        });
      } else if (viewMode === 'recurring') {
        groups = buildDayGroups(list, false);
      } else {
        groups = buildDayGroups(list, !searchQuery);
      }

      container.innerHTML = tasksRender.renderTasksGroupsHtml(groups, expandedSubtasks, draggable);
      if (animate && window.fx) fx.staggerList(container, '.task-group-card', 10);
    });
  }

  function renderArchiveList(animate = false) {
    const container = document.getElementById('tasksListContainer');
    if (!container) return;
    bindListActions(container);

    preserveScroll(container, () => {
      visibleArchiveItems = archBaseItems.filter((t) => {
        if (directionFilter !== 'All' && t.direction !== directionFilter) return false;
        if (archiveSub === 'on_time' && (!t.due_raw || t.is_late)) return false;
        if (archiveSub === 'late' && !t.is_late) return false;
        if (searchQuery && !(t.title || '').toLowerCase().includes(searchQuery)) return false;
        return true;
      });

      if (!visibleArchiveItems.length) {
        container.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('tasks.empty_archive'))}</div>`;
        return;
      }

      container.innerHTML = tasksRender.renderArchiveListHtml(visibleArchiveItems);
      if (animate && window.fx) fx.staggerList(container, '.task-row', 12);
    });
  }

  async function submitQuickAdd() {
    const titleEl = document.getElementById('tasksQuickTitle');
    const rawTitle = (titleEl?.value || '').trim();
    if (!rawTitle) return;
    await flushPending();
    const parsed = parseSmartTaskInput(rawTitle);
    const dir = parsed.direction || quickDirection;
    const due = parsed.due || document.getElementById('tasksQuickDue')?.value || '';
    const time = parsed.time || document.getElementById('tasksQuickTime')?.value || '';
    const prio = parsed.priority || parseInt(document.getElementById('tasksQuickPriority')?.value || '1', 10);
    const rec = document.getElementById('tasksQuickRecurrence')?.value || '';

    const res = await pyApi.call('add_task', parsed.title, dir, due, prio, null, rec, time);
    if (res && res.status === 'ok') {
      titleEl.value = '';
      onQuickTitleInput('');
      activeTab = 'active';
      showToast(i18n.t('tasks.toast.added'), 'success');
      await load(true);
      if (window.fx) {
        fx.highlightAdded('#tasksListContainer', '.task-row', '.task-title', parsed.title);
      }
    } else {
      showToast(res?.message || i18n.t('common.err_generic'), 'error');
    }
  }

  function scheduleRemoval(id, toastMsg, toastType, bridgeMethod) {
    const t = tasksById.get(id);
    if (!t || pendingRemovals.has(id)) return;
    const commit = async () => pyApi.call(bridgeMethod, id, t.raw_title || '');
    const timer = setTimeout(async () => {
      if (!pendingRemovals.has(id)) return;
      pendingRemovals.delete(id);
      await commit();
      await load(true);
    }, 4000);

    pendingRemovals.set(id, { timer, commit });
    renderDirectionTabs();
    updateHeaderCount();
    renderActiveList();
    showToast(toastMsg, toastType, 4000, {
      label: i18n.t('common.undo'),
      onClick: () => {
        const entry = pendingRemovals.get(id);
        if (entry) clearTimeout(entry.timer);
        pendingRemovals.delete(id);
        renderDirectionTabs();
        updateHeaderCount();
        renderActiveList();
      }
    });
  }

  async function complete(id, triggerEl = null) {
    const t = tasksById.get(id);
    if (!t || pendingRemovals.has(id)) return;
    const row = triggerEl?.closest('.task-row');
    if (window.fx && row) {
      fx.pulseEl(triggerEl, 'fx-check-pop', 440);
      fx.burst(triggerEl, t.direction_color || '#10B981', 14);
      await fx.animateOut(row, 'fx-complete-out', 390);
    }
    scheduleRemoval(id, i18n.t('hub.toast.completed'), 'success', 'complete_task');
  }

  async function remove(id, triggerEl = null) {
    const t = tasksById.get(id);
    if (!t || pendingRemovals.has(id)) return;
    const row = triggerEl?.closest('.task-row');
    if (window.fx && row) {
      fx.shatter(row, '#EF4444', 18);
      await fx.animateOut(row, 'fx-shatter-out', 430);
    }
    scheduleRemoval(id, i18n.t('tasks.toast.deleted'), 'info', 'delete_task');
  }

  async function deferTomorrow(id, triggerEl = null) {
    const t = tasksById.get(id);
    if (!t) return;
    const row = triggerEl?.closest('.task-row');
    if (window.fx && row) {
      await fx.animateOut(row, 'fx-defer-out', 330);
    }
    const iso = resolvePlusOneDayIso(t.due_iso);
    const res = await pyApi.call('assign_task_time', id, iso, null);
    if (res && res.status === 'ok') {
      const isTomorrow = iso === resolveQuickDateIso('tomorrow');
      showToast(isTomorrow ? i18n.t('hub.toast.moved_tomorrow') : i18n.t('hub.toast.moved_date', { date: `${iso.slice(8, 10)}.${iso.slice(5, 7)}` }), 'info');
      await load(true);
    } else {
      if (row) {
        row.classList.remove('fx-defer-out');
        delete row.dataset.fxAnimating;
      }
      showToast(res?.message || i18n.t('hub.toast.move_err'), 'error');
    }
  }

  async function restoreArchived(idx) {
    const item = visibleArchiveItems[idx];
    if (!item) return;
    const res = await pyApi.call('restore_archived_task', item.raw_title);
    if (res && res.status === 'ok') {
      showToast(i18n.t('hub.done.restored'), 'success');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('tasks.toast.restore_err'), 'error');
    }
  }

  async function removeArchived(idx, triggerEl = null) {
    const item = visibleArchiveItems[idx];
    if (!item) return;
    const row = triggerEl?.closest('.task-row');
    if (window.fx && row) {
      fx.shatter(row, '#EF4444', 14);
      await fx.animateOut(row, 'fx-shatter-out', 410);
    }
    const res = await pyApi.call('delete_archived_task', item.raw_title);
    if (res && res.status === 'ok') {
      showToast(i18n.t('tasks.toast.arch_deleted'), 'info');
      await load(true);
    }
  }

  async function toggleInProgress(id) {
    const t = tasksById.get(id);
    await pyApi.call('toggle_task_in_progress', id, t?.raw_title || '');
    await load(true);
  }

  async function moveToMedia(id) {
    const t = tasksById.get(id);
    if (!t) return;
    document.getElementById('moveMediaTaskId').value = id;
    document.getElementById('moveMediaTaskTitle').textContent = t.title || '';
    const noteEl = document.getElementById('moveMediaNote');
    if (noteEl) noteEl.value = '';
    const rateEl = document.getElementById('moveMediaRating');
    if (rateEl) rateEl.value = '';
    const tl = await pyApi.call('get_tierlists');
    if (Array.isArray(tl) && window.mediaController?.syncTierlists) {
      window.mediaController.syncTierlists(tl);
    }
    const grid = document.getElementById('moveMediaCatGrid');
    const cats = window.mediaController?.getCategories?.() || window.MEDIA_CATEGORIES || [];
    if (grid) {
      delegateActions(grid, {
        'confirm-move-media': (btn) => confirmMoveToMedia(btn.dataset.moveCat)
      });
      grid.innerHTML = tasksRender.renderMoveMediaCatGridHtml(cats);
    }
    openModal('moveToMediaModal');
  }

  async function confirmMoveToMedia(catKey) {
    const id = document.getElementById('moveMediaTaskId')?.value;
    if (!id) return;
    const rateEl = document.getElementById('moveMediaRating');
    let ratingVal = null;
    if (rateEl) {
      if (rateEl.validity && rateEl.validity.badInput) {
        showToast(i18n.t('media.toast.bad_rating'), 'error');
        return;
      }
      const rawRate = (rateEl.value || '').trim();
      if (rawRate) {
        const parsed = Number(rawRate.replace(',', '.'));
        if (!Number.isFinite(parsed) || parsed < 0 || parsed > 10) {
          showToast(i18n.t('media.toast.bad_rating'), 'error');
          return;
        }
        ratingVal = Math.round(parsed * 100) / 100;
      }
    }
    const note = (document.getElementById('moveMediaNote')?.value || '').trim();
    closeModal('moveToMediaModal');
    const res = await pyApi.call('transfer_to_media', id, catKey || 'movies', note, ratingVal);
    if (res && res.status === 'ok') {
      showToast(i18n.t('tasks.toast.moved_media', { cat: i18n.mediaCatLabel(catKey) }), 'success');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('hub.toast.move_err'), 'error');
    }
  }

  function toggleSubtasks(id) {
    if (expandedSubtasks.has(id)) expandedSubtasks.delete(id);
    else expandedSubtasks.add(id);
    renderActiveList();
  }

  async function addSubtask(taskId, inputEl) {
    const val = (inputEl?.value || '').trim();
    if (!val) return;
    await pyApi.call('add_subtask', taskId, val);
    await load(true);
    document.querySelector('#tasksListContainer .subtasks-wrap input[data-enter-action="add-subtask"][data-id="' + CSS.escape(taskId) + '"]')?.focus();
  }

  async function toggleSubtask(taskId, subId) {
    await pyApi.call('toggle_subtask_checked', taskId, subId);
    await load(true);
  }

  async function deleteSubtask(taskId, subId) {
    await pyApi.call('delete_subtask', taskId, subId);
    await load(true);
  }

  function openEditById(id) {
    const t = tasksById.get(id);
    if (t) openEditModalWithObj(t);
  }

  function openEditModalWithObj(t) {
    document.getElementById('editTaskId').value = t.id || '';
    document.getElementById('editTaskRawTitle').value = t.raw_title || '';
    document.getElementById('editTaskTitle').value = t.title || '';
    document.getElementById('editTaskDirection').value = t.direction || 'Прочее';
    document.getElementById('editTaskDue').value = t.due_iso || '';
    document.getElementById('editTaskTime').value = t.time || '';
    document.getElementById('editTaskPriority').value = String(Math.min(3, Math.max(1, t.priority || 1)));
    document.getElementById('editTaskRecurrence').value = t.recurrence || '';
    document.getElementById('editTaskLocalPath').value = t.local_path || '';
    openModal('editTaskModal');
  }

  async function pickEditLocalFolder() {
    const inputEl = document.getElementById('editTaskLocalPath');
    const cur = (inputEl?.value || '').trim();
    const res = await pyApi.call('pick_local_folder', cur);
    if (res && res.status === 'ok' && res.path && inputEl) {
      inputEl.value = res.path;
    } else if (res && res.status === 'error') {
      showToast(res.message || i18n.t('tasks.toast.picker_err'), 'error');
    }
  }

  async function saveEditModal() {
    const id = document.getElementById('editTaskId').value;
    const raw = document.getElementById('editTaskRawTitle').value;
    const title = (document.getElementById('editTaskTitle').value || '').trim();
    if (!title) return;
    const dir = document.getElementById('editTaskDirection').value;
    const due = document.getElementById('editTaskDue').value;
    const time = document.getElementById('editTaskTime').value.trim();
    const prio = parseInt(document.getElementById('editTaskPriority').value || '1', 10);
    const rec = document.getElementById('editTaskRecurrence').value;
    const localPath = (document.getElementById('editTaskLocalPath')?.value || '').trim();

    const res = await pyApi.call('edit_task', id, title, dir, due, prio, raw, rec, time, localPath);
    if (res && res.status === 'ok') {
      closeModal('editTaskModal');
      showToast(i18n.t('tasks.toast.updated'), 'success');
      if (window.router.currentPage === 'hub') hubController.load(true);
      else if (window.router.currentPage === 'calendar') calendarController.load(true);
      else await load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_save'), 'error');
    }
  }

  function hasPending() {
    return pendingRemovals.size > 0;
  }

  return {
    load,
    switchTab,
    setQuickDirection,
    setQuickDate,
    onQuickTitleInput,
    setViewMode,
    setArchiveSub,
    setDirection,
    setArchiveMonth,
    onSearch,
    submitQuickAdd,
    complete,
    remove,
    deferTomorrow,
    restoreArchived,
    removeArchived,
    toggleInProgress,
    moveToMedia,
    confirmMoveToMedia,
    flushPending,
    hasPending,
    toggleSubtasks,
    addSubtask,
    toggleSubtask,
    deleteSubtask,
    openEditById,
    openEditModalWithObj,
    pickEditLocalFolder,
    saveEditModal
  };
})();
window.tasksController = tasksController;
