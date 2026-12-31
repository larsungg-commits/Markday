"""Windows-specific OS integration backend for Markday."""
from __future__ import annotations

import ctypes
import locale
import os
import subprocess
import sys

try:
    import winreg
except ImportError:
    winreg = None


def get_app_support_dir(app_name: str = "Markday") -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, app_name)


def detect_os_language() -> str:
    try:
        lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
        return "ru" if (lang_id & 0x3FF) == 0x19 else "en"
    except Exception:
        pass
    try:
        loc = (locale.getlocale()[0] or os.environ.get("LANG") or "").lower()
        if loc.startswith("ru"):
            return "ru"
    except Exception:
        pass
    return "en"


def reveal_in_file_manager(path: str) -> bool:
    norm = os.path.normpath(path)
    if os.path.isfile(norm):
        subprocess.Popen(["explorer", f"/select,{norm}"])
        return True
    if os.path.isdir(norm):
        subprocess.Popen(["explorer", norm])
        return True
    parent = os.path.dirname(norm)
    if os.path.isdir(parent):
        subprocess.Popen(["explorer", parent])
        return True
    return False


def open_folder(path: str) -> bool:
    norm = os.path.normpath(path)
    if not os.path.isdir(norm):
        return False
    subprocess.Popen(["explorer", norm])
    return True


def get_venv_python(base_dir: str, current_exe: str = "", prefer_windowless: bool = True) -> str:
    scripts_dir = os.path.join(base_dir, ".venv", "Scripts")
    names = ("pythonw.exe", "python.exe") if prefer_windowless else ("python.exe", "pythonw.exe")
    for name in names:
        cand = os.path.join(scripts_dir, name)
        if os.path.isfile(cand):
            return cand
    exe = current_exe or sys.executable
    if prefer_windowless and os.path.basename(exe).lower() == "python.exe":
        cand_w = exe[:-10] + "pythonw.exe"
        if os.path.isfile(cand_w):
            return cand_w
    return exe


def is_autostart_enabled(names: tuple[str, ...]) -> bool:
    if winreg is None:
        return False
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        )
        found = False
        for name in names:
            try:
                val, _ = winreg.QueryValueEx(key, name)
                if val:
                    found = True
                    break
            except OSError:
                pass
        winreg.CloseKey(key)
        return found
    except Exception:
        return False


def set_autostart_enabled(
    enabled: bool,
    *,
    names: tuple[str, ...],
    base_dir: str,
    is_frozen: bool,
    executable: str,
    entrypoint: str = "desktop_app.py",
) -> bool | None:
    if winreg is None:
        return None
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_ALL_ACCESS,
        )
        if enabled:
            if is_frozen:
                cmd = f'"{executable}"'
            else:
                py_exe = get_venv_python(base_dir, executable, prefer_windowless=True)
                cmd = f'"{py_exe}" "{os.path.join(base_dir, entrypoint)}"'
            winreg.SetValueEx(key, "Markday", 0, winreg.REG_SZ, cmd)
            for old_name in names:
                if old_name != "Markday":
                    try:
                        winreg.DeleteValue(key, old_name)
                    except OSError:
                        pass
            state = True
        else:
            for name in names:
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
            state = False
        winreg.CloseKey(key)
        return state
    except Exception as e:
        print(f"[SettingsService] Error updating autostart: {e}")
        return None


def get_primary_screen_size() -> tuple[int, int]:
    try:
        sw = int(ctypes.windll.user32.GetSystemMetrics(0))
        sh = int(ctypes.windll.user32.GetSystemMetrics(1))
        if sw > 0 and sh > 0:
            return sw, sh
    except Exception:
        pass
    return 1360, 860


def get_webview_gui() -> str:
    return "edgechromium"


def get_window_icon_path(resource_dir: str) -> str | None:
    for fn in ("app_icon.ico", "app_icon.png"):
        p = os.path.join(resource_dir, "assets", fn)
        if os.path.isfile(p):
            return p
    return None


def compute_auto_ui_scale(width: int, height: int) -> float:
    if width >= 2100 and height >= 1100:
        return 1.2
    if width >= 1650 and height >= 900:
        return 1.12
    if width >= 1480 and height >= 820:
        return 1.06
    return 1.0


def apply_webview_zoom(window, scale_mode: str = "auto") -> dict:
    """Applies UI scaling via Edge WebView2 native ZoomFactor (avoids CSS root zoom viewport bugs)."""
    raw = str(scale_mode or "auto").strip().lower()
    try:
        native = getattr(window, "native", None)
        if not native:
            return {"applied": False, "scale": 1.0}

        applied = [False]
        eff_val = [1.0]

        def _apply_zoom():
            try:
                dpi_scale = float(getattr(native, "_scale", 1.0) or 1.0)
            except Exception:
                dpi_scale = 1.0
            cs = getattr(native, "ClientSize", None)
            if cs is not None and cs.Width > 0 and cs.Height > 0:
                lw = int(round(cs.Width / max(0.5, dpi_scale)))
                lh = int(round(cs.Height / max(0.5, dpi_scale)))
            else:
                lw = int(getattr(window, "width", 1360) or 1360)
                lh = int(getattr(window, "height", 860) or 860)

            if raw in ("", "auto"):
                eff = compute_auto_ui_scale(lw, lh)
            else:
                try:
                    eff = max(0.85, min(1.35, float(raw)))
                except ValueError:
                    eff = compute_auto_ui_scale(lw, lh)
            eff_val[0] = eff

            browser = getattr(native, "browser", None)
            wv = getattr(browser, "webview", None) or getattr(native, "webview", None)
            if wv is not None and hasattr(wv, "ZoomFactor"):
                cur = float(getattr(wv, "ZoomFactor", 1.0) or 1.0)
                if abs(cur - eff) > 0.005:
                    wv.ZoomFactor = float(eff)
                applied[0] = True

        if getattr(native, "InvokeRequired", False):
            from System import Action

            native.Invoke(Action(_apply_zoom))
        else:
            _apply_zoom()
        return {"applied": applied[0], "scale": eff_val[0]}
    except Exception:
        return {"applied": False, "scale": 1.0}
