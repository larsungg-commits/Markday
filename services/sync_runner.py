"""
In-Process Todoist Sync Runner & Daemon Thread (services/sync_runner.py).
Replaces external subprocess polling with one safe, lock-protected background thread.
"""
import os
import threading
import traceback
from datetime import datetime

from services.settings_service import get_settings
from services.storage import BASE_DIR

_SYNC_LOCK = threading.Lock()
_STOP_EVENT = threading.Event()
_DAEMON_THREAD = None
SYNC_LOG_FILE = os.path.join(BASE_DIR, "data", "sync.log")

_STATUS = {
    "syncing": False,
    "last_sync_time": "",
    "last_sync_status": "idle",
    "last_sync_message": "Ожидание",
}


def append_sync_log(level: str, message: str) -> None:
    """Appends a timestamped sync diagnostic line to data/sync.log with size trimming."""
    try:
        os.makedirs(os.path.dirname(SYNC_LOG_FILE), exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] [{level}] {message}\n"
        if os.path.exists(SYNC_LOG_FILE) and os.path.getsize(SYNC_LOG_FILE) > 256 * 1024:
            with open(SYNC_LOG_FILE, "r", encoding="utf-8", errors="replace") as rf:
                tail = rf.readlines()[-300:]
            with open(SYNC_LOG_FILE, "w", encoding="utf-8") as wf:
                wf.writelines(tail)
        with open(SYNC_LOG_FILE, "a", encoding="utf-8") as wf:
            wf.write(line)
    except Exception:
        pass


def get_sync_status() -> dict:
    return dict(_STATUS)


def run_sync_once(force_refresh: bool = True) -> dict:
    """Runs Todoist 3-way sync safely under a single lock."""
    if not _SYNC_LOCK.acquire(blocking=False):
        return {"status": "busy", "message": "Синхронизация уже выполняется"}

    _STATUS["syncing"] = True
    try:
        from core.tasks_parser import invalidate_tasks_file_cache
        from services.sync_modules.engine import sync

        res = sync(force_refresh=force_refresh)
        invalidate_tasks_file_cache()
        now_str = datetime.now().strftime("%H:%M")
        _STATUS["last_sync_time"] = now_str
        if isinstance(res, dict):
            st = res.get("status", "ok")
            msg = res.get("message", "Синхронизировано" if st == "ok" else st)
            _STATUS["last_sync_status"] = st
            _STATUS["last_sync_message"] = msg
            append_sync_log("INFO" if st == "ok" else "WARN", f"sync status={st} msg={msg}")
            return res
        _STATUS["last_sync_status"] = "ok"
        _STATUS["last_sync_message"] = "Синхронизировано"
        append_sync_log("INFO", "sync status=ok")
        return {"status": "ok"}
    except Exception as e:
        _STATUS["last_sync_time"] = datetime.now().strftime("%H:%M")
        _STATUS["last_sync_status"] = "error"
        _STATUS["last_sync_message"] = str(e)
        append_sync_log("ERROR", f"{e}\n{traceback.format_exc().strip()}")
        return {"status": "error", "message": str(e)}
    finally:
        _STATUS["syncing"] = False
        _SYNC_LOCK.release()


def _daemon_loop():
    # Initial short delay so UI boots instantaneously first
    if _STOP_EVENT.wait(8.0):
        return

    while not _STOP_EVENT.is_set():
        cfg = get_settings()
        interval_mins = max(1, int(cfg.get("todoist_sync_interval", 5) or 5))
        if cfg.get("todoist_sync_enabled", True) and cfg.get("has_todoist_token"):
            run_sync_once(force_refresh=False)
        if _STOP_EVENT.wait(interval_mins * 60):
            break


def start_sync_daemon():
    """Starts the internal background Todoist sync daemon if not already running."""
    global _DAEMON_THREAD
    if _DAEMON_THREAD and _DAEMON_THREAD.is_alive():
        return
    _STOP_EVENT.clear()
    _DAEMON_THREAD = threading.Thread(target=_daemon_loop, name="TodoistSyncDaemon", daemon=True)
    _DAEMON_THREAD.start()


def stop_sync_daemon():
    _STOP_EVENT.set()
