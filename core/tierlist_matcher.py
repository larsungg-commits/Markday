"""
Tier List Title Matcher & Comparison Engine (core/tierlist_matcher.py).
Matches items between an imported friend's Tier List and the user's personal Tier List
across exact titles, punctuation/year variations, RU<->EN transliteration, fuzzy similarity,
and stored/AI-provided semantic aliases (e.g. "Начало" <-> "Inception").
"""
from difflib import SequenceMatcher
import re
from typing import Any, Optional

_TRANSLIT_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_PHONETIC_EN_RE = (
    ("cyber", "kiber"),
    ("ph", "f"),
    ("ck", "k"),
    ("qu", "kv"),
    ("w", "v"),
    ("c", "k"),
    ("j", "dzh"),
    ("x", "ks"),
)


def normalize_title_key(title: str) -> str:
    """Lowercases and strips years, parenthetical tags, leading articles, and punctuation."""
    txt = str(title or "").strip().lower().replace("ё", "е")
    txt = re.sub(r"\([^)]*\)", " ", txt)
    txt = re.sub(r"\[[^\]]*\]", " ", txt)
    txt = re.sub(r"[^\w\s]", " ", txt)
    words = [w for w in txt.split() if w]
    while words and words[0] in ("the", "a", "an"):
        words.pop(0)
    return " ".join(words)


def translit_title_key(title: str) -> str:
    """Produces a phonetic Latin key usable across RU/EN spellings (e.g. Киберпанк <-> Cyberpunk)."""
    norm = normalize_title_key(title)
    if not norm:
        return ""
    out = []
    for ch in norm:
        out.append(_TRANSLIT_MAP.get(ch, ch))
    latin = "".join(out)
    for src, dst in _PHONETIC_EN_RE:
        latin = latin.replace(src, dst)
    latin = re.sub(r"\s+", " ", latin).strip()
    return latin


def _index_personal_items(personal_items: list[dict]) -> tuple[dict, dict, dict, list[tuple[dict, str, str]]]:
    by_exact: dict[str, dict] = {}
    by_norm: dict[str, dict] = {}
    by_translit: dict[str, dict] = {}
    records: list[tuple[dict, str, str]] = []

    for it in personal_items:
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        low = title.lower()
        norm = normalize_title_key(title)
        tlit = translit_title_key(title)
        by_exact.setdefault(low, it)
        if norm:
            by_norm.setdefault(norm, it)
        if tlit:
            by_translit.setdefault(tlit, it)
        records.append((it, norm, tlit))
    return by_exact, by_norm, by_translit, records


def _build_alias_lookup(aliases: dict[str, str] | None) -> dict[str, str]:
    lookup: dict[str, str] = {}
    if not isinstance(aliases, dict):
        return lookup
    for k, v in aliases.items():
        ks = str(k or "").strip()
        vs = str(v or "").strip()
        if not ks or not vs:
            continue
        lookup[ks.lower()] = vs
        kn = normalize_title_key(ks)
        if kn:
            lookup[kn] = vs
    return lookup


def _best_fuzzy(
    norm_key: str,
    tlit_key: str,
    records: list[tuple[dict, str, str]],
    threshold: float = 0.84,
) -> Optional[dict]:
    best_score = 0.0
    best_item: Optional[dict] = None
    if len(norm_key) < 4 and len(tlit_key) < 4:
        return None
    for it, p_norm, p_tlit in records:
        if norm_key and p_norm and min(len(norm_key), len(p_norm)) >= 4:
            s1 = SequenceMatcher(None, norm_key, p_norm).ratio()
            if s1 > best_score:
                best_score = s1
                best_item = it
        if tlit_key and p_tlit and min(len(tlit_key), len(p_tlit)) >= 4:
            s2 = SequenceMatcher(None, tlit_key, p_tlit).ratio()
            if s2 > best_score:
                best_score = s2
                best_item = it
    return best_item if best_score >= threshold else None


def compare_tierlist_items(
    shared_items: list[dict[str, Any]],
    personal_items: list[dict[str, Any]],
    aliases: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Compares imported friend items against personal items and computes taste-similarity metrics.
    """
    by_exact, by_norm, by_translit, records = _index_personal_items(personal_items)
    alias_map = _build_alias_lookup(aliases)

    enriched: list[dict[str, Any]] = []
    matched_count = 0
    missing_for_me = 0
    divergent_count = 0
    deltas: list[float] = []

    for item in shared_items:
        copy_item = dict(item)
        title = str(item.get("title") or "").strip()
        low = title.lower()
        norm = normalize_title_key(title)
        tlit = translit_title_key(title)

        matched: Optional[dict] = None
        match_kind = ""

        target_alias = alias_map.get(low) or alias_map.get(norm)
        if target_alias:
            a_low = target_alias.lower()
            a_norm = normalize_title_key(target_alias)
            matched = by_exact.get(a_low) or by_norm.get(a_norm)
            if matched:
                match_kind = "alias"

        if not matched and low in by_exact:
            matched = by_exact[low]
            match_kind = "exact"
        if not matched and norm and norm in by_norm:
            matched = by_norm[norm]
            match_kind = "normalized"
        if not matched and tlit and tlit in by_translit:
            matched = by_translit[tlit]
            match_kind = "translit"
        if not matched:
            fuzzy = _best_fuzzy(norm, tlit, records)
            if fuzzy is not None:
                matched = fuzzy
                match_kind = "fuzzy"

        if matched:
            matched_count += 1
            my_rating = matched.get("rating")
            their_rating = item.get("rating")
            delta = None
            if my_rating is not None and their_rating is not None:
                delta = round(float(my_rating) - float(their_rating), 2)
                abs_d = abs(delta)
                deltas.append(abs_d)
                if abs_d >= 2.0:
                    divergent_count += 1
            copy_item["match"] = {
                "personal_title": matched.get("title", ""),
                "personal_status": matched.get("status", "planned"),
                "personal_rating": my_rating,
                "personal_note": matched.get("note", ""),
                "delta": delta,
                "kind": match_kind,
            }
        else:
            missing_for_me += 1
            copy_item["match"] = None

        enriched.append(copy_item)

    similarity_pct: Optional[int] = None
    if deltas:
        avg_diff = sum(deltas) / len(deltas)
        similarity_pct = int(round(max(0.0, min(100.0, 100.0 - avg_diff * 10.0))))

    return {
        "items": enriched,
        "stats": {
            "total": len(enriched),
            "matched": matched_count,
            "missing_for_me": missing_for_me,
            "divergent": divergent_count,
            "rated_both": len(deltas),
            "similarity_pct": similarity_pct,
        },
    }
