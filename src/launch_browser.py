"""Launch a browser to display the overlay on X11 display."""
import json
import subprocess
import time
import logging
import requests
import os
import threading
from .config import Config
from .cursor_hider import hide_cursor_now, start_cursor_hider

logger = logging.getLogger(__name__)

FIREFOX_PROFILE_DIR = '/tmp/firefox-profile'
FIREFOX_POLICIES_DIR = '/tmp/firefox-policies'


def _setup_firefox_profile():
    """Write Firefox profile prefs and enterprise policies to skip welcome dialogs."""
    os.makedirs(FIREFOX_PROFILE_DIR, exist_ok=True)
    user_js_path = os.path.join(FIREFOX_PROFILE_DIR, 'user.js')
    with open(user_js_path, 'w', encoding='utf-8') as f:
        f.write('// Suppress security warnings, welcome screens, and notifications\n')
        f.write('user_pref("browser.safebrowsing.malware.enabled", false);\n')
        f.write('user_pref("browser.safebrowsing.phishing.enabled", false);\n')
        f.write('user_pref("browser.safebrowsing.blockedURIs.enabled", false);\n')
        f.write('user_pref("browser.safebrowsing.downloads.enabled", false);\n')
        f.write('user_pref("browser.safebrowsing.downloads.remote.enabled", false);\n')
        f.write('user_pref("security.tls.insecure_fallback_hosts", "");\n')
        f.write('user_pref("browser.aboutConfig.showWarning", false);\n')
        f.write('user_pref("browser.shell.checkDefaultBrowser", false);\n')
        f.write('user_pref("browser.tabs.warnOnClose", false);\n')
        f.write('user_pref("browser.tabs.warnOnCloseOtherTabs", false);\n')
        f.write('user_pref("browser.warnOnQuit", false);\n')
        f.write('user_pref("security.warn_entering_weak", false);\n')
        f.write('user_pref("security.warn_entering_secure", false);\n')
        f.write('user_pref("security.warn_leaving_secure", false);\n')
        f.write('user_pref("security.warn_submit_insecure", false);\n')
        f.write('user_pref("security.warn_viewing_mixed", false);\n')
        f.write('user_pref("security.tls.version.min", 1);\n')
        f.write('user_pref("security.tls.version.max", 4);\n')
        # Skip first-run / welcome to Firefox modals (new in recent Firefox versions)
        f.write('user_pref("browser.aboutwelcome.enabled", false);\n')
        f.write('user_pref("trailhead.firstrun.didSeeAboutWelcome", true);\n')
        f.write('user_pref("termsofuse.acceptedVersion", 99);\n')
        f.write('user_pref("termsofuse.acceptedDate", "1767225600000");\n')
        f.write('user_pref("termsofuse.bypassNotification", true);\n')
        f.write('user_pref("datareporting.policy.firstRunURL", "");\n')
        f.write('user_pref("trailhead.firstrun.branches", "nofirstrun-empty");\n')
        f.write('user_pref("browser.startup.homepage_override.mstone", "ignore");\n')
        f.write('user_pref("browser.startup.homepage_override.buildID", "ignore");\n')
        f.write('user_pref("browser.laterrun.enabled", false);\n')
        f.write('user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);\n')
        # Enable autoplay for audio/video
        f.write('user_pref("media.autoplay.default", 0);\n')
        f.write('user_pref("media.autoplay.allow-muted", true);\n')
        f.write('user_pref("media.autoplay.blocking_policy", 0);\n')
        f.write('user_pref("media.autoplay.enabled.user-gestures-needed", false);\n')
        f.write('user_pref("dom.media.autoplay.blocking_policy", 0);\n')
        f.write('user_pref("media.volume_scale", "1.0");\n')
        f.write('user_pref("dom.timeout.enable_budget_timer_throttling", false);\n')
        f.write('user_pref("dom.min_background_timeout_value", 10);\n')
        f.write('user_pref("dom.min_tracking_background_timeout_value", 10);\n')
        f.write('user_pref("media.navigator.audio.fake_frequency", 44100);\n')

    # Skips the Terms of Use and first-run dialogs (Firefox 136+)
    policies = json.dumps({
        'policies': {
            'SkipTermsOfUse': True,
            'OverrideFirstRunPage': '',
            'OverridePostUpdatePage': '',
            'DisableTelemetry': True,
            'DontCheckDefaultBrowser': True,
            'NoDefaultBookmarks': True,
        }
    }, indent=2)
    os.makedirs(FIREFOX_POLICIES_DIR, exist_ok=True)
    for policy_dir in [
        FIREFOX_POLICIES_DIR,
        '/opt/firefox/distribution',
        '/usr/lib/firefox/distribution',
        '/etc/firefox/policies',
    ]:
        try:
            if os.path.isdir(os.path.dirname(policy_dir)):
                os.makedirs(policy_dir, exist_ok=True)
                with open(os.path.join(policy_dir, 'policies.json'), 'w', encoding='utf-8') as f:
                    f.write(policies)
        except OSError as exc:
            logger.debug('Could not write Firefox policies to %s: %s', policy_dir, exc)


def _xdotool_run(args, timeout=2):
    try:
        return subprocess.run(
            ['xdotool', *args],
            capture_output=True,
            timeout=timeout,
            text=True,
        )
    except Exception:
        return None


def _click_window_center(window_id):
    _xdotool_run(['windowactivate', window_id])
    time.sleep(0.2)
    _xdotool_run(['mousemove', '--window', window_id, '50%', '50%'])
    time.sleep(0.1)
    _xdotool_run(['click', '1'])


def _dismiss_firefox_dialogs(window_id):
    """Dismiss Firefox welcome modals, security banners, and similar overlays."""
    _xdotool_run(['windowactivate', window_id])
    time.sleep(0.5)

    # Search for named buttons/dialogs from recent Firefox versions
    search_terms = [
        'Continue',
        'Welcome to Firefox',
        "Don't show again",
        "Don't",
        'show again',
    ]
    for term in search_terms:
        result = _xdotool_run(['search', '--name', term])
        if result and result.returncode == 0 and result.stdout.strip():
            for bid in result.stdout.strip().split('\n'):
                _click_window_center(bid)
                logger.info('Dismissed Firefox dialog via search term "%s" (id %s)', term, bid)
                time.sleep(0.5)
                hide_cursor_now()
                return True

    # Welcome modal "Continue" button is centered on screen
    continue_positions = [
        (960, 530),
        (960, 500),
        (960, 560),
        (960, 480),
    ]
    for x_pos, y_pos in continue_positions:
        _xdotool_run(['windowactivate', window_id])
        _xdotool_run(['mousemove', '--window', window_id, str(x_pos), str(y_pos)])
        time.sleep(0.1)
        _xdotool_run(['click', '1'])
        time.sleep(0.4)
        logger.info('Clicked Firefox dialog at (%s, %s)', x_pos, y_pos)

    # Legacy security banner: "Don't show again" positions, then the close button
    for x_pos in (1750, 1800, 1850, 1700, 1900):
        _xdotool_run(['windowactivate', window_id])
        _xdotool_run(['mousemove', '--window', window_id, str(x_pos), '25'])
        time.sleep(0.1)
        _xdotool_run(['click', '1'])
        time.sleep(0.3)

    # Keyboard fallbacks: Enter confirms focused Continue, Escape closes dialogs
    _xdotool_run(['windowactivate', window_id])
    _xdotool_run(['key', 'Return'])
    time.sleep(0.3)
    _xdotool_run(['key', 'Escape'])
    time.sleep(0.3)
    hide_cursor_now()
    return False


def launch_overlay_browser():
    """Launch a browser in fullscreen mode to display the overlay."""
    # Use 127.0.0.1 instead of localhost (more reliable in containers)
    overlay_url = f"http://127.0.0.1:{Config.OVERLAY_SERVER_PORT}"
    
    # Wait for overlay server to be ready
    max_retries = 30
    retry_count = 0
    server_ready = False
    logger.info(f"Waiting for overlay server at {overlay_url}...")
    while retry_count < max_retries:
        try:
            response = requests.get(overlay_url, timeout=2)
            if response.status_code == 200:
                logger.info("Overlay server is ready and responding")
                server_ready = True
                # Verify we got HTML content
                if 'html' in response.text.lower()[:500]:
                    logger.info("Server returned HTML content - ready for browser")
                break
        except requests.exceptions.ConnectionError as e:
            if retry_count % 5 == 0:  # Log every 5 attempts
                logger.info(f"Server not ready yet (attempt {retry_count + 1}/{max_retries})...")
        except Exception as e:
            logger.debug(f"Error checking server: {e}")
        retry_count += 1
        time.sleep(1)
    
    if not server_ready:
        logger.error("Overlay server not ready after 30 seconds!")
        logger.error(f"Trying to connect to: {overlay_url}")
        logger.error("Browser may fail to load. Check overlay server logs.")
    else:
        logger.info(f"Server confirmed ready, launching browser to {overlay_url}")
    
    # Try different browsers in order of preference
    # Firefox is most reliable on ARM64, Chromium as fallback if available
    # Use --start-fullscreen and --window-size to ensure fullscreen
    # Add all necessary flags for headless operation in containers
    browsers = [
        ('firefox', ['-kiosk', '--new-instance', '--width=1920', '--height=1080', '--no-remote', '--disable-infobars', '--disable-notifications']),
        ('chromium', ['--no-sandbox', '--disable-dev-shm-usage', '--start-fullscreen', '--window-size=1920,1080', '--window-position=0,0', '--disable-infobars', '--noerrdialogs', '--disable-session-crashed-bubble', '--disable-restore-session-state', '--disable-background-networking', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-features=TranslateUI', '--disable-ipc-flooding-protection', '--disable-web-security', '--user-data-dir=/tmp/chromium', '--disable-gpu', '--disable-software-rasterizer', '--disable-extensions', '--disable-plugins', '--disable-default-apps', '--no-first-run', '--disable-sync', '--autoplay-policy=no-user-gesture-required']),
        ('chromium-browser', ['--no-sandbox', '--disable-dev-shm-usage', '--start-fullscreen', '--window-size=1920,1080', '--window-position=0,0', '--disable-infobars', '--noerrdialogs', '--disable-session-crashed-bubble', '--disable-restore-session-state', '--disable-background-networking', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-features=TranslateUI', '--disable-ipc-flooding-protection', '--disable-web-security', '--user-data-dir=/tmp/chromium', '--disable-gpu', '--disable-software-rasterizer', '--disable-extensions', '--disable-plugins', '--disable-default-apps', '--no-first-run', '--disable-sync', '--autoplay-policy=no-user-gesture-required']),
    ]
    
    for browser_name, args in browsers:
        try:
            # Check if browser exists - special handling for Firefox (manual install)
            browser_path = None
            if browser_name == 'firefox':
                # Check for manually installed Firefox first
                if os.path.exists('/opt/firefox/firefox'):
                    browser_path = '/opt/firefox/firefox'
                    logger.info(f"Found Firefox at /opt/firefox/firefox")
                elif os.path.exists('/usr/local/bin/firefox'):
                    browser_path = '/usr/local/bin/firefox'
                    logger.info(f"Found Firefox at /usr/local/bin/firefox")
                else:
                    # Fallback to which (but this might be snap wrapper)
                    result = subprocess.run(
                        ['which', browser_name],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE
                    )
                    if result.returncode == 0:
                        potential_path = result.stdout.decode().strip()
                        # Don't use snap wrapper
                        if 'snap' not in potential_path:
                            browser_path = potential_path
                            logger.info(f"Found Firefox at {browser_path}")
            else:
                # For other browsers, use which
                result = subprocess.run(
                    ['which', browser_name],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE
                )
                if result.returncode == 0:
                    browser_path = result.stdout.decode().strip()
                    logger.info(f"Found {browser_name} at {browser_path}")
            
            if browser_path:
                logger.info(f"Launching {browser_name} with overlay URL: {overlay_url}")
                
                # Create Firefox profile directory and user.js to suppress warnings (before building command)
                if browser_name == 'firefox':
                    _setup_firefox_profile()
                    args = args + ['-profile', FIREFOX_PROFILE_DIR]
                
                # Add additional flags to ensure page loads
                if browser_name in ['chromium-browser', 'chromium', 'google-chrome']:
                    # Chromium-specific flags - add sandbox and other required flags
                    additional_flags = ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu', '--disable-software-rasterizer', '--autoplay-policy=no-user-gesture-required']
                    args = args + additional_flags
                    # URL goes at the end for Chromium - use full URL
                    cmd = [browser_path] + args + [overlay_url]
                else:
                    # Firefox - URL goes at the end, use full path
                    cmd = [browser_path] + args + [overlay_url]
                
                logger.info(f"Browser command: {' '.join(cmd)}")  # Log full command
                
                # Set up environment with display
                env = os.environ.copy()
                env['DISPLAY'] = ':99'
                env['HOME'] = '/tmp'  # Use temp directory for browser data
                env['LIBGL_ALWAYS_SOFTWARE'] = '1'  # Use software rendering
                env['MESA_GL_VERSION_OVERRIDE'] = '3.3'  # Override GL version
                # Ensure PulseAudio is used for audio
                env['PULSE_RUNTIME_PATH'] = '/tmp/pulse-runtime'
                env['PULSE_STATE_PATH'] = '/tmp/pulse-state'
                if browser_name == 'firefox':
                    env['MOZ_POLICIES_FILEPATH'] = os.path.join(FIREFOX_POLICIES_DIR, 'policies.json')
                
                # Use DEVNULL for stdout, but keep stderr for error checking
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,  # Discard stdout
                    stderr=subprocess.PIPE,  # Keep stderr for error checking
                    env=env,
                    cwd='/tmp',  # Run from /tmp to avoid permission issues
                    start_new_session=True  # Start in new session to avoid signal issues
                )
                logger.info(f"{browser_name} launched (PID: {process.pid})")

                # Hide cursor immediately — banner dismissal clicks move it on-screen.
                start_cursor_hider()
                
                # Route browser audio to stream_sink for FFmpeg capture
                # Use a background thread to continuously monitor and route audio streams
                # This is needed because audio streams are created when audio actually plays
                def route_audio_streams():
                    """Continuously route all sink inputs to stream_sink."""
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
                                # Move all sink inputs to stream_sink
                                for line in result.stdout.split('\n'):
                                    if line.strip():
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
                                                for info_line in info_result.stdout.split('\n'):
                                                    if f'Sink Input #{sink_input_id}' in info_line:
                                                        current_section = True
                                                    elif current_section and 'Sink:' in info_line:
                                                        current_sink = info_line.split('Sink:')[1].strip()
                                                        break
                                                    elif current_section and 'Sink Input #' in info_line and sink_input_id not in info_line:
                                                        break
                                                
                                                # Move to stream_sink if not already there
                                                if current_sink and 'stream_sink' not in current_sink:
                                                    move_result = subprocess.run(
                                                        ['pactl', 'move-sink-input', sink_input_id, 'stream_sink'],
                                                        capture_output=True,
                                                        timeout=2
                                                    )
                                                    if move_result.returncode == 0:
                                                        logger.info(f"Routed sink input {sink_input_id} to stream_sink (was: {current_sink})")
                                            except Exception:
                                                # Fallback: just try to move it
                                                move_result = subprocess.run(
                                                    ['pactl', 'move-sink-input', sink_input_id, 'stream_sink'],
                                                    capture_output=True,
                                                    timeout=2
                                                )
                                                if move_result.returncode == 0:
                                                    logger.info(f"Routed sink input {sink_input_id} to stream_sink")
                        except Exception as e:
                            logger.debug(f"Error routing audio streams: {e}")
                        time.sleep(2)  # Check every 2 seconds
                
                # Start audio routing thread
                audio_routing_thread = threading.Thread(target=route_audio_streams, daemon=True)
                audio_routing_thread.start()
                logger.info("Started audio routing monitor thread - will route all audio streams to stream_sink")
                
                # Use xdotool to ensure window is fullscreen and positioned correctly
                try:
                    time.sleep(3)  # Wait for window to appear
                    # Find the browser window and make it fullscreen
                    result = subprocess.run(['xdotool', 'search', '--class', browser_name], 
                                          capture_output=True, timeout=5, text=True)
                    if result.returncode == 0 and result.stdout.strip():
                        window_id = result.stdout.strip().split('\n')[0]
                        # Move and resize window to fill screen
                        subprocess.run(['xdotool', 'windowmove', window_id, '0', '0'], timeout=2)
                        subprocess.run(['xdotool', 'windowsize', window_id, '1920', '1080'], timeout=2)
                        # Try F11 for fullscreen
                        subprocess.run(['xdotool', 'windowactivate', window_id, 'key', 'F11'], 
                                     timeout=2, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
                        logger.info(f"Set browser window {window_id} to fullscreen")
                        
                        # For Firefox, dismiss welcome modals and security banners
                        if browser_name == 'firefox':
                            time.sleep(4)
                            try:
                                _dismiss_firefox_dialogs(window_id)
                                # Retry after a moment in case the welcome modal loads late
                                time.sleep(3)
                                _dismiss_firefox_dialogs(window_id)
                            except Exception as e:
                                logger.debug(f"Could not dismiss Firefox dialogs automatically: {e}")
                                hide_cursor_now()
                    else:
                        logger.warning("Could not find browser window for fullscreen")
                except Exception as e:
                    logger.debug(f"xdotool fullscreen attempt failed (this is okay): {e}")
                
                # Wait and verify browser loaded the page
                time.sleep(6)  # Give browser more time to fully load
                
                # Check if process is still running after a short wait
                time.sleep(2)
                if process.poll() is not None:
                    # Process exited, try to read stderr
                    stderr = ''
                    try:
                        if process.stderr:
                            stderr_bytes = process.stderr.read()
                            stderr = stderr_bytes.decode('utf-8', errors='ignore') if stderr_bytes else ''
                    except:
                        pass
                    logger.error(f"Browser process exited immediately (code: {process.returncode})")
                    if stderr:
                        logger.error(f"Browser stderr: {stderr[:2000]}")
                    else:
                        logger.error("No stderr output from browser")
                    continue  # Try next browser
                
                logger.info(f"{browser_name} is running and should have loaded the overlay")
                return process
        except Exception as e:
            logger.debug(f"Failed to launch {browser_name}: {e}")
            continue
    
    logger.error("No suitable browser found. Please install chromium-browser, chromium, google-chrome, or firefox")
    return None


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    launch_overlay_browser()
    # Keep script running
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Browser launcher stopped")

