// Global Search Controller (Ctrl+K)

const searchController = (() => {
  let latestResults = [];
  let selectedIdx = 0;
  let keysBound = false;

  function updateActiveRow() {
    const resEl = document.getElementById('globalSearchResults');
    if (!resEl) return;
    const rows = resEl.querySelectorAll('[data-idx]');
    rows.forEach((row) => {
      const idx = parseInt(row.dataset.idx, 10);
      const isAct = idx === selectedIdx;
      row.classList.toggle('search-item-active', isAct);
      if (isAct) row.scrollIntoView({ block: 'nearest' });
    });
  }

  function bindKeys() {
    if (keysBound) return;
    const input = document.getElementById('globalSearchInput');
    if (!input) return;
    keysBound = true;
    input.addEventListener('keydown', (ev) => {
      if (!latestResults.length) return;
      if (ev.key === 'ArrowDown') {
        ev.preventDefault();
        selectedIdx = (selectedIdx + 1) % latestResults.length;
        updateActiveRow();
      } else if (ev.key === 'ArrowUp') {
        ev.preventDefault();
        selectedIdx = (selectedIdx - 1 + latestResults.length) % latestResults.length;
        updateActiveRow();
      } else if (ev.key === 'Enter') {
        ev.preventDefault();
        select(selectedIdx);
      }
    });
  }

  function open() {
    bindKeys();
    latestResults = [];
    selectedIdx = 0;
    const input = document.getElementById('globalSearchInput');
    const resEl = document.getElementById('globalSearchResults');
    if (input) input.value = '';
    if (resEl) resEl.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('search.hint'))}</div>`;
    openModal('globalSearchModal');
    setTimeout(() => input?.focus(), 60);
  }

  function buildResultMeta(r) {
    const catKey = `search.cat.${r.category}`;
    const catLabel = i18n.t(catKey) !== catKey ? i18n.t(catKey) : (r.category_label || '');
    let subtitle = r.subtitle || '';
    if (r.category === 'tasks' && r.direction) {
      const parts = [i18n.dirLabel(r.direction)];
      if (r.due) parts.push(r.due);
      if (r.recurrence) parts.push(i18n.t('search.repeat', { rec: i18n.recurrenceLabel(r.recurrence) }));
      subtitle = parts.join(' • ');
    } else if (r.category === 'archive' && r.direction) {
      const tail = r.due || i18n.formatMonthHeader(r.month || '');
      subtitle = tail ? `${i18n.dirLabel(r.direction)} • ${tail}` : i18n.dirLabel(r.direction);
    } else if (r.category === 'media' && r.media_category) {
      const parts = [i18n.mediaCatLabel(r.media_category), i18n.mediaStatusLabel(r.media_status || 'planned')];
      if (r.rating !== null && r.rating !== undefined) parts.push(`★ ${r.rating}`);
      subtitle = parts.join(' • ');
    }
    return { catLabel, subtitle };
  }

  const onInput = debounce(async (query) => {
    const resEl = document.getElementById('globalSearchResults');
    if (!resEl) return;
    if (!query || !query.trim()) {
      latestResults = [];
      selectedIdx = 0;
      resEl.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('search.hint_short'))}</div>`;
      return;
    }

    const res = await pyApi.call('global_search', query.trim());
    latestResults = res?.results || [];
    selectedIdx = 0;
    if (!latestResults.length) {
      resEl.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('search.empty'))}</div>`;
      return;
    }

    delegateActions(resEl, {
      'select-result': (el) => select(parseInt(el.dataset.idx, 10))
    });
    resEl.innerHTML = latestResults.map((r, idx) => {
      const meta = buildResultMeta(r);
      return `
      <div class="task-row ${idx === 0 ? 'search-item-active' : ''}" style="cursor:pointer;" data-action="select-result" data-idx="${idx}">
        <div class="task-main">
          <div class="task-title">${escapeHtml(r.title)}</div>
          <div class="task-meta-line">
            <span class="tag tag-muted">${escapeHtml(meta.catLabel)}</span>
            <span class="card-meta">${escapeHtml(meta.subtitle)}</span>
          </div>
        </div>
      </div>`;
    }).join('');
  }, 180);

  function select(idx) {
    const r = latestResults[idx];
    if (!r) return;
    closeModal('globalSearchModal');
    if (r.target_page === 'tasks') {
      window.router.navigateTo('tasks', {
        tab: r.task_tab || 'active',
        direction: r.filter_direction || 'All',
        search: r.title,
        highlightTitle: r.title
      });
    } else if (r.target_page === 'media') {
      window.router.navigateTo('media', {
        category: r.media_category || 'all',
        status: r.media_status,
        search: r.title,
        highlightTitle: r.title
      });
    } else {
      window.router.navigateTo(r.target_page || 'hub');
    }
  }

  return { open, onInput, select };
})();

window.searchController = searchController;
window.openGlobalSearchModal = searchController.open;
