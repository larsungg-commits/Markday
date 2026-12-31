"""Transactional action executor for confirmed Markday AI plans."""
from __future__ import annotations

from typing import Any

from core import media_store, tierlist_store
from core.ai.matcher import resolve_task_target
from core.bridges.tasks import crud as tasks_crud, time_blocking


def _execute_single(action: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    atype = action.get("type", "")
    p = action.get("params") or {}
    targets: set[str] = set()

    if atype == "add_task":
        res = tasks_crud.add_task(
            title=p["title"],
            sphere=p.get("sphere", "Прочее"),
            due=p.get("due", ""),
            priority=int(p.get("priority") or 1),
            recurrence=p.get("recurrence", ""),
            task_time=p.get("task_time", ""),
        )
        if res.get("status") == "ok" and p.get("subtasks"):
            sections = tasks_crud.get_tasks("All", p["title"])
            fresh = [t for sec in sections for t in sec.get("tasks", [])]
            created, _ = resolve_task_target(p["title"], fresh)
            if created:
                for sub_title in p["subtasks"]:
                    tasks_crud.add_subtask(created["id"], sub_title)
        targets.update(("tasks", "calendar", "hub"))
        return res, targets

    if atype == "edit_task":
        res = tasks_crud.edit_task(
            task_id_or_title=p["task_id"],
            new_title=p["new_title"],
            new_sphere=p.get("new_sphere", "Прочее"),
            new_due=p.get("new_due", ""),
            new_priority=int(p.get("new_priority") or 1),
            raw_title=p.get("raw_title", ""),
            new_recurrence=p.get("new_recurrence"),
            new_time=p.get("new_time"),
        )
        targets.update(("tasks", "calendar", "hub"))
        return res, targets

    if atype == "reschedule_task":
        task_id = p["task_id"]
        due_val = p.get("due") if "due" in p else None
        time_val = p.get("task_time") if "task_time" in p else None
        if due_val == "":
            res = time_blocking.unassign_task_date(task_id)
        elif due_val is not None:
            res = time_blocking.assign_task_time(task_id, due_val, time_val)
        elif time_val == "":
            res = time_blocking.unassign_task_time(task_id)
        else:
            res = time_blocking.update_task_time_duration(task_id, str(time_val), str(time_val), None)
        targets.update(("tasks", "calendar", "hub"))
        return res, targets

    if atype == "complete_task":
        res = tasks_crud.complete_task(p["task_id"], p.get("raw_title", ""))
        targets.update(("tasks", "calendar", "hub", "archive"))
        return res, targets

    if atype == "delete_task":
        res = tasks_crud.delete_task(p["task_id"], p.get("raw_title", ""))
        targets.update(("tasks", "calendar", "hub"))
        return res, targets

    if atype == "toggle_task_in_progress":
        res = tasks_crud.toggle_task_in_progress(p["task_id"], p.get("raw_title", ""))
        targets.update(("tasks", "hub"))
        return res, targets

    if atype == "add_subtask":
        res = tasks_crud.add_subtask(p["task_id"], p["subtask_title"])
        tasks_crud.invalidate_tasks_file_cache()
        targets.update(("tasks", "hub"))
        return res, targets

    if atype == "toggle_subtask":
        res = tasks_crud.toggle_subtask_checked(p["task_id"], p["subtask_id"])
        tasks_crud.invalidate_tasks_file_cache()
        targets.update(("tasks", "hub"))
        return res, targets

    if atype == "transfer_to_media":
        res = tasks_crud.transfer_to_media(p["task_id"], p["category"], p.get("note", ""), rating=p.get("rating"))
        targets.update(("tasks", "calendar", "hub", "media"))
        return res, targets

    if atype == "add_media":
        payload = {"title": p["title"], "status": p.get("status", "planned")}
        if p.get("rating") is not None:
            payload["rating"] = p["rating"]
        if p.get("note"):
            payload["note"] = p["note"]
        res = media_store.add_media_item(p["category"], payload)
        targets.update(("media", "hub"))
        return res, targets

    if atype == "update_media_progress":
        patch = {k: p[k] for k in ("status", "rating", "note") if k in p and p[k] is not None}
        res = media_store.update_media_item(p["category"], p["title"], patch)
        targets.update(("media", "hub"))
        return res, targets

    if atype == "create_tierlist":
        res = tierlist_store.create_tierlist(
            name_ru=p["name_ru"],
            name_en=p.get("name_en", ""),
            emoji=p.get("emoji", "⭐"),
            color=p.get("color", "#6366F1"),
            verb_ru=p.get("verb_ru", "В процессе"),
            verb_en=p.get("verb_en", "In Progress"),
        )
        targets.update(("media", "tierlists", "settings"))
        return res, targets

    return {"status": "error", "message": f"Unknown action: {atype}"}, set()


def execute_action_list(actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Executes validated action dictionaries against Markday stores and summarizes results."""
    results = []
    refresh_targets: set[str] = set()
    applied = 0
    failed = 0

    for action in actions:
        aid = action.get("action_id", "")
        if not action.get("valid", True):
            failed += 1
            results.append({"action_id": aid, "status": "error", "message": action.get("warning", "Invalid action")})
            continue
        res, hit_targets = _execute_single(action)
        ok = isinstance(res, dict) and res.get("status") == "ok"
        if ok:
            applied += 1
            refresh_targets.update(hit_targets)
            results.append({"action_id": aid, "status": "ok", "type": action.get("type"), "label": action.get("label", "")})
        else:
            failed += 1
            msg = res.get("message", "Execution failed") if isinstance(res, dict) else "Execution failed"
            results.append({"action_id": aid, "status": "error", "type": action.get("type"), "message": msg})

    if applied > 0 and failed == 0:
        overall = "ok"
    elif applied > 0:
        overall = "partial"
    else:
        overall = "error"

    return {
        "status": overall,
        "applied_count": applied,
        "failed_count": failed,
        "results": results,
        "refresh_targets": sorted(refresh_targets),
    }
