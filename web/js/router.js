// Minimalist 5-Page SPA Router

class AppRouter {
  constructor() {
    this.currentPage = 'hub';
    this.listeners = [];
  }

  init() {
    document.querySelectorAll('.nav-item[data-page]').forEach((item) => {
      item.addEventListener('click', () => {
        const pageId = item.dataset.page;
        if (pageId) this.navigateTo(pageId);
      });
    });
  }

  onNavigate(cb) {
    if (typeof cb === 'function') this.listeners.push(cb);
  }

  navigateTo(pageId, extra = null) {
    const targetView = document.getElementById(`page-${pageId}`);
    if (!targetView) return;

    document.querySelectorAll('.page-view').forEach((v) => v.classList.remove('active'));
    document.querySelectorAll('.nav-item[data-page]').forEach((n) => n.classList.remove('active'));

    targetView.classList.add('active');
    const nav = document.querySelector(`.nav-item[data-page="${pageId}"]`);
    if (nav) nav.classList.add('active');
    this.currentPage = pageId;

    this.listeners.forEach((cb) => cb(pageId, extra));
  }
}

window.router = new AppRouter();
