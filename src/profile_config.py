"""Offline screen configuration: defaults, validation, and persistence."""
import copy
import json
import logging
import os
import threading
from typing import Any, Dict
from .config import Config

logger = logging.getLogger(__name__)

_config_lock = threading.RLock()

BANNER_MODES = ("gradient", "image", "video", "solid")
BANNER_MOTIONS = ("drift", "zoom", "pan", "none")
CARD_POSITIONS = ("left", "center", "right")
# "screen" is the offline screen with bars, banner and card. "custom" places the elements of layout.json freely.
STYLES = ("screen", "custom")


def build_default_config() -> Dict[str, Any]:
    return {
        "style": "screen",
        "customBanner": False,
        "layout": {
            "topBar": True,
            "bottomBar": True,
            "topHeight": 96,
            "bottomHeight": 110,
            "barColor": "#0e0e10",
            "lineColor": "#35353b",
            "lineWidth": 2,
        },
        "banner": {
            "mode": "gradient",
            "mediaUrl": "",
            "motion": "drift",
            "speed": 1.0,
            "dim": 0.25,
            "baseColor": "#0e0e10",
            "colorA": "#5c16c5",
            "colorB": "#1f69ff",
        },
        "card": {
            "enabled": False,
            "position": "left",
            "onlineTitle": "!ping in chat to ping me on discord",
            "offlineTitle": "not around right now",
            "showClock": True,
            "timezone": Config.TIMEZONE or "America/Chicago",
            "hour12": False,
            "clockLabel": "my local time",
        },
        "greeting": {
            "enabled": True,
            "prefix": "Hello",
            "durationSec": 15,
            "soundVolume": 0.2,
        },
        "pingTimer": {
            "label": "ping cooldown",
        },
        "footer": {
            "enabled": True,
            "text": "turn off notifications - this stream automatically restarts every 24 hours",
        },
    }


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    if not isinstance(override, dict):
        return result
    for key, value in override.items():
        if key not in result:
            continue
        if isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        elif not isinstance(result[key], dict):
            result[key] = copy.deepcopy(value)
    return result


def _is_safe_url(url: str) -> bool:
    if not url:
        return True
    return url.strip().lower().startswith(("http://", "https://", "/uploads/", "/assets/"))


def _clamp(val: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        return max(lo, min(hi, float(val)))
    except (TypeError, ValueError):
        return fallback


def _is_hex_color(val: Any) -> bool:
    return isinstance(val, str) and len(val) == 7 and val.startswith("#")


def sanitize_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    defaults = build_default_config()
    cfg = deep_merge(defaults, raw if isinstance(raw, dict) else {})

    if cfg["style"] not in STYLES:
        cfg["style"] = "screen"
    cfg["customBanner"] = cfg["customBanner"] is True

    layout = cfg["layout"]
    layout["topHeight"] = int(_clamp(layout["topHeight"], 48, 240, 96))
    layout["bottomHeight"] = int(_clamp(layout["bottomHeight"], 48, 240, 110))
    layout["lineWidth"] = int(_clamp(layout["lineWidth"], 0, 6, 2))
    for key in ("barColor", "lineColor"):
        if not _is_hex_color(layout[key]):
            layout[key] = defaults["layout"][key]

    banner = cfg["banner"]
    if banner["mode"] not in BANNER_MODES:
        banner["mode"] = "gradient"
    if banner["motion"] not in BANNER_MOTIONS:
        banner["motion"] = "drift"
    if not _is_safe_url(str(banner["mediaUrl"])):
        banner["mediaUrl"] = ""
    banner["speed"] = round(_clamp(banner["speed"], 0.25, 3.0, 1.0), 2)
    banner["dim"] = round(_clamp(banner["dim"], 0.0, 0.9, 0.25), 2)
    for key in ("baseColor", "colorA", "colorB"):
        if not _is_hex_color(banner[key]):
            banner[key] = defaults["banner"][key]

    card = cfg["card"]
    if card["position"] not in CARD_POSITIONS:
        card["position"] = "left"

    greeting = cfg["greeting"]
    greeting["durationSec"] = int(_clamp(greeting["durationSec"], 3, 60, 15))
    greeting["soundVolume"] = round(_clamp(greeting["soundVolume"], 0.0, 1.0, 0.2), 2)

    return cfg


def ensure_data_dirs() -> None:
    os.makedirs(Config.OVERLAY_DATA_DIR, exist_ok=True)
    os.makedirs(Config.OVERLAY_UPLOADS_DIR, exist_ok=True)


def load_profile_config() -> Dict[str, Any]:
    with _config_lock:
        ensure_data_dirs()
        path = Config.OVERLAY_CONFIG_FILE
        if not os.path.exists(path):
            return build_default_config()
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return sanitize_config(json.load(handle))
        except Exception as exc:
            logger.error(f"Failed to load config from {path}: {exc}")
            return build_default_config()


def save_profile_config(new_config: Dict[str, Any]) -> Dict[str, Any]:
    with _config_lock:
        ensure_data_dirs()
        cleaned = sanitize_config(new_config)
        path = Config.OVERLAY_CONFIG_FILE
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(cleaned, handle, indent=2)
        os.replace(tmp_path, path)
        return cleaned


def reset_profile_config() -> Dict[str, Any]:
    return save_profile_config(build_default_config())
