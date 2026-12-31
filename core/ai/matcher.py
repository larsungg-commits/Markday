"""Phonetic, transliterated, and fuzzy target matchers for Markday AI commands."""
from __future__ import annotations

from difflib import SequenceMatcher
import re
from typing import Any

from core.tierlist_matcher import normalize_title_key, translit_title_key


def _word_tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[\wа-яёА-ЯЁ0-9]+", str(text or "").lower().replace("ё", "е")) if len(w) >= 2]


def _token_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    s_raw = SequenceMatcher(None, a, b).ratio()
    ta, tb = translit_title_key(a), translit_title_key(b)
    if ta and tb:
        return max(s_raw, SequenceMatcher(None, ta, tb).ratio())
    return s_raw


def _fuzzy_task_score(query: str, task_title: str) -> float:
    q_norm = normalize_title_key(query)
    t_norm = normalize_title_key(task_title)
    if not q_norm or not t_norm:
        return 0.0

    q_words = [w for w in _word_tokens(q_norm) if len(w) >= 3]
    t_words = _word_tokens(t_norm)
    if not q_words or not t_words:
        return _token_similarity(q_norm, t_norm) if min(len(q_norm), len(t_norm)) >= 4 else 0.0

    best_per_q = [max(_token_similarity(qw, tw) for tw in t_words) for qw in q_words]
    whole_sim = _token_similarity(q_norm, t_norm)
    if min(best_per_q) < 0.72:
        return whole_sim
    word_avg = sum(best_per_q) / len(best_per_q)
    return max(word_avg * 0.96, whole_sim)


def resolve_task_target(
    query: str,
    tasks: list[dict[str, Any]],
    task_by_ref: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Matches an active task by #ref, UUID, exact/normalized title, substring, or phonetic similarity."""
    key = str(query or "").strip()
    if not key:
        return None, "missing_target"

    if task_by_ref:
        norm_ref = key if key.startswith("#") else f"#{key}"
        if key in task_by_ref:
            return task_by_ref[key], "ok"
        if key.isdigit() and norm_ref in task_by_ref:
            return task_by_ref[norm_ref], "ok"

    for t in tasks:
        if str(t.get("id", "")) == key:
            return t, "ok"

    low = key.lower()
    for t in tasks:
        if str(t.get("title", "")).strip().lower() == low:
            return t, "ok"

    q_norm = normalize_title_key(key)
    if q_norm:
        norm_hits = [t for t in tasks if normalize_title_key(t.get("title", "")) == q_norm]
        if len(norm_hits) == 1:
            return norm_hits[0], "ok"
        if len(norm_hits) > 1:
            return norm_hits[0], "ambiguous"

    sub_hits = [t for t in tasks if low in str(t.get("title", "")).lower()]
    if len(sub_hits) == 1:
        return sub_hits[0], "ok"
    if len(sub_hits) > 1:
        return sub_hits[0], "ambiguous"

    q_words = [w for w in _word_tokens(key) if len(w) >= 3]
    if q_words:
        scored: list[tuple[int, dict]] = []
        for t in tasks:
            t_toks = _word_tokens(str(t.get("title", "")))
            hits = sum(1 for qw in q_words if any(tw == qw or (len(qw) >= 4 and tw.startswith(qw)) for tw in t_toks))
            if hits >= max(2, (len(q_words) + 1) // 2):
                scored.append((hits, t))
        if scored:
            scored.sort(key=lambda pair: -pair[0])
            top_score = scored[0][0]
            top_items = [pair[1] for pair in scored if pair[0] == top_score]
            if len(top_items) == 1:
                return top_items[0], "ok"
            return top_items[0], "ambiguous"

    # Phonetic / ASR-typo fuzzy match (e.g. "ветамены" -> "витамины")
    if len(q_norm or key) >= 4:
        fuzzy_scored = []
        for t in tasks:
            score = _fuzzy_task_score(key, str(t.get("title", "")))
            if score >= 0.80:
                fuzzy_scored.append((score, t))
        if fuzzy_scored:
            fuzzy_scored.sort(key=lambda pair: -pair[0])
            if len(fuzzy_scored) == 1 or (fuzzy_scored[0][0] - fuzzy_scored[1][0]) >= 0.05:
                return fuzzy_scored[0][1], "ok"
            return fuzzy_scored[0][1], "ambiguous"

    return None, "not_found"


def resolve_media_target(category_id: str, title: str, media_items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Finds a tier list item by exact, normalized, transliterated, substring, or fuzzy title."""
    key = str(title or "").strip().lower()
    if not key:
        return None
    scoped = [it for it in media_items if it.get("category") == category_id] if category_id else media_items

    for it in scoped:
        if str(it.get("title", "")).strip().lower() == key:
            return it

    q_norm = normalize_title_key(key)
    q_tlit = translit_title_key(key)
    for it in scoped:
        it_title = str(it.get("title", ""))
        if q_norm and normalize_title_key(it_title) == q_norm:
            return it
        if q_tlit and translit_title_key(it_title) == q_tlit:
            return it

    hits = [it for it in scoped if key in str(it.get("title", "")).lower()]
    if len(hits) == 1:
        return hits[0]

    if len(q_norm or q_tlit) >= 4:
        scored = []
        for it in scoped:
            sim = _token_similarity(q_norm or key, normalize_title_key(it.get("title", "")))
            if sim >= 0.80:
                scored.append((sim, it))
        if scored:
            scored.sort(key=lambda pair: -pair[0])
            if len(scored) == 1 or (scored[0][0] - scored[1][0]) >= 0.04:
                return scored[0][1]

    return None
