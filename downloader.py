"""High-speed MediaDrop download engine: Aria2c Dual-Stream Turbo + yt-dlp + FFmpeg + Proxy + Duplicate & Playlist tools."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from dataclasses import dataclass, field
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Callable

from proxy_helper import ResolvedProxy, http_get_bytes, resolve_proxy
from log_helper import get_logger
from settings import APP_DIR, BUNDLE_DIR, IS_FROZEN, THUMBS_DIR
from youtube_auth import get_youtube_cookie_stream, load_youtube_cookiejar
from subtitle_helper import (
    SubtitleCancelled,
    burn_hard_subtitle,
    download_subtitles_for_url,
    embed_soft_subtitles,
    extract_available_subtitles,
)

logger = get_logger("downloader")

VIDEO_FORMATS = ["mp4", "mkv", "webm"]
VIDEO_QUALITIES = ["Best", "2160p (4K)", "1440p", "1080p", "720p", "480p", "360p"]

AUDIO_FORMATS = ["mp3", "m4a", "flac", "wav", "opus"]
AUDIO_QUALITIES = ["320k", "256k", "192k", "128k"]

COOKIE_BROWSERS = ["none", "youtube_signin", "firefox", "chrome", "edge", "brave", "opera", "file"]

THUMB_EMBED_SUPPORTED = {"mp3", "m4a", "mp4", "mkv", "opus", "flac"}
MEDIA_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".flac", ".wav", ".opus"}

QUALITY_HEIGHT_MAP: dict[str, int | None] = {
    "Best": None,
    "4320p (8K)": 4320,
    "2160p (4K)": 2160,
    "1440p": 1440,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
    "240p": 240,
    "144p": 144,
}

_HEIGHT_LABEL_MAP: dict[int, str] = {
    4320: "4320p (8K)",
    2160: "2160p (4K)",
    1440: "1440p",
    1080: "1080p",
    720: "720p",
    480: "480p",
    360: "360p",
    240: "240p",
    144: "144p",
}


_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_timestamp_seconds(raw: str) -> float | None:
    """Parse 'SS', 'MM:SS', or 'HH:MM:SS' (supports Persian/Arabic digits) into seconds."""
    if not raw or not str(raw).strip():
        return None
    clean = str(raw).strip().translate(_PERSIAN_DIGITS)
    parts = clean.split(":")
    if len(parts) > 3:
        return None
    try:
        nums = [float(p.strip()) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    if len(nums) == 1:
        return nums[0]
    if len(nums) == 2:
        return nums[0] * 60.0 + nums[1]
    return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]


def format_clip_tag(start_s: float | None, end_s: float | None) -> str:
    def _tag(sec: float) -> str:
        t = int(sec)
        h, rem = divmod(t, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}-{m:02d}-{s:02d}" if h > 0 else f"{m:02d}-{s:02d}"

    s_part = _tag(start_s or 0.0)
    e_part = _tag(end_s) if end_s is not None else "end"
    return f"{s_part}_{e_part}"


def parse_quality_max_height(quality: str) -> int | None:
    if not quality or quality == "Best":
        return None
    if quality in QUALITY_HEIGHT_MAP:
        return QUALITY_HEIGHT_MAP[quality]
    m = re.search(r"(\d{3,4})p", str(quality), re.IGNORECASE)
    return int(m.group(1)) if m else None


def extract_available_qualities(formats: list[dict[str, Any]] | None) -> list[str]:
    """Return sorted exact video quality labels (e.g. ['Best', '1080p', '720p', '480p', '360p'])."""
    if not formats:
        return []
    heights: set[int] = set()
    for f in formats:
        if not isinstance(f, dict):
            continue
        # Skip audio-only streams
        vcodec = str(f.get("vcodec") or "")
        mime = str(f.get("mimeType") or "").lower()
        if vcodec == "none" or (mime and not mime.startswith("video/")):
            continue

        h_val: int | None = None
        ql = str(f.get("qualityLabel") or "")
        if ql:
            m = re.search(r"(\d{3,4})p", ql, re.IGNORECASE)
            if m:
                h_val = int(m.group(1))
        if not h_val:
            raw_h = f.get("height")
            raw_w = f.get("width")
            if raw_h and raw_w:
                try:
                    # For vertical Shorts (1080x1920), smaller side is the resolution tier (1080p)
                    h_val = min(int(raw_w), int(raw_h))
                except (TypeError, ValueError):
                    h_val = None
            elif raw_h:
                try:
                    h_val = int(raw_h)
                except (TypeError, ValueError):
                    h_val = None
        if h_val and h_val >= 140:
            # Snap near-standard heights (e.g. 1078 -> 1080, 718 -> 720)
            snapped = h_val
            for std in (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144):
                if abs(h_val - std) <= 16:
                    snapped = std
                    break
            heights.add(snapped)

    if not heights:
        return []
    ordered = sorted(heights, reverse=True)
    return ["Best"] + [_HEIGHT_LABEL_MAP.get(h, f"{h}p") for h in ordered]


def _estimate_format_bytes(f: dict[str, Any], duration: int = 0) -> int:
    """Return exact or bitrate-estimated byte size for a single YouTube/yt-dlp format dict."""
    for key in ("contentLength", "filesize", "filesize_approx"):
        val = f.get(key)
        if val is not None:
            try:
                iv = int(val)
                if iv > 0:
                    return iv
            except (TypeError, ValueError):
                pass
    dur = duration
    if dur <= 0:
        ms = f.get("approxDurationMs")
        if ms:
            try:
                dur = int(int(ms) / 1000)
            except (TypeError, ValueError):
                dur = 0
    if dur > 0:
        for bkey, scale in (("averageBitrate", 1), ("bitrate", 1), ("tbr", 1000), ("vbr", 1000), ("abr", 1000)):
            bval = f.get(bkey)
            if bval:
                try:
                    bps = float(bval) * scale
                    if bps > 0:
                        return int((bps / 8.0) * dur)
                except (TypeError, ValueError):
                    pass
    return 0


def extract_quality_sizes(formats: list[dict[str, Any]] | None, duration: int = 0) -> dict[str, int]:
    """Compute approximate total bytes (video + audio) per quality label (e.g. {'1080p': 142000000, ...})."""
    if not formats:
        return {}

    audio_mp4_bytes = 0
    audio_any_bytes = 0

    for f in formats:
        if not isinstance(f, dict):
            continue
        vcodec = str(f.get("vcodec") or "")
        acodec = str(f.get("acodec") or "")
        mime = str(f.get("mimeType") or "").lower()
        is_audio_only = (mime.startswith("audio/")) or (vcodec == "none" and acodec not in ("", "none"))
        if not is_audio_only:
            continue
        sz = _estimate_format_bytes(f, duration)
        if sz <= 0:
            continue
        ext = str(f.get("ext") or "").lower()
        if "audio/mp4" in mime or ext == "m4a":
            audio_mp4_bytes = max(audio_mp4_bytes, sz)
        audio_any_bytes = max(audio_any_bytes, sz)

    if audio_any_bytes <= 0 and duration > 0:
        audio_any_bytes = int((128_000 / 8.0) * duration)
    if audio_mp4_bytes <= 0:
        audio_mp4_bytes = audio_any_bytes

    # Track best video-stream size per snapped height (mp4 preference + general)
    mp4_by_h: dict[int, int] = {}
    any_by_h: dict[int, int] = {}

    for f in formats:
        if not isinstance(f, dict):
            continue
        vcodec = str(f.get("vcodec") or "")
        acodec = str(f.get("acodec") or "")
        mime = str(f.get("mimeType") or "").lower()
        if vcodec == "none" or (mime and not mime.startswith("video/")):
            continue

        h_val: int | None = None
        ql = str(f.get("qualityLabel") or "")
        if ql:
            m = re.search(r"(\d{3,4})p", ql, re.IGNORECASE)
            if m:
                h_val = int(m.group(1))
        if not h_val:
            raw_h = f.get("height")
            raw_w = f.get("width")
            if raw_h and raw_w:
                try:
                    h_val = min(int(raw_w), int(raw_h))
                except (TypeError, ValueError):
                    h_val = None
            elif raw_h:
                try:
                    h_val = int(raw_h)
                except (TypeError, ValueError):
                    h_val = None
        if not h_val or h_val < 140:
            continue

        snapped = h_val
        for std in (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144):
            if abs(h_val - std) <= 16:
                snapped = std
                break

        sz = _estimate_format_bytes(f, duration)
        if sz <= 0:
            continue

        is_muxed = bool(f.get("audioChannels") or f.get("audioQuality")) or (
            bool(acodec) and acodec != "none" and not mime.startswith("video/")
        )
        ext = str(f.get("ext") or "").lower()
        is_mp4 = ("video/mp4" in mime) or (ext == "mp4")
        total_sz = sz if is_muxed else (sz + (audio_mp4_bytes if is_mp4 else audio_any_bytes))

        if is_mp4:
            # Prefer highest-quality stream at this height (matching yt-dlp's bestvideo selection)
            mp4_by_h[snapped] = max(mp4_by_h.get(snapped, 0), total_sz)
        any_by_h[snapped] = max(any_by_h.get(snapped, 0), total_sz)

    sizes: dict[str, int] = {}
    all_h = sorted(set(mp4_by_h.keys()) | set(any_by_h.keys()), reverse=True)
    for h in all_h:
        lbl = _HEIGHT_LABEL_MAP.get(h, f"{h}p")
        sizes[lbl] = mp4_by_h.get(h) or any_by_h.get(h) or 0

    if all_h:
        top_lbl = _HEIGHT_LABEL_MAP.get(all_h[0], f"{all_h[0]}p")
        sizes["Best"] = sizes.get(top_lbl, 0)

    return sizes


def _codec_short_name(mime: str, acodec: str, ext: str) -> tuple[str, str]:
    """Return (display_codec, yt_dlp_ext) for an audio format."""
    m = (mime or "").lower()
    ac = (acodec or "").lower()
    ex = (ext or "").lower()
    if "ec-3" in m or "ec-3" in ac or "eac3" in ac:
        return "Dolby (EC-3)", "m4a"
    if "ac-3" in m or "ac-3" in ac or "ac3" in ac:
        return "Dolby (AC-3)", "m4a"
    if "opus" in m or "opus" in ac or ex == "opus":
        return "OPUS", "webm"
    if "mp4a" in m or "mp4a" in ac or "aac" in ac or "audio/mp4" in m or ex == "m4a":
        return "M4A (AAC)", "m4a"
    if "vorbis" in m or "vorbis" in ac:
        return "Vorbis", "webm"
    if ex:
        return ex.upper(), ex
    return "Audio", ""


def extract_available_audio_tracks(formats: list[dict[str, Any]] | None, duration: int = 0) -> list[dict[str, Any]]:
    """Extract selectable audio tracks (multi-language dubs & codecs/bitrates) like Seal."""
    if not formats:
        return []

    raw_tracks: list[dict[str, Any]] = []
    non_drc_itags: set[str] = set()

    for f in formats:
        if not isinstance(f, dict):
            continue
        vcodec = str(f.get("vcodec") or "")
        acodec = str(f.get("acodec") or "")
        mime = str(f.get("mimeType") or "").lower()
        is_audio_only = mime.startswith("audio/") or (vcodec == "none" and acodec not in ("", "none"))
        if not is_audio_only:
            continue

        fid = str(f.get("format_id") or f.get("itag") or "").strip()
        is_drc = bool(f.get("isDrc")) or fid.endswith("-drc") or ("drc" in str(f.get("format_note") or "").lower())
        base_fid = fid[:-4] if fid.endswith("-drc") else fid
        if not is_drc and base_fid:
            non_drc_itags.add(base_fid)

        # Bitrate in kbps
        abr = 0
        for bkey, scale in (("abr", 1.0), ("tbr", 1.0), ("averageBitrate", 0.001), ("bitrate", 0.001)):
            bv = f.get(bkey)
            if bv:
                try:
                    val = int(round(float(bv) * scale))
                    if val > 0:
                        abr = val
                        break
                except (TypeError, ValueError):
                    pass

        codec_lbl, ext_key = _codec_short_name(mime, acodec, str(f.get("ext") or ""))
        try:
            ch = int(f.get("audioChannels") or f.get("audio_channels") or 0)
        except (TypeError, ValueError):
            ch = 0
        if ch >= 6:
            codec_lbl = f"{codec_lbl} 5.1"
        sz = _estimate_format_bytes(f, duration)

        # Language & track metadata (YouTube watch JSON uses `audioTrack`, yt-dlp uses `language` + `format_note`)
        at = f.get("audioTrack") if isinstance(f.get("audioTrack"), dict) else {}
        disp_name = str(at.get("displayName") or "").strip()
        at_id = str(at.get("id") or "").strip()
        lang_code = ""
        if at_id:
            lang_code = at_id.split(".", 1)[0].strip()
        if not lang_code:
            lang_code = str(f.get("language") or "").strip()

        note = str(f.get("format_note") or "").strip()
        low_meta = f"{disp_name} {note}".lower()
        is_desc = "descriptive" in low_meta or at_id.endswith(".5")
        is_orig = (
            "original" in low_meta
            or at_id.endswith(".4")
            or bool(at.get("audioIsDefault"))
            or (int(f.get("language_preference") or 0) > 0)
        )
        is_default = bool(at.get("audioIsDefault")) or is_orig

        if not disp_name and lang_code:
            disp_name = lang_code.upper()
            if "original" in low_meta:
                disp_name = f"{disp_name} (Original)"
            elif "dubbed" in low_meta:
                disp_name = f"{disp_name} (Dubbed)"

        raw_tracks.append(
            {
                "fid": fid,
                "base_fid": base_fid,
                "is_drc": is_drc,
                "abr": abr,
                "codec": codec_lbl,
                "ext": ext_key,
                "size_bytes": sz,
                "lang": lang_code,
                "disp_name": disp_name,
                "is_orig": is_orig,
                "is_desc": is_desc,
                "is_default": is_default,
            }
        )

    if not raw_tracks:
        return []

    # Filter out DRC twins when normal counterpart exists
    filtered = [t for t in raw_tracks if not (t["is_drc"] and t["base_fid"] in non_drc_itags)]
    if not filtered:
        filtered = raw_tracks

    distinct_langs = {t["lang"].lower() for t in filtered if t["lang"]}
    has_multi_lang = len(distinct_langs) > 1

    # Deduplicate cleanly so the picker stays crisp like Seal
    dedup: dict[tuple[Any, ...], dict[str, Any]] = {}
    for t in filtered:
        if has_multi_lang:
            kind = "desc" if t["is_desc"] else ("orig" if t["is_orig"] else "dub")
            key = (t["lang"].lower(), kind, t["ext"])
        else:
            key = (t["fid"] or f"{t['ext']}_{t['abr']}",)
        prev = dedup.get(key)
        if prev is None or (t["abr"], t["size_bytes"]) > (prev["abr"], prev["size_bytes"]):
            dedup[key] = t

    tracks_list = list(dedup.values())

    def _sort_key(t: dict[str, Any]) -> tuple[Any, ...]:
        if has_multi_lang:
            lang_low = t["lang"].lower()
            # Original first, then Persian/English priority, then alphabetical, then highest bitrate
            lang_prio = 0 if t["is_orig"] else (1 if lang_low.startswith("fa") else (2 if lang_low.startswith("en") else 3))
            return (lang_prio, 1 if t["is_desc"] else 0, t["disp_name"].lower(), -t["abr"])
        return (-t["abr"], 0 if t["ext"] == "m4a" else 1, -t["size_bytes"])

    tracks_list.sort(key=_sort_key)

    out: list[dict[str, Any]] = []
    for t in tracks_list:
        abr_str = f"{t['abr']}k" if t["abr"] > 0 else ""
        sz_str = f" (~{format_bytes(t['size_bytes'])})" if t["size_bytes"] > 0 else ""
        codec_part = f"{t['codec']} {abr_str}".strip()

        if has_multi_lang and t["lang"]:
            kind = "desc" if t["is_desc"] else ("orig" if t["is_orig"] else "dub")
            selector = f"lang:{t['lang']}:{t['ext']}:{kind}"
            name_part = t["disp_name"] or t["lang"].upper()
            if t["is_orig"] and "original" not in name_part.lower():
                name_part = f"{name_part} (Original)"
            label = f"{name_part}  •  {codec_part}{sz_str}"
            short_label = f"{t['lang'].upper()} • {t['codec'].split()[0]}"
        else:
            fid = t["fid"]
            selector = f"id:{fid}" if fid else (f"lang:{t['lang']}:{t['ext']}:orig" if t["lang"] else "auto")
            prefix = f"{t['disp_name']}  •  " if (t["disp_name"] and t["lang"] and len(t["disp_name"]) > 3) else ""
            label = f"{prefix}{codec_part}{sz_str}"
            short_label = f"{t['codec'].split()[0]} {abr_str}".strip()

        out.append(
            {
                "selector": selector,
                "label": label,
                "short_label": short_label,
                "ext": t["ext"],
                "abr": t["abr"],
                "lang": t["lang"],
                "is_default": t["is_default"],
                "is_multi_lang": has_multi_lang,
                "size_bytes": t["size_bytes"],
            }
        )

    return out


try:
    from yt_dlp.utils import DownloadCancelled as _YdlDownloadCancelled
except Exception:
    class _YdlDownloadCancelled(Exception):  # type: ignore[no-redef]
        pass


class DownloadPaused(_YdlDownloadCancelled):
    """Raised when user pauses or closes the app while keeping partial files (bypasses yt-dlp ignoreerrors)."""


class DownloadCancelled(_YdlDownloadCancelled):
    """Raised when user explicitly cancels/removes a download (bypasses yt-dlp ignoreerrors)."""


class _CombinedStopEvent:
    """Duck-typed Event so FFmpeg subtitle mux/burn stops immediately on either Cancel OR Pause/App-Close."""

    def __init__(self, pause_event: threading.Event | None, cancel_event: threading.Event | None) -> None:
        self._pause = pause_event
        self._cancel = cancel_event

    def is_set(self) -> bool:
        return bool((self._cancel and self._cancel.is_set()) or (self._pause and self._pause.is_set()))


@dataclass
class MediaInfo:
    url: str
    title: str
    id: str = ""
    extractor: str = ""
    channel: str = ""
    duration: int = 0
    thumbnail_url: str = ""
    is_playlist: bool = False
    playlist_count: int = 0
    webpage_url: str = ""
    has_list_param: bool = False
    entries: list[dict[str, Any]] = field(default_factory=list)
    available_subtitles: list[dict[str, Any]] = field(default_factory=list)
    available_qualities: list[str] = field(default_factory=list)
    quality_sizes: dict[str, int] = field(default_factory=dict)
    available_audio_tracks: list[dict[str, Any]] = field(default_factory=list)


# ------------------------------------------------------------------
# Binary discovery (FFmpeg & Aria2c)
# ------------------------------------------------------------------


def find_ffmpeg() -> str | None:
    for base in (BUNDLE_DIR, APP_DIR):
        for candidate in (base / "bin" / "ffmpeg.exe", base / "ffmpeg.exe"):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("ffmpeg")


def check_ffmpeg() -> tuple[bool, str]:
    path = find_ffmpeg()
    if not path:
        return False, "Not found"
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [path, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )
        first_line = (proc.stdout or "").splitlines()[0] if proc.stdout else "Available"
        match = re.search(r"ffmpeg version ([^\s]+)", first_line, re.IGNORECASE)
        return True, match.group(1) if match else "Available"
    except Exception:
        return True, "Available"


def find_aria2c() -> str | None:
    for base in (BUNDLE_DIR, APP_DIR):
        for candidate in (base / "bin" / "aria2c.exe", base / "aria2c.exe"):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("aria2c")


def check_aria2c() -> tuple[bool, str]:
    path = find_aria2c()
    if not path:
        return False, "Not found"
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )
        first_line = (proc.stdout or "").splitlines()[0] if proc.stdout else "Available"
        match = re.search(r"aria2 version ([^\s]+)", first_line, re.IGNORECASE)
        return True, match.group(1) if match else "Available"
    except Exception:
        return True, "Available"


def find_deno() -> str | None:
    for base in (BUNDLE_DIR, APP_DIR):
        for candidate in (base / "bin" / "deno.exe", base / "deno.exe"):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("deno")


def find_node() -> str | None:
    for base in (BUNDLE_DIR, APP_DIR):
        for candidate in (base / "bin" / "node.exe", base / "node.exe"):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("node")


def build_js_runtimes() -> dict[str, dict[str, Any]]:
    """Build explicit js_runtimes map so yt-dlp finds Deno/Node even in %LOCALAPPDATA%\\MediaDrop\\bin."""
    runtimes: dict[str, dict[str, Any]] = {}
    deno_p = find_deno()
    node_p = find_node()
    if deno_p:
        runtimes["deno"] = {"path": deno_p}
    if node_p:
        runtimes["node"] = {"path": node_p}
    return runtimes if runtimes else {"deno": {}, "node": {}}


def check_js_runtime() -> tuple[bool, str]:
    for label, path in (("Deno", find_deno()), ("Node", find_node())):
        if not path:
            continue
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [path, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=creationflags,
            )
            first = ((proc.stdout or proc.stderr or "").splitlines() or [""])[0].strip()
            if label == "Deno":
                m = re.search(r"deno\s+([^\s]+)", first, re.IGNORECASE)
                return True, f"Deno {m.group(1)}" if m else "Deno"
            return True, f"Node {first.lstrip('vV')}" if first else "Node"
        except Exception:
            return True, label
    return False, "Not found"


def get_ytdlp_version() -> str:
    try:
        import yt_dlp.version

        return str(yt_dlp.version.__version__)
    except Exception:
        return "Not installed"


def update_ytdlp(proxy_url: str = "") -> tuple[bool, str]:
    if IS_FROZEN:
        return False, "Standalone .exe uses bundled yt-dlp. Click 'Check for updates' above for newer app releases."
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp[default]", "curl_cffi"]
        if proxy_url and proxy_url.startswith("http"):
            cmd.extend(["--proxy", proxy_url])
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=creationflags,
        )
        if proc.returncode == 0:
            ver_proc = subprocess.run(
                [sys.executable, "-c", "import yt_dlp.version; print(yt_dlp.version.__version__)"],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=creationflags,
            )
            new_ver = (ver_proc.stdout or "").strip() or get_ytdlp_version()
            return True, f"yt-dlp updated ({new_ver}). Restart app to apply if upgraded."
        err = (proc.stderr or proc.stdout or "Unknown pip error").strip()
        return False, err.splitlines()[-1] if err else "Update failed"
    except Exception as exc:
        return False, str(exc)


# ------------------------------------------------------------------
# Formatting, Cookies, Archive & Duplicate Detection
# ------------------------------------------------------------------


def build_cookie_options(cookies_source: str, cookies_file: str = "") -> dict[str, Any]:
    src = (cookies_source or "none").strip().lower()
    if src == "none":
        return {}
    if src == "youtube_signin":
        stream = get_youtube_cookie_stream()
        if stream is not None:
            return {"cookiefile": stream}
        return {}
    if src == "file":
        if cookies_file and os.path.isfile(cookies_file):
            return {"cookiefile": cookies_file}
        return {}
    if src in ("chrome", "edge", "firefox", "brave", "opera"):
        return {"cookiesfrombrowser": (src,)}
    return {}


def format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return ""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m}:{s:02d}"


def format_speed(speed_bps: float | None, unit: str = "MB/s") -> str:
    if not speed_bps or speed_bps <= 0:
        return ""
    if unit == "Mbps":
        mbps = (speed_bps * 8.0) / 1_000_000.0
        return f"{(speed_bps * 8.0) / 1_000.0:.0f} Kbps" if mbps < 1.0 else f"{mbps:.1f} Mbps"
    mbs = speed_bps / (1024.0 * 1024.0)
    return f"{speed_bps / 1024.0:.0f} KB/s" if mbs < 1.0 else f"{mbs:.1f} MB/s"


def format_eta(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return ""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def format_bytes(num_bytes: int | float | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.1f} TB"


def compress_playlist_indices(indices: list[int]) -> str:
    """Turn sorted 1-based indices like [1,2,3,5,8,9] into '1-3,5,8-9' for yt-dlp."""
    clean = sorted({int(i) for i in indices if int(i) > 0})
    if not clean:
        return ""
    ranges: list[str] = []
    start = prev = clean[0]
    for num in clean[1:]:
        if num == prev + 1:
            prev = num
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = num
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ",".join(ranges)


def count_playlist_items_spec(spec: str) -> int:
    """Count how many videos are in a compressed playlist_items spec like '1-3,5,8-10'."""
    if not spec or not spec.strip():
        return 0
    total = 0
    for part in spec.split(","):
        p = part.strip()
        if not p:
            continue
        if "-" in p:
            a, b = p.split("-", 1)
            if a.strip().isdigit() and b.strip().isdigit():
                lo, hi = int(a), int(b)
                if hi >= lo:
                    total += hi - lo + 1
        elif p.isdigit():
            total += 1
    return total


_WIN_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_windows_title(title: str) -> str:
    """Approximate yt-dlp windowsfilenames sanitization with Windows reserved device-name protection."""
    if not title:
        return ""
    repl = {'"': "'", ":": " -", "|": "-", "/": "_", "\\": "_", "?": "", "*": "_", "<": "_", ">": "_"}
    out = "".join(repl.get(ch, ch) for ch in title if ord(ch) >= 32)
    out = out.strip().rstrip(". ")
    base_check = out.split(".", 1)[0].strip().upper()
    if base_check in _WIN_RESERVED_NAMES:
        out = f"_{out}"
    return out


_KNOWN_FILE_EXTENSIONS = {
    ".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".flac", ".wav", ".opus", ".srt", ".vtt", ".ass",
}


def sanitize_custom_filename(name: str, target_ext: str = "") -> str:
    """Sanitize a user-entered filename stem, stripping accidental trailing media/subtitle extensions."""
    raw = (name or "").strip()
    if not raw:
        return ""
    norm_ext = f".{target_ext.strip().lower().lstrip('.')}" if (target_ext or "").strip() else ""
    stem = raw
    p = Path(raw)
    suf = p.suffix.lower()
    if suf and ((norm_ext and suf == norm_ext) or suf in _KNOWN_FILE_EXTENSIONS):
        candidate = raw[: -len(suf)].strip()
        if candidate:
            stem = candidate
    return sanitize_windows_title(stem)[:160].strip().rstrip(". ")


def _sanitize_subtitle_lang_tag(lang: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", (lang or "").strip()).strip("._")[:24]


def _sanitize_subtitle_ext(ext: str, fallback: str = ".srt") -> str:
    clean = (ext or "").strip().lower()
    if clean in (".srt", ".vtt", ".ass", ".ssa"):
        return clean
    fb = (fallback or ".srt").strip().lower()
    return fb if fb.startswith(".") else f".{fb}"


def format_quality_tag(mode: str, fmt: str, quality: str) -> str:
    """Short deterministic quality tag for collision-free filenames & quality-aware duplicate detection."""
    m = (mode or "video").strip().lower()
    f = (fmt or "").strip().lower().lstrip(".")
    q = (quality or "").strip()
    if m == "audio":
        if f in ("flac", "wav"):
            return f.upper()
        m_k = re.search(r"(\d{2,4})\s*k", q, re.IGNORECASE)
        if m_k:
            return f"{m_k.group(1)}k"
        return re.sub(r"[^A-Za-z0-9_-]", "", q)[:10] or f.upper() or "Audio"
    if m == "subtitles":
        return ""
    max_h = parse_quality_max_height(q)
    if max_h:
        return f"{max_h}p"
    if not q or q.lower() == "best":
        return "Best"
    return re.sub(r"[^A-Za-z0-9_-]", "", q)[:12] or "Best"


def next_noncolliding_path(target: Path) -> Path:
    """Return `target` if free, otherwise `stem (2).ext`, `stem (3).ext`, etc. so existing files are never overwritten."""
    if not target.exists():
        return target
    base_stem = re.sub(r"\s+\(\d+\)$", "", target.stem)
    counter = 2
    while True:
        cand = target.with_name(f"{base_stem} ({counter}){target.suffix}")
        if not cand.exists():
            return cand
        counter += 1


AUDIO_EXTENSIONS = {".mp3", ".m4a", ".flac", ".wav", ".opus"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm"}


def archive_path_for_mode(save_dir: str, mode: str = "video") -> Path:
    fname = "downloaded_archive_audio.txt" if (mode or "").lower() == "audio" else "downloaded_archive.txt"
    return Path(save_dir) / fname


def read_archive_ids(save_dir: str, mode: str = "video") -> set[str]:
    """Read all recorded video IDs from the mode-specific archive file in save_dir."""
    ids: set[str] = set()
    if not save_dir:
        return ids
    archive_path = archive_path_for_mode(save_dir, mode)
    if not archive_path.is_file():
        return ids
    try:
        for line in archive_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.strip().split()
            if len(parts) >= 2:
                ids.add(parts[1])
            elif len(parts) == 1 and parts[0]:
                ids.add(parts[0])
    except Exception:
        pass
    return ids


def record_in_archive(save_dir: str, extractor: str, video_id: str, mode: str = "video") -> None:
    if not save_dir or not video_id:
        return
    ext_key = (extractor or "youtube").strip().lower()
    archive_path = archive_path_for_mode(save_dir, mode)
    existing = read_archive_ids(save_dir, mode)
    if video_id in existing:
        return
    try:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with archive_path.open("a", encoding="utf-8") as f:
            f.write(f"{ext_key} {video_id}\n")
    except Exception:
        pass


def extract_youtube_video_id(url: str) -> str:
    if not url:
        return ""
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else ""


_CLIP_TAG_RE = re.compile(r"\[\d{2}-\d{2}(?:-\d{2})?_(?:\d{2}-\d{2}(?:-\d{2})?|end)\]", re.IGNORECASE)


def check_duplicate_status(
    url: str,
    title: str,
    video_id: str,
    is_playlist: bool,
    entries: list[dict[str, Any]],
    save_dir: str,
    history_items: list[Any],
    target_ext: str = "",
    quality: str = "",
    audio_track: str = "",
) -> dict[str, Any]:
    """Detect whether a single video or playlist items already exist (quality, audio-track & non-clip aware)."""
    clean_ext = f".{target_ext.lower().lstrip('.')}" if target_ext else ""
    target_mode = "audio" if clean_ext in AUDIO_EXTENSIONS else ("subtitles" if clean_ext in (".srt", ".vtt", ".ass") else "video")
    if target_mode == "subtitles":
        return {
            "is_duplicate": False,
            "is_playlist": is_playlist,
            "duplicate_count": 0,
            "total_count": len(entries) if is_playlist else 1,
            "existing_path": "",
            "reason": "",
        }

    match_exts = AUDIO_EXTENSIONS if target_mode == "audio" else VIDEO_EXTENSIONS
    archive_ids = read_archive_ids(save_dir, mode=target_mode)
    req_q_tag = format_quality_tag(target_mode, clean_ext, quality).lower() if quality else ""
    req_a_tag = format_audio_track_tag(audio_track).lower() if (target_mode == "video" and audio_track) else ""

    completed_any_vid: set[str] = set()
    completed_match_by_vid: dict[str, str] = {}
    completed_match_by_url: dict[str, str] = {}

    for it in history_items:
        if getattr(it, "status", "") == "completed":
            # A trimmed clip must NEVER mark the full video as "Already downloaded"
            if getattr(it, "clip_start", "") or getattr(it, "clip_end", ""):
                continue
            it_mode = (getattr(it, "mode", "") or "video").lower()
            if it_mode != target_mode:
                continue
            out_p = getattr(it, "output_path", "") or ""
            if out_p and os.path.isfile(out_p):
                vid = getattr(it, "video_id", "") or extract_youtube_video_id(getattr(it, "url", ""))
                if vid:
                    completed_any_vid.add(vid)
                it_q_tag = format_quality_tag(it_mode, getattr(it, "format", ""), getattr(it, "quality", "")).lower()
                it_a_tag = format_audio_track_tag(getattr(it, "audio_track", "")).lower() if it_mode == "video" else ""
                if req_q_tag and it_q_tag and it_q_tag != req_q_tag:
                    continue
                if it_a_tag != req_a_tag:
                    continue
                if vid and vid not in completed_match_by_vid:
                    completed_match_by_vid[vid] = out_p
                u = (getattr(it, "url", "") or "").strip()
                if u and u not in completed_match_by_url:
                    completed_match_by_url[u] = out_p

    known_ids = set(archive_ids) | completed_any_vid

    if is_playlist:
        dup_count = 0
        for ent in entries:
            eid = str(ent.get("id") or "")
            is_dup = bool(eid and eid in known_ids)
            ent["already_downloaded"] = is_dup
            if is_dup:
                dup_count += 1
        return {
            "is_duplicate": dup_count > 0,
            "is_playlist": True,
            "duplicate_count": dup_count,
            "total_count": len(entries),
            "existing_path": "",
            "reason": "playlist_partial" if dup_count < len(entries) else "playlist_all",
        }

    vid = video_id or extract_youtube_video_id(url)
    # 1. Exact completed history match (same mode, quality & audio track) with existing file on disk
    if vid and vid in completed_match_by_vid:
        return {
            "is_duplicate": True,
            "is_playlist": False,
            "duplicate_count": 1,
            "total_count": 1,
            "existing_path": completed_match_by_vid[vid],
            "reason": "file",
        }
    if url.strip() in completed_match_by_url:
        return {
            "is_duplicate": True,
            "is_playlist": False,
            "duplicate_count": 1,
            "total_count": 1,
            "existing_path": completed_match_by_url[url.strip()],
            "reason": "file",
        }

    # 2. Matching filename on disk inside save_dir (aware of [quality] & [id] tags + legacy untagged files)
    if save_dir and os.path.isdir(save_dir):
        clean_stem = sanitize_windows_title(title) if title else ""
        q_disp = format_quality_tag(target_mode, clean_ext, quality) if quality else ""
        a_disp = format_audio_track_tag(audio_track) if (target_mode == "video" and audio_track) else ""

        if clean_stem and clean_ext:
            candidates: list[Path] = []
            tags_part = "".join(f" [{tg}]" for tg in (q_disp, a_disp) if tg)
            if vid:
                candidates.append(Path(save_dir) / f"{clean_stem[:135]}{tags_part} [{vid}]{clean_ext}")
            if tags_part:
                candidates.append(Path(save_dir) / f"{clean_stem[:135]}{tags_part}{clean_ext}")
            if not req_q_tag and not req_a_tag:
                candidates.append(Path(save_dir) / f"{clean_stem}{clean_ext}")
            for exact_candidate in candidates:
                if exact_candidate.is_file():
                    return {
                        "is_duplicate": True,
                        "is_playlist": False,
                        "duplicate_count": 1,
                        "total_count": 1,
                        "existing_path": str(exact_candidate),
                        "reason": "filename",
                    }

        try:
            vid_tok = f"[{vid.lower()}]" if vid else ""
            q_tok = f"[{req_q_tag}]" if req_q_tag else ""
            a_tok = f"[{req_a_tag}]" if req_a_tag else ""
            low_stem = clean_stem.lower()[:110] if clean_stem else ""
            for child in Path(save_dir).iterdir():
                if not (child.is_file() and child.suffix.lower() in match_exts):
                    continue
                c_stem_low = child.stem.lower()
                # Never treat a saved Trim/Clip file as the full video
                if _CLIP_TAG_RE.search(c_stem_low):
                    continue
                if vid_tok and vid_tok in c_stem_low:
                    if q_tok and q_tok not in c_stem_low:
                        continue
                    if a_tok and a_tok not in c_stem_low:
                        continue
                    if not a_tok and re.search(r"\[a\d+\]", c_stem_low):
                        continue
                    return {
                        "is_duplicate": True,
                        "is_playlist": False,
                        "duplicate_count": 1,
                        "total_count": 1,
                        "existing_path": str(child),
                        "reason": "filename",
                    }
                # Legacy untagged file match (only when no other quality of this video is known in history)
                if (
                    low_stem
                    and not req_a_tag
                    and "[" not in c_stem_low
                    and c_stem_low[:110] == low_stem
                    and (not vid or vid not in completed_any_vid)
                ):
                    return {
                        "is_duplicate": True,
                        "is_playlist": False,
                        "duplicate_count": 1,
                        "total_count": 1,
                        "existing_path": str(child),
                        "reason": "filename",
                    }
        except Exception:
            pass

    # 3. Video ID recorded in external mode-specific archive file (only when history has no quality record for vid)
    if vid and vid in archive_ids and vid not in completed_any_vid and not req_a_tag:
        return {
            "is_duplicate": True,
            "is_playlist": False,
            "duplicate_count": 1,
            "total_count": 1,
            "existing_path": "",
            "reason": "archive",
        }

    return {
        "is_duplicate": False,
        "is_playlist": False,
        "duplicate_count": 0,
        "total_count": 1,
        "existing_path": "",
        "reason": "",
    }


# ------------------------------------------------------------------
# Thumbnail & Metadata Preview (Proxy & IPv4 aware)
# ------------------------------------------------------------------


def download_thumbnail(url: str, item_id: str, proxy: ResolvedProxy | None = None) -> str:
    """Download and cache thumbnail locally through active HTTP/SOCKS5/authenticated proxy."""
    if not url:
        return ""
    try:
        THUMBS_DIR.mkdir(parents=True, exist_ok=True)
        dest = THUMBS_DIR / f"{item_id}.jpg"
        # Use lightweight ~8KB mqdefault.jpg instead of 350KB maxresdefault.jpg for instant preview loading
        fast_url = url
        if "i.ytimg.com/vi/" in url and ("maxresdefault" in url or "sddefault" in url):
            fast_url = re.sub(r"/(?:maxresdefault|sddefault)\.(?:jpg|webp)", "/mqdefault.jpg", url)
        status, data = http_get_bytes(fast_url, proxy=proxy, headers={"User-Agent": "Mozilla/5.0"}, timeout=8.0)
        if status >= 400 or not data:
            return ""
        from io import BytesIO
        from PIL import Image

        img = Image.open(BytesIO(data)).convert("RGB")
        img.thumbnail((320, 180))
        img.save(dest, format="JPEG", quality=85)
        return str(dest)
    except Exception:
        return ""


def fetch_youtube_oembed_fast(url: str, proxy: ResolvedProxy | None = None) -> MediaInfo | None:
    """Ultra-fast (~0.3s) YouTube metadata preview via official oEmbed endpoint (HTTP/SOCKS5 proxy aware)."""
    vid_id = extract_youtube_video_id(url)
    if not vid_id:
        return None
    low = url.lower()
    # Skip oEmbed for pure /playlist?list= pages (those need yt-dlp flat playlist listing)
    if "/playlist?" in low:
        return None

    import urllib.parse

    canonical = f"https://www.youtube.com/watch?v={vid_id}"
    oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(canonical, safe='')}&format=json"
    try:
        status, raw_body = http_get_bytes(oembed_url, proxy=proxy, headers={"User-Agent": "Mozilla/5.0"}, timeout=4.0)
        if status >= 400 or not raw_body:
            return None
        data = json.loads(raw_body.decode("utf-8", errors="replace"))
        title = str(data.get("title") or "").strip()
        if not title:
            return None
        channel = str(data.get("author_name") or "").strip()
        thumb = f"https://i.ytimg.com/vi/{vid_id}/mqdefault.jpg"
        has_list_param = "list=" in low and ("watch?" in low or "youtu.be/" in low)
        return MediaInfo(
            url=url,
            id=vid_id,
            extractor="youtube",
            title=title,
            channel=channel,
            duration=0,
            thumbnail_url=thumb,
            is_playlist=False,
            playlist_count=0,
            webpage_url=canonical,
            has_list_param=has_list_param,
            entries=[],
            available_subtitles=[],
        )
    except Exception:
        return None


# Short-lived thread-safe in-memory cache of raw yt-dlp info dicts so subtitle-only & quick re-previews take 0ms!
_CACHE_LOCK = threading.Lock()
_RAW_INFO_CACHE: dict[str, tuple[float, dict[str, Any], Any]] = {}


def get_cached_raw_info(url: str) -> tuple[dict[str, Any] | None, Any]:
    key = (url or "").strip()
    with _CACHE_LOCK:
        hit = _RAW_INFO_CACHE.get(key)
    if hit and (time.monotonic() - hit[0]) < 600.0:
        return hit[1], hit[2]
    return None, None


def _apply_network_opts(opts: dict[str, Any], proxy: ResolvedProxy | None, force_ipv4: bool) -> None:
    if force_ipv4:
        opts["source_address"] = "0.0.0.0"
    if proxy:
        if proxy.active and proxy.ytdlp_proxy:
            opts["proxy"] = proxy.ytdlp_proxy
        else:
            opts["proxy"] = ""


def _load_netscape_cookiejar(cookies_source: str, cookies_file: str = "") -> tuple[Any, dict[str, str]]:
    """Load YouTube cookies in RAM (DPAPI for in-app sign-in, or user-chosen Netscape file)."""
    src = (cookies_source or "none").strip().lower()
    if src == "youtube_signin":
        return load_youtube_cookiejar()
    if src == "file" and cookies_file and os.path.isfile(cookies_file):
        try:
            from http.cookiejar import MozillaCookieJar

            def _is_yt(dom: str) -> bool:
                d = (dom or "").strip().lstrip(".").lower()
                return d == "youtube.com" or d.endswith(".youtube.com")

            jar = MozillaCookieJar()
            jar.load(str(Path(cookies_file)), ignore_discard=True, ignore_expires=True)
            cd = {c.name: c.value for c in jar if _is_yt(c.domain)}
            return jar, cd
        except Exception:
            return None, {}
    return None, {}


def _build_yt_caption_maps(player_resp: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build yt-dlp-compatible subtitles & automatic_captions maps directly from ytInitialPlayerResponse."""
    caps = (player_resp.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}
    caption_tracks = caps.get("captionTracks") or []
    trans_langs = caps.get("translationLanguages") or []

    manual_subs: dict[str, list[dict[str, Any]]] = {}
    auto_subs: dict[str, list[dict[str, Any]]] = {}

    def _track_text(obj: Any) -> str:
        if isinstance(obj, dict):
            if obj.get("simpleText"):
                return str(obj["simpleText"])
            runs = obj.get("runs")
            if isinstance(runs, list):
                return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict))
        return ""

    def _fmt_entries(base_url: str, name: str) -> list[dict[str, Any]]:
        sep = "&" if "?" in base_url else "?"
        out: list[dict[str, Any]] = []
        for fmt_code in ("json3", "srv1", "srv2", "srv3", "ttml", "vtt"):
            out.append({"ext": fmt_code, "url": f"{base_url}{sep}fmt={fmt_code}", "name": name})
        return out

    translatable_base = ""
    for tr in caption_tracks:
        if not isinstance(tr, dict):
            continue
        base_url = str(tr.get("baseUrl") or "").strip()
        lang_code = str(tr.get("languageCode") or "").strip()
        if not base_url or not lang_code:
            continue
        name = _track_text(tr.get("name")) or lang_code
        is_asr = str(tr.get("kind") or "").lower() == "asr"
        if is_asr:
            orig_code = f"{lang_code}-orig" if tr.get("isTranslatable") else lang_code
            auto_subs[orig_code] = _fmt_entries(base_url, name)
            if not translatable_base and tr.get("isTranslatable"):
                translatable_base = base_url
        else:
            manual_subs[lang_code] = _fmt_entries(base_url, name)
            if not translatable_base and tr.get("isTranslatable"):
                translatable_base = base_url

    if translatable_base and trans_langs:
        sep = "&" if "?" in translatable_base else "?"
        for tl in trans_langs:
            if not isinstance(tl, dict):
                continue
            t_code = str(tl.get("languageCode") or "").strip()
            if not t_code:
                continue
            t_name = _track_text(tl.get("languageName")) or t_code
            if t_code not in auto_subs:
                t_url = f"{translatable_base}{sep}tlang={t_code}"
                auto_subs[t_code] = _fmt_entries(t_url, t_name)

    return manual_subs, auto_subs


def _fetch_youtube_watch_fast(
    url: str,
    cookies_source: str = "none",
    cookies_file: str = "",
    proxy: ResolvedProxy | None = None,
) -> MediaInfo | None:
    """Ultra-fast (~2s) single-video YouTube parser via streamed watch HTML (NO base.js / NO Node.js overhead).

    Extracts title, duration, ALL subtitles, AND exact available video qualities in a single HTTP request!
    """
    vid_id = extract_youtube_video_id(url)
    if not vid_id:
        return None
    low = url.lower()
    if "/playlist?" in low:
        return None
    # Browser cookie extraction needs yt-dlp directly
    if (cookies_source or "none").strip().lower() in ("chrome", "edge", "firefox", "brave", "opera"):
        return None

    try:
        from curl_cffi import requests as c_req
    except Exception:
        return None

    jar, cookies_dict = _load_netscape_cookiejar(cookies_source, cookies_file)
    proxies: dict[str, str] | None = None
    if proxy:
        if proxy.active and proxy.ytdlp_proxy:
            proxies = {"http": proxy.ytdlp_proxy, "https": proxy.ytdlp_proxy}
        else:
            proxies = {"http": "", "https": ""}

    watch_url = f"https://www.youtube.com/watch?v={vid_id}&hl=en&bpctr=9999999999"
    try:
        resp = c_req.get(
            watch_url,
            cookies=cookies_dict or None,
            proxies=proxies,
            impersonate="chrome",
            timeout=10,
            stream=True,
        )
        buf = bytearray()
        marker = b"ytInitialPlayerResponse"
        player_resp: dict[str, Any] | None = None
        decoder = json.JSONDecoder()
        try:
            for chunk in resp.iter_content(chunk_size=32768):
                if not chunk:
                    continue
                buf.extend(chunk)
                idx = buf.find(marker)
                if idx != -1:
                    eq = buf.find(b"{", idx)
                    if eq != -1 and b"</script>" in buf[eq:]:
                        txt = buf[eq:].decode("utf-8", errors="ignore")
                        try:
                            player_resp, _ = decoder.raw_decode(txt)
                            break
                        except Exception:
                            pass
                if len(buf) > 2_500_000:
                    break
        finally:
            try:
                resp.close()
            except Exception:
                pass
    except Exception:
        return None

    if not isinstance(player_resp, dict):
        return None

    play_info = player_resp.get("playabilityStatus") or {}
    play_status = str(play_info.get("status") or "").upper()
    if play_status != "OK":
        reason = str(play_info.get("reason") or "").strip()
        if not reason:
            err_screen = ((play_info.get("errorScreen") or {}).get("playerErrorMessageRenderer") or {})
            r_obj = err_screen.get("reason") or {}
            if isinstance(r_obj, dict):
                reason = str(r_obj.get("simpleText") or "".join(
                    str(x.get("text") or "") for x in (r_obj.get("runs") or []) if isinstance(x, dict)
                )).strip()
        low_r = reason.lower()
        if play_status == "LOGIN_REQUIRED" or any(
            tok in low_r for tok in ("sign in", "not a bot", "confirm you", "login")
        ):
            raise RuntimeError(reason or "Sign in to confirm you're not a bot")
        return None

    vd = player_resp.get("videoDetails") or {}
    title = str(vd.get("title") or "").strip()
    if not title:
        return None

    channel = str(vd.get("author") or "").strip()
    try:
        duration = int(vd.get("lengthSeconds") or 0)
    except (TypeError, ValueError):
        duration = 0

    sd = player_resp.get("streamingData") or {}
    raw_formats = list(sd.get("adaptiveFormats") or []) + list(sd.get("formats") or [])
    avail_qualities = extract_available_qualities(raw_formats)
    qual_sizes = extract_quality_sizes(raw_formats, duration=duration)
    avail_audio = extract_available_audio_tracks(raw_formats, duration=duration)

    manual_subs, auto_subs = _build_yt_caption_maps(player_resp)
    thumb = f"https://i.ytimg.com/vi/{vid_id}/mqdefault.jpg"
    canonical = f"https://www.youtube.com/watch?v={vid_id}"
    is_watch_with_list = "list=" in low and ("watch?" in low or "youtu.be/" in low)

    synthetic_info: dict[str, Any] = {
        "id": vid_id,
        "extractor": "youtube",
        "extractor_key": "Youtube",
        "title": title,
        "uploader": channel,
        "channel": channel,
        "duration": duration,
        "thumbnail": thumb,
        "webpage_url": canonical,
        "subtitles": manual_subs,
        "automatic_captions": auto_subs,
    }
    with _CACHE_LOCK:
        if len(_RAW_INFO_CACHE) > 20:
            _RAW_INFO_CACHE.clear()
        _RAW_INFO_CACHE[url.strip()] = (time.monotonic(), synthetic_info, jar)

    avail_subs = extract_available_subtitles(synthetic_info)
    return MediaInfo(
        url=url,
        id=vid_id,
        extractor="youtube",
        title=title,
        channel=channel,
        duration=duration,
        thumbnail_url=thumb,
        is_playlist=False,
        playlist_count=0,
        webpage_url=canonical,
        has_list_param=is_watch_with_list,
        entries=[],
        available_subtitles=avail_subs,
        available_qualities=avail_qualities,
        quality_sizes=qual_sizes,
        available_audio_tracks=avail_audio,
    )


def fetch_info(
    url: str,
    cookies_source: str = "none",
    cookies_file: str = "",
    proxy: ResolvedProxy | None = None,
    force_ipv4: bool = True,
    want_playlist: bool | None = None,
) -> MediaInfo:
    """Fast metadata, subtitles, video qualities & playlist entry list extraction."""
    has_list_param = "list=" in url.lower()
    is_watch_with_list = has_list_param and ("watch?" in url.lower() or "youtu.be/" in url.lower())

    if want_playlist is True:
        noplaylist = False
    elif want_playlist is False:
        noplaylist = True
    else:
        # Pure /playlist?list=... loads playlist automatically; watch?v=...&list=... defaults to single video unless toggled
        noplaylist = True if is_watch_with_list else False

    # Fast path (~2s instead of ~10s) for single YouTube videos: gets title + ALL subtitles + exact qualities!
    if noplaylist or (not has_list_param and "/playlist?" not in url.lower()):
        fast_info = _fetch_youtube_watch_fast(
            url=url,
            cookies_source=cookies_source,
            cookies_file=cookies_file,
            proxy=proxy,
        )
        if fast_info is not None:
            return fast_info

    import yt_dlp

    is_playlist_req = (not noplaylist) and (has_list_param or "/playlist?" in url.lower())
    collected_errors: list[str] = []

    class _PreviewErrLogger:
        def debug(self, _msg: str) -> None:
            pass

        def warning(self, _msg: str) -> None:
            pass

        def error(self, msg: str) -> None:
            if msg:
                collected_errors.append(str(msg).strip())

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "logger": _PreviewErrLogger(),
        "skip_download": True,
        "extract_flat": "in_playlist",
        "noplaylist": noplaylist,
        "ignoreerrors": is_playlist_req,
        "socket_timeout": 18,
        "js_runtimes": build_js_runtimes(),
        # Skip heavy DASH/HLS manifest fetches during preview — keeps 100% of subtitles & metadata!
        "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
    }
    _apply_network_opts(opts, proxy, force_ipv4)
    opts.update(build_cookie_options(cookies_source, cookies_file))

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        jar = getattr(ydl, "cookiejar", None)

    if not info:
        err_msg = collected_errors[-1] if collected_errors else "Could not read media info from this link."
        logger.warning("Preview fetch_info returned empty for %s: %s", url, err_msg)
        raise ValueError(err_msg)

    is_playlist = info.get("_type") == "playlist" or "entries" in info
    if not is_playlist:
        with _CACHE_LOCK:
            if len(_RAW_INFO_CACHE) > 20:
                _RAW_INFO_CACHE.clear()
            _RAW_INFO_CACHE[url.strip()] = (time.monotonic(), info, jar)
    raw_entries = list(info.get("entries") or []) if is_playlist else []

    parsed_entries: list[dict[str, Any]] = []
    first_valid: dict[str, Any] = {}
    for idx, ent in enumerate(raw_entries, start=1):
        if not ent:
            continue
        if not first_valid:
            first_valid = ent
        e_title = ent.get("title") or ent.get("id") or f"Video #{idx}"
        if e_title in ("[Private video]", "[Deleted video]"):
            continue
        parsed_entries.append(
            {
                "index": idx,
                "id": str(ent.get("id") or ""),
                "title": str(e_title),
                "duration": int(ent.get("duration") or 0),
                "channel": str(ent.get("uploader") or ent.get("channel") or ""),
                "already_downloaded": False,
            }
        )

    playlist_count = len(parsed_entries) if is_playlist else 0

    thumb = info.get("thumbnail") or ""
    if not thumb and info.get("thumbnails"):
        thumb = info["thumbnails"][-1].get("url", "")
    if not thumb and first_valid:
        thumb = first_valid.get("thumbnail") or ""
        if not thumb and first_valid.get("thumbnails"):
            thumb = first_valid["thumbnails"][-1].get("url", "")

    title = info.get("title") or info.get("id") or url
    channel = info.get("uploader") or info.get("channel") or info.get("extractor_key") or ""
    duration = int(info.get("duration") or 0)
    vid_id = str(info.get("id") or extract_youtube_video_id(url))
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").lower()

    avail_subs = [] if is_playlist else extract_available_subtitles(info)
    avail_quals = [] if is_playlist else extract_available_qualities(info.get("formats"))
    qual_sizes = {} if is_playlist else extract_quality_sizes(info.get("formats"), duration=duration)
    avail_audio = [] if is_playlist else extract_available_audio_tracks(info.get("formats"), duration=duration)

    return MediaInfo(
        url=url,
        id=vid_id,
        extractor=extractor,
        title=title,
        channel=channel,
        duration=duration,
        thumbnail_url=thumb,
        is_playlist=is_playlist,
        playlist_count=playlist_count,
        webpage_url=info.get("webpage_url") or url,
        has_list_param=is_watch_with_list,
        entries=parsed_entries,
        available_subtitles=avail_subs,
        available_qualities=avail_quals,
        quality_sizes=qual_sizes,
        available_audio_tracks=avail_audio,
    )


# ------------------------------------------------------------------
# Options Builder
# ------------------------------------------------------------------


def _build_custom_audio_expr(audio_track: str) -> str:
    """Build a strict yt-dlp audio format selector so chosen dub/track is never silently replaced."""
    tok = (audio_track or "").strip()
    if not tok or tok == "auto":
        return ""
    if tok.startswith("id:"):
        fid = re.sub(r"[^A-Za-z0-9_.-]", "", tok[3:])
        return fid if fid else ""
    if tok.startswith("lang:"):
        parts = tok.split(":")
        lang = re.sub(r"[^A-Za-z0-9_-]", "", parts[1] if len(parts) > 1 else "")
        ext = re.sub(r"[^A-Za-z0-9]", "", parts[2] if len(parts) > 2 else "")
        kind = (parts[3] if len(parts) > 3 else "").lower()
        if not lang:
            return ""
        base_lang = lang.split("-", 1)[0]
        cands: list[str] = []
        if kind == "orig":
            if ext:
                cands.append(f"bestaudio[language={lang}][format_note*=original][ext={ext}]")
            cands.append(f"bestaudio[language={lang}][format_note*=original]")
        if ext:
            cands.append(f"bestaudio[language={lang}][ext={ext}]")
        cands.append(f"bestaudio[language={lang}]")
        if base_lang and base_lang != lang:
            if ext:
                cands.append(f"bestaudio[language^={base_lang}][ext={ext}]")
            cands.append(f"bestaudio[language^={base_lang}]")
        elif ext:
            cands.append(f"bestaudio[language^={lang}][ext={ext}]")
            cands.append(f"bestaudio[language^={lang}]")
        return "(" + "/".join(dict.fromkeys(cands)) + ")"
    return ""


def format_audio_track_tag(audio_track: str) -> str:
    """Short filename suffix when user explicitly selects an audio track (avoids overwriting different dubs)."""
    tok = (audio_track or "").strip()
    if not tok or tok == "auto":
        return ""
    if tok.startswith("lang:"):
        parts = tok.split(":")
        lang = re.sub(r"[^A-Za-z0-9_-]", "", parts[1] if len(parts) > 1 else "")
        return lang.upper()[:12] if lang else ""
    if tok.startswith("id:"):
        fid = re.sub(r"[^A-Za-z0-9_-]", "", tok[3:])
        return f"a{fid}"[:12] if fid else ""
    return ""


def build_ydl_options(
    save_dir: str,
    mode: str = "video",
    fmt: str = "mp4",
    quality: str = "1080p",
    audio_track: str = "",
    is_playlist: bool = False,
    playlist_items: str = "",
    skip_existing: bool = True,
    force_overwrite: bool = False,
    is_resuming: bool = False,
    item_id: str = "",
    resume_target_path: str = "",
    subtitles: bool = False,
    subtitle_langs: str = "en",
    subtitle_mode: str = "none",
    subtitle_source: str = "video",
    subtitle_file: str = "",
    subtitle_font_size: str = "medium",
    clip_start: str = "",
    clip_end: str = "",
    embed_thumbnail: bool = False,
    cookies_source: str = "none",
    cookies_file: str = "",
    slow_mode: bool = False,
    slow_mode_mbs: float = 2.0,
    turbo_mode: bool = True,
    turbo_connections: int = 8,
    force_ipv4: bool = True,
    proxy: ResolvedProxy | None = None,
    custom_filename: str = "",
) -> dict[str, Any]:
    """Construct resume-friendly, proxy-aware, collision-safe, high-speed yt-dlp options."""
    os.makedirs(save_dir, exist_ok=True)
    mode = (mode or "video").lower()
    fmt = (fmt or ("mp4" if mode == "video" else "mp3")).lower()
    conns = max(2, min(16, int(turbo_connections or 8)))

    sub_mode = (subtitle_mode or "none").strip().lower()
    if sub_mode not in ("none", "soft", "hard", "separate"):
        sub_mode = "separate" if subtitles else "none"
    if mode == "audio":
        sub_mode = "none"
    elif subtitles and sub_mode == "none":
        sub_mode = "separate"
    has_subs = sub_mode != "none"
    sub_source = (subtitle_source or "video").strip().lower()
    if sub_source not in ("video", "local"):
        sub_source = "video"
    sub_file = (subtitle_file or "").strip() if sub_source == "local" else ""
    if sub_source == "local" and (not sub_file or not os.path.isfile(sub_file)):
        has_subs = False
        sub_mode = "none"
    sub_font_size = (subtitle_font_size or "medium").strip().lower()
    if sub_font_size not in ("small", "medium", "large"):
        sub_font_size = "medium"

    clip_s = parse_timestamp_seconds(clip_start) if not is_playlist else None
    clip_e = parse_timestamp_seconds(clip_end) if not is_playlist else None
    has_clip = (not is_playlist) and (clip_s is not None or clip_e is not None)
    if has_clip and clip_s is not None and clip_e is not None and clip_e <= clip_s:
        has_clip = False

    q_tag = format_quality_tag(mode, fmt, quality)
    audio_tag = format_audio_track_tag(audio_track) if (mode == "video" and not is_playlist) else ""
    custom_stem = sanitize_custom_filename(custom_filename, target_ext=fmt) if not is_playlist else ""

    if is_playlist:
        q_part = f" [{q_tag}]" if q_tag else ""
        outtmpl = os.path.join(
            save_dir,
            "%(playlist_title,title).100B",
            f"%(playlist_index)02d - %(title).120B{q_part} [%(id)s].%(ext)s",
        )
    elif resume_target_path and is_resuming:
        # Lock Resume onto the exact previously chosen non-colliding path (e.g. "Title [1080p] [id] (2).mp4")
        rp = Path(resume_target_path)
        outtmpl = os.path.join(str(rp.parent), f"{rp.stem}.%(ext)s")
    elif custom_stem:
        # Escape literal '%' so names like "100% Free Course" never break yt-dlp template interpolation
        safe_tmpl_stem = custom_stem.replace("%", "%%")
        outtmpl = os.path.join(save_dir, f"{safe_tmpl_stem}.%(ext)s")
    else:
        tags: list[str] = []
        if q_tag:
            tags.append(q_tag)
        if audio_tag:
            tags.append(audio_tag)
        if has_clip:
            tags.append(format_clip_tag(clip_s, clip_e))
        tag_str = "".join(f" [{tg}]" for tg in tags)
        outtmpl = os.path.join(save_dir, f"%(title).135B{tag_str} [%(id)s].%(ext)s")

    cookie_opts = build_cookie_options(cookies_source, cookies_file)
    postprocessors: list[dict[str, Any]] = []
    opts: dict[str, Any] = {
        "outtmpl": outtmpl,
        "noplaylist": not is_playlist,
        "ignoreerrors": bool(is_playlist),
        "continuedl": True,
        "nopart": False,
        "overwrites": False,
        "concurrent_fragment_downloads": conns if turbo_mode else 4,
        "http_chunk_size": 10 * 1024 * 1024,
        "retries": 10,
        "fragment_retries": 10,
        "file_access_retries": 5,
        "extractor_retries": 5,
        "socket_timeout": 25,
        "retry_sleep_functions": {
            "http": lambda n: min(2 * n, 15),
            "fragment": lambda n: min(2 * n, 15),
        },
        "windowsfilenames": True,
        "js_runtimes": build_js_runtimes(),
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        # Private metadata carried for MediaDrop's Aria2TurboEngine & Subtitle Engine
        "_md_item_id": item_id,
        "_md_resume_target_path": resume_target_path if is_resuming else "",
        "_md_custom_filename": custom_stem,
        "_md_save_dir": save_dir,
        "_md_mode": mode,
        "_md_fmt": fmt,
        "_md_quality": quality,
        "_md_audio_track": (audio_track or "").strip(),
        "_md_is_playlist": is_playlist,
        "_md_skip_existing": skip_existing,
        "_md_force_overwrite": force_overwrite,
        "_md_is_resuming": is_resuming,
        "_md_subtitles": has_subs,
        "_md_subtitle_mode": sub_mode,
        "_md_subtitle_source": sub_source,
        "_md_subtitle_file": sub_file,
        "_md_subtitle_langs": subtitle_langs or "en",
        "_md_subtitle_font_size": sub_font_size,
        "_md_has_clip": has_clip,
        "_md_embed_thumbnail": embed_thumbnail,
        "_md_turbo_mode": turbo_mode,
        "_md_turbo_conns": conns,
        "_md_force_ipv4": force_ipv4,
        "_md_slow_mode": slow_mode,
        "_md_slow_mbs": slow_mode_mbs,
        "_md_proxy": proxy,
        "_md_cookie_opts": cookie_opts,
    }

    _apply_network_opts(opts, proxy, force_ipv4)

    if is_playlist and playlist_items and playlist_items.strip():
        opts["playlist_items"] = playlist_items.strip()

    ffmpeg_path = find_ffmpeg()
    if ffmpeg_path:
        opts["ffmpeg_location"] = os.path.dirname(ffmpeg_path)

    # Only use yt-dlp's ID-only download_archive on playlists (single items use quality-aware duplicate/collision logic)
    if is_playlist and skip_existing and not force_overwrite:
        opts["download_archive"] = str(archive_path_for_mode(save_dir, mode))

    if has_clip:
        from yt_dlp.utils import download_range_func

        opts["download_ranges"] = download_range_func(
            None,
            [(clip_s or 0.0, clip_e if clip_e is not None else float("inf"))],
        )
        opts["force_keyframes_at_cuts"] = True

    if slow_mode and slow_mode_mbs > 0:
        opts["ratelimit"] = max(64 * 1024, int(slow_mode_mbs * 1024 * 1024))

    if mode == "audio":
        opts["format"] = "bestaudio/best"
        bitrate = quality.lower().replace("k", "").strip()
        if fmt in ("flac", "wav") or not bitrate.isdigit():
            bitrate = "0"
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": fmt,
                "preferredquality": bitrate,
            }
        )
    else:
        max_h = parse_quality_max_height(quality)
        res_sort = f"res:{max_h}" if max_h else "res"
        if fmt == "mp4":
            opts["format_sort"] = [res_sort, "vext:mp4", "aext:m4a"]
        elif fmt == "webm":
            opts["format_sort"] = [res_sort, "vext:webm", "aext:webm"]
        else:
            opts["format_sort"] = [res_sort]

        custom_audio = _build_custom_audio_expr(audio_track) if not is_playlist else ""
        if custom_audio:
            opts["format"] = f"bestvideo+{custom_audio}"
        else:
            opts["format"] = "bestvideo+bestaudio/best"
        opts["merge_output_format"] = fmt

        if has_subs and sub_source == "video" and is_playlist:
            langs = [lang.strip() for lang in (subtitle_langs or "en").split(",") if lang.strip()]
            opts["writesubtitles"] = True
            opts["writeautomaticsub"] = True
            opts["subtitleslangs"] = langs or ["en"]
            opts["subtitlesformat"] = "srt/vtt/best"
            opts["sleep_interval_subtitles"] = 3
            postprocessors.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})
            if sub_mode == "soft":
                postprocessors.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})

    if mode == "audio":
        postprocessors.append({"key": "FFmpegMetadata"})

    if embed_thumbnail and fmt in THUMB_EMBED_SUPPORTED:
        opts["writethumbnail"] = True
        if mode != "audio":
            postprocessors.append({"key": "FFmpegMetadata"})
        postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})

    opts["postprocessors"] = postprocessors
    opts.update(cookie_opts)
    return opts


# ------------------------------------------------------------------
# Aria2c Dual-Stream Parallel Turbo Engine (JSON-RPC + <1s -c copy)
# ------------------------------------------------------------------


def _cookie_header_for_url(cookiejar: CookieJar | None, target_url: str) -> str:
    if not cookiejar or not target_url:
        return ""
    try:
        req = urllib.request.Request(target_url)
        cookiejar.add_cookie_header(req)
        return req.get_header("Cookie") or req.get_unredirected_header("Cookie") or ""
    except Exception:
        return ""


def _aria2_rpc_call(opener: urllib.request.OpenerDirector, port: int, secret: str, method: str, params: list[Any] | None = None) -> Any:
    full_params: list[Any] = [f"token:{secret}"]
    if params:
        full_params.extend(params)
    payload = json.dumps({"jsonrpc": "2.0", "id": "md", "method": method, "params": full_params}).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/jsonrpc",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with opener.open(req, timeout=2.0) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if "error" in body:
        raise RuntimeError(str(body["error"]))
    return body.get("result")


def _cleanup_part_files(paths: list[Path]) -> None:
    for p in paths:
        for cand in (p, Path(str(p) + ".aria2")):
            try:
                if cand.is_file():
                    cand.unlink()
            except Exception:
                pass


def _has_partial_data(paths: list[Path]) -> bool:
    for p in paths:
        try:
            if p.is_file() and p.stat().st_size > 0:
                return True
        except OSError:
            pass
    return False


# In-memory cache of resolved direct stream URLs (YouTube URLs stay valid ~6h via `expire=`) for instant <0.2s Resume!
_TURBO_STREAM_CACHE: dict[tuple[str, str, str, str, str, str], dict[str, Any]] = {}


def clear_turbo_stream_cache() -> None:
    with _CACHE_LOCK:
        _TURBO_STREAM_CACHE.clear()


def _min_stream_expiry(streams: list[dict[str, Any]]) -> float:
    """Read YouTube `expire=` epoch from stream URLs (fallback: 2 hours from now)."""
    import urllib.parse

    fallback = time.time() + 7200.0
    exps: list[float] = []
    for st in streams:
        u = str(st.get("url") or "")
        if "expire=" in u:
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
                val = qs.get("expire")
                if val and val[0].isdigit():
                    exps.append(float(val[0]))
            except Exception:
                pass
    return min(exps) if exps else fallback


def _try_turbo_aria2_download(
    url: str,
    raw_opts: dict[str, Any],
    pause_event: threading.Event,
    cancel_event: threading.Event,
    on_progress: Callable[[dict[str, Any]], None],
    _allow_cache: bool = True,
) -> str | None:
    """Download video & audio streams concurrently via aria2c JSON-RPC and mux with FFmpeg -c copy in <1s.

    Returns final output path on success, or None to seamlessly fall back to yt-dlp native engine.
    """
    aria2_exe = find_aria2c()
    ffmpeg_exe = find_ffmpeg()
    if not aria2_exe or not ffmpeg_exe:
        return None

    is_playlist = bool(raw_opts.get("_md_is_playlist"))
    mode = str(raw_opts.get("_md_mode") or "video")
    fmt = str(raw_opts.get("_md_fmt") or "mp4")
    quality = str(raw_opts.get("_md_quality") or "1080p")
    save_dir = str(raw_opts.get("_md_save_dir") or "")
    skip_existing = bool(raw_opts.get("_md_skip_existing", True))
    force_overwrite = bool(raw_opts.get("_md_force_overwrite", False))
    sub_mode = str(raw_opts.get("_md_subtitle_mode") or "none").lower()
    sub_source = str(raw_opts.get("_md_subtitle_source") or "video").lower()
    sub_file = str(raw_opts.get("_md_subtitle_file") or "")
    sub_langs = str(raw_opts.get("_md_subtitle_langs") or "en")
    sub_font_size = str(raw_opts.get("_md_subtitle_font_size") or "medium")
    cookie_opts = raw_opts.get("_md_cookie_opts") or {}
    embed_thumb = bool(raw_opts.get("_md_embed_thumbnail"))
    has_clip = bool(raw_opts.get("_md_has_clip"))
    turbo_mode = bool(raw_opts.get("_md_turbo_mode", True))

    # Reserve Aria2 Dual-Stream engine for full single video/audio downloads (clips use FFmpeg range streaming)
    if not turbo_mode or is_playlist or embed_thumb or has_clip:
        return None

    proxy: ResolvedProxy | None = raw_opts.get("_md_proxy")
    # aria2c --all-proxy requires HTTP/mixed proxy; pure SOCKS5 without HTTP sibling falls back to yt-dlp -N 8
    if proxy and proxy.active and proxy.is_socks_only and not proxy.aria2_proxy:
        return None

    audio_track = str(raw_opts.get("_md_audio_track") or "")
    item_id = str(raw_opts.get("_md_item_id") or "")
    is_resuming = bool(raw_opts.get("_md_is_resuming", False))
    resume_target_path = str(raw_opts.get("_md_resume_target_path") or "")
    custom_stem = str(raw_opts.get("_md_custom_filename") or "")
    cache_key = (url.strip(), mode, fmt, quality, audio_track, save_dir, custom_stem)
    used_cache = False
    with _CACHE_LOCK:
        cached = _TURBO_STREAM_CACHE.get(cache_key) if _allow_cache else None

    if cached and time.time() < float(cached.get("expire_ts", 0.0)) - 600.0:
        used_cache = True
        info = cached["info"]
        vid_id = cached["vid_id"]
        extractor = cached["extractor"]
        base_output: Path = cached["base_output"]
        streams = cached["streams"]
        cookiejar = cached["cookiejar"]
    else:
        import yt_dlp

        extract_opts = {k: v for k, v in raw_opts.items() if not k.startswith("_md_")}
        extract_opts["skip_download"] = True
        extract_opts["logger"] = _YdlLogger(pause_event, cancel_event, lambda: None, lambda _m: None)

        with yt_dlp.YoutubeDL(extract_opts) as ydl:
            info = ydl.extract_info(url, download=False, process=True)
            if not info or info.get("_type") == "playlist" or "entries" in info:
                return None

            vid_id = str(info.get("id") or "")
            extractor = str(info.get("extractor_key") or info.get("extractor") or "youtube").lower()

            # Emit instant single-pass metadata to UI
            thumb = info.get("thumbnail") or ""
            if not thumb and info.get("thumbnails"):
                thumb = info["thumbnails"][-1].get("url", "")
            on_progress(
                {
                    "event": "meta",
                    "title": info.get("title") or "",
                    "channel": info.get("uploader") or info.get("channel") or "",
                    "duration": int(info.get("duration") or 0),
                    "thumbnail_url": thumb,
                    "video_id": vid_id,
                    "extractor": extractor,
                }
            )

            # Compute base output path on the target drive
            prepared = Path(ydl.prepare_filename(info))
            base_output = prepared.with_suffix(f".{fmt}")

            req_formats = info.get("requested_formats")
            streams = list(req_formats) if req_formats else [info]

            # Verify every selected stream is a direct HTTP/HTTPS URL (not HLS/m3u8/DASH segments)
            for st in streams:
                proto = str(st.get("protocol") or "")
                st_url = str(st.get("url") or "")
                if proto not in ("http", "https") or not st_url.startswith("http") or st.get("fragments"):
                    return None

            cookiejar = getattr(ydl, "cookiejar", None)

        with _CACHE_LOCK:
            if len(_TURBO_STREAM_CACHE) > 25:
                _TURBO_STREAM_CACHE.clear()
            _TURBO_STREAM_CACHE[cache_key] = {
                "info": info,
                "vid_id": vid_id,
                "extractor": extractor,
                "base_output": base_output,
                "streams": streams,
                "cookiejar": cookiejar,
                "expire_ts": _min_stream_expiry(streams),
            }

    if is_resuming and resume_target_path:
        final_output = Path(resume_target_path)
    elif skip_existing and not force_overwrite and not is_resuming and base_output.is_file():
        on_progress({"event": "skipped", "skipped_count": 1})
        return str(base_output)
    elif not is_resuming and base_output.is_file():
        # Never overwrite an existing completed file when clicking "Download again" or on collision
        final_output = next_noncolliding_path(base_output)
    else:
        final_output = base_output

    on_progress({"event": "target_path", "target_path": str(final_output)})

    if cancel_event.is_set():
        raise DownloadCancelled("Cancelled by user")
    if pause_event.is_set():
        raise DownloadPaused("Paused by user")

    # Prepare temp part directory on the SAME drive as save_dir so final move/mux has 0ms cross-drive copy.
    # Put item_id FIRST so even very long video IDs can never truncate item_id out of safe_token!
    parts_dir = Path(save_dir) / ".mediadrop_parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    raw_token = f"{item_id}_{vid_id}" if (item_id and vid_id) else (item_id or vid_id or uuid.uuid4().hex[:10])
    safe_token = re.sub(r"[^A-Za-z0-9_-]", "_", raw_token)[:48]

    conns = max(2, min(16, int(raw_opts.get("_md_turbo_conns") or 8)))
    force_ipv4 = bool(raw_opts.get("_md_force_ipv4", True))
    slow_mode = bool(raw_opts.get("_md_slow_mode", False))
    slow_mbs = float(raw_opts.get("_md_slow_mbs") or 2.0)

    import tempfile

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        rpc_port = s.getsockname()[1]
    rpc_secret = uuid.uuid4().hex

    # Write RPC secret & proxy (which may include credentials) to a private temp conf file
    # instead of exposing them in aria2c.exe's process command line.
    conf_lines = [f"rpc-secret={rpc_secret}"]
    if proxy and proxy.active and proxy.aria2_proxy:
        conf_lines.append(f"all-proxy={proxy.aria2_proxy}")
    conf_fd, conf_str = tempfile.mkstemp(prefix="md_a2_", suffix=".conf")
    aria_conf_path = Path(conf_str)
    with os.fdopen(conf_fd, "w", encoding="utf-8") as conf_f:
        conf_f.write("\n".join(conf_lines) + "\n")

    aria_cmd = [
        aria2_exe,
        f"--conf-path={aria_conf_path}",
        "--enable-rpc=true",
        "--rpc-listen-all=false",
        f"--rpc-listen-port={rpc_port}",
        f"--stop-with-process={os.getpid()}",
        "--file-allocation=none",
        "--continue=true",
        "--auto-file-renaming=false",
        "--allow-overwrite=true",
        "--auto-save-interval=2",
        "--always-resume=true",
        "--allow-piece-length-change=true",
        f"--max-concurrent-downloads={max(2, len(streams))}",
        f"--max-connection-per-server={conns}",
        f"--split={conns}",
        "--min-split-size=1M",
        "--http-accept-gzip=true",
        "--max-tries=8",
        "--retry-wait=2",
        "--connect-timeout=15",
        "--timeout=20",
        "--quiet=true",
    ]
    if force_ipv4:
        aria_cmd.append("--disable-ipv6=true")
    if proxy and not (proxy.active and proxy.aria2_proxy):
        aria_cmd.append("--all-proxy=")
    if slow_mode and slow_mbs > 0:
        limit_bytes = max(64 * 1024, int(slow_mbs * 1024 * 1024))
        aria_cmd.append(f"--max-overall-download-limit={limit_bytes}")

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(aria_cmd, creationflags=creationflags)
    except Exception:
        try:
            aria_conf_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    # Bypass system proxy strictly for localhost RPC calls!
    rpc_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    part_paths: list[Path] = []
    gids: list[str] = []
    streams_downloaded = False
    temp_final: Path | None = None

    try:
        # Wait for local RPC server readiness (~20-60ms)
        rpc_ready = False
        for _ in range(60):
            if cancel_event.is_set():
                raise DownloadCancelled("Cancelled by user")
            if pause_event.is_set():
                raise DownloadPaused("Paused by user")
            try:
                _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.getVersion")
                rpc_ready = True
                break
            except Exception:
                if pause_event.wait(0.02):
                    raise DownloadPaused("Paused by user")
        if rpc_ready:
            try:
                aria_conf_path.unlink(missing_ok=True)
            except OSError:
                pass
        if not rpc_ready:
            _cleanup_part_files(part_paths)
            return None

        # Submit all streams (Video + Audio simultaneously!)
        for idx, st in enumerate(streams):
            ext = str(st.get("ext") or f"s{idx}").lstrip(".")
            role = "v" if idx == 0 else f"a{idx}"
            fmt_id = re.sub(r"[^A-Za-z0-9_-]", "", str(st.get("format_id") or ""))[:12]
            out_name = f"{safe_token}_{fmt}_{fmt_id}_{role}.{ext}.part" if fmt_id else f"{safe_token}_{fmt}_{role}.{ext}.part"
            part_path = parts_dir / out_name
            part_paths.append(part_path)

            # Wipe stale .part only on fresh start (never when resuming!)
            if not is_resuming and part_path.exists():
                _cleanup_part_files([part_path])

            headers_list: list[str] = []
            st_headers = st.get("http_headers") or info.get("http_headers") or {}
            for hk, hv in st_headers.items():
                headers_list.append(f"{hk}: {hv}")
            cookie_hdr = _cookie_header_for_url(cookiejar, str(st["url"]))
            if cookie_hdr and not any(h.lower().startswith("cookie:") for h in headers_list):
                headers_list.append(f"Cookie: {cookie_hdr}")

            uri_opts: dict[str, Any] = {
                "dir": str(parts_dir),
                "out": out_name,
                "continue": "true",
                "max-connection-per-server": str(conns),
                "split": str(conns),
                "min-split-size": "1M",
                "file-allocation": "none",
            }
            if headers_list:
                uri_opts["header"] = headers_list

            gid = _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.addUri", [[str(st["url"])], uri_opts])
            gids.append(str(gid))

        ema_speed = 0.0
        known_totals: list[int] = [int(st.get("filesize") or st.get("filesize_approx") or 0) for st in streams]
        stage_label = f"Turbo {conns}x • Video + Audio" if len(streams) > 1 else f"Turbo {conns}x • Downloading..."

        while True:
            if cancel_event.is_set():
                try:
                    _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.forceShutdown")
                except Exception:
                    pass
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                _cleanup_part_files(part_paths)
                raise DownloadCancelled("Cancelled by user")

            if pause_event.is_set():
                # Instant forcePauseAll (doesn't hang on VPN sockets) + shutdown flushes .aria2 control files in ~50ms!
                try:
                    _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.forcePauseAll")
                    _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.shutdown")
                except Exception:
                    pass
                try:
                    proc.wait(timeout=1.5)
                except Exception:
                    proc.terminate()
                raise DownloadPaused("Paused by user")

            all_complete = True
            sum_done = 0
            sum_total = 0
            sum_speed = 0

            for idx, gid in enumerate(gids):
                if cancel_event.is_set():
                    break
                if pause_event.is_set():
                    break
                st_res = _aria2_rpc_call(
                    rpc_opener,
                    rpc_port,
                    rpc_secret,
                    "aria2.tellStatus",
                    [gid, ["status", "totalLength", "completedLength", "downloadSpeed", "errorCode", "errorMessage"]],
                )
                status_str = str(st_res.get("status") or "")
                done_b = int(st_res.get("completedLength") or 0)
                tot_b = int(st_res.get("totalLength") or 0) or known_totals[idx]
                if tot_b > 0:
                    known_totals[idx] = tot_b
                spd_b = int(st_res.get("downloadSpeed") or 0)

                sum_done += done_b
                sum_total += tot_b
                sum_speed += spd_b

                if status_str == "error":
                    # Flush .aria2 control files cleanly before stopping aria2c
                    try:
                        _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.forcePauseAll")
                        _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.shutdown")
                    except Exception:
                        pass
                    try:
                        proc.wait(timeout=1.0)
                    except Exception:
                        proc.terminate()
                    # If cached URL expired/403'd (e.g. VPN IP changed), clear cache and retry cleanly once!
                    with _CACHE_LOCK:
                        _TURBO_STREAM_CACHE.pop(cache_key, None)
                    if used_cache:
                        retry_opts = dict(raw_opts)
                        if _has_partial_data(part_paths):
                            retry_opts["_md_is_resuming"] = True
                        if retry_opts.get("_md_is_resuming"):
                            retry_opts["_md_resume_target_path"] = str(final_output)
                        logger.info("Turbo cached URL failed; retrying with fresh extraction (resume=%s)", bool(retry_opts.get("_md_is_resuming")))
                        return _try_turbo_aria2_download(
                            url, retry_opts, pause_event, cancel_event, on_progress, _allow_cache=False
                        )
                    err_msg = str(st_res.get("errorMessage") or f"Turbo network error (code {st_res.get('errorCode') or '?'})")
                    if _has_partial_data(part_paths):
                        logger.warning("Turbo aria2c error after partial download (%s); preserving .part files for resume", err_msg)
                        raise RuntimeError(err_msg)
                    logger.info("Turbo aria2c failed at 0 bytes (%s); falling back to yt-dlp", err_msg)
                    _cleanup_part_files(part_paths)
                    return None
                if status_str != "complete":
                    all_complete = False

            if cancel_event.is_set() or pause_event.is_set():
                continue

            if sum_speed > 0:
                ema_speed = float(sum_speed) if ema_speed <= 0 else (0.4 * sum_speed + 0.6 * ema_speed)

            pct = (sum_done / sum_total * 100.0) if sum_total > 0 else 0.0
            eta_val = int((sum_total - sum_done) / ema_speed) if (sum_total > sum_done and ema_speed > 0) else None

            # When resuming, don't flash 0% during the first ~100ms while aria2 loads its .aria2 control file
            if not (is_resuming and sum_done == 0 and not all_complete):
                on_progress(
                    {
                        "event": "downloading",
                        "downloaded_bytes": sum_done,
                        "total_bytes": sum_total,
                        "percent": max(0.0, min(100.0, pct)),
                        "speed_bps": ema_speed,
                        "eta": eta_val,
                        "status_detail": stage_label,
                    }
                )

            if all_complete:
                break

            # Instant (<1ms) wake-up on Pause instead of blind time.sleep!
            if pause_event.wait(0.14):
                continue

        # Shut down aria2c cleanly now that all part files are 100% on disk
        streams_downloaded = True
        try:
            _aria2_rpc_call(rpc_opener, rpc_port, rpc_secret, "aria2.shutdown")
        except Exception:
            pass
        try:
            proc.wait(timeout=1.5)
        except Exception:
            proc.terminate()

        # ---- Instant Finalization / Lossless Remux (<1 second on same drive) ----
        temp_final = parts_dir / f"{safe_token}_muxed.{fmt}"
        if temp_final.exists():
            temp_final.unlink()

        if mode == "audio":
            on_progress({"event": "processing", "percent": 100.0, "status_detail": "Finalizing audio..."})
            src_part = part_paths[0]
            acodec = str(streams[0].get("acodec") or "").lower()
            src_ext = str(streams[0].get("ext") or "").lower()
            can_copy_audio = (fmt == "m4a" and (src_ext == "m4a" or "mp4a" in acodec)) or (
                fmt == "opus" and ("opus" in acodec or src_ext == "opus")
            )
            meta_args: list[str] = []
            meta_title = str(info.get("track") or info.get("title") or "").strip()
            meta_artist = str(info.get("artist") or info.get("uploader") or info.get("channel") or "").strip()
            meta_album = str(info.get("album") or "").strip()
            if meta_title:
                meta_args.extend(["-metadata", f"title={meta_title}"])
            if meta_artist:
                meta_args.extend(["-metadata", f"artist={meta_artist}"])
            if meta_album:
                meta_args.extend(["-metadata", f"album={meta_album}"])

            if can_copy_audio:
                ff_cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_part), "-vn", "-c:a", "copy", *meta_args, str(temp_final)]
            else:
                q_str = str(raw_opts.get("_md_quality") or "320k").lower().replace("k", "").strip()
                ff_cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_part), "-vn"]
                if fmt not in ("flac", "wav") and q_str.isdigit():
                    ff_cmd.extend(["-b:a", f"{q_str}k"])
                ff_cmd.extend(meta_args)
                ff_cmd.append(str(temp_final))
            mux_proc = subprocess.run(ff_cmd, capture_output=True, text=True, creationflags=creationflags)
            if mux_proc.returncode != 0:
                err_tail = (mux_proc.stderr or "FFmpeg audio conversion failed").strip().splitlines()[-1][:140]
                raise RuntimeError(err_tail)
        elif len(part_paths) >= 2:
            on_progress({"event": "processing", "percent": 100.0, "status_detail": "Merging streams (<1s)..."})
            ff_cmd = [
                ffmpeg_exe,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(part_paths[0]),
                "-i",
                str(part_paths[1]),
                "-c",
                "copy",
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                str(temp_final),
            ]
            mux_proc = subprocess.run(ff_cmd, capture_output=True, text=True, creationflags=creationflags)
            if mux_proc.returncode != 0 and fmt == "mp4":
                # Fallback if audio codec wasn't MP4-muxable: keep video 100% stream-copied (-c:v copy) and fast-transcode audio only
                ff_fallback = [
                    ffmpeg_exe,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(part_paths[0]),
                    "-i",
                    str(part_paths[1]),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    str(temp_final),
                ]
                mux_proc = subprocess.run(ff_fallback, capture_output=True, text=True, creationflags=creationflags)
            if mux_proc.returncode != 0:
                err_tail = (mux_proc.stderr or "FFmpeg stream merge failed").strip().splitlines()[-1][:140]
                raise RuntimeError(err_tail)
        else:
            on_progress({"event": "processing", "percent": 100.0, "status_detail": "Finalizing file..."})
            src_part = part_paths[0]
            src_ext = str(streams[0].get("ext") or "").lower().lstrip(".")
            if src_ext == fmt:
                temp_final = src_part
            else:
                ff_cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_part), "-c", "copy", str(temp_final)]
                mux_proc = subprocess.run(ff_cmd, capture_output=True, text=True, creationflags=creationflags)
                if mux_proc.returncode != 0:
                    err_tail = (mux_proc.stderr or "FFmpeg container remux failed").strip().splitlines()[-1][:140]
                    raise RuntimeError(err_tail)

        final_output.parent.mkdir(parents=True, exist_ok=True)

        # ---- Optional Subtitle Processing (Soft-sub / Hard-sub / Separate .srt) ----
        sub_temp_dir = parts_dir / f"{safe_token}_subs"
        try:
            if mode == "video" and sub_mode in ("soft", "hard", "separate"):
                sub_tracks: list[tuple[str, Path]] = []
                if sub_source == "local" and sub_file and os.path.isfile(sub_file):
                    sub_tracks = [("und", Path(sub_file))]
                elif sub_source == "video":
                    on_progress({"event": "processing", "percent": 100.0, "status_detail": "Fetching subtitles..."})
                    req_langs = [l.strip() for l in sub_langs.split(",") if l.strip()] or ["en"]
                    try:
                        sub_tracks = download_subtitles_for_url(
                            url=url,
                            langs=req_langs,
                            dest_dir=sub_temp_dir,
                            ffmpeg_exe=ffmpeg_exe,
                            cookies_opts=cookie_opts,
                            proxy=proxy,
                            force_ipv4=force_ipv4,
                            preextracted_info=info,
                            cookiejar=cookiejar,
                        )
                    except Exception:
                        sub_tracks = []

                if sub_tracks:
                    sub_stop_ev: Any = _CombinedStopEvent(pause_event, cancel_event)
                    try:
                        if sub_mode == "soft":
                            on_progress({"event": "processing", "percent": 100.0, "status_detail": "Embedding subtitle (Soft-sub)..."})
                            embed_soft_subtitles(
                                ffmpeg_exe=ffmpeg_exe,
                                video_path=temp_final,
                                sub_tracks=sub_tracks,
                                output_path=final_output,
                                fmt=fmt,
                                cancel_event=sub_stop_ev,
                            )
                            if temp_final != final_output and temp_final.exists():
                                temp_final.unlink(missing_ok=True)
                        elif sub_mode == "hard":
                            vid_dur = float(info.get("duration") or 0.0)

                            def _on_burn_prog(pct: float, detail: str) -> None:
                                on_progress(
                                    {
                                        "event": "processing",
                                        "percent": pct,
                                        "status_detail": detail,
                                    }
                                )

                            burn_hard_subtitle(
                                ffmpeg_exe=ffmpeg_exe,
                                video_path=temp_final,
                                sub_path=sub_tracks[0][1],
                                output_path=final_output,
                                fmt=fmt,
                                font_size=sub_font_size,
                                duration_hint=vid_dur,
                                cancel_event=sub_stop_ev,
                                on_progress=_on_burn_prog,
                            )
                            if temp_final != final_output and temp_final.exists():
                                temp_final.unlink(missing_ok=True)
                        else:
                            # Separate .srt/.ass sidecar files alongside final video
                            os.replace(temp_final, final_output)
                            for lang_code, spath in sub_tracks:
                                ext = _sanitize_subtitle_ext(spath.suffix, ".srt")
                                safe_lang = _sanitize_subtitle_lang_tag(lang_code)
                                suffix = f".{safe_lang}{ext}" if (safe_lang and safe_lang.lower() != "und") else ext
                                sidecar = final_output.with_name(final_output.stem + suffix)
                                if sidecar.resolve().parent == final_output.resolve().parent:
                                    shutil.copy2(spath, sidecar)
                    except SubtitleCancelled:
                        raise
                    except Exception:
                        # Video is already 100% downloaded! Preserve it cleanly instead of re-downloading from 0%!
                        if temp_final.exists() and not final_output.exists():
                            os.replace(temp_final, final_output)
                        on_progress({"event": "warning", "message": "Subtitle attach failed — right-click to attach"})
                else:
                    os.replace(temp_final, final_output)
                    on_progress({"event": "warning", "message": "Subtitle download failed — right-click to attach"})
            else:
                os.replace(temp_final, final_output)
        finally:
            shutil.rmtree(sub_temp_dir, ignore_errors=True)

        _cleanup_part_files(part_paths)
        try:
            if not any(parts_dir.iterdir()):
                parts_dir.rmdir()
        except Exception:
            pass

        if skip_existing and not force_overwrite and not audio_track and vid_id:
            record_in_archive(save_dir, extractor, vid_id, mode=mode)

        on_progress({"event": "file_done", "filepath": str(final_output)})
        return str(final_output)

    except SubtitleCancelled:
        if pause_event.is_set() and not cancel_event.is_set():
            raise DownloadPaused("Paused by user")
        _cleanup_part_files(part_paths)
        raise DownloadCancelled("Cancelled by user")
    except (DownloadPaused, DownloadCancelled):
        raise
    except Exception as exc:
        logger.warning("Turbo download failed (streams_downloaded=%s): %s", streams_downloaded, exc)
        # Preserve .part/.aria2 streams whenever any data was downloaded (or FFmpeg merge failed)!
        if streams_downloaded or _has_partial_data(part_paths):
            try:
                if temp_final is not None and temp_final not in part_paths and temp_final.exists():
                    temp_final.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        _cleanup_part_files(part_paths)
        return None
    finally:
        try:
            aria_conf_path.unlink(missing_ok=True)
        except OSError:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


# ------------------------------------------------------------------
# Main Download Entry Point (Aria2 Turbo + yt-dlp -N 8 Fallback)
# ------------------------------------------------------------------


class _YdlLogger:
    """Captures skipped-item and per-item error messages while checking pause/cancel events frequently."""

    def __init__(
        self,
        pause_event: threading.Event,
        cancel_event: threading.Event,
        on_skip: Callable[[], None],
        on_log: Callable[[str], None],
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.pause_event = pause_event
        self.cancel_event = cancel_event
        self.on_skip = on_skip
        self.on_log = on_log
        self.on_error = on_error

    def _check_control(self) -> None:
        if self.cancel_event.is_set():
            raise DownloadCancelled("Cancelled by user")
        if self.pause_event.is_set():
            raise DownloadPaused("Paused by user")

    def debug(self, msg: str) -> None:
        self._check_control()
        lower = msg.lower()
        if "has already been recorded in the archive" in lower or "has already been downloaded" in lower:
            self.on_skip()

    def info(self, msg: str) -> None:
        self._check_control()
        lower = msg.lower()
        if "has already been recorded in the archive" in lower or "has already been downloaded" in lower:
            self.on_skip()

    def warning(self, msg: str) -> None:
        self._check_control()
        self.on_log(msg)

    def error(self, msg: str) -> None:
        self._check_control()
        self.on_log(msg)
        if self.on_error is not None:
            self.on_error(msg)


def download_subtitles_only(
    url: str,
    save_dir: str,
    fmt: str = "srt",
    subtitle_langs: str = "fa,en",
    is_playlist: bool = False,
    playlist_items: str = "",
    cookies_source: str = "none",
    cookies_file: str = "",
    force_ipv4: bool = True,
    proxy: ResolvedProxy | None = None,
    pause_event: threading.Event | None = None,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    custom_filename: str = "",
) -> str:
    """Download ONLY subtitle files (.srt / .vtt / .ass) without downloading any video or audio."""
    import tempfile as _tf
    import yt_dlp

    os.makedirs(save_dir, exist_ok=True)
    out_fmt = (fmt or "srt").strip().lower().lstrip(".")
    if out_fmt not in ("srt", "vtt", "ass"):
        out_fmt = "srt"
    req_langs = [l.strip() for l in (subtitle_langs or "en").split(",") if l.strip()] or ["en"]
    cookie_opts = build_cookie_options(cookies_source, cookies_file)
    ffmpeg_exe = find_ffmpeg()

    if cancel_event and cancel_event.is_set():
        raise DownloadCancelled("Cancelled by user")

    # 1. Single video fast path: reuse cached Preview info (0ms!) + 429-resilient json3/vtt downloader
    if not is_playlist:
        if on_progress:
            on_progress({"event": "processing", "percent": 35.0, "status_detail": "Downloading subtitles..."})

        cached_info, cached_jar = get_cached_raw_info(url)
        if cached_info is None:
            extract_opts: dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "noplaylist": True,
                "socket_timeout": 18,
                "js_runtimes": build_js_runtimes(),
                "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
            }
            _apply_network_opts(extract_opts, proxy, force_ipv4)
            extract_opts.update(cookie_opts)
            with yt_dlp.YoutubeDL(extract_opts) as ydl:
                cached_info = ydl.extract_info(url, download=False)
                cached_jar = getattr(ydl, "cookiejar", None)

        if not cached_info:
            raise ValueError("Could not read video info for subtitles.")

        title = str(cached_info.get("title") or cached_info.get("id") or "Subtitles")
        custom_stem = sanitize_custom_filename(custom_filename, target_ext=out_fmt)
        if custom_stem:
            clean_stem = custom_stem
        else:
            vid_id_sub = sanitize_windows_title(str(cached_info.get("id") or ""))[:24]
            base_stem = sanitize_windows_title(title)[:150] or "Subtitles"
            clean_stem = f"{base_stem} [{vid_id_sub}]" if vid_id_sub else base_stem
        if on_progress:
            thumb = cached_info.get("thumbnail") or ""
            on_progress(
                {
                    "event": "meta",
                    "title": title,
                    "channel": cached_info.get("uploader") or cached_info.get("channel") or "",
                    "duration": int(cached_info.get("duration") or 0),
                    "thumbnail_url": thumb,
                    "video_id": str(cached_info.get("id") or ""),
                    "extractor": str(cached_info.get("extractor_key") or "youtube").lower(),
                }
            )
            on_progress({"event": "processing", "percent": 0.0, "status_detail": f"Downloading {out_fmt.upper()} subtitle..."})

        tmp_dir = Path(_tf.mkdtemp(prefix="md_subonly_"))
        try:
            def _on_sub_status(msg: str) -> None:
                if on_progress:
                    on_progress({"event": "processing", "percent": 0.0, "status_detail": msg})

            try:
                tracks = download_subtitles_for_url(
                    url=url,
                    langs=req_langs,
                    dest_dir=tmp_dir,
                    ffmpeg_exe=ffmpeg_exe,
                    cookies_opts=cookie_opts,
                    proxy=proxy,
                    force_ipv4=force_ipv4,
                    preextracted_info=cached_info,
                    cookiejar=cached_jar,
                    target_format=out_fmt,
                    cancel_event=cancel_event,
                    on_status=_on_sub_status,
                )
            except SubtitleCancelled:
                raise DownloadCancelled("Cancelled by user")
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelled("Cancelled by user")
            if not tracks:
                raise RuntimeError("YouTube blocked this auto-translated subtitle (HTTP 429) — try again in a few seconds or pick the original language.")

            first_saved = ""
            save_root = Path(save_dir).resolve()
            for lang_code, spath in tracks:
                ext = _sanitize_subtitle_ext(spath.suffix, f".{out_fmt}")
                safe_lang = _sanitize_subtitle_lang_tag(lang_code) or "sub"
                cand = Path(save_dir) / f"{clean_stem}.{safe_lang}{ext}"
                if cand.resolve().parent != save_root:
                    continue
                dest = next_noncolliding_path(cand)
                if dest.resolve().parent != save_root:
                    continue
                shutil.copy2(spath, dest)
                if on_progress:
                    on_progress({"event": "file_done", "filepath": str(dest)})
                if not first_saved:
                    first_saved = str(dest)
            return first_saved
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # 2. Playlist subtitle-only path: download ONLY subtitles for selected videos
    if on_progress:
        on_progress({"event": "processing", "percent": 20.0, "status_detail": "Downloading playlist subtitles..."})

    outtmpl = os.path.join(
        save_dir,
        "%(playlist_title,title).100B",
        "%(playlist_index)02d - %(title).125B [%(id)s].%(ext)s",
    )
    pl_p_ev = pause_event or threading.Event()
    pl_c_ev = cancel_event or threading.Event()
    pl_sub_errors: list[str] = []
    opts: dict[str, Any] = {
        "outtmpl": outtmpl,
        "skip_download": True,
        "noplaylist": False,
        "ignoreerrors": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": req_langs,
        "subtitlesformat": f"{out_fmt}/srt/vtt/best",
        "sleep_interval_subtitles": 2,
        "windowsfilenames": True,
        "socket_timeout": 20,
        "js_runtimes": build_js_runtimes(),
        "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
        "logger": _YdlLogger(pl_p_ev, pl_c_ev, lambda: None, lambda _m: None, on_error=lambda m: pl_sub_errors.append(m)),
        "quiet": True,
        "no_warnings": True,
    }
    if playlist_items and playlist_items.strip():
        opts["playlist_items"] = playlist_items.strip()
    if ffmpeg_exe:
        opts["ffmpeg_location"] = os.path.dirname(ffmpeg_exe)
        opts["postprocessors"] = [{"key": "FFmpegSubtitlesConvertor", "format": out_fmt}]
    _apply_network_opts(opts, proxy, force_ipv4)
    opts.update(cookie_opts)

    recorded_subs: list[Path] = []
    recorded_dirs: list[Path] = []

    class _SubTrackRecorderPP(yt_dlp.postprocessor.PostProcessor):
        """Capture exact subtitle file paths written by yt-dlp (never guessing Unicode/byte-truncated folder names!)."""

        def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
            req_subs = info.get("requested_subtitles") or {}
            for sdict in req_subs.values():
                if isinstance(sdict, dict) and sdict.get("filepath"):
                    fp = Path(str(sdict["filepath"]))
                    conv_fp = fp.with_suffix(f".{out_fmt}")
                    actual = conv_fp if conv_fp.is_file() else (fp if fp.is_file() else None)
                    if actual is not None and actual not in recorded_subs:
                        recorded_subs.append(actual)
                        if actual.parent not in recorded_dirs:
                            recorded_dirs.append(actual.parent)
                        if on_progress:
                            on_progress({"event": "file_done", "filepath": str(actual)})
            try:
                if self._downloader is not None:
                    prep = Path(self._downloader.prepare_filename(info))
                    if prep.parent.is_dir() and prep.parent not in recorded_dirs:
                        recorded_dirs.append(prep.parent)
            except Exception:
                pass
            return [], info

    started_at = time.time() - 1.0
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.add_post_processor(_SubTrackRecorderPP(), when="post_process")
        ydl.extract_info(url, download=True)
        if pl_c_ev.is_set():
            raise DownloadCancelled("Cancelled by user")
        if pl_p_ev.is_set():
            raise DownloadPaused("Paused by user")

        written: list[Path] = [p for p in recorded_subs if p.is_file()]
        if not written:
            # Fallback scan inside exact directories yt-dlp actually created/touched (never guessing folder names)
            candidate_dirs = [d for d in recorded_dirs if d.is_dir()]
            if not candidate_dirs and Path(save_dir).is_dir():
                for child in Path(save_dir).iterdir():
                    if child.is_dir() and child.stat().st_mtime >= started_at:
                        candidate_dirs.append(child)
                candidate_dirs.append(Path(save_dir))
            for root_dir in candidate_dirs:
                for p in root_dir.glob("*"):
                    if p.is_file() and p.suffix.lower() in (".srt", ".vtt", ".ass") and p.stat().st_mtime >= started_at:
                        if p not in written:
                            written.append(p)
                            if on_progress:
                                on_progress({"event": "file_done", "filepath": str(p)})
        if not written:
            err_msg = pl_sub_errors[-1] if pl_sub_errors else "No matching subtitles could be downloaded for this playlist."
            logger.warning("Playlist subtitles failed for %s: %s", url, err_msg)
            raise RuntimeError(err_msg)
        if pl_sub_errors and on_progress:
            on_progress({"event": "warning", "message": f"{len(pl_sub_errors)} playlist subtitle(s) failed"})
        return str(written[0].parent)


def download_media(
    url: str,
    ydl_opts: dict[str, Any],
    pause_event: threading.Event,
    cancel_event: threading.Event,
    on_progress: Callable[[dict[str, Any]], None],
) -> str:
    """Run Aria2 Dual-Stream Turbo Engine when applicable, otherwise high-concurrency yt-dlp."""
    # 1. Try Aria2 Dual-Stream Parallel Turbo Engine first for maximum speed & single unified 0->100% bar
    turbo_result = _try_turbo_aria2_download(url, ydl_opts, pause_event, cancel_event, on_progress)
    if turbo_result:
        return turbo_result

    # 2. High-concurrency yt-dlp engine (playlists, HLS/m3u8, subtitles, cover art, or fallback)
    import yt_dlp

    state: dict[str, Any] = {
        "skipped_count": 0,
        "downloaded_count": 0,
        "error_count": 0,
        "last_filepath": "",
        "active_parts": set(),
        "playlist_index": 0,
        "playlist_count": 0,
        "last_error": "",
        "meta_sent_for": "",
        "ema_speed": 0.0,
        "last_emit_ts": 0.0,
    }

    def handle_skip() -> None:
        state["skipped_count"] += 1
        on_progress({"event": "skipped", "skipped_count": state["skipped_count"]})

    def handle_log(msg: str) -> None:
        state["last_error"] = msg

    def handle_error(msg: str) -> None:
        state["last_error"] = msg
        state["error_count"] += 1

    def progress_hook(d: dict[str, Any]) -> None:
        if cancel_event.is_set():
            raise DownloadCancelled("Cancelled by user")
        if pause_event.is_set():
            raise DownloadPaused("Paused by user")

        info = d.get("info_dict") or {}
        pl_idx = info.get("playlist_index") or state["playlist_index"]
        pl_cnt = info.get("n_entries") or info.get("playlist_count") or state["playlist_count"]
        if pl_idx:
            state["playlist_index"] = int(pl_idx)
        if pl_cnt:
            state["playlist_count"] = int(pl_cnt)

        vid_id = str(info.get("id") or "")
        if vid_id and vid_id != state["meta_sent_for"]:
            state["meta_sent_for"] = vid_id
            thumb = info.get("thumbnail") or ""
            if not thumb and info.get("thumbnails"):
                thumb = info["thumbnails"][-1].get("url", "")
            on_progress(
                {
                    "event": "meta",
                    "title": info.get("playlist_title") or info.get("title") or "",
                    "channel": info.get("uploader") or info.get("channel") or "",
                    "duration": int(info.get("duration") or 0),
                    "thumbnail_url": thumb,
                    "video_id": vid_id,
                    "extractor": str(info.get("extractor_key") or info.get("extractor") or "").lower(),
                    "playlist_index": state["playlist_index"],
                    "playlist_count": state["playlist_count"],
                }
            )

        status = d.get("status")
        tmp_fn = d.get("tmpfilename") or ""
        raw_fn = d.get("filename") or ""
        if tmp_fn:
            state["active_parts"].add(str(tmp_fn))
        if raw_fn:
            state["active_parts"].add(str(raw_fn) + ".part")
            state["active_parts"].add(str(raw_fn) + ".ytdl")
        if status == "downloading":
            downloaded = int(d.get("downloaded_bytes") or 0)
            total = int(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
            if total <= 0 and d.get("fragment_count") and d.get("fragment_index"):
                pct = (float(d["fragment_index"]) / max(1.0, float(d["fragment_count"]))) * 100.0
            else:
                pct = (downloaded / total * 100.0) if total > 0 else 0.0

            raw_spd = float(d.get("speed") or 0.0)
            if raw_spd > 0:
                prev = state["ema_speed"]
                state["ema_speed"] = raw_spd if prev <= 0 else (0.35 * raw_spd + 0.65 * prev)

            now = time.monotonic()
            if state["last_emit_ts"] > 0 and (now - state["last_emit_ts"]) < 0.12 and pct < 99.9:
                return
            state["last_emit_ts"] = now

            vcodec = info.get("vcodec")
            acodec = info.get("acodec")
            if vcodec and vcodec != "none" and (not acodec or acodec == "none"):
                stage = "Stream 1/2 (Video)..."
            elif acodec and acodec != "none" and (not vcodec or vcodec == "none"):
                stage = "Stream 2/2 (Audio)..."
            else:
                stage = "Downloading..."

            eta_val = d.get("eta")
            if eta_val is None and total > downloaded and state["ema_speed"] > 0:
                eta_val = int((total - downloaded) / state["ema_speed"])

            on_progress(
                {
                    "event": "downloading",
                    "downloaded_bytes": downloaded,
                    "total_bytes": total,
                    "percent": max(0.0, min(100.0, pct)),
                    "speed_bps": state["ema_speed"],
                    "eta": eta_val,
                    "playlist_index": state["playlist_index"],
                    "playlist_count": state["playlist_count"],
                    "skipped_count": state["skipped_count"],
                    "title": info.get("playlist_title") or info.get("title") or "",
                    "status_detail": stage,
                }
            )
        elif status == "finished":
            filename = d.get("filename") or ""
            if filename:
                state["last_filepath"] = filename
                on_progress({"event": "file_done", "filepath": filename})
            state["downloaded_count"] += 1
            state["last_emit_ts"] = 0.0
            on_progress(
                {
                    "event": "processing",
                    "percent": 100.0,
                    "playlist_index": state["playlist_index"],
                    "playlist_count": state["playlist_count"],
                    "skipped_count": state["skipped_count"],
                    "status_detail": "Finalizing file...",
                }
            )

    def postprocessor_hook(d: dict[str, Any]) -> None:
        if cancel_event.is_set():
            raise DownloadCancelled("Cancelled by user")
        info = d.get("info_dict") or {}
        filepath = info.get("filepath") or info.get("_filename") or ""
        if filepath:
            state["last_filepath"] = filepath
            if d.get("status") == "finished":
                on_progress({"event": "file_done", "filepath": filepath})
        if d.get("status") == "started":
            pp_name = d.get("postprocessor") or ""
            if "Merger" in pp_name:
                label = "Merging streams (<1s)..."
            elif "EmbedSubtitle" in pp_name:
                label = "Embedding subtitle (Soft-sub)..."
            elif "Subtitles" in pp_name:
                label = "Preparing subtitles..."
            elif "ExtractAudio" in pp_name:
                label = "Converting audio..."
            elif "EmbedThumbnail" in pp_name:
                label = "Embedding cover art..."
            else:
                label = "Finalizing..."
            on_progress({"event": "processing", "status_detail": label})

    opts = {k: v for k, v in ydl_opts.items() if not k.startswith("_md_")}
    opts["logger"] = _YdlLogger(pause_event, cancel_event, handle_skip, handle_log, on_error=handle_error)
    opts["progress_hooks"] = [progress_hook]
    opts["postprocessor_hooks"] = [postprocessor_hook]

    is_resuming_ydl = bool(ydl_opts.get("_md_is_resuming", False))
    resume_target_ydl = str(ydl_opts.get("_md_resume_target_path") or "")
    force_overwrite_ydl = bool(ydl_opts.get("_md_force_overwrite", False))
    skip_existing_ydl = bool(ydl_opts.get("_md_skip_existing", True))
    save_dir_ydl = str(ydl_opts.get("_md_save_dir") or "")

    sub_mode = str(ydl_opts.get("_md_subtitle_mode") or "none").lower()
    sub_source = str(ydl_opts.get("_md_subtitle_source") or "video").lower()
    sub_file = str(ydl_opts.get("_md_subtitle_file") or "")
    sub_langs = str(ydl_opts.get("_md_subtitle_langs") or "en")
    sub_font_size = str(ydl_opts.get("_md_subtitle_font_size") or "medium")
    is_playlist_job = bool(ydl_opts.get("_md_is_playlist"))
    cookie_opts = ydl_opts.get("_md_cookie_opts") or {}
    proxy_obj = ydl_opts.get("_md_proxy")
    force_ipv4_flag = bool(ydl_opts.get("_md_force_ipv4", True))
    target_fmt = str(ydl_opts.get("_md_fmt") or "mp4").lower()
    mode = str(ydl_opts.get("_md_mode") or "video").lower()
    ffmpeg_exe = find_ffmpeg()

    class _MediaDropSubtitlePP(yt_dlp.postprocessor.PostProcessor):
        """Resilient post-download subtitle attachment (429-safe Soft-sub, Hard-sub RTL, Separate .srt & Local)."""

        def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
            if cancel_event.is_set():
                raise DownloadCancelled("Cancelled by user")
            filepath = info.get("filepath") or state.get("last_filepath") or ""
            if not filepath or not os.path.isfile(filepath) or not ffmpeg_exe:
                return [], info

            vid_path = Path(filepath)
            to_delete: list[str] = []
            tracks: list[tuple[str, Path]] = []
            temp_sub_dir: Path | None = None

            try:
                if sub_source == "local" and sub_file and os.path.isfile(sub_file):
                    tracks = [("und", Path(sub_file))]
                elif is_playlist_job:
                    req_subs = info.get("requested_subtitles") or {}
                    for lang_code, sdict in req_subs.items():
                        if isinstance(sdict, dict) and sdict.get("filepath") and os.path.isfile(sdict["filepath"]):
                            tracks.append((str(lang_code), Path(sdict["filepath"])))
                            to_delete.append(str(sdict["filepath"]))
                else:
                    # Single video: fetch subtitles AFTER video completes using 429-resilient json3/vtt downloader
                    import tempfile as _tf

                    temp_sub_dir = Path(_tf.mkdtemp(prefix="md_ydlsub_"))
                    on_progress({"event": "processing", "percent": 100.0, "status_detail": "Fetching subtitles..."})
                    req_langs = [l.strip() for l in sub_langs.split(",") if l.strip()] or ["en"]
                    jar = getattr(self._downloader, "cookiejar", None)
                    try:
                        tracks = download_subtitles_for_url(
                            url=info.get("webpage_url") or url,
                            langs=req_langs,
                            dest_dir=temp_sub_dir,
                            ffmpeg_exe=ffmpeg_exe,
                            cookies_opts=cookie_opts,
                            proxy=proxy_obj,
                            force_ipv4=force_ipv4_flag,
                            preextracted_info=info,
                            cookiejar=jar,
                        )
                    except Exception:
                        tracks = []

                if not tracks:
                    on_progress({"event": "warning", "message": "Subtitle download failed — right-click to attach"})
                    return [], info

                sub_stop_ev: Any = _CombinedStopEvent(pause_event, cancel_event)
                if sub_mode == "soft":
                    on_progress({"event": "processing", "percent": 100.0, "status_detail": "Embedding subtitle (Soft-sub)..."})
                    embed_soft_subtitles(
                        ffmpeg_exe=ffmpeg_exe,
                        video_path=vid_path,
                        sub_tracks=tracks,
                        output_path=vid_path,
                        fmt=target_fmt,
                        cancel_event=sub_stop_ev,
                    )
                elif sub_mode == "hard":
                    dur = float(info.get("duration") or 0.0)

                    def _on_burn(pct: float, detail: str) -> None:
                        on_progress({"event": "processing", "percent": pct, "status_detail": detail})

                    burn_hard_subtitle(
                        ffmpeg_exe=ffmpeg_exe,
                        video_path=vid_path,
                        sub_path=tracks[0][1],
                        output_path=vid_path,
                        fmt=target_fmt,
                        font_size=sub_font_size,
                        duration_hint=dur,
                        cancel_event=sub_stop_ev,
                        on_progress=_on_burn,
                    )
                elif sub_mode == "separate":
                    for lang_code, spath in tracks:
                        ext = _sanitize_subtitle_ext(spath.suffix, ".srt")
                        safe_lang = _sanitize_subtitle_lang_tag(lang_code)
                        suffix = f".{safe_lang}{ext}" if (safe_lang and safe_lang.lower() != "und") else ext
                        sidecar = vid_path.with_name(vid_path.stem + suffix)
                        if sidecar.resolve().parent == vid_path.resolve().parent:
                            shutil.copy2(spath, sidecar)
            except SubtitleCancelled:
                if pause_event.is_set() and not cancel_event.is_set():
                    raise DownloadPaused("Paused by user")
                raise DownloadCancelled("Cancelled by user")
            finally:
                if temp_sub_dir is not None:
                    shutil.rmtree(temp_sub_dir, ignore_errors=True)

            return to_delete, info

    # For single-item fallback (e.g. HLS/clips/cover-art/SOCKS5), pre-resolve non-colliding filename when needed
    if not is_playlist_job and not is_resuming_ydl and (force_overwrite_ydl or not skip_existing_ydl):
        try:
            probe_opts = dict(opts)
            probe_opts["skip_download"] = True
            probe_opts["progress_hooks"] = []
            probe_opts["postprocessor_hooks"] = []
            with yt_dlp.YoutubeDL(probe_opts) as probe_ydl:
                p_info = probe_ydl.extract_info(url, download=False, process=False)
                if isinstance(p_info, dict) and p_info.get("_type") != "playlist":
                    cand = Path(probe_ydl.prepare_filename(p_info)).with_suffix(f".{target_fmt}")
                    if cand.exists():
                        free_cand = next_noncolliding_path(cand)
                        opts["outtmpl"] = os.path.join(str(free_cand.parent), f"{free_cand.stem}.%(ext)s")
                        on_progress({"event": "target_path", "target_path": str(free_cand)})
                    else:
                        on_progress({"event": "target_path", "target_path": str(cand)})
        except (DownloadPaused, DownloadCancelled):
            raise
        except Exception:
            pass
    elif not is_playlist_job and is_resuming_ydl and resume_target_ydl:
        on_progress({"event": "target_path", "target_path": resume_target_ydl})

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            needs_custom_pp = mode == "video" and sub_mode in ("soft", "hard", "separate") and (
                (not is_playlist_job) or sub_mode == "hard" or sub_source == "local"
            )
            if needs_custom_pp:
                ydl.add_post_processor(_MediaDropSubtitlePP(), when="post_process")
            info = ydl.extract_info(url, download=True)
            if cancel_event.is_set():
                raise DownloadCancelled("Cancelled by user")
            if pause_event.is_set():
                raise DownloadPaused("Paused by user")
            if is_playlist_job:
                if state["downloaded_count"] == 0 and state["skipped_count"] == 0 and not state["last_filepath"]:
                    err_msg = state["last_error"] or "All playlist items failed to download."
                    logger.error("Playlist download failed completely for %s: %s", url, err_msg)
                    raise RuntimeError(err_msg)
                if state["error_count"] > 0 and (state["downloaded_count"] + state["skipped_count"]) > 0:
                    logger.warning("Playlist download partial failure (%d errors) for %s", state["error_count"], url)
                    on_progress({"event": "warning", "message": f"{state['error_count']} playlist video(s) failed"})
            elif not info and state["downloaded_count"] == 0 and state["skipped_count"] == 0:
                err_msg = state["last_error"] or "Download failed."
                logger.error("yt-dlp download failed for %s: %s", url, err_msg)
                raise RuntimeError(err_msg)
            if info and not state["last_filepath"]:
                try:
                    state["last_filepath"] = str(Path(ydl.prepare_filename(info)).with_suffix(f".{target_fmt}"))
                except Exception:
                    pass
            if state["last_filepath"]:
                on_progress({"event": "file_done", "filepath": state["last_filepath"]})
            has_clip_ydl = bool(ydl_opts.get("_md_has_clip"))
            if not is_playlist_job and not has_clip_ydl and isinstance(info, dict):
                vid_done = str(info.get("id") or "")
                ext_done = str(info.get("extractor_key") or info.get("extractor") or "youtube").lower()
                if skip_existing_ydl and not force_overwrite_ydl and vid_done and save_dir_ydl:
                    record_in_archive(save_dir_ydl, ext_done, vid_done, mode=mode)
    except DownloadCancelled:
        # Clean leftover non-Turbo .part / .ytdl fragment files when user cancels an active download
        for part_str in list(state["active_parts"]):
            p = Path(part_str)
            for cand in (p, Path(part_str + ".part"), Path(part_str + ".ytdl")):
                if cand.is_file() and (cand.name.endswith(".part") or cand.name.endswith(".ytdl")):
                    try:
                        cand.unlink(missing_ok=True)
                    except OSError:
                        pass
        raise

    return state["last_filepath"]
