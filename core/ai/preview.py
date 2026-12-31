"""Action validation and mistake-proof preview formatting for Markday AI."""
from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

from core import tierlist_store
from core.ai.matcher import resolve_media_target, resolve_task_target
from core.directions import get_direction_meta


SUPPORTED_ACTION_TYPES = frozenset(
    {
        "add_task",
        "edit_task",
        "reschedule_task",
        "complete_task",
        "delete_task",
        "toggle_task_in_progress",
        "add_subtask",
        "toggle_subtask",
        "transfer_to_media",
        "add_media",
        "update_media_progress",
        "create_tierlist",
    }
)

DESTRUCTIVE_ACTIONS = frozenset({"delete_task"})
MEDIA_STATUSES = frozenset({"planned", "in_progress", "completed", "dropped"})

_SPHERE_EN = {
    "Работа": "Work",
    "Учёба": "Study",
    "Здоровье": "Health",
    "Быт": "Home",
    "Саморазвитие": "Growth",
    "Прочее": "Other",
}
_STATUS_LABELS_RU = {"planned": "В планах", "in_progress": "В процессе", "completed": "Завершено", "dropped": "Дропнуто"}
_STATUS_LABELS_EN = {"planned": "Planned", "in_progress": "In Progress", "completed": "Completed", "dropped": "Dropped"}
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def _normalize_due_iso(raw: Any, today: date | None = None) -> tuple[str | None, bool]:
    if raw is None:
        return None, True
    text = str(raw).strip()
    if not text:
        return "", True
    ref = today or date.today()
    low = text.lower()
    if low in ("today", "сегодня"):
        return ref.isoformat(), True
    if low in ("tomorrow", "завтра"):
        return (ref + timedelta(days=1)).isoformat(), True
    if low in ("day_after_tomorrow", "послезавтра"):
        return (ref + timedelta(days=2)).isoformat(), True
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
            return date.fromisoformat(text).isoformat(), True
        if re.match(r"^\d{1,2}\.\d{1,2}\.\d{4}$", text):
            d, m, y = map(int, text.split("."))
            return date(y, m, d).isoformat(), True
        if re.match(r"^\d{1,2}\.\d{1,2}$", text):
            d, m = map(int, text.split("."))
            return date(ref.year, m, d).isoformat(), True
    except ValueError:
        return None, False
    return None, False


def _normalize_time_str(raw: Any) -> tuple[str | None, bool]:
    if raw is None:
        return None, True
    text = str(raw).strip()
    if not text:
        return "", True
    m = _TIME_RE.match(text)
    if not m:
        return None, False
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None, False
    return f"{hh:02d}:{mm:02d}", True


def _normalize_sphere(raw: Any, default: str = "Прочее") -> str:
    txt = str(raw or "").strip()
    return get_direction_meta(txt)["id"] if txt else default


def _resolve_tierlist_info(raw_cat: Any, tierlists: list[dict]) -> dict | None:
    raw = str(raw_cat or "").strip()
    if not raw:
        return None
    resolved_id = tierlist_store.resolve_tierlist_id(raw, default="")
    if not resolved_id or resolved_id == "all":
        return None
    for tl in tierlists:
        if tl.get("id") == resolved_id:
            return tl
    return {"id": resolved_id, "name_ru": resolved_id, "name_en": resolved_id, "emoji": "⭐"}


def _fmt_schedule_preview(due_iso: str, task_time: str, sphere: str, lang: str) -> str:
    parts = [_SPHERE_EN.get(sphere, sphere) if lang == "en" else sphere]
    if due_iso:
        try:
            d = date.fromisoformat(due_iso)
            parts.append(d.strftime("%d.%m.%Y") if lang == "ru" else due_iso)
        except ValueError:
            parts.append(due_iso)
    else:
        parts.append("No date" if lang == "en" else "Без даты")
    if task_time:
        parts.append(task_time)
    return " · ".join(parts)


def _ok_preview(
    action_id: str,
    action_type: str,
    label: str,
    detail: str,
    params: dict[str, Any],
    *,
    warning: str = "",
    before_state: str = "",
    destructive: bool = False,
) -> dict[str, Any]:
    return {
        "action_id": action_id,
        "type": action_type,
        "valid": True,
        "destructive": destructive,
        "warning": warning,
        "label": label,
        "detail": detail,
        "before_state": before_state,
        "params": params,
    }


def _err_preview(action_id: str, action_type: str, msg_ru: str, msg_en: str, is_en: bool, title_hint: str = "") -> dict[str, Any]:
    return {
        "action_id": action_id,
        "type": action_type or "unknown",
        "valid": False,
        "destructive": action_type in DESTRUCTIVE_ACTIONS,
        "warning": msg_en if is_en else msg_ru,
        "label": title_hint or action_type or ("Unknown action" if is_en else "Неизвестное действие"),
        "detail": "",
        "before_state": "",
        "params": {},
    }


def _preview_task_target_action(
    action_id: str,
    action_type: str,
    raw_action: dict[str, Any],
    ctx: dict[str, Any],
    today_d: date,
    lang: str,
) -> dict[str, Any]:
    is_en = lang == "en"
    target_key = str(
        raw_action.get("task_id_or_title") or raw_action.get("task_id") or raw_action.get("title") or ""
    ).strip()
    matched, status = resolve_task_target(target_key, ctx.get("tasks", []), ctx.get("task_by_ref"))
    if not matched:
        return _err_preview(action_id, action_type, f"Задача не найдена: «{target_key}»", f"Task not found: \"{target_key}\"", is_en, target_key)

    warn = ""
    if status == "ambiguous":
        warn = (
            f"Found multiple similar tasks; matched \"{matched['title']}\""
            if is_en
            else f"Найдено несколько похожих задач, выбрана «{matched['title']}»"
        )
    before = _fmt_schedule_preview(matched.get("due_iso", ""), matched.get("time", ""), matched.get("direction", "Прочее"), lang)
    base_params = {"task_id": matched["id"], "raw_title": matched.get("raw_title", ""), "title": matched["title"]}

    if action_type == "complete_task":
        return _ok_preview(
            action_id, action_type,
            f"Complete: {matched['title']}" if is_en else f"Закрыть задачу: {matched['title']}",
            "Move to archive / advance recurrence" if is_en else "Переместить в архив / сдвинуть повтор",
            base_params, warning=warn, before_state=before,
        )

    if action_type == "delete_task":
        return _ok_preview(
            action_id, action_type,
            f"Delete permanently: {matched['title']}" if is_en else f"Удалить задачу: {matched['title']}",
            "Permanent deletion from tasks.md" if is_en else "Безвозвратное удаление из списка задач",
            base_params, warning=warn, before_state=before, destructive=True,
        )

    if action_type == "toggle_task_in_progress":
        now_active = not bool(matched.get("is_in_progress"))
        detail = ("Mark as In Progress" if now_active else "Pause In Progress") if is_en else (
            "Отметить «В процессе»" if now_active else "Снять статус «В процессе»"
        )
        return _ok_preview(
            action_id, action_type,
            f"Toggle In Progress: {matched['title']}" if is_en else f"Статус «В процессе»: {matched['title']}",
            detail, base_params, warning=warn, before_state=before,
        )

    if action_type == "reschedule_task":
        due_iso, due_ok = _normalize_due_iso(raw_action.get("due") if "due" in raw_action else None, today_d)
        time_str, time_ok = _normalize_time_str(raw_action.get("task_time") if "task_time" in raw_action else None)
        if not due_ok:
            return _err_preview(action_id, action_type, "Некорректная новая дата", "Invalid new due date", is_en, matched["title"])
        if not time_ok:
            return _err_preview(action_id, action_type, "Некорректное новое время", "Invalid new time", is_en, matched["title"])
        if due_iso is None and time_str is None:
            return _err_preview(action_id, action_type, "Не указаны новая дата или время", "Specify new date or time", is_en, matched["title"])

        eff_due = due_iso if due_iso is not None else matched.get("due_iso", "")
        eff_time = "" if due_iso == "" else (time_str if time_str is not None else matched.get("time", ""))
        after = _fmt_schedule_preview(eff_due, eff_time, matched.get("direction", "Прочее"), lang)
        params: dict[str, Any] = {"task_id": matched["id"], "title": matched["title"]}
        if due_iso is not None:
            params["due"] = due_iso
        if time_str is not None:
            params["task_time"] = time_str
        return _ok_preview(
            action_id, action_type,
            f"Reschedule: {matched['title']}" if is_en else f"Перенести задачу: {matched['title']}",
            f"{before} -> {after}", params, warning=warn, before_state=before,
        )

    if action_type == "edit_task":
        new_title = str(raw_action.get("new_title") or raw_action.get("title") or "").strip()
        if not new_title or new_title == target_key or new_title.startswith("#"):
            new_title = matched["title"]
        new_sphere = _normalize_sphere(raw_action.get("sphere"), matched.get("direction", "Прочее"))
        due_iso, due_ok = _normalize_due_iso(raw_action.get("due") if "due" in raw_action else matched.get("due_iso", ""), today_d)
        time_str, time_ok = _normalize_time_str(raw_action.get("task_time") if "task_time" in raw_action else matched.get("time", ""))
        if not due_ok or not time_ok:
            return _err_preview(action_id, action_type, "Некорректные дата или время при редактировании", "Invalid date/time in edit_task", is_en, matched["title"])
        try:
            prio = max(1, min(3, int(raw_action["priority"]) if raw_action.get("priority") is not None else int(matched.get("priority") or 1)))
        except (TypeError, ValueError):
            prio = int(matched.get("priority") or 1)
        rec = None
        if "recurrence" in raw_action:
            r = str(raw_action.get("recurrence") or "").strip()
            rec = "" if r.lower() in ("", "none", "once", "нет") else r
        after = _fmt_schedule_preview(due_iso or "", time_str or "", new_sphere, lang)
        return _ok_preview(
            action_id, action_type,
            f"Edit task: {new_title}" if is_en else f"Изменить задачу: {new_title}",
            f"{before} -> {after}",
            {
                "task_id": matched["id"],
                "raw_title": matched.get("raw_title", ""),
                "new_title": new_title,
                "new_sphere": new_sphere,
                "new_due": due_iso or "",
                "new_priority": prio,
                "new_recurrence": rec,
                "new_time": time_str,
            },
            warning=warn, before_state=before,
        )

    if action_type == "add_subtask":
        sub_title = str(raw_action.get("subtask_title") or "").strip()
        if not sub_title:
            return _err_preview(action_id, action_type, "Не указан текст подзадачи", "Subtask title is required", is_en, matched["title"])
        return _ok_preview(
            action_id, action_type,
            f"Add subtask to «{matched['title']}»" if is_en else f"Добавить подзадачу в «{matched['title']}»",
            f"+ {sub_title}", {"task_id": matched["id"], "subtask_title": sub_title},
            warning=warn, before_state=before,
        )

    if action_type == "toggle_subtask":
        sub_key = str(raw_action.get("subtask_id_or_title") or "").strip()
        subs = matched.get("subtasks", [])
        sub_hit = next(
            (s for s in subs if str(s.get("id", "")) == sub_key or str(s.get("content", "")).strip().lower() == sub_key.lower()),
            None,
        ) or next((s for s in subs if sub_key.lower() in str(s.get("content", "")).lower()), None)
        if not sub_hit:
            return _err_preview(action_id, action_type, f"Подзадача «{sub_key}» не найдена", f"Subtask \"{sub_key}\" not found", is_en, matched["title"])
        next_mark = ("Done" if not sub_hit.get("checked") else "Pending") if is_en else (
            "Выполнено" if not sub_hit.get("checked") else "Снять галочку"
        )
        return _ok_preview(
            action_id, action_type, f"{matched['title']}: {sub_hit.get('content', '')}",
            next_mark, {"task_id": matched["id"], "subtask_id": sub_hit["id"]},
            warning=warn, before_state=before,
        )

    tl = _resolve_tierlist_info(raw_action.get("category") or "movies", ctx.get("tierlists", []))
    if not tl:
        return _err_preview(action_id, action_type, "Целевой тир-лист не найден", "Target tier list not found", is_en, matched["title"])
    cat_name = tl["name_en"] if is_en else tl["name_ru"]
    raw_rating = raw_action.get("rating")
    rating_val = None
    if raw_rating is not None and str(raw_rating).strip() != "":
        try:
            rating_val = max(0.0, min(10.0, round(float(str(raw_rating).replace(",", ".")), 2)))
        except (TypeError, ValueError):
            rating_val = None
    detail = f"{matched['title']} -> {cat_name}" + (f" · ★ {rating_val:g}/10" if rating_val is not None else "")
    return _ok_preview(
        action_id, action_type,
        f"Move to {cat_name}: {matched['title']}" if is_en else f"Перенести в «{cat_name}»: {matched['title']}",
        detail,
        {"task_id": matched["id"], "category": tl["id"], "note": str(raw_action.get("note") or ""), "rating": rating_val},
        warning=warn, before_state=before,
    )


def _preview_media_action(
    action_id: str,
    action_type: str,
    raw_action: dict[str, Any],
    ctx: dict[str, Any],
    lang: str,
) -> dict[str, Any]:
    is_en = lang == "en"
    tl = _resolve_tierlist_info(raw_action.get("category"), ctx.get("tierlists", []))
    if not tl:
        return _err_preview(action_id, action_type, f"Тир-лист не найден: {raw_action.get('category', '')}", f"Tier list not found: {raw_action.get('category', '')}", is_en)
    title = str(raw_action.get("title") or "").strip()
    if not title:
        return _err_preview(action_id, action_type, "Не указано название элемента", "Media title is required", is_en)

    cat_name = tl["name_en"] if is_en else tl["name_ru"]
    existing_item = resolve_media_target(tl["id"], title, ctx.get("media_items", []))
    raw_status = str(raw_action.get("status") or "").strip().lower()
    if raw_status not in MEDIA_STATUSES:
        raw_status = ""

    rating_val = None
    if raw_action.get("rating") is not None and str(raw_action.get("rating")).strip() != "":
        try:
            parsed_rating = max(0.0, min(10.0, round(float(str(raw_action["rating"]).replace(",", ".")), 2)))
            if not (parsed_rating == 0.0 and raw_status in ("", "planned", "in_progress")):
                rating_val = parsed_rating
        except (TypeError, ValueError):
            return _err_preview(action_id, action_type, "Оценка должна быть числом от 0 до 10", "Rating must be a number between 0 and 10", is_en, title)

    raw_note = raw_action.get("note")
    note_val = str(raw_note).strip() if raw_note is not None else None
    if note_val == "" and (not existing_item or not existing_item.get("note")):
        note_val = None
    status_map = _STATUS_LABELS_EN if is_en else _STATUS_LABELS_RU

    if action_type == "add_media" and not existing_item:
        eff_status = raw_status or ("completed" if rating_val is not None else "planned")
        parts = [f"{tl.get('emoji', '⭐')} {cat_name}", status_map.get(eff_status, eff_status)]
        if rating_val is not None:
            parts.append(f"★ {rating_val:g}/10")
        if note_val:
            parts.append(note_val)
        return _ok_preview(
            action_id, "add_media",
            f"Add to {cat_name}: {title}" if is_en else f"Добавить в «{cat_name}»: {title}",
            " · ".join(parts),
            {"category": tl["id"], "title": title, "status": eff_status, "rating": rating_val, "note": note_val or ""},
        )

    if not existing_item:
        return _err_preview(action_id, action_type, f"Запись «{title}» не найдена в «{cat_name}»", f"Item \"{title}\" not found in {cat_name}", is_en, title)
    before = status_map.get(existing_item.get("status", ""), "")
    if existing_item.get("rating") is not None:
        before += f" · ★ {existing_item['rating']}/10"
    patch: dict[str, Any] = {}
    eff_status = raw_status or ("completed" if (rating_val is not None and existing_item.get("status") in ("planned", "in_progress")) else "")
    if eff_status:
        patch["status"] = eff_status
    if rating_val is not None:
        patch["rating"] = rating_val
    if note_val is not None:
        patch["note"] = note_val
    if not patch:
        return _err_preview(action_id, action_type, "Не указаны изменения (статус, оценка или заметка)", "Specify status, rating, or note update", is_en, existing_item["title"])

    after_parts = [f"{tl.get('emoji', '⭐')} {cat_name}"]
    if "status" in patch:
        after_parts.append(status_map.get(patch["status"], patch["status"]))
    if "rating" in patch:
        after_parts.append(f"★ {patch['rating']:g}/10")
    if patch.get("note"):
        after_parts.append(patch["note"])
    return _ok_preview(
        action_id, "update_media_progress",
        f"Update in {cat_name}: {existing_item['title']}" if is_en else f"Обновить в «{cat_name}»: {existing_item['title']}",
        " · ".join(after_parts),
        {"category": tl["id"], "title": existing_item["title"], **patch},
        before_state=before,
    )


def normalize_and_preview_action(
    raw_action: dict[str, Any],
    ctx: dict[str, Any],
    lang: str = "ru",
    index: int = 0,
) -> dict[str, Any]:
    """Validates raw LLM action parameters against live state and builds a preview card."""
    is_en = lang == "en"
    action_type = str((raw_action or {}).get("type") or "").strip()
    action_id = f"act_{index + 1}"
    today_d = date.fromisoformat(ctx["today_iso"])

    if action_type not in SUPPORTED_ACTION_TYPES:
        return _err_preview(action_id, action_type, f"Неподдерживаемое действие: {action_type}", f"Unsupported action: {action_type}", is_en)

    if action_type == "add_task":
        title = str(raw_action.get("title") or "").strip()
        if not title:
            return _err_preview(action_id, action_type, "Не указано название задачи", "Task title is required", is_en)
        sphere = _normalize_sphere(raw_action.get("sphere"), "Прочее")
        due_iso, due_ok = _normalize_due_iso(raw_action.get("due") or "", today_d)
        time_str, time_ok = _normalize_time_str(raw_action.get("task_time") or "")
        if not due_ok:
            return _err_preview(action_id, action_type, "Некорректная дата дедлайна", "Invalid due date format", is_en, title)
        if not time_ok:
            return _err_preview(action_id, action_type, "Некорректное время (ожидается ЧЧ:ММ)", "Invalid time (expected HH:MM)", is_en, title)
        rec = str(raw_action.get("recurrence") or "").strip()
        if rec.lower() in ("none", "once", "нет", "разовая"):
            rec = ""
        try:
            prio = max(1, min(3, int(raw_action.get("priority") or 1)))
        except (TypeError, ValueError):
            prio = 1
        raw_subs = raw_action.get("subtasks")
        subtasks = [str(s).strip() for s in raw_subs if str(s).strip()] if isinstance(raw_subs, list) else []
        detail = _fmt_schedule_preview(due_iso or "", time_str or "", sphere, lang)
        if rec:
            detail += f" · 🔁 {rec}"
        if subtasks:
            detail += f" · +{len(subtasks)} " + ("subtasks" if is_en else "подзадач")
        return _ok_preview(
            action_id, "add_task",
            f"Add task: {title}" if is_en else f"Создать задачу: {title}",
            detail,
            {
                "title": title,
                "sphere": sphere,
                "due": due_iso or "",
                "task_time": time_str or "",
                "priority": prio,
                "recurrence": rec,
                "subtasks": subtasks,
            },
        )

    if action_type in {"add_media", "update_media_progress"}:
        return _preview_media_action(action_id, action_type, raw_action, ctx, lang)

    if action_type == "create_tierlist":
        name_ru = str(raw_action.get("name_ru") or "").strip()
        name_en = str(raw_action.get("name_en") or "").strip()
        if not name_ru and not name_en:
            return _err_preview(action_id, action_type, "Не указано название нового тир-листа", "Tier list name is required", is_en)
        display_ru, display_en = name_ru or name_en, name_en or name_ru
        emoji = str(raw_action.get("emoji") or "⭐").strip() or "⭐"
        return _ok_preview(
            action_id, "create_tierlist",
            f"Create tier list: {display_en}" if is_en else f"Создать тир-лист: {display_ru}",
            f"{emoji} {display_ru} / {display_en}",
            {
                "name_ru": display_ru,
                "name_en": display_en,
                "emoji": emoji,
                "color": str(raw_action.get("color") or "#6366F1").strip(),
                "verb_ru": str(raw_action.get("verb_ru") or "В процессе").strip(),
                "verb_en": str(raw_action.get("verb_en") or "In Progress").strip(),
            },
        )

    return _preview_task_target_action(action_id, action_type, raw_action, ctx, today_d, lang)
