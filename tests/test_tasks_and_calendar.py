import datetime
import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.tasks_modules import loader, storage, tokens
from core.bridges.tasks import archive as tasks_archive
from core.bridges.tasks import crud as tasks_crud
from core.bridges.tasks import time_blocking


class TestTasksAndCalendar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_tasks = storage.TASKS_FILE
        self.orig_rec = storage.RECURRING_TASKS_FILE
        self.orig_arch = storage.ARCHIVE_FILE
        self.orig_json = storage.TASKS_JSON_FILE
        self.orig_cache = storage.CACHE_FILE
        self.orig_resolve = storage.resolve_paths

        storage.TASKS_FILE = os.path.join(self.tmp.name, "tasks.md")
        storage.RECURRING_TASKS_FILE = os.path.join(self.tmp.name, "recurring_tasks.md")
        storage.ARCHIVE_FILE = os.path.join(self.tmp.name, "archive.md")
        storage.TASKS_JSON_FILE = os.path.join(self.tmp.name, "tasks.json")
        storage.CACHE_FILE = os.path.join(self.tmp.name, "tasks_cache.json")
        storage.resolve_paths = lambda: None
        storage.invalidate_tasks_file_cache()

        with open(storage.TASKS_FILE, "w", encoding="utf-8") as f:
            f.write(
                "# Задачи\n\n## 🗓 Задачи недели\n\n## 💰 Работа\n\n## 📚 Учёба\n\n## 🧹 Быт\n\n## 🗓 Прочее\n"
            )

    def tearDown(self):
        storage.TASKS_FILE = self.orig_tasks
        storage.RECURRING_TASKS_FILE = self.orig_rec
        storage.ARCHIVE_FILE = self.orig_arch
        storage.TASKS_JSON_FILE = self.orig_json
        storage.CACHE_FILE = self.orig_cache
        storage.resolve_paths = self.orig_resolve
        storage.invalidate_tasks_file_cache()
        self.tmp.cleanup()

    def test_heatmap_weights_and_levels(self):
        self.assertEqual(loader.compute_task_weight(1, None), 1)
        self.assertEqual(loader.compute_task_weight(2, "10:00-12:30"), 3)
        self.assertEqual(loader.compute_heat_level(0, 0), 0)
        self.assertEqual(loader.compute_heat_level(2, 2), 1)
        self.assertEqual(loader.compute_heat_level(3, 3), 2)
        self.assertEqual(loader.compute_heat_level(4, 4), 3)
        self.assertEqual(loader.compute_heat_level(2, 5), 3)

    def test_add_edit_preserves_tid_complete_and_restore(self):
        today = datetime.date.today().strftime("%Y-%m-%d")
        res = tasks_crud.add_task("Сдать отчет по практике", "Учёба", today, 2)
        self.assertEqual(res["status"], "ok")

        # Inject a Todoist ID manually to verify preservation on edit & time-blocking
        with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        content = content.replace("Сдать отчет по практике", "Сдать отчет по практике")
        lines = content.splitlines(keepends=True)
        for i, ln in enumerate(lines):
            if "Сдать отчет по практике" in ln:
                lines[i] = tokens.inject_todoist_id(ln, "tid_abc123")
        with open(storage.TASKS_FILE, "w", encoding="utf-8") as f:
            f.writelines(lines)
        storage.invalidate_tasks_file_cache()

        sections = tasks_crud.get_tasks("All", "")
        task_obj = sections[0]["tasks"][0]
        self.assertEqual(task_obj["direction"], "Учёба")

        # Assign time via calendar drag-drop
        next_day = (datetime.date.today() + datetime.timedelta(days=2)).strftime("%Y-%m-%d")
        t_res = time_blocking.assign_task_time(task_obj["id"], next_day, "14:00")
        self.assertEqual(t_res["status"], "ok")

        with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
            updated_text = f.read()
        self.assertIn("<!-- tid:tid_abc123 -->", updated_text)
        self.assertIn("⏰ 14:00", updated_text)

        # Complete & verify archive + restore
        c_res = tasks_crud.complete_task(task_obj["id"])
        self.assertEqual(c_res["status"], "ok")
        arch = tasks_archive.get_archived_tasks("All", "All", "")
        self.assertEqual(len(arch["tasks"]), 1)
        self.assertEqual(arch["tasks"][0]["direction"], "Учёба")

        r_res = tasks_archive.restore_archived_task(arch["tasks"][0]["raw_title"])
        self.assertEqual(r_res["status"], "ok")
        self.assertEqual(len(tasks_archive.get_archived_tasks()["tasks"]), 0)
        self.assertEqual(len(tasks_crud.get_tasks("All", "")), 1)

    def test_in_progress_task_always_surfaces_in_in_progress_bucket(self):
        from core.bridges.hub_bridge import HubBridge

        today = datetime.date.today().strftime("%Y-%m-%d")
        tasks_crud.add_task("Задача на сегодня в работе", "Работа", today, 1)
        t = tasks_crud.get_tasks("All", "")[0]["tasks"][0]
        res = tasks_crud.toggle_task_in_progress(t["id"], t["raw_title"])
        self.assertEqual(res["status"], "ok")

        orig_get_tasks = tasks_crud.get_tasks
        self.assertTrue(orig_get_tasks("All", "")[0]["tasks"][0]["is_in_progress"])
        hub = HubBridge().get_hub_data()
        focus = next(x for x in hub["focus_tasks"] if x["title"] == "Задача на сегодня в работе")
        self.assertTrue(focus["is_in_progress"])
        self.assertEqual(focus["bucket"], "in_progress")
        self.assertEqual(hub["stats"]["today_count"], 1)

    def test_sync_secrets_isolated_to_v2_and_socks_proxy_sanitized(self):
        from services import secrets, sync as sync_facade
        from services.sync_modules import client, engine

        self.assertTrue(callable(sync_facade.sync))
        self.assertTrue(callable(engine.sync))
        self.assertEqual(secrets._SERVICE_NAME, "Markday")
        self.assertIn("LifeOS_v2", secrets._LEGACY_SERVICE_NAMES)
        orig_all = os.environ.get("ALL_PROXY")
        orig_https = os.environ.get("HTTPS_PROXY")
        try:
            os.environ["ALL_PROXY"] = "socks5://127.0.0.1:12334"
            os.environ["HTTPS_PROXY"] = "http://127.0.0.1:12334"
            client._sanitize_proxy_env()
            self.assertNotIn("ALL_PROXY", os.environ)
            self.assertEqual(os.environ.get("HTTPS_PROXY"), "http://127.0.0.1:12334")
        finally:
            if orig_all is not None:
                os.environ["ALL_PROXY"] = orig_all
            else:
                os.environ.pop("ALL_PROXY", None)
            if orig_https is not None:
                os.environ["HTTPS_PROXY"] = orig_https
            else:
                os.environ.pop("HTTPS_PROXY", None)

    def test_edit_task_persists_local_path_only_in_json(self):
        today = datetime.date.today().strftime("%Y-%m-%d")
        tasks_crud.add_task("Сдать практику", "Учёба", today, 1)
        sec = tasks_crud.get_tasks("All", "")
        t = sec[0]["tasks"][0]
        target_dir = r"C:\Projects\SampleFolder"

        res = tasks_crud.edit_task(
            t["id"], "Сдать практику", "Учёба", today, 1, t["raw_title"], "", "", local_path=target_dir
        )
        self.assertEqual(res["status"], "ok")

        updated = tasks_crud.get_tasks("All", "")[0]["tasks"][0]
        self.assertEqual(updated["local_path"], target_dir)
        with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
            self.assertNotIn("SampleFolder", f.read())

    def test_checked_tasks_ignored_and_subtasks_synced_without_orphans(self):
        today = datetime.date.today()
        today_str = today.strftime("%d.%m.%Y")
        far_str = (today + datetime.timedelta(days=20)).strftime("%d.%m.%Y")
        with open(storage.TASKS_FILE, "w", encoding="utf-8") as f:
            f.write(
                "# Задачи\n\n## 🗓 Задачи недели\n"
                f"- [ ] **Работа:** Срочная с шагами (⏳ **{today_str}**) (⭐1)\n"
                "    - [ ] Шаг 1\n"
                f"- [ ] **Работа:** Дальняя с шагами (⏳ **{far_str}**) (⭐1)\n"
                "    - [ ] Шаг дальний\n"
                "- [x] **Работа:** Уже отмеченная вручную (⭐1)\n"
                "\n## 💰 Работа\n"
            )
        storage.invalidate_tasks_file_cache()

        secs = tasks_crud.get_tasks("All", "")
        titles = [t["title"] for s in secs for t in s["tasks"]]
        self.assertNotIn("Уже отмеченная вручную", titles)
        self.assertIn("Срочная с шагами", titles)
        self.assertIn("Дальняя с шагами", titles)

        # After auto-migration in get_tasks, 'Дальняя с шагами' and its subtask moved out of 'Задачи недели'
        with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
            migrated = f.read()
        week_block = migrated.split("## 💰 Работа")[0]
        self.assertNotIn("Шаг дальний", week_block)
        self.assertIn("Шаг дальний", migrated.split("## 💰 Работа")[1])

        urgent = next(t for s in secs for t in s["tasks"] if t["title"] == "Срочная с шагами")
        add_sub = tasks_crud.add_subtask(urgent["id"], "Шаг 2")
        self.assertEqual(add_sub["status"], "ok")
        tasks_crud.toggle_subtask_checked(urgent["id"], add_sub["subtask"]["id"])
        with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
            after_sub = f.read()
        self.assertIn("    - [x] Шаг 2", after_sub)

        tasks_crud.complete_task(urgent["id"])
        with open(storage.TASKS_FILE, "r", encoding="utf-8") as f:
            after_complete = f.read()
        self.assertNotIn("Шаг 1", after_complete)
        self.assertNotIn("Шаг 2", after_complete)

    def test_assign_task_time_preserves_time_and_unassign_date(self):
        today = datetime.date.today().strftime("%Y-%m-%d")
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
        tasks_crud.add_task("Визит к врачу", "Здоровье", today, 2, task_time="18:20")
        t = tasks_crud.get_tasks("All", "")[0]["tasks"][0]

        res_move = time_blocking.assign_task_time(t["id"], tomorrow, None)
        self.assertEqual(res_move["status"], "ok")
        moved = tasks_crud.get_tasks("All", "")[0]["tasks"][0]
        self.assertEqual(moved["due_iso"], tomorrow)
        self.assertEqual(moved["time"], "18:20")

        res_unassign = time_blocking.unassign_task_date(t["id"])
        self.assertEqual(res_unassign["status"], "ok")
        unassigned = tasks_crud.get_tasks("All", "")[0]["tasks"][0]
        self.assertEqual(unassigned["due_iso"], "")
        self.assertFalse(unassigned["time"])

    def test_archive_exact_match_for_long_similar_titles(self):
        prefix = "Очень длинное повторяющееся название задачи которое превышает шестьдесят символов"
        line1 = f"- [x] **Быт:** {prefix} первый вариант (Выполнено: 01.12.2026)\n"
        line2 = f"- [x] **Быт:** {prefix} второй вариант (Выполнено: 02.12.2026)\n"
        with open(storage.ARCHIVE_FILE, "w", encoding="utf-8") as f:
            f.write("# 📦 Архив\n\n## 📅 Декабрь 2026\n\n" + line1 + line2)
        storage.invalidate_tasks_file_cache()

        arch = tasks_archive.get_archived_tasks("All", "All", "")
        second = next(t for t in arch["tasks"] if "второй вариант" in t["title"])
        res = tasks_archive.delete_archived_task(second["raw_title"])
        self.assertEqual(res["status"], "ok")
        arch_after = tasks_archive.get_archived_tasks("All", "All", "")
        self.assertEqual(len(arch_after["tasks"]), 1)
        self.assertIn("первый вариант", arch_after["tasks"][0]["title"])


if __name__ == "__main__":
    unittest.main()
