"""Stage C unit tests for cross-platform OS isolation (Windows + macOS/darwin readiness)."""
import json
import os
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.app_bridge import AppBridge  # noqa: E402
from services import platform as platform_svc, secrets, settings_service  # noqa: E402
from services.platform import _posix  # noqa: E402


class TestPlatformStageC(unittest.TestCase):
    def test_platform_router_switches_win32_and_darwin_helpers(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            assets = os.path.join(tmpdir, "assets")
            os.makedirs(assets, exist_ok=True)
            ico_path = os.path.join(assets, "app_icon.ico")
            icns_path = os.path.join(assets, "app_icon.icns")
            png_path = os.path.join(assets, "app_icon.png")
            for p in (ico_path, icns_path, png_path):
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write("x")

            with patch.object(platform_svc.sys, "platform", "darwin"), \
                 patch.object(_posix.sys, "platform", "darwin"):
                self.assertEqual(platform_svc.get_webview_gui(), "cocoa")
                self.assertEqual(platform_svc.mcp_binary_name(), "MarkdayMCP")
                self.assertEqual(os.path.normpath(platform_svc.get_window_icon_path(tmpdir)), os.path.normpath(icns_path))
                app_dir = platform_svc.get_app_support_dir("Markday")
                self.assertTrue(app_dir.replace("\\", "/").endswith("Library/Application Support/Markday"))

            with patch.object(platform_svc.sys, "platform", "win32"), \
                 patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(tmpdir, "LocalApp")}):
                self.assertEqual(platform_svc.get_webview_gui(), "edgechromium")
                self.assertEqual(platform_svc.mcp_binary_name(), "MarkdayMCP.exe")
                self.assertEqual(os.path.normpath(platform_svc.get_window_icon_path(tmpdir)), os.path.normpath(ico_path))
                self.assertEqual(
                    os.path.normpath(platform_svc.get_app_support_dir("Markday")),
                    os.path.normpath(os.path.join(tmpdir, "LocalApp", "Markday")),
                )

    def test_darwin_reveal_and_open_folder_dispatch_open(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sample_file = os.path.join(tmpdir, "tasks.md")
            with open(sample_file, "w", encoding="utf-8") as fh:
                fh.write("- [ ] test\n")

            spawned = []
            with patch.object(platform_svc.sys, "platform", "darwin"), \
                 patch.object(_posix.sys, "platform", "darwin"), \
                 patch.object(_posix.subprocess, "Popen", side_effect=lambda cmd: spawned.append(cmd)):
                self.assertTrue(platform_svc.reveal_in_file_manager(sample_file))
                self.assertTrue(platform_svc.open_folder(tmpdir))

            self.assertEqual(spawned[0], ["open", "-R", os.path.normpath(sample_file)])
            self.assertEqual(spawned[1], ["open", os.path.normpath(tmpdir)])

    def test_darwin_keychain_read_write_delete_via_security_cli(self):
        calls = []
        mem_store = {}

        def fake_run(argv, **kwargs):
            calls.append((argv, kwargs.get("input", "")))
            if argv[0] == "security" and argv[1] == "-i":
                stdin_cmd = kwargs.get("input", "")
                if '-a "gemini_api_key"' in stdin_cmd and '-w "AIzaMacSecret99"' in stdin_cmd:
                    mem_store["gemini_api_key"] = "AIzaMacSecret99"
                return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            if argv[:2] == ["security", "find-generic-password"]:
                acct = argv[argv.index("-a") + 1]
                val = mem_store.get(acct, "")
                return type("R", (), {"returncode": 0 if val else 44, "stdout": f"{val}\n" if val else "", "stderr": ""})()
            if argv[:2] == ["security", "delete-generic-password"]:
                acct = argv[argv.index("-a") + 1]
                mem_store.pop(acct, None)
                return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            return type("R", (), {"returncode": 1, "stdout": "", "stderr": ""})()

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as fh:
                json.dump({}, fh)

            def fake_get_cfg():
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    return json.load(fh)

            def fake_save_cfg(data):
                with open(cfg_path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                return True

            with patch.object(secrets, "_HAS_KEYRING", False), \
                 patch.object(secrets, "_HAS_WIN32CRED", False), \
                 patch.object(secrets.sys, "platform", "darwin"), \
                 patch.object(_posix.sys, "platform", "darwin"), \
                 patch.object(_posix.subprocess, "run", side_effect=fake_run), \
                 patch.object(secrets, "get_config", side_effect=fake_get_cfg), \
                 patch.object(secrets, "save_config", side_effect=fake_save_cfg):
                self.assertFalse(_posix.write_darwin_keychain("Markday", "k", "bad\nline"))
                self.assertTrue(secrets.set_secret("gemini_api_key", "AIzaMacSecret99"))
                # Verify secret was sent over security -i stdin, never exposed in CLI argv
                write_call = next(c for c in calls if c[0] == ["security", "-i"])
                self.assertNotIn("AIzaMacSecret99", " ".join(write_call[0]))
                self.assertEqual(secrets.get_secret("gemini_api_key"), "AIzaMacSecret99")
                self.assertEqual(fake_get_cfg(), {})

                self.assertTrue(secrets.delete_secret("gemini_api_key"))
                self.assertEqual(secrets.get_secret("gemini_api_key"), "")

    def test_darwin_launch_agent_autostart_plist_roundtrip(self):
        with tempfile.TemporaryDirectory() as fake_home, tempfile.TemporaryDirectory() as fake_base:
            venv_bin = os.path.join(fake_base, ".venv", "bin")
            os.makedirs(venv_bin, exist_ok=True)
            py3 = os.path.join(venv_bin, "python3")
            with open(py3, "w", encoding="utf-8") as fh:
                fh.write("")

            with patch.object(platform_svc.sys, "platform", "darwin"), \
                 patch.object(_posix.sys, "platform", "darwin"), \
                 patch.object(_posix.os.path, "expanduser", side_effect=lambda p: p.replace("~", fake_home)):
                self.assertFalse(platform_svc.is_autostart_enabled())
                res = platform_svc.set_autostart_enabled(
                    True,
                    base_dir=fake_base,
                    is_frozen=False,
                    executable="/usr/bin/python3",
                    entrypoint="desktop_app.py",
                )
                self.assertTrue(res)
                self.assertTrue(platform_svc.is_autostart_enabled())

                plist_path = _posix.launch_agent_path()
                self.assertTrue(os.path.isfile(plist_path))
                with open(plist_path, "rb") as fh:
                    parsed = plistlib.load(fh)
                self.assertEqual(parsed["Label"], "com.markday.desktop")
                self.assertTrue(parsed["RunAtLoad"])
                self.assertEqual(os.path.normpath(parsed["ProgramArguments"][0]), os.path.normpath(py3))
                self.assertTrue(parsed["ProgramArguments"][1].endswith("desktop_app.py"))

                res_off = platform_svc.set_autostart_enabled(
                    False,
                    base_dir=fake_base,
                    is_frozen=False,
                    executable="/usr/bin/python3",
                )
                self.assertFalse(res_off)
                self.assertFalse(os.path.isfile(plist_path))

    def test_darwin_language_detection_mcp_binary_and_ai_mic_flag(self):
        def fake_defaults(argv, **kwargs):
            return type("R", (), {"returncode": 0, "stdout": '(\n    "ru-RU",\n    "en-RU"\n)\n'})()

        with patch.object(platform_svc.sys, "platform", "darwin"), \
             patch.object(_posix.sys, "platform", "darwin"), \
             patch.object(_posix.subprocess, "run", side_effect=fake_defaults):
            self.assertEqual(settings_service.detect_system_language(), "ru")

        with patch.object(platform_svc.sys, "platform", "darwin"), \
             patch.object(settings_service.sys, "frozen", True, create=True), \
             patch.object(settings_service.sys, "executable", "/Applications/Markday.app/Contents/MacOS/Markday"):
            cfg = settings_service.get_mcp_config()
            self.assertEqual(cfg["mode"], "frozen")
            self.assertTrue(cfg["command"].endswith("MarkdayMCP"))
            self.assertFalse(cfg["command"].endswith(".exe"))

        with patch("core.bridges.ai_bridge.list_input_devices", return_value=[]):
            st = AppBridge().get_ai_status()
            self.assertTrue(st["mic_supported"])


if __name__ == "__main__":
    unittest.main()
