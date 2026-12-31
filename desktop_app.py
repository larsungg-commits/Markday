"""
Single-Process Desktop Entrypoint for Markday (desktop_app.py).
Hosts PyWebView UI, Windows System Tray, Single-Instance Guard,
and the in-process Todoist background sync daemon thread.
"""
import atexit
from datetime import datetime
import io
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import traceback

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8:replace")


def _ensure_utf8_stdio() -> None:
    """Ensures sys.stdout/stderr never crash on cp1251/charmap in pythonw/WinForms."""
    for attr in ("stdout", "stderr"):
        stream = getattr(sys, attr, None)
        if stream is None:
            try:
                setattr(sys, attr, open(os.devnull, "w", encoding="utf-8", errors="replace"))
            except Exception:
                pass
            continue
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
                continue
        except Exception:
            pass
        try:
            buf = getattr(stream, "buffer", None)
            if buf is not None:
                setattr(sys, attr, io.TextIOWrapper(buf, encoding="utf-8", errors="replace"))
                continue
        except Exception:
            pass
        try:
            enc = (getattr(stream, "encoding", None) or "").lower()
            if "utf" not in enc:
                setattr(sys, attr, open(os.devnull, "w", encoding="utf-8", errors="replace"))
        except Exception:
            pass


if sys.platform == "win32":
    _ensure_utf8_stdio()

if not getattr(sys, "frozen", False):
    _base_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        os.chdir(_base_dir)
    except Exception:
        pass

    _in_venv = hasattr(sys, "real_prefix") or (
        hasattr(sys, "base_prefix") and sys.base_prefix != sys.prefix
    )
    if not _in_venv:
        if sys.platform == "win32":
            is_w = "pythonw" in os.path.basename(sys.executable).lower()
            py_name = "pythonw.exe" if is_w else "python.exe"
            candidates = [
                os.path.join(_base_dir, ".venv", "Scripts", py_name),
                os.path.join(_base_dir, ".venv", "Scripts", "python.exe"),
            ]
        else:
            candidates = [
                os.path.join(_base_dir, ".venv", "bin", "python3"),
                os.path.join(_base_dir, ".venv", "bin", "python"),
            ]
        for target_py in candidates:
            if os.path.exists(target_py) and os.path.normcase(sys.executable) != os.path.normcase(target_py):
                sys.exit(subprocess.call([target_py] + sys.argv, cwd=_base_dir))

import webview  # noqa: E402

from core.app_bridge import AppBridge  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.web_builder import build_index_html  # noqa: E402
from services.platform import apply_webview_zoom, get_primary_screen_size, get_webview_gui, get_window_icon_path  # noqa: E402
from services.settings_service import get_settings  # noqa: E402
from services.storage import BASE_DIR, RESOURCE_DIR  # noqa: E402
from services.sync_runner import start_sync_daemon, stop_sync_daemon  # noqa: E402

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

_single_instance_mutex = None
_posix_instance_lock_fh = None
_global_tray_icon = None
_ctx_hooked_webviews = set()
_tray_stop_event = threading.Event()
_notified_reminders = set()
_darwin_terminating = False
_darwin_dock_hook_ok = False
PID_FILE = os.path.join(BASE_DIR, "data", "app_instance.pid")
POSIX_LOCK_FILE = os.path.join(BASE_DIR, "data", "app_instance.lock")
APP_USER_MODEL_ID = "Markday.Desktop"
APP_ICON_ICO = os.path.join(RESOURCE_DIR, "assets", "app_icon.ico")
APP_ICON_PNG = os.path.join(RESOURCE_DIR, "assets", "app_icon.png")


def _find_life_os_window(target_pid=None):
    try:
        import win32gui
        import win32process

        candidates = []

        def enum_cb(hwnd, _):
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if target_pid and pid != target_pid:
                    return True
                txt = win32gui.GetWindowText(hwnd)
                cls = win32gui.GetClassName(hwnd)
                if target_pid and pid == target_pid:
                    if "Markday" in txt or "Life OS" in txt or "WindowsForms" in cls or "Chrome_WidgetWin" in cls:
                        candidates.append((0, hwnd))
                elif not target_pid and (txt == "Markday" or txt.startswith("Markday —") or txt == "Life OS" or txt.startswith("Life OS —")):
                    candidates.append((1, hwnd))
            except Exception:
                pass
            return True

        win32gui.EnumWindows(enum_cb, None)
        if candidates:
            candidates.sort(key=lambda x: x[0])
            return candidates[0][1]
    except Exception:
        pass
    return None


def cleanup_instance():
    global _posix_instance_lock_fh
    if _posix_instance_lock_fh is not None:
        try:
            _posix_instance_lock_fh.close()
        except Exception:
            pass
        _posix_instance_lock_fh = None
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                if f.read().strip() == str(os.getpid()):
                    os.remove(PID_FILE)
    except Exception:
        pass


def ensure_single_instance():
    global _single_instance_mutex, _posix_instance_lock_fh
    if sys.platform == "win32":
        try:
            import psutil
            import win32api
            import win32con
            import win32event
            import win32gui
            import winerror

            mutex_name = "Markday_SingleInstance_Mutex"
            _single_instance_mutex = win32event.CreateMutex(None, False, mutex_name)
            if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
                old_pid = None
                if os.path.exists(PID_FILE):
                    with open(PID_FILE, "r", encoding="utf-8") as f:
                        c = f.read().strip()
                        if c.isdigit():
                            old_pid = int(c)
                if old_pid and psutil.pid_exists(old_pid) and old_pid != os.getpid():
                    hwnd = _find_life_os_window(target_pid=old_pid)
                    if hwnd:
                        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                        win32gui.SetForegroundWindow(hwnd)
                        sys.exit(0)
                _single_instance_mutex = win32event.CreateMutex(None, False, mutex_name)
        except Exception as e:
            print(f"[DesktopApp] Single-instance note: {e}", flush=True)
    else:
        try:
            import fcntl

            os.makedirs(os.path.dirname(POSIX_LOCK_FILE), exist_ok=True)
            fh = open(POSIX_LOCK_FILE, "a+", encoding="utf-8")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fh.close()
                if sys.platform == "darwin":
                    from services.platform._posix import activate_existing_darwin_instance
                    activate_existing_darwin_instance()
                sys.exit(0)
            _posix_instance_lock_fh = fh
        except SystemExit:
            raise
        except Exception as e:
            print(f"[DesktopApp] POSIX single-instance note: {e}", flush=True)

    try:
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def compute_tray_status_and_reminders(api, now_dt=None, notified_keys=None, lang=None):
    """Builds concise tray tooltip summary and collects 15-min pre-deadline notifications."""
    now = now_dt or datetime.now()
    today_iso = now.date().isoformat()
    active_lang = (lang or get_settings().get("language") or "ru").lower()
    is_en = active_lang == "en"
    if notified_keys is not None:
        stale = {k for k in notified_keys if not (isinstance(k, tuple) and k and k[0] == today_iso)}
        notified_keys.difference_update(stale)

    today_count = 0
    overdue_count = 0
    notifications = []

    try:
        sections = api.get_tasks("All", "") if api else []
        for sec in sections or []:
            for t in sec.get("tasks", []):
                is_today = bool(t.get("is_today") or t.get("due_iso") == today_iso)
                if is_today:
                    today_count += 1
                if t.get("is_overdue"):
                    overdue_count += 1

                if not is_today:
                    continue
                tm_raw = str(t.get("time") or "").strip()
                m = re.match(r"^(\d{1,2}):(\d{2})", tm_raw)
                if not m:
                    continue
                hh, mm = int(m.group(1)), int(m.group(2))
                if not (0 <= hh <= 23 and 0 <= mm <= 59):
                    continue
                target_dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                secs_left = (target_dt - now).total_seconds()
                if 0 <= secs_left <= 15 * 60:
                    time_fmt = f"{hh:02d}:{mm:02d}"
                    key = (today_iso, str(t.get("id") or t.get("title") or ""), time_fmt)
                    if notified_keys is None or key not in notified_keys:
                        if notified_keys is not None:
                            notified_keys.add(key)
                        notif_title = "Coming up" if is_en else "Скоро по плану"
                        fallback_task = "Task" if is_en else "Задача"
                        notifications.append((notif_title, f"{t.get('title', fallback_task)} ({time_fmt})"))
    except Exception as e:
        print(f"[TrayMonitor] Status note: {e}", flush=True)

    if is_en:
        tooltip = f"Markday — Today: {today_count} · Overdue: {overdue_count}"[:120]
    else:
        tooltip = f"Markday — Сегодня: {today_count} · Просрочено: {overdue_count}"[:120]
    return {
        "tooltip": tooltip,
        "today": today_count,
        "overdue": overdue_count,
        "notifications": notifications,
    }


def _tray_monitor_loop(api):
    _tray_stop_event.clear()
    _tray_stop_event.wait(3)
    last_tooltip = ""
    while not _tray_stop_event.is_set() and _global_tray_icon is not None:
        info = compute_tray_status_and_reminders(api, notified_keys=_notified_reminders)
        try:
            if info["tooltip"] != last_tooltip and _global_tray_icon is not None:
                _global_tray_icon.title = info["tooltip"]
                last_tooltip = info["tooltip"]
            for title, body in info["notifications"]:
                if _global_tray_icon is not None:
                    _global_tray_icon.notify(body, title)
        except Exception:
            pass
        _tray_stop_event.wait(45)


def create_system_tray(window, api=None):
    global _global_tray_icon
    # AppKit/Cocoa forbids launching pystray on a background thread on macOS; Dock handles reopen natively
    if sys.platform == "darwin":
        return
    try:
        import pystray
        from PIL import Image, ImageDraw

        tray_api = api or AppBridge()
        if os.path.isfile(APP_ICON_PNG):
            img = Image.open(APP_ICON_PNG).convert("RGBA")
        else:
            img = Image.new("RGBA", (64, 64), color=(0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([4, 4, 60, 60], radius=16, fill=(79, 70, 229, 255))
            d.line([(20, 33), (29, 42), (45, 22)], fill=(255, 255, 255, 255), width=6)

        def on_open(icon, item):
            try:
                window.show()
                window.restore()
            except Exception:
                pass

        def on_sync(icon, item):
            def _do():
                try:
                    cur_lang = (get_settings().get("language") or "ru").lower()
                    res = tray_api.trigger_todoist_sync(True)
                    info = compute_tray_status_and_reminders(tray_api, notified_keys=_notified_reminders, lang=cur_lang)
                    if _global_tray_icon is not None:
                        _global_tray_icon.title = info["tooltip"]
                        ok = isinstance(res, dict) and res.get("status") == "ok"
                        if cur_lang == "en":
                            msg = "Todoist sync complete" if ok else "Todoist sync failed"
                        else:
                            msg = "Синхронизация с Todoist завершена" if ok else "Не удалось синхронизировать Todoist"
                        _global_tray_icon.notify(msg, "Markday")
                except Exception:
                    pass

            threading.Thread(target=_do, daemon=True).start()

        def on_exit(icon, item):
            stop_sync_daemon()
            stop_system_tray()
            try:
                window.destroy()
            except Exception:
                pass

        tray_lang = (get_settings().get("language") or "ru").lower()
        menu = pystray.Menu(
            pystray.MenuItem("Open Markday" if tray_lang == "en" else "Открыть Markday", on_open, default=True),
            pystray.MenuItem("Sync Todoist" if tray_lang == "en" else "Синхронизировать Todoist", on_sync),
            pystray.MenuItem("Exit" if tray_lang == "en" else "Выход", on_exit),
        )
        _global_tray_icon = pystray.Icon("Markday", img, "Markday", menu)
        threading.Thread(target=_tray_monitor_loop, args=(tray_api,), daemon=True).start()
        _global_tray_icon.run()
    except Exception as e:
        print(f"[Tray] Note: {e}")


def stop_system_tray():
    global _global_tray_icon
    _tray_stop_event.set()
    if _global_tray_icon:
        try:
            _global_tray_icon.stop()
        except Exception:
            pass
        _global_tray_icon = None


def _apply_window_taskbar_identity(window) -> None:
    """Binds Win32 Relaunch command, icon, name, and AppUserModelID onto HWND so Taskbar pinning keeps the app icon."""
    if sys.platform != "win32":
        return
    coinit = False
    try:
        import pythoncom
        from win32com.propsys import propsys, pscon

        try:
            pythoncom.CoInitialize()
            coinit = True
        except Exception:
            pass

        native = getattr(window, "native", None)
        handle = getattr(native, "Handle", None) if native else None
        hwnd = int(str(handle)) if handle is not None else _find_life_os_window(target_pid=os.getpid())
        if not hwnd:
            return

        if getattr(sys, "frozen", False):
            relaunch_cmd = f'"{sys.executable}"'
        else:
            pyw = sys.executable
            if os.path.basename(pyw).lower() == "python.exe":
                cand_w = os.path.join(os.path.dirname(pyw), "pythonw.exe")
                if os.path.isfile(cand_w):
                    pyw = cand_w
            relaunch_cmd = f'"{pyw}" "{os.path.abspath(__file__)}"'

        store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_USER_MODEL_ID, pythoncom.VT_LPWSTR))
        store.SetValue(pscon.PKEY_AppUserModel_RelaunchCommand, propsys.PROPVARIANTType(relaunch_cmd, pythoncom.VT_LPWSTR))
        store.SetValue(pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, propsys.PROPVARIANTType("Markday", pythoncom.VT_LPWSTR))
        if os.path.isfile(APP_ICON_ICO):
            store.SetValue(pscon.PKEY_AppUserModel_RelaunchIconResource, propsys.PROPVARIANTType(f"{APP_ICON_ICO},0", pythoncom.VT_LPWSTR))
        store.Commit()
        del store
    except Exception as e:
        print(f"[DesktopApp] Taskbar identity note: {e}", flush=True)
    finally:
        if coinit:
            try:
                import pythoncom
                pythoncom.CoUninitialize()
            except Exception:
                pass


def _allow_webview_microphone_permission(args) -> bool:
    """Grants Microphone permission to Markday's local file:/// WebView2 origin for Web Audio capture."""
    try:
        kind = str(getattr(args, "PermissionKind", "") or "")
        if "microphone" not in kind.lower():
            return False
        cur_state = getattr(args, "State", None)
        state_cls = type(cur_state) if cur_state is not None else None
        if state_cls is not None and hasattr(state_cls, "Allow"):
            args.State = state_cls.Allow
        else:
            try:
                from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState
                args.State = CoreWebView2PermissionState.Allow
            except Exception:
                args.State = "Allow"
        args.Handled = True
        return True
    except Exception:
        return False


def _configure_core_webview2(core) -> bool:
    ok = False
    try:
        if core and getattr(core, "Settings", None):
            core.Settings.AreDefaultContextMenusEnabled = True
            ok = True
        if core and hasattr(core, "PermissionRequested"):
            core_key = id(core)
            if core_key not in _ctx_hooked_webviews:
                def _on_perm(_sender, perm_args):
                    _allow_webview_microphone_permission(perm_args)

                core.PermissionRequested += _on_perm
                _ctx_hooked_webviews.add(core_key)
    except Exception:
        pass
    return ok


def _enable_webview_context_menu(window) -> bool:
    """Enables Edge WebView2 native context menus and local Microphone permissions while keeping debug=False."""
    try:
        native = getattr(window, "native", None)
        if not native:
            return False

        applied = [False]

        def _apply_on_ui():
            browser = getattr(native, "browser", None)
            wv = getattr(browser, "webview", None) or getattr(native, "webview", None)
            if not wv:
                return
            core = getattr(wv, "CoreWebView2", None)
            if core and getattr(core, "Settings", None):
                applied[0] = _configure_core_webview2(core)
                return

            wv_key = id(wv)
            if wv_key not in _ctx_hooked_webviews:
                def _on_ready(sender, _args):
                    try:
                        _configure_core_webview2(getattr(sender, "CoreWebView2", None))
                    except Exception:
                        pass

                try:
                    wv.CoreWebView2InitializationCompleted += _on_ready
                    _ctx_hooked_webviews.add(wv_key)
                except Exception:
                    pass

        if getattr(native, "InvokeRequired", False):
            from System import Action

            native.Invoke(Action(_apply_on_ui))
        else:
            _apply_on_ui()
        return applied[0]
    except Exception as e:
        print(f"[DesktopApp] Context menu note: {e}", flush=True)
        return False


def _mark_darwin_terminating() -> None:
    global _darwin_terminating
    _darwin_terminating = True


def _on_desktop_ready(window) -> None:
    global _darwin_dock_hook_ok
    if sys.platform == "win32":
        _ensure_utf8_stdio()
    elif sys.platform == "darwin":
        from services.platform._posix import install_darwin_app_hooks

        if install_darwin_app_hooks(window, on_terminate=_mark_darwin_terminating):
            _darwin_dock_hook_ok = True
    _apply_window_taskbar_identity(window)
    _enable_webview_context_menu(window)
    apply_webview_zoom(window, get_settings().get("scale", "auto"))


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass

    ensure_single_instance()
    atexit.register(cleanup_instance)
    if not getattr(sys, "frozen", False):
        try:
            build_index_html()
        except Exception as e:
            print(f"[DesktopApp] Web build note: {e}", flush=True)

    try:
        ensure_onboarding_seed(BASE_DIR)
    except Exception as e:
        print(f"[DesktopApp] Onboarding seed note: {e}", flush=True)

    cfg = get_settings()
    bg_color = "#0B0D12" if cfg.get("theme") == "dark" else "#F5F6FA"

    width, height = 1360, 860
    sw, sh = get_primary_screen_size()
    if sw >= 2400:
        width, height = 1640, 980
    elif sw >= 1920:
        width, height = 1440, 890
    elif sw > 0 and sh > 0:
        width, height = min(1280, max(960, sw - 60)), min(800, max(620, sh - 80))

    api = AppBridge()
    web_path = os.path.join(RESOURCE_DIR, "web", "index.html")
    web_uri = pathlib.Path(web_path).as_uri()
    window = webview.create_window(
        title="Markday",
        url=web_uri,
        width=width,
        height=height,
        min_size=(900, 600),
        resizable=True,
        background_color=bg_color,
        js_api=api,
    )

    if sys.platform != "darwin":
        threading.Thread(target=create_system_tray, args=(window, api), daemon=True).start()
    start_sync_daemon()

    def on_closing():
        if sys.platform == "darwin":
            if not _darwin_terminating and _darwin_dock_hook_ok and get_settings().get("close_to_tray", True):
                window.hide()
                return False
        elif get_settings().get("close_to_tray", True):
            window.hide()
            return False
        stop_sync_daemon()
        stop_system_tray()
        cleanup_instance()
        return True

    window.events.closing += on_closing
    window.events.shown += lambda: _on_desktop_ready(window)
    window.events.loaded += lambda: (_enable_webview_context_menu(window), apply_webview_zoom(window, get_settings().get("scale", "auto")))
    webview_profile = os.path.join(BASE_DIR, "data", "webview_profile")

    icon_arg = get_window_icon_path(RESOURCE_DIR)
    gui_arg = get_webview_gui()
    try:
        webview.start(
            func=_on_desktop_ready,
            args=(window,),
            gui=gui_arg,
            debug=False,
            http_server=False,
            private_mode=False,
            storage_path=webview_profile,
            icon=icon_arg,
        )
    except Exception:
        err_path = os.path.join(BASE_DIR, "data", "app_error.log")
        try:
            with open(err_path, "w", encoding="utf-8") as ef:
                ef.write(traceback.format_exc())
        except Exception:
            pass
    finally:
        stop_sync_daemon()
        stop_system_tray()
        cleanup_instance()


if __name__ == "__main__":
    main()
