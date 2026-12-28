"""Midnight restart, Discord moderation delay, and browser setup, without any network or programs."""
import asyncio
import io
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_data = tempfile.TemporaryDirectory()
os.environ.setdefault("OVERLAY_DATA_DIR", _data.name)

from src import chat_monitor, ffmpeg_streamer, launch_browser, main

CHICAGO = ZoneInfo("America/Chicago")


class MidnightRestartTests(unittest.TestCase):
    def test_next_midnight(self):
        for moment, expected in (
            (datetime(2026, 1, 5, 13, 0), "2026-01-06T00:00:00-06:00"),
            (datetime(2026, 1, 5, 0, 0), "2026-01-06T00:00:00-06:00"),
            (datetime(2026, 3, 8, 1, 0), "2026-03-09T00:00:00-05:00"),  # clocks go forward that night
            (datetime(2026, 11, 1, 1, 0), "2026-11-02T00:00:00-06:00"),  # clocks go back
            (datetime(2026, 1, 6, 5, 59, tzinfo=ZoneInfo("UTC")), "2026-01-06T00:00:00-06:00"),
        ):
            self.assertEqual(main.next_midnight_after(moment, "America/Chicago").isoformat(), expected)

    def test_restarts_once_after_midnight(self):
        app = main.ForeverStream.__new__(main.ForeverStream)
        app.ffmpeg_streamer = MagicMock()
        app.next_restart_at = None
        self.assertFalse(app.check_restart_needed())
        app.next_restart_at = datetime(2026, 1, 1, tzinfo=CHICAGO)
        self.assertTrue(app.check_restart_needed())
        self.assertFalse(app.check_restart_needed())
        app.ffmpeg_streamer.restart_stream.assert_called_once()


class ModerationDelayTests(unittest.TestCase):
    def forwarded(self, raw_line=None, delay=0.05):
        """Send three chat messages, then a raw line from Twitch, and return what reaches Discord."""
        sent = []

        async def run():
            bot = chat_monitor.ChatBot.__new__(chat_monitor.ChatBot)
            bot.message_handler = lambda user, text: sent.append((user, text))
            bot._pending_tasks, bot._pending_by_user, bot._send_delay = {}, {}, delay
            for msg_id, user, text in (("1", "Ann", "a"), ("2", "Ann", "b"), ("3", "Bob", "c")):
                bot._schedule_discord_forward(msg_id, user, text)
            await asyncio.sleep(0)
            if raw_line:
                await bot.event_raw_data(raw_line)
            await asyncio.sleep(delay * 4)
            self.assertEqual((bot._pending_tasks, bot._pending_by_user), ({}, {}))

        asyncio.run(run())
        return sorted(sent)

    def test_messages_are_forwarded_after_the_delay(self):
        self.assertEqual(self.forwarded(), [("Ann", "a"), ("Ann", "b"), ("Bob", "c")])
        self.assertEqual(self.forwarded(delay=0), [("Ann", "a"), ("Ann", "b"), ("Bob", "c")])

    def test_moderated_messages_are_not_forwarded(self):
        prefix = ":tmi.twitch.tv"
        self.assertEqual(
            self.forwarded(f"@login=ann;target-msg-id=1 {prefix} CLEARMSG #channel :a\r\n"), [("Ann", "b"), ("Bob", "c")]
        )
        self.assertEqual(self.forwarded(f"@ban-duration=60 {prefix} CLEARCHAT #channel :ann\r\n"), [("Bob", "c")])
        self.assertEqual(self.forwarded(f"{prefix} CLEARCHAT #channel\r\n"), [])


class BrowserSetupTests(unittest.TestCase):
    def test_dialogs_are_clicked_away(self):
        calls = []

        def run(args, **kwargs):
            if kwargs.get("capture_output") and ("stdout" in kwargs or "stderr" in kwargs):
                raise ValueError("stdout and stderr arguments may not be used with capture_output.")
            calls.append(args[1:])
            return subprocess.CompletedProcess(args, 1, "", "")

        with patch("subprocess.run", run), patch.object(launch_browser.time, "sleep"):
            launch_browser._dismiss_firefox_dialogs("42")
        self.assertIn(["mousemove", "--window", "42", "960", "530"], calls)
        self.assertIn(["mousemove", "--window", "42", "1900", "25"], calls)
        self.assertIn(["key", "Escape"], calls)
        self.assertEqual(calls[-1], ["mousemove", "--screen", "0", "3000", "3000"])

    def test_stream_command(self):
        """The cursor is left out, frames are constant, and the fast converter is used when FFmpeg has it."""
        for has_zscale, video_filter in ((True, "zscale=m=709:r=limited,format=yuv420p"), (False, "scale=1920:1080,format=yuv420p")):
            streamer = ffmpeg_streamer.FFmpegStreamer.__new__(ffmpeg_streamer.FFmpegStreamer)
            streamer.process, streamer.rtmp_url = None, "rtmp://127.0.0.1/none"
            started = MagicMock()
            started.stdout.readline.return_value = ""
            started.poll.return_value = None
            with patch.object(ffmpeg_streamer.subprocess, "Popen", return_value=started) as popen, patch.object(
                ffmpeg_streamer.subprocess, "run", return_value=SimpleNamespace(returncode=1, stdout="", stderr="")
            ), patch.object(streamer, "_has_zscale", return_value=has_zscale), patch.object(ffmpeg_streamer.time, "sleep"):
                streamer.start_stream()
            command = popen.call_args.args[0]
            self.assertLess(command.index("-draw_mouse"), command.index("-i"))
            self.assertEqual(command[command.index("-vf") + 1], video_filter)
            self.assertEqual(command[command.index("-vsync") + 1], "cfr")


class StreamKeyLoggingTests(unittest.TestCase):
    def test_stream_key_never_reaches_console_or_file(self):
        key = "live_123_secret"
        root = logging.getLogger()
        saved, cwd = (root.handlers[:], root.level), os.getcwd()
        console = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(main.Config, "TWITCH_RTMP_KEY", key):
            os.mkdir(os.path.join(folder, "logs"))
            root.handlers = []
            try:
                os.chdir(folder)
                with patch("sys.stderr", console):
                    main.setup_logging()
                log = logging.getLogger("src.ffmpeg_streamer")
                log.info(f"Starting FFmpeg stream to rtmp://live.twitch.tv/app/{key}")
                log.info("FFmpeg: Output #0, flv, to '%s'", f"rtmp://live.twitch.tv/app/{key}")
                try:
                    raise RuntimeError(f"bad url {key}")
                except RuntimeError:
                    log.exception("Failed")
                with open("logs/app.log") as file:
                    written = file.read()
            finally:
                os.chdir(cwd)
                for handler in root.handlers:
                    handler.close()
                root.handlers, root.level = saved[0], saved[1]
        for output in (console.getvalue(), written):
            self.assertNotIn(key, output)
            self.assertEqual(output.count("[stream key hidden]"), 3)
            self.assertIn("src.ffmpeg_streamer - INFO - Starting FFmpeg stream to rtmp://live.twitch.tv/app/[stream key hidden]", output)


if __name__ == "__main__":
    unittest.main()
