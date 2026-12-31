"""Public keyless poster and photo search providers for Markday Tier Lists."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any
import urllib.parse

from services import http_transport


_UA_HEADERS = {
    "User-Agent": "Markday/2.1 (https://github.com/larsungg-commits/Markday; larsungg@users.noreply.github.com)",
    "Accept": "application/json",
}
_RASTER_EXT_RE = re.compile(r"\.(png|jpe?g|webp|gif)(\?.*)?$", re.IGNORECASE)
_IMDB_BLOCKED_TITLES = frozenset({"best of", "holiday watch guide", "watch guide", "imdb", "trending trailers"})
_IMDB_BLOCKED_IMG_TOKENS = ("MV5BYTU4YTA2NDctNzc3ZS00", "MV5BMDFkMjQ2MWMtMTliYi00")
_BOOK_NOISE_WIKI_RE = re.compile(r"(пос[её]лок\s+городского\s+типа|село\b|деревн|муниципальн|район\b|область\b|уезд\b)", re.IGNORECASE)
_NOISE_RE = re.compile(
    r"\b(сериал|фильм|аниме|манга|книга|игра|bbc|все\s+части|part\s*\d+|season\s*\d+|\d+\s*сезон(?:,\s*\d+\s*часть)?|\d+\s*часть)\b",
    re.IGNORECASE,
)


def _clean_fragment(text: str) -> str:
    cleaned = _NOISE_RE.sub(" ", str(text or ""))
    cleaned = re.sub(r"\s+\d+\s*/\s*\d+\s*$", "", cleaned)
    cleaned = re.sub(r"[—–\-:,/]+\s*$", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned


def _query_variants(raw_query: str) -> list[str]:
    """Extracts primary/alternate title variants (strips brackets, pipes, and season/media suffixes)."""
    q = str(raw_query or "").strip()
    if not q:
        return []
    candidates: list[str] = []
    seen_low: set[str] = set()

    def _push(val: str) -> None:
        v = str(val or "").strip()
        if v and len(v) >= 2 and v.lower() not in seen_low:
            seen_low.add(v.lower())
            candidates.append(v)

    paren_parts = re.findall(r"\(([^)]+)\)", q)
    main_part = re.sub(r"\([^)]*\)", " ", q).strip()
    split_parts = []
    for chunk in [main_part, *paren_parts]:
        for sub in re.split(r"\s*[|/&]\s*", chunk):
            if sub.strip():
                split_parts.append(sub.strip())
    if "," in main_part and main_part.count(",") == 1:
        left, right = [x.strip() for x in main_part.split(",", 1)]
        if left and right:
            split_parts.append(f"{right} {left}")

    for part in [main_part, *paren_parts, *split_parts, q]:
        _push(_clean_fragment(part))
        _push(part)
    return candidates[:4] or [q]


def _fetch_json(url: str, params: dict | None = None, timeout: float = 6.5) -> dict | list | None:
    try:
        resp, _ = http_transport.request_with_fallback("GET", url, headers=_UA_HEADERS, params=params, timeout=timeout)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception:
        return None


def _is_raster_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u.startswith(("https://", "http://")) or ".svg" in u.lower():
        return False
    low = u.lower()
    return bool(
        _RASTER_EXT_RE.search(u)
        or any(dom in low for dom in ("mzstatic.com", "steamstatic.com", "openlibrary.org", "media-amazon.com", "shikimori.", "fantlab.ru"))
    )


def _norm_tokens(text: str) -> set[str]:
    norm = re.sub(r"[^\w\s]+", " ", str(text or "").lower().replace("ё", "е"))
    return {t for t in norm.split() if len(t) >= 2}


def _title_has_overlap(query: str, candidate: str) -> bool:
    q_toks = _norm_tokens(query)
    c_toks = _norm_tokens(candidate)
    if not q_toks or not c_toks:
        return False
    if q_toks & c_toks:
        return True
    # Also match common stem overlap (e.g. Russian declensions like "Посёлка" vs "Посёлок")
    return any(qt[:4] == ct[:4] for qt in q_toks if len(qt) >= 4 for ct in c_toks if len(ct) >= 4)


def _search_wikipedia(query: str, lang: str = "ru", limit: int = 5) -> list[dict[str, str]]:
    data = _fetch_json(
        f"https://{lang}.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": limit,
            "prop": "pageimages",
            "piprop": "thumbnail",
            "pithumbsize": 520,
            "format": "json",
        },
    )
    if not isinstance(data, dict):
        return []
    pages = list(((data.get("query") or {}).get("pages") or {}).values())
    pages.sort(key=lambda p: p.get("index", 999))
    out: list[dict[str, str]] = []
    for p in pages:
        src = ((p.get("thumbnail") or {}).get("source") or "").strip()
        if not _is_raster_url(src):
            continue
        out.append({"url": src, "thumb_url": src, "title": str(p.get("title") or query), "source": f"Wiki {lang.upper()}"})
    return out


def _search_wikimedia_commons(query: str, limit: int = 5) -> list[dict[str, str]]:
    data = _fetch_json(
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrsearch": query,
            "gsrlimit": limit,
            "prop": "imageinfo",
            "iiprop": "url|mime",
            "iiurlwidth": 480,
            "format": "json",
        },
    )
    if not isinstance(data, dict):
        return []
    pages = list(((data.get("query") or {}).get("pages") or {}).values())
    pages.sort(key=lambda p: p.get("index", 999))
    out: list[dict[str, str]] = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        if str(info.get("mime") or "").lower() not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            continue
        thumb = str(info.get("thumburl") or info.get("url") or "").strip()
        if not thumb.startswith("https://"):
            continue
        title = re.sub(r"^File:", "", str(p.get("title") or query)).rsplit(".", 1)[0]
        out.append({"url": thumb, "thumb_url": thumb, "title": title, "source": "Wikimedia"})
    return out


def _search_imdb(
    query: str,
    allowed_qids: set[str] | None = None,
    limit: int = 6,
    *,
    only_people: bool = False,
) -> list[dict[str, str]]:
    slug = urllib.parse.quote(query.strip()[:80])
    if not slug:
        return []
    data = _fetch_json(f"https://v3.sg.media-imdb.com/suggestion/x/{slug}.json")
    rows = data.get("d") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    scored: list[tuple[int, dict[str, str]]] = []
    q_norm = " ".join(sorted(_norm_tokens(query)))
    for row in rows:
        item_id = str(row.get("id") or "").strip()
        if not item_id or item_id.startswith("/"):
            continue
        if only_people:
            if not item_id.startswith("nm"):
                continue
        elif allowed_qids:
            # Strict qid check: reject editorial rows (qid=None like Best Of / Holiday Watch Guide) and mismatched types
            if not item_id.startswith("tt") or row.get("qid") not in allowed_qids:
                continue
        elif not item_id.startswith(("tt", "nm")):
            continue

        title = str(row.get("l") or query).strip()
        if title.lower() in _IMDB_BLOCKED_TITLES:
            continue
        raw_img = str((row.get("i") or {}).get("imageUrl") or "").strip()
        if not raw_img.startswith("https://") or any(tok in raw_img for tok in _IMDB_BLOCKED_IMG_TOKENS):
            continue
        sized = re.sub(r"\._V1_[^.]*\.", "._V1_UX520_.", raw_img)
        t_norm = " ".join(sorted(_norm_tokens(title)))
        rank = 0 if t_norm == q_norm else (1 if _title_has_overlap(query, title) else 2)
        scored.append((rank, {"url": sized, "thumb_url": sized, "title": title, "source": "IMDb"}))
    scored.sort(key=lambda pair: pair[0])
    return [item for _, item in scored[:limit]]


def _search_tvmaze(query: str, limit: int = 5) -> list[dict[str, str]]:
    rows = _fetch_json("https://api.tvmaze.com/search/shows", params={"q": query})
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows[:limit]:
        show = row.get("show") or {}
        img = show.get("image") or {}
        url = str(img.get("original") or img.get("medium") or "").strip()
        if not url.startswith("https://"):
            continue
        out.append({"url": url, "thumb_url": str(img.get("medium") or url), "title": str(show.get("name") or query), "source": "TVMaze"})
    return out


def _search_shikimori(query: str, kind: str = "anime", limit: int = 6) -> list[dict[str, str]]:
    endpoint = "mangas" if kind == "manga" else "animes"
    rows = _fetch_json(f"https://shikimori.io/api/{endpoint}", params={"search": query, "limit": limit})
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows:
        img = row.get("image") or {}
        rel = str(img.get("original") or img.get("preview") or "").strip()
        if not rel or "missing" in rel:
            continue
        full = rel if rel.startswith("http") else f"https://shikimori.io{rel}"
        title = str(row.get("russian") or row.get("name") or query)
        out.append({"url": full, "thumb_url": full, "title": title, "source": "Shikimori"})
    return out


def _search_jikan(query: str, kind: str = "anime", limit: int = 6) -> list[dict[str, str]]:
    endpoint = "manga" if kind == "manga" else "anime"
    data = _fetch_json(f"https://api.jikan.moe/v4/{endpoint}", params={"q": query, "limit": limit, "sfw": "true"})
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows:
        imgs = ((row.get("images") or {}).get("jpg") or {})
        url = str(imgs.get("large_image_url") or imgs.get("image_url") or "").strip()
        if url.startswith("https://"):
            out.append({"url": url, "thumb_url": str(imgs.get("image_url") or url), "title": str(row.get("title") or query), "source": "MAL"})
    return out


def _search_itunes(query: str, entity: str = "movie", limit: int = 5) -> list[dict[str, str]]:
    media = "tvShow" if entity == "tvShow" else "movie"
    for country in ("ru", "us"):
        data = _fetch_json("https://itunes.apple.com/search", params={"term": query, "media": media, "limit": limit, "country": country})
        rows = data.get("results") if isinstance(data, dict) else None
        if rows:
            out: list[dict[str, str]] = []
            for row in rows:
                art = str(row.get("artworkUrl100") or "").strip()
                if not art:
                    continue
                hi_res = re.sub(r"\d+x\d+bb", "600x600bb", art)
                out.append({"url": hi_res, "thumb_url": art, "title": str(row.get("trackName") or row.get("collectionName") or query), "source": "iTunes"})
            if out:
                return out
    return []


def _search_steam(query: str, limit: int = 5) -> list[dict[str, str]]:
    data = _fetch_json("https://store.steampowered.com/api/storesearch/", params={"term": query, "l": "russian", "cc": "ru"})
    rows = data.get("items") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows[:limit]:
        appid = row.get("id")
        tiny = str(row.get("tiny_image") or "").strip()
        poster = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg" if appid else tiny
        if poster.startswith("https://"):
            out.append({"url": poster, "thumb_url": tiny or poster, "title": str(row.get("name") or query), "source": "Steam"})
    return out


def _search_openlibrary(query: str, limit: int = 5) -> list[dict[str, str]]:
    data = _fetch_json("https://openlibrary.org/search.json", params={"q": query, "limit": max(limit, 8), "fields": "title,cover_i"})
    rows = data.get("docs") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows:
        cid = row.get("cover_i")
        title = str(row.get("title") or "").strip()
        if cid and title and _title_has_overlap(query, title):
            url = f"https://covers.openlibrary.org/b/id/{cid}-L.jpg?default=false"
            thumb = f"https://covers.openlibrary.org/b/id/{cid}-M.jpg?default=false"
            out.append({"url": url, "thumb_url": thumb, "title": title, "source": "OpenLibrary"})
            if len(out) >= limit:
                break
    return out


def _fantlab_detail_image(detail: dict[str, Any]) -> tuple[str, str]:
    img_rel = str(detail.get("image") or "").strip()
    if img_rel.startswith("/images/"):
        preview_rel = str(detail.get("image_preview") or "").strip()
        thumb = f"https://fantlab.ru{preview_rel}" if preview_rel.startswith("/images/") else f"https://fantlab.ru{img_rel}"
        return f"https://fantlab.ru{img_rel}", thumb
    for blk in (detail.get("editions_blocks") or {}).values():
        if not isinstance(blk, dict):
            continue
        for ed in (blk.get("list") or []):
            if isinstance(ed, dict) and ed.get("edition_id") and ed.get("pic_num"):
                eid = ed["edition_id"]
                return f"https://fantlab.ru/images/editions/big/{eid}", f"https://fantlab.ru/images/editions/small/{eid}"
    return "", ""


def _search_fantlab(query: str, limit: int = 3) -> list[dict[str, str]]:
    data = _fetch_json("https://api.fantlab.ru/search-works.json", params={"q": query, "page": 1}, timeout=6.5)
    rows = data.get("matches") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    for row in rows[:limit]:
        wid = row.get("work_id")
        title = str(row.get("rusname") or row.get("name") or "").strip()
        if not wid or not title or not _title_has_overlap(query, title):
            continue
        detail = _fetch_json(f"https://api.fantlab.ru/work/{wid}/extended", timeout=6.5)
        if not isinstance(detail, dict):
            continue
        full, thumb = _fantlab_detail_image(detail)
        if not full:
            continue
        author = str(row.get("autor1_rusname") or "").strip()
        label = f"{title} ({author})" if author else title
        out.append({"url": full, "thumb_url": thumb, "title": label, "source": "FantLab"})
    return out


def _search_wikipedia_books(query: str, limit: int = 5) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for q_try in (f"{query} роман книга", query):
        for item in _search_wikipedia(q_try, "ru", limit):
            if _BOOK_NOISE_WIKI_RE.search(item.get("title") or ""):
                continue
            if item["url"] not in seen:
                seen.add(item["url"])
                out.append(item)
                if len(out) >= limit:
                    return out
    return out


def _run_tasks(tasks: list, limit: int, seen: set[str], out: list[dict[str, str]]) -> None:
    if not tasks:
        return
    with ThreadPoolExecutor(max_workers=min(4, len(tasks))) as pool:
        futs = [pool.submit(fn) for fn in tasks]
        for fut in futs:
            try:
                batch = fut.result(timeout=8.0) or []
            except Exception:
                batch = []
            for item in batch:
                u = item.get("url") or ""
                if not u or u in seen:
                    continue
                seen.add(u)
                out.append(item)
                if len(out) >= limit:
                    return


def _build_tasks_for_variant(q: str, cat: str, *, people_hint: bool = False) -> list:
    if cat in ("anime", "manga"):
        return [
            lambda: _search_shikimori(q, cat, 6),
            lambda: _search_jikan(q, cat, 5),
            lambda: _search_imdb(q, {"tvSeries", "tvMiniSeries", "movie"}, 4),
            lambda: _search_wikipedia(q, "ru", 4),
        ]
    if cat == "tv_series":
        return [
            lambda: _search_imdb(q, {"tvSeries", "tvMiniSeries"}, 6),
            lambda: _search_tvmaze(q, 5),
            lambda: _search_itunes(q, "tvShow", 4),
            lambda: _search_wikipedia(q, "ru", 4),
        ]
    if cat == "movies":
        return [
            lambda: _search_imdb(q, {"movie", "tvMovie"}, 6),
            lambda: _search_itunes(q, "movie", 5),
            lambda: _search_wikipedia(q, "ru", 4),
            lambda: _search_wikipedia(q, "en", 4),
        ]
    if cat == "games":
        return [
            lambda: _search_steam(q, 5),
            lambda: _search_imdb(q, {"videoGame"}, 4),
            lambda: _search_wikipedia(q, "ru", 4),
            lambda: _search_wikipedia(q, "en", 4),
        ]
    if cat == "books":
        return [
            lambda: _search_fantlab(q, 3),
            lambda: _search_wikipedia_books(q, 5),
            lambda: _search_openlibrary(q, 5),
            lambda: _search_wikipedia(q, "en", 4),
        ]
    return [
        lambda: _search_wikipedia(q, "ru", 5),
        lambda: _search_wikipedia(q, "en", 5),
        lambda: _search_imdb(q, None, 4, only_people=people_hint),
        lambda: _search_wikimedia_commons(q, 4),
    ]


def search_posters(query: str, category: str = "movies", limit: int = 9, *, list_title: str = "") -> dict[str, Any]:
    """Searches keyless open APIs tailored to the tier list category using cleaned title variants."""
    variants = _query_variants(query)
    if not variants:
        return {"status": "ok", "results": [], "query": ""}

    cat = str(category or "").strip().lower()
    hint_text = f"{cat} {list_title}".lower()
    people_hint = bool(re.search(r"женщ|мужч|люд|акт|персон|модел|women|men|people|actor|person|celeb", hint_text))
    seen: set[str] = set()
    results: list[dict[str, str]] = []
    for variant in variants:
        _run_tasks(_build_tasks_for_variant(variant, cat, people_hint=people_hint), limit, seen, results)
        if len(results) >= 4:
            break

    # Cross-wiki fallback: if RU Wikipedia hit returned few results on a person/entity, fetch its EN title for IMDb/EN Wiki
    if len(results) < 2:
        en_titles = _lookup_en_wiki_titles(variants[0])
        for en_t in en_titles[:1]:
            _run_tasks(_build_tasks_for_variant(en_t, cat, people_hint=people_hint), limit, seen, results)

    return {"status": "ok", "results": results[:limit], "query": str(query or "").strip()}


def _lookup_en_wiki_titles(query: str) -> list[str]:
    data = _fetch_json(
        "https://ru.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": 2,
            "prop": "langlinks",
            "lllang": "en",
            "format": "json",
        },
        timeout=5.0,
    )
    if not isinstance(data, dict):
        return []
    pages = list(((data.get("query") or {}).get("pages") or {}).values())
    pages.sort(key=lambda p: p.get("index", 999))
    out: list[str] = []
    for p in pages:
        for ll in p.get("langlinks") or []:
            t = str(ll.get("*") or "").strip()
            if t and t not in out:
                out.append(t)
    return out
