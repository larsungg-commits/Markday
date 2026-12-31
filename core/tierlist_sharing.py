"""
Tier List Sharing, Comparison & Alias Mapping (core/tierlist_sharing.py).
Handles Markdown export/import of friend-shared tier lists inside TierLists/Shared/,
cross-language comparison stats, manual/MCP title alias linking, and copying picks.
"""
import copy
import datetime
import os
from typing import Any, Optional

from core.atomic_io import AtomicFileLock
from core.tierlist_matcher import compare_tierlist_items


def _ts():
    from core import tierlist_store
    return tierlist_store


def _shared_files() -> list[str]:
    _, shared_dir, _, _ = _ts().resolve_tierlist_dirs()
    if not os.path.isdir(shared_dir):
        return []
    return sorted(
        os.path.join(shared_dir, fn)
        for fn in os.listdir(shared_dir)
        if fn.lower().endswith(".md") and os.path.isfile(os.path.join(shared_dir, fn))
    )


def _find_shared_file(shared_id: str) -> Optional[str]:
    _, shared_dir, _, _ = _ts().resolve_tierlist_dirs()
    cand = os.path.join(shared_dir, f"{os.path.basename(str(shared_id or '').strip())}.md")
    return cand if os.path.isfile(cand) else None


def export_tierlist_markdown(tierlist_id: str, author: str = "") -> dict[str, Any]:
    """Exports a single personal tier list (Active + Archive + metadata) as portable Markdown."""
    ts = _ts()
    rec = ts._find_record(tierlist_id, default="")
    if not rec:
        return {"status": "error", "message": f"Тир-лист «{tierlist_id}» не найден"}
    _, meta, items = rec
    exp_meta = copy.deepcopy(meta)
    exp_meta["shared_target"] = meta["id"]
    if author and str(author).strip():
        exp_meta["author"] = str(author).strip()
    exp_meta["exported_at"] = datetime.date.today().isoformat()
    portable_items = []
    for it in items:
        copy_it = copy.deepcopy(it)
        if str(copy_it.get("image") or "").startswith(".assets/"):
            copy_it["image"] = ""
        portable_items.append(copy_it)
    content = "".join(ts.render_tierlist_lines(exp_meta, portable_items))
    return {
        "status": "ok",
        "filename": f"{meta['id']}_tierlist.md",
        "content": content,
        "meta": exp_meta,
        "items_count": len(items),
    }


def import_shared_tierlist(
    raw_markdown: str,
    author: str = "",
    target_id: str = "",
    title_override: str = "",
) -> dict[str, Any]:
    """Imports a friend's Markdown tier list into TierLists/Shared/<slug>.md for comparison."""
    ts = _ts()
    text = str(raw_markdown or "").strip()
    if not text:
        return {"status": "error", "message": "Пустой текст тир-листа"}
    lines = [ln + "\n" for ln in text.splitlines()]
    parsed_meta, items = ts.parse_tierlist_lines(lines, fallback_id="shared", is_shared=True)
    if not items and not any(ln.strip().startswith("|") for ln in lines):
        return {"status": "error", "message": "В файле не найдены таблицы Markdown тир-листа"}

    eff_author = str(author or parsed_meta.get("author") or "Friend").strip()
    raw_target = str(target_id or parsed_meta.get("shared_target") or parsed_meta.get("id") or "movies")
    eff_target = ts.resolve_tierlist_id(raw_target, default="movies")
    eff_name = str(title_override or parsed_meta.get("name_ru") or eff_target).strip()

    _, shared_dir, _, _ = ts.resolve_tierlist_dirs()
    os.makedirs(shared_dir, exist_ok=True)
    base_slug = ts.slugify_id(f"{eff_target}_{eff_author}", "shared")
    shared_id = base_slug
    idx = 2
    while os.path.exists(os.path.join(shared_dir, f"{shared_id}.md")):
        shared_id = f"{base_slug}_{idx}"
        idx += 1

    meta = copy.deepcopy(parsed_meta)
    meta.update({
        "id": shared_id,
        "name_ru": eff_name,
        "name_en": str(title_override or parsed_meta.get("name_en") or eff_name).strip(),
        "author": eff_author,
        "shared_target": eff_target,
        "imported_at": datetime.date.today().isoformat(),
        "is_builtin": False,
    })
    for it in items:
        it["category"] = shared_id
        it["tierlist_id"] = shared_id
    target_fp = os.path.join(shared_dir, f"{shared_id}.md")
    if ts.write_tierlist_file(target_fp, meta, items):
        return {"status": "ok", "shared": {**meta, "filepath": target_fp, "count": len(items)}}
    return {"status": "error", "message": "Не удалось сохранить импортированный тир-лист"}


def list_shared_tierlists() -> list[dict[str, Any]]:
    """Lists all friend-shared tier lists in TierLists/Shared/."""
    ts = _ts()
    ts.ensure_tierlists_migrated()
    out: list[dict[str, Any]] = []
    for fp in _shared_files():
        stem = os.path.splitext(os.path.basename(fp))[0]
        meta, items = ts.read_tierlist_file(fp, fallback_id=stem, is_shared=True)
        meta["id"] = stem
        meta["filepath"] = fp
        meta["count"] = len(items)
        out.append(meta)
    return out


def delete_shared_tierlist(shared_id: str) -> dict[str, Any]:
    """Removes a friend-shared tier list from TierLists/Shared/."""
    fp = _find_shared_file(shared_id)
    if not fp:
        return {"status": "error", "message": "Импортированный тир-лист не найден"}
    with AtomicFileLock(fp):
        os.remove(fp)
    _ts().invalidate_tierlist_cache()
    return {"status": "ok"}


def get_shared_comparison(shared_id: str) -> dict[str, Any]:
    """Compares a friend-shared tier list against its matched personal tier list."""
    ts = _ts()
    fp = _find_shared_file(shared_id)
    if not fp:
        return {"status": "error", "message": "Импортированный тир-лист не найден"}
    stem = os.path.splitext(os.path.basename(fp))[0]
    meta, shared_items = ts.read_tierlist_file(fp, fallback_id=stem, is_shared=True)
    target_id = ts.resolve_tierlist_id(str(meta.get("shared_target") or "movies"), default="movies")
    personal_items = ts.get_tierlist_items(target_id)
    aliases = meta.get("aliases") if isinstance(meta.get("aliases"), dict) else {}
    compared = compare_tierlist_items(shared_items, personal_items, aliases=aliases)
    return {
        "status": "ok",
        "meta": {**meta, "id": stem, "shared_target": target_id},
        "items": compared["items"],
        "stats": compared["stats"],
    }


def link_shared_aliases(shared_id: str, alias_map: dict[str, str]) -> dict[str, Any]:
    """Saves shared_title -> personal_title mappings inside the shared file's metadata."""
    ts = _ts()
    fp = _find_shared_file(shared_id)
    if not fp:
        return {"status": "error", "message": "Импортированный тир-лист не найден"}
    stem = os.path.splitext(os.path.basename(fp))[0]
    meta, items = ts.read_tierlist_file(fp, fallback_id=stem, is_shared=True)
    aliases = dict(meta.get("aliases") or {})
    updated = 0
    for k, v in (alias_map or {}).items():
        ks, vs = str(k or "").strip(), str(v or "").strip()
        if ks and vs:
            aliases[ks] = vs
            updated += 1
    meta["aliases"] = aliases
    meta["id"] = stem
    if ts.write_tierlist_file(fp, meta, items):
        return {"status": "ok", "updated": updated, "aliases": aliases}
    return {"status": "error", "message": "Не удалось сохранить привязку названий"}


def copy_shared_item_to_personal(shared_id: str, shared_title: str, status: str = "planned") -> dict[str, Any]:
    """Copies a pick from a friend-shared tier list into the matching personal tier list."""
    ts = _ts()
    fp = _find_shared_file(shared_id)
    if not fp:
        return {"status": "error", "message": "Импортированный тир-лист не найден"}
    stem = os.path.splitext(os.path.basename(fp))[0]
    meta, items = ts.read_tierlist_file(fp, fallback_id=stem, is_shared=True)
    target_low = str(shared_title or "").strip().lower()
    src = next((it for it in items if it["title"].lower() == target_low), None)
    if not src:
        return {"status": "error", "message": "Позиция не найдена в импортированном листе"}
    target_id = ts.resolve_tierlist_id(str(meta.get("shared_target") or "movies"), default="movies")
    note_parts = []
    if src.get("note"):
        note_parts.append(src["note"])
    if meta.get("author"):
        note_parts.append(f"От: {meta['author']}")
    return ts.add_item(target_id, {"title": src["title"], "status": status, "note": " | ".join(note_parts)})
