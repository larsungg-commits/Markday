"""Stage 1 unit tests for Voice AI backend foundations (secrets, settings, recorder, Gemini client)."""
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import httpx
from services import gemini_client, secrets, settings_service, voice_recorder


class _FakeWin32Cred:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    def __init__(self, initial=None):
        self.store = dict(initial or {})

    def CredRead(self, target, cred_type, flags):
        if target not in self.store:
            raise RuntimeError("not found")
        return dict(self.store[target])

    def CredWrite(self, entry, flags):
        blob = entry["CredentialBlob"]
        if isinstance(blob, str):
            blob = blob.encode("utf-16-le")
        self.store[entry["TargetName"]] = {
            "Type": entry["Type"],
            "TargetName": entry["TargetName"],
            "UserName": entry.get("UserName", ""),
            "CredentialBlob": blob,
        }

    def CredDelete(self, target, cred_type, flags):
        if target not in self.store:
            raise RuntimeError("not found")
        del self.store[target]


class TestVoiceAIStage1(unittest.TestCase):
    def test_win32cred_isolates_multiple_secrets(self):
        fake = _FakeWin32Cred(
            {
                secrets._SERVICE_NAME: {
                    "Type": 1,
                    "TargetName": secrets._SERVICE_NAME,
                    "UserName": "todoist_api_token",
                    "CredentialBlob": "legacy-todoist-token".encode("utf-16-le"),
                }
            }
        )
        with patch.object(secrets, "_HAS_KEYRING", False), \
             patch.object(secrets.sys, "platform", "win32"), \
             patch.object(secrets, "_HAS_WIN32CRED", True), \
             patch.object(secrets, "_win32cred", fake, create=True), \
             patch.object(secrets, "get_config", return_value={}), \
             patch.object(secrets, "save_config", return_value=True):
            self.assertEqual(secrets.get_todoist_token(), "legacy-todoist-token")
            self.assertEqual(secrets.get_gemini_api_key(), "")

            self.assertTrue(secrets.set_secret("gemini_api_key", "AIzaFakeTestKey1234567890"))
            self.assertEqual(secrets.get_gemini_api_key(), "AIzaFakeTestKey1234567890")
            self.assertEqual(secrets.get_todoist_token(), "legacy-todoist-token")
            self.assertIn(f"{secrets._SERVICE_NAME}:gemini_api_key", fake.store)

            self.assertTrue(secrets.delete_secret("gemini_api_key"))
            self.assertEqual(secrets.get_gemini_api_key(), "")
            self.assertEqual(secrets.get_todoist_token(), "legacy-todoist-token")

    def test_settings_gemini_key_masking_and_model_normalization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as fh:
                json.dump({}, fh)
            mem_secrets = {}

            def fake_get_cfg():
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    return json.load(fh)

            def fake_save_cfg(data):
                with open(cfg_path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                return True

            with patch.object(settings_service, "get_config", side_effect=fake_get_cfg), \
                 patch.object(settings_service, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "CONFIG_PATH", cfg_path), \
                 patch.object(settings_service, "set_secret", side_effect=lambda k, v: mem_secrets.__setitem__(k, v) or True), \
                 patch.object(settings_service, "delete_secret", side_effect=lambda k: mem_secrets.pop(k, None) or True), \
                 patch.object(settings_service, "get_todoist_token", side_effect=lambda: mem_secrets.get("todoist_api_token", "")), \
                 patch.object(settings_service, "get_gemini_api_key", side_effect=lambda: mem_secrets.get("gemini_api_key", "")):
                res = settings_service.save_settings(
                    {"gemini_api_key": "AIzaSecret999999999999", "gemini_model": "models/gemini-3.5-flash"}
                )
                self.assertEqual(res["status"], "ok")
                raw = fake_get_cfg()
                self.assertNotIn("gemini_api_key", raw)
                self.assertEqual(raw["gemini_model"], "gemini-3.5-flash")

                view = settings_service.get_settings()
                self.assertEqual(view["gemini_api_key"], "")
                self.assertTrue(view["has_gemini_key"])
                self.assertEqual(view["gemini_model"], "gemini-3.5-flash")

                settings_service.save_settings({"gemini_model": "   ", "clear_gemini_api_key": True})
                view_after = settings_service.get_settings()
                self.assertFalse(view_after["has_gemini_key"])
                self.assertEqual(view_after["gemini_model"], settings_service.DEFAULT_GEMINI_MODEL)

    def test_gemini_client_audio_json_proxy_fallback_and_redaction(self):
        captured_requests = []

        class _FakeResponse:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self._payload = payload
                self.text = json.dumps(payload)

            def json(self):
                return self._payload

        class _FakeHttpxClient:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def request(self, method, url, headers=None, json=None, params=None):
                captured_requests.append((self.kwargs.get("proxy"), method, url, headers, json))
                if self.kwargs.get("proxy"):
                    raise httpx.ConnectError("proxy unreachable")
                return _FakeResponse(
                    200,
                    {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {"thought": True, "text": "thinking..."},
                                        {"text": '```json\n{"action": "add_task", "title": "Test"}\n```'},
                                    ]
                                }
                            }
                        ],
                        "usageMetadata": {"totalTokenCount": 42},
                    },
                )

        with patch.object(gemini_client, "get_config", return_value={"proxy": "", "gemini_model": ""}), \
             patch.object(gemini_client, "get_gemini_api_key", return_value="AIzaDummyKeyForUnitTest12345"), \
             patch.object(gemini_client.urllib.request, "getproxies", return_value={"https": "http://127.0.0.1:12334"}), \
             patch.object(gemini_client.httpx, "Client", _FakeHttpxClient):
            result = gemini_client.generate_json(
                "Add a task",
                audio_wav_bytes=b"RIFF1234WAVEfmt ",
            )

        self.assertEqual(result["data"], {"action": "add_task", "title": "Test"})
        self.assertEqual(result["transport"], "direct")
        self.assertEqual(result["model"], gemini_client.DEFAULT_GEMINI_MODEL)
        self.assertEqual(len(captured_requests), 2)
        self.assertEqual(captured_requests[0][0], "http://127.0.0.1:12334")
        self.assertIsNone(captured_requests[1][0])
        _, _, url, headers, body = captured_requests[1]
        self.assertNotIn("key=", url)
        self.assertEqual(headers["x-goog-api-key"], "AIzaDummyKeyForUnitTest12345")
        self.assertEqual(body["contents"][0]["parts"][1]["inline_data"]["mime_type"], "audio/wav")

        scrubbed = gemini_client._redact_secret("Failure with key AIzaDummyKeyForUnitTest12345 leaked")
        self.assertNotIn("AIzaDummyKeyForUnitTest12345", scrubbed)
        self.assertIn("[REDACTED]", scrubbed)

    def test_voice_recorder_thread_affinity_and_cleanup(self):
        thread_ids = []
        created_paths = []

        class _FakeWinmm:
            def mciSendStringW(self, cmd, buf, length, hwnd):
                thread_ids.append((cmd.split()[0], threading.get_ident()))
                if cmd.startswith("save "):
                    save_path = cmd.split('"', 2)[1]
                    created_paths.append(save_path)
                    with open(save_path, "wb") as fh:
                        fh.write(b"RIFF" + b"\x00" * 128)
                return 0

            def mciGetErrorStringW(self, err, buf, length):
                return 0

        rec = voice_recorder.VoiceRecorder(max_duration_sec=10.0)
        with patch.object(voice_recorder.sys, "platform", "win32"), \
             patch.object(voice_recorder, "_get_winmm", return_value=_FakeWinmm()):
            rec.start()
            self.assertTrue(rec.is_recording())
            with self.assertRaises(voice_recorder.VoiceRecorderError):
                rec.start()
            wav_bytes = rec.stop()
            self.assertFalse(rec.is_recording())
            self.assertGreaterEqual(len(wav_bytes), 132)

        self.assertGreaterEqual(len(thread_ids), 5)
        self.assertEqual(len({tid for _, tid in thread_ids}), 1)
        for path in created_paths:
            self.assertFalse(os.path.exists(path))

        with patch.object(voice_recorder.sys, "platform", "win32"), \
             patch.object(voice_recorder, "_get_winmm", return_value=None):
            with self.assertRaises(voice_recorder.VoiceRecorderError) as ctx:
                rec.start()
            self.assertEqual(ctx.exception.code, "unsupported_platform")


if __name__ == "__main__":
    unittest.main()
