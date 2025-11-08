"""Twitch API client for viewer detection and chat commands."""
import requests
import logging
from .config import Config

logger = logging.getLogger(__name__)


class TwitchClient:
    """Client for interacting with Twitch API."""
    
    BASE_URL = "https://api.twitch.tv/helix"
    
    def __init__(self):
        self.client_id = Config.TWITCH_CLIENT_ID
        # Remove "oauth:" prefix if present (code adds "Bearer" automatically)
        token = Config.TWITCH_ACCESS_TOKEN
        if token and token.startswith("oauth:"):
            token = token[6:]  # Remove "oauth:" prefix
        self.access_token = token
        self.channel_name = Config.TWITCH_CHANNEL_NAME
        self._channel_id = None
        
        # Validate configuration
        if not self.client_id:
            logger.warning("TWITCH_CLIENT_ID is not set")
        if not self.access_token:
            logger.warning("TWITCH_ACCESS_TOKEN is not set")
        elif len(self.access_token) < 20:
            logger.warning(f"TWITCH_ACCESS_TOKEN appears to be too short ({len(self.access_token)} chars). Twitch tokens are typically 30+ characters.")
        if not self.channel_name:
            logger.warning("TWITCH_CHANNEL_NAME is not set")
        
        # Validate token by making a test request
        if self.client_id and self.access_token:
            self._validate_token()
        
    def _validate_token(self):
        """Validate the token by making a test request to Twitch API."""
        try:
            url = "https://id.twitch.tv/oauth2/validate"
            headers = {"Authorization": f"OAuth {self.access_token}"}
            response = requests.get(url, headers=headers, timeout=5)
            
            if response.status_code == 200:
                data = response.json()
                scopes = data.get('scopes', [])
                logger.info(f"Token validated successfully. User: {data.get('login', 'unknown')}, Scopes: {', '.join(scopes)}")
                
                # Check if moderator:read:chatters scope is present
                if 'moderator:read:chatters' not in scopes:
                    logger.warning("Token is missing 'moderator:read:chatters' scope. Viewer tracking may not work properly.")
                    logger.warning("Generate a new token with this scope at: https://twitchtokengenerator.com/")
            elif response.status_code == 401:
                logger.error("Token validation failed: Token is invalid or expired")
            else:
                logger.warning(f"Token validation returned status {response.status_code}")
        except Exception as e:
            logger.debug(f"Could not validate token: {e}")
    
    def _get_headers(self):
        """Get headers for Twitch API requests."""
        return {
            "Client-ID": self.client_id,
            "Authorization": f"Bearer {self.access_token}"
        }
    
    def get_channel_id(self):
        """Get channel ID from channel name."""
        if self._channel_id:
            return self._channel_id
            
        try:
            url = f"{self.BASE_URL}/users"
            params = {"login": self.channel_name}
            headers = self._get_headers()
            
            response = requests.get(url, params=params, headers=headers, timeout=5)
            response.raise_for_status()
            
            data = response.json()
            users = data.get("data", [])
            
            if users:
                self._channel_id = users[0]["id"]
                return self._channel_id
            else:
                logger.error(f"Channel {self.channel_name} not found")
                return None
                
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 401:
                logger.error(f"Twitch API authentication failed (401). Check your TWITCH_ACCESS_TOKEN and TWITCH_CLIENT_ID in .env file.")
                logger.error("Token may be expired, invalid, or missing required scopes. Generate a new token at: https://twitchtokengenerator.com/")
            else:
                logger.error(f"Error fetching channel ID: {e}")
            return None
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching channel ID: {e}")
            return None
    
    def get_viewers(self):
        """
        Get current chatters list using Twitch Helix API.
        
        Requires:
        - Scope: moderator:read:chatters
        - Token must belong to broadcaster or moderator
        
        Returns:
            list: List of chatter usernames (may be empty if no access)
        """
        channel_id = self.get_channel_id()
        if not channel_id:
            return []
            
        try:
            # Use Helix API to get chatters (requires moderator:read:chatters scope)
            url = f"{self.BASE_URL}/chat/chatters"
            params = {
                "broadcaster_id": channel_id,
                "moderator_id": channel_id,  # Use broadcaster as moderator
                "first": 1000  # Max 1000 chatters per request
            }
            headers = self._get_headers()
            
            response = requests.get(url, params=params, headers=headers, timeout=5)
            
            if response.status_code == 200:
                data = response.json()
                chatters_data = data.get("data", [])
                viewers = [chatter.get("user_login", "") for chatter in chatters_data if chatter.get("user_login")]
                
                # Handle pagination if there are more than 1000 chatters
                cursor = data.get("pagination", {}).get("cursor")
                while cursor and len(viewers) < 1000:  # Limit to prevent excessive requests
                    params["after"] = cursor
                    response = requests.get(url, params=params, headers=headers, timeout=5)
                    if response.status_code == 200:
                        data = response.json()
                        more_chatters = data.get("data", [])
                        viewers.extend([chatter.get("user_login", "") for chatter in more_chatters if chatter.get("user_login")])
                        cursor = data.get("pagination", {}).get("cursor")
                    else:
                        break
                
                logger.debug(f"Fetched {len(viewers)} chatters from Helix API")
                return viewers
            elif response.status_code == 401:
                logger.warning("Could not fetch chatters list: Authentication failed. Ensure your token has the 'moderator:read:chatters' scope.")
                logger.warning("Generate a new token with this scope at: https://twitchtokengenerator.com/")
                return []
            elif response.status_code == 403:
                logger.warning("Could not fetch chatters list: Forbidden. Token must belong to broadcaster or moderator.")
                return []
            else:
                # Fallback to TMI endpoint (legacy, public, but unreliable)
                logger.debug(f"Helix API returned {response.status_code}, trying TMI endpoint as fallback")
                return self._get_viewers_tmi_fallback()
                
        except requests.exceptions.RequestException as e:
            logger.debug(f"Error fetching viewers from Helix API: {e}, trying TMI fallback")
            return self._get_viewers_tmi_fallback()
    
    def _get_viewers_tmi_fallback(self):
        """Fallback to TMI endpoint (legacy, public, but unreliable)."""
        try:
            url = f"https://tmi.twitch.tv/group/user/{self.channel_name}/chatters"
            response = requests.get(url, timeout=5)
            
            if response.status_code == 200:
                data = response.json()
                chatters = data.get("chatters", {})
                viewers = []
                
                # Combine all chatters
                for category in chatters.values():
                    if isinstance(category, list):
                        viewers.extend(category)
                
                logger.debug(f"Fetched {len(viewers)} chatters from TMI endpoint (fallback)")
                return viewers
            else:
                logger.debug(f"TMI endpoint returned status {response.status_code}")
                return []
                
        except requests.exceptions.RequestException as e:
            logger.debug(f"Error fetching viewers from TMI endpoint: {e}")
            return []
    
    def is_stream_live(self):
        """Check if the stream is currently live."""
        channel_id = self.get_channel_id()
        if not channel_id:
            return False
            
        try:
            url = f"{self.BASE_URL}/streams"
            params = {"user_id": channel_id}
            headers = self._get_headers()
            
            response = requests.get(url, params=params, headers=headers, timeout=5)
            response.raise_for_status()
            
            data = response.json()
            streams = data.get("data", [])
            
            return len(streams) > 0
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error checking stream status: {e}")
            return False

