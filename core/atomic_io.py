"""
Core Atomic I/O Engine (core/atomic_io.py)
Provides thread-safe and process-safe atomic file read and write operations
to prevent data corruption, partial writes, and race conditions across threads/processes.
"""

import hashlib
import os
import sys
import time
import threading
from typing import Union, List, Optional

try:
    import msvcrt
    has_msvcrt = True
except ImportError:
    has_msvcrt = False
    try:
        import fcntl
        has_fcntl = True
    except ImportError:
        has_fcntl = False

def _is_dir_writable(target_dir: str) -> bool:
    try:
        probe_dir = os.path.join(target_dir, "data")
        os.makedirs(probe_dir, exist_ok=True)
        probe_file = os.path.join(probe_dir, ".write_probe")
        with open(probe_file, "w", encoding="utf-8") as pf:
            pf.write("ok")
        os.remove(probe_file)
        return True
    except Exception:
        return False


def get_resource_dir() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_user_base_dir() -> str:
    if not getattr(sys, "frozen", False):
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if sys.platform == "darwin":
        from services.platform import get_app_support_dir
        mac_dir = get_app_support_dir("Markday")
        os.makedirs(mac_dir, exist_ok=True)
        return mac_dir
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    if _is_dir_writable(exe_dir):
        return exe_dir
    from services.platform import get_app_support_dir
    fallback = get_app_support_dir("Markday")
    os.makedirs(fallback, exist_ok=True)
    return fallback


_BASE_DIR = get_user_base_dir()
_LOCK_DIR = os.path.join(_BASE_DIR, "data", ".locks")

# Per-path re-entrant locks so operations on different files run concurrently
_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}

# Re-entrant lock tracker per thread
_THREAD_LOCAL = threading.local()


def _get_path_lock(abs_path: str) -> threading.RLock:
    key = os.path.normcase(abs_path)
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def get_lock_path(filepath: str) -> str:
    """Returns deterministic lock file path inside data/.locks/ to keep data/web dirs clean."""
    abs_path = os.path.abspath(filepath)
    digest = hashlib.sha1(os.path.normcase(abs_path).encode("utf-8")).hexdigest()[:10]
    safe_name = os.path.basename(abs_path) or "file"
    return os.path.join(_LOCK_DIR, f"{safe_name}.{digest}.oslock")


class AtomicFileLock:
    """Cross-process and re-entrant cross-thread per-file lock using msvcrt (Windows) or fcntl (Unix)."""
    def __init__(self, filepath: str, timeout: float = 5.0, delay: float = 0.01):
        self.abs_path = os.path.abspath(filepath)
        self.lock_path = get_lock_path(self.abs_path)
        self.timeout = timeout
        self.delay = delay
        self.fd = None
        self.is_owner = False
        self._path_lock: Optional[threading.RLock] = None

    def __enter__(self):
        # 1. Acquire per-path re-entrant lock first to coordinate threads in this process
        lock = _get_path_lock(self.abs_path)
        lock.acquire()
        self._path_lock = lock

        if not hasattr(_THREAD_LOCAL, "active_locks"):
            _THREAD_LOCAL.active_locks = {}

        # 2. Re-entrancy within the same thread: if already held, increment depth
        if self.lock_path in _THREAD_LOCAL.active_locks:
            _THREAD_LOCAL.active_locks[self.lock_path]["depth"] += 1
            self.fd = _THREAD_LOCAL.active_locks[self.lock_path]["fd"]
            self.is_owner = False
            return self

        # 3. Acquire cross-process OS lock inside data/.locks/
        start_time = time.time()
        while True:
            try:
                os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
                self.fd = open(self.lock_path, "a+", encoding="utf-8")
                if has_msvcrt:
                    self.fd.seek(0)
                    msvcrt.locking(self.fd.fileno(), msvcrt.LK_NBLCK, 1)
                elif 'has_fcntl' in globals() and has_fcntl:
                    fcntl.flock(self.fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.is_owner = True
                _THREAD_LOCAL.active_locks[self.lock_path] = {"fd": self.fd, "depth": 1}
                break
            except Exception:
                if self.fd:
                    try:
                        self.fd.close()
                    except Exception:
                        pass
                    self.fd = None
                if time.time() - start_time >= self.timeout:
                    if self._path_lock is not None:
                        self._path_lock.release()
                        self._path_lock = None
                    raise TimeoutError(f"Could not acquire lock on {self.lock_path} within {self.timeout}s")
                time.sleep(self.delay)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if hasattr(_THREAD_LOCAL, "active_locks") and self.lock_path in _THREAD_LOCAL.active_locks:
                _THREAD_LOCAL.active_locks[self.lock_path]["depth"] -= 1
                if _THREAD_LOCAL.active_locks[self.lock_path]["depth"] <= 0:
                    del _THREAD_LOCAL.active_locks[self.lock_path]
                    if self.fd:
                        try:
                            if has_msvcrt:
                                self.fd.seek(0)
                                msvcrt.locking(self.fd.fileno(), msvcrt.LK_UNLCK, 1)
                            elif 'has_fcntl' in globals() and has_fcntl:
                                fcntl.flock(self.fd.fileno(), fcntl.LOCK_UN)
                        except Exception:
                            pass
                        try:
                            self.fd.close()
                        except Exception:
                            pass
                        self.fd = None
        finally:
            if self._path_lock is not None:
                self._path_lock.release()
                self._path_lock = None


def atomic_write_file(
    filepath: str,
    content_or_lines: Union[str, List[str]],
    encoding: str = "utf-8",
    backup: bool = False,
    max_retries: int = 50,
    retry_delay: float = 0.02
) -> bool:
    """
    Atomically and safely writes content to `filepath`:
    1. Acquires per-file threading.RLock and cross-process AtomicFileLock.
    2. Writes data to temporary file `{filepath}.tmp`.
    3. Flushes and executes `os.fsync` to guarantee data reaches physical disk.
    4. Atomically replaces target file using `os.replace`.
    5. Retries upon transient Windows file-lock errors.
    """
    abs_path = os.path.abspath(filepath)
    target_dir = os.path.dirname(abs_path)
    if target_dir:
        os.makedirs(target_dir, exist_ok=True)

    temp_path = abs_path + ".tmp"

    with AtomicFileLock(abs_path):
        for attempt in range(max_retries):
            try:
                with open(temp_path, "w", encoding=encoding, errors="replace") as f:
                    if isinstance(content_or_lines, list):
                        f.writelines(content_or_lines)
                    else:
                        f.write(content_or_lines)
                    f.flush()
                    try:
                        os.fsync(f.fileno())
                    except Exception:
                        pass

                if backup and os.path.exists(abs_path):
                    try:
                        import shutil
                        shutil.copy2(abs_path, abs_path + ".bak")
                    except Exception:
                        pass

                os.replace(temp_path, abs_path)
                return True
            except (PermissionError, OSError) as err:
                if attempt == max_retries - 1:
                    if os.path.exists(temp_path):
                        try:
                            os.remove(temp_path)
                        except Exception:
                            pass
                    print(f"[AtomicIO] Failed to write {abs_path} after {max_retries} attempts: {err}", file=sys.stderr)
                    return False
                time.sleep(retry_delay)
            except Exception as err:
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except Exception:
                        pass
                print(f"[AtomicIO] Unexpected error writing {abs_path}: {err}", file=sys.stderr)
                return False
    return False


def atomic_read_file(
    filepath: str,
    encoding: str = "utf-8",
    max_retries: int = 30,
    retry_delay: float = 0.02
) -> Optional[str]:
    """
    Safely reads file content while respecting per-file locks and transient OS locks.
    """
    abs_path = os.path.abspath(filepath)
    if not os.path.exists(abs_path):
        return None

    try:
        with AtomicFileLock(abs_path, timeout=5.0):
            for attempt in range(max_retries):
                try:
                    with open(abs_path, "r", encoding=encoding, errors="replace") as f:
                        return f.read()
                except (PermissionError, OSError):
                    if attempt == max_retries - 1:
                        return None
                    time.sleep(retry_delay)
                except Exception:
                    return None
    except TimeoutError:
        with _get_path_lock(abs_path):
            try:
                with open(abs_path, "r", encoding=encoding, errors="replace") as f:
                    return f.read()
            except Exception:
                return None
    return None


def atomic_read_lines(
    filepath: str,
    encoding: str = "utf-8",
    max_retries: int = 30,
    retry_delay: float = 0.02
) -> Optional[List[str]]:
    """
    Safely reads file lines while respecting file locks.
    """
    content = atomic_read_file(filepath, encoding=encoding, max_retries=max_retries, retry_delay=retry_delay)
    if content is None:
        return None
    return content.splitlines(keepends=True)
