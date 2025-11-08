"""Viewer tracking system for detecting joins and logging."""
import os
import logging
from datetime import datetime
from typing import List, Set, Dict
from .twitch_client import TwitchClient
from .overlay_server import notify_viewer_join, update_recent_viewers
from .config import Config

logger = logging.getLogger(__name__)


class ViewerTracker:
    """Track viewers and detect new joins."""
    
    def __init__(self):
        self.twitch_client = TwitchClient()
        self.current_viewers: Set[str] = set()
        self.recent_viewers: List[Dict[str, str]] = []  # List of {username, timestamp}
        self.max_recent = 10
        self.log_file = Config.VIEWER_LOG_FILE
        
        # Ensure logs directory exists
        os.makedirs(Config.LOGS_DIR, exist_ok=True)
        
    def log_viewer(self, username: str):
        """Log a viewer to the viewer.log file."""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            log_entry = f"{timestamp} - {username}\n"
            
            with open(self.log_file, 'a', encoding='utf-8') as f:
                f.write(log_entry)
                
            logger.info(f"Logged viewer: {username}")
        except Exception as e:
            logger.error(f"Error logging viewer: {e}")
    
    def update_viewers(self):
        """Update viewer list and detect new joins."""
        try:
            # Get current viewers from Twitch
            new_viewers = set(self.twitch_client.get_viewers())
            
            # Detect new viewers (viewers in new_viewers but not in current_viewers)
            new_joins = new_viewers - self.current_viewers
            
            # Log and notify about new viewers
            for username in new_joins:
                # Ignore anonymous viewers and the broadcaster
                if username and username.lower() not in ['justinfan12345', Config.TWITCH_CHANNEL_NAME.lower()]:
                    logger.info(f"New viewer joined: {username}")
                    self.log_viewer(username)
                    
                    # Add to recent viewers list
                    self.recent_viewers.insert(0, {
                        'username': username,
                        'timestamp': datetime.now().strftime("%H:%M:%S")
                    })
                    
                    # Keep only the most recent viewers
                    if len(self.recent_viewers) > self.max_recent:
                        self.recent_viewers = self.recent_viewers[:self.max_recent]
                    
                    # Notify overlay
                    notify_viewer_join(username)
            
            # Update current viewers
            self.current_viewers = new_viewers
            
            # Update overlay with recent viewers list
            update_recent_viewers(self.recent_viewers)
            
            return len(new_joins)
            
        except Exception as e:
            logger.error(f"Error updating viewers: {e}")
            return 0
    
    def get_recent_viewers(self) -> List[Dict[str, str]]:
        """Get the list of recent viewers."""
        return self.recent_viewers.copy()

