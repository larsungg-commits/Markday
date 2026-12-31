"""Compact live context builder and token-optimized prompt formatter for Markday AI."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from core import tierlist_store
from core.bridges.tasks import archive as tasks_archive, crud as tasks_crud
from core.directions import CANONICAL_DIRECTION_NAMES


_WEEKDAYS_RU = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")
_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def build_live_context(today: date | None = None) -> dict[str, Any]:
    """Collects compact live Markday state (14-day dates, tasks, completed today, tier lists)."""
    ref = today or date.today()
    now_str = datetime.now().strftime("%H:%M")

    calendar_days = []
    for offset in range(14):
        d = ref + timedelta(days=offset)
        rel_ru = "Сегодня" if offset == 0 else ("Завтра" if offset == 1 else ("Послезавтра" if offset == 2 else f"+{offset}д"))
        rel_en = "Today" if offset == 0 else ("Tomorrow" if offset == 1 else f"+{offset}d")
        calendar_days.append(
            {
                "iso": d.isoformat(),
                "ru": d.strftime("%d.%m.%Y"),
                "weekday_ru": _WEEKDAYS_RU[d.weekday()],
                "weekday_en": _WEEKDAYS_EN[d.weekday()],
                "rel": f"{rel_ru}/{rel_en}",
            }
        )

    sections = tasks_crud.get_tasks("All", "")
    tasks = sorted(
        (t for sec in sections for t in sec.get("tasks", [])),
        key=lambda t: (
            0 if t.get("is_in_progress") else (1 if t.get("is_overdue") else 2),
            t.get("due_iso") or "9999-99-99",
            str(t.get("title", "")).lower(),
        ),
    )

    task_by_ref: dict[str, dict[str, Any]] = {}
    for idx, t in enumerate(tasks, 1):
        ref_tag = f"#{idx}"
        t["_ref"] = ref_tag
        task_by_ref[ref_tag] = t
        task_by_ref[str(idx)] = t

    completed_today = []
    try:
        arch = tasks_archive.get_archived_tasks("All", "All", "")
        ref_iso = ref.isoformat()
        completed_today = [t for t in arch.get("tasks", []) if t.get("fact_date") == ref_iso]
    except Exception:
        pass

    tierlists = tierlist_store.list_tierlists(include_counts=True)
    media_items = tierlist_store.load_all_items()

    return {
        "today_iso": ref.isoformat(),
        "now_time": now_str,
        "calendar_days": calendar_days,
        "directions": list(CANONICAL_DIRECTION_NAMES),
        "tasks": tasks,
        "task_by_ref": task_by_ref,
        "completed_today": completed_today,
        "tierlists": tierlists,
        "media_items": media_items,
    }


def format_snapshot_for_prompt(ctx: dict[str, Any], max_tasks: int = 180, max_archive_titles: int = 500) -> str:
    """Formats live state using short #N task refs and compact archive lines to minimize LLM latency."""
    lines: list[str] = [
        "<markday_data>",
        f"Current local date: {ctx['today_iso']} | Current local time: {ctx.get('now_time', '')}",
        f"Canonical spheres: {', '.join(ctx.get('directions', []))}",
        "",
        "## 14-Day Calendar Anchor (use for all relative dates):",
    ]
    for day in ctx.get("calendar_days", []):
        lines.append(f"- {day['iso']} ({day['ru']}) | {day['weekday_ru']} / {day['weekday_en']} | {day['rel']}")

    tasks = ctx.get("tasks", [])
    lines.append("")
    lines.append(f"## Active Tasks ({len(tasks)} total, pass #N or exact title as task_id_or_title):")
    for idx, t in enumerate(tasks[:max_tasks], 1):
        ref = t.get("_ref") or f"#{idx}"
        meta = [t.get("direction", "Прочее")]
        if t.get("due_iso"):
            meta.append(f"due:{t['due_iso']}")
        if t.get("time"):
            meta.append(f"time:{t['time']}")
        if t.get("is_in_progress"):
            meta.append("IN_PROGRESS")
        if t.get("recurrence"):
            meta.append(f"rec:{t['recurrence']}")
        subs = t.get("subtasks") or []
        sub_txt = ""
        if subs:
            sub_names = [f"{'[x]' if s.get('checked') else '[ ]'} {s.get('content', '')}" for s in subs[:6]]
            sub_txt = f" | subs: {', '.join(sub_names)}"
        title_clean = str(t.get("title", "")).replace("\n", " ")[:120]
        lines.append(f"- [{ref}] {title_clean} | {' | '.join(meta)}{sub_txt}")
    if len(tasks) > max_tasks:
        lines.append(f"... ({len(tasks) - max_tasks} more tasks omitted)")

    done_today = ctx.get("completed_today", [])
    if done_today:
        lines.append("")
        lines.append(f"## Completed Today ({len(done_today)}): " + "; ".join(f"{dt.get('title', '')} ({dt.get('direction', '')})" for dt in done_today[:20]))

    tierlists = ctx.get("tierlists", [])
    lines.append("")
    lines.append("## Tier Lists (use 'id' as category): " + "; ".join(
        f"{tl['id']} ({tl.get('name_ru', '')}/{tl.get('name_en', '')}, {tl.get('count', 0)})" for tl in tierlists
    ))

    media_items = ctx.get("media_items", [])
    active_media = [m for m in media_items if m.get("status") in ("in_progress", "planned")]
    archive_media = [m for m in media_items if m.get("status") not in ("in_progress", "planned")]

    if active_media:
        lines.append("")
        lines.append(f"## Active & Planned Tier List Items ({len(active_media)}):")
        for it in active_media[:140]:
            title_m = str(it.get("title", "")).replace("\n", " ")[:80]
            n_txt = f" | {str(it.get('note', ''))[:36]}" if it.get("note") else ""
            lines.append(f"- {it.get('category', '')} | {title_m} | {it.get('status', '')}{n_txt}")

    if archive_media:
        by_cat: dict[str, list[str]] = {}
        for it in archive_media[:max_archive_titles]:
            cat = str(it.get("category") or "other")
            title_m = str(it.get("title", "")).replace("\n", " ")[:60]
            r_txt = f"({it['rating']})" if it.get("rating") is not None else ""
            by_cat.setdefault(cat, []).append(f"{title_m}{r_txt}")
        lines.append("")
        lines.append(f"## Archived Tier List Titles ({len(archive_media)} total):")
        for cat, entries in by_cat.items():
            lines.append(f"- {cat}: {', '.join(entries)}")

    lines.append("</markday_data>")
    return "\n".join(lines)
