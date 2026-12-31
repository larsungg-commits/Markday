"""
Tier Lists & Media Bridge (core/bridges/media_bridge.py).
Delegates CRUD, custom tier list management, Markdown export/import,
and friend comparison operations to core.tierlist_store / core.media_store.
"""
import os

from core import media_store as ms, tierlist_store as ts
from core.atomic_io import AtomicFileLock, atomic_write_file
from core.bridges.base import BaseBridge

_MAX_IMPORT_BYTES = 5 * 1024 * 1024


class MediaBridge(BaseBridge):
    """Bridge controller for Tier Lists (built-in + custom categories and friend comparisons)."""

    # --- Legacy-compatible Item CRUD (routes through tierlist_store) ---

    def get_media_items(self, category: str = "all"):
        with self.lock:
            return ms.get_media_items(category)

    def get_in_progress_media(self):
        with self.lock:
            return ms.get_in_progress_media()

    def add_media_item(self, category: str, item: dict):
        with self.lock:
            if not isinstance(item, dict):
                return {"status": "error", "message": "Invalid item payload"}
            return ms.add_media_item(category, item)

    def update_media_item(self, category: str, original_title: str, updated_item: dict):
        with self.lock:
            if not isinstance(updated_item, dict):
                return {"status": "error", "message": "Invalid item payload"}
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

    # --- Stage 2: Custom Tier Lists CRUD & Ordering ---

    def get_tierlists(self):
        with self.lock:
            return ts.list_tierlists(include_counts=True)

    def create_tierlist(self, payload: dict):
        with self.lock:
            if not isinstance(payload, dict):
                return {"status": "error", "message": "Invalid tier list payload"}
            return ts.create_tierlist(
                name_ru=str(payload.get("name_ru") or ""),
                name_en=str(payload.get("name_en") or ""),
                icon=str(payload.get("icon") or "star"),
                color=str(payload.get("color") or "#6366F1"),
                verb_ru=str(payload.get("verb_ru") or "В процессе"),
                verb_en=str(payload.get("verb_en") or "In Progress"),
                single_ru=str(payload.get("single_ru") or ""),
                single_en=str(payload.get("single_en") or ""),
                emoji=str(payload.get("emoji") or "⭐"),
            )

    def update_tierlist_meta(self, tierlist_id: str, patch: dict):
        with self.lock:
            if not isinstance(patch, dict):
                return {"status": "error", "message": "Invalid metadata patch"}
            return ts.update_tierlist_meta(tierlist_id, patch)

    def reorder_tierlists(self, ordered_ids: list):
        with self.lock:
            if not isinstance(ordered_ids, list):
                return {"status": "error", "message": "ordered_ids must be a list"}
            return ts.reorder_tierlists(ordered_ids)

    def delete_tierlist(self, tierlist_id: str):
        with self.lock:
            return ts.delete_tierlist(tierlist_id)

    # --- Stage 2: Portable Export, Friend Import, Comparison & Aliases ---

    def export_tierlist_markdown(self, tierlist_id: str, author: str = ""):
        with self.lock:
            return ts.export_tierlist_markdown(tierlist_id, author=author)

    def save_tierlist_file(self, tierlist_id: str, author: str = "", dest_path: str = ""):
        with self.lock:
            exp = ts.export_tierlist_markdown(tierlist_id, author=author)
            if exp.get("status") != "ok":
                return exp

            target = str(dest_path or "").strip()
            if not target:
                try:
                    import webview

                    wins = getattr(webview, "windows", None) or []
                    if not wins:
                        return {"status": "error", "message": "Window unavailable"}
                    res = wins[0].create_file_dialog(
                        webview.FileDialog.SAVE,
                        save_filename=exp["filename"],
                        file_types=("Markdown (*.md)", "All files (*.*)"),
                    )
                    if not res:
                        return {"status": "cancelled"}
                    target = res[0] if isinstance(res, (list, tuple)) else str(res)
                except Exception as e:
                    return {"status": "error", "message": str(e)}

            target = str(target or "").strip()
            if not target:
                return {"status": "cancelled"}
            if not os.path.splitext(target)[1]:
                target += ".md"
            norm = os.path.normpath(os.path.abspath(target))
            parent = os.path.dirname(norm)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with AtomicFileLock(norm):
                ok = atomic_write_file(norm, [exp["content"]])
            if not ok:
                return {"status": "error", "message": "Не удалось сохранить .md файл"}
            return {
                "status": "ok",
                "path": norm,
                "filename": os.path.basename(norm),
                "items_count": exp["items_count"],
            }

    def import_shared_tierlist(
        self,
        raw_markdown: str,
        author: str = "",
        target_id: str = "",
        title_override: str = "",
    ):
        with self.lock:
            return ts.import_shared_tierlist(
                raw_markdown=raw_markdown,
                author=author,
                target_id=target_id,
                title_override=title_override,
            )

    def import_tierlist_from_file(
        self,
        file_path: str = "",
        author: str = "",
        target_id: str = "",
        title_override: str = "",
    ):
        with self.lock:
            target = str(file_path or "").strip()
            if not target:
                try:
                    import webview

                    wins = getattr(webview, "windows", None) or []
                    if not wins:
                        return {"status": "error", "message": "Window unavailable"}
                    res = wins[0].create_file_dialog(
                        webview.FileDialog.OPEN,
                        file_types=("Markdown (*.md;*.txt)", "All files (*.*)"),
                    )
                    if not res:
                        return {"status": "cancelled"}
                    target = res[0] if isinstance(res, (list, tuple)) else str(res)
                except Exception as e:
                    return {"status": "error", "message": str(e)}

            target = str(target or "").strip()
            if not target:
                return {"status": "cancelled"}
            norm = os.path.normpath(os.path.abspath(target))
            if not os.path.isfile(norm):
                return {"status": "error", "message": "Файл тир-листа не найден"}
            try:
                if os.path.getsize(norm) > _MAX_IMPORT_BYTES:
                    return {"status": "error", "message": "Файл слишком большой (лимит 5 МБ)"}
                with open(norm, "r", encoding="utf-8") as f:
                    raw_md = f.read()
            except UnicodeDecodeError:
                return {"status": "error", "message": "Файл должен быть в текстовой кодировке UTF-8"}
            except Exception as e:
                return {"status": "error", "message": str(e)}

            return ts.import_shared_tierlist(
                raw_markdown=raw_md,
                author=author,
                target_id=target_id,
                title_override=title_override,
            )

    def get_shared_tierlists(self):
        with self.lock:
            return ts.list_shared_tierlists()

    def delete_shared_tierlist(self, shared_id: str):
        with self.lock:
            return ts.delete_shared_tierlist(shared_id)

    def get_shared_tierlist_comparison(self, shared_id: str):
        with self.lock:
            return ts.get_shared_comparison(shared_id)

    def link_shared_aliases(self, shared_id: str, alias_map: dict):
        with self.lock:
            if not isinstance(alias_map, dict):
                return {"status": "error", "message": "alias_map must be a dictionary"}
            return ts.link_shared_aliases(shared_id, alias_map)

    def copy_shared_item_to_personal(self, shared_id: str, shared_title: str, status: str = "planned"):
        with self.lock:
            return ts.copy_shared_item_to_personal(shared_id, shared_title, status=status)

    def save_tierlist_image(
        self,
        category: str = "movies",
        title: str = "item",
        data_url: str = "",
        source_path: str = "",
        image_url: str = "",
    ):
        """Stores a local, pasted, or URL-fetched card image inside TierLists/.assets/ cleanly."""
        from core.tierlist_assets import save_tierlist_asset

        with self.lock:
            resolved = ts.resolve_tierlist_id(category, "")
            if not resolved or resolved == "all":
                return {"status": "error", "message": "Тир-лист не найден"}
            tl_dir, _, _, _ = ts.resolve_tierlist_dirs()

            durl = str(data_url or "").strip()
            spath = str(source_path or "").strip()
            iurl = str(image_url or "").strip()
            if not durl and not spath and not iurl:
                try:
                    import webview

                    wins = getattr(webview, "windows", None) or []
                    if not wins:
                        return {"status": "error", "message": "Window unavailable"}
                    picked = wins[0].create_file_dialog(
                        webview.FileDialog.OPEN,
                        file_types=("Images (*.png;*.jpg;*.jpeg;*.webp;*.gif)", "All files (*.*)"),
                    )
                    if not picked:
                        return {"status": "cancelled"}
                    spath = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
                except Exception as e:
                    return {"status": "error", "message": str(e)}

        return save_tierlist_asset(tl_dir, resolved, title, data_url=durl, source_path=spath, image_url=iurl)

    def paste_tierlist_image(self, category: str = "movies", title: str = "item"):
        """Reads an image or file path from OS clipboard and saves it locally to TierLists/.assets/."""
        from core.tierlist_assets import grab_clipboard_image

        with self.lock:
            resolved = ts.resolve_tierlist_id(category, "")
            if not resolved or resolved == "all":
                return {"status": "error", "message": "Тир-лист не найден"}
            tl_dir, _, _, _ = ts.resolve_tierlist_dirs()
        return grab_clipboard_image(tl_dir, resolved, title)

    def search_tierlist_posters(self, query: str = "", category: str = "movies", limit: int = 9):
        """Searches keyless open APIs for poster/photo candidates (executed outside file lock)."""
        from core.tierlist_poster_search import search_posters

        with self.lock:
            resolved = ts.resolve_tierlist_id(category, "") or str(category or "movies")
            meta = next((tl for tl in ts.list_tierlists(include_counts=False) if tl.get("id") == resolved), {})
        list_title = f"{meta.get('name_ru', '')} {meta.get('name_en', '')}".strip()
        return search_posters(query=query, category=resolved, limit=min(12, max(1, int(limit or 9))), list_title=list_title)
