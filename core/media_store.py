"""
Single-Source-of-Truth Markdown Store for Media (core/media_store.py).
Stores active items (in_progress, planned) in Personal/Media/media.md
and archived items (completed, dropped) in Personal/Media/media_archive.md.
"""
import copy
import datetime
import json
import os
import random
import re
import threading
from typing import Optional

from core.atomic_io import AtomicFileLock, atomic_read_lines, atomic_write_file
from services import storage as cfg_storage

_MEDIA_CACHE_LOCK = threading.RLock()
_MEDIA_PARSE_CACHE: dict[str, tuple[float, list[dict]]] = {}
_last_media_config_mtime = -1.0


def invalidate_media_cache(reset_config: bool = False):
    global _last_media_config_mtime
    with _MEDIA_CACHE_LOCK:
        _MEDIA_PARSE_CACHE.clear()
        if reset_config:
            _last_media_config_mtime = -1.0


MEDIA_DIR = os.path.join(cfg_storage.BASE_DIR, "Personal", "Media")
MEDIA_ACTIVE_FILE = os.path.join(MEDIA_DIR, "media.md")
MEDIA_ARCHIVE_FILE = os.path.join(MEDIA_DIR, "media_archive.md")


def resolve_media_paths():
    global MEDIA_DIR, MEDIA_ACTIVE_FILE, MEDIA_ARCHIVE_FILE, _last_media_config_mtime
    try:
        cfg_path = cfg_storage.CONFIG_PATH
        if not os.path.exists(cfg_path):
            return
        cur_mtime = os.path.getmtime(cfg_path)
        with _MEDIA_CACHE_LOCK:
            if cur_mtime == _last_media_config_mtime:
                return
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            base_dir = cfg_storage.BASE_DIR
            paths = cfg.get("paths", {})

            def _resolve(p, default):
                if not p:
                    return default
                if not os.path.isabs(p):
                    return os.path.normpath(os.path.join(base_dir, p))
                return os.path.normpath(p)

            MEDIA_ACTIVE_FILE = _resolve(paths.get("media_md"), os.path.join(base_dir, "Personal", "Media", "media.md"))
            MEDIA_ARCHIVE_FILE = _resolve(paths.get("media_archive_md"), os.path.join(base_dir, "Personal", "Media", "media_archive.md"))
            MEDIA_DIR = os.path.dirname(MEDIA_ACTIVE_FILE)
            _last_media_config_mtime = cur_mtime
    except Exception:
        pass


def _effective_paths(active_path: Optional[str] = None, archive_path: Optional[str] = None) -> tuple[str, str]:
    if active_path is None or archive_path is None:
        resolve_media_paths()
    return (
        MEDIA_ACTIVE_FILE if active_path is None else active_path,
        MEDIA_ARCHIVE_FILE if archive_path is None else archive_path,
    )

CATEGORIES = [
    {"key": "games", "label": "Игры", "singular": "Игра", "archive_header": "## 🎮 Игры"},
    {"key": "movies", "label": "Фильмы", "singular": "Фильм", "archive_header": "## 🎬 Фильмы"},
    {"key": "tv_series", "label": "Сериалы", "singular": "Сериал", "archive_header": "## 📺 Сериалы"},
    {"key": "anime", "label": "Аниме", "singular": "Аниме", "archive_header": "## ⛩️ Аниме"},
    {"key": "manga", "label": "Манга", "singular": "Манга", "archive_header": "## 📖 Манга"},
    {"key": "books", "label": "Книги", "singular": "Книга", "archive_header": "## 📚 Книги"},
]

CATEGORY_KEYS = [c["key"] for c in CATEGORIES]
KEY_TO_SINGULAR = {c["key"]: c["singular"] for c in CATEGORIES}
KEY_TO_LABEL = {c["key"]: c["label"] for c in CATEGORIES}
KEY_TO_ARCHIVE_HEADER = {c["key"]: c["archive_header"] for c in CATEGORIES}

_ALIAS_TO_KEY = {
    "games": "games", "game": "games", "игры": "games", "игра": "games",
    "movies": "movies", "movie": "movies", "фильмы": "movies", "фильм": "movies", "кино": "movies",
    "tv_series": "tv_series", "series": "tv_series", "сериалы": "tv_series", "сериал": "tv_series",
    "anime": "anime", "аниме": "anime",
    "manga": "manga", "манга": "manga", "манхва": "manga",
    "books": "books", "book": "books", "книги": "books", "книга": "books",
}


def normalize_category(cat: str) -> str:
    if not cat:
        return "movies"
    low = str(cat).strip().lower()
    return _ALIAS_TO_KEY.get(low, "movies")


def normalize_status(status: str) -> str:
    low = str(status or "planned").strip().lower()
    if low in ("in_progress", "watching", "playing", "reading", "в процессе"):
        return "in_progress"
    if low in ("completed", "done", "watched", "пройдено", "просмотрено", "прочитано"):
        return "completed"
    if low in ("dropped", "drop", "дропнуто", "брошено", "не зашло"):
        return "dropped"
    return "planned"


def _escape_cell(val: object) -> str:
    text = str(val or "").replace("\r", " ").replace("\n", " ").strip()
    if not text:
        return "—"
    return text.replace("|", "\\|")


def _unescape_cell(val: str) -> str:
    text = val.replace("\\|", "|").strip()
    if text in ("—", "-", ""):
        return ""
    if text.startswith("**") and text.endswith("**") and len(text) > 4:
        text = text[2:-2].strip()
    return text


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return []
    inner = stripped[1:-1]
    parts = re.split(r"(?<!\\)\|", inner)
    return [_unescape_cell(p) for p in parts]


def _is_separator_row(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    inner = stripped.strip("|").replace("|", "").replace(":", "").replace("-", "").strip()
    return inner == ""


def _parse_rating(raw: object) -> Optional[float]:
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    cleaned = str(raw).replace(",", ".").replace("**", "").strip()
    if not cleaned or cleaned in ("—", "-"):
        return None
    try:
        val = float(cleaned)
        return round(val, 2) if 0.0 <= val <= 10.0 else None
    except (TypeError, ValueError):
        return None


def _parse_input_rating(raw: object) -> tuple[Optional[float], Optional[str]]:
    if raw is None or str(raw).strip() == "":
        return None, None
    parsed = _parse_rating(raw)
    if parsed is None:
        return None, "Оценка должна быть от 0 до 10"
    return parsed, None


def _parse_active_file(active_path: Optional[str] = None) -> list[dict]:
    active_path, _ = _effective_paths(active_path, "")
    abs_path = os.path.abspath(active_path)
    try:
        cur_mtime = os.path.getmtime(abs_path) if os.path.exists(abs_path) else -1.0
        with _MEDIA_CACHE_LOCK:
            cached = _MEDIA_PARSE_CACHE.get(abs_path)
            if cached and cached[0] == cur_mtime:
                return copy.deepcopy(cached[1])
    except Exception:
        cur_mtime = -1.0

    lines = atomic_read_lines(active_path)
    if not lines:
        return []

    items = []
    current_status = "planned"
    header_seen = False

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            low = line.lower()
            current_status = "in_progress" if ("процесс" in low or "progress" in low) else "planned"
            header_seen = False
            continue
        if line.startswith("|"):
            if _is_separator_row(line):
                continue
            cells = _split_md_row(line)
            if not cells:
                continue
            if not header_seen and cells[0].lower() in ("название", "title"):
                header_seen = True
                continue
            header_seen = True
            title = cells[0]
            if not title:
                continue
            cat = normalize_category(cells[1] if len(cells) > 1 else "movies")
            note = cells[2] if len(cells) > 2 else ""
            added_date = cells[3] if len(cells) > 3 else ""
            items.append({
                "title": title,
                "category": cat,
                "status": current_status,
                "rating": None,
                "note": note,
                "added_date": added_date,
            })
    with _MEDIA_CACHE_LOCK:
        _MEDIA_PARSE_CACHE[abs_path] = (cur_mtime, copy.deepcopy(items))
    return items


def _parse_archive_file(archive_path: Optional[str] = None) -> list[dict]:
    _, archive_path = _effective_paths("", archive_path)
    abs_path = os.path.abspath(archive_path)
    try:
        cur_mtime = os.path.getmtime(abs_path) if os.path.exists(abs_path) else -1.0
        with _MEDIA_CACHE_LOCK:
            cached = _MEDIA_PARSE_CACHE.get(abs_path)
            if cached and cached[0] == cur_mtime:
                return copy.deepcopy(cached[1])
    except Exception:
        cur_mtime = -1.0

    lines = atomic_read_lines(archive_path)
    if not lines:
        return []

    items = []
    current_cat = "movies"
    header_seen = False

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            low = line.lower()
            if "игр" in low or "game" in low:
                current_cat = "games"
            elif "фильм" in low or "movie" in low:
                current_cat = "movies"
            elif "сериал" in low or "series" in low:
                current_cat = "tv_series"
            elif "аниме" in low or "anime" in low:
                current_cat = "anime"
            elif "манг" in low or "manga" in low:
                current_cat = "manga"
            elif "книг" in low or "book" in low:
                current_cat = "books"
            header_seen = False
            continue
        if line.startswith("|"):
            if _is_separator_row(line):
                continue
            cells = _split_md_row(line)
            if not cells:
                continue
            if not header_seen and cells[0].lower() in ("название", "title"):
                header_seen = True
                continue
            header_seen = True
            title = cells[0]
            if not title:
                continue
            status_raw = cells[1] if len(cells) > 1 else "completed"
            status = "dropped" if ("дроп" in status_raw.lower() or "❌" in status_raw or "drop" in status_raw.lower()) else "completed"
            rating = _parse_rating(cells[2] if len(cells) > 2 else "")
            added_date = cells[3] if len(cells) > 3 else ""
            note = cells[4] if len(cells) > 4 else ""
            items.append({
                "title": title,
                "category": current_cat,
                "status": status,
                "rating": rating,
                "note": note,
                "added_date": added_date,
            })
    with _MEDIA_CACHE_LOCK:
        _MEDIA_PARSE_CACHE[abs_path] = (cur_mtime, copy.deepcopy(items))
    return items


def _format_rating(rating) -> str:
    if rating is None or rating == "":
        return "—"
    try:
        return f"{round(float(rating), 2):g}"
    except (TypeError, ValueError):
        return "—"


def _write_all_items(
    items: list[dict],
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> bool:
    active_path, archive_path = _effective_paths(active_path, archive_path)
    in_progress = [i for i in items if i["status"] == "in_progress"]
    planned = [i for i in items if i["status"] == "planned"]
    archived = [i for i in items if i["status"] in ("completed", "dropped")]

    active_lines = [
        "# 🎬 Активное медиа\n\n",
        "> Живой список того, что сейчас в процессе или в планах. Редактируется приложением и ИИ.\n\n",
    ]
    sorted_planned = sorted(planned, key=lambda x: (x.get("added_date", ""), x["title"].lower()), reverse=True)
    for sec_title, col_note, sec_items in (
        ("## 🔥 В процессе", "Прогресс / Заметка", in_progress),
        ("\n## 🕒 В планах", "Заметка", sorted_planned),
    ):
        active_lines.extend([
            f"{sec_title}\n",
            f"| Название | Тип | {col_note} | Добавлено |\n",
            "| :--- | :--- | :--- | :--- |\n",
        ])
        for it in sec_items:
            active_lines.append(
                f"| {_escape_cell(it['title'])} | {KEY_TO_SINGULAR[it['category']]} | "
                f"{_escape_cell(it.get('note', ''))} | {_escape_cell(it.get('added_date', ''))} |\n"
            )

    archive_lines = [
        "# 📦 Архив медиа\n\n",
        "> Завершённые и брошенные игры, фильмы, сериалы, аниме, манга и книги.\n\n",
    ]
    for cat_meta in CATEGORIES:
        cat_key = cat_meta["key"]
        cat_items = [i for i in archived if i["category"] == cat_key]
        cat_items.sort(
            key=lambda x: (
                0 if x["status"] == "completed" else 1,
                -(float(x["rating"]) if x.get("rating") is not None else -1.0),
                x.get("title", "").lower(),
            )
        )
        archive_lines.append(f"{cat_meta['archive_header']}\n")
        archive_lines.append("| Название | Статус | Оценка | Дата | Заметка |\n")
        archive_lines.append("| :--- | :--- | :---: | :--- | :--- |\n")
        for it in cat_items:
            st_label = "Пройдено" if it["status"] == "completed" else "Дропнуто"
            archive_lines.append(
                f"| {_escape_cell(it['title'])} | {st_label} | {_format_rating(it.get('rating'))} | "
                f"{_escape_cell(it.get('added_date', ''))} | {_escape_cell(it.get('note', ''))} |\n"
            )
        archive_lines.append("\n")

    with AtomicFileLock(active_path):
        with AtomicFileLock(archive_path):
            ok1 = atomic_write_file(active_path, active_lines)
            ok2 = atomic_write_file(archive_path, archive_lines)
            invalidate_media_cache()
            return ok1 and ok2


def load_all_media(
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> list[dict]:
    """Loads all media items cleanly from active + archive Markdown files."""
    active_path, archive_path = _effective_paths(active_path, archive_path)
    with AtomicFileLock(active_path):
        with AtomicFileLock(archive_path):
            return _parse_active_file(active_path) + _parse_archive_file(archive_path)


def save_all_media(
    items: list[dict],
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> bool:
    """Normalizes and persists all media items cleanly into media.md and media_archive.md."""
    active_path, archive_path = _effective_paths(active_path, archive_path)
    normalized = []
    for it in items:
        title = str(it.get("title", "")).strip()
        if not title:
            continue
        status = normalize_status(it.get("status", "planned"))
        rating = _parse_rating(it.get("rating"))
        if status in ("planned", "in_progress"):
            rating = None
        normalized.append({
            "title": title,
            "category": normalize_category(it.get("category", "movies")),
            "status": status,
            "rating": rating,
            "note": str(it.get("note") or "").strip(),
            "added_date": str(it.get("added_date") or "").strip(),
        })
    return _write_all_items(normalized, active_path, archive_path)


def get_media_items(
    category: str = "all",
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
):
    """Returns categorized media dictionary (or list for a single category)."""
    active_path, archive_path = _effective_paths(active_path, archive_path)
    all_items = load_all_media(active_path, archive_path)
    grouped = {k: [] for k in CATEGORY_KEYS}
    for it in all_items:
        grouped[it["category"]].append(it)

    if category and category != "all":
        norm_cat = normalize_category(category)
        return grouped.get(norm_cat, [])
    return grouped


def get_active_media_summary(active_path: Optional[str] = None) -> tuple[list[dict], int]:
    """Returns (in_progress_list, planned_count) reading only media.md."""
    active_path, _ = _effective_paths(active_path, "")
    all_items = _parse_active_file(active_path)
    in_progress = []
    planned_count = 0
    for it in all_items:
        if it["status"] == "in_progress":
            enriched = dict(it)
            enriched["category_label"] = KEY_TO_SINGULAR[it["category"]]
            in_progress.append(enriched)
        elif it["status"] == "planned":
            planned_count += 1
    return in_progress, planned_count


def get_in_progress_media(
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> list[dict]:
    """Returns flat list of media items currently in progress (for Today Hub)."""
    in_progress, _ = get_active_media_summary(active_path)
    return in_progress


def add_media_item(
    category: str,
    item: dict,
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> dict:
    try:
        active_path, archive_path = _effective_paths(active_path, archive_path)
        cat = normalize_category(category)
        title = str(item.get("title", "")).strip()
        if not title:
            return {"status": "error", "message": "Название не может быть пустым"}

        status = normalize_status(item.get("status", "planned"))
        rating, rating_err = _parse_input_rating(item.get("rating"))
        if rating_err:
            return {"status": "error", "message": rating_err}
        if rating is not None and status in ("planned", "in_progress"):
            status = "completed"

        items = load_all_media(active_path, archive_path)
        for existing in items:
            if existing["category"] == cat and existing["title"].lower() == title.lower():
                return {"status": "error", "message": f"«{title}» уже есть в категории"}

        items.append({
            "title": title,
            "category": cat,
            "status": status,
            "rating": rating,
            "note": str(item.get("note") or "").strip(),
            "added_date": str(item.get("added_date") or datetime.date.today().isoformat()).strip(),
        })
        if save_all_media(items, active_path, archive_path):
            return {"status": "ok"}
        return {"status": "error", "message": "Не удалось сохранить медиа"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def update_media_item(
    category: str,
    original_title: str,
    updated_item: dict,
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> dict:
    try:
        active_path, archive_path = _effective_paths(active_path, archive_path)
        old_cat = normalize_category(category)
        target_title = str(original_title or "").strip().lower()
        items = load_all_media(active_path, archive_path)

        idx_found = -1
        for idx, it in enumerate(items):
            if it["category"] == old_cat and it["title"].lower() == target_title:
                idx_found = idx
                break
        if idx_found == -1:
            for idx, it in enumerate(items):
                if it["title"].lower() == target_title:
                    idx_found = idx
                    break

        if idx_found == -1:
            return {"status": "error", "message": "Тайтл не найден"}

        prev = items[idx_found]
        new_cat = normalize_category(updated_item.get("category") or old_cat)
        new_status = normalize_status(updated_item.get("status") or prev["status"])
        if "rating" in updated_item:
            new_rating, rating_err = _parse_input_rating(updated_item.get("rating"))
            if rating_err:
                return {"status": "error", "message": rating_err}
        else:
            new_rating = prev.get("rating")
        if "added_date" in updated_item:
            new_added_date = str(updated_item.get("added_date") or "").strip()
        elif prev["status"] in ("planned", "in_progress") and new_status in ("completed", "dropped"):
            new_added_date = datetime.date.today().isoformat()
        else:
            new_added_date = str(prev.get("added_date") or "").strip()
        items[idx_found] = {
            "title": str(updated_item.get("title") or prev["title"]).strip(),
            "category": new_cat,
            "status": new_status,
            "rating": new_rating,
            "note": str(updated_item.get("note") if "note" in updated_item else prev.get("note", "")).strip(),
            "added_date": new_added_date,
        }

        if save_all_media(items, active_path, archive_path):
            return {"status": "ok"}
        return {"status": "error", "message": "Ошибка записи файла"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def update_media_progress(
    category: str,
    title: str,
    note: str,
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> dict:
    """Quickly updates progress/note for an active media item."""
    return update_media_item(
        category,
        title,
        {"note": note},
        active_path=active_path,
        archive_path=archive_path,
    )


def delete_media_item(
    category: str,
    title: str,
    active_path: Optional[str] = None,
    archive_path: Optional[str] = None,
) -> dict:
    try:
        active_path, archive_path = _effective_paths(active_path, archive_path)
        cat = normalize_category(category)
        target_title = str(title or "").strip().lower()
        items = load_all_media(active_path, archive_path)
        new_items = [
            it for it in items
            if not (it["category"] == cat and it["title"].lower() == target_title)
        ]
        if len(new_items) == len(items):
            return {"status": "error", "message": "Тайтл не найден"}
        if save_all_media(new_items, active_path, archive_path):
            return {"status": "ok"}
        return {"status": "error", "message": "Ошибка записи файла"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def pick_random_planned(
    category: str = "all",
    active_path: Optional[str] = None,
) -> dict:
    """Returns a random planned item (filtered by category if specified)."""
    active_path, _ = _effective_paths(active_path, "")
    active = _parse_active_file(active_path)
    pool = [it for it in active if it["status"] == "planned"]
    if category and category != "all":
        norm_cat = normalize_category(category)
        pool = [it for it in pool if it["category"] == norm_cat]
    if not pool:
        return {"status": "empty", "item": None}
    chosen = dict(random.choice(pool))
    chosen["category_label"] = KEY_TO_SINGULAR[chosen["category"]]
    return {"status": "ok", "item": chosen, "pool_size": len(pool)}
