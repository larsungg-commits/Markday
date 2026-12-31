# -*- mode: python ; coding: utf-8 -*-
import os
import tomllib
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

with open(os.path.join(ROOT, "pyproject.toml"), "rb") as _f:
    APP_VERSION = str(tomllib.load(_f)["project"]["version"])

ICNS_PATH = os.path.join(ROOT, "assets", "app_icon.icns")
BUNDLE_ICON = ICNS_PATH if os.path.isfile(ICNS_PATH) else None

datas = [
    (os.path.join(ROOT, "web", "index.html"), "web"),
    (os.path.join(ROOT, "web", "css", "themes.css"), os.path.join("web", "css")),
    (os.path.join(ROOT, "web", "css", "layout.css"), os.path.join("web", "css")),
    (os.path.join(ROOT, "web", "css", "components.css"), os.path.join("web", "css")),
    (os.path.join(ROOT, "web", "css", "tabs_bundle.css"), os.path.join("web", "css")),
    (os.path.join(ROOT, "web", "css", "animations.css"), os.path.join("web", "css")),
    (os.path.join(ROOT, "assets"), "assets"),
]

extra_datas = []
extra_bins = []
extra_imports = [
    "webview",
    "webview.platforms.cocoa",
    "objc",
    "Foundation",
    "AppKit",
    "Cocoa",
    "WebKit",
    "AVFoundation",
    "PyObjCTools",
    "PyObjCTools.AppHelper",
    "PIL",
    "PIL.Image",
    "PIL.ImageGrab",
    "PIL.WebPImagePlugin",
    "todoist_api_python",
    "httpx",
    "certifi",
    "bottle",
]

for pkg in ("webview", "certifi"):
    d, b, h = collect_all(pkg)
    extra_datas.extend(d)
    extra_bins.extend(b)
    extra_imports.extend(h)

a = Analysis(
    [os.path.join(ROOT, "desktop_app.py")],
    pathex=[ROOT],
    binaries=extra_bins,
    datas=datas + extra_datas,
    hiddenimports=extra_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "scipy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Markday",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

mcp_a = Analysis(
    [os.path.join(ROOT, "mcp_server.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=["todoist_api_python", "httpx", "certifi"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["webview", "pystray", "PIL", "tkinter", "matplotlib", "numpy", "pandas", "scipy"],
    noarchive=False,
)

mcp_pyz = PYZ(mcp_a.pure)

mcp_exe = EXE(
    mcp_pyz,
    mcp_a.scripts,
    [],
    exclude_binaries=True,
    name="MarkdayMCP",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    mcp_exe,
    mcp_a.binaries,
    mcp_a.datas,
    strip=False,
    upx=False,
    name="Markday",
)

app = BUNDLE(
    coll,
    name="Markday.app",
    icon=BUNDLE_ICON,
    bundle_identifier="com.markday.desktop",
    info_plist={
        "CFBundleName": "Markday",
        "CFBundleDisplayName": "Markday",
        "CFBundleIdentifier": "com.markday.desktop",
        "CFBundleVersion": APP_VERSION,
        "CFBundleShortVersionString": APP_VERSION,
        "LSMinimumSystemVersion": "12.0",
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": (
            "Markday uses the microphone when you activate the Voice AI Assistant "
            "to dictate tasks and tier-list entries."
        ),
        "NSAppleEventsUsageDescription": (
            "Markday uses Apple Events to open folders in Finder and manage desktop integrations."
        ),
    },
)
