"""Steam API client for fetching player status."""
import requests
import logging
from .config import Config

logger = logging.getLogger(__name__)


class SteamClient:
    """Client for interacting with Steam API."""
    
    BASE_URL = "https://api.steampowered.com"
    
    def __init__(self):
        self.api_key = Config.STEAM_API_KEY
        self.user_id = Config.STEAM_USER_ID
        
    def get_player_status(self):
        """
        Get player status from Steam API.
        
        Returns:
            dict: Player status information with keys:
                - status (str): "online", "offline", "busy", "away", "snooze", "looking_to_trade", "looking_to_play"
                - personaname (str): Player's display name
                - avatarmedium (str): URL to medium avatar
                - profileurl (str): URL to Steam profile
                - lastlogoff (int): Unix timestamp of last logoff
        """
        if not self.api_key or not self.user_id:
            logger.warning("Steam API key or user ID not configured")
            return None
            
        try:
            url = f"{self.BASE_URL}/ISteamUser/GetPlayerSummaries/v0002/"
            params = {
                "key": self.api_key,
                "steamids": self.user_id
            }
            
            response = requests.get(url, params=params, timeout=5)
            response.raise_for_status()
            
            data = response.json()
            players = data.get("response", {}).get("players", [])
            
            if not players:
                logger.warning("No player data found in Steam API response")
                return None
                
            player = players[0]
            personastate = player.get("personastate", 0)
            
            # Map personastate to status string
            status_map = {
                0: "offline",
                1: "online",
                2: "busy",
                3: "away",
                4: "snooze",
                5: "looking_to_trade",
                6: "looking_to_play"
            }
            
            status = status_map.get(personastate, "offline")
            
            return {
                "status": status,
                "personaname": player.get("personaname", "Unknown"),
                "avatarmedium": player.get("avatarmedium", ""),
                "profileurl": player.get("profileurl", ""),
                "lastlogoff": player.get("lastlogoff", 0)
            }
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching Steam player status: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error in get_player_status: {e}")
            return None

