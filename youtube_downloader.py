#!/usr/bin/env python3
"""
YouTube Downloader - A modern desktop application for downloading YouTube videos and playlists

Installation:
    pip install -U "yt-dlp[default]" customtkinter pillow

FFmpeg (optional but recommended):
    - Windows: Download from https://ffmpeg.org/download.html
    - macOS: brew install ffmpeg
    - Linux: sudo apt install ffmpeg (or equivalent)

Usage:
    python youtube_downloader.py

Author: YouTube Downloader Team
License: MIT
"""

import os
import sys
import json
import threading
import subprocess
import shutil
import queue
import time
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from typing import Optional, Dict, Any, List, Callable
from dataclasses import dataclass, field
from enum import Enum
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import webbrowser

import customtkinter as ctk
import yt_dlp
from PIL import Image, ImageTk
import urllib.request
import io


class DownloadStatus(Enum):
    QUEUED = "Queued"
    DOWNLOADING = "Downloading"
    DONE = "Done"
    ERROR = "Error"
    SKIPPED = "Skipped"
    CANCELLED = "Cancelled"


@dataclass
class VideoInfo:
    """Holds metadata for a video or playlist item"""
    url: str
    title: str = "Unknown"
    channel: str = "Unknown"
    duration: Optional[int] = None
    thumbnail: Optional[str] = None
    is_playlist: bool = False
    playlist_title: Optional[str] = None
    playlist_index: Optional[int] = None
    playlist_count: Optional[int] = None


@dataclass
class DownloadItem:
    """Represents an item in the download queue"""
    info: VideoInfo
    status: DownloadStatus = DownloadStatus.QUEUED
    progress: float = 0.0
    speed: Optional[str] = None
    eta: Optional[str] = None
    error_msg: Optional[str] = None


class Settings:
    """Manages application settings and persistence"""
    
    def __init__(self):
        self.settings_file = Path.home() / ".youtube_downloader_settings.json"
        self.defaults = {
            "theme": "dark",
            "download_folder": str(Path.home() / "Downloads" / "YouTube"),
            "quality": "best",
            "speed_limit": 0,
            "use_archive": True,
            "archive_file": str(Path.home() / ".youtube_downloader_archive.txt"),
            "window_geometry": "1400x900",
            "auto_paste": True,
            "concurrent_downloads": 3,
            "playlist_range": "",
            "audio_format": "mp3",
            "show_welcome": True
        }
        self.settings = self.load()
    
    def load(self) -> Dict[str, Any]:
        """Load settings from file or return defaults"""
        if self.settings_file.exists():
            try:
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    saved = json.load(f)
                    return {**self.defaults, **saved}
            except Exception:
                return self.defaults.copy()
        return self.defaults.copy()
    
    def save(self):
        """Save current settings to file"""
        try:
            with open(self.settings_file, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=2)
        except Exception as e:
            print(f"Failed to save settings: {e}")
    
    def get(self, key: str, default=None):
        """Get a setting value"""
        return self.settings.get(key, default)
    
    def set(self, key: str, value: Any):
        """Set a setting value and save"""
        self.settings[key] = value
        self.save()


class DownloaderService:
    """Service layer for yt-dlp operations"""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.current_download = None
        self.cancel_flag = threading.Event()
        self.ffmpeg_available = self._check_ffmpeg()
        
    def _check_ffmpeg(self) -> bool:
        """Check if FFmpeg is available"""
        try:
            result = subprocess.run(['ffmpeg', '-version'], 
                                  capture_output=True, 
                                  text=True, 
                                  timeout=2)
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False
    
    def get_base_opts(self) -> Dict[str, Any]:
        """Get base yt-dlp options"""
        opts = {
            'ignoreerrors': True,
            'no_warnings': True,
            'quiet': True,
            'no_color': True,
            'retries': 10,
            'fragment_retries': 10,
            'concurrent_fragment_downloads': 3,  # Reduced for better progress tracking
            'noplaylist': False,
            'extract_flat': False,
            'age_limit': None,
            'geo_bypass': True,
            'nocheckcertificate': True,
            'prefer_ffmpeg': self.ffmpeg_available,
            'keepvideo': False,
            'writethumbnail': False,
            'writesubtitles': False,
            'writeautomaticsub': False,
            'subtitleslangs': ['en'],
            'postprocessors': [],
            # Better progress tracking
            'noprogress': False,
            'progress_with_newline': False,
            # File handling
            'continuedl': True,
            'part': True,
            'mtime': True,
        }
        
        # Speed limit
        speed_limit = self.settings.get('speed_limit', 0)
        if speed_limit > 0:
            opts['ratelimit'] = speed_limit * 1024
        
        # Archive file for skipping downloaded items
        if self.settings.get('use_archive', True):
            archive_file = self.settings.get('archive_file')
            if archive_file:
                opts['download_archive'] = archive_file
        
        return opts
    
    def fetch_info(self, url: str, flat: bool = False) -> Optional[Dict[str, Any]]:
        """Fetch video/playlist information"""
        opts = self.get_base_opts()
        opts['extract_flat'] = flat
        opts['skip_download'] = True
        
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                return ydl.sanitize_info(info)
        except Exception as e:
            print(f"Error fetching info: {e}")
            return None
    
    def parse_video_info(self, info_dict: Dict[str, Any], 
                        playlist_info: Optional[Dict] = None) -> VideoInfo:
        """Parse yt-dlp info dict into VideoInfo object"""
        is_playlist = info_dict.get('_type') == 'playlist'
        
        if is_playlist:
            return VideoInfo(
                url=info_dict.get('webpage_url', ''),
                title=info_dict.get('title', 'Unknown Playlist'),
                channel=info_dict.get('uploader', 'Unknown'),
                is_playlist=True,
                playlist_title=info_dict.get('title'),
                playlist_count=len(info_dict.get('entries', []))
            )
        else:
            return VideoInfo(
                url=info_dict.get('webpage_url', ''),
                title=info_dict.get('title', 'Unknown'),
                channel=info_dict.get('uploader', 'Unknown'),
                duration=info_dict.get('duration'),
                thumbnail=info_dict.get('thumbnail'),
                is_playlist=False,
                playlist_title=playlist_info.get('title') if playlist_info else None,
                playlist_index=info_dict.get('playlist_index'),
                playlist_count=playlist_info.get('playlist_count') if playlist_info else None
            )
    
    def download(self, url: str, output_path: str, format_string: str,
                progress_callback: Optional[Callable] = None,
                is_audio_only: bool = False) -> bool:
        """Download a video or playlist"""
        self.cancel_flag.clear()
        
        opts = self.get_base_opts()
        opts['outtmpl'] = output_path
        
        # Format selection
        if is_audio_only:
            opts['format'] = 'bestaudio/best'
            if self.ffmpeg_available:
                audio_format = self.settings.get('audio_format', 'mp3')
                opts['postprocessors'] = [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': audio_format,
                    'preferredquality': '192',
                }]
                # Embed thumbnail for audio files
                opts['writethumbnail'] = True
                opts['postprocessors'].append({
                    'key': 'EmbedThumbnail',
                })
        else:
            if self.ffmpeg_available:
                opts['format'] = format_string
                opts['merge_output_format'] = 'mp4'
            else:
                opts['format'] = 'best'
        
        # Playlist range
        playlist_range = self.settings.get('playlist_range', '')
        if playlist_range:
            match = re.match(r'(\d+)-(\d+)', playlist_range)
            if match:
                start, end = map(int, match.groups())
                opts['playliststart'] = start
                opts['playlistend'] = end
        
        # Enhanced progress hook
        def progress_hook(d):
            if self.cancel_flag.is_set():
                raise yt_dlp.utils.DownloadError("Download cancelled by user")
            
            if progress_callback:
                try:
                    progress_callback(d)
                except Exception as e:
                    print(f"Progress callback error: {e}")
        
        # Also add a postprocessor hook for after download processing
        def postprocessor_hook(d):
            if d.get('status') == 'started':
                if progress_callback:
                    progress_callback({
                        'status': 'processing',
                        'postprocessor': d.get('postprocessor', 'unknown')
                    })
            elif d.get('status') == 'finished':
                if progress_callback:
                    progress_callback({
                        'status': 'finished',
                        'filename': d.get('filepath', 'unknown')
                    })
        
        opts['progress_hooks'] = [progress_hook]
        opts['postprocessor_hooks'] = [postprocessor_hook]
        
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                self.current_download = ydl
                ydl.download([url])
                return True
        except yt_dlp.utils.DownloadError as e:
            if "cancelled" in str(e).lower():
                return False
            raise e
        except Exception as e:
            print(f"Download error: {e}")
            return False
        finally:
            self.current_download = None
    
    def cancel_download(self):
        """Cancel current download"""
        self.cancel_flag.set()
        if self.current_download:
            try:
                self.current_download.raise_error = True
            except:
                pass


class WelcomeDialog:
    """Welcome dialog for first-time users"""
    
    def __init__(self, parent, settings: Settings):
        self.parent = parent
        self.settings = settings
        self.dialog = None
        
    def show(self):
        """Show the welcome dialog"""
        self.dialog = ctk.CTkToplevel(self.parent)
        self.dialog.title("Welcome to YouTube Downloader")
        self.dialog.geometry("600x700")
        self.dialog.transient(self.parent)
        self.dialog.grab_set()
        
        # Center the dialog
        self.dialog.update_idletasks()
        x = (self.dialog.winfo_screenwidth() // 2) - (600 // 2)
        y = (self.dialog.winfo_screenheight() // 2) - (700 // 2)
        self.dialog.geometry(f"600x700+{x}+{y}")
        
        # Main container
        main_frame = ctk.CTkScrollableFrame(self.dialog)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Welcome header
        header_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 20))
        
        title_label = ctk.CTkLabel(header_frame, text="🎥 Welcome to YouTube Downloader!",
                                   font=ctk.CTkFont(size=28, weight="bold"))
        title_label.pack(pady=(0, 10))
        
        subtitle_label = ctk.CTkLabel(header_frame, 
                                      text="Your modern, feature-rich YouTube downloading companion",
                                      font=ctk.CTkFont(size=14), text_color="gray")
        subtitle_label.pack()
        
        # Features section
        features_frame = ctk.CTkFrame(main_frame)
        features_frame.pack(fill="x", pady=(0, 20))
        
        features_title = ctk.CTkLabel(features_frame, text="✨ Key Features",
                                      font=ctk.CTkFont(size=20, weight="bold"))
        features_title.pack(anchor="w", padx=20, pady=(20, 10))
        
        features = [
            ("🎬", "Single Videos & Playlists", "Download individual videos or entire playlists"),
            ("🎵", "Audio Extraction", "Extract MP3 audio with embedded thumbnails"),
            ("⚙️", "Quality Control", "Choose from Best, 1080p, 720p, 480p, 360p"),
            ("📊", "Real-time Progress", "Live progress bars with speed and ETA"),
            ("🎯", "Smart Features", "Playlist ranges, skip downloaded, speed limiting"),
            ("🌙", "Modern Interface", "Dark/Light themes with responsive design")
        ]
        
        for icon, title, desc in features:
            feature_frame = ctk.CTkFrame(features_frame, fg_color="transparent")
            feature_frame.pack(fill="x", padx=20, pady=5)
            
            icon_label = ctk.CTkLabel(feature_frame, text=icon, font=ctk.CTkFont(size=20))
            icon_label.pack(side="left", padx=(0, 15))
            
            text_frame = ctk.CTkFrame(feature_frame, fg_color="transparent")
            text_frame.pack(side="left", fill="x", expand=True)
            
            title_label = ctk.CTkLabel(text_frame, text=title, 
                                       font=ctk.CTkFont(size=14, weight="bold"),
                                       anchor="w")
            title_label.pack(anchor="w")
            
            desc_label = ctk.CTkLabel(text_frame, text=desc, 
                                      font=ctk.CTkFont(size=12),
                                      text_color="gray", anchor="w")
            desc_label.pack(anchor="w")
        
        # Quick start section
        start_frame = ctk.CTkFrame(main_frame)
        start_frame.pack(fill="x", pady=(0, 20))
        
        start_title = ctk.CTkLabel(start_frame, text="🚀 Quick Start Guide",
                                   font=ctk.CTkFont(size=20, weight="bold"))
        start_title.pack(anchor="w", padx=20, pady=(20, 10))
        
        steps = [
            "1. Paste a YouTube URL in the input field",
            "2. Click 'Fetch Info' to preview content",
            "3. Choose your preferred quality and output folder",
            "4. Click 'Download Video' or 'Download Audio (MP3)'",
            "5. Watch the real-time progress and enjoy!"
        ]
        
        for step in steps:
            step_label = ctk.CTkLabel(start_frame, text=step,
                                      font=ctk.CTkFont(size=13),
                                      anchor="w")
            step_label.pack(anchor="w", padx=20, pady=2)
        
        # FFmpeg info
        ffmpeg_frame = ctk.CTkFrame(main_frame)
        ffmpeg_frame.pack(fill="x", pady=(0, 20))
        
        ffmpeg_title = ctk.CTkLabel(ffmpeg_frame, text="⚡ FFmpeg Enhancement",
                                    font=ctk.CTkFont(size=18, weight="bold"))
        ffmpeg_title.pack(anchor="w", padx=20, pady=(20, 10))
        
        ffmpeg_detected = "✅ FFmpeg detected - Full features available!" if subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0 else "⚠️ FFmpeg not found"
        
        ffmpeg_status = ctk.CTkLabel(ffmpeg_frame, text=ffmpeg_detected,
                                     font=ctk.CTkFont(size=14, weight="bold"),
                                     text_color="green" if "detected" in ffmpeg_detected else "orange")
        ffmpeg_status.pack(anchor="w", padx=20, pady=2)
        
        if "not found" in ffmpeg_detected:
            ffmpeg_help = ctk.CTkLabel(ffmpeg_frame, 
                                       text="For best video+audio merging and MP3 conversion:\n"
                                            "• Windows: Download from ffmpeg.org\n"
                                            "• macOS: brew install ffmpeg\n"
                                            "• Linux: sudo apt install ffmpeg",
                                       font=ctk.CTkFont(size=12),
                                       text_color="gray", justify="left")
            ffmpeg_help.pack(anchor="w", padx=20, pady=5)
        
        # Legal notice
        legal_frame = ctk.CTkFrame(main_frame)
        legal_frame.pack(fill="x", pady=(0, 20))
        
        legal_title = ctk.CTkLabel(legal_frame, text="⚖️ Important Legal Notice",
                                   font=ctk.CTkFont(size=16, weight="bold"))
        legal_title.pack(anchor="w", padx=20, pady=(15, 10))
        
        legal_text = ctk.CTkLabel(legal_frame,
                                  text="Only download content when you have the rights or permission to do so.\n"
                                       "Always respect YouTube's Terms of Service and copyright laws.\n"
                                       "This tool is intended for personal and educational use only.",
                                  font=ctk.CTkFont(size=12),
                                  text_color="orange", justify="left")
        legal_text.pack(anchor="w", padx=20, pady=(0, 15))
        
        # Buttons
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(fill="x", pady=20)
        
        # Don't show again checkbox
        self.show_again_var = tk.BooleanVar(value=True)
        show_again_check = ctk.CTkCheckBox(button_frame, text="Show this welcome screen next time",
                                           variable=self.show_again_var)
        show_again_check.pack(side="left", padx=20)
        
        # Buttons
        button_container = ctk.CTkFrame(button_frame, fg_color="transparent")
        button_container.pack(side="right", padx=20)
        
        help_btn = ctk.CTkButton(button_container, text="📖 View Documentation",
                                 command=self.open_help, width=150)
        help_btn.pack(side="left", padx=(0, 10))
        
        start_btn = ctk.CTkButton(button_container, text="🚀 Get Started",
                                  command=self.close_dialog, width=120,
                                  font=ctk.CTkFont(weight="bold"))
        start_btn.pack(side="left")
        
        # Handle close button
        self.dialog.protocol("WM_DELETE_WINDOW", self.close_dialog)
        
    def open_help(self):
        """Open help documentation"""
        # You can replace this with actual documentation URL
        webbrowser.open("https://github.com/yt-dlp/yt-dlp")
        
    def close_dialog(self):
        """Close the welcome dialog"""
        # Save preference
        self.settings.set('show_welcome', self.show_again_var.get())
        
        # Close dialog
        if self.dialog:
            self.dialog.grab_release()
            self.dialog.destroy()


class YouTubeDownloaderApp:
    """Main application class"""
    
    def __init__(self):
        self.settings = Settings()
        self.downloader = DownloaderService(self.settings)
        self.download_queue = queue.Queue()
        self.current_items: List[DownloadItem] = []
        self.download_thread = None
        self.is_downloading = False
        
        # Setup GUI
        self.setup_window()
        self.setup_ui()
        self.apply_theme()
        
        # Show welcome dialog for first-time users
        if self.settings.get('show_welcome', True):
            self.root.after(500, self.show_welcome)
        
        # Auto-paste from clipboard on startup
        if self.settings.get('auto_paste', True):
            self.root.after(1000, self.check_clipboard)
        
        # Start the GUI
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.root.mainloop()
    
    def setup_window(self):
        """Initialize main window"""
        ctk.set_appearance_mode(self.settings.get('theme', 'dark'))
        ctk.set_default_color_theme("blue")
        
        self.root = ctk.CTk()
        self.root.title("YouTube Downloader - Modern Video & Playlist Downloader")
        
        # Set window size and center
        geometry = self.settings.get('window_geometry', '1400x900')
        self.root.geometry(geometry)
        
        # Center window
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (width // 2)
        y = (self.root.winfo_screenheight() // 2) - (height // 2)
        self.root.geometry(f'{width}x{height}+{x}+{y}')
        
        # Configure grid
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(0, weight=1)
        
        # Set minimum size
        self.root.minsize(1200, 700)
    
    def show_welcome(self):
        """Show welcome dialog"""
        welcome = WelcomeDialog(self.root, self.settings)
        welcome.show()
    
    def setup_ui(self):
        """Create all UI elements with improved two-column design"""
        # Main container with horizontal layout - no padding to reach screen edges
        main_container = ctk.CTkFrame(self.root)
        main_container.pack(fill="both", expand=True, padx=10, pady=10)
        main_container.grid_columnconfigure(0, weight=3)  # Left column (main content) - 3/4 width  
        main_container.grid_columnconfigure(1, weight=1)  # Right column (sidebar) - 1/4 width
        main_container.grid_rowconfigure(0, weight=1)
        
        # Left column - Main content area with more space
        left_frame = ctk.CTkScrollableFrame(main_container)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 5), pady=0)
        
        # Right column - Sidebar with progress and log (extends to edge)
        right_frame = ctk.CTkFrame(main_container)
        right_frame.grid(row=0, column=1, sticky="nsew", padx=(5, 0), pady=0)
        right_frame.grid_rowconfigure(1, weight=1)  # Make log area expandable
        
        # === LEFT COLUMN CONTENT ===
        
        # Header card
        self.create_header_card(left_frame)
        
        # URL input card
        self.create_url_card(left_frame)
        
        # Content info card (initially hidden)
        self.info_card = ctk.CTkFrame(left_frame)
        self.info_card.grid_columnconfigure(0, weight=1)
        
        # Card title for info
        info_title_label = ctk.CTkLabel(self.info_card, text="📋 Content Information", 
                                        font=ctk.CTkFont(size=18, weight="bold"))
        info_title_label.grid(row=0, column=0, sticky="w", padx=25, pady=(20, 10))
        
        self.info_label = ctk.CTkLabel(self.info_card, text="", justify="left",
                                       font=ctk.CTkFont(size=14))
        self.info_label.grid(row=1, column=0, sticky="w", padx=25, pady=(0, 20))
        
        # Settings card
        self.create_settings_card(left_frame)
        
        # Download controls card
        self.create_download_card(left_frame)
        
        # Playlist table card (initially hidden)
        self.playlist_card = ctk.CTkFrame(left_frame)
        self.playlist_scroll = ctk.CTkScrollableFrame(self.playlist_card, height=250)
        
        # === RIGHT COLUMN CONTENT ===
        
        # Progress tracking section
        self.create_progress_sidebar(right_frame)
        
        # Activity log section
        self.create_log_sidebar(right_frame)
        
        # Initial log messages
        self.log("🎥 YouTube Downloader ready!")
        self.log(f"🔧 FFmpeg: {'Available ✅' if self.downloader.ffmpeg_available else 'Not found ⚠️'}")
        self.log(f"📁 Output folder: {self.settings.get('download_folder')}")
    
    def create_header_card(self, parent):
        """Create the header card with title and status"""
        header_card = ctk.CTkFrame(parent)
        header_card.pack(fill="x", pady=(0, 15))
        
        # Title section
        title_frame = ctk.CTkFrame(header_card, fg_color="transparent")
        title_frame.pack(fill="x", padx=25, pady=20)
        
        title_label = ctk.CTkLabel(title_frame, text="🎥 YouTube Downloader", 
                                   font=ctk.CTkFont(size=32, weight="bold"))
        title_label.pack(anchor="w")
        
        subtitle_label = ctk.CTkLabel(title_frame, 
                                      text="Download videos and playlists with modern interface and advanced features",
                                      font=ctk.CTkFont(size=14), text_color="gray")
        subtitle_label.pack(anchor="w", pady=(5, 0))
        
        # Status indicators
        status_frame = ctk.CTkFrame(header_card, fg_color="transparent")
        status_frame.pack(fill="x", padx=25, pady=(0, 20))
        
        # FFmpeg status
        ffmpeg_color = "green" if self.downloader.ffmpeg_available else "orange"
        ffmpeg_text = "✅ FFmpeg Available - Full Features" if self.downloader.ffmpeg_available else "⚠️ FFmpeg Not Found - Limited Features"
        ffmpeg_status = ctk.CTkLabel(status_frame, text=ffmpeg_text,
                                     font=ctk.CTkFont(size=12, weight="bold"),
                                     text_color=ffmpeg_color)
        ffmpeg_status.pack(side="left")
        
        # Theme toggle and help
        controls_frame = ctk.CTkFrame(status_frame, fg_color="transparent")
        controls_frame.pack(side="right")
        
        help_btn = ctk.CTkButton(controls_frame, text="❓ Help", width=70,
                                 command=self.show_help)
        help_btn.pack(side="right", padx=(10, 0))
        
        self.theme_btn = ctk.CTkButton(controls_frame, text="🌙" if self.settings.get('theme') == 'dark' else "☀️",
                                       width=50, command=self.toggle_theme)
        self.theme_btn.pack(side="right")
        
        # Legal disclaimer
        disclaimer_frame = ctk.CTkFrame(header_card, fg_color=("gray90", "gray20"))
        disclaimer_frame.pack(fill="x", padx=25, pady=(0, 15))
        
        disclaimer = ctk.CTkLabel(disclaimer_frame, 
                                 text="⚖️ Legal Notice: Only download content when you have rights/permission. Respect YouTube's ToS and copyright laws.",
                                 font=ctk.CTkFont(size=11), text_color="orange", wraplength=800)
        disclaimer.pack(padx=15, pady=10)
    
    def create_url_card(self, parent):
        """Create the URL input card"""
        url_card = ctk.CTkFrame(parent)
        url_card.pack(fill="x", pady=(0, 15))
        
        # Card title
        title_label = ctk.CTkLabel(url_card, text="🔗 URL Input", 
                                   font=ctk.CTkFont(size=18, weight="bold"))
        title_label.pack(anchor="w", padx=25, pady=(20, 10))
        
        # URL input section
        url_frame = ctk.CTkFrame(url_card, fg_color="transparent")
        url_frame.pack(fill="x", padx=25, pady=(0, 20))
        url_frame.grid_columnconfigure(0, weight=1)
        
        self.url_entry = ctk.CTkEntry(url_frame, 
                                      placeholder_text="🔗 Paste YouTube video or playlist URL here... (Auto-paste enabled)",
                                      font=ctk.CTkFont(size=14), height=40)
        self.url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        
        self.fetch_btn = ctk.CTkButton(url_frame, text="📋 Fetch Info", width=120,
                                       font=ctk.CTkFont(size=14, weight="bold"),
                                       height=40, command=self.fetch_info)
        self.fetch_btn.grid(row=0, column=1)
    
    def create_settings_card(self, parent):
        """Create the settings card"""
        settings_card = ctk.CTkFrame(parent)
        settings_card.pack(fill="x", pady=(0, 15))
        
        # Card title
        title_label = ctk.CTkLabel(settings_card, text="⚙️ Download Settings", 
                                   font=ctk.CTkFont(size=18, weight="bold"))
        title_label.pack(anchor="w", padx=25, pady=(20, 15))
        
        # Quality and output section
        main_settings_frame = ctk.CTkFrame(settings_card, fg_color="transparent")
        main_settings_frame.pack(fill="x", padx=25, pady=(0, 15))
        main_settings_frame.grid_columnconfigure(1, weight=1)
        
        # Quality selector
        quality_label = ctk.CTkLabel(main_settings_frame, text="🎯 Quality:",
                                     font=ctk.CTkFont(size=14, weight="bold"))
        quality_label.grid(row=0, column=0, sticky="w", padx=(0, 15), pady=5)
        
        self.quality_var = tk.StringVar(value=self.settings.get('quality', 'best'))
        self.quality_combo = ctk.CTkComboBox(main_settings_frame, 
                                             values=["best", "1440p", "1080p", "720p", "480p", "360p"],
                                             variable=self.quality_var,
                                             width=140, font=ctk.CTkFont(size=13))
        self.quality_combo.grid(row=0, column=1, sticky="w", padx=(0, 30))
        
        # Output folder
        folder_label = ctk.CTkLabel(main_settings_frame, text="📁 Output Folder:",
                                    font=ctk.CTkFont(size=14, weight="bold"))
        folder_label.grid(row=0, column=2, sticky="w", padx=(0, 15))
        
        folder_frame = ctk.CTkFrame(main_settings_frame, fg_color="transparent")
        folder_frame.grid(row=0, column=3, sticky="ew", padx=(0, 20))
        folder_frame.grid_columnconfigure(0, weight=1)
        
        self.folder_var = tk.StringVar(value=self.settings.get('download_folder'))
        self.folder_entry = ctk.CTkEntry(folder_frame, textvariable=self.folder_var,
                                         font=ctk.CTkFont(size=12))
        self.folder_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        
        self.browse_btn = ctk.CTkButton(folder_frame, text="📂", width=40,
                                        command=self.browse_folder)
        self.browse_btn.grid(row=0, column=1, padx=(0, 5))
        
        self.open_folder_btn = ctk.CTkButton(folder_frame, text="🔍", width=40,
                                             command=self.open_output_folder)
        self.open_folder_btn.grid(row=0, column=2)
        
        # Advanced settings
        advanced_frame = ctk.CTkFrame(settings_card, fg_color=("gray95", "gray15"))
        advanced_frame.pack(fill="x", padx=25, pady=(0, 20))
        
        advanced_label = ctk.CTkLabel(advanced_frame, text="🔧 Advanced Options", 
                                      font=ctk.CTkFont(size=16, weight="bold"))
        advanced_label.pack(anchor="w", padx=20, pady=(15, 10))
        
        adv_controls = ctk.CTkFrame(advanced_frame, fg_color="transparent")
        adv_controls.pack(fill="x", padx=20, pady=(0, 15))
        
        # Playlist range
        range_label = ctk.CTkLabel(adv_controls, text="📋 Playlist Range:",
                                   font=ctk.CTkFont(size=13))
        range_label.grid(row=0, column=0, sticky="w", padx=(0, 10), pady=5)
        
        self.range_var = tk.StringVar(value=self.settings.get('playlist_range', ''))
        self.range_entry = ctk.CTkEntry(adv_controls, textvariable=self.range_var, 
                                        width=100, placeholder_text="e.g., 1-10")
        self.range_entry.grid(row=0, column=1, padx=(0, 30))
        
        # Speed limit
        speed_label = ctk.CTkLabel(adv_controls, text="🚀 Speed Limit (KB/s):",
                                   font=ctk.CTkFont(size=13))
        speed_label.grid(row=0, column=2, sticky="w", padx=(0, 10))
        
        self.speed_var = tk.StringVar(value=str(self.settings.get('speed_limit', 0)))
        self.speed_entry = ctk.CTkEntry(adv_controls, textvariable=self.speed_var, 
                                        width=80, placeholder_text="0=unlimited")
        self.speed_entry.grid(row=0, column=3, padx=(0, 30))
        
        # Archive checkbox
        self.archive_var = tk.BooleanVar(value=self.settings.get('use_archive', True))
        self.archive_check = ctk.CTkCheckBox(adv_controls, text="📄 Skip Downloaded", 
                                             variable=self.archive_var,
                                             font=ctk.CTkFont(size=13))
        self.archive_check.grid(row=0, column=4)
    
    def create_download_card(self, parent):
        """Create the download controls card"""
        download_card = ctk.CTkFrame(parent)
        download_card.pack(fill="x", pady=(0, 15))
        
        # Card title
        title_label = ctk.CTkLabel(download_card, text="⬬ Download Controls", 
                                   font=ctk.CTkFont(size=18, weight="bold"))
        title_label.pack(anchor="w", padx=25, pady=(20, 15))
        
        # Download buttons
        button_frame = ctk.CTkFrame(download_card, fg_color="transparent")
        button_frame.pack(fill="x", padx=25, pady=(0, 20))
        
        self.download_video_btn = ctk.CTkButton(button_frame, text="🎬 Download Video",
                                                height=50, width=200,
                                                font=ctk.CTkFont(size=16, weight="bold"),
                                                command=lambda: self.start_download(False))
        self.download_video_btn.pack(side="left", padx=(0, 15))
        
        self.download_audio_btn = ctk.CTkButton(button_frame, text="🎵 Download Audio (MP3)",
                                                height=50, width=220,
                                                font=ctk.CTkFont(size=16, weight="bold"),
                                                fg_color=("green", "darkgreen"),
                                                hover_color=("darkgreen", "green"),
                                                command=lambda: self.start_download(True))
        self.download_audio_btn.pack(side="left", padx=(0, 15))
        
        self.cancel_btn = ctk.CTkButton(button_frame, text="⏹️ Cancel", 
                                        height=50, width=120,
                                        font=ctk.CTkFont(size=16, weight="bold"),
                                        fg_color=("red", "darkred"), 
                                        hover_color=("darkred", "red"),
                                        command=self.cancel_download, state="disabled")
        self.cancel_btn.pack(side="left")
    
    def create_progress_sidebar(self, parent):
        """Create the progress tracking section in sidebar"""
        # Progress card - reduced padding to maximize space
        progress_card = ctk.CTkFrame(parent)
        progress_card.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        progress_card.grid_columnconfigure(0, weight=1)
        
        # Card title
        title_label = ctk.CTkLabel(progress_card, text="📊 Progress", 
                                   font=ctk.CTkFont(size=16, weight="bold"))
        title_label.grid(row=0, column=0, sticky="w", padx=12, pady=(15, 10))
        
        # Current status
        self.progress_label = ctk.CTkLabel(progress_card, text="🟢 Ready to download", 
                                           font=ctk.CTkFont(size=12), wraplength=300)
        self.progress_label.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))
        
        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(progress_card, height=12)
        self.progress_bar.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 15))
        self.progress_bar.set(0)
        
        # Download stats
        self.stats_frame = ctk.CTkFrame(progress_card, fg_color="transparent")
        self.stats_frame.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 15))
        
        # Speed indicator
        self.speed_label = ctk.CTkLabel(self.stats_frame, text="Speed: --", 
                                        font=ctk.CTkFont(size=11), text_color="gray")
        self.speed_label.pack(anchor="w", pady=1)
        
        # ETA indicator
        self.eta_label = ctk.CTkLabel(self.stats_frame, text="ETA: --", 
                                      font=ctk.CTkFont(size=11), text_color="gray")
        self.eta_label.pack(anchor="w", pady=1)
        
        # Downloaded indicator
        self.downloaded_label = ctk.CTkLabel(self.stats_frame, text="Downloaded: --", 
                                             font=ctk.CTkFont(size=11), text_color="gray")
        self.downloaded_label.pack(anchor="w", pady=1)
    
    def create_log_sidebar(self, parent):
        """Create the activity log section in sidebar"""
        # Log card - reduced padding, extends to edges
        log_card = ctk.CTkFrame(parent)
        log_card.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(1, weight=1)
        
        # Card title with clear button
        title_frame = ctk.CTkFrame(log_card, fg_color="transparent")
        title_frame.grid(row=0, column=0, sticky="ew", padx=12, pady=(15, 8))
        title_frame.grid_columnconfigure(0, weight=1)
        
        title_label = ctk.CTkLabel(title_frame, text="📋 Activity Log", 
                                   font=ctk.CTkFont(size=16, weight="bold"))
        title_label.grid(row=0, column=0, sticky="w")
        
        clear_btn = ctk.CTkButton(title_frame, text="🗑️", width=30, height=25,
                                  command=self.clear_log)
        clear_btn.grid(row=0, column=1, sticky="e")
        
        # Log console - maximized space usage
        self.log_text = ctk.CTkTextbox(log_card, font=ctk.CTkFont(size=10))
        self.log_text.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 15))
    
    def show_help(self):
        """Show help dialog"""
        help_dialog = ctk.CTkToplevel(self.root)
        help_dialog.title("Help - YouTube Downloader")
        help_dialog.geometry("500x400")
        help_dialog.transient(self.root)
        
        help_text = """
🎥 YouTube Downloader - Help

📋 Basic Usage:
1. Paste a YouTube URL (video or playlist)
2. Click "Fetch Info" to preview
3. Choose quality and output folder
4. Click download button

🎯 Quality Options:
• Best: Highest available quality
• 1440p, 1080p, 720p, etc: Specific resolutions
• Audio: MP3 extraction with thumbnails

🔧 Advanced Features:
• Playlist Range: Download specific videos (e.g., "1-10")
• Speed Limit: Limit bandwidth (0 = unlimited)
• Skip Downloaded: Avoid re-downloading
• Archive: Maintains download history

⚡ FFmpeg Benefits:
• Better video+audio merging
• MP3 conversion with thumbnails
• Higher quality output formats

📁 Output Structure:
• Videos: /Downloads/YouTube/VideoTitle.mp4
• Playlists: /Downloads/YouTube/PlaylistName/VideoTitle.mp4

⚖️ Legal: Only download content you have rights to use!
        """
        
        help_label = ctk.CTkLabel(help_dialog, text=help_text, 
                                  justify="left", font=ctk.CTkFont(size=12))
        help_label.pack(padx=20, pady=20, fill="both", expand=True)
        
        close_btn = ctk.CTkButton(help_dialog, text="Close", 
                                  command=help_dialog.destroy)
        close_btn.pack(pady=10)
    
    def clear_log(self):
        """Clear the activity log"""
        self.log_text.delete(1.0, tk.END)
        self.log("📋 Activity log cleared")
    
    def apply_theme(self):
        """Apply current theme settings"""
        theme = self.settings.get('theme', 'dark')
        ctk.set_appearance_mode(theme)
        
        # Update theme button
        if hasattr(self, 'theme_btn'):
            self.theme_btn.configure(text="🌙" if theme == 'dark' else "☀️")
    
    def toggle_theme(self):
        """Toggle between light and dark theme"""
        current = self.settings.get('theme', 'dark')
        new_theme = 'light' if current == 'dark' else 'dark'
        self.settings.set('theme', new_theme)
        self.apply_theme()
        self.log(f"🎨 Theme changed to {new_theme} mode")
    
    def browse_folder(self):
        """Open folder browser dialog"""
        folder = filedialog.askdirectory(initialdir=self.folder_var.get())
        if folder:
            self.folder_var.set(folder)
            self.settings.set('download_folder', folder)
            self.log(f"📁 Output folder changed to: {folder}")
    
    def open_output_folder(self):
        """Open the output folder in file explorer"""
        folder = self.folder_var.get()
        if not os.path.exists(folder):
            os.makedirs(folder, exist_ok=True)
        
        if sys.platform == 'win32':
            os.startfile(folder)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', folder])
        else:
            subprocess.Popen(['xdg-open', folder])
        
        self.log(f"🔍 Opened folder: {folder}")
    
    def check_clipboard(self):
        """Check clipboard for YouTube URL"""
        try:
            clipboard = self.root.clipboard_get()
            if clipboard and ('youtube.com' in clipboard or 'youtu.be' in clipboard):
                self.url_entry.delete(0, tk.END)
                self.url_entry.insert(0, clipboard)
                self.log("📋 Auto-pasted YouTube URL from clipboard")
        except:
            pass
    
    def log(self, message: str):
        """Add message to log console with timestamp"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.see(tk.END)
    
    def fetch_info(self):
        """Fetch and display video/playlist information"""
        url = self.url_entry.get().strip()
        if not url:
            messagebox.showwarning("Warning", "Please enter a YouTube URL")
            return
        
        self.log(f"🔍 Fetching info for: {url}")
        self.fetch_btn.configure(state="disabled", text="⏳ Fetching...")
        
        def fetch_thread():
            try:
                info = self.downloader.fetch_info(url)
                if info:
                    self.root.after(0, self.display_info, info)
                else:
                    self.root.after(0, lambda: self.log("❌ Failed to fetch info - Check URL"))
            except Exception as e:
                self.root.after(0, lambda: self.log(f"❌ Error: {str(e)}"))
            finally:
                self.root.after(0, lambda: self.fetch_btn.configure(state="normal", text="📋 Fetch Info"))
        
        threading.Thread(target=fetch_thread, daemon=True).start()
    
    def display_info(self, info: Dict[str, Any]):
        """Display fetched video/playlist information"""
        is_playlist = info.get('_type') == 'playlist'
        
        # Show info card - just pack it normally since it's already positioned
        self.info_card.pack(fill="x", pady=(0, 15))
        
        if is_playlist:
            title = info.get('title', 'Unknown Playlist')
            count = len(info.get('entries', []))
            uploader = info.get('uploader', 'Unknown')
            
            info_text = f"📁 Playlist: {title}\n👤 Channel: {uploader}\n📊 Videos: {count}"
            
            self.log(f"✅ Playlist detected: {title} ({count} videos)")
            
            # Show playlist items
            self.show_playlist_items(info.get('entries', []))
        else:
            title = info.get('title', 'Unknown')
            uploader = info.get('uploader', 'Unknown')
            duration = info.get('duration', 0)
            
            duration_str = f"{duration // 60}:{duration % 60:02d}" if duration else "Unknown"
            
            info_text = f"🎬 Video: {title}\n👤 Channel: {uploader}\n⏱️ Duration: {duration_str}"
            
            self.log(f"✅ Video detected: {title}")
            
            # Hide playlist card if shown
            self.playlist_card.pack_forget()
        
        self.info_label.configure(text=info_text)
    
    def show_playlist_items(self, entries: List[Dict]):
        """Display playlist items in a table"""
        # Clear existing items
        for widget in self.playlist_scroll.winfo_children():
            widget.destroy()
        
        # Show card
        self.playlist_card.pack(fill="x", pady=(0, 15))
        
        # Card title
        title_label = ctk.CTkLabel(self.playlist_card, text="📋 Playlist Contents", 
                                   font=ctk.CTkFont(size=18, weight="bold"))
        title_label.pack(anchor="w", padx=25, pady=(20, 10))
        
        self.playlist_scroll.pack(fill="x", padx=25, pady=(0, 20))
        
        # Headers
        header_frame = ctk.CTkFrame(self.playlist_scroll)
        header_frame.pack(fill="x", pady=(0, 5))
        
        headers = ["#", "Title", "Duration", "Status"]
        for i, header in enumerate(headers):
            label = ctk.CTkLabel(header_frame, text=header, 
                                font=ctk.CTkFont(size=14, weight="bold"))
            label.grid(row=0, column=i, padx=10, pady=10, sticky="w")
        
        # Items
        self.playlist_items = []
        for idx, entry in enumerate(entries[:50], 1):  # Limit display to 50 items
            item_frame = ctk.CTkFrame(self.playlist_scroll)
            item_frame.pack(fill="x", pady=2)
            
            # Index
            ctk.CTkLabel(item_frame, text=str(idx), width=40).grid(row=0, column=0, padx=10, pady=5)
            
            # Title
            title = entry.get('title', 'Unknown')[:60]
            title_label = ctk.CTkLabel(item_frame, text=title, anchor="w")
            title_label.grid(row=0, column=1, padx=10, pady=5, sticky="w")
            
            # Duration
            duration = entry.get('duration', 0)
            duration_str = f"{duration // 60}:{duration % 60:02d}" if duration else "-"
            ctk.CTkLabel(item_frame, text=duration_str, width=60).grid(row=0, column=2, padx=10, pady=5)
            
            # Status
            status_label = ctk.CTkLabel(item_frame, text="⏳ Ready", width=100)
            status_label.grid(row=0, column=3, padx=10, pady=5)
            
            self.playlist_items.append(status_label)
    
    def get_format_string(self, quality: str, is_audio: bool = False) -> str:
        """Convert quality selection to yt-dlp format string"""
        if is_audio:
            return 'bestaudio/best'
        
        if not self.downloader.ffmpeg_available:
            # Without FFmpeg, can't merge video+audio, use single format
            if quality == 'best':
                return 'best'
            else:
                # Try to get specific quality single format
                height = quality.rstrip('p')
                if height.isdigit():
                    return f'best[height<={height}]/best'
                return 'best'
        
        # With FFmpeg available, use cleaner format selection
        quality_map = {
            'best': 'bestvideo+bestaudio/best',
            '1440p': 'bestvideo[height<=1440]+bestaudio/bestvideo[height<=1440]+bestaudio/best',
            '1080p': 'bestvideo[height<=1080]+bestaudio/bestvideo[height<=1080]+bestaudio/best',
            '720p': 'bestvideo[height<=720]+bestaudio/bestvideo[height<=720]+bestaudio/best',
            '480p': 'bestvideo[height<=480]+bestaudio/bestvideo[height<=480]+bestaudio/best',
            '360p': 'bestvideo[height<=360]+bestaudio/bestvideo[height<=360]+bestaudio/best'
        }
        
        return quality_map.get(quality, 'bestvideo+bestaudio/best')
    
    def start_download(self, is_audio: bool = False):
        """Start download process"""
        url = self.url_entry.get().strip()
        if not url:
            messagebox.showwarning("Warning", "Please enter a YouTube URL")
            return
        
        if self.is_downloading:
            messagebox.showinfo("Info", "Download already in progress")
            return
        
        # Save settings
        self.settings.set('quality', self.quality_var.get())
        self.settings.set('download_folder', self.folder_var.get())
        self.settings.set('playlist_range', self.range_var.get())
        self.settings.set('use_archive', self.archive_var.get())
        
        try:
            speed_limit = int(self.speed_var.get())
            self.settings.set('speed_limit', speed_limit)
        except ValueError:
            self.speed_var.set("0")
            self.settings.set('speed_limit', 0)
        
        # Prepare download
        self.is_downloading = True
        self.download_video_btn.configure(state="disabled")
        self.download_audio_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress_bar.set(0)
        
        # Reset progress display
        self.update_progress(0, "🚀 Initializing...", "Starting", "Calculating...", "Preparing...")
        
        # Get format
        quality = self.quality_var.get()
        format_string = self.get_format_string(quality, is_audio)
        
        # Log
        mode = "🎵 audio (MP3)" if is_audio else f"🎬 video ({quality})"
        self.log(f"🚀 Starting download: {mode}")
        self.log(f"📋 URL: {url}")
        self.log(f"🎯 Quality: {quality}")
        self.log(f"📁 Output: {self.folder_var.get()}")
        
        # Start periodic progress checker
        self.start_progress_monitor()
        
        # Start download thread
        self.download_thread = threading.Thread(
            target=self.download_worker,
            args=(url, format_string, is_audio),
            daemon=True
        )
        self.download_thread.start()
    
    def start_progress_monitor(self):
        """Start a background monitor for download progress"""
        def monitor():
            while self.is_downloading:
                time.sleep(2)  # Check every 2 seconds
                if self.is_downloading:
                    # Simple heartbeat to show we're still working
                    self.root.after(0, lambda: None)  # Keep UI responsive
        
        monitor_thread = threading.Thread(target=monitor, daemon=True)
        monitor_thread.start()
    
    def download_worker(self, url: str, format_string: str, is_audio: bool):
        """Worker thread for downloading"""
        try:
            # Create output path
            output_folder = self.folder_var.get()
            os.makedirs(output_folder, exist_ok=True)
            
            # Check if playlist
            info = self.downloader.fetch_info(url, flat=True)
            if not info:
                raise Exception("Failed to fetch video information")
            
            is_playlist = info.get('_type') == 'playlist'
            
            if is_playlist:
                # Download playlist with better naming
                safe_playlist_name = '%(playlist_title).100B'  # Limit to 100 bytes for filesystem
                safe_video_name = '%(title).100B'  # Limit to 100 bytes for filesystem
                output_template = os.path.join(output_folder, safe_playlist_name, f'{safe_video_name}.%(ext)s')
                self.download_playlist(url, output_template, format_string, is_audio, info)
            else:
                # Download single video with better naming
                safe_video_name = '%(title).100B'  # Limit to 100 bytes for filesystem
                output_template = os.path.join(output_folder, f'{safe_video_name}.%(ext)s')
                self.download_single(url, output_template, format_string, is_audio)
            
            self.root.after(0, lambda: self.log("🎉 Download completed successfully!"))
            
        except Exception as e:
            self.root.after(0, lambda: self.log(f"❌ Download failed: {str(e)}"))
        finally:
            self.root.after(0, self.download_finished)
    
    def download_single(self, url: str, output_template: str, format_string: str, is_audio: bool):
        """Download a single video"""
        def progress_callback(d):
            try:
                status = d.get('status', '')
                
                if status == 'downloading':
                    # Handle both regular and fragment downloads
                    downloaded = d.get('downloaded_bytes', 0)
                    total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
                    
                    # For fragment downloads, use fragment info
                    if not total:
                        frag_count = d.get('fragment_count', 0)
                        frag_index = d.get('fragment_index', 0)
                        if frag_count > 0:
                            percent = (frag_index / frag_count) * 100
                            status_text = f"⬇️ Fragment {frag_index}/{frag_count}"
                        else:
                            percent = 0
                            status_text = "⬇️ Downloading..."
                    else:
                        percent = (downloaded / total) * 100 if total > 0 else 0
                        status_text = "⬇️ Downloading..."
                    
                    # Speed and ETA with safe conversions
                    speed = d.get('speed', 0)
                    eta = d.get('eta', 0)
                    
                    try:
                        speed_str = f"{float(speed) / 1024:.1f} KB/s" if speed and float(speed) > 0 else "Calculating..."
                    except (ValueError, TypeError):
                        speed_str = "Calculating..."
                    
                    try:
                        if eta and float(eta) > 0:
                            eta_int = int(float(eta))  # Safe conversion
                            eta_str = f"{eta_int // 60}:{eta_int % 60:02d}"
                        else:
                            eta_str = "Calculating..."
                    except (ValueError, TypeError):
                        eta_str = "Calculating..."
                    
                    # Format file sizes with safe conversions
                    try:
                        if downloaded and total and float(downloaded) > 0 and float(total) > 0:
                            downloaded_mb = float(downloaded) / (1024 * 1024)
                            total_mb = float(total) / (1024 * 1024)
                            downloaded_str = f"{downloaded_mb:.1f}MB / {total_mb:.1f}MB"
                        elif downloaded and float(downloaded) > 0:
                            downloaded_mb = float(downloaded) / (1024 * 1024)
                            downloaded_str = f"{downloaded_mb:.1f}MB downloaded"
                        else:
                            downloaded_str = "Starting..."
                    except (ValueError, TypeError):
                        downloaded_str = "Calculating..."
                    
                    self.root.after(0, self.update_progress, percent, status_text, 
                                   speed_str, eta_str, downloaded_str)
                                   
                elif status == 'finished':
                    filename = d.get('filename', 'Unknown')
                    self.root.after(0, self.update_progress, 100, "✅ Download complete", 
                                   "Complete", "Done", f"Saved: {os.path.basename(filename) if filename else 'Complete'}")
                    
                elif status == 'processing':
                    processor = d.get('postprocessor', 'unknown')
                    self.root.after(0, self.update_progress, 95, f"⚙️ Processing ({processor})", 
                                   "Processing", "Almost done", "Finalizing...")
                    
                elif status == 'error':
                    error_msg = d.get('error', 'Unknown error')
                    self.root.after(0, self.update_progress, 0, f"❌ Error: {error_msg}", 
                                   "Failed", "N/A", "Failed")
                    
            except Exception as e:
                print(f"Progress callback error: {e}")
                # Fallback progress update
                self.root.after(0, self.update_progress, 0, "⬇️ Downloading...", 
                               "Unknown", "Unknown", "In progress...")
        
        success = self.downloader.download(url, output_template, format_string, 
                                          progress_callback, is_audio)
        
        if not success:
            raise Exception("Download was cancelled or failed")
    
    def download_playlist(self, url: str, output_template: str, format_string: str, 
                         is_audio: bool, playlist_info: Dict):
        """Download a playlist"""
        entries = playlist_info.get('entries', [])
        total = len(entries)
        
        # Apply range if specified
        playlist_range = self.range_var.get()
        if playlist_range:
            match = re.match(r'(\d+)-(\d+)', playlist_range)
            if match:
                start, end = map(int, match.groups())
                entries = entries[start-1:end]
                self.root.after(0, lambda: self.log(f"📋 Downloading range {start}-{end} of {total} videos"))
        
        completed = 0
        failed = 0
        
        for idx, entry in enumerate(entries, 1):
            if not self.is_downloading:
                break
            
            video_url = entry.get('url') or entry.get('webpage_url')
            if not video_url:
                continue
            
            title = entry.get('title', f'Video {idx}')
            self.root.after(0, lambda t=title, i=idx, tot=len(entries): 
                          self.log(f"⬇️ Downloading {i}/{tot}: {t}"))
            
            # Update playlist item status if displayed
            if hasattr(self, 'playlist_items') and idx <= len(self.playlist_items):
                self.root.after(0, lambda i=idx-1: 
                              self.playlist_items[i].configure(text="⬇️ Downloading...", text_color="yellow"))
            
            try:
                def progress_callback(d):
                    if d['status'] == 'downloading':
                        percent = d.get('downloaded_bytes', 0) / d.get('total_bytes', 1) * 100 if d.get('total_bytes') else 0
                        overall_percent = ((completed + percent/100) / len(entries)) * 100
                        
                        speed = d.get('speed', 0)
                        eta = d.get('eta', 0)
                        downloaded = d.get('downloaded_bytes', 0)
                        total = d.get('total_bytes', 0)
                        
                        try:
                            speed_str = f"{float(speed) / 1024:.1f} KB/s" if speed and float(speed) > 0 else "N/A"
                        except (ValueError, TypeError):
                            speed_str = "N/A"
                        
                        try:
                            if eta and float(eta) > 0:
                                eta_int = int(float(eta))  # Safe conversion
                                eta_str = f"{eta_int // 60}:{eta_int % 60:02d}"
                            else:
                                eta_str = "N/A"
                        except (ValueError, TypeError):
                            eta_str = "N/A"
                        
                        # Format file sizes for current item with safe conversions
                        try:
                            if downloaded and total and float(downloaded) > 0 and float(total) > 0:
                                downloaded_mb = float(downloaded) / (1024 * 1024)
                                total_mb = float(total) / (1024 * 1024)
                                downloaded_str = f"{downloaded_mb:.1f}MB / {total_mb:.1f}MB"
                            else:
                                downloaded_str = f"Item {idx}/{len(entries)}"
                        except (ValueError, TypeError):
                            downloaded_str = f"Item {idx}/{len(entries)}"
                        
                        self.root.after(0, self.update_progress, overall_percent, 
                                      f"📋 Playlist {idx}/{len(entries)}", speed_str, eta_str, downloaded_str)
                
                success = self.downloader.download(video_url, output_template, format_string,
                                                  progress_callback, is_audio)
                
                if success:
                    completed += 1
                    if hasattr(self, 'playlist_items') and idx <= len(self.playlist_items):
                        self.root.after(0, lambda i=idx-1: 
                                      self.playlist_items[i].configure(text="✅ Done", text_color="green"))
                else:
                    failed += 1
                    if hasattr(self, 'playlist_items') and idx <= len(self.playlist_items):
                        self.root.after(0, lambda i=idx-1: 
                                      self.playlist_items[i].configure(text="❌ Failed", text_color="red"))
                    
            except Exception as e:
                failed += 1
                self.root.after(0, lambda e=e: self.log(f"❌ Error: {str(e)}"))
                if hasattr(self, 'playlist_items') and idx <= len(self.playlist_items):
                    self.root.after(0, lambda i=idx-1: 
                                  self.playlist_items[i].configure(text="❌ Error", text_color="red"))
        
        # Summary
        self.root.after(0, lambda: self.log(f"📊 Playlist finished: {completed} succeeded, {failed} failed"))
    
    def update_progress(self, percent: float, status: str, speed: str = None, eta: str = None, downloaded: str = None):
        """Update progress bar and labels in sidebar"""
        self.progress_bar.set(percent / 100)
        self.progress_label.configure(text=f"{percent:.1f}% - {status}")
        
        # Update individual stats if provided
        if speed:
            self.speed_label.configure(text=f"Speed: {speed}")
        if eta:
            self.eta_label.configure(text=f"ETA: {eta}")
        if downloaded:
            self.downloaded_label.configure(text=f"Downloaded: {downloaded}")
    
    def cancel_download(self):
        """Cancel current download"""
        if self.is_downloading:
            self.log("⏹️ Cancelling download...")
            self.is_downloading = False
            self.downloader.cancel_download()
    
    def download_finished(self):
        """Reset UI after download completes"""
        self.is_downloading = False
        self.download_video_btn.configure(state="normal")
        self.download_audio_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.progress_label.configure(text="🟢 Ready to download")
        
        # Reset stats
        self.speed_label.configure(text="Speed: --")
        self.eta_label.configure(text="ETA: --") 
        self.downloaded_label.configure(text="Downloaded: --")
    
    def on_closing(self):
        """Handle window closing"""
        # Save window geometry
        self.settings.set('window_geometry', self.root.geometry())
        
        # Cancel any ongoing downloads
        if self.is_downloading:
            self.cancel_download()
            time.sleep(0.5)
        
        self.root.destroy()


def main():
    """Main entry point"""
    try:
        app = YouTubeDownloaderApp()
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        input("Press Enter to exit...")


if __name__ == "__main__":
    main()