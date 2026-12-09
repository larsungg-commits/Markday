"""
Todoist Sync Facade (services/sync.py)
Exposes sync() and compatible helpers for ID-anchored 3-way merge.
"""
import os
import sys

DIR_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if DIR_PATH not in sys.path:
    sys.path.insert(0, DIR_PATH)

from services.sync_modules.engine import sync  # noqa: E402

if __name__ == "__main__":
    print(sync(force_refresh=True))
