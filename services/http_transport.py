"""Shared HTTP proxy detection, env sanitization, and keep-alive client pool for Markday."""
from __future__ import annotations

import importlib.util
import os
import threading
import urllib.request
from typing import Callable

import httpx

from services.storage import get_config


_REAL_HTTPX_CLIENT = httpx.Client
_POOL_LOCK = threading.Lock()
_CLIENT_POOL: dict[tuple[str, float], httpx.Client] = {}
_MAX_POOLED_CLIENTS = 6


class TransportError(RuntimeError):
    """Typed network or proxy configuration error."""

    def __init__(self, message: str, code: str = "network_error"):
        super().__init__(message)
        self.code = code


def has_socksio() -> bool:
    try:
        return importlib.util.find_spec("socksio") is not None
    except Exception:
        return False


def sanitize_proxy_env() -> None:
    """Strips socks* env vars when socksio is absent so httpx/urllib use HTTP(S) cleanly."""
    if has_socksio():
        return
    for key in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        if os.environ.get(key, "").strip().lower().startswith("socks"):
            os.environ.pop(key, None)


def is_supported_proxy(proxy_url: str) -> bool:
    url = str(proxy_url or "").strip()
    if not url:
        return False
    if url.lower().startswith("socks"):
        return has_socksio()
    return url.lower().startswith(("http://", "https://"))


def detect_system_http_proxy(getproxies_fn: Callable[[], dict] | None = None) -> str:
    """Detects active system HTTP(S) proxy from env or OS proxy configuration."""
    sanitize_proxy_env()
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        val = os.environ.get(key, "").strip()
        if is_supported_proxy(val):
            return val
    fn = getproxies_fn or urllib.request.getproxies
    try:
        proxies = fn() or {}
    except Exception:
        return ""
    for scheme in ("https", "http", "all"):
        candidate = str(proxies.get(scheme) or "").strip()
        if is_supported_proxy(candidate):
            return candidate
    return ""


def candidate_transports(
    explicit_proxy: str | None = None,
    *,
    get_config_fn: Callable[[], dict] | None = None,
    getproxies_fn: Callable[[], dict] | None = None,
    direct_first: bool = False,
) -> list[tuple[str, str | None]]:
    """Builds ordered transport candidates: explicit -> direct or system <-> direct."""
    if explicit_proxy is None:
        cfg_fn = get_config_fn or get_config
        explicit_proxy = str((cfg_fn() or {}).get("proxy") or "").strip()
    else:
        explicit_proxy = str(explicit_proxy or "").strip()

    if explicit_proxy:
        if not is_supported_proxy(explicit_proxy):
            raise TransportError(
                "Configured proxy protocol requires HTTP/HTTPS (or socksio for SOCKS)",
                code="proxy_error",
            )
        return [("explicit", explicit_proxy), ("direct", None)]

    sys_proxy = detect_system_http_proxy(getproxies_fn=getproxies_fn)
    if direct_first:
        return [("direct", None), ("system", sys_proxy)] if sys_proxy else [("direct", None)]
    return [("system", sys_proxy), ("direct", None)] if sys_proxy else [("direct", None)]


def build_client_kwargs(proxy_url: str | None, timeout: float = 25.0) -> dict:
    kw: dict = {"timeout": float(timeout), "trust_env": False}
    if proxy_url:
        kw["proxy"] = proxy_url
    return kw


def _get_pooled_client(proxy_url: str | None, timeout: float, client_cls) -> tuple[httpx.Client, bool]:
    """Returns (client, is_pooled). Uses persistent client only when httpx.Client isn't mocked."""
    if client_cls is not _REAL_HTTPX_CLIENT:
        return client_cls(**build_client_kwargs(proxy_url, timeout)), False

    key = (proxy_url or "__direct__", round(float(timeout), 1))
    with _POOL_LOCK:
        client = _CLIENT_POOL.get(key)
        if client is not None and not getattr(client, "is_closed", False):
            return client, True
        if len(_CLIENT_POOL) >= _MAX_POOLED_CLIENTS:
            oldest_key = next(iter(_CLIENT_POOL))
            old = _CLIENT_POOL.pop(oldest_key, None)
            if old is not None:
                try:
                    old.close()
                except Exception:
                    pass
        client = _REAL_HTTPX_CLIENT(**build_client_kwargs(proxy_url, timeout))
        _CLIENT_POOL[key] = client
        return client, True


def _evict_pooled_client(proxy_url: str | None, timeout: float) -> None:
    key = (proxy_url or "__direct__", round(float(timeout), 1))
    with _POOL_LOCK:
        client = _CLIENT_POOL.pop(key, None)
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


def invalidate_http_pools() -> None:
    """Closes and clears all pooled HTTP clients (call after proxy changes or shutdown)."""
    with _POOL_LOCK:
        clients = list(_CLIENT_POOL.values())
        _CLIENT_POOL.clear()
    for client in clients:
        try:
            client.close()
        except Exception:
            pass


def request_with_fallback(
    method: str,
    url: str,
    *,
    headers: dict | None = None,
    json_body: dict | None = None,
    data: dict | None = None,
    files: dict | None = None,
    params: dict | None = None,
    timeout: float = 25.0,
    explicit_proxy: str | None = None,
    get_config_fn: Callable[[], dict] | None = None,
    getproxies_fn: Callable[[], dict] | None = None,
    client_cls=None,
) -> tuple[httpx.Response, str]:
    """Executes an HTTP request across candidate transports using keep-alive connection pooling."""
    cls = client_cls or httpx.Client
    last_error = ""

    for mode, proxy_url in candidate_transports(
        explicit_proxy,
        get_config_fn=get_config_fn,
        getproxies_fn=getproxies_fn,
    ):
        for retry in range(2):
            client, pooled = _get_pooled_client(proxy_url, timeout, cls)
            try:
                req_kw = {"headers": headers, "params": params}
                if json_body is not None:
                    req_kw["json"] = json_body
                if data is not None:
                    req_kw["data"] = data
                if files is not None:
                    req_kw["files"] = files

                if pooled:
                    resp = client.request(method, url, **req_kw)
                else:
                    with client:
                        resp = client.request(method, url, **req_kw)
                return resp, mode
            except httpx.TimeoutException as exc:
                last_error = f"{mode}: timeout ({exc})"
                if pooled:
                    _evict_pooled_client(proxy_url, timeout)
                break
            except httpx.RemoteProtocolError as exc:
                last_error = f"{mode}: {type(exc).__name__}: {exc}"
                if pooled and retry == 0:
                    _evict_pooled_client(proxy_url, timeout)
                    continue
                break
            except httpx.HTTPError as exc:
                last_error = f"{mode}: {type(exc).__name__}: {exc}"
                if pooled:
                    _evict_pooled_client(proxy_url, timeout)
                break

    raise TransportError(last_error or "Network request failed", code="network_error")
