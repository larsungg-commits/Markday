from datetime import date
import os
import sys
import tempfile
import unittest
import zipfile

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core import media_store, tierlist_store  # noqa: E402
from core.bridges.tasks import archive as tasks_archive, crud as tasks_crud  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import storage as cfg_storage  # noqa: E402


class TestOnboardingAndFrozenPaths(unittest.TestCase):
    def test_seed_creates_valid_non_overwriting_examples(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fixed_day = date.today()
            res = ensure_onboarding_seed(tmpdir, today=fixed_day, lang="ru")
            self.assertEqual(len(res["created"]), 10)
            self.assertEqual(res["language"], "ru")

            tasks_md = os.path.join(tmpdir, "Personal", "Tasks", "tasks.md")
            archive_md = os.path.join(tmpdir, "Personal", "Tasks", "archive.md")
            tl_dir = os.path.join(tmpdir, "Personal", "TierLists")
            guide_md = os.path.join(tmpdir, "Personal", "START_HERE.md")
            cfg_json = os.path.join(tmpdir, "data", "config.json")
            expected = [tasks_md, archive_md, guide_md, cfg_json] + [
                os.path.join(tl_dir, f"{bid}.md")
                for bid in ("games", "movies", "tv_series", "anime", "manga", "books")
            ]
            for p in expected:
                self.assertTrue(os.path.exists(p), f"Missing seeded file: {p}")

            # Must not overwrite existing user files
            with open(tasks_md, "a", encoding="utf-8") as f:
                f.write("\n- [ ] **Работа:** Моя собственная задача\n")
            res_second = ensure_onboarding_seed(tmpdir, today=fixed_day)
            self.assertEqual(res_second["created"], [])
            with open(tasks_md, "r", encoding="utf-8") as f:
                self.assertIn("Моя собственная задача", f.read())

            # Verify seeded files parse cleanly via Markday stores
            orig_cfg_base = cfg_storage.BASE_DIR
            orig_cfg_data = cfg_storage.DATA_DIR
            orig_cfg_path = cfg_storage.CONFIG_PATH
            orig_tasks_file = tasks_storage.TASKS_FILE
            orig_arch_file = tasks_storage.ARCHIVE_FILE
            orig_json_file = tasks_storage.TASKS_JSON_FILE
            orig_resolve = tasks_storage.resolve_paths
            orig_media_dir = media_store.MEDIA_DIR
            orig_media_active = media_store.MEDIA_ACTIVE_FILE
            orig_media_arch = media_store.MEDIA_ARCHIVE_FILE
            try:
                cfg_storage.BASE_DIR = tmpdir
                cfg_storage.DATA_DIR = os.path.join(tmpdir, "data")
                cfg_storage.CONFIG_PATH = cfg_json
                tasks_storage.resolve_paths = lambda: None
                tasks_storage.TASKS_FILE = tasks_md
                tasks_storage.ARCHIVE_FILE = archive_md
                tasks_storage.TASKS_JSON_FILE = os.path.join(tmpdir, "Personal", "Tasks", "tasks.json")
                tasks_storage.invalidate_tasks_file_cache()
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

                secs = tasks_crud.get_tasks("All", "")
                all_tasks = [t for s in secs for t in s.get("tasks", [])]
                self.assertGreaterEqual(len(all_tasks), 12)
                self.assertTrue(any(t["is_overdue"] for t in all_tasks))
                self.assertTrue(any(t["is_today"] for t in all_tasks))
                self.assertTrue(any(t["is_recurring"] for t in all_tasks))
                self.assertTrue(any(not t["due_iso"] for t in all_tasks))

                arch = tasks_archive.get_archived_tasks()
                self.assertEqual(len(arch["tasks"]), 5)

                all_media = tierlist_store.load_all_items()
                self.assertTrue(any(m["status"] == "in_progress" and "28%" in m["note"] for m in all_media))
                arch_media = [m for m in all_media if m["status"] in ("completed", "dropped")]
                self.assertEqual(len(arch_media), 3)

                from core.bridges.search_bridge import SearchBridge
                search_res = SearchBridge().global_search("Начало")
                self.assertGreaterEqual(search_res["total"], 1)
            finally:
                cfg_storage.BASE_DIR = orig_cfg_base
                cfg_storage.DATA_DIR = orig_cfg_data
                cfg_storage.CONFIG_PATH = orig_cfg_path
                tasks_storage.resolve_paths = orig_resolve
                tasks_storage.TASKS_FILE = orig_tasks_file
                tasks_storage.ARCHIVE_FILE = orig_arch_file
                tasks_storage.TASKS_JSON_FILE = orig_json_file
                tasks_storage.invalidate_tasks_file_cache()
                media_store.MEDIA_DIR = orig_media_dir
                media_store.MEDIA_ACTIVE_FILE = orig_media_active
                media_store.MEDIA_ARCHIVE_FILE = orig_media_arch
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

    def test_seed_english_onboarding_parses_cleanly(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fixed_day = date.today()
            res = ensure_onboarding_seed(tmpdir, today=fixed_day, lang="en")
            self.assertEqual(len(res["created"]), 10)
            self.assertEqual(res["language"], "en")

            tasks_md = os.path.join(tmpdir, "Personal", "Tasks", "tasks.md")
            archive_md = os.path.join(tmpdir, "Personal", "Tasks", "archive.md")
            guide_md = os.path.join(tmpdir, "Personal", "START_HERE.md")
            cfg_json = os.path.join(tmpdir, "data", "config.json")

            with open(guide_md, "r", encoding="utf-8") as gf:
                self.assertIn("Welcome to Markday", gf.read())
            with open(cfg_json, "r", encoding="utf-8") as cf:
                self.assertIn('"language": "en"', cf.read())

            orig_cfg_base = cfg_storage.BASE_DIR
            orig_cfg_data = cfg_storage.DATA_DIR
            orig_cfg_path = cfg_storage.CONFIG_PATH
            orig_tasks_file = tasks_storage.TASKS_FILE
            orig_arch_file = tasks_storage.ARCHIVE_FILE
            orig_json_file = tasks_storage.TASKS_JSON_FILE
            orig_resolve = tasks_storage.resolve_paths
            orig_media_dir = media_store.MEDIA_DIR
            orig_media_active = media_store.MEDIA_ACTIVE_FILE
            orig_media_arch = media_store.MEDIA_ARCHIVE_FILE
            try:
                cfg_storage.BASE_DIR = tmpdir
                cfg_storage.DATA_DIR = os.path.join(tmpdir, "data")
                cfg_storage.CONFIG_PATH = cfg_json
                tasks_storage.resolve_paths = lambda: None
                tasks_storage.TASKS_FILE = tasks_md
                tasks_storage.ARCHIVE_FILE = archive_md
                tasks_storage.TASKS_JSON_FILE = os.path.join(tmpdir, "Personal", "Tasks", "tasks.json")
                tasks_storage.invalidate_tasks_file_cache()
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

                secs = tasks_crud.get_tasks("All", "")
                all_tasks = [t for s in secs for t in s.get("tasks", [])]
                self.assertGreaterEqual(len(all_tasks), 12)
                self.assertTrue(any(t["is_overdue"] for t in all_tasks))
                self.assertTrue(any(t["is_today"] for t in all_tasks))
                self.assertTrue(any(t["is_recurring"] for t in all_tasks))
                self.assertTrue(any(not t["due_iso"] for t in all_tasks))
                self.assertTrue(any(t["direction"] == "Работа" for t in all_tasks))

                arch = tasks_archive.get_archived_tasks()
                self.assertEqual(len(arch["tasks"]), 5)
                self.assertTrue(all(t["fact_date"] for t in arch["tasks"]))

                all_media = tierlist_store.load_all_items()
                self.assertTrue(any(m["status"] == "in_progress" and "Atomic Habits" in m["title"] and "28%" in m["note"] for m in all_media))
                arch_media = [m for m in all_media if m["status"] in ("completed", "dropped")]
                self.assertEqual(len(arch_media), 3)

                from core.bridges.search_bridge import SearchBridge
                search_res = SearchBridge().global_search("Inception")
                self.assertGreaterEqual(search_res["total"], 1)
            finally:
                cfg_storage.BASE_DIR = orig_cfg_base
                cfg_storage.DATA_DIR = orig_cfg_data
                cfg_storage.CONFIG_PATH = orig_cfg_path
                tasks_storage.resolve_paths = orig_resolve
                tasks_storage.TASKS_FILE = orig_tasks_file
                tasks_storage.ARCHIVE_FILE = orig_arch_file
                tasks_storage.TASKS_JSON_FILE = orig_json_file
                tasks_storage.invalidate_tasks_file_cache()
                media_store.MEDIA_DIR = orig_media_dir
                media_store.MEDIA_ACTIVE_FILE = orig_media_active
                media_store.MEDIA_ARCHIVE_FILE = orig_media_arch
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

    def test_custom_data_dir_migration_link_reset_and_zip_backup(self):
        from services import settings_service

        with tempfile.TemporaryDirectory() as tmpdir, tempfile.TemporaryDirectory() as cloud_dir:
            fixed_day = date(2026, 12, 8)
            ensure_onboarding_seed(tmpdir, today=fixed_day, lang="en")
            cfg_json = os.path.join(tmpdir, "data", "config.json")
            local_tasks_md = os.path.join(tmpdir, "Personal", "Tasks", "tasks.md")

            orig_cfg_base = cfg_storage.BASE_DIR
            orig_cfg_data = cfg_storage.DATA_DIR
            orig_cfg_path = cfg_storage.CONFIG_PATH
            orig_tasks_file = tasks_storage.TASKS_FILE
            orig_arch_file = tasks_storage.ARCHIVE_FILE
            orig_json_file = tasks_storage.TASKS_JSON_FILE
            orig_media_dir = media_store.MEDIA_DIR
            orig_media_active = media_store.MEDIA_ACTIVE_FILE
            orig_media_arch = media_store.MEDIA_ARCHIVE_FILE
            try:
                cfg_storage.BASE_DIR = tmpdir
                cfg_storage.DATA_DIR = os.path.join(tmpdir, "data")
                cfg_storage.CONFIG_PATH = cfg_json
                tasks_storage.invalidate_tasks_file_cache(reset_config=True)
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

                # 1. Switch to empty cloud/Obsidian folder -> copy migration
                sw = settings_service.set_data_dir(cloud_dir)
                self.assertEqual(sw["status"], "ok")
                self.assertEqual(sw["mode"], "copied")
                self.assertTrue(sw["is_custom"])
                self.assertGreaterEqual(sw["copied_files"], 8)

                cloud_tasks_md = os.path.join(cloud_dir, "Tasks", "tasks.md")
                cloud_movies_md = os.path.join(cloud_dir, "TierLists", "movies.md")
                self.assertTrue(os.path.isfile(cloud_tasks_md))
                self.assertTrue(os.path.isfile(cloud_movies_md))

                # 2. Mutating tasks writes to cloud_dir, isolating original Personal/
                add_res = tasks_crud.add_task("Cloud Sync Exclusive Task", "Работа", "2026-12-10", "1", "once")
                self.assertEqual(add_res["status"], "ok")
                with open(cloud_tasks_md, "r", encoding="utf-8") as cf:
                    self.assertIn("Cloud Sync Exclusive Task", cf.read())
                with open(local_tasks_md, "r", encoding="utf-8") as lf:
                    self.assertNotIn("Cloud Sync Exclusive Task", lf.read())

                # 3. Export .zip backup excluding lock/temp/backup artifacts
                with open(os.path.join(cloud_dir, "Tasks", "tasks.md.oslock"), "w", encoding="utf-8") as lockf:
                    lockf.write("locked")
                with open(os.path.join(cloud_dir, "scratch.tmp"), "w", encoding="utf-8") as tmpf:
                    tmpf.write("tmp")
                os.makedirs(os.path.join(cloud_dir, "Media", "_backup_v2"), exist_ok=True)
                with open(os.path.join(cloud_dir, "Media", "_backup_v2", "media.md.migrated.bak"), "w", encoding="utf-8") as bakf:
                    bakf.write("bak")

                backup_zip = os.path.join(tmpdir, "backups", "markday_test_backup.zip")
                bres = settings_service.create_data_backup(backup_zip)
                self.assertEqual(bres["status"], "ok")
                self.assertTrue(os.path.isfile(backup_zip))
                self.assertGreaterEqual(bres["files_count"], 8)
                with zipfile.ZipFile(backup_zip, "r") as zf:
                    names = zf.namelist()
                self.assertIn("Tasks/tasks.md", names)
                self.assertIn("TierLists/movies.md", names)
                self.assertFalse(any(n.endswith((".oslock", ".tmp", ".migrated.bak")) for n in names))

                # 4. Reset restores local Personal/ folder cleanly
                rres = settings_service.reset_data_dir()
                self.assertEqual(rres["status"], "ok")
                self.assertFalse(rres["is_custom"])
                local_all = [t["title"] for s in tasks_crud.get_tasks("All", "") for t in s.get("tasks", [])]
                self.assertNotIn("Cloud Sync Exclusive Task", local_all)

                # 5. Re-linking existing cloud_dir links without overwriting
                link_res = settings_service.set_data_dir(cloud_dir)
                self.assertEqual(link_res["status"], "ok")
                self.assertEqual(link_res["mode"], "linked")
                self.assertEqual(link_res["copied_files"], 0)
                cloud_all = [t["title"] for s in tasks_crud.get_tasks("All", "") for t in s.get("tasks", [])]
                self.assertIn("Cloud Sync Exclusive Task", cloud_all)
            finally:
                cfg_storage.BASE_DIR = orig_cfg_base
                cfg_storage.DATA_DIR = orig_cfg_data
                cfg_storage.CONFIG_PATH = orig_cfg_path
                tasks_storage.TASKS_FILE = orig_tasks_file
                tasks_storage.ARCHIVE_FILE = orig_arch_file
                tasks_storage.TASKS_JSON_FILE = orig_json_file
                tasks_storage.invalidate_tasks_file_cache(reset_config=True)
                media_store.MEDIA_DIR = orig_media_dir
                media_store.MEDIA_ACTIVE_FILE = orig_media_active
                media_store.MEDIA_ARCHIVE_FILE = orig_media_arch
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)
