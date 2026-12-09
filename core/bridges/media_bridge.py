"""
Media Bridge (core/bridges/media_bridge.py).
Delegates directly to Single-Source-of-Truth Markdown store core.media_store.
"""
from core import media_store as ms
from core.bridges.base import BaseBridge


class MediaBridge(BaseBridge):
    """Bridge controller for Media tracking (games, movies, tv_series, anime, manga, books)."""

    def get_media_items(self, category: str = "all"):
        with self.lock:
            return ms.get_media_items(category)

    def get_in_progress_media(self):
        with self.lock:
            return ms.get_in_progress_media()

    def add_media_item(self, category: str, item: dict):
        with self.lock:
            return ms.add_media_item(category, item)

    def update_media_item(self, category: str, original_title: str, updated_item: dict):
        with self.lock:
            return ms.update_media_item(category, original_title, updated_item)

    def update_media_progress(self, category: str, title: str, note: str):
        with self.lock:
            return ms.update_media_progress(category, title, note)

    def delete_media_item(self, category: str, title: str):
        with self.lock:
            return ms.delete_media_item(category, title)

    def pick_random_planned_media(self, category: str = "all"):
        with self.lock:
            return ms.pick_random_planned(category)
