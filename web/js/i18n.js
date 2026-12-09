// Bilingual Localization Module (RU / EN) for Markday (web/js/i18n.js)

const i18n = (() => {
  function detectInitialLang() {
    const saved = (localStorage.getItem('markday_lang') || '').trim().toLowerCase();
    if (saved === 'ru' || saved === 'en') return saved;
    const nav = String(navigator.language || navigator.userLanguage || '').toLowerCase();
    return nav.startsWith('ru') ? 'ru' : 'en';
  }

  let currentLang = detectInitialLang();

  const DIR_LABELS = {
    ru: { All: 'Все', Работа: 'Работа', Учёба: 'Учёба', Здоровье: 'Здоровье', Быт: 'Быт', Саморазвитие: 'Саморазвитие', Прочее: 'Прочее' },
    en: { All: 'All', Работа: 'Work', Учёба: 'Study', Здоровье: 'Health', Быт: 'Home', Саморазвитие: 'Growth', Прочее: 'Other' }
  };

  const MONTHS_NOM = {
    ru: ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'],
    en: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
  };

  const MONTHS_GEN = {
    ru: ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'],
    en: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  };

  const WEEKDAYS_SHORT = {
    ru: ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'],
    en: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
  };

  const WEEKDAYS_MON = {
    ru: ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'],
    en: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
  };

  const MEDIA_CAT = {
    ru: {
      games: { label: 'Игры', single: 'Игра', verb: 'Играю' },
      movies: { label: 'Фильмы', single: 'Фильм', verb: 'Смотрю' },
      tv_series: { label: 'Сериалы', single: 'Сериал', verb: 'Смотрю' },
      anime: { label: 'Аниме', single: 'Аниме', verb: 'Смотрю' },
      manga: { label: 'Манга', single: 'Манга', verb: 'Читаю' },
      books: { label: 'Книги', single: 'Книга', verb: 'Читаю' }
    },
    en: {
      games: { label: 'Games', single: 'Game', verb: 'Playing' },
      movies: { label: 'Movies', single: 'Movie', verb: 'Watching' },
      tv_series: { label: 'Series', single: 'Series', verb: 'Watching' },
      anime: { label: 'Anime', single: 'Anime', verb: 'Watching' },
      manga: { label: 'Manga', single: 'Manga', verb: 'Reading' },
      books: { label: 'Books', single: 'Book', verb: 'Reading' }
    }
  };

  const MEDIA_STATUS = {
    ru: { planned: 'В планах', in_progress: 'В процессе', completed: 'Пройдено', dropped: 'Дропнуто' },
    en: { planned: 'Planned', in_progress: 'In Progress', completed: 'Completed', dropped: 'Dropped' }
  };

  const MEDIA_TIERS = {
    ru: {
      masterpiece: 'Шедевры & Высший балл (9.0–10.0)',
      great: 'Отличные & Рекомендую (7.5–8.9)',
      good: 'Хорошие & Крепкие (6.0–7.4)',
      mediocre: 'Средние & На любителя (0.1–5.9)',
      unrated: 'Без оценки / В планах'
    },
    en: {
      masterpiece: 'Masterpieces & Top Rated (9.0–10.0)',
      great: 'Great & Recommended (7.5–8.9)',
      good: 'Good & Solid (6.0–7.4)',
      mediocre: 'Mixed & Niche (0.1–5.9)',
      unrated: 'Unrated / Backlog'
    }
  };

  const RECURRENCE_LABELS = {
    ru: {
      'every day': 'Ежедневно', 'every weekday': 'По будням', 'every week': 'Еженед.',
      'every month': 'Ежемес.', 'every year': 'Ежегодно'
    },
    en: {
      'every day': 'Daily', 'every weekday': 'Weekdays', 'every week': 'Weekly',
      'every month': 'Monthly', 'every year': 'Yearly'
    }
  };

  const STRINGS = {
    ru: window.__I18N_RU || {},
    en: window.__I18N_EN || {}
  };

  function getLang() {
    return currentLang;
  }

  function locale() {
    return currentLang === 'en' ? 'en-US' : 'ru-RU';
  }

  function setLang(lang, persist = true) {
    const next = String(lang || '').trim().toLowerCase() === 'en' ? 'en' : 'ru';
    currentLang = next;
    if (persist) localStorage.setItem('markday_lang', next);
    document.documentElement.lang = next;
    return next;
  }

  function t(key, vars = null) {
    const dict = STRINGS[currentLang] || STRINGS.ru;
    let val = dict[key];
    if (val === undefined) val = STRINGS.ru[key];
    if (val === undefined) return key;
    if (typeof val === 'string' && vars) {
      return val.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : `{${k}}`));
    }
    return val;
  }

  function dirLabel(dirId) {
    return (DIR_LABELS[currentLang] || DIR_LABELS.ru)[dirId] || dirId;
  }

  function mediaCatLabel(key) {
    return MEDIA_CAT[currentLang]?.[key]?.label || MEDIA_CAT.ru[key]?.label || key;
  }

  function mediaCatSingle(key) {
    return MEDIA_CAT[currentLang]?.[key]?.single || MEDIA_CAT.ru[key]?.single || key;
  }

  function mediaCatVerb(key) {
    return MEDIA_CAT[currentLang]?.[key]?.verb || MEDIA_CAT.ru[key]?.verb || t('tasks.row.in_progress');
  }

  function mediaStatusLabel(statusKey) {
    return MEDIA_STATUS[currentLang]?.[statusKey] || MEDIA_STATUS.ru[statusKey] || statusKey;
  }

  function mediaTierTitle(tierKey) {
    return MEDIA_TIERS[currentLang]?.[tierKey] || MEDIA_TIERS.ru[tierKey] || tierKey;
  }

  function recurrenceLabel(rec) {
    if (!rec) return '';
    const map = RECURRENCE_LABELS[currentLang] || RECURRENCE_LABELS.ru;
    return map[String(rec).trim().toLowerCase()] || rec;
  }

  function monthsNom() {
    return MONTHS_NOM[currentLang] || MONTHS_NOM.ru;
  }

  function monthsGen() {
    return MONTHS_GEN[currentLang] || MONTHS_GEN.ru;
  }

  function weekdaysShort() {
    return WEEKDAYS_SHORT[currentLang] || WEEKDAYS_SHORT.ru;
  }

  function weekdaysMon() {
    return WEEKDAYS_MON[currentLang] || WEEKDAYS_MON.ru;
  }

  function formatMonthHeader(rawHeader) {
    const parts = String(rawHeader || '').trim().split(/\s+/);
    if (parts.length !== 2) return rawHeader || '';
    const mName = parts[0].toLowerCase();
    let idx = MONTHS_NOM.ru.findIndex((m) => m.toLowerCase() === mName);
    if (idx === -1) idx = MONTHS_NOM.en.findIndex((m) => m.toLowerCase() === mName);
    if (idx === -1) return rawHeader;
    return `${monthsNom()[idx]} ${parts[1]}`;
  }

  function formatFileSize(bytes, exists) {
    if (!exists || typeof bytes !== 'number' || bytes < 0) return t('settings.file_missing');
    if (currentLang === 'en') {
      if (bytes < 1024) return `${bytes} B`;
      if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
      return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }
    if (bytes < 1024) return `${bytes} Б`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`;
  }

  function applyStaticTranslations(root = document) {
    root.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      el.placeholder = t(el.dataset.i18nPlaceholder);
    });
    root.querySelectorAll('[data-i18n-title]').forEach((el) => {
      el.title = t(el.dataset.i18nTitle);
    });
    root.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      el.setAttribute('aria-label', t(el.dataset.i18nAria));
    });
  }

  return {
    getLang,
    setLang,
    t,
    locale,
    dirLabel,
    mediaCatLabel,
    mediaCatSingle,
    mediaCatVerb,
    mediaStatusLabel,
    mediaTierTitle,
    recurrenceLabel,
    monthsNom,
    monthsGen,
    weekdaysShort,
    weekdaysMon,
    formatMonthHeader,
    formatFileSize,
    applyStaticTranslations
  };
})();

window.i18n = i18n;
