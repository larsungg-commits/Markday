"""Path resolution and atomic config storage for Life OS v2."""
import json
import os
import sys

from core.atomic_io import AtomicFileLock, atomic_read_file, atomic_write_file, get_resource_dir, get_user_base_dir

BASE_DIR = get_user_base_dir()
RESOURCE_DIR = get_resource_dir()

DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
TASKS_CACHE_PATH = os.path.join(DATA_DIR, "tasks_cache.json")


def get_config() -> dict:
    """Safely reads config.json under AtomicFileLock."""
    if not os.path.exists(CONFIG_PATH):
        return {}
    raw = atomic_read_file(CONFIG_PATH)
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg: dict) -> bool:
    """Safely writes config.json atomically."""
    if not isinstance(cfg, dict):
        return False
    out = json.dumps(cfg, ensure_ascii=False, indent=2)
    with AtomicFileLock(CONFIG_PATH):
        return atomic_write_file(CONFIG_PATH, out)
