"""Park the X11 mouse cursor away from the overlay. FFmpeg never draws it (-draw_mouse 0)."""
import subprocess

# Well beyond the 1920x1080 capture area.
CURSOR_X = 3000
CURSOR_Y = 3000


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
