# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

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
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "pythonnet",
    "clr_loader",
    "pystray",
    "pystray._win32",
    "PIL",
    "PIL.Image",
    "PIL.ImageGrab",
    "PIL.WebPImagePlugin",
    "win32gui",
    "win32process",
    "win32con",
    "win32api",
    "win32cred",
    "win32com",
    "win32com.shell",
    "win32com.propsys",
    "pythoncom",
    "pywintypes",
    "todoist_api_python",
    "httpx",
    "certifi",
    "bottle",
]

for pkg in ("webview", "pythonnet", "clr_loader", "certifi"):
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
    icon=os.path.join(ROOT, "assets", "app_icon.ico"),
    version=os.path.join(SPECPATH, "version_info.txt"),
)

mcp_a = Analysis(
    [os.path.join(ROOT, "mcp_server.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["webview", "pythonnet", "clr_loader", "pystray", "PIL", "tkinter", "matplotlib", "numpy", "pandas", "scipy"],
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
    icon=os.path.join(ROOT, "assets", "app_icon.ico"),
    version=os.path.join(SPECPATH, "version_info.txt"),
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
