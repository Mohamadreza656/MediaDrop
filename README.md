# MediaDrop

A fast, modern Windows desktop media downloader built with **Python**, **Edge WebView2 (`pywebview`)**, **yt-dlp**, **Aria2c Turbo**, and **FFmpeg** — supporting YouTube & 1,000+ websites with a clean 60fps Light/Dark interface in **English** and **Persian (فارسی)**.

## Key Features

- **⚡ Aria2c Dual-Stream Turbo Engine:** Downloads video and audio streams simultaneously over multiple connections with a single unified `0% → 100%` progress bar and lossless `<1s` FFmpeg `-c copy` merging.
- **⏸ Crash-Safe Pause & Resume:** Pause anytime or close the app mid-download; partial files are preserved and resume right where you left off.
- **💬 Full Subtitle Studio (Soft-sub, Hard-sub & Standalone):**
  - Embed toggleable **Soft-sub** tracks (`<1s` lossless) into MKV/MP4/WEBM.
  - Burn permanent **Hard-sub** subtitles onto video with live progress, selectable font sizes, automatic **Persian RTL BiDi** handling, and automatic **Windows-1256 → UTF-8** encoding rescue.
  - **Subtitles only** mode to download `.srt`, `.vtt`, or `.ass` without downloading video.
  - Right-click any completed video to **Attach subtitle** from your PC or its original link.
- **✂️ Trim / Clip Range:** Download only a specific time range (`MM:SS` or `HH:MM:SS`) from long videos or audio tracks.
- **📋 Interactive Playlist Picker:** Select/deselect individual videos, search titles, `Shift+Click` ranges, `Invert`, `Only new`, and see live total estimated size before downloading.
- **📏 Dynamic Video Qualities & Size Estimates:** Automatically detects exact available resolutions for each video, shows approximate file sizes per quality, and warns before downloading if disk space is low.
- **🌐 Native VPN / v2rayN Proxy Support:** Follows Windows `Set System Proxy` live or auto-detects local v2ray/Clash ports, routing `yt-dlp`, `Aria2c`, and thumbnails through your tunnel.
- **🔐 Built-in YouTube Sign-In:** Local WebView2 sign-in window to bypass VPN bot checks (cookies stay strictly local on your machine).
- **🎨 Polished Bilingual UI (EN / فارسی):** Smooth radial Dark Mode transition, offline **Vazirmatn** Persian typography, clipboard auto-detect, and right-click menus.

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
