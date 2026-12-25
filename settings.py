"""Persistent user settings stored in local config.json."""

from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_SETTINGS_LOCK = threading.Lock()

APP_VERSION = "1.0.0"
GITHUB_REPO = "Mohamadreza656/MediaDrop"

IS_FROZEN = bool(getattr(sys, "frozen", False))
# Read-only bundled resources (ui/, assets/, bin/) live in _MEIPASS when frozen
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _resolve_data_dir() -> Path:
    """Writable user data dir: project dir in dev mode, or %LOCALAPPDATA%\\MediaDrop when frozen (avoids cluttering Desktop/Downloads and preserves settings when moving the .exe). Place a 'portable.txt' file next to MediaDrop.exe to force side-by-side storage."""
    base = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
    if IS_FROZEN:
        if (base / "portable.txt").exists():
            probe = base / ".mediadrop_write_test"
            try:
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
                return base
            except OSError:
                pass
        local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "MediaDrop"
        local_app.mkdir(parents=True, exist_ok=True)
        return local_app
    return base


APP_DIR = _resolve_data_dir()
CONFIG_PATH = APP_DIR / "config.json"
CACHE_DIR = APP_DIR / ".cache"
THUMBS_DIR = CACHE_DIR / "thumbs"
YOUTUBE_COOKIES_PATH = CACHE_DIR / "youtube_cookies.txt"
YOUTUBE_COOKIES_ENC_PATH = CACHE_DIR / "youtube_cookies.dpapi"
WEBVIEW_PROFILE_DIR = CACHE_DIR / "webview_profile"
LOGS_DIR = APP_DIR / "logs"
LOG_PATH = LOGS_DIR / "mediadrop.log"


def default_download_dir() -> str:
    return str(Path.home() / "Downloads" / "MediaDrop")


@dataclass
class AppSettings:
    download_dir: str = ""
    theme: str = "light"  # "light" | "dark" | "system"
    accent_color: str = "amber"  # "amber" | "slate" | "blue" | "green" | "purple" | "rose" | "teal"
    language: str = "en"  # "en" | "fa"
    speed_unit: str = "MB/s"  # "MB/s" | "Mbps"
    turbo_mode: bool = True  # Use aria2c multi-connection + dual-stream parallel engine
    turbo_connections: int = 8  # 4 | 8 | 12 | 16 (8 is optimal for YouTube without 403/429)
    force_ipv4: bool = True  # Avoid 5-10s IPv6 timeout stalls on VPNs
    proxy_mode: str = "system"  # "system" (Windows/v2ray System Proxy) | "v2ray" | "custom" | "direct"
    custom_proxy: str = ""  # e.g. "http://127.0.0.1:10808"
    slow_mode: bool = False
    slow_mode_mbs: float = 2.0  # MB/s cap when Slow mode is enabled
    default_mode: str = "video"  # "video" | "audio"
    default_video_format: str = "mp4"
    default_video_quality: str = "1080p"
    default_audio_format: str = "mp3"
    default_audio_quality: str = "320k"
    default_subtitle_format: str = "srt"
    download_playlist: bool = False
    skip_existing: bool = True
    subtitles: bool = False
    subtitle_langs: str = "en"
    subtitle_mode: str = "none"  # "none" | "soft" | "hard" | "separate"
    subtitle_font_size: str = "medium"  # "small" | "medium" | "large"
    embed_thumbnail: bool = False
    cookies_source: str = "none"  # none | youtube_signin | chrome | edge | firefox | brave | opera | file
    cookies_file: str = ""
    auto_resume_on_startup: bool = False
    max_concurrent: int = 2

    def __post_init__(self) -> None:
        if not self.download_dir:
            self.download_dir = default_download_dir()
        if self.theme not in ("light", "dark", "system"):
            self.theme = "light"
        if self.accent_color not in ("amber", "slate", "blue", "green", "purple", "rose", "teal"):
            self.accent_color = "amber"
        if self.language not in ("en", "fa"):
            self.language = "en"
        if self.speed_unit not in ("MB/s", "Mbps"):
            self.speed_unit = "MB/s"
        if self.default_mode not in ("video", "audio", "subtitles"):
            self.default_mode = "video"
        if self.proxy_mode not in ("system", "v2ray", "custom", "direct"):
            self.proxy_mode = "system"
        if self.subtitle_mode not in ("none", "soft", "hard", "separate"):
            self.subtitle_mode = "separate" if self.subtitles else "none"
        if self.subtitle_font_size not in ("small", "medium", "large"):
            self.subtitle_font_size = "medium"
        if self.default_subtitle_format not in ("srt", "vtt", "ass"):
            self.default_subtitle_format = "srt"
        try:
            self.turbo_connections = max(2, min(16, int(self.turbo_connections)))
        except (TypeError, ValueError):
            self.turbo_connections = 8
        try:
            self.slow_mode_mbs = max(0.1, float(self.slow_mode_mbs))
        except (TypeError, ValueError):
            self.slow_mode_mbs = 2.0
        try:
            self.max_concurrent = max(1, min(4, int(self.max_concurrent)))
        except (TypeError, ValueError):
            self.max_concurrent = 2


_PROXY_DPAPI_PREFIX = "dpapi:"
_PROXY_DPAPI_ENTROPY = b"MediaDrop.CustomProxy.v1"


def _proxy_has_credentials(raw: str) -> bool:
    s = (raw or "").strip()
    if "@" not in s:
        return False
    probe = s if "://" in s else f"http://{s}"
    try:
        u = urllib.parse.urlparse(probe)
        return u.username is not None or u.password is not None
    except Exception:
        return True


def _encode_custom_proxy_for_disk(raw: str) -> str:
    s = (raw or "").strip()
    if not s or s.startswith(_PROXY_DPAPI_PREFIX) or not _proxy_has_credentials(s):
        return s
    if os.name != "nt":
        return s
    try:
        from youtube_auth import dpapi_encrypt

        enc = dpapi_encrypt(s.encode("utf-8"), entropy=_PROXY_DPAPI_ENTROPY)
        return _PROXY_DPAPI_PREFIX + base64.b64encode(enc).decode("ascii")
    except Exception:
        return s


def _decode_custom_proxy_from_disk(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    if not raw.startswith(_PROXY_DPAPI_PREFIX):
        return raw
    try:
        from youtube_auth import dpapi_decrypt

        blob = base64.b64decode(raw[len(_PROXY_DPAPI_PREFIX) :].encode("ascii"))
        return dpapi_decrypt(blob, entropy=_PROXY_DPAPI_ENTROPY).decode("utf-8", errors="replace")
    except Exception:
        return ""


def load_settings(path: Path = CONFIG_PATH) -> AppSettings:
    if not path.exists():
        settings = AppSettings()
        save_settings(settings, path)
        return settings
    try:
        raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        valid_keys = {f for f in AppSettings.__dataclass_fields__}
        filtered = {k: v for k, v in raw.items() if k in valid_keys}
        if "custom_proxy" in filtered:
            filtered["custom_proxy"] = _decode_custom_proxy_from_disk(filtered["custom_proxy"])
        return AppSettings(**filtered)
    except Exception:
        try:
            if path.exists() and path.stat().st_size > 0:
                backup = path.with_name(f"{path.name}.corrupt.{int(time.time())}.bak")
                shutil.copy2(path, backup)
        except Exception:
            pass
        return AppSettings()


def save_settings(settings: AppSettings, path: Path = CONFIG_PATH) -> None:
    with _SETTINGS_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(settings)
        payload["custom_proxy"] = _encode_custom_proxy_for_disk(str(payload.get("custom_proxy") or ""))
        tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            for attempt in range(3):
                try:
                    os.replace(tmp_path, path)
                    break
                except PermissionError:
                    if attempt == 2:
                        raise
                    time.sleep(0.04)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
