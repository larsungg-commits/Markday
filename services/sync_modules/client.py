"""
Todoist Sync Client Module (services/sync_modules/client.py)
Handles Todoist API token, dynamic proxy/direct fallback, network retries,
and fetching active/completed tasks, projects, and sections.
"""
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
import httpx
from todoist_api_python.api import TodoistAPI

from services.secrets import get_todoist_token
from services.storage import CONFIG_PATH, get_config
from services.sync_modules.state import safe_print


def _sanitize_proxy_env() -> None:
    """Strips unsupported socks* proxy env vars when socksio is absent so httpx uses HTTP(S)_PROXY."""
    try:
        import importlib.util
        if importlib.util.find_spec("socksio") is not None:
            return
    except Exception:
        return
    for key in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        if os.environ.get(key, "").strip().lower().startswith("socks"):
            os.environ.pop(key, None)


def _has_socksio() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("socksio") is not None
    except Exception:
        return False


def _detect_system_http_proxy() -> str | None:
    """Reads active HTTP(S) proxy from env or Windows Registry, ignoring unsupported socks proxies."""
    _sanitize_proxy_env()
    allow_socks = _has_socksio()

    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        val = os.environ.get(key, "").strip()
        if val and (allow_socks or not val.lower().startswith("socks")):
            return val

    try:
        reg_proxies = urllib.request.getproxies()
        for scheme in ("https", "http", "all"):
            val = (reg_proxies.get(scheme) or "").strip()
            if val and (allow_socks or not val.lower().startswith("socks")):
                return val
    except Exception:
        pass
    return None


def _build_httpx_client(mode: str = "direct", explicit_proxy: str = "") -> httpx.Client:
    """Creates a fresh httpx.Client without inheriting stale proxy state from process startup."""
    if mode == "explicit" and explicit_proxy:
        return httpx.Client(proxy=explicit_proxy, trust_env=False, timeout=15.0)
    if mode == "system":
        sys_proxy = _detect_system_http_proxy()
        if sys_proxy:
            return httpx.Client(proxy=sys_proxy, trust_env=False, timeout=15.0)
    return httpx.Client(trust_env=False, timeout=15.0)


_sanitize_proxy_env()

API_TOKEN = get_todoist_token()
api = TodoistAPI(API_TOKEN, client=_build_httpx_client("direct")) if API_TOKEN else None
_API_MODE = "direct"

_CACHE_PROJECTS = None
_CACHE_INBOX = None
_CACHE_SECTIONS = None
_CACHE_TIMESTAMP = 0
CACHE_TTL = 1800


def _close_api_client(api_obj) -> None:
    try:
        if api_obj is not None and getattr(api_obj, "_client", None) is not None:
            api_obj._client.close()
    except Exception:
        pass


def reset_api_client(mode: str | None = None):
    """Builds a fresh TodoistAPI/httpx.Client for the requested transport mode ('direct'|'system'|'explicit')."""
    global api, API_TOKEN, _API_MODE
    _sanitize_proxy_env()
    token = get_todoist_token()
    if not token:
        _close_api_client(api)
        api = None
        API_TOKEN = ""
        return None

    cfg_proxy = (get_config().get("proxy") or "").strip()
    target_mode = mode or ("explicit" if cfg_proxy else "direct")
    _close_api_client(api)
    API_TOKEN = token
    _API_MODE = target_mode
    api = TodoistAPI(API_TOKEN, client=_build_httpx_client(target_mode, cfg_proxy))
    return api


def get_api():
    global api, API_TOKEN
    _sanitize_proxy_env()
    token = get_todoist_token()
    if token and token != API_TOKEN:
        return reset_api_client(_API_MODE)
    elif api is None and token:
        return reset_api_client(_API_MODE)
    return api


def invalidate_client_cache():
    global _CACHE_PROJECTS, _CACHE_INBOX, _CACHE_SECTIONS, _CACHE_TIMESTAMP
    _CACHE_PROJECTS = None
    _CACHE_INBOX = None
    _CACHE_SECTIONS = None
    _CACHE_TIMESTAMP = 0


def fetch_todoist_data(force_refresh: bool = False):
    global _CACHE_PROJECTS, _CACHE_INBOX, _CACHE_SECTIONS, _CACHE_TIMESTAMP
    token = get_todoist_token()
    if not token:
        raise ValueError("Todoist API token not configured.")

    cfg_proxy = (get_config().get("proxy") or "").strip()
    if cfg_proxy:
        modes = ["explicit", "direct"]
    else:
        has_sys_proxy = bool(_detect_system_http_proxy())
        modes = ["direct", "system"] if has_sys_proxy else ["direct"]

    last_error = None
    now = time.time()
    use_cached_meta = (
        not force_refresh
        and _CACHE_PROJECTS is not None
        and (now - _CACHE_TIMESTAMP) < CACHE_TTL
    )

    for mode in modes:
        active_api = reset_api_client(mode)
        if not active_api:
            raise ValueError("Todoist API token not configured.")

        attempts = 2 if len(modes) == 1 or mode == modes[-1] else 1
        for attempt in range(1, attempts + 1):
            try:
                if use_cached_meta:
                    projects = _CACHE_PROJECTS
                    inbox = _CACHE_INBOX
                    sections = _CACHE_SECTIONS
                else:
                    projects = []
                    for p in active_api.get_projects():
                        projects.extend(p if isinstance(p, list) else [p])

                    inbox = next((p for p in projects if p.name == "Inbox" or p.is_inbox_project), None)
                    if not inbox and projects:
                        inbox = projects[0]

                    sections = []
                    if inbox:
                        for s in active_api.get_sections(project_id=inbox.id):
                            sections.extend(s if isinstance(s, list) else [s])

                    _CACHE_PROJECTS = projects
                    _CACHE_INBOX = inbox
                    _CACHE_SECTIONS = sections
                    _CACHE_TIMESTAMP = now

                tasks = []
                for t in active_api.get_tasks():
                    tasks.extend(t if isinstance(t, list) else [t])

                return projects, inbox, sections, tasks
            except Exception as e:
                last_error = e
                use_cached_meta = False
                invalidate_client_cache()
                safe_print(f"[Todoist Sync] mode={mode} attempt={attempt}/{attempts} failed: {e}")
                if attempt < attempts:
                    time.sleep(1.5)

    raise last_error


def fetch_completed_ids_and_keys(days: int = 7) -> tuple[set[str], set[str], bool]:
    completed_ids = set()
    completed_keys = set()
    active_api = get_api()
    if not active_api:
        return completed_ids, completed_keys, False

    try:
        from core.tasks_parser import clean_task_display_text

        now_utc = datetime.now(timezone.utc)
        comp_paginator = active_api.get_completed_tasks_by_completion_date(
            since=now_utc - timedelta(days=days), until=now_utc + timedelta(days=1)
        )
        for page in comp_paginator:
            items = page if isinstance(page, list) else [page]
            for it in items:
                tid = str(
                    (it.get("task_id") or it.get("id") or "")
                    if isinstance(it, dict)
                    else (getattr(it, "task_id", None) or getattr(it, "id", None) or "")
                )
                cnt = it.get("content", "") if isinstance(it, dict) else getattr(it, "content", "")
                if tid:
                    completed_ids.add(tid)
                if cnt:
                    clean_norm = re.sub(r'[\-_.:;,"\'`()]+', " ", clean_task_display_text(cnt).lower())
                    clean_norm = re.sub(r"\s+", " ", clean_norm).strip()
                    completed_keys.add(clean_norm)
                    completed_keys.add(clean_task_display_text(cnt).lower().strip())
        return completed_ids, completed_keys, True
    except Exception as e:
        safe_print(f"[Todoist Sync] Could not fetch completed tasks history: {e}")
        return completed_ids, completed_keys, False


def get_or_create_section(section_name, inbox_project, sections):
    active_api = get_api()
    if not active_api or not inbox_project:
        return None
    section_name = section_name[:50]
    for s in sections:
        if s.name == section_name:
            return s.id
    try:
        new_s = active_api.add_section(name=section_name, project_id=inbox_project.id)
        sections.append(new_s)
        return new_s.id
    except Exception as e:
        safe_print(f"[Todoist Sync] Failed to create section {section_name}: {e}")
        return None
