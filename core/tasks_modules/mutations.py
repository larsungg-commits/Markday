"""
Tasks Mutations Module (core/tasks_modules/mutations.py)
Handles atomic file mutations under AtomicFileLock:
- add_task_to_file, update_task_in_file, complete_task_in_file, delete_task_from_file
- toggle_task_progress_in_file, archive_task, restore_archived_task_in_file
- sync_subtasks_to_file, add_subtask_to_task
"""
import datetime
import os
import re
import uuid

from core.atomic_io import AtomicFileLock as FileLock, atomic_write_file
from core.tasks_modules import storage
from core.tasks_modules.tokens import (
    _is_matching_task_line,
    calculate_next_recurrence,
    classify_task_to_pillar,
    clean_task_display_text,
    extract_todoist_id,
    inject_todoist_id,
    strip_todoist_id,
)

MONTHS_RU = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]

_HEADINGS_MAP = {
    "Задачи недели": "Задачи недели",
    "Работа": "Работа",
    "Здоровье": "Здоровье",
    "Быт": "Быт",
    "Бытовуха": "Быт",
    "Саморазвитие": "Саморазвитие",
    "Учёба": "Учёба",
    "Учеба": "Учёба",
    "Прочее": "Прочее",
    "Идеи на будущее": "Идеи на будущее",
}


def _collect_subtask_span(lines: list[str], parent_idx: int) -> int:
    """Returns exclusive end index covering parent_idx and all contiguous indented subtask lines."""
    end_idx = parent_idx + 1
    while end_idx < len(lines):
        ln = lines[end_idx]
        if ln.startswith((" ", "\t")) and ln.strip().startswith("-"):
            end_idx += 1
        else:
            break
    return end_idx


def _find_section_insert_idx(lines: list[str], keyword: str) -> tuple[int, int]:
    target_idx = -1
    for idx, line in enumerate(lines):
        if line.strip().startswith("##") and keyword.lower() in line.lower():
            target_idx = idx
            break
    if target_idx == -1:
        return -1, len(lines)

    insert_idx = len(lines)
    for idx in range(target_idx + 1, len(lines)):
        line_strip = lines[idx].strip()
        if line_strip.startswith("##") or line_strip == "---":
            insert_idx = idx
            break

    while insert_idx > target_idx + 1 and lines[insert_idx - 1].strip() == "":
        insert_idx -= 1
    return target_idx, insert_idx


def add_task_to_file(category: str, task_text: str):
    storage.resolve_paths()
    filepath = storage.TASKS_FILE
    if not os.path.exists(filepath):
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        atomic_write_file(filepath, "# 📋 Задачи\n\n## 🗓 Задачи недели\n\n## 💰 Работа\n\n## 🏥 Здоровье\n\n## 🧹 Быт\n\n## 🧠 Саморазвитие\n\n## 📚 Учёба\n\n## 🗓 Прочее\n")

    if category in ("Регулярные задачи", "Регулярные"):
        category = "Быт"
    keyword = _HEADINGS_MAP.get(category, "Прочее")

    try:
        with FileLock(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()

            target_idx, insert_idx = _find_section_insert_idx(lines, keyword)
            if target_idx == -1:
                lines.append(f"\n## {category}\n- [ ] {task_text}\n")
            else:
                lines.insert(insert_idx, f"- [ ] {task_text}\n")

            atomic_write_file(filepath, lines)
        storage.update_tasks_cache()
    except Exception as e:
        print(f"[TasksMutations] Error adding task to {filepath}: {e}")


def sync_subtasks_to_file():
    """Synchronizes tasks.json subtasks into indented markdown lines under parent tasks."""
    storage.resolve_paths()
    filepath = storage.TASKS_FILE
    if not os.path.exists(filepath):
        return

    try:
        json_tasks = storage.load_tasks_json()
        with FileLock(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()

            clean_lines = []
            for line in lines:
                stripped = line.strip()
                is_subtask = line.startswith((" ", "\t")) and (
                    stripped.startswith("- [ ]")
                    or stripped.startswith("- [/]")
                    or stripped.startswith("- [x]")
                    or stripped.startswith("- [X]")
                    or stripped.startswith("- []")
                )
                if not is_subtask:
                    clean_lines.append(line)

            json_by_clean = {
                clean_task_display_text(t.get("content", t.get("text", ""))): t
                for t in json_tasks
            }
            final_lines = []
            for line in clean_lines:
                final_lines.append(line)
                stripped = line.strip()
                if stripped.startswith(("- [ ]", "- [/]", "- [x]", "- [X]", "- []")):
                    m = re.match(r"^\s*-\s*\[\s*([ xX/]?)\s*\]\s*(.*)$", line)
                    if m:
                        clean_p_text = clean_task_display_text(m.group(2).strip())
                        matched_json = json_by_clean.get(clean_p_text)
                        if matched_json and matched_json.get("subtasks"):
                            for sub in matched_json["subtasks"]:
                                status_char = "x" if sub.get("checked") else " "
                                final_lines.append(f"    - [{status_char}] {sub.get('content')}\n")

            atomic_write_file(filepath, final_lines)
            storage.invalidate_tasks_file_cache()
    except Exception as e:
        print(f"[TasksMutations] Error syncing subtasks: {e}")


def add_subtask_to_task(parent_id: str, content: str) -> dict | None:
    tasks = storage.load_tasks_json()
    new_subtask = {"id": str(uuid.uuid4()), "content": content, "checked": False}
    found = False
    for task in tasks:
        if str(task.get("id")) == str(parent_id):
            task.setdefault("subtasks", []).append(new_subtask)
            found = True
            break
    if found:
        storage.save_tasks_json(tasks)
        sync_subtasks_to_file()
        return new_subtask
    return None


def archive_task(raw_line: str, category: str | None = None):
    storage.resolve_paths()
    try:
        clean_text = raw_line.strip()
        for prefix in ("- [ ]", "- []", "- [/]", "- [x]", "- [X]"):
            if clean_text.startswith(prefix):
                clean_text = clean_text[len(prefix):].strip()
                break
        clean_text = strip_todoist_id(clean_text)

        if category and category != "Прочее":
            m = re.match(
                r"^\s*(?:\*\*)?(Работа|Учёба|Учеба|Быт|Бытовуха|Здоровье|Саморазвитие|Прочее|Задачи недели)(?::\*\*|\*\*:\s*|:\s*)",
                clean_text,
                flags=re.IGNORECASE,
            )
            if not m:
                clean_text = f"**{category}:** {clean_text}"

        today = datetime.date.today()
        today_str = today.strftime("%d.%m.%Y")

        subtasks_lines = ""
        tasks_json_list = storage.load_tasks_json()
        clean_text_disp = clean_task_display_text(clean_text)
        matched_task = next(
            (
                t for t in tasks_json_list
                if clean_task_display_text(t.get("content", t.get("text", ""))) == clean_text_disp
            ),
            None,
        )
        if matched_task and matched_task.get("subtasks"):
            for sub in matched_task["subtasks"]:
                sub_status = "[x]" if sub.get("checked") else "[ ]"
                subtasks_lines += f"    - {sub_status} {sub.get('content')}\n"

        archive_line = f"- [x] {clean_text} (Выполнено: {today_str})\n" + subtasks_lines
        month_name = MONTHS_RU[today.month - 1]
        current_month_header = f"## 📅 {month_name} {today.year}"

        archive_path = storage.ARCHIVE_FILE
        with FileLock(archive_path):
            if not os.path.exists(archive_path):
                atomic_write_file(
                    archive_path,
                    f"# 📦 Архив Выполненных Задач\n\n{current_month_header}\n\n{archive_line}",
                )
                return

            with open(archive_path, "r", encoding="utf-8") as f:
                lines = f.readlines()

            header_idx = -1
            for i, line in enumerate(lines):
                if line.strip() == current_month_header:
                    header_idx = i
                    break

            if header_idx != -1:
                insert_idx = header_idx + 1
                while insert_idx < len(lines) and lines[insert_idx].strip() == "":
                    insert_idx += 1
                lines.insert(insert_idx, archive_line)
            else:
                insert_idx = 0
                for i, line in enumerate(lines):
                    if line.startswith("## "):
                        insert_idx = i
                        break
                if insert_idx == 0:
                    lines.append(f"\n{current_month_header}\n\n{archive_line}\n")
                else:
                    lines.insert(insert_idx, f"{current_month_header}\n\n{archive_line}\n\n---\n\n")

            atomic_write_file(archive_path, lines)
    except Exception as e:
        print(f"[TasksMutations] Error archiving task: {e}")


def complete_task_in_file(task_text: str) -> str | None:
    """Completes task (scheduling next date if recurring) and archives completed line."""
    storage.resolve_paths()
    files_to_try = [storage.TASKS_FILE]
    if os.path.exists(storage.RECURRING_TASKS_FILE):
        files_to_try.append(storage.RECURRING_TASKS_FILE)

    for file_path in files_to_try:
        if not os.path.exists(file_path):
            continue
        try:
            with FileLock(file_path):
                with open(file_path, "r", encoding="utf-8") as f:
                    lines = f.readlines()

                target_idx = next(
                    (idx for idx, line in enumerate(lines) if _is_matching_task_line(line, task_text)),
                    -1,
                )
                if target_idx == -1:
                    continue

                raw_line = lines[target_idx]
                section_header = "Прочее"
                for j in range(target_idx - 1, -1, -1):
                    if lines[j].strip().startswith(("## ", "### ")):
                        section_header = re.sub(r"^[^\w]+", "", lines[j].replace("#", "").strip()).strip()
                        break

                end_idx = _collect_subtask_span(lines, target_idx)
                del lines[target_idx:end_idx]

                if "🔁" in raw_line:
                    next_info = calculate_next_recurrence(raw_line)
                    if next_info:
                        existing_tid = extract_todoist_id(raw_line)
                        next_date, next_date_str = next_info
                        task_content = re.sub(r"^\s*-\s*\[\s*[xX/]*\s*\]\s*", "", raw_line).strip()
                        task_content = strip_todoist_id(task_content)
                        task_content = re.sub(r"\(\s*⏳\s*\**[^*)]+\**\s*\)", "", task_content)
                        task_content = re.sub(r"⏳\s*\**\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\**", "", task_content)
                        task_content = re.sub(r"\s+", " ", task_content).strip()

                        if "(🔁" in task_content:
                            new_content = task_content.replace("(🔁", f"(⏳ {next_date_str}) (🔁")
                        elif "🔁" in task_content:
                            new_content = re.sub(r"🔁", f"(⏳ {next_date_str}) 🔁", task_content, count=1)
                        else:
                            new_content = f"{task_content} (⏳ {next_date_str})"

                        new_recurring_line = inject_todoist_id(f"- [ ] {new_content}\n", existing_tid)

                        target_category = section_header
                        today = datetime.date.today()
                        if "задачи недели" in section_header.lower() and next_date > today + datetime.timedelta(days=7):
                            target_category = classify_task_to_pillar(raw_line) or "Быт"

                        sec_idx, insert_idx = _find_section_insert_idx(lines, target_category)
                        if sec_idx == -1:
                            lines.append(f"\n## {target_category}\n{new_recurring_line}")
                        else:
                            lines.insert(insert_idx, new_recurring_line)

                atomic_write_file(file_path, lines)
            archive_task(raw_line, section_header)
            storage.update_tasks_cache()
            return classify_task_to_pillar(raw_line)
        except Exception as e:
            print(f"[TasksMutations] Error completing task in {file_path}: {e}")
    return None


def update_task_in_file(
    old_task_text: str,
    new_task_text: str,
    new_deadline_str: str = None,
    new_category: str = None,
    new_recurrence_str: str = None,
    new_time: str = None,
    **kwargs,
) -> str | None:
    """Updates task text, deadline, time, recurrence, and section atomically while preserving Todoist ID."""
    storage.resolve_paths()
    files_to_try = [storage.TASKS_FILE]
    if os.path.exists(storage.RECURRING_TASKS_FILE):
        files_to_try.append(storage.RECURRING_TASKS_FILE)

    for filepath in files_to_try:
        if not os.path.exists(filepath):
            continue
        try:
            with FileLock(filepath):
                with open(filepath, "r", encoding="utf-8") as f:
                    lines = f.readlines()

                target_idx = next(
                    (idx for idx, line in enumerate(lines) if _is_matching_task_line(line, old_task_text)),
                    -1,
                )
                if target_idx == -1:
                    continue

                raw_line = lines[target_idx]
                rec_match = re.search(r"🔁\s*\**([^*)]+)\**", old_task_text)
                old_deadline_match = re.search(r"⏳\s*\**(\d{1,2}\.\d{1,2}(?:\.\d{4})?)\**", old_task_text)
                old_time_match = re.search(r"\(⏰\s*([^)]+)\)", old_task_text)
                has_phone = "с телефона" in old_task_text

                if new_deadline_str is not None:
                    if new_deadline_str == "":
                        deadline_part = ""
                    else:
                        clean_date = new_deadline_str.replace("⏳", "").replace("*", "").strip()
                        deadline_part = f"(⏳ {clean_date})"
                elif old_deadline_match:
                    deadline_part = f"(⏳ {old_deadline_match.group(1)})"
                else:
                    deadline_part = ""

                if new_time is not None:
                    clean_t = new_time.replace("⏰", "").replace("*", "").replace("(", "").replace(")", "").strip()
                    time_part = f"(⏰ {clean_t})" if clean_t and clean_t.lower() != "none" else ""
                elif old_time_match:
                    time_part = f"(⏰ {old_time_match.group(1).strip()})"
                else:
                    time_part = ""

                if new_recurrence_str is not None:
                    if new_recurrence_str.strip() in ("", "none", "None"):
                        recurrence_part = ""
                    else:
                        clean_rec = new_recurrence_str.replace("🔁", "").replace("*", "").strip()
                        recurrence_part = f"(🔁 **{clean_rec}**)"
                elif rec_match:
                    recurrence_part = f"(🔁 **{rec_match.group(1).strip()}**)"
                else:
                    recurrence_part = ""

                existing_tid = extract_todoist_id(raw_line)
                parts = [strip_todoist_id(new_task_text).strip()]
                if deadline_part:
                    parts.append(deadline_part)
                if time_part:
                    parts.append(time_part)
                if recurrence_part:
                    parts.append(recurrence_part)
                if has_phone:
                    parts.append("*(📱 с телефона)*")

                new_task_text_full = " ".join(parts)
                m_indent = re.match(r"^(\s*)-\s*\[\s*([ /]?)\s*\]\s*", raw_line)
                indent = m_indent.group(1) if m_indent else ""
                status_char = m_indent.group(2) if m_indent else " "
                new_line_str = inject_todoist_id(f"{indent}- [{status_char}] {new_task_text_full}\n", existing_tid)

                old_category = classify_task_to_pillar(old_task_text)
                if new_category is None:
                    new_category = classify_task_to_pillar(new_task_text)

                subtask_lines = []
                sub_idx = target_idx + 1
                while sub_idx < len(lines) and lines[sub_idx].strip().startswith("-") and re.match(r"^\s+", lines[sub_idx]):
                    subtask_lines.append(lines[sub_idx])
                    sub_idx += 1

                if old_category != new_category:
                    del lines[target_idx : target_idx + 1 + len(subtask_lines)]
                    keyword = _HEADINGS_MAP.get(new_category, "Прочее")
                    sec_idx, insert_idx = _find_section_insert_idx(lines, keyword)
                    insert_lines = [new_line_str] + subtask_lines
                    if sec_idx == -1:
                        lines.append(f"\n## {new_category}\n" + "".join(insert_lines))
                    else:
                        for line_to_insert in reversed(insert_lines):
                            lines.insert(insert_idx, line_to_insert)
                else:
                    lines[target_idx] = new_line_str

                atomic_write_file(filepath, lines)
            storage.update_tasks_cache()
            return new_task_text_full
        except Exception as e:
            print(f"[TasksMutations] Error updating task in {filepath}: {e}")
    return None


def _mutate_matching_task_line(task_text: str, on_match_fn, refresh_cache: bool = False):
    storage.resolve_paths()
    is_rec = "🔁" in task_text
    files_to_try = [storage.RECURRING_TASKS_FILE, storage.TASKS_FILE] if is_rec else [storage.TASKS_FILE, storage.RECURRING_TASKS_FILE]

    for filepath in files_to_try:
        if not os.path.exists(filepath):
            continue
        try:
            with FileLock(filepath):
                with open(filepath, "r", encoding="utf-8") as f:
                    lines = f.readlines()

                target_idx = next(
                    (idx for idx, line in enumerate(lines) if _is_matching_task_line(line, task_text)),
                    -1,
                )
                if target_idx == -1:
                    continue

                result = on_match_fn(lines, target_idx)
                atomic_write_file(filepath, lines)
            if refresh_cache:
                storage.update_tasks_cache()
            else:
                storage.invalidate_tasks_file_cache()
            return result
        except Exception as e:
            print(f"[TasksMutations] Error updating task file {filepath}: {e}")
    return None


def toggle_task_progress_in_file(task_text: str) -> str | None:
    def _toggle(lines: list[str], idx: int):
        raw_line = lines[idx]
        if raw_line.strip().startswith("- [ ]"):
            new_line = raw_line.replace("- [ ]", "- [/]", 1)
        elif raw_line.strip().startswith("- []"):
            new_line = raw_line.replace("- []", "- [/]", 1)
        else:
            new_line = raw_line.replace("- [/]", "- [ ]", 1)
        lines[idx] = new_line
        m = re.match(r"^\s*-\s*\[\s*[ /]?\s*\]\s*(.*)$", new_line)
        return m.group(1).strip() if m else None

    return _mutate_matching_task_line(task_text, _toggle)


def delete_task_from_file(task_text: str) -> bool:
    def _delete(lines: list[str], idx: int):
        end_idx = _collect_subtask_span(lines, idx)
        del lines[idx:end_idx]
        return True

    return bool(_mutate_matching_task_line(task_text, _delete, refresh_cache=True))


def restore_archived_task_in_file(raw_title: str) -> dict:
    """Restores a task from archive.md back into active tasks.md."""
    storage.resolve_paths()
    archive_path = storage.ARCHIVE_FILE
    if not os.path.exists(archive_path):
        return {"status": "error", "message": "archive.md не найден"}

    raw_clean = (raw_title or "").strip()
    search_key = raw_clean[:60]
    if not search_key:
        return {"status": "error", "message": "Пустой идентификатор задачи"}

    try:
        subtask_entries = []
        with FileLock(archive_path):
            with open(archive_path, "r", encoding="utf-8") as f:
                lines = f.readlines()

            found_idx = -1
            for i, line in enumerate(lines):
                if line.strip().startswith("-"):
                    stripped = line.strip()
                    if stripped[1:].strip() == raw_clean or stripped == raw_clean:
                        found_idx = i
                        break
            if found_idx == -1:
                for i, line in enumerate(lines):
                    if search_key in line and line.strip().startswith("-"):
                        found_idx = i
                        break

            if found_idx == -1:
                return {"status": "error", "message": "Задача не найдена в архиве"}

            end_idx = _collect_subtask_span(lines, found_idx)
            raw_line = lines[found_idx].strip()
            for sub_ln in lines[found_idx + 1:end_idx]:
                sub_s = sub_ln.strip()
                m_sub = re.match(r"^\s*-\s*\[\s*([xX ])\s*\]\s*(.*)$", sub_s)
                if m_sub:
                    subtask_entries.append({
                        "id": str(uuid.uuid4()),
                        "content": m_sub.group(2).strip(),
                        "checked": m_sub.group(1).lower() == "x",
                    })
            del lines[found_idx:end_idx]
            atomic_write_file(archive_path, lines)

        restored_text = re.sub(r"^\s*-\s*\[\s*[xX ]\s*\]\s*", "", raw_line).strip()
        restored_text = re.sub(r"\s*\((?:Выполнено|✅):\s*[^)]+\)", "", restored_text, flags=re.IGNORECASE).strip()
        direction = classify_task_to_pillar(restored_text)
        add_task_to_file(direction, restored_text)
        if subtask_entries:
            clean_p = clean_task_display_text(restored_text)
            json_tasks = storage.load_tasks_json()
            matched = next(
                (t for t in json_tasks if clean_task_display_text(t.get("content", t.get("text", ""))) == clean_p),
                None,
            )
            if matched is None:
                matched = {"id": str(uuid.uuid4()), "content": clean_p, "checked": False, "subtasks": []}
                json_tasks.append(matched)
            matched["subtasks"] = subtask_entries
            storage.save_tasks_json(json_tasks)
            sync_subtasks_to_file()
        storage.invalidate_tasks_file_cache()
        return {"status": "ok", "direction": direction, "title": clean_task_display_text(restored_text)}
    except Exception as e:
        return {"status": "error", "message": str(e)}
