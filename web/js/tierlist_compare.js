// Friend Tier List Comparison & Alias Linker (web/js/tierlist_compare.js)

const tierlistCompareController = (() => {
  let activeComp = null;
  let filterMode = 'all'; // 'all' | 'matched' | 'divergent' | 'missing'
  let visibleCompItems = [];
  let aliasPoolTitles = [];

  function formatRatingVal(itemRating, status) {
    const r = Number(itemRating);
    if (itemRating !== null && itemRating !== undefined && itemRating !== '' && Number.isFinite(r) && r >= 0) {
      return `★ ${r} / 10`;
    }
    return i18n.mediaStatusLabel(status || 'planned');
  }

  function formatMatchBadge(kind) {
    if (!kind) return '';
    const map = {
      exact: 'tl.compare.match_exact',
      normalized: 'tl.compare.match_normalized',
      translit: 'tl.compare.match_translit',
      fuzzy: 'tl.compare.match_fuzzy',
      alias: 'tl.compare.match_alias'
    };
    return `<span class="compare-match-tag">${escapeHtml(i18n.t(map[kind] || 'tl.compare.match_fuzzy'))}</span>`;
  }

  function bindArea(area) {
    delegateActions(area, {
      'cmp-filter': (btn) => {
        filterMode = btn.dataset.filter || 'all';
        renderInto(area);
      },
      'cmp-settings': () => window.router.navigateTo('settings'),
      'cmp-exit': () => window.mediaController?.exitComparison(),
      'cmp-copy': (btn) => copyItem(parseInt(btn.dataset.idx, 10)),
      'cmp-link': (btn) => openAliasModal(parseInt(btn.dataset.idx, 10))
    });
  }

  async function loadAndRender(sharedId, area) {
    const res = await pyApi.call('get_shared_tierlist_comparison', sharedId);
    if (!res || res.status !== 'ok') {
      showToast(res?.message || i18n.t('common.load_fail'), 'error');
      return false;
    }
    activeComp = res;
    filterMode = 'all';
    renderInto(area);
    return true;
  }

  function renderInto(area) {
    if (!area || !activeComp) return;
    bindArea(area);

    const meta = activeComp.meta || {};
    const stats = activeComp.stats || {};
    const allItems = activeComp.items || [];
    const author = meta.author || 'Friend';
    const targetLbl = i18n.mediaCatLabel(meta.shared_target || 'movies');

    const filtered = allItems.filter((it) => {
      if (filterMode === 'matched') return Boolean(it.match);
      if (filterMode === 'divergent') return Boolean(it.match && it.match.delta !== null && Math.abs(it.match.delta) >= 2.0);
      if (filterMode === 'missing') return !it.match;
      return true;
    });
    visibleCompItems = filtered;

    const sim = stats.similarity_pct;
    const simClass = sim === null || sim === undefined ? '' : (sim >= 80 ? 'sim-high' : (sim >= 60 ? 'sim-mid' : 'sim-low'));
    const simStr = sim === null || sim === undefined ? '—' : `${sim}%`;

    const summaryHtml = `
      <div class="tierlist-compare-summary">
        <div class="tierlist-compare-head">
          <div class="tierlist-compare-title">
            <span>🤝 ${escapeHtml(i18n.t('tl.compare.heading', { author }))}</span>
            <span class="tag tag-muted">${escapeHtml(targetLbl)}</span>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" data-action="cmp-settings">${escapeHtml(i18n.t('tl.compare.settings_btn'))}</button>
            <button type="button" class="btn btn-sm btn-danger" data-action="cmp-exit">${escapeHtml(i18n.t('tl.compare.exit'))}</button>
          </div>
        </div>

        <div class="compare-metrics-row">
          <div class="compare-metric-chip ${simClass}">
            <span>${escapeHtml(i18n.t('tl.compare.sim_label'))}</span>
            <strong>${escapeHtml(simStr)}</strong>
          </div>
          <div class="compare-metric-chip">
            <span>${escapeHtml(i18n.t('tl.compare.matched_label'))}</span>
            <strong>${stats.matched ?? 0} / ${stats.total ?? 0}</strong>
          </div>
          <div class="compare-metric-chip">
            <span>${escapeHtml(i18n.t('tl.compare.divergent_label'))}</span>
            <strong>${stats.divergent ?? 0}</strong>
          </div>
          <div class="compare-metric-chip">
            <span>${escapeHtml(i18n.t('tl.compare.missing_label'))}</span>
            <strong>${stats.missing_for_me ?? 0}</strong>
          </div>
        </div>

        <div class="sub-filters-row">
          <button type="button" class="sub-filter-btn filter-all ${filterMode === 'all' ? 'active' : ''}" data-action="cmp-filter" data-filter="all">${escapeHtml(i18n.t('tl.compare.filter_all', { count: stats.total ?? 0 }))}</button>
          <button type="button" class="sub-filter-btn filter-success ${filterMode === 'matched' ? 'active' : ''}" data-action="cmp-filter" data-filter="matched">${escapeHtml(i18n.t('tl.compare.filter_matched', { count: stats.matched ?? 0 }))}</button>
          <button type="button" class="sub-filter-btn filter-danger ${filterMode === 'divergent' ? 'active' : ''}" data-action="cmp-filter" data-filter="divergent">${escapeHtml(i18n.t('tl.compare.filter_divergent', { count: stats.divergent ?? 0 }))}</button>
          <button type="button" class="sub-filter-btn ${filterMode === 'missing' ? 'active' : ''}" data-action="cmp-filter" data-filter="missing">${escapeHtml(i18n.t('tl.compare.filter_missing', { count: stats.missing_for_me ?? 0 }))}</button>
        </div>
      </div>`;

    if (!filtered.length) {
      area.innerHTML = `${summaryHtml}<div class="empty-state">${escapeHtml(i18n.t('tl.compare.empty'))}</div>`;
      return;
    }

    const cardsHtml = filtered.map((it, idx) => {
      const m = it.match;
      const tierCls = m && m.delta !== null && Math.abs(m.delta) >= 2.0 ? 'tier-mediocre' : (m ? (m.delta !== null && Math.abs(m.delta) > 1.0 ? 'tier-good' : 'tier-great') : 'tier-unrated');
      const friendScore = formatRatingVal(it.rating, it.status);
      const myScore = m ? formatRatingVal(m.personal_rating, m.personal_status) : i18n.t('tl.compare.no_yours');
      let deltaHtml = '';
      if (m && m.delta !== null && m.delta !== undefined) {
        const absD = Math.abs(m.delta);
        const cls = absD <= 1.0 ? 'close' : (absD >= 2.0 ? 'far' : 'mid');
        const txt = absD === 0 ? 'Δ 0' : (m.delta > 0 ? `+${m.delta}` : `${m.delta}`);
        deltaHtml = `<span class="compare-delta-badge ${cls}">${escapeHtml(txt)}</span>`;
      }

      const footerActions = m
        ? `<span class="card-meta" title="${escapeHtml(m.personal_title)}">${escapeHtml(m.personal_title)}</span>`
        : `<div style="display:flex; gap:6px; flex-wrap:wrap; margin-left:auto;">
             <button type="button" class="btn btn-sm btn-primary" data-action="cmp-copy" data-idx="${idx}">${escapeHtml(i18n.t('tl.compare.copy_btn'))}</button>
             <button type="button" class="btn btn-sm" data-action="cmp-link" data-idx="${idx}">${escapeHtml(i18n.t('tl.compare.link_btn'))}</button>
           </div>`;

      return `
        <div class="media-item-card ${tierCls}">
          <div style="display:flex; flex-direction:column; gap:7px;">
            <div class="media-card-header">
              <div class="media-card-title" title="${escapeHtml(it.title)}">${escapeHtml(it.title)}</div>
              ${m ? formatMatchBadge(m.kind) : `<span class="media-status-pill st-${escapeHtml(it.status || 'planned')}">${escapeHtml(i18n.mediaStatusLabel(it.status || 'planned'))}</span>`}
            </div>
            ${it.note ? `<div class="media-card-note" title="${escapeHtml(it.note)}"><span class="media-card-note-text">${escapeHtml(it.note)}</span></div>` : ''}
          </div>

          <div class="compare-duel-row">
            <div class="compare-score-box">
              <span class="compare-score-lbl">${escapeHtml(i18n.t('tl.compare.friend_col', { author }))}</span>
              <span class="compare-score-val">${escapeHtml(friendScore)}</span>
            </div>
            <div class="compare-score-box">
              <span class="compare-score-lbl">${escapeHtml(i18n.t('tl.compare.you_col'))}</span>
              <span class="compare-score-val ${m ? '' : 'missing'}">${escapeHtml(myScore)}</span>
            </div>
            ${deltaHtml}
          </div>

          <div class="media-card-footer">
            ${footerActions}
          </div>
        </div>`;
    }).join('');

    area.innerHTML = `${summaryHtml}<div class="media-grid">${cardsHtml}</div>`;
  }

  async function copyItem(idx) {
    const it = visibleCompItems[idx];
    const sharedId = activeComp?.meta?.id;
    if (!it || !sharedId) return;
    const res = await pyApi.call('copy_shared_item_to_personal', sharedId, it.title, 'planned');
    if (res && res.status === 'ok') {
      showToast(i18n.t('tl.compare.copied_toast', { title: it.title }), 'success');
      if (window.mediaController) await window.mediaController.load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_generic'), 'error');
    }
  }

  function openAliasModal(idx) {
    const it = visibleCompItems[idx];
    const meta = activeComp?.meta;
    if (!it || !meta) return;

    const targetId = meta.shared_target || 'movies';
    const personal = window.mediaController?.getCategoryItems(targetId) || [];
    aliasPoolTitles = [...personal].map((p) => p.title).sort((a, b) => a.localeCompare(b, i18n.getLang()));

    document.getElementById('aliasSharedId').value = meta.id;
    document.getElementById('aliasSharedTitle').value = it.title;
    document.getElementById('aliasSharedDisplay').textContent = it.title;
    const searchEl = document.getElementById('aliasPersonalSearch');
    if (searchEl) searchEl.value = '';
    filterAliasOptions('');
    openModal('linkAliasModal');
    setTimeout(() => searchEl?.focus(), 40);
  }

  function filterAliasOptions(query) {
    const sel = document.getElementById('aliasPersonalSelect');
    if (!sel) return;
    const q = String(query || '').trim().toLowerCase();
    const list = q ? aliasPoolTitles.filter((t) => t.toLowerCase().includes(q)) : aliasPoolTitles;
    if (!list.length) {
      sel.innerHTML = `<option value="">${escapeHtml(i18n.t('modal.alias.empty_personal'))}</option>`;
      return;
    }
    sel.innerHTML = list.map((t) => `<option value="${escapeHtml(t)}">${escapeHtml(t)}</option>`).join('');
  }

  async function submitAlias() {
    const sharedId = document.getElementById('aliasSharedId')?.value;
    const sharedTitle = document.getElementById('aliasSharedTitle')?.value;
    const mineTitle = document.getElementById('aliasPersonalSelect')?.value;
    if (!sharedId || !sharedTitle || !mineTitle) return;

    const res = await pyApi.call('link_shared_aliases', sharedId, { [sharedTitle]: mineTitle });
    if (res && res.status === 'ok') {
      closeModal('linkAliasModal');
      showToast(i18n.t('modal.alias.saved', { shared: sharedTitle, mine: mineTitle }), 'success');
      if (window.mediaController) await window.mediaController.load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_save'), 'error');
    }
  }

  return {
    loadAndRender,
    filterAliasOptions,
    submitAlias
  };
})();
window.tierlistCompareController = tierlistCompareController;
