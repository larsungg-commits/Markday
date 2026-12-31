"""Transactional item-level Undo manager for confirmed Markday AI actions."""
from __future__ import annotations

import threading
import time
import uuid
from typing import Any

from core import media_store
from core.bridges.tasks import archive as tasks_archive, crud as tasks_crud, time_blocking


_UNDO_TTL_SEC = 120.0
_MAX_UNDO_SLOTS = 8
_UNDO_LOCK = threading.Lock()
_UNDO_SLOTS: dict[str, dict[str, Any]] = {}


def _snapshot_pre_state(actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Captures exact targeted records before execution so rollback never clobbers concurrent syncs."""
    secs = tasks_crud.get_tasks("All", "")
    tasks_by_id = {str(t.get("id")): t for sec in secs for t in sec.get("tasks", [])}
    media_all = media_store.load_all_media() if hasattr(media_store, "load_all_media") else None
    if media_all is None:
        from core import tierlist_store
        media_all = tierlist_store.load_all_items()
    media_by_key = {(str(m.get("category")), str(m.get("title", "")).strip().lower()): m for m in media_all}

    pre_records: list[dict[str, Any]] = []
    for act in actions:
        atype = act.get("type", "")
        p = act.get("params") or {}
        if atype == "add_task":
            pre_records.append({"aid": act.get("action_id"), "type": atype, "existing_ids": set(tasks_by_id.keys()), "title": p.get("title", "")})
        elif atype in ("edit_task", "reschedule_task", "toggle_task_in_progress", "complete_task"):
            t = tasks_by_id.get(str(p.get("task_id", "")))
            pre_records.append({"aid": act.get("action_id"), "type": atype, "task": dict(t) if t else None})
        elif atype == "add_media":
            k = (str(p.get("category", "")), str(p.get("title", "")).strip().lower())
            pre_records.append({"aid": act.get("action_id"), "type": atype, "existed": k in media_by_key, "cat": k[0], "title": p.get("title", "")})
        elif atype == "update_media_progress":
            k = (str(p.get("category", "")), str(p.get("title", "")).strip().lower())
            m = media_by_key.get(k)
            pre_records.append({"aid": act.get("action_id"), "type": atype, "cat": k[0], "item": dict(m) if m else None})
    return {"records": pre_records}


def capture_undo_after_execution(actions: list[dict[str, Any]], pre_state: dict[str, Any], exec_results: list[dict[str, Any]]) -> str:
    """Computes concrete inverse steps for succeeded reversible actions and returns undo_id (or '')."""
    succeeded = {r.get("action_id") for r in exec_results if r.get("status") == "ok"}
    if not succeeded:
        return ""

    secs = tasks_crud.get_tasks("All", "")
    post_tasks = [t for sec in secs for t in sec.get("tasks", [])]

    inverse_steps: list[dict[str, Any]] = []
    for rec in pre_state.get("records", []):
        if rec.get("aid") not in succeeded:
            continue
        rtype = rec.get("type")
        if rtype == "add_task":
            title_low = str(rec.get("title", "")).strip().lower()
            added = next(
                (t for t in post_tasks if str(t.get("id")) not in rec["existing_ids"] and str(t.get("title", "")).strip().lower() == title_low),
                None,
            )
            if added:
                inverse_steps.append({"op": "delete_task", "task_id": added["id"], "raw_title": added.get("raw_title", "")})
        elif rtype in ("edit_task", "reschedule_task") and rec.get("task"):
            t = rec["task"]
            inverse_steps.append({
                "op": "edit_task",
                "task_id": t["id"],
                "title": t["title"],
                "sphere": t.get("direction", "Прочее"),
                "due": t.get("due_iso", ""),
                "priority": int(t.get("priority") or 1),
                "recurrence": t.get("recurrence", ""),
                "time": t.get("time", ""),
            })
        elif rtype == "toggle_task_in_progress" and rec.get("task"):
            t = rec["task"]
            inverse_steps.append({"op": "toggle_in_progress", "task_id": t["id"], "raw_title": t.get("raw_title", "")})
        elif rtype == "complete_task" and rec.get("task") and not rec["task"].get("is_recurring"):
            t = rec["task"]
            inverse_steps.append({"op": "restore_archived_task", "raw_title": t.get("raw_title") or t.get("title", "")})
        elif rtype == "add_media" and not rec.get("existed"):
            inverse_steps.append({"op": "delete_media", "cat": rec["cat"], "title": rec["title"]})
        elif rtype == "update_media_progress" and rec.get("item"):
            m = rec["item"]
            inverse_steps.append({
                "op": "update_media",
                "cat": rec["cat"],
                "title": m.get("title", ""),
                "patch": {
                    "status": m.get("status", "planned"),
                    "rating": m.get("rating"),
                    "note": m.get("note", ""),
                    "added_date": m.get("added_date", ""),
                },
            })

    if not inverse_steps:
        return ""

    inverse_steps.reverse()
    undo_id = uuid.uuid4().hex[:10]
    now = time.monotonic()
    with _UNDO_LOCK:
        expired = [k for k, v in _UNDO_SLOTS.items() if now - v["created_at"] > _UNDO_TTL_SEC]
        for k in expired:
            _UNDO_SLOTS.pop(k, None)
        while len(_UNDO_SLOTS) >= _MAX_UNDO_SLOTS:
            oldest = min(_UNDO_SLOTS, key=lambda k: _UNDO_SLOTS[k]["created_at"])
            _UNDO_SLOTS.pop(oldest, None)
        _UNDO_SLOTS[undo_id] = {"created_at": now, "steps": inverse_steps}
    return undo_id


def apply_undo(undo_id: str) -> dict[str, Any]:
    """Reverts previously applied AI actions by undo_id exactly once."""
    uid = str(undo_id or "").strip()
    if not uid:
        return {"status": "error", "code": "missing_undo", "message": "undo_id is required"}

    with _UNDO_LOCK:
        slot = _UNDO_SLOTS.pop(uid, None)
    if not slot or (time.monotonic() - slot["created_at"] > _UNDO_TTL_SEC):
        return {"status": "error", "code": "undo_expired", "message": "Undo window expired"}

    reverted = 0
    targets: set[str] = set()
    for step in slot["steps"]:
        op = step.get("op")
        res = {"status": "error"}
        if op == "delete_task":
            res = tasks_crud.delete_task(step["task_id"], step.get("raw_title", ""))
            targets.update(("tasks", "calendar", "hub"))
        elif op == "edit_task":
            res = tasks_crud.edit_task(
                task_id_or_title=step["task_id"],
                new_title=step["title"],
                new_sphere=step["sphere"],
                new_due=step["due"],
                new_priority=step["priority"],
                new_recurrence=step["recurrence"],
                new_time=step["time"],
            )
            if step["due"] == "":
                time_blocking.unassign_task_date(step["task_id"])
            targets.update(("tasks", "calendar", "hub"))
        elif op == "toggle_in_progress":
            res = tasks_crud.toggle_task_in_progress(step["task_id"], step.get("raw_title", ""))
            targets.update(("tasks", "hub"))
        elif op == "restore_archived_task":
            res = tasks_archive.restore_archived_task(step["raw_title"])
            targets.update(("tasks", "calendar", "hub", "archive"))
        elif op == "delete_media":
            res = media_store.delete_media_item(step["cat"], step["title"])
            targets.update(("media", "hub"))
        elif op == "update_media":
            res = media_store.update_media_item(step["cat"], step["title"], step["patch"])
            targets.update(("media", "hub"))

        if isinstance(res, dict) and res.get("status") == "ok":
            reverted += 1

    return {"status": "ok" if reverted else "error", "reverted_count": reverted, "refresh_targets": sorted(targets)}
