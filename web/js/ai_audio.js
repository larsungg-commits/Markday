// Web Audio API Microphone Capture, Noise Suppression/AGC, Live Equalizer & VAD (web/js/ai_audio.js)

const aiAudio = (() => {
  const TARGET_RATE = 16000;
  const VIRTUAL_RE = /iriun|droidcam|manycam|vb-audio|virtual|stereo\s*mix|стерео\s*микшер/i;
  const BAR_COUNT = 14;

  let activeSession = null;

  function isVirtualMic(label) {
    return VIRTUAL_RE.test(String(label || ''));
  }

  async function listInputDevices(fallbackList = []) {
    const out = [];
    const seen = new Set();
    try {
      if (navigator.mediaDevices && typeof navigator.mediaDevices.enumerateDevices === 'function') {
        const devs = await navigator.mediaDevices.enumerateDevices();
        for (const d of devs) {
          if (d.kind !== 'audioinput') continue;
          const lbl = String(d.label || '').trim();
          if (!lbl) continue;
          const key = lbl.toLowerCase();
          if (seen.has(key)) continue;
          seen.add(key);
          out.push({
            deviceId: d.deviceId || '',
            label: lbl,
            isVirtual: isVirtualMic(lbl)
          });
        }
      }
    } catch {}

    if (out.length) return out;
    return (Array.isArray(fallbackList) ? fallbackList : []).map((d) => ({
      deviceId: '',
      label: String(d.name || '').trim(),
      isVirtual: Boolean(d.is_virtual) || isVirtualMic(d.name)
    })).filter((d) => d.label);
  }

  function pickPreferredDevice(devices, savedLabel = '') {
    if (!Array.isArray(devices) || !devices.length) return null;
    const saved = String(savedLabel || '').trim().toLowerCase();
    if (saved) {
      const exact = devices.find((d) => d.label.toLowerCase() === saved);
      if (exact) return exact;
      const partial = devices.find((d) => d.label.toLowerCase().includes(saved) || saved.includes(d.label.toLowerCase()));
      if (partial) return partial;
    }
    return devices.find((d) => !d.isVirtual) || devices[0];
  }

  function populateMicSelect(selectEl, devices = [], savedLabel = '', { autoLabel = 'Mic: Default', virtualTag = '(virtual)' } = {}) {
    if (!selectEl) return '';
    selectEl.innerHTML = '';
    const autoOpt = document.createElement('option');
    autoOpt.value = '';
    autoOpt.textContent = autoLabel;
    selectEl.appendChild(autoOpt);

    const seen = new Set();
    for (const dev of Array.isArray(devices) ? devices : []) {
      const lbl = String(dev?.label || dev?.name || '').trim();
      if (!lbl || seen.has(lbl.toLowerCase())) continue;
      seen.add(lbl.toLowerCase());
      const opt = document.createElement('option');
      opt.value = lbl;
      const virt = Boolean(dev?.isVirtual || dev?.is_virtual || isVirtualMic(lbl));
      opt.textContent = virt ? `${lbl} ${virtualTag}` : lbl;
      selectEl.appendChild(opt);
    }

    const saved = String(savedLabel || '').trim();
    if (saved && ![...selectEl.options].some((o) => o.value === saved)) {
      const customOpt = document.createElement('option');
      customOpt.value = saved;
      customOpt.textContent = saved;
      selectEl.appendChild(customOpt);
    }
    selectEl.value = saved;
    return selectEl.value;
  }

  function downsampleBuffer(floatSamples, srcRate, dstRate) {
    if (srcRate === dstRate) return floatSamples;
    const ratio = srcRate / dstRate;
    const outLen = Math.max(1, Math.round(floatSamples.length / ratio));
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i += 1) {
      const srcPos = i * ratio;
      const idx = Math.floor(srcPos);
      const frac = srcPos - idx;
      const s0 = floatSamples[Math.min(idx, floatSamples.length - 1)];
      const s1 = floatSamples[Math.min(idx + 1, floatSamples.length - 1)];
      out[i] = s0 + (s1 - s0) * frac;
    }
    return out;
  }

  function encodePcmWavBase64(chunks, srcRate) {
    let totalLen = 0;
    for (const c of chunks) totalLen += c.length;
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const c of chunks) {
      merged.set(c, offset);
      offset += c.length;
    }
    const pcm = downsampleBuffer(merged, srcRate, TARGET_RATE);
    const buf = new ArrayBuffer(44 + pcm.length * 2);
    const view = new DataView(buf);

    const writeAscii = (pos, str) => {
      for (let i = 0; i < str.length; i += 1) view.setUint8(pos + i, str.charCodeAt(i));
    };
    writeAscii(0, 'RIFF');
    view.setUint32(4, 36 + pcm.length * 2, true);
    writeAscii(8, 'WAVE');
    writeAscii(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, TARGET_RATE, true);
    view.setUint32(28, TARGET_RATE * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeAscii(36, 'data');
    view.setUint32(40, pcm.length * 2, true);

    let bytePos = 44;
    for (let i = 0; i < pcm.length; i += 1) {
      const clamped = Math.max(-1, Math.min(1, pcm[i]));
      view.setInt16(bytePos, clamped < 0 ? clamped * 0x8000 : clamped * 0x7FFF, true);
      bytePos += 2;
    }

    const bytes = new Uint8Array(buf);
    let binary = '';
    const step = 0x8000;
    for (let i = 0; i < bytes.length; i += step) {
      binary += String.fromCharCode(...bytes.subarray(i, i + step));
    }
    return btoa(binary);
  }

  async function cleanupSession(sess) {
    if (!sess) return;
    if (sess.meterTimer) clearInterval(sess.meterTimer);
    try { sess.processor?.disconnect(); } catch {}
    try { sess.analyser?.disconnect(); } catch {}
    try { sess.source?.disconnect(); } catch {}
    try { sess.zeroGain?.disconnect(); } catch {}
    try {
      sess.stream?.getTracks?.().forEach((t) => t.stop());
    } catch {}
    try {
      if (sess.ctx && sess.ctx.state !== 'closed') await sess.ctx.close();
    } catch {}
  }

  async function start({
    preferredLabel = '',
    fallbackDevices = [],
    vadEnabled = true,
    maxDurationSec = 30,
    onLevel = null,
    onVadStop = null,
  } = {}) {
    if (activeSession) return { ok: false, reason: 'already_recording' };
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      return { ok: false, fallbackNeeded: true, reason: 'unsupported' };
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) {
      return { ok: false, fallbackNeeded: true, reason: 'no_audiocontext' };
    }

    try {
      const known = await listInputDevices(fallbackDevices);
      const chosen = pickPreferredDevice(known, preferredLabel);
      const audioConstraints = {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1
      };
      if (chosen?.deviceId) {
        audioConstraints.deviceId = { ideal: chosen.deviceId };
      }

      let stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints });
      let activeTrack = stream.getAudioTracks()[0];
      let resolvedLabel = String(activeTrack?.label || chosen?.label || '').trim();

      // After first getUserMedia unlocks device labels, re-select if OS defaulted to a virtual/wrong mic
      if (!chosen?.deviceId) {
        const refreshed = await listInputDevices(fallbackDevices);
        const better = pickPreferredDevice(refreshed, preferredLabel);
        if (better?.deviceId && better.label.toLowerCase() !== resolvedLabel.toLowerCase()) {
          try {
            const reacquired = await navigator.mediaDevices.getUserMedia({
              audio: { ...audioConstraints, deviceId: { exact: better.deviceId } }
            });
            stream.getTracks().forEach((t) => t.stop());
            stream = reacquired;
            activeTrack = stream.getAudioTracks()[0];
            resolvedLabel = String(activeTrack?.label || better.label || '').trim();
          } catch {}
        }
      }

      const ctx = new AudioCtx();
      if (ctx.state === 'suspended') {
        await ctx.resume();
      }
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 64;
      analyser.smoothingTimeConstant = 0.68;

      const processor = ctx.createScriptProcessor(2048, 1, 1);
      const zeroGain = ctx.createGain();
      zeroGain.gain.value = 0;

      const chunks = [];
      processor.onaudioprocess = (ev) => {
        if (!activeSession || activeSession.stopped) return;
        const ch0 = ev.inputBuffer.getChannelData(0);
        chunks.push(new Float32Array(ch0));
      };

      source.connect(analyser);
      analyser.connect(processor);
      processor.connect(zeroGain);
      zeroGain.connect(ctx.destination);

      const startedAt = Date.now();
      const freqBins = new Uint8Array(analyser.frequencyBinCount);
      const timeBins = new Uint8Array(analyser.fftSize);

      const sess = {
        stream,
        ctx,
        source,
        analyser,
        processor,
        zeroGain,
        chunks,
        sampleRate: ctx.sampleRate || 48000,
        startedAt,
        heardSpeech: false,
        lastSpeechAt: startedAt,
        vadTriggered: false,
        stopped: false,
        deviceLabel: resolvedLabel,
        meterTimer: null
      };
      activeSession = sess;

      sess.meterTimer = setInterval(() => {
        if (sess.stopped) return;
        const now = Date.now();
        const elapsedSec = (now - sess.startedAt) / 1000;
        analyser.getByteFrequencyData(freqBins);
        analyser.getByteTimeDomainData(timeBins);

        let sumSq = 0;
        for (let i = 0; i < timeBins.length; i += 1) {
          const norm = (timeBins[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / timeBins.length);

        const bars = [];
        const usableBins = Math.min(freqBins.length, 28);
        for (let b = 0; b < BAR_COUNT; b += 1) {
          const binIdx = Math.min(usableBins - 1, Math.floor((b * usableBins) / BAR_COUNT));
          bars.push(Math.max(0.08, Math.min(1, freqBins[binIdx] / 210)));
        }

        if (elapsedSec >= 0.38 && rms >= 0.018) {
          sess.heardSpeech = true;
          sess.lastSpeechAt = now;
        }

        if (typeof onLevel === 'function') {
          onLevel(bars, rms, elapsedSec, sess.heardSpeech);
        }

        if (vadEnabled && sess.heardSpeech && !sess.vadTriggered && elapsedSec >= 1.25 && (now - sess.lastSpeechAt) >= 1450) {
          sess.vadTriggered = true;
          if (typeof onVadStop === 'function') onVadStop('vad');
        } else if (!sess.vadTriggered && elapsedSec >= maxDurationSec) {
          sess.vadTriggered = true;
          if (typeof onVadStop === 'function') onVadStop('max');
        }
      }, 65);

      return { ok: true, deviceLabel: resolvedLabel };
    } catch (err) {
      return { ok: false, fallbackNeeded: true, reason: err?.name || err?.message || 'mic_denied' };
    }
  }

  async function stopAndGetWavBase64() {
    const sess = activeSession;
    activeSession = null;
    if (!sess) return null;
    sess.stopped = true;
    const chunks = sess.chunks.slice();
    const sr = sess.sampleRate;
    await cleanupSession(sess);
    if (!chunks.length) return '';
    return encodePcmWavBase64(chunks, sr);
  }

  async function cancel() {
    const sess = activeSession;
    activeSession = null;
    if (!sess) return;
    sess.stopped = true;
    await cleanupSession(sess);
  }

  function isActive() {
    return Boolean(activeSession && !activeSession.stopped);
  }

  return {
    BAR_COUNT,
    isVirtualMic,
    listInputDevices,
    pickPreferredDevice,
    populateMicSelect,
    start,
    stopAndGetWavBase64,
    cancel,
    isActive
  };
})();

window.aiAudio = aiAudio;
