"""
Media & Tier-List Compatibility Facade (core/media_store.py).
Routes all default storage operations to the per-list Markdown engine
(core.tierlist_store in Personal/TierLists/*.md) while preserving explicit-path
2-file helpers for legacy callers and unit tests.
"""
import copy
import datetime
import json
import os
import random
import threading
from typing import Optional

from core import tierlist_store as ts
from core.atomic_io import AtomicFileLock, atomic_read_lines, atomic_write_file
from services import storage as cfg_storage

_MEDIA_CACHE_LOCK = threading.RLock()
_MEDIA_PARSE_CACHE: dict[str, tuple[float, list[dict]]] = {}
_last_media_config_mtime = -1.0

MEDIA_DIR = os.path.join(cfg_storage.BASE_DIR, "Personal", "Media")
MEDIA_ACTIVE_FILE = os.path.join(MEDIA_DIR, "media.md")
MEDIA_ARCHIVE_FILE = os.path.join(MEDIA_DIR, "media_archive.md")

CATEGORIES = [
    {"key": c["id"], "label": c["name_ru"], "singular": c["single_ru"], "archive_header": f"## {c['emoji']} {c['name_ru']}"}
    for c in ts.BUILTIN_TIERLISTS
]
CATEGORY_KEYS = [c["key"] for c in CATEGORIES]
KEY_TO_SINGULAR = {c["key"]: c["singular"] for c in CATEGORIES}
KEY_TO_LABEL = {c["key"]: c["label"] for c in CATEGORIES}


def invalidate_media_cache(reset_config: bool = False):
    global _last_media_config_mtime
    with _MEDIA_CACHE_LOCK:
        _MEDIA_PARSE_CACHE.clear()
        if reset_config:
            _last_media_config_mtime = -1.0
    ts.invalidate_tierlist_cache(reset_config=reset_config)


def resolve_media_paths():
    global MEDIA_DIR, MEDIA_ACTIVE_FILE, MEDIA_ARCHIVE_FILE, _last_media_config_mtime
    ts.resolve_tierlist_dirs()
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


def normalize_category(cat: str) -> str:
    return ts.resolve_tierlist_id(cat, default="movies")


def normalize_status(status: str) -> str:
    return ts.normalize_status(status)


def _is_default_mode(active_path: Optional[str], archive_path: Optional[str]) -> bool:
    return active_path is None and archive_path is None


def _effective_paths(active_path: Optional[str] = None, archive_path: Optional[str] = None) -> tuple[str, str]:
    if active_path is None or archive_path is None:
        resolve_media_paths()
    return (
        MEDIA_ACTIVE_FILE if active_path is None else active_path,
        MEDIA_ARCHIVE_FILE if archive_path is None else archive_path,
    )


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
    items = ts.parse_legacy_active_lines(lines) if lines else []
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
    items = ts.parse_legacy_archive_lines(lines) if lines else []
    with _MEDIA_CACHE_LOCK:
        _MEDIA_PARSE_CACHE[abs_path] = (cur_mtime, copy.deepcopy(items))
    return items


def _write_all_items(items: list[dict], active_path: str, archive_path: str) -> bool:
    in_progress = [i for i in items if i["status"] == "in_progress"]
    planned = sorted(
        [i for i in items if i["status"] == "planned"],
        key=lambda x: (x.get("added_date", ""), x["title"].lower()),
        reverse=True,
    )
    archived = [i for i in items if i["status"] in ("completed", "dropped")]

    active_lines = [
        "# 🎬 Активное медиа\n\n",
        "> Живой список того, что сейчас в процессе или в планах. Редактируется приложением и ИИ.\n\n",
    ]
    for sec_title, col_note, sec_items in (
        ("## 🔥 В процессе", "Прогресс / Заметка", in_progress),
        ("\n## 🕒 В планах", "Заметка", planned),
    ):
        active_lines.extend([
            f"{sec_title}\n",
            f"| Название | Тип | {col_note} | Добавлено |\n",
            "| :--- | :--- | :--- | :--- |\n",
        ])
        for it in sec_items:
            active_lines.append(
                f"| {ts.escape_cell(it['title'])} | {KEY_TO_SINGULAR.get(it['category'], it['category'])} | "
                f"{ts.escape_cell(it.get('note', ''))} | {ts.escape_cell(it.get('added_date', ''))} |\n"
            )

    archive_lines = [
        "# 📦 Архив медиа\n\n",
        "> Завершённые и брошенные игры, фильмы, сериалы, аниме, манга и книги.\n\n",
    ]
    for cat_meta in CATEGORIES:
        cat_items = sorted(
            [i for i in archived if i["category"] == cat_meta["key"]],
            key=lambda x: (
                0 if x["status"] == "completed" else 1,
                -(float(x["rating"]) if x.get("rating") is not None else -1.0),
                x.get("title", "").lower(),
            ),
        )
        archive_lines.extend([
            f"{cat_meta['archive_header']}\n",
            "| Название | Статус | Оценка | Дата | Заметка |\n",
            "| :--- | :--- | :---: | :--- | :--- |\n",
        ])
        for it in cat_items:
            st_lbl = "Пройдено" if it["status"] == "completed" else "Дропнуто"
            archive_lines.append(
                f"| {ts.escape_cell(it['title'])} | {st_lbl} | {ts.format_rating(it.get('rating'))} | "
                f"{ts.escape_cell(it.get('added_date', ''))} | {ts.escape_cell(it.get('note', ''))} |\n"
            )
        archive_lines.append("\n")

    with AtomicFileLock(active_path):
        with AtomicFileLock(archive_path):
            ok1 = atomic_write_file(active_path, active_lines)
            ok2 = atomic_write_file(archive_path, archive_lines)
            invalidate_media_cache()
            return ok1 and ok2


def load_all_media(active_path: Optional[str] = None, archive_path: Optional[str] = None) -> list[dict]:
    if _is_default_mode(active_path, archive_path):
        return ts.load_all_items()
    act, arch = _effective_paths(active_path, archive_path)
    with AtomicFileLock(act):
        with AtomicFileLock(arch):
            return _parse_active_file(act) + _parse_archive_file(arch)


def save_all_media(items: list[dict], active_path: Optional[str] = None, archive_path: Optional[str] = None) -> bool:
    if _is_default_mode(active_path, archive_path):
        grouped = {t["id"]: [] for t in ts.list_tierlists(include_counts=False)}
        for it in items:
            cid = ts.resolve_tierlist_id(it.get("category", "movies"))
            grouped.setdefault(cid, []).append(it)
        ok = True
        for meta in ts.list_tierlists(include_counts=False):
            ok = ts.write_tierlist_file(meta["filepath"], meta, grouped.get(meta["id"], [])) and ok
        return ok
    act, arch = _effective_paths(active_path, archive_path)
    normalized = []
    for it in items:
        title = str(it.get("title", "")).strip()
        if not title:
            continue
        status = normalize_status(it.get("status", "planned"))
        rating = ts.parse_rating(it.get("rating"))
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
    return _write_all_items(normalized, act, arch)


def get_media_items(category: str = "all", active_path: Optional[str] = None, archive_path: Optional[str] = None):
    if _is_default_mode(active_path, archive_path):
        return ts.get_tierlist_items(category)
    act, arch = _effective_paths(active_path, archive_path)
    all_items = load_all_media(act, arch)
    grouped = {k: [] for k in CATEGORY_KEYS}
    for it in all_items:
        grouped.setdefault(it["category"], []).append(it)
    if category and category != "all":
        return grouped.get(normalize_category(category), [])
    return grouped


def get_active_media_summary(active_path: Optional[str] = None) -> tuple[list[dict], int]:
    if active_path is None:
        return ts.get_active_summary()
    act, _ = _effective_paths(active_path, "")
    all_items = _parse_active_file(act)
    in_prog = []
    planned_count = 0
    for it in all_items:
        if it["status"] == "in_progress":
            enriched = dict(it)
            enriched["category_label"] = KEY_TO_SINGULAR.get(it["category"], it["category"])
            in_prog.append(enriched)
        elif it["status"] == "planned":
            planned_count += 1
    return in_prog, planned_count


def get_in_progress_media(active_path: Optional[str] = None, archive_path: Optional[str] = None) -> list[dict]:
    in_prog, _ = get_active_media_summary(active_path)
    return in_prog


def add_media_item(category: str, item: dict, active_path: Optional[str] = None, archive_path: Optional[str] = None) -> dict:
    if _is_default_mode(active_path, archive_path):
        return ts.add_item(category, item)
    act, arch = _effective_paths(active_path, archive_path)
    cat = normalize_category(category)
    title = str(item.get("title", "")).strip()
    if not title:
        return {"status": "error", "message": "Название не может быть пустым"}
    status = normalize_status(item.get("status", "planned"))
    rating, rating_err = ts.parse_input_rating(item.get("rating"))
    if rating_err:
        return {"status": "error", "message": rating_err}
    if rating is not None and status in ("planned", "in_progress"):
        status = "completed"
    items = load_all_media(act, arch)
    if any(ex["category"] == cat and ex["title"].lower() == title.lower() for ex in items):
        return {"status": "error", "message": f"«{title}» уже есть в категории"}
    items.append({
        "title": title,
        "category": cat,
        "status": status,
        "rating": rating,
        "note": str(item.get("note") or "").strip(),
        "added_date": str(item.get("added_date") or datetime.date.today().isoformat()).strip(),
    })
    return {"status": "ok"} if save_all_media(items, act, arch) else {"status": "error", "message": "Не удалось сохранить медиа"}


def update_media_item(category: str, original_title: str, updated_item: dict, active_path: Optional[str] = None, archive_path: Optional[str] = None) -> dict:
    if _is_default_mode(active_path, archive_path):
        return ts.update_item(category, original_title, updated_item)
    act, arch = _effective_paths(active_path, archive_path)
    old_cat = normalize_category(category)
    target_title = str(original_title or "").strip().lower()
    items = load_all_media(act, arch)
    idx_found = next((i for i, it in enumerate(items) if it["category"] == old_cat and it["title"].lower() == target_title), -1)
    if idx_found == -1:
        idx_found = next((i for i, it in enumerate(items) if it["title"].lower() == target_title), -1)
    if idx_found == -1:
        return {"status": "error", "message": "Тайтл не найден"}
    prev = items[idx_found]
    new_cat = normalize_category(updated_item.get("category") or old_cat)
    new_status = normalize_status(updated_item.get("status") or prev["status"])
    if "rating" in updated_item:
        new_rating, rating_err = ts.parse_input_rating(updated_item.get("rating"))
        if rating_err:
            return {"status": "error", "message": rating_err}
    else:
        new_rating = prev.get("rating")
    if "added_date" in updated_item:
        new_date = str(updated_item.get("added_date") or "").strip()
    elif prev["status"] in ("planned", "in_progress") and new_status in ("completed", "dropped"):
        new_date = datetime.date.today().isoformat()
    else:
        new_date = str(prev.get("added_date") or "").strip()
    items[idx_found] = {
        "title": str(updated_item.get("title") or prev["title"]).strip(),
        "category": new_cat,
        "status": new_status,
        "rating": new_rating,
        "note": str(updated_item.get("note") if "note" in updated_item else prev.get("note", "")).strip(),
        "added_date": new_date,
    }
    return {"status": "ok"} if save_all_media(items, act, arch) else {"status": "error", "message": "Ошибка записи файла"}


def update_media_progress(category: str, title: str, note: str, active_path: Optional[str] = None, archive_path: Optional[str] = None) -> dict:
    return update_media_item(category, title, {"note": note}, active_path=active_path, archive_path=archive_path)


def delete_media_item(category: str, title: str, active_path: Optional[str] = None, archive_path: Optional[str] = None) -> dict:
    if _is_default_mode(active_path, archive_path):
        return ts.delete_item(category, title)
    act, arch = _effective_paths(active_path, archive_path)
    cat = normalize_category(category)
    target_title = str(title or "").strip().lower()
    items = load_all_media(act, arch)
    kept = [it for it in items if not (it["category"] == cat and it["title"].lower() == target_title)]
    if len(kept) == len(items):
        return {"status": "error", "message": "Тайтл не найден"}
    return {"status": "ok"} if save_all_media(kept, act, arch) else {"status": "error", "message": "Ошибка записи файла"}


def pick_random_planned(category: str = "all", active_path: Optional[str] = None) -> dict:
    if active_path is None:
        return ts.pick_random_planned(category)
    act, _ = _effective_paths(active_path, "")
    pool = [it for it in _parse_active_file(act) if it["status"] == "planned"]
    if category and category != "all":
        norm_cat = normalize_category(category)
        pool = [it for it in pool if it["category"] == norm_cat]
    if not pool:
        return {"status": "empty", "item": None}
    chosen = dict(random.choice(pool))
    chosen["category_label"] = KEY_TO_SINGULAR.get(chosen["category"], chosen["category"])
    return {"status": "ok", "item": chosen, "pool_size": len(pool)}
