"""Viewer tracking system for detecting joins and logging."""
import os
import logging
from datetime import datetime, timedelta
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
        self.stream_start_time = None  # When the stream started
        self.initial_viewers: Set[str] = set()  # Viewers present at stream start
        self.greeting_enabled_time = None  # When greetings become enabled (60 seconds after start)
        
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
    
    def set_stream_start_time(self, start_time: datetime):
        """Set the stream start time and capture initial viewers."""
        self.stream_start_time = start_time
        self.greeting_enabled_time = start_time + timedelta(seconds=60)
        # Capture initial viewers on next update
        logger.info(f"Stream start time set: {start_time}, greetings enabled after: {self.greeting_enabled_time}")
    
    def update_viewers(self):
        """Update viewer list and detect new joins."""
        try:
            # Get current viewers from Twitch
            new_viewers = set(self.twitch_client.get_viewers())
            
            # If stream just started, capture initial viewers
            if self.stream_start_time and not self.initial_viewers and new_viewers:
                self.initial_viewers = new_viewers.copy()
                logger.info(f"Captured {len(self.initial_viewers)} initial viewers at stream start")
            
            # Detect new viewers (viewers in new_viewers but not in current_viewers)
            new_joins = new_viewers - self.current_viewers
            
            # Get current time to check if greetings are enabled
            current_time = datetime.now()
            greetings_enabled = True
            
            if self.stream_start_time:
                if current_time < self.greeting_enabled_time:
                    greetings_enabled = False
                    remaining = (self.greeting_enabled_time - current_time).total_seconds()
                    logger.debug(f"Greetings disabled for {remaining:.1f} more seconds")
            
            # Log and notify about new viewers
            for username in new_joins:
                # Ignore anonymous viewers and the broadcaster
                if username and username.lower() not in ['justinfan12345', Config.TWITCH_CHANNEL_NAME.lower()]:
                    # Check if we should greet this viewer
                    should_greet = True
                    
                    # Don't greet if viewer was present at stream start
                    if username.lower() in [v.lower() for v in self.initial_viewers]:
                        should_greet = False
                        logger.debug(f"Skipping greeting for {username} (was present at stream start)")
                    
                    # Don't greet if greetings are still disabled (within first 60 seconds)
                    if not greetings_enabled:
                        should_greet = False
                        logger.debug(f"Skipping greeting for {username} (within first 60 seconds of stream)")
                    
                    if should_greet:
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
                    else:
                        logger.debug(f"Viewer {username} joined but greeting skipped (initial viewer or within 60s)")
            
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

