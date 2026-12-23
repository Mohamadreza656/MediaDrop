# MediaDrop

A fast, lightweight Windows desktop media downloader built with **Python**, **Edge WebView2 (`pywebview`)**, **yt-dlp**, **Aria2c Turbo**, and **FFmpeg** — supporting YouTube & 1,000+ websites with a clean 60fps Light/Dark interface in **English** and **Persian (فارسی)**.

## Download (Windows 10 / 11 — 64-bit)

Download the standalone single-file **`MediaDrop.exe`** directly from the [Latest Release](https://github.com/Mohamadreza656/MediaDrop/releases/latest) — no Python installation required.

* **Windows SmartScreen:** Since `MediaDrop.exe` is not code-signed yet, Windows may show *"Windows protected your PC"*. Click **More info → Run anyway**.
* **Automatic Prerequisites:**
  * `Aria2c` and `yt-dlp` are bundled inside `MediaDrop.exe`.
  * If **FFmpeg** is not installed on your PC, MediaDrop shows a one-click **Install FFmpeg (Auto)** banner (verified via official SHA-256 checksum).
  * For full YouTube format extraction when Node.js is not installed, **Settings → Engines & updates** includes a one-click **Install Deno (JS)** button (verified via official SHA-256 checksum).
  * On older Windows 10 systems missing **Edge WebView2 Runtime**, MediaDrop prompts to download and install it automatically.
* **Portable Mode:** By default, `MediaDrop.exe` stores its settings and history cleanly in `%LOCALAPPDATA%\MediaDrop`. To keep data next to the `.exe` instead, place an empty `portable.txt` file in the same folder.

## Key Features

- ⚡ **Turbo Dual-Stream Engine** — downloads video and audio concurrently with `aria2c` and merges losslessly via FFmpeg in <1s
- ⏸️ **Reliable Pause & Resume** — resumes exact progress even after closing the app or restarting Windows
- 🔊 **Audio Track Picker (Seal-style)** — choose multi-language dubbed tracks (e.g., Original / Persian / English) or specific codecs & bitrates (M4A, OPUS, Dolby 5.1)
- 💬 **Subtitle Studio** — Soft-sub (<1s embed), Hard-sub (with Persian RTL & Windows-1256 support), separate `.srt`, Subtitles-only mode, and right-click subtitle attachment
- ✂️ **Trim / Clip** — download only a specific `MM:SS` or `HH:MM:SS` time range
- 📋 **Interactive Playlist Picker** — filter, Shift+Click range selection, skip already downloaded, and live total size estimates
- 📊 **Windows Taskbar Progress Bar** — live green/yellow progress directly on the Windows taskbar icon
- 🌐 **Auto Proxy & VPN Support** — works seamlessly with Windows System Proxy (`v2rayN`), system VPNs (Windscribe, etc.), custom HTTP/SOCKS5 proxies, or direct connections
- 🔐 **Optional YouTube Sign-In** — fixes YouTube VPN verification checks; cookies stay strictly local on your PC
- 💾 **Disk Space Warning & Safe Delete** — warns before low-space downloads and moves deleted files safely to the Windows Recycle Bin
- 🎨 **English & Persian (RTL) UI** — smooth Dark Mode (with native Windows dark titlebar) and bundled Vazirmatn font

## Run from Source

### Requirements
- **Windows 10 / 11** (64-bit)
- **Python 3.11+**
- **FFmpeg** in `PATH` or `bin/ffmpeg.exe` (or install in-app via the 1-click button)
- *(Optional)* **Deno** or **Node.js** in `PATH` or `bin/deno.exe` for YouTube JS runtime (installable in 1 click inside **Settings → Engines & updates**) & **Aria2c** in `bin/aria2c.exe`

```powershell
git clone https://github.com/Mohamadreza656/MediaDrop.git
cd MediaDrop

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python app.py
```

Or double-click `Start App.bat` after installing dependencies.

### Build Single-File `.exe`

*(Optional for Turbo mode)* Place `aria2c.exe` inside `bin/aria2c.exe` before building so it is bundled into the executable. The spec also builds cleanly without it (falling back to multi-connection `yt-dlp`).

```powershell
pip install pyinstaller
pyinstaller --noconfirm MediaDrop.spec
```

The standalone executable is generated at `dist/MediaDrop.exe`.

## License

MIT License — see [LICENSE](LICENSE). Third-party open-source attributions (`Vazirmatn`, `aria2`, `FFmpeg`, `Deno`, `yt-dlp`, `pywebview`) are listed in [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
