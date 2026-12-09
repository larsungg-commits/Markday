"""
Tasks Archive Manager (core/bridges/tasks/archive.py).
Handles reading, summarizing, restoring, editing, and deleting completed tasks in archive.md.
"""
import os
import re
from datetime import date

from core.atomic_io import AtomicFileLock as FileLock, atomic_write_file
from core.directions import get_direction_meta
from core.tasks_modules import storage
from core.tasks_parser import (
    classify_task_to_pillar,
    clean_task_display_text,
    extract_task_difficulty,
    parse_archive_file,
    restore_archived_task_in_file,
    strip_category_prefix,
)


def _extract_regex_date(pattern: str, raw_line: str):
    if not raw_line:
        return None
    m = re.search(pattern, raw_line)
    if m:
        try:
            year = int(m.group(3)) if m.group(3) else date.today().year
            return date(year, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def extract_fact_date(raw_line: str):
    return _extract_regex_date(r"\((?:Выполнено|Completed|✅):\s*(\d{2})\.(\d{2})(?:\.(\d{4}))?", raw_line)


def extract_plan_date(raw_line: str):
    return _extract_regex_date(r"\(⏳\s*\**(\d{2})\.(\d{2})(?:\.(\d{4}))?\**\)", raw_line)


def archive_search_key(raw_title: str) -> str:
    return (raw_title or "")[:60]


def _find_archive_line_idx(lines: list[str], raw_title: str) -> int:
    raw_clean = (raw_title or "").strip()
    if not raw_clean:
        return -1
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("-") and (stripped[1:].strip() == raw_clean or stripped == raw_clean):
            return i
    search_key = archive_search_key(raw_clean)
    for i, line in enumerate(lines):
        if search_key and search_key in line and line.strip().startswith("-"):
            return i
    return -1


def get_archived_tasks(month_filter: str = "All", sphere_filter: str = "All", search_query: str = ""):
    """Returns archived tasks with month list and calm summary metrics."""
    try:
        storage.resolve_paths()
        archive_data = parse_archive_file()
        tasks = []
        months = list(archive_data.keys())

        months_to_scan = months
        if month_filter and month_filter not in ("All", "Все", "Все месяцы", "All months", "all"):
            months_to_scan = [month_filter] if month_filter in archive_data else []

        by_direction = {}
        on_time_count = 0
        with_plan_count = 0
        late_count = 0

        for month in months_to_scan:
            for t in archive_data.get(month, []):
                raw_line = t["task"]
                direction = classify_task_to_pillar(raw_line)
                dir_meta = get_direction_meta(direction)
                clean_title = clean_task_display_text(raw_line)
                clean_title = re.sub(r"\((?:Выполнено|Completed|✅):\s*[^)]+\)", "", clean_title).strip()

                if sphere_filter and sphere_filter not in ("All", "Все", "all"):
                    if direction.lower() != sphere_filter.lower():
                        continue

                if search_query and search_query.lower() not in clean_title.lower():
                    continue

                difficulty = extract_task_difficulty(raw_line)
                fact_date = extract_fact_date(raw_line)
                plan_date = extract_plan_date(raw_line)

                due_display = ""
                due_raw = ""
                fact_date_raw = ""
                is_late = False
                delay_days = 0

                if fact_date:
                    fact_date_raw = fact_date.strftime("%Y-%m-%d")
                    fact_str = fact_date.strftime("%d.%m.%Y")
                    if plan_date:
                        with_plan_count += 1
                        due_raw = plan_date.strftime("%Y-%m-%d")
                        delta_days = (fact_date - plan_date).days
                        if delta_days <= 0:
                            due_display = fact_str
                            on_time_count += 1
                        else:
                            due_display = f"{fact_str} (+{delta_days}д)"
                            is_late = True
                            delay_days = delta_days
                            late_count += 1
                    else:
                        due_display = fact_str

                by_direction[direction] = by_direction.get(direction, 0) + 1

                parsed_subtasks = []
                for sub in t.get("subtasks", []):
                    sub_strip = sub.strip()
                    parsed_subtasks.append({
                        "content": re.sub(r"^\s*-\s*\[\s*[xX\s]\s*\]\s*", "", sub_strip).strip(),
                        "checked": "[x]" in sub_strip.lower(),
                    })

                tasks.append({
                    "raw": raw_line,
                    "raw_title": raw_line,
                    "title": clean_title,
                    "month": month,
                    "pillar": direction,
                    "direction": direction,
                    "direction_color": dir_meta["color"],
                    "direction_bg": dir_meta["bg"],
                    "priority": difficulty,
                    "due": due_display,
                    "due_raw": due_raw,
                    "fact_date": fact_date_raw,
                    "is_late": is_late,
                    "delay_days": delay_days,
                    "subtasks": parsed_subtasks,
                })

        on_time_pct = round((on_time_count / with_plan_count) * 100) if with_plan_count else 100
        return {
            "months": months,
            "tasks": tasks,
            "summary": {
                "total": len(tasks),
                "on_time": on_time_count,
                "late": late_count,
                "on_time_pct": on_time_pct,
                "by_direction": by_direction,
            },
        }
    except Exception as e:
        print(f"[TasksArchive] Archive error: {e}")
        return {"months": [], "tasks": [], "summary": {"total": 0, "on_time": 0, "late": 0, "on_time_pct": 100, "by_direction": {}}}


def restore_archived_task(raw_title: str):
    return restore_archived_task_in_file(raw_title)


def _mutate_archive_task(raw_title: str, mutate_lines_fn):
    try:
        storage.resolve_paths()
        archive_path = storage.ARCHIVE_FILE
        if not os.path.exists(archive_path):
            return {"status": "error", "message": "archive.md не найден"}

        with FileLock(archive_path):
            with open(archive_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            new_lines, found = mutate_lines_fn(lines, raw_title)
            if found:
                atomic_write_file(archive_path, new_lines)
                storage.invalidate_tasks_file_cache()
        return {"status": "ok" if found else "error", "message": "" if found else "Задача не найдена"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def save_corrected_archive_date(raw_title: str, new_date_str: str):
    try:
        parts = new_date_str.split("-")
        new_date = date(int(parts[0]), int(parts[1]), int(parts[2]))
        new_date_fmt = new_date.strftime("%d.%m.%Y")
    except Exception as e:
        return {"status": "error", "message": str(e)}

    def _mutate(lines, raw_key):
        idx = _find_archive_line_idx(lines, raw_key)
        if idx == -1:
            return lines, False
        line = lines[idx]
        new_line = re.sub(r"\((?:Выполнено|✅):\s*[^)]+\)", f"(Выполнено: {new_date_fmt})", line)
        if new_line == line:
            new_line = line.rstrip() + f" (Выполнено: {new_date_fmt})\n"
        lines[idx] = new_line
        return lines, True

    return _mutate_archive_task(raw_title, _mutate)


def delete_archived_task(raw_title: str):
    def _mutate(lines, raw_key):
        idx = _find_archive_line_idx(lines, raw_key)
        if idx == -1:
            return lines, False
        end_idx = idx + 1
        while end_idx < len(lines):
            ln = lines[end_idx]
            if ln.startswith((" ", "\t")) and ln.strip().startswith("-"):
                end_idx += 1
            else:
                break
        del lines[idx:end_idx]
        return lines, True

    return _mutate_archive_task(raw_title, _mutate)


def edit_archived_task(raw_title: str, title: str, sphere: str = "Прочее", due: str = "", priority: int = 1, fact_date: str = ""):
    val = re.sub(r"\s*\(\s*⭐\s*[1-5]\s*\)", "", title.strip())
    val = strip_category_prefix(f"{val} (⭐{priority})")
    if sphere and sphere != "Прочее":
        val = f"**{sphere}:** {val}"
    if due and len(due.split("-")) == 3:
        p = due.split("-")
        val = f"{val} (⏳ {p[2]}.{p[1]}.{p[0]})"
    if fact_date and len(fact_date.split("-")) == 3:
        p = fact_date.split("-")
        val = f"{val} (Выполнено: {p[2]}.{p[1]}.{p[0]})"

    def _mutate(lines, raw_key):
        idx = _find_archive_line_idx(lines, raw_key)
        if idx == -1:
            return lines, False
        m = re.match(r"^(\s*-\s*\[\s*[xX]\s*\]\s*)", lines[idx])
        prefix = m.group(1) if m else "- [x] "
        lines[idx] = f"{prefix}{val}\n"
        return lines, True

    return _mutate_archive_task(raw_title, _mutate)
