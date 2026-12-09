"""
Todoist Subtasks Synchronization Module (services/sync_modules/subtasks.py)
Handles bidirectional sync, healing, zombie ID cleansing, and deduplication
between tasks.json subtasks and Todoist subtasks.
"""
import uuid
from core.tasks_parser import (
    clean_task_display_text,
    load_tasks_json,
    save_tasks_json,
    sync_subtasks_to_file,
    load_tasks_from_file,
)
from services.sync_modules.state import safe_print


def sync_subtasks_lifecycle(
    api, active_tasks, active_task_names, old_state, parent_ids_start
):
    """Executes full bidirectional subtask synchronization:
    - Step 0: Zombie ID Cleansing & Orphan cleanup
    - Step 1: Root tasks sync & healing
    - Step 2: Inbound subtasks from Todoist to tasks.json
    - Step 3: Outbound new subtasks from Life OS to Todoist
    - Step 4: Status synchronization (completion on both sides)
    - Step 4.5: Deduplication of active subtasks on Todoist
    """
    try:
        try:
            load_tasks_from_file(exclude_recurring=True)
        except Exception as e:
            safe_print(f"Failed to load tasks from file before subtask sync: {e}")

        local_tasks = load_tasks_json()

        # Step 0: Zombie ID Cleansing
        modified_json_zombies = False
        all_active_todoist_ids = {t.id for t in active_tasks}
        todoist_tasks_by_id = {t.id: t for t in active_tasks}
        for lt in local_tasks:
            parent_todoist_id = lt.get("todoist_id")
            parent_changed = False
            old_p_id = parent_ids_start.get(lt["id"])
            new_p_id = lt.get("todoist_id")
            if new_p_id and old_p_id != new_p_id:
                parent_changed = True

            for sub in lt.get("subtasks", []):
                if parent_changed and sub.get("todoist_id"):
                    if sub.get("checked"):
                        continue
                    safe_print(
                        f"🧹 Clearing subtask ID for '{sub.get('content')}' because parent ID changed/healed"
                    )
                    sub["todoist_id"] = None
                    modified_json_zombies = True
                    continue

                sub_todoist_id = sub.get("todoist_id")
                if sub_todoist_id:
                    t_obj = todoist_tasks_by_id.get(sub_todoist_id)
                    if t_obj:
                        actual_parent_id = getattr(t_obj, "parent_id", None)
                        if actual_parent_id != parent_todoist_id:
                            safe_print(
                                f"🧹 Orphaned subtask detected: '{sub.get('content')}' has parent_id={actual_parent_id} on Todoist, but locally belongs to parent '{lt.get('content')}' (ID: {parent_todoist_id}). Clearing ID on PC and deleting root task on Todoist."
                            )
                            sub["todoist_id"] = None
                            modified_json_zombies = True
                            try:
                                api.delete_task(task_id=sub_todoist_id)
                                if sub_todoist_id in all_active_todoist_ids:
                                    all_active_todoist_ids.remove(sub_todoist_id)
                            except Exception as del_err:
                                safe_print(
                                    f"Failed to delete orphaned root task {sub_todoist_id} on Todoist: {del_err}"
                                )
                    else:
                        if not sub.get("checked"):
                            sub_clean = clean_task_display_text(
                                sub.get("content", "")
                            )
                            parent_clean = clean_task_display_text(
                                lt.get("content", "")
                            )
                            sub_key = f"{parent_clean} -> {sub_clean}"
                            if sub_key not in old_state:
                                safe_print(
                                    f"🧹 Zombie ID Cleansing (Step 0): Clearing zombie subtask ID for '{sub.get('content')}' under parent '{lt.get('content')}'"
                                )
                                sub["todoist_id"] = None
                                modified_json_zombies = True
        if modified_json_zombies:
            save_tasks_json(local_tasks)

        modified_json_parents = False
        for lt in local_tasks:
            if not lt.get("todoist_id"):
                parent_clean = clean_task_display_text(lt.get("content", ""))
                for t in active_tasks:
                    if getattr(t, "parent_id", None) is None:
                        if clean_task_display_text(t.content) == parent_clean:
                            lt["todoist_id"] = t.id
                            modified_json_parents = True
                            safe_print(
                                f"Healed parent todoist_id on start of subtask sync: '{lt.get('content')}' -> {t.id}"
                            )
                            for sub in lt.get("subtasks", []):
                                if sub.get("todoist_id"):
                                    safe_print(
                                        f"  Resetting subtask ID: '{sub.get('content')}' because parent was healed"
                                    )
                                    sub["todoist_id"] = None
                            break
        if modified_json_parents:
            save_tasks_json(local_tasks)

        # Step 1: Root tasks sync
        todoist_roots = [
            t for t in active_tasks if getattr(t, "parent_id", None) is None
        ]

        for t in todoist_roots:
            matched_local = None
            for lt in local_tasks:
                if lt.get("todoist_id") == t.id:
                    matched_local = lt
                    break
            if not matched_local:
                clean_t_content = clean_task_display_text(t.content)
                for lt in local_tasks:
                    if (
                        clean_task_display_text(
                            lt.get("content", lt.get("text", ""))
                        )
                        == clean_t_content
                    ):
                        matched_local = lt
                        lt["todoist_id"] = t.id
                        for sub in lt.get("subtasks", []):
                            if sub.get("todoist_id") and not sub.get("checked"):
                                safe_print(
                                    f"  Resetting subtask ID in Step 1: '{sub.get('content')}' because parent was healed"
                                )
                                sub["todoist_id"] = None
                        break

            if matched_local:
                matched_local["content"] = clean_task_display_text(t.content)
            else:
                new_lt = {
                    "id": str(uuid.uuid4()),
                    "content": clean_task_display_text(t.content),
                    "checked": False,
                    "todoist_id": t.id,
                    "subtasks": [],
                }
                local_tasks.append(new_lt)

        save_tasks_json(local_tasks)
        sync_subtasks_to_file()

        # Step 2: Inbound subtasks from Todoist
        todoist_subtasks = [
            t for t in active_tasks if getattr(t, "parent_id", None) is not None
        ]

        todoist_id_to_local_id = {}
        for lt in local_tasks:
            if lt.get("todoist_id"):
                todoist_id_to_local_id[lt["todoist_id"]] = lt["id"]

        local_tasks = load_tasks_json()
        active_todoist_sub_ids = {t.id for t in todoist_subtasks}

        for t in todoist_subtasks:
            parent_todoist_id = t.parent_id
            parent_local_id = todoist_id_to_local_id.get(parent_todoist_id)
            if not parent_local_id:
                continue

            parent_task = next(
                (lt for lt in local_tasks if lt["id"] == parent_local_id), None
            )
            if parent_task:
                if "subtasks" not in parent_task or not isinstance(
                    parent_task["subtasks"], list
                ):
                    parent_task["subtasks"] = []

                matched_sub = None
                for sub in parent_task["subtasks"]:
                    if sub.get("todoist_id") == t.id:
                        matched_sub = sub
                        break
                if not matched_sub:
                    clean_sub_content = clean_task_display_text(t.content)
                    for sub in parent_task["subtasks"]:
                        if (
                            clean_task_display_text(sub.get("content", ""))
                            == clean_sub_content
                        ):
                            matched_sub = sub
                            sub["todoist_id"] = t.id
                            break

                if matched_sub:
                    matched_sub["content"] = clean_task_display_text(t.content)
                else:
                    new_sub = {
                        "id": str(uuid.uuid4()),
                        "content": clean_task_display_text(t.content),
                        "checked": False,
                        "todoist_id": t.id,
                    }
                    parent_task["subtasks"].append(new_sub)

        save_tasks_json(local_tasks)
        sync_subtasks_to_file()

        # Step 3: Outbound subtasks to Todoist
        local_tasks = load_tasks_json()
        modified_json = False
        for lt in local_tasks:
            parent_todoist_id = lt.get("todoist_id")
            if not parent_todoist_id:
                parent_clean = clean_task_display_text(lt.get("content", ""))
                for t in active_tasks:
                    if getattr(t, "parent_id", None) is None:
                        if clean_task_display_text(t.content) == parent_clean:
                            parent_todoist_id = t.id
                            lt["todoist_id"] = t.id
                            modified_json = True
                            safe_print(
                                f"Healed parent todoist_id for '{lt.get('content')}' -> {t.id}"
                            )
                            for sub in lt.get("subtasks", []):
                                if sub.get("todoist_id") and not sub.get("checked"):
                                    safe_print(
                                        f"  Resetting subtask ID in Step 3: '{sub.get('content')}' because parent was healed"
                                    )
                                    sub["todoist_id"] = None
                            break

            if parent_todoist_id:
                for sub in lt.get("subtasks", []):
                    if not sub.get("todoist_id"):
                        safe_print(
                            f"⬆️ Pushing new subtask to Todoist: '{sub.get('content')}'"
                        )
                        try:
                            new_t = api.add_task(
                                content=sub.get("content"),
                                parent_id=parent_todoist_id,
                            )
                            sub["todoist_id"] = new_t.id
                            modified_json = True

                            if sub.get("checked"):
                                safe_print(
                                    f"✅ Immediately closing newly pushed subtask on Todoist: '{sub.get('content')}'"
                                )
                                try:
                                    if hasattr(api, "close_task"):
                                        api.close_task(task_id=new_t.id)
                                    else:
                                        api.complete_task(task_id=new_t.id)
                                except Exception as close_err:
                                    safe_print(
                                        f"Failed to immediately close subtask on Todoist: {close_err}"
                                    )
                            else:
                                active_tasks.append(new_t)
                                active_task_names[new_t.content] = new_t
                                active_task_names[
                                    clean_task_display_text(new_t.content)
                                ] = new_t
                        except Exception as push_err:
                            safe_print(
                                f"Failed to push subtask {sub.get('content')}: {push_err}"
                            )

        if modified_json:
            save_tasks_json(local_tasks)
            sync_subtasks_to_file()

        # Step 4: Statuses sync
        local_tasks = load_tasks_json()
        modified_json = False

        # Close on Todoist if completed locally
        for lt in local_tasks:
            for sub in lt.get("subtasks", []):
                sub_todoist_id = sub.get("todoist_id")
                if (
                    sub.get("checked")
                    and sub_todoist_id
                    and sub_todoist_id in active_todoist_sub_ids
                ):
                    safe_print(
                        f"✅ Closing subtask on Todoist (completed locally): {sub.get('content')}"
                    )
                    try:
                        if hasattr(api, "close_task"):
                            api.close_task(task_id=sub_todoist_id)
                        else:
                            api.complete_task(task_id=sub_todoist_id)
                        if sub_todoist_id in active_todoist_sub_ids:
                            active_todoist_sub_ids.remove(sub_todoist_id)
                    except Exception as sub_err:
                        safe_print(f"Failed to close subtask on Todoist: {sub_err}")

        # Close locally if completed in Todoist
        all_active_todoist_ids = {t.id for t in active_tasks}
        for lt in local_tasks:
            parent_clean = clean_task_display_text(lt.get("content", ""))
            for sub in lt.get("subtasks", []):
                sub_todoist_id = sub.get("todoist_id")
                if sub_todoist_id and sub_todoist_id not in all_active_todoist_ids:
                    if not sub.get("checked"):
                        sub_clean = clean_task_display_text(sub.get("content", ""))
                        sub_key = f"{parent_clean} -> {sub_clean}"
                        if sub_key in old_state:
                            sub["checked"] = True
                            modified_json = True
                            safe_print(
                                f"🔄 Subtask completed in Todoist: {sub.get('content')} (marked checked locally)"
                            )
                        else:
                            safe_print(
                                f"🧹 Clearing zombie subtask ID (Step 4.B): '{sub.get('content')}'"
                            )
                            sub["todoist_id"] = None
                            modified_json = True

        if modified_json:
            save_tasks_json(local_tasks)
            sync_subtasks_to_file()

    except Exception as subtask_sync_err:
        safe_print(f"[Todoist Sync] Error during subtask synchronization: {subtask_sync_err}")

    # Step 4.5: Deduplication of active subtasks in Todoist
    try:
        parent_subs_map = {}
        for t in active_tasks:
            pid = getattr(t, "parent_id", None)
            if pid:
                if pid not in parent_subs_map:
                    parent_subs_map[pid] = {}
                key = clean_task_display_text(t.content).lower()
                if key in parent_subs_map[pid]:
                    safe_print(
                        f"🧹 Deleting duplicate active subtask on Todoist: '{t.content}' (parent_id={pid})"
                    )
                    try:
                        api.delete_task(task_id=t.id)
                    except Exception as dup_err:
                        safe_print(f"  Failed to delete duplicate: {dup_err}")
                else:
                    parent_subs_map[pid][key] = t
    except Exception as dedup_err:
        safe_print(f"[Todoist Sync] Error during subtask deduplication: {dedup_err}")
