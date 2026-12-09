"""
First-Run Interactive Onboarding Seeder (core/onboarding_seed.py).
Creates localized sample tasks, archive history, media items, START_HERE.md guide,
and default config.json ONLY when target files do not yet exist (zero overwrite).
"""
from datetime import date, timedelta
import json
import os

from core.atomic_io import atomic_write_file
from core.tasks_modules.mutations import MONTHS_RU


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


def _build_archive_md(today: date) -> str:
    samples = [
        (today, "Саморазвитие", "Установить и впервые открыть Markday (пример выполненной сегодня задачи)", 2, today),
        (today - timedelta(days=1), "Работа", "Разобрать входящие заметки и составить план недели", 2, today - timedelta(days=1)),
        (today - timedelta(days=2), "Здоровье", "Тренировка / разминка 30 минут", 1, today - timedelta(days=2)),
        (today - timedelta(days=4), "Учёба", "Изучить горячие клавиши и быстрый ввод задач (#сфера !вес)", 1, today - timedelta(days=4)),
        (today - timedelta(days=6), "Быт", "Навести порядок на рабочем столе", 1, today - timedelta(days=6)),
    ]

    grouped: dict[tuple[int, int], list[str]] = {}
    for done_d, sphere, title, prio, due_d in samples:
        key = (done_d.year, done_d.month)
        line = (
            f"- [x] **{sphere}:** {title} (⭐{prio}) "
            f"(⏳ **{_fmt_ru(due_d)}**) (Выполнено: {_fmt_ru(done_d)})"
        )
        grouped.setdefault(key, []).append(line)

    lines = [
        "# 🗄 Архив Завершенных Задач",
        "",
        "Пополняется по мере выполнения задач из основного трекера. Сортировка: от новых к старым.",
        "",
        "---",
        "",
    ]
    for year, month in sorted(grouped.keys(), reverse=True):
        lines.append(f"## 📅 {MONTHS_RU[month - 1]} {year}")
        lines.append("")
        lines.extend(grouped[(year, month)])
        lines.append("")
    return "\n".join(lines)


def _build_media_md(today: date) -> str:
    today_iso = today.isoformat()
    lines = [
        "# 🎬 Активное медиа",
        "",
        "> Живой список того, что сейчас в процессе или в планах. Редактируется приложением и в Markdown.",
        "",
        "## 🔥 В процессе",
        "| Название | Тип | Прогресс / Заметка | Добавлено |",
        "| :--- | :--- | :--- | :--- |",
        f"| Атомные привычки | Книга | 28% (кликни, чтобы обновить) | {today_iso} |",
        f"| Elden Ring | Игра | Пройдено 12 часов | {today_iso} |",
        "",
        "## 🕒 В планах",
        "| Название | Тип | Заметка | Добавлено |",
        "| :--- | :--- | :--- | :--- |",
        f"| Начало (Inception) | Фильм | Перетащи эту карточку в левый блок «Сейчас» | {today_iso} |",
        f"| Аркейн (2 сезон) | Сериал | Попробуй нажать 🎲 Рулетку для случайного выбора | {today_iso} |",
        f"| Стальной алхимик | Аниме | Пример в планах — можно начать или оценить | {today_iso} |",
        "",
    ]
    return "\n".join(lines)


def _build_media_archive_md(today: date) -> str:
    d1 = (today - timedelta(days=5)).isoformat()
    d2 = (today - timedelta(days=12)).isoformat()
    d3 = (today - timedelta(days=20)).isoformat()
    lines = [
        "# 📦 Архив медиа",
        "",
        "> Завершённые и брошенные игры, фильмы, сериалы, аниме, манга и книги.",
        "",
        "## 🎮 Игры",
        "| Название | Статус | Оценка | Дата | Заметка |",
        "| :--- | :--- | :---: | :--- | :--- |",
        f"| The Witcher 3: Wild Hunt | Пройдено | 9.5 | {d1} | Пример шедевра в Тир-листе |",
        "",
        "## 🎬 Фильмы",
        "| Название | Статус | Оценка | Дата | Заметка |",
        "| :--- | :--- | :---: | :--- | :--- |",
        f"| Интерстеллар | Пройдено | 9.5 | {d2} | Лучшая научная фантастика |",
        "",
        "## 📺 Сериалы",
        "| Название | Статус | Оценка | Дата | Заметка |",
        "| :--- | :--- | :---: | :--- | :--- |",
        "",
        "## ⛩️ Аниме",
        "| Название | Статус | Оценка | Дата | Заметка |",
        "| :--- | :--- | :---: | :--- | :--- |",
        "",
        "## 📖 Манга",
        "| Название | Статус | Оценка | Дата | Заметка |",
        "| :--- | :--- | :---: | :--- | :--- |",
        "",
        "## 📚 Книги",
        "| Название | Статус | Оценка | Дата | Заметка |",
        "| :--- | :--- | :---: | :--- | :--- |",
        f"| Дюна | Пройдено | 9 | {d3} | Пример оценённой книги |",
        "",
    ]
    return "\n".join(lines)


def _build_start_here_md() -> str:
    return """# 👋 Добро пожаловать в Markday!

Этот сборник содержит интерактивное обучение прямо внутри приложения.
Все ваши персональные данные хранятся в прозрачных Markdown-файлах в папке `Personal/` рядом с программой:

- `Personal/Tasks/tasks.md` — активные и регулярные задачи
- `Personal/Tasks/archive.md` — история выполненных задач и статистика темпа
- `Personal/Media/media.md` — активные игры, фильмы, сериалы и книги
- `Personal/Media/media_archive.md` — архив медиа с оценками (0–10) и Тир-листом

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
   - Откройте папку со своими `.md`-файлами кнопкой **«Папка»**, при желании подключите **Todoist API**.
   - `Ctrl+K` — глобальный поиск; `Alt+1..5` — быстрое переключение вкладок; `Ctrl +` / `Ctrl -` / `Ctrl 0` — масштаб интерфейса.
"""


def _build_default_config() -> str:
    cfg = {
        "theme": "dark",
        "proxy": "",
        "todoist_sync_enabled": False,
        "todoist_sync_interval": 5,
        "close_to_tray": False,
        "autostart": False,
        "ui": {
            "theme": "dark",
            "scale": "auto",
            "close_to_tray": False,
        },
        "paths": {
            "tasks_md": os.path.join("Personal", "Tasks", "tasks.md"),
            "archive_md": os.path.join("Personal", "Tasks", "archive.md"),
            "recurring_tasks_md": os.path.join("Personal", "Regular", "recurring_tasks.md"),
            "media_md": os.path.join("Personal", "Media", "media.md"),
            "media_archive_md": os.path.join("Personal", "Media", "media_archive.md"),
        },
    }
    return json.dumps(cfg, ensure_ascii=False, indent=2)


def ensure_onboarding_seed(base_dir: str, today: date | None = None) -> dict:
    """Seeds sample personal Markdown files and default config if missing (never overwrites)."""
    ref_day = today or date.today()
    targets = [
        (os.path.join(base_dir, "Personal", "Tasks", "tasks.md"), _build_tasks_md(ref_day)),
        (os.path.join(base_dir, "Personal", "Tasks", "archive.md"), _build_archive_md(ref_day)),
        (os.path.join(base_dir, "Personal", "Media", "media.md"), _build_media_md(ref_day)),
        (os.path.join(base_dir, "Personal", "Media", "media_archive.md"), _build_media_archive_md(ref_day)),
        (os.path.join(base_dir, "Personal", "START_HERE.md"), _build_start_here_md()),
        (os.path.join(base_dir, "data", "config.json"), _build_default_config()),
    ]
    created = []
    for path, content in targets:
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if atomic_write_file(path, content):
                created.append(path)
    return {"created": created}
