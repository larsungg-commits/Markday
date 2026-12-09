// Micro-Interactions, Particle Bursts, Shatter & Motion Engine (web/js/fx.js)

const fx = (() => {
  function isReduced() {
    try {
      return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch {
      return false;
    }
  }

  function getLayer() {
    return document.getElementById('fxParticleLayer');
  }

  function getRect(target) {
    if (!target) return null;
    if (typeof target.getBoundingClientRect === 'function') {
      const r = target.getBoundingClientRect();
      const z = window.getUiZoom ? window.getUiZoom() : 1;
      return z === 1
        ? r
        : { left: r.left / z, top: r.top / z, width: r.width / z, height: r.height / z };
    }
    if (typeof target.left === 'number' && typeof target.top === 'number') {
      return target;
    }
    return null;
  }

  function burst(target, color = '#10B981', count = 14) {
    if (isReduced()) return;
    const layer = getLayer();
    const rect = getRect(target);
    if (!layer || !rect || !rect.width) return;

    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;

    for (let i = 0; i < count; i++) {
      const dot = document.createElement('span');
      dot.className = 'fx-spark';
      const size = 5 + Math.random() * 5;
      dot.style.width = `${size}px`;
      dot.style.height = `${size}px`;
      dot.style.left = `${cx - size / 2}px`;
      dot.style.top = `${cy - size / 2}px`;
      dot.style.background = i % 3 === 0 ? '#FFFFFF' : color;
      dot.style.boxShadow = `0 0 6px ${color}`;
      layer.appendChild(dot);

      const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.45;
      const dist = 34 + Math.random() * 44;
      const dx = Math.cos(angle) * dist;
      const dy = Math.sin(angle) * dist - 8;

      if (typeof dot.animate === 'function') {
        const anim = dot.animate(
          [
            { transform: 'translate(0, 0) scale(1)', opacity: 1 },
            { transform: `translate(${dx}px, ${dy}px) scale(0.2)`, opacity: 0 }
          ],
          { duration: 620 + Math.random() * 260, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'forwards' }
        );
        anim.onfinish = () => dot.remove();
      } else {
        dot.remove();
      }
    }
  }

  function shatter(target, color = '#EF4444', count = 18) {
    if (isReduced()) return;
    const layer = getLayer();
    const rect = getRect(target);
    if (!layer || !rect || !rect.width) return;

    for (let i = 0; i < count; i++) {
      const shard = document.createElement('span');
      shard.className = 'fx-shard';
      const x = rect.left + (rect.width * (i + 0.5)) / count + (Math.random() - 0.5) * 14;
      const y = rect.top + rect.height * (0.25 + Math.random() * 0.5);
      const w = 8 + Math.random() * 8;
      const h = 6 + Math.random() * 6;
      shard.style.width = `${w}px`;
      shard.style.height = `${h}px`;
      shard.style.left = `${x}px`;
      shard.style.top = `${y}px`;
      shard.style.background = i % 2 === 0 ? color : 'var(--border-strong)';
      layer.appendChild(shard);

      const dx = (Math.random() - 0.5) * 140;
      const dy = 35 + Math.random() * 50;
      const rot = (Math.random() - 0.5) * 300;

      if (typeof shard.animate === 'function') {
        const anim = shard.animate(
          [
            { transform: 'translate(0, 0) rotate(0deg) scale(1)', opacity: 0.95 },
            { transform: `translate(${dx}px, ${dy}px) rotate(${rot}deg) scale(0.2)`, opacity: 0 }
          ],
          { duration: 620 + Math.random() * 240, easing: 'cubic-bezier(0.4, 0, 1, 1)', fill: 'forwards' }
        );
        anim.onfinish = () => shard.remove();
      } else {
        shard.remove();
      }
    }
  }

  function ripple(target, color = '#6366F1') {
    if (isReduced()) return;
    const layer = getLayer();
    const rect = getRect(target);
    if (!layer || !rect || !rect.width) return;

    const ring = document.createElement('span');
    ring.className = 'fx-ripple';
    ring.style.left = `${rect.left}px`;
    ring.style.top = `${rect.top}px`;
    ring.style.width = `${rect.width}px`;
    ring.style.height = `${rect.height}px`;
    ring.style.borderColor = color;
    layer.appendChild(ring);

    ring.style.borderWidth = '2.5px';
    if (typeof ring.animate === 'function') {
      const anim = ring.animate(
        [
          { transform: 'scale(1)', opacity: 0.85 },
          { transform: 'scale(1.75)', opacity: 0 }
        ],
        { duration: 520, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'forwards' }
      );
      anim.onfinish = () => ring.remove();
    } else {
      ring.remove();
    }
  }

  function pulseEl(el, cls = 'fx-drop-land', ms = 360) {
    if (!el || isReduced()) return;
    el.classList.remove(cls);
    void el.offsetWidth;
    el.classList.add(cls);
    setTimeout(() => el.classList.remove(cls), ms);
  }

  function popChip(el, color = '#6366F1') {
    if (!el || isReduced()) return;
    pulseEl(el, 'fx-chip-pop', 480);
    ripple(el, color);
  }

  function animateOut(el, cls, durationMs = 240) {
    if (!el || isReduced()) return Promise.resolve();
    if (el.dataset.fxAnimating === '1') return Promise.resolve();
    el.dataset.fxAnimating = '1';
    el.classList.add(cls);
    return new Promise((resolve) => setTimeout(resolve, durationMs));
  }

  function highlightAdded(containerSelector, itemSelector, titleSelector, title) {
    if (!title || isReduced()) return;
    const root = document.querySelector(containerSelector);
    if (!root) return;
    const norm = title.trim().toLowerCase();
    for (const el of root.querySelectorAll(itemSelector)) {
      const txt = (el.querySelector(titleSelector)?.textContent || '').trim().toLowerCase();
      if (txt === norm || (norm && txt.includes(norm))) {
        el.scrollIntoView({ block: 'nearest' });
        pulseEl(el, 'fx-glow-sweep', 1400);
        burst(el, '#6366F1', 14);
        break;
      }
    }
  }

  function staggerList(container, itemSelector, maxItems = 12) {
    if (!container || isReduced()) return;
    const items = container.querySelectorAll(itemSelector);
    const limit = Math.min(items.length, maxItems);
    for (let i = 0; i < limit; i++) {
      items[i].style.setProperty('--stagger-delay', `${i * 42}ms`);
      items[i].classList.add('fx-stagger-item');
    }
  }

  return {
    burst,
    shatter,
    ripple,
    pulseEl,
    popChip,
    animateOut,
    highlightAdded,
    staggerList
  };
})();
window.fx = fx;
