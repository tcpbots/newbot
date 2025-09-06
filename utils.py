"""
Utility functions for file operations, API calls, and helper methods
"""

import asyncio
import logging
import os
import re
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Callable
from urllib.parse import urlparse

import aiofiles
import aiohttp
import yt_dlp
from telebot import types
from telebot.async_telebot import AsyncTeleBot

from config import Config
from database import Database

logger = logging.getLogger(__name__)


class Utils:
    """Utility functions for the bot"""
    
    def __init__(self, config: Config, database: Database):
        self.config = config
        self.db = database
        
        # Create directories if they don't exist
        os.makedirs(self.config.DOWNLOAD_DIR, exist_ok=True)
        os.makedirs(self.config.TEMP_DIR, exist_ok=True)
        
        # yt-dlp configuration
        self.ytdl_opts = {
            'outtmpl': os.path.join(self.config.DOWNLOAD_DIR, '%(title)s.%(ext)s'),
            'format': 'best[filesize<{}]'.format(self.config.MAX_DOWNLOAD_SIZE),
            'noplaylist': True,
            'extractaudio': False,
            'audioformat': 'mp3',
            'ignoreerrors': True,
            'no_warnings': False,
            'quiet': False,
        }
        
    def is_valid_url(self, url: str) -> bool:
        """Check if a string is a valid URL"""
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc])
        except Exception:
            return False
            
    def is_media_url(self, url: str) -> bool:
        """Check if URL is a supported media platform"""
        media_domains = [
            'youtube.com', 'youtu.be', 'vimeo.com', 'dailymotion.com',
            'twitch.tv', 'soundcloud.com', 'instagram.com', 'tiktok.com',
            'twitter.com', 'x.com', 'facebook.com', 'reddit.com'
        ]
        
        try:
            domain = urlparse(url).netloc.lower()
            return any(media_domain in domain for media_domain in media_domains)
        except Exception:
            return False
            
    def get_file_info(self, message: types.Message) -> Optional[Dict[str, Any]]:
        """Extract file information from Telegram message"""
        try:
            file_info = None
            
            if message.document:
                file_info = {
                    'file_id': message.document.file_id,
                    'name': message.document.file_name or 'document',
                    'size': message.document.file_size or 0,
                    'type': 'document',
                    'mime_type': message.document.mime_type
                }
            elif message.photo:
                photo = message.photo[-1]  # Get highest resolution
                file_info = {
                    'file_id': photo.file_id,
                    'name': f'photo_{datetime.now().strftime("%Y%m%d_%H%M%S")}.jpg',
                    'size': photo.file_size or 0,
                    'type': 'photo',
                    'mime_type': 'image/jpeg'
                }
            elif message.video:
                file_info = {
                    'file_id': message.video.file_id,
                    'name': message.video.file_name or f'video_{datetime.now().strftime("%Y%m%d_%H%M%S")}.mp4',
                    'size': message.video.file_size or 0,
                    'type': 'video',
                    'mime_type': message.video.mime_type or 'video/mp4'
                }
            elif message.audio:
                file_info = {
                    'file_id': message.audio.file_id,
                    'name': message.audio.file_name or f'audio_{datetime.now().strftime("%Y%m%d_%H%M%S")}.mp3',
                    'size': message.audio.file_size or 0,
                    'type': 'audio',
                    'mime_type': message.audio.mime_type or 'audio/mpeg'
                }
            elif message.voice:
                file_info = {
                    'file_id': message.voice.file_id,
                    'name': f'voice_{datetime.now().strftime("%Y%m%d_%H%M%S")}.ogg',
                    'size': message.voice.file_size or 0,
                    'type': 'voice',
                    'mime_type': 'audio/ogg'
                }
            elif message.video_note:
                file_info = {
                    'file_id': message.video_note.file_id,
                    'name': f'video_note_{datetime.now().strftime("%Y%m%d_%H%M%S")}.mp4',
                    'size': message.video_note.file_size or 0,
                    'type': 'video_note',
                    'mime_type': 'video/mp4'
                }
            elif message.animation:
                file_info = {
                    'file_id': message.animation.file_id,
                    'name': message.animation.file_name or f'animation_{datetime.now().strftime("%Y%m%d_%H%M%S")}.gif',
                    'size': message.animation.file_size or 0,
                    'type': 'animation',
                    'mime_type': message.animation.mime_type or 'image/gif'
                }
                
            return file_info
            
        except Exception as e:
            logger.error(f"Error extracting file info: {e}")
            return None
            
    async def download_telegram_file(self, bot: AsyncTeleBot, file_id: str) -> str:
        """Download file from Telegram servers"""
        try:
            # Get file info
            file_info = await bot.get_file(file_id)
            
            # Create temporary file path
            temp_file = tempfile.mktemp(dir=self.config.TEMP_DIR)
            
            # Download file
            downloaded_file = await bot.download_file(file_info.file_path)
            
            # Save to temporary file
            async with aiofiles.open(temp_file, 'wb') as f:
                await f.write(downloaded_file)
                
            return temp_file
            
        except Exception as e:
            logger.error(f"Error downloading Telegram file: {e}")
            raise
            
    async def upload_to_gofile(
        self, 
        file_path: str, 
        file_name: str, 
        user_id: int,
        progress_callback: Optional[Callable] = None
    ) -> Dict[str, Any]:
        """Upload file to GoFile.io"""
        try:
            # Get user's GoFile token if available
            user = await self.db.get_user(user_id)
            gofile_token = None
            folder_id = None
            
            if user and user.get('gofile_account', {}).get('token'):
                gofile_token = user['gofile_account']['token']
                # Could also get user's default folder ID here
                
            # Prepare upload data
            headers = {}
            if gofile_token:
                headers['Authorization'] = f'Bearer {gofile_token}'
                
            # Upload file
            async with aiohttp.ClientSession() as session:
                data = aiohttp.FormData()
                
                # Add file
                async with aiofiles.open(file_path, 'rb') as f:
                    file_content = await f.read()
                    data.add_field('file', file_content, filename=file_name)
                    
                # Add folder ID if available
                if folder_id:
                    data.add_field('folderId', folder_id)
                    
                # Make upload request
                async with session.post(
                    self.config.GOFILE_UPLOAD_URL,
                    data=data,
                    headers=headers
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        
                        if result.get('status') == 'ok':
                            data = result.get('data', {})
                            return {
                                'success': True,
                                'file_id': data.get('code', ''),
                                'download_url': data.get('downloadPage', ''),
                                'direct_link': data.get('directLink', ''),
                                'parent_folder': data.get('parentFolder', '')
                            }
                        else:
                            return {
                                'success': False,
                                'error': result.get('message', 'Unknown error')
                            }
                    else:
                        error_text = await response.text()
                        return {
                            'success': False,
                            'error': f'HTTP {response.status}: {error_text}'
                        }
                        
        except Exception as e:
            logger.error(f"Error uploading to GoFile: {e}")
            return {
                'success': False,
                'error': str(e)
            }
            
    async def download_from_url(
        self, 
        url: str, 
        format_id: Optional[str] = None,
        progress_callback: Optional[Callable] = None
    ) -> Optional[str]:
        """Download file from URL"""
        try:
            if self.is_media_url(url):
                return await self.download_media(url, format_id, progress_callback)
            else:
                return await self.download_direct(url, progress_callback)
                
        except Exception as e:
            logger.error(f"Error downloading from URL: {e}")
            return None
            
    async def download_media(
        self, 
        url: str, 
        format_id: Optional[str] = None,
        progress_callback: Optional[Callable] = None
    ) -> Optional[str]:
        """Download media using yt-dlp"""
        try:
            # Configure yt-dlp options
            opts = self.ytdl_opts.copy()
            
            if format_id:
                opts['format'] = format_id
                
            # Progress hook
            def progress_hook(d):
                if progress_callback and d['status'] == 'downloading':
                    if d.get('total_bytes'):
                        percent = int(d['downloaded_bytes'] / d['total_bytes'] * 100)
                        asyncio.create_task(progress_callback(percent))
                        
            opts['progress_hooks'] = [progress_hook]
            
            # Download
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                
                if info:
                    filename = ydl.prepare_filename(info)
                    if os.path.exists(filename):
                        return filename
                        
            return None
            
        except Exception as e:
            logger.error(f"Error downloading media: {e}")
            return None
            
    async def download_direct(
        self, 
        url: str,
        progress_callback: Optional[Callable] = None
    ) -> Optional[str]:
        """Download file directly from URL"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        # Get filename from URL or headers
                        filename = self.get_filename_from_url(url, response.headers)
                        file_path = os.path.join(self.config.DOWNLOAD_DIR, filename)
                        
                        # Get total size
                        total_size = int(response.headers.get('content-length', 0))
                        downloaded = 0
                        
                        # Download with progress
                        async with aiofiles.open(file_path, 'wb') as f:
                            async for chunk in response.content.iter_chunked(self.config.CHUNK_SIZE):
                                await f.write(chunk)
                                downloaded += len(chunk)
                                
                                # Update progress
                                if progress_callback and total_size > 0:
                                    percent = int(downloaded / total_size * 100)
                                    await progress_callback(percent)
                                    
                        return file_path
                        
            return None
            
        except Exception as e:
            logger.error(f"Error downloading direct: {e}")
            return None
            
    async def get_media_formats(self, url: str) -> List[Dict[str, Any]]:
        """Get available formats for media URL"""
        try:
            opts = {
                'quiet': True,
                'no_warnings': True,
                'extract_flat': False,
                'skip_download': True
            }
            
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                
                if info and 'formats' in info:
                    formats = []
                    
                    for fmt in info['formats']:
                        if fmt.get('filesize') and fmt['filesize'] <= self.config.MAX_DOWNLOAD_SIZE:
                            formats.append({
                                'format_id': fmt['format_id'],
                                'quality': fmt.get('format_note', fmt.get('quality', 'Unknown')),
                                'ext': fmt.get('ext', 'unknown'),
                                'filesize': fmt.get('filesize'),
                                'filesize_approx': fmt.get('filesize_approx'),
                                'vcodec': fmt.get('vcodec'),
                                'acodec': fmt.get('acodec'),
                                'height': fmt.get('height'),
                                'width': fmt.get('width'),
                                'fps': fmt.get('fps')
                            })
                            
                    # Sort by quality (best first)
                    formats.sort(key=lambda x: (
                        x.get('height', 0),
                        x.get('filesize', x.get('filesize_approx', 0))
                    ), reverse=True)
                    
                    return formats
                    
        except Exception as e:
            logger.error(f"Error getting media formats: {e}")
            
        return []
        
    def get_filename_from_url(self, url: str, headers: Dict[str, str]) -> str:
        """Extract filename from URL or headers"""
        try:
            # Try to get from Content-Disposition header
            if 'content-disposition' in headers:
                content_disp = headers['content-disposition']
                filename_match = re.search(r'filename[*]?=["\']?([^"\';\r\n]+)', content_disp)
                if filename_match:
                    return filename_match.group(1)
                    
            # Get from URL
            parsed_url = urlparse(url)
            filename = os.path.basename(parsed_url.path)
            
            if filename and '.' in filename:
                return filename
                
            # Default filename
            return f"download_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
        except Exception:
            return f"download_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
    def format_file_size(self, size_bytes: int) -> str:
        """Format file size in human readable format"""
        if size_bytes == 0:
            return "0 B"
            
        size_names = ["B", "KB", "MB", "GB", "TB"]
        i = 0
        
        while size_bytes >= 1024 and i < len(size_names) - 1:
            size_bytes /= 1024.0
            i += 1
            
        return f"{size_bytes:.1f} {size_names[i]}"
        
    def create_progress_bar(self, percentage: int, length: int = 20) -> str:
        """Create a progress bar string"""
        filled_length = int(length * percentage / 100)
        bar = '█' * filled_length + '░' * (length - filled_length)
        return f"[{bar}] {percentage}%"
        
    async def cleanup_file(self, file_path: str) -> None:
        """Remove temporary file"""
        try:
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
                logger.debug(f"Cleaned up file: {file_path}")
        except Exception as e:
            logger.error(f"Error cleaning up file {file_path}: {e}")
            
    async def verify_gofile_token(self, token: str) -> Dict[str, Any]:
        """Verify GoFile.io API token"""
        try:
            headers = {'Authorization': f'Bearer {token}'}
            
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.config.GOFILE_API_BASE}/accounts/getid",
                    headers=headers
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        
                        if result.get('status') == 'ok':
                            return {
                                'valid': True,
                                'account_id': result.get('data', {}).get('id', ''),
                                'account_type': result.get('data', {}).get('tier', 'free')
                            }
                            
            return {'valid': False, 'error': 'Invalid token'}
            
        except Exception as e:
            logger.error(f"Error verifying GoFile token: {e}")
            return {'valid': False, 'error': str(e)}
            
    async def get_gofile_account_info(self, token: str) -> Dict[str, Any]:
        """Get GoFile account information"""
        try:
            verification = await self.verify_gofile_token(token)
            
            if not verification['valid']:
                return verification
                
            account_id = verification['account_id']
            headers = {'Authorization': f'Bearer {token}'}
            
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.config.GOFILE_API_BASE}/accounts/{account_id}",
                    headers=headers
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        
                        if result.get('status') == 'ok':
                            data = result.get('data', {})
                            return {
                                'valid': True,
                                'account_id': account_id,
                                'email': data.get('email', ''),
                                'tier': data.get('tier', 'free'),
                                'storage_used': data.get('storageUsed', 0),
                                'storage_limit': data.get('storageLimit', 0),
                                'files_count': data.get('filesCount', 0),
                                'root_folder': data.get('rootFolder', '')
                            }
                            
            return {'valid': False, 'error': 'Failed to get account info'}
            
        except Exception as e:
            logger.error(f"Error getting GoFile account info: {e}")
            return {'valid': False, 'error': str(e)}
            
    def validate_file_type(self, file_info: Dict[str, Any]) -> bool:
        """Validate if file type is allowed"""
        return file_info.get('type') in self.config.ALLOWED_FILE_TYPES
        
    def validate_file_size(self, size: int) -> bool:
        """Validate if file size is within limits"""
        return size <= self.config.MAX_FILE_SIZE
        
    def sanitize_filename(self, filename: str) -> str:
        """Sanitize filename for safe storage"""
        # Remove or replace unsafe characters
        sanitized = re.sub(r'[<>:"/\\|?*]', '_', filename)
        
        # Limit length
        if len(sanitized) > 255:
            name, ext = os.path.splitext(sanitized)
            sanitized = name[:250 - len(ext)] + ext
            
        return sanitized
        
    async def batch_upload_files(
        self, 
        file_paths: List[str], 
        user_id: int,
        progress_callback: Optional[Callable] = None
    ) -> List[Dict[str, Any]]:
        """Upload multiple files concurrently"""
        try:
            semaphore = asyncio.Semaphore(self.config.MAX_CONCURRENT_UPLOADS)
            
            async def upload_single(file_path: str) -> Dict[str, Any]:
                async with semaphore:
                    filename = os.path.basename(file_path)
                    return await self.upload_to_gofile(file_path, filename, user_id)
                    
            # Create tasks for all uploads
            tasks = [upload_single(file_path) for file_path in file_paths]
            
            # Execute with progress tracking
            results = []
            for i, task in enumerate(asyncio.as_completed(tasks)):
                result = await task
                results.append(result)
                
                if progress_callback:
                    progress = int((i + 1) / len(tasks) * 100)
                    await progress_callback(progress)
                    
            return results
            
        except Exception as e:
            logger.error(f"Error in batch upload: {e}")
            return []
            
    async def compress_file(self, file_path: str, quality: str = "medium") -> Optional[str]:
        """Compress file if needed (implement based on requirements)"""
        # This is a placeholder for file compression functionality
        # You would implement actual compression logic here based on file type
        return file_path
        
    async def generate_thumbnail(self, file_path: str) -> Optional[str]:
        """Generate thumbnail for media files"""
        # Placeholder for thumbnail generation
        # You would implement thumbnail generation logic here
        return None
        
    def get_mime_type(self, file_path: str) -> str:
        """Get MIME type of file"""
        import mimetypes
        mime_type, _ = mimetypes.guess_type(file_path)
        return mime_type or 'application/octet-stream'
        
    async def scan_file_safety(self, file_path: str) -> Dict[str, Any]:
        """Basic file safety scanning"""
        try:
            # Basic checks
            file_size = os.path.getsize(file_path)
            
            if file_size > self.config.MAX_FILE_SIZE:
                return {'safe': False, 'reason': 'File too large'}
                
            # Check file extension
            _, ext = os.path.splitext(file_path)
            
            # List of potentially dangerous extensions
            dangerous_exts = ['.exe', '.bat', '.cmd', '.scr', '.pif', '.com']
            
            if ext.lower() in dangerous_exts:
                return {'safe': False, 'reason': 'Potentially dangerous file type'}
                
            return {'safe': True}
            
        except Exception as e:
            logger.error(f"Error scanning file safety: {e}")
            return {'safe': False, 'reason': 'Scan failed'}
            
    def format_duration(self, seconds: int) -> str:
        """Format duration in seconds to human readable format"""
        if seconds < 60:
            return f"{seconds}s"
        elif seconds < 3600:
            minutes = seconds // 60
            secs = seconds % 60
            return f"{minutes}m {secs}s"
        else:
            hours = seconds // 3600
            minutes = (seconds % 3600) // 60
            return f"{hours}h {minutes}m"