"""FFmpeg-based streaming solution (alternative to OBS WebSocket for ARM64)."""
import os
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
    
    def _has_zscale(self):
        """Check if FFmpeg has libzimg's zscale filter (much faster than swscale on ARM64)."""
        try:
            result = subprocess.run(
                ['ffmpeg', '-hide_banner', '-filters'],
                capture_output=True,
                text=True,
                timeout=3
            )
            return result.returncode == 0 and ' zscale ' in result.stdout
        except Exception:
            return False

    def start_stream(self):
        """Start streaming using FFmpeg."""
        if self.is_streaming():
            logger.warning("Stream is already running")
            return False
        
        if not self.rtmp_url:
            logger.error("RTMP URL not configured, cannot start stream")
            return False
        
        # Check if PulseAudio is available for audio capture
        audio_available = False
        try:
            # Try to list PulseAudio sources to check if it's running
            result = subprocess.run(
                ['pactl', 'list', 'short', 'sources'],
                capture_output=True,
                timeout=2
            )
            if result.returncode == 0 and result.stdout:
                audio_available = True
                logger.info("PulseAudio detected - audio capture enabled")
        except Exception as e:
            logger.debug(f"PulseAudio check failed: {e}")
        
        # FFmpeg command to stream the X11 display (which shows the overlay)
        # This captures the Xvfb display and streams it to Twitch
        # Use -video_size to specify the exact capture area
        ffmpeg_cmd = [
            'ffmpeg',
            '-thread_queue_size', '512',
            '-f', 'x11grab',  # Capture X11 display
            '-draw_mouse', '0',  # Never capture X11 cursor
            '-video_size', '1920x1080',  # Video size to capture
            '-framerate', '30',  # Frame rate
            '-i', ':99.0+0,0',  # Display :99 at position 0,0 (top-left corner)
        ]
        
        # Add audio input if PulseAudio is available
        if audio_available:
            # Try to capture from stream_sink monitor (created in start.sh)
            # This captures all audio routed to the null sink
            monitor_source = 'default'
            try:
                monitor_result = subprocess.run(
                    ['pactl', 'list', 'short', 'sources'],
                    capture_output=True,
                    text=True,
                    timeout=2
                )
                if monitor_result.returncode == 0:
                    # Look for stream_sink.monitor first (our null sink)
                    found = None
                    for line in monitor_result.stdout.split('\n'):
                        if 'stream_sink.monitor' in line:
                            found = line.split()[1]
                            break
                    
                    if found:
                        monitor_source = found
                        logger.info(f"Using PulseAudio monitor source: {monitor_source}")
                    else:
                        # Fallback: try to find monitor of default sink
                        result = subprocess.run(
                            ['pactl', 'get-default-sink'],
                            capture_output=True,
                            text=True,
                            timeout=2
                        )
                        if result.returncode == 0:
                            default_sink = result.stdout.strip()
                            for line in monitor_result.stdout.split('\n'):
                                if default_sink in line and 'monitor' in line:
                                    monitor_source = line.split()[1]
                                    logger.info(f"Using PulseAudio monitor source: {monitor_source}")
                                    break
                            else:
                                logger.info("Using PulseAudio default source")
                        else:
                            logger.info("Using PulseAudio default source (fallback)")
            except Exception as e:
                logger.warning(f"Could not detect PulseAudio monitor, using default: {e}")

            ffmpeg_cmd.extend([
                '-thread_queue_size', '512',
                '-f', 'pulse',
                '-i', monitor_source,
            ])
        
        # Video encoding settings.
        # On ARM64, swscale's bgr0 -> yuv420p conversion is single-threaded and caps
        # around ~21fps at 1080p. libzimg's zscale hits full 30fps cleanly.
        vf = 'zscale=m=709:r=limited,format=yuv420p' if self._has_zscale() else 'scale=1920:1080,format=yuv420p'
        ffmpeg_cmd.extend([
            '-vf', vf,
            '-c:v', 'libx264',  # Video codec
            '-preset', 'veryfast',  # Encoding preset
            '-tune', 'zerolatency',  # Low latency tuning
            '-b:v', '2500k',  # Video bitrate
            '-maxrate', '2500k',  # Max bitrate
            '-bufsize', '5000k',  # 2x maxrate buffer (matches 2s GOP for Twitch)
            '-g', '60',  # GOP size (keyframe interval, 2s at 30fps)
            '-r', '30',  # Constant 30fps output
            '-vsync', 'cfr',
            '-color_primaries', 'bt709',
            '-color_trc', 'bt709',
            '-colorspace', 'bt709',
        ])
        
        # Audio encoding settings (if audio is available)
        if audio_available:
            ffmpeg_cmd.extend([
                '-c:a', 'aac',  # Audio codec
                '-b:a', '128k',  # Audio bitrate
                '-ar', '44100',  # Sample rate
                '-ac', '2',  # Stereo
            ])
            logger.info("Streaming with video and audio")
        else:
            logger.info("Streaming video-only (PulseAudio not available)")
        
        # Output format
        ffmpeg_cmd.extend([
            '-f', 'flv',  # Output format
            self.rtmp_url
        ])
        
        # PulseAudio's module-null-sink monitor defaults to a 2000ms buffer when idle,
        # which makes FFmpeg stall for ~2s waiting for audio chunks and then burst-catch up.
        ffmpeg_env = os.environ.copy()
        ffmpeg_env.setdefault('PULSE_LATENCY_MSEC', '30')

        try:
            logger.info(f"Starting FFmpeg stream to {self.rtmp_url}")
            logger.info(f"FFmpeg command: {' '.join(ffmpeg_cmd)}")
            self.process = subprocess.Popen(
                ffmpeg_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,  # Combine stderr with stdout
                stdin=subprocess.PIPE,
                env=ffmpeg_env,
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
                            if any(keyword in line.lower() for keyword in ['error', 'failed', 'connection', 'rtmp', 'streaming', 'blocking']):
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
                self.process.stdin.write('q\n')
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
        """Restart the stream (scheduled daily at midnight in the configured timezone)."""
        logger.info("Restarting stream (scheduled midnight)")
        self.stop_stream()
        time.sleep(5)  # Wait a bit before restarting
        return self.start_stream()
    
    def get_stream_status(self):
        """Get current stream status."""
        return {
            'streaming': self.is_streaming(),
            'rtmp_url_configured': self.rtmp_url is not None
        }

