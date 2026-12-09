// Smooth Pointer-Based Drag-and-Drop with Lerp Lag & Edge/Wheel Auto-Scroll (web/js/tasks_dnd.js)

const tasksDnd = (() => {
  const DRAG_THRESHOLD = 6;
  const EDGE_ZONE = 88;
  const MAX_SCROLL_SPEED = 22;
  const LERP_RATE = 13;

  function bind(opts) {
    const container = opts?.container;
    if (!container || container.dataset.pointerDndBound === '1') return;
    container.dataset.pointerDndBound = '1';

    let pending = null;
    let active = false;
    let taskId = null;
    let originRow = null;
    let ghost = null;
    let grabX = 0;
    let grabY = 0;
    let pointerX = 0;
    let pointerY = 0;
    let curX = 0;
    let curY = 0;
    let rafId = null;
    let lastTs = 0;
    let hoveredTarget = null;
    let suppressClickUntil = 0;

    function clearHovered() {
      if (hoveredTarget) {
        hoveredTarget.classList.remove('drag-over');
        hoveredTarget = null;
      }
    }

    function updateHoveredTarget(x, y) {
      const hit = document.elementFromPoint(x, y);
      const pageEl = document.getElementById('page-tasks');
      const pill = hit?.closest('.quick-drop-pill[data-drop-iso], .quick-drop-pill[data-drop-action]');
      const card = hit?.closest('.task-group-card[data-drop-iso], .task-group-card[data-drop-action]');
      let next = null;
      if (pill && pageEl?.contains(pill)) next = pill;
      else if (card && container.contains(card)) next = card;

      if (hoveredTarget !== next) {
        if (hoveredTarget) hoveredTarget.classList.remove('drag-over');
        hoveredTarget = next;
        if (hoveredTarget) hoveredTarget.classList.add('drag-over');
      }
    }

    function detachWindowListeners() {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('pointercancel', onPointerCancel);
      window.removeEventListener('blur', onWindowBlur);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('wheel', onWheel);
    }

    function animateGhostAway(el, targetRect, dropped) {
      if (!el) return;
      if (dropped || !targetRect) {
        el.style.transition = 'transform 0.18s cubic-bezier(0.16, 1, 0.3, 1), opacity 0.18s ease';
        requestAnimationFrame(() => {
          el.style.transform = `translate3d(${curX.toFixed(1)}px, ${curY.toFixed(1)}px, 0) scale(0.92)`;
          el.style.opacity = '0';
        });
        setTimeout(() => el.remove(), 190);
        return;
      }
      el.style.transition = 'transform 0.22s cubic-bezier(0.16, 1, 0.3, 1), opacity 0.22s ease';
      const z = window.getUiZoom ? window.getUiZoom() : 1;
      requestAnimationFrame(() => {
        el.style.transform = `translate3d(${(targetRect.left / z).toFixed(1)}px, ${(targetRect.top / z).toFixed(1)}px, 0) scale(1)`;
        el.style.opacity = '0.6';
      });
      setTimeout(() => el.remove(), 230);
    }

    function finishDrag(commit) {
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      detachWindowListeners();

      if (!active) {
        pending = null;
        return;
      }

      suppressClickUntil = Date.now() + 180;
      const droppedId = taskId;
      const target = commit ? hoveredTarget : null;
      const prevOrigin = originRow;
      const prevGhost = ghost;
      const dropIso = target?.dataset?.dropIso || '';
      const dropAction = target?.dataset?.dropAction || '';

      active = false;
      pending = null;
      taskId = null;
      originRow = null;
      ghost = null;
      lastTs = 0;

      clearHovered();
      if (prevOrigin) prevOrigin.classList.remove('task-drag-origin');
      document.body.classList.remove('is-task-dragging');
      window.__isDraggingTask = false;
      opts.onDragEnd?.();

      const originRect = (!target && prevOrigin && document.contains(prevOrigin))
        ? prevOrigin.getBoundingClientRect()
        : null;
      animateGhostAway(prevGhost, originRect, Boolean(target));

      if (target && droppedId) {
        opts.onDrop?.(droppedId, dropIso, dropAction);
      }
    }

    function tick(ts) {
      if (!active || !ghost) return;
      const dt = lastTs ? Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000)) : 0.016;
      lastTs = ts;

      const z = window.getUiZoom ? window.getUiZoom() : 1;
      const targetX = pointerX / z - grabX;
      const targetY = pointerY / z - grabY;
      const alpha = 1 - Math.exp(-dt * LERP_RATE);
      const vx = targetX - curX;
      const vy = targetY - curY;
      curX += vx * alpha;
      curY += vy * alpha;

      const tilt = Math.max(-3.5, Math.min(3.5, vx * 0.045));
      ghost.style.transform = `translate3d(${curX.toFixed(1)}px, ${curY.toFixed(1)}px, 0) rotate(${tilt.toFixed(2)}deg) scale(1.025)`;

      const quickBar = opts.getQuickBar?.();
      const overQuickBar = Boolean(quickBar && hoveredTarget && quickBar.contains(hoveredTarget));
      if (!overQuickBar) {
        const cRect = container.getBoundingClientRect();
        if (pointerX >= cRect.left - 40 && pointerX <= cRect.right + 40) {
          let scrollDelta = 0;
          if (pointerY > cRect.bottom - EDGE_ZONE) {
            const ratio = Math.min(1.6, (pointerY - (cRect.bottom - EDGE_ZONE)) / EDGE_ZONE);
            scrollDelta = (ratio * ratio) * MAX_SCROLL_SPEED * (dt / 0.0166);
          } else if (pointerY < cRect.top + EDGE_ZONE && pointerY >= cRect.top - 24) {
            const ratio = Math.min(1.6, ((cRect.top + EDGE_ZONE) - pointerY) / EDGE_ZONE);
            scrollDelta = -((ratio * ratio) * MAX_SCROLL_SPEED * (dt / 0.0166));
          }
          if (scrollDelta !== 0) {
            container.scrollTop += scrollDelta;
            updateHoveredTarget(pointerX, pointerY);
          }
        }
      }

      rafId = requestAnimationFrame(tick);
    }

    function startDrag(ev) {
      if (!pending) return;
      active = true;
      originRow = pending.row;
      taskId = pending.taskId;
      pending = null;

      window.getSelection?.()?.removeAllRanges();
      const rect = originRow.getBoundingClientRect();
      const z = window.getUiZoom ? window.getUiZoom() : 1;
      grabX = (ev.clientX - rect.left) / z;
      grabY = (ev.clientY - rect.top) / z;
      curX = rect.left / z;
      curY = rect.top / z;
      pointerX = ev.clientX;
      pointerY = ev.clientY;
      lastTs = 0;

      const clone = originRow.cloneNode(true);
      clone.removeAttribute('id');
      clone.removeAttribute('data-action');
      clone.querySelectorAll('[id]').forEach((n) => n.removeAttribute('id'));
      clone.querySelectorAll('[data-action]').forEach((n) => n.removeAttribute('data-action'));
      clone.classList.add('task-drag-ghost');
      clone.style.width = `${(rect.width / z).toFixed(1)}px`;
      clone.style.transform = `translate3d(${curX.toFixed(1)}px, ${curY.toFixed(1)}px, 0) scale(1.02)`;
      document.body.appendChild(clone);
      ghost = clone;

      originRow.classList.add('task-drag-origin');
      document.body.classList.add('is-task-dragging');
      window.__isDraggingTask = true;
      opts.onDragStart?.(taskId);
      updateHoveredTarget(pointerX, pointerY);

      rafId = requestAnimationFrame(tick);
    }

    function onPointerMove(ev) {
      if (pending && !active) {
        if (ev.pointerId !== pending.pointerId) return;
        const dist = Math.hypot(ev.clientX - pending.startX, ev.clientY - pending.startY);
        if (dist >= DRAG_THRESHOLD) {
          startDrag(ev);
        }
        return;
      }
      if (!active) return;
      pointerX = ev.clientX;
      pointerY = ev.clientY;
      updateHoveredTarget(pointerX, pointerY);
    }

    function onPointerUp(ev) {
      if (pending && !active) {
        detachWindowListeners();
        pending = null;
        return;
      }
      if (active) {
        pointerX = ev.clientX;
        pointerY = ev.clientY;
        updateHoveredTarget(pointerX, pointerY);
        finishDrag(true);
      }
    }

    function onPointerCancel() {
      finishDrag(false);
    }

    function onWindowBlur() {
      finishDrag(false);
    }

    function onKeyDown(ev) {
      if (ev.key === 'Escape' && active) {
        ev.preventDefault();
        finishDrag(false);
      }
    }

    function onWheel(ev) {
      if (!active) return;
      ev.preventDefault();
      const z = window.getUiZoom ? window.getUiZoom() : 1;
      container.scrollTop += ev.deltaY / z;
      updateHoveredTarget(pointerX, pointerY);
    }

    container.addEventListener('click', (ev) => {
      if (Date.now() < suppressClickUntil) {
        ev.stopPropagation();
        ev.preventDefault();
      }
    }, true);

    container.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0 || active) return;
      if (ev.target.closest('button, input, select, textarea, a')) return;
      const row = ev.target.closest('.task-row[data-task-id][data-draggable-task="1"]');
      if (!row || !container.contains(row)) return;
      pending = {
        row,
        taskId: row.dataset.taskId,
        startX: ev.clientX,
        startY: ev.clientY,
        pointerId: ev.pointerId
      };
      window.addEventListener('pointermove', onPointerMove);
      window.addEventListener('pointerup', onPointerUp);
      window.addEventListener('pointercancel', onPointerCancel);
      window.addEventListener('blur', onWindowBlur);
      window.addEventListener('keydown', onKeyDown);
      window.addEventListener('wheel', onWheel, { passive: false });
    });
  }

  return { bind };
})();
window.tasksDnd = tasksDnd;
