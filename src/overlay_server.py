"""Flask server for the offline screen overlay, WebUI editor, and WebSocket updates."""
import hmac
import logging
import os
import time
import uuid
from functools import wraps
from typing import Any, Dict, Optional

from flask import Flask, jsonify, redirect, request, send_from_directory, session
from flask_socketio import SocketIO, emit
from werkzeug.utils import secure_filename

from .config import Config
from .custom_layout import load_layout, reset_layout, save_layout
from .profile_config import (
    ensure_data_dirs,
    load_profile_config,
    reset_profile_config,
    save_profile_config,
)
from .session_key import load_session_key

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERLAYS_DIR = os.path.join(BASE_DIR, "overlays")
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm"}
ALLOWED_UPLOAD_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS

app = Flask(__name__)
app.config["SECRET_KEY"] = load_session_key(Config.FLASK_SECRET_KEY, Config.SESSION_KEY_FILE)
app.config["MAX_CONTENT_LENGTH"] = Config.MAX_UPLOAD_SIZE_MB * 1024 * 1024
socketio = SocketIO(app, cors_allowed_origins="*")

# Global state for overlay updates
overlay_state: Dict[str, Any] = {
    "steam_status": None,
    "recent_viewers": [],
    "ping_timer_active": False,
    "ping_timer_seconds": 0,
    "ping_timer_ends_at": 0.0,
    "profile_config": load_profile_config(),
}


def _auth_enabled() -> bool:
    return bool(Config.WEBUI_PASSWORD)


def _is_authenticated() -> bool:
    if not _auth_enabled():
        return True
    if session.get("webui_auth") is True:
        return True
    header_pw = request.headers.get("X-WebUI-Password", "")
    if header_pw and hmac.compare_digest(header_pw, Config.WEBUI_PASSWORD):
        return True
    return False


def require_webui_auth(fn):
    """Protect mutating WebUI endpoints when WEBUI_PASSWORD is configured."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not _is_authenticated():
            return jsonify({"error": "Authentication required", "auth_required": True}), 401
        return fn(*args, **kwargs)

    return wrapper


def get_profile_config() -> Dict[str, Any]:
    """Return the active profile config, loading from disk if needed."""
    if not overlay_state.get("profile_config"):
        overlay_state["profile_config"] = load_profile_config()
    return overlay_state["profile_config"]


def broadcast_profile_config(config_data: Dict[str, Any]) -> None:
    """Persist in state and push config update to all connected overlays and WebUI previews."""
    overlay_state["profile_config"] = config_data
    socketio.emit("config_update", config_data)
    logger.info("Broadcasted profile config update to overlay clients")


# ---------------------------------------------------------------------------
# HTML & Static Asset Routes
# ---------------------------------------------------------------------------


@app.route("/")
def index():
    """Serve the 1920x1080 offline screen overlay."""
    return send_from_directory(OVERLAYS_DIR, "index.html")


@app.route("/admin")
def admin_ui():
    """Serve the WebUI editor."""
    return send_from_directory(OVERLAYS_DIR, "admin.html")


@app.route("/webui")
@app.route("/editor")
@app.route("/studio")
@app.route("/customize")
def admin_aliases():
    """Convenient aliases redirecting to the WebUI customizer."""
    return redirect("/admin", code=302)


@app.route("/overlays/<path:filename>")
def serve_overlay_static(filename: str):
    """Serve CSS/JS assets inside the overlays directory (excluding private data)."""
    normalized = os.path.normpath(filename)
    if normalized.startswith("data") or ".." in normalized:
        return jsonify({"error": "Not found"}), 404
    return send_from_directory(OVERLAYS_DIR, filename)


@app.route("/assets/<path:filename>")
def serve_assets(filename: str):
    """Serve static assets from the assets directory."""
    return send_from_directory(ASSETS_DIR, filename)


@app.route("/uploads/<path:filename>")
def serve_uploads(filename: str):
    """Serve uploaded banner media."""
    ensure_data_dirs()
    safe_name = os.path.basename(filename)
    return send_from_directory(Config.OVERLAY_UPLOADS_DIR, safe_name)


# ---------------------------------------------------------------------------
# Auth API (optional, enabled only when WEBUI_PASSWORD is set)
# ---------------------------------------------------------------------------


@app.route("/api/auth/status", methods=["GET"])
def api_auth_status():
    return jsonify(
        {
            "auth_required": _auth_enabled(),
            "authenticated": _is_authenticated(),
        }
    )


@app.route("/api/auth/login", methods=["POST"])
def api_auth_login():
    if not _auth_enabled():
        return jsonify({"ok": True, "authenticated": True, "auth_required": False})
    payload = request.get_json(silent=True) or {}
    password = str(payload.get("password", ""))
    if hmac.compare_digest(password, Config.WEBUI_PASSWORD):
        session["webui_auth"] = True
        return jsonify({"ok": True, "authenticated": True})
    return jsonify({"ok": False, "error": "Invalid password"}), 401


@app.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    session.pop("webui_auth", None)
    return jsonify({"ok": True, "authenticated": False})


# ---------------------------------------------------------------------------
# Config API
# ---------------------------------------------------------------------------


@app.route("/api/config", methods=["GET"])
def api_get_config():
    """Get the active configuration."""
    return jsonify(get_profile_config())


@app.route("/api/config", methods=["POST", "PUT"])
@require_webui_auth
def api_save_config():
    """Save and broadcast an updated configuration."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Expected JSON object"}), 400
    saved = save_profile_config(payload)
    broadcast_profile_config(saved)
    return jsonify({"ok": True, "config": saved})


@app.route("/api/config/reset", methods=["POST"])
@require_webui_auth
def api_reset_config():
    """Reset configuration to defaults."""
    saved = reset_profile_config()
    broadcast_profile_config(saved)
    return jsonify({"ok": True, "config": saved})


# ---------------------------------------------------------------------------
# Custom Layout API (overlays/layout.json)
# ---------------------------------------------------------------------------


@app.route("/api/layout", methods=["GET"])
def api_get_layout():
    """Get the element positions, colors, and texts of the custom layout style."""
    return jsonify(load_layout())


@app.route("/api/layout", methods=["POST", "PUT"])
@require_webui_auth
def api_save_layout():
    """Save the custom layout and push it to the stream."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), dict):
        return jsonify({"error": "Invalid layout data"}), 400
    saved = save_layout(payload)
    socketio.emit("layout_update", saved)
    logger.info("Layout saved and broadcast to overlay clients")
    return jsonify({"ok": True, "layout": saved})


@app.route("/api/layout/reset", methods=["POST"])
@require_webui_auth
def api_reset_layout():
    """Reset the custom layout to layout.default.json."""
    saved = reset_layout()
    socketio.emit("layout_update", saved)
    return jsonify({"ok": True, "layout": saved})


# ---------------------------------------------------------------------------
# Banner Media Uploads API
# ---------------------------------------------------------------------------


def _list_uploaded_files():
    ensure_data_dirs()
    files = []
    uploads_dir = Config.OVERLAY_UPLOADS_DIR
    if not os.path.isdir(uploads_dir):
        return files
    for entry in sorted(os.listdir(uploads_dir), reverse=True):
        full_path = os.path.join(uploads_dir, entry)
        if not os.path.isfile(full_path):
            continue
        ext = os.path.splitext(entry)[1].lower()
        if ext not in ALLOWED_UPLOAD_EXTENSIONS:
            continue
        stat = os.stat(full_path)
        files.append(
            {
                "filename": entry,
                "url": f"/uploads/{entry}",
                "media_type": "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "image",
                "size_bytes": stat.st_size,
                "modified_at": int(stat.st_mtime),
            }
        )
    files.sort(key=lambda item: item["modified_at"], reverse=True)
    return files


@app.route("/api/uploads", methods=["GET"])
def api_list_uploads():
    return jsonify({"files": _list_uploaded_files()})


@app.route("/api/upload", methods=["POST"])
@require_webui_auth
def api_upload_media():
    """Upload a banner image, animated GIF, or looping video."""
    ensure_data_dirs()
    if "file" not in request.files:
        return jsonify({"error": "No file field in request"}), 400
    uploaded = request.files["file"]
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "No file selected"}), 400

    original_name = secure_filename(uploaded.filename)
    ext = os.path.splitext(original_name)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        allowed_list = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        return jsonify({"error": f"Unsupported file type '{ext}'. Allowed: {allowed_list}"}), 400

    kind = secure_filename(request.form.get("kind", "media")) or "media"
    stem = os.path.splitext(original_name)[0][:32] or "asset"
    unique_name = f"{kind}_{int(time.time())}_{uuid.uuid4().hex[:8]}_{stem}{ext}"
    dest_path = os.path.join(Config.OVERLAY_UPLOADS_DIR, unique_name)
    uploaded.save(dest_path)

    media_type = "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "image"
    logger.info(f"Uploaded {media_type} asset: {unique_name}")
    return jsonify(
        {
            "ok": True,
            "filename": unique_name,
            "url": f"/uploads/{unique_name}",
            "media_type": media_type,
        }
    )


@app.route("/api/uploads/<path:filename>", methods=["DELETE"])
@require_webui_auth
def api_delete_upload(filename: str):
    """Delete a previously uploaded media file."""
    ensure_data_dirs()
    safe_name = os.path.basename(filename)
    target = os.path.join(Config.OVERLAY_UPLOADS_DIR, safe_name)
    if not os.path.isfile(target):
        return jsonify({"error": "File not found"}), 404
    os.remove(target)
    return jsonify({"ok": True, "deleted": safe_name})


# ---------------------------------------------------------------------------
# Runtime State & Live Test Triggers API
# ---------------------------------------------------------------------------


@app.route("/api/state", methods=["GET"])
def api_get_state():
    remaining_ping = max(0, int(overlay_state.get("ping_timer_ends_at", 0) - time.time()))
    return jsonify(
        {
            "steam_status": overlay_state.get("steam_status"),
            "recent_viewers": overlay_state.get("recent_viewers", []),
            "ping_timer_remaining": remaining_ping,
            "channel_name": Config.TWITCH_CHANNEL_NAME or "sirchHistory",
            "timezone": Config.TIMEZONE,
            "auth_required": _auth_enabled(),
            "authenticated": _is_authenticated(),
        }
    )


@app.route("/api/test/greeting", methods=["POST"])
@require_webui_auth
def api_test_greeting():
    """Trigger a live test viewer greeting on the overlay."""
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "viewer")).strip()[:40] or "viewer"
    profile_picture = str(payload.get("profile_picture", "")).strip()
    play_sound = bool(payload.get("play_sound", False))
    data: Dict[str, Any] = {
        "username": username,
        "test": True,
        "play_sound": play_sound,
    }
    if profile_picture and profile_picture.startswith(("http://", "https://", "/uploads/", "/assets/")):
        data["profile_picture"] = profile_picture
    socketio.emit("viewer_join", data)
    return jsonify({"ok": True, "triggered": data})


@app.route("/api/test/ping", methods=["POST"])
@require_webui_auth
def api_test_ping():
    """Trigger a test ping cooldown timer on the overlay."""
    payload = request.get_json(silent=True) or {}
    try:
        seconds = max(5, min(600, int(payload.get("seconds", 20))))
    except (TypeError, ValueError):
        seconds = 20
    start_ping_timer(seconds)
    return jsonify({"ok": True, "seconds": seconds})


@app.route("/api/test/steam", methods=["POST"])
@require_webui_auth
def api_test_steam():
    """Preview a Steam status on the overlay without changing the stored status."""
    payload = request.get_json(silent=True) or {}
    status = str(payload.get("status", "online")).strip().lower()
    if status == "restore":
        if overlay_state.get("steam_status"):
            socketio.emit("steam_status", overlay_state["steam_status"])
        return jsonify({"ok": True, "restored": True})
    if status not in ("online", "offline", "away", "busy", "snooze"):
        return jsonify({"error": "Invalid status"}), 400
    preview_data = {
        "status": status,
        "preview": True,
    }
    socketio.emit("steam_status", preview_data)
    return jsonify({"ok": True, "status": preview_data})


# ---------------------------------------------------------------------------
# Socket.IO Events & Public Broadcast Helpers
# ---------------------------------------------------------------------------


@socketio.on("connect")
def handle_connect():
    """Handle client connection."""
    logger.info("Client connected to overlay server")
    emit("config_update", get_profile_config())
    emit("layout_update", load_layout())
    if overlay_state["steam_status"]:
        emit("steam_status", overlay_state["steam_status"])
    if overlay_state["recent_viewers"]:
        emit("recent_viewers", {"viewers": overlay_state["recent_viewers"]})
    ends_at = overlay_state.get("ping_timer_ends_at", 0)
    remaining = int(ends_at - time.time())
    if remaining > 0:
        emit("ping_timer_start", {"seconds": remaining, "ends_at": ends_at})


@socketio.on("disconnect")
def handle_disconnect():
    """Handle client disconnection."""
    logger.info("Client disconnected from overlay server")


def update_steam_status(status_data: Dict[str, Any]):
    """Update and broadcast Steam status."""
    overlay_state["steam_status"] = status_data
    socketio.emit("steam_status", status_data)
    logger.debug(f"Steam status updated: {status_data}")


def notify_viewer_join(username: str, profile_picture: Optional[str] = None):
    """Notify overlay of a new viewer joining."""
    data: Dict[str, Any] = {"username": username}
    if profile_picture:
        data["profile_picture"] = profile_picture
    socketio.emit("viewer_join", data)
    logger.info(f"Viewer join notification sent: {username}")


def update_recent_viewers(viewers):
    """Update and broadcast recent viewers list."""
    overlay_state["recent_viewers"] = viewers
    socketio.emit("recent_viewers", {"viewers": viewers})
    logger.debug(f"Recent viewers updated: {len(viewers)} viewers")


def start_ping_timer(seconds: int):
    """Start the ping cooldown timer."""
    overlay_state["ping_timer_active"] = True
    overlay_state["ping_timer_seconds"] = seconds
    overlay_state["ping_timer_ends_at"] = time.time() + seconds
    socketio.emit("ping_timer_start", {"seconds": seconds, "ends_at": overlay_state["ping_timer_ends_at"]})
    logger.info(f"Ping timer started: {seconds} seconds")


def run_server():
    """Run the overlay server."""
    ensure_data_dirs()
    host = Config.OVERLAY_SERVER_HOST
    port = Config.OVERLAY_SERVER_PORT
    logger.info(f"Starting overlay server on {host}:{port} (WebUI at /admin)")
    socketio.run(app, host=host, port=port, debug=False, allow_unsafe_werkzeug=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_server()
