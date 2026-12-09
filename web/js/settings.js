// Settings Tab Controller (web/js/settings.js)

const settingsController = (() => {
  async function load(force = false) {
    const cfg = force ? await pyApi.callFresh('get_settings') : await pyApi.call('get_settings');
    if (!cfg) return;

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
      tokEl.placeholder = cfg.has_todoist_token
        ? '•••••••• (сохранён в Windows Credential Manager)'
        : 'Токен из Todoist Settings → Integrations';
    }
    const clearBtn = document.getElementById('cfgClearTokenBtn');
    if (clearBtn) clearBtn.style.display = cfg.has_todoist_token ? 'inline-flex' : 'none';

    const theme = cfg.theme === 'dark' ? 'dark' : 'light';
    document.getElementById('cfgThemeLightBtn')?.classList.toggle('active', theme === 'light');
    document.getElementById('cfgThemeDarkBtn')?.classList.toggle('active', theme === 'dark');

    const badge = document.getElementById('cfgSyncConnBadge');
    if (badge) {
      const enabled = Boolean(cfg.todoist_sync_enabled && cfg.has_todoist_token);
      badge.textContent = enabled ? '● Активна' : (cfg.has_todoist_token ? '● На паузе' : '● Нет токена');
      badge.style.color = enabled ? 'var(--color-success)' : 'var(--text-muted)';
    }

    await renderPathsStatus(cfg.paths || {});
  }

  function open() {
    window.router.navigateTo('settings');
  }

  async function renderPathsStatus(paths) {
    const el = document.getElementById('cfgPathsList');
    if (!el) return;
    const statusRes = await pyApi.call('check_paths_status', paths);
    const files = statusRes?.files || {};
    const labels = {
      tasks_md: 'Задачи (tasks.md)',
      archive_md: 'Архив задач (archive.md)',
      media_md: 'Активное медиа (media.md)',
      media_archive_md: 'Архив медиа (media_archive.md)'
    };

    delegateActions(el, {
      'reveal-path': (btn) => revealPath(btn.dataset.key)
    });
    el.innerHTML = Object.keys(labels).map((key) => {
      const info = files[key] || { exists: false, size_str: '—', path: paths[key] || '' };
      const badgeColor = info.exists ? 'var(--color-success)' : 'var(--color-danger)';
      return `
        <div class="task-row" style="padding:8px 11px;">
          <div class="task-main">
            <div style="font-size:12.5px; font-weight:600;">${labels[key]}</div>
            <div class="card-meta" style="font-family:var(--font-mono); font-size:11px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${escapeHtml(info.path)}">${escapeHtml(info.path)}</div>
          </div>
          <span class="tag tag-muted" style="color:${badgeColor};">${escapeHtml(info.size_str)}</span>
          <button type="button" class="btn btn-sm" data-action="reveal-path" data-key="${escapeHtml(key)}">Папка</button>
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
      todoist_token: (document.getElementById('cfgTodoistToken').value || '').trim()
    };

    const res = await pyApi.call('save_settings', payload);
    if (res && res.status === 'ok') {
      appController.applyScale(scale);
      showToast('Настройки сохранены', 'success');
      await load(true);
    } else {
      showToast(res?.message || 'Ошибка сохранения настроек', 'error');
    }
  }

  async function clearToken() {
    const res = await pyApi.call('save_settings', { clear_todoist_token: true });
    if (res && res.status === 'ok') {
      showToast('Токен Todoist удалён', 'info');
      await load(true);
    } else {
      showToast(res?.message || 'Ошибка удаления токена', 'error');
    }
  }

  return { load, open, revealPath, save, clearToken };
})();
window.settingsController = settingsController;
