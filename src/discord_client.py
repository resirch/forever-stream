"""Discord webhook client for sending notifications."""
import requests
import logging
from .config import Config

logger = logging.getLogger(__name__)


class DiscordClient:
    """Client for sending messages via Discord webhook."""
    
    def __init__(self):
        self.webhook_url = Config.DISCORD_WEBHOOK_URL
        
    def send_message(self, username: str, message: str):
        """
        Send a chat message to Discord in the format "username - message".
        
        Args:
            username: Username of the person who sent the message
            message: The chat message content
            
        Returns:
            bool: True if successful, False otherwise
        """
        if not self.webhook_url:
            logger.warning("Discord webhook URL not configured")
            return False
            
        try:
            content = f"{username} - {message}"
            
            payload = {
                "content": content,
                "username": "Twitch Stream Bot"
            }
            
            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10
            )
            
            response.raise_for_status()
            logger.debug(f"Discord message sent: {content}")
            return True
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error sending Discord webhook: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in send_message: {e}")
            return False
    
    def send_ping(self, username=None, message="Someone used !ping command"):
        """
        Send a ping notification to Discord.
        
        Args:
            username: Username of the person who triggered the ping
            message: Custom message to send
            
        Returns:
            bool: True if successful, False otherwise
        """
        if not self.webhook_url:
            logger.warning("Discord webhook URL not configured")
            return False
            
        try:
            content = f"@here 🔔 {message}"
            if username:
                content = f"@here 🔔 {username} used !ping command"
                
            payload = {
                "content": content,
                "username": "Twitch Stream Bot"
            }
            
            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10
            )
            
            response.raise_for_status()
            logger.info(f"Discord ping sent successfully: {content}")
            return True
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error sending Discord webhook: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in send_ping: {e}")
            return False

