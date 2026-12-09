import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core import media_store as ms


class TestMediaStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.active = os.path.join(self.tmp.name, "media.md")
        self.archive = os.path.join(self.tmp.name, "media_archive.md")

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_with_pipes_and_all_statuses(self):
        items = [
            {"title": "Наруто", "category": "anime", "status": "in_progress", "note": "2 сезон, 45 серия", "added_date": "2026-12-01"},
            {"title": "Бадди | Buddy (2026)", "category": "movies", "status": "planned", "note": "Фильм | комедия", "added_date": "2026-11-20"},
            {"title": "Elden Ring", "category": "games", "status": "completed", "rating": 9.5, "note": "Шедевр", "added_date": "2026-07-08"},
            {"title": "Dropped Show", "category": "tv_series", "status": "dropped", "rating": None, "note": "Скучно", "added_date": "2026-08-01"},
        ]
        self.assertTrue(ms.save_all_media(items, self.active, self.archive))
        loaded = ms.load_all_media(self.active, self.archive)
        self.assertEqual(len(loaded), 4)

        naruto = next(i for i in loaded if i["title"] == "Наруто")
        self.assertEqual(naruto["status"], "in_progress")
        self.assertEqual(naruto["note"], "2 сезон, 45 серия")

        buddy = next(i for i in loaded if "Buddy" in i["title"])
        self.assertEqual(buddy["title"], "Бадди | Buddy (2026)")
        self.assertEqual(buddy["note"], "Фильм | комедия")

        er = next(i for i in loaded if i["title"] == "Elden Ring")
        self.assertEqual(er["rating"], 9.5)

    def test_crud_and_transitions(self):
        res = ms.add_media_item("anime", {"title": "Наруто", "status": "planned", "note": "Начать"}, self.active, self.archive)
        self.assertEqual(res["status"], "ok")

        # Move to in_progress & update progress
        res2 = ms.update_media_item("anime", "Наруто", {"status": "in_progress", "note": "Серия 12"}, self.active, self.archive)
        self.assertEqual(res2["status"], "ok")
        in_prog = ms.get_in_progress_media(self.active, self.archive)
        self.assertEqual(len(in_prog), 1)
        self.assertEqual(in_prog[0]["note"], "Серия 12")

        # Update progress helper
        res3 = ms.update_media_progress("anime", "Наруто", "Серия 45", self.active, self.archive)
        self.assertEqual(res3["status"], "ok")
        self.assertEqual(ms.get_in_progress_media(self.active, self.archive)[0]["note"], "Серия 45")

        # Complete into archive
        res4 = ms.update_media_item("anime", "Наруто", {"status": "completed", "rating": 9.0}, self.active, self.archive)
        self.assertEqual(res4["status"], "ok")
        self.assertEqual(len(ms.get_in_progress_media(self.active, self.archive)), 0)
        archived = ms.get_media_items("anime", self.active, self.archive)
        self.assertEqual(archived[0]["status"], "completed")
        self.assertEqual(archived[0]["rating"], 9.0)

        # Delete
        res5 = ms.delete_media_item("anime", "Наруто", self.active, self.archive)
        self.assertEqual(res5["status"], "ok")
        self.assertEqual(len(ms.load_all_media(self.active, self.archive)), 0)

    def test_roulette(self):
        ms.add_media_item("games", {"title": "Ghost of Tsushima", "status": "planned"}, self.active, self.archive)
        pick = ms.pick_random_planned("games", self.active)
        self.assertEqual(pick["status"], "ok")
        self.assertEqual(pick["item"]["title"], "Ghost of Tsushima")

    def test_quick_add_rating_and_validation(self):
        # Rating on active status auto-promotes to completed (archive)
        r1 = ms.add_media_item("movies", {"title": "Интерстеллар", "status": "planned", "rating": 9.5}, self.active, self.archive)
        self.assertEqual(r1["status"], "ok")
        r2 = ms.add_media_item("games", {"title": "Zero Score", "status": "in_progress", "rating": 0}, self.active, self.archive)
        self.assertEqual(r2["status"], "ok")
        # Explicit dropped preserves dropped status even with rating
        r3 = ms.add_media_item("anime", {"title": "Drop With Score", "status": "dropped", "rating": 3.5}, self.active, self.archive)
        self.assertEqual(r3["status"], "ok")
        # Completed without rating works
        r4 = ms.add_media_item("books", {"title": "Без оценки", "status": "completed", "rating": None}, self.active, self.archive)
        self.assertEqual(r4["status"], "ok")

        # Invalid ratings fail cleanly without persisting
        for bad in (11, -1, "abc", 10.1):
            bad_res = ms.add_media_item("movies", {"title": f"Bad {bad}", "status": "completed", "rating": bad}, self.active, self.archive)
            self.assertEqual(bad_res["status"], "error")

        self.assertEqual(len(ms.get_in_progress_media(self.active, self.archive)), 0)
        loaded = {it["title"]: it for it in ms.load_all_media(self.active, self.archive)}
        self.assertEqual(loaded["Интерстеллар"]["status"], "completed")
        self.assertEqual(loaded["Интерстеллар"]["rating"], 9.5)
        self.assertEqual(loaded["Zero Score"]["status"], "completed")
        self.assertEqual(loaded["Zero Score"]["rating"], 0.0)
        self.assertEqual(loaded["Drop With Score"]["status"], "dropped")
        self.assertEqual(loaded["Drop With Score"]["rating"], 3.5)
        self.assertEqual(loaded["Без оценки"]["status"], "completed")
        self.assertIsNone(loaded["Без оценки"]["rating"])
        self.assertEqual(len(loaded), 4)

    def test_empty_archive_date_preserved_and_completion_sets_today_and_summary(self):
        import datetime

        with open(self.archive, "w", encoding="utf-8") as f:
            f.write(
                "# 📦 Архив медиа\n\n## 🎬 Фильмы\n"
                "| Название | Статус | Оценка | Дата | Заметка |\n"
                "| :--- | :--- | :---: | :--- | :--- |\n"
                "| Без даты | Пройдено | 8 | — | Заметка |\n"
            )
        ms.invalidate_media_cache()
        loaded = ms.load_all_media(self.active, self.archive)
        self.assertEqual(loaded[0]["added_date"], "")

        # Completing an active item stamps today's ISO date
        ms.add_media_item("books", {"title": "Тесей", "status": "in_progress", "added_date": "2026-01-10"}, self.active, self.archive)
        ms.add_media_item("books", {"title": "Дюна", "status": "planned", "added_date": "2026-01-11"}, self.active, self.archive)
        in_prog, planned_cnt = ms.get_active_media_summary(self.active)
        self.assertEqual(len(in_prog), 1)
        self.assertEqual(planned_cnt, 1)

        ms.update_media_item("books", "Тесей", {"status": "completed", "rating": 9.0}, self.active, self.archive)
        books = ms.get_media_items("books", self.active, self.archive)
        reloaded_book = next(b for b in books if b["title"] == "Тесей")
        self.assertEqual(reloaded_book["added_date"], datetime.date.today().isoformat())


if __name__ == "__main__":
    unittest.main()
