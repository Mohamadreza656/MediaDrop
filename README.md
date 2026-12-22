# MediaDrop

A fast, modern Windows desktop media downloader built with **Python**, **Edge WebView2 (`pywebview`)**, **yt-dlp**, **Aria2c Turbo**, and **FFmpeg** — supporting YouTube & 1,000+ websites with a clean 60fps Light/Dark interface in **English** and **Persian (فارسی)**.

## Key Features

## Key Features

- ⚡ **Turbo downloads** with aria2c
- ⏸️ **Pause and resume**, even after closing the app
- 💬 **Subtitles:** soft-sub, hard-sub (with Persian RTL support) or subtitle-only
- ✂️ **Clip** a specific time range
- 📋 **Playlist picker** with search, range selection and size estimates
- 💾 **Low disk space warning** before downloading
- 🌐 **Proxy support** (system proxy, v2rayN, Clash)
- 🔐 **Optional YouTube sign-in** (cookies stay on your computer)
- 🎨 **English and Persian UI** with dark mode

## Requirements

- **Windows 10 / 11** (Edge WebView2 runtime included on Windows)
- **Python 3.11+**
- **FFmpeg** in system `PATH` (or placed in `bin/ffmpeg.exe`)
- **Node.js** in system `PATH` (for YouTube `yt-dlp` JS runtime)
- *(Optional)* **Aria2c** in `bin/aria2c.exe` or system `PATH` for Turbo multi-connection mode (automatically falls back to high-concurrency `yt-dlp` if absent).

## Quick Start

```powershell
git clone https://github.com/Mohamadreza656/MediaDrop.git
cd MediaDrop

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python app.py
```

Or double-click `Start App.bat` after installing dependencies.

## License

MIT License — see [LICENSE](LICENSE).
