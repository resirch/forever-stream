"""Viewer tracking system for detecting joins and logging."""
import os
import logging
import threading
import time
import subprocess
from datetime import datetime, timedelta
from typing import List, Set, Dict, Optional
from queue import Queue, Empty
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
        
        # Greeting queue system
        self.greeting_queue: Queue = Queue()
        self.greeting_delay = 10  # 10 seconds between greetings
        self.greeting_processor_thread: Optional[threading.Thread] = None
        self.greeting_processor_running = False
        self.greeting_lock = threading.Lock()
        self.greetings_enabled = False  # Greetings disabled until stream is fully running
        
        # Exempt usernames (case-insensitive)
        self.exempt_usernames = {
            'justinfan12345',
            'streamelements',
            'streamlabs',
            'nightbot',
            'moobot'
        }
        
        # Ensure logs directory exists
        os.makedirs(Config.LOGS_DIR, exist_ok=True)
        
        # Sound file path
        self.sound_file = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'assets',
            'sound.mp3'
        )
        
        # Start greeting processor thread
        self.start_greeting_processor()
        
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
    
    def play_greeting_sound(self):
        """Play the greeting sound file through system audio (for stream capture)."""
        logger.info(f"Attempting to play greeting sound from: {self.sound_file}")
        if not os.path.exists(self.sound_file):
            logger.warning(f"Sound file not found: {self.sound_file}")
            return
        logger.info("Sound file exists, proceeding with playback")
        
        # Approach: Convert MP3 to WAV and use paplay (which works better with PulseAudio)
        # This avoids the PulseAudio permission issues with ffmpeg direct output
        try:
            import tempfile
            wav_file = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            wav_file.close()
            
            # Convert MP3 to WAV using ffmpeg (this works fine, no PulseAudio needed)
            logger.debug("Converting MP3 to WAV...")
            convert_result = subprocess.run(
                [
                    'ffmpeg',
                    '-i', self.sound_file,
                    '-af', 'volume=0.2',  # 20% volume to match overlay
                    '-y',  # Overwrite output file
                    wav_file.name
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5
            )
            
            if convert_result.returncode != 0:
                logger.warning("Failed to convert MP3 to WAV")
                try:
                    os.unlink(wav_file.name)
                except:
                    pass
                return
            
            # Set up PulseAudio environment
            env = os.environ.copy()
            env['PULSE_RUNTIME_PATH'] = '/tmp/pulse-runtime'
            env['PULSE_STATE_PATH'] = '/tmp/pulse-state'
            pulse_socket = '/tmp/pulse-runtime/native'
            if os.path.exists(pulse_socket):
                env['PULSE_SERVER'] = f'unix:{pulse_socket}'
            
            # Ensure PulseAudio is running and stream_sink exists
            try:
                # Check if PulseAudio is running
                check_result = subprocess.run(
                    ['pulseaudio', '--check'],
                    env=env,
                    capture_output=True,
                    timeout=2
                )
                if check_result.returncode != 0:
                    logger.info("Starting PulseAudio...")
                    subprocess.Popen(
                        ['pulseaudio', '--start', '--system=false', '--disallow-exit', '--exit-idle-time=-1', '--log-target=syslog'],
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    time.sleep(2)
                
                # Ensure stream_sink exists
                sinks_result = subprocess.run(
                    ['pactl', 'list', 'short', 'sinks'],
                    env=env,
                    capture_output=True,
                    timeout=2
                )
                if b'stream_sink' not in sinks_result.stdout:
                    logger.info("Creating stream_sink...")
                    subprocess.run(
                        ['pactl', 'load-module', 'module-null-sink', 'sink_name=stream_sink', 'sink_properties=device.description="Stream_Sink"'],
                        env=env,
                        capture_output=True,
                        timeout=2
                    )
                    subprocess.run(
                        ['pactl', 'set-default-sink', 'stream_sink'],
                        env=env,
                        capture_output=True,
                        timeout=2
                    )
                    time.sleep(0.5)
            except Exception as e:
                logger.warning(f"Could not ensure PulseAudio/stream_sink: {e}")
            
            # Play WAV with paplay to stream_sink
            logger.info("Playing WAV with paplay to stream_sink...")
            process = subprocess.Popen(
                ['paplay', '--device=stream_sink', wav_file.name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env
            )
            
            # Check if it started successfully
            time.sleep(0.3)
            if process.poll() is not None:
                stderr_output = ""
                try:
                    if process.stderr:
                        stderr_output = process.stderr.read().decode()
                except:
                    pass
                logger.warning(f"paplay exited early: {stderr_output[:200]}")
                try:
                    os.unlink(wav_file.name)
                except:
                    pass
            else:
                logger.info("Greeting sound playing through system audio (paplay -> stream_sink)")
                # Clean up WAV file after sound finishes playing (sound is ~2 seconds)
                def cleanup():
                    time.sleep(5)  # Wait for sound to finish + buffer
                    try:
                        os.unlink(wav_file.name)
                    except:
                        pass
                threading.Thread(target=cleanup, daemon=True).start()
                
        except FileNotFoundError as e:
            logger.warning(f"Required tool not found (ffmpeg/paplay): {e}")
        except Exception as e:
            logger.error(f"Error playing greeting sound: {e}")
            import traceback
            logger.error(traceback.format_exc())
    
    def start_greeting_processor(self):
        """Start the greeting processor thread."""
        if self.greeting_processor_thread is None or not self.greeting_processor_thread.is_alive():
            self.greeting_processor_running = True
            self.greeting_processor_thread = threading.Thread(
                target=self._process_greeting_queue,
                daemon=True,
                name="GreetingProcessor"
            )
            self.greeting_processor_thread.start()
            logger.info("Greeting processor thread started")
    
    def stop_greeting_processor(self):
        """Stop the greeting processor thread."""
        self.greeting_processor_running = False
        # Add a None sentinel to wake up the queue
        self.greeting_queue.put(None)
        if self.greeting_processor_thread and self.greeting_processor_thread.is_alive():
            self.greeting_processor_thread.join(timeout=2)
            logger.info("Greeting processor thread stopped")
    
    def _process_greeting_queue(self):
        """Process the greeting queue with delays."""
        logger.info("Greeting queue processor started (waiting for greetings to be enabled)")
        while self.greeting_processor_running:
            try:
                # Wait until greetings are enabled
                with self.greeting_lock:
                    greetings_enabled = self.greetings_enabled
                if not greetings_enabled:
                    time.sleep(0.5)  # Check every 0.5 seconds
                    continue
                
                # Get next greeting from queue (blocks until available or timeout)
                try:
                    greeting_data = self.greeting_queue.get(timeout=1)
                except Empty:
                    # Queue is empty, continue loop to check if still running
                    continue
                
                # Check for shutdown sentinel
                if greeting_data is None:
                    continue
                
                username = greeting_data.get('username')
                profile_picture = greeting_data.get('profile_picture')
                
                if username:
                    # Send greeting notification (triggers overlay sound)
                    logger.info(f"Processing greeting for {username}")
                    notify_viewer_join(username, profile_picture)
                    
                    # Play sound through system audio (for stream capture)
                    self.play_greeting_sound()
                
                # Mark task as done
                self.greeting_queue.task_done()
                
                # Wait 10 seconds before processing next greeting (unless shutting down)
                if self.greeting_processor_running:
                    time.sleep(self.greeting_delay)
                    
            except Exception as e:
                logger.error(f"Error in greeting queue processor: {e}")
                time.sleep(1)  # Brief pause before retrying
    
    def enable_greetings(self):
        """Enable greeting processing after stream is fully running."""
        with self.greeting_lock:
            self.greetings_enabled = True
        logger.info("Greetings enabled - queue processor will now process greetings")
    
    def set_stream_start_time(self, start_time: datetime):
        """Set the stream start time (kept for compatibility, but cooldown is removed)."""
        # This method is kept for compatibility but no longer enforces a cooldown
        logger.info(f"Stream start time set: {start_time} (greetings will be enabled after stream is running)")
    
    def update_viewers(self):
        """Update viewer list and detect new joins."""
        try:
            # Get current viewers from Twitch
            new_viewers = set(self.twitch_client.get_viewers())
            
            # Detect new viewers (viewers in new_viewers but not in current_viewers)
            new_joins = new_viewers - self.current_viewers
            
            # Log and queue greetings for new viewers
            for username in new_joins:
                username_lower = username.lower() if username else ""
                
                # Ignore anonymous viewers, broadcaster, and exempt usernames
                if (username and 
                    username_lower not in self.exempt_usernames and 
                    username_lower != Config.TWITCH_CHANNEL_NAME.lower()):
                    
                    logger.info(f"New viewer joined: {username}")
                    self.log_viewer(username)
                    
                    # Fetch profile picture
                    profile_picture = self.twitch_client.get_user_profile_picture(username)
                    
                    # Add to recent viewers list
                    self.recent_viewers.insert(0, {
                        'username': username,
                        'timestamp': datetime.now().strftime("%H:%M:%S")
                    })
                    
                    # Keep only the most recent viewers
                    if len(self.recent_viewers) > self.max_recent:
                        self.recent_viewers = self.recent_viewers[:self.max_recent]
                    
                    # Queue greeting only if greetings are enabled
                    # (will be processed with 10 second delay between each)
                    with self.greeting_lock:
                        can_queue = self.greetings_enabled
                    
                    if can_queue:
                        self.greeting_queue.put({
                            'username': username,
                            'profile_picture': profile_picture
                        })
                        logger.info(f"Queued greeting for {username} (queue size: {self.greeting_queue.qsize()})")
                    else:
                        logger.debug(f"Viewer {username} joined but greetings not yet enabled - skipping queue")
            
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
