"""Stage B unit & integration tests for Web/WAV audio processing, mic filtering, and AI Undo."""
from array import array
import base64
from datetime import date
import io
import json
import math
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import mcp_server  # noqa: E402
from core import ai_assistant, media_store, tierlist_store  # noqa: E402
from core.app_bridge import AppBridge  # noqa: E402
from core.bridges.tasks import archive as tasks_archive, crud as tasks_crud  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import audio_processing, settings_service, storage as cfg_storage, voice_recorder  # noqa: E402


def _make_pcm_wav(samples_by_segment: list[tuple[int, int, float]], channels: int = 1, rate: int = 16000) -> bytes:
    """Builds a 16-bit PCM WAV from (count_frames, amplitude, freq_hz) segments."""
    pcm = array("h")
    sample_idx = 0
    for count, amp, freq in samples_by_segment:
        for _ in range(count):
            val = int(amp * math.sin(2.0 * math.pi * freq * (sample_idx / float(rate)))) if freq > 0 else amp
            val = max(-32768, min(32767, val))
            for _ in range(channels):
                pcm.append(val)
            sample_idx += 1
    if sys.byteorder == "big":
        pcm.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


class _IsolatedStageBEnv:
    def __init__(self, tmpdir: str, seed_date: date = date(2026, 12, 30)):
        self.tmpdir = tmpdir
        self.seed_date = seed_date

    def __enter__(self):
        ensure_onboarding_seed(self.tmpdir, today=self.seed_date, lang="ru")
        self.orig = (
            cfg_storage.BASE_DIR,
            cfg_storage.DATA_DIR,
            cfg_storage.CONFIG_PATH,
            tasks_storage.TASKS_FILE,
            tasks_storage.RECURRING_TASKS_FILE,
            tasks_storage.ARCHIVE_FILE,
            tasks_storage.TASKS_JSON_FILE,
            tasks_storage.CACHE_FILE,
            media_store.MEDIA_DIR,
            media_store.MEDIA_ACTIVE_FILE,
            media_store.MEDIA_ARCHIVE_FILE,
        )
        mcp_server.configure_base_dir(self.tmpdir)
        tasks_storage.invalidate_tasks_file_cache(reset_config=True)
        tierlist_store.invalidate_tierlist_cache(reset_config=True)
        media_store.invalidate_media_cache(reset_config=True)
        return self

    def __exit__(self, *args):
        (
            cfg_storage.BASE_DIR,
            cfg_storage.DATA_DIR,
            cfg_storage.CONFIG_PATH,
            tasks_storage.TASKS_FILE,
            tasks_storage.RECURRING_TASKS_FILE,
            tasks_storage.ARCHIVE_FILE,
            tasks_storage.TASKS_JSON_FILE,
            tasks_storage.CACHE_FILE,
            media_store.MEDIA_DIR,
            media_store.MEDIA_ACTIVE_FILE,
            media_store.MEDIA_ARCHIVE_FILE,
        ) = self.orig
        tasks_storage.invalidate_tasks_file_cache(reset_config=True)
        tierlist_store.invalidate_tierlist_cache(reset_config=True)
        media_store.invalidate_media_cache(reset_config=True)


class TestVoiceAudioStageB(unittest.TestCase):
    def test_trim_and_normalize_wav_rejects_silence_and_too_quiet_clip(self):
        _, st_empty = audio_processing.trim_and_normalize_wav(b"")
        self.assertTrue(st_empty["is_silent"])
        self.assertTrue(st_empty["is_too_quiet"])

        zero_wav = _make_pcm_wav([(8000, 0, 0.0)])
        _, st_zero = audio_processing.trim_and_normalize_wav(zero_wav)
        self.assertTrue(st_zero["is_silent"])
        self.assertTrue(st_zero["is_too_quiet"])

        hiss_wav = _make_pcm_wav([(8000, 35, 300.0)])
        _, st_hiss = audio_processing.trim_and_normalize_wav(hiss_wav)
        self.assertFalse(st_hiss["is_silent"])
        self.assertTrue(st_hiss["is_too_quiet"])

    def test_trim_and_normalize_wav_removes_f9_click_trims_silence_boosts_quiet_and_downmixes_stereo(self):
        # 40ms loud F9 transient + 500ms silence + 600ms quiet speech (amp 900) + 700ms trailing silence
        wav_stereo = _make_pcm_wav(
            [
                (640, 18000, 0.0),
                (8000, 0, 0.0),
                (9600, 900, 440.0),
                (11200, 0, 0.0),
            ],
            channels=2,
            rate=16000,
        )
        out_wav, stats = audio_processing.trim_and_normalize_wav(wav_stereo)
        self.assertFalse(stats["is_silent"])
        self.assertFalse(stats["is_too_quiet"])
        self.assertLess(stats["trimmed_duration_sec"], stats["duration_sec"])
        self.assertGreater(stats["gain_applied"], 2.0)

        with wave.open(io.BytesIO(out_wav), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 16000)
            out_pcm = array("h")
            out_pcm.frombytes(wf.readframes(wf.getnframes()))
        self.assertEqual(stats["gain_applied"], 14.0)
        self.assertGreater(max(abs(s) for s in out_pcm), 11000)

    def test_voice_recorder_lists_devices_and_deprioritizes_virtual_mic(self):
        names = ["Микрофон (Iriun Webcam)", "Микрофон (2- Realtek(R) Audio)"]

        class _FakeWinmm:
            @staticmethod
            def waveInGetNumDevs():
                return len(names)

            @staticmethod
            def waveInGetDevCapsW(idx, caps_ptr, _cb):
                caps_ptr._obj.szPname = names[idx]
                return 0

        with patch.object(voice_recorder.sys, "platform", "win32"), \
             patch.object(voice_recorder, "_get_winmm", return_value=_FakeWinmm()):
            devs = voice_recorder.list_input_devices()
            self.assertEqual(len(devs), 2)
            self.assertTrue(devs[0]["is_virtual"])
            self.assertFalse(devs[1]["is_virtual"])
            self.assertEqual(voice_recorder._resolve_wavein_device_index(""), 1)
            self.assertEqual(voice_recorder._resolve_wavein_device_index("Realtek"), 1)
            self.assertEqual(voice_recorder._resolve_wavein_device_index("Iriun"), 0)

    def test_ai_assistant_rejects_quiet_wav_without_network_call(self):
        quiet_wav = _make_pcm_wav([(8000, 15, 220.0)])
        with patch("services.gemini_client.generate_json", side_effect=AssertionError("LLM must not be called on silent clip")):
            res = ai_assistant.plan_from_input(audio_wav_bytes=quiet_wav, language="ru")
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["code"], "silent_audio")

    def test_plan_ai_audio_wav_and_transactional_undo_restores_tasks_and_media(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedStageBEnv(tmpdir):
            tasks_crud.add_task("Купить лекарство", sphere="Быт", due="2026-12-30", priority=2, task_time="18:00")
            tasks_crud.add_task("Погладить рубашку", sphere="Быт", due="2026-12-30")
            media_store.add_media_item("movies", {"title": "Матрица", "status": "planned", "note": "посмотреть"})

            all_tasks = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            med_id = next(t["id"] for t in all_tasks if "лекарство" in t["title"].lower())
            shirt_id = next(t["id"] for t in all_tasks if "рубашку" in t["title"].lower())

            audible_wav = _make_pcm_wav([(9600, 1200, 440.0)])
            wav_b64 = base64.b64encode(audible_wav).decode("ascii")

            llm_payload = {
                "data": {
                    "transcript": "Запиши стоматолога на 31 декабря, лекарство на 2 января в 10:30, рубашку закрой, добавь Бегущий по лезвию 2049 в фильмы и поставь Матрице 9.2",
                    "mode": "confirm",
                    "summary": "Выполню 5 действий",
                    "actions": [
                        {"type": "add_task", "title": "Записаться к стоматологу", "sphere": "Здоровье", "due": "2026-12-31"},
                        {"type": "reschedule_task", "task_id_or_title": med_id, "due": "2027-01-02", "task_time": "10:30"},
                        {"type": "complete_task", "task_id_or_title": shirt_id},
                        {"type": "add_media", "category": "movies", "title": "Бегущий по лезвию 2049", "status": "planned"},
                        {"type": "update_media_progress", "category": "movies", "title": "Матрица", "status": "completed", "rating": 9.2},
                    ],
                },
                "model": "gemini-3.5-flash-lite",
                "usage": {},
            }

            api = AppBridge()
            bad = api.plan_ai_audio_wav("!!!invalid-base64!!!", "ru")
            self.assertEqual(bad["code"], "invalid_audio")

            with patch("services.gemini_client.generate_json", return_value=llm_payload):
                plan = api.plan_ai_audio_wav(wav_b64, "ru")

            self.assertEqual(plan["status"], "ok")
            self.assertEqual(plan["mode"], "confirm")
            self.assertGreater(plan["audio_stats"]["gain_applied"], 2.0)

            confirmed = api.confirm_ai_actions(plan["plan_id"])
            self.assertEqual(confirmed["status"], "ok")
            self.assertEqual(confirmed["applied_count"], 5)
            undo_id = confirmed.get("undo_id", "")
            self.assertTrue(undo_id)

            post_tasks = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            self.assertTrue(any(t["title"] == "Записаться к стоматологу" for t in post_tasks))
            self.assertFalse(any(t["id"] == shirt_id for t in post_tasks))
            moved_med = next(t for t in post_tasks if t["id"] == med_id)
            self.assertEqual(moved_med["due_iso"], "2027-01-02")
            self.assertEqual(moved_med["time"], "10:30")

            movies_after = [m for m in media_store.load_all_media() if m["category"] == "movies"]
            self.assertTrue(any(m["title"] == "Бегущий по лезвию 2049" for m in movies_after))
            matrix_after = next(m for m in movies_after if m["title"] == "Матрица")
            self.assertEqual(matrix_after["status"], "completed")
            self.assertAlmostEqual(float(matrix_after["rating"]), 9.2, places=1)

            # Now revert atomically via Undo
            reverted = api.undo_ai_actions(undo_id)
            self.assertEqual(reverted["status"], "ok")
            self.assertEqual(reverted["reverted_count"], 5)

            restored_tasks = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            self.assertFalse(any(t["title"] == "Записаться к стоматологу" for t in restored_tasks))
            self.assertTrue(
                any(t["title"] == "Погладить рубашку" and t["due_iso"] == "2026-12-30" for t in restored_tasks)
            )
            med_restored = next(t for t in restored_tasks if t["id"] == med_id)
            self.assertEqual(med_restored["due_iso"], "2026-12-30")
            self.assertEqual(med_restored["time"], "18:00")

            movies_restored = [m for m in media_store.load_all_media() if m["category"] == "movies"]
            self.assertFalse(any(m["title"] == "Бегущий по лезвию 2049" for m in movies_restored))
            matrix_restored = next(m for m in movies_restored if m["title"] == "Матрица")
            self.assertEqual(matrix_restored["status"], "planned")
            self.assertIsNone(matrix_restored["rating"])
            self.assertEqual(matrix_restored["note"], "посмотреть")

            # Undo cannot be replayed twice
            replay = api.undo_ai_actions(undo_id)
            self.assertEqual(replay["status"], "error")
            self.assertEqual(replay["code"], "undo_expired")

    def test_settings_persists_ai_mic_and_vad_and_ai_status_exposes_them(self):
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

            with patch.object(settings_service, "get_config", side_effect=fake_get_cfg), \
                 patch.object(settings_service, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "CONFIG_PATH", cfg_path), \
                 patch.object(settings_service, "get_todoist_token", return_value=""), \
                 patch.object(settings_service, "get_gemini_api_key", return_value=""), \
                 patch.object(settings_service, "set_secret", return_value=True), \
                 patch.object(settings_service, "delete_secret", return_value=True), \
                 patch("core.bridges.ai_bridge.list_input_devices", return_value=[{"index": 0, "name": "Realtek Audio", "is_virtual": False}]):
                res = settings_service.save_settings({"ai_mic_label": "Realtek Audio", "ai_vad_enabled": False})
                self.assertEqual(res["status"], "ok")
                cfg = settings_service.get_settings()
                self.assertEqual(cfg["ai_mic_label"], "Realtek Audio")
                self.assertFalse(cfg["ai_vad_enabled"])

                st = AppBridge().get_ai_status()
                self.assertEqual(st["ai_mic_label"], "Realtek Audio")
                self.assertFalse(st["ai_vad_enabled"])
                self.assertEqual(st["input_devices"][0]["name"], "Realtek Audio")


if __name__ == "__main__":
    unittest.main()
