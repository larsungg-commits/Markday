from datetime import date
import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core import media_store, tierlist_store  # noqa: E402
from core.app_bridge import AppBridge  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import storage as cfg_storage  # noqa: E402


class _IsolatedEnv:
    """Context manager redirecting cfg_storage and tierlist caches into a temp dir."""

    def __init__(self, tmpdir: str):
        self.tmpdir = tmpdir
        self.orig = ()

    def __enter__(self):
        self.orig = (
            cfg_storage.BASE_DIR,
            cfg_storage.DATA_DIR,
            cfg_storage.CONFIG_PATH,
        )
        cfg_storage.BASE_DIR = self.tmpdir
        cfg_storage.DATA_DIR = os.path.join(self.tmpdir, "data")
        cfg_storage.CONFIG_PATH = os.path.join(self.tmpdir, "data", "config.json")
        tierlist_store.invalidate_tierlist_cache(reset_config=True)
        media_store.invalidate_media_cache(reset_config=True)
        return self

    def __exit__(self, *_args):
        cfg_storage.BASE_DIR, cfg_storage.DATA_DIR, cfg_storage.CONFIG_PATH = self.orig
        tierlist_store.invalidate_tierlist_cache(reset_config=True)
        media_store.invalidate_media_cache(reset_config=True)


class TestTierListsAndMigration(unittest.TestCase):
    def test_lossless_legacy_migration_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media_dir = os.path.join(tmpdir, "Personal", "Media")
            os.makedirs(media_dir, exist_ok=True)
            legacy_active_fp = os.path.join(media_dir, "media.md")
            legacy_archive_fp = os.path.join(media_dir, "media_archive.md")

            active_raw = (
                "# Медиа\n\n"
                "## 🔥 В процессе\n"
                "| Название | Тип | Заметка / Прогресс | Добавлено |\n"
                "| :--- | :--- | :--- | :--- |\n"
                "| Dune \\| Messiah | Книга | Глава 4 \\| 35% | 2026-12-01 |\n"
                "| Silksong | Игра | Жду релиз |  |\n\n"
                "## 📋 В планах\n"
                "| Название | Тип | Заметка / Прогресс | Добавлено |\n"
                "| :--- | :--- | :--- | :--- |\n"
                "| Severance | Сериал | Сезон 2 | 2026-12-02 |\n"
                "| Vagabond | Манга | С классики | 2026-12-03 |\n"
            )
            archive_raw = (
                "# Архив\n\n"
                "## 🎮 Игры\n"
                "| Название | Статус | Оценка | Дата | Заметка |\n"
                "| :--- | :--- | :---: | :--- | :--- |\n"
                "| Elden Ring \\| SOTE | ✅ Пройдено | 9.5 | 2026-08-01 | Топ \\| босс |\n"
                "| Bad Port | ❌ Дропнуто | 0 | 2026-08-02 | Фризы |\n\n"
                "## 🎬 Фильмы\n"
                "| Название | Статус | Оценка | Дата | Заметка |\n"
                "| :--- | :--- | :---: | :--- | :--- |\n"
                "| Киберпанк 2077: Фильм | ✅ Пройдено | 8.2 | 2026-09-01 | Стиль |\n"
                "| Untitled Doc | ✅ Пройдено | - |  | Без оценки |\n\n"
                "## ✨ Аниме\n"
                "| Название | Статус | Оценка | Дата | Заметка |\n"
                "| :--- | :--- | :---: | :--- | :--- |\n"
                "| Frieren | ✅ Пройдено | 9.8 | 2026-09-10 | S1 |\n"
            )
            with open(legacy_active_fp, "w", encoding="utf-8") as f:
                f.write(active_raw)
            with open(legacy_archive_fp, "w", encoding="utf-8") as f:
                f.write(archive_raw)

            with _IsolatedEnv(tmpdir):
                mig = tierlist_store.ensure_tierlists_migrated()
                self.assertEqual(mig["status"], "migrated")
                self.assertEqual(mig["migrated"], 9)

                # Stale active legacy files removed; exact backups created
                self.assertFalse(os.path.exists(legacy_active_fp))
                self.assertFalse(os.path.exists(legacy_archive_fp))
                bak_active = os.path.join(media_dir, "_backup_v2", "media.md.migrated.bak")
                bak_arch = os.path.join(media_dir, "_backup_v2", "media_archive.md.migrated.bak")
                self.assertTrue(os.path.isfile(bak_active))
                self.assertTrue(os.path.isfile(bak_arch))
                with open(bak_active, "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), active_raw)
                with open(bak_arch, "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), archive_raw)

                # 6 built-in .md files created inside Personal/TierLists/
                tl_dir = os.path.join(tmpdir, "Personal", "TierLists")
                for bid in ("games", "movies", "tv_series", "anime", "manga", "books"):
                    self.assertTrue(os.path.isfile(os.path.join(tl_dir, f"{bid}.md")), f"Missing {bid}.md")

                all_items = tierlist_store.load_all_items()
                self.assertEqual(len(all_items), 9)

                by_title = {it["title"]: it for it in all_items}
                self.assertEqual(by_title["Dune | Messiah"]["category"], "books")
                self.assertEqual(by_title["Dune | Messiah"]["note"], "Глава 4 | 35%")
                self.assertEqual(by_title["Elden Ring | SOTE"]["rating"], 9.5)
                self.assertEqual(by_title["Elden Ring | SOTE"]["note"], "Топ | босс")
                self.assertEqual(by_title["Bad Port"]["rating"], 0.0)
                self.assertEqual(by_title["Bad Port"]["status"], "dropped")
                self.assertIsNone(by_title["Untitled Doc"]["rating"])
                self.assertEqual(by_title["Untitled Doc"]["added_date"], "")
                self.assertEqual(by_title["Silksong"]["added_date"], "")

                # Idempotency check
                mig2 = tierlist_store.ensure_tierlists_migrated()
                self.assertEqual(mig2["status"], "already_migrated")

    def test_custom_tierlists_crud_decimal_ratings_and_delete_guard(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedEnv(tmpdir):
            lists0 = tierlist_store.list_tierlists()
            self.assertEqual([l["id"] for l in lists0], ["games", "movies", "tv_series", "anime", "manga", "books"])

            # Create custom tierlist in Russian with explicit EN name
            created = tierlist_store.create_tierlist(
                name_ru="Рестораны",
                name_en="Restaurants",
                emoji="🍽️",
                color="#F59E0B",
                verb_ru="Сходить",
                verb_en="To Visit",
            )
            self.assertEqual(created["status"], "ok")
            cid = created["tierlist"]["id"]
            self.assertEqual(cid, "restaurants")
            self.assertTrue(os.path.isfile(created["tierlist"]["filepath"]))

            # Decimal 0.0 and 9.4 preserved through facade & auto-completed on rating
            res0 = media_store.add_media_item(cid, {"title": "Bistro Zero", "status": "completed", "rating": 0, "note": "Bad"})
            self.assertEqual(res0["status"], "ok")
            res1 = tierlist_store.add_item(cid, {"title": "Osteria Uno", "status": "planned", "rating": 9.4, "note": "Pasta"})
            self.assertEqual(res1["status"], "ok")
            res2 = tierlist_store.add_item("Рестораны", {"title": "Sushi Spot", "status": "planned"})
            self.assertEqual(res2["status"], "ok")
            res3 = tierlist_store.add_item(cid, {"title": "Ramen Bar", "status": "in_progress", "note": "Tonight"})
            self.assertEqual(res3["status"], "ok")

            items = tierlist_store.get_tierlist_items(cid)
            by_t = {i["title"]: i for i in items}
            self.assertEqual(by_t["Bistro Zero"]["rating"], 0.0)
            self.assertEqual(by_t["Osteria Uno"]["rating"], 9.4)
            self.assertEqual(by_t["Osteria Uno"]["status"], "completed")
            self.assertEqual(by_t["Sushi Spot"]["status"], "planned")

            # Random roulette inside custom tier list picks planned entry
            pick = tierlist_store.pick_random_planned(cid)
            self.assertEqual(pick["status"], "ok")
            self.assertEqual(pick["item"]["title"], "Sushi Spot")

            # Update metadata & reorder custom list before movies
            upd_meta = tierlist_store.update_tierlist_meta(cid, {"name_ru": "Топ Рестораны", "color": "#14B8A6"})
            self.assertEqual(upd_meta["status"], "ok")
            tierlist_store.reorder_tierlists([cid, "games", "movies"])
            reordered = tierlist_store.list_tierlists()
            self.assertEqual(reordered[0]["id"], cid)
            self.assertEqual(reordered[0]["name_ru"], "Топ Рестораны")

            # Cross-list update works cleanly
            upd_item = tierlist_store.update_item(cid, "Sushi Spot", {"category": "movies", "status": "completed", "rating": 8.7})
            self.assertEqual(upd_item["status"], "ok")
            self.assertEqual(len(tierlist_store.get_tierlist_items("movies")), 1)
            self.assertEqual(tierlist_store.get_tierlist_items("movies")[0]["rating"], 8.7)

            # Built-in tierlist cannot be deleted; custom tierlist can be deleted
            del_builtin = tierlist_store.delete_tierlist("movies")
            self.assertEqual(del_builtin["status"], "error")
            del_custom = tierlist_store.delete_tierlist(cid)
            self.assertEqual(del_custom["status"], "ok")
            self.assertFalse(os.path.exists(created["tierlist"]["filepath"]))

    def test_export_import_cross_language_comparison_aliases_and_copy(self):
        with tempfile.TemporaryDirectory() as tmpdir, _IsolatedEnv(tmpdir):
            tierlist_store.add_item("games", {"title": "Киберпанк 2077", "status": "completed", "rating": 9.5, "note": "Phantom Liberty"})
            tierlist_store.add_item("games", {"title": "Берсерк", "status": "completed", "rating": 8.0})
            tierlist_store.add_item("games", {"title": "Elden Ring", "status": "completed", "rating": 10, "note": "GOTY"})
            tierlist_store.add_item("games", {"title": "The Witcher 3", "status": "completed", "rating": 9.0})

            exported = tierlist_store.export_tierlist_markdown("games", author="Timir")
            self.assertEqual(exported["status"], "ok")
            self.assertEqual(exported["filename"], "games_tierlist.md")
            self.assertIn("Timir", exported["content"])
            self.assertIn("Киберпанк 2077", exported["content"])

            # Friend's Markdown mixing English translit, typo, unlinked EN/RU alias, and missing game
            friend_md = (
                '<!-- markday-tierlist: {"id": "games", "name_ru": "Игры", "shared_target": "games", "author": "Alex"} -->\n'
                "# 🎮 Игры Алекса\n\n"
                "## 🔥 Актуальное (В процессе и в планах)\n"
                "| Название | Статус | Заметка | Добавлено |\n"
                "| :--- | :--- | :--- | :--- |\n"
                "| Silksong | В планах | Ждём | 2026-12-01 |\n\n"
                "## 🏆 Архив (Оценки и дроп)\n"
                "| Название | Статус | Оценка | Дата | Заметка |\n"
                "| :--- | :--- | :---: | :--- | :--- |\n"
                "| Cyberpunk 2077 | Пройдено | 9.0 | 2026-10-01 | Найт-Сити |\n"
                "| Berserk | Пройдено | 8.5 | 2026-10-01 | Топ |\n"
                "| Elden Rng | Пройдено | 7.0 | 2026-10-02 | Сложно |\n"
                "| Дикая Охота | Пройдено | 9.5 | 2026-10-03 | Квест с Бароном |\n"
                "| Baldur's Gate 3 | Пройдено | 9.8 | 2026-10-04 | Топ RPG |\n"
            )
            imp = tierlist_store.import_shared_tierlist(friend_md)
            self.assertEqual(imp["status"], "ok")
            shared_id = imp["shared"]["id"]
            self.assertTrue(os.path.isfile(imp["shared"]["filepath"]))

            comp = tierlist_store.get_shared_comparison(shared_id)
            self.assertEqual(comp["status"], "ok")
            by_title = {it["title"]: it for it in comp["items"]}

            # Auto translit match (Берсерк <-> Berserk, Киберпанк 2077 <-> Cyberpunk 2077) & fuzzy typo match
            self.assertEqual(by_title["Berserk"]["match"]["personal_title"], "Берсерк")
            self.assertEqual(by_title["Berserk"]["match"]["kind"], "translit")

            self.assertEqual(by_title["Cyberpunk 2077"]["match"]["personal_title"], "Киберпанк 2077")
            self.assertIn(by_title["Cyberpunk 2077"]["match"]["kind"], ("translit", "fuzzy"))
            self.assertAlmostEqual(by_title["Cyberpunk 2077"]["match"]["delta"], 0.5, places=2)

            self.assertEqual(by_title["Elden Rng"]["match"]["personal_title"], "Elden Ring")
            self.assertEqual(by_title["Elden Rng"]["match"]["kind"], "fuzzy")
            self.assertAlmostEqual(by_title["Elden Rng"]["match"]["delta"], 3.0, places=2)

            self.assertIsNone(by_title["Дикая Охота"]["match"])
            self.assertEqual(comp["stats"]["matched"], 3)
            self.assertEqual(comp["stats"]["divergent"], 1)  # Elden Ring delta = 3.0 >= 2.0

            # Link alias persistently and re-compare
            alias_res = tierlist_store.link_shared_aliases(shared_id, {"Дикая Охота": "The Witcher 3"})
            self.assertEqual(alias_res["status"], "ok")
            comp2 = tierlist_store.get_shared_comparison(shared_id)
            by_title2 = {it["title"]: it for it in comp2["items"]}
            self.assertEqual(by_title2["Дикая Охота"]["match"]["personal_title"], "The Witcher 3")
            self.assertEqual(by_title2["Дикая Охота"]["match"]["kind"], "alias")
            self.assertEqual(comp2["stats"]["matched"], 4)
            self.assertEqual(comp2["stats"]["rated_both"], 4)
            self.assertIsNotNone(comp2["stats"]["similarity_pct"])

            # Copy friend pick to personal planned list -> missing_for_me shrinks
            cp = tierlist_store.copy_shared_item_to_personal(shared_id, "Baldur's Gate 3", status="planned")
            self.assertEqual(cp["status"], "ok")
            personal_games = {it["title"]: it for it in tierlist_store.get_tierlist_items("games")}
            self.assertIn("Baldur's Gate 3", personal_games)
            self.assertIn("От: Alex", personal_games["Baldur's Gate 3"]["note"])

            del_sh = tierlist_store.delete_shared_tierlist(shared_id)
            self.assertEqual(del_sh["status"], "ok")
            self.assertEqual(tierlist_store.list_shared_tierlists(), [])

    def test_appbridge_tierlists_export_import_comparison_and_transfer(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ensure_onboarding_seed(tmpdir, today=date(2026, 12, 10), lang="ru")
            orig_tasks = (
                tasks_storage.TASKS_FILE,
                tasks_storage.ARCHIVE_FILE,
                tasks_storage.TASKS_JSON_FILE,
            )
            with _IsolatedEnv(tmpdir):
                try:
                    tasks_storage.invalidate_tasks_file_cache(reset_config=True)
                    api = AppBridge()

                    # 1. Create custom tier list via AppBridge & add scored entries
                    ctl = api.create_tierlist({
                        "name_ru": "Блюда",
                        "name_en": "Dishes",
                        "emoji": "🍜",
                        "color": "#F59E0B",
                        "verb_ru": "Хочу попробовать",
                        "verb_en": "Want to try",
                    })
                    self.assertEqual(ctl["status"], "ok")
                    dishes_id = ctl["tierlist"]["id"]

                    self.assertEqual(api.add_media_item(dishes_id, {"title": "Том Ям", "status": "completed", "rating": 9.4})["status"], "ok")
                    self.assertEqual(api.add_media_item(dishes_id, {"title": "Фо Бо", "status": "in_progress", "note": "Лучший бульон"})["status"], "ok")

                    # Check invalid payload guards cleanly
                    self.assertEqual(api.create_tierlist("not-a-dict")["status"], "error")
                    self.assertEqual(api.reorder_tierlists("not-a-list")["status"], "error")
                    self.assertEqual(api.link_shared_aliases("x", "not-a-dict")["status"], "error")

                    # 2. Check enriched Today Hub includes custom tierlist verb & label
                    hub = api.get_hub_data()
                    self.assertTrue(any(
                        m["title"] == "Фо Бо" and m["verb_ru"] == "Хочу попробовать" and m["category"] == dishes_id
                        for m in hub["media_in_progress"]
                    ))

                    # 3. Transfer a task from tasks.md into custom tier list
                    add_t = api.add_task("Попробовать рамен", "Быт", "2026-12-11", "1", "once")
                    self.assertEqual(add_t["status"], "ok")
                    tr = api.transfer_to_media("Попробовать рамен", dishes_id)
                    self.assertEqual(tr["status"], "ok")
                    self.assertEqual(tr["tierlist_id"], dishes_id)
                    dishes_items = api.get_media_items(dishes_id)
                    self.assertTrue(any(it["title"] == "Попробовать рамен" and it["status"] == "planned" for it in dishes_items))

                    # 4. Save portable .md export to disk, mutate local, then re-import via file
                    export_path = os.path.join(tmpdir, "shared_export")
                    saved = api.save_tierlist_file(dishes_id, author="FriendMax", dest_path=export_path)
                    self.assertEqual(saved["status"], "ok")
                    self.assertTrue(saved["path"].endswith(".md"))
                    self.assertTrue(os.path.isfile(saved["path"]))

                    imp_file = api.import_tierlist_from_file(file_path=saved["path"])
                    self.assertEqual(imp_file["status"], "ok")
                    sh_id = imp_file["shared"]["id"]
                    self.assertEqual(len(api.get_shared_tierlists()), 1)

                    cmp_res = api.get_shared_tierlist_comparison(sh_id)
                    self.assertEqual(cmp_res["status"], "ok")
                    self.assertGreaterEqual(cmp_res["stats"]["matched"], 2)

                    # Clean file-not-found & delete checks
                    missing_res = api.import_tierlist_from_file(file_path=os.path.join(tmpdir, "nope.md"))
                    self.assertEqual(missing_res["status"], "error")
                    self.assertEqual(api.delete_shared_tierlist(sh_id)["status"], "ok")
                    self.assertEqual(api.delete_tierlist(dishes_id)["status"], "ok")
                finally:
                    tasks_storage.TASKS_FILE, tasks_storage.ARCHIVE_FILE, tasks_storage.TASKS_JSON_FILE = orig_tasks
                    tasks_storage.invalidate_tasks_file_cache(reset_config=True)


if __name__ == "__main__":
    unittest.main()
