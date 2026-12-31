// Tier List Poster Search, Clipboard Paste & Drag-and-Drop Image Controller (web/js/media_images.js)

const mediaImages = (() => {
  let targetCtx = null; // { category, title, reloadFn, onPicked }
  let modalBound = false;
  let editModalBound = false;
  let globalClipboardBound = false;
  let lastPasteHandledAt = 0;
  let activeSearchSeq = 0;

  function hasImageTransfer(dt) {
    if (!dt) return false;
    const types = Array.from(dt.types || []);
    if (types.includes('Files')) return true;
    return types.includes('text/uri-list') || types.includes('text/html') || types.includes('text/plain');
  }

  function extractDroppedUrl(dt) {
    if (!dt) return '';
    const uri = (dt.getData('text/uri-list') || '').split(/\r?\n/).find((l) => l && !l.startsWith('#')) || '';
    if (/^https?:\/\//i.test(uri.trim())) return uri.trim();
    const html = dt.getData('text/html') || '';
    const imgMatch = html.match(/<img[^>]+src=["']([^"']+)["']/i);
    if (imgMatch && (/^https?:\/\//i.test(imgMatch[1]) || /^data:image\//i.test(imgMatch[1]))) {
      return imgMatch[1].trim();
    }
    const plain = (dt.getData('text/plain') || '').trim();
    return /^https?:\/\//i.test(plain) ? plain : '';
  }

  function findClipboardImageFile(dt) {
    if (!dt) return null;
    const direct = Array.from(dt.files || []).find(
      (f) => (f.type && f.type.startsWith('image/')) || /\.(png|jpe?g|webp|gif)$/i.test(f.name || '')
    );
    if (direct) return direct;
    for (const item of Array.from(dt.items || [])) {
      if (item.kind === 'file' && item.type && item.type.startsWith('image/')) {
        const f = item.getAsFile();
        if (f) return f;
      }
    }
    return null;
  }

  function saveDataTransferImage(cat, title, dt) {
    return new Promise((resolve) => {
      const imgFile = findClipboardImageFile(dt);
      if (imgFile) {
        const reader = new FileReader();
        reader.onload = async () => {
          const res = await pyApi.call('save_tierlist_image', cat, title, String(reader.result || ''), '', '');
          resolve(res);
        };
        reader.onerror = () => resolve({ status: 'error', message: i18n.t('common.err_save') });
        reader.readAsDataURL(imgFile);
        return;
      }
      const extUrl = extractDroppedUrl(dt);
      if (extUrl) {
        if (/^data:image\//i.test(extUrl)) {
          pyApi.call('save_tierlist_image', cat, title, extUrl, '', '').then(resolve);
        } else {
          pyApi.call('save_tierlist_image', cat, title, '', '', extUrl).then(resolve);
        }
        return;
      }
      resolve(null);
    });
  }

  async function handleCardImageDrop(cardEl, dt, reloadFn) {
    const cat = cardEl?.dataset?.mediaCat;
    const title = cardEl?.dataset?.mediaTitle;
    if (!cat || !title) return;
    showToast(i18n.t('modal.poster.downloading'), 'info');
    const saved = await saveDataTransferImage(cat, title, dt);
    if (!saved || saved.status !== 'ok') {
      showToast(saved?.message || i18n.t('common.err_save'), 'error');
      return;
    }
    const upd = await pyApi.call('update_media_item', cat, title, { image: saved.image });
    if (upd && upd.status === 'ok') {
      showToast(i18n.t('media.toast.image_attached', { title }), 'success');
      if (typeof reloadFn === 'function') await reloadFn();
    } else {
      showToast(upd?.message || i18n.t('common.err_save'), 'error');
    }
  }

  function updateEditPreview(refVal, resolvedSrc = '') {
    const imgEl = document.getElementById('editMediaImagePreview');
    const clearBtn = document.getElementById('editMediaImageClearBtn');
    const src = String(resolvedSrc || '').trim() || (/^https?:\/\//i.test(String(refVal || '').trim()) ? refVal.trim() : '');
    if (imgEl) {
      if (src) {
        imgEl.src = src;
        imgEl.hidden = false;
      } else {
        imgEl.removeAttribute('src');
        imgEl.hidden = true;
      }
    }
    if (clearBtn) clearBtn.hidden = !String(refVal || '').trim();
  }

  function getActivePasteTarget() {
    if (document.getElementById('posterSearchModal')?.classList.contains('open') && targetCtx) {
      return { kind: 'poster', category: targetCtx.category, title: targetCtx.title };
    }
    if (document.getElementById('editMediaModal')?.classList.contains('open')) {
      const cat = document.getElementById('editMediaCategory')?.value
        || document.getElementById('editMediaOrigCat')?.value
        || window.mediaController?.getCategories?.()?.[0]?.key
        || 'movies';
      const title = document.getElementById('editMediaTitle')?.value
        || document.getElementById('editMediaOrigTitle')?.value
        || 'item';
      return { kind: 'edit', category: cat, title };
    }
    return null;
  }

  async function applySavedResult(saved, kind = 'poster') {
    if (!saved || saved.status === 'cancelled') return;
    if (saved.status === 'empty') {
      showToast(saved.message || i18n.t('modal.poster.clipboard_empty'), 'info');
      return;
    }
    if (saved.status !== 'ok') {
      showToast(saved.message || i18n.t('common.err_save'), 'error');
      return;
    }

    if (kind === 'edit') {
      const imgInp = document.getElementById('editMediaImage');
      if (imgInp) imgInp.value = saved.image || '';
      updateEditPreview(saved.image, saved.image_src);
      showToast(i18n.t('modal.edit_media.image_saved'), 'success');
      return;
    }

    const ctx = targetCtx;
    if (!ctx) return;
    if (typeof ctx.onPicked === 'function') {
      ctx.onPicked(saved);
      closeModal('posterSearchModal');
      showToast(i18n.t('modal.edit_media.image_saved'), 'success');
      return;
    }

    const upd = await pyApi.call('update_media_item', ctx.category, ctx.title, { image: saved.image });
    if (upd && upd.status === 'ok') {
      closeModal('posterSearchModal');
      showToast(i18n.t('media.toast.image_attached', { title: ctx.title }), 'success');
      if (typeof ctx.reloadFn === 'function') await ctx.reloadFn();
    } else {
      showToast(upd?.message || i18n.t('common.err_save'), 'error');
    }
  }

  async function pasteFromSystemClipboard(kindHint = null, quietIfEmpty = false) {
    const tgt = getActivePasteTarget();
    if (!tgt) return false;
    const kind = kindHint || tgt.kind;
    const res = await pyApi.call('paste_tierlist_image', tgt.category, tgt.title);
    if (!res) return false;
    if (res.status === 'empty' && quietIfEmpty) return false;
    await applySavedResult(res, kind);
    return res.status === 'ok';
  }

  function bindGlobalClipboard() {
    if (globalClipboardBound) return;
    globalClipboardBound = true;

    document.addEventListener('paste', async (ev) => {
      const tgt = getActivePasteTarget();
      if (!tgt) return;
      lastPasteHandledAt = Date.now();

      const dt = ev.clipboardData;
      const imgFile = findClipboardImageFile(dt);
      const plainText = (dt?.getData('text/plain') || '').trim();
      const ae = document.activeElement;
      const isTextField = ae && ((ae.tagName === 'INPUT' && ae.type !== 'button' && ae.type !== 'submit') || ae.tagName === 'TEXTAREA');

      if (imgFile) {
        ev.preventDefault();
        const saved = await saveDataTransferImage(tgt.category, tgt.title, dt);
        await applySavedResult(saved, tgt.kind);
        return;
      }

      if (!plainText) {
        const htmlUrl = extractDroppedUrl(dt);
        if (htmlUrl) {
          ev.preventDefault();
          showToast(i18n.t('modal.poster.downloading'), 'info');
          const saved = await saveDataTransferImage(tgt.category, tgt.title, dt);
          await applySavedResult(saved, tgt.kind);
          return;
        }
        // WebView2 often omits bitmap DataTransfer when copying images from browsers: read OS clipboard directly
        ev.preventDefault();
        await pasteFromSystemClipboard(tgt.kind, false);
        return;
      }

      if ((tgt.kind === 'poster' || !isTextField) && /^https?:\/\//i.test(plainText)) {
        ev.preventDefault();
        showToast(i18n.t('modal.poster.downloading'), 'info');
        const saved = await pyApi.call('save_tierlist_image', tgt.category, tgt.title, '', '', plainText);
        await applySavedResult(saved, tgt.kind);
      }
    }, true);

    document.addEventListener('keydown', (ev) => {
      if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) return;
      if (ev.code !== 'KeyV' && String(ev.key || '').toLowerCase() !== 'v') return;
      const tgt = getActivePasteTarget();
      if (!tgt) return;

      const ae = document.activeElement;
      const isTextField = ae && ((ae.tagName === 'INPUT' && ae.type !== 'button' && ae.type !== 'submit') || ae.tagName === 'TEXTAREA');
      if (isTextField) return;

      setTimeout(() => {
        if (Date.now() - lastPasteHandledAt > 120) {
          pasteFromSystemClipboard(tgt.kind, true);
        }
      }, 60);
    }, true);
  }

  function bindEditModal() {
    bindGlobalClipboard();
    if (editModalBound) return;
    const imgInp = document.getElementById('editMediaImage');
    const rateInp = document.getElementById('editMediaRating');
    if (!imgInp) return;
    editModalBound = true;

    imgInp.addEventListener('input', () => updateEditPreview(imgInp.value));
    if (rateInp) {
      rateInp.addEventListener('input', () => {
        const stEl = document.getElementById('editMediaStatus');
        if (stEl && String(rateInp.value || '').trim() && (stEl.value === 'planned' || stEl.value === 'in_progress')) {
          stEl.value = 'completed';
        }
      });
    }
  }

  async function pickEditImage(defaultCatGetter) {
    const cat = document.getElementById('editMediaCategory')?.value || document.getElementById('editMediaOrigCat')?.value || defaultCatGetter();
    const title = document.getElementById('editMediaTitle')?.value || 'item';
    const res = await pyApi.call('save_tierlist_image', cat, title, '', '', '');
    if (!res || res.status === 'cancelled') return;
    if (res.status === 'ok') {
      const imgInp = document.getElementById('editMediaImage');
      if (imgInp) imgInp.value = res.image || '';
      updateEditPreview(res.image, res.image_src);
    } else {
      showToast(res?.message || i18n.t('common.err_save'), 'error');
    }
  }

  function clearEditImage() {
    const imgInp = document.getElementById('editMediaImage');
    if (imgInp) imgInp.value = '';
    updateEditPreview('', '');
  }

  function bindPosterModal() {
    bindGlobalClipboard();
    if (modalBound) return;
    const grid = document.getElementById('posterSearchGrid');
    if (!grid) return;
    modalBound = true;

    delegateActions(grid, {
      'pick-poster': async (btn) => {
        const url = btn.dataset.url;
        if (!url || !targetCtx) return;
        btn.disabled = true;
        showToast(i18n.t('modal.poster.downloading'), 'info');
        const saved = await pyApi.call('save_tierlist_image', targetCtx.category, targetCtx.title, '', '', url);
        btn.disabled = false;
        await applySavedResult(saved, 'poster');
      }
    });

    grid.addEventListener('error', (ev) => {
      if (ev.target && ev.target.tagName === 'IMG') {
        const card = ev.target.closest('.poster-pick-card');
        if (card) card.hidden = true;
      }
    }, true);
  }

  async function search() {
    bindPosterModal();
    const grid = document.getElementById('posterSearchGrid');
    const inp = document.getElementById('posterSearchInput');
    const btn = document.getElementById('posterSearchGoBtn');
    if (!grid || !inp || !targetCtx) return;

    const query = (inp.value || '').trim() || targetCtx.title;
    const seq = ++activeSearchSeq;
    if (btn) btn.disabled = true;
    grid.innerHTML = `<div class="poster-search-status">${escapeHtml(i18n.t('modal.poster.searching'))}</div>`;

    const res = await pyApi.call('search_tierlist_posters', query, targetCtx.category, 9);
    if (seq !== activeSearchSeq) return;
    if (btn) btn.disabled = false;

    const rows = Array.isArray(res?.results) ? res.results : [];
    if (!rows.length) {
      grid.innerHTML = `<div class="poster-search-status">${escapeHtml(i18n.t('modal.poster.empty'))}</div>`;
      return;
    }

    grid.innerHTML = rows.map((row) => `
      <button type="button" class="poster-pick-card" data-action="pick-poster" data-url="${escapeHtml(row.url)}" title="${escapeHtml(row.title)} (${escapeHtml(row.source)})">
        <img class="poster-pick-img" src="${escapeHtml(row.thumb_url || row.url)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">
        <div class="poster-pick-cap">${escapeHtml(row.source)} • ${escapeHtml(row.title)}</div>
      </button>`).join('');
  }

  async function pickFromDisk() {
    if (!targetCtx) return;
    const saved = await pyApi.call('save_tierlist_image', targetCtx.category, targetCtx.title, '', '', '');
    await applySavedResult(saved, 'poster');
  }

  function openSearch(item, { reloadFn = null, onPicked = null } = {}) {
    if (!item || !item.title) return;
    bindPosterModal();
    targetCtx = {
      category: item.category || 'movies',
      title: item.title,
      reloadFn,
      onPicked
    };
    const head = document.getElementById('posterSearchHeaderTitle');
    const catEl = document.getElementById('posterSearchCat');
    const titleEl = document.getElementById('posterSearchItemTitle');
    const inp = document.getElementById('posterSearchInput');
    if (head) head.textContent = i18n.t('modal.poster.title', { title: item.title });
    if (catEl) catEl.value = targetCtx.category;
    if (titleEl) titleEl.value = targetCtx.title;
    if (inp) {
      inp.value = item.title;
      setTimeout(() => inp.focus(), 20);
    }
    openModal('posterSearchModal');
    search();
  }

  onDOMReady(bindGlobalClipboard);

  return {
    hasImageTransfer,
    handleCardImageDrop,
    updateEditPreview,
    bindEditModal,
    pickEditImage,
    clearEditImage,
    pasteFromSystemClipboard,
    openSearch,
    search,
    pickFromDisk
  };
})();
window.mediaImages = mediaImages;
