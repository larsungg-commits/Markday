// Settings Tab Controller (web/js/settings.js)

const settingsController = (() => {
  async function load(force = false) {
    const cfg = force ? await pyApi.callFresh('get_settings') : await pyApi.call('get_settings');
    if (!cfg) return;

    const lang = cfg.language === 'en' ? 'en' : 'ru';
    document.getElementById('cfgLangRuBtn')?.classList.toggle('active', lang === 'ru');
    document.getElementById('cfgLangEnBtn')?.classList.toggle('active', lang === 'en');
    renderDataDirState(cfg);

    const scaleSel = document.getElementById('cfgScale');
    if (scaleSel) {
      const scaleVal = String(cfg.scale || 'auto');
      const hasOpt = [...scaleSel.options].some((o) => o.value === scaleVal);
      scaleSel.value = hasOpt ? scaleVal : 'auto';
    }
    document.getElementById('cfgCloseToTray').checked = Boolean(cfg.close_to_tray);
    document.getElementById('cfgAutostart').checked = Boolean(cfg.autostart);
    document.getElementById('cfgSyncEnabled').checked = Boolean(cfg.todoist_sync_enabled);
    document.getElementById('cfgSyncInterval').value = String(cfg.todoist_sync_interval || 5);
    const tokEl = document.getElementById('cfgTodoistToken');
    if (tokEl) {
      tokEl.value = '';
      tokEl.placeholder = i18n.t(cfg.has_todoist_token ? 'settings.token_ph_set' : 'settings.token_ph_empty');
    }
    const clearBtn = document.getElementById('cfgClearTokenBtn');
    if (clearBtn) clearBtn.style.display = cfg.has_todoist_token ? 'inline-flex' : 'none';

    const theme = cfg.theme === 'dark' ? 'dark' : 'light';
    document.getElementById('cfgThemeLightBtn')?.classList.toggle('active', theme === 'light');
    document.getElementById('cfgThemeDarkBtn')?.classList.toggle('active', theme === 'dark');

    const badge = document.getElementById('cfgSyncConnBadge');
    if (badge) {
      const enabled = Boolean(cfg.todoist_sync_enabled && cfg.has_todoist_token);
      badge.textContent = i18n.t(enabled ? 'settings.badge_active' : (cfg.has_todoist_token ? 'settings.badge_paused' : 'settings.badge_none'));
      badge.style.color = enabled ? 'var(--color-success)' : 'var(--text-muted)';
    }

    const gemKeyEl = document.getElementById('cfgGeminiKey');
    if (gemKeyEl) {
      gemKeyEl.value = '';
      gemKeyEl.placeholder = i18n.t(cfg.has_gemini_key ? 'settings.ai.key_ph_set' : 'settings.ai.key_ph_empty');
    }
    const clearGemBtn = document.getElementById('cfgClearGeminiBtn');
    if (clearGemBtn) clearGemBtn.style.display = cfg.has_gemini_key ? 'inline-flex' : 'none';
    const gemModelSel = document.getElementById('cfgGeminiModel');
    if (gemModelSel) {
      const mVal = String(cfg.gemini_model || 'gemini-3.5-flash-lite');
      if (![...gemModelSel.options].some((o) => o.value === mVal)) {
        const opt = document.createElement('option');
        opt.value = mVal;
        opt.textContent = mVal;
        gemModelSel.appendChild(opt);
      }
      gemModelSel.value = mVal;
    }
    const aiBadge = document.getElementById('cfgAiConnBadge');
    if (aiBadge) {
      aiBadge.textContent = i18n.t(cfg.has_gemini_key ? 'settings.ai.badge_ready' : 'settings.ai.badge_empty');
      aiBadge.style.color = cfg.has_gemini_key ? 'var(--color-success)' : 'var(--text-muted)';
    }
    const aiStatusEl = document.getElementById('cfgAiTestStatus');
    if (aiStatusEl) aiStatusEl.textContent = '';
    const aiVadEl = document.getElementById('cfgAiVadEnabled');
    if (aiVadEl) aiVadEl.checked = cfg.ai_vad_enabled !== false;
    await loadAiMicOptions(cfg.ai_mic_label || '');

    await renderPathsStatus(cfg.paths || {});
    if (window.settingsTierlistController) {
      await window.settingsTierlistController.load(force);
    }
  }

  async function loadAiMicOptions(savedMicLabel = '') {
    const sel = document.getElementById('cfgAiMicSelect');
    if (!sel) return;
    let fallback = [];
    try {
      const st = await pyApi.callFresh('get_ai_status');
      if (Array.isArray(st?.input_devices)) fallback = st.input_devices;
    } catch {}
    const devs = window.aiAudio?.listInputDevices
      ? await window.aiAudio.listInputDevices(fallback)
      : fallback;
    window.aiAudio?.populateMicSelect?.(sel, devs, savedMicLabel, {
      autoLabel: i18n.t('modal.ai.mic_auto'),
      virtualTag: i18n.t('modal.ai.mic_virtual')
    });
  }

  function open() {
    window.router.navigateTo('settings');
  }

  async function renderPathsStatus(paths) {
    const el = document.getElementById('cfgPathsList');
    if (!el) return;
    const statusRes = await pyApi.call('check_paths_status', paths);
    const files = statusRes?.files || {};
    const keys = ['tasks_md', 'archive_md', 'tierlists_dir'];

    delegateActions(el, {
      'reveal-path': (btn) => revealPath(btn.dataset.key)
    });
    el.innerHTML = keys.map((key) => {
      const info = files[key] || { exists: false, size_bytes: -1, size_str: '—', path: paths[key] || '' };
      const badgeColor = info.exists ? 'var(--color-success)' : 'var(--color-danger)';
      const sizeText = typeof info.size_bytes === 'number'
        ? i18n.formatFileSize(info.size_bytes, info.exists)
        : info.size_str;
      return `
        <div class="task-row" style="padding:8px 11px;">
          <div class="task-main">
            <div style="font-size:12.5px; font-weight:600;">${escapeHtml(i18n.t(`settings.file.${key}`))}</div>
            <div class="card-meta" style="font-family:var(--font-mono); font-size:11px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${escapeHtml(info.path)}">${escapeHtml(info.path)}</div>
          </div>
          <span class="tag tag-muted" style="color:${badgeColor};">${escapeHtml(sizeText)}</span>
          <button type="button" class="btn btn-sm" data-action="reveal-path" data-key="${escapeHtml(key)}">${escapeHtml(i18n.t('settings.folder_btn'))}</button>
        </div>`;
    }).join('');
  }

  async function revealPath(key) {
    await pyApi.call('open_file_folder', key);
  }

  async function save() {
    const scale = document.getElementById('cfgScale').value || 'auto';
    const payload = {
      scale,
      close_to_tray: document.getElementById('cfgCloseToTray').checked,
      autostart: document.getElementById('cfgAutostart').checked,
      todoist_sync_enabled: document.getElementById('cfgSyncEnabled').checked,
      todoist_sync_interval: Math.max(1, parseInt(document.getElementById('cfgSyncInterval').value || '5', 10)),
      todoist_token: (document.getElementById('cfgTodoistToken').value || '').trim(),
      gemini_api_key: (document.getElementById('cfgGeminiKey')?.value || '').trim(),
      gemini_model: document.getElementById('cfgGeminiModel')?.value || 'gemini-3.5-flash-lite',
      ai_mic_label: document.getElementById('cfgAiMicSelect')?.value || '',
      ai_vad_enabled: document.getElementById('cfgAiVadEnabled')?.checked !== false
    };

    const res = await pyApi.call('save_settings', payload);
    if (res && res.status === 'ok') {
      appController.applyScale(scale);
      showToast(i18n.t('settings.toast.saved'), 'success');
      window.aiController?.syncStatus?.();
      await load(true);
    } else {
      showToast(res?.message || i18n.t('settings.toast.save_err'), 'error');
    }
  }

  function renderDataDirState(cfg) {
    const pathEl = document.getElementById('cfgDataDirPath');
    if (pathEl) pathEl.textContent = cfg.data_dir || '';
    const badgeEl = document.getElementById('cfgDataDirBadge');
    const isCustom = Boolean(cfg.is_custom_data_dir);
    if (badgeEl) {
      badgeEl.setAttribute('data-i18n', isCustom ? 'settings.cloud.badge_custom' : 'settings.cloud.badge_local');
      badgeEl.textContent = i18n.t(isCustom ? 'settings.cloud.badge_custom' : 'settings.cloud.badge_local');
      badgeEl.classList.toggle('tag-in-progress', isCustom);
      badgeEl.classList.toggle('tag-muted', !isCustom);
    }
    const resetBtn = document.getElementById('cfgResetDataDirBtn');
    if (resetBtn) resetBtn.hidden = !isCustom;
    const mcpEl = document.getElementById('cfgMcpSnippet');
    if (mcpEl) mcpEl.textContent = cfg.mcp_config?.snippet_json || '';
  }

  async function copyMcpConfig() {
    const mcpEl = document.getElementById('cfgMcpSnippet');
    let text = mcpEl ? mcpEl.textContent.trim() : '';
    if (!text) {
      const cfg = await pyApi.call('get_mcp_config');
      text = cfg?.snippet_json || '';
      if (mcpEl && text) mcpEl.textContent = text;
    }
    if (!text) {
      showToast(i18n.t('settings.mcp.toast_err'), 'error');
      return;
    }
    try {
      await window.copyTextToClipboard(text);
      showToast(i18n.t('settings.mcp.toast_copied'), 'success');
    } catch (_) {
      showToast(i18n.t('settings.mcp.toast_err'), 'error');
    }
  }

  async function chooseDataFolder() {
    const res = await pyApi.call('choose_data_folder');
    if (!res || res.status === 'cancelled') return;
    if (res.status !== 'ok') {
      showToast(res.message || i18n.t('settings.cloud.toast_err'), 'error');
      return;
    }
    let msg = i18n.t('settings.cloud.toast_unchanged');
    if (res.mode === 'copied') {
      msg = i18n.t('settings.cloud.toast_copied', { count: res.copied_files ?? 0 });
    } else if (res.mode === 'linked') {
      msg = i18n.t('settings.cloud.toast_linked');
    }
    showToast(msg, 'success');
    await load(true);
  }

  async function resetDataDir() {
    const res = await pyApi.call('reset_data_dir');
    if (res && res.status === 'ok') {
      showToast(i18n.t('settings.cloud.toast_reset'), 'info');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('settings.cloud.toast_err'), 'error');
    }
  }

  async function openDataFolder() {
    await pyApi.call('open_data_folder');
  }

  async function backupDataZip() {
    const res = await pyApi.call('backup_data_zip');
    if (!res || res.status === 'cancelled') return;
    if (res.status === 'ok') {
      const sizeStr = typeof i18n.formatFileSize === 'function'
        ? i18n.formatFileSize(res.size_bytes || 0)
        : `${Math.round((res.size_bytes || 0) / 1024)} KB`;
      showToast(
        i18n.t('settings.backup.toast_ok', { count: res.files_count ?? 0, size: sizeStr }),
        'success',
        4500,
        res.path ? { label: i18n.t('settings.backup.open_action'), onClick: () => revealPath(res.path) } : null
      );
    } else {
      showToast(res.message || i18n.t('settings.backup.toast_err'), 'error');
    }
  }

  async function clearToken() {
    const res = await pyApi.call('save_settings', { clear_todoist_token: true });
    if (res && res.status === 'ok') {
      showToast(i18n.t('settings.toast.token_cleared'), 'info');
      await load(true);
    } else {
      showToast(res?.message || i18n.t('settings.toast.token_err'), 'error');
    }
  }

  async function clearGeminiKey() {
    const res = await pyApi.call('save_settings', { clear_gemini_api_key: true });
    if (res && res.status === 'ok') {
      showToast(i18n.t('settings.ai.toast_cleared'), 'info');
      window.aiController?.syncStatus?.();
      await load(true);
    } else {
      showToast(res?.message || i18n.t('settings.toast.token_err'), 'error');
    }
  }

  async function testAiConnection() {
    const statusEl = document.getElementById('cfgAiTestStatus');
    const btn = document.getElementById('cfgTestAiBtn');
    const typedKey = (document.getElementById('cfgGeminiKey')?.value || '').trim();
    const model = document.getElementById('cfgGeminiModel')?.value || 'gemini-3.5-flash-lite';
    if (statusEl) {
      statusEl.textContent = i18n.t('settings.ai.testing');
      statusEl.style.color = 'var(--text-muted)';
    }
    if (btn) btn.disabled = true;
    const res = await pyApi.callFresh('test_ai_connection', typedKey, model);
    if (btn) btn.disabled = false;
    if (!statusEl) return;

    if (res && res.status === 'ok') {
      statusEl.textContent = i18n.t('settings.ai.test_ok', { model: res.model || model, count: res.available_count ?? 0 });
      statusEl.style.color = 'var(--color-success)';
    } else if (res && res.status === 'warning') {
      statusEl.textContent = i18n.t('settings.ai.test_warn', { model: res.model || model });
      statusEl.style.color = 'var(--color-warning)';
    } else {
      statusEl.textContent = res?.message || i18n.t('modal.ai.toast_err');
      statusEl.style.color = 'var(--color-danger)';
    }
  }

  return {
    load,
    open,
    revealPath,
    save,
    clearToken,
    clearGeminiKey,
    testAiConnection,
    chooseDataFolder,
    resetDataDir,
    openDataFolder,
    backupDataZip,
    copyMcpConfig
  };
})();
window.settingsController = settingsController;
