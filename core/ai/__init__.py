"""Modular Markday AI domain package: context, matcher, preview, and executor."""
from core.ai.context import build_live_context, format_snapshot_for_prompt
from core.ai.executor import execute_action_list
from core.ai.matcher import resolve_media_target, resolve_task_target
from core.ai.preview import DESTRUCTIVE_ACTIONS, MEDIA_STATUSES, SUPPORTED_ACTION_TYPES, normalize_and_preview_action

__all__ = [
    "DESTRUCTIVE_ACTIONS",
    "MEDIA_STATUSES",
    "SUPPORTED_ACTION_TYPES",
    "build_live_context",
    "execute_action_list",
    "format_snapshot_for_prompt",
    "normalize_and_preview_action",
    "resolve_media_target",
    "resolve_task_target",
]
