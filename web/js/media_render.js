// Pure DOM Renderers for Tier Lists, TierMaker Rows & Roulette (web/js/media_render.js)

const mediaRender = (() => {
  const STATUS_META = {
    planned: {
      icon: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>'
    },
    in_progress: {
      icon: '<polygon points="5 3 19 12 5 21 5 3"/>'
    },
    completed: {
      icon: '<polyline points="20 6 9 17 4 12"/>'
    },
    dropped: {
      icon: '<line x1="18" x2="6" y1="6" y2="18"/><line x1="6" x2="18" y1="6" y2="18"/>'
    }
  };

  function hexToRgbStr(hex) {
    const clean = String(hex || '').trim().replace('#', '');
    if (clean.length === 6) {
      const r = parseInt(clean.slice(0, 2), 16);
      const g = parseInt(clean.slice(2, 4), 16);
      const b = parseInt(clean.slice(4, 6), 16);
      if (Number.isFinite(r) && Number.isFinite(g) && Number.isFinite(b)) {
        return `${r}, ${g}, ${b}`;
      }
    }
    return '99, 102, 241';
  }

  function catSvg(meta, size = 15) {
    if (meta && meta.svg) {
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:${size}px; height:${size}px; color:${escapeHtml(meta.color || '#6366F1')}; flex-shrink:0;">${meta.svg}</svg>`;
    }
    if (window.tierlistIcons) {
      return window.tierlistIcons.renderSvg(meta, size, meta?.color || '#6366F1');
    }
    return `<span style="font-size:${size}px; line-height:1; flex-shrink:0;">${escapeHtml(meta?.emoji || '⭐')}</span>`;
  }

  function resolveItemImageUrl(it) {
    const src = String(it?.image_src || '').trim();
    if (src) return src;
    const raw = String(it?.image || '').trim();
    return /^https?:\/\//i.test(raw) ? raw : '';
  }

  const CALENDAR_ICON = '<rect width="18" height="18" x="3" y="4" rx="2"/><line x1="16" x2="16" y1="2" y2="6"/><line x1="8" x2="8" y1="2" y2="6"/><line x1="3" x2="21" y1="10" y2="10"/>';

  function formatViewDate(it, rate) {
    const stKey = STATUS_META[it?.status] ? it.status : 'planned';
    const isDoneOrRated = stKey === 'completed' || Boolean(rate?.hasRating);
    return isDoneOrRated && it?.added_date ? formatShortDateRu(it.added_date) : '';
  }

  function renderDateBadgeHtml(dateText, cls, iconSize = 11) {
    if (!dateText) return '';
    return `<span class="${cls}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:${iconSize}px; height:${iconSize}px; flex-shrink:0; opacity:0.85;">${CALENDAR_ICON}</svg><span>${escapeHtml(dateText)}</span></span>`;
  }

  function formatRatingValue(it) {
    const r = Number(it?.rating);
    const ok = it?.rating !== null && it?.rating !== undefined && it?.rating !== '' && Number.isFinite(r) && r >= 0;
    return ok ? { hasRating: true, text: `${r} / 10`, shortText: `${r}` } : { hasRating: false, text: '', shortText: '' };
  }

  function renderCategoryTabsHtml(categories, mediaData, categoryFilter, activeSharedId = null) {
    const pills = categories.map((c) => {
      const cnt = (mediaData[c.key] || []).length;
      const isAct = categoryFilter === c.key && !activeSharedId;
      const rgb = hexToRgbStr(c.color);
      return `
        <button type="button" class="media-tab toolbar-tab-pill ${isAct ? 'active' : ''}" style="--cat-rgb:${rgb}; --cat-light:${escapeHtml(c.color || '#6366F1')};" data-action="set-category" data-cat="${escapeHtml(c.key)}">
          ${catSvg(c, 15)}
          <span>${escapeHtml(i18n.mediaCatLabel(c.key))}</span>
          <span class="toolbar-tab-count">${cnt}</span>
        </button>`;
    }).join('');
    const addBtn = `<button type="button" class="toolbar-tab-pill tierlist-add-pill" data-action="create-tierlist" title="${escapeHtml(i18n.t('tl.add_pill_title'))}">${escapeHtml(i18n.t('tl.add_pill'))}</button>`;
    return pills + addBtn;
  }

  function renderItemActionsHtml(it, idx, compact = false) {
    const stKey = STATUS_META[it.status] ? it.status : 'planned';
    const isActiveItem = stKey === 'planned' || stKey === 'in_progress';
    const startBtn = (!compact && stKey === 'planned') ? `
      <button type="button" class="media-action-btn btn-edit" data-action="start-item" data-idx="${idx}" title="${escapeHtml(i18n.t('media.start_tip'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" style="width:13px; height:13px;"><polygon points="5 3 19 12 5 21 5 3"/></svg>
      </button>` : '';
    const completeBtn = (!compact && isActiveItem) ? `
      <button type="button" class="media-action-btn btn-complete" data-action="rate-item" data-idx="${idx}" title="${escapeHtml(i18n.t('media.finish_tip'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" style="width:14px; height:14px;"><polyline points="20 6 9 17 4 12"/></svg>
      </button>` : '';
    const photoBtn = `
      <button type="button" class="media-action-btn btn-photo" data-action="find-image" data-idx="${idx}" title="${escapeHtml(i18n.t('media.find_image_tip'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:13px; height:13px;"><rect width="18" height="18" x="3" y="3" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/></svg>
      </button>`;
    return `
      ${startBtn}${completeBtn}${photoBtn}
      <button type="button" class="media-action-btn btn-edit" data-action="edit-item" data-idx="${idx}" title="${escapeHtml(i18n.t('common.edit'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:13px; height:13px;"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>
      </button>
      <button type="button" class="media-action-btn btn-delete" data-action="remove-item" data-idx="${idx}" title="${escapeHtml(i18n.t('common.delete'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:13px; height:13px;"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
      </button>`;
  }

  function renderCardHtml(it, idx, tier) {
    return renderTierTileHtml(it, idx, tier, { showStatus: true, showNote: true });
  }

  function renderTierTileHtml(it, idx, tier, { showStatus = false, showNote = false } = {}) {
    const stKey = STATUS_META[it.status] ? it.status : 'planned';
    const st = STATUS_META[stKey];
    const rate = formatRatingValue(it);
    const imgUrl = resolveItemImageUrl(it);
    const isActiveItem = stKey === 'planned' || stKey === 'in_progress';
    const cardClass = stKey === 'in_progress' ? 'tier-in-progress' : tier.cls;
    const tierRgb = stKey === 'in_progress' ? '245, 158, 11' : (stKey === 'planned' ? '99, 102, 241' : tier.rgb);
    const showPill = !rate.hasRating && (stKey === 'in_progress' || (showStatus && stKey === 'planned'));
    const statusPillHtml = showPill
      ? `<span class="tiermaker-poster-status st-${stKey}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" style="width:10px; height:10px; flex-shrink:0;">${st.icon}</svg><span>${escapeHtml(i18n.mediaStatusLabel(stKey))}</span></span>`
      : '';
    const viewDate = formatViewDate(it, rate);
    const titleTip = [it.title, it.note, viewDate].filter(Boolean).join(' • ');

    if (imgUrl) {
      const posterNoteHtml = (showNote && it.note)
        ? `<span class="tiermaker-poster-note" title="${escapeHtml(it.note)}">${escapeHtml(it.note)}</span>`
        : '';
      const posterDateHtml = renderDateBadgeHtml(viewDate, 'tiermaker-poster-date', 10.5);
      return `
        <div class="tiermaker-tile has-poster media-item-card ${cardClass}" style="--tier-rgb:${tierRgb};" draggable="true" data-media-cat="${escapeHtml(it.category)}" data-media-title="${escapeHtml(it.title)}" data-media-idx="${idx}" data-media-date="${escapeHtml(viewDate)}" data-media-status="${escapeHtml(stKey)}" title="${escapeHtml(titleTip)}">
          <div class="tiermaker-poster-media">
            <img class="tiermaker-poster-img" src="${escapeHtml(imgUrl)}" alt="" width="134" height="172" loading="lazy" decoding="async" referrerpolicy="no-referrer">
            ${rate.hasRating ? `<span class="tiermaker-poster-score">★ ${rate.shortText}</span>` : statusPillHtml}
            <div class="tiermaker-tile-actions tiermaker-poster-actions">
              ${renderItemActionsHtml(it, idx, !isActiveItem)}
            </div>
          </div>
          <div class="tiermaker-poster-caption">
            <span class="media-card-title tiermaker-poster-title">${escapeHtml(it.title)}</span>
            ${posterNoteHtml}
            ${posterDateHtml}
          </div>
        </div>`;
    }

    const noteBadge = it.note
      ? `<span class="tiermaker-tile-note" title="${escapeHtml(it.note)}">${escapeHtml(it.note)}</span>`
      : '';
    const tileDateHtml = renderDateBadgeHtml(viewDate, 'tiermaker-tile-date', 10.5);
    const inlineStatus = showPill
      ? `<span class="media-status-pill st-${stKey}" style="height:20px; padding:0 6px; font-size:10.5px;"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" style="width:10px; height:10px;">${st.icon}</svg><span>${escapeHtml(i18n.mediaStatusLabel(stKey))}</span></span>`
      : '';
    return `
      <div class="tiermaker-tile media-item-card ${cardClass}" style="--tier-rgb:${tierRgb};" draggable="true" data-media-cat="${escapeHtml(it.category)}" data-media-title="${escapeHtml(it.title)}" data-media-idx="${idx}" data-media-date="${escapeHtml(viewDate)}" data-media-status="${escapeHtml(stKey)}" title="${escapeHtml(titleTip)}">
        <div class="tiermaker-tile-body">
          <div class="tiermaker-tile-head">
            <span class="media-card-title tiermaker-tile-title">${escapeHtml(it.title)}</span>
            ${rate.hasRating ? `<span class="tiermaker-tile-score">★ ${rate.shortText}</span>` : inlineStatus}
          </div>
          ${(tileDateHtml || noteBadge) ? `<div class="tiermaker-tile-meta">${tileDateHtml}${noteBadge}</div>` : ''}
        </div>
        <div class="tiermaker-tile-actions">
          ${renderItemActionsHtml(it, idx, !isActiveItem)}
        </div>
      </div>`;
  }

  function fallbackPosterTile(tileEl) {
    if (!tileEl || !tileEl.classList.contains('has-poster')) return;
    const title = tileEl.dataset.mediaTitle || '';
    const idx = Number.parseInt(tileEl.dataset.mediaIdx || '0', 10) || 0;
    const viewDate = tileEl.dataset.mediaDate || '';
    const status = STATUS_META[tileEl.dataset.mediaStatus] ? tileEl.dataset.mediaStatus : 'completed';
    const isActiveItem = status === 'planned' || status === 'in_progress';
    const scoreText = (tileEl.querySelector('.tiermaker-poster-score')?.textContent || '').trim();
    const tileDateHtml = renderDateBadgeHtml(viewDate, 'tiermaker-tile-date', 10.5);
    tileEl.classList.remove('has-poster');
    tileEl.innerHTML = `
      <div class="tiermaker-tile-body">
        <div class="tiermaker-tile-head">
          <span class="media-card-title tiermaker-tile-title">${escapeHtml(title)}</span>
          ${scoreText ? `<span class="tiermaker-tile-score">${escapeHtml(scoreText)}</span>` : ''}
        </div>
        ${tileDateHtml ? `<div class="tiermaker-tile-meta">${tileDateHtml}</div>` : ''}
      </div>
      <div class="tiermaker-tile-actions">
        ${renderItemActionsHtml({ title, category: tileEl.dataset.mediaCat || '', status }, idx, !isActiveItem)}
      </div>`;
  }

  function renderFlatTilesHtml(items, getTierFn, opts = {}) {
    const tilesHtml = items.map((it, idx) => renderTierTileHtml(it, idx, getTierFn(it), opts)).join('');
    return `<div class="tiermaker-lane tiermaker-flat-lane">${tilesHtml}</div>`;
  }

  function renderSortedRowHtml(sortLabel, items, getTierFn, opts = {}) {
    const tilesHtml = items.map((it, idx) => renderTierTileHtml(it, idx, getTierFn(it), opts)).join('');
    return `
      <div class="tiermaker-board">
        <div class="tiermaker-row">
          <div class="tiermaker-label">
            <div class="tiermaker-head-left">
              <span class="tiermaker-range">${escapeHtml(sortLabel)}</span>
            </div>
            <span class="media-tier-count">${escapeHtml(i18n.t('media.tier_count', { count: items.length }))}</span>
          </div>
          <div class="tiermaker-lane">${tilesHtml}</div>
        </div>
      </div>`;
  }

  function renderTierRowsHtml(tierDefs, bucketMap, ordered, sortItemsFn, { showDropped = true, showUnrated = false } = {}) {
    const visibleTiers = tierDefs.filter((t) => {
      if (t.key === 'dropped') return showDropped || (bucketMap.dropped && bucketMap.dropped.length > 0);
      if (t.key === 'unrated') return showUnrated && bucketMap.unrated && bucketMap.unrated.length > 0;
      return true;
    });

    const rowsHtml = visibleTiers.map((tier) => {
      const items = sortItemsFn(bucketMap[tier.key] || []);
      const rangeText = i18n.t(`media.tier_range.${tier.key}`);
      const tilesHtml = items.length
        ? items.map((it) => {
            const idx = ordered.length;
            ordered.push(it);
            return renderTierTileHtml(it, idx, tier);
          }).join('')
        : `<div class="tiermaker-empty-hint">${escapeHtml(i18n.t('media.tier_drop_hint'))}</div>`;

      return `
        <div class="tiermaker-row" data-drop-tier="${escapeHtml(tier.key)}" style="--tier-rgb:${tier.rgb};">
          <div class="tiermaker-label" title="${escapeHtml(i18n.mediaTierTitle(tier.key))}">
            <div class="tiermaker-head-left">
              <span class="tiermaker-rank">${escapeHtml(tier.code)}</span>
              <span class="tiermaker-range">${escapeHtml(rangeText)}</span>
            </div>
            <span class="media-tier-count">${escapeHtml(i18n.t('media.tier_count', { count: items.length }))}</span>
          </div>
          <div class="tiermaker-lane ${items.length ? '' : 'is-empty'}">
            ${tilesHtml}
          </div>
        </div>`;
    }).join('');

    return `<div class="tiermaker-board">${rowsHtml}</div>`;
  }

  function renderSearchBannerHtml(catLabel, count) {
    return `
      <div class="media-search-banner">
        <span>${escapeHtml(i18n.t('media.search_banner', { cat: catLabel, count }))}</span>
        <button type="button" class="btn btn-sm" data-action="clear-search">${escapeHtml(i18n.t('media.reset'))}</button>
      </div>`;
  }

  function renderEmptyStateHtml(isSearching, mode, otherCount, bannerHtml) {
    if (!isSearching && mode === 'active' && otherCount > 0) {
      return `
        <div class="empty-state">
          <div style="font-size:14.5px; font-weight:700; color:var(--text-main); margin-bottom:4px;">${escapeHtml(i18n.t('media.empty_active_title'))}</div>
          <div style="margin-bottom:14px;">${escapeHtml(i18n.t('media.empty_active_sub', { count: otherCount }))}</div>
          <button type="button" class="btn btn-primary btn-sm" data-action="open-archive">${escapeHtml(i18n.t('media.open_archive', { count: otherCount }))}</button>
        </div>`;
    }
    return `${bannerHtml}<div class="empty-state">${escapeHtml(i18n.t(isSearching ? 'media.empty_search' : 'media.empty_list'))}</div>`;
  }

  function renderRoulettePlaceholderHtml(title, subtitle) {
    return `
      <div class="roulette-placeholder">
        <div style="font-size:14px; font-weight:700; color:var(--text-main);">${escapeHtml(title)}</div>
        <div style="font-size:12px; margin-top:4px;">${escapeHtml(subtitle)}</div>
      </div>`;
  }

  function renderRouletteSpinningHtml(preview, meta) {
    return `
      <div class="roulette-spinning">
        <div style="display:flex; justify-content:center; margin-bottom:6px;">${catSvg(meta, 18)}</div>
        <div style="font-size:16px; font-weight:800; color:var(--accent);">${escapeHtml(preview.title)}</div>
        <div style="font-size:11px; margin-top:4px;">${escapeHtml(i18n.t('media.roulette.spinning'))}</div>
      </div>`;
  }

  function renderRouletteWinnerHtml(winner, meta) {
    const rate = formatRatingValue(winner);
    const ratingText = rate.hasRating ? `★ ${rate.text}` : i18n.t('media.unrated');
    const singleLabel = i18n.mediaCatSingle(meta.key || winner.category);
    const verb = i18n.mediaCatVerb(meta.key || winner.category);
    return `
      <div class="roulette-winner-card">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px;">
          <div>
            <span class="tag tag-muted" style="gap:5px;">${catSvg(meta, 13)}<span>${escapeHtml(singleLabel)}</span></span>
            <div style="font-size:17px; font-weight:800; color:var(--text-main); margin-top:6px;">${escapeHtml(winner.title)}</div>
          </div>
          <span class="tag" style="background:rgba(245,158,11,0.14); color:#F59E0B;">${escapeHtml(ratingText)}</span>
        </div>
        ${winner.note ? `<div class="media-card-note"><span class="media-card-note-text">${escapeHtml(winner.note)}</span></div>` : ''}
        <div class="roulette-winner-actions">
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm btn-primary" data-action="roulette-start">${escapeHtml(i18n.t('media.roulette.start_btn', { verb }))}</button>
            <button type="button" class="btn btn-sm" data-action="roulette-spin">${escapeHtml(i18n.t('media.roulette.again'))}</button>
          </div>
          <button type="button" class="btn btn-sm" data-action="roulette-view">${escapeHtml(i18n.t('media.roulette.view'))}</button>
        </div>
      </div>`;
  }

  return {
    renderCategoryTabsHtml,
    renderCardHtml,
    fallbackPosterTile,
    renderTierRowsHtml,
    renderFlatTilesHtml,
    renderSortedRowHtml,
    renderSearchBannerHtml,
    renderEmptyStateHtml,
    renderRoulettePlaceholderHtml,
    renderRouletteSpinningHtml,
    renderRouletteWinnerHtml
  };
})();
window.mediaRender = mediaRender;
