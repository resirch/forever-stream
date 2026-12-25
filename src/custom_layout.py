"""Custom layout style: load, validate, and store overlays/layout.json."""
import copy
import json
import logging
import os
import re
import threading
from typing import Any, Dict
from .config import Config
from .profile_config import _clamp

logger = logging.getLogger(__name__)

_layout_lock = threading.RLock()

ANCHORS = ("top-left", "center", "top-right", "bottom-left", "bottom-right", "bottom-center")
_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}|transparent|rgba?\([\d.,%\s/]+\)")
_FONT_WEIGHT = re.compile(r"normal|bold|[1-9]00")
_PADDING = re.compile(r"\d+(\.\d+)?(px|em)?( \d+(\.\d+)?(px|em)?){0,3}")
_NUMBER_RANGES = {"x": (0, 1920), "y": (0, 1080), "fontSize": (1, 400), "borderRadius": (0, 1000)}
_EMPTY = {"version": 1, "settings": {}, "elements": {}, "text": {}}


def _read(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def default_layout() -> Dict[str, Any]:
    return _read(Config.DEFAULT_LAYOUT_FILE)


def _matches(pattern: "re.Pattern[str]", value: Any) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value.strip()) is not None


def _dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _sanitize_element(raw: Dict[str, Any], default: Dict[str, Any]) -> Dict[str, Any]:
    clean = dict(default)
    for key, value in raw.items():
        if key in _NUMBER_RANGES:
            clean[key] = _clamp(value, *_NUMBER_RANGES[key], default[key])
            if isinstance(value, int) and clean[key] == value:
                clean[key] = value
        elif key == "visible":
            clean[key] = value is not False
        elif key == "label":
            clean[key] = str(value)[:60]
        elif (
            (key == "anchor" and value in ANCHORS)
            or (key in ("color", "backgroundColor") and _matches(_COLOR, value))
            or (key == "fontWeight" and _matches(_FONT_WEIGHT, str(value)))
            or (key == "padding" and _matches(_PADDING, value))
        ):
            clean[key] = value
    return clean


def sanitize_layout(raw: Any) -> Dict[str, Any]:
    """Fill gaps from the default layout and replace values the overlay could not use."""
    raw = _dict(raw)
    layout = default_layout()
    elements = _dict(raw.get("elements"))
    layout["elements"] = {
        element_id: _sanitize_element(_dict(elements.get(element_id)), default)
        for element_id, default in layout["elements"].items()
    }
    settings = _dict(raw.get("settings"))
    if _matches(_COLOR, settings.get("backgroundColor")):
        layout["settings"]["backgroundColor"] = settings["backgroundColor"]
    if isinstance(settings.get("timezone"), str) and settings["timezone"].strip():
        layout["settings"]["timezone"] = settings["timezone"].strip()[:60]
    for key, value in _dict(raw.get("text")).items():
        if key in layout["text"] and isinstance(value, str):
            layout["text"][key] = value[:300]
    return layout


def load_layout() -> Dict[str, Any]:
    with _layout_lock:
        try:
            if os.path.exists(Config.LAYOUT_FILE):
                return sanitize_layout(_read(Config.LAYOUT_FILE))
        except (OSError, ValueError) as exc:
            logger.error(f"Failed to load {Config.LAYOUT_FILE}, using the default layout: {exc}")
        try:
            return default_layout()
        except (OSError, ValueError) as exc:
            logger.error(f"Failed to load the default layout: {exc}")
            return copy.deepcopy(_EMPTY)


def save_layout(raw: Any) -> Dict[str, Any]:
    with _layout_lock:
        layout = sanitize_layout(raw)
        tmp_path = f"{Config.LAYOUT_FILE}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(layout, handle, indent=2)
            handle.write("\n")
        os.replace(tmp_path, Config.LAYOUT_FILE)
        return layout


def reset_layout() -> Dict[str, Any]:
    return save_layout(default_layout())
