"""macOS (darwin) and POSIX OS integration backend for Markday."""
from __future__ import annotations

import locale
import os
import plistlib
import subprocess
import sys


LAUNCH_AGENT_LABEL = "com.markday.desktop"


def get_app_support_dir(app_name: str = "Markday") -> str:
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", app_name)
    xdg = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(xdg, app_name)


def detect_os_language() -> str:
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["defaults", "read", "-g", "AppleLanguages"],
                capture_output=True,
                text=True,
                check=False,
                timeout=3,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    cleaned = line.strip().strip('",() ').lower()
                    if not cleaned:
                        continue
                    return "ru" if cleaned.startswith("ru") else "en"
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
    if sys.platform == "darwin":
        if os.path.isfile(norm):
            subprocess.Popen(["open", "-R", norm])
            return True
        if os.path.isdir(norm):
            subprocess.Popen(["open", norm])
            return True
        parent = os.path.dirname(norm)
        if os.path.isdir(parent):
            subprocess.Popen(["open", parent])
            return True
        return False

    target = norm if os.path.isdir(norm) else os.path.dirname(norm)
    if target and os.path.isdir(target):
        subprocess.Popen(["xdg-open", target])
        return True
    return False


def open_folder(path: str) -> bool:
    norm = os.path.normpath(path)
    if not os.path.isdir(norm):
        return False
    cmd = ["open", norm] if sys.platform == "darwin" else ["xdg-open", norm]
    subprocess.Popen(cmd)
    return True


def _security_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def read_darwin_keychain(service_names: tuple[str, ...], key: str) -> str:
    if sys.platform != "darwin":
        return ""
    for svc in service_names:
        try:
            proc = subprocess.run(
                ["security", "find-generic-password", "-s", svc, "-a", key, "-w"],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            if proc.returncode == 0:
                val = proc.stdout.strip()
                if val:
                    return val
        except Exception:
            pass
    return ""


def write_darwin_keychain(service: str, key: str, value: str) -> bool:
    if sys.platform != "darwin" or "\n" in value or "\r" in value:
        return False
    try:
        # Pass the secret over security -i stdin so it never appears in ps/argv
        cmd = (
            f'add-generic-password -U -s "{_security_escape(service)}" '
            f'-a "{_security_escape(key)}" -w "{_security_escape(value)}"\n'
        )
        proc = subprocess.run(
            ["security", "-i"],
            input=cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        return proc.returncode == 0
    except Exception:
        return False


def delete_darwin_keychain(service_names: tuple[str, ...], key: str) -> None:
    if sys.platform != "darwin":
        return
    for svc in service_names:
        try:
            subprocess.run(
                ["security", "delete-generic-password", "-s", svc, "-a", key],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except Exception:
            pass


def launch_agent_path(label: str = LAUNCH_AGENT_LABEL) -> str:
    return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents", f"{label}.plist")


def get_venv_python(base_dir: str, current_exe: str = "", prefer_windowless: bool = True) -> str:
    bin_dir = os.path.join(base_dir, ".venv", "bin")
    for name in ("python3", "python"):
        cand = os.path.join(bin_dir, name)
        if os.path.isfile(cand):
            return cand
    return current_exe or sys.executable


def is_autostart_enabled(_names: tuple[str, ...] = ()) -> bool:
    if sys.platform != "darwin":
        return False
    return os.path.isfile(launch_agent_path())


def set_autostart_enabled(
    enabled: bool,
    *,
    names: tuple[str, ...] = (),
    base_dir: str,
    is_frozen: bool,
    executable: str,
    entrypoint: str = "desktop_app.py",
) -> bool | None:
    if sys.platform != "darwin":
        return None
    plist_file = launch_agent_path()
    try:
        if not enabled:
            if os.path.isfile(plist_file):
                os.remove(plist_file)
            return False

        prog_args = (
            [executable]
            if is_frozen
            else [get_venv_python(base_dir, executable), os.path.join(base_dir, entrypoint)]
        )
        work_dir = os.path.dirname(executable) if is_frozen else base_dir
        payload = {
            "Label": LAUNCH_AGENT_LABEL,
            "ProgramArguments": prog_args,
            "RunAtLoad": True,
            "WorkingDirectory": work_dir,
        }
        os.makedirs(os.path.dirname(plist_file), exist_ok=True)
        tmp_path = f"{plist_file}.tmp"
        with open(tmp_path, "wb") as fh:
            fh.write(plistlib.dumps(payload))
        os.replace(tmp_path, plist_file)
        return True
    except Exception as e:
        print(f"[SettingsService] Error updating macOS LaunchAgent: {e}")
        return None


def get_primary_screen_size() -> tuple[int, int]:
    if sys.platform == "darwin":
        try:
            from AppKit import NSScreen  # type: ignore

            scr = NSScreen.mainScreen()
            if scr is not None:
                sz = scr.frame().size
                if sz.width > 0 and sz.height > 0:
                    return int(sz.width), int(sz.height)
        except Exception:
            pass
    return 1360, 860


def get_webview_gui() -> str | None:
    return "cocoa" if sys.platform == "darwin" else None


def get_window_icon_path(resource_dir: str) -> str | None:
    names = ("app_icon.icns", "app_icon.png") if sys.platform == "darwin" else ("app_icon.png",)
    for fn in names:
        p = os.path.join(resource_dir, "assets", fn)
        if os.path.isfile(p):
            return p
    return None


_DARWIN_HOOKS_INSTALLED = False


def compute_auto_ui_scale(width: int, height: int) -> float:
    if width >= 2100 and height >= 1100:
        return 1.2
    if width >= 1650 and height >= 900:
        return 1.12
    if width >= 1480 and height >= 820:
        return 1.06
    return 1.0


def apply_webview_zoom(window, scale_mode: str = "auto") -> dict:
    """Applies UI scaling via WKWebView native pageZoom on macOS."""
    if sys.platform != "darwin":
        return {"applied": False, "scale": 1.0}
    raw = str(scale_mode or "auto").strip().lower()
    try:
        native = getattr(window, "native", None)
        if not native:
            return {"applied": False, "scale": 1.0}

        lw = int(getattr(window, "width", 0) or 0)
        lh = int(getattr(window, "height", 0) or 0)
        if lw <= 0 or lh <= 0:
            try:
                sz = native.frame().size
                lw, lh = int(sz.width), int(sz.height)
            except Exception:
                lw, lh = 1360, 860

        if raw in ("", "auto"):
            eff = compute_auto_ui_scale(lw, lh)
        else:
            try:
                eff = max(0.85, min(1.35, float(raw)))
            except ValueError:
                eff = compute_auto_ui_scale(lw, lh)

        wv = getattr(native, "webview", None)
        if wv is not None and hasattr(wv, "setPageZoom_"):
            try:
                from PyObjCTools import AppHelper  # type: ignore

                AppHelper.callAfter(wv.setPageZoom_, float(eff))
            except Exception:
                wv.setPageZoom_(float(eff))
            return {"applied": True, "scale": float(eff)}
        return {"applied": False, "scale": 1.0}
    except Exception:
        return {"applied": False, "scale": 1.0}


def install_darwin_app_hooks(window, on_terminate=None) -> bool:
    """Installs Dock reopen (show hidden window) and Cmd+Q quit hooks on macOS AppDelegate."""
    global _DARWIN_HOOKS_INSTALLED
    if sys.platform != "darwin":
        return False
    if _DARWIN_HOOKS_INSTALLED:
        return True
    try:
        import objc  # type: ignore
        from webview.platforms.cocoa import BrowserView  # type: ignore

        app_cls = getattr(BrowserView, "AppDelegate", None)
        if app_cls is None:
            return False

        def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, has_visible):
            if not has_visible and window is not None:
                try:
                    window.show()
                    window.restore()
                except Exception:
                    pass
            return True

        objc.classAddMethod(
            app_cls,
            b"applicationShouldHandleReopen:hasVisibleWindows:",
            applicationShouldHandleReopen_hasVisibleWindows_,
        )

        orig_term = getattr(app_cls, "applicationShouldTerminate_", None)

        def applicationShouldTerminate_(self, app):
            if callable(on_terminate):
                try:
                    on_terminate()
                except Exception:
                    pass
            if callable(orig_term):
                return orig_term(self, app)
            return True

        objc.classAddMethod(
            app_cls,
            b"applicationShouldTerminate:",
            applicationShouldTerminate_,
        )
        _DARWIN_HOOKS_INSTALLED = True
        return True
    except Exception:
        return False


def activate_existing_darwin_instance(bundle_id: str = "com.markday.desktop") -> bool:
    if sys.platform != "darwin":
        return False
    try:
        from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication  # type: ignore

        apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id)
        for app in apps or []:
            if int(app.processIdentifier()) != os.getpid():
                app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
                return True
    except Exception:
        pass
    return False
