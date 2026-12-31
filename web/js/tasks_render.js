// Pure DOM Renderers for Tasks, Archive, and Media Transfer Grid (web/js/tasks_render.js)

const tasksRender = (() => {
  function renderTaskRowHtml(t, expandedSubtasks, draggable = false) {
    const dateCls = t.is_overdue ? 'overdue' : (t.is_today ? 'today' : '');
    const inProgBadge = t.is_in_progress ? `<span class="tag tag-in-progress">${escapeHtml(i18n.t('tasks.row.in_progress'))}</span>` : '';
    const dueBadge = t.due ? `<span class="tag tag-date ${dateCls}">${escapeHtml(t.due)}</span>` : '';
    const timeBadge = t.time ? `<span class="tag tag-muted">${escapeHtml(t.time)}</span>` : '';
    const recLabel = t.recurrence ? i18n.recurrenceLabel(t.recurrence) : '';
    const recBadge = recLabel ? `<span class="tag tag-muted">🔁 ${escapeHtml(recLabel)}</span>` : '';
    const prioBadge = t.priority > 1 ? `<span class="tag tag-muted">${escapeHtml(i18n.t('cal.weight_tag', { n: t.priority }))}</span>` : '';
    const subs = t.subtasks || [];
    const doneSubs = subs.filter((s) => s.checked).length;
    const subsBadge = subs.length > 0
      ? `<button type="button" class="tag tag-muted" style="border:none;cursor:pointer;" data-action="toggle-subtasks" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.subtasks_tip'))}">✓ ${doneSubs}/${subs.length}</button>`
      : '';
    const addSubBtn = subs.length === 0
      ? `<button type="button" class="icon-btn" data-action="toggle-subtasks" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.add_subtasks_tip'))}">≡+</button>`
      : '';
    const progIcon = t.is_in_progress ? '❚❚' : '▶';
    const progTitle = i18n.t(t.is_in_progress ? 'tasks.row.unprog' : 'tasks.row.prog');
    const subsHtml = renderSubtasksHtml(t, expandedSubtasks);
    const dragAttrs = draggable ? ` data-draggable-task="1" data-task-id="${escapeHtml(t.id)}"` : '';
    const dragHandle = draggable ? `<span class="task-drag-handle" title="${escapeHtml(i18n.t('tasks.row.drag_tip'))}" aria-hidden="true">⋮⋮</span>` : '';

    return `
      <div>
        <div class="task-row ${t.is_in_progress ? 'in-progress' : ''}"${dragAttrs}>
          ${dragHandle}
          <button type="button" class="task-check" data-action="complete" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('common.complete'))}">✓</button>
          <div class="task-main">
            <div class="task-title task-title-clickable" data-action="open-edit" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('hub.cockpit.click_edit'))}">${escapeHtml(t.title)}</div>
            <div class="task-meta-line">
              ${inProgBadge}
              <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
              ${dueBadge}${timeBadge}${recBadge}${prioBadge}${subsBadge}
            </div>
          </div>
          <div class="task-actions">
            ${renderTaskFolderBtnHtml(t)}
            ${addSubBtn}
            <button type="button" class="icon-btn ${t.is_in_progress ? 'active' : ''}" data-action="toggle-in-progress" data-id="${escapeHtml(t.id)}" title="${escapeHtml(progTitle)}">${progIcon}</button>
            <button type="button" class="icon-btn" data-action="defer-tomorrow" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.defer_tip'))}">${escapeHtml(i18n.t('common.plus1d'))}</button>
            <button type="button" class="icon-btn" data-action="open-edit" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('common.edit'))}">✎</button>
            <button type="button" class="icon-btn" data-action="move-to-media" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('tasks.row.media_tip'))}">🎬</button>
            <button type="button" class="icon-btn danger" data-action="remove" data-id="${escapeHtml(t.id)}" title="${escapeHtml(i18n.t('common.delete'))}">🗑</button>
          </div>
        </div>
        ${subsHtml}
      </div>`;
  }

  function renderTasksGroupsHtml(groups, expandedSubtasks, draggable = false) {
    return groups.map((g) => {
      const canDrop = Boolean(g.dropIso || g.dropAction);
      const dropAttrs = `${g.dropIso ? ` data-drop-iso="${escapeHtml(g.dropIso)}"` : ''}${g.dropAction ? ` data-drop-action="${escapeHtml(g.dropAction)}"` : ''}`;
      const subHtml = g.subtitle ? `<span class="task-group-sub">${escapeHtml(g.subtitle)}</span>` : '';
      const bodyHtml = g.items.length > 0
        ? g.items.map((t) => renderTaskRowHtml(t, expandedSubtasks, draggable)).join('')
        : `<div class="task-group-empty">${escapeHtml(g.emptyText || i18n.t('tasks.group.drop_hint'))}</div>`;
      return `
        <div class="task-group-card${canDrop ? ' task-group-droppable' : ''}${g.items.length === 0 ? ' is-empty' : ''}"${dropAttrs}>
          <div class="task-group-head">
            <div class="task-group-title">
              <span class="pill-dot" style="background:${g.color};"></span>
              <span>${escapeHtml(g.title)}</span>
              ${subHtml}
            </div>
            <span class="card-meta">${g.items.length}</span>
          </div>
          <div class="task-group-list">
            ${bodyHtml}
          </div>
        </div>`;
    }).join('');
  }

  function formatArchiveDueLabel(t) {
    if (t.fact_date) {
      const base = formatShortDateRu(t.fact_date);
      if (t.is_late && t.delay_days > 0) {
        return `${base} (+${t.delay_days}${i18n.t('common.day_short')})`;
      }
      return base;
    }
    return t.due || '';
  }

  function renderArchiveListHtml(items) {
    return items.map((t, idx) => {
      const dueLbl = formatArchiveDueLabel(t);
      const monthLbl = i18n.formatMonthHeader(t.month || '');
      return `
      <div class="task-row">
        <span style="color:var(--color-success); font-weight:700;">✓</span>
        <div class="task-main">
          <div class="task-title">${escapeHtml(t.title)}</div>
          <div class="task-meta-line">
            <span class="tag" style="color:${t.direction_color}; background:${t.direction_bg};">${escapeHtml(i18n.dirLabel(t.direction))}</span>
            ${dueLbl ? `<span class="tag ${t.is_late ? 'tag-date overdue' : 'tag-muted'}">${escapeHtml(dueLbl)}</span>` : ''}
            <span class="tag tag-muted">${escapeHtml(monthLbl)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button type="button" class="btn btn-sm" data-action="restore-archived" data-idx="${idx}" title="${escapeHtml(i18n.t('hub.done.restore_title'))}">${escapeHtml(i18n.t('tasks.row.restore_btn'))}</button>
          <button type="button" class="icon-btn danger" data-action="remove-archived" data-idx="${idx}" title="${escapeHtml(i18n.t('tasks.row.delete_arch'))}">🗑</button>
        </div>
      </div>`;
    }).join('');
  }

  function renderMoveMediaCatGridHtml(cats) {
    return (cats || []).map((c) => {
      const iconHtml = c.svg
        ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:15px; height:15px; color:${escapeHtml(c.color || '#6366F1')}; flex-shrink:0;">${c.svg}</svg>`
        : `<span style="font-size:15px; line-height:1; flex-shrink:0;">${escapeHtml(c.emoji || '⭐')}</span>`;
      return `
        <button type="button" class="move-media-cat-btn" data-action="confirm-move-media" data-move-cat="${escapeHtml(c.key)}">
          ${iconHtml}
          <span>${escapeHtml(i18n.mediaCatLabel(c.key))}</span>
        </button>`;
    }).join('');
  }

  return {
    renderTaskRowHtml,
    renderTasksGroupsHtml,
    renderArchiveListHtml,
    renderMoveMediaCatGridHtml
  };
})();
window.tasksRender = tasksRender;
