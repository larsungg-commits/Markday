// Pure DOM Renderers for Media Library & Roulette (web/js/media_render.js)

const mediaRender = (() => {
  const STATUS_META = {
    planned: {
      text: 'В планах',
      icon: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>'
    },
    in_progress: {
      text: 'В процессе',
      icon: '<polygon points="5 3 19 12 5 21 5 3"/>'
    },
    completed: {
      text: 'Пройдено',
      icon: '<polyline points="20 6 9 17 4 12"/>'
    },
    dropped: {
      text: 'Дропнуто',
      icon: '<line x1="18" x2="6" y1="6" y2="18"/><line x1="6" x2="18" y1="6" y2="18"/>'
    }
  };

  function catSvg(meta, size = 15) {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:${size}px; height:${size}px; color:${meta.color}; flex-shrink:0;">${meta.svg}</svg>`;
  }

  function renderCategoryTabsHtml(categories, mediaData, categoryFilter) {
    return categories.map((c) => {
      const cnt = (mediaData[c.key] || []).length;
      return `
        <button type="button" class="media-tab toolbar-tab-pill ${categoryFilter === c.key ? 'active' : ''}" data-action="set-category" data-cat="${escapeHtml(c.key)}">
          ${catSvg(c, 15)}
          <span>${escapeHtml(i18n.mediaCatLabel(c.key))}</span>
          <span class="toolbar-tab-count">${cnt}</span>
        </button>`;
    }).join('');
  }

  function renderCardHtml(it, idx, tier, hideStatusPill = false) {
    const stKey = STATUS_META[it.status] ? it.status : 'planned';
    const st = STATUS_META[stKey];
    const stText = i18n.mediaStatusLabel(stKey);
    const isActiveItem = stKey === 'planned' || stKey === 'in_progress';
    const cardClass = stKey === 'in_progress' ? 'tier-in-progress' : tier.cls;

    const r = Number(it.rating);
    const hasRating = it.rating !== null && it.rating !== undefined && it.rating !== '' && Number.isFinite(r) && r > 0;
    const ratingHtml = hasRating
      ? `<span class="media-rating-badge"><svg viewBox="0 0 24 24" fill="currentColor" stroke="none" style="width:12px; height:12px;"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg><span>${r} / 10</span></span>`
      : `<span class="card-meta">${escapeHtml(i18n.t('media.unrated'))}</span>`;

    const noteHtml = it.note
      ? `<div class="media-card-note" title="${escapeHtml(it.note)}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:12px; height:12px; margin-top:2px; flex-shrink:0; color:var(--accent);"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg><span class="media-card-note-text">${escapeHtml(it.note)}</span></div>`
      : '';

    const statusPillHtml = hideStatusPill
      ? ''
      : `<span class="media-status-pill st-${stKey}">
           <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" style="width:11px; height:11px;">${st.icon}</svg>
           <span>${escapeHtml(stText)}</span>
         </span>`;

    const displayDate = it.added_date ? formatShortDateRu(it.added_date) : '';

    const startBtn = stKey === 'planned' ? `
      <button type="button" class="media-action-btn btn-edit" data-action="start-item" data-idx="${idx}" title="${escapeHtml(i18n.t('media.start_tip'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" style="width:13px; height:13px;"><polygon points="5 3 19 12 5 21 5 3"/></svg>
      </button>` : '';

    const completeBtn = isActiveItem ? `
      <button type="button" class="media-action-btn btn-complete" data-action="rate-item" data-idx="${idx}" title="${escapeHtml(i18n.t('media.finish_tip'))}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" style="width:14px; height:14px;"><polyline points="20 6 9 17 4 12"/></svg>
      </button>` : '';

    return `
      <div class="media-item-card ${cardClass}" draggable="true" data-media-cat="${escapeHtml(it.category)}" data-media-title="${escapeHtml(it.title)}">
        <div style="display:flex; flex-direction:column; gap:8px;">
          <div class="media-card-header">
            <div class="media-card-title" title="${escapeHtml(it.title)}">${escapeHtml(it.title)}</div>
            ${statusPillHtml}
          </div>
          ${noteHtml}
        </div>

        <div class="media-card-footer">
          ${ratingHtml}
          <div class="media-card-footer-right">
            ${displayDate ? `<span class="media-card-date" title="${escapeHtml(i18n.t('media.date_tip', { date: displayDate }))}">${escapeHtml(displayDate)}</span>` : ''}
            ${startBtn}
            ${completeBtn}
            <button type="button" class="media-action-btn btn-edit" data-action="edit-item" data-idx="${idx}" title="${escapeHtml(i18n.t('common.edit'))}">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:14px; height:14px;"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>
            </button>
            <button type="button" class="media-action-btn btn-delete" data-action="remove-item" data-idx="${idx}" title="${escapeHtml(i18n.t('common.delete'))}">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:14px; height:14px;"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
            </button>
          </div>
        </div>
      </div>`;
  }

  function renderSearchBannerHtml(catLabel, count) {
    return `
      <div class="media-search-banner">
        <span>${escapeHtml(i18n.t('media.search_banner', { cat: catLabel, count }))}</span>
        <button type="button" class="btn btn-sm" data-action="clear-search">${escapeHtml(i18n.t('media.reset'))}</button>
      </div>`;
  }

  function renderEmptyStateHtml(isSearching, mode, archiveCount, bannerHtml) {
    if (!isSearching && mode === 'active' && archiveCount > 0) {
      return `
        <div class="empty-state">
          <div style="font-size:14.5px; font-weight:700; color:var(--text-main); margin-bottom:4px;">${escapeHtml(i18n.t('media.empty_active_title'))}</div>
          <div style="margin-bottom:14px;">${escapeHtml(i18n.t('media.empty_active_sub', { count: archiveCount }))}</div>
          <button type="button" class="btn btn-primary btn-sm" data-action="open-archive">${escapeHtml(i18n.t('media.open_archive', { count: archiveCount }))}</button>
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
    const hasRating = winner.rating !== null && winner.rating !== undefined && Number(winner.rating) > 0;
    const ratingText = hasRating ? `★ ${winner.rating} / 10` : i18n.t('media.unrated');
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
    renderSearchBannerHtml,
    renderEmptyStateHtml,
    renderRoulettePlaceholderHtml,
    renderRouletteSpinningHtml,
    renderRouletteWinnerHtml
  };
})();
window.mediaRender = mediaRender;
