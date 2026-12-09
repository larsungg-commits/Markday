"""Base bridge class with shared re-entrant lock."""
import threading


class BaseBridge:
    """Base mixin for PyWebView API bridges."""

    def __init__(self):
        if not hasattr(self, "lock"):
            self.lock = threading.RLock()
