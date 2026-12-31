"""Stage 2 unit and integration tests for Voice/Text AI planner, preview cache, and AppBridge."""
from datetime import date
import io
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
from core import ai_assistant, ai_executor, media_store, tierlist_store  # noqa: E402
from core.app_bridge import AppBridge  # noqa: E402
from core.bridges.tasks import crud as tasks_crud  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import settings_service, storage as cfg_storage  # noqa: E402


def _make_wav_bytes(nonzero: bool = True) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        sample = b"\x10\x05" if nonzero else b"\x00\x00"
        wf.writeframes(sample * 800)
    return buf.getvalue()


class _IsolatedMarkdayEnv:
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


class TestVoiceAIStage2(unittest.TestCase):
    def test_preview_before_mutation_compound_voice_and_confirm_once(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedMarkdayEnv(tmpdir):
            tasks_crud.add_task("Купить в аптеке витамины (позвонить врачу)", sphere="Быт", due="2026-12-30")
            tasks_crud.add_task("Старая лишняя задача", sphere="Прочее", due="2026-12-30")
            pre_tasks = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            med_task = next(t for t in pre_tasks if "витамины" in t["title"].lower())
            extra_task = next(t for t in pre_tasks if "лишняя" in t["title"].lower())

            api = AppBridge()
            wav = _make_wav_bytes(nonzero=True)
            llm_reply = {
                "data": {
                    "mode": "confirm",
                    "transcript": "Перенеси витамины на завтра в 19:00, добавь сдать анализы и ещё добавь фильм Дюна 2",
                    "summary": "Перенести аптеку на завтра, создать задачу по анализам и добавить фильм",
                    "answer": "",
                    "actions": [
                        {
                            "type": "reschedule_task",
                            "task_id_or_title": "купить в аптеке витамины",
                            "due": "завтра",
                            "task_time": "19:00",
                        },
                        {
                            "type": "add_task",
                            "title": "Сдать анализы",
                            "sphere": "health",
                            "due": "2027-01-01",
                            "task_time": "08:08",
                            "priority": 2,
                            "subtasks": ["Подготовить направление"],
                        },
                        {
                            "type": "add_media",
                            "category": "Фильмы",
                            "title": "Дюна 2",
                            "status": "planned",
                            "rating": 0,
                            "note": "",
                        },
                        {
                            "type": "delete_task",
                            "task_id_or_title": extra_task["id"],
                        },
                    ],
                },
                "model": "gemini-3.5-flash-lite",
                "transport": "system",
                "usage": {"totalTokenCount": 120},
            }

            with patch.object(api._voice_recorder, "start", return_value=None), \
                 patch.object(api._voice_recorder, "stop", return_value=wav), \
                 patch.object(settings_service, "get_gemini_api_key", return_value="AIzaUnitTestKey"), \
                 patch.object(ai_assistant.gemini_client, "generate_json", return_value=llm_reply):
                self.assertEqual(api.start_voice_recording()["status"], "recording")
                with patch.object(ai_executor, "build_live_context", return_value=ai_executor.build_live_context(date(2026, 12, 30))):
                    plan = api.stop_voice_and_plan("ru")

            self.assertEqual(plan["status"], "ok")
            self.assertEqual(plan["mode"], "confirm")
            self.assertTrue(plan["has_destructive"])
            self.assertEqual(len(plan["actions"]), 4)
            self.assertEqual(plan["actions"][0]["params"]["task_id"], med_task["id"])
            self.assertIn("->", plan["actions"][0]["detail"])
            self.assertNotIn("0/10", plan["actions"][2]["detail"])
            self.assertTrue(plan["actions"][3]["destructive"])

            # Nothing was mutated before explicit confirm!
            still_before = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            med_before = next(t for t in still_before if t["id"] == med_task["id"])
            self.assertEqual(med_before["due_iso"], "2026-12-30")
            self.assertFalse(any(t["title"] == "Сдать анализы" for t in still_before))

            # Confirm first 3 actions ONLY (skip destructive delete_task)
            keep_ids = [a["action_id"] for a in plan["actions"][:3]]
            applied = api.confirm_ai_actions(plan["plan_id"], selected_action_ids=keep_ids)
            self.assertEqual(applied["status"], "ok")
            self.assertEqual(applied["applied_count"], 3)
            self.assertIn("tasks", applied["refresh_targets"])
            self.assertIn("media", applied["refresh_targets"])

            after_tasks = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            med_after = next(t for t in after_tasks if t["id"] == med_task["id"])
            self.assertEqual(med_after["due_iso"], "2026-12-31")
            self.assertEqual(med_after["time"], "19:00")

            blood = next(t for t in after_tasks if t["title"] == "Сдать анализы")
            self.assertEqual(blood["direction"], "Здоровье")
            self.assertEqual(blood["due_iso"], "2027-01-01")
            self.assertEqual(blood["time"], "08:08")
            self.assertTrue(any(s["content"] == "Подготовить направление" for s in blood["subtasks"]))

            # Unselected delete_task was NOT executed
            self.assertTrue(any(t["id"] == extra_task["id"] for t in after_tasks))

            # Movie added to Personal/TierLists/movies.md
            all_movies = list(media_store.get_media_items("movies"))
            duna = next((m for m in all_movies if m["title"] == "Дюна 2"), None)
            self.assertIsNotNone(duna)
            self.assertEqual(duna["status"], "planned")
            self.assertIsNone(duna["rating"])

            # Double-confirm blocked cleanly
            again = api.confirm_ai_actions(plan["plan_id"])
            self.assertEqual(again["code"], "already_applied")

    def test_reject_plan_answer_clarify_and_silent_audio_guard(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedMarkdayEnv(tmpdir):
            api = AppBridge()

            # 1. Digital silence rejected before any LLM HTTP call
            silent_wav = _make_wav_bytes(nonzero=False)
            with patch.object(api._voice_recorder, "stop", return_value=silent_wav), \
                 patch.object(ai_assistant.gemini_client, "generate_json") as gen_mock:
                silent_res = api.stop_voice_and_plan("ru")
            self.assertEqual(silent_res["status"], "error")
            self.assertEqual(silent_res["code"], "silent_audio")
            gen_mock.assert_not_called()

            # 2. Pure Q&A answer returns no plan_id and no mutations
            qa_reply = {
                "data": {
                    "mode": "answer",
                    "transcript": "Сколько задач по учёбе?",
                    "summary": "",
                    "answer": "У тебя 1 активная задача по учёбе.",
                    "actions": [],
                },
                "model": "gemini-3.5-flash-lite",
                "transport": "system",
                "usage": {},
            }
            with patch.object(ai_assistant.gemini_client, "generate_json", return_value=qa_reply):
                ans = api.plan_ai_text("Сколько задач по учёбе?", "ru")
            self.assertEqual(ans["status"], "ok")
            self.assertEqual(ans["mode"], "answer")
            self.assertEqual(ans["plan_id"], "")

            # 3. Missing target degrades safely into clarify without confirm plan
            bad_target = {
                "data": {
                    "mode": "confirm",
                    "transcript": "Закрой несуществующую задачу",
                    "summary": "",
                    "answer": "",
                    "actions": [{"type": "complete_task", "task_id_or_title": "Точно нет такой 999"}],
                },
                "model": "gemini-3.5-flash-lite",
                "transport": "system",
                "usage": {},
            }
            with patch.object(ai_assistant.gemini_client, "generate_json", return_value=bad_target):
                clar = api.plan_ai_text("Закрой несуществующую задачу", "ru")
            self.assertEqual(clar["mode"], "clarify")
            self.assertEqual(clar["plan_id"], "")
            self.assertFalse(clar["actions"][0]["valid"])

            # 4. Reject pending plan prevents subsequent confirm
            add_reply = {
                "data": {
                    "mode": "confirm",
                    "transcript": "Добавь тест",
                    "summary": "Добавить тест",
                    "answer": "",
                    "actions": [{"type": "add_task", "title": "Отменённая задача"}],
                },
                "model": "gemini-3.5-flash-lite",
                "transport": "system",
                "usage": {},
            }
            with patch.object(ai_assistant.gemini_client, "generate_json", return_value=add_reply):
                p = api.plan_ai_text("Добавь тест", "ru")
            self.assertEqual(api.reject_ai_plan(p["plan_id"])["status"], "ok")
            self.assertEqual(api.confirm_ai_actions(p["plan_id"])["code"], "plan_not_found")

    def test_custom_tierlist_media_rating_and_transfer_to_media(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedMarkdayEnv(tmpdir):
            tasks_crud.add_task("Hollow Knight Silksong", sphere="Саморазвитие")
            api = AppBridge()
            reply = {
                "data": {
                    "mode": "confirm",
                    "transcript": "Создай тир-лист Рестораны, добавь туда Хачапури с 9.3 и перенеси задачу Silksong в Игры",
                    "summary": "Создать тир-лист Рестораны, добавить блюдо и перенести игру",
                    "answer": "",
                    "actions": [
                        {"type": "create_tierlist", "name_ru": "Рестораны", "name_en": "Restaurants", "emoji": "🍽️"},
                        {"type": "transfer_to_media", "task_id_or_title": "Hollow Knight Silksong", "category": "games"},
                    ],
                },
                "model": "gemini-3.5-flash-lite",
                "transport": "system",
                "usage": {},
            }
            with patch.object(ai_assistant.gemini_client, "generate_json", return_value=reply):
                plan = api.plan_ai_text("Создай тир-лист", "ru")
            res = api.confirm_ai_actions(plan["plan_id"])
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["applied_count"], 2)

            lists = tierlist_store.list_tierlists(include_counts=False)
            self.assertTrue(any(tl["id"] == "restaurants" for tl in lists))
            all_games = list(media_store.get_media_items("games"))
            self.assertTrue(any(g["title"] == "Hollow Knight Silksong" for g in all_games))

            # Update status + decimal rating on newly transferred game
            upd_reply = {
                "data": {
                    "mode": "confirm",
                    "transcript": "Поставь Silksong оценку 9.4",
                    "summary": "Оценить Hollow Knight Silksong на 9.4",
                    "answer": "",
                    "actions": [{"type": "update_media_progress", "category": "games", "title": "Hollow Knight Silksong", "rating": 9.4}],
                },
                "model": "gemini-3.5-flash-lite",
                "transport": "system",
                "usage": {},
            }
            with patch.object(ai_assistant.gemini_client, "generate_json", return_value=upd_reply):
                p2 = api.plan_ai_text("Поставь Silksong 9.4", "ru")
            self.assertEqual(api.confirm_ai_actions(p2["plan_id"])["applied_count"], 1)
            games2 = list(media_store.get_media_items("games"))
            hk = next(g for g in games2 if g["title"] == "Hollow Knight Silksong")
            self.assertEqual(hk["status"], "completed")
            self.assertEqual(hk["rating"], 9.4)

    def test_snapshot_calendar_rollover_and_bridge_status(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedMarkdayEnv(tmpdir):
            ctx = ai_executor.build_live_context(date(2026, 12, 30))
            self.assertEqual(ctx["calendar_days"][0]["iso"], "2026-12-30")
            self.assertEqual(ctx["calendar_days"][1]["iso"], "2026-12-31")
            self.assertEqual(ctx["calendar_days"][2]["iso"], "2027-01-01")
            block = ai_assistant._format_snapshot_for_prompt(ctx)
            self.assertIn("<markday_data>", block)
            self.assertIn("2027-01-01", block)

            st = AppBridge().get_ai_status()
            self.assertEqual(st["status"], "ok")
            self.assertIn("model", st)
            self.assertIn("recommended_models", st)


if __name__ == "__main__":
    unittest.main()
