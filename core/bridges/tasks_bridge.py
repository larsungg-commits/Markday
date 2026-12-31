"""
Tasks Domain Bridge (core/bridges/tasks_bridge.py).
Exposes Tasks, Subtasks, Calendar + Heatmap, Time Blocking, Archive, and Recurring tasks to PyWebView.
"""
from core.bridges.base import BaseBridge
from core.bridges.tasks import archive as tasks_archive
from core.bridges.tasks import crud as tasks_crud
from core.bridges.tasks import time_blocking as tasks_time
from core.tasks_modules.loader import compute_heat_level


class TasksBridge(BaseBridge):
    """Bridge mixin for Tasks, Calendar, and Archive operations."""

    def get_tasks(self, sphere_filter: str = "All", search_query: str = ""):
        with self.lock:
            return tasks_crud.get_tasks(sphere_filter, search_query)

    def get_calendar_data(self):
        """Returns active tasks mapped by date_iso with weighted heatmap levels, plus overdue & unscheduled tasks."""
        with self.lock:
            sections = tasks_crud.get_tasks("All", "")
            days = {}
            overdue = []
            unscheduled = []

            for sec in sections:
                for t in sec.get("tasks", []):
                    due_iso = t.get("due_iso", "")
                    if not due_iso:
                        unscheduled.append(t)
                        continue
                    if t.get("is_overdue"):
                        overdue.append(t)

                    bucket = days.setdefault(due_iso, {"tasks": [], "count": 0, "weight_sum": 0, "heat_level": 0})
                    bucket["tasks"].append(t)
                    bucket["count"] += 1
                    bucket["weight_sum"] += int(t.get("weight", 1) or 1)

            for _, bucket in days.items():
                bucket["tasks"].sort(key=lambda x: (x.get("time") or "99:99", -(x.get("priority") or 1), x.get("title", "")))
                bucket["heat_level"] = compute_heat_level(bucket["count"], bucket["weight_sum"])

            return {
                "days": days,
                "overdue": overdue,
                "unscheduled": unscheduled,
            }

    def toggle_task_in_progress(self, task_id_or_title: str, raw_title: str = ""):
        with self.lock:
            return tasks_crud.toggle_task_in_progress(task_id_or_title, raw_title)

    def edit_task(self, task_id_or_title, new_title, new_sphere="Прочее", new_due="", new_priority=1, raw_title="", new_recurrence=None, new_time=None, local_path=None, **kwargs):
        with self.lock:
            return tasks_crud.edit_task(task_id_or_title, new_title, new_sphere, new_due, new_priority, raw_title, new_recurrence, new_time, local_path=local_path, **kwargs)

    def add_subtask(self, task_id: str, subtask_title: str):
        with self.lock:
            return tasks_crud.add_subtask(task_id, subtask_title)

    def toggle_subtask_checked(self, task_id: str, subtask_id: str):
        with self.lock:
            return tasks_crud.toggle_subtask_checked(task_id, subtask_id)

    def delete_subtask(self, task_id: str, subtask_id: str):
        with self.lock:
            return tasks_crud.delete_subtask(task_id, subtask_id)

    def add_task(self, title: str, sphere: str = "Прочее", due: str = "", priority: int = 1, subtasks=None, recurrence: str = "", task_time: str = ""):
        with self.lock:
            return tasks_crud.add_task(title, sphere, due, priority, subtasks, recurrence, task_time)

    def complete_task(self, task_id_or_title: str, raw_title: str = ""):
        with self.lock:
            return tasks_crud.complete_task(task_id_or_title, raw_title)

    def delete_task(self, task_id_or_title: str, raw_title: str = ""):
        with self.lock:
            return tasks_crud.delete_task(task_id_or_title, raw_title)

    def transfer_to_media(self, task_id_or_title: str, category: str = "movies", note: str = "", rating=None):
        with self.lock:
            return tasks_crud.transfer_to_media(task_id_or_title, category, note, rating=rating)

    def clear_tasks_cache(self):
        with self.lock:
            return tasks_crud.clear_tasks_cache()

    def trigger_todoist_sync(self, force_refresh: bool = True):
        from services.sync_runner import run_sync_once
        return run_sync_once(force_refresh=force_refresh)

    # Time blocking / calendar drag-drop
    def assign_task_time(self, task_id: str, target_date_str: str, target_time_str=None):
        with self.lock:
            return tasks_time.assign_task_time(task_id, target_date_str, target_time_str)

    def update_task_time_duration(self, task_id: str, start_hour_str: str, end_hour_str: str, target_date_str=None):
        with self.lock:
            return tasks_time.update_task_time_duration(task_id, start_hour_str, end_hour_str, target_date_str)

    def unassign_task_time(self, task_id: str):
        with self.lock:
            return tasks_time.unassign_task_time(task_id)

    def unassign_task_date(self, task_id: str):
        with self.lock:
            return tasks_time.unassign_task_date(task_id)

    # Archive
    def get_archived_tasks(self, month_filter: str = "All", sphere_filter: str = "All", search_query: str = ""):
        with self.lock:
            return tasks_archive.get_archived_tasks(month_filter, sphere_filter, search_query)

    def restore_archived_task(self, raw_title: str):
        with self.lock:
            return tasks_archive.restore_archived_task(raw_title)

    def save_corrected_archive_date(self, raw_title: str, new_date_str: str):
        with self.lock:
            return tasks_archive.save_corrected_archive_date(raw_title, new_date_str)

    def delete_archived_task(self, raw_title: str):
        with self.lock:
            return tasks_archive.delete_archived_task(raw_title)

    def edit_archived_task(self, raw_title: str, title: str, sphere: str = "Прочее", due: str = "", priority: int = 1, fact_date: str = ""):
        with self.lock:
            return tasks_archive.edit_archived_task(raw_title, title, sphere, due, priority, fact_date)
