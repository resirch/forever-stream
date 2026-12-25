"""Configuration loader for environment variables."""
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Application configuration from environment variables."""
    
    # Twitch Configuration
    TWITCH_CLIENT_ID = os.getenv("TWITCH_CLIENT_ID", "")
    TWITCH_CLIENT_SECRET = os.getenv("TWITCH_CLIENT_SECRET", "")
    TWITCH_ACCESS_TOKEN = os.getenv("TWITCH_ACCESS_TOKEN", "")
    TWITCH_REFRESH_TOKEN = os.getenv("TWITCH_REFRESH_TOKEN", "")
    TWITCH_CHANNEL_NAME = os.getenv("TWITCH_CHANNEL_NAME", "")
    TWITCH_RTMP_KEY = os.getenv("TWITCH_RTMP_KEY", "")
    
    # Steam API
    STEAM_API_KEY = os.getenv("STEAM_API_KEY", "")
    STEAM_USER_ID = os.getenv("STEAM_USER_ID", "")
    
    # Discord Webhook
    DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
    # Delay (seconds) before forwarding a Twitch chat message to Discord.
    # Gives moderation (AutoMod, bans, timeouts, deletions) a chance to
    # remove the message before it is mirrored to Discord.
    DISCORD_CHAT_DELAY = float(os.getenv("DISCORD_CHAT_DELAY", "3"))
    
    # Overlay Server
    OVERLAY_SERVER_HOST = os.getenv("OVERLAY_SERVER_HOST", "0.0.0.0")
    OVERLAY_SERVER_PORT = int(os.getenv("OVERLAY_SERVER_PORT", "8080"))
    
    # Timezone
    TIMEZONE = os.getenv("TIMEZONE", "America/Chicago")
    
    # Logs directory
    LOGS_DIR = "logs"
    VIEWER_LOG_FILE = os.path.join(LOGS_DIR, "viewer.log")
