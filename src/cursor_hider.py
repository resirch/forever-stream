"""Hide the X11 mouse cursor from the stream capture."""
import logging
import subprocess
import threading
import time

logger = logging.getLogger(__name__)

# Well beyond the 1920x1080 capture area.
CURSOR_X = 3000
CURSOR_Y = 3000

_hider_started = False


def hide_cursor_now():
    """Move the cursor off the visible framebuffer."""
    try:
        subprocess.run(
            ['xdotool', 'mousemove', '--screen', '0', str(CURSOR_X), str(CURSOR_Y)],
            timeout=1,
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
    except Exception:
        pass


def _keep_cursor_hidden():
    while True:
        time.sleep(0.25)
        hide_cursor_now()


def _start_unclutter():
    try:
        subprocess.run(
            ['pkill', '-f', 'unclutter'],
            timeout=1,
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        time.sleep(0.2)
        proc = subprocess.Popen(
            ['unclutter', '-idle', '0.01', '-root', '-noevents'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.3)
        if proc.poll() is None:
            logger.info('Started unclutter cursor hider')
    except Exception as exc:
        logger.debug('Could not start unclutter: %s', exc)


def start_cursor_hider():
    """Start persistent cursor hiding. Safe to call multiple times."""
    global _hider_started
    if _hider_started:
        hide_cursor_now()
        return

    _hider_started = True
    hide_cursor_now()
    _start_unclutter()

    thread = threading.Thread(target=_keep_cursor_hidden, daemon=True, name='cursor-hider')
    thread.start()
    logger.info('Started background cursor hider thread')
