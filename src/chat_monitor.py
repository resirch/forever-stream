"""Twitch chat monitoring for commands."""
import asyncio
import logging
import time
from twitchio.ext import commands
from .config import Config

logger = logging.getLogger(__name__)


def _parse_irc_line(raw_line: str):
    """Parse a raw IRC line into (tags, command, params, trailing).

    Handles the IRCv3 tag prefix Twitch sends (e.g. ``@tag=val;tag2=val2 ...``)
    as well as the normal ``:prefix COMMAND params :trailing`` form.
    """
    tags = {}
    line = raw_line.strip()
    if not line:
        return tags, '', [], ''

    if line.startswith('@'):
        tag_part, _, line = line.partition(' ')
        for pair in tag_part[1:].split(';'):
            if not pair:
                continue
            key, _, value = pair.partition('=')
            tags[key] = value

    if line.startswith(':'):
        _, _, line = line.partition(' ')

    if ' :' in line:
        head, _, trailing = line.partition(' :')
    else:
        head, trailing = line, ''

    parts = head.split(' ') if head else []
    command = parts[0] if parts else ''
    params = parts[1:]
    return tags, command, params, trailing


class ChatBot(commands.Bot):
    """Twitch chat bot for monitoring commands."""

    def __init__(self, command_handler, message_handler=None):
        token = Config.TWITCH_ACCESS_TOKEN
        if not token.startswith('oauth:'):
            token = f'oauth:{token}'

        super().__init__(
            token=token,
            prefix='!',
            initial_channels=[Config.TWITCH_CHANNEL_NAME]
        )
        self.command_handler = command_handler
        self.message_handler = message_handler

        # Buffered Discord forwards keyed by Twitch message id so they can be
        # cancelled if the message or the user is moderated before the delay
        # elapses.
        self._pending_tasks: dict[str, asyncio.Task] = {}
        self._pending_by_user: dict[str, set[str]] = {}
        self._send_delay = max(0.0, float(Config.DISCORD_CHAT_DELAY))

    async def event_ready(self):
        """Called when the bot is ready."""
        logger.info(f'Logged in as | {self.nick}')
        logger.info(f'User id is | {self.user_id}')

    async def event_message(self, message):
        """Handle incoming messages."""
        # Ignore messages from the bot itself
        if message.echo:
            return

        if self.message_handler:
            try:
                username = message.author.name if message.author else "Unknown"
                message_content = message.content
                tags = getattr(message, 'tags', None) or {}
                msg_id = tags.get('id') if isinstance(tags, dict) else None
                logger.debug(
                    f"Processing chat message from {username} "
                    f"(id={msg_id}): {message_content}"
                )
                self._schedule_discord_forward(msg_id, username, message_content)
            except Exception as e:
                logger.error(f"Error scheduling Discord forward: {e}", exc_info=True)

        # Handle commands (!ping etc.) immediately; they are not mirrored to
        # Discord via the message handler path.
        await self.handle_commands(message)

    def _schedule_discord_forward(self, msg_id, username, content):
        """Schedule a delayed Discord forward that can be cancelled on moderation."""
        if self._send_delay <= 0 or not msg_id:
            # No buffering requested, or we cannot reliably track this
            # message. Forward immediately to preserve previous behavior.
            try:
                self.message_handler(username, content)
            except Exception as e:
                logger.error(f"Error in message_handler: {e}", exc_info=True)
            return

        user_key = (username or "").lower()
        task = asyncio.create_task(
            self._delayed_forward(msg_id, user_key, username, content)
        )
        self._pending_tasks[msg_id] = task
        self._pending_by_user.setdefault(user_key, set()).add(msg_id)

    async def _delayed_forward(self, msg_id, user_key, username, content):
        """Wait out the moderation window, then forward to Discord."""
        try:
            await asyncio.sleep(self._send_delay)
            try:
                self.message_handler(username, content)
            except Exception as e:
                logger.error(f"Error in message_handler: {e}", exc_info=True)
        except asyncio.CancelledError:
            logger.info(
                f"Suppressing Discord forward for {username} (id={msg_id}): "
                "message was moderated before delay elapsed"
            )
            raise
        finally:
            self._pending_tasks.pop(msg_id, None)
            ids = self._pending_by_user.get(user_key)
            if ids is not None:
                ids.discard(msg_id)
                if not ids:
                    self._pending_by_user.pop(user_key, None)

    def _cancel_pending_for_user(self, username: str, reason: str):
        """Cancel all buffered Discord forwards for ``username``."""
        user_key = (username or "").lower()
        ids = self._pending_by_user.pop(user_key, None)
        if not ids:
            return
        for msg_id in list(ids):
            task = self._pending_tasks.pop(msg_id, None)
            if task and not task.done():
                task.cancel()
        logger.info(
            f"Cancelled {len(ids)} pending Discord message(s) from {username} ({reason})"
        )

    def _cancel_pending_message(self, msg_id: str, username: str = ""):
        """Cancel a single buffered Discord forward by message id."""
        if not msg_id:
            return
        task = self._pending_tasks.pop(msg_id, None)
        if task and not task.done():
            task.cancel()
            logger.info(
                f"Cancelled pending Discord message id={msg_id}"
                + (f" from {username}" if username else "")
                + " (deleted on Twitch)"
            )
        # Clean up reverse index if present.
        user_key = (username or "").lower()
        if user_key:
            ids = self._pending_by_user.get(user_key)
            if ids is not None:
                ids.discard(msg_id)
                if not ids:
                    self._pending_by_user.pop(user_key, None)

    async def event_raw_data(self, data):
        """Inspect raw IRC traffic for moderation events.

        Twitch emits:
          * ``CLEARCHAT`` when a user is banned or timed out (or the entire
            chat is cleared).
          * ``CLEARMSG`` when a single message is deleted (e.g. by AutoMod or
            a moderator's ``/delete``).

        TwitchIO 2.x does not expose these as dedicated events, so we parse
        the raw IRC line ourselves.
        """
        try:
            for raw_line in data.split('\r\n'):
                if not raw_line:
                    continue
                tags, command, _params, trailing = _parse_irc_line(raw_line)
                if command == 'CLEARCHAT':
                    # ``trailing`` holds the target username for ban/timeout.
                    # When empty, the whole chat was cleared.
                    target = trailing.strip()
                    if target:
                        reason = (
                            f"timeout {tags.get('ban-duration')}s"
                            if tags.get('ban-duration')
                            else "banned"
                        )
                        self._cancel_pending_for_user(target, reason)
                    else:
                        # Full chat clear: cancel everything buffered.
                        for user in list(self._pending_by_user.keys()):
                            self._cancel_pending_for_user(user, "chat cleared")
                elif command == 'CLEARMSG':
                    target_msg_id = tags.get('target-msg-id', '')
                    login = tags.get('login', '')
                    if target_msg_id:
                        self._cancel_pending_message(target_msg_id, login)
        except Exception as e:
            logger.debug(f"Error parsing raw IRC data for moderation: {e}")

    @commands.command(name='ping')
    async def ping_command(self, ctx: commands.Context):
        """Handle !ping command."""
        username = ctx.author.name
        logger.info(f"!ping command received from {username}")
        if self.command_handler:
            self.command_handler(username, ctx.message.content)


class ChatMonitor:
    """Monitor Twitch chat for commands."""
    
    def __init__(self, command_handler, message_handler=None):
        self.command_handler = command_handler
        self.message_handler = message_handler
        self.bot = None
        self.running = False
    
    def start(self):
        """Start the chat monitor."""
        try:
            if not Config.TWITCH_ACCESS_TOKEN or not Config.TWITCH_CHANNEL_NAME:
                logger.warning("Twitch credentials not configured, chat monitoring disabled")
                return
            
            self.bot = ChatBot(self.command_handler, self.message_handler)
            self.running = True
            
            # Run bot in a thread
            import threading
            bot_thread = threading.Thread(target=self._run_bot, daemon=True)
            bot_thread.start()
            logger.info("Chat monitor started")
        except Exception as e:
            logger.error(f"Error starting chat monitor: {e}")
    
    def _run_bot(self):
        """Run the bot (blocking)."""
        try:
            import asyncio
            # Create new event loop for this thread
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            max_retries = 3
            retry_count = 0
            
            while retry_count < max_retries and self.running:
                try:
                    # Reload token from Config in case it was refreshed
                    token = Config.TWITCH_ACCESS_TOKEN
                    if not token.startswith('oauth:'):
                        token = f'oauth:{token}'
                    
                    # Update bot token if it changed
                    if self.bot and hasattr(self.bot, '_token'):
                        if self.bot._token != token:
                            logger.info("Updating chat bot token from refreshed token")
                            self.bot._token = token
                    
                    self.bot.run()
                    break  # If run() completes normally, exit loop
                except Exception as e:
                    error_str = str(e).lower()
                    # Check if it's an authentication error
                    if 'authentication' in error_str or 'unauthorized' in error_str or '401' in error_str:
                        logger.warning(f"Chat bot authentication error (attempt {retry_count + 1}/{max_retries}): {e}")
                        # Try to refresh token using TwitchClient
                        try:
                            from .twitch_client import TwitchClient
                            twitch_client = TwitchClient()
                            if twitch_client.refresh_token and twitch_client.client_secret:
                                logger.info("Attempting to refresh token for chat bot...")
                                if twitch_client._refresh_access_token():
                                    logger.info("Token refreshed, recreating chat bot...")
                                    # Config.TWITCH_ACCESS_TOKEN was updated by _refresh_access_token
                                    # Recreate bot with new token
                                    self.bot = ChatBot(self.command_handler, self.message_handler)
                                    retry_count += 1
                                    time.sleep(2)  # Wait before retry
                                    continue
                        except Exception as refresh_error:
                            logger.error(f"Error refreshing token for chat bot: {refresh_error}")
                    
                    logger.error(f"Error in chat bot run: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
                    retry_count += 1
                    if retry_count < max_retries:
                        logger.info(f"Retrying chat bot in 5 seconds... ({retry_count}/{max_retries})")
                        time.sleep(5)
                    else:
                        logger.error("Max retries reached for chat bot")
        except Exception as e:
            logger.error(f"Error in chat bot: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self.running = False
        finally:
            # Clean up event loop
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()
            except Exception as cleanup_error:
                logger.warning(f"Error cleaning up event loop: {cleanup_error}")
    
    def stop(self):
        """Stop the chat monitor."""
        self.running = False
        if self.bot:
            # Bot will stop when event loop closes
            pass
