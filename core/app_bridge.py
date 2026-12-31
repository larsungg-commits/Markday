"""
Python Core API Bridge for Markday (core/app_bridge.py).
Composes Hub, Tasks (+ Calendar/Archive), Media, Search, and Settings bridges.
"""
import sys
import threading

from services.storage import BASE_DIR

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.bridges.ai_bridge import AIBridge
from core.bridges.hub_bridge import HubBridge
from core.bridges.media_bridge import MediaBridge
from core.bridges.search_bridge import SearchBridge
from core.bridges.settings_bridge import SettingsBridge
from core.bridges.tasks_bridge import TasksBridge


class AppBridge(
    HubBridge,
    TasksBridge,
    MediaBridge,
    SearchBridge,
    SettingsBridge,
    AIBridge,
):
    """Unified IPC Bridge exposed to PyWebView JS via window.pywebview.api."""

    def __init__(self):
        super().__init__()
        if not hasattr(self, "lock"):
            self.lock = threading.RLock()
