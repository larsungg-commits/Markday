// Voice & Text AI Assistant Overlay Controller (web/js/ai_assistant.js)

const aiController = (() => {
  let isRecording = false;
  let recordBackend = 'none';
  let isBusy = false;
  let hasKey = true;
  let maxDurationSec = 30;
  let vadEnabled = true;
  let preferredMicLabel = '';
  let backendInputDevices = [];
  let heardSpeech = false;
  let activeMicLabel = '';
  let recordTimer = null;
  let startedAtMs = 0;
  let currentPlan = null;
  let selectedActionIds = new Set();
  let controlsBound = false;

  function isModalOpen() {
    return Boolean(document.getElementById('aiAssistantModal')?.classList.contains('open'));
  }

  function formatSec(sec) {
    const s = Math.max(0, Math.floor(sec));
    const mm = String(Math.floor(s / 60)).padStart(2, '0');
    const ss = String(s % 60).padStart(2, '0');
    return `${mm}:${ss}`;
  }

  function resetEqBars() {
    const card = document.getElementById('aiCaptureCard');
    const box = document.getElementById('aiEqBars');
    if (card) card.classList.remove('is-speech');
    if (!box) return;
    for (const bar of box.children) {
      bar.style.height = '4px';
    }
  }

  function renderEqBars(bars, speechDetected) {
    const card = document.getElementById('aiCaptureCard');
    const box = document.getElementById('aiEqBars');
    if (card) card.classList.toggle('is-speech', Boolean(speechDetected));
    if (!box || !Array.isArray(bars)) return;
    const count = Math.min(box.children.length, bars.length);
    for (let i = 0; i < count; i += 1) {
      const level = Math.max(0, Math.min(1, Number(bars[i]) || 0));
      box.children[i].style.height = `${Math.round(4 + level * 22)}px`;
    }
  }

  function updateVadChip() {
    const btn = document.getElementById('aiVadToggleBtn');
    if (!btn) return;
    btn.classList.toggle('active', vadEnabled);
    btn.textContent = i18n.t(vadEnabled ? 'modal.ai.vad_on' : 'modal.ai.vad_off');
    btn.title = i18n.t('modal.ai.vad_title');
    btn.disabled = isRecording || isBusy;
  }

  function updateSidebarButtonState() {
    const btn = document.getElementById('sidebarAiBtn');
    const lbl = document.getElementById('sidebarAiLabel');
    if (btn) btn.classList.toggle('is-recording', isRecording);
    if (lbl) lbl.textContent = i18n.t(isRecording ? 'sidebar.ai_recording' : 'sidebar.ai');
  }

  function updateCaptureUI(elapsedOverride = null) {
    const card = document.getElementById('aiCaptureCard');
    const btn = document.getElementById('aiRecordBtn');
    const btnLbl = document.getElementById('aiRecordBtnLabel');
    const timerEl = document.getElementById('aiRecordTimer');
    const statusEl = document.getElementById('aiRecordStatus');
    const micSel = document.getElementById('aiModalMicSelect');

    if (card) {
      card.classList.toggle('is-recording', isRecording);
      card.classList.toggle('is-speech', isRecording && heardSpeech);
    }
    if (btn) {
      btn.classList.toggle('is-recording', isRecording);
      btn.disabled = isBusy || !hasKey;
    }
    if (micSel) micSel.disabled = isRecording || isBusy;
    if (btnLbl) btnLbl.textContent = i18n.t(isRecording ? 'modal.ai.mic_stop' : 'modal.ai.mic_start');
    if (timerEl) {
      const elapsed = elapsedOverride != null ? elapsedOverride : (isRecording ? (Date.now() - startedAtMs) / 1000 : 0);
      timerEl.textContent = `${formatSec(elapsed)} / ${formatSec(maxDurationSec)}`;
    }
    if (statusEl) {
      if (!isRecording) {
        statusEl.textContent = hasKey ? i18n.t('modal.ai.hint_idle') : i18n.t('modal.ai.setup_hint');
      } else if (heardSpeech) {
        statusEl.textContent = i18n.t('modal.ai.hint_speech');
      } else {
        const micLabel = activeMicLabel || preferredMicLabel || i18n.t('modal.ai.mic_auto');
        statusEl.textContent = i18n.t('modal.ai.hint_recording', { mic: micLabel, max: Math.round(maxDurationSec) });
      }
    }
    if (!isRecording) resetEqBars();
    updateVadChip();
    updateSidebarButtonState();
  }

  function setBusy(busy, loadingKey = 'modal.ai.loading_text') {
    isBusy = busy;
    const loadingBox = document.getElementById('aiLoadingBox');
    const loadingTxt = document.getElementById('aiLoadingText');
    const runBtn = document.getElementById('aiRunTextBtn');
    const recBtn = document.getElementById('aiRecordBtn');
    const micSel = document.getElementById('aiModalMicSelect');
    if (loadingBox) loadingBox.hidden = !busy;
    if (loadingTxt && busy) loadingTxt.textContent = i18n.t(loadingKey);
    if (runBtn) runBtn.disabled = busy;
    if (recBtn) recBtn.disabled = busy || !hasKey;
    if (micSel) micSel.disabled = busy || isRecording;
    updateVadChip();
  }

  function clearTimer() {
    if (recordTimer) {
      clearInterval(recordTimer);
      recordTimer = null;
    }
  }

  function resetPlanState() {
    currentPlan = null;
    selectedActionIds = new Set();
    const resBox = document.getElementById('aiResultBox');
    const confirmBtn = document.getElementById('aiConfirmBtn');
    const runBtn = document.getElementById('aiRunTextBtn');
    if (resBox) resBox.innerHTML = '';
    if (confirmBtn) confirmBtn.hidden = true;
    if (runBtn) runBtn.textContent = i18n.t('modal.ai.parse_btn');
  }

  function updateConfirmButton() {
    const confirmBtn = document.getElementById('aiConfirmBtn');
    if (!confirmBtn) return;
    if (!currentPlan || currentPlan.mode !== 'confirm') {
      confirmBtn.hidden = true;
      return;
    }
    const cnt = selectedActionIds.size;
    confirmBtn.hidden = false;
    confirmBtn.disabled = isBusy || cnt === 0;
    confirmBtn.textContent = cnt > 0
      ? i18n.t('modal.ai.confirm_btn', { count: cnt })
      : i18n.t('modal.ai.confirm_btn_empty');
  }

  async function syncMicSelector() {
    const sel = document.getElementById('aiModalMicSelect');
    if (!sel) return;
    const devs = window.aiAudio?.listInputDevices
      ? await window.aiAudio.listInputDevices(backendInputDevices)
      : backendInputDevices;
    window.aiAudio?.populateMicSelect?.(sel, devs, preferredMicLabel, {
      autoLabel: i18n.t('modal.ai.mic_auto'),
      virtualTag: i18n.t('modal.ai.mic_virtual')
    });
  }

  async function syncStatus() {
    try {
      const st = await pyApi.callFresh('get_ai_status');
      if (!st || st.status !== 'ok') return;
      hasKey = Boolean(st.has_key);
      maxDurationSec = Number(st.max_duration_sec || 30);
      preferredMicLabel = String(st.ai_mic_label || '').trim();
      vadEnabled = st.ai_vad_enabled !== false;
      backendInputDevices = Array.isArray(st.input_devices) ? st.input_devices : [];
      const badge = document.getElementById('aiModalModelBadge');
      const alertEl = document.getElementById('aiSetupAlert');
      if (badge && st.model) badge.textContent = st.model;
      if (alertEl) alertEl.hidden = hasKey;
      await syncMicSelector();
      updateCaptureUI();
    } catch {}
  }

  function bindControls() {
    if (controlsBound) return;
    const inp = document.getElementById('aiCommandInput');
    const micSel = document.getElementById('aiModalMicSelect');
    if (!inp) return;
    controlsBound = true;
    inp.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey) && currentPlan?.mode === 'confirm' && selectedActionIds.size > 0) {
        ev.preventDefault();
        confirm();
        return;
      }
      if (ev.key === 'Enter' && !ev.shiftKey) {
        ev.preventDefault();
        analyzeTypedText();
      }
    });
    if (micSel) {
      micSel.addEventListener('change', async () => {
        preferredMicLabel = String(micSel.value || '').trim();
        await pyApi.call('save_settings', { ai_mic_label: preferredMicLabel });
        pyApi.invalidate();
      });
    }
  }

  async function toggleVad() {
    if (isBusy || isRecording) return;
    vadEnabled = !vadEnabled;
    updateVadChip();
    await pyApi.call('save_settings', { ai_vad_enabled: vadEnabled });
    pyApi.invalidate();
  }

  async function open(autoRecord = false) {
    bindControls();
    resetPlanState();
    const inp = document.getElementById('aiCommandInput');
    if (inp) inp.value = '';
    setBusy(false);
    isRecording = false;
    recordBackend = 'none';
    heardSpeech = false;
    activeMicLabel = '';
    updateCaptureUI();
    openModal('aiAssistantModal');
    await syncStatus();
    if (!isModalOpen()) return;
    if (autoRecord && hasKey) {
      await startRecording();
    } else if (inp) {
      setTimeout(() => inp.focus(), 60);
    }
  }

  async function discardPendingPlan() {
    if (currentPlan?.plan_id) {
      const pid = currentPlan.plan_id;
      currentPlan = null;
      try {
        await pyApi.call('reject_ai_plan', pid);
      } catch {}
    }
  }

  async function startRecording() {
    if (isBusy || isRecording) return;
    if (!hasKey) {
      renderErrorResult(i18n.t('modal.ai.setup_hint'), 'missing_key');
      return;
    }
    await discardPendingPlan();
    resetPlanState();
    clearTimer();

    if (window.aiAudio?.start) {
      const waRes = await window.aiAudio.start({
        preferredLabel: preferredMicLabel,
        fallbackDevices: backendInputDevices,
        vadEnabled,
        maxDurationSec,
        onLevel: (bars, _rms, elapsedSec, speechNow) => {
          if (!isRecording || recordBackend !== 'webaudio') return;
          heardSpeech = Boolean(speechNow);
          updateCaptureUI(elapsedSec);
          renderEqBars(bars, speechNow);
        },
        onVadStop: () => {
          if (isRecording && !isBusy) stopAndPlan();
        }
      });

      if (waRes && waRes.ok) {
        isRecording = true;
        recordBackend = 'webaudio';
        heardSpeech = false;
        activeMicLabel = waRes.deviceLabel || preferredMicLabel || i18n.t('modal.ai.mic_auto');
        startedAtMs = Date.now();
        updateCaptureUI(0);
        syncMicSelector();
        return;
      }
      if (waRes && !waRes.fallbackNeeded) {
        renderErrorResult(waRes.reason || i18n.t('modal.ai.mic_none'), 'mic_error');
        return;
      }
    }

    const res = await pyApi.call('start_voice_recording', preferredMicLabel);
    if (res && res.status === 'recording') {
      maxDurationSec = Number(res.max_duration_sec || maxDurationSec || 30);
      isRecording = true;
      recordBackend = 'python';
      heardSpeech = false;
      activeMicLabel = preferredMicLabel || i18n.t('modal.ai.mic_auto');
      startedAtMs = Date.now();
      updateCaptureUI(0);
      recordTimer = setInterval(() => {
        updateCaptureUI();
        if ((Date.now() - startedAtMs) / 1000 >= maxDurationSec + 0.4) {
          stopAndPlan();
        }
      }, 200);
      return;
    }
    renderErrorResult(res?.message || i18n.t('modal.ai.mic_none'), res?.code || '');
  }

  async function stopAndPlan() {
    if (!isRecording || isBusy) return;
    const backend = recordBackend;
    clearTimer();
    isRecording = false;
    recordBackend = 'none';
    heardSpeech = false;
    activeMicLabel = '';
    updateCaptureUI();
    setBusy(true, 'modal.ai.loading_voice');

    let res = null;
    try {
      if (backend === 'webaudio' && window.aiAudio?.stopAndGetWavBase64) {
        const wavB64 = await window.aiAudio.stopAndGetWavBase64();
        res = await pyApi.call('plan_ai_audio_wav', wavB64 || '', i18n.getLang());
      } else {
        res = await pyApi.call('stop_voice_and_plan', i18n.getLang());
      }
    } finally {
      setBusy(false);
    }

    if (!isModalOpen()) {
      if (res?.plan_id) pyApi.call('reject_ai_plan', res.plan_id);
      return;
    }
    renderPlanResult(res);
  }

  async function toggleRecording() {
    if (isBusy) return;
    if (isRecording) await stopAndPlan();
    else await startRecording();
  }

  async function handleHotkey() {
    if (isBusy) return;
    if (!isModalOpen()) {
      await open(true);
      return;
    }
    if (isRecording) {
      await stopAndPlan();
      return;
    }
    if (!hasKey) {
      document.querySelector('#aiSetupAlert button')?.focus();
      return;
    }
    await startRecording();
  }

  async function analyzeTypedText() {
    if (isBusy || isRecording) return;
    const inp = document.getElementById('aiCommandInput');
    const txt = (inp?.value || '').trim();
    if (!txt) {
      inp?.focus();
      return;
    }
    await discardPendingPlan();
    resetPlanState();
    setBusy(true, 'modal.ai.loading_text');
    let res = null;
    try {
      res = await pyApi.call('plan_ai_text', txt, i18n.getLang());
    } finally {
      setBusy(false);
    }
    if (!isModalOpen()) {
      if (res?.plan_id) pyApi.call('reject_ai_plan', res.plan_id);
      return;
    }
    renderPlanResult(res);
  }

  function ensureResultDelegation(resBox) {
    delegateActions(resBox, {
      'ai-go-settings': () => goToSettings(),
      'toggle-ai-action': (el) => {
        const aid = el.dataset.id;
        if (!aid || el.dataset.valid !== '1') return;
        if (selectedActionIds.has(aid)) selectedActionIds.delete(aid);
        else selectedActionIds.add(aid);
        const checked = selectedActionIds.has(aid);
        el.classList.toggle('is-unchecked', !checked);
        const cb = el.querySelector('input[type="checkbox"]');
        if (cb) cb.checked = checked;
        updateConfirmButton();
      }
    });
  }

  function renderErrorResult(message, code = '') {
    const resBox = document.getElementById('aiResultBox');
    if (!resBox) return;
    ensureResultDelegation(resBox);
    const needsKey = code === 'missing_key' || code === 'invalid_key';
    const settingsBtn = needsKey
      ? `<div style="margin-top:8px;"><button type="button" class="btn btn-sm btn-primary" data-action="ai-go-settings">${escapeHtml(i18n.t('modal.ai.open_settings'))}</button></div>`
      : '';
    resBox.innerHTML = `<div class="ai-answer-card is-error">${escapeHtml(message)}${settingsBtn}</div>`;
    updateConfirmButton();
  }

  function renderPlanResult(res) {
    const resBox = document.getElementById('aiResultBox');
    const inp = document.getElementById('aiCommandInput');
    const runBtn = document.getElementById('aiRunTextBtn');
    if (!resBox) return;
    if (inp && res?.transcript) inp.value = res.transcript;

    if (!res || res.status !== 'ok') {
      renderErrorResult(res?.message || i18n.t('modal.ai.toast_err'), res?.code || '');
      return;
    }
    if (runBtn) runBtn.textContent = i18n.t('modal.ai.reparse_btn');

    if (res.mode !== 'confirm') {
      const titleKey = res.mode === 'answer' ? 'modal.ai.answer_title' : 'modal.ai.clarify_title';
      resBox.innerHTML = `
        <div class="ai-preview-head" style="margin-bottom:6px;">
          <span>${escapeHtml(i18n.t(titleKey))}</span>
        </div>
        <div class="ai-answer-card">${escapeHtml(res.answer || res.summary || '')}</div>`;
      currentPlan = null;
      selectedActionIds = new Set();
      updateConfirmButton();
      return;
    }

    currentPlan = res;
    const actions = Array.isArray(res.actions) ? res.actions : [];
    selectedActionIds = new Set(actions.filter((a) => a.valid).map((a) => a.action_id));
    ensureResultDelegation(resBox);

    const cardsHtml = actions.map((a) => {
      const valid = Boolean(a.valid);
      const checked = valid && selectedActionIds.has(a.action_id);
      const cls = ['ai-action-card'];
      if (a.destructive) cls.push('is-destructive');
      if (!valid) cls.push('is-invalid');
      else if (!checked) cls.push('is-unchecked');
      const warnHtml = a.warning ? `<div class="ai-action-warn">${escapeHtml(a.warning)}</div>` : '';
      const dangerBadge = a.destructive
        ? `<span class="tag" style="background:var(--color-danger); color:#FFFFFF;">${escapeHtml(i18n.t('modal.ai.badge_destructive'))}</span>`
        : '';
      return `
        <div class="${cls.join(' ')}" data-action="toggle-ai-action" data-id="${escapeHtml(a.action_id)}" data-valid="${valid ? '1' : '0'}">
          <input type="checkbox" style="margin-top:2px; pointer-events:none;" tabindex="-1" ${checked ? 'checked' : ''} ${valid ? '' : 'disabled'}>
          <div class="ai-action-main">
            <div class="ai-action-title-row">
              <span class="ai-action-title">${escapeHtml(a.label || a.type)}</span>
              ${dangerBadge}
            </div>
            ${a.detail ? `<div class="ai-action-detail">${escapeHtml(a.detail)}</div>` : ''}
            ${warnHtml}
          </div>
        </div>`;
    }).join('');

    resBox.innerHTML = `
      <div class="ai-preview-head" style="margin-bottom:6px;">
        <span>${escapeHtml(i18n.t('modal.ai.preview_title'))}</span>
      </div>
      ${res.summary ? `<div class="ai-preview-summary" style="margin-bottom:8px;">${escapeHtml(res.summary)}</div>` : ''}
      <div class="ai-action-list">${cardsHtml}</div>`;

    updateConfirmButton();
  }

  async function refreshViewsAfterMutation(targets = []) {
    pyApi.invalidate();
    if (Array.isArray(targets) && targets.includes('tierlists') && window.mediaController?.syncTierlists) {
      try {
        const tl = await pyApi.callFresh('get_tierlists');
        if (Array.isArray(tl)) window.mediaController.syncTierlists(tl);
      } catch {}
    }
    if (window.appController) {
      appController.refreshSidebarStats();
      appController.reloadActivePage();
    }
  }

  async function undoLast(undoId) {
    if (!undoId) return;
    const res = await pyApi.call('undo_ai_actions', undoId);
    if (res && res.status === 'ok') {
      await refreshViewsAfterMutation(res.refresh_targets || []);
      showToast(i18n.t('modal.ai.undo_ok', { count: res.reverted_count ?? 0 }), 'info');
    } else {
      showToast(res?.message || i18n.t('modal.ai.undo_err'), 'error');
    }
  }

  async function confirm() {
    if (!currentPlan?.plan_id || isBusy || selectedActionIds.size === 0) return;
    const planId = currentPlan.plan_id;
    const chosen = [...selectedActionIds];
    const btn = document.getElementById('aiConfirmBtn');
    isBusy = true;
    if (btn) {
      btn.disabled = true;
      btn.textContent = i18n.t('modal.ai.applying');
    }
    let res = null;
    try {
      res = await pyApi.call('confirm_ai_actions', planId, chosen);
    } finally {
      isBusy = false;
    }

    if (res && (res.status === 'ok' || res.status === 'partial')) {
      currentPlan = null;
      selectedActionIds = new Set();
      await refreshViewsAfterMutation(res.refresh_targets || []);
      const msg = res.status === 'ok'
        ? i18n.t('modal.ai.toast_applied', { count: res.applied_count ?? chosen.length })
        : i18n.t('modal.ai.toast_partial', { ok: res.applied_count ?? 0, err: res.failed_count ?? 0 });
      const undoId = String(res.undo_id || '').trim();
      showToast(
        msg,
        res.status === 'ok' ? 'success' : 'info',
        undoId ? 5200 : 3500,
        undoId ? { label: i18n.t('common.undo'), onClick: () => undoLast(undoId) } : null
      );
      await close();
      return;
    }

    renderErrorResult(res?.message || i18n.t('modal.ai.toast_err'), res?.code || '');
  }

  function handleEnterKey() {
    if (!isModalOpen() || isBusy || isRecording) return;
    if (currentPlan?.mode === 'confirm' && selectedActionIds.size > 0) {
      confirm();
    }
  }

  function goToSettings() {
    close();
    window.router?.navigateTo('settings');
  }

  async function close() {
    clearTimer();
    const wasBackend = recordBackend;
    isRecording = false;
    recordBackend = 'none';
    heardSpeech = false;
    activeMicLabel = '';
    closeModal('aiAssistantModal');
    updateCaptureUI();
    if (wasBackend === 'webaudio' && window.aiAudio?.cancel) {
      try { await window.aiAudio.cancel(); } catch {}
    } else if (wasBackend === 'python') {
      try { await pyApi.call('cancel_voice_recording'); } catch {}
    }
    await discardPendingPlan();
    isBusy = false;
    updateSidebarButtonState();
  }

  return {
    open,
    close,
    toggleRecording,
    toggleVad,
    analyzeTypedText,
    confirm,
    undoLast,
    handleHotkey,
    handleEnterKey,
    syncStatus,
    goToSettings,
    isModalOpen
  };
})();

window.aiController = aiController;
