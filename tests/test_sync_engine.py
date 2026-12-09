import os
import sys
import tempfile
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from services import sync_runner  # noqa: E402
from services.sync_modules import client, engine, state  # noqa: E402


class _DummyDue:
    def __init__(self, date_val, string_val="", is_recurring=False):
        self.date = date_val
        self.string = string_val
        self.is_recurring = is_recurring


class TestSyncEngineAndProxyFallback(unittest.TestCase):
    def test_build_recurring_due_string_anchors_iso_date(self):
        self.assertEqual(
            engine._build_recurring_due_string("every month", "2026-12-04"),
            "every month starting 2026-12-04",
        )
        self.assertEqual(
            engine._build_recurring_due_string("every month starting 2026-12-04", "2026-12-04"),
            "every month starting 2026-12-04",
        )
        self.assertEqual(
            engine._build_recurring_due_string("every week", None),
            "every week",
        )

    def test_fetch_todoist_data_falls_back_from_direct_to_system_proxy(self):
        tried_modes = []

        class _FakeApi:
            def __init__(self, mode):
                self.mode = mode
                self._client = SimpleNamespace(close=lambda: None)

            def get_projects(self):
                if self.mode == "direct":
                    raise RuntimeError("Direct blocked")
                return [[SimpleNamespace(id="p1", name="Inbox", is_inbox_project=True)]]

            def get_sections(self, project_id):
                return [[SimpleNamespace(id="s1", name="Работа")]]

            def get_tasks(self):
                return [[SimpleNamespace(id="t1", content="Test", due=None, section_id="s1", parent_id=None)]]

        def fake_reset(mode=None):
            tried_modes.append(mode)
            return _FakeApi(mode)

        client.invalidate_client_cache()
        with patch.object(client, "get_todoist_token", return_value="tok"), \
             patch.object(client, "get_config", return_value={"proxy": ""}), \
             patch.object(client, "_detect_system_http_proxy", return_value="http://127.0.0.1:12334"), \
             patch.object(client, "reset_api_client", side_effect=fake_reset):
            projects, inbox, sections, tasks = client.fetch_todoist_data(force_refresh=True)

        self.assertEqual(tried_modes, ["direct", "system"])
        self.assertEqual(len(projects), 1)
        self.assertEqual(inbox.id, "p1")
        self.assertEqual(len(tasks), 1)

    def test_merge_concurrent_lines_preserves_user_edits_and_injects_tids(self):
        fresh = [
            "## 🗓 Задачи недели\n",
            "- [ ] Купить молоко (⭐1) (⏳ **05.12**)\n",
            "- [ ] Новая правка пользователя (⭐2) (⏳ **06.12**)\n",
            "- [ ] Старая закрытая (⭐1) <!-- tid:999 -->\n",
        ]
        merged = engine._merge_concurrent_lines(
            fresh,
            injected_tids={"купить молоко": "12345"},
            removed_tids={"999"},
            removed_norms=set(),
        )
        self.assertEqual(len(merged), 3)
        self.assertIn("<!-- tid:12345 -->", merged[1])
        self.assertIn("Новая правка пользователя", merged[2])

    def test_sync_recurring_anchors_due_date_and_does_not_hold_lock_over_http(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = os.path.join(tmpdir, "tasks.md")
            rec_path = os.path.join(tmpdir, "recurring_tasks.md")
            state_path = os.path.join(tmpdir, "todoist_sync_state.json")

            with open(md_path, "w", encoding="utf-8") as f:
                f.write(
                    "## 🗓 Задачи недели\n"
                    "- [ ] **Работа:** Аренда (⭐1) (⏳ **04.12.2026**) (🔁 **every month**) <!-- tid:t1 -->\n"
                )

            remote_task = SimpleNamespace(
                id="t1",
                content="Аренда",
                due=_DummyDue(date(2067, 8, 2), "every month", True),
                section_id="s1",
                parent_id=None,
                priority=1,
            )
            inbox = SimpleNamespace(id="p1", name="Inbox", is_inbox_project=True)
            sec = SimpleNamespace(id="s1", name="Задачи недели")

            update_calls = []
            lock_state_during_http = []

            class _FakeApi:
                def update_task(self, task_id, **kwargs):
                    # Verify FileLock on md_path is NOT held while HTTP update_task executes
                    from core.atomic_io import _THREAD_LOCAL, get_lock_path
                    active = getattr(_THREAD_LOCAL, "active_locks", {})
                    lock_state_during_http.append(get_lock_path(md_path) in active)
                    update_calls.append((task_id, kwargs))
                    return SimpleNamespace(
                        id=task_id,
                        content="Аренда",
                        due=_DummyDue(date(2026, 12, 4), "every month", True),
                    )

                def move_task(self, **kwargs):
                    return True

            fake_api = _FakeApi()
            old_state = engine.SyncState(
                tasks={
                    "аренда": {
                        "content": "Аренда",
                        "todoist_id": "t1",
                        "due_date": "2067-07-02",
                        "recurrence": "every month",
                    }
                }
            )
            saved_states = []

            with patch.object(engine, "MD_FILE", md_path), \
                 patch.object(engine, "RECURRING_MD_FILE", rec_path), \
                 patch.object(engine, "CONFIG_PATH", os.path.join(tmpdir, "missing.json")), \
                 patch.object(engine, "reset_api_client", return_value=fake_api), \
                 patch.object(engine, "get_api", return_value=fake_api), \
                 patch.object(engine, "load_state", return_value=old_state), \
                 patch.object(engine, "save_state", side_effect=lambda s: saved_states.append(s)), \
                 patch.object(engine, "fetch_todoist_data", return_value=([inbox], inbox, [sec], [remote_task])), \
                 patch.object(engine, "fetch_completed_ids_and_keys", return_value=(set(), set(), True)), \
                 patch.object(engine, "get_or_create_section", return_value="s1"), \
                 patch.object(engine, "sync_multi_projects", return_value=set()), \
                 patch.object(engine, "load_tasks_from_file", return_value=[]), \
                 patch.object(engine, "load_tasks_json", return_value=[]), \
                 patch.object(engine, "save_tasks_json", return_value=True), \
                 patch.object(engine, "sync_subtasks_lifecycle", return_value=None), \
                 patch.object(engine, "invalidate_tasks_file_cache", return_value=None):
                res = engine.sync(force_refresh=True)

            self.assertEqual(res["status"], "ok")
            self.assertEqual(lock_state_during_http, [False])
            self.assertEqual(len(update_calls), 1)
            self.assertEqual(update_calls[0][1]["due_string"], "every month starting 2026-12-04")
            self.assertEqual(saved_states[-1].tasks["аренда"]["due_date"], "2026-12-04")

    def test_sync_runner_logs_errors_to_sync_log(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "sync.log")
            with patch.object(sync_runner, "SYNC_LOG_FILE", log_file), \
                 patch("services.sync_modules.engine.sync", side_effect=RuntimeError("Boom proxy")):
                res = sync_runner.run_sync_once(force_refresh=True)

            self.assertEqual(res["status"], "error")
            self.assertEqual(sync_runner.get_sync_status()["last_sync_status"], "error")
            with open(log_file, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertIn("[ERROR] Boom proxy", txt)

    def test_safe_print_never_crashes_on_cp1251_stdout_with_emoji(self):
        import io
        buf = io.BytesIO()
        cp1251_stdout = io.TextIOWrapper(buf, encoding="cp1251", errors="strict")
        with patch("sys.stdout", cp1251_stdout):
            state.safe_print("⬇️ Pulling new tasks to tasks.md: ['Купить молоко']")
            cp1251_stdout.flush()
        out = buf.getvalue().decode("cp1251", errors="replace")
        self.assertIn("Pulling new tasks to tasks.md", out)

    def test_state_and_tokens_share_canonical_parser(self):
        from core.tasks_modules import tokens
        self.assertIs(state.parse_task_line, tokens.parse_task_line)
        self.assertIs(state.normalize_task_key, tokens.normalize_task_key)
        self.assertIs(state.parse_date, tokens.parse_iso_date)
        parsed = tokens.parse_task_line(
            "- [/] **Работа:** Сдать проект (⭐2) (⏳ **05.12.2026**) (⏰ 14:30) (🔁 **every week**) <!-- tid:abc123 -->\n"
        )
        self.assertEqual(parsed["tid"], "abc123")
        self.assertTrue(parsed["is_in_progress"])
        self.assertEqual(parsed["due_date"], "2026-12-05")
        self.assertEqual(parsed["task_time"], "14:30")
        self.assertEqual(parsed["recurring_due"], "every week")
        self.assertEqual(parsed["priority"], 2)


if __name__ == "__main__":
    unittest.main()
