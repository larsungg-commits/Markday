"""
Task Time Blocking & Calendar Scheduling (core/bridges/tasks/time_blocking.py).
Uses storage module references cleanly after resolve_paths().
"""
import re

from core.atomic_io import AtomicFileLock as FileLock, atomic_write_file
from core.tasks_modules import storage
from core.tasks_parser import clean_task_display_text, invalidate_tasks_file_cache, load_tasks_json


def _locate_task_line(lines: list[str], title_to_find: str) -> int:
    clean_target = clean_task_display_text(title_to_find)
    for idx, line in enumerate(lines):
        m = re.match(r"^\s*-\s*\[\s*[ /]?\s*\]\s*(.*)$", line)
        if m and clean_task_display_text(m.group(1).strip()) == clean_target:
            return idx
    for idx, line in enumerate(lines):
        if title_to_find in line or (clean_target and clean_target in line):
            return idx
    return -1


def _edit_task_schedule(task_id: str, rewrite_line_fn) -> dict:
    try:
        storage.resolve_paths()
        tasks_json = load_tasks_json()
        matched_task = next((t for t in tasks_json if str(t.get("id")) == str(task_id)), None)
        if not matched_task:
            return {"status": "error", "message": "Задача не найдена"}

        with FileLock(storage.TASKS_FILE):
            with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()

            target_idx = _locate_task_line(lines, matched_task.get("content", ""))
            if target_idx == -1:
                return {"status": "error", "message": "Строка задачи не найдена"}

            raw_line = lines[target_idx]
            indent_match = re.match(r"^(\s*)", raw_line)
            indent = indent_match.group(1) if indent_match else ""
            body = raw_line.strip()
            tid_match = re.search(r"(<!--\s*tid:[^>]+-->)", body)
            tid_suffix = f" {tid_match.group(1)}" if tid_match else ""
            if tid_match:
                body = body.replace(tid_match.group(1), "").strip()

            lines[target_idx] = f"{indent}{rewrite_line_fn(body)}{tid_suffix}\n"
            atomic_write_file(storage.TASKS_FILE, lines)
            invalidate_tasks_file_cache()
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def assign_task_time(task_id: str, target_date_str: str, target_time_str: str | None = None):
    parts = target_date_str.split("-")
    if len(parts) != 3:
        return {"status": "error", "message": "Неверный формат даты"}
    date_formatted = f"{parts[2]}.{parts[1]}.{parts[0]}"

    def _rewrite(body: str) -> str:
        clean = re.sub(r"\s*\(\s*⏳\s*\**\d{1,2}\.\d{1,2}(?:\.\d{4})?\**\s*\)", "", body)
        if target_time_str is None:
            time_match = re.search(r"\s*\(⏰[^)]*\)", clean)
            preserved_time = time_match.group(0).strip() if time_match else ""
            clean = re.sub(r"\s*\(⏰[^)]*\)", "", clean)
            time_part = f" {preserved_time}" if preserved_time else ""
        else:
            clean = re.sub(r"\s*\(⏰[^)]*\)", "", clean)
            time_part = f" (⏰ {target_time_str})" if target_time_str else ""
        return f"{clean} (⏳ **{date_formatted}**){time_part}"

    return _edit_task_schedule(task_id, _rewrite)


def update_task_time_duration(task_id: str, start_hour_str: str, end_hour_str: str, target_date_str=None):
    h1 = start_hour_str if ":" in start_hour_str else f"{start_hour_str}:00"
    h2 = end_hour_str if ":" in end_hour_str else f"{end_hour_str}:00"
    time_range_str = f"{h1}-{h2}" if h1 != h2 else h1

    date_formatted = None
    if target_date_str and len(target_date_str.split("-")) == 3:
        p = target_date_str.split("-")
        date_formatted = f"{p[2]}.{p[1]}.{p[0]}"

    def _rewrite(body: str) -> str:
        clean = re.sub(r"\s*\(⏰[^)]*\)", "", body)
        if date_formatted:
            clean = re.sub(r"\s*\(\s*⏳\s*\**\d{1,2}\.\d{1,2}(?:\.\d{4})?\**\s*\)", "", clean)
            return f"{clean} (⏳ **{date_formatted}**) (⏰ {time_range_str})"
        return f"{clean} (⏰ {time_range_str})"

    return _edit_task_schedule(task_id, _rewrite)


def unassign_task_time(task_id: str):
    return _edit_task_schedule(task_id, lambda body: re.sub(r"\s*\(⏰[^)]*\)", "", body))


def unassign_task_date(task_id: str):
    def _rewrite(body: str) -> str:
        clean = re.sub(r"\s*\(⏰[^)]*\)", "", body)
        clean = re.sub(r"\s*\(\s*⏳\s*\**\d{1,2}\.\d{1,2}(?:\.\d{4})?\**\s*\)", "", clean)
        return clean.strip()

    return _edit_task_schedule(task_id, _rewrite)
