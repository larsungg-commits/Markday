"""
Hub Bridge (core/bridges/hub_bridge.py)
Aggregates Today focus tasks, zero-input Directions Horizon from tasks.md,
and In-Progress Media for the minimalist Today Hub.
"""
from datetime import date, timedelta

from core.bridges.base import BaseBridge
from core.bridges.tasks import archive as tasks_archive
from core.bridges.tasks import crud as tasks_crud
from core.directions import DIRECTIONS
from core.media_store import get_active_media_summary
from core.tasks_modules.loader import compute_heat_level
from core.tasks_modules.mutations import MONTHS_RU
from services.settings_service import get_settings
from services.sync_runner import get_sync_status

_WEEKDAYS_SHORT_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


class HubBridge(BaseBridge):
    """Bridge controller for the Today Hub dashboard."""

    def get_hub_data(self):
        with self.lock:
            cfg = get_settings()
            today = date.today()
            today_iso = today.isoformat()

            sections = tasks_crud.get_tasks("All", "")
            all_tasks = []
            for sec in sections:
                all_tasks.extend(sec.get("tasks", []))

            # 1. Focus tasks: overdue + today + next 2 days + in-progress
            focus_tasks = []
            overdue_count = 0
            today_count = 0
            week_count = 0

            for t in all_tasks:
                delta = t.get("days_delta")
                if delta is not None:
                    if delta < 0:
                        overdue_count += 1
                    elif delta == 0:
                        today_count += 1
                    if delta <= 7:
                        week_count += 1

                if t.get("is_overdue") or (delta is not None and delta <= 2) or t.get("is_in_progress"):
                    item = dict(t)
                    if t.get("is_in_progress"):
                        item["bucket"] = "in_progress"
                    elif t.get("is_overdue"):
                        item["bucket"] = "overdue"
                    elif delta == 0:
                        item["bucket"] = "today"
                    else:
                        item["bucket"] = "upcoming"
                    focus_tasks.append(item)

            bucket_rank = {"in_progress": 0, "overdue": 1, "today": 2, "upcoming": 3}
            focus_tasks.sort(
                key=lambda x: (
                    bucket_rank.get(x["bucket"], 9),
                    x["days_delta"] if x.get("days_delta") is not None else 999,
                    x.get("time") or "99:99",
                    -(x.get("priority") or 1),
                    x.get("title", "").lower(),
                )
            )

            # 2. Directions Horizon (auto-derived from tasks.md — zero extra manual entry)
            directions_horizon = []
            for d in DIRECTIONS:
                dir_id = d["id"]
                dir_tasks = [t for t in all_tasks if t.get("direction", "Прочее") == dir_id]
                dated_tasks = sorted(
                    [t for t in dir_tasks if t.get("due_iso")],
                    key=lambda x: (x["due_iso"], -(x.get("priority") or 1)),
                )
                undated_tasks = sorted(
                    [t for t in dir_tasks if not t.get("due_iso")],
                    key=lambda x: (-(x.get("priority") or 1), x.get("title", "").lower()),
                )
                ordered = dated_tasks + undated_tasks
                next_dl = dated_tasks[0]["due"] if dated_tasks else ""
                next_dl_iso = dated_tasks[0]["due_iso"] if dated_tasks else ""
                dir_overdue = sum(1 for t in dir_tasks if t.get("is_overdue"))

                directions_horizon.append({
                    "id": dir_id,
                    "label": d["label"],
                    "color": d["color"],
                    "bg": d["bg"],
                    "active_count": len(dir_tasks),
                    "overdue_count": dir_overdue,
                    "dated_count": len(dated_tasks),
                    "undated_count": len(undated_tasks),
                    "next_deadline": next_dl,
                    "next_deadline_iso": next_dl_iso,
                    "preview_tasks": [
                        {
                            "id": t["id"],
                            "title": t["title"],
                            "due": t["due"],
                            "due_iso": t["due_iso"],
                            "is_overdue": t["is_overdue"],
                            "is_today": t["is_today"],
                            "is_in_progress": t["is_in_progress"],
                            "priority": t["priority"],
                            "raw_title": t["raw_title"],
                        }
                        for t in ordered[:3]
                    ],
                })

            # 3. Completed stats (today / week / month / year / all) + today list + archive date counts
            completed_today = 0
            completed_week = 0
            completed_month = 0
            completed_year = 0
            completed_all = 0
            completed_today_list = []
            counts_by_date = {}
            week_start_iso = (today - timedelta(days=today.weekday())).isoformat()
            month_prefix = f"{today.year:04d}-{today.month:02d}"
            year_prefix = f"{today.year:04d}"
            cur_month_header = f"{MONTHS_RU[today.month - 1]} {today.year}".lower()
            try:
                arch = tasks_archive.get_archived_tasks("All", "All", "")
                arch_tasks = arch.get("tasks", [])
                completed_all = len(arch_tasks)
                for t in arch_tasks:
                    f_date = t.get("fact_date") or ""
                    m_header = (t.get("month") or "").strip().lower()
                    if f_date:
                        counts_by_date[f_date] = counts_by_date.get(f_date, 0) + 1
                    if f_date == today_iso:
                        completed_today += 1
                        completed_today_list.append({
                            "title": t.get("title", ""),
                            "raw_title": t.get("raw_title", ""),
                            "direction": t.get("direction", "Прочее"),
                            "direction_color": t.get("direction_color", "#64748B"),
                            "direction_bg": t.get("direction_bg", "rgba(100, 116, 139, 0.12)"),
                            "due": t.get("due", ""),
                        })
                    if f_date and week_start_iso <= f_date <= today_iso:
                        completed_week += 1
                    if (f_date and f_date.startswith(month_prefix)) or (not f_date and m_header == cur_month_header):
                        completed_month += 1
                    if (f_date and f_date.startswith(year_prefix)) or (not f_date and m_header.endswith(year_prefix)):
                        completed_year += 1
            except Exception:
                pass

            # 3b. 7-day workload forecast
            day_loads = {}
            for t in all_tasks:
                d_iso = t.get("due_iso") or ""
                if not d_iso:
                    continue
                bucket = day_loads.setdefault(d_iso, {"count": 0, "weight_sum": 0})
                bucket["count"] += 1
                bucket["weight_sum"] += int(t.get("weight", 1) or 1)

            week_forecast = []
            for offset in range(7):
                d = today + timedelta(days=offset)
                iso = d.isoformat()
                info = day_loads.get(iso, {"count": 0, "weight_sum": 0})
                cnt = info["count"]
                wsum = info["weight_sum"]
                week_forecast.append({
                    "iso": iso,
                    "day_num": d.day,
                    "weekday": _WEEKDAYS_SHORT_RU[d.weekday()],
                    "count": cnt,
                    "weight_sum": wsum,
                    "heat_level": compute_heat_level(cnt, wsum),
                    "is_today": offset == 0,
                })

            # 3c. 12-week activity pulse heatmap (84 cells aligned Mon..Sun)
            this_monday = today - timedelta(days=today.weekday())
            start_day = this_monday - timedelta(weeks=11)
            heatmap_days = []
            active_days_12w = 0
            total_12w = 0
            for i in range(84):
                d = start_day + timedelta(days=i)
                iso = d.isoformat()
                is_future = d > today
                cnt = 0 if is_future else counts_by_date.get(iso, 0)
                if not is_future and cnt > 0:
                    active_days_12w += 1
                    total_12w += cnt
                if cnt == 0:
                    level = 0
                elif cnt <= 2:
                    level = 1
                elif cnt <= 4:
                    level = 2
                elif cnt <= 7:
                    level = 3
                else:
                    level = 4
                heatmap_days.append({
                    "iso": iso,
                    "label": d.strftime("%d.%m.%Y"),
                    "count": cnt,
                    "level": level,
                    "is_today": d == today,
                    "is_future": is_future,
                })

            last_7d_count = sum(counts_by_date.get((today - timedelta(days=k)).isoformat(), 0) for k in range(7))
            best_day_count = max(counts_by_date.values(), default=0)
            activity_pulse = {
                "days": heatmap_days,
                "active_days_12w": active_days_12w,
                "total_12w": total_12w,
                "last_7d_count": last_7d_count,
                "best_day_count": best_day_count,
            }

            # 4. Media in progress & planned count (only reads media.md)
            media_in_progress = []
            media_planned_count = 0
            try:
                media_in_progress, media_planned_count = get_active_media_summary()
            except Exception as e:
                print(f"[HubBridge] Media error: {e}")

            total_active = len(all_tasks)
            return {
                "user_name": cfg.get("user_name", "User"),
                "theme": cfg.get("theme", "light"),
                "today_iso": today_iso,
                "focus_tasks": focus_tasks,
                "directions_horizon": directions_horizon,
                "media_in_progress": media_in_progress,
                "media_planned_count": media_planned_count,
                "completed_today_list": completed_today_list,
                "week_forecast": week_forecast,
                "activity_pulse": activity_pulse,
                "stats": {
                    "overdue_count": overdue_count,
                    "today_count": today_count,
                    "week_count": week_count,
                    "total_active": total_active,
                    "completed_today": completed_today,
                    "completed_week": completed_week,
                    "completed_month": completed_month,
                    "completed_year": completed_year,
                    "completed_all": completed_all,
                    "total_created": total_active + completed_all,
                    "current_month_label": MONTHS_RU[today.month - 1],
                },
                "sync_status": get_sync_status(),
            }
