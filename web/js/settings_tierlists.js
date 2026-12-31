// Settings Tier Lists & Friend Sharing Controller (web/js/settings_tierlists.js)

const settingsTierlistController = (() => {
  const COLOR_SWATCHES = ['#6366F1', '#EC4899', '#8B5CF6', '#F43F5E', '#06B6D4', '#10B981', '#F59E0B', '#3B82F6'];

  let tierlists = [];
  let sharedLists = [];
  let pendingDeleteId = null;
  let pendingDeleteTimer = null;

  function langName(tl) {
    if (!tl) return '';
    return i18n.getLang() === 'en' ? (tl.name_en || tl.name_ru || tl.id) : (tl.name_ru || tl.name_en || tl.id);
  }

  function langTargetName(targetId) {
    const found = tierlists.find((t) => t.id === targetId);
    return found ? langName(found) : targetId;
  }

  function clearPendingDelete() {
    pendingDeleteId = null;
    if (pendingDeleteTimer) {
      clearTimeout(pendingDeleteTimer);
      pendingDeleteTimer = null;
    }
  }

  async function load(force = false) {
    const [tlRes, shRes] = await Promise.all([
      force ? pyApi.callFresh('get_tierlists') : pyApi.call('get_tierlists'),
      force ? pyApi.callFresh('get_shared_tierlists') : pyApi.call('get_shared_tierlists')
    ]);
    tierlists = Array.isArray(tlRes) ? tlRes : [];
    sharedLists = Array.isArray(shRes) ? shRes : [];
    if (window.mediaController?.syncTierlists) {
      window.mediaController.syncTierlists(tierlists);
    }
    renderAll();
  }

  function renderAll() {
    renderTierlists();
    renderExportSelect();
    renderSharedLists();
  }

  function renderTierlists() {
    const el = document.getElementById('cfgTierlistsList');
    if (!el) return;

    delegateActions(el, {
      'tl-up': (btn) => moveOrder(btn.dataset.id, -1),
      'tl-down': (btn) => moveOrder(btn.dataset.id, 1),
      'tl-edit': (btn) => openEditModal(btn.dataset.id),
      'tl-del': (btn) => handleDeleteClick(btn.dataset.id)
    });

    if (!tierlists.length) {
      el.innerHTML = `<div class="settings-tl-empty">${escapeHtml(i18n.t('common.load_fail'))}</div>`;
      return;
    }

    el.innerHTML = tierlists.map((tl, idx) => {
      const name = langName(tl);
      const countText = i18n.t('settings.tl.items_count', { count: tl.count ?? 0, active: tl.active_count ?? 0 });
      const armed = pendingDeleteId === tl.id;
      const color = tl.color || '#6366F1';
      const iconHtml = window.tierlistIcons
        ? window.tierlistIcons.renderSvg(tl, 14, color)
        : escapeHtml(tl.emoji || '⭐');
      return `
        <div class="settings-tl-row">
          <span class="settings-tl-emoji" style="background:${escapeHtml(color)}22; border:1px solid ${escapeHtml(color)}44;">${iconHtml}</span>
          <div class="settings-tl-info">
            <div class="settings-tl-name" title="${escapeHtml(name)}">${escapeHtml(name)}</div>
            <div class="settings-tl-meta">${escapeHtml(tl.id)}.md • ${escapeHtml(countText)}${tl.is_builtin ? ` • ${escapeHtml(i18n.t('settings.tl.builtin_tag'))}` : ''}</div>
          </div>
          <div class="settings-tl-actions">
            <button type="button" class="icon-btn" data-action="tl-up" data-id="${escapeHtml(tl.id)}" title="${escapeHtml(i18n.t('settings.tl.move_up'))}" ${idx === 0 ? 'disabled' : ''}>↑</button>
            <button type="button" class="icon-btn" data-action="tl-down" data-id="${escapeHtml(tl.id)}" title="${escapeHtml(i18n.t('settings.tl.move_down'))}" ${idx === tierlists.length - 1 ? 'disabled' : ''}>↓</button>
            <button type="button" class="icon-btn" data-action="tl-edit" data-id="${escapeHtml(tl.id)}" title="${escapeHtml(i18n.t('settings.tl.edit_tip'))}">✎</button>
            ${tl.is_builtin ? '' : `<button type="button" class="icon-btn danger ${armed ? 'btn-danger-arm' : ''}" data-action="tl-del" data-id="${escapeHtml(tl.id)}" title="${escapeHtml(i18n.t('settings.tl.delete_tip'))}">${armed ? escapeHtml(i18n.t('settings.tl.delete_confirm')) : '🗑'}</button>`}
          </div>
        </div>`;
    }).join('');
  }

  function renderExportSelect() {
    const sel = document.getElementById('cfgExportTierlistSel');
    if (sel) {
      const prev = sel.value;
      sel.innerHTML = tierlists.map((tl) => `<option value="${escapeHtml(tl.id)}">${escapeHtml(langName(tl))} (${tl.count ?? 0})</option>`).join('');
      if (prev && tierlists.some((t) => t.id === prev)) sel.value = prev;
    }
    const targetSel = document.getElementById('importSharedTarget');
    if (targetSel) {
      const prevT = targetSel.value;
      const autoOpt = `<option value="">${escapeHtml(i18n.t('modal.import_tl.auto_target'))}</option>`;
      const listOpts = tierlists.map((tl) => `<option value="${escapeHtml(tl.id)}">${escapeHtml(langName(tl))}</option>`).join('');
      targetSel.innerHTML = autoOpt + listOpts;
      if (prevT) targetSel.value = prevT;
    }
  }

  function renderSharedLists() {
    const el = document.getElementById('cfgSharedTierlistsList');
    if (!el) return;

    delegateActions(el, {
      'sh-compare': (btn) => openComparison(btn.dataset.id),
      'sh-del': (btn) => deleteShared(btn.dataset.id)
    });

    if (!sharedLists.length) {
      el.innerHTML = `<div class="settings-tl-empty">${escapeHtml(i18n.t('settings.tl.imported_empty'))}</div>`;
      return;
    }

    el.innerHTML = sharedLists.map((sh) => {
      const name = langName(sh);
      const metaLine = i18n.t('settings.tl.shared_meta', {
        author: sh.author || 'Friend',
        target: langTargetName(sh.shared_target || 'movies'),
        count: sh.count ?? 0
      });
      const shIcon = window.tierlistIcons
        ? window.tierlistIcons.renderSvg({ icon: 'users', color: 'var(--accent)' }, 14, 'var(--accent)')
        : escapeHtml(sh.emoji || '🤝');
      return `
        <div class="settings-tl-row">
          <span class="settings-tl-emoji" style="background:var(--accent-soft);">${shIcon}</span>
          <div class="settings-tl-info">
            <div class="settings-tl-name" title="${escapeHtml(name)}">${escapeHtml(name)}</div>
            <div class="settings-tl-meta" title="${escapeHtml(metaLine)}">${escapeHtml(metaLine)}</div>
          </div>
          <div class="settings-tl-actions">
            <button type="button" class="btn btn-sm" data-action="sh-compare" data-id="${escapeHtml(sh.id)}">${escapeHtml(i18n.t('settings.tl.compare_btn'))}</button>
            <button type="button" class="icon-btn danger" data-action="sh-del" data-id="${escapeHtml(sh.id)}" title="${escapeHtml(i18n.t('common.delete'))}">✕</button>
          </div>
        </div>`;
    }).join('');
  }

  async function moveOrder(tlId, delta) {
    const idx = tierlists.findIndex((t) => t.id === tlId);
    const nextIdx = idx + delta;
    if (idx < 0 || nextIdx < 0 || nextIdx >= tierlists.length) return;
    const ordered = tierlists.map((t) => t.id);
    const [moved] = ordered.splice(idx, 1);
    ordered.splice(nextIdx, 0, moved);
    const res = await pyApi.call('reorder_tierlists', ordered);
    if (res && res.status === 'ok') await load(true);
  }

  async function handleDeleteClick(tlId) {
    if (pendingDeleteId !== tlId) {
      clearPendingDelete();
      pendingDeleteId = tlId;
      pendingDeleteTimer = setTimeout(() => {
        pendingDeleteId = null;
        renderTierlists();
      }, 3500);
      renderTierlists();
      return;
    }
    clearPendingDelete();
    const res = await pyApi.call('delete_tierlist', tlId);
    if (res && res.status === 'ok') {
      showToast(i18n.t('settings.tl.toast_deleted'), 'info');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_generic'), 'error');
    }
  }

  function renderModalPickers(activeIcon, activeColor) {
    const iconEl = document.getElementById('tlMetaIconPresets');
    const col = String(activeColor || '#6366F1');
    if (iconEl && window.tierlistIcons) {
      delegateActions(iconEl, {
        'pick-icon': (btn) => {
          const ic = btn.dataset.icon || 'star';
          const inp = document.getElementById('tlMetaIcon');
          if (inp) inp.value = ic;
          renderModalPickers(ic, document.getElementById('tlMetaColor')?.value || col);
        }
      });
      iconEl.innerHTML = window.tierlistIcons.PICKER_IDS.map((id) => {
        const isAct = id === activeIcon;
        return `<button type="button" class="tl-emoji-btn ${isAct ? 'active' : ''}" data-action="pick-icon" data-icon="${escapeHtml(id)}" title="${escapeHtml(id)}">${window.tierlistIcons.renderSvg({ icon: id, color: col }, 15, col)}</button>`;
      }).join('');
    }
    const swatchEl = document.getElementById('tlMetaColorSwatches');
    if (swatchEl) {
      delegateActions(swatchEl, {
        'pick-color': (btn) => {
          const nextCol = btn.dataset.color || '#6366F1';
          const inp = document.getElementById('tlMetaColor');
          if (inp) inp.value = nextCol;
          renderModalPickers(document.getElementById('tlMetaIcon')?.value || activeIcon, nextCol);
        }
      });
      const normCol = col.toUpperCase();
      swatchEl.innerHTML = COLOR_SWATCHES.map((c) => `<button type="button" class="tl-swatch-btn ${c.toUpperCase() === normCol ? 'active' : ''}" style="background:${c};" data-action="pick-color" data-color="${c}" aria-label="${c}"></button>`).join('');
    }
  }

  function openCreateModal() {
    document.getElementById('tlMetaEditId').value = '';
    document.getElementById('tlMetaModalTitle').textContent = i18n.t('modal.tl.title_create');
    document.getElementById('tlMetaNameRu').value = '';
    document.getElementById('tlMetaNameEn').value = '';
    document.getElementById('tlMetaIcon').value = 'star';
    document.getElementById('tlMetaColor').value = '#6366F1';
    document.getElementById('tlMetaVerbRu').value = '';
    document.getElementById('tlMetaVerbEn').value = '';
    renderModalPickers('star', '#6366F1');
    openModal('tierlistMetaModal');
    document.getElementById('tlMetaNameRu')?.focus();
  }

  function openEditModal(tlId) {
    const tl = tierlists.find((t) => t.id === tlId);
    if (!tl) return;
    const iconId = window.tierlistIcons ? window.tierlistIcons.resolveIconId(tl) : (tl.icon || 'star');
    document.getElementById('tlMetaEditId').value = tl.id;
    document.getElementById('tlMetaModalTitle').textContent = i18n.t('modal.tl.title_edit');
    document.getElementById('tlMetaNameRu').value = tl.name_ru || '';
    document.getElementById('tlMetaNameEn').value = tl.name_en || '';
    document.getElementById('tlMetaIcon').value = iconId;
    document.getElementById('tlMetaColor').value = tl.color || '#6366F1';
    document.getElementById('tlMetaVerbRu').value = tl.verb_ru || '';
    document.getElementById('tlMetaVerbEn').value = tl.verb_en || '';
    renderModalPickers(iconId, tl.color || '#6366F1');
    openModal('tierlistMetaModal');
    document.getElementById('tlMetaNameRu')?.focus();
  }

  async function saveMetaModal() {
    const editId = (document.getElementById('tlMetaEditId').value || '').trim();
    const nameRu = (document.getElementById('tlMetaNameRu').value || '').trim();
    const nameEn = (document.getElementById('tlMetaNameEn').value || '').trim();
    if (!nameRu && !nameEn) {
      showToast(i18n.t('modal.tl.err_name'), 'error');
      return;
    }
    const iconId = (document.getElementById('tlMetaIcon').value || '').trim() || 'star';
    const payload = {
      name_ru: nameRu || nameEn,
      name_en: nameEn || nameRu,
      icon: iconId,
      emoji: window.tierlistIcons ? window.tierlistIcons.defaultEmoji(iconId) : '⭐',
      color: (document.getElementById('tlMetaColor').value || '').trim() || '#6366F1',
      verb_ru: (document.getElementById('tlMetaVerbRu').value || '').trim() || 'В процессе',
      verb_en: (document.getElementById('tlMetaVerbEn').value || '').trim() || 'In Progress'
    };
    const res = editId
      ? await pyApi.call('update_tierlist_meta', editId, payload)
      : await pyApi.call('create_tierlist', payload);
    if (res && res.status === 'ok') {
      closeModal('tierlistMetaModal');
      showToast(
        editId ? i18n.t('settings.tl.toast_updated') : i18n.t('settings.tl.toast_created', { name: langName(res.tierlist || payload) }),
        'success'
      );
      await load(true);
      if (window.router.currentPage === 'media' && window.mediaController) {
        const nextCat = res.tierlist?.id || editId;
        await window.mediaController.load(true, nextCat ? { category: nextCat } : null);
      }
    } else {
      showToast(res?.message || i18n.t('common.err_save'), 'error');
    }
  }

  async function copyExportMarkdown() {
    const tlId = document.getElementById('cfgExportTierlistSel')?.value || '';
    const author = (document.getElementById('cfgExportAuthor')?.value || '').trim();
    if (!tlId) return;
    const res = await pyApi.call('export_tierlist_markdown', tlId, author);
    if (!res || res.status !== 'ok') {
      showToast(res?.message || i18n.t('common.err_generic'), 'error');
      return;
    }
    try {
      await window.copyTextToClipboard(res.content);
      showToast(i18n.t('settings.tl.toast_copied_md', { count: res.items_count ?? 0 }), 'success');
    } catch (_) {
      showToast(i18n.t('common.err_generic'), 'error');
    }
  }

  async function saveExportFile() {
    const tlId = document.getElementById('cfgExportTierlistSel')?.value || '';
    const author = (document.getElementById('cfgExportAuthor')?.value || '').trim();
    if (!tlId) return;
    const res = await pyApi.call('save_tierlist_file', tlId, author, '');
    if (!res || res.status === 'cancelled') return;
    if (res.status === 'ok') {
      showToast(
        i18n.t('settings.tl.toast_saved_md', { count: res.items_count ?? 0 }),
        'success',
        4200,
        res.path ? { label: i18n.t('settings.backup.open_action'), onClick: () => settingsController.revealPath(res.path) } : null
      );
    } else {
      showToast(res.message || i18n.t('common.err_save'), 'error');
    }
  }

  function openImportModal() {
    renderExportSelect();
    document.getElementById('importSharedAuthor').value = '';
    document.getElementById('importSharedText').value = '';
    openModal('importSharedModal');
    document.getElementById('importSharedText')?.focus();
  }

  async function submitImportText() {
    const raw = (document.getElementById('importSharedText').value || '').trim();
    if (!raw) {
      showToast(i18n.t('modal.import_tl.err_empty'), 'error');
      return;
    }
    const author = (document.getElementById('importSharedAuthor').value || '').trim();
    const targetId = document.getElementById('importSharedTarget')?.value || '';
    const res = await pyApi.call('import_shared_tierlist', raw, author, targetId, '');
    if (res && res.status === 'ok') {
      closeModal('importSharedModal');
      showToast(i18n.t('settings.tl.toast_imported', { name: langName(res.shared), count: res.shared?.count ?? 0 }), 'success');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_generic'), 'error');
    }
  }

  async function importFromFile(fromModal = false) {
    const author = fromModal ? (document.getElementById('importSharedAuthor')?.value || '').trim() : '';
    const targetId = fromModal ? (document.getElementById('importSharedTarget')?.value || '') : '';
    const res = await pyApi.call('import_tierlist_from_file', '', author, targetId, '');
    if (!res || res.status === 'cancelled') return;
    if (res.status === 'ok') {
      if (fromModal) closeModal('importSharedModal');
      showToast(i18n.t('settings.tl.toast_imported', { name: langName(res.shared), count: res.shared?.count ?? 0 }), 'success');
      await load(true);
    } else {
      showToast(res.message || i18n.t('common.err_generic'), 'error');
    }
  }

  async function deleteShared(sharedId) {
    const res = await pyApi.call('delete_shared_tierlist', sharedId);
    if (res && res.status === 'ok') {
      showToast(i18n.t('settings.tl.toast_shared_deleted'), 'info');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('common.err_generic'), 'error');
    }
  }

  function openComparison(sharedId) {
    showToast(i18n.t('settings.tl.toast_compare_next'), 'info');
    window.router.navigateTo('media', { sharedId });
  }

  return {
    load,
    openCreateModal,
    openEditModal,
    saveMetaModal,
    copyExportMarkdown,
    saveExportFile,
    openImportModal,
    submitImportText,
    importFromFile,
    deleteShared,
    openComparison
  };
})();
window.settingsTierlistController = settingsTierlistController;
