// Media Library Controller (web/js/media.js)

const mediaController = (() => {
  let mediaData = { games: [], movies: [], tv_series: [], anime: [], manga: [], books: [] };
  let mode = 'active'; // 'active' | 'archive'
  let categoryFilter = 'games';
  let archiveSub = 'all'; // 'all' | 'completed' | 'dropped'
  let sortMode = 'rating';
  let searchQuery = '';
  let quickStatus = 'planned';
  let visibleList = [];
  let lastRouletteItem = null;
  let rouletteTimer = null;

  const CATEGORIES = [
    {
      key: 'games',
      label: 'Игры',
      single: 'Игра',
      color: '#6366F1',
      actionVerb: 'Играю',
      svg: '<line x1="6" x2="10" y1="12" y2="12"/><line x1="8" x2="8" y1="10" y2="14"/><line x1="15" x2="15.01" y1="13" y2="13"/><line x1="18" x2="18.01" y1="11" y2="11"/><rect width="20" height="12" x="2" y="6" rx="6"/>'
    },
    {
      key: 'movies',
      label: 'Фильмы',
      single: 'Фильм',
      color: '#EC4899',
      actionVerb: 'Смотрю',
      svg: '<rect width="20" height="20" x="2" y="2" rx="2.18" ry="2.18"/><line x1="7" x2="7" y1="2" y2="22"/><line x1="17" x2="17" y1="2" y2="22"/><line x1="2" x2="22" y1="12" y2="12"/><line x1="2" x2="7" y1="7" y2="7"/><line x1="2" x2="7" y1="17" y2="17"/><line x1="17" x2="22" y1="17" y2="17"/><line x1="17" x2="22" y1="7" y2="7"/>'
    },
    {
      key: 'tv_series',
      label: 'Сериалы',
      single: 'Сериал',
      color: '#8B5CF6',
      actionVerb: 'Смотрю',
      svg: '<rect width="20" height="15" x="2" y="7" rx="2"/><polyline points="17 2 12 7 7 2"/>'
    },
    {
      key: 'anime',
      label: 'Аниме',
      single: 'Аниме',
      color: '#F43F5E',
      actionVerb: 'Смотрю',
      svg: '<path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/>'
    },
    {
      key: 'manga',
      label: 'Манга',
      single: 'Манга',
      color: '#06B6D4',
      actionVerb: 'Читаю',
      svg: '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>'
    },
    {
      key: 'books',
      label: 'Книги',
      single: 'Книга',
      color: '#10B981',
      actionVerb: 'Читаю',
      svg: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1-2.5-2.5Z"/><path d="M6 6h10"/><path d="M6 10h10"/>'
    }
  ];

  const CAT_MAP = Object.fromEntries(CATEGORIES.map((c) => [c.key, c]));
  window.MEDIA_CATEGORIES = CATEGORIES;

  const TIER_DEFS = [
    { key: 'masterpiece', title: 'Шедевры & Высший балл (9.0–10.0)', rgb: '245, 158, 11', color: '#F59E0B', cls: 'tier-masterpiece', min: 9.0 },
    { key: 'great', title: 'Отличные & Рекомендую (7.5–8.9)', rgb: '16, 185, 129', color: '#10B981', cls: 'tier-great', min: 7.5 },
    { key: 'good', title: 'Хорошие & Крепкие (6.0–7.4)', rgb: '59, 130, 246', color: '#3B82F6', cls: 'tier-good', min: 6.0 },
    { key: 'mediocre', title: 'Средние & На любителя (0.1–5.9)', rgb: '139, 92, 246', color: '#8B5CF6', cls: 'tier-mediocre', min: 0.01 },
    { key: 'unrated', title: 'Без оценки / В планах', rgb: '148, 163, 184', color: '#94A3B8', cls: 'tier-unrated', min: -1 }
  ];

  function getMediaTier(item) {
    const r = Number(item.rating);
    if (item.rating !== null && item.rating !== undefined && item.rating !== '' && Number.isFinite(r) && r > 0) {
      return TIER_DEFS.find((t) => r >= t.min) || TIER_DEFS[3];
    }
    return TIER_DEFS[4];
  }

  async function load(force = false, extra = null) {
    if (extra && extra.category && CAT_MAP[extra.category]) {
      categoryFilter = extra.category;
    }
    if (extra && typeof extra.search === 'string') {
      searchQuery = extra.search.trim().toLowerCase();
      const searchEl = document.getElementById('mediaSearchInput');
      if (searchEl) searchEl.value = extra.search;
    } else if (extra && extra.status) {
      mode = (extra.status === 'completed' || extra.status === 'dropped') ? 'archive' : 'active';
      searchQuery = '';
      const searchEl = document.getElementById('mediaSearchInput');
      if (searchEl) searchEl.value = '';
    }
    const res = force ? await pyApi.callFresh('get_media_items', 'all') : await pyApi.call('get_media_items', 'all');
    if (res) mediaData = res;
    syncToolbarState();
    render();
    if (extra && extra.highlightTitle) {
      highlightMatchedItem('mediaContentArea', '.media-item-card', '.media-card-title', extra.highlightTitle);
    }
    if (force) appController.refreshSidebarStats();
  }

  function syncToolbarState() {
    const isSearching = Boolean(searchQuery);
    document.getElementById('mediaModeActualBtn')?.classList.toggle('active', mode === 'active' && !isSearching);
    document.getElementById('mediaModeArchiveBtn')?.classList.toggle('active', mode === 'archive' && !isSearching);

    const quickCard = document.getElementById('mediaQuickAddCard');
    if (quickCard) quickCard.style.display = (mode === 'archive' && !isSearching) ? 'none' : 'flex';

    const subEl = document.getElementById('mediaArchiveSubFilters');
    if (subEl) subEl.style.display = (mode === 'archive' && !isSearching) ? 'inline-flex' : 'none';

    document.getElementById('mediaSubAllBtn')?.classList.toggle('active', archiveSub === 'all');
    document.getElementById('mediaSubCompletedBtn')?.classList.toggle('active', archiveSub === 'completed');
    document.getElementById('mediaSubDroppedBtn')?.classList.toggle('active', archiveSub === 'dropped');

    const quickEl = document.getElementById('mediaQuickTitle');
    if (quickEl && CAT_MAP[categoryFilter]) {
      quickEl.placeholder = i18n.t('media.quick_placeholder', { cat: i18n.mediaCatLabel(categoryFilter) });
    }
  }

  function setMode(m) {
    mode = m;
    if (searchQuery) {
      searchQuery = '';
      const searchEl = document.getElementById('mediaSearchInput');
      if (searchEl) searchEl.value = '';
    }
    syncToolbarState();
    render(true);
  }

  function setCategory(cat) {
    if (!CAT_MAP[cat]) return;
    categoryFilter = cat;
    syncToolbarState();
    render(true);
    const activeTabBtn = document.querySelector(`#mediaCategoryTabsBar .media-tab[data-cat="${CSS.escape(cat)}"]`);
    if (activeTabBtn && window.fx && CAT_MAP[cat]) {
      fx.popChip(activeTabBtn, CAT_MAP[cat].color);
    }
  }

  function setArchiveSub(sub) {
    archiveSub = sub;
    syncToolbarState();
    render(true);
  }

  function onSortChange(val) {
    sortMode = val || 'rating';
    render();
  }

  const onSearch = debounce((val) => {
    searchQuery = (val || '').trim().toLowerCase();
    syncToolbarState();
    render();
  }, 180);

  function clearSearch() {
    searchQuery = '';
    const el = document.getElementById('mediaSearchInput');
    if (el) el.value = '';
    syncToolbarState();
    render();
  }

  function setQuickStatus(status) {
    quickStatus = status;
    document.querySelectorAll('#quickMediaStatusChips .date-chip').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.status === status);
    });
  }

  function renderCategoryTabs() {
    const bar = document.getElementById('mediaCategoryTabsBar');
    if (!bar) return;
    delegateActions(bar, { 'set-category': (el) => setCategory(el.dataset.cat) });
    bar.innerHTML = mediaRender.renderCategoryTabsHtml(CATEGORIES, mediaData, categoryFilter);
  }

  function updateArchiveSubCounts(catList) {
    const completed = catList.filter((m) => m.status === 'completed').length;
    const dropped = catList.filter((m) => m.status === 'dropped').length;
    const allCount = completed + dropped;

    const btnAll = document.getElementById('mediaSubAllBtn');
    const btnDone = document.getElementById('mediaSubCompletedBtn');
    const btnDrop = document.getElementById('mediaSubDroppedBtn');

    if (btnAll) btnAll.textContent = i18n.t('media.sub.all', { count: allCount });
    if (btnDone) {
      btnDone.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="#10B981" stroke-width="2.8" style="width:11px; height:11px;"><polyline points="20 6 9 17 4 12"/></svg><span>${escapeHtml(i18n.t('media.sub.completed', { count: completed }))}</span>`;
    }
    if (btnDrop) {
      btnDrop.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="#EF4444" stroke-width="2.5" style="width:11px; height:11px;"><line x1="18" x2="6" y1="6" y2="18"/><line x1="6" x2="18" y1="6" y2="18"/></svg><span>${escapeHtml(i18n.t('media.sub.dropped', { count: dropped }))}</span>`;
    }
  }

  function sortItems(list) {
    return [...list].sort((a, b) => {
      if (sortMode === 'title') return (a.title || '').localeCompare(b.title || '', i18n.getLang());
      if (sortMode === 'date_asc') return (a.added_date || '').localeCompare(b.added_date || '');
      if (sortMode === 'date_desc') return (b.added_date || '').localeCompare(a.added_date || '');
      if (a.status === 'in_progress' && b.status !== 'in_progress') return -1;
      if (b.status === 'in_progress' && a.status !== 'in_progress') return 1;
      const ra = Number.isFinite(Number(a.rating)) && a.rating !== null && a.rating !== '' ? Number(a.rating) : -1;
      const rb = Number.isFinite(Number(b.rating)) && b.rating !== null && b.rating !== '' ? Number(b.rating) : -1;
      if (rb !== ra) return rb - ra;
      return (a.title || '').localeCompare(b.title || '', i18n.getLang());
    });
  }

  function bindAreaActions(area) {
    delegateActions(area, {
      'clear-search': () => clearSearch(),
      'open-archive': () => setMode('archive'),
      'start-item': (el) => startItem(parseInt(el.dataset.idx, 10), el),
      'rate-item': (el) => openRateByIndex(parseInt(el.dataset.idx, 10)),
      'edit-item': (el) => openEditByIndex(parseInt(el.dataset.idx, 10)),
      'remove-item': (el) => remove(parseInt(el.dataset.idx, 10), el)
    });
    if (area.dataset.mediaDndBound === '1') return;
    area.dataset.mediaDndBound = '1';

    area.addEventListener('dragstart', (ev) => {
      const card = ev.target.closest('.media-item-card[data-media-title]');
      if (!card || !area.contains(card)) return;
      card.classList.add('fx-dragging');
      const payload = { category: card.dataset.mediaCat, title: card.dataset.mediaTitle };
      window.__draggedMedia = payload;
      if (ev.dataTransfer) {
        ev.dataTransfer.setData('application/x-lifeos-media', JSON.stringify(payload));
        ev.dataTransfer.effectAllowed = 'move';
      }
      document.getElementById('sidebarNowMediaCard')?.classList.add('drag-hint-ready');
    });

    area.addEventListener('dragend', (ev) => {
      const card = ev.target.closest('.media-item-card[data-media-title]');
      if (card) card.classList.remove('fx-dragging');
      window.__draggedMedia = null;
      document.getElementById('sidebarNowMediaCard')?.classList.remove('drag-hint-ready', 'drag-over');
    });
  }

  async function startItem(idx, triggerEl = null) {
    const it = visibleList[idx];
    if (!it) return;
    const card = triggerEl?.closest('.media-item-card');
    if (window.fx && card) {
      fx.burst(triggerEl, CAT_MAP[it.category]?.color || '#6366F1', 12);
      await fx.animateOut(card, 'fx-defer-out', 330);
    }
    const res = await pyApi.call('update_media_item', it.category, it.title, { status: 'in_progress' });
    if (res && res.status === 'ok') {
      showToast(i18n.t('media.toast.started', { title: it.title }), 'success');
      await load(true);
    }
  }

  function render(animate = false) {
    const area = document.getElementById('mediaContentArea');
    if (!area) return;
    bindAreaActions(area);

    renderCategoryTabs();
    const catList = (mediaData[categoryFilter] || []).map((it) => ({
      ...it,
      category: categoryFilter,
      category_label: CAT_MAP[categoryFilter].single
    }));
    updateArchiveSubCounts(catList);

    const isSearching = Boolean(searchQuery);
    let filtered = [];
    if (isSearching) {
      // Search inside the active category across BOTH Актуальное and Архив simultaneously
      filtered = catList.filter((it) => `${it.title || ''} ${it.note || ''}`.toLowerCase().includes(searchQuery));
    } else if (mode === 'active') {
      filtered = catList.filter((it) => it.status === 'in_progress' || it.status === 'planned');
    } else if (archiveSub === 'completed') {
      filtered = catList.filter((it) => it.status === 'completed');
    } else if (archiveSub === 'dropped') {
      filtered = catList.filter((it) => it.status === 'dropped');
    } else {
      filtered = catList.filter((it) => it.status === 'completed' || it.status === 'dropped');
    }

    const bannerHtml = isSearching ? mediaRender.renderSearchBannerHtml(i18n.mediaCatLabel(categoryFilter), filtered.length) : '';

    preserveScroll(area, () => {
      if (!filtered.length) {
        visibleList = [];
        const archiveCount = catList.filter((m) => m.status === 'completed' || m.status === 'dropped').length;
        area.innerHTML = mediaRender.renderEmptyStateHtml(isSearching, mode, archiveCount, bannerHtml);
        return;
      }

      const hideStatusPill = !isSearching && mode === 'archive' && (archiveSub === 'completed' || archiveSub === 'dropped');

      if (sortMode === 'rating' && (isSearching || mode === 'archive')) {
        const ordered = [];
        const chunks = [];
        const bucketMap = Object.fromEntries(TIER_DEFS.map((t) => [t.key, []]));
        filtered.forEach((it) => bucketMap[getMediaTier(it).key].push(it));
        const activeBuckets = TIER_DEFS.filter((t) => bucketMap[t.key].length > 0);
        const showHeaders = activeBuckets.length > 1;

        activeBuckets.forEach((tier) => {
          const items = sortItems(bucketMap[tier.key]);
          if (showHeaders) {
            chunks.push(`
              <div class="media-tier-header" style="--tier-rgb:${tier.rgb};">
                <span>${escapeHtml(i18n.mediaTierTitle(tier.key))}</span>
                <span class="media-tier-count">${escapeHtml(i18n.t('media.tier_count', { count: items.length }))}</span>
              </div>`);
          }
          items.forEach((it) => {
            const idx = ordered.length;
            ordered.push(it);
            chunks.push(mediaRender.renderCardHtml(it, idx, getMediaTier(it), hideStatusPill));
          });
        });

        visibleList = ordered;
        area.innerHTML = `${bannerHtml}<div class="media-grid">${chunks.join('')}</div>`;
        if (animate && window.fx) fx.staggerList(area, '.media-item-card', 12);
        return;
      }

      visibleList = sortItems(filtered);
      area.innerHTML = `${bannerHtml}<div class="media-grid">${visibleList.map((it, idx) => mediaRender.renderCardHtml(it, idx, getMediaTier(it), hideStatusPill)).join('')}</div>`;
      if (animate && window.fx) fx.staggerList(area, '.media-item-card', 12);
    });
  }

  function parseRatingInput(id) {
    const el = document.getElementById(id);
    if (!el) return { ok: true, value: null };
    if (el.validity && el.validity.badInput) {
      return { ok: false, error: i18n.t('media.toast.bad_rating') };
    }
    const raw = (el.value || '').trim();
    if (!raw) return { ok: true, value: null };
    const num = Number(raw.replace(',', '.'));
    if (!Number.isFinite(num) || num < 0 || num > 10) {
      return { ok: false, error: i18n.t('media.toast.bad_rating') };
    }
    return { ok: true, value: Math.round(num * 100) / 100 };
  }

  async function submitQuickAdd() {
    const titleEl = document.getElementById('mediaQuickTitle');
    const title = (titleEl?.value || '').trim();
    if (!title) {
      showToast(i18n.t('media.toast.enter_title'), 'info');
      return;
    }

    const ratingCheck = parseRatingInput('mediaQuickRating');
    if (!ratingCheck.ok) {
      showToast(ratingCheck.error, 'error');
      return;
    }

    let status = quickStatus || 'planned';
    const rating = ratingCheck.value;
    if (rating !== null && (status === 'planned' || status === 'in_progress')) {
      status = 'completed';
    }
    const note = (document.getElementById('mediaQuickNote')?.value || '').trim();

    const res = await pyApi.call('add_media_item', categoryFilter, { title, status, rating, note });
    if (res && res.status === 'ok') {
      titleEl.value = '';
      const ratingEl = document.getElementById('mediaQuickRating');
      if (ratingEl) ratingEl.value = '';
      const noteEl = document.getElementById('mediaQuickNote');
      if (noteEl) noteEl.value = '';
      setQuickStatus('planned');
      const isArchived = status === 'completed' || status === 'dropped';
      const catLbl = i18n.mediaCatLabel(categoryFilter);
      showToast(i18n.t(isArchived ? 'media.toast.added_archive' : 'media.toast.added', { title, cat: catLbl }), 'success');
      await load(true);
      if (window.fx) {
        fx.highlightAdded('#mediaContentArea', '.media-item-card', '.media-card-title', title);
      }
    } else {
      showToast(res?.message || i18n.t('common.err_add'), 'error');
    }
  }

  async function remove(idx, triggerEl = null) {
    const it = visibleList[idx];
    if (!it) return;
    const card = triggerEl?.closest('.media-item-card');
    if (window.fx && card) {
      fx.shatter(card, '#EF4444', 18);
      await fx.animateOut(card, 'fx-shatter-out', 440);
    }
    const res = await pyApi.call('delete_media_item', it.category, it.title);
    if (res && res.status === 'ok') {
      showToast(i18n.t('media.toast.deleted', { title: it.title }), 'info');
      await load(true);
    }
  }

  function openEditByIndex(idx) {
    const it = visibleList[idx];
    if (it) openEditModalWithObj(it);
  }

  function openEditModalWithObj(it) {
    document.getElementById('editMediaOrigCat').value = it.category;
    document.getElementById('editMediaOrigTitle').value = it.title;
    document.getElementById('editMediaTitle').value = it.title;
    document.getElementById('editMediaCategory').value = it.category;
    document.getElementById('editMediaStatus').value = it.status || 'planned';
    document.getElementById('editMediaRating').value = it.rating ?? '';
    document.getElementById('editMediaNote').value = it.note || '';
    toggleEditRatingField();
    openModal('editMediaModal');
  }

  function toggleEditRatingField() {
    const st = document.getElementById('editMediaStatus').value;
    const field = document.getElementById('editMediaRatingField');
    if (field) field.style.display = (st === 'completed' || st === 'dropped') ? 'flex' : 'none';
  }

  async function saveEditModal() {
    const origCat = document.getElementById('editMediaOrigCat').value;
    const origTitle = document.getElementById('editMediaOrigTitle').value;
    const title = (document.getElementById('editMediaTitle').value || '').trim();
    if (!title) return;
    const cat = document.getElementById('editMediaCategory').value;
    const status = document.getElementById('editMediaStatus').value;
    let rating = null;
    if (status === 'completed' || status === 'dropped') {
      const ratingCheck = parseRatingInput('editMediaRating');
      if (!ratingCheck.ok) {
        showToast(ratingCheck.error, 'error');
        return;
      }
      rating = ratingCheck.value;
    }
    const note = (document.getElementById('editMediaNote').value || '').trim();

    const res = await pyApi.call('update_media_item', origCat, origTitle, { title, category: cat, status, rating, note });
    if (res && res.status === 'ok') {
      closeModal('editMediaModal');
      showToast(i18n.t('common.updated'), 'success');
      if (window.router.currentPage === 'hub') hubController.load(true);
      await load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_save'), 'error');
    }
  }

  function openRateByIndex(idx) {
    const it = visibleList[idx];
    if (it) openRateModal(it.category, it.title, it.note || '');
  }

  function openRateModal(cat, title, note = '') {
    document.getElementById('rateMediaCat').value = cat;
    document.getElementById('rateMediaTitle').value = title;
    document.getElementById('rateMediaHeaderTitle').textContent = i18n.t('modal.rate.header', { title });
    document.getElementById('rateMediaScore').value = '';
    document.getElementById('rateMediaNote').value = note;
    openModal('rateMediaModal');
  }

  async function confirmCompleteMedia(status) {
    const cat = document.getElementById('rateMediaCat').value;
    const title = document.getElementById('rateMediaTitle').value;
    let rating = null;
    if (status === 'completed') {
      const ratingCheck = parseRatingInput('rateMediaScore');
      if (!ratingCheck.ok) {
        showToast(ratingCheck.error, 'error');
        return;
      }
      rating = ratingCheck.value;
    }
    const note = (document.getElementById('rateMediaNote').value || '').trim();

    const res = await pyApi.call('update_media_item', cat, title, { status, rating, note });
    if (res && res.status === 'ok') {
      closeModal('rateMediaModal');
      showToast(i18n.t(status === 'completed' ? 'media.toast.archived' : 'media.toast.dropped'), 'success');
      if (window.router.currentPage === 'hub') hubController.load(true);
      await load(true);
    }
  }

  // --- Media Roulette (v1 UX) ---
  function openRoulette() {
    clearInterval(rouletteTimer);
    rouletteTimer = null;
    const catEl = document.getElementById('roulettePickCategory');
    if (catEl && window.router.currentPage === 'media') {
      catEl.value = categoryFilter;
    }
    const spinBtn = document.getElementById('rouletteSpinBtn');
    if (spinBtn) spinBtn.disabled = false;
    const box = document.getElementById('rouletteResultBox');
    if (box) {
      delegateActions(box, {
        'roulette-start': () => startRouletteItem(),
        'roulette-spin': () => spinRoulette(),
        'roulette-view': () => viewRouletteItem()
      });
      box.innerHTML = mediaRender.renderRoulettePlaceholderHtml(
        i18n.t('media.roulette.ready_title'),
        i18n.t('media.roulette.ready_sub')
      );
    }
    openModal('rouletteMediaModal');
  }

  function getRoulettePool() {
    const catChoice = document.getElementById('roulettePickCategory')?.value || 'all';
    const statusChoice = document.getElementById('rouletteStatusPool')?.value || 'planned';
    const tierChoice = document.getElementById('rouletteTierPool')?.value || 'all';

    const cats = catChoice === 'all' ? CATEGORIES.map((c) => c.key) : [catChoice];
    let pool = [];
    cats.forEach((cat) => {
      (mediaData[cat] || []).forEach((item) => pool.push({ ...item, category: cat }));
    });

    if (statusChoice === 'planned') {
      pool = pool.filter((m) => m.status === 'planned');
    } else if (statusChoice === 'in_progress') {
      pool = pool.filter((m) => m.status === 'in_progress');
    } else {
      pool = pool.filter((m) => m.status === 'planned' || m.status === 'in_progress');
    }

    if (tierChoice === 'top') {
      pool = pool.filter((m) => Number(m.rating) >= 7.5);
    } else if (tierChoice === 'unrated') {
      pool = pool.filter((m) => !m.rating || Number(m.rating) === 0);
    }
    return pool;
  }

  async function spinRoulette() {
    if (rouletteTimer) return;
    const fresh = await pyApi.call('get_media_items', 'all');
    if (fresh) mediaData = fresh;

    const pool = getRoulettePool();
    const box = document.getElementById('rouletteResultBox');
    if (!box) return;

    if (!pool.length) {
      box.innerHTML = mediaRender.renderRoulettePlaceholderHtml(
        i18n.t('media.roulette.empty_title'),
        i18n.t('media.roulette.empty_sub')
      );
      return;
    }

    const spinBtn = document.getElementById('rouletteSpinBtn');
    if (spinBtn) spinBtn.disabled = true;

    let step = 0;
    const maxSteps = 14;
    rouletteTimer = setInterval(() => {
      step++;
      const preview = pool[Math.floor(Math.random() * pool.length)];
      box.innerHTML = mediaRender.renderRouletteSpinningHtml(preview, CAT_MAP[preview.category] || CATEGORIES[0]);

      if (step >= maxSteps) {
        clearInterval(rouletteTimer);
        rouletteTimer = null;
        if (spinBtn) spinBtn.disabled = false;
        const winner = pool[Math.floor(Math.random() * pool.length)];
        renderRouletteWinner(winner);
      }
    }, 60);
  }

  function renderRouletteWinner(winner) {
    lastRouletteItem = winner;
    const box = document.getElementById('rouletteResultBox');
    if (!box) return;
    delegateActions(box, {
      'roulette-start': () => startRouletteItem(),
      'roulette-spin': () => spinRoulette(),
      'roulette-view': () => viewRouletteItem()
    });
    box.innerHTML = mediaRender.renderRouletteWinnerHtml(winner, CAT_MAP[winner.category] || CATEGORIES[0]);
  }

  async function startRouletteItem() {
    if (!lastRouletteItem) return;
    const res = await pyApi.call('update_media_item', lastRouletteItem.category, lastRouletteItem.title, { status: 'in_progress' });
    if (res && res.status === 'ok') {
      closeModal('rouletteMediaModal');
      showToast(i18n.t('media.toast.roulette_started', { title: lastRouletteItem.title }), 'success');
      if (window.router.currentPage === 'hub') {
        hubController.load(true);
      } else {
        categoryFilter = lastRouletteItem.category;
        mode = 'active';
        clearSearch();
        await load(true);
      }
    }
  }

  function viewRouletteItem() {
    if (!lastRouletteItem) return;
    const target = lastRouletteItem;
    closeModal('rouletteMediaModal');
    const doSwitch = () => {
      categoryFilter = target.category;
      searchQuery = (target.title || '').trim().toLowerCase();
      const input = document.getElementById('mediaSearchInput');
      if (input) input.value = target.title;
      syncToolbarState();
      render();
    };
    if (window.router.currentPage !== 'media') {
      window.router.navigateTo('media', { category: target.category });
      setTimeout(doSwitch, 40);
    } else {
      doSwitch();
    }
  }

  return {
    load,
    setMode,
    setCategory,
    setArchiveSub,
    onSortChange,
    onSearch,
    clearSearch,
    setQuickStatus,
    submitQuickAdd,
    remove,
    openEditByIndex,
    openEditModalWithObj,
    toggleEditRatingField,
    saveEditModal,
    openRateByIndex,
    openRateModal,
    confirmCompleteMedia,
    openRoulette,
    spinRoulette,
    startRouletteItem,
    viewRouletteItem
  };
})();
window.mediaController = mediaController;
