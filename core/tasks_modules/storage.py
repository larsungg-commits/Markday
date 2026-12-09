"""
Tasks Storage & Cache Module (core/tasks_modules/storage.py)
Handles file path resolution, caching, tasks.json subtasks metadata, and archive parsing.
"""
import copy
import json
import os
import re
import threading

from core.atomic_io import AtomicFileLock as FileLock, atomic_write_file
import services.storage as cfg_storage

TASKS_FILE = os.path.join(cfg_storage.BASE_DIR, "Personal", "Tasks", "tasks.md")
RECURRING_TASKS_FILE = os.path.join(cfg_storage.BASE_DIR, "Personal", "Regular", "recurring_tasks.md")
RECURRING_ARCHIVE_FILE = os.path.join(cfg_storage.BASE_DIR, "Personal", "Regular", "recurring_archive.md")
ARCHIVE_FILE = os.path.join(cfg_storage.BASE_DIR, "Personal", "Tasks", "archive.md")
CACHE_FILE = os.path.join(cfg_storage.BASE_DIR, "data", "tasks_cache.json")
TASKS_JSON_FILE = os.path.join(cfg_storage.BASE_DIR, "Personal", "Tasks", "tasks.json")

_STORAGE_LOCK = threading.RLock()
_last_config_mtime = -1.0
_tasks_json_cache = None
_tasks_json_mtime = -1.0
_tasks_cache_json = None
_tasks_cache_mtime = -1.0
_tasks_file_cache = {}
_archive_cache = None
_archive_mtime = -1.0
_archive_path = ""


def resolve_paths():
    global TASKS_FILE, RECURRING_TASKS_FILE, RECURRING_ARCHIVE_FILE, ARCHIVE_FILE, TASKS_JSON_FILE, _last_config_mtime
    try:
        cfg_path = cfg_storage.CONFIG_PATH
        base_dir = cfg_storage.BASE_DIR
        if not os.path.exists(cfg_path):
            TASKS_FILE = os.path.join(base_dir, "Personal", "Tasks", "tasks.md")
            RECURRING_TASKS_FILE = os.path.join(base_dir, "Personal", "Regular", "recurring_tasks.md")
            RECURRING_ARCHIVE_FILE = os.path.join(base_dir, "Personal", "Regular", "recurring_archive.md")
            ARCHIVE_FILE = os.path.join(base_dir, "Personal", "Tasks", "archive.md")
            TASKS_JSON_FILE = os.path.join(base_dir, "Personal", "Tasks", "tasks.json")
            return
        cur_mtime = os.path.getmtime(cfg_path)
        with _STORAGE_LOCK:
            if cur_mtime == _last_config_mtime:
                return

            def _resolve(p, default):
                if not p:
                    return default
                if not os.path.isabs(p):
                    return os.path.normpath(os.path.join(base_dir, p))
                return os.path.normpath(p)

            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            paths = cfg.get("paths", {})
            TASKS_FILE = _resolve(paths.get("tasks_md"), os.path.join(base_dir, "Personal", "Tasks", "tasks.md"))
            RECURRING_TASKS_FILE = _resolve(paths.get("recurring_tasks_md"), os.path.join(base_dir, "Personal", "Regular", "recurring_tasks.md"))
            RECURRING_ARCHIVE_FILE = _resolve(paths.get("recurring_archive_md"), os.path.join(base_dir, "Personal", "Regular", "recurring_archive.md"))
            ARCHIVE_FILE = _resolve(paths.get("archive_md"), os.path.join(base_dir, "Personal", "Tasks", "archive.md"))
            TASKS_JSON_FILE = os.path.join(os.path.dirname(TASKS_FILE), "tasks.json")
            _last_config_mtime = cur_mtime
    except Exception:
        pass


def invalidate_tasks_file_cache(reset_config: bool = False):
    global _tasks_json_cache, _tasks_json_mtime, _tasks_cache_json, _tasks_cache_mtime, _archive_cache, _archive_mtime, _archive_path, _last_config_mtime
    with _STORAGE_LOCK:
        if isinstance(_tasks_file_cache, dict):
            _tasks_file_cache.clear()
        _tasks_json_cache = None
        _tasks_json_mtime = -1.0
        _tasks_cache_json = None
        _tasks_cache_mtime = -1.0
        _archive_cache = None
        _archive_mtime = -1.0
        _archive_path = ""
        if reset_config:
            _last_config_mtime = -1.0


def update_tasks_cache():
    """Caches mapping of task_text -> section header."""
    global _tasks_cache_json, _tasks_cache_mtime
    resolve_paths()
    invalidate_tasks_file_cache()
    cache = {}
    task_pattern = re.compile(r"^\s*-\s*\[\s*[ xX/]*\s*\]\s*(.*)$")
    header_pattern = re.compile(r"^\s*#+\s*(.*)$")

    for filepath in (TASKS_FILE, RECURRING_TASKS_FILE):
        if not os.path.exists(filepath):
            continue
        with FileLock(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                file_lines = f.readlines()
        current_header = "Прочее"
        for line in file_lines:
            hm = header_pattern.match(line)
            if hm:
                current_header = hm.group(1).strip()
                continue
            tm = task_pattern.match(line)
            if tm:
                cache[tm.group(1).strip()] = current_header

    atomic_write_file(CACHE_FILE, json.dumps(cache, ensure_ascii=False, indent=2))
    try:
        with _STORAGE_LOCK:
            _tasks_cache_json = cache
            _tasks_cache_mtime = os.path.getmtime(CACHE_FILE)
    except Exception:
        pass


def get_header_for_task(task_text: str) -> str:
    global _tasks_cache_json, _tasks_cache_mtime
    if not os.path.exists(CACHE_FILE):
        return "Прочее"
    try:
        cur_mtime = os.path.getmtime(CACHE_FILE)
        with _STORAGE_LOCK:
            if _tasks_cache_json is not None and cur_mtime == _tasks_cache_mtime:
                cache = _tasks_cache_json
            else:
                with FileLock(CACHE_FILE):
                    with open(CACHE_FILE, "r", encoding="utf-8") as f:
                        cache = json.load(f)
                _tasks_cache_json = cache if isinstance(cache, dict) else {}
                _tasks_cache_mtime = cur_mtime
        for cached_task, header in cache.items():
            if cached_task in task_text or task_text in cached_task:
                return header
    except Exception:
        pass
    return "Прочее"


def get_pending_tasks() -> list[str]:
    resolve_paths()
    tasks = []
    pattern = re.compile(r"^\s*-\s*\[\s*[ /]?\s*\]\s*(.*)$")
    for filepath in (TASKS_FILE, RECURRING_TASKS_FILE):
        if not os.path.exists(filepath):
            continue
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith((" ", "\t")):
                    continue
                match = pattern.match(line)
                if match:
                    task_text = match.group(1).strip()
                    if "⏸" in task_text or "Отложено" in task_text:
                        continue
                    tasks.append(task_text)
    return tasks


def load_tasks_json() -> list:
    global _tasks_json_cache, _tasks_json_mtime
    if not os.path.exists(TASKS_JSON_FILE):
        return []
    try:
        current_mtime = os.path.getmtime(TASKS_JSON_FILE)
        with _STORAGE_LOCK:
            if _tasks_json_cache is not None and current_mtime == _tasks_json_mtime:
                return copy.deepcopy(_tasks_json_cache)

        with FileLock(TASKS_JSON_FILE):
            with open(TASKS_JSON_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

        modified = False
        if isinstance(data, list):
            for task in data:
                if isinstance(task, dict) and (
                    "subtasks" not in task or not isinstance(task["subtasks"], list)
                ):
                    task["subtasks"] = []
                    modified = True
            if modified:
                save_tasks_json(data)
                current_mtime = os.path.getmtime(TASKS_JSON_FILE)
        else:
            data = []

        with _STORAGE_LOCK:
            _tasks_json_cache = copy.deepcopy(data)
            _tasks_json_mtime = current_mtime
            return copy.deepcopy(_tasks_json_cache)
    except Exception as e:
        print(f"[TasksStorage] Error loading tasks.json: {e}")
        return []


def save_tasks_json(tasks: list):
    global _tasks_json_cache, _tasks_json_mtime
    try:
        atomic_write_file(TASKS_JSON_FILE, json.dumps(tasks, ensure_ascii=False, indent=2))
        cur_mtime = os.path.getmtime(TASKS_JSON_FILE)
        with _STORAGE_LOCK:
            _tasks_json_cache = copy.deepcopy(tasks)
            _tasks_json_mtime = cur_mtime
    except Exception as e:
        print(f"[TasksStorage] Error saving tasks.json: {e}")


def parse_archive_file() -> dict:
    global _archive_cache, _archive_mtime, _archive_path
    resolve_paths()
    if not os.path.exists(ARCHIVE_FILE):
        return {}

    abs_arch = os.path.abspath(ARCHIVE_FILE)
    try:
        cur_mtime = os.path.getmtime(ARCHIVE_FILE)
        with _STORAGE_LOCK:
            if _archive_cache is not None and _archive_path == abs_arch and _archive_mtime == cur_mtime:
                return copy.deepcopy(_archive_cache)
    except Exception:
        cur_mtime = -1.0

    archive_data = {}
    current_month = "Ранее / Без даты"

    try:
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()

        current_task_obj = None
        for line in lines:
            line_strip = line.strip()
            if not line_strip:
                continue

            if line_strip.startswith("## "):
                header = re.sub(r"^[^\w]+", "", line_strip[2:].strip()).strip()
                if header:
                    current_month = header
                    archive_data.setdefault(current_month, [])
                    current_task_obj = None
                continue

            if line_strip.startswith("-") and not line_strip.startswith("---"):
                archive_data.setdefault(current_month, [])
                m_indent = re.match(r"^(\s+)-", line)
                is_subtask = bool(
                    m_indent and ("\t" in m_indent.group(1) or len(m_indent.group(1)) >= 4)
                )
                if is_subtask and current_task_obj is not None:
                    current_task_obj["subtasks"].append(line_strip)
                else:
                    current_task_obj = {"task": line_strip[1:].strip(), "subtasks": []}
                    archive_data[current_month].append(current_task_obj)
        with _STORAGE_LOCK:
            _archive_cache = copy.deepcopy(archive_data)
            _archive_mtime = cur_mtime
            _archive_path = abs_arch
    except Exception as e:
        print(f"[TasksStorage] Error parsing archive: {e}")

    return archive_data
