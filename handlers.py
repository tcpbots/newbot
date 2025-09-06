"""
Bot command and message handlers
"""

import asyncio
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import telebot
from telebot import types
from telebot.async_telebot import AsyncTeleBot
from telebot.asyncio_helper import ApiTelegramException

from config import Config
from database import Database
from utils import Utils

logger = logging.getLogger(__name__)


class BotHandlers:
    """Bot handlers for commands and messages"""
    
    def __init__(self, bot: AsyncTeleBot, database: Database, utils: Utils, config: Config):
        self.bot = bot
        self.db = database
        self.utils = utils
        self.config = config
        
        # Rate limiting storage
        self.user_last_activity = {}
        
    def setup_handlers(self) -> None:
        """Set up all bot handlers"""
        # Command handlers
        self.bot.message_handler(commands=['start'])(self.start_command)
        self.bot.message_handler(commands=['help'])(self.help_command)
        self.bot.message_handler(commands=['upload'])(self.upload_command)
        self.bot.message_handler(commands=['download'])(self.download_command)
        self.bot.message_handler(commands=['settings'])(self.settings_command)
        self.bot.message_handler(commands=['myfiles'])(self.myfiles_command)
        self.bot.message_handler(commands=['account'])(self.account_command)
        self.bot.message_handler(commands=['stats'])(self.stats_command)
        
        # Admin commands
        self.bot.message_handler(commands=['admin'])(self.admin_command)
        self.bot.message_handler(commands=['broadcast'])(self.broadcast_command)
        self.bot.message_handler(commands=['stats_admin'])(self.admin_stats_command)
        self.bot.message_handler(commands=['users'])(self.users_command)
        self.bot.message_handler(commands=['ban'])(self.ban_command)
        self.bot.message_handler(commands=['unban'])(self.unban_command)
        self.bot.message_handler(commands=['force_sub'])(self.force_sub_command)
        
        # File handlers
        self.bot.message_handler(content_types=self.config.ALLOWED_FILE_TYPES)(self.file_handler)
        
        # Text message handler
        self.bot.message_handler(func=lambda message: True)(self.text_handler)
        
        # Callback query handlers
        self.bot.callback_query_handler(func=lambda call: True)(self.callback_handler)
        
        logger.info("Bot handlers set up successfully")
        
    async def check_subscription(self, user_id: int) -> bool:
        """Check if user is subscribed to the required channel"""
        if not self.config.FORCE_SUB_ENABLED or not self.config.FORCE_SUB_CHANNEL:
            return True
            
        try:
            member = await self.bot.get_chat_member(self.config.FORCE_SUB_CHANNEL, user_id)
            return member.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"Failed to check subscription for user {user_id}: {e}")
            return False
            
    async def check_user_permissions(self, message: types.Message) -> bool:
        """Check user permissions and rate limits"""
        user_id = message.from_user.id
        
        # Check if user is banned
        if await self.db.is_user_banned(user_id):
            await self.bot.reply_to(message, self.config.ERROR_MESSAGES["user_banned"])
            return False
            
        # Check subscription
        if not await self.check_subscription(user_id):
            await self.send_subscription_message(message)
            return False
            
        # Rate limiting
        now = datetime.now().timestamp()
        if user_id in self.user_last_activity:
            if now - self.user_last_activity[user_id] < 1:  # 1 second cooldown
                return False
                
        self.user_last_activity[user_id] = now
        return True
        
    async def send_subscription_message(self, message: types.Message) -> None:
        """Send subscription required message"""
        markup = types.InlineKeyboardMarkup()
        
        # Join channel button
        join_btn = types.InlineKeyboardButton(
            "🔗 Join Channel",
            url=f"https://t.me/{self.config.FORCE_SUB_CHANNEL.lstrip('@')}"
        )
        
        # Check subscription button
        check_btn = types.InlineKeyboardButton(
            "✅ I've Joined",
            callback_data="check_subscription"
        )
        
        markup.row(join_btn)
        markup.row(check_btn)
        
        await self.bot.reply_to(
            message,
            self.config.ERROR_MESSAGES["not_subscribed"],
            reply_markup=markup
        )
        
    # Command handlers
    async def start_command(self, message: types.Message) -> None:
        """Handle /start command"""
        try:
            user_id = message.from_user.id
            
            # Create user if doesn't exist
            user_data = {
                "user_id": user_id,
                "username": message.from_user.username,
                "first_name": message.from_user.first_name,
                "last_name": message.from_user.last_name
            }
            
            await self.db.create_user(user_data)
            
            # Check permissions
            if not await self.check_user_permissions(message):
                return
                
            # Send welcome message
            markup = types.InlineKeyboardMarkup()
            markup.row(
                types.InlineKeyboardButton("📁 Upload File", callback_data="help_upload"),
                types.InlineKeyboardButton("🔗 Download URL", callback_data="help_download")
            )
            markup.row(
                types.InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
                types.InlineKeyboardButton("📊 My Stats", callback_data="stats")
            )
            markup.row(
                types.InlineKeyboardButton("❓ Help", callback_data="help")
            )
            
            await self.bot.reply_to(
                message,
                self.config.WELCOME_MESSAGE,
                reply_markup=markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in start command: {e}")
            await self.bot.reply_to(message, "❌ An error occurred. Please try again.")
            
    async def help_command(self, message: types.Message) -> None:
        """Handle /help command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            help_text = self.config.HELP_MESSAGE
            
            # Add admin help for admins
            if self.config.is_admin(message.from_user.id):
                help_text += f"\n\n{self.config.ADMIN_HELP_MESSAGE}"
                
            await self.bot.reply_to(message, help_text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Error in help command: {e}")
            
    async def upload_command(self, message: types.Message) -> None:
        """Handle /upload command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            # Check if replying to a file
            if message.reply_to_message and hasattr(message.reply_to_message, 'document'):
                await self.process_file_upload(message.reply_to_message)
            else:
                await self.bot.reply_to(
                    message,
                    "📁 Please reply to a file with /upload command to upload it to GoFile.io"
                )
                
        except Exception as e:
            logger.error(f"Error in upload command: {e}")
            
    async def download_command(self, message: types.Message) -> None:
        """Handle /download command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            # Extract URL from command
            command_parts = message.text.split(maxsplit=1)
            if len(command_parts) < 2:
                await self.bot.reply_to(
                    message,
                    "🔗 Please provide a URL to download:\n\n`/download https://example.com/file.zip`",
                    parse_mode='Markdown'
                )
                return
                
            url = command_parts[1].strip()
            
            # Validate URL
            if not self.utils.is_valid_url(url):
                await self.bot.reply_to(message, self.config.ERROR_MESSAGES["invalid_url"])
                return
                
            # Start download process
            await self.process_url_download(message, url)
            
        except Exception as e:
            logger.error(f"Error in download command: {e}")
            
    async def settings_command(self, message: types.Message) -> None:
        """Handle /settings command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            user = await self.db.get_user(message.from_user.id)
            if not user:
                await self.bot.reply_to(message, "❌ User not found. Please use /start first.")
                return
                
            # Create settings keyboard
            markup = types.InlineKeyboardMarkup()
            
            # Quality settings
            quality = user.get('settings', {}).get('default_quality', 'best')
            markup.row(
                types.InlineKeyboardButton(
                    f"🎯 Quality: {quality.title()}",
                    callback_data="settings_quality"
                )
            )
            
            # Notifications
            notifications = user.get('settings', {}).get('notifications', True)
            notif_text = "🔔 On" if notifications else "🔕 Off"
            markup.row(
                types.InlineKeyboardButton(
                    f"Notifications: {notif_text}",
                    callback_data="settings_notifications"
                )
            )
            
            # GoFile account
            has_account = bool(user.get('gofile_account', {}).get('token'))
            account_text = "✅ Linked" if has_account else "❌ Not Linked"
            markup.row(
                types.InlineKeyboardButton(
                    f"GoFile Account: {account_text}",
                    callback_data="settings_gofile"
                )
            )
            
            settings_text = f"""
⚙️ **Settings**

👤 **User:** {user.get('first_name', 'Unknown')}
🆔 **ID:** `{user['user_id']}`
📅 **Joined:** {user.get('join_date', 'Unknown')}

**Current Settings:**
🎯 Default Quality: {quality.title()}
🔔 Notifications: {"Enabled" if notifications else "Disabled"}
📁 GoFile Account: {account_text}
"""
            
            await self.bot.reply_to(
                message,
                settings_text,
                reply_markup=markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in settings command: {e}")
            
    async def myfiles_command(self, message: types.Message) -> None:
        """Handle /myfiles command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            files = await self.db.get_user_files(message.from_user.id, limit=10)
            
            if not files:
                await self.bot.reply_to(
                    message,
                    "📁 You haven't uploaded any files yet. Send me a file to get started!"
                )
                return
                
            files_text = "📁 **Your Recent Files:**\n\n"
            
            for i, file_doc in enumerate(files, 1):
                file_name = file_doc.get('file_name', 'Unknown')
                file_size = self.utils.format_file_size(file_doc.get('file_size', 0))
                upload_date = file_doc.get('upload_date', datetime.utcnow()).strftime('%Y-%m-%d')
                
                files_text += f"{i}. **{file_name}**\n"
                files_text += f"   📊 Size: {file_size}\n"
                files_text += f"   📅 Date: {upload_date}\n"
                files_text += f"   🔗 [Download](https://gofile.io/d/{file_doc.get('gofile_id', '')})\n\n"
                
            await self.bot.reply_to(
                message,
                files_text,
                parse_mode='Markdown',
                disable_web_page_preview=True
            )
            
        except Exception as e:
            logger.error(f"Error in myfiles command: {e}")
            
    async def account_command(self, message: types.Message) -> None:
        """Handle /account command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            user = await self.db.get_user(message.from_user.id)
            gofile_account = user.get('gofile_account', {}) if user else {}
            
            markup = types.InlineKeyboardMarkup()
            
            if gofile_account.get('token'):
                # User has linked account
                account_text = """
🔗 **GoFile Account Linked**

✅ Your GoFile.io account is connected!
📁 Files will be uploaded to your account
⚙️ You can manage files from your GoFile dashboard

**Options:**
"""
                markup.row(
                    types.InlineKeyboardButton("🔄 Refresh Token", callback_data="account_refresh"),
                    types.InlineKeyboardButton("❌ Unlink", callback_data="account_unlink")
                )
            else:
                # No linked account
                account_text = """
📁 **GoFile Account Integration**

🔗 Link your GoFile.io account to:
• Upload to your personal storage
• Manage files from your dashboard
• Access premium features

**How to link:**
1. Get your API token from [GoFile.io Profile](https://gofile.io/myprofile)
2. Click "Link Account" below
3. Send your API token

**Note:** Anonymous uploads are used by default if no account is linked.
"""
                markup.row(
                    types.InlineKeyboardButton("🔗 Link Account", callback_data="account_link")
                )
                
            await self.bot.reply_to(
                message,
                account_text,
                reply_markup=markup,
                parse_mode='Markdown',
                disable_web_page_preview=True
            )
            
        except Exception as e:
            logger.error(f"Error in account command: {e}")
            
    async def stats_command(self, message: types.Message) -> None:
        """Handle /stats command"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            user = await self.db.get_user(message.from_user.id)
            if not user:
                await self.bot.reply_to(message, "❌ User not found. Please use /start first.")
                return
                
            stats = user.get('usage_stats', {})
            join_date = user.get('join_date', datetime.utcnow()).strftime('%Y-%m-%d')
            
            files_uploaded = stats.get('files_uploaded', 0)
            total_size = self.utils.format_file_size(stats.get('total_size', 0))
            last_upload = stats.get('last_upload')
            last_upload_str = last_upload.strftime('%Y-%m-%d %H:%M') if last_upload else "Never"
            
            stats_text = f"""
📊 **Your Statistics**

👤 **User Info:**
🆔 ID: `{user['user_id']}`
📅 Joined: {join_date}
⏰ Last Activity: {user.get('last_activity', datetime.utcnow()).strftime('%Y-%m-%d %H:%M')}

📁 **Upload Stats:**
📄 Files Uploaded: {files_uploaded}
💾 Total Size: {total_size}
📅 Last Upload: {last_upload_str}

🔗 **GoFile Account:**
{"✅ Linked" if user.get('gofile_account', {}).get('token') else "❌ Not Linked"}
"""
            
            await self.bot.reply_to(
                message,
                stats_text,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in stats command: {e}")
            
    # Admin commands
    async def admin_command(self, message: types.Message) -> None:
        """Handle /admin command"""
        try:
            if not self.config.is_admin(message.from_user.id):
                await self.bot.reply_to(message, self.config.ERROR_MESSAGES["admin_only"])
                return
                
            if not await self.check_user_permissions(message):
                return
                
            bot_stats = await self.db.get_bot_stats()
            
            admin_text = f"""
🛡️ **Admin Panel**

📊 **Bot Statistics:**
👥 Total Users: {bot_stats.get('total_users', 0)}
🟢 Active Users (7d): {bot_stats.get('active_users', 0)}
📁 Total Files: {bot_stats.get('total_files', 0)}
💾 Storage Used: {bot_stats.get('storage_gb', 0)} GB

⚙️ **Available Commands:**
/stats_admin - Detailed bot statistics
/users - List all users
/broadcast <message> - Broadcast to all users
/ban <user_id> - Ban a user
/unban <user_id> - Unban a user
/force_sub - Configure force subscription
"""
            
            markup = types.InlineKeyboardMarkup()
            markup.row(
                types.InlineKeyboardButton("👥 Users", callback_data="admin_users"),
                types.InlineKeyboardButton("📊 Stats", callback_data="admin_stats")
            )
            markup.row(
                types.InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast"),
                types.InlineKeyboardButton("⚙️ Settings", callback_data="admin_settings")
            )
            
            await self.bot.reply_to(
                message,
                admin_text,
                reply_markup=markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in admin command: {e}")
            
    async def broadcast_command(self, message: types.Message) -> None:
        """Handle /broadcast command"""
        try:
            if not self.config.is_admin(message.from_user.id):
                await self.bot.reply_to(message, self.config.ERROR_MESSAGES["admin_only"])
                return
                
            # Extract broadcast message
            command_parts = message.text.split(maxsplit=1)
            if len(command_parts) < 2:
                await self.bot.reply_to(
                    message,
                    "📢 Please provide a message to broadcast:\n\n`/broadcast Your message here`",
                    parse_mode='Markdown'
                )
                return
                
            broadcast_text = command_parts[1]
            
            # Get all users
            all_users = await self.db.get_all_users(limit=10000)  # Adjust limit as needed
            
            success_count = 0
            failed_count = 0
            
            # Send status message
            status_msg = await self.bot.reply_to(
                message,
                f"📢 Starting broadcast to {len(all_users)} users..."
            )
            
            # Broadcast to all users
            for i, user in enumerate(all_users):
                try:
                    await self.bot.send_message(user['user_id'], broadcast_text, parse_mode='Markdown')
                    success_count += 1
                except Exception as e:
                    failed_count += 1
                    logger.warning(f"Failed to send broadcast to user {user['user_id']}: {e}")
                    
                # Update status every 50 users
                if (i + 1) % 50 == 0:
                    await self.bot.edit_message_text(
                        f"📢 Broadcasting... {i + 1}/{len(all_users)} users processed",
                        chat_id=status_msg.chat.id,
                        message_id=status_msg.message_id
                    )
                    
                # Small delay to avoid rate limits
                await asyncio.sleep(0.1)
                
            # Log admin action
            await self.db.log_admin_action(message.from_user.id, "broadcast", {
                "message": broadcast_text[:100],
                "total_users": len(all_users),
                "success": success_count,
                "failed": failed_count
            })
            
            # Final status
            final_text = self.config.SUCCESS_MESSAGES["broadcast_sent"].format(count=success_count)
            if failed_count > 0:
                final_text += f"\n⚠️ Failed to send to {failed_count} users"
                
            await self.bot.edit_message_text(
                final_text,
                chat_id=status_msg.chat.id,
                message_id=status_msg.message_id
            )
            
        except Exception as e:
            logger.error(f"Error in broadcast command: {e}")
            
    async def admin_stats_command(self, message: types.Message) -> None:
        """Handle /stats_admin command"""
        try:
            if not self.config.is_admin(message.from_user.id):
                await self.bot.reply_to(message, self.config.ERROR_MESSAGES["admin_only"])
                return
                
            stats = await self.db.get_bot_stats()
            
            stats_text = f"""
📊 **Detailed Bot Statistics**

👥 **Users:**
• Total Users: {stats.get('total_users', 0)}
• Active Users (7d): {stats.get('active_users', 0)}
• Active Rate: {(stats.get('active_users', 0) / max(stats.get('total_users', 1), 1) * 100):.1f}%

📁 **Files:**
• Total Files: {stats.get('total_files', 0)}
• Total Storage: {stats.get('storage_gb', 0)} GB
• Avg File Size: {(stats.get('total_storage', 0) / max(stats.get('total_files', 1), 1) / 1024**2):.1f} MB

⚙️ **System:**
• Force Subscription: {"Enabled" if self.config.FORCE_SUB_ENABLED else "Disabled"}
• Channel: {self.config.FORCE_SUB_CHANNEL or "Not Set"}
• Max File Size: {self.config.MAX_FILE_SIZE // 1024**2} MB
"""
            
            await self.bot.reply_to(
                message,
                stats_text,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Error in admin stats command: {e}")
            
    # Additional admin commands would be implemented similarly...
    
    # File handling
    async def file_handler(self, message: types.Message) -> None:
        """Handle file uploads"""
        try:
            if not await self.check_user_permissions(message):
                return
                
            await self.process_file_upload(message)
            
        except Exception as e:
            logger.error(f"Error in file handler: {e}")
            
    async def process_file_upload(self, message: types.Message) -> None:
        """Process file upload to GoFile.io"""
        try:
            # Get file info
            file_info = self.utils.get_file_info(message)
            if not file_info:
                await self.bot.reply_to(message, "❌ Unable to process this file type.")
                return
                
            # Check file size
            if file_info['size'] > self.config.MAX_FILE_SIZE:
                max_size_mb = self.config.MAX_FILE_SIZE // 1024**2
                await self.bot.reply_to(
                    message,
                    self.config.ERROR_MESSAGES["file_too_large"].format(max_size=max_size_mb)
                )
                return
                
            # Start upload process
            status_msg = await self.bot.reply_to(
                message,
                f"📤 Uploading {file_info['name']} ({self.utils.format_file_size(file_info['size'])})..."
            )
            
            # Download file from Telegram
            file_path = await self.utils.download_telegram_file(self.bot, file_info['file_id'])
            
            # Upload to GoFile
            result = await self.utils.upload_to_gofile(
                file_path,
                file_info['name'],
                message.from_user.id,
                progress_callback=lambda p: self.update_progress(status_msg, p, "upload")
            )
            
            if result['success']:
                # Save to database
                await self.db.save_file({
                    'user_id': message.from_user.id,
                    'file_name': file_info['name'],
                    'file_size': file_info['size'],
                    'file_type': file_info['type'],
                    'gofile_id': result['file_id'],
                    'gofile_url': result['download_url']
                })
                
                # Success message with download link
                success_text = self.config.SUCCESS_MESSAGES["upload_complete"].format(
                    url=result['download_url']
                )
                
                markup = types.InlineKeyboardMarkup()
                markup.row(
                    types.InlineKeyboardButton("📁 Download", url=result['download_url']),
                    types.InlineKeyboardButton("📊 My Files", callback_data="myfiles")
                )
                
                await self.bot.edit_message_text(
                    success_text,
                    chat_id=status_msg.chat.id,
                    message_id=status_msg.message_id,
                    reply_markup=markup
                )
                
            else:
                error_msg = self.config.ERROR_MESSAGES["upload_failed"].format(
                    error=result.get('error', 'Unknown error')
                )
                await self.bot.edit_message_text(
                    error_msg,
                    chat_id=status_msg.chat.id,
                    message_id=status_msg.message_id
                )
                
            # Cleanup temp file
            await self.utils.cleanup_file(file_path)
            
        except Exception as e:
            logger.error(f"Error processing file upload: {e}")
            await self.bot.reply_to(message, "❌ An error occurred during upload. Please try again.")
            
    async def process_url_download(self, message: types.Message, url: str) -> None:
        """Process URL download and upload to GoFile"""
        try:
            # Check if it's a supported video/audio URL
            if self.utils.is_media_url(url):
                # Get available formats
                formats = await self.utils.get_media_formats(url)
                
                if formats and len(formats) > 1:
                    # Show quality selection
                    await self.show_quality_selection(message, url, formats)
                    return
                    
            # Direct download
            await self.download_and_upload(message, url)
            
        except Exception as e:
            logger.error(f"Error processing URL download: {e}")
            await self.bot.reply_to(message, "❌ Failed to process URL. Please check the URL and try again.")
            
    async def show_quality_selection(self, message: types.Message, url: str, formats: List[Dict]) -> None:
        """Show quality selection for media downloads"""
        markup = types.InlineKeyboardMarkup()
        
        for fmt in formats[:10]:  # Limit to 10 options
            quality = fmt.get('quality', 'Unknown')
            size = fmt.get('filesize_approx', 0)
            size_str = f" (~{self.utils.format_file_size(size)})" if size else ""
            
            markup.row(
                types.InlineKeyboardButton(
                    f"{quality}{size_str}",
                    callback_data=f"download_{fmt['format_id']}_{hash(url) % 1000000}"
                )
            )
            
        # Store URL in temporary cache (implement caching mechanism)
        # self.url_cache[hash(url) % 1000000] = url
        
        await self.bot.reply_to(
            message,
            "🎯 **Select Quality:**\n\nChoose the quality you want to download:",
            reply_markup=markup,
            parse_mode='Markdown'
        )
        
    # Callback query handler
    async def callback_handler(self, call: types.CallbackQuery) -> None:
        """Handle callback queries from inline keyboards"""
        try:
            await self.bot.answer_callback_query(call.id)
            
            data = call.data
            
            if data == "check_subscription":
                if await self.check_subscription(call.from_user.id):
                    await self.db.update_user(call.from_user.id, {"subscription_status": True})
                    await self.bot.edit_message_text(
                        "✅ Subscription verified! You can now use the bot.",
                        chat_id=call.message.chat.id,
                        message_id=call.message.message_id
                    )
                else:
                    await self.bot.edit_message_text(
                        "❌ Please join the channel first and then click 'I've Joined'.",
                        chat_id=call.message.chat.id,
                        message_id=call.message.message_id
                    )
                    
            elif data.startswith("download_"):
                # Handle quality selection for downloads
                parts = data.split("_", 2)
                format_id = parts[1]
                url_hash = parts[2]
                
                # Retrieve URL from cache (implement caching)
                # url = self.url_cache.get(int(url_hash))
                # if url:
                #     await self.download_and_upload(call.message, url, format_id)
                
            elif data == "settings":
                await self.settings_command(call.message)
                
            elif data == "myfiles":
                await self.myfiles_command(call.message)
                
            elif data == "stats":
                await self.stats_command(call.message)
                
            elif data == "help":
                await self.help_command(call.message)
                
            # Add more callback handlers as needed...
                
        except Exception as e:
            logger.error(f"Error in callback handler: {e}")
            
    async def text_handler(self, message: types.Message) -> None:
        """Handle text messages"""
        try:
            # Check if it's a URL
            if self.utils.is_valid_url(message.text):
                if await self.check_user_permissions(message):
                    await self.process_url_download(message, message.text.strip())
            else:
                # Unknown command
                await self.bot.reply_to(
                    message,
                    self.config.ERROR_MESSAGES["invalid_command"]
                )
                
        except Exception as e:
            logger.error(f"Error in text handler: {e}")
            
    async def update_progress(self, message: types.Message, progress: int, operation: str) -> None:
        """Update progress message"""
        try:
            operation_text = "📤 Uploading" if operation == "upload" else "📥 Downloading"
            
            # Create progress bar
            progress_bar = self.utils.create_progress_bar(progress)
            
            text = f"{operation_text}... {progress}%\n{progress_bar}"
            
            await self.bot.edit_message_text(
                text,
                chat_id=message.chat.id,
                message_id=message.message_id
            )
            
        except ApiTelegramException:
            # Ignore message not modified errors
            pass
        except Exception as e:
            logger.error(f"Error updating progress: {e}")