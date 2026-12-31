"""Minimalist settings service for Markday (theme, language, scale, tray, autostart, Todoist, file paths)."""
import json
import os
import shutil
import sys
import zipfile

from core.atomic_io import AtomicFileLock
from services import platform as platform_svc, storage as cfg_storage
from services.storage import BASE_DIR, CONFIG_PATH, get_config, save_config
from services.secrets import delete_secret, get_gemini_api_key, get_todoist_token, set_secret

_AUTOSTART_NAMES = ("Markday", "Life OS", "AntiProcrastinator", "Life_OS", "LifeOS")
_AUTOSTART_CACHE = None
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def _apply_secret_setting(
    existing: dict,
    new_settings: dict,
    secret_name: str,
    clear_flag: str,
    payload_keys: tuple[str, ...],
    legacy_config_key: str,
) -> None:
    if new_settings.pop(clear_flag, False):
        delete_secret(secret_name)
        for key in payload_keys:
            existing.pop(key, None)

    for key in payload_keys:
        if key in new_settings:
            val = str(new_settings.pop(key) or "").strip()
            if val:
                if set_secret(secret_name, val):
                    for cfg_key in payload_keys:
                        existing.pop(cfg_key, None)
                else:
                    existing[legacy_config_key] = val


def detect_system_language() -> str:
    """Detects OS UI language and returns 'ru' or 'en' (default 'en' for non-Russian locales)."""
    return platform_svc.detect_os_language()


def is_autostart_registered() -> bool:
    global _AUTOSTART_CACHE
    if _AUTOSTART_CACHE is not None:
        return _AUTOSTART_CACHE
    _AUTOSTART_CACHE = platform_svc.is_autostart_enabled(_AUTOSTART_NAMES)
    return _AUTOSTART_CACHE


def set_autostart_registered(enabled: bool) -> None:
    global _AUTOSTART_CACHE
    state = platform_svc.set_autostart_enabled(
        enabled,
        names=_AUTOSTART_NAMES,
        base_dir=BASE_DIR,
        is_frozen=getattr(sys, "frozen", False),
        executable=sys.executable,
        entrypoint="desktop_app.py",
    )
    if state is not None:
        _AUTOSTART_CACHE = state


def get_default_data_dir() -> str:
    return os.path.normpath(os.path.join(cfg_storage.BASE_DIR, "Personal"))


def get_active_data_dir(cfg: dict | None = None) -> tuple[str, bool]:
    cfg_obj = cfg if cfg is not None else get_config()
    default_dir = get_default_data_dir()
    raw = str(cfg_obj.get("data_dir") or "").strip()
    if not raw:
        return default_dir, False
    norm_dir = os.path.normpath(raw if os.path.isabs(raw) else os.path.join(cfg_storage.BASE_DIR, raw))
    return norm_dir, (os.path.normcase(norm_dir) != os.path.normcase(default_dir))


def _default_rel_paths() -> dict:
    return {
        "tasks_md": os.path.join("Personal", "Tasks", "tasks.md"),
        "archive_md": os.path.join("Personal", "Tasks", "archive.md"),
        "recurring_tasks_md": os.path.join("Personal", "Regular", "recurring_tasks.md"),
        "tierlists_dir": os.path.join("Personal", "TierLists"),
        "media_md": os.path.join("Personal", "Media", "media.md"),
        "media_archive_md": os.path.join("Personal", "Media", "media_archive.md"),
    }


def get_default_paths() -> dict:
    base = cfg_storage.BASE_DIR
    return {
        "tasks_md": os.path.join(base, "Personal", "Tasks", "tasks.md"),
        "archive_md": os.path.join(base, "Personal", "Tasks", "archive.md"),
        "recurring_tasks_md": os.path.join(base, "Personal", "Regular", "recurring_tasks.md"),
        "tierlists_dir": os.path.join(base, "Personal", "TierLists"),
        "media_md": os.path.join(base, "Personal", "Media", "media.md"),
        "media_archive_md": os.path.join(base, "Personal", "Media", "media_archive.md"),
    }


def resolve_path(rel_or_abs: str, default_path: str) -> str:
    if not rel_or_abs:
        return default_path
    if os.path.isabs(rel_or_abs):
        return os.path.normpath(rel_or_abs)
    return os.path.normpath(os.path.join(cfg_storage.BASE_DIR, rel_or_abs))


def _refresh_store_paths() -> None:
    try:
        from core.tasks_modules import storage as tasks_storage
        tasks_storage.invalidate_tasks_file_cache(reset_config=True)
        tasks_storage.resolve_paths()
    except Exception:
        pass
    try:
        from core import media_store
        media_store.invalidate_media_cache(reset_config=True)
        media_store.resolve_media_paths()
    except Exception:
        pass


def get_mcp_config() -> dict:
    """Builds client-ready mcpServers JSON snippet for Claude Desktop, Cursor, or Antigravity."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        command = os.path.normpath(os.path.join(exe_dir, platform_svc.mcp_binary_name()))
        args: list[str] = []
        mode = "frozen"
    else:
        py_exe = sys.executable
        if sys.platform == "win32" and os.path.basename(py_exe).lower() == "pythonw.exe":
            sibling = os.path.join(os.path.dirname(py_exe), "python.exe")
            if os.path.isfile(sibling):
                py_exe = sibling
        command = os.path.normpath(py_exe)
        args = [os.path.normpath(os.path.join(cfg_storage.BASE_DIR, "mcp_server.py"))]
        mode = "source"

    snippet_obj = {"mcpServers": {"markday": {"command": command, "args": args}}}
    return {
        "mode": mode,
        "command": command,
        "args": args,
        "snippet_json": json.dumps(snippet_obj, ensure_ascii=False, indent=2),
    }


def get_settings() -> dict:
    """Returns normalized settings for UI and backend."""
    cfg = get_config()
    defaults = get_default_paths()
    raw_paths = cfg.get("paths", {})
    resolved_paths = {k: resolve_path(raw_paths.get(k, ""), v) for k, v in defaults.items()}
    active_data_dir, is_custom_data_dir = get_active_data_dir(cfg)

    ui = cfg.get("ui", {})
    theme = str(ui.get("theme", cfg.get("theme", "light"))).lower()
    if theme not in ("light", "dark"):
        theme = "light"
    language = str(ui.get("language", cfg.get("language", ""))).strip().lower()
    if language not in ("ru", "en"):
        language = detect_system_language()

    token = get_todoist_token()
    gemini_key = get_gemini_api_key()
    gemini_model = str(cfg.get("gemini_model") or DEFAULT_GEMINI_MODEL).strip()
    if gemini_model.startswith("models/"):
        gemini_model = gemini_model[len("models/"):]
    return {
        "user_name": cfg.get("user_name", "User"),
        "language": language,
        "theme": theme,
        "scale": str(ui.get("scale", "auto")),
        "close_to_tray": bool(ui.get("close_to_tray", cfg.get("close_to_tray", True))),
        "autostart": bool(is_autostart_registered() or cfg.get("autostart", False)),
        "todoist_sync_enabled": bool(cfg.get("todoist_sync_enabled", True)),
        "todoist_sync_interval": int(cfg.get("todoist_sync_interval", 5)),
        "todoist_token": "",
        "has_todoist_token": bool(token),
        "gemini_api_key": "",
        "has_gemini_key": bool(gemini_key),
        "gemini_model": gemini_model or DEFAULT_GEMINI_MODEL,
        "ai_mic_label": str(cfg.get("ai_mic_label") or "").strip(),
        "ai_vad_enabled": bool(cfg.get("ai_vad_enabled", True)),
        "proxy": cfg.get("proxy", ""),
        "data_dir": active_data_dir,
        "is_custom_data_dir": is_custom_data_dir,
        "paths": resolved_paths,
        "mcp_config": get_mcp_config(),
    }


def set_data_dir(new_dir: str) -> dict:
    """Switches data folder (Google Drive/OneDrive/Yandex/Obsidian), migrating existing files if target is empty."""
    raw = str(new_dir or "").strip()
    if not raw:
        return {"status": "error", "message": "Empty folder path"}

    target_dir = os.path.normpath(os.path.abspath(raw))
    try:
        os.makedirs(target_dir, exist_ok=True)
        probe = os.path.join(target_dir, ".markday_write_probe")
        with open(probe, "w", encoding="utf-8") as pf:
            pf.write("ok")
        os.remove(probe)
    except Exception as e:
        return {"status": "error", "message": str(e)}

    cfg = get_config()
    cur_dir, _ = get_active_data_dir(cfg)
    default_dir = get_default_data_dir()
    is_custom = os.path.normcase(target_dir) != os.path.normcase(default_dir)

    if os.path.normcase(target_dir) == os.path.normcase(cur_dir):
        return {
            "status": "ok",
            "mode": "unchanged",
            "data_dir": target_dir,
            "copied_files": 0,
            "is_custom": is_custom,
        }

    target_tl_dir = os.path.join(target_dir, "TierLists")
    has_tl = os.path.isdir(target_tl_dir) and any(
        fn.lower().endswith(".md") for fn in os.listdir(target_tl_dir)
    )
    has_existing = (
        os.path.isfile(os.path.join(target_dir, "Tasks", "tasks.md"))
        or os.path.isfile(os.path.join(target_dir, "Media", "media.md"))
        or has_tl
    )

    copied_count = 0
    if has_existing:
        mode = "linked"
    else:
        mode = "copied"
        cur_settings = get_settings()
        cur_paths = cur_settings.get("paths", {})
        cur_tasks = cur_paths.get("tasks_md", os.path.join(cur_dir, "Tasks", "tasks.md"))
        cur_tasks_json = os.path.join(os.path.dirname(cur_tasks), "tasks.json")
        copy_pairs = [
            (cur_tasks, os.path.join(target_dir, "Tasks", "tasks.md")),
            (cur_paths.get("archive_md", os.path.join(cur_dir, "Tasks", "archive.md")), os.path.join(target_dir, "Tasks", "archive.md")),
            (cur_tasks_json, os.path.join(target_dir, "Tasks", "tasks.json")),
            (cur_paths.get("recurring_tasks_md", os.path.join(cur_dir, "Regular", "recurring_tasks.md")), os.path.join(target_dir, "Regular", "recurring_tasks.md")),
            (cur_paths.get("media_md", os.path.join(cur_dir, "Media", "media.md")), os.path.join(target_dir, "Media", "media.md")),
            (cur_paths.get("media_archive_md", os.path.join(cur_dir, "Media", "media_archive.md")), os.path.join(target_dir, "Media", "media_archive.md")),
            (os.path.join(cur_dir, "START_HERE.md"), os.path.join(target_dir, "START_HERE.md")),
        ]
        cur_tl_dir = cur_paths.get("tierlists_dir", os.path.join(cur_dir, "TierLists"))
        if os.path.isdir(cur_tl_dir):
            for root_tl, _, files_tl in os.walk(cur_tl_dir):
                for fn in sorted(files_tl):
                    if fn.lower().endswith(".md"):
                        src_tl = os.path.join(root_tl, fn)
                        rel_tl = os.path.relpath(src_tl, cur_tl_dir)
                        copy_pairs.append((src_tl, os.path.join(target_tl_dir, rel_tl)))
        for src, dst in copy_pairs:
            if not src or not os.path.isfile(src):
                continue
            if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with AtomicFileLock(src):
                shutil.copy2(src, dst)
            copied_count += 1

    if is_custom:
        cfg["data_dir"] = target_dir
        cfg["paths"] = {
            "tasks_md": os.path.join(target_dir, "Tasks", "tasks.md"),
            "archive_md": os.path.join(target_dir, "Tasks", "archive.md"),
            "recurring_tasks_md": os.path.join(target_dir, "Regular", "recurring_tasks.md"),
            "tierlists_dir": target_tl_dir,
            "media_md": os.path.join(target_dir, "Media", "media.md"),
            "media_archive_md": os.path.join(target_dir, "Media", "media_archive.md"),
        }
    else:
        cfg["data_dir"] = ""
        cfg["paths"] = _default_rel_paths()

    if not save_config(cfg):
        return {"status": "error", "message": f"Failed to write {CONFIG_PATH}"}

    _refresh_store_paths()
    return {
        "status": "ok",
        "mode": mode,
        "data_dir": target_dir,
        "copied_files": copied_count,
        "is_custom": is_custom,
    }


def reset_data_dir() -> dict:
    """Restores default local Personal/ folder in config without deleting files from previous folder."""
    cfg = get_config()
    cfg["data_dir"] = ""
    cfg["paths"] = _default_rel_paths()
    if not save_config(cfg):
        return {"status": "error", "message": f"Failed to write {CONFIG_PATH}"}
    _refresh_store_paths()
    return {"status": "ok", "data_dir": get_default_data_dir(), "is_custom": False}


def create_data_backup(dest_zip_path: str) -> dict:
    """Atomically packs active Markdown & JSON data files into a ZIP archive."""
    raw_dest = str(dest_zip_path or "").strip()
    if not raw_dest:
        return {"status": "error", "message": "Empty backup path"}
    abs_dest = os.path.normpath(os.path.abspath(raw_dest))
    if not abs_dest.lower().endswith(".zip"):
        abs_dest += ".zip"
    os.makedirs(os.path.dirname(abs_dest), exist_ok=True)

    cur_settings = get_settings()
    data_dir = cur_settings["data_dir"]
    paths = cur_settings.get("paths", {})
    seen_abs: set[str] = set()
    entries: list[tuple[str, str]] = []

    if os.path.isdir(data_dir):
        for root, dirnames, files in os.walk(data_dir):
            dirnames[:] = [d for d in dirnames if d not in (".locks", "__pycache__", ".git") and not d.startswith("_backup")]
            for fn in sorted(files):
                low = fn.lower()
                if low.endswith((".oslock", ".tmp", ".bak")) or not low.endswith((".md", ".json")):
                    continue
                full = os.path.abspath(os.path.join(root, fn))
                norm_k = os.path.normcase(full)
                if norm_k in seen_abs:
                    continue
                seen_abs.add(norm_k)
                arc = os.path.relpath(full, data_dir).replace("\\", "/")
                entries.append((full, arc))

    for key, p in paths.items():
        if not p or not os.path.isfile(p):
            continue
        full = os.path.abspath(p)
        norm_k = os.path.normcase(full)
        if norm_k in seen_abs:
            continue
        seen_abs.add(norm_k)
        entries.append((full, f"extra/{key}/{os.path.basename(full)}"))

    tmp_zip = abs_dest + ".tmp"
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for full, arc in entries:
                zf.write(full, arcname=arc)
        os.replace(tmp_zip, abs_dest)
        return {
            "status": "ok",
            "path": abs_dest,
            "files_count": len(entries),
            "size_bytes": os.path.getsize(abs_dest),
        }
    except Exception as e:
        if os.path.exists(tmp_zip):
            try:
                os.remove(tmp_zip)
            except Exception:
                pass
        return {"status": "error", "message": str(e)}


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

        _apply_secret_setting(
            existing,
            new_settings,
            secret_name="todoist_api_token",
            clear_flag="clear_todoist_token",
            payload_keys=("todoist_token", "todoist_api_token"),
            legacy_config_key="todoist_token",
        )
        _apply_secret_setting(
            existing,
            new_settings,
            secret_name="gemini_api_key",
            clear_flag="clear_gemini_api_key",
            payload_keys=("gemini_api_key", "gemini_key"),
            legacy_config_key="gemini_api_key",
        )

        if "gemini_model" in new_settings:
            model_name = str(new_settings.pop("gemini_model") or "").strip()
            if model_name.startswith("models/"):
                model_name = model_name[len("models/"):]
            existing["gemini_model"] = model_name or DEFAULT_GEMINI_MODEL
        if "ai_mic_label" in new_settings:
            existing["ai_mic_label"] = str(new_settings.pop("ai_mic_label") or "").strip()
        if "ai_vad_enabled" in new_settings:
            existing["ai_vad_enabled"] = bool(new_settings.pop("ai_vad_enabled"))

        ui = existing.setdefault("ui", {})
        if "language" in new_settings:
            lang = str(new_settings.pop("language") or "").strip().lower()
            if lang in ("ru", "en"):
                ui["language"] = lang
                existing["language"] = lang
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
            try:
                from services.http_transport import invalidate_http_pools
                invalidate_http_pools()
            except Exception:
                pass
            return {"status": "ok"}
        return {"status": "error", "message": f"Failed to write {CONFIG_PATH}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
