"""FFmpeg-based streaming solution (alternative to OBS WebSocket for ARM64)."""
import subprocess
import logging
import time
import threading
from .config import Config

logger = logging.getLogger(__name__)


class FFmpegStreamer:
    """Handle streaming using FFmpeg directly (no OBS WebSocket needed)."""
    
    def __init__(self):
        self.process = None
        self.overlay_url = f"http://{Config.OVERLAY_SERVER_HOST}:{Config.OVERLAY_SERVER_PORT}"
        self.rtmp_url = None
        self._setup_rtmp_url()
        
    def _setup_rtmp_url(self):
        """Setup RTMP URL for Twitch."""
        rtmp_key = Config.TWITCH_RTMP_KEY
        if not rtmp_key:
            logger.warning("Twitch RTMP key not configured")
            return
        
        # Twitch RTMP URL format: rtmp://live.twitch.tv/app/{stream_key}
        self.rtmp_url = f"rtmp://live.twitch.tv/app/{rtmp_key}"
        logger.info("RTMP URL configured for Twitch")
    
    def is_streaming(self):
        """Check if currently streaming."""
        return self.process is not None and self.process.poll() is None
    
    def start_stream(self):
        """Start streaming using FFmpeg."""
        if self.is_streaming():
            logger.warning("Stream is already running")
            return False
        
        if not self.rtmp_url:
            logger.error("RTMP URL not configured, cannot start stream")
            return False
        
        # FFmpeg command to stream the X11 display (which shows the overlay)
        # This captures the Xvfb display and streams it to Twitch
        # Start with video-only (audio is optional and often not available in containers)
        # Use -video_size to specify the exact capture area
        ffmpeg_cmd = [
            'ffmpeg',
            '-f', 'x11grab',  # Capture X11 display
            '-video_size', '1920x1080',  # Video size to capture
            '-framerate', '30',  # Frame rate
            '-i', ':99.0+0,0',  # Display :99 at position 0,0 (top-left corner)
            '-c:v', 'libx264',  # Video codec
            '-preset', 'veryfast',  # Encoding preset
            '-tune', 'zerolatency',  # Low latency tuning
            '-b:v', '2500k',  # Video bitrate
            '-maxrate', '2500k',  # Max bitrate
            '-bufsize', '2500k',  # Buffer size
            '-g', '60',  # GOP size (keyframe interval)
            '-pix_fmt', 'yuv420p',  # Pixel format for compatibility
            '-vf', 'scale=1920:1080',  # Ensure output is exactly 1920x1080
            '-f', 'flv',  # Output format
            self.rtmp_url
        ]
        
        # Skip audio in containers - PulseAudio is often not available/running
        # Video-only streaming works fine for this use case
        logger.info("Streaming video-only (audio not available in container)")
        
        try:
            logger.info(f"Starting FFmpeg stream to {self.rtmp_url}")
            logger.info(f"FFmpeg command: {' '.join(ffmpeg_cmd)}")
            self.process = subprocess.Popen(
                ffmpeg_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,  # Combine stderr with stdout
                stdin=subprocess.PIPE,
                universal_newlines=True,
                bufsize=1
            )
            logger.info(f"FFmpeg stream started (PID: {self.process.pid})")
            
            # Start a thread to monitor FFmpeg output
            def monitor_ffmpeg():
                try:
                    for line in iter(self.process.stdout.readline, ''):
                        if line:
                            line = line.strip()
                            # Log important FFmpeg messages
                            if any(keyword in line.lower() for keyword in ['error', 'failed', 'connection', 'rtmp', 'streaming']):
                                logger.info(f"FFmpeg: {line}")
                            # Log first few lines to see startup
                            elif 'ffmpeg version' in line or 'configuration:' in line or 'libav' in line:
                                logger.debug(f"FFmpeg: {line}")
                except Exception as e:
                    logger.error(f"Error monitoring FFmpeg output: {e}")
            
            monitor_thread = threading.Thread(target=monitor_ffmpeg, daemon=True)
            monitor_thread.start()
            
            # Wait a moment and check if process is still running
            time.sleep(3)
            if self.process.poll() is not None:
                # Process exited, get error
                logger.error(f"FFmpeg process exited with code {self.process.returncode}")
                return False
            
            logger.info("FFmpeg stream is running and connected")
            return True
        except Exception as e:
            logger.error(f"Failed to start FFmpeg stream: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False
    
    def stop_stream(self):
        """Stop streaming."""
        if not self.is_streaming():
            logger.warning("Stream is not running")
            return False
        
        try:
            logger.info("Stopping FFmpeg stream...")
            # Send 'q' to FFmpeg to quit gracefully
            if self.process.stdin:
                self.process.stdin.write(b'q\n')
                self.process.stdin.flush()
            
            # Wait for process to terminate (with timeout)
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                logger.warning("FFmpeg did not stop gracefully, forcing termination")
                self.process.kill()
                self.process.wait()
            
            logger.info("FFmpeg stream stopped")
            self.process = None
            return True
        except Exception as e:
            logger.error(f"Error stopping FFmpeg stream: {e}")
            if self.process:
                try:
                    self.process.kill()
                except:
                    pass
                self.process = None
            return False
    
    def restart_stream(self):
        """Restart the stream (for 24-hour cycle)."""
        logger.info("Restarting stream (24-hour cycle)")
        self.stop_stream()
        time.sleep(5)  # Wait a bit before restarting
        return self.start_stream()
    
    def get_stream_status(self):
        """Get current stream status."""
        return {
            'streaming': self.is_streaming(),
            'rtmp_url_configured': self.rtmp_url is not None
        }

