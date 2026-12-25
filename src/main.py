"""Main application for Forever Stream."""
import time
import signal
import logging
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .steam_client import SteamClient
from .twitch_client import TwitchClient
from .discord_client import DiscordClient
from .viewer_tracker import ViewerTracker
from .overlay_server import update_steam_status, start_ping_timer
from .chat_monitor import ChatMonitor
from .config import Config

logger = logging.getLogger(__name__)

# Import FFmpeg streamer (required)
try:
    from .ffmpeg_streamer import FFmpegStreamer
    FFMPEG_AVAILABLE = True
except ImportError as e:
    FFMPEG_AVAILABLE = False
    logger.error(f"FFmpeg streamer not available: {e}")
    raise

# Global flag for graceful shutdown
shutdown_flag = threading.Event()
ping_cooldown_until = 0
PING_COOLDOWN_SECONDS = 300  # 5 minutes


def next_midnight_after(moment: datetime | None = None, tz_name: str | None = None) -> datetime:
    """Next calendar midnight (00:00) in ``tz_name`` after ``moment`` (default: now).

    Naive ``moment`` is interpreted as wall time in ``tz_name``.
    """
    tz = ZoneInfo(tz_name or Config.TIMEZONE)
    now = moment or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)
    next_date = now.date() + timedelta(days=1)
    return datetime.combine(next_date, datetime.min.time(), tzinfo=tz)


def setup_logging():
    """Configure logging."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('logs/app.log')
        ]
    )


class ForeverStream:
    """Main application class."""
    
    def __init__(self):
        self.steam_client = SteamClient()
        self.twitch_client = TwitchClient()
        self.discord_client = DiscordClient()
        self.viewer_tracker = ViewerTracker()
        self.chat_monitor = ChatMonitor(
            self.handle_chat_command,
            self.handle_chat_message
        )
        self.ffmpeg_streamer = None
        self.stream_start_time = None
        self.next_restart_at: datetime | None = None
        
        # Initialize FFmpeg streaming (required)
        if FFMPEG_AVAILABLE:
            self.ffmpeg_streamer = FFmpegStreamer()
            logger.info("Using FFmpeg for streaming")
        else:
            raise RuntimeError("FFmpeg streamer is required but not available!")
        
    def restart_stream(self):
        """Restart the stream at the next scheduled midnight (see ``next_restart_at``)."""
        logger.info(
            "Restarting stream (scheduled midnight in %s)",
            Config.TIMEZONE,
        )
        
        if self.ffmpeg_streamer:
            if self.ffmpeg_streamer.restart_stream():
                self.stream_start_time = datetime.now()
                self.next_restart_at = next_midnight_after(
                    datetime.now(ZoneInfo(Config.TIMEZONE)),
                    Config.TIMEZONE,
                )
                logger.info(
                    "Stream restarted via FFmpeg; next restart at %s",
                    self.next_restart_at.isoformat(),
                )
            else:
                logger.error("Failed to restart stream via FFmpeg")
        else:
            logger.error("Cannot restart stream - FFmpeg streamer not available")
    
    def check_restart_needed(self):
        """Restart once the clock has passed the next scheduled midnight in Config.TIMEZONE."""
        if not self.next_restart_at:
            return False
        now = datetime.now(ZoneInfo(Config.TIMEZONE))
        if now >= self.next_restart_at:
            self.restart_stream()
            return True
        return False
    
    def update_steam_status(self):
        """Update Steam status and broadcast to overlay."""
        try:
            status = self.steam_client.get_player_status()
            if status:
                update_steam_status(status)
                logger.debug(f"Steam status updated: {status['status']}")
        except Exception as e:
            logger.error(f"Error updating Steam status: {e}")
    
    def handle_chat_message(self, username: str, message: str):
        """Handle all chat messages - send to Discord."""
        # Don't send !ping command messages as regular messages (they're handled separately)
        if message.strip().lower() == "!ping":
            logger.debug(f"Skipping !ping command in handle_chat_message (handled separately)")
            return
        
        # Send message to Discord in format "username - message"
        logger.info(f"Sending chat message to Discord: {username} - {message}")
        self.discord_client.send_message(username, message)
    
    def handle_chat_command(self, username: str, message: str):
        """Handle chat commands."""
        global ping_cooldown_until
        
        if message.strip().lower() == "!ping":
            current_time = time.time()
            
            if current_time < ping_cooldown_until:
                remaining = int(ping_cooldown_until - current_time)
                logger.info(f"!ping command on cooldown, {remaining} seconds remaining")
                return
            
            # Set cooldown
            ping_cooldown_until = current_time + PING_COOLDOWN_SECONDS
            
            # Start timer on overlay
            start_ping_timer(PING_COOLDOWN_SECONDS)
            
            # Send Discord webhook with @here
            self.discord_client.send_ping(username)
            
            logger.info(f"!ping command executed by {username}")
    
    def restart_watch_loop(self):
        """Poll frequently so the stream can restart at 00:00 in Config.TIMEZONE."""
        logger.info(
            "Starting daily restart watch (midnight in %s)",
            Config.TIMEZONE,
        )
        while not shutdown_flag.is_set():
            try:
                self.check_restart_needed()
            except Exception as e:
                logger.error(f"Error in restart watch loop: {e}")
            shutdown_flag.wait(1)
    
    def status_update_loop(self):
        """Main status update loop (runs every 60 seconds)."""
        logger.info("Starting status update loop")
        
        # Wait for greetings to be enabled before starting viewer updates
        # This ensures we don't detect/viewers before the stream is ready
        while not shutdown_flag.is_set():
            try:
                # Check if greetings are enabled (wait up to 15 seconds)
                greetings_enabled = False
                for _ in range(15):
                    if hasattr(self.viewer_tracker, 'greetings_enabled'):
                        with self.viewer_tracker.greeting_lock:
                            greetings_enabled = self.viewer_tracker.greetings_enabled
                        if greetings_enabled:
                            break
                    time.sleep(1)
                
                # Update Steam status
                self.update_steam_status()
                
                # Update viewers only if greetings are enabled
                if greetings_enabled:
                    self.viewer_tracker.update_viewers()
                
                # Sleep for 60 seconds (midnight restart is handled by restart_watch_loop)
                shutdown_flag.wait(60)
                
            except Exception as e:
                logger.error(f"Error in status update loop: {e}")
                time.sleep(60)
    
    def start_chat_monitor(self):
        """Start the chat monitor."""
        self.chat_monitor.start()
    
    def start_overlay_server(self):
        """Start the overlay server in a separate thread."""
        def run_overlay_server():
            try:
                from .overlay_server import run_server
                run_server()
            except Exception as e:
                logger.error(f"Error in overlay server: {e}")
        
        server_thread = threading.Thread(target=run_overlay_server, daemon=True)
        server_thread.start()
        logger.info("Overlay server thread started")
        time.sleep(6)  # Give server more time to fully start and bind to port
        
        # Start global audio routing monitor (runs regardless of browser status)
        self._start_audio_routing_monitor()
        
        # Launch browser to display overlay
        try:
            from .launch_browser import launch_overlay_browser
            browser_process = launch_overlay_browser()
            if browser_process:
                logger.info("Browser launched successfully for overlay display")
                # Give browser extra time to load the page
                time.sleep(3)
            else:
                logger.warning("Failed to launch browser for overlay display")
        except Exception as e:
            logger.error(f"Error launching browser: {e}")
            import traceback
            logger.error(traceback.format_exc())
    
    def _start_audio_routing_monitor(self):
        """Start a background thread to continuously route all audio to stream_sink."""
        import subprocess
        
        def route_audio_streams():
            """Continuously route all sink inputs to stream_sink."""
            logger.info("Starting global audio routing monitor - will route all audio to stream_sink")
            check_count = 0
            while True:
                try:
                    # Get list of sink inputs
                    result = subprocess.run(
                        ['pactl', 'list', 'short', 'sink-inputs'],
                        capture_output=True,
                        text=True,
                        timeout=2
                    )
                    if result.returncode == 0:
                        sink_inputs = [line.strip() for line in result.stdout.split('\n') if line.strip()]
                        if sink_inputs:
                            logger.debug(f"Found {len(sink_inputs)} sink input(s)")
                        # Move all sink inputs to stream_sink
                        for line in sink_inputs:
                            parts = line.split('\t')
                            if len(parts) >= 2:
                                sink_input_id = parts[0]
                                # Get detailed info to find current sink
                                try:
                                    info_result = subprocess.run(
                                        ['pactl', 'list', 'sink-inputs'],
                                        capture_output=True,
                                        text=True,
                                        timeout=2
                                    )
                                    # Find the sink for this input
                                    current_section = False
                                    current_sink = None
                                    sink_input_found = False
                                    app_name = None
                                    for info_line in info_result.stdout.split('\n'):
                                        if f'Sink Input #{sink_input_id}' in info_line:
                                            current_section = True
                                            sink_input_found = True
                                        elif current_section and 'Sink:' in info_line:
                                            current_sink = info_line.split('Sink:')[1].strip()
                                        elif current_section and 'application.name' in info_line:
                                            app_name = info_line.split('=')[1].strip().strip('"')
                                        elif current_section and 'Sink Input #' in info_line and sink_input_id not in info_line:
                                            break
                                    
                                    # Move to stream_sink if not already there
                                    if sink_input_found and current_sink and 'stream_sink' not in current_sink:
                                        move_result = subprocess.run(
                                            ['pactl', 'move-sink-input', sink_input_id, 'stream_sink'],
                                            capture_output=True,
                                            timeout=2
                                        )
                                        if move_result.returncode == 0:
                                            logger.info(f"Routed sink input {sink_input_id} ({app_name or 'unknown'}) to stream_sink (was: {current_sink})")
                                except Exception as e:
                                    logger.debug(f"Error getting sink info for {sink_input_id}: {e}")
                                    # Fallback: just try to move it
                                    move_result = subprocess.run(
                                        ['pactl', 'move-sink-input', sink_input_id, 'stream_sink'],
                                        capture_output=True,
                                        timeout=2
                                    )
                                    if move_result.returncode == 0:
                                        logger.info(f"Routed sink input {sink_input_id} to stream_sink (fallback method)")
                    else:
                        # Log periodically if no sink inputs found
                        check_count += 1
                        if check_count % 30 == 0:  # Every 60 seconds
                            logger.debug("Audio routing monitor: No sink inputs found (this is normal if no audio is playing)")
                except Exception as e:
                    logger.debug(f"Error in audio routing monitor: {e}")
                time.sleep(2)  # Check every 2 seconds
        
        # Start audio routing thread
        audio_routing_thread = threading.Thread(target=route_audio_streams, daemon=True)
        audio_routing_thread.start()
        logger.info("Global audio routing monitor started")
    
    def run(self):
        """Run the main application."""
        logger.info("Starting Forever Stream application")
        
        # Ensure logs directory exists
        import os
        os.makedirs(Config.LOGS_DIR, exist_ok=True)
        
        # Start overlay server
        self.start_overlay_server()
        
        # Start FFmpeg streaming
        if self.ffmpeg_streamer:
            logger.info("Starting stream using FFmpeg...")
            if self.ffmpeg_streamer.start_stream():
                logger.info("FFmpeg stream started successfully")
                self.stream_start_time = datetime.now()
                self.next_restart_at = next_midnight_after(
                    datetime.now(ZoneInfo(Config.TIMEZONE)),
                    Config.TIMEZONE,
                )
                logger.info(
                    "Next stream restart scheduled at %s (%s)",
                    self.next_restart_at.isoformat(),
                    Config.TIMEZONE,
                )
                # Set stream start time in viewer tracker
                self.viewer_tracker.set_stream_start_time(self.stream_start_time)
            else:
                logger.error("Failed to start FFmpeg stream")
                raise RuntimeError("Failed to start FFmpeg stream")
        else:
            raise RuntimeError("FFmpeg streamer not initialized!")
        
        # Start status update loop
        status_thread = threading.Thread(target=self.status_update_loop, daemon=True)
        status_thread.start()
        
        restart_thread = threading.Thread(target=self.restart_watch_loop, daemon=True)
        restart_thread.start()
        
        # Start chat monitor
        self.start_chat_monitor()
        
        # Initial status update
        self.update_steam_status()
        
        logger.info("Forever Stream is running. Press Ctrl+C to stop.")
        
        # Wait 30 seconds after stream is running, then enable greetings
        time.sleep(30)
        self.viewer_tracker.enable_greetings()
        
        # Now start detecting and queuing viewers (after greetings are enabled)
        # Wait a moment for viewers to be detected, then capture initial viewers
        time.sleep(2)
        self.viewer_tracker.update_viewers()
        
        # Wait for shutdown signal
        try:
            while not shutdown_flag.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutdown signal received")
        
        # Cleanup
        self.cleanup()
    
    def cleanup(self):
        """Cleanup on shutdown."""
        # Stop greeting processor thread
        if hasattr(self, 'viewer_tracker'):
            self.viewer_tracker.stop_greeting_processor()
        logger.info("Cleaning up...")
        shutdown_flag.set()
        
        # Stop streaming
        try:
            if self.ffmpeg_streamer:
                self.ffmpeg_streamer.stop_stream()
                logger.info("FFmpeg stream stopped")
        except Exception as e:
            logger.error(f"Error stopping stream: {e}")
        
        logger.info("Cleanup complete")


def signal_handler(signum, frame):
    """Handle shutdown signals."""
    logger.info("Received shutdown signal")
    shutdown_flag.set()


def main():
    """Main entry point."""
    setup_logging()
    
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    app = ForeverStream()
    app.run()


if __name__ == '__main__':
    main()

