"""Canonical task directions metadata without RPG/gamification abstractions."""

DIRECTIONS = [
    {"id": "Работа", "label": "Работа", "color": "#3B82F6", "bg": "rgba(59, 130, 246, 0.12)"},
    {"id": "Учёба", "label": "Учёба", "color": "#8B5CF6", "bg": "rgba(139, 92, 246, 0.12)"},
    {"id": "Здоровье", "label": "Здоровье", "color": "#10B981", "bg": "rgba(16, 185, 129, 0.12)"},
    {"id": "Быт", "label": "Быт", "color": "#F59E0B", "bg": "rgba(245, 158, 11, 0.12)"},
    {"id": "Саморазвитие", "label": "Саморазвитие", "color": "#06B6D4", "bg": "rgba(6, 182, 212, 0.12)"},
    {"id": "Прочее", "label": "Прочее", "color": "#64748B", "bg": "rgba(100, 116, 139, 0.12)"},
]

DIRECTION_MAP = {d["id"]: d for d in DIRECTIONS}
CANONICAL_DIRECTION_NAMES = [d["id"] for d in DIRECTIONS]


_EN_ALIASES = {
    "work": "Работа",
    "study": "Учёба",
    "health": "Здоровье",
    "home": "Быт",
    "life": "Быт",
    "growth": "Саморазвитие",
    "self-dev": "Саморазвитие",
    "selfdev": "Саморазвитие",
    "other": "Прочее",
    "general": "Прочее",
}


def get_direction_meta(name: str) -> dict:
    """Returns color and display metadata for a canonical direction name."""
    if not name:
        return DIRECTION_MAP["Прочее"]
    low = name.strip().lower()
    if low == "учеба":
        return DIRECTION_MAP["Учёба"]
    if low == "бытовуха":
        return DIRECTION_MAP["Быт"]
    if low in _EN_ALIASES:
        return DIRECTION_MAP[_EN_ALIASES[low]]
    for d in DIRECTIONS:
        if d["id"].lower() == low:
            return d
    return DIRECTION_MAP["Прочее"]
