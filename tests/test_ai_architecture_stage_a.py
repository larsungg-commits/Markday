"""Stage A tests for HTTP keep-alive pool, multi-provider abstraction, compact context, and phonetic matching."""
from datetime import date
import copy
import json
import os
import sys
import unittest
from unittest.mock import patch

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import httpx  # noqa: E402
from core import ai_assistant  # noqa: E402
from core.ai import context as ai_context, matcher as ai_matcher, preview as ai_preview  # noqa: E402
from services import http_transport  # noqa: E402
from services.ai_providers import GeminiProvider, OpenAICompatProvider, ProviderError, get_provider, redact_secret  # noqa: E402


class TestAIArchitectureStageA(unittest.TestCase):
    def tearDown(self):
        http_transport.invalidate_http_pools()

    def test_http_transport_pool_reuses_client_and_evicts_stale(self):
        created = []

        class _FakePooledClient:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.is_closed = False
                self.calls = 0
                created.append(self)

            def request(self, method, url, **kwargs):
                self.calls += 1
                if len(created) == 1 and self.calls == 2:
                    raise httpx.RemoteProtocolError("stale keepalive")
                return httpx.Response(200, json={"ok": True})

            def close(self):
                self.is_closed = True

        with patch.dict(os.environ, {}, clear=True), \
             patch.object(http_transport, "_REAL_HTTPX_CLIENT", _FakePooledClient), \
             patch.object(http_transport.httpx, "Client", _FakePooledClient), \
             patch.object(http_transport, "get_config", return_value={"proxy": ""}), \
             patch.object(http_transport.urllib.request, "getproxies", return_value={}):
            r1, m1 = http_transport.request_with_fallback("GET", "https://example.com")
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(m1, "direct")
            self.assertEqual(len(created), 1)

            # Second request triggers stale RemoteProtocolError on first pooled client,
            # evicts & replaces it transparently, then third request reuses the healthy second client.
            r2, _ = http_transport.request_with_fallback("GET", "https://example.com")
            self.assertEqual(r2.status_code, 200)
            self.assertTrue(created[0].is_closed)
            self.assertEqual(len(created), 2)

            r3, _ = http_transport.request_with_fallback("GET", "https://example.com")
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(len(created), 2)
            self.assertEqual(created[1].calls, 2)

            http_transport.invalidate_http_pools()
            self.assertTrue(created[1].is_closed)

    def test_openai_compat_provider_stt_and_json_and_redaction(self):
        seen_reqs = []

        class _FakeClient:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def request(self, method, url, **kwargs):
                seen_reqs.append((method, url, kwargs))
                if url.endswith("/audio/transcriptions"):
                    return httpx.Response(200, json={"text": "Создай задачу купить хлеб"})
                if url.endswith("/chat/completions"):
                    return httpx.Response(
                        200,
                        json={
                            "choices": [{"message": {"content": '{"mode":"confirm","actions":[{"type":"add_task","title":"Купить хлеб"}]}'}}],
                            "usage": {"total_tokens": 55},
                        },
                    )
                if url.endswith("/models"):
                    return httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}]})
                return httpx.Response(404, text="not found")

        provider = OpenAICompatProvider(
            base_url="https://api.groq.com/openai/v1",
            default_model="llama-3.3-70b-versatile",
            stt_model="whisper-large-v3-turbo",
            get_config_fn=lambda: {"proxy": ""},
            get_key_fn=lambda: "gsk_FakeGroqKeySecret123456",
            getproxies_fn=lambda: {},
            client_cls=_FakeClient,
        )
        conn = provider.test_connection()
        self.assertEqual(conn["status"], "ok")
        self.assertTrue(conn["model_available"])

        res = provider.generate_json("Plan this", audio_wav_bytes=b"RIFF1234WAVE")
        self.assertEqual(res["provider"], "openai_compat")
        self.assertEqual(res["data"]["transcript"], "Создай задачу купить хлеб")
        self.assertEqual(seen_reqs[1][1], "https://api.groq.com/openai/v1/audio/transcriptions")
        self.assertEqual(seen_reqs[2][1], "https://api.groq.com/openai/v1/chat/completions")

        self.assertNotIn("gsk_FakeGroqKeySecret123456", redact_secret("Error gsk_FakeGroqKeySecret123456"))
        self.assertNotIn("sk-MyOpenAISecretKey999", redact_secret("Error sk-MyOpenAISecretKey999"))
        with patch("services.ai_providers.get_config", return_value={"ai_provider": "groq"}):
            self.assertIsInstance(get_provider(), OpenAICompatProvider)

    def test_gemini_provider_thinking_config_retries_cleanly_on_400(self):
        bodies = []

        class _FakeClient:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def request(self, method, url, json=None, **kwargs):
                bodies.append(copy.deepcopy(json))
                if "thinkingConfig" in (json or {}).get("generationConfig", {}):
                    return httpx.Response(400, json={"error": {"message": "Unknown field thinkingConfig"}})
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": '{"mode":"answer","answer":"ok","actions":[]}'}]}}]},
                )

        gp = GeminiProvider(
            get_config_fn=lambda: {"proxy": ""},
            get_key_fn=lambda: "AIzaDummyKey1234567890",
            getproxies_fn=lambda: {},
            client_cls=_FakeClient,
        )
        out = gp.generate_json("Hi", model="gemini-3.5-flash-lite")
        self.assertEqual(out["data"], {"mode": "answer", "answer": "ok", "actions": []})
        self.assertEqual(len(bodies), 2)
        self.assertIn("thinkingConfig", bodies[0]["generationConfig"])
        self.assertNotIn("thinkingConfig", bodies[1]["generationConfig"])

    def test_gemini_provider_falls_back_cleanly_on_503_overload(self):
        hit_urls = []

        class _FakeClient:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def request(self, method, url, **kwargs):
                hit_urls.append(url)
                if "gemini-3.5-flash-lite" in url:
                    return httpx.Response(503, json={"error": {"message": "high demand"}})
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": '{"mode":"answer","answer":"ok","actions":[]}'}]}}]},
                )

        gp = GeminiProvider(
            get_config_fn=lambda: {"proxy": "", "gemini_model": "gemini-3.5-flash-lite"},
            get_key_fn=lambda: "AIzaDummyKey1234567890",
            getproxies_fn=lambda: {},
            client_cls=_FakeClient,
        )
        with patch("services.ai_providers.gemini_provider.time.sleep", return_value=None):
            out = gp.generate_json("Hi")
        self.assertEqual(out["model"], "gemini-3.1-flash-lite")
        self.assertEqual(out["data"]["answer"], "ok")
        self.assertTrue(any("gemini-3.5-flash-lite" in u for u in hit_urls))
        self.assertTrue(any("gemini-3.1-flash-lite" in u for u in hit_urls))

    def test_phonetic_task_matcher_and_ref_resolution(self):
        tasks = [
            {"id": "uuid-1", "title": "Купить в аптеке витамины (звонить врачу)", "direction": "Здоровье", "due_iso": "2026-12-30", "time": "", "priority": 1, "raw_title": "r1"},
            {"id": "uuid-2", "title": "Купить молоко", "direction": "Быт", "due_iso": "2026-12-30", "time": "", "priority": 1, "raw_title": "r2"},
            {"id": "uuid-3", "title": "Пройти курс по Rust", "direction": "Саморазвитие", "due_iso": "", "time": "", "priority": 1, "raw_title": "r3"},
        ]
        by_ref = {"#1": tasks[0], "#2": tasks[1], "#3": tasks[2]}

        # Short #N ref resolves cleanly
        hit_ref, st_ref = ai_matcher.resolve_task_target("#2", tasks, by_ref)
        self.assertEqual(hit_ref["id"], "uuid-2")
        self.assertEqual(st_ref, "ok")

        # Phonetic typo from ASR ("витомены" -> "витамины") resolves accurately
        hit_ph, st_ph = ai_matcher.resolve_task_target("купить витомены", tasks, by_ref)
        self.assertEqual(hit_ph["id"], "uuid-1")
        self.assertEqual(st_ph, "ok")

        # Anti-false-positive: "купить кофе" must NOT falsely match "Купить молоко"
        miss, st_miss = ai_matcher.resolve_task_target("купить кофе", tasks, by_ref)
        self.assertIsNone(miss)
        self.assertEqual(st_miss, "not_found")

        # Cross-script media matching ("Киберпанк" <-> "Cyberpunk 2077")
        media = [
            {"category": "games", "title": "Cyberpunk 2077", "status": "completed", "rating": 9.0},
            {"category": "anime", "title": "Death Note", "status": "planned"},
        ]
        self.assertEqual(ai_matcher.resolve_media_target("games", "Киберпанк 2077", media)["title"], "Cyberpunk 2077")

        # Compact snapshot formats #N refs and single-line archive lists
        ctx = {
            "today_iso": "2026-12-30",
            "now_time": "16:45",
            "calendar_days": [{"iso": "2026-12-30", "ru": "30.12.2026", "weekday_ru": "Среда", "weekday_en": "Wednesday", "rel": "Сегодня/Today"}],
            "directions": ["Работа", "Быт"],
            "tasks": tasks,
            "task_by_ref": by_ref,
            "completed_today": [],
            "tierlists": [{"id": "games", "name_ru": "Игры", "name_en": "Games", "count": 1}],
            "media_items": media,
        }
        for i, t in enumerate(tasks, 1):
            t["_ref"] = f"#{i}"
        prompt_txt = ai_context.format_snapshot_for_prompt(ctx)
        self.assertIn("[#1] Купить в аптеке витамины", prompt_txt)
        self.assertNotIn("uuid-1", prompt_txt)
        self.assertIn("Archived Tier List Titles", prompt_txt)

        prev = ai_preview.normalize_and_preview_action(
            {"type": "reschedule_task", "task_id_or_title": "#1", "due": "2026-12-31"},
            ctx,
            lang="ru",
        )
        self.assertTrue(prev["valid"])
        self.assertEqual(prev["params"]["task_id"], "uuid-1")


if __name__ == "__main__":
    unittest.main()
