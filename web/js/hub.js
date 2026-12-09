// Today Hub Controller: Focus Cockpit + Pomodoro + Strict Today Plan + Completed Today + Tempo Pulse (web/js/hub.js)

const hubController = (() => {
  let hubData = null;
  let tasksById = new Map();
  let expandedSubtasks = new Set();
  let triageExpanded = false;
  let activeFocusId = localStorage.getItem('life_os_focus_task_id') || '';
  const pendingRemovals = new Map();

  // Pomodoro / Focus Timer state (survives tab switching)
  let timerTotalSec = 25 * 60;
  let timerLeftSec = 25 * 60;
  let timerRunning = false;
  let timerIsBreak = false;
  let timerIntervalId = null;

  function getPomodoroKey() {
    return `life_os_pomodoros_${formatLocalIso(new Date())}`;
  }

  function getPomodoroCount() {
    return parseInt(localStorage.getItem(getPomodoroKey()) || '0', 10) || 0;
  }

  function incrementPomodoroCount() {
    const next = getPomodoroCount() + 1;
    localStorage.setItem(getPomodoroKey(), String(next));
    const el = document.getElementById('hubStatPomodoros');
    if (el) el.textContent = next;
  }

  function playTimerChime() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const now = ctx.currentTime;
      [523.25, 659.25, 783.99].forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(freq, now + idx * 0.14);
        gain.gain.setValueAtTime(0.08, now + idx * 0.14);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.14 + 0.35);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.14);
        osc.stop(now + idx * 0.14 + 0.38);
      });
    } catch {}
  }

  function formatTimer(secs) {
    const m = Math.floor(Math.max(0, secs) / 60);
    const s = Math.max(0, secs) % 60;
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function syncCockpitIdleState(inProgressCount = null) {
    const cardEl = document.getElementById('hubCockpitCard');
    if (!cardEl) return;
    let count = inProgressCount;
    if (count === null) {
      count = (hubData?.focus_tasks || []).filter((t) => t.bucket === 'in_progress' && !pendingRemovals.has(t.id)).length;
    }
    const isIdle = !timerRunning && timerLeftSec === timerTotalSec && count === 0;
    cardEl.classList.toggle('is-idle', isIdle);
  }

  function renderTimerUi() {
    const disp = document.getElementById('hubTimerDisplay');
    const bar = document.getElementById('hubTimerProgressBar');
    const toggleBtn = document.getElementById('hubTimerToggleBtn');
    const statusEl = document.getElementById('hubTimerStatus');
    const cardEl = document.getElementById('hubCockpitCard');

    if (disp) disp.textContent = formatTimer(timerLeftSec);
    const pct = timerTotalSec > 0 ? Math.min(100, Math.round(((timerTotalSec - timerLeftSec) / timerTotalSec) * 100)) : 0;
    if (bar) bar.style.width = `${pct}%`;
    if (toggleBtn) toggleBtn.textContent = timerRunning ? i18n.t('hub.cockpit.pause') : i18n.t('hub.cockpit.start');
    if (cardEl) cardEl.classList.toggle('timer-running', timerRunning);
    if (statusEl) {
      if (timerRunning) statusEl.textContent = i18n.t(timerIsBreak ? 'hub.cockpit.break_running' : 'hub.cockpit.running');
      else if (timerLeftSec < timerTotalSec) statusEl.textContent = i18n.t('hub.cockpit.paused');
      else statusEl.textContent = i18n.t(timerIsBreak ? 'hub.cockpit.break_ready' : 'hub.cockpit.ready');
    }
    syncCockpitIdleState();
  }

  function bindTimerPresets() {
    const box = document.getElementById('hubTimerPresets');
    if (!box) return;
    delegateActions(box, {
      'timer-preset': (btn) => {
        const mins = parseInt(btn.dataset.mins || '25', 10);
        const isBreak = btn.dataset.break === '1';
        setTimerPreset(mins, isBreak, btn);
      }
    });
  }

  function setTimerPreset(mins, isBreak = false, activeBtn = null) {
    clearInterval(timerIntervalId);
    timerIntervalId = null;
    timerRunning = false;
    timerIsBreak = Boolean(isBreak);
    timerTotalSec = Math.max(1, mins) * 60;
    timerLeftSec = timerTotalSec;
    document.querySelectorAll('#hubTimerPresets .tasks-date-chip').forEach((b) => {
      b.classList.toggle('active', activeBtn ? b === activeBtn : Number(b.dataset.mins) === mins && (b.dataset.break === '1') === timerIsBreak);
    });
    renderTimerUi();
  }

  function toggleTimer() {
    if (timerRunning) {
      clearInterval(timerIntervalId);
      timerIntervalId = null;
      timerRunning = false;
      renderTimerUi();
      return;
    }
    if (timerLeftSec <= 0) timerLeftSec = timerTotalSec;
    timerRunning = true;
    renderTimerUi();
    timerIntervalId = setInterval(() => {
      timerLeftSec -= 1;
      if (timerLeftSec <= 0) {
        clearInterval(timerIntervalId);
        timerIntervalId = null;
        timerRunning = false;
        timerLeftSec = 0;
        renderTimerUi();
        playTimerChime();
        if (!timerIsBreak) {
          incrementPomodoroCount();
          showToast(i18n.t('hub.cockpit.focus_done'), 'success', 4500);
        } else {
          showToast(i18n.t('hub.cockpit.break_done'), 'info', 4000);
        }
        return;
      }
      renderTimerUi();
    }, 1000);
  }

  function resetTimer() {
    clearInterval(timerIntervalId);
    timerIntervalId = null;
    timerRunning = false;
    timerLeftSec = timerTotalSec;
    renderTimerUi();
  }

  function onQuickTitleInput(val) {
    const el = document.getElementById('hubSmartPreview');
    if (!el) return;
    const html = renderSmartPreviewHtml(val);
    el.innerHTML = html;
    el.classList.toggle('visible', Boolean(html));
  }

  function updateHeaderClock() {
    const now = new Date();
    const dateEl = document.getElementById('hubDateLabel');
    const clockEl = document.getElementById('hubClock');
    if (dateEl) {
      const formatted = now.toLocaleDateString(i18n.locale(), { weekday: 'long', day: 'numeric', month: 'long' });
      dateEl.textContent = formatted.charAt(0).toUpperCase() + formatted.slice(1);
    }
    if (clockEl) {
      clockEl.textContent = now.toLocaleTimeString(i18n.locale(), { hour: '2-digit', minute: '2-digit' });
    }
  }

  async function load(force = false) {
    updateHeaderClock();
    bindTimerPresets();
    const data = force ? await pyApi.callFresh('get_hub_data') : await pyApi.call('get_hub_data');
    if (!data) return false;
    hubData = data;
    render();
    return true;
  }

  function render() {
    if (!hubData) return;
    tasksById = new Map();

    const stats = hubData.stats || {};
    const elOverdue = document.getElementById('hubStatOverdue');
    const elToday = document.getElementById('hubStatToday');
    const elPomos = document.getElementById('hubStatPomodoros');
    if (elOverdue) elOverdue.textContent = stats.overdue_count || 0;
    if (elToday) elToday.textContent = stats.today_count || 0;
    if (elPomos) elPomos.textContent = getPomodoroCount();

    appController.updateSidebarStats(hubData);
    appController.updateSyncBadge(hubData.sync_status);

    const visibleFocus = (hubData.focus_tasks || []).filter((t) => !pendingRemovals.has(t.id));
    visibleFocus.forEach((t) => tasksById.set(t.id, t));

    const inProgress = visibleFocus.filter((t) => t.bucket === 'in_progress');
    const overdue = visibleFocus.filter((t) => t.bucket === 'overdue');
    const todayTasks = visibleFocus.filter((t) => t.bucket === 'today');

    renderFocusCockpit(inProgress);
    renderTimerUi();
    renderOverdueTriage(overdue);
    renderTodayPlan(todayTasks);
    renderCompletedToday(hubData.completed_today_list || []);
    renderPulse(hubData.week_forecast || [], hubData.activity_pulse || {});
  }

  function renderFocusCockpit(inProgress) {
    const switcher = document.getElementById('hubFocusSwitcher');
    const body = document.getElementById('hubCockpitBody');
    if (!body) return;

    delegateActions(body, {
      'complete-task': (el) => completeTask(el.dataset.id),
      'toggle-in-progress': (el) => toggleInProgress(el.dataset.id),
      'open-edit': (el) => openEditTask(el.dataset.id),
      'open-folder': (el) => openTaskFolder(el.dataset.folderPath),
      'toggle-subtasks': (el) => toggleSubtasks(el.dataset.id),
      'delete-subtask': (el) => deleteSubtask(el.dataset.id, el.dataset.subId),
      'toggle-subtask': (el) => toggleSubtask(el.dataset.id, el.dataset.subId),
      'add-subtask': (el) => addSubtask(el.dataset.id, el)
    });

    if (switcher) {
      delegateActions(switcher, {
        'pick-focus': (el) => {
          activeFocusId = el.dataset.id || '';
          localStorage.setItem('life_os_focus_task_id', activeFocusId);
          renderFocusCockpit(inProgress);
        }
      });
      if (inProgress.length > 1) {
        switcher.innerHTML = inProgress.map((t, i) => `
          <button type="button" class="tasks-date-chip ${(t.id === activeFocusId || (!inProgress.some((x) => x.id === activeFocusId) && i === 0)) ? 'active' : ''}" data-action="pick-focus" data-id="${escapeHtml(t.id)}" title="${escapeHtml(t.title)}">
            #${i + 1}
          </button>`).join('');
      } else {
        switcher.innerHTML = '';
      }
    }

    syncCockpitIdleState(inProgress.length);

    if (!inProgress.length) {
      body.innerHTML = `<div class="hub-cockpit-empty">${escapeHtml(i18n.t('hub.cockpit.empty'))}</div>`;
      return;
    }

    const current = inProgress.find((t) => t.id === activeFocusId) || inProgress[0];
    activeFocusId = current.id;
    const subs = current.subtasks || [];
    const doneSubs = subs.filter((s) => s.checked).length;
    const dateClass = current.is_overdue ? 'overdue' : (current.is_today ? 'today' : '');
    const duePart = current.due ? `<span class="tag tag-date ${dateClass}">${escapeHtml(current.due)}</span>` : '';
    const timePart = current.time ? `<span class="tag tag-muted">${escapeHtml(current.time)}</span>` : '';
    const subsHtml = renderSubtasksHtml(current, expandedSubtasks);

    body.innerHTML = `
      <div class="hub-cockpit-task">
        <div class="hub-cockpit-task-top">
          <div style="min-width:0; flex:1;">
            <div class="hub-cockpit-task-title" data-action="open-edit" data-id="${escapeHtml(current.id)}" title="${escapeHtml(i18n.t('hub.cockpit.click_edit'))}">${escapeHtml(current.title)}</div>
            <div class="task-meta-line" style="margin-top:5px;">
              <span class="tag" style="color:${current.direction_color}; background:${current.direction_bg};">${escapeHtml(i18n.dirLabel(current.direction))}</span>
              ${duePart}${timePart}
              <button type="button" class="tag tag-muted" style="border:none;cursor:pointer;" data-action="toggle-subtasks" data-id="${escapeHtml(current.id)}">
                ${subs.length ? `✓ ${doneSubs}/${subs.length}` : escapeHtml(i18n.t('hub.cockpit.add_steps'))}
              </button>
            </div>
          </div>
          <div class="pills-row" style="flex-shrink:0;">
            ${renderTaskFolderBtnHtml(current)}
            <button type="button" class="btn btn-sm" data-action="toggle-in-progress" data-id="${escapeHtml(current.id)}" title="${escapeHtml(i18n.t('hub.cockpit.unfocus_title'))}">${escapeHtml(i18n.t('hub.cockpit.unfocus'))}</button>
            <button type="button" class="btn btn-sm btn-primary" data-action="complete-task" data-id="${escapeHtml(current.id)}">${escapeHtml(i18n.t('hub.cockpit.done_btn'))}</button>
          </div>
        </div>
        ${subsHtml}
      </div>`;
  }

  function renderOverdueTriage(overdue) {
    const wrap = document.getElementById('hubOverdueTriage');
    const cntEl = document.getElementById('hubTriageCount');
    const toggleBtn = document.getElementById('hubTriageToggleBtn');
    const listEl = document.getElementById('hubOverdueList');
    if (!wrap || !listEl) return;

    if (!overdue.length) {
      wrap.style.display = 'none';
      triageExpanded = false;
      return;
    }

    wrap.style.display = 'flex';
    if (cntEl) cntEl.textContent = overdue.length;
    if (toggleBtn) toggleBtn.textContent = triageExpanded ? i18n.t('hub.triage.collapse') : i18n.t('hub.triage.expand');
    listEl.style.display = triageExpanded ? 'flex' : 'none';

    if (!triageExpanded) return;

    delegateActions(listEl, {
      'triage-today': (el) => moveTaskToDate(el.dataset.id, 'today', el),
      'triage-tomorrow': (el) => moveTaskToDate(el.dataset.id, 'tomorrow', el),
      'triage-unassign': (el) => unassignTaskDate(el.dataset.id, el),
      'open-edit': (el) => openEditTask(el.dataset.id)
    });

    listEl.innerHTML = overdue.map((t) => `
      <div class="task-row" style="padding:7px 9px;">
        <div class="task-main">
          <div class="task-title task-title-clickable" data-action="open-edit" data-id="${escapeHtml(t.id)}">${escapeHtml(t.title)}</div>
          <div class="task-meta-line">
            <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
            ${t.due ? `<span class="tag tag-date overdue">${escapeHtml(t.due)}</span>` : ''}
          </div>
        </div>
        <div class="pills-row" style="flex-shrink:0;">
          <button type="button" class="tasks-date-chip" data-action="triage-today" data-id="${escapeHtml(t.id)}">${escapeHtml(i18n.t('common.today'))}</button>
          <button type="button" class="tasks-date-chip" data-action="triage-tomorrow" data-id="${escapeHtml(t.id)}">${escapeHtml(i18n.t('common.plus1d'))}</button>
          <button type="button" class="tasks-date-chip" data-action="triage-unassign" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('hub.triage.backlog_title'))}">${escapeHtml(i18n.t('hub.triage.backlog'))}</button>
        </div>
      </div>`).join('');
  }

  function bindFocusActions(container) {
    delegateActions(container, {
      'complete-task': (el) => completeTask(el.dataset.id, el),
      'toggle-subtasks': (el) => toggleSubtasks(el.dataset.id),
      'focus-task': (el) => focusTask(el.dataset.id),
      'defer-tomorrow': (el) => moveTaskToDate(el.dataset.id, 'tomorrow', el),
      'open-edit': (el) => openEditTask(el.dataset.id),
      'open-folder': (el) => openTaskFolder(el.dataset.folderPath),
      'delete-subtask': (el) => deleteSubtask(el.dataset.id, el.dataset.subId),
      'toggle-subtask': (el) => toggleSubtask(el.dataset.id, el.dataset.subId),
      'add-subtask': (el) => addSubtask(el.dataset.id, el)
    });
  }

  function renderTodayPlan(tasks) {
    const container = document.getElementById('hubFocusList');
    if (!container) return;
    bindFocusActions(container);
    preserveScroll(container, () => {
      if (!tasks.length) {
        container.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('hub.plan.empty'))}</div>`;
        return;
      }

      container.innerHTML = tasks.map((t) => {
        const timePart = t.time ? `<span class="tag tag-muted">${escapeHtml(t.time)}</span>` : '';
        const recPart = t.is_recurring ? '<span class="tag tag-muted">🔁</span>' : '';
        const subs = t.subtasks || [];
        const doneSubs = subs.filter((s) => s.checked).length;
        const subsBadge = subs.length > 0
          ? `<button type="button" class="tag tag-muted" style="border:none;cursor:pointer;" data-action="toggle-subtasks" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.subtasks_tip'))}">✓ ${doneSubs}/${subs.length}</button>`
          : '';
        const addSubBtn = subs.length === 0
          ? `<button type="button" class="icon-btn" data-action="toggle-subtasks" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.add_subtasks_tip'))}">≡+</button>`
          : '';
        const subsHtml = renderSubtasksHtml(t, expandedSubtasks);

        return `
          <div>
            <div class="task-row">
              <button type="button" class="task-check" data-action="complete-task" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('common.complete'))}">✓</button>
              <div class="task-main">
                <div class="task-title task-title-clickable" data-action="open-edit" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('hub.cockpit.click_edit'))}">${escapeHtml(t.title)}</div>
                <div class="task-meta-line">
                  <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
                  ${timePart}${recPart}${subsBadge}
                </div>
              </div>
              <div class="task-actions">
                ${renderTaskFolderBtnHtml(t)}
                ${addSubBtn}
                <button type="button" class="icon-btn" data-action="focus-task" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.focus_tip'))}">▶</button>
                <button type="button" class="icon-btn" data-action="defer-tomorrow" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.defer_tip'))}">${escapeHtml(i18n.t('common.plus1d'))}</button>
                <button type="button" class="icon-btn" data-action="open-edit" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('common.edit'))}">✎</button>
              </div>
            </div>
            ${subsHtml}
          </div>`;
      }).join('');
    });
  }

  function renderCompletedToday(archivedToday) {
    const container = document.getElementById('hubCompletedTodayList');
    const badgeEl = document.getElementById('hubDoneTodayBadge');
    const headerStat = document.getElementById('hubStatDoneToday');
    const optimistic = [...pendingRemovals.values()].map((e) => ({ ...e.task, _optimistic: true }));
    const combined = [...optimistic, ...archivedToday];

    if (badgeEl) badgeEl.textContent = combined.length;
    if (headerStat) headerStat.textContent = combined.length;
    if (!container) return;

    delegateActions(container, {
      'restore-done': (el) => restoreCompletedTask(el.dataset.raw)
    });

    if (!combined.length) {
      container.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('hub.done.empty'))}</div>`;
      return;
    }

    container.innerHTML = combined.map((t) => `
      <div class="hub-done-row ${t._optimistic ? 'optimistic' : ''}">
        <span class="hub-done-check">✓</span>
        <div class="hub-done-title" title="${escapeHtml(t.title)}">${escapeHtml(t.title)}</div>
        <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
        ${t._optimistic
          ? `<span class="tag tag-muted">${escapeHtml(i18n.t('hub.done.just_now'))}</span>`
          : `<button type="button" class="icon-btn" data-action="restore-done" data-raw="${escapeHtml(t.raw_title || t.title)}" title="${escapeHtml(i18n.t('hub.done.restore_title'))}">↩</button>`}
      </div>`).join('');
  }

  function renderPulse(weekForecast, pulse) {
    const setTxt = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.textContent = val;
    };
    setTxt('hubPulse7d', pulse.last_7d_count ?? 0);
    setTxt('hubPulseActiveDays', pulse.active_days_12w ?? 0);
    setTxt('hubPulseBest', pulse.best_day_count ?? 0);
    setTxt('hubPulse12wTotal', i18n.t('hub.pulse.items_count', { count: pulse.total_12w ?? 0 }));

    const wfEl = document.getElementById('hubWeekForecast');
    if (wfEl) {
      delegateActions(wfEl, {
        'open-cal-day': (el) => window.router.navigateTo('calendar', { openDate: el.dataset.iso })
      });
      const wdNames = i18n.weekdaysShort();
      wfEl.innerHTML = weekForecast.map((d) => {
        const barH = d.count === 0 ? 3 : Math.min(18, 4 + d.count * 3);
        const dtObj = d.iso ? new Date(`${d.iso}T00:00:00`) : null;
        const wdLbl = (dtObj && !Number.isNaN(dtObj.getTime())) ? wdNames[dtObj.getDay()] : d.weekday;
        const dayLbl = `${wdLbl} ${d.day_num}`;
        return `
          <button type="button" class="hub-wf-day ${d.is_today ? 'today' : ''}" data-heat="${d.heat_level}" data-action="open-cal-day" data-iso="${escapeHtml(d.iso)}" title="${escapeHtml(i18n.t('hub.pulse.day_tip', { day: dayLbl, count: d.count, weight: d.weight_sum }))}">
            <div class="hub-wf-bar-track"><span class="hub-wf-bar" style="height:${barH}px;"></span></div>
            <span class="hub-wf-count">${d.count}</span>
            <span class="hub-wf-lbl">${escapeHtml(dayLbl)}</span>
          </button>`;
      }).join('');
    }

    const hmEl = document.getElementById('hubHeatmapGrid');
    if (hmEl) {
      const days = pulse.days || [];
      hmEl.innerHTML = days.map((d) => `
        <span class="hm-cell lv-${d.level} ${d.is_today ? 'today' : ''} ${d.is_future ? 'future' : ''}" title="${escapeHtml(d.label)}: ${escapeHtml(i18n.t('hub.pulse.closed', { count: d.count }))}"></span>
      `).join('');
    }
  }

  async function restoreCompletedTask(rawTitle) {
    if (!rawTitle) return;
    const res = await pyApi.call('restore_archived_task', rawTitle);
    if (res && res.status === 'ok') {
      showToast(i18n.t('hub.done.restored'), 'success');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('hub.done.restore_err'), 'error');
    }
  }

  function toggleTriage(forceOpen = null) {
    triageExpanded = forceOpen === true ? true : !triageExpanded;
    const visibleFocus = (hubData?.focus_tasks || []).filter((t) => !pendingRemovals.has(t.id));
    renderOverdueTriage(visibleFocus.filter((t) => t.bucket === 'overdue'));
  }

  async function deferAllOverdue(kind) {
    const overdue = (hubData?.focus_tasks || []).filter((t) => t.bucket === 'overdue' && !pendingRemovals.has(t.id));
    if (!overdue.length) return;
    const targetIso = resolveQuickDateIso(kind === 'today' ? 'today' : 'tomorrow');
    let moved = 0;
    for (const t of overdue) {
      const res = await pyApi.call('assign_task_time', t.id, targetIso, null);
      if (res && res.status === 'ok') moved += 1;
    }
    if (moved > 0) {
      triageExpanded = false;
      showToast(i18n.t('hub.toast.moved_count', { count: moved }), 'success');
      await load(true);
    }
  }

  async function moveTaskToDate(taskId, kind, triggerEl = null) {
    const t = tasksById.get(taskId);
    const row = triggerEl?.closest('.task-row');
    if (window.fx && row) {
      await fx.animateOut(row, 'fx-defer-out', 330);
    }
    const targetIso = kind === 'today' ? resolveQuickDateIso('today') : resolvePlusOneDayIso(t?.due_iso);
    const res = await pyApi.call('assign_task_time', taskId, targetIso, null);
    if (res && res.status === 'ok') {
      const msg = kind === 'today'
        ? i18n.t('hub.toast.moved_today')
        : (targetIso === resolveQuickDateIso('tomorrow')
          ? i18n.t('hub.toast.moved_tomorrow')
          : i18n.t('hub.toast.moved_date', { date: `${targetIso.slice(8, 10)}.${targetIso.slice(5, 7)}` }));
      showToast(msg, 'info');
      await load(true);
    } else {
      if (row) {
        row.classList.remove('fx-defer-out');
        delete row.dataset.fxAnimating;
      }
      showToast(res?.message || i18n.t('hub.toast.move_err'), 'error');
    }
  }

  async function unassignTaskDate(taskId, triggerEl = null) {
    const row = triggerEl?.closest('.task-row');
    if (window.fx && row) {
      await fx.animateOut(row, 'fx-defer-out', 330);
    }
    const res = await pyApi.call('unassign_task_date', taskId);
    if (res && res.status === 'ok') {
      showToast(i18n.t('hub.toast.backlog_ok'), 'info');
      await load(true);
    } else {
      if (row) {
        row.classList.remove('fx-defer-out');
        delete row.dataset.fxAnimating;
      }
      showToast(res?.message || i18n.t('hub.toast.backlog_err'), 'error');
    }
  }

  async function submitQuickTask() {
    const titleInput = document.getElementById('hubQuickTitle');
    const rawTitle = (titleInput?.value || '').trim();
    if (!rawTitle) return;

    await flushPending();
    const parsed = parseSmartTaskInput(rawTitle);
    const dir = parsed.direction || 'Работа';
    const due = parsed.due || hubData?.today_iso || formatLocalIso(new Date());
    const prio = parsed.priority || 1;
    const time = parsed.time || '';

    const res = await pyApi.call('add_task', parsed.title, dir, due, prio, null, '', time);
    if (res && res.status === 'ok') {
      titleInput.value = '';
      onQuickTitleInput('');
      showToast(i18n.t('hub.plan.added'), 'success');
      await load(true);
      if (window.fx) {
        fx.highlightAdded('#hubFocusList', '.task-row', '.task-title', parsed.title);
      }
    } else {
      showToast(res?.message || i18n.t('common.err_add'), 'error');
    }
  }

  function toggleSubtasks(id) {
    if (expandedSubtasks.has(id)) expandedSubtasks.delete(id);
    else expandedSubtasks.add(id);
    render();
  }

  async function addSubtask(taskId, inputEl) {
    const val = (inputEl?.value || '').trim();
    if (!val) return;
    await pyApi.call('add_subtask', taskId, val);
    await load(true);
    const scope = document.getElementById('page-hub');
    scope?.querySelector(`.subtasks-wrap input[data-enter-action="add-subtask"][data-id="${CSS.escape(taskId)}"]`)?.focus();
  }

  async function toggleSubtask(taskId, subId) {
    await pyApi.call('toggle_subtask_checked', taskId, subId);
    await load(true);
  }

  async function deleteSubtask(taskId, subId) {
    await pyApi.call('delete_subtask', taskId, subId);
    await load(true);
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

  function hasPending() {
    return pendingRemovals.size > 0;
  }

  async function completeTask(taskId, triggerEl = null) {
    const t = tasksById.get(taskId);
    if (!t || pendingRemovals.has(taskId)) return;
    const row = triggerEl?.closest('.task-row') || triggerEl?.closest('.hub-cockpit-task');
    if (window.fx && row) {
      if (triggerEl?.classList.contains('task-check')) {
        fx.pulseEl(triggerEl, 'fx-check-pop', 440);
      }
      fx.burst(triggerEl || row, t.direction_color || '#10B981', 14);
      await fx.animateOut(row, 'fx-complete-out', 390);
    }
    const commit = async () => pyApi.call('complete_task', taskId, t.raw_title || '');
    const timer = setTimeout(async () => {
      if (!pendingRemovals.has(taskId)) return;
      pendingRemovals.delete(taskId);
      await commit();
      await load(true);
    }, 4000);

    pendingRemovals.set(taskId, { timer, commit, task: t });
    render();
    showToast(i18n.t('hub.toast.completed'), 'success', 4000, {
      label: i18n.t('common.undo'),
      onClick: () => {
        const entry = pendingRemovals.get(taskId);
        if (entry) clearTimeout(entry.timer);
        pendingRemovals.delete(taskId);
        render();
      }
    });
  }

  async function focusTask(taskId) {
    activeFocusId = taskId;
    localStorage.setItem('life_os_focus_task_id', taskId);
    const t = tasksById.get(taskId);
    if (t && !t.is_in_progress) {
      await pyApi.call('toggle_task_in_progress', taskId, t.raw_title || '');
    }
    await load(true);
    if (window.fx) {
      fx.pulseEl(document.getElementById('hubCockpitCard'), 'fx-focus-pulse', 820);
    }
  }

  async function toggleInProgress(taskId) {
    const t = tasksById.get(taskId);
    await pyApi.call('toggle_task_in_progress', taskId, t?.raw_title || '');
    await load(true);
  }

  function openEditTask(taskId) {
    const t = tasksById.get(taskId);
    if (t && window.tasksController) {
      tasksController.openEditModalWithObj(t);
    }
  }

  return {
    load,
    updateHeaderClock,
    onQuickTitleInput,
    submitQuickTask,
    completeTask,
    focusTask,
    toggleInProgress,
    openEditTask,
    toggleSubtasks,
    addSubtask,
    toggleSubtask,
    deleteSubtask,
    toggleTriage,
    deferAllOverdue,
    toggleTimer,
    resetTimer,
    flushPending,
    hasPending
  };
})();
window.hubController = hubController;
