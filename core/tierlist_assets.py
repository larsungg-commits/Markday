"""Image path sanitization, URI resolution, and local asset storage for Tier Lists."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import ipaddress
import os
import pathlib
import re
import socket
import urllib.parse
from typing import Any

from services import http_transport


_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_MIME_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)
_HTTP_HEADERS = {
    "User-Agent": "Markday/2.1 (https://github.com/larsungg-commits/Markday; larsungg@users.noreply.github.com)",
    "Accept": "image/avif,image/webp,image/png,image/*,*/*;q=0.8",
}


def sanitize_image_ref(raw: object) -> str:
    """Allows only http(s) URLs or clean relative .assets/ paths; blocks XSS/traversal."""
    text = str(raw or "").strip().replace("\\", "/")
    if not text or text in ("—", "-"):
        return ""
    low = text.lower()
    if low.startswith(("https://", "http://")):
        return text[:1000]
    if text.startswith("/") or ".." in text.split("/") or ":" in text:
        return ""
    clean = text
    while clean.startswith("./"):
        clean = clean[2:]
    if not clean.startswith(".assets/"):
        return ""
    ext = os.path.splitext(clean)[1].lower()
    return clean if ext in _ALLOWED_EXTS else ""


def resolve_image_src(image_ref: str, tierlists_dir: str) -> str:
    """Converts a persisted image reference into a WebView-ready URL or file:/// URI."""
    clean = sanitize_image_ref(image_ref)
    if not clean:
        return ""
    if clean.lower().startswith(("https://", "http://")):
        return clean
    base_real = os.path.realpath(tierlists_dir)
    cand = os.path.realpath(os.path.join(base_real, clean))
    try:
        if os.path.commonpath([base_real, cand]) != base_real:
            return ""
    except ValueError:
        return ""
    if not os.path.isfile(cand):
        return ""
    return pathlib.Path(cand).as_uri()


def _safe_slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "")).strip("_")
    return (cleaned[:36] or "item").lower()


def _resize_if_possible(raw_bytes: bytes, fallback_ext: str) -> tuple[bytes, str]:
    """Shrinks oversized images into <= 480px WebP thumbnails when Pillow is available."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as img:
            if getattr(img, "is_animated", False):
                return raw_bytes, fallback_ext
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            img.thumbnail((480, 480))
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=84, method=4)
            return out.getvalue(), ".webp"
    except Exception:
        return raw_bytes, fallback_ext


def _is_global_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def _is_safe_public_url(raw_url: str) -> tuple[bool, str]:
    """Blocks local/private/metadata SSRF targets and non-HTTP(S) schemes."""
    parsed = urllib.parse.urlparse(str(raw_url or "").strip())
    if parsed.scheme.lower() not in ("http", "https"):
        return False, "Неподдерживаемая схема URL"
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "ip6-localhost") or host.endswith((".local", ".internal")):
        return False, "Локальные адреса запрещены"
    try:
        ipaddress.ip_address(host)
        if not _is_global_ip(host):
            return False, "Локальные IP-адреса запрещены"
        return True, parsed.geturl()
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        for info in infos:
            addr = info[4][0].split("%")[0]
            if not _is_global_ip(addr):
                return False, "Локальный DNS-адрес запрещён"
    except OSError:
        # Proxy setups may resolve DNS remotely; IP literal check above still guards explicit private IPs.
        pass
    return True, parsed.geturl()


def _download_image_url(image_url: str) -> tuple[bytes, str, str]:
    """Downloads an image via Markday HTTP transport with redirect & size guards."""
    cur_url = str(image_url or "").strip()
    for _ in range(4):
        ok, clean_or_err = _is_safe_public_url(cur_url)
        if not ok:
            return b"", "", clean_or_err
        try:
            resp, _ = http_transport.request_with_fallback("GET", clean_or_err, headers=_HTTP_HEADERS, timeout=12.0)
        except http_transport.TransportError as exc:
            return b"", "", f"Не удалось загрузить картинку ({exc})"
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
            cur_url = urllib.parse.urljoin(clean_or_err, resp.headers["location"])
            continue
        if resp.status_code != 200:
            return b"", "", f"Сервер вернул код {resp.status_code}"
        ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        ext = _MIME_TO_EXT.get(ctype) or os.path.splitext(urllib.parse.urlparse(clean_or_err).path)[1].lower()
        if ext == ".jpeg":
            ext = ".jpg"
        if ext not in _ALLOWED_EXTS:
            return b"", "", "Ссылка не ведет на изображение PNG, JPG, WEBP или GIF"
        content = resp.content or b""
        if not content or len(content) > _MAX_IMAGE_BYTES:
            return b"", "", "Изображение пустое или превышает лимит 8 МБ"
        return content, ext, ""
    return b"", "", "Слишком много перенаправлений при загрузке"


def save_tierlist_asset(
    tierlists_dir: str,
    category: str,
    title: str,
    *,
    data_url: str = "",
    source_path: str = "",
    image_url: str = "",
) -> dict[str, Any]:
    """Stores a local, pasted, or downloaded image into TierLists/.assets/ cleanly."""
    raw_bytes = b""
    ext = ".png"

    durl = str(data_url or "").strip()
    spath = str(source_path or "").strip()
    iurl = str(image_url or "").strip()
    if durl:
        m = _DATA_URL_RE.match(durl)
        if not m:
            return {"status": "error", "message": "Поддерживаются только изображения PNG, JPG, WEBP или GIF"}
        fmt = m.group(1).lower()
        ext = ".jpg" if fmt == "jpeg" else f".{fmt}"
        try:
            raw_bytes = base64.b64decode(m.group(2), validate=True)
        except (ValueError, binascii.Error):
            return {"status": "error", "message": "Некорректные данные изображения"}
    elif iurl:
        raw_bytes, ext, dl_err = _download_image_url(iurl)
        if dl_err:
            return {"status": "error", "message": dl_err}
    elif spath:
        norm = os.path.normpath(os.path.abspath(spath))
        if not os.path.isfile(norm):
            return {"status": "error", "message": "Файл изображения не найден"}
        ext = os.path.splitext(norm)[1].lower()
        if ext not in _ALLOWED_EXTS:
            return {"status": "error", "message": "Поддерживаются только PNG, JPG, WEBP или GIF"}
        if os.path.getsize(norm) > _MAX_IMAGE_BYTES:
            return {"status": "error", "message": "Файл слишком большой (лимит 8 МБ)"}
        with open(norm, "rb") as fh:
            raw_bytes = fh.read()
    else:
        return {"status": "error", "message": "Не выбрано изображение"}

    if not raw_bytes or len(raw_bytes) > _MAX_IMAGE_BYTES:
        return {"status": "error", "message": "Изображение пустое или превышает лимит 8 МБ"}

    out_bytes, out_ext = _resize_if_possible(raw_bytes, ext)
    digest = hashlib.sha1(out_bytes).hexdigest()[:8]
    fname = f"{_safe_slug(category)}_{_safe_slug(title)}_{digest}{out_ext}"
    assets_dir = os.path.join(tierlists_dir, ".assets")
    os.makedirs(assets_dir, exist_ok=True)
    target = os.path.join(assets_dir, fname)
    tmp = f"{target}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(out_bytes)
    os.replace(tmp, target)

    rel_ref = f".assets/{fname}"
    return {"status": "ok", "image": rel_ref, "image_src": pathlib.Path(target).as_uri()}


def _grab_darwin_clipboard(tierlists_dir: str, category: str, title: str) -> dict[str, Any] | None:
    """Reads PNG/TIFF image bytes or Finder-copied image files from macOS NSPasteboard."""
    import sys

    if sys.platform != "darwin":
        return None
    try:
        from AppKit import NSPasteboard  # type: ignore
        from PIL import Image

        pb = NSPasteboard.generalPasteboard()
        for ptype in ("public.png", "NSPasteboardTypePNG", "public.tiff", "NSPasteboardTypeTIFF"):
            raw_data = pb.dataForType_(ptype)
            if raw_data is not None and len(raw_data) > 0:
                raw_bytes = bytes(raw_data)
                if "png" in ptype.lower():
                    durl = f"data:image/png;base64,{base64.b64encode(raw_bytes).decode('ascii')}"
                    return save_tierlist_asset(tierlists_dir, category, title, data_url=durl)
                with Image.open(io.BytesIO(raw_bytes)) as im:
                    buf = io.BytesIO()
                    im.save(buf, format="PNG")
                    durl = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
                    return save_tierlist_asset(tierlists_dir, category, title, data_url=durl)
        files = pb.propertyListForType_("NSFilenamesPboardType")
        if files:
            for p in files:
                spath = str(p or "").strip()
                if spath and os.path.isfile(spath) and os.path.splitext(spath)[1].lower() in _ALLOWED_EXTS:
                    return save_tierlist_asset(tierlists_dir, category, title, source_path=spath)
    except Exception:
        return None
    return None


def grab_clipboard_image(tierlists_dir: str, category: str, title: str) -> dict[str, Any]:
    """Reads an image bitmap or copied image file path from the OS clipboard and saves it locally."""
    mac_res = _grab_darwin_clipboard(tierlists_dir, category, title)
    if mac_res is not None:
        return mac_res
    try:
        from PIL import Image, ImageGrab
    except Exception:
        return {"status": "error", "message": "Чтение буфера изображений недоступно"}

    try:
        clip = ImageGrab.grabclipboard()
    except Exception as e:
        return {"status": "error", "message": f"Не удалось прочитать буфер обмена: {e}"}

    if isinstance(clip, list):
        for p in clip:
            spath = str(p or "").strip()
            ext = os.path.splitext(spath)[1].lower()
            if spath and os.path.isfile(spath) and ext in _ALLOWED_EXTS:
                return save_tierlist_asset(tierlists_dir, category, title, source_path=spath)
        return {"status": "empty", "message": "В буфере обмена нет изображения"}

    if isinstance(clip, Image.Image):
        buf = io.BytesIO()
        try:
            clip.save(buf, format="PNG")
            durl = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
        except Exception as e:
            return {"status": "error", "message": f"Ошибка обработки картинки из буфера: {e}"}
        return save_tierlist_asset(tierlists_dir, category, title, data_url=durl)

    return {"status": "empty", "message": "В буфере обмена нет изображения"}


def remove_unreferenced_assets(
    tierlists_dir: str,
    candidate_refs: list[str] | set[str],
    active_items: list[dict[str, Any]],
) -> int:
    """Safely deletes orphaned local .assets files from candidate_refs no longer referenced by any item."""
    if not candidate_refs:
        return 0
    still_used = {sanitize_image_ref(it.get("image", "")) for it in active_items if it.get("image")}
    assets_real = os.path.realpath(os.path.join(tierlists_dir, ".assets"))
    if not os.path.isdir(assets_real):
        return 0
    removed = 0
    for raw_ref in candidate_refs:
        clean = sanitize_image_ref(raw_ref)
        if not clean.startswith(".assets/") or clean in still_used:
            continue
        target = os.path.realpath(os.path.join(tierlists_dir, clean))
        try:
            if os.path.commonpath([assets_real, target]) != assets_real:
                continue
        except ValueError:
            continue
        if os.path.isfile(target):
            try:
                os.remove(target)
                removed += 1
            except OSError:
                pass
    return removed
