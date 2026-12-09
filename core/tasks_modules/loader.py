"""
Tasks Loader Module (core/tasks_modules/loader.py)
Handles parsing tasks.md, 7-day rolling window auto-migration,
subtasks synchronization, and weighted calendar events/heatmap data.
"""
import datetime
import os
import re
import uuid

from core.atomic_io import AtomicFileLock as FileLock, atomic_write_file
from core.tasks_modules import storage
from core.tasks_modules.tokens import (
    classify_task_to_pillar,
    clean_task_display_text,
    extract_task_difficulty,
    extract_task_time,
    get_base_task_text,
    get_deadline_date,
)


def auto_migrate_tasks_to_week() -> bool:
    """Moves tasks with deadlines <= 7 days into 'Задачи недели' and tasks > 7 days back to their direction section."""
    storage.resolve_paths()
    filepath = storage.TASKS_FILE
    if not os.path.exists(filepath):
        return False

    try:
        with FileLock(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()

            current_section = "Прочее"
            section_ranges = []
            current_start = 0

            for i, line in enumerate(lines):
                stripped = line.strip()
                if re.match(r"^#{1,3} ", stripped):
                    header = re.sub(r"^#{1,3} ", "", stripped).strip()
                    if i > 0:
                        section_ranges.append({"name": current_section, "start_line": current_start, "end_line": i})
                    current_section = header
                    current_start = i
            section_ranges.append({"name": current_section, "start_line": current_start, "end_line": len(lines)})

            if not any("задачи недели" in s["name"].lower() for s in section_ranges):
                return False

            today = datetime.date.today()
            max_date = today + datetime.timedelta(days=7)
            lines_to_remove = set()
            tasks_to_week = []
            tasks_from_week = []

            for sec in section_ranges:
                is_week = "задачи недели" in sec["name"].lower()
                if "регулярные" in sec["name"].lower():
                    continue

                for i in range(sec["start_line"], sec["end_line"]):
                    line = lines[i]
                    if line.startswith((" ", "\t")):
                        continue
                    stripped = line.strip()
                    if stripped.startswith(("- [ ]", "- [/]", "- []")):
                        task_text = stripped[4:].strip() if stripped.startswith("- []") else stripped[5:].strip()
                        deadline = get_deadline_date(task_text)
                        if not deadline:
                            continue
                        span_lines = [line]
                        span_indices = [i]
                        j = i + 1
                        while j < sec["end_line"] and lines[j].startswith((" ", "\t")) and lines[j].strip().startswith("-"):
                            span_lines.append(lines[j])
                            span_indices.append(j)
                            j += 1
                        if is_week and deadline > max_date:
                            tasks_from_week.append((span_lines, classify_task_to_pillar(line)))
                            lines_to_remove.update(span_indices)
                        elif not is_week and deadline <= max_date:
                            tasks_to_week.append(span_lines)
                            lines_to_remove.update(span_indices)

            if not tasks_to_week and not tasks_from_week:
                return False

            new_lines = [line for idx, line in enumerate(lines) if idx not in lines_to_remove]

            def insert_task_into_section(lines_list, category_keyword, task_lines):
                header_idx = next(
                    (idx for idx, ln in enumerate(lines_list) if ln.strip().startswith("##") and category_keyword.lower() in ln.lower()),
                    -1,
                )
                normalized = [ln if ln.endswith("\n") else ln + "\n" for ln in task_lines]
                if header_idx == -1:
                    lines_list.extend(normalized)
                    return
                insert_idx = len(lines_list)
                for idx in range(header_idx + 1, len(lines_list)):
                    s = lines_list[idx].strip()
                    if s.startswith("##") or s == "---":
                        insert_idx = idx
                        break
                while insert_idx > header_idx + 1 and lines_list[insert_idx - 1].strip() == "":
                    insert_idx -= 1
                for ln in reversed(normalized):
                    lines_list.insert(insert_idx, ln)

            for task_span in tasks_to_week:
                insert_task_into_section(new_lines, "Задачи недели", task_span)
            for task_span, category in tasks_from_week:
                insert_task_into_section(new_lines, category, task_span)

            atomic_write_file(filepath, new_lines)
            storage.invalidate_tasks_file_cache()
        return True
    except Exception as e:
        print(f"[TasksLoader] Error during week auto-migration: {e}")
        return False


def load_tasks_from_file(exclude_recurring: bool = False, recurring_only: bool = False):
    storage.resolve_paths()
    filepath = storage.TASKS_FILE
    if not os.path.exists(filepath):
        return [], []

    cache_key = (filepath, exclude_recurring, recurring_only)
    try:
        current_mtime = os.path.getmtime(filepath)
        if cache_key in storage._tasks_file_cache:
            cached_mtime, cached_lines, cached_sections = storage._tasks_file_cache[cache_key]
            if current_mtime == cached_mtime:
                return list(cached_lines), [(sec, list(tasks)) for sec, tasks in cached_sections]
    except Exception:
        pass

    if not recurring_only:
        auto_migrate_tasks_to_week()

    try:
        with FileLock(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()

            modified = False
            normalized_lines = []
            for line in lines:
                new_line = re.sub(r"^(\s*)[-*+]\s*\[\]\s*", r"\1- [ ] ", line)
                new_line = re.sub(r"^(\s*)[*+]\s*\[([ /xX]?)\s*\]\s*", r"\1- [\2] ", new_line)
                if new_line != line:
                    modified = True
                normalized_lines.append(new_line)
            if modified:
                lines = normalized_lines
                atomic_write_file(filepath, lines)

        current_mtime = os.path.getmtime(filepath)

        # Sync parent/subtask UUIDs with tasks.json
        try:
            parsed_parents = []
            current_parent = None
            for idx, line in enumerate(lines):
                stripped = line.strip()
                if not stripped.startswith(("- [ ]", "- [/]", "- [x]", "- [X]", "- []")):
                    if not stripped or stripped.startswith("#"):
                        current_parent = None
                    continue
                is_subtask = line.startswith((" ", "\t"))
                m = re.match(r"^\s*-\s*\[\s*([ xX/]?)\s*\]\s*(.*)$", line)
                if not m:
                    continue
                status_task = m.group(1).lower() == "x"
                content_clean = clean_task_display_text(m.group(2))
                if not is_subtask:
                    current_parent = {"content": content_clean, "checked": status_task, "subtasks": []}
                    parsed_parents.append(current_parent)
                elif current_parent is not None:
                    current_parent["subtasks"].append({"content": content_clean, "checked": status_task})

            json_tasks = storage.load_tasks_json()
            json_by_clean = {
                clean_task_display_text(jt.get("content", jt.get("text", ""))): jt
                for jt in json_tasks
            }
            sub_keys_by_id = {
                str(jt.get("id", id(jt))): {
                    clean_task_display_text(js.get("content", ""))
                    for js in jt.get("subtasks", [])
                }
                for jt in json_tasks
            }
            json_modified = False
            for p in parsed_parents:
                p_clean = clean_task_display_text(p["content"])
                matched_json = json_by_clean.get(p_clean)
                if matched_json is None:
                    matched_json = {"id": str(uuid.uuid4()), "content": p["content"], "checked": p["checked"], "subtasks": []}
                    json_tasks.append(matched_json)
                    json_by_clean[p_clean] = matched_json
                    sub_keys_by_id[matched_json["id"]] = set()
                    json_modified = True
                existing_subs = sub_keys_by_id.setdefault(str(matched_json.get("id", id(matched_json))), set())
                for sub in p["subtasks"]:
                    sub_clean = clean_task_display_text(sub["content"])
                    if sub_clean not in existing_subs:
                        matched_json.setdefault("subtasks", []).append({"id": str(uuid.uuid4()), "content": sub["content"], "checked": sub["checked"]})
                        existing_subs.add(sub_clean)
                        json_modified = True

            if json_modified:
                storage.save_tasks_json(json_tasks)
        except Exception as sync_ex:
            print(f"[TasksLoader] Error syncing subtasks on load: {sync_ex}")

        current_section = "Прочее"
        section_tasks = []
        pending_sections = []

        for i, line in enumerate(lines):
            stripped = line.strip()
            if re.match(r"^#{1,3} ", stripped):
                header = re.sub(r"^#{1,3} ", "", stripped).strip()
                if section_tasks:
                    pending_sections.append((current_section, section_tasks))
                section_tasks = []
                current_section = header
                continue

            if line.startswith((" ", "\t")):
                continue

            if stripped.startswith(("- [ ]", "- [/]", "- []")):
                task_text = stripped[4:].strip() if stripped.startswith("- []") else stripped[5:].strip()
                is_recurring = (
                    "🔁" in task_text or "🔄" in task_text or "🔁" in current_section
                    or "🔄" in current_section or "every" in task_text.lower()
                    or "регулярные" in current_section.lower()
                )
                if exclude_recurring and is_recurring:
                    continue
                if recurring_only and not is_recurring:
                    continue
                section_tasks.append((i, task_text))

        if section_tasks:
            pending_sections.append((current_section, section_tasks))

        storage._tasks_file_cache[cache_key] = (current_mtime, lines, pending_sections)
        return list(lines), [(sec, list(tasks)) for sec, tasks in pending_sections]
    except Exception as e:
        print(f"[TasksLoader] Error loading tasks from {filepath}: {e}")
        return [], []


def compute_task_weight(priority: int, time_str: str | None = None) -> int:
    """Computes workload weight for a task used in calendar heatmap calculations."""
    weight = max(1, min(3, int(priority or 1)))
    if time_str and "-" in str(time_str):
        try:
            start_s, end_s = str(time_str).split("-", 1)
            sh, sm = [int(x) for x in start_s.strip().split(":")]
            eh, em = [int(x) for x in end_s.strip().split(":")]
            duration_mins = (eh * 60 + em) - (sh * 60 + sm)
            if duration_mins >= 120:
                weight += 1
        except Exception:
            pass
    return weight


def compute_heat_level(count: int, weight_sum: int) -> int:
    """Maps day task count & weighted score into heatmap level 0..3."""
    if count <= 0:
        return 0
    if count >= 4 or weight_sum >= 5:
        return 3
    if count == 3 or weight_sum >= 3:
        return 2
    return 1


def get_calendar_events() -> dict:
    """Returns dictionary of date_iso -> list of events for active tasks."""
    storage.resolve_paths()
    filepath = storage.TASKS_FILE
    events = {}
    if not os.path.exists(filepath):
        return events

    task_pattern = re.compile(r"^-\s*\[\s*[ /]\s*\]\s*(.*)$")
    try:
        with FileLock(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()
    except Exception as e:
        print(f"[TasksLoader] Error reading tasks in get_calendar_events: {e}")
        return events

    for idx, line in enumerate(lines):
        match = task_pattern.match(line)
        if not match:
            continue
        task_text = match.group(1).strip()
        deadline_date = get_deadline_date(task_text)
        if not deadline_date:
            continue
        date_key = deadline_date.strftime("%Y-%m-%d")
        time_val = extract_task_time(task_text)
        direction = classify_task_to_pillar(task_text)
        difficulty = extract_task_difficulty(task_text)
        events.setdefault(date_key, []).append({
            "text": get_base_task_text(task_text),
            "pillar": direction,
            "direction": direction,
            "difficulty": difficulty,
            "weight": compute_task_weight(difficulty, time_val),
            "time": time_val,
            "raw_line": line.strip(),
            "line_idx": idx,
        })
    return events
