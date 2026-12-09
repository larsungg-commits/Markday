"""
Multi-Project Sync Module (services/sync_modules/multi_projects.py)
Routes tasks from an optional Todoist Media project directly into core.media_store (Personal/Media/media.md).
"""
from datetime import datetime
from core.media_store import add_media_item
from core.tasks_parser import clean_task_display_text
from services.sync_modules.state import safe_print


def sync_multi_projects(projects, tasks, api_instance) -> set:
    """Ingests tasks from Todoist Media project into media.md and closes them on Todoist."""
    handled_task_ids = set()
    if not projects or not tasks or not api_instance:
        return handled_task_ids

    media_project_ids = set()
    for p in projects:
        p_name = getattr(p, "name", "").strip().lower()
        if any(k in p_name for k in ("медиа", "media", "фильмы", "сериалы", "кино", "игры", "книги", "аниме")):
            media_project_ids.add(p.id)

    if not media_project_ids:
        return handled_task_ids

    for t in tasks:
        if t.project_id not in media_project_ids:
            continue
        handled_task_ids.add(t.id)
        clean_title = clean_task_display_text(t.content.strip())
        if not clean_title:
            continue

        low = clean_title.lower()
        cat = "movies"
        if any(k in low for k in ("игра", "game")):
            cat = "games"
        elif any(k in low for k in ("сериал", "сезон", "series")):
            cat = "tv_series"
        elif "аниме" in low:
            cat = "anime"
        elif "манга" in low or "манхва" in low:
            cat = "manga"
        elif "книга" in low:
            cat = "books"

        add_media_item(
            cat,
            {
                "title": clean_title,
                "status": "planned",
                "note": "С телефона",
                "added_date": datetime.now().strftime("%Y-%m-%d"),
            },
        )
        try:
            if hasattr(api_instance, "close_task"):
                api_instance.close_task(task_id=t.id)
            else:
                api_instance.complete_task(task_id=t.id)
        except Exception as e:
            safe_print(f"[MultiProject] Failed to close Todoist media task: {e}")

    return handled_task_ids
