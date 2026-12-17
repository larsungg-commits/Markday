"""
MCP Tools & Resources Adapter for Markday (core/mcp_tools.py).
Exposes Single-Source-of-Truth Markdown tasks, archive, media, search,
and storage info to external MCP clients (Claude Desktop, Cursor, Antigravity).
"""
import os
from typing import Any

from core import media_store
from core.bridges.hub_bridge import HubBridge
from core.bridges.search_bridge import SearchBridge
from core.bridges.tasks import crud as tasks_crud, time_blocking
from core.directions import get_direction_meta
from core.tasks_modules import storage as tasks_storage
from services import settings_service

SPHERES_ENUM = [
    "Работа",
    "Учёба",
    "Здоровье",
    "Быт",
    "Саморазвитие",
    "Прочее",
    "Work",
    "Study",
    "Health",
    "Home",
    "Growth",
    "Other",
]

MEDIA_CATEGORIES = ["games", "movies", "tv_series", "anime", "manga", "books"]

TOOLS = [
    {
        "name": "get_today_summary",
        "description": "Get Markday Today Hub summary: overdue, today, in-progress tasks, completed today feed, in-progress media, and stats.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_tasks",
        "description": "List active tasks from tasks.md with optional sphere, text query, and bucket filters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sphere": {"type": "string", "description": "Life sphere (RU or EN: Work, Study, Health, Home, Growth, Other)."},
                "query": {"type": "string", "description": "Case-insensitive substring filter for task titles."},
                "bucket": {
                    "type": "string",
                    "enum": ["all", "in_progress", "overdue", "today", "tomorrow", "upcoming", "no_date"],
                    "description": "Optional date/status bucket filter.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "add_task",
        "description": "Add a new task to tasks.md under a life sphere.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Task title."},
                "sphere": {"type": "string", "enum": SPHERES_ENUM, "description": "Life sphere (RU or EN alias)."},
                "due": {"type": "string", "description": "Due date in YYYY-MM-DD or DD.MM.YYYY format."},
                "priority": {"type": "integer", "minimum": 1, "maximum": 3, "description": "Priority level 1..3."},
                "recurrence": {"type": "string", "description": "Optional recurrence text (e.g. 'every week', 'каждый день')."},
                "task_time": {"type": "string", "description": "Optional time (HH:MM)."},
            },
            "required": ["title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "complete_task",
        "description": "Complete an active task by ID or title and move it to archive.md (or advance recurrence).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id_or_title": {"type": "string", "description": "Task UUID or exact/partial title."}
            },
            "required": ["task_id_or_title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "edit_task",
        "description": "Edit an existing active task's title, sphere, due date, priority, recurrence, or time while preserving omitted fields and Todoist ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id_or_title": {"type": "string", "description": "Task UUID or exact title."},
                "title": {"type": "string", "description": "Updated task title (omit to keep current)."},
                "sphere": {"type": "string", "enum": SPHERES_ENUM, "description": "Updated life sphere (RU or EN alias)."},
                "due": {"type": "string", "description": "Updated due date YYYY-MM-DD or DD.MM.YYYY, or '' to clear (omit to keep current)."},
                "priority": {"type": "integer", "minimum": 1, "maximum": 3, "description": "Updated priority 1..3 (omit to keep current)."},
                "recurrence": {"type": "string", "description": "Updated recurrence text, or '' to clear (omit to keep current)."},
                "task_time": {"type": "string", "description": "Updated time HH:MM, or '' to clear (omit to keep current)."},
            },
            "required": ["task_id_or_title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "add_subtask",
        "description": "Add a checklist subtask under an existing active task in tasks.json and tasks.md.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id_or_title": {"type": "string", "description": "Parent task UUID or exact title."},
                "subtask_title": {"type": "string", "description": "Subtask text."},
            },
            "required": ["task_id_or_title", "subtask_title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "toggle_subtask",
        "description": "Toggle checked status of an existing subtask by subtask ID or title.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id_or_title": {"type": "string", "description": "Parent task UUID or exact title."},
                "subtask_id_or_title": {"type": "string", "description": "Subtask UUID or exact title."},
            },
            "required": ["task_id_or_title", "subtask_id_or_title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_task",
        "description": "Reschedule or clear due date / time for an active task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "Task UUID or title."},
                "due": {"type": "string", "description": "New due date YYYY-MM-DD, or empty string '' to remove due date."},
                "task_time": {"type": "string", "description": "New time HH:MM, or empty string '' to remove time."},
            },
            "required": ["task_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_media",
        "description": "List items from media.md and media_archive.md with optional category and status filters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["all", *MEDIA_CATEGORIES, "series"]},
                "status": {"type": "string", "enum": ["planned", "in_progress", "completed", "dropped"]},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "add_media",
        "description": "Add a game, movie, series, anime, manga, or book to Markday Media Library.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": [*MEDIA_CATEGORIES, "series"]},
                "title": {"type": "string"},
                "status": {"type": "string", "enum": ["planned", "in_progress", "completed", "dropped"]},
                "rating": {"type": "number", "minimum": 0, "maximum": 10},
                "note": {"type": "string"},
            },
            "required": ["category", "title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "update_media_progress",
        "description": "Update note/progress, status, or rating of an existing media item.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": [*MEDIA_CATEGORIES, "series"]},
                "title": {"type": "string"},
                "note": {"type": "string"},
                "status": {"type": "string", "enum": ["planned", "in_progress", "completed", "dropped"]},
                "rating": {"type": "number", "minimum": 0, "maximum": 10},
            },
            "required": ["category", "title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_markday",
        "description": "Search across active tasks, archive, and media items.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keyword or phrase."}
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_storage_info",
        "description": "Get active Markday data directory, cloud sync mode, language, and Markdown file paths.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]

_RESOURCES = [
    ("markday://tasks", "Markday Active Tasks", "Active Markdown tasks file (tasks.md)", "tasks_md"),
    ("markday://archive", "Markday Tasks Archive", "Completed Markdown tasks archive (archive.md)", "archive_md"),
    ("markday://media", "Markday Active Media", "Active Markdown media tracker (media.md)", "media_md"),
    ("markday://media_archive", "Markday Media Archive", "Completed/dropped Markdown media archive (media_archive.md)", "media_archive_md"),
]


def _normalize_sphere(sphere: str | None) -> str:
    raw = str(sphere or "").strip()
    if not raw or raw.lower() in ("all", "все"):
        return "All"
    return get_direction_meta(raw)["id"]


def _normalize_media_category(category: str | None) -> str:
    raw = str(category or "").strip().lower()
    if raw in ("", "all"):
        return "all"
    if raw == "series":
        raw = "tv_series"
    return media_store.normalize_category(raw)


def _match_task_bucket(task: dict, bucket: str) -> bool:
    if not bucket or bucket == "all":
        return True
    delta = task.get("days_delta")
    if bucket == "in_progress":
        return bool(task.get("is_in_progress"))
    if bucket == "overdue":
        return bool(task.get("is_overdue"))
    if bucket == "today":
        return delta == 0
    if bucket == "tomorrow":
        return delta == 1
    if bucket == "upcoming":
        return delta is not None and delta > 0
    if bucket == "no_date":
        return not task.get("due_iso")
    return True


def _find_task_record(task_id_or_title: str) -> dict | None:
    key = str(task_id_or_title or "").strip()
    if not key:
        return None
    low = key.lower()
    sections = tasks_crud.get_tasks("All", "")
    all_tasks = [t for sec in sections for t in sec.get("tasks", [])]
    for t in all_tasks:
        if str(t.get("id", "")) == key:
            return t
    for t in all_tasks:
        if t.get("title", "").strip().lower() == low:
            return t
    return None


def _resolve_task_id(task_id_or_title: str) -> str:
    rec = _find_task_record(task_id_or_title)
    if rec:
        return str(rec.get("id", ""))
    return str(task_id_or_title or "").strip()


def _slim_task(task: dict) -> dict:
    return {
        "id": task.get("id", ""),
        "title": task.get("title", ""),
        "sphere": task.get("direction", "Прочее"),
        "due_iso": task.get("due_iso", ""),
        "time": task.get("time", ""),
        "priority": task.get("priority", 1),
        "is_in_progress": bool(task.get("is_in_progress")),
        "is_overdue": bool(task.get("is_overdue")),
        "is_today": bool(task.get("is_today")),
        "is_recurring": bool(task.get("is_recurring")),
        "recurrence": task.get("recurrence", ""),
        "subtasks": task.get("subtasks", []),
    }


def dispatch_tool(name: str, arguments: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
    """Executes an MCP tool call and returns (result_dict, is_error)."""
    args = arguments if isinstance(arguments, dict) else {}
    try:
        if name == "get_today_summary":
            hub = HubBridge().get_hub_data()
            focus = hub.get("focus_tasks", [])
            cfg = settings_service.get_settings()
            summary = {
                "date": hub.get("today_iso"),
                "overdue": [_slim_task(t) for t in focus if t.get("bucket") == "overdue"],
                "today": [_slim_task(t) for t in focus if t.get("bucket") == "today"],
                "in_progress": [_slim_task(t) for t in focus if t.get("bucket") == "in_progress"],
                "completed_today": hub.get("completed_today", []),
                "in_progress_media": hub.get("in_progress_media", []),
                "stats": hub.get("stats", {}),
                "data_dir": cfg.get("data_dir", ""),
            }
            return summary, False

        if name == "list_tasks":
            sphere = _normalize_sphere(args.get("sphere"))
            query = str(args.get("query") or "").strip()
            bucket = str(args.get("bucket") or "all").strip().lower()
            sections = tasks_crud.get_tasks(sphere, query)
            items = [_slim_task(t) for sec in sections for t in sec.get("tasks", []) if _match_task_bucket(t, bucket)]
            return {"tasks": items, "count": len(items)}, False

        if name == "add_task":
            title = str(args.get("title") or "").strip()
            if not title:
                return {"status": "error", "message": "title is required"}, True
            sphere = _normalize_sphere(args.get("sphere"))
            if sphere == "All":
                sphere = "Прочее"
            rec = str(args.get("recurrence") or "").strip()
            if rec.lower() in ("once", "none"):
                rec = ""
            res = tasks_crud.add_task(
                title=title,
                sphere=sphere,
                due=str(args.get("due") or "").strip(),
                priority=int(args.get("priority") or 1),
                recurrence=rec,
                task_time=str(args.get("task_time") or "").strip(),
            )
            return res, res.get("status") != "ok"

        if name == "complete_task":
            key = str(args.get("task_id_or_title") or "").strip()
            if not key:
                return {"status": "error", "message": "task_id_or_title is required"}, True
            res = tasks_crud.complete_task(key)
            return res, res.get("status") != "ok"

        if name == "edit_task":
            key = str(args.get("task_id_or_title") or "").strip()
            if not key:
                return {"status": "error", "message": "task_id_or_title is required"}, True
            existing = _find_task_record(key)
            if not existing:
                return {"status": "error", "message": f"Task not found: {key}"}, True

            new_title = str(args["title"]).strip() if args.get("title") is not None else existing.get("title", "")
            if not new_title:
                return {"status": "error", "message": "title cannot be empty"}, True

            if args.get("sphere") is not None:
                new_sphere = _normalize_sphere(args.get("sphere"))
                if new_sphere == "All":
                    new_sphere = "Прочее"
            else:
                new_sphere = existing.get("direction", "Прочее")

            new_due = str(args["due"] or "").strip() if "due" in args else str(existing.get("due_iso") or "")
            new_priority = int(args["priority"]) if args.get("priority") is not None else int(existing.get("priority") or 1)

            if "recurrence" in args:
                rec_val = str(args["recurrence"] or "").strip()
                new_recurrence = "" if rec_val.lower() in ("", "none", "once") else rec_val
            else:
                new_recurrence = None

            if "task_time" in args:
                new_time = str(args["task_time"] or "").strip()
            else:
                new_time = None

            res = tasks_crud.edit_task(
                task_id_or_title=str(existing.get("id", key)),
                new_title=new_title,
                new_sphere=new_sphere,
                new_due=new_due,
                new_priority=new_priority,
                raw_title=existing.get("raw_title", ""),
                new_recurrence=new_recurrence,
                new_time=new_time,
            )
            return res, res.get("status") != "ok"

        if name == "add_subtask":
            key = str(args.get("task_id_or_title") or "").strip()
            sub_title = str(args.get("subtask_title") or "").strip()
            if not key or not sub_title:
                return {"status": "error", "message": "task_id_or_title and subtask_title are required"}, True
            task_id = _resolve_task_id(key)
            res = tasks_crud.add_subtask(task_id, sub_title)
            tasks_storage.invalidate_tasks_file_cache()
            return res, res.get("status") != "ok"

        if name == "toggle_subtask":
            key = str(args.get("task_id_or_title") or "").strip()
            sub_key = str(args.get("subtask_id_or_title") or "").strip()
            if not key or not sub_key:
                return {"status": "error", "message": "task_id_or_title and subtask_id_or_title are required"}, True
            existing = _find_task_record(key)
            if not existing:
                return {"status": "error", "message": f"Task not found: {key}"}, True
            sub_id = sub_key
            sub_low = sub_key.lower()
            for s in existing.get("subtasks", []):
                if str(s.get("id", "")) == sub_key or str(s.get("content", "")).strip().lower() == sub_low:
                    sub_id = str(s.get("id", ""))
                    break
            res = tasks_crud.toggle_subtask_checked(str(existing.get("id", key)), sub_id)
            tasks_storage.invalidate_tasks_file_cache()
            return res, res.get("status") != "ok"

        if name == "reschedule_task":
            task_id = _resolve_task_id(str(args.get("task_id") or ""))
            if not task_id:
                return {"status": "error", "message": "task_id is required"}, True
            has_due = "due" in args
            has_time = "task_time" in args
            if not has_due and not has_time:
                return {"status": "error", "message": "Provide due and/or task_time"}, True
            due_val = str(args.get("due") or "").strip() if has_due else None
            time_val = str(args.get("task_time") or "").strip() if has_time else None

            if due_val == "":
                res = time_blocking.unassign_task_date(task_id)
            elif due_val is not None:
                res = time_blocking.assign_task_time(task_id, due_val, time_val)
            elif time_val == "":
                res = time_blocking.unassign_task_time(task_id)
            else:
                res = time_blocking.update_task_time_duration(task_id, time_val, time_val, None)
            return res, res.get("status") != "ok"

        if name == "list_media":
            cat = _normalize_media_category(args.get("category"))
            status_filter = str(args.get("status") or "").strip().lower()
            raw = media_store.get_media_items(cat)
            items = [it for grp in raw.values() for it in grp] if isinstance(raw, dict) else list(raw)
            if status_filter:
                items = [it for it in items if str(it.get("status", "")).lower() == status_filter]
            return {"items": items, "count": len(items)}, False

        if name == "add_media":
            cat = _normalize_media_category(args.get("category"))
            if cat == "all":
                return {"status": "error", "message": "Specify a concrete media category"}, True
            item_payload: dict[str, Any] = {
                "title": str(args.get("title") or "").strip(),
                "status": str(args.get("status") or "planned").strip(),
            }
            if "rating" in args and args["rating"] is not None:
                item_payload["rating"] = args["rating"]
            if "note" in args and args["note"] is not None:
                item_payload["note"] = str(args["note"])
            res = media_store.add_media_item(cat, item_payload)
            return res, res.get("status") != "ok"

        if name == "update_media_progress":
            cat = _normalize_media_category(args.get("category"))
            title = str(args.get("title") or "").strip()
            if cat == "all" or not title:
                return {"status": "error", "message": "category and title are required"}, True
            has_note = "note" in args and args["note"] is not None
            has_status = "status" in args and args["status"] is not None
            has_rating = "rating" in args and args["rating"] is not None
            if has_note and not has_status and not has_rating:
                res = media_store.update_media_progress(cat, title, str(args["note"]))
            else:
                patch: dict[str, Any] = {}
                if has_note:
                    patch["note"] = str(args["note"])
                if has_status:
                    patch["status"] = str(args["status"])
                if has_rating:
                    patch["rating"] = args["rating"]
                if not patch:
                    return {"status": "error", "message": "Provide note, status, or rating"}, True
                res = media_store.update_media_item(cat, title, patch)
            return res, res.get("status") != "ok"

        if name == "search_markday":
            query = str(args.get("query") or "").strip()
            if not query:
                return {"status": "error", "message": "query is required"}, True
            return SearchBridge().global_search(query), False

        if name == "get_storage_info":
            cfg = settings_service.get_settings()
            tasks_storage.resolve_paths()
            media_store.resolve_media_paths()
            return {
                "data_dir": cfg.get("data_dir", ""),
                "is_custom_data_dir": bool(cfg.get("is_custom_data_dir")),
                "language": cfg.get("language", "en"),
                "paths": cfg.get("paths", {}),
            }, False

        return {"status": "error", "message": f"Unknown tool: {name}"}, True
    except Exception as e:
        return {"status": "error", "message": str(e)}, True


def list_resources() -> list[dict[str, str]]:
    """Lists readable Markday Markdown resources."""
    return [
        {"uri": uri, "name": name, "description": desc, "mimeType": "text/markdown"}
        for uri, name, desc, _ in _RESOURCES
    ]


def read_resource(uri: str) -> dict[str, str]:
    """Reads a Markday Markdown resource by URI."""
    cfg = settings_service.get_settings()
    paths = cfg.get("paths", {})
    for res_uri, _, _, path_key in _RESOURCES:
        if res_uri == uri:
            file_path = paths.get(path_key, "")
            text = ""
            if file_path and os.path.isfile(file_path):
                with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                    text = f.read()
            return {"uri": uri, "mimeType": "text/markdown", "text": text}
    raise KeyError(f"Unknown resource URI: {uri}")
