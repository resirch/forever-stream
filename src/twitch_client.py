"""Twitch API client for viewer detection and chat commands."""
import requests
import logging
import os
from .config import Config

logger = logging.getLogger(__name__)


class TwitchClient:
    """Client for interacting with Twitch API."""
    
    BASE_URL = "https://api.twitch.tv/helix"
    
    def __init__(self):
        self.client_id = Config.TWITCH_CLIENT_ID
        self.client_secret = Config.TWITCH_CLIENT_SECRET
        # Remove "oauth:" prefix if present (code adds "Bearer" automatically)
        token = Config.TWITCH_ACCESS_TOKEN
        if token and token.startswith("oauth:"):
            token = token[6:]  # Remove "oauth:" prefix
        self.access_token = token
        self.refresh_token = Config.TWITCH_REFRESH_TOKEN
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
        if not self.refresh_token:
            logger.warning("TWITCH_REFRESH_TOKEN is not set - automatic token refresh will not be available")
        if not self.client_secret:
            logger.warning("TWITCH_CLIENT_SECRET is not set - automatic token refresh will not be available")
        
        # Validate token by making a test request
        if self.client_id and self.access_token:
            self._validate_token()
        
    def _refresh_access_token(self):
        """Refresh the access token using the refresh token."""
        if not self.refresh_token:
            logger.error("Cannot refresh token: TWITCH_REFRESH_TOKEN is not set")
            return False
        if not self.client_id or not self.client_secret:
            logger.error("Cannot refresh token: TWITCH_CLIENT_ID or TWITCH_CLIENT_SECRET is not set")
            return False
        
        try:
            url = "https://id.twitch.tv/oauth2/token"
            params = {
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
                "client_id": self.client_id,
                "client_secret": self.client_secret
            }
            response = requests.post(url, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                new_access_token = data.get("access_token")
                new_refresh_token = data.get("refresh_token")
                
                if new_access_token:
                    # Remove "oauth:" prefix if present
                    if new_access_token.startswith("oauth:"):
                        new_access_token = new_access_token[6:]
                    
                    old_token_preview = self.access_token[:10] if self.access_token else "none"
                    self.access_token = new_access_token
                    logger.info(f"Token refreshed successfully (old: {old_token_preview}..., new: {new_access_token[:10]}...)")
                    
                    # Update refresh token if a new one was provided
                    if new_refresh_token:
                        self.refresh_token = new_refresh_token
                        logger.info("Refresh token updated")
                    
                    # Update Config class variable so other components can use the new token
                    Config.TWITCH_ACCESS_TOKEN = new_access_token
                    if new_refresh_token:
                        Config.TWITCH_REFRESH_TOKEN = new_refresh_token
                    
                    # Try to update .env file if it exists
                    self._update_env_file(new_access_token, new_refresh_token)
                    
                    return True
                else:
                    logger.error("Token refresh response missing access_token")
                    return False
            else:
                logger.error(f"Token refresh failed with status {response.status_code}: {response.text[:200]}")
                return False
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Error refreshing token: {e}")
            return False
    
    def _update_env_file(self, new_access_token, new_refresh_token=None):
        """Update .env file with new tokens (if file exists and is writable)."""
        try:
            env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env')
            if not os.path.exists(env_path):
                logger.debug(".env file not found, skipping token update")
                return
            
            # Read current .env file
            with open(env_path, 'r') as f:
                lines = f.readlines()
            
            # Update tokens in lines
            updated = False
            new_lines = []
            for line in lines:
                if line.strip().startswith('TWITCH_ACCESS_TOKEN='):
                    new_lines.append(f'TWITCH_ACCESS_TOKEN={new_access_token}\n')
                    updated = True
                elif new_refresh_token and line.strip().startswith('TWITCH_REFRESH_TOKEN='):
                    new_lines.append(f'TWITCH_REFRESH_TOKEN={new_refresh_token}\n')
                    updated = True
                else:
                    new_lines.append(line)
            
            # Write back if updated
            if updated:
                with open(env_path, 'w') as f:
                    f.writelines(new_lines)
                logger.info("Updated .env file with new tokens")
            else:
                logger.debug("No token lines found in .env file to update")
                
        except Exception as e:
            logger.warning(f"Could not update .env file with new tokens: {e}")
    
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
                return True
            elif response.status_code == 401:
                logger.warning("Token validation failed: Token is invalid or expired")
                # Try to refresh the token
                if self.refresh_token and self.client_secret:
                    logger.info("Attempting to refresh token...")
                    if self._refresh_access_token():
                        # Re-validate with new token
                        return self._validate_token()
                    else:
                        logger.error("Token refresh failed")
                else:
                    logger.error("Token expired and refresh token not available")
                return False
            else:
                logger.warning(f"Token validation returned status {response.status_code}")
                return False
        except Exception as e:
            logger.debug(f"Could not validate token: {e}")
            return False
    
    def get_access_token(self):
        """Get the current access token (may have been refreshed)."""
        return self.access_token
    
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
                logger.warning(f"Twitch API authentication failed (401). Attempting to refresh token...")
                # Try to refresh the token
                if self.refresh_token and self.client_secret:
                    if self._refresh_access_token():
                        # Retry the request with new token
                        try:
                            headers = self._get_headers()
                            response = requests.get(url, params=params, headers=headers, timeout=5)
                            response.raise_for_status()
                            data = response.json()
                            users = data.get("data", [])
                            if users:
                                self._channel_id = users[0]["id"]
                                logger.info("Successfully fetched channel ID after token refresh")
                                return self._channel_id
                        except Exception as retry_error:
                            logger.error(f"Retry after token refresh failed: {retry_error}")
                    else:
                        logger.error("Token refresh failed")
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
                logger.warning("Could not fetch chatters list: Authentication failed. Attempting to refresh token...")
                # Try to refresh the token
                if self.refresh_token and self.client_secret:
                    if self._refresh_access_token():
                        # Retry the request with new token
                        try:
                            headers = self._get_headers()
                            response = requests.get(url, params=params, headers=headers, timeout=5)
                            if response.status_code == 200:
                                data = response.json()
                                chatters_data = data.get("data", [])
                                viewers = [chatter.get("user_login", "") for chatter in chatters_data if chatter.get("user_login")]
                                logger.info(f"Successfully fetched {len(viewers)} chatters after token refresh")
                                return viewers
                        except Exception as retry_error:
                            logger.error(f"Retry after token refresh failed: {retry_error}")
                    else:
                        logger.error("Token refresh failed")
                logger.warning("Ensure your token has the 'moderator:read:chatters' scope.")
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
    
    def get_user_profile_picture(self, username: str):
        """
        Get user profile picture URL from Twitch API.
        
        Args:
            username: Twitch username (login name)
            
        Returns:
            str: Profile picture URL, or None if not found
        """
        try:
            url = f"{self.BASE_URL}/users"
            params = {"login": username}
            headers = self._get_headers()
            
            response = requests.get(url, params=params, headers=headers, timeout=5)
            
            # Handle 401 by refreshing token
            if response.status_code == 401:
                logger.warning("User profile picture fetch failed (401). Attempting to refresh token...")
                if self.refresh_token and self.client_secret:
                    if self._refresh_access_token():
                        # Retry with new token
                        headers = self._get_headers()
                        response = requests.get(url, params=params, headers=headers, timeout=5)
                        response.raise_for_status()
                    else:
                        logger.error("Token refresh failed")
                        return None
                else:
                    response.raise_for_status()
            else:
                response.raise_for_status()
            
            data = response.json()
            users = data.get("data", [])
            
            if users and len(users) > 0:
                profile_image_url = users[0].get("profile_image_url", "")
                return profile_image_url if profile_image_url else None
            else:
                logger.debug(f"User {username} not found")
                return None
                
        except requests.exceptions.RequestException as e:
            logger.debug(f"Error fetching profile picture for {username}: {e}")
            return None
    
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
            
            # Handle 401 by refreshing token
            if response.status_code == 401:
                logger.warning("Stream status check failed (401). Attempting to refresh token...")
                if self.refresh_token and self.client_secret:
                    if self._refresh_access_token():
                        # Retry with new token
                        headers = self._get_headers()
                        response = requests.get(url, params=params, headers=headers, timeout=5)
                        response.raise_for_status()
                    else:
                        logger.error("Token refresh failed")
                        return False
                else:
                    response.raise_for_status()
            else:
                response.raise_for_status()
            
            data = response.json()
            streams = data.get("data", [])
            
            return len(streams) > 0
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error checking stream status: {e}")
            return False

