"""
Zero-Dependency Stdio MCP Server for Markday (mcp_server.py).
Implements JSON-RPC 2.0 over stdio for Claude Desktop, Cursor, and Antigravity.
"""
import argparse
import io
import json
import os
import sys
from typing import Any

# Preserve raw binary stdout for JSON-RPC frames and redirect all Python
# print() output to stderr BEFORE importing any Markday modules.
_PROTO_OUT = getattr(sys.stdout, "buffer", None) or sys.stdout
sys.stdout = sys.stderr

for _stream_name in ("stderr",):
    _s = getattr(sys, _stream_name, None)
    if _s is not None and hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

if not getattr(sys, "frozen", False):
    _ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
    if _ROOT_DIR not in sys.path:
        sys.path.insert(0, _ROOT_DIR)

import services.storage as cfg_storage  # noqa: E402


def configure_base_dir(base_dir: str | None) -> None:
    """Overrides Markday root base directory (used for --base-dir and isolated tests)."""
    if not base_dir:
        return
    abs_base = os.path.normpath(os.path.abspath(base_dir))
    cfg_storage.BASE_DIR = abs_base
    cfg_storage.DATA_DIR = os.path.join(abs_base, "data")
    cfg_storage.CONFIG_PATH = os.path.join(cfg_storage.DATA_DIR, "config.json")


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Markday MCP stdio server")
    parser.add_argument("--base-dir", default="", help="Override Markday base directory")
    args, _ = parser.parse_known_args(argv)
    return args


def _init_runtime(base_dir: str | None = None) -> None:
    if base_dir:
        configure_base_dir(base_dir)
    from core import media_store
    from core.tasks_modules import storage as tasks_storage

    tasks_storage.invalidate_tasks_file_cache(reset_config=True)
    media_store.invalidate_media_cache(reset_config=True)


_SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")


def _ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Processes one decoded JSON-RPC 2.0 request/notification dict."""
    if not isinstance(msg, dict):
        return _err(None, -32600, "Invalid Request")

    method = str(msg.get("method") or "")
    has_id = "id" in msg and msg["id"] is not None
    req_id = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    # JSON-RPC notifications require no response frame
    if not has_id or method.startswith("notifications/"):
        return None

    from core.mcp_tools import TOOLS, dispatch_tool, list_resources, read_resource

    if method == "initialize":
        req_ver = str(params.get("protocolVersion") or "")
        ver = req_ver if req_ver in _SUPPORTED_PROTOCOL_VERSIONS else "2024-11-05"
        return _ok(
            req_id,
            {
                "protocolVersion": ver,
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "markday", "version": "2.0.0"},
            },
        )

    if method == "ping":
        return _ok(req_id, {})

    if method == "tools/list":
        return _ok(req_id, {"tools": TOOLS})

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        if not tool_name:
            return _err(req_id, -32602, "Missing tool name")
        payload, is_error = dispatch_tool(tool_name, params.get("arguments"))
        return _ok(
            req_id,
            {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                "isError": is_error,
            },
        )

    if method == "resources/list":
        return _ok(req_id, {"resources": list_resources()})

    if method == "resources/read":
        uri = str(params.get("uri") or "")
        if not uri:
            return _err(req_id, -32602, "Missing resource uri")
        try:
            return _ok(req_id, {"contents": [read_resource(uri)]})
        except KeyError as e:
            return _err(req_id, -32602, str(e))

    return _err(req_id, -32601, f"Method not found: {method}")


def _write_frame(frame: dict[str, Any]) -> None:
    line = json.dumps(frame, ensure_ascii=False) + "\n"
    if isinstance(_PROTO_OUT, io.TextIOBase):
        _PROTO_OUT.write(line)
        _PROTO_OUT.flush()
    else:
        _PROTO_OUT.write(line.encode("utf-8"))
        _PROTO_OUT.flush()


def serve_stdio() -> None:
    """Runs blocking line-delimited JSON-RPC 2.0 loop over stdin/stdout."""
    in_stream = getattr(sys.stdin, "buffer", None) or sys.stdin
    while True:
        raw_line = in_stream.readline()
        if not raw_line:
            break
        text = raw_line.decode("utf-8", errors="replace") if isinstance(raw_line, (bytes, bytearray)) else raw_line
        text = text.strip()
        if not text:
            continue
        try:
            msg = json.loads(text)
        except Exception as e:
            _write_frame(_err(None, -32700, f"Parse error: {e}"))
            continue
        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            _write_frame(resp)


def main(argv: list[str] | None = None) -> int:
    cli = _parse_cli_args(argv)
    _init_runtime(cli.base_dir)
    serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
