"""Minimalist settings service for Markday (theme, scale, tray, autostart, Todoist, file paths)."""
import os
import sys

from services.storage import BASE_DIR, CONFIG_PATH, get_config, save_config
from services.secrets import delete_secret, get_todoist_token, set_secret

try:
    import winreg
except ImportError:
    winreg = None

_AUTOSTART_NAMES = ("Markday", "Life OS", "AntiProcrastinator", "Life_OS", "LifeOS")
_AUTOSTART_CACHE = None


def is_autostart_registered() -> bool:
    global _AUTOSTART_CACHE
    if _AUTOSTART_CACHE is not None:
        return _AUTOSTART_CACHE
    if winreg is None:
        _AUTOSTART_CACHE = False
        return False
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        )
        found = False
        for name in _AUTOSTART_NAMES:
            try:
                val, _ = winreg.QueryValueEx(key, name)
                if val:
                    found = True
                    break
            except OSError:
                pass
        winreg.CloseKey(key)
        _AUTOSTART_CACHE = found
        return found
    except Exception:
        return False


def set_autostart_registered(enabled: bool) -> None:
    global _AUTOSTART_CACHE
    if winreg is None:
        return
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_ALL_ACCESS,
        )
        if enabled:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}"'
            else:
                main_path = os.path.join(BASE_DIR, "desktop_app.py")
                venv_pyw = os.path.join(BASE_DIR, ".venv", "Scripts", "pythonw.exe")
                if os.path.exists(venv_pyw):
                    cmd = f'"{venv_pyw}" "{main_path}"'
                else:
                    py_path = sys.executable.replace("python.exe", "pythonw.exe")
                    cmd = f'"{py_path}" "{main_path}"'
            winreg.SetValueEx(key, "Markday", 0, winreg.REG_SZ, cmd)
            for old_name in _AUTOSTART_NAMES:
                if old_name != "Markday":
                    try:
                        winreg.DeleteValue(key, old_name)
                    except OSError:
                        pass
            _AUTOSTART_CACHE = True
        else:
            for name in _AUTOSTART_NAMES:
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
            _AUTOSTART_CACHE = False
        winreg.CloseKey(key)
    except Exception as e:
        print(f"[SettingsService] Error updating autostart: {e}")


def get_default_paths() -> dict:
    return {
        "tasks_md": os.path.join(BASE_DIR, "Personal", "Tasks", "tasks.md"),
        "archive_md": os.path.join(BASE_DIR, "Personal", "Tasks", "archive.md"),
        "recurring_tasks_md": os.path.join(BASE_DIR, "Personal", "Regular", "recurring_tasks.md"),
        "media_md": os.path.join(BASE_DIR, "Personal", "Media", "media.md"),
        "media_archive_md": os.path.join(BASE_DIR, "Personal", "Media", "media_archive.md"),
    }


def resolve_path(rel_or_abs: str, default_path: str) -> str:
    if not rel_or_abs:
        return default_path
    if os.path.isabs(rel_or_abs):
        return rel_or_abs
    return os.path.normpath(os.path.join(BASE_DIR, rel_or_abs))


def get_settings() -> dict:
    """Returns normalized settings for UI and backend."""
    cfg = get_config()
    defaults = get_default_paths()
    raw_paths = cfg.get("paths", {})
    resolved_paths = {k: resolve_path(raw_paths.get(k, ""), v) for k, v in defaults.items()}

    ui = cfg.get("ui", {})
    theme = str(ui.get("theme", cfg.get("theme", "light"))).lower()
    if theme not in ("light", "dark"):
        theme = "light"

    token = get_todoist_token()
    return {
        "user_name": cfg.get("user_name", "User"),
        "theme": theme,
        "scale": str(ui.get("scale", "auto")),
        "close_to_tray": bool(ui.get("close_to_tray", cfg.get("close_to_tray", True))),
        "autostart": bool(is_autostart_registered() or cfg.get("autostart", False)),
        "todoist_sync_enabled": bool(cfg.get("todoist_sync_enabled", True)),
        "todoist_sync_interval": int(cfg.get("todoist_sync_interval", 5)),
        "todoist_token": "",
        "has_todoist_token": bool(token),
        "proxy": cfg.get("proxy", ""),
        "paths": resolved_paths,
    }


def save_settings(new_settings: dict) -> dict:
    """Atomically persists settings updates, autostart registry, and Todoist token."""
    try:
        if not isinstance(new_settings, dict):
            return {"status": "error", "message": "Invalid settings payload"}

        existing = get_config()
        if "autostart" in new_settings:
            autostart_val = bool(new_settings.pop("autostart"))
            set_autostart_registered(autostart_val)
            existing["autostart"] = autostart_val

        if new_settings.pop("clear_todoist_token", False):
            delete_secret("todoist_api_token")
            existing.pop("todoist_token", None)
            existing.pop("todoist_api_token", None)

        for token_key in ("todoist_token", "todoist_api_token"):
            if token_key in new_settings:
                val = str(new_settings.pop(token_key) or "").strip()
                if val:
                    stored_secure = set_secret("todoist_api_token", val)
                    if stored_secure:
                        existing.pop("todoist_token", None)
                        existing.pop("todoist_api_token", None)
                    else:
                        existing["todoist_token"] = val

        ui = existing.setdefault("ui", {})
        if "theme" in new_settings:
            th = str(new_settings.pop("theme")).lower()
            if th in ("light", "dark"):
                ui["theme"] = th
                existing["theme"] = th
        if "scale" in new_settings:
            ui["scale"] = str(new_settings.pop("scale"))
        if "close_to_tray" in new_settings:
            ct = bool(new_settings.pop("close_to_tray"))
            ui["close_to_tray"] = ct
            existing["close_to_tray"] = ct

        for k, v in new_settings.items():
            if k in ("user_name", "username"):
                existing["user_name"] = v
            elif isinstance(v, dict) and isinstance(existing.get(k), dict):
                existing[k].update(v)
            else:
                existing[k] = v

        if save_config(existing):
            return {"status": "ok"}
        return {"status": "error", "message": f"Failed to write {CONFIG_PATH}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
