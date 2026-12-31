"""
First-Run Interactive Onboarding Seeder (core/onboarding_seed.py).
Creates localized sample tasks, archive history, media items, START_HERE.md guide,
and default config.json ONLY when target files do not yet exist (zero overwrite).
"""
from datetime import date, timedelta
import json
import os

from core.atomic_io import atomic_read_file, atomic_write_file
from core.tasks_modules.mutations import MONTHS_RU
from core.tierlist_store import BUILTIN_TIERLISTS, render_tierlist_lines
from services.settings_service import detect_system_language

MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _fmt_ru(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _build_tasks_md(today: date) -> str:
    yesterday = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    plus_2 = today + timedelta(days=2)
    plus_4 = today + timedelta(days=4)
    plus_7 = today + timedelta(days=7)
    plus_14 = today + timedelta(days=14)

    lines = [
        "# 📊 Трекер Задач и Прогресса",
        "",
        "> Добро пожаловать в **Markday**! Ниже — интерактивные учебные задачи с живыми датами.",
        "> Пробуйте закрывать их, переносить перетаскиванием и редактировать прямо здесь или в интерфейсе.",
        "",
        "## 🗓 Задачи недели",
        f"- [ ] **Быт:** Разобрать просрочку: нажми «+1д» или кнопку «Все на сегодня» во вкладке «Сегодня» (⭐1) (⏳ **{_fmt_ru(yesterday)}**)",
        f"- [ ] **Саморазвитие:** Закрыть первую задачу (кликни кружок ✓) — она улетит в «Сделано сегодня», а 4 сек можно нажать «Отменить» (⭐2) (⏳ **{_fmt_ru(today)}**)",
        f"- [ ] **Работа:** Нажми ▶ на этой задаче, чтобы взять её в «Фокус прямо сейчас» и запустить Pomodoro-таймер (⭐2) (⏳ **{_fmt_ru(today)}**) (⏰ 14:00)",
        f"- [ ] **Учёба:** Создать свою задачу умным вводом: напиши сверху «завтра 18:00 #учёба !2» и нажми Enter (⭐1) (⏳ **{_fmt_ru(today)}**)",
        f"- [ ] **Работа:** Попробовать плавный Drag-and-Drop: схвати эту задачу и перетащи на другой день или в верхнюю панель дат (⭐2) (⏳ **{_fmt_ru(tomorrow)}**)",
        f"- [ ] **Здоровье:** Прогулка 30 минут — попробуй сдвинуть срок кнопкой «+1д» (⭐1) (⏳ **{_fmt_ru(tomorrow)}**)",
        f"- [ ] **Быт:** Открой вкладку «Календарь» — посмотри тепловую карту нагрузки и перетащи дело на свободный день (⭐1) (⏳ **{_fmt_ru(plus_2)}**)",
        f"- [ ] **Саморазвитие:** Зайди в «Медиа»: добавь любимый фильм или игру, поставь оценку и посмотри Тир-лист (⭐1) (⏳ **{_fmt_ru(plus_4)}**)",
        f"- [ ] **Работа:** Еженедельный обзор целей и задач (пример регулярной задачи — попробуй создать свою с повторением) (⭐2) (⏳ **{_fmt_ru(plus_7)}**) (🔁 **every week**)",
        "",
        "## 💻 Работа",
        f"- [ ] **Работа:** Пример будущей задачи: проверь, как она отображается отдельной датой в списке «Задачи» (⭐1) (⏳ **{_fmt_ru(plus_14)}**)",
        "",
        "## 🎓 Учёба",
        "",
        "## 💪 Здоровье",
        "",
        "## 🏠 Быт",
        "",
        "## 🚀 Саморазвитие",
        "- [ ] **Саморазвитие:** Зайти в «Архив» (внутри «Задачи»), посмотреть статистику «В срок / С опозданием» и попробовать кнопку «↩ Вернуть» (⭐1)",
        "",
        "## 📌 Прочее",
        "- [ ] **Прочее:** Зайти в «Настройки» → нажать «Папка», чтобы увидеть свои .md-файлы, и при желании подключить Todoist (⭐1)",
        "- [ ] **Прочее:** Попробовать глобальный поиск Ctrl+K и быстрый масштаб интерфейса Ctrl+ / Ctrl- / Ctrl+0 (⭐1)",
        "",
    ]
    return "\n".join(lines)


def _build_tasks_md_en(today: date) -> str:
    yesterday = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    plus_2 = today + timedelta(days=2)
    plus_4 = today + timedelta(days=4)
    plus_7 = today + timedelta(days=7)
    plus_14 = today + timedelta(days=14)

    lines = [
        "# 📊 Tasks & Progress Tracker",
        "",
        "> Welcome to **Markday**! Below are interactive onboarding tasks with live dates.",
        "> Complete, drag-and-drop, and edit them right in the app or directly in Markdown.",
        "",
        "## 🗓 Weekly Tasks",
        f"- [ ] **Home:** Triage overdue work: click «+1d» or «Move all to Today» on the Today tab (⭐1) (⏳ **{_fmt_ru(yesterday)}**)",
        f"- [ ] **Growth:** Complete your first task (click ✓) — watch it move to «Completed Today» with 4s Undo (⭐2) (⏳ **{_fmt_ru(today)}**)",
        f"- [ ] **Work:** Click ▶ on this task to pin it to «Focus Right Now» and start the Pomodoro timer (⭐2) (⏳ **{_fmt_ru(today)}**) (⏰ 14:00)",
        f"- [ ] **Study:** Try smart quick add: type «tomorrow 18:00 #study !2» above and press Enter (⭐1) (⏳ **{_fmt_ru(today)}**)",
        f"- [ ] **Work:** Try smooth Drag-and-Drop: grab this task and drop it onto another day or the top quick-drop strip (⭐2) (⏳ **{_fmt_ru(tomorrow)}**)",
        f"- [ ] **Health:** 30-minute walk — try rescheduling with the «+1d» button (⭐1) (⏳ **{_fmt_ru(tomorrow)}**)",
        f"- [ ] **Home:** Open the «Calendar» tab — inspect your workload heatmap and drag tasks onto lighter days (⭐1) (⏳ **{_fmt_ru(plus_2)}**)",
        f"- [ ] **Growth:** Visit «Media»: add a favorite game, movie, or book, rate it, and check the Tier List (⭐1) (⏳ **{_fmt_ru(plus_4)}**)",
        f"- [ ] **Work:** Weekly goals & tasks review (sample recurring task — try creating your own) (⭐2) (⏳ **{_fmt_ru(plus_7)}**) (🔁 **every week**)",
        "",
        "## 💻 Work",
        f"- [ ] **Work:** Sample future task: see how upcoming dates appear as dedicated day cards in «Tasks» (⭐1) (⏳ **{_fmt_ru(plus_14)}**)",
        "",
        "## 🎓 Study",
        "",
        "## 💪 Health",
        "",
        "## 🏠 Home",
        "",
        "## 🚀 Growth",
        "- [ ] **Growth:** Check «Archive» inside «Tasks» to inspect On-Time vs Late metrics and try «↩ Restore» (⭐1)",
        "",
        "## 📌 Other",
        "- [ ] **Other:** Open «Settings» → click «Folder» to inspect your raw .md files, switch RU/EN, or connect Todoist (⭐1)",
        "- [ ] **Other:** Try global search with Ctrl+K and quick UI scaling with Ctrl+ / Ctrl- / Ctrl+0 (⭐1)",
        "",
    ]
    return "\n".join(lines)


def _build_archive_md(today: date) -> str:
    samples = [
        (today, "Саморазвитие", "Установить и впервые открыть Markday (пример выполненной сегодня задачи)", 2, today),
        (today - timedelta(days=1), "Работа", "Разобрать входящие заметки и составить план недели", 2, today - timedelta(days=1)),
        (today - timedelta(days=2), "Здоровье", "Тренировка / разминка 30 минут", 1, today - timedelta(days=2)),
        (today - timedelta(days=4), "Учёба", "Изучить горячие клавиши и быстрый ввод задач (#сфера !вес)", 1, today - timedelta(days=4)),
        (today - timedelta(days=6), "Быт", "Навести порядок на рабочем столе", 1, today - timedelta(days=6)),
    ]
    return _format_archive_lines(samples, "ru")


def _build_archive_md_en(today: date) -> str:
    samples = [
        (today, "Growth", "Install and launch Markday for the first time (sample completed task)", 2, today),
        (today - timedelta(days=1), "Work", "Triage inbox notes and map out the weekly plan", 2, today - timedelta(days=1)),
        (today - timedelta(days=2), "Health", "30-minute workout / mobility session", 1, today - timedelta(days=2)),
        (today - timedelta(days=4), "Study", "Learn keyboard shortcuts and smart input (#sphere !weight)", 1, today - timedelta(days=4)),
        (today - timedelta(days=6), "Home", "Declutter workspace desk", 1, today - timedelta(days=6)),
    ]
    return _format_archive_lines(samples, "en")


def _format_archive_lines(samples: list[tuple], lang: str) -> str:
    grouped: dict[tuple[int, int], list[str]] = {}
    done_tag = "Completed" if lang == "en" else "Выполнено"
    months = MONTHS_EN if lang == "en" else MONTHS_RU
    for done_d, sphere, title, prio, due_d in samples:
        key = (done_d.year, done_d.month)
        line = (
            f"- [x] **{sphere}:** {title} (⭐{prio}) "
            f"(⏳ **{_fmt_ru(due_d)}**) ({done_tag}: {_fmt_ru(done_d)})"
        )
        grouped.setdefault(key, []).append(line)

    if lang == "en":
        lines = [
            "# 🗄 Completed Tasks Archive",
            "",
            "Updated automatically as you complete tasks. Sorted newest to oldest.",
            "",
            "---",
            "",
        ]
    else:
        lines = [
            "# 🗄 Архив Завершенных Задач",
            "",
            "Пополняется по мере выполнения задач из основного трекера. Сортировка: от новых к старым.",
            "",
            "---",
            "",
        ]
    for year, month in sorted(grouped.keys(), reverse=True):
        lines.append(f"## 📅 {months[month - 1]} {year}")
        lines.append("")
        lines.extend(grouped[(year, month)])
        lines.append("")
    return "\n".join(lines)


def _build_tierlist_seed_files(today: date, lang: str) -> dict[str, str]:
    today_iso = today.isoformat()
    d1 = (today - timedelta(days=5)).isoformat()
    d2 = (today - timedelta(days=12)).isoformat()
    d3 = (today - timedelta(days=20)).isoformat()

    if lang == "en":
        samples = {
            "games": [
                {"title": "Elden Ring", "status": "in_progress", "note": "12 hours played", "added_date": today_iso},
                {"title": "The Witcher 3: Wild Hunt", "status": "completed", "rating": 9.5, "note": "Sample masterpiece in Tier List", "added_date": d1},
            ],
            "movies": [
                {"title": "Inception", "status": "planned", "note": "Drag this card into the sidebar «Now» widget", "added_date": today_iso},
                {"title": "Interstellar", "status": "completed", "rating": 9.5, "note": "Modern sci-fi classic", "added_date": d2},
            ],
            "tv_series": [
                {"title": "Arcane (Season 2)", "status": "planned", "note": "Try clicking 🎲 Roulette for a random pick", "added_date": today_iso},
            ],
            "anime": [
                {"title": "Fullmetal Alchemist", "status": "planned", "note": "Sample planned entry — start or rate anytime", "added_date": today_iso},
            ],
            "manga": [],
            "books": [
                {"title": "Atomic Habits", "status": "in_progress", "note": "28% (click to update)", "added_date": today_iso},
                {"title": "Dune", "status": "completed", "rating": 9, "note": "Sample rated book", "added_date": d3},
            ],
        }
    else:
        samples = {
            "games": [
                {"title": "Elden Ring", "status": "in_progress", "note": "Пройдено 12 часов", "added_date": today_iso},
                {"title": "The Witcher 3: Wild Hunt", "status": "completed", "rating": 9.5, "note": "Пример шедевра в Тир-листе", "added_date": d1},
            ],
            "movies": [
                {"title": "Начало (Inception)", "status": "planned", "note": "Перетащи эту карточку в левый блок «Сейчас»", "added_date": today_iso},
                {"title": "Интерстеллар", "status": "completed", "rating": 9.5, "note": "Лучшая научная фантастика", "added_date": d2},
            ],
            "tv_series": [
                {"title": "Аркейн (2 сезон)", "status": "planned", "note": "Попробуй нажать 🎲 Рулетку для случайного выбора", "added_date": today_iso},
            ],
            "anime": [
                {"title": "Стальной алхимик", "status": "planned", "note": "Пример в планах — можно начать или оценить", "added_date": today_iso},
            ],
            "manga": [],
            "books": [
                {"title": "Атомные привычки", "status": "in_progress", "note": "28% (кликни, чтобы обновить)", "added_date": today_iso},
                {"title": "Дюна", "status": "completed", "rating": 9, "note": "Пример оценённой книги", "added_date": d3},
            ],
        }

    return {
        f"{meta['id']}.md": "".join(render_tierlist_lines(meta, samples.get(meta["id"], [])))
        for meta in BUILTIN_TIERLISTS
    }


def _build_start_here_md() -> str:
    return """# 👋 Добро пожаловать в Markday!

Этот сборник содержит интерактивное обучение прямо внутри приложения.
Все ваши персональные данные хранятся в прозрачных Markdown-файлах в папке `Personal/` рядом с программой:

- `Personal/Tasks/tasks.md` — активные и регулярные задачи
- `Personal/Tasks/archive.md` — история выполненных задач и статистика темпа
- `Personal/TierLists/*.md` — тир-листы (игры, фильмы, сериалы, аниме, манга, книги и свои списки с оценками 0–10)

## 🚀 Что попробовать в первую очередь
1. **Вкладка «Сегодня»:**
   - Возьмите любую задачу в **«Фокус прямо сейчас»** (`▶`) и запустите встроенный Pomodoro-таймер.
   - Закройте задачу (`✓`) — она с анимацией улетит в **«Сделано сегодня»** и пойдёт в **«Пульс темпа»** (в течение 4 секунд действие можно отменить).
   - Слева в блоке **«Сейчас»** уже отображается книга с прогрессом **`28%`** — кликните по ней, чтобы обновить процент или главу прямо в сайдбаре.
2. **Вкладка «Задачи»:**
   - Попробуйте умный ввод: `завтра 18:00 #учёба !2` — сфера, дата, время и вес подхватятся автоматически.
   - Схватите любую задачу мышкой и перетащите на другой день, вверх в панель быстрого сброса или в «Без срока» (при перетаскивании работает прокрутка колёсиком мыши).
   - Зайдите в **«Архив»**, чтобы увидеть метрики соблюдения сроков и вернуть дело кнопкой `↩ Вернуть`.
3. **Вкладка «Календарь»:**
   - Оцените тепловую карту нагрузки по дням (`Месяц` / `Неделя`) и разгружайте перегруженные дни перетаскиванием.
4. **Вкладка «Медиа»:**
   - Перетащите любой фильм/игру из списка прямо в левый блок **«Сейчас»**, крутите `🎲 Рулетку` для выбора на вечер и выставляйте оценки.
5. **Вкладка «Настройки» и горячие клавиши:**
   - Откройте папку со своими `.md`-файлами кнопкой **«Папка»**, переключите язык (`Русский` / `English`) или подключите **Todoist API**.
   - **Голосовой AI-помощник (`F9`)** работает по желанию: вставьте бесплатный Gemini API-ключ из Google AI Studio в **«Настройках»**, если хотите диктовать задачи голосом. Без ключа все остальные функции работают полностью автономно.
   - `Ctrl+K` — глобальный поиск; `Alt+1..5` — быстрое переключение вкладок; `Ctrl +` / `Ctrl -` / `Ctrl 0` — масштаб интерфейса.
"""


def _build_start_here_md_en() -> str:
    return """# 👋 Welcome to Markday!

This guide comes pre-loaded with interactive onboarding items right inside the app.
All your personal data lives in clean, human-readable Markdown files inside `Personal/` next to the executable:

- `Personal/Tasks/tasks.md` — active and recurring tasks
- `Personal/Tasks/archive.md` — completed tasks history and tempo stats
- `Personal/TierLists/*.md` — per-category Tier Lists (games, movies, series, anime, manga, books, and custom lists with `0–10` ratings)

## 🚀 What to try first
1. **Today Tab:**
   - Pin any task to **«Focus Right Now»** (`▶`) and start the built-in Pomodoro timer.
   - Complete a task (`✓`) — watch it move to **«Completed Today»** and **«Tempo Pulse»** (with a 4-second `Undo` button).
   - In the sidebar **«Now»** widget, click the book at **`28%`** to update your reading progress inline.
2. **Tasks Tab:**
   - Try smart quick input: `tomorrow 18:00 #study !2` — sphere, date, time, and weight parse automatically.
   - Drag any task smoothly onto another day, into the quick-drop strip at the top, or into «No date» (mouse wheel scrolling works while dragging).
   - Switch to **«Archive»** to check On-Time vs Late metrics and restore items via `↩ Restore`.
3. **Calendar Tab:**
   - Inspect your daily workload heatmap (`Month` / `Week`) and drag tasks onto lighter days.
4. **Media Tab:**
   - Drag any title straight into the sidebar **«Now»** widget, spin the `🎲 Roulette` for an evening pick, and rate finished titles.
5. **Settings & Shortcuts:**
   - Open your `.md` files via **«Folder»**, switch UI language (`Русский` / `English`), or connect **Todoist API**.
   - **Voice AI Assistant (`F9`)** is completely optional: add a free Gemini API key from Google AI Studio in **Settings** to enable voice commands. Without a key, all core tabs stay 100% offline.
   - `Ctrl+K` — global search; `Alt+1..5` — switch tabs; `Ctrl +` / `Ctrl -` / `Ctrl 0` — adjust UI scale.
"""


def _build_default_config(lang: str = "ru") -> str:
    cfg = {
        "language": lang,
        "theme": "dark",
        "proxy": "",
        "todoist_sync_enabled": False,
        "todoist_sync_interval": 5,
        "close_to_tray": False,
        "autostart": False,
        "ui": {
            "language": lang,
            "theme": "dark",
            "scale": "auto",
            "close_to_tray": False,
        },
        "paths": {
            "tasks_md": os.path.join("Personal", "Tasks", "tasks.md"),
            "archive_md": os.path.join("Personal", "Tasks", "archive.md"),
            "recurring_tasks_md": os.path.join("Personal", "Regular", "recurring_tasks.md"),
            "tierlists_dir": os.path.join("Personal", "TierLists"),
            "media_md": os.path.join("Personal", "Media", "media.md"),
            "media_archive_md": os.path.join("Personal", "Media", "media_archive.md"),
        },
    }
    return json.dumps(cfg, ensure_ascii=False, indent=2)


def _resolve_seed_language(base_dir: str, lang: str | None) -> str:
    if lang and str(lang).strip().lower() in ("ru", "en"):
        return str(lang).strip().lower()
    cfg_path = os.path.join(base_dir, "data", "config.json")
    if os.path.exists(cfg_path):
        try:
            raw = atomic_read_file(cfg_path)
            if raw:
                cfg = json.loads(raw)
                cand = str(cfg.get("ui", {}).get("language", cfg.get("language", ""))).strip().lower()
                if cand in ("ru", "en"):
                    return cand
        except Exception:
            pass
    return detect_system_language()


def _resolve_personal_dir(base_dir: str) -> str:
    cfg_path = os.path.join(base_dir, "data", "config.json")
    if os.path.exists(cfg_path):
        try:
            raw = atomic_read_file(cfg_path)
            if raw:
                cfg = json.loads(raw)
                custom_dir = str(cfg.get("data_dir") or "").strip()
                if custom_dir:
                    cand = custom_dir if os.path.isabs(custom_dir) else os.path.normpath(os.path.join(base_dir, custom_dir))
                    if os.path.isdir(cand):
                        return cand
        except Exception:
            pass
    return os.path.join(base_dir, "Personal")


def ensure_onboarding_seed(base_dir: str, today: date | None = None, lang: str | None = None) -> dict:
    """Seeds sample personal Markdown files and default config if missing (never overwrites)."""
    ref_day = today or date.today()
    effective_lang = _resolve_seed_language(base_dir, lang)
    personal_dir = _resolve_personal_dir(base_dir)
    tierlist_files = _build_tierlist_seed_files(ref_day, effective_lang)
    tierlist_targets = [
        (os.path.join(personal_dir, "TierLists", fn), content)
        for fn, content in tierlist_files.items()
    ]
    if effective_lang == "en":
        targets = [
            (os.path.join(personal_dir, "Tasks", "tasks.md"), _build_tasks_md_en(ref_day)),
            (os.path.join(personal_dir, "Tasks", "archive.md"), _build_archive_md_en(ref_day)),
            *tierlist_targets,
            (os.path.join(personal_dir, "START_HERE.md"), _build_start_here_md_en()),
            (os.path.join(base_dir, "data", "config.json"), _build_default_config("en")),
        ]
    else:
        targets = [
            (os.path.join(personal_dir, "Tasks", "tasks.md"), _build_tasks_md(ref_day)),
            (os.path.join(personal_dir, "Tasks", "archive.md"), _build_archive_md(ref_day)),
            *tierlist_targets,
            (os.path.join(personal_dir, "START_HERE.md"), _build_start_here_md()),
            (os.path.join(base_dir, "data", "config.json"), _build_default_config("ru")),
        ]

    created = []
    for path, content in targets:
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if atomic_write_file(path, content):
                created.append(path)
    return {"created": created, "language": effective_lang}
