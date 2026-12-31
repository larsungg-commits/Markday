"""
Tier List Markdown Store (core/tierlist_store.py).
Manages per-tierlist Markdown files inside Personal/TierLists/<id>.md (with both Active
and Archive tables in one file), safe one-time migration from legacy Personal/Media/*.md,
custom user tier lists, and friend-shared tier list import/export in TierLists/Shared/.
"""
import copy
import datetime
import json
import os
import random
import re
import threading
from typing import Any, Optional

from core.atomic_io import AtomicFileLock, atomic_read_lines, atomic_write_file
from core.tierlist_assets import remove_unreferenced_assets, resolve_image_src, sanitize_image_ref
from services import storage as cfg_storage

BUILTIN_TIERLISTS: list[dict[str, Any]] = [
    {
        "id": "games",
        "name_ru": "Игры", "name_en": "Games",
        "single_ru": "Игра", "single_en": "Game",
        "verb_ru": "Играю", "verb_en": "Playing",
        "icon": "gamepad", "emoji": "🎮", "color": "#6366F1", "order": 1, "is_builtin": True,
    },
    {
        "id": "movies",
        "name_ru": "Фильмы", "name_en": "Movies",
        "single_ru": "Фильм", "single_en": "Movie",
        "verb_ru": "Смотрю", "verb_en": "Watching",
        "icon": "film", "emoji": "🎬", "color": "#EC4899", "order": 2, "is_builtin": True,
    },
    {
        "id": "tv_series",
        "name_ru": "Сериалы", "name_en": "Series",
        "single_ru": "Сериал", "single_en": "Series",
        "verb_ru": "Смотрю", "verb_en": "Watching",
        "icon": "tv", "emoji": "📺", "color": "#8B5CF6", "order": 3, "is_builtin": True,
    },
    {
        "id": "anime",
        "name_ru": "Аниме", "name_en": "Anime",
        "single_ru": "Аниме", "single_en": "Anime",
        "verb_ru": "Смотрю", "verb_en": "Watching",
        "icon": "sparkles", "emoji": "⛩️", "color": "#F43F5E", "order": 4, "is_builtin": True,
    },
    {
        "id": "manga",
        "name_ru": "Манга", "name_en": "Manga",
        "single_ru": "Манга", "single_en": "Manga",
        "verb_ru": "Читаю", "verb_en": "Reading",
        "icon": "book-open", "emoji": "📖", "color": "#06B6D4", "order": 5, "is_builtin": True,
    },
    {
        "id": "books",
        "name_ru": "Книги", "name_en": "Books",
        "single_ru": "Книга", "single_en": "Book",
        "verb_ru": "Читаю", "verb_en": "Reading",
        "icon": "book", "emoji": "📚", "color": "#10B981", "order": 6, "is_builtin": True,
    },
]

BUILTIN_BY_ID: dict[str, dict[str, Any]] = {d["id"]: d for d in BUILTIN_TIERLISTS}

_LEGACY_CATEGORY_ALIASES = {
    "games": "games", "game": "games", "игры": "games", "игра": "games",
    "movies": "movies", "movie": "movies", "фильмы": "movies", "фильм": "movies", "кино": "movies",
    "tv_series": "tv_series", "series": "tv_series", "сериалы": "tv_series", "сериал": "tv_series",
    "anime": "anime", "аниме": "anime",
    "manga": "manga", "манга": "manga", "манхва": "manga",
    "books": "books", "book": "books", "книги": "books", "книга": "books",
}

_META_COMMENT_RE = re.compile(r"^\s*<!--\s*markday-tierlist:\s*(\{.*?\})\s*-->\s*$")
_SLUG_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_CACHE_LOCK = threading.RLock()
_FILE_PARSE_CACHE: dict[str, tuple[float, dict[str, Any], list[dict[str, Any]]]] = {}
_LAST_CONFIG_MTIME = -1.0
_CACHED_DIRS: Optional[tuple[str, str, str, str]] = None


def invalidate_tierlist_cache(reset_config: bool = False) -> None:
    global _LAST_CONFIG_MTIME, _CACHED_DIRS
    with _CACHE_LOCK:
        _FILE_PARSE_CACHE.clear()
        if reset_config:
            _LAST_CONFIG_MTIME = -1.0
            _CACHED_DIRS = None


def slugify_id(name: str, fallback: str = "tierlist") -> str:
    low = str(name or "").strip().lower()
    out = []
    for ch in low:
        if ch in _SLUG_TRANSLIT:
            out.append(_SLUG_TRANSLIT[ch])
        elif ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(ch)
        elif ch in (" ", "-", "_", "/"):
            out.append("_")
    slug = re.sub(r"_+", "_", "".join(out)).strip("_")
    return slug[:48] or fallback


def normalize_status(status: str) -> str:
    low = str(status or "planned").strip().lower()
    if low in ("in_progress", "watching", "playing", "reading", "active", "в процессе"):
        return "in_progress"
    if low in ("completed", "done", "watched", "finished", "rated", "пройдено", "просмотрено", "прочитано", "завершено", "оценено", "готово"):
        return "completed"
    if low in ("dropped", "drop", "дропнуто", "брошено", "не зашло"):
        return "dropped"
    return "planned"


def escape_cell(val: object) -> str:
    text = str(val or "").replace("\r", " ").replace("\n", " ").strip()
    return text.replace("|", "\\|") if text else "—"


def unescape_cell(val: str) -> str:
    text = val.replace("\\|", "|").strip()
    if text in ("—", "-", ""):
        return ""
    if text.startswith("**") and text.endswith("**") and len(text) > 4:
        text = text[2:-2].strip()
    return text


def split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return []
    return [unescape_cell(p) for p in re.split(r"(?<!\\)\|", stripped[1:-1])]


def is_separator_row(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    return stripped.strip("|").replace("|", "").replace(":", "").replace("-", "").strip() == ""


def parse_rating(raw: object) -> Optional[float]:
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


def parse_input_rating(raw: object) -> tuple[Optional[float], Optional[str]]:
    if raw is None or str(raw).strip() == "":
        return None, None
    parsed = parse_rating(raw)
    if parsed is None:
        return None, "Оценка должна быть от 0 до 10"
    return parsed, None


def format_rating(rating: object) -> str:
    if rating is None or rating == "":
        return "—"
    try:
        return f"{round(float(rating), 2):g}"
    except (TypeError, ValueError):
        return "—"


def resolve_tierlist_dirs() -> tuple[str, str, str, str]:
    """Returns (tierlists_dir, shared_dir, legacy_active_file, legacy_archive_file)."""
    global _LAST_CONFIG_MTIME, _CACHED_DIRS
    cfg_path = cfg_storage.CONFIG_PATH
    base_dir = cfg_storage.BASE_DIR
    cur_mtime = os.path.getmtime(cfg_path) if os.path.exists(cfg_path) else -1.0

    with _CACHE_LOCK:
        if _CACHED_DIRS is not None and cur_mtime == _LAST_CONFIG_MTIME:
            return _CACHED_DIRS

        cfg: dict[str, Any] = {}
        if cur_mtime >= 0:
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                cfg = {}

        def _abs(p: str, default: str) -> str:
            if not p:
                return default
            return os.path.normpath(p if os.path.isabs(p) else os.path.join(base_dir, p))

        raw_data_dir = str(cfg.get("data_dir") or "").strip()
        active_data_dir = _abs(raw_data_dir, os.path.join(base_dir, "Personal"))
        paths = cfg.get("paths", {})
        tierlists_dir = _abs(paths.get("tierlists_dir", ""), os.path.join(active_data_dir, "TierLists"))
        shared_dir = os.path.join(tierlists_dir, "Shared")
        legacy_active = _abs(paths.get("media_md", ""), os.path.join(active_data_dir, "Media", "media.md"))
        legacy_archive = _abs(paths.get("media_archive_md", ""), os.path.join(active_data_dir, "Media", "media_archive.md"))

        _CACHED_DIRS = (tierlists_dir, shared_dir, legacy_active, legacy_archive)
        _LAST_CONFIG_MTIME = cur_mtime
        return _CACHED_DIRS


def parse_legacy_active_lines(lines: list[str]) -> list[dict[str, Any]]:
    """Parses rows from legacy media.md format."""
    items: list[dict[str, Any]] = []
    cur_status = "planned"
    header_seen = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            low = line.lower()
            cur_status = "in_progress" if ("процесс" in low or "progress" in low) else "planned"
            header_seen = False
            continue
        if line.startswith("|"):
            if is_separator_row(line):
                continue
            cells = split_md_row(line)
            if not cells:
                continue
            if not header_seen and cells[0].lower() in ("название", "title"):
                header_seen = True
                continue
            header_seen = True
            title = cells[0]
            if not title:
                continue
            cat_raw = cells[1].strip().lower() if len(cells) > 1 else "movies"
            cat = _LEGACY_CATEGORY_ALIASES.get(cat_raw, "movies")
            items.append({
                "title": title,
                "category": cat,
                "status": cur_status,
                "rating": None,
                "note": cells[2] if len(cells) > 2 else "",
                "added_date": cells[3] if len(cells) > 3 else "",
            })
    return items


def parse_legacy_archive_lines(lines: list[str]) -> list[dict[str, Any]]:
    """Parses rows from legacy media_archive.md format."""
    items: list[dict[str, Any]] = []
    cur_cat = "movies"
    header_seen = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            low = line.lower()
            if "игр" in low or "game" in low:
                cur_cat = "games"
            elif "фильм" in low or "movie" in low:
                cur_cat = "movies"
            elif "сериал" in low or "series" in low:
                cur_cat = "tv_series"
            elif "аниме" in low or "anime" in low:
                cur_cat = "anime"
            elif "манг" in low or "manga" in low:
                cur_cat = "manga"
            elif "книг" in low or "book" in low:
                cur_cat = "books"
            header_seen = False
            continue
        if line.startswith("|"):
            if is_separator_row(line):
                continue
            cells = split_md_row(line)
            if not cells:
                continue
            if not header_seen and cells[0].lower() in ("название", "title"):
                header_seen = True
                continue
            header_seen = True
            title = cells[0]
            if not title:
                continue
            st_raw = cells[1] if len(cells) > 1 else "completed"
            status = "dropped" if ("дроп" in st_raw.lower() or "❌" in st_raw or "drop" in st_raw.lower()) else "completed"
            items.append({
                "title": title,
                "category": cur_cat,
                "status": status,
                "rating": parse_rating(cells[2] if len(cells) > 2 else ""),
                "added_date": cells[3] if len(cells) > 3 else "",
                "note": cells[4] if len(cells) > 4 else "",
            })
    return items


def _default_meta(list_id: str, title_hint: str = "", order_hint: int = 100) -> dict[str, Any]:
    if list_id in BUILTIN_BY_ID:
        return copy.deepcopy(BUILTIN_BY_ID[list_id])
    name = title_hint.strip() or list_id.replace("_", " ").title()
    return {
        "id": list_id,
        "name_ru": name,
        "name_en": name,
        "single_ru": name,
        "single_en": name,
        "verb_ru": "В процессе",
        "verb_en": "In Progress",
        "icon": "star",
        "emoji": "⭐",
        "color": "#6366F1",
        "order": order_hint,
        "is_builtin": False,
    }


def _map_columns(headers: list[str], in_archive: bool) -> dict[str, int]:
    col_map: dict[str, int] = {}
    for idx, h in enumerate(headers):
        low = h.strip().lower()
        if any(k in low for k in ("назван", "title", "имя", "name")):
            col_map.setdefault("title", idx)
        elif any(k in low for k in ("статус", "status")):
            col_map.setdefault("status", idx)
        elif any(k in low for k in ("оцен", "rating", "балл", "score")):
            col_map.setdefault("rating", idx)
        elif any(k in low for k in ("дат", "добав", "date", "added")):
            col_map.setdefault("date", idx)
        elif any(k in low for k in ("замет", "прогресс", "note", "comment")):
            col_map.setdefault("note", idx)
        elif any(k in low for k in ("картин", "фото", "облож", "image", "img", "cover", "poster")):
            col_map.setdefault("image", idx)
    if "title" not in col_map:
        if in_archive:
            col_map = {"title": 0, "status": 1, "rating": 2, "date": 3, "note": 4}
        else:
            col_map = {"title": 0, "status": 1, "note": 2, "date": 3}
    return col_map


def parse_tierlist_lines(lines: list[str], fallback_id: str = "custom", is_shared: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Parses one Markday Tier List .md file (metadata header + Active & Archive tables)."""
    parsed_meta: dict[str, Any] = {}
    h1_title = ""
    items: list[dict[str, Any]] = []
    in_archive = False
    col_map: Optional[dict[str, int]] = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        m_meta = _META_COMMENT_RE.match(line)
        if m_meta and not parsed_meta:
            try:
                raw_meta = json.loads(m_meta.group(1))
                if isinstance(raw_meta, dict):
                    parsed_meta = raw_meta
            except Exception:
                pass
            continue
        if line.startswith("# ") and not h1_title:
            cleaned = re.sub(r"^#\s*", "", line).strip()
            h1_title = re.sub(r"^[^\wА-Яа-яЁё]+", "", cleaned).strip() or cleaned
            continue
        if line.startswith("## "):
            low = line.lower()
            in_archive = any(k in low for k in ("архив", "archive", "заверш", "completed", "дроп", "drop"))
            col_map = None
            continue
        if line.startswith("|"):
            if is_separator_row(line):
                continue
            cells = split_md_row(line)
            if not cells:
                continue
            c0 = cells[0].lower()
            if col_map is None and c0 in ("название", "title", "name", "позиция"):
                col_map = _map_columns(cells, in_archive)
                continue
            if col_map is None:
                col_map = _map_columns([], in_archive)
            title = cells[col_map["title"]] if col_map.get("title", 0) < len(cells) else ""
            if not title:
                continue
            st_idx = col_map.get("status", -1)
            raw_st = cells[st_idx] if 0 <= st_idx < len(cells) else ("completed" if in_archive else "planned")
            status = normalize_status(raw_st)
            if in_archive and status not in ("completed", "dropped"):
                status = "completed"
            rt_idx = col_map.get("rating", -1)
            rating = parse_rating(cells[rt_idx]) if 0 <= rt_idx < len(cells) else None
            dt_idx = col_map.get("date", -1)
            added_date = cells[dt_idx] if 0 <= dt_idx < len(cells) else ""
            nt_idx = col_map.get("note", -1)
            note = cells[nt_idx] if 0 <= nt_idx < len(cells) else ""
            im_idx = col_map.get("image", -1)
            image = sanitize_image_ref(cells[im_idx]) if 0 <= im_idx < len(cells) else ""

            list_id = str(parsed_meta.get("id") or fallback_id)
            items.append({
                "title": title,
                "category": list_id,
                "tierlist_id": list_id,
                "status": status,
                "rating": rating,
                "note": note,
                "added_date": added_date,
                "image": image,
            })

    list_id = str(parsed_meta.get("id") or fallback_id)
    meta = _default_meta(list_id, h1_title)
    for k, v in parsed_meta.items():
        if v is not None:
            meta[k] = v
    meta["id"] = list_id
    meta["is_builtin"] = bool(list_id in BUILTIN_BY_ID and not is_shared)
    for it in items:
        it["category"] = list_id
        it["tierlist_id"] = list_id
    return meta, items


def render_tierlist_lines(meta: dict[str, Any], items: list[dict[str, Any]]) -> list[str]:
    """Serializes metadata header and Active + Archive tables into clean Markdown lines."""
    clean_meta = {
        "id": meta["id"],
        "name_ru": meta.get("name_ru") or meta.get("name_en") or meta["id"],
        "name_en": meta.get("name_en") or meta.get("name_ru") or meta["id"],
        "single_ru": meta.get("single_ru") or meta.get("name_ru") or meta["id"],
        "single_en": meta.get("single_en") or meta.get("name_en") or meta["id"],
        "verb_ru": meta.get("verb_ru") or "В процессе",
        "verb_en": meta.get("verb_en") or "In Progress",
        "icon": meta.get("icon") or "star",
        "emoji": meta.get("emoji") or "⭐",
        "color": meta.get("color") or "#6366F1",
        "order": int(meta.get("order", 100)),
        "is_builtin": bool(meta.get("is_builtin", meta["id"] in BUILTIN_BY_ID)),
    }
    for opt in ("author", "exported_at", "shared_target", "imported_at"):
        if meta.get(opt):
            clean_meta[opt] = str(meta[opt])
    if isinstance(meta.get("aliases"), dict) and meta["aliases"]:
        clean_meta["aliases"] = meta["aliases"]

    active_items = [i for i in items if i["status"] in ("in_progress", "planned")]
    active_items.sort(
        key=lambda x: (
            0 if x["status"] == "in_progress" else 1,
            -(int(x.get("added_date", "").replace("-", "")) if x.get("added_date", "").replace("-", "").isdigit() else 0),
            x.get("title", "").lower(),
        )
    )
    archived_items = [i for i in items if i["status"] in ("completed", "dropped")]
    archived_items.sort(
        key=lambda x: (
            0 if x["status"] == "completed" else 1,
            -(float(x["rating"]) if x.get("rating") is not None else -1.0),
            x.get("title", "").lower(),
        )
    )

    emoji = clean_meta["emoji"]
    title = clean_meta["name_ru"]
    lines = [
        f"<!-- markday-tierlist: {json.dumps(clean_meta, ensure_ascii=False)} -->\n",
        f"# {emoji} {title}\n\n",
    ]
    if clean_meta.get("author"):
        lines.append(f"> Источник / Автор: **{clean_meta['author']}** (Markday Shared Tier List)\n\n")
    else:
        lines.append("> Единый тир-лист Markday (актуальное и архив). Редактируется в приложении, вручную и через AI/MCP.\n\n")

    has_act_img = any(it.get("image") for it in active_items)
    act_hdr = "| Название | Статус | Заметка | Добавлено | Картинка |\n" if has_act_img else "| Название | Статус | Заметка | Добавлено |\n"
    act_sep = "| :--- | :--- | :--- | :--- | :--- |\n" if has_act_img else "| :--- | :--- | :--- | :--- |\n"
    lines.extend(["## 🔥 Актуальное (В процессе и в планах)\n", act_hdr, act_sep])
    for it in active_items:
        st_lbl = "В процессе" if it["status"] == "in_progress" else "В планах"
        img_col = f" {escape_cell(it.get('image', ''))} |" if has_act_img else ""
        lines.append(f"| {escape_cell(it['title'])} | {st_lbl} | {escape_cell(it.get('note', ''))} | {escape_cell(it.get('added_date', ''))} |{img_col}\n")

    has_arch_img = any(it.get("image") for it in archived_items)
    arch_hdr = "| Название | Статус | Оценка | Дата | Заметка | Картинка |\n" if has_arch_img else "| Название | Статус | Оценка | Дата | Заметка |\n"
    arch_sep = "| :--- | :--- | :---: | :--- | :--- | :--- |\n" if has_arch_img else "| :--- | :--- | :---: | :--- | :--- |\n"
    lines.extend(["\n## 🏆 Тир-лист (Оценки и дроп)\n", arch_hdr, arch_sep])
    for it in archived_items:
        st_lbl = "Оценено" if it["status"] == "completed" else "Дропнуто"
        img_col = f" {escape_cell(it.get('image', ''))} |" if has_arch_img else ""
        lines.append(
            f"| {escape_cell(it['title'])} | {st_lbl} | {format_rating(it.get('rating'))} | "
            f"{escape_cell(it.get('added_date', ''))} | {escape_cell(it.get('note', ''))} |{img_col}\n"
        )
    return lines


def read_tierlist_file(filepath: str, fallback_id: str = "", is_shared: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    abs_path = os.path.abspath(filepath)
    fid = fallback_id or os.path.splitext(os.path.basename(abs_path))[0]
    try:
        cur_mtime = os.path.getmtime(abs_path) if os.path.exists(abs_path) else -1.0
        with _CACHE_LOCK:
            cached = _FILE_PARSE_CACHE.get(abs_path)
            if cached and cached[0] == cur_mtime:
                return copy.deepcopy(cached[1]), copy.deepcopy(cached[2])
    except Exception:
        cur_mtime = -1.0

    if not os.path.exists(abs_path):
        meta = _default_meta(fid)
        return meta, []

    lines = atomic_read_lines(abs_path)
    meta, items = parse_tierlist_lines(lines, fallback_id=fid, is_shared=is_shared)
    tl_dir = os.path.dirname(abs_path)
    for it in items:
        it["image_src"] = "" if is_shared else resolve_image_src(it.get("image", ""), tl_dir)
    with _CACHE_LOCK:
        _FILE_PARSE_CACHE[abs_path] = (cur_mtime, copy.deepcopy(meta), copy.deepcopy(items))
    return meta, items


def write_tierlist_file(filepath: str, meta: dict[str, Any], items: list[dict[str, Any]]) -> bool:
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    normalized: list[dict[str, Any]] = []
    list_id = str(meta["id"])
    for it in items:
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        status = normalize_status(it.get("status", "planned"))
        rating = parse_rating(it.get("rating"))
        if status in ("planned", "in_progress"):
            rating = None
        normalized.append({
            "title": title,
            "category": list_id,
            "tierlist_id": list_id,
            "status": status,
            "rating": rating,
            "note": str(it.get("note") or "").strip(),
            "added_date": str(it.get("added_date") or "").strip(),
            "image": sanitize_image_ref(it.get("image", "")),
        })
    lines = render_tierlist_lines(meta, normalized)
    with AtomicFileLock(filepath):
        ok = atomic_write_file(filepath, lines)
    invalidate_tierlist_cache()
    return ok


def _personal_md_files(tierlists_dir: str) -> list[str]:
    if not os.path.isdir(tierlists_dir):
        return []
    return sorted(
        os.path.join(tierlists_dir, fn)
        for fn in os.listdir(tierlists_dir)
        if fn.lower().endswith(".md") and os.path.isfile(os.path.join(tierlists_dir, fn))
    )


def ensure_tierlists_migrated() -> dict[str, Any]:
    """Safely migrates legacy Media/media.md + media_archive.md into TierLists/<id>.md once."""
    tierlists_dir, _, legacy_active, legacy_archive = resolve_tierlist_dirs()
    if _personal_md_files(tierlists_dir):
        return {"status": "already_migrated", "migrated": 0}
    has_legacy = os.path.isfile(legacy_active) or os.path.isfile(legacy_archive)
    if not has_legacy:
        return {"status": "no_legacy", "migrated": 0}

    lock_target = legacy_active if os.path.isfile(legacy_active) else legacy_archive
    with AtomicFileLock(lock_target):
        if _personal_md_files(tierlists_dir):
            return {"status": "already_migrated", "migrated": 0}

        legacy_items: list[dict[str, Any]] = []
        if os.path.isfile(legacy_active):
            legacy_items.extend(parse_legacy_active_lines(atomic_read_lines(legacy_active)))
        if os.path.isfile(legacy_archive):
            legacy_items.extend(parse_legacy_archive_lines(atomic_read_lines(legacy_archive)))

        grouped: dict[str, list[dict[str, Any]]] = {b["id"]: [] for b in BUILTIN_TIERLISTS}
        for it in legacy_items:
            cat = it.get("category", "movies")
            grouped.setdefault(cat, grouped["movies"]).append(it)

        os.makedirs(tierlists_dir, exist_ok=True)
        written = 0
        for meta in BUILTIN_TIERLISTS:
            target = os.path.join(tierlists_dir, f"{meta['id']}.md")
            if not write_tierlist_file(target, meta, grouped.get(meta["id"], [])):
                return {"status": "error", "message": f"Migration write failed: {target}"}

        for meta in BUILTIN_TIERLISTS:
            target = os.path.join(tierlists_dir, f"{meta['id']}.md")
            _, check_items = read_tierlist_file(target, meta["id"])
            written += len(check_items)

        if written != len(legacy_items):
            return {"status": "error", "message": f"Count mismatch after migration: {written} vs {len(legacy_items)}"}

        backup_dir = os.path.join(os.path.dirname(lock_target), "_backup_v2")
        os.makedirs(backup_dir, exist_ok=True)
        for src_path in (legacy_active, legacy_archive):
            if not os.path.isfile(src_path):
                continue
            bak_path = os.path.join(backup_dir, f"{os.path.basename(src_path)}.migrated.bak")
            with open(src_path, "rb") as rf:
                raw_bytes = rf.read()
            with open(bak_path, "wb") as wf:
                wf.write(raw_bytes)
            if os.path.getsize(bak_path) != len(raw_bytes):
                return {"status": "error", "message": f"Backup verification failed: {bak_path}"}
            os.remove(src_path)

        invalidate_tierlist_cache()
        return {"status": "migrated", "migrated": written}


def _personal_tierlist_records() -> list[tuple[str, dict[str, Any], list[dict[str, Any]]]]:
    ensure_tierlists_migrated()
    tierlists_dir, _, _, _ = resolve_tierlist_dirs()
    records_by_id: dict[str, tuple[str, dict[str, Any], list[dict[str, Any]]]] = {}

    for fp in _personal_md_files(tierlists_dir):
        stem = os.path.splitext(os.path.basename(fp))[0]
        meta, items = read_tierlist_file(fp, fallback_id=stem)
        records_by_id[meta["id"]] = (fp, meta, items)

    for builtin in BUILTIN_TIERLISTS:
        bid = builtin["id"]
        if bid not in records_by_id:
            fp = os.path.join(tierlists_dir, f"{bid}.md")
            records_by_id[bid] = (fp, copy.deepcopy(builtin), [])

    ordered = sorted(records_by_id.values(), key=lambda r: (int(r[1].get("order", 100)), r[1].get("name_ru", "").lower()))
    return ordered


def resolve_tierlist_id(id_or_alias: str, default: str = "movies") -> str:
    raw = str(id_or_alias or "").strip()
    if not raw:
        return default
    low = raw.lower()
    if low == "all":
        return "all"
    if low in _LEGACY_CATEGORY_ALIASES:
        return _LEGACY_CATEGORY_ALIASES[low]
    for _, meta, _ in _personal_tierlist_records():
        if meta["id"].lower() == low:
            return meta["id"]
        if str(meta.get("name_ru", "")).strip().lower() == low:
            return meta["id"]
        if str(meta.get("name_en", "")).strip().lower() == low:
            return meta["id"]
        if str(meta.get("single_ru", "")).strip().lower() == low:
            return meta["id"]
        if str(meta.get("single_en", "")).strip().lower() == low:
            return meta["id"]
    return default


def list_tierlists(include_counts: bool = True) -> list[dict[str, Any]]:
    records = _personal_tierlist_records()
    out: list[dict[str, Any]] = []
    for fp, meta, items in records:
        row = dict(meta)
        row["filepath"] = fp
        if include_counts:
            row["count"] = len(items)
            row["active_count"] = sum(1 for i in items if i["status"] in ("planned", "in_progress"))
            row["archive_count"] = sum(1 for i in items if i["status"] in ("completed", "dropped"))
        out.append(row)
    return out


def create_tierlist(
    name_ru: str,
    name_en: str = "",
    icon: str = "star",
    color: str = "#6366F1",
    verb_ru: str = "В процессе",
    verb_en: str = "In Progress",
    single_ru: str = "",
    single_en: str = "",
    emoji: str = "⭐",
) -> dict[str, Any]:
    title_ru = str(name_ru or "").strip()
    if not title_ru:
        return {"status": "error", "message": "Название тир-листа не может быть пустым"}
    title_en = str(name_en or "").strip() or title_ru

    existing = {r[1]["id"]: r for r in _personal_tierlist_records()}
    base_slug = slugify_id(title_en if title_en.isascii() else title_ru, "custom")
    slug = base_slug
    idx = 2
    while slug in existing:
        slug = f"{base_slug}_{idx}"
        idx += 1

    max_order = max((int(r[1].get("order", 0)) for r in existing.values()), default=6)
    tierlists_dir, _, _, _ = resolve_tierlist_dirs()
    filepath = os.path.join(tierlists_dir, f"{slug}.md")
    meta = {
        "id": slug,
        "name_ru": title_ru,
        "name_en": title_en,
        "single_ru": str(single_ru or "").strip() or title_ru,
        "single_en": str(single_en or "").strip() or title_en,
        "verb_ru": str(verb_ru or "").strip() or "В процессе",
        "verb_en": str(verb_en or "").strip() or "In Progress",
        "icon": str(icon or "star").strip(),
        "emoji": str(emoji or "⭐").strip(),
        "color": str(color or "#6366F1").strip(),
        "order": max_order + 1,
        "is_builtin": False,
    }
    if write_tierlist_file(filepath, meta, []):
        return {"status": "ok", "tierlist": {**meta, "filepath": filepath, "count": 0}}
    return {"status": "error", "message": "Не удалось создать файл тир-листа"}


def update_tierlist_meta(tierlist_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    resolved = resolve_tierlist_id(tierlist_id, "")
    if not resolved or resolved == "all":
        return {"status": "error", "message": "Тир-лист не найден"}
    for fp, meta, items in _personal_tierlist_records():
        if meta["id"] != resolved:
            continue
        for key in ("name_ru", "name_en", "single_ru", "single_en", "verb_ru", "verb_en", "icon", "emoji", "color"):
            if key in patch and str(patch[key] or "").strip():
                meta[key] = str(patch[key]).strip()
        if "order" in patch and patch["order"] is not None:
            meta["order"] = int(patch["order"])
        if write_tierlist_file(fp, meta, items):
            return {"status": "ok", "tierlist": meta}
        return {"status": "error", "message": "Ошибка записи файла"}
    return {"status": "error", "message": "Тир-лист не найден"}


def reorder_tierlists(ordered_ids: list[str]) -> dict[str, Any]:
    records = {meta["id"]: (fp, meta, items) for fp, meta, items in _personal_tierlist_records()}
    seen: set[str] = set()
    rank = 1
    for raw_id in ordered_ids or []:
        tid = resolve_tierlist_id(raw_id, "")
        if tid in records and tid not in seen:
            fp, meta, items = records[tid]
            meta["order"] = rank
            write_tierlist_file(fp, meta, items)
            seen.add(tid)
            rank += 1
    for tid, (fp, meta, items) in records.items():
        if tid not in seen:
            meta["order"] = rank
            write_tierlist_file(fp, meta, items)
            rank += 1
    return {"status": "ok"}


def delete_tierlist(tierlist_id: str) -> dict[str, Any]:
    resolved = resolve_tierlist_id(tierlist_id, "")
    if not resolved or resolved == "all":
        return {"status": "error", "message": "Тир-лист не найден"}
    if resolved in BUILTIN_BY_ID:
        return {"status": "error", "message": "Базовый тир-лист нельзя удалить (можно переименовать в Настройках)"}
    for fp, meta, tl_items in _personal_tierlist_records():
        if meta["id"] == resolved:
            old_imgs = [it.get("image", "") for it in tl_items if it.get("image")]
            if os.path.isfile(fp):
                with AtomicFileLock(fp):
                    os.remove(fp)
            invalidate_tierlist_cache()
            if old_imgs:
                remove_unreferenced_assets(resolve_tierlist_dirs()[0], old_imgs, load_all_items())
            return {"status": "ok"}
    return {"status": "error", "message": "Тир-лист не найден"}


def get_all_items_grouped() -> dict[str, list[dict[str, Any]]]:
    return {meta["id"]: items for _, meta, items in _personal_tierlist_records()}


def get_tierlist_items(tierlist_id: str = "all") -> Any:
    grouped = get_all_items_grouped()
    if tierlist_id and str(tierlist_id).strip().lower() != "all":
        resolved = resolve_tierlist_id(tierlist_id)
        return grouped.get(resolved, [])
    return grouped


def load_all_items() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for _, _, items in _personal_tierlist_records():
        out.extend(items)
    return out


def get_active_summary() -> tuple[list[dict[str, Any]], int]:
    in_progress: list[dict[str, Any]] = []
    planned_count = 0
    for _, meta, items in _personal_tierlist_records():
        for it in items:
            if it["status"] == "in_progress":
                enriched = dict(it)
                enriched["category_label"] = meta.get("single_ru") or meta.get("name_ru") or meta["id"]
                enriched["verb_ru"] = meta.get("verb_ru", "В процессе")
                enriched["verb_en"] = meta.get("verb_en", "In Progress")
                enriched["color"] = meta.get("color", "#6366F1")
                in_progress.append(enriched)
            elif it["status"] == "planned":
                planned_count += 1
    return in_progress, planned_count


def _find_record(
    tierlist_id: str,
    default: Optional[str] = None,
) -> Optional[tuple[str, dict[str, Any], list[dict[str, Any]]]]:
    raw = str(tierlist_id or "").strip()
    eff_default = "movies" if (default is None and not raw) else (default or "")
    resolved = resolve_tierlist_id(raw, default=eff_default)
    if not resolved or resolved == "all":
        return None
    for fp, meta, items in _personal_tierlist_records():
        if meta["id"] == resolved:
            return fp, meta, items
    return None


def add_item(tierlist_id: str, item: dict[str, Any]) -> dict[str, Any]:
    try:
        rec = _find_record(tierlist_id)
        if not rec:
            return {"status": "error", "message": f"Тир-лист «{tierlist_id}» не найден"}
        fp, meta, items = rec
        title = str(item.get("title", "")).strip()
        if not title:
            return {"status": "error", "message": "Название не может быть пустым"}
        status = normalize_status(item.get("status", "planned"))
        rating, rating_err = parse_input_rating(item.get("rating"))
        if rating_err:
            return {"status": "error", "message": rating_err}
        if rating is not None and status in ("planned", "in_progress"):
            status = "completed"
        if any(ex["title"].lower() == title.lower() for ex in items):
            return {"status": "error", "message": f"«{title}» уже есть в списке"}
        items.append({
            "title": title,
            "category": meta["id"],
            "tierlist_id": meta["id"],
            "status": status,
            "rating": rating,
            "note": str(item.get("note") or "").strip(),
            "added_date": str(item.get("added_date") or datetime.date.today().isoformat()).strip(),
            "image": sanitize_image_ref(item.get("image", "")),
        })
        return {"status": "ok"} if write_tierlist_file(fp, meta, items) else {"status": "error", "message": "Не удалось сохранить тир-лист"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def update_item(tierlist_id: str, original_title: str, updated_item: dict[str, Any]) -> dict[str, Any]:
    try:
        target_low = str(original_title or "").strip().lower()
        records = _personal_tierlist_records()
        resolved = resolve_tierlist_id(tierlist_id)
        src_rec = next((r for r in records if r[1]["id"] == resolved), None)
        idx_found = -1
        if src_rec:
            idx_found = next((i for i, it in enumerate(src_rec[2]) if it["title"].lower() == target_low), -1)
        if idx_found == -1:
            for r in records:
                idx = next((i for i, it in enumerate(r[2]) if it["title"].lower() == target_low), -1)
                if idx != -1:
                    src_rec, idx_found = r, idx
                    break
        if src_rec is None or idx_found == -1:
            return {"status": "error", "message": "Тайтл не найден"}

        src_fp, src_meta, src_items = src_rec
        prev = src_items[idx_found]
        new_id = resolve_tierlist_id(updated_item.get("category") or src_meta["id"], src_meta["id"])
        raw_new_status = updated_item.get("status")
        new_status = normalize_status(raw_new_status or prev["status"])
        if "rating" in updated_item:
            new_rating, rating_err = parse_input_rating(updated_item.get("rating"))
            if rating_err:
                return {"status": "error", "message": rating_err}
            if new_rating is not None and not raw_new_status and prev["status"] in ("planned", "in_progress"):
                new_status = "completed"
        else:
            new_rating = prev.get("rating")
        if new_status in ("planned", "in_progress"):
            new_rating = None

        if "added_date" in updated_item:
            new_date = str(updated_item.get("added_date") or "").strip()
        elif prev["status"] in ("planned", "in_progress") and new_status in ("completed", "dropped"):
            new_date = datetime.date.today().isoformat()
        else:
            new_date = str(prev.get("added_date") or "").strip()

        new_entry = {
            "title": str(updated_item.get("title") or prev["title"]).strip(),
            "category": new_id,
            "tierlist_id": new_id,
            "status": new_status,
            "rating": new_rating,
            "note": str(updated_item.get("note") if "note" in updated_item else prev.get("note", "")).strip(),
            "added_date": new_date,
            "image": sanitize_image_ref(updated_item.get("image") if "image" in updated_item else prev.get("image", "")),
        }

        if new_id == src_meta["id"]:
            src_items[idx_found] = new_entry
            ok = write_tierlist_file(src_fp, src_meta, src_items)
        else:
            dst_rec = _find_record(new_id)
            if not dst_rec:
                return {"status": "error", "message": "Целевой тир-лист не найден"}
            dst_fp, dst_meta, dst_items = dst_rec
            src_items.pop(idx_found)
            dst_items.append(new_entry)
            ok = write_tierlist_file(src_fp, src_meta, src_items) and write_tierlist_file(dst_fp, dst_meta, dst_items)
        if ok and prev.get("image") and prev.get("image") != new_entry["image"]:
            remove_unreferenced_assets(resolve_tierlist_dirs()[0], [prev["image"]], load_all_items())
        return {"status": "ok"} if ok else {"status": "error", "message": "Ошибка записи файла"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_item(tierlist_id: str, title: str) -> dict[str, Any]:
    rec = _find_record(tierlist_id)
    if not rec:
        return {"status": "error", "message": "Тайтл не найден"}
    fp, meta, items = rec
    low = str(title or "").strip().lower()
    old_imgs = [it.get("image", "") for it in items if it["title"].lower() == low and it.get("image")]
    kept = [it for it in items if it["title"].lower() != low]
    if len(kept) == len(items):
        return {"status": "error", "message": "Тайтл не найден"}
    ok = write_tierlist_file(fp, meta, kept)
    if ok and old_imgs:
        remove_unreferenced_assets(resolve_tierlist_dirs()[0], old_imgs, load_all_items())
    return {"status": "ok"} if ok else {"status": "error", "message": "Ошибка записи файла"}


def pick_random_planned(tierlist_id: str = "all") -> dict[str, Any]:
    records = _personal_tierlist_records()
    resolved = resolve_tierlist_id(tierlist_id) if (tierlist_id and tierlist_id != "all") else "all"
    pool: list[dict[str, Any]] = []
    for _, meta, items in records:
        if resolved != "all" and meta["id"] != resolved:
            continue
        for it in items:
            if it["status"] == "planned":
                copy_it = dict(it)
                copy_it["category_label"] = meta.get("single_ru") or meta.get("name_ru") or meta["id"]
                pool.append(copy_it)
    if not pool:
        return {"status": "empty", "item": None}
    return {"status": "ok", "item": random.choice(pool), "pool_size": len(pool)}


# Re-export sharing/comparison APIs from modular core/tierlist_sharing.py
from core.tierlist_sharing import (  # noqa: E402, F401
    copy_shared_item_to_personal,
    delete_shared_tierlist,
    export_tierlist_markdown,
    get_shared_comparison,
    import_shared_tierlist,
    link_shared_aliases,
    list_shared_tierlists,
)
