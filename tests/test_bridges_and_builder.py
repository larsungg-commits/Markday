import os
import re
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.app_bridge import AppBridge
from core.web_builder import INDEX_PATH, build_index_html


class TestBridgesAndWebBuilder(unittest.TestCase):
    def test_web_builder_compiles_cleanly(self):
        res = build_index_html()
        self.assertEqual(res["status"], "ok")
        self.assertTrue(os.path.exists(INDEX_PATH))

    def test_no_ghost_dom_ids_in_js(self):
        build_index_html()
        with open(INDEX_PATH, "r", encoding="utf-8") as f:
            html = f.read()
        html_ids = set(re.findall(r'id=["\']([^"\']+)["\']', html))

        js_dir = os.path.join(BASE_DIR, "web", "js")
        ghost_ids = []
        for fn in os.listdir(js_dir):
            if not fn.endswith(".js"):
                continue
            with open(os.path.join(js_dir, fn), "r", encoding="utf-8") as jf:
                js = jf.read()
            for m in re.findall(r"document\.getElementById\(['\"]([^'\"]+)['\"]\)", js):
                if m not in html_ids:
                    ghost_ids.append((fn, m))
        self.assertEqual(ghost_ids, [], f"Found ghost DOM IDs referenced in JS: {ghost_ids}")

    def test_bridge_endpoints_and_no_legacy_rpg(self):
        api = AppBridge()
        hub = api.get_hub_data()
        self.assertIn("focus_tasks", hub)
        self.assertIn("directions_horizon", hub)
        self.assertEqual(len(hub["directions_horizon"]), 6)
        self.assertIn("media_in_progress", hub)
        stats = hub.get("stats", {})
        for k in ("completed_week", "completed_month", "completed_year", "completed_all", "total_created"):
            self.assertIn(k, stats)
        self.assertEqual(stats["total_created"], stats["total_active"] + stats["completed_all"])
        self.assertLessEqual(stats["completed_today"], stats["completed_week"])
        self.assertLessEqual(stats["completed_week"], stats["completed_all"])
        self.assertLessEqual(stats["completed_month"], stats["completed_year"])
        self.assertLessEqual(stats["completed_year"], stats["completed_all"])
        self.assertNotIn("hero", hub)
        self.assertNotIn("habits", hub)
        self.assertNotIn("finance", hub)

        cal = api.get_calendar_data()
        self.assertIn("days", cal)
        self.assertIn("overdue", cal)
        self.assertIn("unscheduled", cal)

        media = api.get_media_items("all")
        self.assertIn("games", media)
        self.assertNotIn("series", media)  # clean canonical tv_series only

        search = api.global_search("Начало")
        self.assertIn("total", search)
        self.assertIsInstance(search.get("results"), list)
        if (
            os.path.exists(os.path.join(BASE_DIR, "Personal", "TierLists", "movies.md"))
            or os.path.exists(os.path.join(BASE_DIR, "Personal", "Media", "media.md"))
        ):
            self.assertGreaterEqual(search["total"], 1)
        arch_hits = [r for r in search["results"] if r.get("category") == "archive"]
        if arch_hits:
            self.assertIn("filter_direction", arch_hits[0])

        sig_info = api.get_data_signature()
        self.assertIn("sig", sig_info)
        self.assertIn("sync_status", sig_info)
        self.assertGreaterEqual(len(sig_info["sig"].split("|")), 4)

    def test_hub_completed_today_week_forecast_and_activity_pulse(self):
        hub = AppBridge().get_hub_data()
        self.assertIn("completed_today_list", hub)
        self.assertIsInstance(hub["completed_today_list"], list)
        self.assertNotIn("scratchpad", hub)

        wf = hub.get("week_forecast", [])
        self.assertEqual(len(wf), 7)
        for day_item in wf:
            for k in ("iso", "day_num", "weekday", "count", "weight_sum", "heat_level", "is_today"):
                self.assertIn(k, day_item)

        pulse = hub.get("activity_pulse", {})
        self.assertEqual(len(pulse.get("days", [])), 84)
        for k in ("active_days_12w", "total_12w", "last_7d_count", "best_day_count"):
            self.assertIn(k, pulse)

    def test_all_js_pyapi_calls_exist_on_appbridge(self):
        api_methods = set(dir(AppBridge))
        js_dir = os.path.join(BASE_DIR, "web", "js")
        missing = []
        pat = re.compile(r"""pyApi\.call(?:Fresh)?\(\s*['"]([a-zA-Z0-9_]+)['"]""")
        for fn in os.listdir(js_dir):
            if not fn.endswith(".js"):
                continue
            with open(os.path.join(js_dir, fn), encoding="utf-8") as jf:
                for match in pat.findall(jf.read()):
                    if match not in api_methods:
                        missing.append((fn, match))
        self.assertEqual(missing, [], f"Missing AppBridge methods called from JS: {missing}")

    def test_no_monoliths_and_clean_py_compile(self):
        import py_compile

        monoliths = []
        for root, _, files in os.walk(BASE_DIR):
            if any(skip in root for skip in ("__pycache__", "Personal", ".venv", "assets", "build", "dist", "release", "_internal", "build_installer")):
                continue
            for fn in files:
                fp = os.path.join(root, fn)
                if fn.endswith(".py"):
                    py_compile.compile(fp, doraise=True)
                if fn.endswith((".py", ".js", ".css", ".html")) and fn not in ("index.html", "tabs_bundle.css"):
                    with open(fp, encoding="utf-8") as f:
                        line_cnt = len(f.readlines())
                    if line_cnt > 1000:
                        monoliths.append((line_cnt, fn))
        self.assertEqual(monoliths, [], f"Monolith files >1000 lines found: {monoliths}")

    def test_api_js_checks_bridge_methods_before_ready(self):
        api_js_path = os.path.join(BASE_DIR, "web", "js", "api.js")
        with open(api_js_path, "r", encoding="utf-8") as f:
            js = f.read()
        self.assertIn("typeof api.get_hub_data !== 'function'", js)
        self.assertIn("isBridgeReady", js)

    def test_desktop_uses_file_uri_and_inlined_scripts(self):
        with open(os.path.join(BASE_DIR, "desktop_app.py"), "r", encoding="utf-8") as f:
            app_py = f.read()
        self.assertIn("pathlib.Path(web_path).as_uri()", app_py)
        self.assertIn("private_mode=False", app_py)

        build_index_html()
        with open(INDEX_PATH, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn('<script src="js/', html)
        self.assertIn("/* === js/app.js === */", html)

    def test_desktop_enables_webview_context_menu(self):
        from types import SimpleNamespace
        import desktop_app

        self.assertFalse(desktop_app._enable_webview_context_menu(SimpleNamespace(native=None)))
        settings = SimpleNamespace(AreDefaultContextMenusEnabled=False, AreDevToolsEnabled=False)
        fake_win = SimpleNamespace(
            native=SimpleNamespace(
                InvokeRequired=False,
                browser=SimpleNamespace(webview=SimpleNamespace(CoreWebView2=SimpleNamespace(Settings=settings))),
            )
        )
        self.assertTrue(desktop_app._enable_webview_context_menu(fake_win))
        self.assertTrue(settings.AreDefaultContextMenusEnabled)
        self.assertFalse(settings.AreDevToolsEnabled)

    def test_desktop_allows_webview_microphone_permission(self):
        from types import SimpleNamespace
        import desktop_app

        class _State:
            Default = "Default"
            Allow = "Allow"

        mic_args = SimpleNamespace(PermissionKind="Microphone", State=_State.Default, Handled=False)
        self.assertTrue(desktop_app._allow_webview_microphone_permission(mic_args))
        self.assertEqual(mic_args.State, _State.Allow)
        self.assertTrue(mic_args.Handled)

        other_args = SimpleNamespace(PermissionKind="Geolocation", State=_State.Default, Handled=False)
        self.assertFalse(desktop_app._allow_webview_microphone_permission(other_args))
        self.assertEqual(other_args.State, _State.Default)
        self.assertFalse(other_args.Handled)

    def test_tray_status_and_15min_reminder_dedup(self):
        from datetime import datetime
        from types import SimpleNamespace
        import desktop_app

        now = datetime(2026, 12, 2, 17, 50, 0)
        fake_api = SimpleNamespace(
            get_tasks=lambda *args: [
                {
                    "section": "Сегодня",
                    "tasks": [
                        {"id": "t1", "title": "Очная пара", "is_today": True, "is_overdue": False, "due_iso": "2026-12-02", "time": "18:00"},
                        {"id": "t2", "title": "Просрочка", "is_today": False, "is_overdue": True, "due_iso": "2026-12-01", "time": ""},
                        {"id": "t3", "title": "Поздно", "is_today": True, "is_overdue": False, "due_iso": "2026-12-02", "time": "21:00"},
                    ],
                }
            ]
        )
        seen = {("2026-12-01", "old", "10:00")}
        info = desktop_app.compute_tray_status_and_reminders(fake_api, now_dt=now, notified_keys=seen, lang="ru")
        self.assertEqual(info["today"], 2)
        self.assertEqual(info["overdue"], 1)
        self.assertIn("Markday", info["tooltip"])
        self.assertIn("Сегодня: 2", info["tooltip"])
        self.assertIn("Просрочено: 1", info["tooltip"])
        self.assertEqual(len(info["notifications"]), 1)
        self.assertEqual(info["notifications"][0][0], "Скоро по плану")
        self.assertIn("Очная пара", info["notifications"][0][1])

        # Calling again within the 15-min window must not re-fire the same reminder; stale date pruned
        info2 = desktop_app.compute_tray_status_and_reminders(fake_api, now_dt=now, notified_keys=seen, lang="ru")
        self.assertEqual(info2["notifications"], [])
        self.assertFalse(any(k[0] == "2026-12-01" for k in seen))

        # English tray status and reminder localization
        seen_en = set()
        info_en = desktop_app.compute_tray_status_and_reminders(fake_api, now_dt=now, notified_keys=seen_en, lang="en")
        self.assertIn("Today: 2", info_en["tooltip"])
        self.assertIn("Overdue: 1", info_en["tooltip"])
        self.assertEqual(info_en["notifications"][0][0], "Coming up")

    def test_no_inline_event_handlers_in_js_templates(self):
        js_dir = os.path.join(BASE_DIR, "web", "js")
        inline_pat = re.compile(r"\bon(?:click|change|input|keydown|keyup|dragstart|dragover|dragleave|drop)\s*=")
        violations = []
        for fn in os.listdir(js_dir):
            if not fn.endswith(".js"):
                continue
            with open(os.path.join(js_dir, fn), "r", encoding="utf-8") as jf:
                for line_no, line in enumerate(jf, 1):
                    if inline_pat.search(line):
                        violations.append((fn, line_no, line.strip()))
        self.assertEqual(violations, [], f"Dynamic inline handlers found in JS: {violations}")


if __name__ == "__main__":
    unittest.main()
