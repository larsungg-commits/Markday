"""
Todoist Sync Engine Module (services/sync_modules/engine.py)
Orchestrates bidirectional synchronization between Markdown files (tasks.md, recurring_tasks.md)
and Todoist API under strict FileLock guarantees.
"""
import os
import re
import json
import uuid
from datetime import datetime, date as dt_date

from core.atomic_io import atomic_write_file, AtomicFileLock as FileLock
from core.tasks_parser import (
    archive_task,
    clean_task_display_text,
    invalidate_tasks_file_cache,
    load_tasks_json,
    save_tasks_json,
    load_tasks_from_file,
    inject_todoist_id,
)
from services.sync_modules.subtasks import sync_subtasks_lifecycle
from services.sync_modules.client import (
    get_api,
    reset_api_client,
    fetch_todoist_data,
    fetch_completed_ids_and_keys,
    get_or_create_section,
    CONFIG_PATH,
)
from services.sync_modules.state import (
    DIR_PATH,
    MD_FILE,
    RECURRING_MD_FILE,
    SyncState,
    load_state,
    save_state,
    normalize_task_key,
    is_duplicate,
    parse_task_line,
    format_task_line,
    extract_todoist_id,
    safe_print,
)
from services.sync_modules.multi_projects import sync_multi_projects


def _extract_due_meta(task_obj) -> tuple[str | None, str | None]:
    """Returns (due_date_iso, recurring_string) from a Todoist task object."""
    due_obj = getattr(task_obj, "due", None)
    if not due_obj:
        return None, None
    due_iso = str(due_obj.date).split("T")[0] if getattr(due_obj, "date", None) else None
    rec_str = due_obj.string if getattr(due_obj, "is_recurring", False) else None
    return due_iso, rec_str


def _build_recurring_due_string(rec: str, due_date: str | None) -> str:
    """Anchors a recurring rule to due_date so Todoist preserves the scheduled date."""
    rec_clean = (rec or "").strip()
    if due_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(due_date).strip()):
        if "starting" not in rec_clean.lower():
            return f"{rec_clean} starting {str(due_date).strip()}"
    return rec_clean


def _merge_concurrent_lines(fresh_lines, injected_tids, removed_tids, removed_norms):
    """Applies sync tid injections and remote deletions onto concurrently edited lines."""
    merged = []
    for ln in fresh_lines:
        p = parse_task_line(ln)
        stripped = p["stripped"]
        if p["is_subtask"] or not stripped.startswith(("- [ ] ", "- [/] ", "- [] ")):
            merged.append(ln)
            continue
        tid = p["tid"]
        norm = p["norm_name"]
        if (tid and tid in removed_tids) or (norm and norm in removed_norms):
            continue
        if not tid and norm in injected_tids:
            ln = inject_todoist_id(ln, injected_tids[norm])
        merged.append(ln)
    return merged


def pull_tasks_to_file(
    file_path,
    task_names,
    target_section_header,
    active_task_names,
    inbox_project,
    sections,
    api_instance,
):
    todoist_section_name = target_section_header.lstrip("#").strip()
    target_section_id = get_or_create_section(
        todoist_section_name, inbox_project, sections
    )

    prepared = []
    for t_name in reversed(task_names):
        todoist_task = active_task_names.get(t_name)
        t_due, t_rec = _extract_due_meta(todoist_task) if todoist_task else (None, None)
        p_val = getattr(todoist_task, "priority", 1) or 1
        tid_str = str(todoist_task.id) if todoist_task else None

        clean_line = format_task_line(
            name=t_name,
            due_date=t_due,
            recurring_due=t_rec,
            priority=p_val,
            is_phone=True,
            is_checked=False,
            tid=tid_str,
        )
        prepared.append((t_name, todoist_task, tid_str, clean_line))

        if todoist_task and target_section_id and todoist_task.section_id != target_section_id:
            try:
                api_instance.move_task(
                    task_id=todoist_task.id, section_id=target_section_id
                )
                safe_print(
                    f"  📦 Moved in Todoist: '{t_name}' → {todoist_section_name}"
                )
            except Exception as e:
                safe_print(f"  ⚠️ Failed to move: {e}")

    try:
        local_tasks_pull = load_tasks_json()
        pull_by_clean = {
            clean_task_display_text(lt_p.get("content", "")): lt_p
            for lt_p in local_tasks_pull
        }
        changed_json = False
        for t_name, todoist_task, tid_str, _ in prepared:
            if not todoist_task:
                continue
            pull_clean = clean_task_display_text(t_name)
            lt_p = pull_by_clean.get(pull_clean)
            if lt_p is not None:
                if lt_p.get("todoist_id") != todoist_task.id:
                    lt_p["todoist_id"] = todoist_task.id
                    changed_json = True
            else:
                entry = {
                    "id": str(uuid.uuid4()),
                    "content": pull_clean,
                    "checked": False,
                    "subtasks": [],
                    "todoist_id": todoist_task.id,
                }
                local_tasks_pull.append(entry)
                pull_by_clean[pull_clean] = entry
                changed_json = True
        if changed_json:
            save_tasks_json(local_tasks_pull)
    except Exception as json_err:
        safe_print(f"Error saving pulled task to tasks.json: {json_err}")

    with FileLock(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        existing_tids = {extract_todoist_id(ln) for ln in lines if extract_todoist_id(ln)}
        insert_idx = None
        for i, ln in enumerate(lines):
            if ln.strip().startswith(target_section_header.strip()):
                for j in range(i + 1, len(lines)):
                    s = lines[j].strip()
                    if s == "---" or (s.startswith("##") and not s.startswith("###")):
                        insert_idx = j
                        break
                if insert_idx is None:
                    insert_idx = len(lines)
                break

        if insert_idx is None:
            lines.append(f"\n{target_section_header}\n")
            insert_idx = len(lines)

        wrote = False
        for _, _, tid_str, clean_line in prepared:
            if tid_str and tid_str in existing_tids:
                continue
            lines.insert(insert_idx, clean_line)
            if tid_str:
                existing_tids.add(tid_str)
            wrote = True

        if wrote:
            atomic_write_file(file_path, lines)


def _load_configured_sync_paths() -> tuple[str, str]:
    """Resolves tasks.md and recurring_tasks.md paths from config.json with module defaults."""
    current_md_file = MD_FILE
    current_recurring_md_file = RECURRING_MD_FILE
    try:
        if os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                paths = json.load(f).get("paths", {})
            if paths.get("tasks_md"):
                p = paths["tasks_md"]
                current_md_file = p if os.path.isabs(p) else os.path.normpath(os.path.join(DIR_PATH, p))
            if paths.get("recurring_tasks_md"):
                p = paths["recurring_tasks_md"]
                current_recurring_md_file = p if os.path.isabs(p) else os.path.normpath(os.path.join(DIR_PATH, p))
    except Exception:
        pass
    return current_md_file, current_recurring_md_file


def _build_active_indexes(active_tasks: list) -> tuple[dict, dict, dict]:
    """Builds O(1) lookup indexes over active Todoist tasks."""
    by_name, by_id, by_norm = {}, {}, {}
    for t in active_tasks:
        tid_str = str(t.id)
        by_name[t.content] = t
        by_name[clean_task_display_text(t.content)] = t
        by_id[tid_str] = t
        by_norm[normalize_task_key(t.content)] = t
        by_norm[normalize_task_key(clean_task_display_text(t.content))] = t
    return by_name, by_id, by_norm


def _build_local_id_maps(old_state: SyncState, local_json: list) -> tuple[dict, dict, dict, dict, dict]:
    """Seeds O(1) local tid and tasks.json indexes from SyncState and tasks.json."""
    name_to_tid, norm_to_tid = {}, {}
    if hasattr(old_state, "tasks") and isinstance(old_state.tasks, dict):
        for norm_key, t_meta in old_state.tasks.items():
            st_tid = t_meta.get("todoist_id")
            if not st_tid:
                continue
            st_tid_str = str(st_tid)
            norm_to_tid[norm_key] = st_tid_str
            cnt = t_meta.get("content")
            if cnt:
                name_to_tid[cnt] = st_tid_str
                name_to_tid[clean_task_display_text(cnt)] = st_tid_str

    parent_ids_start = {}
    json_by_clean, json_by_norm = {}, {}
    for lt in local_json:
        parent_ids_start[lt["id"]] = lt.get("todoist_id")
        tid = lt.get("todoist_id")
        raw_content = lt.get("content", "")
        p_clean = clean_task_display_text(raw_content or lt.get("text", ""))
        p_norm = normalize_task_key(p_clean)
        if p_clean:
            json_by_clean.setdefault(p_clean, lt)
        if p_norm:
            json_by_norm.setdefault(p_norm, lt)
        if tid:
            name_to_tid[p_clean] = tid
            name_to_tid[raw_content] = tid
            norm_to_tid[p_norm] = tid
    return parent_ids_start, name_to_tid, norm_to_tid, json_by_clean, json_by_norm


def _remove_from_local_json(ctx: dict, task_name: str, norm_pc_name: str) -> None:
    before = len(ctx["local_json"])
    ctx["local_json"] = [
        lt
        for lt in ctx["local_json"]
        if clean_task_display_text(lt.get("content", "")) != task_name
        and normalize_task_key(lt.get("content", "")) != norm_pc_name
    ]
    if len(ctx["local_json"]) != before:
        ctx["json_by_clean"].pop(clean_task_display_text(task_name), None)
        if norm_pc_name:
            ctx["json_by_norm"].pop(norm_pc_name, None)
        ctx["json_dirty"] = True


def _reconcile_matched_task(p: dict, line: str, todoist_task, known_tid: str | None, current_section_id: str | None, ctx: dict) -> str:
    """Performs 3-way merge of name, due date, recurrence, section, and tid for a matched task."""
    task_name = p["name"]
    norm_pc_name = p["norm_name"]
    due_date = p["due_date"]
    recurring_due = p["recurring_due"]
    line_tid = p["tid"]
    tid_str = str(todoist_task.id)
    ctx["matched_ids"].add(tid_str)

    if not known_tid or known_tid != tid_str:
        lt_tmp = ctx["json_by_clean"].get(task_name) or ctx["json_by_norm"].get(norm_pc_name)
        if lt_tmp is not None and lt_tmp.get("todoist_id") != tid_str:
            lt_tmp["todoist_id"] = tid_str
            ctx["json_dirty"] = True
        ctx["local_name_to_tid"][task_name] = tid_str
        ctx["local_norm_to_tid"][norm_pc_name] = tid_str

    base_meta = ctx["old_state"].get_task_meta(task_name, todoist_id=tid_str)
    base_name = base_meta.get("content", task_name)
    base_due = base_meta.get("due_date")
    base_rec = base_meta.get("recurrence")

    remote_name = clean_task_display_text(todoist_task.content)
    remote_due, remote_rec = _extract_due_meta(todoist_task)

    updates = {}
    rewrite_md_line = (line_tid != tid_str)

    effective_name = task_name
    if task_name != remote_name:
        if (
            normalize_task_key(task_name) == normalize_task_key(base_name)
            and normalize_task_key(remote_name) != normalize_task_key(base_name)
        ):
            effective_name = remote_name
            rewrite_md_line = True
            safe_print(f"⬇️ Text updated from Phone: '{task_name}' -> '{remote_name}'")
        else:
            updates["content"] = task_name
            safe_print(f"⬆️ Text updated on PC: '{remote_name}' -> '{task_name}'")

    effective_due = due_date
    effective_rec = recurring_due
    if due_date != remote_due or (recurring_due or None) != (remote_rec or None):
        pc_date_changed = (due_date != base_due) or ((recurring_due or None) != (base_rec or None))
        phone_date_changed = (remote_due != base_due) or ((remote_rec or None) != (base_rec or None))

        if phone_date_changed and not pc_date_changed:
            effective_due, effective_rec, rewrite_md_line = remote_due, remote_rec, True
            safe_print(f"🔄 Date pulled from Todoist for '{task_name}': {due_date} -> {remote_due}")
        elif pc_date_changed:
            if effective_rec:
                updates["due_string"] = _build_recurring_due_string(effective_rec, effective_due)
                if effective_rec.lower().startswith("every "):
                    updates["due_lang"] = "en"
            elif effective_due:
                try:
                    updates["due_date"] = dt_date.fromisoformat(str(effective_due))
                except Exception:
                    updates["due_string"] = str(effective_due)
            else:
                updates["due_string"] = "no date"
            safe_print(f"⬆️ Date updated on PC for '{task_name}': -> {effective_due}")
        elif remote_due and not due_date:
            effective_due, effective_rec, rewrite_md_line = remote_due, remote_rec, True
        elif due_date and not remote_due:
            updates["due_string"] = due_date

    if updates:
        if "due_date" in updates and isinstance(updates["due_date"], str):
            try:
                updates["due_date"] = dt_date.fromisoformat(updates["due_date"])
            except Exception:
                updates["due_string"] = updates.pop("due_date")
        safe_print(f"⬆️ Pushing updates to Todoist task '{todoist_task.content}': {updates}")
        try:
            updated_t = ctx["api"].update_task(task_id=todoist_task.id, **updates)
            if updated_t is not None and ("due_string" in updates or "due_date" in updates):
                u_due, u_rec = _extract_due_meta(updated_t)
                if u_due:
                    effective_due = u_due
                if u_rec is not None:
                    effective_rec = u_rec
                if effective_due != due_date or (effective_rec or None) != (recurring_due or None):
                    rewrite_md_line = True
        except Exception as e:
            safe_print(f"Failed to update task: {e}")

    if rewrite_md_line:
        line = format_task_line(
            name=effective_name,
            due_date=effective_due,
            recurring_due=effective_rec,
            priority=p["priority"],
            is_phone=p["is_phone"],
            is_checked=False,
            is_in_progress=p["is_in_progress"],
            sphere_prefix=p["sphere_prefix"],
            task_time=p["task_time"],
            tid=tid_str,
        )
    elif not line_tid and tid_str:
        line = inject_todoist_id(line, tid_str)

    if todoist_task.section_id != current_section_id and current_section_id:
        try:
            ctx["api"].move_task(task_id=todoist_task.id, section_id=current_section_id)
        except Exception as e:
            safe_print(f"Failed to move task: {e}")

    ctx["new_state"].add(effective_name, todoist_id=tid_str, due_date=effective_due, recurrence=effective_rec)
    return line


def _handle_unmatched_pc_task(
    p: dict,
    line: str,
    known_tid: str | None,
    current_section_name: str,
    current_section_id: str | None,
    ctx: dict,
    injected_tids: dict,
    removed_tids: set,
    removed_norms: set,
) -> str | None:
    """Handles a local active task missing from Todoist: archive, delete, or push as new."""
    task_name = p["name"]
    norm_pc_name = p["norm_name"]
    due_date = p["due_date"]
    recurring_due = p["recurring_due"]

    was_synced_before = (
        bool(p["tid"])
        or (known_tid and str(known_tid) in ctx["old_state"])
        or (task_name in ctx["old_state"])
        or (norm_pc_name in ctx["old_state"])
    )

    if was_synced_before:
        is_completed = (
            (known_tid and str(known_tid) in ctx["completed_ids"])
            or (norm_pc_name in ctx["completed_keys"])
            or (clean_task_display_text(task_name).lower() in ctx["completed_keys"])
        )
        if is_completed:
            safe_print(f"📱 Task completed on Phone/Todoist: '{task_name}' -> Archiving on PC")
            archive_task(p["content_full"], current_section_name)
        elif ctx["history_ok"]:
            safe_print(f"🗑️ Task deleted on Phone/Todoist: '{task_name}' -> Deleting on PC (not archiving)")
        else:
            safe_print(f"⚠️ Network error checking phone status for '{task_name}', keeping on PC.")
            return line

        if known_tid:
            removed_tids.add(str(known_tid))
        if norm_pc_name:
            removed_norms.add(norm_pc_name)
        _remove_from_local_json(ctx, task_name, norm_pc_name)
        return None

    safe_print(f"⬆️ Pushing new task to Todoist: {task_name}")
    try:
        kwargs = {"content": task_name, "project_id": ctx["inbox_project"].id}
        if current_section_id:
            kwargs["section_id"] = current_section_id
        if recurring_due:
            kwargs["due_string"] = _build_recurring_due_string(recurring_due, due_date)
            if recurring_due.lower().startswith("every "):
                kwargs["due_lang"] = "en"
        elif due_date:
            kwargs["due_string"] = due_date
        if any(k in current_section_name for k in ["Задачи недели", "High Priority"]):
            kwargs["priority"] = 4

        new_t = ctx["api"].add_task(**kwargs)
        new_tid = str(new_t.id)
        if norm_pc_name:
            injected_tids[norm_pc_name] = new_tid
        ctx["active_tasks"].append(new_t)
        ctx["active_by_name"][new_t.content] = new_t
        ctx["active_by_name"][clean_task_display_text(new_t.content)] = new_t
        ctx["active_by_id"][new_tid] = new_t
        ctx["matched_ids"].add(new_tid)

        clean_p_text = clean_task_display_text(task_name)
        lt_tmp = ctx["json_by_clean"].get(clean_p_text) or ctx["json_by_norm"].get(norm_pc_name)
        if lt_tmp is not None:
            lt_tmp["todoist_id"] = new_tid
        else:
            lt_tmp = {"id": str(uuid.uuid4()), "content": task_name, "checked": False, "subtasks": [], "todoist_id": new_tid}
            ctx["local_json"].append(lt_tmp)
            ctx["json_by_clean"][clean_p_text] = lt_tmp
            if norm_pc_name:
                ctx["json_by_norm"][norm_pc_name] = lt_tmp
        ctx["json_dirty"] = True

        ctx["new_state"].add(task_name, todoist_id=new_tid, due_date=due_date, recurrence=recurring_due)
        return format_task_line(
            name=task_name,
            due_date=due_date,
            recurring_due=recurring_due,
            priority=p["priority"],
            is_phone=p["is_phone"],
            is_checked=False,
            is_in_progress=p["is_in_progress"],
            sphere_prefix=p["sphere_prefix"],
            task_time=p["task_time"],
            tid=new_tid,
        )
    except Exception as e:
        safe_print(f"Failed to push {task_name}: {e}")
        return line


def _handle_checked_pc_task(p: dict, current_section_name: str, ctx: dict, removed_tids: set, removed_norms: set) -> None:
    """Closes a task checked on PC in Todoist and archives it cleanly."""
    task_name = p["name"]
    norm_pc_name = p["norm_name"]
    line_tid = p["tid"]
    known_tid = line_tid or ctx["local_name_to_tid"].get(task_name) or ctx["local_norm_to_tid"].get(norm_pc_name)

    todoist_task = ctx["active_by_id"].get(str(known_tid)) if known_tid else ctx["active_by_name"].get(task_name)
    if not todoist_task and not line_tid:
        todoist_task = next((t_obj for t_n, t_obj in ctx["active_by_name"].items() if is_duplicate(task_name, t_n)), None)

    if todoist_task:
        try:
            safe_print(f"✅ Closing task on Todoist (completed on PC): {task_name}")
            ctx["api"].complete_task(task_id=todoist_task.id)
            ctx["active_tasks"][:] = [t for t in ctx["active_tasks"] if t.id != todoist_task.id]
            ctx["active_by_name"].pop(todoist_task.content, None)
            ctx["active_by_id"].pop(str(todoist_task.id), None)
        except Exception as e:
            safe_print(f"Failed to close task on Todoist: {e}")

    safe_print(f"📦 Archiving completed task: {task_name}")
    archive_task(p["content_full"], current_section_name)
    if known_tid:
        removed_tids.add(str(known_tid))
    if norm_pc_name:
        removed_norms.add(norm_pc_name)
    _remove_from_local_json(ctx, task_name, norm_pc_name)


def _reconcile_markdown_file(file_path: str, ctx: dict) -> None:
    """Synchronizes one local Markdown tasks file against Todoist without holding FileLock during HTTP."""
    if not os.path.exists(file_path):
        return

    safe_print(f"Processing PC tasks in {os.path.basename(file_path)}...")
    with FileLock(file_path):
        file_mtime = os.path.getmtime(file_path)
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

    new_lines = []
    current_section_id = None
    current_section_name = "Inbox"
    injected_tids = {}
    removed_tids = set()
    removed_norms = set()
    non_task_prefixes = (">", "<!--", "-->", "RULES", "1. ", "2. ", "3. ", "4. ")

    for line in lines:
        p = parse_task_line(line)
        stripped = p["stripped"]

        if stripped.startswith(non_task_prefixes) or p["is_subtask"]:
            new_lines.append(line)
            continue

        if stripped.startswith(("## ", "### ")):
            current_section_name = stripped.replace("#", "").strip()
            current_section_id = get_or_create_section(current_section_name, ctx["inbox_project"], ctx["sections"])
            new_lines.append(line)
            continue

        if stripped.startswith(("- [ ] ", "- [/] ", "- [] ")):
            task_name, norm_pc_name, line_tid = p["name"], p["norm_name"], p["tid"]
            ctx["pc_task_names"].add(task_name)
            ctx["pc_norm_names"].add(norm_pc_name)

            known_tid = line_tid or ctx["local_name_to_tid"].get(task_name) or ctx["local_norm_to_tid"].get(norm_pc_name)
            todoist_task = ctx["active_by_id"].get(str(known_tid)) if known_tid else None
            if not todoist_task and not line_tid:
                todoist_task = ctx["active_by_name"].get(task_name) or ctx["active_by_norm"].get(norm_pc_name)
            if not todoist_task and not line_tid:
                todoist_task = next((t_obj for t_n, t_obj in ctx["active_by_name"].items() if is_duplicate(task_name, t_n)), None)

            if todoist_task:
                merged_line = _reconcile_matched_task(p, line, todoist_task, known_tid, current_section_id, ctx)
                if not line_tid and str(todoist_task.id) and norm_pc_name:
                    injected_tids[norm_pc_name] = str(todoist_task.id)
                new_lines.append(merged_line)
            else:
                out_line = _handle_unmatched_pc_task(
                    p, line, known_tid, current_section_name, current_section_id, ctx,
                    injected_tids, removed_tids, removed_norms,
                )
                if out_line is not None:
                    new_lines.append(out_line)
            continue

        if p["is_checked"]:
            _handle_checked_pc_task(p, current_section_name, ctx, removed_tids, removed_norms)
            continue

        new_lines.append(line)

    if new_lines != lines:
        with FileLock(file_path):
            if os.path.getmtime(file_path) == file_mtime:
                atomic_write_file(file_path, new_lines)
            else:
                with open(file_path, "r", encoding="utf-8") as rf:
                    fresh_lines = rf.readlines()
                merged = _merge_concurrent_lines(fresh_lines, injected_tids, removed_tids, removed_norms)
                if merged != fresh_lines:
                    atomic_write_file(file_path, merged)


def _reconcile_remote_orphans(ctx: dict, current_md_file: str, current_recurring_md_file: str) -> None:
    """Closes PC-deleted/duplicate remote tasks and pulls brand-new Todoist tasks to PC."""
    to_tasks_md, to_recurring_md = [], []
    processed_ids, seen_matched_keys = set(), set()

    for t_name, t_obj in list(ctx["active_by_name"].items()):
        if getattr(t_obj, "parent_id", None) is not None or t_obj.id in processed_ids:
            continue
        processed_ids.add(t_obj.id)

        norm_t = normalize_task_key(t_name)
        t_due, t_rec = _extract_due_meta(t_obj)

        if t_obj.id in ctx["matched_ids"]:
            seen_matched_keys.add(norm_t)
            continue

        is_on_pc = (norm_t in ctx["pc_norm_names"]) or (clean_task_display_text(t_name) in ctx["pc_task_names"])
        if is_on_pc:
            if norm_t in seen_matched_keys:
                safe_print(f"🧹 Closing duplicate task on Todoist: '{t_obj.content}' (id: {t_obj.id})")
                try:
                    ctx["api"].complete_task(task_id=t_obj.id)
                except Exception as e:
                    safe_print(f"Failed to close duplicate task on Todoist: {e}")
            else:
                ctx["matched_ids"].add(t_obj.id)
                seen_matched_keys.add(norm_t)
                ctx["new_state"].add(t_name, todoist_id=t_obj.id, due_date=t_due, recurrence=t_rec)
            continue

        if t_name in ctx["old_state"] or norm_t in ctx["old_state"] or str(t_obj.id) in ctx["old_state"]:
            safe_print(f"✅ Closing task on Todoist (deleted from PC): {t_name}")
            try:
                ctx["api"].complete_task(task_id=t_obj.id)
            except Exception as e:
                safe_print(f"Failed to close task: {e}")
        else:
            (to_recurring_md if (t_obj.due and t_obj.due.is_recurring) else to_tasks_md).append(t_name)
            ctx["new_state"].add(t_name, todoist_id=t_obj.id, due_date=t_due, recurrence=t_rec)

    if to_tasks_md and os.path.exists(current_md_file):
        safe_print(f"⬇️ Pulling new tasks to tasks.md: {to_tasks_md}")
        pull_tasks_to_file(
            current_md_file, to_tasks_md, "## 🗓 Прочее",
            ctx["active_by_name"], ctx["inbox_project"], ctx["sections"], ctx["api"],
        )

    if to_recurring_md and os.path.exists(current_recurring_md_file):
        safe_print(f"⬇️ Pulling new tasks to recurring_tasks.md: {to_recurring_md}")
        pull_tasks_to_file(
            current_recurring_md_file, to_recurring_md, "## Список регулярных задач",
            ctx["active_by_name"], ctx["inbox_project"], ctx["sections"], ctx["api"],
        )


def sync(force_refresh=False):
    """Main synchronization orchestrator between Markday Markdown files and Todoist."""
    current_md_file, current_recurring_md_file = _load_configured_sync_paths()

    api = reset_api_client() or get_api()
    if not api:
        safe_print("[Sync] Todoist API not configured. Aborting sync.")
        return {"status": "error", "message": "Todoist API not configured"}

    old_state = load_state()
    drained = old_state.drain_pending_actions(api)
    if drained > 0:
        save_state(old_state)

    safe_print("Fetching data from Todoist...")
    try:
        projects, inbox_project, sections, active_tasks = fetch_todoist_data(force_refresh=force_refresh)
    except Exception as e:
        safe_print("Network error. Sync aborted.", e)
        return {"status": "offline", "message": f"Network error: {e}", "drained": drained}

    # Always bind the exact client that succeeded in fetch_todoist_data (direct or proxy fallback)
    api = get_api()

    try:
        completed_ids, completed_keys, history_ok = fetch_completed_ids_and_keys(days=7)
    except Exception as e:
        safe_print(f"[Sync] Completed tasks fetch warning: {e}")
        completed_ids, completed_keys, history_ok = set(), set(), False

    try:
        handled_ids = sync_multi_projects(projects, active_tasks, api)
        if handled_ids:
            active_tasks = [t for t in active_tasks if t.id not in handled_ids]
    except Exception as e:
        safe_print(f"[Sync] Multi-project routing error: {e}")

    try:
        load_tasks_from_file(exclude_recurring=True)
    except Exception as e:
        safe_print(f"Error parsing tasks from file at sync start: {e}")

    try:
        local_json = load_tasks_json()
    except Exception as e:
        safe_print(f"Error building local tree whitelists: {e}")
        local_json = []
    parent_ids_start, local_name_to_tid, local_norm_to_tid, json_by_clean, json_by_norm = _build_local_id_maps(old_state, local_json)
    active_by_name, active_by_id, active_by_norm = _build_active_indexes(active_tasks)

    ctx = {
        "api": api,
        "inbox_project": inbox_project,
        "sections": sections,
        "active_tasks": active_tasks,
        "active_by_name": active_by_name,
        "active_by_id": active_by_id,
        "active_by_norm": active_by_norm,
        "completed_ids": completed_ids,
        "completed_keys": completed_keys,
        "history_ok": history_ok,
        "old_state": old_state,
        "new_state": SyncState(pending_actions=old_state.pending_actions),
        "matched_ids": set(),
        "pc_task_names": set(),
        "pc_norm_names": set(),
        "local_json": local_json,
        "json_by_clean": json_by_clean,
        "json_by_norm": json_by_norm,
        "json_dirty": False,
        "local_name_to_tid": local_name_to_tid,
        "local_norm_to_tid": local_norm_to_tid,
    }

    _reconcile_markdown_file(current_md_file, ctx)
    _reconcile_markdown_file(current_recurring_md_file, ctx)
    if ctx["json_dirty"]:
        save_tasks_json(ctx["local_json"])

    _reconcile_remote_orphans(ctx, current_md_file, current_recurring_md_file)

    sync_subtasks_lifecycle(api, active_tasks, active_by_name, old_state, parent_ids_start)

    try:
        for lt in load_tasks_json():
            parent_clean = clean_task_display_text(lt.get("content", ""))
            for sub in lt.get("subtasks", []):
                if sub.get("todoist_id") and not sub.get("checked"):
                    ctx["new_state"].add(f"{parent_clean} -> {clean_task_display_text(sub.get('content', ''))}")
    except Exception as state_err:
        safe_print(f"Error adding subtasks to state: {state_err}")

    save_state(ctx["new_state"])
    invalidate_tasks_file_cache()
    safe_print("Sync complete.")
    return {"status": "ok", "drained": drained}

