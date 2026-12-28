# Forever Stream

A headless Twitch streaming system that runs 24/7 on a VPS, automatically greeting viewers, tracking recent viewers, displaying Steam status, and handling chat commands with Discord integration.

## Overview

This application creates an automated Twitch stream that:
- Displays an animated Twitch-style offline screen with a customizable banner, or your own arrangement of elements
- Includes one web editor (`/admin`) for both styles, with live preview, drag and drop, and media uploads
- Greets viewers when they join with a small card and sound
- Tracks and logs recent viewers
- Shows Steam online/offline status
- Displays a clock (configurable timezone)
- Handles `!ping` chat command with Discord webhook notifications
- Automatically restarts the stream each day at 00:00 in `TIMEZONE` (default US Central) to prevent Twitch from taking it down
- Streams using FFmpeg, capturing the X11 display where the overlay browser is rendered
- Captures and streams audio from the greeting sound system

## Architecture

### Components

1. **Overlay Server** (`src/overlay_server.py`)
   - Flask web server that serves the overlay HTML
   - Uses Flask-SocketIO for real-time updates
   - Broadcasts Steam status, viewer joins, and ping cooldown timers

2. **Main Application** (`src/main.py`)
   - Orchestrates all components
   - Schedules a daily stream restart at midnight in `TIMEZONE`
   - Coordinates status updates every 60 seconds

3. **FFmpeg Streamer** (`src/ffmpeg_streamer.py`)
   - Captures X11 display (Xvfb) using `x11grab`
   - Streams directly to Twitch RTMP endpoint
   - Handles stream restarts

4. **Browser Display** (`src/launch_browser.py`)
   - Launches Firefox in kiosk mode on Xvfb display
   - Displays the overlay HTML page
   - Automatically dismisses Firefox security warnings
   - Parks the cursor off to the corner (FFmpeg does not capture it)

5. **Twitch Client** (`src/twitch_client.py`)
   - Fetches channel ID from Twitch Helix API
   - Gets viewer list from Helix API (with TMI fallback)
   - Validates OAuth tokens
   - Automatically refreshes tokens using refresh token

6. **Chat Monitor** (`src/chat_monitor.py`)
   - Uses twitchio to monitor chat for commands
   - Handles `!ping` command with cooldown
   - Automatically reconnects with refreshed tokens

7. **Viewer Tracker** (`src/viewer_tracker.py`)
   - Detects new viewer joins
   - Logs viewers to `logs/viewer.log`
   - Maintains recent viewers list
   - Queues and processes viewer greetings with 10-second delays
   - Plays greeting sound through system audio for stream capture
   - Converts MP3 to WAV and uses PulseAudio to route sound to stream

8. **Steam Client** (`src/steam_client.py`)
   - Queries Steam API for user online status
   - Updates overlay with status indicator

9. **Discord Client** (`src/discord_client.py`)
   - Sends webhook notifications for `!ping` commands

### How It Works

1. **Startup Sequence:**
   - Xvfb (virtual X server) starts on display `:99`
   - Fluxbox window manager starts
   - Overlay server starts on port 8080
   - Firefox launches in kiosk mode, displaying the overlay
   - FFmpeg starts capturing the X11 display and streaming to Twitch

2. **Runtime:**
   - Overlay server serves HTML/CSS/JS to the browser
   - Browser displays overlay with real-time updates via Socket.IO
   - FFmpeg captures the browser window and streams it to Twitch
   - Status updates run every 60 seconds
   - Stream restarts daily at 00:00 in `TIMEZONE`

3. **Viewer Interaction:**
   - When a viewer joins, the viewer tracker detects it
   - Greeting is queued and processed after a 10-second delay (to prevent spam)
   - Overlay shows greeting animation with viewer's username and profile picture
   - Greeting sound plays both in the browser overlay and through system audio
   - System audio is routed to `stream_sink` and captured by the stream
   - Viewer is logged to `logs/viewer.log`
   - Recent viewers list updates

4. **Chat Commands:**
   - Chat monitor listens for `!ping` command
   - If not on cooldown, sends Discord webhook notification
   - Shows cooldown timer on overlay

## Setup Instructions

### Prerequisites

- Docker and Docker Compose installed
- A VPS or server with:
  - ARM64 or x86_64 architecture
  - At least 2GB RAM
  - Network access to Twitch RTMP servers
  - Port 8080 available (for overlay server, internal only)

### Step 1: Clone and Navigate

```bash
cd /home/ubuntu/projects
git clone <repository-url> forever-stream
cd forever-stream
```

### Step 2: Create `.env` File

Create a `.env` file in the project root with the following variables:

```env
# Twitch Configuration
TWITCH_CLIENT_ID=your_twitch_client_id
TWITCH_CLIENT_SECRET=your_twitch_client_secret
TWITCH_ACCESS_TOKEN=your_oauth_token_without_oauth_prefix
TWITCH_REFRESH_TOKEN=your_refresh_token (optional, enables automatic token refresh)
TWITCH_CHANNEL_NAME=your_channel_name
TWITCH_RTMP_KEY=your_rtmp_stream_key

# Steam API
STEAM_API_KEY=your_steam_api_key
STEAM_USER_ID=your_steam_user_id

# Discord Webhook
DISCORD_WEBHOOK_URL=your_discord_webhook_url
# Seconds to hold back chat messages, so that moderated ones never reach Discord (default 3)
DISCORD_CHAT_DELAY=3

# Overlay Server (optional, defaults shown)
OVERLAY_SERVER_HOST=0.0.0.0
OVERLAY_SERVER_PORT=8080
WEBUI_PASSWORD=optional_password_to_protect_admin_webui
# FLASK_SECRET_KEY is optional, see "Editor" below
MAX_UPLOAD_SIZE_MB=25

# Timezone (optional, defaults to America/Chicago). Overlay clock and daily stream restart use this.
TIMEZONE=America/Chicago
```

### Step 3: Obtain API Keys and Tokens

#### Twitch Configuration

1. **Create a Twitch Application:**
   - Go to https://dev.twitch.tv/console/apps
   - Click "Register Your Application"
   - Set OAuth Redirect URL to `http://localhost`
   - Copy the **Client ID** and **Client Secret**

2. **Generate OAuth Token:**
   - Go to https://twitchtokengenerator.com/
   - Select scopes: `chat:read`, `chat:edit`, `moderator:read:chatters` (required)
   - Click "Generate Token"
   - Copy the **Access Token** (without `oauth:` prefix) to `TWITCH_ACCESS_TOKEN`
   - Copy the **Refresh Token** to `TWITCH_REFRESH_TOKEN` (optional but recommended for automatic token refresh)

3. **Get RTMP Stream Key:**
   - Go to https://dashboard.twitch.tv/settings/stream
   - Copy your "Stream Key"
   - This is your `TWITCH_RTMP_KEY`

4. **Channel Name:**
   - Your Twitch username (e.g., `sirchhistory`)

#### Steam API

1. **Get Steam API Key:**
   - Go to https://steamcommunity.com/dev/apikey
   - Register for an API key
   - Copy the key

2. **Get Steam User ID:**
   - Your Steam 64-bit ID (can be found at https://steamid.io/)

#### Discord Webhook

1. **Create Discord Webhook:**
   - Go to your Discord server settings
   - Navigate to Integrations → Webhooks
   - Create a new webhook
   - Copy the webhook URL

### Step 4: Build and Start

```bash
# Build the Docker image
sudo docker-compose build

# Start the container
sudo docker-compose up -d

# View logs
sudo docker-compose logs -f
```

### Step 5: Verify

1. Check that the container is running:
   ```bash
   sudo docker-compose ps
   ```

2. Check logs for any errors:
   ```bash
   sudo docker-compose logs | grep -i error
   ```

3. Verify the stream is live on your Twitch channel

## File Structure

```
forever-stream/
├── src/                    # Python source code
│   ├── __init__.py
│   ├── main.py             # Main application orchestrator
│   ├── overlay_server.py   # Flask server for overlay, editor, and API
│   ├── profile_config.py   # Overlay settings defaults, validation, and storage
│   ├── custom_layout.py    # Custom layout validation and storage
│   ├── session_key.py      # Key that signs editor logins
│   ├── cursor_hider.py     # Parks the mouse cursor in the corner
│   ├── ffmpeg_streamer.py  # FFmpeg streaming handler
│   ├── launch_browser.py   # Browser launcher
│   ├── twitch_client.py    # Twitch API client (with token refresh)
│   ├── chat_monitor.py     # Chat command monitor
│   ├── viewer_tracker.py   # Viewer tracking system
│   ├── steam_client.py     # Steam API client
│   ├── discord_client.py   # Discord webhook client
│   └── config.py           # Configuration loader
├── scripts/                # Shell scripts
│   └── start.sh            # Container startup script
├── overlays/               # Overlay and editor
│   ├── index.html          # 1920x1080 offline screen overlay
│   ├── overlay.css         # Overlay styles and animations
│   ├── overlay.js          # Overlay Socket.IO client
│   ├── layout-engine.js    # Places the elements of the custom layout
│   ├── layout.default.json # Default custom layout
│   ├── layout.json         # Your custom layout (runtime)
│   ├── admin.html          # Editor (/admin)
│   ├── admin.css           # Editor styles
│   ├── admin.js            # Editor logic and live preview
│   └── data/               # Saved settings and uploaded media (runtime)
├── assets/                 # Static assets
│   └── sound.mp3           # Greeting sound file (MP3 format)
├── logs/                   # Application logs
│   ├── app.log            # Main application log
│   └── viewer.log         # Viewer join log
├── Dockerfile              # Docker image definition
├── docker-compose.yml      # Docker Compose configuration
├── requirements.txt        # Python dependencies
├── test_twitch_token.py   # Token validation test script
├── README.md               # This file
└── .env                    # Environment variables (create this)
```

## Features

### Overlay

The overlay has two styles. You pick one at the top of the editor.

**Offline screen** (default) is styled like Twitch's offline screen and split into panels with the same thin divider lines Twitch uses on the page:

- **Top bar**: Steam online/offline, a short line of text for each state, the `!ping` cooldown while it is active, and your local time. The right side is kept clear for Twitch's LIVE badge.
- **Animated banner**: Fills the middle panel. Either a slowly drifting two-color gradient, an uploaded image or GIF, a looping MP4/WebM, or a solid color. Motion (drift, slow zoom, pan, none), speed, and darkening are adjustable.
- **Bottom bar**: One line of text (the restart notice by default). It sits under Twitch's player controls, so the hover gradient and controls land on a dark strip instead of over the banner. Twitch draws those controls in the viewer's browser, so the stream cannot hide them.
- **Status card** (optional): The same status and clock as a card over the banner.
- **Greeting**: A small card with the viewer's name and avatar when someone joins, plus the greeting sound.

Bar heights, colors, and divider width are adjustable in the editor.

**Custom layout** places six elements anywhere on the screen: Steam status, clock, ping cooldown, greeting, recent viewers, and a notification line. Drag them in the preview, and set size, colors, padding, and text for each. The banner can be shown behind them. This style is stored in `overlays/layout.json`; without that file, `overlays/layout.default.json` is used.

### Editor

Open `http://<host>:8080/admin` (also `/webui`, `/editor`, `/studio`, `/customize`) to change the style, layout, banner, status text, greeting, and footer with a live preview. Saving pushes the change to the stream immediately. Settings and uploads are stored in `overlays/data/`. Set `WEBUI_PASSWORD` to require a password.

`FLASK_SECRET_KEY` signs the login cookies. You can leave it out: a random key is then created on first start and kept in `overlays/data/session_key`, readable only by its owner, so logins survive a restart. Keep that file private, and delete it and restart to log everyone out. To set your own key, generate one with `python3 -c "import secrets; print(secrets.token_hex(32))"`.

### Chat Commands

- **`!ping`**: Sends a Discord webhook notification (5-minute cooldown)

### Automatic Features

- **Daily restart**: Stream automatically restarts at 00:00 in `TIMEZONE`
- **Status Updates**: Steam status and viewer list update every 60 seconds
- **Viewer Logging**: All viewers are logged with timestamps to `logs/viewer.log`

## Troubleshooting

### Stream Not Starting

- Check FFmpeg logs: `sudo docker-compose logs | grep ffmpeg`
- Verify RTMP key is correct in `.env`
- Check network connectivity to Twitch RTMP servers

### Browser Not Displaying Overlay

- Check overlay server logs: `sudo docker-compose logs | grep overlay`
- Verify Firefox launched: `sudo docker-compose logs | grep firefox`
- Check Xvfb is running: `sudo docker-compose exec forever-stream ps aux | grep Xvfb`

### Audio Not Working on Stream

- Check if PulseAudio is running: `sudo docker-compose exec forever-stream pulseaudio --check`
- Verify stream_sink exists: `sudo docker-compose exec forever-stream pactl list short sinks | grep stream_sink`
- Check if stream started with audio: Look for "Streaming with video and audio" in logs (not "video-only")
- Verify greeting sound file exists: `sudo docker-compose exec forever-stream ls -la /app/assets/sound.mp3`
- Check sound playback logs: `sudo docker-compose logs | grep -E "(Attempting to play|Greeting sound|Converting|Playing WAV)"`
- If PulseAudio fails to start, the stream will run in video-only mode and won't capture audio

### 401 Twitch API Errors

- Verify token is not expired (regenerate if needed)
- Ensure `TWITCH_CLIENT_ID` matches the app that generated the token
- Check token has required scopes: `chat:read`, `chat:edit`, `moderator:read:chatters`
- Token should NOT include `oauth:` prefix (code handles this)
- **Automatic Token Refresh**: If `TWITCH_REFRESH_TOKEN` and `TWITCH_CLIENT_SECRET` are set, the system will automatically refresh expired tokens

### Token Validation

The application automatically validates tokens on startup. Check logs for:
- `Token validated successfully` - Token is working
- `Token validation failed` - Token is invalid or expired

You can also test your token configuration before starting the container:
```bash
python3 test_twitch_token.py
```

This script will validate your token, check scopes, and test API connectivity.

## Maintenance

### Viewing Logs

```bash
# All logs
sudo docker-compose logs -f

# Application log only
tail -f logs/app.log

# Viewer log only
tail -f logs/viewer.log
```

### Restarting

```bash
sudo docker-compose restart
```

### Rebuilding After Code Changes

```bash
sudo docker-compose build
sudo docker-compose up -d
```

### Updating Environment Variables

1. Edit `.env` file
2. Restart container: `sudo docker-compose restart`

## Technical Details

### Streaming Method

- Uses FFmpeg with `x11grab` to capture X11 display
- Streams directly to Twitch RTMP endpoint
- Video: H.264, 1920x1080, 30fps, 2500k bitrate
- Audio: AAC, 128k bitrate, 44100Hz, stereo
- Audio is captured from PulseAudio `stream_sink.monitor` which routes all system audio

### Audio System

The application uses PulseAudio for audio routing and capture:

1. **PulseAudio Setup** (in `scripts/start.sh`):
   - PulseAudio starts in daemon mode
   - Creates a null sink named `stream_sink` for audio routing
   - Sets `stream_sink` as the default audio sink
   - All audio routed to `stream_sink` is captured by the stream

2. **Greeting Sound Playback**:
   - When a viewer joins, the greeting sound (`assets/sound.mp3`) is played
   - The sound plays in two places:
     - **Browser overlay**: HTML5 audio element plays the MP3 directly in the browser
     - **System audio**: For stream capture, the MP3 is converted to WAV format using FFmpeg, then played through PulseAudio's `paplay` command directly to `stream_sink`
   - The stream captures audio from `stream_sink.monitor`, ensuring the greeting sound is included in the stream
   - Volume is set to 20% to match the overlay volume

3. **Audio Routing Flow**:
   ```
   Viewer Joins → play_greeting_sound() called
   → MP3 converted to WAV (FFmpeg)
   → WAV played to stream_sink (paplay)
   → stream_sink.monitor captured by FFmpeg streamer
   → Audio included in Twitch stream
   ```

4. **Requirements**:
   - PulseAudio must be running before the stream starts
   - `stream_sink` must exist before audio capture begins
   - If PulseAudio isn't available, the stream starts in video-only mode

### Display System

- Xvfb (X Virtual Framebuffer) provides headless X server
- Fluxbox window manager manages browser window
- Firefox runs in kiosk mode, displaying overlay
- FFmpeg captures without the mouse cursor (`-draw_mouse 0`)

### Network

- Uses `network_mode: host` for better DNS and network access
- Overlay server runs on port 8080 (internal only)
- No external ports need to be exposed

## License

This is a personal project for automated Twitch streaming.
