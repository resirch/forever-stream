"""Flask server for serving overlay HTML and WebSocket updates."""
import json
import os
import logging
import time
import shutil
from flask import Flask, send_from_directory, request, jsonify
from flask_socketio import SocketIO, emit
from .config import Config

logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'forever-stream-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

OVERLAYS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'overlays')
LAYOUT_FILE = os.path.join(OVERLAYS_DIR, 'layout.json')
DEFAULT_LAYOUT_FILE = os.path.join(OVERLAYS_DIR, 'layout.default.json')

# Global state for overlay updates
overlay_state = {
    'steam_status': None,
    'recent_viewers': [],
    'ping_timer_active': False,
    'ping_timer_seconds': 0,
    'ping_timer_ends_at': 0.0
}


def _load_layout_from_disk():
    """Load layout.json, falling back to defaults."""
    if os.path.exists(LAYOUT_FILE):
        with open(LAYOUT_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    if os.path.exists(DEFAULT_LAYOUT_FILE):
        with open(DEFAULT_LAYOUT_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    with open(LAYOUT_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def _save_layout_to_disk(layout_data):
    """Persist layout and broadcast to connected overlay clients."""
    with open(LAYOUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(layout_data, f, indent=2)
        f.write('\n')
    socketio.emit('layout_update', layout_data)
    logger.info('Layout saved and broadcast to overlay clients')


@app.route('/')
def index():
    """Serve the main overlay HTML."""
    return send_from_directory(OVERLAYS_DIR, 'index.html')


@app.route('/editor')
def editor():
    """Serve the layout editor."""
    return send_from_directory(OVERLAYS_DIR, 'editor.html')


@app.route('/layout-engine.js')
def layout_engine_js():
    """Serve the shared layout engine."""
    return send_from_directory(OVERLAYS_DIR, 'layout-engine.js')


@app.route('/api/layout', methods=['GET'])
def get_layout():
    """Return the current overlay layout."""
    return jsonify(_load_layout_from_disk())


@app.route('/api/layout', methods=['POST'])
def save_layout():
    """Save overlay layout and push to live stream."""
    layout_data = request.get_json(silent=True)
    if not layout_data or 'elements' not in layout_data:
        return jsonify({'error': 'Invalid layout data'}), 400
    _save_layout_to_disk(layout_data)
    return jsonify({'ok': True})


@app.route('/api/layout/reset', methods=['POST'])
def reset_layout():
    """Reset layout to defaults."""
    if os.path.exists(DEFAULT_LAYOUT_FILE):
        shutil.copy2(DEFAULT_LAYOUT_FILE, LAYOUT_FILE)
    layout_data = _load_layout_from_disk()
    _save_layout_to_disk(layout_data)
    return jsonify(layout_data)


@app.route('/assets/<path:filename>')
def serve_assets(filename):
    """Serve static assets from the assets directory."""
    assets_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'assets')
    return send_from_directory(assets_dir, filename)


@socketio.on('connect')
def handle_connect():
    """Handle client connection."""
    logger.info('Client connected to overlay server')
    # Send current layout to newly connected client
    try:
        emit('layout_update', _load_layout_from_disk())
    except Exception as exc:
        logger.debug('Could not send layout on connect: %s', exc)
    # Send current state to newly connected client
    if overlay_state['steam_status']:
        emit('steam_status', overlay_state['steam_status'])
    if overlay_state['recent_viewers']:
        emit('recent_viewers', {'viewers': overlay_state['recent_viewers']})
    if overlay_state['ping_timer_active']:
        remaining = max(0, int(overlay_state['ping_timer_ends_at'] - time.time()))
        if remaining > 0:
            emit('ping_timer_start', {
                'seconds': remaining,
                'ends_at': overlay_state['ping_timer_ends_at']
            })
        else:
            overlay_state['ping_timer_active'] = False


@socketio.on('disconnect')
def handle_disconnect():
    """Handle client disconnection."""
    logger.info('Client disconnected from overlay server')


def update_steam_status(status_data):
    """Update and broadcast Steam status."""
    overlay_state['steam_status'] = status_data
    socketio.emit('steam_status', status_data)
    logger.debug(f"Steam status updated: {status_data}")


def notify_viewer_join(username, profile_picture=None):
    """Notify overlay of a new viewer joining."""
    data = {'username': username}
    if profile_picture:
        data['profile_picture'] = profile_picture
    socketio.emit('viewer_join', data)
    logger.info(f"Viewer join notification sent: {username}")


def update_recent_viewers(viewers):
    """Update and broadcast recent viewers list."""
    overlay_state['recent_viewers'] = viewers
    socketio.emit('recent_viewers', {'viewers': viewers})
    logger.debug(f"Recent viewers updated: {len(viewers)} viewers")


def start_ping_timer(seconds):
    """Start the ping cooldown timer."""
    overlay_state['ping_timer_active'] = True
    overlay_state['ping_timer_seconds'] = seconds
    overlay_state['ping_timer_ends_at'] = time.time() + seconds
    socketio.emit('ping_timer_start', {
        'seconds': seconds,
        'ends_at': overlay_state['ping_timer_ends_at']
    })
    logger.info(f"Ping timer started: {seconds} seconds")


def run_server():
    """Run the overlay server."""
    host = Config.OVERLAY_SERVER_HOST
    port = Config.OVERLAY_SERVER_PORT
    logger.info(f"Starting overlay server on {host}:{port}")
    socketio.run(app, host=host, port=port, debug=False, allow_unsafe_werkzeug=True)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    run_server()

