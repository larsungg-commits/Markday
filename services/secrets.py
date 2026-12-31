"""Secure secrets management using keyring / Windows Credential Manager / macOS Keychain with config fallback."""
import sys

from services.platform._posix import delete_darwin_keychain, read_darwin_keychain, write_darwin_keychain
from services.storage import get_config, save_config

_SERVICE_NAME = "Markday"
_LEGACY_SERVICE_NAMES = ("LifeOS_v2",)

try:
    import keyring as _keyring
    _HAS_KEYRING = True
except ImportError:
    _keyring = None
    _HAS_KEYRING = False

try:
    import win32cred as _win32cred
    _HAS_WIN32CRED = True
except ImportError:
    _win32cred = None
    _HAS_WIN32CRED = False


def _read_win32cred(key: str) -> str:
    if not _HAS_WIN32CRED:
        return ""
    for svc in (_SERVICE_NAME, *_LEGACY_SERVICE_NAMES):
        for target in (f"{svc}:{key}", svc):
            try:
                cred = _win32cred.CredRead(target, _win32cred.CRED_TYPE_GENERIC, 0)
                is_scoped = target.endswith(f":{key}")
                username = cred.get("UserName")
                matches_legacy = username == key or (
                    key == "todoist_api_token" and username in ("", None)
                )
                if is_scoped or matches_legacy:
                    blob = cred.get("CredentialBlob") or b""
                    val = blob.decode("utf-16-le", errors="ignore").rstrip("\x00")
                    if val:
                        return val
            except Exception:
                pass
    return ""


def _write_win32cred(key: str, value: str) -> bool:
    if not _HAS_WIN32CRED:
        return False
    try:
        _win32cred.CredWrite(
            {
                "Type": _win32cred.CRED_TYPE_GENERIC,
                "TargetName": f"{_SERVICE_NAME}:{key}",
                "UserName": key,
                "CredentialBlob": value,
                "Persist": _win32cred.CRED_PERSIST_LOCAL_MACHINE,
            },
            0,
        )
        return True
    except Exception:
        return False


def get_secret(key: str, fallback: str = "") -> str:
    """Retrieves secret from keyring / Windows Credential Manager first, falling back to config.json."""
    if _HAS_KEYRING:
        for svc in (_SERVICE_NAME, *_LEGACY_SERVICE_NAMES):
            try:
                value = _keyring.get_password(svc, key)
                if value:
                    return value
            except Exception:
                pass

    val = _read_win32cred(key)
    if val:
        return val

    if sys.platform == "darwin":
        val = read_darwin_keychain((_SERVICE_NAME, *_LEGACY_SERVICE_NAMES), key)
        if val:
            return val

    cfg = get_config()
    value = cfg.get(key, "")
    if not value and key == "todoist_api_token":
        value = cfg.get("todoist_token", "")
    return value or fallback


def set_secret(key: str, value: str) -> bool:
    """Stores secret in keyring or Windows Credential Manager; returns True if persisted securely outside config.json."""
    stored_secure = False
    if _HAS_KEYRING:
        try:
            _keyring.set_password(_SERVICE_NAME, key, value)
            stored_secure = True
        except Exception:
            pass

    if not stored_secure:
        stored_secure = _write_win32cred(key, value)
    if not stored_secure and sys.platform == "darwin":
        stored_secure = write_darwin_keychain(_SERVICE_NAME, key, value)

    if stored_secure:
        cfg = get_config()
        changed = False
        for k in (key, "todoist_token", "todoist_api_token"):
            if k in cfg and (k == key or key == "todoist_api_token"):
                del cfg[k]
                changed = True
        if changed:
            save_config(cfg)
        return True

    cfg = get_config()
    cfg[key] = value
    save_config(cfg)
    return False


def delete_secret(key: str) -> bool:
    """Removes secret from keyring, Windows Credential Manager, and config.json."""
    if _HAS_KEYRING:
        for svc in (_SERVICE_NAME, *_LEGACY_SERVICE_NAMES):
            try:
                _keyring.delete_password(svc, key)
            except Exception:
                pass

    if _HAS_WIN32CRED:
        for svc in (_SERVICE_NAME, *_LEGACY_SERVICE_NAMES):
            targets = [f"{svc}:{key}"]
            if key == "todoist_api_token":
                targets.append(svc)
            for target in targets:
                try:
                    _win32cred.CredDelete(target, _win32cred.CRED_TYPE_GENERIC, 0)
                except Exception:
                    pass

    if sys.platform == "darwin":
        delete_darwin_keychain((_SERVICE_NAME, *_LEGACY_SERVICE_NAMES), key)

    cfg = get_config()
    changed = False
    for k in (key, "todoist_token", "todoist_api_token"):
        if k in cfg and (k == key or key == "todoist_api_token"):
            del cfg[k]
            changed = True
    if changed:
        save_config(cfg)
    return True


def get_todoist_token() -> str:
    """Returns configured Todoist API token."""
    return get_secret("todoist_api_token")


def get_gemini_api_key() -> str:
    """Returns configured Gemini API key."""
    return get_secret("gemini_api_key")
