"""Tests for simplified Tier Lists (images, rated status, S+/F auto-promotion, and task transfer sync)."""
from datetime import date
import base64
import io
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import mcp_server  # noqa: E402
from core import media_store, tierlist_assets, tierlist_store  # noqa: E402
from core.app_bridge import AppBridge  # noqa: E402
from core.bridges.tasks import crud as tasks_crud  # noqa: E402
from core.onboarding_seed import ensure_onboarding_seed  # noqa: E402
from core.tasks_modules import storage as tasks_storage  # noqa: E402
from services import storage as cfg_storage  # noqa: E402

_TINY_PNG_B64 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class _IsolatedTierlistUpgradeEnv:
    def __init__(self, tmpdir: str):
        self.tmpdir = tmpdir

    def __enter__(self):
        ensure_onboarding_seed(self.tmpdir, today=date(2026, 12, 30), lang="ru")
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


class TestTierlistsUpgrade(unittest.TestCase):
    def test_image_sanitization_local_asset_save_and_no_proideno_written(self):
        self.assertEqual(tierlist_assets.sanitize_image_ref("javascript:alert(1)"), "")
        self.assertEqual(tierlist_assets.sanitize_image_ref("../../secret.png"), "")
        self.assertEqual(tierlist_assets.sanitize_image_ref("https://example.com/a.jpg"), "https://example.com/a.jpg")
        self.assertEqual(tierlist_assets.sanitize_image_ref(".assets/photo.webp"), ".assets/photo.webp")

        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            api = AppBridge()
            cr = api.create_tierlist({"name_ru": "Медийные женщины", "name_en": "Media Women", "icon": "crown", "color": "#EC4899"})
            self.assertEqual(cr["status"], "ok")
            tl_id = cr["tierlist"]["id"]

            saved_img = api.save_tierlist_image(tl_id, "Сидни Суини", data_url=_TINY_PNG_B64)
            self.assertEqual(saved_img["status"], "ok")
            self.assertTrue(saved_img["image"].startswith(".assets/"))
            self.assertTrue(saved_img["image_src"].startswith("file:///"))

            add_res = api.add_media_item(tl_id, {
                "title": "Сидни Суини",
                "status": "completed",
                "rating": 9.5,
                "image": saved_img["image"],
            })
            self.assertEqual(add_res["status"], "ok")

            md_path = os.path.join(tmpdir, "Personal", "TierLists", f"{tl_id}.md")
            with open(md_path, "r", encoding="utf-8") as fh:
                raw_md = fh.read()
            self.assertNotIn("Пройдено", raw_md)
            self.assertIn("Оценено", raw_md)
            self.assertIn("| Картинка |", raw_md)
            self.assertIn(saved_img["image"], raw_md)

            items = api.get_media_items(tl_id)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["image"], saved_img["image"])
            self.assertTrue(items[0]["image_src"].startswith("file:///"))

    def test_update_item_auto_promotes_rating_and_clears_when_moved_to_active(self):
        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            api = AppBridge()
            api.add_media_item("movies", {"title": "Оппенгеймер", "status": "planned", "note": "посмотреть"})
            res = api.update_media_item("movies", "Оппенгеймер", {"rating": 9.1})
            self.assertEqual(res["status"], "ok")
            item = next(m for m in api.get_media_items("movies") if m["title"] == "Оппенгеймер")
            self.assertEqual(item["status"], "completed")
            self.assertAlmostEqual(float(item["rating"]), 9.1, places=1)

            res2 = api.update_media_item("movies", "Оппенгеймер", {"status": "planned"})
            self.assertEqual(res2["status"], "ok")
            item2 = next(m for m in api.get_media_items("movies") if m["title"] == "Оппенгеймер")
            self.assertEqual(item2["status"], "planned")
            self.assertIsNone(item2["rating"])

    def test_transfer_to_media_with_optional_rating_and_clean_search_subtitle(self):
        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            tasks_crud.add_task("Посмотреть Бегущего по лезвию", sphere="Прочее")
            tasks_crud.add_task("Матрица (пересмотр)", sphere="Прочее")
            all_tasks = [t for sec in tasks_crud.get_tasks("All", "") for t in sec["tasks"]]
            t1 = next(t["id"] for t in all_tasks if "Бегущего" in t["title"])
            t2 = next(t["id"] for t in all_tasks if "Матрица" in t["title"])

            api = AppBridge()
            r1 = api.transfer_to_media(t1, "movies", "")
            self.assertEqual(r1["status"], "ok")
            self.assertFalse(r1["rated"])

            r2 = api.transfer_to_media(t2, "movies", "классика", 9.6)
            self.assertEqual(r2["status"], "ok")
            self.assertTrue(r2["rated"])

            movies = api.get_media_items("movies")
            m1 = next(m for m in movies if "Бегущего" in m["title"])
            self.assertEqual(m1["status"], "planned")
            self.assertEqual(m1["note"], "")

            m2 = next(m for m in movies if "Матрица" in m["title"])
            self.assertEqual(m2["status"], "completed")
            self.assertAlmostEqual(float(m2["rating"]), 9.6, places=1)
            self.assertEqual(m2["note"], "классика")

            search = api.global_search("Матрица")
            hit = next(x for x in search["results"] if x["title"] == m2["title"])
            self.assertNotIn("Пройдено", hit["subtitle"])
            self.assertIn("Оценено", hit["subtitle"])

    def test_poster_url_download_ssrf_guard_animated_gif_and_search_providers(self):
        class _FakeResp:
            def __init__(self, status_code=200, headers=None, content=b"", json_data=None):
                self.status_code = status_code
                self.headers = headers or {}
                self.content = content
                self._json = json_data

            def json(self):
                return self._json

        png_raw = base64.b64decode(_TINY_PNG_B64.split(",", 1)[1])
        gif_buf = io.BytesIO()
        try:
            from PIL import Image

            f1 = Image.new("RGB", (4, 4), (255, 0, 0))
            f2 = Image.new("RGB", (4, 4), (0, 255, 0))
            f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2], loop=0)
            gif_raw = gif_buf.getvalue()
        except Exception:
            gif_raw = b""

        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            api = AppBridge()
            for bad_url in ("http://127.0.0.1/secret.png", "http://169.254.169.254/latest.png", "file:///etc/passwd"):
                bad = api.save_tierlist_image("movies", "Test", image_url=bad_url)
                self.assertEqual(bad["status"], "error", f"SSRF URL should be rejected: {bad_url}")

            def _fake_fetch(method, url, headers=None, params=None, **kwargs):
                if url == "https://cdn.example.com/redir.png":
                    return _FakeResp(302, {"location": "http://127.0.0.1/internal.png"}), "direct"
                if url == "https://cdn.example.com/poster.png":
                    return _FakeResp(200, {"content-type": "image/png"}, png_raw), "direct"
                if url == "https://cdn.example.com/anim.gif":
                    return _FakeResp(200, {"content-type": "image/gif"}, gif_raw), "direct"
                if "ru.wikipedia.org" in url:
                    return _FakeResp(200, json_data={
                        "query": {
                            "pages": {
                                "1": {"index": 0, "title": "Марго Робби", "thumbnail": {"source": "https://upload.wikimedia.org/margo.jpg"}},
                                "2": {"index": 1, "title": "SVG Bad", "thumbnail": {"source": "https://upload.wikimedia.org/flag.svg"}},
                            }
                        }
                    }), "direct"
                if "en.wikipedia.org" in url:
                    return _FakeResp(200, json_data={
                        "query": {
                            "pages": {
                                "3": {"index": 0, "title": "Margot Robbie", "thumbnail": {"source": "https://upload.wikimedia.org/margo.jpg"}},
                                "4": {"index": 1, "title": "Margot 2", "thumbnail": {"source": "https://upload.wikimedia.org/margo2.webp"}},
                            }
                        }
                    }), "direct"
                return _FakeResp(200, json_data={}), "direct"

            with patch("services.http_transport.request_with_fallback", side_effect=_fake_fetch):
                redir_bad = api.save_tierlist_image("movies", "Test", image_url="https://cdn.example.com/redir.png")
                self.assertEqual(redir_bad["status"], "error")

                ok_dl = api.save_tierlist_image("movies", "Inception", image_url="https://cdn.example.com/poster.png")
                self.assertEqual(ok_dl["status"], "ok")
                self.assertTrue(ok_dl["image"].startswith(".assets/"))

                if gif_raw:
                    ok_gif = api.save_tierlist_image("movies", "Loop", image_url="https://cdn.example.com/anim.gif")
                    self.assertEqual(ok_gif["status"], "ok")
                    self.assertTrue(ok_gif["image"].endswith(".gif"))

                res = api.search_tierlist_posters("Марго Робби", "custom_women", limit=6)
                self.assertEqual(res["status"], "ok")
                urls = [r["url"] for r in res["results"]]
                self.assertEqual(urls, ["https://upload.wikimedia.org/margo.jpg", "https://upload.wikimedia.org/margo2.webp"])

                from core.tierlist_poster_search import _query_variants
                self.assertEqual(
                    _query_variants("Mushoku Tensei (Реинкарнация безработного — 3 сезон, 2 часть)")[:2],
                    ["Mushoku Tensei", "Реинкарнация безработного"],
                )
                self.assertEqual(_query_variants("ARCANE 2 СЕЗОН")[0], "ARCANE")

    def test_asset_cleanup_shared_dedup_export_and_zoom_api(self):
        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            api = AppBridge()
            tl_dir = os.path.join(tmpdir, "Personal", "TierLists")
            img1 = api.save_tierlist_image("games", "Item A", data_url=_TINY_PNG_B64)
            self.assertEqual(img1["status"], "ok")
            file1 = os.path.join(tl_dir, img1["image"])
            self.assertTrue(os.path.isfile(file1))

            api.add_media_item("games", {"title": "Игра А", "status": "completed", "rating": 9.5, "image": img1["image"]})
            api.add_media_item("movies", {"title": "Фильм Б", "status": "completed", "rating": 8.0, "image": img1["image"]})

            # Export strips local .assets/ links so friend file never carries broken local paths
            exp = api.export_tierlist_markdown("games")
            self.assertEqual(exp["status"], "ok")
            self.assertNotIn(".assets/", exp["content"])

            # Removing item A keeps file1 because Фильм Б still references it
            api.delete_media_item("games", "Игра А")
            self.assertTrue(os.path.isfile(file1))

            # Clearing image on Фильм Б removes orphaned file1 safely
            api.update_media_item("movies", "Фильм Б", {"image": ""})
            self.assertFalse(os.path.isfile(file1))

            z = api.set_ui_zoom("1.12")
            self.assertIn("applied", z)
            self.assertIn("scale", z)
            from services.platform import _win32

            self.assertEqual(_win32.compute_auto_ui_scale(1440, 890), 1.0)
            self.assertEqual(_win32.compute_auto_ui_scale(1920, 1080), 1.12)
            self.assertEqual(_win32.compute_auto_ui_scale(2560, 1440), 1.2)

    def test_paste_tierlist_image_from_clipboard_bitmap_file_list_and_empty(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            api = AppBridge()
            with patch("PIL.ImageGrab.grabclipboard", return_value=None):
                empty_res = api.paste_tierlist_image("games", "Clipboard Test")
                self.assertEqual(empty_res["status"], "empty")

            sample_img = Image.new("RGB", (64, 64), (30, 144, 255))
            with patch("PIL.ImageGrab.grabclipboard", return_value=sample_img):
                bmp_res = api.paste_tierlist_image("games", "Clipboard Test")
                self.assertEqual(bmp_res["status"], "ok")
                self.assertTrue(bmp_res["image"].startswith(".assets/"))

            local_png = os.path.join(tmpdir, "sample_clip.png")
            sample_img.save(local_png, format="PNG")
            with patch("PIL.ImageGrab.grabclipboard", return_value=[local_png]):
                file_res = api.paste_tierlist_image("movies", "File Clip")
                self.assertEqual(file_res["status"], "ok")
                self.assertTrue(file_res["image"].startswith(".assets/"))

    def test_poster_search_filters_imdb_editorial_banners_and_irrelevant_books(self):
        class _LocalFakeResp:
            def __init__(self, status_code=200, json_data=None):
                self.status_code = status_code
                self._json = json_data

            def json(self):
                return self._json

        with tempfile.TemporaryDirectory() as tmpdir, \
             _IsolatedTierlistUpgradeEnv(tmpdir), \
             patch("core.tierlist_assets._grab_darwin_clipboard", return_value=None):
            api = AppBridge()

            def _fake_fetch(method, url, headers=None, params=None, timeout=None):
                u = str(url)
                if "media-imdb.com/suggestion/" in u:
                    return _LocalFakeResp(200, json_data={
                        "d": [
                            {"id": "/family-entertainment-guide/", "l": "Holiday Watch Guide", "i": {"imageUrl": "https://m.media-amazon.com/images/M/MV5BYTU4YTA2NDctNzc3ZS00ZD.jpg"}},
                            {"id": "/best-of/", "l": "Best Of", "i": {"imageUrl": "https://m.media-amazon.com/images/M/MV5BMDFkMjQ2MWMtMTliYi00MW.jpg"}},
                            {"id": "nm0000138", "l": "Leonardo DiCaprio", "i": {"imageUrl": "https://m.media-amazon.com/images/M/MV5BMjI0MTg3MzI0M.jpg"}},
                            {"id": "tt9999999", "qid": "video", "l": "Kill Bill Promo", "i": {"imageUrl": "https://m.media-amazon.com/images/M/promo.jpg"}},
                            {"id": "tt0266697", "qid": "movie", "l": "Kill Bill: Vol. 1", "i": {"imageUrl": "https://m.media-amazon.com/images/M/real_kb._V1_.jpg"}},
                        ]
                    }), "direct"
                if "openlibrary.org/search.json" in u:
                    return _LocalFakeResp(200, json_data={
                        "docs": [
                            {"title": "Hryaschevka", "cover_i": 8174294},
                            {"title": "Посёлок", "cover_i": 1234567},
                        ]
                    }), "direct"
                if "api.fantlab.ru/search-works.json" in u:
                    q_param = (params or {}).get("q", "")
                    if "Препараторы" in q_param:
                        return _LocalFakeResp(200, json_data={"matches": [{"work_id": 1655632, "rusname": "Препараторы", "autor1_rusname": "Яна Летт"}]}), "direct"
                    return _LocalFakeResp(200, json_data={"matches": [{"work_id": 12012, "rusname": "Посёлок", "autor1_rusname": "Кир Булычев"}]}), "direct"
                if "api.fantlab.ru/work/12012/extended" in u:
                    return _LocalFakeResp(200, json_data={"image": "/images/editions/big/5882?r=1", "image_preview": "/images/editions/small/5882?r=1"}), "direct"
                if "api.fantlab.ru/work/1655632/extended" in u:
                    return _LocalFakeResp(200, json_data={"image": None, "editions_blocks": {"10": {"list": [{"edition_id": 369955, "pic_num": 1}]}}}), "direct"
                return _LocalFakeResp(200, json_data={}), "direct"

            with patch("services.http_transport.request_with_fallback", side_effect=_fake_fetch):
                m_res = api.search_tierlist_posters("Kill Bill (Убить Билла)", "movies", limit=6)
                self.assertEqual([r["url"] for r in m_res["results"]], ["https://m.media-amazon.com/images/M/real_kb._V1_UX520_.jpg"])

                b_res = api.search_tierlist_posters("Поселок", "books", limit=6)
                urls = [r["url"] for r in b_res["results"]]
                self.assertIn("https://fantlab.ru/images/editions/big/5882?r=1", urls)
                self.assertIn("https://covers.openlibrary.org/b/id/1234567-L.jpg?default=false", urls)
                self.assertNotIn("https://covers.openlibrary.org/b/id/8174294-L.jpg?default=false", urls)

                e_res = api.search_tierlist_posters("Препараторы", "books", limit=4)
                self.assertIn("https://fantlab.ru/images/editions/big/369955", [r["url"] for r in e_res["results"]])


if __name__ == "__main__":
    unittest.main()
