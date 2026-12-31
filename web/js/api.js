// PyWebView IPC Bridge Wrapper, SWR Cache & Core DOM Helpers

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
window.escapeHtml = escapeHtml;

function debounce(fn, wait = 200) {
  let timer = null;
  return function (...args) {
    clearTimeout(timer);
    timer = setTimeout(() => fn.apply(this, args), wait);
  };
}
window.debounce = debounce;

function onDOMReady(fn) {
  if (typeof fn !== 'function') return;
  if (document.readyState === 'interactive' || document.readyState === 'complete') {
    fn();
  } else {
    document.addEventListener('DOMContentLoaded', fn, { once: true });
  }
}
window.onDOMReady = onDOMReady;

function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('open');
}
function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove('open');
}
window.openModal = openModal;
window.closeModal = closeModal;

function showToast(message, type = 'info', duration = 2600, action = null) {
  const stack = document.getElementById('appToastContainer');
  if (!stack) return;
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const textSpan = document.createElement('span');
  textSpan.textContent = message;
  el.appendChild(textSpan);

  let removed = false;
  const removeEl = () => {
    if (!removed) {
      removed = true;
      el.classList.add('fx-toast-out');
      setTimeout(() => el.remove(), 320);
    }
  };
  const timer = setTimeout(removeEl, duration);

  if (action && action.label && typeof action.onClick === 'function') {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'toast-action-btn';
    btn.textContent = action.label;
    btn.addEventListener('click', () => {
      clearTimeout(timer);
      removeEl();
      action.onClick();
    });
    el.appendChild(btn);
  }

  stack.appendChild(el);
}
window.showToast = showToast;

function highlightMatchedItem(containerId, itemSelector, titleSelector, title) {
  if (!title) return;
  const norm = title.trim().toLowerCase();
  const root = document.getElementById(containerId);
  if (!root) return;
  for (const el of root.querySelectorAll(itemSelector)) {
    const txt = (el.querySelector(titleSelector)?.textContent || '').trim().toLowerCase();
    if (txt === norm || (norm && txt.includes(norm))) {
      el.scrollIntoView({ block: 'nearest' });
      el.classList.remove('flash-highlight');
      void el.offsetWidth;
      el.classList.add('flash-highlight');
      break;
    }
  }
}
window.highlightMatchedItem = highlightMatchedItem;

async function copyTextToClipboard(text) {
  if (!text) return false;
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    await navigator.clipboard.writeText(text);
    return true;
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  document.execCommand('copy');
  ta.remove();
  return true;
}
window.copyTextToClipboard = copyTextToClipboard;

const DIRECTIONS = [
  { id: 'Работа', color: '#3B82F6', bg: 'rgba(59, 130, 246, 0.12)' },
  { id: 'Учёба', color: '#8B5CF6', bg: 'rgba(139, 92, 246, 0.12)' },
  { id: 'Здоровье', color: '#10B981', bg: 'rgba(16, 185, 129, 0.12)' },
  { id: 'Быт', color: '#F59E0B', bg: 'rgba(245, 158, 11, 0.12)' },
  { id: 'Саморазвитие', color: '#06B6D4', bg: 'rgba(6, 182, 212, 0.12)' },
  { id: 'Прочее', color: '#64748B', bg: 'rgba(100, 116, 139, 0.12)' }
];
window.DIRECTIONS = DIRECTIONS;

function getDirectionColor(dir) {
  const found = DIRECTIONS.find((d) => d.id === dir);
  return found ? found.color : '#64748B';
}
window.getDirectionColor = getDirectionColor;

function formatShortDateRu(iso) {
  if (!iso || typeof iso !== 'string') return '';
  const m = iso.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
  return m ? `${m[3]}.${m[2]}.${m[1]}` : iso;
}
window.formatShortDateRu = formatShortDateRu;

function preserveScroll(target, renderFn) {
  const el = typeof target === 'string' ? document.getElementById(target) : target;
  if (!el) return renderFn();
  const top = el.scrollTop;
  const res = renderFn(el);
  el.scrollTop = top;
  return res;
}
window.preserveScroll = preserveScroll;

function delegateActions(target, handlers) {
  const root = typeof target === 'string' ? document.getElementById(target) : target;
  if (!root || root.dataset.actionsBound === '1') return root;
  root.dataset.actionsBound = '1';

  root.addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-action]');
    if (!el || !root.contains(el)) return;
    if (el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA') return;
    const fn = handlers[el.dataset.action];
    if (fn) {
      if (el.dataset.stop === '1') ev.stopPropagation();
      fn(el, ev);
    }
  });

  root.addEventListener('change', (ev) => {
    const el = ev.target.closest('[data-change-action]');
    if (!el || !root.contains(el)) return;
    const fn = handlers[el.dataset.changeAction];
    if (fn) fn(el, ev);
  });

  root.addEventListener('keydown', (ev) => {
    const el = ev.target.closest('[data-enter-action]');
    if (!el || !root.contains(el) || ev.key !== 'Enter') return;
    const fn = handlers[el.dataset.enterAction];
    if (fn) fn(el, ev);
  });

  return root;
}
window.delegateActions = delegateActions;

const SPHERE_ICONS = {
  All: '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
  Работа: '<rect width="20" height="14" x="2" y="7" rx="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
  Учёба: '<path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
  Здоровье: '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
  Быт: '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
  Саморазвитие: '<path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/>',
  Прочее: '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>'
};
window.SPHERE_ICONS = SPHERE_ICONS;

function formatLocalIso(dt) {
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}
window.formatLocalIso = formatLocalIso;

function resolveQuickDateIso(kind) {
  const d = new Date();
  if (kind === 'tomorrow') {
    d.setDate(d.getDate() + 1);
  } else if (kind === 'weekend') {
    const day = d.getDay();
    d.setDate(d.getDate() + (day === 0 ? 0 : 7 - day));
  }
  return formatLocalIso(d);
}
window.resolveQuickDateIso = resolveQuickDateIso;

function resolvePlusOneDayIso(dueIso) {
  const now = new Date();
  const todayMid = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  let base = todayMid;
  if (typeof dueIso === 'string') {
    const m = dueIso.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (m) {
      const parsed = new Date(parseInt(m[1], 10), parseInt(m[2], 10) - 1, parseInt(m[3], 10));
      if (!Number.isNaN(parsed.getTime()) && parsed > todayMid) {
        base = parsed;
      }
    }
  }
  const next = new Date(base.getFullYear(), base.getMonth(), base.getDate() + 1);
  return formatLocalIso(next);
}
window.resolvePlusOneDayIso = resolvePlusOneDayIso;

function getUiZoom() {
  const z = parseFloat(document.documentElement.style.zoom || '1');
  return Number.isFinite(z) && z > 0 ? z : 1;
}
window.getUiZoom = getUiZoom;

function computeAutoUiScale() {
  const w = window.innerWidth || 1280;
  const h = window.innerHeight || 720;
  if (w >= 2100 && h >= 1100) return 1.2;
  if (w >= 1650 && h >= 900) return 1.12;
  if (w >= 1480 && h >= 820) return 1.06;
  return 1.0;
}
window.computeAutoUiScale = computeAutoUiScale;

function renderDirectionTabsHtml(items, activeDir) {
  const tabs = [{ id: 'All', label: i18n.t('common.all'), color: '#6366F1' }, ...DIRECTIONS.map((d) => ({ id: d.id, label: i18n.dirLabel(d.id), color: d.color }))];
  const src = Array.isArray(items) ? items : [];
  return tabs.map((t) => {
    const cnt = t.id === 'All' ? src.length : src.filter((it) => it.direction === t.id).length;
    const svgBody = SPHERE_ICONS[t.id] || SPHERE_ICONS.Прочее;
    return `
      <button type="button" class="tasks-dir-tab toolbar-tab-pill ${activeDir === t.id ? 'active' : ''}" data-action="set-dir" data-dir="${escapeHtml(t.id)}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:14px; height:14px; color:${t.color}; flex-shrink:0;">${svgBody}</svg>
        <span>${escapeHtml(t.label)}</span>
        <span class="toolbar-tab-count">${cnt}</span>
      </button>`;
  }).join('');
}
window.renderDirectionTabsHtml = renderDirectionTabsHtml;

function renderSubtasksHtml(t, expandedSet) {
  if (!expandedSet || !expandedSet.has(t.id)) return '';
  const subs = t.subtasks || [];
  return `
    <div class="subtasks-wrap">
      ${subs.map((s) => `
        <div class="subtask-row ${s.checked ? 'done' : ''}">
          <input type="checkbox" ${s.checked ? 'checked' : ''} data-change-action="toggle-subtask" data-id="${escapeHtml(t.id)}" data-sub-id="${escapeHtml(s.id)}">
          <span style="flex:1;">${escapeHtml(s.content)}</span>
          <button type="button" class="icon-btn danger" data-action="delete-subtask" data-id="${escapeHtml(t.id)}" data-sub-id="${escapeHtml(s.id)}">✕</button>
        </div>
      `).join('')}
      <div style="display:flex; gap:6px; margin-top:4px;">
        <input type="text" class="input" style="height:28px; flex:1;" placeholder="${escapeHtml(i18n.t('subtask.placeholder'))}" data-enter-action="add-subtask" data-id="${escapeHtml(t.id)}">
      </div>
    </div>`;
}
window.renderSubtasksHtml = renderSubtasksHtml;

function openTaskFolder(path) {
  if (path) pyApi.call('open_file_folder', path);
}
window.openTaskFolder = openTaskFolder;

function renderTaskFolderBtnHtml(t) {
  if (!t || !t.local_path) return '';
  return `<button type="button" class="icon-btn" data-action="open-folder" data-folder-path="${escapeHtml(t.local_path)}" title="${escapeHtml(i18n.t('task.open_folder', { path: t.local_path }))}">📁</button>`;
}
window.renderTaskFolderBtnHtml = renderTaskFolderBtnHtml;

function parseSmartTaskInput(rawText) {
  const original = String(rawText || '').trim();
  const empty = { title: original, due: null, time: null, direction: null, priority: null, matched: [] };
  if (!original) return empty;

  let working = ` ${original} `;
  let due = null;
  let time = null;
  let direction = null;
  let priority = null;
  const matched = [];

  const stripOnce = (re, onMatch) => {
    working = working.replace(re, (full, ...args) => {
      const lead = /^\s/.test(full) ? ' ' : '';
      return onMatch(...args) ? lead : full;
    });
  };

  // 1. Weight marker: !1..3
  stripOnce(/(?:^|\s)!([1-3])(?=$|\s|[.,!?;:])/, (lvl) => {
    priority = parseInt(lvl, 10);
    matched.push({ kind: 'prio', label: i18n.t('smart.weight', { n: priority }) });
    return true;
  });

  // 2. Sphere hashtag: RU & EN hashtags
  const sphereMap = {
    работа: 'Работа', учёба: 'Учёба', учеба: 'Учёба',
    здоровье: 'Здоровье', быт: 'Быт', саморазвитие: 'Саморазвитие', прочее: 'Прочее',
    work: 'Работа', study: 'Учёба', health: 'Здоровье',
    home: 'Быт', life: 'Быт', growth: 'Саморазвитие', other: 'Прочее'
  };
  stripOnce(/(?:^|\s)#(работа|уч[её]ба|здоровье|быт|саморазвитие|прочее|work|study|health|home|life|growth|other)(?=$|\s|[.,!?;:])/i, (word) => {
    const mapped = sphereMap[word.toLowerCase()];
    if (!mapped) return false;
    direction = mapped;
    matched.push({ kind: 'dir', label: `#${i18n.dirLabel(mapped)}` });
    return true;
  });

  // 3. Time: 18:00, в 18:00, or at 18:00 (excludes ranges like 18:00-19:00)
  stripOnce(/(?:^|\s)(?:(?:в|at)\s+)?([01]?\d|2[0-3]):([0-5]\d)(?=$|\s|[.,!?;:])/i, (hh, mm) => {
    time = `${hh.padStart(2, '0')}:${mm}`;
    matched.push({ kind: 'time', label: `⏰ ${time}` });
    return true;
  });

  // 4a. Relative date keywords (RU & EN)
  const now = new Date();
  const todayMid = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  stripOnce(/(?:^|\s)(сегодня|завтра|послезавтра|today|tomorrow|day\s+after\s+tomorrow)(?=$|\s|[.,!?;:])/i, (kw) => {
    const low = kw.toLowerCase().replace(/\s+/g, ' ');
    const dt = new Date(todayMid);
    const offset = (low === 'завтра' || low === 'tomorrow')
      ? 1
      : ((low === 'послезавтра' || low === 'day after tomorrow') ? 2 : 0);
    dt.setDate(dt.getDate() + offset);
    due = formatLocalIso(dt);
    const labelMap = { 0: i18n.t('common.today'), 1: i18n.t('common.tomorrow'), 2: i18n.t('common.day_after') };
    matched.push({ kind: 'due', label: `📅 ${labelMap[offset]}` });
    return true;
  });

  // 4b. Explicit weekdays (RU & EN)
  if (!due) {
    const wdMap = {
      понедельник: 1, пн: 1, вторник: 2, вт: 2, среда: 3, среду: 3, ср: 3,
      четверг: 4, чт: 4, пятница: 5, пятницу: 5, пт: 5,
      суббота: 6, субботу: 6, сб: 6, воскресенье: 0, вс: 0,
      monday: 1, mon: 1, tuesday: 2, tue: 2, wednesday: 3, wed: 3,
      thursday: 4, thu: 4, friday: 5, fri: 5, saturday: 6, sat: 6, sunday: 0, sun: 0
    };
    const wdNames = i18n.weekdaysShort();
    const handleWd = (w) => {
      const targetDow = wdMap[w.toLowerCase()];
      if (targetDow === undefined) return false;
      const curDow = todayMid.getDay();
      let delta = (targetDow - curDow + 7) % 7;
      if (delta === 0) delta = 7;
      const dt = new Date(todayMid);
      dt.setDate(dt.getDate() + delta);
      due = formatLocalIso(dt);
      matched.push({ kind: 'due', label: `📅 ${wdNames[targetDow]} (${String(dt.getDate()).padStart(2, '0')}.${String(dt.getMonth() + 1).padStart(2, '0')})` });
      return true;
    };
    stripOnce(/(?:^|\s)(?:(?:в|на|on|next)\s+)?(понедельник|вторник|среду|среда|четверг|пятницу|пятница|субботу|суббота|воскресенье|monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?=$|\s|[.,!?;:])/i, handleWd);
    if (!due) {
      stripOnce(/(?:^|\s)(?:(?:в|на|on|next)\s+|!)(пн|вт|ср|чт|пт|сб|вс|mon|tue|wed|thu|fri|sat|sun)(?=$|\s|[.,!?;:])/i, handleWd);
    }
  }

  // 4c. Explicit date YYYY-MM-DD, DD.MM, or DD.MM.YYYY
  if (!due) {
    stripOnce(/(?:^|\s)(?:(?:до|на|by|on)\s+)?(\d{4})-(\d{1,2})-(\d{1,2})(?=$|\s|[.,!?;:])/i, (yStr, mStr, dStr) => {
      const y = parseInt(yStr, 10);
      const m = parseInt(mStr, 10);
      const d = parseInt(dStr, 10);
      if (m < 1 || m > 12 || d < 1 || d > 31) return false;
      const dt = new Date(y, m - 1, d);
      if (dt.getMonth() !== m - 1 || dt.getDate() !== d) return false;
      due = formatLocalIso(dt);
      matched.push({ kind: 'due', label: `📅 ${due}` });
      return true;
    });
  }
  if (!due) {
    stripOnce(/(?:^|\s)(?:(?:до|на|by|on)\s+)?(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?(?=$|\s|[.,!?;:])/i, (ddStr, mmStr, yyyyStr) => {
      const d = parseInt(ddStr, 10);
      const m = parseInt(mmStr, 10);
      if (m < 1 || m > 12 || d < 1 || d > 31) return false;
      const y = yyyyStr ? parseInt(yyyyStr, 10) : todayMid.getFullYear();
      let dt = new Date(y, m - 1, d);
      if (dt.getMonth() !== m - 1 || dt.getDate() !== d) return false;
      if (!yyyyStr && dt < todayMid) {
        dt = new Date(y + 1, m - 1, d);
      }
      due = formatLocalIso(dt);
      matched.push({ kind: 'due', label: `📅 ${String(d).padStart(2, '0')}.${String(m).padStart(2, '0')}` });
      return true;
    });
  }

  const clean = working.replace(/\s{2,}/g, ' ').trim();
  return {
    title: clean || original,
    due,
    time,
    direction,
    priority,
    matched
  };
}
window.parseSmartTaskInput = parseSmartTaskInput;

function renderSmartPreviewHtml(rawText) {
  const res = parseSmartTaskInput(rawText);
  if (!res.matched.length) return '';
  return `<span class="smart-preview-hint">${escapeHtml(i18n.t('smart.recognized'))}</span>` +
    res.matched.map((m) => `<span class="smart-token-chip">${escapeHtml(m.label)}</span>`).join('');
}
window.renderSmartPreviewHtml = renderSmartPreviewHtml;

const pyApi = {
  _cache: {},
  _inFlight: new Map(),
  _readyPromise: null,
  _getters: new Set([
    'get_hub_data',
    'get_tasks',
    'get_calendar_data',
    'get_archived_tasks',
    'get_media_items',
    'get_in_progress_media',
    'get_tierlists',
    'get_shared_tierlists',
    'get_settings'
  ]),
  _invalidationMap: {
    add_task: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    edit_task: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    complete_task: ['get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks'],
    delete_task: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    toggle_task_in_progress: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    add_subtask: ['get_tasks', 'get_hub_data'],
    toggle_subtask_checked: ['get_tasks', 'get_hub_data'],
    delete_subtask: ['get_tasks', 'get_hub_data'],
    transfer_to_media: ['get_hub_data', 'get_tasks', 'get_calendar_data', 'get_media_items', 'get_in_progress_media', 'get_tierlists'],
    assign_task_time: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    update_task_time_duration: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    unassign_task_time: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    unassign_task_date: ['get_hub_data', 'get_tasks', 'get_calendar_data'],
    restore_archived_task: ['get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks'],
    save_corrected_archive_date: ['get_archived_tasks', 'get_hub_data'],
    edit_archived_task: ['get_archived_tasks', 'get_hub_data'],
    delete_archived_task: ['get_archived_tasks', 'get_hub_data'],
    add_media_item: ['get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_hub_data'],
    update_media_item: ['get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_hub_data'],
    update_media_progress: ['get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_hub_data'],
    delete_media_item: ['get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_hub_data'],
    create_tierlist: ['get_tierlists', 'get_media_items', 'get_hub_data'],
    update_tierlist_meta: ['get_tierlists', 'get_media_items', 'get_in_progress_media', 'get_hub_data'],
    reorder_tierlists: ['get_tierlists', 'get_media_items'],
    delete_tierlist: ['get_tierlists', 'get_media_items', 'get_in_progress_media', 'get_hub_data'],
    import_shared_tierlist: ['get_shared_tierlists'],
    import_tierlist_from_file: ['get_shared_tierlists'],
    delete_shared_tierlist: ['get_shared_tierlists'],
    link_shared_aliases: ['get_shared_tierlists'],
    copy_shared_item_to_personal: ['get_media_items', 'get_tierlists', 'get_hub_data'],
    save_settings: ['get_settings', 'get_hub_data'],
    choose_data_folder: ['get_settings', 'get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks', 'get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_shared_tierlists'],
    set_data_dir: ['get_settings', 'get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks', 'get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_shared_tierlists'],
    reset_data_dir: ['get_settings', 'get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks', 'get_media_items', 'get_in_progress_media', 'get_tierlists', 'get_shared_tierlists'],
    trigger_todoist_sync: ['get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks'],
    clear_tasks_cache: ['get_hub_data', 'get_tasks', 'get_calendar_data', 'get_archived_tasks']
  },

  _clone(val) {
    if (val === null || val === undefined || typeof val !== 'object') return val;
    try {
      return structuredClone(val);
    } catch {
      return JSON.parse(JSON.stringify(val));
    }
  },

  isBridgeReady(method = 'get_hub_data') {
    const api = window.pywebview && window.pywebview.api;
    if (!api) return false;
    if (typeof api.get_hub_data !== 'function') return false;
    if (method && typeof api[method] !== 'function') return false;
    return true;
  },

  waitForReady(timeoutMs = 15000, method = 'get_hub_data') {
    if (this.isBridgeReady(method)) return Promise.resolve(true);
    if (this._readyPromise) return this._readyPromise;

    this._readyPromise = new Promise((resolve) => {
      const start = Date.now();
      let settled = false;
      const finish = (ok) => {
        if (settled) return;
        settled = true;
        if (!ok) this._readyPromise = null;
        resolve(ok);
      };

      const check = () => {
        if (settled) return;
        if (this.isBridgeReady(method)) {
          finish(true);
          return;
        }
        if (Date.now() - start >= timeoutMs) {
          finish(false);
          return;
        }
        setTimeout(check, 25);
      };

      window.addEventListener('pywebviewready', () => {
        // pywebviewready can fire just before _createApi finishes binding all methods
        if (this.isBridgeReady(method)) finish(true);
        else setTimeout(check, 10);
      }, { once: true });

      check();
    });
    return this._readyPromise;
  },

  invalidate(pattern) {
    const keys = Object.keys(this._cache);
    keys.forEach((k) => {
      if (!pattern || k.startsWith(pattern)) delete this._cache[k];
    });
  },

  async call(method, ...args) {
    const ready = await this.waitForReady(15000, method);
    if (!ready || !this.isBridgeReady(method)) {
      console.warn(`[pyApi] Bridge method unavailable: ${method}`);
      return null;
    }

    const cacheKey = `${method}:${JSON.stringify(args)}`;
    const isGetter = this._getters.has(method);

    if (this._invalidationMap[method]) {
      this._invalidationMap[method].forEach((prefix) => this.invalidate(prefix));
    }

    if (isGetter && cacheKey in this._cache) {
      const cached = this._clone(this._cache[cacheKey]);
      if (!this._inFlight.has(cacheKey)) {
        const bg = Promise.resolve(window.pywebview.api[method](...args))
          .then((fresh) => {
            if (fresh !== undefined) this._cache[cacheKey] = this._clone(fresh);
          })
          .catch(() => {})
          .finally(() => this._inFlight.delete(cacheKey));
        this._inFlight.set(cacheKey, bg);
      }
      return cached;
    }

    if (this._inFlight.has(cacheKey)) {
      return this._clone(await this._inFlight.get(cacheKey));
    }

    const req = Promise.resolve(window.pywebview.api[method](...args))
      .then((res) => {
        if (isGetter && res !== undefined) {
          this._cache[cacheKey] = this._clone(res);
        }
        return res;
      })
      .finally(() => {
        this._inFlight.delete(cacheKey);
      });

    this._inFlight.set(cacheKey, req);
    try {
      const res = await req;
      return this._clone(res);
    } catch (err) {
      console.error(`[pyApi Error] ${method}:`, err);
      return null;
    }
  },

  async callFresh(method, ...args) {
    this.invalidate(`${method}:`);
    return this.call(method, ...args);
  }
};
window.pyApi = pyApi;
