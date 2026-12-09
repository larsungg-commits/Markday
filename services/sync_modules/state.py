"""
Todoist Sync State & Persistence Module (services/sync_modules/state.py)
Manages sync state tracking, string normalization, fuzzy duplicate checking,
date parsing, and task archiving.
"""
import os
import re
import sys
import json
import time
from datetime import datetime
from core.atomic_io import atomic_write_file, AtomicFileLock
from services.storage import BASE_DIR
from core.tasks_parser import (
    SPHERE_PREFIX_RE,
    clean_task_display_text,
    extract_todoist_id,
    is_duplicate_task_key as is_duplicate,
    normalize_task_key,
    parse_iso_date as parse_date,
    parse_recurring_tag as parse_recurring,
    parse_task_line,
    strip_due_tags,
    strip_todoist_id,
)


def safe_print(*args, **kwargs) -> None:
    """Prints safely regardless of console encoding (never raises UnicodeEncodeError on cp1251)."""
    text = " ".join(str(a) for a in args)
    try:
        print(text, **kwargs)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        try:
            print(text.encode(enc, errors="replace").decode(enc, errors="replace"), **kwargs)
        except Exception:
            pass
    except Exception:
        pass


DIR_PATH = BASE_DIR

TASKS_DIR = os.path.join(DIR_PATH, "Personal", "Tasks")
MD_FILE = os.path.join(TASKS_DIR, "tasks.md")
REGULAR_DIR = os.path.join(DIR_PATH, "Personal", "Regular")
RECURRING_MD_FILE = os.path.join(REGULAR_DIR, "recurring_tasks.md")
STATE_FILE = os.path.join(TASKS_DIR, "todoist_sync_state.json")

MONTH_MAP = {
    "января": "Jan",
    "февраля": "Feb",
    "марта": "Mar",
    "апреля": "Apr",
    "мая": "May",
    "июня": "Jun",
    "июля": "Jul",
    "августа": "Aug",
    "сентября": "Sep",
    "октября": "Oct",
    "ноября": "Nov",
    "декабря": "Dec",
}


class SyncState:
    """Rich state tracker storing active task IDs, normalized keys, last synced due dates, and offline queue."""

    def __init__(self, tasks=None, raw_keys=None, pending_actions=None):
        self.tasks = tasks or {}
        self.raw_keys = set(raw_keys or [])
        self.pending_actions = pending_actions or []
        self.id_to_norm = {}
        for k, v in self.tasks.items():
            if isinstance(v, dict):
                tid = v.get("todoist_id")
                if tid:
                    self.id_to_norm[str(tid)] = k
                cnt = v.get("content")
                if cnt:
                    self.raw_keys.add(cnt)
                    self.raw_keys.add(clean_task_display_text(cnt))
            self.raw_keys.add(k)

    def __contains__(self, item):
        if not item:
            return False
        item_str = str(item).strip()
        if item_str in self.raw_keys:
            return True
        norm = normalize_task_key(item_str)
        if norm in self.tasks or norm in self.raw_keys:
            return True
        clean = clean_task_display_text(item_str)
        if clean in self.raw_keys or normalize_task_key(clean) in self.tasks:
            return True
        if item_str in self.id_to_norm:
            return True
        return False

    def __iter__(self):
        return iter(self.raw_keys)

    def __len__(self):
        return len(self.raw_keys)

    def add(self, item, todoist_id=None, due_date=None, recurrence=None):
        if not item:
            return
        item_str = str(item).strip()
        self.raw_keys.add(item_str)
        norm = normalize_task_key(item_str)
        self.raw_keys.add(norm)
        clean = clean_task_display_text(item_str)
        self.raw_keys.add(clean)

        if norm not in self.tasks:
            self.tasks[norm] = {}

        self.tasks[norm]["content"] = item_str
        if todoist_id:
            tid_str = str(todoist_id)
            self.tasks[norm]["todoist_id"] = tid_str
            self.id_to_norm[tid_str] = norm
            self.raw_keys.add(tid_str)
        if due_date is not None:
            self.tasks[norm]["due_date"] = due_date
        if recurrence is not None:
            self.tasks[norm]["recurrence"] = recurrence

    def get_task_meta(self, item, todoist_id=None):
        """Returns metadata dict { due_date, recurrence, todoist_id, content } for a task."""
        if todoist_id and str(todoist_id) in self.id_to_norm:
            norm = self.id_to_norm[str(todoist_id)]
            return self.tasks.get(norm, {})
        if item:
            norm = normalize_task_key(str(item))
            if norm in self.tasks:
                return self.tasks[norm]
            clean_norm = normalize_task_key(clean_task_display_text(str(item)))
            if clean_norm in self.tasks:
                return self.tasks[clean_norm]
        return {}

    def add_pending_action(self, action: str, todoist_id: str):
        """Queues an action (complete/delete) for execution when online."""
        if not todoist_id or not action:
            return
        tid_str = str(todoist_id).strip()
        for act in self.pending_actions:
            if act.get("todoist_id") == tid_str and act.get("action") == action:
                return
        self.pending_actions.append({
            "action": action,
            "todoist_id": tid_str,
            "timestamp": time.time(),
            "retries": 0,
        })

    def drain_pending_actions(self, api) -> int:
        """Executes queued actions against Todoist API. Returns number of drained actions."""
        if not api or not self.pending_actions:
            return 0
        remaining = []
        drained_count = 0
        for act in self.pending_actions:
            action = act.get("action")
            tid = act.get("todoist_id")
            retries = act.get("retries", 0)
            success = False
            try:
                if action == "complete":
                    api.complete_task(task_id=tid)
                    safe_print(f"[OfflineQueue] Completed Todoist task {tid}")
                    success = True
                elif action == "delete":
                    api.delete_task(task_id=tid)
                    safe_print(f"[OfflineQueue] Deleted Todoist task {tid}")
                    success = True
            except Exception as e:
                err_str = str(e).lower()
                if "404" in err_str or "not found" in err_str:
                    safe_print(f"[OfflineQueue] Task {tid} already removed in Todoist.")
                    success = True
                else:
                    safe_print(f"[OfflineQueue] Action failed for {action} {tid}: {e}")
                    retries += 1
                    if retries < 5:
                        act["retries"] = retries
                        remaining.append(act)
            if success:
                drained_count += 1
        self.pending_actions = remaining
        return drained_count

    def to_dict(self):
        return {
            "version": 2,
            "tasks": self.tasks,
            "raw_keys": list(self.raw_keys),
            "pending_actions": self.pending_actions,
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            return cls()
        return cls(
            tasks=data.get("tasks", {}),
            raw_keys=data.get("raw_keys", []),
            pending_actions=data.get("pending_actions", []),
        )


def load_state() -> SyncState:
    """Loads previously synced active task keys and metadata from todoist_sync_state.json."""
    if os.path.exists(STATE_FILE):
        try:
            with AtomicFileLock(STATE_FILE):
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
            if isinstance(data, dict):
                return SyncState.from_dict(data)
            elif isinstance(data, list):
                state = SyncState(raw_keys=data)
                for item in data:
                    state.add(item)
                return state
        except Exception as e:
            safe_print(f"[Sync] Error loading state: {e}", flush=True)
            return SyncState()
    return SyncState()


def save_state(state):
    """Saves active task keys and metadata atomically to todoist_sync_state.json."""
    try:
        if isinstance(state, SyncState):
            data = state.to_dict()
        elif isinstance(state, (set, list)):
            data = {"version": 2, "tasks": {}, "raw_keys": list(state), "pending_actions": []}
        elif isinstance(state, dict):
            data = state
        else:
            data = {"version": 2, "tasks": {}, "raw_keys": [], "pending_actions": []}
        content = json.dumps(data, ensure_ascii=False, indent=2)
        with AtomicFileLock(STATE_FILE):
            atomic_write_file(STATE_FILE, content)
    except Exception as e:
        safe_print(f"[Sync] Error saving state: {e}", flush=True)


def format_task_line(
    name: str,
    due_date: str = None,
    recurring_due: str = None,
    priority: int = 1,
    is_phone: bool = False,
    is_checked: bool = False,
    is_in_progress: bool = False,
    sphere_prefix: str = "",
    task_time: str = None,
    tid: str = None,
) -> str:
    """Formats a task into a clean, canonical markdown line preserving sphere, time, and tid."""
    clean_base = strip_todoist_id(strip_due_tags(name.strip()))
    if "*(📱 с телефона)*" in clean_base:
        clean_base = clean_base.replace("*(📱 с телефона)*", "").rstrip()

    clean_base = re.sub(r"\s*\(⭐\s*[1-5]\s*\)", "", clean_base).strip()
    clean_base = re.sub(r"\s*⭐\s*[1-5]", "", clean_base).strip()
    clean_base = re.sub(r"\s*\(⏰\s*[^)]+\)", "", clean_base).strip()

    if sphere_prefix and not clean_base.startswith("**"):
        clean_base = f"{sphere_prefix} {clean_base}"

    clean_base = f"{clean_base} (⭐{priority or 1})"
    parts = [clean_base]

    time_val = task_time
    if due_date:
        due_str = str(due_date).strip()
        if "T" in due_str:
            due_str, t_from_iso = due_str.split("T", 1)
            time_val = time_val or t_from_iso.replace("Z", "").strip()[:5]
        elif " " in due_str:
            due_str, t_from_iso = due_str.split(" ", 1)
            time_val = time_val or t_from_iso.strip()[:5]

        dparts = due_str.split("-")
        if recurring_due:
            date_fmt = (
                f"{dparts[2]}.{dparts[1]}.{dparts[0]}"
                if len(dparts) == 3
                else due_str
            )
            parts.append(f"(⏳ **{date_fmt}**)")
            if time_val:
                parts.append(f"(⏰ {time_val})")
            parts.append(f"(🔁 **{recurring_due}**)")
        else:
            if len(dparts) == 3:
                date_fmt = f"{dparts[2]}.{dparts[1]}"
                if dparts[0] != str(datetime.now().year):
                    date_fmt += f".{dparts[0]}"
                parts.append(f"(⏳ **{date_fmt}**)")
            else:
                parts.append(f"(⏳ **{due_str}**)")
            if time_val:
                parts.append(f"(⏰ {time_val})")
    elif recurring_due:
        if time_val:
            parts.append(f"(⏰ {time_val})")
        parts.append(f"(🔁 **{recurring_due}**)")

    if is_phone:
        parts.append("*(📱 с телефона)*")
    if tid:
        parts.append(f"<!-- tid:{tid} -->")

    box = "- [x]" if is_checked else ("- [/]" if is_in_progress else "- [ ]")
    return f"{box} {' '.join(parts)}\n"
