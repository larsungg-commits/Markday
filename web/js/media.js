// Tier Lists Library Controller (web/js/media.js)

const mediaController = (() => {
  const BUILTIN_CATS = [
    { key: 'games', name_ru: 'Игры', name_en: 'Games', single_ru: 'Игра', single_en: 'Game', verb_ru: 'Играю', verb_en: 'Playing', emoji: '🎮', icon: 'gamepad', color: '#6366F1', is_builtin: true },
    { key: 'movies', name_ru: 'Фильмы', name_en: 'Movies', single_ru: 'Фильм', single_en: 'Movie', verb_ru: 'Смотрю', verb_en: 'Watching', emoji: '🎬', icon: 'film', color: '#EC4899', is_builtin: true },
    { key: 'tv_series', name_ru: 'Сериалы', name_en: 'Series', single_ru: 'Сериал', single_en: 'Series', verb_ru: 'Смотрю', verb_en: 'Watching', emoji: '📺', icon: 'tv', color: '#8B5CF6', is_builtin: true },
    { key: 'anime', name_ru: 'Аниме', name_en: 'Anime', single_ru: 'Аниме', single_en: 'Anime', verb_ru: 'Смотрю', verb_en: 'Watching', emoji: '⛩️', icon: 'sparkles', color: '#F43F5E', is_builtin: true },
    { key: 'manga', name_ru: 'Манга', name_en: 'Manga', single_ru: 'Манга', single_en: 'Manga', verb_ru: 'Читаю', verb_en: 'Reading', emoji: '📖', icon: 'book-open', color: '#06B6D4', is_builtin: true },
    { key: 'books', name_ru: 'Книги', name_en: 'Books', single_ru: 'Книга', single_en: 'Book', verb_ru: 'Читаю', verb_en: 'Reading', emoji: '📚', icon: 'book', color: '#10B981', is_builtin: true }
  ];

  let CATEGORIES = BUILTIN_CATS.map((c) => ({ ...c, svg: window.tierlistIcons?.svgPaths(c) || '' }));
  let CAT_MAP = Object.fromEntries(CATEGORIES.map((c) => [c.key, c]));
  window.MEDIA_CATEGORIES = CATEGORIES;

  let mediaData = { games: [], movies: [], tv_series: [], anime: [], manga: [], books: [] };
  let sharedLists = [];
  let activeSharedId = null;
  let mode = 'archive'; // 'archive' (Тир-лист) | 'active' (Актуальное без оценки)
  let viewMode = localStorage.getItem('markday_tl_view') === 'grid' ? 'grid' : 'rows';
  let categoryFilter = 'games';
  let archiveSub = 'all'; // 'all' | 'completed' | 'dropped'
  let sortMode = 'rating';
  let searchQuery = '';
  let visibleList = [];
  let lastRouletteItem = null;
  let rouletteTimer = null;

  const TIER_DEFS = [
    { key: 's', code: 'S', rgb: '245, 158, 11', color: '#F59E0B', cls: 'tier-s', min: 9.0, dropRating: 9.5 },
    { key: 'a', code: 'A', rgb: '16, 185, 129', color: '#10B981', cls: 'tier-a', min: 7.0, dropRating: 8.0 },
    { key: 'b', code: 'B', rgb: '59, 130, 246', color: '#3B82F6', cls: 'tier-b', min: 5.0, dropRating: 6.0 },
    { key: 'c', code: 'C', rgb: '249, 115, 22', color: '#F97316', cls: 'tier-c', min: 3.0, dropRating: 4.0 },
    { key: 'd', code: 'D', rgb: '239, 68, 68', color: '#EF4444', cls: 'tier-d', min: 0.0, dropRating: 1.5 },
    { key: 'dropped', code: '✕', rgb: '244, 63, 94', color: '#F43F5E', cls: 'tier-dropped', min: -2, dropRating: 0 },
    { key: 'unrated', code: '?', rgb: '148, 163, 184', color: '#94A3B8', cls: 'tier-unrated', min: -1, dropRating: null }
  ];
  const TIER_MAP = Object.fromEntries(TIER_DEFS.map((t) => [t.key, t]));

  function getMediaTier(item) {
    if (item?.status === 'dropped') return TIER_MAP.dropped;
    const raw = item?.rating;
    const r = Number(raw);
    if (raw === null || raw === undefined || raw === '' || !Number.isFinite(r) || r < 0) {
      return TIER_MAP.unrated;
    }
    return TIER_DEFS.find((t) => t.min >= 0 && r >= t.min) || TIER_MAP.d;
  }

  function syncTierlists(lists) {
    if (!Array.isArray(lists) || !lists.length) return;
    CATEGORIES = lists.map((tl) => ({
      key: tl.id,
      id: tl.id,
      name_ru: tl.name_ru || tl.id,
      name_en: tl.name_en || tl.name_ru || tl.id,
      single_ru: tl.single_ru || tl.name_ru || tl.id,
      single_en: tl.single_en || tl.name_en || tl.id,
      verb_ru: tl.verb_ru || 'В процессе',
      verb_en: tl.verb_en || 'In Progress',
      label: tl.name_ru || tl.id,
      single: tl.single_ru || tl.name_ru || tl.id,
      color: tl.color || '#6366F1',
      emoji: tl.emoji || '⭐',
      icon: window.tierlistIcons ? window.tierlistIcons.resolveIconId(tl) : (tl.icon || 'star'),
      is_builtin: Boolean(tl.is_builtin),
      svg: window.tierlistIcons ? window.tierlistIcons.svgPaths(tl) : ''
    }));
    CAT_MAP = Object.fromEntries(CATEGORIES.map((c) => [c.key, c]));
    window.MEDIA_CATEGORIES = CATEGORIES;
    if (typeof i18n.registerTierlists === 'function') {
      i18n.registerTierlists(lists);
    }
    syncModalCategorySelects();
  }

  function syncModalCategorySelects() {
    const editSel = document.getElementById('editMediaCategory');
    if (editSel) {
      const prev = editSel.value;
      editSel.innerHTML = CATEGORIES.map((c) => `<option value="${escapeHtml(c.key)}">${escapeHtml(i18n.mediaCatLabel(c.key))}</option>`).join('');
      if (prev && CAT_MAP[prev]) editSel.value = prev;
    }
    const rouletteSel = document.getElementById('roulettePickCategory');
    if (rouletteSel) {
      const prevR = rouletteSel.value || 'all';
      const allOpt = `<option value="all">${escapeHtml(i18n.t('modal.roulette.all_cats'))}</option>`;
      rouletteSel.innerHTML = allOpt + CATEGORIES.map((c) => `<option value="${escapeHtml(c.key)}">${escapeHtml(i18n.mediaCatLabel(c.key))}</option>`).join('');
      rouletteSel.value = (prevR === 'all' || CAT_MAP[prevR]) ? prevR : 'all';
    }
  }

  function autoSelectModeForCategory(cat) {
    const catList = mediaData[cat] || [];
    const activeCnt = catList.filter((m) => m.status === 'planned' || m.status === 'in_progress').length;
    const archCnt = catList.length - activeCnt;
    if (mode === 'active' && activeCnt === 0 && archCnt > 0) mode = 'archive';
    else if (mode === 'archive' && archCnt === 0 && activeCnt > 0) mode = 'active';
  }

  async function load(force = false, extra = null) {
    const [itemsRes, listsRes, sharedRes] = await Promise.all([
      force ? pyApi.callFresh('get_media_items', 'all') : pyApi.call('get_media_items', 'all'),
      force ? pyApi.callFresh('get_tierlists') : pyApi.call('get_tierlists'),
      force ? pyApi.callFresh('get_shared_tierlists') : pyApi.call('get_shared_tierlists')
    ]);
    if (itemsRes) mediaData = itemsRes;
    if (Array.isArray(listsRes)) syncTierlists(listsRes);
    sharedLists = Array.isArray(sharedRes) ? sharedRes : [];

    if (!CAT_MAP[categoryFilter]) {
      categoryFilter = CATEGORIES[0]?.key || 'games';
    }
    if (extra && extra.sharedId) {
      activeSharedId = sharedLists.some((s) => s.id === extra.sharedId) ? extra.sharedId : null;
      const sh = sharedLists.find((s) => s.id === activeSharedId);
      if (sh && sh.shared_target && CAT_MAP[sh.shared_target]) categoryFilter = sh.shared_target;
    } else if (extra && extra.category && CAT_MAP[extra.category]) {
      activeSharedId = null;
      categoryFilter = extra.category;
    }
    if (activeSharedId && !sharedLists.some((s) => s.id === activeSharedId)) {
      activeSharedId = null;
    }

    if (extra && typeof extra.search === 'string') {
      activeSharedId = null;
      searchQuery = extra.search.trim().toLowerCase();
      const searchEl = document.getElementById('mediaSearchInput');
      if (searchEl) searchEl.value = extra.search;
    } else if (extra && extra.status) {
      activeSharedId = null;
      mode = (extra.status === 'completed' || extra.status === 'dropped') ? 'archive' : 'active';
      searchQuery = '';
      const searchEl = document.getElementById('mediaSearchInput');
      if (searchEl) searchEl.value = '';
    } else if (!extra?.keepMode) {
      autoSelectModeForCategory(categoryFilter);
    }

    syncToolbarState();
    await render();
    if (!activeSharedId && extra && extra.highlightTitle) {
      highlightMatchedItem('mediaContentArea', '.media-item-card', '.media-card-title', extra.highlightTitle);
    }
    if (force) appController.refreshSidebarStats();
  }

  function syncToolbarState() {
    const isComparing = Boolean(activeSharedId);
    const quickCard = document.getElementById('mediaQuickAddCard');
    const subBar = document.getElementById('mediaToolbarSubBar');
    if (quickCard) quickCard.style.display = isComparing ? 'none' : '';
    if (subBar) subBar.style.display = isComparing ? 'none' : '';

    const exitBtn = document.getElementById('mediaCompareExitBtn');
    if (exitBtn) exitBtn.style.display = isComparing ? 'inline-flex' : 'none';

    const catList = mediaData[categoryFilter] || [];
    const activeCnt = catList.filter((m) => m.status === 'planned' || m.status === 'in_progress').length;
    const droppedCnt = catList.filter((m) => m.status === 'dropped').length;
    const actualLbl = document.getElementById('mediaModeActualLabel');
    if (actualLbl) {
      actualLbl.textContent = `${i18n.t('media.mode.active')} (${activeCnt})`;
    }

    const isSearching = Boolean(searchQuery);
    document.getElementById('mediaModeActualBtn')?.classList.toggle('active', mode === 'active' && !isSearching);
    document.getElementById('mediaModeArchiveBtn')?.classList.toggle('active', mode === 'archive' && !isSearching);

    const subEl = document.getElementById('mediaArchiveSubFilters');
    if (subEl) subEl.style.display = (mode === 'archive' && !isSearching && !isComparing && droppedCnt > 0) ? 'inline-flex' : 'none';

    document.getElementById('mediaSubAllBtn')?.classList.toggle('active', archiveSub === 'all');
    document.getElementById('mediaSubCompletedBtn')?.classList.toggle('active', archiveSub === 'completed');
    document.getElementById('mediaSubDroppedBtn')?.classList.toggle('active', archiveSub === 'dropped');

    const viewSwitch = document.getElementById('mediaViewSwitch');
    if (viewSwitch) {
      viewSwitch.style.display = ((mode === 'archive' || isSearching) && !isComparing) ? 'inline-flex' : 'none';
    }
    document.getElementById('mediaViewRowsBtn')?.classList.toggle('active', viewMode === 'rows');
    document.getElementById('mediaViewGridBtn')?.classList.toggle('active', viewMode === 'grid');

    const quickEl = document.getElementById('mediaQuickTitle');
    if (quickEl && CAT_MAP[categoryFilter]) {
      quickEl.placeholder = i18n.t('media.quick_placeholder', { cat: i18n.mediaCatLabel(categoryFilter) });
    }
  }

  function renderCompareDropdown() {
    const sel = document.getElementById('mediaCompareSelect');
    const impBtn = document.getElementById('mediaCompareImportBtn');
    const impLbl = document.getElementById('mediaCompareImportLabel');
    if (!sel) return;

    if (!sharedLists.length) {
      sel.style.display = 'none';
      if (impBtn) impBtn.title = i18n.t('tl.compare.btn_title');
      if (impLbl) {
        impLbl.textContent = i18n.t('tl.compare.btn_short');
        impLbl.style.display = '';
      }
      return;
    }

    sel.style.display = '';
    if (impBtn) impBtn.title = i18n.t('tl.compare.add_title');
    if (impLbl) impLbl.style.display = 'none';

    const header = `<option value="">${escapeHtml(i18n.t('tl.compare.select_default', { count: sharedLists.length }))}</option>`;
    const opts = sharedLists.map((sh) => {
      const targetName = i18n.mediaCatLabel(sh.shared_target || 'movies');
      const label = `${sh.author || 'Friend'} • ${targetName} (${sh.count ?? 0})`;
      return `<option value="${escapeHtml(sh.id)}">${escapeHtml(label)}</option>`;
    }).join('');
    sel.innerHTML = header + opts;
    sel.value = activeSharedId || '';
  }

  async function onCompareSelect(val) {
    activeSharedId = val || null;
    if (activeSharedId) {
      const sh = sharedLists.find((s) => s.id === activeSharedId);
      if (sh && sh.shared_target && CAT_MAP[sh.shared_target]) {
        categoryFilter = sh.shared_target;
      }
    }
    syncToolbarState();
    await render();
  }

  async function exitComparison() {
    activeSharedId = null;
    syncToolbarState();
    await render(true);
  }

  function setMode(m) {
    const modeChanged = mode !== m;
    activeSharedId = null;
    mode = m;
    if (searchQuery) {
      searchQuery = '';
      const searchEl = document.getElementById('mediaSearchInput');
      if (searchEl) searchEl.value = '';
    }
    syncToolbarState();
    render(true);
    if (modeChanged) {
      const area = document.getElementById('mediaContentArea');
      if (area) area.scrollTop = 0;
    }
  }

  function setViewMode(vm) {
    const next = vm === 'grid' ? 'grid' : 'rows';
    if (viewMode === next) return;
    viewMode = next;
    localStorage.setItem('markday_tl_view', next);
    syncToolbarState();
    render(true);
  }

  function setCategory(cat) {
    if (!CAT_MAP[cat]) return;
    activeSharedId = null;
    categoryFilter = cat;
    archiveSub = 'all';
    autoSelectModeForCategory(cat);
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

  function renderCategoryTabs() {
    const bar = document.getElementById('mediaCategoryTabsBar');
    if (!bar) return;
    delegateActions(bar, {
      'set-category': (el) => setCategory(el.dataset.cat),
      'create-tierlist': () => {
        if (window.settingsTierlistController?.openCreateModal) {
          window.settingsTierlistController.openCreateModal();
        }
      }
    });
    bar.innerHTML = mediaRender.renderCategoryTabsHtml(CATEGORIES, mediaData, categoryFilter, activeSharedId);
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

  async function handleTierRowDrop(tierKey, rawPayload) {
    const tier = TIER_DEFS.find((t) => t.key === tierKey);
    if (!tier || !rawPayload?.title || !rawPayload?.category) return;
    const list = mediaData[rawPayload.category] || [];
    const curItem = list.find((m) => m.title === rawPayload.title);
    if (curItem && getMediaTier(curItem).key === tierKey) return;

    const patch = tierKey === 'dropped'
      ? { status: 'dropped', rating: 0 }
      : { status: 'completed', rating: tier.dropRating };
    const res = await pyApi.call('update_media_item', rawPayload.category, rawPayload.title, patch);
    if (res && res.status === 'ok') {
      showToast(i18n.t('media.toast.moved_tier', { title: rawPayload.title, tier: tier.code }), 'success');
      await load(true, { keepMode: true });
    }
  }

  function bindAreaActions(area) {
    delegateActions(area, {
      'clear-search': () => clearSearch(),
      'open-archive': () => setMode('archive'),
      'start-item': (el) => startItem(parseInt(el.dataset.idx, 10), el),
      'rate-item': (el) => openRateByIndex(parseInt(el.dataset.idx, 10)),
      'find-image': (el) => openImagePickerByIndex(parseInt(el.dataset.idx, 10)),
      'edit-item': (el) => openEditByIndex(parseInt(el.dataset.idx, 10)),
      'remove-item': (el) => remove(parseInt(el.dataset.idx, 10), el)
    });
    if (area.dataset.mediaDndBound === '1') return;
    area.dataset.mediaDndBound = '1';

    area.addEventListener('error', (ev) => {
      const img = ev.target;
      if (!img || img.tagName !== 'IMG') return;
      const tile = img.closest('.tiermaker-tile.has-poster');
      if (tile && window.mediaRender?.fallbackPosterTile) {
        window.mediaRender.fallbackPosterTile(tile);
        return;
      }
      img.hidden = true;
    }, true);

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
      area.querySelectorAll('.tiermaker-row.is-drag-over').forEach((r) => r.classList.remove('is-drag-over'));
      area.querySelectorAll('.media-item-card.is-image-drop-target').forEach((c) => c.classList.remove('is-image-drop-target'));
      window.__draggedMedia = null;
      document.getElementById('sidebarNowMediaCard')?.classList.remove('drag-hint-ready', 'drag-over');
    });

    area.addEventListener('dragover', (ev) => {
      if (!window.__draggedMedia && window.mediaImages?.hasImageTransfer(ev.dataTransfer)) {
        const card = ev.target.closest('.media-item-card[data-media-title]');
        if (card && area.contains(card)) {
          ev.preventDefault();
          area.querySelectorAll('.media-item-card.is-image-drop-target').forEach((c) => {
            if (c !== card) c.classList.remove('is-image-drop-target');
          });
          card.classList.add('is-image-drop-target');
          return;
        }
      }
      const row = ev.target.closest('.tiermaker-row[data-drop-tier]');
      if (!row || !area.contains(row)) return;
      ev.preventDefault();
      area.querySelectorAll('.tiermaker-row.is-drag-over').forEach((r) => {
        if (r !== row) r.classList.remove('is-drag-over');
      });
      row.classList.add('is-drag-over');
    });

    area.addEventListener('dragleave', (ev) => {
      const card = ev.target.closest('.media-item-card.is-image-drop-target');
      if (card && !card.contains(ev.relatedTarget)) {
        card.classList.remove('is-image-drop-target');
      }
      const row = ev.target.closest('.tiermaker-row[data-drop-tier]');
      if (row && !row.contains(ev.relatedTarget)) {
        row.classList.remove('is-drag-over');
      }
    });

    area.addEventListener('drop', (ev) => {
      if (!window.__draggedMedia && window.mediaImages?.hasImageTransfer(ev.dataTransfer)) {
        const card = ev.target.closest('.media-item-card[data-media-title]');
        if (card && area.contains(card)) {
          ev.preventDefault();
          ev.stopPropagation();
          card.classList.remove('is-image-drop-target');
          window.mediaImages.handleCardImageDrop(card, ev.dataTransfer, () => load(true, { keepMode: true }));
          return;
        }
      }
      const row = ev.target.closest('.tiermaker-row[data-drop-tier]');
      if (!row || !area.contains(row)) return;
      ev.preventDefault();
      const tierKey = row.dataset.dropTier;
      row.classList.remove('is-drag-over');
      let payload = window.__draggedMedia;
      if (!payload && ev.dataTransfer) {
        try {
          const raw = ev.dataTransfer.getData('application/x-lifeos-media');
          if (raw) payload = JSON.parse(raw);
        } catch {}
      }
      if (payload) handleTierRowDrop(tierKey, payload);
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
      await load(true, { keepMode: true });
    }
  }

  async function render(animate = false) {
    const area = document.getElementById('mediaContentArea');
    if (!area) return;

    renderCategoryTabs();
    renderCompareDropdown();

    if (activeSharedId && window.tierlistCompareController) {
      await window.tierlistCompareController.loadAndRender(activeSharedId, area);
      return;
    }

    bindAreaActions(area);
    const meta = CAT_MAP[categoryFilter] || CATEGORIES[0] || { key: categoryFilter, single: categoryFilter };
    const catList = (mediaData[categoryFilter] || []).map((it) => ({
      ...it,
      category: categoryFilter,
      category_label: i18n.mediaCatSingle(categoryFilter) || meta.single
    }));
    updateArchiveSubCounts(catList);

    const isSearching = Boolean(searchQuery);
    let filtered = [];
    if (isSearching) {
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

      if (sortMode === 'rating' && (isSearching || mode === 'archive')) {
        const ordered = [];
        const bucketMap = Object.fromEntries(TIER_DEFS.map((t) => [t.key, []]));
        filtered.forEach((it) => bucketMap[getMediaTier(it).key].push(it));

        if (viewMode === 'rows') {
          const droppedCount = catList.filter((m) => m.status === 'dropped').length;
          const html = mediaRender.renderTierRowsHtml(TIER_DEFS, bucketMap, ordered, sortItems, {
            showDropped: archiveSub === 'dropped' || droppedCount > 0,
            showUnrated: isSearching
          });
          visibleList = ordered;
          area.innerHTML = `${bannerHtml}${html}`;
          if (animate && window.fx && ordered.length <= 36) fx.staggerList(area, '.tiermaker-tile', 10);
          return;
        }

        const chunks = [];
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
          const tilesHtml = items.map((it) => {
            const idx = ordered.length;
            ordered.push(it);
            return mediaRender.renderCardHtml(it, idx, getMediaTier(it));
          }).join('');
          chunks.push(`<div class="tiermaker-lane tiermaker-flat-lane">${tilesHtml}</div>`);
        });

        visibleList = ordered;
        area.innerHTML = `${bannerHtml}<div class="tiermaker-flat-board">${chunks.join('')}</div>`;
        if (animate && window.fx && ordered.length <= 36) fx.staggerList(area, '.tiermaker-tile', 10);
        return;
      }

      visibleList = sortItems(filtered);
      const isFlatRows = (isSearching || mode === 'archive') && viewMode === 'rows';
      const sortedLabel = i18n.t(`media.sort.${sortMode}`);
      const listHtml = isFlatRows
        ? mediaRender.renderSortedRowHtml(sortedLabel, visibleList, getMediaTier)
        : mediaRender.renderFlatTilesHtml(visibleList, getMediaTier, { showStatus: mode === 'active' || isSearching, showNote: true });
      area.innerHTML = `${bannerHtml}${listHtml}`;
      if (animate && window.fx && visibleList.length <= 36) fx.staggerList(area, '.tiermaker-tile', 10);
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

    const rating = ratingCheck.value;
    const status = rating !== null ? 'completed' : 'planned';
    const note = (document.getElementById('mediaQuickNote')?.value || '').trim();

    const res = await pyApi.call('add_media_item', categoryFilter, { title, status, rating, note });
    if (res && res.status === 'ok') {
      titleEl.value = '';
      const ratingEl = document.getElementById('mediaQuickRating');
      if (ratingEl) ratingEl.value = '';
      const noteEl = document.getElementById('mediaQuickNote');
      if (noteEl) noteEl.value = '';
      mode = rating !== null ? 'archive' : 'active';
      const catLbl = i18n.mediaCatLabel(categoryFilter);
      showToast(i18n.t(rating !== null ? 'media.toast.added_archive' : 'media.toast.added', { title, cat: catLbl }), 'success');
      await load(true, { keepMode: true });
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
      await load(true, { keepMode: true });
    }
  }

  function openImagePickerByIndex(idx) {
    const it = visibleList[idx];
    if (!it || !window.mediaImages) return;
    window.mediaImages.openSearch(it, { reloadFn: () => load(true, { keepMode: true }) });
  }

  function openEditPosterSearch() {
    if (!window.mediaImages) return;
    const cat = document.getElementById('editMediaCategory')?.value || document.getElementById('editMediaOrigCat')?.value || categoryFilter;
    const title = (document.getElementById('editMediaTitle')?.value || document.getElementById('editMediaOrigTitle')?.value || '').trim();
    if (!title) return;
    window.mediaImages.openSearch({ category: cat, title }, {
      onPicked: (saved) => {
        const imgInp = document.getElementById('editMediaImage');
        if (imgInp) imgInp.value = saved.image || '';
        window.mediaImages.updateEditPreview(saved.image || '', saved.image_src || '');
      }
    });
  }

  function pickEditImage() {
    return window.mediaImages?.pickEditImage(() => categoryFilter);
  }

  function clearEditImage() {
    window.mediaImages?.clearEditImage();
  }

  function openEditByIndex(idx) {
    const it = visibleList[idx];
    if (it) openEditModalWithObj(it);
  }

  function openEditModalWithObj(it) {
    window.mediaImages?.bindEditModal(() => categoryFilter);
    syncModalCategorySelects();
    document.getElementById('editMediaOrigCat').value = it.category;
    document.getElementById('editMediaOrigTitle').value = it.title;
    document.getElementById('editMediaTitle').value = it.title;
    document.getElementById('editMediaCategory').value = it.category;
    document.getElementById('editMediaStatus').value = it.status || 'planned';
    document.getElementById('editMediaRating').value = it.rating ?? '';
    document.getElementById('editMediaNote').value = it.note || '';
    const imgInp = document.getElementById('editMediaImage');
    if (imgInp) imgInp.value = it.image || '';
    window.mediaImages?.updateEditPreview(it.image || '', it.image_src || '');
    toggleEditRatingField();
    openModal('editMediaModal');
  }

  function toggleEditRatingField() {
    const field = document.getElementById('editMediaRatingField');
    if (field) field.style.display = 'flex';
  }

  async function saveEditModal() {
    const origCat = document.getElementById('editMediaOrigCat').value;
    const origTitle = document.getElementById('editMediaOrigTitle').value;
    const title = (document.getElementById('editMediaTitle').value || '').trim();
    if (!title) return;
    const cat = document.getElementById('editMediaCategory').value;
    let status = document.getElementById('editMediaStatus').value;
    const ratingCheck = parseRatingInput('editMediaRating');
    if (!ratingCheck.ok) {
      showToast(ratingCheck.error, 'error');
      return;
    }
    let rating = ratingCheck.value;
    if (rating !== null && (status === 'planned' || status === 'in_progress')) {
      status = 'completed';
    } else if (status === 'planned' || status === 'in_progress') {
      rating = null;
    }
    const note = (document.getElementById('editMediaNote').value || '').trim();
    const image = (document.getElementById('editMediaImage')?.value || '').trim();

    const res = await pyApi.call('update_media_item', origCat, origTitle, { title, category: cat, status, rating, note, image });
    if (res && res.status === 'ok') {
      closeModal('editMediaModal');
      showToast(i18n.t('common.updated'), 'success');
      if (window.router.currentPage === 'hub') hubController.load(true);
      await load(true, { keepMode: true });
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
    } else {
      rating = 0;
    }
    const note = (document.getElementById('rateMediaNote').value || '').trim();

    const res = await pyApi.call('update_media_item', cat, title, { status, rating, note });
    if (res && res.status === 'ok') {
      closeModal('rateMediaModal');
      showToast(i18n.t(status === 'completed' ? 'media.toast.archived' : 'media.toast.dropped'), 'success');
      if (window.router.currentPage === 'hub') hubController.load(true);
      await load(true, { keepMode: true });
    }
  }

  // --- Tier List Roulette ---
  async function openRoulette() {
    clearInterval(rouletteTimer);
    rouletteTimer = null;
    const lists = await pyApi.call('get_tierlists');
    if (Array.isArray(lists)) syncTierlists(lists);
    const catEl = document.getElementById('roulettePickCategory');
    if (catEl && window.router.currentPage === 'media' && CAT_MAP[categoryFilter]) {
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
      pool = pool.filter((m) => m.rating === null || m.rating === undefined || m.rating === '');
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
        activeSharedId = null;
        categoryFilter = lastRouletteItem.category;
        mode = 'active';
        clearSearch();
        await load(true, { keepMode: true });
      }
    }
  }

  function viewRouletteItem() {
    if (!lastRouletteItem) return;
    const target = lastRouletteItem;
    closeModal('rouletteMediaModal');
    const doSwitch = () => {
      activeSharedId = null;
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

  function getCategories() {
    return CATEGORIES;
  }

  function getCategoryMeta(key) {
    return CAT_MAP[key] || null;
  }

  function getCategoryItems(key) {
    return mediaData[key] || [];
  }

  return {
    load,
    syncTierlists,
    getCategories,
    getCategoryMeta,
    getCategoryItems,
    setMode,
    setViewMode,
    setCategory,
    setArchiveSub,
    onCompareSelect,
    exitComparison,
    onSortChange,
    onSearch,
    clearSearch,
    submitQuickAdd,
    remove,
    openEditByIndex,
    openEditModalWithObj,
    toggleEditRatingField,
    saveEditModal,
    openEditPosterSearch,
    pickEditImage,
    clearEditImage,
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
