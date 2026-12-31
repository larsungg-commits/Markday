// App Lifecycle, Theme Switcher, Shortcuts & Sync Controller (web/js/app.js)

const appController = (() => {
  let syncPollTimer = null;
  let latestHubData = null;
  let lastDataSig = '';
  let lastSigCheckAt = 0;
  let inlineSidebarMediaIdx = null;
  let currentScaleMode = localStorage.getItem('life_os_ui_scale') || 'auto';
  let activeZoomFactor = 1.0;
  let scaleResizeTimer = null;
  const SCALE_STEPS = [0.9, 1.0, 1.08, 1.15, 1.22, 1.3];

  async function applyScale(mode = 'auto') {
    let raw = String(mode || 'auto').trim().toLowerCase();
    let eff = 1.0;
    if (raw === 'auto' || !raw) {
      raw = 'auto';
      eff = computeAutoUiScale();
    } else {
      const parsed = parseFloat(raw);
      if (!Number.isFinite(parsed)) {
        raw = 'auto';
        eff = computeAutoUiScale();
      } else {
        eff = Math.max(0.85, Math.min(1.35, parsed));
        raw = String(eff);
      }
    }
    currentScaleMode = raw;
    localStorage.setItem('life_os_ui_scale', raw);
    document.documentElement.style.zoom = '';
    try {
      const res = await pyApi.call('set_ui_zoom', raw);
      if (res && res.applied) {
        activeZoomFactor = Number(res.scale || eff) || 1.0;
        if (document.body) document.body.style.zoom = '';
        return activeZoomFactor;
      }
    } catch {}
    activeZoomFactor = eff;
    return eff;
  }

  async function stepScale(dir) {
    if (dir === 0) {
      const eff = await applyScale('auto');
      pyApi.call('save_settings', { scale: 'auto' });
      const sel = document.getElementById('cfgScale');
      if (sel) sel.value = 'auto';
      showToast(i18n.t('sidebar.scale.auto', { pct: Math.round(eff * 100) }), 'info');
      return;
    }
    const cur = activeZoomFactor || getUiZoom();
    let next = cur;
    if (dir > 0) {
      next = SCALE_STEPS.find((s) => s > cur + 0.015) ?? SCALE_STEPS[SCALE_STEPS.length - 1];
    } else {
      const lower = SCALE_STEPS.filter((s) => s < cur - 0.015);
      next = lower.length ? lower[lower.length - 1] : SCALE_STEPS[0];
    }
    const appliedEff = await applyScale(String(next));
    pyApi.call('save_settings', { scale: String(next) });
    const sel = document.getElementById('cfgScale');
    if (sel) sel.value = String(next);
    showToast(i18n.t('sidebar.scale.pct', { pct: Math.round(appliedEff * 100) }), 'info');
  }

  function applyLanguageLocal(lang) {
    const next = i18n.setLang(lang, true);
    document.getElementById('cfgLangRuBtn')?.classList.toggle('active', next === 'ru');
    document.getElementById('cfgLangEnBtn')?.classList.toggle('active', next === 'en');
    i18n.applyStaticTranslations();
    hubController.updateHeaderClock();
    if (latestHubData) updateSidebarStats(latestHubData);
    reloadActivePage();
  }

  async function setLanguage(lang) {
    const next = i18n.setLang(lang, true);
    applyLanguageLocal(next);
    await pyApi.call('save_settings', { language: next });
  }

  function applyThemeLocal(theme) {
    const t = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', t);
    localStorage.setItem('life_os_theme', t);
    document.getElementById('themeBtnLight')?.classList.toggle('active', t === 'light');
    document.getElementById('themeBtnDark')?.classList.toggle('active', t === 'dark');
    document.getElementById('cfgThemeLightBtn')?.classList.toggle('active', t === 'light');
    document.getElementById('cfgThemeDarkBtn')?.classList.toggle('active', t === 'dark');
  }

  async function setTheme(theme) {
    applyThemeLocal(theme);
    await pyApi.call('save_settings', { theme });
  }

  function updateSyncBadge(status) {
    const btn = document.getElementById('sidebarSyncBtn');
    const txt = document.getElementById('sidebarSyncStatus');
    if (!status) return;
    const isErr = status.last_sync_status === 'error' || status.last_sync_status === 'offline';
    if (btn) {
      btn.classList.toggle('sync-spinning', Boolean(status.syncing));
      btn.classList.toggle('sync-error', Boolean(!status.syncing && isErr));
      btn.title = status.last_sync_message
        ? `Todoist: ${status.last_sync_message}`
        : i18n.t('sidebar.sync.title');
    }
    if (txt) {
      if (status.syncing) txt.textContent = '...';
      else if (isErr) txt.textContent = status.last_sync_time ? `! ${status.last_sync_time}` : i18n.t('sidebar.sync.error');
      else if (status.last_sync_time) txt.textContent = status.last_sync_time;
      else txt.textContent = '—';
    }
  }

  function updateSidebarStats(data) {
    if (!data) return;
    const stats = data.stats || {};
    const tasksBadge = document.getElementById('navTasksBadge');
    if (tasksBadge) {
      const urgent = (stats.overdue_count || 0) + (stats.today_count || 0);
      tasksBadge.textContent = urgent;
      tasksBadge.style.display = urgent > 0 ? 'inline-block' : 'none';
    }

    const mediaBadge = document.getElementById('navMediaBadge');
    if (mediaBadge) {
      const mCount = (data.media_in_progress || []).length;
      mediaBadge.textContent = mCount;
      mediaBadge.style.display = mCount > 0 ? 'inline-block' : 'none';
    }

    const closed = stats.completed_all ?? 0;
    const active = stats.total_active ?? 0;
    const created = stats.total_created ?? (active + closed);
    const pct = created > 0 ? Math.round((closed / created) * 100) : 0;

    const setTxt = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.textContent = val;
    };
    setTxt('sbStatsRate', `${pct}%`);
    setTxt('sbStatClosedTotal', closed);
    setTxt('sbStatCreatedTotal', created);
    setTxt('sbStatActive', active);
    setTxt('sbStatWeek', stats.completed_week ?? 0);
    setTxt('sbStatMonth', stats.completed_month ?? 0);
    setTxt('sbStatMonthLabel', i18n.monthsNom()[new Date().getMonth()]);
    setTxt('sbStatYear', stats.completed_year ?? 0);
    setTxt('sbStatAll', closed);

    const barEl = document.getElementById('sbStatsBar');
    if (barEl) barEl.style.width = `${pct}%`;

    latestHubData = data;
    renderSidebarNowMedia(data.media_in_progress || [], data.media_planned_count || 0);
  }

  function renderSidebarNowMedia(list, plannedCount) {
    const countEl = document.getElementById('sbNowCount');
    if (countEl) countEl.textContent = list.length;
    const container = document.getElementById('sidebarNowMediaList');
    if (!container) return;

    delegateActions(container, {
      'sb-media-inline': (el) => openSidebarInlineEdit(parseInt(el.dataset.idx, 10)),
      'sb-media-finish': (el) => finishSidebarMedia(parseInt(el.dataset.idx, 10)),
      'sb-media-pause': (el) => pauseSidebarMedia(parseInt(el.dataset.idx, 10), el)
    });

    if (!container.dataset.sbMediaKeysBound) {
      container.dataset.sbMediaKeysBound = '1';
      container.addEventListener('keydown', (ev) => {
        const inp = ev.target.closest('[data-sb-media-idx]');
        if (!inp) return;
        const idx = parseInt(inp.dataset.sbMediaIdx, 10);
        if (ev.key === 'Enter') {
          ev.preventDefault();
          saveSidebarInlineEdit(idx, inp.value);
        } else if (ev.key === 'Escape') {
          ev.preventDefault();
          inlineSidebarMediaIdx = null;
          renderSidebarNowMedia(latestHubData?.media_in_progress || [], latestHubData?.media_planned_count || 0);
        }
      });
    }

    if (!list.length) {
      const plannedPart = plannedCount ? i18n.t('sidebar.now.empty_planned', { count: plannedCount }) : '';
      container.innerHTML = `<div class="sb-now-empty">${escapeHtml(i18n.t('sidebar.now.empty') + plannedPart)}</div>`;
      return;
    }

    const cats = window.mediaController?.getCategories?.() || window.MEDIA_CATEGORIES || [];
    container.innerHTML = list.map((m, idx) => {
      const meta = cats.find((c) => c.key === m.category) || { color: m.color || '#6366F1', svg: '', emoji: m.emoji || '⭐' };
      const verb = i18n.mediaCatVerb(m.category);
      const isEditing = inlineSidebarMediaIdx === idx;
      const noteHtml = isEditing
        ? `<input type="text" class="sb-now-inline-input" data-sb-media-idx="${idx}" value="${escapeHtml(m.note || '')}" placeholder="${escapeHtml(i18n.t('sidebar.now.inline_placeholder'))}">`
        : `<div class="sb-now-note" data-action="sb-media-inline" data-idx="${idx}" title="${escapeHtml(i18n.t('sidebar.now.inline_title'))}">${m.note ? escapeHtml(m.note) : escapeHtml(i18n.t('sidebar.now.add_progress'))}</div>`;
      const iconHtml = meta.svg
        ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" style="width:10px; height:10px;">${meta.svg}</svg>`
        : (window.tierlistIcons ? window.tierlistIcons.renderSvg(meta, 10, meta.color || '#6366F1') : `<span style="font-size:10px; line-height:1;">${escapeHtml(meta.emoji || '⭐')}</span>`);
      return `
        <div class="sb-now-item">
          <div class="sb-now-item-top">
            <span class="sb-now-verb" style="color:${escapeHtml(meta.color || '#6366F1')}; background:rgba(99,102,241,0.12);">
              ${iconHtml}
              <span>${escapeHtml(verb)}</span>
            </span>
            <div class="sb-now-actions">
              <button type="button" class="sb-now-micro-btn" data-action="sb-media-inline" data-idx="${idx}" title="${escapeHtml(i18n.t('sidebar.now.edit_btn'))}">✎</button>
              <button type="button" class="sb-now-micro-btn ok" data-action="sb-media-finish" data-idx="${idx}" title="${escapeHtml(i18n.t('sidebar.now.finish_btn'))}">✓</button>
              <button type="button" class="sb-now-micro-btn" data-action="sb-media-pause" data-idx="${idx}" title="${escapeHtml(i18n.t('sidebar.now.pause_btn'))}">↩</button>
            </div>
          </div>
          <div class="sb-now-title-text" title="${escapeHtml(m.title)}">${escapeHtml(m.title)}</div>
          ${noteHtml}
        </div>`;
    }).join('');
  }

  function openSidebarInlineEdit(idx) {
    inlineSidebarMediaIdx = idx;
    renderSidebarNowMedia(latestHubData?.media_in_progress || [], latestHubData?.media_planned_count || 0);
    setTimeout(() => {
      const inp = document.querySelector(`#sidebarNowMediaList input[data-sb-media-idx="${idx}"]`);
      if (inp) {
        inp.focus();
        inp.select();
      }
    }, 20);
  }

  async function saveSidebarInlineEdit(idx, rawVal) {
    const item = (latestHubData?.media_in_progress || [])[idx];
    if (!item) return;
    const res = await pyApi.call('update_media_progress', item.category, item.title, (rawVal || '').trim());
    if (res && res.status === 'ok') {
      inlineSidebarMediaIdx = null;
      showToast(i18n.t('sidebar.now.progress_saved'), 'success');
      await refreshSidebarStats();
      if (window.router.currentPage === 'media') mediaController.load(true);
    }
  }

  function finishSidebarMedia(idx) {
    const item = (latestHubData?.media_in_progress || [])[idx];
    if (item && window.mediaController) {
      mediaController.openRateModal(item.category, item.title, item.note || '');
    }
  }

  async function pauseSidebarMedia(idx, triggerEl = null) {
    const item = (latestHubData?.media_in_progress || [])[idx];
    if (!item) return;
    const cardEl = triggerEl?.closest('.sb-now-item');
    if (window.fx && cardEl) {
      await fx.animateOut(cardEl, 'fx-defer-out', 330);
    }
    const res = await pyApi.call('update_media_item', item.category, item.title, { status: 'planned' });
    if (res && res.status === 'ok') {
      showToast(i18n.t('sidebar.now.moved_planned', { title: item.title }), 'info');
      await refreshSidebarStats();
      if (window.router.currentPage === 'media') mediaController.load(true);
    }
  }

  function bindSidebarMediaDropZone() {
    const card = document.getElementById('sidebarNowMediaCard');
    if (!card || card.dataset.dropBound === '1') return;
    card.dataset.dropBound = '1';

    const getMediaDragPayload = (ev) => {
      if (window.__draggedMedia) return window.__draggedMedia;
      try {
        const raw = ev.dataTransfer?.getData('application/x-lifeos-media');
        return raw ? JSON.parse(raw) : null;
      } catch {
        return null;
      }
    };

    const isMediaDrag = (ev) => Boolean(
      window.__draggedMedia || ev.dataTransfer?.types?.includes('application/x-lifeos-media')
    );

    card.addEventListener('dragover', (ev) => {
      if (!isMediaDrag(ev)) return;
      ev.preventDefault();
      card.classList.add('drag-over');
    });

    card.addEventListener('dragleave', (ev) => {
      if (!ev.relatedTarget || !card.contains(ev.relatedTarget)) {
        card.classList.remove('drag-over');
      }
    });

    card.addEventListener('drop', async (ev) => {
      if (!isMediaDrag(ev)) return;
      ev.preventDefault();
      card.classList.remove('drag-over', 'drag-hint-ready');
      const payload = getMediaDragPayload(ev);
      window.__draggedMedia = null;
      if (!payload || !payload.title) return;
      const res = await pyApi.call('update_media_item', payload.category, payload.title, { status: 'in_progress' });
      if (res && res.status === 'ok') {
        if (window.fx) {
          fx.burst(card, '#6366F1', 16);
          fx.pulseEl(card, 'fx-drop-land', 540);
        }
        showToast(i18n.t('sidebar.now.moved_now', { title: payload.title }), 'success');
        await refreshSidebarStats();
        if (window.router.currentPage === 'media') mediaController.load(true);
      } else {
        showToast(res?.message || i18n.t('sidebar.now.move_err'), 'error');
      }
    });
  }

  async function checkDataSignature(forceNow = false) {
    const now = Date.now();
    if (!forceNow && now - lastSigCheckAt < 2000) return;
    lastSigCheckAt = now;
    try {
      const res = await pyApi.call('get_data_signature');
      if (!res) return;
      if (res.sync_status) updateSyncBadge(res.sync_status);
      const nextSig = res.sig || '';
      if (!nextSig) return;
      if (!lastDataSig) {
        lastDataSig = nextSig;
        return;
      }
      if (nextSig !== lastDataSig) {
        lastDataSig = nextSig;
        const hasPending = Boolean(window.tasksController?.hasPending?.() || window.hubController?.hasPending?.());
        const hasOpenModal = Boolean(document.querySelector('.modal-overlay.open'));
        const ae = document.activeElement;
        const tag = (ae?.tagName || '').toUpperCase();
        const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(ae?.isContentEditable);
        const isDragging = Boolean(window.__isDraggingTask);
        if (hasPending || hasOpenModal || isTyping || isDragging) return;
        pyApi.invalidate();
        reloadActivePage();
        refreshSidebarStats();
      }
    } catch {}
  }

  async function refreshSidebarStats() {
    try {
      const data = await pyApi.call('get_hub_data');
      if (data) updateSidebarStats(data);
    } catch {}
  }

  async function triggerSync() {
    const btn = document.getElementById('sidebarSyncBtn');
    if (btn) btn.classList.add('sync-spinning');
    const res = await pyApi.call('trigger_todoist_sync', true);
    if (btn) btn.classList.remove('sync-spinning');

    const status = await pyApi.call('get_sync_status');
    updateSyncBadge(status);

    if (res && res.status === 'ok') {
      showToast(i18n.t('sidebar.sync.ok'), 'success');
      reloadActivePage();
      refreshSidebarStats();
    } else if (res && res.status === 'busy') {
      showToast(i18n.t('sidebar.sync.busy'), 'info');
    } else {
      showToast(res?.message || i18n.t('sidebar.sync.fail'), 'error');
    }
  }

  function reloadActivePage(extra = null) {
    const p = window.router.currentPage;
    if (p === 'hub') hubController.load(true);
    else if (p === 'calendar') calendarController.load(true);
    else if (p === 'tasks') tasksController.load(true, extra);
    else if (p === 'media') mediaController.load(true, extra);
    else if (p === 'settings') settingsController.load(true);
  }

  function bindGlobalShortcuts() {
    const TAB_BY_DIGIT = {
      Digit1: 'hub',
      Digit2: 'calendar',
      Digit3: 'tasks',
      Digit4: 'media',
      Digit5: 'settings'
    };

    document.addEventListener('keydown', (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && !ev.altKey) {
        if (ev.code === 'Equal' || ev.code === 'NumpadAdd') {
          ev.preventDefault();
          stepScale(1);
          return;
        }
        if (ev.code === 'Minus' || ev.code === 'NumpadSubtract') {
          ev.preventDefault();
          stepScale(-1);
          return;
        }
        if (ev.code === 'Digit0' || ev.code === 'Numpad0') {
          ev.preventDefault();
          stepScale(0);
          return;
        }
      }
      if (ev.key === 'F9' || ((ev.ctrlKey || ev.metaKey) && ev.shiftKey && ev.code === 'KeyM')) {
        ev.preventDefault();
        window.aiController?.handleHotkey();
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.code === 'KeyK') {
        ev.preventDefault();
        searchController.open();
        return;
      }
      if (ev.key === 'Escape') {
        if (window.aiController?.isModalOpen?.()) {
          window.aiController.close();
        }
        document.querySelectorAll('.modal-overlay.open').forEach((m) => m.classList.remove('open'));
        return;
      }
      if (ev.key === 'Enter' && window.aiController?.isModalOpen?.()) {
        const ae = document.activeElement;
        const tag = (ae?.tagName || '').toUpperCase();
        if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT' && tag !== 'BUTTON' && !ae?.isContentEditable) {
          ev.preventDefault();
          window.aiController.handleEnterKey();
          return;
        }
      }
      if (ev.altKey && !ev.ctrlKey && !ev.metaKey && TAB_BY_DIGIT[ev.code]) {
        ev.preventDefault();
        window.router.navigateTo(TAB_BY_DIGIT[ev.code]);
        return;
      }

      if (!ev.ctrlKey && !ev.altKey && !ev.metaKey && ev.code === 'KeyN') {
        if (document.querySelector('.modal-overlay.open')) return;
        const ae = document.activeElement;
        const tag = (ae?.tagName || '').toUpperCase();
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || ae?.isContentEditable) return;
        ev.preventDefault();
        const cur = window.router.currentPage;
        if (cur === 'hub') {
          document.getElementById('hubQuickTitle')?.focus();
        } else if (cur === 'media') {
          document.getElementById('mediaQuickTitle')?.focus();
        } else {
          if (cur !== 'tasks') window.router.navigateTo('tasks');
          setTimeout(() => document.getElementById('tasksQuickTitle')?.focus(), 40);
        }
      }
    });
  }

  async function init() {
    try {
      i18n.applyStaticTranslations();
      hubController.updateHeaderClock();
      setInterval(() => hubController.updateHeaderClock(), 15000);

      const savedTheme = localStorage.getItem('life_os_theme') || 'light';
      applyThemeLocal(savedTheme);
      applyScale(currentScaleMode);
      window.addEventListener('resize', () => {
        if (currentScaleMode !== 'auto') return;
        clearTimeout(scaleResizeTimer);
        scaleResizeTimer = setTimeout(() => applyScale('auto'), 120);
      });
      bindGlobalShortcuts();
      bindSidebarMediaDropZone();

      window.router.init();
      window.router.onNavigate(async (pageId, extra) => {
        if (pageId !== 'tasks' && window.tasksController?.flushPending) {
          await window.tasksController.flushPending();
        }
        if (pageId !== 'hub' && window.hubController?.flushPending) {
          await window.hubController.flushPending();
        }
        if (pageId === 'hub') hubController.load();
        else if (pageId === 'calendar') calendarController.load(false, extra);
        else if (pageId === 'tasks') tasksController.load(false, extra);
        else if (pageId === 'media') mediaController.load(false, extra);
        else if (pageId === 'settings') settingsController.load();
      });

      window.addEventListener('beforeunload', () => {
        if (window.tasksController?.flushPending) window.tasksController.flushPending();
        if (window.hubController?.flushPending) window.hubController.flushPending();
      });

      window.addEventListener('focus', () => {
        checkDataSignature(false);
      });
    } catch (e) {
      console.error('[App] Early init error:', e);
    }

    // Live data signature & sync status polling (lightweight stat check)
    syncPollTimer = setInterval(() => {
      checkDataSignature(true);
    }, 15000);

    try {
      const cfg = await pyApi.call('get_settings');
      if (cfg && cfg.language && cfg.language !== i18n.getLang()) {
        applyLanguageLocal(cfg.language);
      } else {
        document.getElementById('cfgLangRuBtn')?.classList.toggle('active', i18n.getLang() === 'ru');
        document.getElementById('cfgLangEnBtn')?.classList.toggle('active', i18n.getLang() === 'en');
      }
      if (cfg && cfg.theme) applyThemeLocal(cfg.theme);
      if (cfg && cfg.scale) await applyScale(cfg.scale);
      else await applyScale(currentScaleMode);
    } catch (e) {
      console.warn('[App] Settings init error:', e);
    }

    let ok = false;
    try {
      pyApi.call('get_tierlists').then((tl) => {
        if (Array.isArray(tl) && window.mediaController?.syncTierlists) {
          window.mediaController.syncTierlists(tl);
        }
      }).catch(() => {});
      ok = await hubController.load(true);
    } catch (e) {
      console.warn('[App] Initial hub load error:', e);
    }

    if (!ok) {
      // Safety retry if WebView2 bridge settled slightly after initial call
      for (const delay of [250, 750, 1500, 2500]) {
        await new Promise((r) => setTimeout(r, delay));
        if (await hubController.load(true)) {
          ok = true;
          break;
        }
      }
      if (!ok) {
        const focusEl = document.getElementById('hubFocusList');
        if (focusEl && !focusEl.innerHTML.trim()) {
          delegateActions(focusEl, { 'reload-active': () => reloadActivePage() });
          focusEl.innerHTML = `<div class="empty-state">${escapeHtml(i18n.t('common.load_fail'))} <button type="button" class="btn btn-sm btn-primary" data-action="reload-active">${escapeHtml(i18n.t('common.retry'))}</button></div>`;
        }
        window.addEventListener('pywebviewready', () => {
          reloadActivePage();
          checkDataSignature(true);
        }, { once: true });
      }
    } else {
      checkDataSignature(true);
    }
  }

  const controller = {
    setLanguage,
    applyLanguageLocal,
    setTheme,
    applyScale,
    triggerSync,
    updateSyncBadge,
    updateSidebarStats,
    refreshSidebarStats,
    reloadActivePage
  };
  window.appController = controller;

  window.addEventListener('error', (ev) => {
    console.error('[App Runtime Error]', ev?.message || ev);
  });

  onDOMReady(init);

  return controller;
})();
