"""Twitch chat monitoring for commands."""
import logging
import time
from twitchio.ext import commands
from .config import Config

logger = logging.getLogger(__name__)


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
    
    async def event_ready(self):
        """Called when the bot is ready."""
        logger.info(f'Logged in as | {self.nick}')
        logger.info(f'User id is | {self.user_id}')
    
    async def event_message(self, message):
        """Handle incoming messages."""
        # Ignore messages from the bot itself
        if message.echo:
            return
        
        # Send all messages to Discord (including commands)
        if self.message_handler:
            try:
                username = message.author.name if message.author else "Unknown"
                message_content = message.content
                logger.debug(f"Processing chat message from {username}: {message_content}")
                self.message_handler(username, message_content)
            except Exception as e:
                logger.error(f"Error in message_handler: {e}", exc_info=True)
        
        # Handle commands
        await self.handle_commands(message)
    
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

