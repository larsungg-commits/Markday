from datetime import date
import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core import media_store  # noqa: E402
from core.bridges.tasks import archive as tasks_archive, crud as tasks_crud  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import storage as cfg_storage  # noqa: E402


class TestOnboardingAndFrozenPaths(unittest.TestCase):
    def test_seed_creates_valid_non_overwriting_examples(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fixed_day = date(2026, 12, 8)
            res = ensure_onboarding_seed(tmpdir, today=fixed_day)
            self.assertEqual(len(res["created"]), 6)

            tasks_md = os.path.join(tmpdir, "Personal", "Tasks", "tasks.md")
            archive_md = os.path.join(tmpdir, "Personal", "Tasks", "archive.md")
            media_md = os.path.join(tmpdir, "Personal", "Media", "media.md")
            media_arch_md = os.path.join(tmpdir, "Personal", "Media", "media_archive.md")
            guide_md = os.path.join(tmpdir, "Personal", "START_HERE.md")
            cfg_json = os.path.join(tmpdir, "data", "config.json")
            for p in (tasks_md, archive_md, media_md, media_arch_md, guide_md, cfg_json):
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
                cfg_storage.CONFIG_PATH = cfg_json
                tasks_storage.resolve_paths = lambda: None
                tasks_storage.TASKS_FILE = tasks_md
                tasks_storage.ARCHIVE_FILE = archive_md
                tasks_storage.TASKS_JSON_FILE = os.path.join(tmpdir, "Personal", "Tasks", "tasks.json")
                tasks_storage.invalidate_tasks_file_cache()
                media_store.MEDIA_DIR = os.path.join(tmpdir, "Personal", "Media")
                media_store.MEDIA_ACTIVE_FILE = media_md
                media_store.MEDIA_ARCHIVE_FILE = media_arch_md
                media_store.invalidate_media_cache()

                secs = tasks_crud.get_tasks("All", "")
                all_tasks = [t for s in secs for t in s.get("tasks", [])]
                self.assertGreaterEqual(len(all_tasks), 12)
                self.assertTrue(any(t["is_overdue"] for t in all_tasks))
                self.assertTrue(any(t["is_today"] for t in all_tasks))
                self.assertTrue(any(t["is_recurring"] for t in all_tasks))
                self.assertTrue(any(not t["due_iso"] for t in all_tasks))

                arch = tasks_archive.get_archived_tasks()
                self.assertEqual(len(arch["tasks"]), 5)

                active_media = media_store._parse_active_file(media_md)
                self.assertTrue(any(m["status"] == "in_progress" and "28%" in m["note"] for m in active_media))
                arch_media = media_store._parse_archive_file(media_arch_md)
                self.assertEqual(len(arch_media), 3)

                from core.bridges.search_bridge import SearchBridge
                search_res = SearchBridge().global_search("Начало")
                self.assertGreaterEqual(search_res["total"], 1)
            finally:
                cfg_storage.BASE_DIR = orig_cfg_base
                cfg_storage.CONFIG_PATH = orig_cfg_path
                tasks_storage.resolve_paths = orig_resolve
                tasks_storage.TASKS_FILE = orig_tasks_file
                tasks_storage.ARCHIVE_FILE = orig_arch_file
                tasks_storage.TASKS_JSON_FILE = orig_json_file
                tasks_storage.invalidate_tasks_file_cache()
                media_store.MEDIA_DIR = orig_media_dir
                media_store.MEDIA_ACTIVE_FILE = orig_media_active
                media_store.MEDIA_ARCHIVE_FILE = orig_media_arch
                media_store.invalidate_media_cache()
