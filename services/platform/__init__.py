"""Cross-platform OS adapter routing Windows, macOS (darwin), and POSIX helpers."""
from __future__ import annotations

import sys

from services.platform import _posix, _win32


def _impl():
    return _win32 if sys.platform == "win32" else _posix


def is_windows() -> bool:
    return sys.platform == "win32"


def is_macos() -> bool:
    return sys.platform == "darwin"


def get_app_support_dir(app_name: str = "Markday") -> str:
    return _impl().get_app_support_dir(app_name)


def detect_os_language() -> str:
    return _impl().detect_os_language()


def reveal_in_file_manager(path: str) -> bool:
    return _impl().reveal_in_file_manager(path)


def open_folder(path: str) -> bool:
    return _impl().open_folder(path)


def get_venv_python(base_dir: str, current_exe: str = "", prefer_windowless: bool = True) -> str:
    return _impl().get_venv_python(base_dir, current_exe, prefer_windowless=prefer_windowless)


def is_autostart_enabled(names: tuple[str, ...] = ()) -> bool:
    return _impl().is_autostart_enabled(names)


def set_autostart_enabled(
    enabled: bool,
    *,
    names: tuple[str, ...] = (),
    base_dir: str,
    is_frozen: bool,
    executable: str,
    entrypoint: str = "desktop_app.py",
) -> bool | None:
    return _impl().set_autostart_enabled(
        enabled,
        names=names,
        base_dir=base_dir,
        is_frozen=is_frozen,
        executable=executable,
        entrypoint=entrypoint,
    )


def get_primary_screen_size() -> tuple[int, int]:
    return _impl().get_primary_screen_size()


def get_webview_gui() -> str | None:
    return _impl().get_webview_gui()


def get_window_icon_path(resource_dir: str) -> str | None:
    return _impl().get_window_icon_path(resource_dir)


def apply_webview_zoom(window, scale_mode: str = "auto") -> dict:
    return _impl().apply_webview_zoom(window, scale_mode)


def mcp_binary_name() -> str:
    return "MarkdayMCP.exe" if sys.platform == "win32" else "MarkdayMCP"
