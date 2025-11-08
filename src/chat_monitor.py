"""Twitch chat monitoring for commands."""
import logging
import time
from twitchio.ext import commands
from .config import Config

logger = logging.getLogger(__name__)


class ChatBot(commands.Bot):
    """Twitch chat bot for monitoring commands."""
    
    def __init__(self, command_handler):
        token = Config.TWITCH_ACCESS_TOKEN
        if not token.startswith('oauth:'):
            token = f'oauth:{token}'
        
        super().__init__(
            token=token,
            prefix='!',
            initial_channels=[Config.TWITCH_CHANNEL_NAME]
        )
        self.command_handler = command_handler
    
    async def event_ready(self):
        """Called when the bot is ready."""
        logger.info(f'Logged in as | {self.nick}')
        logger.info(f'User id is | {self.user_id}')
    
    async def event_message(self, message):
        """Handle incoming messages."""
        # Ignore messages from the bot itself
        if message.echo:
            return
        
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
    
    def __init__(self, command_handler):
        self.command_handler = command_handler
        self.bot = None
        self.running = False
    
    def start(self):
        """Start the chat monitor."""
        try:
            if not Config.TWITCH_ACCESS_TOKEN or not Config.TWITCH_CHANNEL_NAME:
                logger.warning("Twitch credentials not configured, chat monitoring disabled")
                return
            
            self.bot = ChatBot(self.command_handler)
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
            try:
                self.bot.run()
            except Exception as e:
                logger.error(f"Error in chat bot run: {e}")
                import traceback
                logger.error(traceback.format_exc())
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
        except Exception as e:
            logger.error(f"Error in chat bot: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self.running = False
    
    def stop(self):
        """Stop the chat monitor."""
        self.running = False
        if self.bot:
            # Bot will stop when event loop closes
            pass

