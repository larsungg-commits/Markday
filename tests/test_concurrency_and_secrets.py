import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.atomic_io import AtomicFileLock, get_lock_path  # noqa: E402
from core.tasks_modules import storage  # noqa: E402
from services import secrets, settings_service  # noqa: E402


class TestConcurrencyAndSecrets(unittest.TestCase):
    def test_lock_files_isolated_inside_data_locks_and_per_file_concurrency(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            file_a = os.path.join(tmpdir, "a.md")
            file_b = os.path.join(tmpdir, "b.md")
            open(file_a, "w", encoding="utf-8").close()
            open(file_b, "w", encoding="utf-8").close()

            lock_a = get_lock_path(file_a)
            self.assertIn(os.path.join("data", ".locks"), lock_a)
            self.assertFalse(os.path.exists(file_a + ".oslock"))

            entered_a = threading.Event()
            release_a = threading.Event()
            b_elapsed = []

            def hold_a():
                with AtomicFileLock(file_a):
                    entered_a.set()
                    release_a.wait(timeout=2.0)

            t_a = threading.Thread(target=hold_a)
            t_a.start()
            self.assertTrue(entered_a.wait(timeout=1.0))

            t0 = time.perf_counter()
            with AtomicFileLock(file_b):
                b_elapsed.append(time.perf_counter() - t0)
            release_a.set()
            t_a.join(timeout=1.0)

            # Per-file locks: holding file_a must not stall file_b
            self.assertLess(b_elapsed[0], 0.25)

    def test_load_tasks_json_returns_independent_deep_copies(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_json_file = storage.TASKS_JSON_FILE
            orig_cache = storage._tasks_json_cache
            orig_mtime = storage._tasks_json_mtime
            try:
                storage.TASKS_JSON_FILE = os.path.join(tmpdir, "tasks.json")
                storage._tasks_json_cache = None
                storage._tasks_json_mtime = -1.0

                sample = [{"id": "1", "content": "Test", "checked": False, "subtasks": [{"id": "s1", "content": "sub", "checked": False}]}]
                storage.save_tasks_json(sample)

                first = storage.load_tasks_json()
                first[0]["subtasks"].append({"id": "s2", "content": "mutated", "checked": True})
                first[0]["content"] = "Changed"

                second = storage.load_tasks_json()
                self.assertEqual(second[0]["content"], "Test")
                self.assertEqual(len(second[0]["subtasks"]), 1)
            finally:
                storage.TASKS_JSON_FILE = orig_json_file
                storage._tasks_json_cache = orig_cache
                storage._tasks_json_mtime = orig_mtime

    def test_save_settings_strips_plaintext_token_when_secure_store_succeeds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"user_name": "TestUser", "todoist_token": "old_plain"}, f)

            saved_secret = {}

            def fake_get_cfg():
                with open(cfg_path, "r", encoding="utf-8") as rf:
                    return json.load(rf)

            def fake_save_cfg(data):
                with open(cfg_path, "w", encoding="utf-8") as wf:
                    json.dump(data, wf)
                return True

            with patch.object(secrets, "_HAS_KEYRING", False), \
                 patch.object(secrets, "_write_win32cred", side_effect=lambda k, v: saved_secret.update({k: v}) or True), \
                 patch.object(secrets, "get_config", side_effect=fake_get_cfg), \
                 patch.object(secrets, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "get_config", side_effect=fake_get_cfg), \
                 patch.object(settings_service, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "CONFIG_PATH", cfg_path):
                res = settings_service.save_settings({"todoist_token": "new_secret_tok", "theme": "dark"})

            self.assertEqual(res["status"], "ok")
            self.assertEqual(saved_secret.get("todoist_api_token"), "new_secret_tok")
            with open(cfg_path, "r", encoding="utf-8") as rf:
                on_disk = json.load(rf)
            self.assertNotIn("todoist_token", on_disk)
            self.assertNotIn("todoist_api_token", on_disk)

    def test_get_settings_masks_token_and_clear_todoist_token_deletes_secret(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"user_name": "TestUser", "todoist_token": "plain_tok"}, f)

            def fake_get_cfg():
                with open(cfg_path, "r", encoding="utf-8") as rf:
                    return json.load(rf)

            def fake_save_cfg(data):
                with open(cfg_path, "w", encoding="utf-8") as wf:
                    json.dump(data, wf)
                return True

            with patch.object(secrets, "_HAS_KEYRING", False), \
                 patch.object(secrets, "_HAS_WIN32CRED", False), \
                 patch.object(secrets, "get_config", side_effect=fake_get_cfg), \
                 patch.object(secrets, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "get_config", side_effect=fake_get_cfg), \
                 patch.object(settings_service, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "CONFIG_PATH", cfg_path):
                cfg_view = settings_service.get_settings()
                self.assertEqual(cfg_view["todoist_token"], "")
                self.assertTrue(cfg_view["has_todoist_token"])

                res = settings_service.save_settings({"clear_todoist_token": True})
                self.assertEqual(res["status"], "ok")
                cfg_after = settings_service.get_settings()
                self.assertFalse(cfg_after["has_todoist_token"])

    def test_save_and_get_language_setting(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"theme": "dark"}, f)

            def fake_get_cfg():
                with open(cfg_path, "r", encoding="utf-8") as rf:
                    return json.load(rf)

            def fake_save_cfg(data):
                with open(cfg_path, "w", encoding="utf-8") as wf:
                    json.dump(data, wf)
                return True

            with patch.object(secrets, "get_todoist_token", return_value=""), \
                 patch.object(settings_service, "get_todoist_token", return_value=""), \
                 patch.object(settings_service, "get_config", side_effect=fake_get_cfg), \
                 patch.object(settings_service, "save_config", side_effect=fake_save_cfg), \
                 patch.object(settings_service, "CONFIG_PATH", cfg_path):
                self.assertEqual(settings_service.save_settings({"language": "en"})["status"], "ok")
                self.assertEqual(settings_service.get_settings()["language"], "en")
                self.assertEqual(settings_service.save_settings({"language": "ru"})["status"], "ok")
                self.assertEqual(settings_service.get_settings()["language"], "ru")

    def test_get_tasks_indexed_lookup_scales_linearly(self):
        from core.bridges.tasks import crud as tasks_crud
        from core.tasks_modules import tokens

        with tempfile.TemporaryDirectory() as tmpdir:
            orig_tasks = storage.TASKS_FILE
            orig_rec = storage.RECURRING_TASKS_FILE
            orig_json = storage.TASKS_JSON_FILE
            orig_cache = storage.CACHE_FILE
            orig_resolve = storage.resolve_paths
            try:
                storage.TASKS_FILE = os.path.join(tmpdir, "tasks.md")
                storage.RECURRING_TASKS_FILE = os.path.join(tmpdir, "recurring_tasks.md")
                storage.TASKS_JSON_FILE = os.path.join(tmpdir, "tasks.json")
                storage.CACHE_FILE = os.path.join(tmpdir, "tasks_cache.json")
                storage.resolve_paths = lambda: None
                storage.invalidate_tasks_file_cache()

                lines = ["# Задачи\n\n## 💰 Работа\n"]
                json_rows = []
                for i in range(300):
                    title = f"Задача номер {i}"
                    lines.append(f"- [ ] **Работа:** {title} (⭐1) (⏳ **05.12.2026**)\n")
                    json_rows.append({"id": f"id-{i}", "content": tokens.clean_task_display_text(title), "checked": False, "subtasks": []})
                with open(storage.TASKS_FILE, "w", encoding="utf-8") as f:
                    f.writelines(lines)
                storage.save_tasks_json(json_rows)

                t0 = time.perf_counter()
                secs = tasks_crud.get_tasks("All", "")
                elapsed = time.perf_counter() - t0
                self.assertEqual(sum(len(s["tasks"]) for s in secs), 300)
                self.assertLess(elapsed, 0.5)
            finally:
                storage.TASKS_FILE = orig_tasks
                storage.RECURRING_TASKS_FILE = orig_rec
                storage.TASKS_JSON_FILE = orig_json
                storage.CACHE_FILE = orig_cache
                storage.resolve_paths = orig_resolve
                storage.invalidate_tasks_file_cache()


if __name__ == "__main__":
    unittest.main()
