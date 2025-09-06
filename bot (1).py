#!/usr/bin/env python3
"""
GoFile Uploader Telegram Bot
Main bot initialization and startup script
"""

import asyncio
import logging
import signal
import sys
from typing import NoReturn

import telebot
from telebot.async_telebot import AsyncTeleBot

from config import Config
from database import Database
from handlers import BotHandlers
from utils import Utils

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)


class GoFileBot:
    """Main bot class that handles initialization and startup"""
    
    def __init__(self):
        self.config = Config()
        self.bot = AsyncTeleBot(self.config.BOT_TOKEN)
        self.database = Database()
        self.utils = Utils(self.config, self.database)
        self.handlers = BotHandlers(self.bot, self.database, self.utils, self.config)
        self.is_running = False
        
    async def initialize(self) -> None:
        """Initialize bot components"""
        try:
            logger.info("Initializing GoFile Uploader Bot...")
            
            # Initialize database connection
            await self.database.initialize()
            logger.info("Database initialized successfully")
            
            # Set up bot handlers
            self.handlers.setup_handlers()
            logger.info("Bot handlers set up successfully")
            
            # Test bot token
            bot_info = await self.bot.get_me()
            logger.info(f"Bot initialized: @{bot_info.username}")
            
            self.is_running = True
            logger.info("Bot initialization completed successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize bot: {e}")
            raise
            
    async def start_polling(self) -> None:
        """Start bot polling"""
        try:
            logger.info("Starting bot polling...")
            
            # Start polling with error handling
            await self.bot.polling(
                none_stop=True,
                interval=0,
                timeout=20,
                long_polling_timeout=20,
                logger_level=logging.INFO,
                allowed_updates=[
                    'message', 'callback_query', 'inline_query',
                    'chosen_inline_result', 'channel_post',
                    'edited_channel_post', 'shipping_query',
                    'pre_checkout_query', 'poll', 'poll_answer'
                ]
            )
            
        except Exception as e:
            logger.error(f"Polling error: {e}")
            raise
            
    async def stop(self) -> None:
        """Stop bot gracefully"""
        try:
            logger.info("Stopping bot...")
            self.is_running = False
            
            # Stop polling
            await self.bot.stop_polling()
            
            # Close database connection
            await self.database.close()
            
            logger.info("Bot stopped successfully")
            
        except Exception as e:
            logger.error(f"Error stopping bot: {e}")
            
    def setup_signal_handlers(self) -> None:
        """Set up signal handlers for graceful shutdown"""
        def signal_handler(signum, frame):
            logger.info(f"Received signal {signum}, shutting down...")
            asyncio.create_task(self.stop())
            sys.exit(0)
            
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)


async def main() -> NoReturn:
    """Main entry point"""
    bot = GoFileBot()
    
    try:
        # Set up signal handlers
        bot.setup_signal_handlers()
        
        # Initialize bot
        await bot.initialize()
        
        # Start polling
        await bot.start_polling()
        
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
    finally:
        await bot.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Bot crashed: {e}")
        sys.exit(1)