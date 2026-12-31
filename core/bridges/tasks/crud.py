"""
Task CRUD & Subtasks Manager (core/bridges/tasks/crud.py).
Clean domain logic without RPG XP or legacy Wishlist/Notes coupling.
"""
import re
import threading
import uuid
from datetime import date, datetime

from core.directions import get_direction_meta
from core.tasks_modules.loader import compute_task_weight
from core.tasks_parser import (
    add_task_to_file,
    classify_task_to_pillar,
    clean_task_display_text,
    complete_task_in_file,
    delete_task_from_file,
    extract_task_difficulty,
    extract_task_time,
    get_base_task_text,
    get_deadline_date,
    get_pending_tasks,
    get_task_deadline_str,
    get_task_recurrence_str,
    get_task_sort_key,
    invalidate_tasks_file_cache,
    load_tasks_from_file,
    load_tasks_json,
    save_tasks_json,
    strip_category_prefix,
    sync_subtasks_to_file,
    toggle_task_progress_in_file,
    update_task_in_file,
)


def _find_raw_and_json(task_id_or_title: str, raw_title: str = ""):
    tasks_json = load_tasks_json()
    matched_task = next(
        (t for t in tasks_json if str(t.get("id")) == str(task_id_or_title)),
        None,
    )
    raw_line = raw_title or None
    if not raw_line:
        title_to_find = matched_task.get("content", "") if matched_task else task_id_or_title
        clean_old = clean_task_display_text(title_to_find)
        for rt in get_pending_tasks():
            if clean_task_display_text(rt) == clean_old or get_base_task_text(rt) == clean_old:
                raw_line = rt
                break
        if not raw_line:
            raw_line = title_to_find
    return tasks_json, matched_task, raw_line


def _dispatch_todoist_bg(action: str, tid: str):
    if not tid:
        return

    def _worker():
        try:
            from services.sync_modules.client import get_api
            api = get_api()
            if api:
                if action == "complete":
                    api.complete_task(task_id=tid)
                elif action == "delete":
                    api.delete_task(task_id=tid)
                return
        except Exception as err:
            print(f"[TasksCRUD] Todoist {action} failed, queuing offline: {err}")
        try:
            from services.sync_modules.state import load_state, save_state
            st = load_state()
            st.add_pending_action(action, tid)
            save_state(st)
        except Exception as q_err:
            print(f"[TasksCRUD] Offline queue error: {q_err}")

    threading.Thread(target=_worker, daemon=True).start()


def get_tasks(sphere_filter: str = "All", search_query: str = ""):
    """Returns pending task sections enriched with direction colors, timeline metadata, and subtasks."""
    try:
        lines, pending_sections = load_tasks_from_file(exclude_recurring=False)
        tasks_json = load_tasks_json()
        json_by_clean = {
            clean_task_display_text(jt.get("content", jt.get("text", ""))): jt
            for jt in tasks_json
        }
        json_modified = False
        today = date.today()
        result_sections = []

        for sec_name, sec_tasks in pending_sections:
            clean_sec_name = sec_name.strip()
            filtered_tasks = []
            for line_idx, task_text in sec_tasks:
                direction = classify_task_to_pillar(task_text)
                clean_title = clean_task_display_text(task_text)
                rec_str = get_task_recurrence_str(task_text).replace("🔁", "").replace("*", "").strip()
                is_recurring = bool(rec_str or "🔁" in task_text or "🔄" in task_text)

                if sphere_filter in ("Recurring", "Регулярные", "recurring"):
                    if not is_recurring:
                        continue
                elif sphere_filter and sphere_filter not in ("All", "Все", "all"):
                    if direction.lower() != sphere_filter.lower():
                        continue

                if search_query and search_query.lower() not in clean_title.lower():
                    continue

                matched_task = json_by_clean.get(clean_title)
                if not matched_task:
                    task_id = str(uuid.uuid4())
                    matched_task = {"id": task_id, "content": clean_title, "checked": False, "subtasks": []}
                    tasks_json.append(matched_task)
                    json_by_clean[clean_title] = matched_task
                    json_modified = True
                else:
                    task_id = matched_task["id"]

                diff = extract_task_difficulty(task_text)
                due_str = get_task_deadline_str(task_text)
                dl_date = get_deadline_date(task_text)
                due_iso = dl_date.strftime("%Y-%m-%d") if dl_date else ""
                days_delta = (dl_date - today).days if dl_date else None
                task_time = extract_task_time(task_text)
                dir_meta = get_direction_meta(direction)

                raw_line = lines[line_idx] if 0 <= line_idx < len(lines) else ""
                is_in_progress = raw_line.strip().startswith("- [/]")

                filtered_tasks.append({
                    "id": task_id,
                    "raw_title": task_text,
                    "title": clean_title,
                    "section": clean_sec_name,
                    "due": due_str,
                    "due_iso": due_iso,
                    "due_raw": due_iso,
                    "days_delta": days_delta,
                    "is_overdue": bool(days_delta is not None and days_delta < 0),
                    "is_today": bool(days_delta == 0),
                    "priority": diff,
                    "weight": compute_task_weight(diff, task_time),
                    "direction": direction,
                    "sphere": direction,
                    "direction_color": dir_meta["color"],
                    "direction_bg": dir_meta["bg"],
                    "time": task_time,
                    "is_in_progress": is_in_progress,
                    "is_recurring": is_recurring,
                    "recurrence": rec_str,
                    "subtasks": matched_task.get("subtasks", []),
                    "local_path": matched_task.get("local_path", ""),
                })

            if filtered_tasks:
                filtered_tasks.sort(key=lambda x: get_task_sort_key(x["raw_title"]))
                overdue_count = sum(1 for t in filtered_tasks if t["is_overdue"])
                result_sections.append({
                    "section": clean_sec_name,
                    "name": clean_sec_name,
                    "overdue_count": overdue_count,
                    "tasks": filtered_tasks,
                })

        if json_modified:
            save_tasks_json(tasks_json)

        return result_sections
    except Exception as e:
        print(f"[TasksCRUD] Error loading tasks: {e}")
        return []


def toggle_task_in_progress(task_id_or_title: str, raw_title: str = ""):
    try:
        _, _, raw_line = _find_raw_and_json(task_id_or_title, raw_title)
        new_line = toggle_task_progress_in_file(raw_line)
        invalidate_tasks_file_cache()
        return {"status": "ok", "new_text": new_line}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def edit_task(
    task_id_or_title: str,
    new_title: str,
    new_sphere: str = "Прочее",
    new_due: str = "",
    new_priority: int = 1,
    raw_title: str = "",
    new_recurrence=None,
    new_time=None,
    local_path=None,
    **kwargs,
):
    try:
        if local_path is None and "local_path" in kwargs:
            local_path = kwargs.get("local_path")
        if new_recurrence and not new_time:
            if re.match(r"^\(?⏰?\s*\d{1,2}:\d{2}", str(new_recurrence).strip()):
                new_time = str(new_recurrence).strip()
                new_recurrence = None

        tasks_json, matched_task, raw_line = _find_raw_and_json(task_id_or_title, raw_title)
        priority_val = max(1, min(5, int(new_priority or 1)))
        new_txt = re.sub(r"\s*\(\s*⭐\s*[1-5]\s*\)", "", new_title.strip())
        new_txt = strip_category_prefix(f"{new_txt} (⭐{priority_val})")

        if new_sphere and new_sphere != "Прочее":
            new_txt = f"**{new_sphere}:** {new_txt}"

        new_deadline = ""
        if new_due:
            if "." in new_due:
                new_deadline = new_due
            else:
                parts = new_due.split("-")
                if len(parts) == 3:
                    new_deadline = f"{parts[2]}.{parts[1]}.{parts[0]}"

        new_task_full = update_task_in_file(
            raw_line,
            new_txt,
            new_deadline,
            new_sphere,
            new_recurrence_str=new_recurrence,
            new_time=new_time,
        )

        cleaned_title = clean_task_display_text(new_txt)
        if matched_task:
            matched_task["content"] = cleaned_title
            if local_path is not None:
                matched_task["local_path"] = str(local_path).strip()
            save_tasks_json(tasks_json)
        elif local_path is not None and str(local_path).strip():
            tasks_json.append({
                "id": str(task_id_or_title or uuid.uuid4()),
                "content": cleaned_title,
                "checked": False,
                "subtasks": [],
                "local_path": str(local_path).strip(),
            })
            save_tasks_json(tasks_json)

        invalidate_tasks_file_cache()
        return {"status": "ok", "new_text": new_task_full}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def add_subtask(task_id: str, subtask_title: str):
    try:
        tasks_json = load_tasks_json()
        for t in tasks_json:
            if str(t.get("id")) == str(task_id):
                new_sub = {"id": str(uuid.uuid4()), "content": subtask_title.strip(), "checked": False}
                t.setdefault("subtasks", []).append(new_sub)
                save_tasks_json(tasks_json)
                sync_subtasks_to_file()
                return {"status": "ok", "subtask": new_sub}
        return {"status": "error", "message": "Задача не найдена"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def toggle_subtask_checked(task_id: str, subtask_id: str):
    try:
        tasks_json = load_tasks_json()
        for t in tasks_json:
            if str(t.get("id")) == str(task_id):
                for sub in t.get("subtasks", []):
                    if str(sub.get("id")) == str(subtask_id):
                        sub["checked"] = not sub.get("checked", False)
                        save_tasks_json(tasks_json)
                        sync_subtasks_to_file()
                        return {"status": "ok", "checked": sub["checked"]}
        return {"status": "error", "message": "Подзадача не найдена"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_subtask(task_id: str, subtask_id: str):
    try:
        tasks_json = load_tasks_json()
        for t in tasks_json:
            if str(t.get("id")) == str(task_id):
                t["subtasks"] = [s for s in t.get("subtasks", []) if str(s.get("id")) != str(subtask_id)]
                save_tasks_json(tasks_json)
                sync_subtasks_to_file()
                return {"status": "ok"}
        return {"status": "error", "message": "Задача не найдена"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def add_task(title: str, sphere: str = "Прочее", due: str = "", priority: int = 1, subtasks=None, recurrence: str = "", task_time: str = ""):
    """Adds a new task to tasks.md cleanly under AtomicFileLock."""
    try:
        if isinstance(subtasks, str) and not recurrence:
            recurrence = subtasks

        val = title.strip()
        if not val:
            return {"status": "error", "message": "Название задачи пустое"}

        dt = None
        if due:
            try:
                if "." in due:
                    parts = due.split(".")
                    if len(parts) == 3:
                        dt = date(int(parts[2]), int(parts[1]), int(parts[0]))
                    elif len(parts) == 2:
                        dt = date(date.today().year, int(parts[1]), int(parts[0]))
                else:
                    parts = due.split("-")
                    if len(parts) == 3:
                        dt = date(int(parts[0]), int(parts[1]), int(parts[2]))
            except Exception:
                dt = date.today()
        elif due == "":
            # Allow undated ideas if explicitly passed as None; if empty string from quick add, keep undated only if requested?
            # Wait: preserve compatibility when user doesn't pick date -> allow undated in direction section!
            dt = None

        if dt is not None:
            val = f"{val} (⏳ **{dt.strftime('%d.%m.%Y')}**)"
        if task_time and str(task_time).strip():
            val = f"{val} (⏰ {str(task_time).strip()})"
        if recurrence and recurrence.strip() and recurrence.strip().lower() != "none":
            clean_rec = recurrence.replace("🔁", "").replace("*", "").strip()
            val = f"{val} (🔁 **{clean_rec}**)"

        p_val = max(1, min(5, int(priority or 1)))
        val = f"{val} (⭐{p_val})"

        target_sphere = sphere or "Прочее"
        if target_sphere != "Задачи недели":
            val = f"**{target_sphere}:** {val}"

        add_task_to_file(target_sphere, val)
        invalidate_tasks_file_cache()
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _finalize_task_removal(tasks_json, matched_task, task_id_or_title: str, action: str) -> None:
    tid = matched_task.get("todoist_id") if matched_task else None
    if matched_task:
        tasks_json = [t for t in tasks_json if str(t.get("id")) != str(task_id_or_title)]
        save_tasks_json(tasks_json)
    _dispatch_todoist_bg(action, tid)
    invalidate_tasks_file_cache()


def complete_task(task_id_or_title: str, raw_title: str = ""):
    try:
        tasks_json, matched_task, raw_line = _find_raw_and_json(task_id_or_title, raw_title)
        direction = complete_task_in_file(raw_line)
        clean_old = clean_task_display_text(raw_line)
        _finalize_task_removal(tasks_json, matched_task, task_id_or_title, "complete")
        return {"status": "ok", "direction": direction, "title": clean_old}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_task(task_id_or_title: str, raw_title: str = ""):
    try:
        tasks_json, matched_task, raw_line = _find_raw_and_json(task_id_or_title, raw_title)
        success = delete_task_from_file(raw_line)
        _finalize_task_removal(tasks_json, matched_task, task_id_or_title, "delete")
        return {"status": "ok" if success else "error"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def transfer_to_media(task_id_or_title: str, category: str = "movies", note: str = "", rating=None):
    """Moves a task from tasks.md into the matching Tier List (.md) and removes it from tasks/Todoist."""
    try:
        from core.tierlist_store import add_item, resolve_tierlist_id

        tasks_json, matched_task, raw_line = _find_raw_and_json(task_id_or_title, "")
        clean_title = clean_task_display_text(raw_line)
        if not clean_title:
            return {"status": "error", "message": "Задача не найдена"}

        target_id = resolve_tierlist_id(category, default="")
        if not target_id or target_id == "all":
            return {"status": "error", "message": f"Тир-лист «{category}» не найден"}

        has_rating = rating is not None and str(rating).strip() != ""
        payload = {
            "title": clean_title,
            "status": "completed" if has_rating else "planned",
            "note": str(note or "").strip(),
            "added_date": datetime.now().strftime("%Y-%m-%d"),
        }
        if has_rating:
            payload["rating"] = rating

        res = add_item(target_id, payload)
        if res.get("status") != "ok":
            return res

        delete_task(task_id_or_title, raw_line)
        return {"status": "ok", "title": clean_title, "tierlist_id": target_id, "rated": has_rating}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def clear_tasks_cache():
    try:
        import os
        from core.tasks_modules.storage import CACHE_FILE
        deleted = []
        if os.path.exists(CACHE_FILE):
            os.remove(CACHE_FILE)
            deleted.append(os.path.basename(CACHE_FILE))
        invalidate_tasks_file_cache()
        return {"status": "ok", "deleted": deleted}
    except Exception as e:
        return {"status": "error", "message": str(e)}
