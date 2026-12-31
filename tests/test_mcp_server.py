from datetime import date
import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import mcp_server  # noqa: E402
from core import mcp_tools, media_store, tierlist_store  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import settings_service, storage as cfg_storage  # noqa: E402


class TestMcpServerAndTools(unittest.TestCase):
    def test_protocol_and_tools_end_to_end_isolated(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ensure_onboarding_seed(tmpdir, today=date(2026, 12, 9), lang="en")
            orig_base = cfg_storage.BASE_DIR
            orig_data = cfg_storage.DATA_DIR
            orig_cfg = cfg_storage.CONFIG_PATH
            orig_tasks_file = tasks_storage.TASKS_FILE
            orig_arch_file = tasks_storage.ARCHIVE_FILE
            orig_json_file = tasks_storage.TASKS_JSON_FILE
            orig_media_dir = media_store.MEDIA_DIR
            orig_media_active = media_store.MEDIA_ACTIVE_FILE
            orig_media_arch = media_store.MEDIA_ARCHIVE_FILE
            try:
                mcp_server.configure_base_dir(tmpdir)
                tasks_storage.invalidate_tasks_file_cache(reset_config=True)
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

                # Protocol handshake & metadata
                init_resp = mcp_server.handle_jsonrpc_message({
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {}},
                })
                self.assertEqual(init_resp["result"]["protocolVersion"], "2025-03-26")
                self.assertEqual(init_resp["result"]["serverInfo"]["name"], "markday")

                self.assertIsNone(mcp_server.handle_jsonrpc_message({
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                }))
                self.assertEqual(
                    mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"],
                    {},
                )
                err_resp = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 3, "method": "nope"})
                self.assertEqual(err_resp["error"]["code"], -32601)

                tools_resp = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
                tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
                self.assertEqual(len(tool_names), 17)
                self.assertIn("get_today_summary", tool_names)
                self.assertIn("edit_task", tool_names)
                self.assertIn("add_subtask", tool_names)
                self.assertIn("toggle_subtask", tool_names)
                self.assertIn("list_tierlists", tool_names)
                self.assertIn("create_tierlist", tool_names)
                self.assertIn("compare_shared_tierlist", tool_names)
                self.assertIn("match_tierlist_aliases", tool_names)
                self.assertIn("search_markday", tool_names)

                res_list = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 5, "method": "resources/list"})
                uris = [r["uri"] for r in res_list["result"]["resources"]]
                self.assertIn("markday://tasks", uris)
                self.assertIn("markday://tierlists", uris)
                self.assertIn("markday://tierlist/games", uris)
                res_read = mcp_server.handle_jsonrpc_message({
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "resources/read",
                    "params": {"uri": "markday://tasks"},
                })
                self.assertEqual(res_read["result"]["contents"][0]["mimeType"], "text/markdown")
                self.assertIn("Markday", res_read["result"]["contents"][0]["text"])
                tl_res = mcp_server.handle_jsonrpc_message({
                    "jsonrpc": "2.0",
                    "id": 601,
                    "method": "resources/read",
                    "params": {"uri": "markday://tierlist/games"},
                })
                self.assertIn("Игры", tl_res["result"]["contents"][0]["text"])

                # Add task with EN sphere alias -> stored under canonical Работа
                add_call = mcp_server.handle_jsonrpc_message({
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {
                        "name": "add_task",
                        "arguments": {
                            "title": "MCP Pipeline Check",
                            "sphere": "Work",
                            "due": "2026-12-10",
                            "priority": 2,
                            "task_time": "15:30",
                        },
                    },
                })
                self.assertFalse(add_call["result"]["isError"])

                listed, is_err = mcp_tools.dispatch_tool("list_tasks", {"sphere": "Work", "query": "MCP Pipeline Check"})
                self.assertFalse(is_err)
                self.assertEqual(listed["count"], 1)
                task_item = listed["tasks"][0]
                self.assertEqual(task_item["sphere"], "Работа")
                self.assertEqual(task_item["due_iso"], "2026-12-10")
                self.assertEqual(task_item["time"], "15:30")

                # Reschedule and verify
                resched, is_err = mcp_tools.dispatch_tool(
                    "reschedule_task",
                    {"task_id": task_item["id"], "due": "2026-12-11"},
                )
                self.assertFalse(is_err)
                self.assertEqual(resched["status"], "ok")
                listed2, _ = mcp_tools.dispatch_tool("list_tasks", {"query": "MCP Pipeline Check"})
                self.assertEqual(listed2["tasks"][0]["due_iso"], "2026-12-11")
                self.assertEqual(listed2["tasks"][0]["time"], "15:30")

                # Partial edit_task preserves omitted due/time while switching sphere to Здоровье
                edited, is_err = mcp_tools.dispatch_tool(
                    "edit_task",
                    {"task_id_or_title": task_item["id"], "sphere": "Health", "title": "MCP Pipeline Updated"},
                )
                self.assertFalse(is_err)
                self.assertEqual(edited["status"], "ok")
                listed_edit, _ = mcp_tools.dispatch_tool("list_tasks", {"query": "MCP Pipeline Updated"})
                self.assertEqual(listed_edit["count"], 1)
                self.assertEqual(listed_edit["tasks"][0]["sphere"], "Здоровье")
                self.assertEqual(listed_edit["tasks"][0]["due_iso"], "2026-12-11")
                self.assertEqual(listed_edit["tasks"][0]["time"], "15:30")

                # Add and toggle subtask
                sub_add, is_err = mcp_tools.dispatch_tool(
                    "add_subtask",
                    {"task_id_or_title": task_item["id"], "subtask_title": "Bring documents"},
                )
                self.assertFalse(is_err)
                self.assertEqual(sub_add["status"], "ok")
                sub_tog, is_err = mcp_tools.dispatch_tool(
                    "toggle_subtask",
                    {"task_id_or_title": task_item["id"], "subtask_id_or_title": "Bring documents"},
                )
                self.assertFalse(is_err)
                self.assertTrue(sub_tog["checked"])
                listed_sub, _ = mcp_tools.dispatch_tool("list_tasks", {"query": "MCP Pipeline Updated"})
                self.assertTrue(any(s["content"] == "Bring documents" and s["checked"] for s in listed_sub["tasks"][0]["subtasks"]))

                # Complete task
                comp, is_err = mcp_tools.dispatch_tool("complete_task", {"task_id_or_title": task_item["id"]})
                self.assertFalse(is_err)
                self.assertEqual(comp["status"], "ok")
                listed3, _ = mcp_tools.dispatch_tool("list_tasks", {"query": "MCP Pipeline Updated"})
                self.assertEqual(listed3["count"], 0)

                # Media tools + "series" normalization
                m_add, is_err = mcp_tools.dispatch_tool(
                    "add_media",
                    {"category": "series", "title": "Severance", "status": "in_progress", "note": "S2E1"},
                )
                self.assertFalse(is_err)
                self.assertEqual(m_add["status"], "ok")
                m_upd, is_err = mcp_tools.dispatch_tool(
                    "update_media_progress",
                    {"category": "series", "title": "Severance", "note": "S2E4"},
                )
                self.assertFalse(is_err)
                m_list, is_err = mcp_tools.dispatch_tool("list_media", {"category": "series", "status": "in_progress"})
                self.assertFalse(is_err)
                self.assertTrue(any(m["title"] == "Severance" and m["note"] == "S2E4" for m in m_list["items"]))

                # Custom Tier Lists + friend comparison + MCP alias linking
                ctl, is_err = mcp_tools.dispatch_tool(
                    "create_tierlist",
                    {"name_ru": "Рестораны", "name_en": "Restaurants", "emoji": "🍽️"},
                )
                self.assertFalse(is_err)
                self.assertEqual(ctl["tierlist"]["id"], "restaurants")

                cm_add, is_err = mcp_tools.dispatch_tool(
                    "add_media",
                    {"category": "Рестораны", "title": "Osteria Mario", "rating": 9.2, "status": "completed"},
                )
                self.assertFalse(is_err)
                ltl, is_err = mcp_tools.dispatch_tool("list_tierlists", {})
                self.assertFalse(is_err)
                self.assertTrue(any(t["id"] == "restaurants" and t["count"] == 1 for t in ltl["tierlists"]))

                imp = tierlist_store.import_shared_tierlist(
                    "# 🎬 Movies\n## 🏆 Архив\n| Название | Статус | Оценка | Дата | Заметка |\n| :--- | :--- | :---: | :--- | :--- |\n| Dream Thieves | Пройдено | 8.5 | 2026-12-01 | Great |\n",
                    author="Sam",
                    target_id="movies",
                )
                self.assertEqual(imp["status"], "ok")
                shared_id = imp["shared"]["id"]
                cmp_res, is_err = mcp_tools.dispatch_tool("compare_shared_tierlist", {"shared_id": shared_id})
                self.assertFalse(is_err)
                self.assertEqual(cmp_res["stats"]["matched"], 0)
                lnk_res, is_err = mcp_tools.dispatch_tool(
                    "match_tierlist_aliases",
                    {"shared_id": shared_id, "aliases": {"Dream Thieves": "Inception"}},
                )
                self.assertFalse(is_err)
                cmp2, is_err = mcp_tools.dispatch_tool("compare_shared_tierlist", {"shared_id": shared_id})
                self.assertFalse(is_err)
                self.assertEqual(cmp2["stats"]["matched"], 1)

                # Today summary, Search & Storage info
                summary, is_err = mcp_tools.dispatch_tool("get_today_summary", {})
                self.assertFalse(is_err)
                self.assertIn("overdue", summary)
                self.assertIn("stats", summary)

                search_res, is_err = mcp_tools.dispatch_tool("search_markday", {"query": "Severance"})
                self.assertFalse(is_err)
                self.assertGreaterEqual(search_res["total"], 1)

                storage_info, is_err = mcp_tools.dispatch_tool("get_storage_info", {})
                self.assertFalse(is_err)
                self.assertTrue(storage_info["data_dir"].startswith(os.path.normpath(tmpdir)))

                # Verify settings exposes MCP snippet
                mcp_cfg = settings_service.get_mcp_config()
                parsed_snippet = json.loads(mcp_cfg["snippet_json"])
                self.assertIn("markday", parsed_snippet["mcpServers"])
            finally:
                cfg_storage.BASE_DIR = orig_base
                cfg_storage.DATA_DIR = orig_data
                cfg_storage.CONFIG_PATH = orig_cfg
                tasks_storage.TASKS_FILE = orig_tasks_file
                tasks_storage.ARCHIVE_FILE = orig_arch_file
                tasks_storage.TASKS_JSON_FILE = orig_json_file
                tasks_storage.invalidate_tasks_file_cache(reset_config=True)
                media_store.MEDIA_DIR = orig_media_dir
                media_store.MEDIA_ACTIVE_FILE = orig_media_active
                media_store.MEDIA_ARCHIVE_FILE = orig_media_arch
                tierlist_store.invalidate_tierlist_cache(reset_config=True)
                media_store.invalidate_media_cache(reset_config=True)

    def test_stdio_subprocess_clean_jsonrpc_stream(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ensure_onboarding_seed(tmpdir, today=date(2026, 12, 9), lang="en")
            req_lines = "\n".join([
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_storage_info", "arguments": {}}}),
            ]) + "\n"

            proc = subprocess.Popen(
                [sys.executable, os.path.join(BASE_DIR, "mcp_server.py"), "--base-dir", tmpdir],
                cwd=os.path.dirname(tmpdir),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            out_bytes, err_bytes = proc.communicate(req_lines.encode("utf-8"), timeout=15)
            self.assertEqual(proc.returncode, 0, msg=err_bytes.decode("utf-8", errors="replace"))

            out_lines = [ln for ln in out_bytes.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(out_lines), 3, msg=f"Unexpected stdout lines: {out_lines}")
            frames = [json.loads(ln) for ln in out_lines]
            self.assertEqual(frames[0]["id"], 1)
            self.assertEqual(frames[1]["id"], 2)
            self.assertEqual(len(frames[1]["result"]["tools"]), 17)
            self.assertEqual(frames[2]["id"], 3)
            self.assertFalse(frames[2]["result"]["isError"])
            payload = json.loads(frames[2]["result"]["content"][0]["text"])
            self.assertEqual(os.path.normcase(payload["data_dir"]), os.path.normcase(os.path.join(tmpdir, "Personal")))


if __name__ == "__main__":
    unittest.main()
