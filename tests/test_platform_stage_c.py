"""Stage C & D unit tests for cross-platform OS isolation (Windows + macOS/darwin readiness)."""
import io
import json
import os
import plistlib
import sys
import tempfile
import types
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

    def test_atomic_io_frozen_darwin_uses_app_support_dir(self):
        from core import atomic_io

        with tempfile.TemporaryDirectory() as tmpdir:
            expected_dir = os.path.join(tmpdir, "Library", "Application Support", "Markday")
            with patch.object(atomic_io.sys, "frozen", True, create=True), \
                 patch.object(atomic_io.sys, "platform", "darwin"), \
                 patch.object(atomic_io.sys, "executable", "/Applications/Markday.app/Contents/MacOS/Markday"), \
                 patch.object(platform_svc, "get_app_support_dir", return_value=expected_dir):
                resolved = atomic_io.get_user_base_dir()
                self.assertEqual(resolved, expected_dir)
                self.assertTrue(os.path.isdir(expected_dir))

    def test_posix_apply_webview_zoom_sets_wkwebview_page_zoom(self):
        calls = []

        class FakeWebView:
            def setPageZoom_(self, value):
                calls.append(float(value))

        class FakeNative:
            webview = FakeWebView()

        class FakeWindow:
            native = FakeNative()
            width = 1650
            height = 900

        fake_app_helper = types.SimpleNamespace(callAfter=lambda fn, arg: fn(arg))
        fake_pyobjc_tools = types.SimpleNamespace(AppHelper=fake_app_helper)

        with patch.object(_posix.sys, "platform", "darwin"), \
             patch.dict(sys.modules, {"PyObjCTools": fake_pyobjc_tools, "PyObjCTools.AppHelper": fake_app_helper}):
            res_auto = _posix.apply_webview_zoom(FakeWindow(), "auto")
            self.assertTrue(res_auto["applied"])
            self.assertAlmostEqual(res_auto["scale"], 1.12, places=2)

            res_clamped = _posix.apply_webview_zoom(FakeWindow(), "9.9")
            self.assertTrue(res_clamped["applied"])
            self.assertAlmostEqual(res_clamped["scale"], 1.35, places=2)

        self.assertEqual([round(x, 2) for x in calls], [1.12, 1.35])

    def test_desktop_app_darwin_tray_noop_and_closing_hooks(self):
        import desktop_app

        with patch.object(desktop_app.sys, "platform", "darwin"):
            # Must return immediately without trying to create AppKit pystray thread
            desktop_app.create_system_tray(object(), object())
            self.assertIsNone(desktop_app._global_tray_icon)

        prev_term = desktop_app._darwin_terminating
        try:
            desktop_app._darwin_terminating = False
            desktop_app._mark_darwin_terminating()
            self.assertTrue(desktop_app._darwin_terminating)
        finally:
            desktop_app._darwin_terminating = prev_term

        with patch.object(_posix.sys, "platform", "win32"):
            self.assertFalse(_posix.install_darwin_app_hooks(object()))

    def test_voice_recorder_darwin_avfoundation_and_mic_denied(self):
        from core.bridges.ai_bridge import _localize_recorder_error
        from services import voice_recorder

        class FakeDev:
            def __init__(self, name):
                self._name = name

            def localizedName(self):
                return self._name

        class FakeRecorder:
            def __init__(self, url_str):
                self._url = url_str
                self._active = False

            def prepareToRecord(self):
                return True

            def recordForDuration_(self, _sec):
                self._active = True
                with open(self._url, "wb") as fh:
                    fh.write(b"RIFF" + (b"\x01" * 200))
                return True

            def isRecording(self):
                return self._active

            def stop(self):
                self._active = False

        class FakeAVRecorderAlloc:
            @staticmethod
            def alloc():
                class InitProxy:
                    @staticmethod
                    def initWithURL_settings_error_(url, _settings, _err):
                        return FakeRecorder(url), None
                return InitProxy()

        auth_state = {"status": 3}

        class FakeAVCaptureDevice:
            @staticmethod
            def devicesWithMediaType_(_mt):
                return [FakeDev("MacBook Pro Microphone"), FakeDev("BlackHole 2ch")]

            @staticmethod
            def authorizationStatusForMediaType_(_mt):
                return auth_state["status"]

        fake_avf = types.SimpleNamespace(
            AVMediaTypeAudio="soun",
            AVCaptureDevice=FakeAVCaptureDevice,
            AVAudioRecorder=FakeAVRecorderAlloc,
            AVFormatIDKey="AVFormatIDKey",
            AVSampleRateKey="AVSampleRateKey",
            AVNumberOfChannelsKey="AVNumberOfChannelsKey",
            AVLinearPCMBitDepthKey="AVLinearPCMBitDepthKey",
            AVLinearPCMIsFloatKey="AVLinearPCMIsFloatKey",
            AVLinearPCMIsBigEndianKey="AVLinearPCMIsBigEndianKey",
        )
        fake_foundation = types.SimpleNamespace(
            NSURL=types.SimpleNamespace(fileURLWithPath_=lambda p: p)
        )

        with patch.object(voice_recorder.sys, "platform", "darwin"), \
             patch.object(voice_recorder, "_get_darwin_avfoundation", return_value=(fake_avf, fake_foundation)):
            devs = voice_recorder.list_input_devices()
            self.assertEqual(len(devs), 2)
            self.assertFalse(devs[0]["is_virtual"])
            self.assertTrue(devs[1]["is_virtual"])

            rec = voice_recorder.VoiceRecorder(max_duration_sec=15.0)
            auth_state["status"] = 2
            with self.assertRaises(voice_recorder.VoiceRecorderError) as denied_ctx:
                rec.start()
            self.assertEqual(denied_ctx.exception.code, "mic_denied")
            self.assertIn("Privacy & Security", _localize_recorder_error(denied_ctx.exception, "en"))
            self.assertIn("Системных настройках", _localize_recorder_error(denied_ctx.exception, "ru"))

            auth_state["status"] = 3
            rec.start(max_duration_sec=10.0)
            self.assertTrue(rec.is_recording())
            tmp_path = rec._darwin_path
            wav = rec.stop()
            self.assertGreaterEqual(len(wav), voice_recorder.MIN_AUDIO_BYTES)
            self.assertFalse(rec.is_recording())
            self.assertFalse(os.path.exists(tmp_path))

            with self.assertRaises(voice_recorder.VoiceRecorderError) as idle_ctx:
                rec.stop()
            self.assertEqual(idle_ctx.exception.code, "not_recording")

    def test_darwin_clipboard_paste_reads_nspasteboard_png(self):
        from PIL import Image
        from core import tierlist_assets

        img_buf = io.BytesIO()
        Image.new("RGB", (32, 32), color=(120, 45, 210)).save(img_buf, format="PNG")
        png_bytes = img_buf.getvalue()

        class FakePasteboard:
            @staticmethod
            def generalPasteboard():
                class PB:
                    @staticmethod
                    def dataForType_(ptype):
                        return png_bytes if ptype == "public.png" else None

                    @staticmethod
                    def propertyListForType_(_ptype):
                        return None
                return PB()

        fake_appkit = types.SimpleNamespace(NSPasteboard=FakePasteboard)
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(sys, "platform", "darwin"), \
             patch.dict(sys.modules, {"AppKit": fake_appkit}):
            res = tierlist_assets.grab_clipboard_image(tmpdir, "movies", "Test Mac Poster")
            self.assertEqual(res.get("status"), "ok")
            self.assertTrue(res.get("image", "").startswith(".assets/"))
            rel = res["image"].replace("/", os.sep)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, rel)))

    def test_macos_release_packaging_files_and_workflows_exist(self):
        spec_path = os.path.join(BASE_DIR, "release", "scripts", "markday_macos.spec")
        sh_path = os.path.join(BASE_DIR, "release", "scripts", "build_macos.sh")
        ci_path = os.path.join(BASE_DIR, ".github", "workflows", "ci.yml")
        rel_path = os.path.join(BASE_DIR, ".github", "workflows", "release.yml")

        for p in (spec_path, sh_path, ci_path, rel_path):
            self.assertTrue(os.path.isfile(p), f"Missing macOS release file: {p}")

        with open(spec_path, "r", encoding="utf-8") as fh:
            spec_txt = fh.read()
        for token in ("BUNDLE(", "Markday.app", "MarkdayMCP", "com.markday.desktop", "NSMicrophoneUsageDescription"):
            self.assertIn(token, spec_txt)

        with open(sh_path, "rb") as fh:
            sh_raw = fh.read()
        self.assertNotIn(b"\r\n", sh_raw, "build_macos.sh must use LF line endings")
        sh_txt = sh_raw.decode("utf-8")
        for token in ("iconutil -c icns", "codesign --force --deep --sign -", "hdiutil create", "Markday_macOS_"):
            self.assertIn(token, sh_txt)

        with open(ci_path, "r", encoding="utf-8") as fh:
            ci_txt = fh.read()
        self.assertIn("macos-latest", ci_txt)

        with open(rel_path, "r", encoding="utf-8") as fh:
            rel_txt = fh.read()
        self.assertIn("macos-latest", rel_txt)
        self.assertIn("macos-15-intel", rel_txt)
        self.assertIn("Markday_macOS_${{ matrix.arch }}.dmg", rel_txt)


if __name__ == "__main__":
    unittest.main()
