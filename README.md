<div align="center">

<img src="assets/mediadrop.png" alt="MediaDrop Logo" width="88" height="88" />

# MediaDrop

**A simple, fast video, music & subtitle downloader for Windows.**  
Download from YouTube, Instagram, and 1,000+ websites — no ads, no clutter.

<p>
  <a href="https://github.com/Mohamadreza656/MediaDrop/releases/latest">
    <img src="https://img.shields.io/github/v/release/Mohamadreza656/MediaDrop?style=flat-square&color=D97706&label=Release" alt="Latest Release" />
  </a>
  <a href="https://github.com/Mohamadreza656/MediaDrop/releases">
    <img src="https://img.shields.io/github/downloads/Mohamadreza656/MediaDrop/total?style=flat-square&color=16A34A&label=Downloads" alt="Downloads" />
  </a>
  <a href="https://github.com/Mohamadreza656/MediaDrop/actions/workflows/tests.yml">
    <img src="https://img.shields.io/github/actions/workflow/status/Mohamadreza656/MediaDrop/tests.yml?style=flat-square&label=Tests" alt="Tests" />
  </a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=flat-square&logo=windows" alt="Windows 10/11" />
  <a href="LICENSE">
    <img src="https://img.shields.io/github/license/Mohamadreza656/MediaDrop?style=flat-square&color=475569" alt="MIT License" />
  </a>
</p>

<p>
  <a href="#-download">Download</a> •
  <a href="#-what-it-does">Features</a> •
  <a href="#-screenshots">Screenshots</a> •
  <a href="#-faq">FAQ</a> •
  <a href="#-technical-details--build-from-source">Developers</a> •
  <a href="README.fa.md"><strong>🇮🇷 فارسی</strong></a>
</p>

<br />

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/home-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="assets/screenshots/home-light.png" />
  <img src="assets/screenshots/home-dark.png" alt="MediaDrop Screenshot" width="880" />
</picture>

</div>

---

## 📦 Download

1. Go to the **[Latest Release](https://github.com/Mohamadreza656/MediaDrop/releases/latest)** and download **`MediaDrop.exe`**.
2. Double-click to open — nothing to install.

> [!NOTE]
> If Windows shows *"Windows protected your PC"*, click **More info → Run anyway** (this happens on free open-source apps that aren't paid-signed yet).  
> If **FFmpeg** isn't on your PC, MediaDrop will offer a **1-click install button** inside the app.

---

## ✨ What It Does

- **Fast downloads** — downloads video and audio together at full speed.
- **Pause & resume anytime** — even if you close the app or restart your PC.
- **Any quality you want** — from 360p up to 4K, Shorts, or audio-only (MP3, M4A, FLAC, etc.).
- **Choose audio language** — pick original audio or dubbed tracks on multi-language videos.
- **Subtitles made easy** — save as `.srt`, attach softly (turn on/off in your player), burn permanently onto the video (with full Persian/RTL support), or download subtitles only.
- **Cut a clip** — download just a specific part of a video (e.g. `01:20` to `03:45`).
- **Playlists** — pick which videos you want, skip ones you already have, and see total size before downloading.
- **Works with your VPN** — automatically detects your active VPN or proxy (like `v2rayN` or Windscribe).
- **Light & Dark mode, English & Persian** — clean interface with taskbar progress and safe Recycle Bin delete.

---

## 🖼️ Screenshots

| Download Options (Quality, Audio & Subtitles) | Persian RTL & Dark Mode |
| :---: | :---: |
| ![New Download](assets/screenshots/new-download.png) | ![Persian Dark Mode](assets/screenshots/persian-dark.png) |

| Light Mode | Dark Mode |
| :---: | :---: |
| ![Light Mode](assets/screenshots/home-light.png) | ![Dark Mode](assets/screenshots/home-dark.png) |

---

## ⌨️ Shortcuts

Work on both English and Persian keyboard layouts:

- `Ctrl + N` — New download
- `Ctrl + V` — Paste a link from anywhere
- `Ctrl + F` — Search downloads
- `Double-click` — Play / open finished file
- `Right-click` — Attach subtitle, show in folder, or move to Recycle Bin

---

## ❓ FAQ

<details>
<summary><strong>YouTube asks me to sign in ("confirm you're not a bot") on VPN</strong></summary>
<br />
Open <strong>Settings (⚙) → Sign in to YouTube</strong> (or pick cookies from Firefox/Chrome). Your login stays strictly on your own PC.
</details>

<details>
<summary><strong>Does it work with v2rayN, Windscribe, or custom proxies?</strong></summary>
<br />
Yes. Leave Proxy Mode on <strong>Auto</strong> and MediaDrop handles System Proxy, VPNs, and direct connections automatically. You can also set a custom HTTP/SOCKS5 proxy (with username/password) in Settings.
</details>

<details>
<summary><strong>How do I use Portable Mode?</strong></summary>
<br />
Put an empty file named <code>portable.txt</code> next to <code>MediaDrop.exe</code> to store settings and history in the same folder instead of <code>%LOCALAPPDATA%\MediaDrop</code>.
</details>

---

## 🛠️ Technical Details & Build from Source

<details>
<summary><strong>Architecture, Dependencies, Tests & PyInstaller Build</strong></summary>
<br />

- **Stack:** Python 3.11+, `pywebview` (Edge WebView2), `yt-dlp[default]`, `aria2c` (dual-stream JSON-RPC), `FFmpeg` (lossless remuxing, audio conversion, Soft/Hard RTL & CP1256 subtitles), `curl_cffi` (HTTP/SOCKS5 proxy-safe requests), and bundled `Vazirmatn` font.
- **Integrity & Safety:** In-app 1-click installers for FFmpeg (`gyan.dev`) and Deno JS runtime verify official `SHA-256` checksums before extraction; atomic `config.json` / `history.json` writes; Win32 single-instance mutex; `ITaskbarList3` taskbar progress; network-safe Recycle Bin deletion.

### Run from source (Windows 10/11 64-bit)
```powershell
git clone https://github.com/Mohamadreza656/MediaDrop.git
cd MediaDrop

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python app.py
```

### Run tests
```powershell
python -m unittest discover -s tests -v
```

### Build standalone `.exe`
*(Optional)* Place `aria2c.exe` in `bin/aria2c.exe` to bundle Turbo mode (builds cleanly without it as well):
```powershell
pip install pyinstaller
pyinstaller --clean --noconfirm MediaDrop.spec
```
Output: `dist/MediaDrop.exe`.

</details>

---

## 📄 License

MIT License — see [LICENSE](LICENSE) and [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
