"""
Global Spotlight Search Bridge (core/bridges/search_bridge.py).
Searches across Active Tasks, Archive, and Media (active + archive).
"""
from core.bridges.base import BaseBridge
from core.bridges.tasks import archive as tasks_archive
from core import tierlist_store as ts
from core.tasks_parser import (
    classify_task_to_pillar,
    clean_task_display_text,
    get_task_deadline_str,
    get_task_recurrence_str,
    load_tasks_from_file,
)


_DIR_EN = {
    "Работа": "Work",
    "Учёба": "Study",
    "Здоровье": "Health",
    "Быт": "Home",
    "Саморазвитие": "Growth",
    "Прочее": "Other",
}

_MEDIA_CAT_EN = {
    "games": "Games",
    "movies": "Movies",
    "tv_series": "Series",
    "anime": "Anime",
    "manga": "Manga",
    "books": "Books",
}


class SearchBridge(BaseBridge):
    """Unified Ctrl+K search bridge for Tasks, Archive, and Media."""

    def global_search(self, query: str) -> dict:
        if not query or not str(query).strip():
            return {"results": [], "total": 0}

        q = str(query).strip().lower()
        results = []

        with self.lock:
            # 1. Active Tasks
            try:
                _, pending_sections = load_tasks_from_file(exclude_recurring=False)
                for sec_name, tasks in pending_sections:
                    for _, task_text in tasks:
                        clean_title = clean_task_display_text(task_text)
                        direction = classify_task_to_pillar(task_text)
                        dir_en = _DIR_EN.get(direction, "")
                        rec = get_task_recurrence_str(task_text).replace("🔁", "").replace("*", "").strip()
                        if q in f"{clean_title} {direction} {dir_en} {sec_name}".lower():
                            due = get_task_deadline_str(task_text)
                            meta = [direction]
                            if due:
                                meta.append(due)
                            if rec:
                                meta.append(f"повтор: {rec}")
                            results.append({
                                "category": "tasks",
                                "category_label": "Задачи",
                                "title": clean_title,
                                "subtitle": " • ".join(meta),
                                "direction": direction,
                                "due": due,
                                "recurrence": rec,
                                "target_page": "tasks",
                                "filter_direction": direction,
                            })
            except Exception as e:
                print(f"[SearchBridge] Tasks search error: {e}")

            # 2. Archived Tasks
            try:
                arch = tasks_archive.get_archived_tasks("All", "All", "")
                for t in arch.get("tasks", []):
                    dir_en = _DIR_EN.get(t["direction"], "")
                    if q not in f"{t['title']} {t['direction']} {dir_en}".lower():
                        continue
                    results.append({
                        "category": "archive",
                        "category_label": "Архив",
                        "title": t["title"],
                        "subtitle": f"{t['direction']} • {t.get('due') or t.get('month', '')}",
                        "direction": t["direction"],
                        "due": t.get("due", ""),
                        "month": t.get("month", ""),
                        "target_page": "tasks",
                        "task_tab": "completed",
                        "filter_direction": t["direction"],
                    })
                    if sum(1 for r in results if r["category"] == "archive") >= 20:
                        break
            except Exception as e:
                print(f"[SearchBridge] Archive search error: {e}")

            # 3. Tier Lists / Media (Personal Active & Archive)
            try:
                status_ru = {
                    "in_progress": "В процессе",
                    "planned": "В планах",
                    "completed": "Оценено",
                    "dropped": "Дропнуто",
                }
                meta_by_id = {t["id"]: t for t in ts.list_tierlists(include_counts=False)}
                for m in ts.load_all_items():
                    t_meta = meta_by_id.get(m["category"], {})
                    lbl_ru = t_meta.get("name_ru") or m["category"]
                    lbl_en = t_meta.get("name_en") or _MEDIA_CAT_EN.get(m["category"], m["category"])
                    hay = f"{m['title']} {m.get('note', '')} {lbl_ru} {lbl_en}".lower()
                    if q in hay:
                        rating_part = f" • ★ {m['rating']}" if m.get("rating") is not None else ""
                        results.append({
                            "category": "media",
                            "category_label": lbl_ru,
                            "title": m["title"],
                            "subtitle": f"{lbl_ru} • {status_ru.get(m['status'], m['status'])}{rating_part}",
                            "rating": m.get("rating"),
                            "target_page": "media",
                            "media_category": m["category"],
                            "media_status": m["status"],
                        })
            except Exception as e:
                print(f"[SearchBridge] TierLists search error: {e}")

        return {"results": results[:60], "total": len(results)}
