# YouTube Downloader

A modern, production-ready Python desktop application for downloading YouTube videos and playlists with a clean GUI interface.

## Features

### Core Functionality
- **Single Video Downloads**: Paste any YouTube video URL and download
- **Playlist Support**: Automatically detects and downloads entire playlists
- **Quality Selection**: Choose from Best, 1440p, 1080p, 720p, 480p, 360p
- **Audio-Only Downloads**: Extract MP3 audio with embedded thumbnails
- **Smart Format Selection**: Automatically selects best available formats

### Advanced Features  
- **FFmpeg Integration**: Automatic detection with video+audio merging
- **Progress Tracking**: Real-time progress bars with speed and ETA
- **Playlist Range**: Download specific ranges (e.g., videos 1-10)
- **Download Archive**: Skip previously downloaded videos
- **Speed Limiting**: Set bandwidth limits
- **Modern GUI**: Dark/Light theme support with CustomTkinter
- **Settings Persistence**: Remembers your preferences

### User Experience
- **Clipboard Auto-paste**: Automatically detects YouTube URLs
- **Metadata Preview**: Shows video/playlist info before download
- **Organized Output**: Clean folder structure with proper naming
- **Progress Console**: Detailed logging of all operations
- **Playlist Visualization**: Table showing status of each video

## Installation

### Prerequisites
- Python 3.10 or higher
- FFmpeg (optional but recommended)

### Install FFmpeg (Recommended)
- **Windows**: Download from [ffmpeg.org](https://ffmpeg.org/download.html)
- **macOS**: `brew install ffmpeg`
- **Ubuntu/Debian**: `sudo apt install ffmpeg`
- **CentOS/RHEL**: `sudo yum install ffmpeg`

### Install Dependencies
```bash
# Clone or download the application
git clone <repository-url>
cd youtube-downloader

# Install Python dependencies
pip install -r requirements.txt

# Or install manually:
pip install -U "yt-dlp[default]" customtkinter pillow
```

## Usage

### Basic Usage
```bash
python youtube_downloader.py
```

### Interface Guide
1. **URL Input**: Paste any YouTube video or playlist URL
2. **Fetch Info**: Click to preview video/playlist metadata
3. **Quality Selection**: Choose desired video quality
4. **Output Folder**: Set download location (persists between sessions)
5. **Advanced Options**:
   - Playlist Range: Specify which videos to download (e.g., "1-10")
   - Speed Limit: Set bandwidth limit in KB/s (0 = unlimited)
   - Skip Downloaded: Use archive to skip existing files
6. **Download**: Click "Download Video" or "Download Audio (MP3)"

### Examples
- Single video: `https://www.youtube.com/watch?v=VIDEO_ID`
- Playlist: `https://www.youtube.com/playlist?list=PLAYLIST_ID`
- Channel uploads: `https://www.youtube.com/channel/CHANNEL_ID/videos`

## Features in Detail

### Download Formats
- **With FFmpeg**: Best video + best audio merged to MP4
- **Without FFmpeg**: Single best available format
- **Audio Only**: Best audio extracted to MP3 with thumbnails

### File Organization
- **Single Videos**: `Downloads/YouTube/VideoTitle.mp4`
- **Playlists**: `Downloads/YouTube/PlaylistName/VideoTitle.mp4`
- **Custom Templates**: Configurable output patterns

### Error Handling
- **Robust Downloads**: 10 retries, fragment recovery
- **Age Restrictions**: Clear error messages, no crashes
- **Network Issues**: Automatic retry with exponential backoff
- **Invalid URLs**: User-friendly error reporting

### Performance
- **Concurrent Fragments**: Up to 5 simultaneous downloads per video
- **Memory Efficient**: Streams large files without loading entirely
- **Responsive UI**: Background downloads don't freeze interface

## Troubleshooting

### Common Issues

**"FFmpeg not found" warning**
- Install FFmpeg (see installation section)
- App works without FFmpeg but with limited format options

**Downloads fail with network errors**
- Check internet connection
- Try reducing speed limit
- Some videos may be geo-blocked

**GUI doesn't appear**
- Ensure CustomTkinter is installed: `pip install customtkinter`
- Try updating: `pip install --upgrade customtkinter`

**Permission errors**
- Run as administrator (Windows) or with sudo (Linux/macOS)
- Check write permissions for output folder

### Performance Tips
- Use FFmpeg for better format selection and merging
- Set reasonable speed limits for stable connections
- Use download archive to avoid re-downloading
- Close other bandwidth-intensive applications

## Technical Details

### Dependencies
- **yt-dlp**: YouTube download engine with format selection
- **CustomTkinter**: Modern GUI framework
- **Pillow**: Image processing for thumbnails
- **FFmpeg**: Video/audio processing (optional)

### Configuration
Settings are automatically saved to:
- **Windows**: `%USERPROFILE%\.youtube_downloader_settings.json`
- **macOS/Linux**: `~/.youtube_downloader_settings.json`

### Architecture
- **Threaded Downloads**: UI remains responsive during operations
- **Progress Hooks**: Real-time download progress via yt-dlp callbacks
- **Error Recovery**: Comprehensive exception handling
- **Cross-Platform**: Works on Windows, macOS, and Linux

## Legal Notice

⚠️ **Important**: Only download content when you have the rights or permission to do so. Respect YouTube's Terms of Service and copyright laws. This tool is for educational and personal use only.

## Contributing

This is a single-file application designed for simplicity. For bug reports or feature requests, please create an issue with:
- Python version
- Operating system
- Error messages (if any)
- Steps to reproduce

## License

MIT License - Feel free to use, modify, and distribute.