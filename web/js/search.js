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
    if (resEl) resEl.innerHTML = '<div class="empty-state">Начните вводить запрос для поиска по задачам, архиву и медиа...</div>';
    openModal('globalSearchModal');
    setTimeout(() => input?.focus(), 60);
  }

  const onInput = debounce(async (query) => {
    const resEl = document.getElementById('globalSearchResults');
    if (!resEl) return;
    if (!query || !query.trim()) {
      latestResults = [];
      selectedIdx = 0;
      resEl.innerHTML = '<div class="empty-state">Начните вводить запрос...</div>';
      return;
    }

    const res = await pyApi.call('global_search', query.trim());
    latestResults = res?.results || [];
    selectedIdx = 0;
    if (!latestResults.length) {
      resEl.innerHTML = '<div class="empty-state">Ничего не найдено.</div>';
      return;
    }

    delegateActions(resEl, {
      'select-result': (el) => select(parseInt(el.dataset.idx, 10))
    });
    resEl.innerHTML = latestResults.map((r, idx) => `
      <div class="task-row ${idx === 0 ? 'search-item-active' : ''}" style="cursor:pointer;" data-action="select-result" data-idx="${idx}">
        <div class="task-main">
          <div class="task-title">${escapeHtml(r.title)}</div>
          <div class="task-meta-line">
            <span class="tag tag-muted">${escapeHtml(r.category_label)}</span>
            <span class="card-meta">${escapeHtml(r.subtitle || '')}</span>
          </div>
        </div>
      </div>
    `).join('');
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
