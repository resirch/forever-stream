"""Discord webhook client for sending notifications."""
import requests
import logging
import queue
import threading
import time
from .config import Config

logger = logging.getLogger(__name__)


class DiscordClient:
    """Client for sending messages via Discord webhook.
    
    Messages are queued and posted in order by a background thread, so the chat bot
    never waits on Discord.
    """
    
    def __init__(self):
        self.webhook_url = Config.DISCORD_WEBHOOK_URL
        self._queue = queue.Queue()
        threading.Thread(target=self._send_queued, daemon=True, name="DiscordSender").start()
    
    def _send_queued(self):
        """Post queued messages one at a time over a reused connection."""
        session = requests.Session()
        while True:
            content = self._queue.get()
            payload = {
                "content": content,
                "username": "Twitch Stream Bot"
            }
            try:
                try:
                    response = session.post(self.webhook_url, json=payload, timeout=10)
                except requests.exceptions.ConnectionError:
                    # The reused connection may have died while chat was quiet
                    response = session.post(self.webhook_url, json=payload, timeout=10)
                if response.status_code == 429:
                    time.sleep(min(float(response.headers.get("Retry-After", 1)), 60))
                    response = session.post(self.webhook_url, json=payload, timeout=10)
                response.raise_for_status()
                logger.debug(f"Discord message sent: {content}")
            except Exception as e:
                logger.error(f"Error sending Discord webhook: {e}")
        
    def send_message(self, username: str, message: str):
        """
        Queue a chat message for Discord in the format "username - message".
        
        Args:
            username: Username of the person who sent the message
            message: The chat message content
            
        Returns:
            bool: True if queued, False if no webhook is configured
        """
        if not self.webhook_url:
            logger.warning("Discord webhook URL not configured")
            return False
            
        self._queue.put(f"{username} - {message}")
        return True
    
    def send_ping(self, username=None, message="Someone used !ping command"):
        """
        Queue a ping notification for Discord.
        
        Args:
            username: Username of the person who triggered the ping
            message: Custom message to send
            
        Returns:
            bool: True if queued, False if no webhook is configured
        """
        if not self.webhook_url:
            logger.warning("Discord webhook URL not configured")
            return False
            
        if username:
            message = f"{username} used !ping command"
        self._queue.put(f"@here 🔔 {message}")
        return True
