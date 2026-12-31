"""
Settings & System Bridge (core/bridges/settings_bridge.py).
Handles app preferences, theme, autostart, file paths inspection, and Todoist sync status.
"""
from datetime import date
import os

from core.bridges.base import BaseBridge
from services import settings_service as ss
from services.platform import apply_webview_zoom, open_folder, reveal_in_file_manager
from services.sync_runner import get_sync_status


class SettingsBridge(BaseBridge):
    """Bridge mixin for Settings & System diagnostics."""

    def get_settings(self):
        with self.lock:
            return ss.get_settings()

    def save_settings(self, new_settings: dict):
        with self.lock:
            return ss.save_settings(new_settings)

    def get_sync_status(self):
        return get_sync_status()

    def get_data_signature(self):
        """Lightweight mtime signature across Markdown/JSON stores for auto-refresh."""
        paths = self.get_settings().get("paths", {})
        candidates = [
            paths.get("tasks_md", ""),
            paths.get("archive_md", ""),
            paths.get("media_md", ""),
            paths.get("media_archive_md", ""),
        ]
        tasks_md = paths.get("tasks_md", "")
        if tasks_md:
            candidates.append(os.path.join(os.path.dirname(tasks_md), "tasks.json"))
        tl_dir = paths.get("tierlists_dir", "")
        if tl_dir and os.path.isdir(tl_dir):
            for root_tl, _, files_tl in os.walk(tl_dir):
                for fn in sorted(files_tl):
                    if fn.lower().endswith(".md"):
                        candidates.append(os.path.join(root_tl, fn))
        mtimes = []
        for p in candidates:
            try:
                mtimes.append(str(os.stat(p).st_mtime_ns) if p and os.path.exists(p) else "0")
            except OSError:
                mtimes.append("0")
        return {
            "sig": "|".join(mtimes),
            "sync_status": get_sync_status(),
        }

    def open_file_folder(self, file_path_or_key: str):
        try:
            path = file_path_or_key
            settings = self.get_settings()
            if path in settings.get("paths", {}):
                path = settings["paths"][path]
            if not path:
                return {"status": "error", "message": "Путь не указан"}

            norm = os.path.normpath(path)
            if reveal_in_file_manager(norm):
                return {"status": "ok"}
            return {"status": "error", "message": "Файл или папка не найдены"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def pick_local_folder(self, initial_dir: str = ""):
        try:
            import webview

            wins = getattr(webview, "windows", None) or []
            if not wins:
                return {"status": "error", "message": "Окно недоступно"}
            start_dir = initial_dir if initial_dir and os.path.isdir(initial_dir) else ""
            res = wins[0].create_file_dialog(webview.FileDialog.FOLDER, directory=start_dir)
            if res and len(res) > 0:
                return {"status": "ok", "path": os.path.normpath(res[0])}
            return {"status": "cancelled", "path": ""}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def check_paths_status(self, paths_dict: dict | None = None):
        try:
            if not paths_dict or not isinstance(paths_dict, dict):
                paths_dict = self.get_settings().get("paths", {})

            result = {}
            for key, p in paths_dict.items():
                if not p:
                    result[key] = {"exists": False, "size_str": "Не указан", "path": ""}
                    continue
                norm = os.path.normpath(p)
                is_dir = os.path.isdir(norm)
                exists = os.path.isfile(norm) or is_dir
                size_str = "Не найден"
                size_bytes = -1
                if exists:
                    if is_dir:
                        sz = 0
                        for root_d, _, files_d in os.walk(norm):
                            for fn_d in files_d:
                                if fn_d.lower().endswith(".md"):
                                    sz += os.path.getsize(os.path.join(root_d, fn_d))
                    else:
                        sz = os.path.getsize(norm)
                    size_bytes = sz
                    if sz < 1024:
                        size_str = f"{sz} Б"
                    elif sz < 1024 * 1024:
                        size_str = f"{sz / 1024:.1f} КБ"
                    else:
                        size_str = f"{sz / (1024 * 1024):.1f} МБ"
                result[key] = {"exists": exists, "size_str": size_str, "size_bytes": size_bytes, "path": norm}
            return {"status": "ok", "files": result}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def choose_data_folder(self):
        with self.lock:
            try:
                import webview

                wins = getattr(webview, "windows", None) or []
                if not wins:
                    return {"status": "error", "message": "Window unavailable"}
                cur_dir = ss.get_settings().get("data_dir", "")
                start_dir = cur_dir if cur_dir and os.path.isdir(cur_dir) else ""
                res = wins[0].create_file_dialog(webview.FileDialog.FOLDER, directory=start_dir)
                if not res:
                    return {"status": "cancelled"}
                chosen = res[0] if isinstance(res, (list, tuple)) else str(res)
                if not chosen:
                    return {"status": "cancelled"}
                return ss.set_data_dir(chosen)
            except Exception as e:
                return {"status": "error", "message": str(e)}

    def set_data_dir(self, new_dir: str):
        with self.lock:
            return ss.set_data_dir(new_dir)

    def reset_data_dir(self):
        with self.lock:
            return ss.reset_data_dir()

    def open_data_folder(self):
        try:
            data_dir = ss.get_settings().get("data_dir", "")
            if not data_dir:
                return {"status": "error", "message": "Data folder not configured"}
            os.makedirs(data_dir, exist_ok=True)
            open_folder(data_dir)
            return {"status": "ok"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def backup_data_zip(self, dest_path: str = ""):
        with self.lock:
            try:
                target = str(dest_path or "").strip()
                if not target:
                    import webview

                    wins = getattr(webview, "windows", None) or []
                    if not wins:
                        return {"status": "error", "message": "Window unavailable"}
                    default_name = f"Markday_Backup_{date.today().isoformat()}.zip"
                    res = wins[0].create_file_dialog(
                        webview.FileDialog.SAVE,
                        save_filename=default_name,
                        file_types=("ZIP Archive (*.zip)",),
                    )
                    if not res:
                        return {"status": "cancelled"}
                    target = res[0] if isinstance(res, (list, tuple)) else str(res)
                if not target:
                    return {"status": "cancelled"}
                return ss.create_data_backup(target)
            except Exception as e:
                return {"status": "error", "message": str(e)}

    def get_mcp_config(self):
        return ss.get_mcp_config()

    def set_ui_zoom(self, scale_mode: str = "auto"):
        try:
            import webview

            wins = getattr(webview, "windows", None) or []
            if not wins:
                return {"applied": False, "scale": 1.0}
            return apply_webview_zoom(wins[0], scale_mode)
        except Exception:
            return {"applied": False, "scale": 1.0}
