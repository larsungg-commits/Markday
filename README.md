<div align="center">
  <img src="assets/app_icon.svg" width="84" height="84" alt="Life OS Icon" />
  <h1>Life OS</h1>
  <p><strong>Local-First хаб для задач, календаря, фокуса и медиатека на обычных Markdown-файлах</strong></p>
  <p>
    <img src="https://img.shields.io/badge/OS-Windows%2010%2F11%20(x64)-0078D6?style=flat-square" alt="Windows 10/11" />
    <img src="https://img.shields.io/badge/Data-100%25%20Markdown%20(Local--First)-6366F1?style=flat-square" alt="Markdown" />
    <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/License-MIT-10B981?style=flat-square" alt="MIT License" />
  </p>
  <p>
    <a href="#-русский">🇷🇺 Русский</a> &nbsp;·&nbsp; <a href="#-english">🇬🇧 English</a>
  </p>
</div>

---

## 🇷🇺 Русский

**Life OS** — лёгкое десктопное приложение для Windows, которое объединяет ежедневный фокус, задачи, календарь нагрузки и личную коллекцию медиа (игры, фильмы, сериалы, аниме, книги) в едином быстром интерфейсе.

Главный принцип — **никаких закрытых баз, подписок и привязки к облаку**. Все ваши дела и списки хранятся в обычных читаемых файлах `.md` рядом с программой — их можно открыть любым текстовым редактором, синхронизировать своим способом или подключить к Obsidian.

### Зачем оно нужно, когда есть десятки других трекеров?
- **Ваши данные принадлежат только вам:** всё лежит в `Personal/Tasks/*.md` и `Personal/Media/*.md` с атомарной записью и блокировками от потери данных.
- **Всё под рукой на одном экране:** не нужно переключаться между отдельным таск-менеджером, Pomodoro-таймером, трекером фильмов и таблицами.
- **Обучение прямо внутри при первом запуске:** сразу после установки Life OS создаёт живые учебные задачи и примеры медиа с актуальными датами, чтобы вы за пару минут попробовали все фишки на практике.
- **Лёгкий и быстрый движок:** работает на встроенном **Edge WebView2** без тяжёлого Electron (установщик ~18 МБ).

### Основные возможности
- **Сегодня (Action & Tempo Hub):** адаптивный блок «Фокус прямо сейчас» со встроенным Pomodoro-таймером, «План на сегодня» со сворачиваемым разбором просрочки, лента «Сделано сегодня» (с 4-секундной отменой `Undo`) и **«Пульс темпа»** — нагрузка на ближайшие 7 дней + теплокарта побед за 12 недель.
- **Задачи:** разделение строго по дням (`Просрочено` → `Сегодня` → `Завтра` → конкретные даты → `Без срока`), 6 сфер жизни, умный быстрый ввод (`завтра 18:00 #учёба !2`), **плавный Drag-and-Drop** (с догонкой курсора, прокруткой колёсиком мыши и автоскроллом у краёв), подзадачи, повторяющиеся задачи и **Архив** с метрикой «В срок / С опозданием».
- **Календарь:** тепловая карта загруженности дня по весам задач (режимы `Месяц` / `Неделя`), панель нераспределённых дел и перенос дат перетаскиванием.
- **Медиа и виджет «Сейчас»:** учёт игр, фильмов, сериалов, аниме, манги и книг, оценки `0–10`, Тир-лист, `🎲 Рулетка` выбора на вечер и живой блок **«Сейчас»** в левом сайдбаре (обновление прогресса в 1 клик и перетаскивание мышкой).
- **Настройки и комфорт:** тёмная и светлая темы, умный авто-масштаб под полный экран (`Ctrl +` / `Ctrl -` / `Ctrl 0`), глобальный поиск (`Ctrl+K`), системный трей Windows с напоминаниями и опциональная синхронизация с **Todoist** (токен хранится в Windows Credential Manager).

### Скриншоты
> *Чтобы увидеть интерфейс вживую до установки, добавьте демо-скриншоты в [Docs/screenshots/](Docs/screenshots/README.md).*

| Сегодня и Фокус | Задачи по дням |
| :---: | :---: |
| ![Сегодня](Docs/screenshots/hub.png) | ![Задачи](Docs/screenshots/tasks.png) |
| **Календарь нагрузки** | **Медиа и Тир-лист** |
| ![Календарь](Docs/screenshots/calendar.png) | ![Медиа](Docs/screenshots/media.png) |

### Скачивание и установка (Windows 10 / 11 x64)
1. Перейдите в раздел **[Releases](https://github.com/larsungg-commits/Life-OS/releases)** и скачайте **`Life_OS_Setup.exe`** (или портативный **`Life_OS_Portable.zip`**).
2. Запустите установщик: по умолчанию программа ставится в `%LocalAppData%\Programs\Life OS` (без прав администратора), а папка **`Personal/`** со всеми `.md`-файлами создаётся прямо внутри папки с программой.
3. Все релизные сборки автоматически компилируются на **GitHub Actions** из открытого кода этого репозитория — контрольные суммы доступны в файле `SHA256SUMS.txt` рядом с релизом.

> **Примечание о Windows SmartScreen:** поскольку это бесплатный open-source проект без дорогостоящего коммерческого сертификата подписи кода, при первом запуске на новом ПК Windows может показать синее окно *«Система Windows защитила ваш компьютер»*. Нажмите **«Подробнее» → «Выполнить в любом случае»** (или при желании соберите `.exe` самостоятельно из исходников ниже).

### Горячие клавиши
- `Ctrl + K` — глобальный поиск по задачам и медиа
- `Alt + 1..5` — быстрое переключение вкладок
- `N` — фокус в поле быстрого добавления задачи/медиа
- `Ctrl +` / `Ctrl -` / `Ctrl 0` — увеличить / уменьшить / сбросить масштаб в «Авто»

### Запуск из исходников и тесты
Требуется Python `3.12+` и менеджер пакетов [`uv`](https://docs.astral.sh/uv/):

```powershell
git clone https://github.com/larsungg-commits/Life-OS.git
cd Life-OS
uv sync
uv run python desktop_app.py
```

Прогон автотестов и пересборка веб-бандла:

```powershell
uv run python core/web_builder.py
uv run python -m unittest discover -s tests -v
```

---

## 🇬🇧 English

**Life OS** is a fast, lightweight **local-first desktop productivity hub for Windows** combining daily focus, day-by-day task planning, workload calendar heatmaps, and a personal media tracker (games, movies, TV series, anime, manga, books) in one cohesive app.

**Zero subscriptions, zero accounts, zero vendor lock-in.** Every task, archive record, and media list lives in plain human-readable Markdown (`.md`) files right inside your app folder — easy to inspect, back up, version-control, or pair with Obsidian.

### Why Life OS?
- **Own your data forever:** plain Markdown storage (`Personal/Tasks/*.md`, `Personal/Media/*.md`) backed by atomic file writes and per-file locking.
- **All-in-one daily cockpit:** focus timer, daily task execution, workload visualization, and media backlog live side by side without tab-switching bloat.
- **Built-in interactive onboarding:** on first launch, Life OS generates dated sample tasks, archive wins, and a `28%` in-progress book so you can test every workflow immediately.
- **Native feel, tiny footprint:** built on Windows **Edge WebView2** (~18 MB installer instead of a 150 MB Electron bundle).

### Key Features
- **Today (Action & Tempo Hub):** adaptive Focus Cockpit with built-in Pomodoro timer, Today Plan with collapsible overdue triage, Completed Today feed (4-second `Undo`), and **Tempo Pulse** (7-day load forecast + 12-week completion heatmap).
- **Tasks:** strict chronological day grouping (`Overdue` → `Today` → `Tomorrow` → specific dates → `No date`), 6 life spheres, smart inline syntax (`завтра 18:00 #учёба !2` / quick picks), **custom pointer Drag-and-Drop** with smooth inertia, wheel scrolling, and edge auto-scroll, subtasks, recurring tasks, and an Archive with on-time completion metrics.
- **Calendar:** weighted daily workload heatmap (`Month` / `Week`), unscheduled rail, and drag-and-drop rescheduling.
- **Media & Sidebar «Now» Widget:** track games, movies, series, anime, manga, and books with `0–10` ratings, Tier List view, randomizer roulette (`🎲`), and a persistent sidebar «Now» card with 1-click progress updates and Drag-and-Drop.
- **Settings & Ergonomics:** Dark & Light themes, automatic fullscreen UI scaling (`Ctrl +` / `Ctrl -` / `Ctrl 0`), global command search (`Ctrl+K`), Windows System Tray with deadline reminders, and optional **Todoist** two-way sync (token stored in Windows Credential Manager).

### Download & Installation (Windows 10 / 11 x64)
1. Download **`Life_OS_Setup.exe`** (or **`Life_OS_Portable.zip`**) from **[GitHub Releases](https://github.com/larsungg-commits/Life-OS/releases)**.
2. Run the installer: by default it installs per-user into `%LocalAppData%\Programs\Life OS` (no admin rights required) and keeps your `Personal/` Markdown folder directly inside the app folder (falling back to `%LocalAppData%\Life OS` if installed into a read-only system directory).
3. Release binaries are built transparently via **GitHub Actions** directly from this source repository, with checksums published in `SHA256SUMS.txt`.

> **SmartScreen note:** Because this project is unsigned open-source software without a commercial EV code-signing certificate, Windows SmartScreen may show *"Windows protected your PC"* on first launch. Click **More info → Run anyway**, or build from source in two commands below.

### Run from Source & Tests
Requires Python `3.12+` and [`uv`](https://docs.astral.sh/uv/):

```powershell
git clone https://github.com/larsungg-commits/Life-OS.git
cd Life-OS
uv sync
uv run python desktop_app.py
```

Build web bundle & run unit tests:

```powershell
uv run python core/web_builder.py
uv run python -m unittest discover -s tests -v
```

### License
Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for more information.
