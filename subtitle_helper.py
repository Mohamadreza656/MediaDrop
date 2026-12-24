"""Subtitle discovery, encoding normalization (UTF-8 / Persian CP1256), Soft-sub muxing & Hard-sub burning."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from proxy_helper import ResolvedProxy
from log_helper import get_logger

logger = get_logger("subtitles")

SUBTITLE_EXTENSIONS = {".srt", ".vtt", ".ass", ".ssa"}

# Common friendly language names (fallback when extractor omits track name)
LANG_NAMES: dict[str, str] = {
    "fa": "Persian (فارسی)",
    "fa-ir": "Persian (فارسی)",
    "en": "English",
    "en-us": "English (US)",
    "en-gb": "English (UK)",
    "en-orig": "English (Original)",
    "ar": "Arabic (العربية)",
    "tr": "Turkish (Türkçe)",
    "de": "German (Deutsch)",
    "fr": "French (Français)",
    "es": "Spanish (Español)",
    "ru": "Russian (Русский)",
    "it": "Italian (Italiano)",
    "pt": "Portuguese",
    "pt-br": "Portuguese (BR)",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "zh-hans": "Chinese (Simplified)",
    "zh-hant": "Chinese (Traditional)",
    "hi": "Hindi",
    "ur": "Urdu",
    "ku": "Kurdish",
    "nl": "Dutch",
    "pl": "Polish",
    "sv": "Swedish",
    "uk": "Ukrainian",
    "id": "Indonesian",
}

ISO639_2_MAP: dict[str, str] = {
    "fa": "fas",
    "en": "eng",
    "ar": "ara",
    "tr": "tur",
    "de": "deu",
    "fr": "fra",
    "es": "spa",
    "ru": "rus",
    "it": "ita",
    "pt": "por",
    "ja": "jpn",
    "ko": "kor",
    "zh": "zho",
    "hi": "hin",
    "ur": "urd",
    "ku": "kur",
    "nl": "nld",
    "pl": "pol",
    "sv": "swe",
    "uk": "ukr",
    "id": "ind",
}

PRIORITY_LANG_ORDER = ["fa", "en", "en-orig", "en-us", "en-gb", "ar", "tr", "de", "fr", "es", "ru", "ja", "ko"]

FONT_SIZE_MAP = {
    "small": 16,
    "medium": 21,
    "large": 26,
}

_RTL_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


class SubtitleCancelled(Exception):
    """Raised when the user cancels a subtitle burn/embed job."""


def iso639_2_code(lang: str) -> str:
    """Convert BCP-47 / 2-letter code like 'fa-IR' or 'en-US' to 3-letter ISO-639-2 code for MP4/MKV metadata."""
    clean = (lang or "").strip().lower().split("-")[0].split("_")[0]
    if clean in ISO639_2_MAP:
        return ISO639_2_MAP[clean]
    if len(clean) == 3 and clean.isalpha():
        return clean
    return "und"


def friendly_lang_name(code: str, raw_name: str = "") -> str:
    low = (code or "").strip().lower()
    if low in LANG_NAMES:
        return LANG_NAMES[low]
    base = low.split("-")[0]
    if raw_name and raw_name.strip():
        return raw_name.strip()
    if base in LANG_NAMES:
        return f"{LANG_NAMES[base]} ({code})"
    return code


def extract_available_subtitles(info: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Parse yt-dlp subtitles & automatic_captions into a clean, prioritized UI list."""
    if not info or not isinstance(info, dict):
        return []

    manual_raw = info.get("subtitles") or {}
    auto_raw = info.get("automatic_captions") or {}

    results: list[dict[str, Any]] = []
    seen_codes: set[str] = set()

    def _track_name(tracks: Any, code: str) -> str:
        if isinstance(tracks, list):
            for t in tracks:
                if isinstance(t, dict) and t.get("name"):
                    return str(t["name"])
        return ""

    # 1. Manual subtitles first (highest quality, human-written)
    for code, tracks in manual_raw.items():
        c = str(code or "").strip()
        if not c or c.lower() == "live_chat":
            continue
        seen_codes.add(c.lower())
        results.append(
            {
                "code": c,
                "name": friendly_lang_name(c, _track_name(tracks, c)),
                "auto": False,
            }
        )

    # 2. Automatic captions (including YouTube original auto-track & translations like fa/en)
    for code, tracks in auto_raw.items():
        c = str(code or "").strip()
        if not c or c.lower() == "live_chat" or c.lower() in seen_codes:
            continue
        seen_codes.add(c.lower())
        results.append(
            {
                "code": c,
                "name": friendly_lang_name(c, _track_name(tracks, c)),
                "auto": True,
            }
        )

    def _sort_key(item: dict[str, Any]) -> tuple[int, int, str]:
        is_auto = 1 if item["auto"] else 0
        low = item["code"].lower()
        base = low.split("-")[0]
        is_orig = 0 if low.endswith("-orig") else 1
        if low in PRIORITY_LANG_ORDER:
            prio = PRIORITY_LANG_ORDER.index(low)
        elif base in PRIORITY_LANG_ORDER:
            prio = PRIORITY_LANG_ORDER.index(base)
        else:
            prio = 999
        return (is_auto, prio if is_auto == 0 else (0 if is_orig == 0 else prio + 1), item["name"].lower())

    results.sort(key=_sort_key)
    return results


def detect_has_rtl(text: str) -> bool:
    """Return True if subtitle text contains Persian / Arabic RTL script."""
    return bool(_RTL_RE.search(text or ""))


def pick_best_subtitle_font(has_rtl: bool) -> str:
    """Choose a clean Windows font that renders Persian/Arabic or Latin crisply in libass."""
    if has_rtl:
        # Check if Vazirmatn or Vazir is installed on this Windows machine
        try:
            import winreg

            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
                        i = 0
                        while True:
                            try:
                                val_name, _, _ = winreg.EnumValue(k, i)
                                low = val_name.lower()
                                if "vazirmatn" in low:
                                    return "Vazirmatn"
                                if "vazir" in low:
                                    return "Vazir"
                                i += 1
                            except OSError:
                                break
                except OSError:
                    continue
        except Exception:
            pass
        return "Tahoma"
    return "Segoe UI"


def decode_subtitle_bytes(raw: bytes) -> str:
    """Decode subtitle bytes cleanly, automatically rescuing Persian Windows-1256 (CP1256) SRT files."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Common for Persian subtitle files downloaded from Iranian/Subscene sites
    try:
        decoded_1256 = raw.decode("cp1256")
        if detect_has_rtl(decoded_1256):
            return decoded_1256
    except UnicodeDecodeError:
        pass
    for enc in ("cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _apply_rtl_bidi_marks(srt_text: str) -> str:
    """Wrap RTL dialogue lines in Unicode RLE/PDF (U+202B..U+202C) so libass/FriBidi sets RTL base direction.

    Fixes mixed Persian+English lines (e.g. 'سلام MediaDrop آماده است') and trailing punctuation.
    """
    out_lines: list[str] = []
    for raw_line in srt_text.splitlines():
        line = raw_line.rstrip("\r")
        stripped = line.strip()
        if (
            stripped
            and "-->" not in stripped
            and not stripped.isdigit()
            and not stripped.startswith(("WEBVTT", "NOTE", "STYLE"))
            and detect_has_rtl(stripped)
            and not stripped.startswith("\u202b")
        ):
            out_lines.append(f"\u202b{line}\u202c")
        else:
            out_lines.append(line)
    return "\n".join(out_lines) + "\n"


def normalize_subtitle_file(
    src_path: str | Path,
    dest_dir: Path,
    ffmpeg_exe: str | None = None,
    base_name: str = "sub",
    force_srt: bool = False,
    fix_rtl_bidi: bool = False,
) -> tuple[Path, bool]:
    """Read subtitle, normalize encoding to clean UTF-8, and save under a safe ASCII path.

    Returns (normalized_path, has_rtl).
    """
    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(f"Subtitle file not found: {src}")

    ext = src.suffix.lower()
    if ext not in SUBTITLE_EXTENSIONS:
        ext = ".srt"

    raw = src.read_bytes()
    text = decode_subtitle_bytes(raw)
    has_rtl = detect_has_rtl(text)

    if fix_rtl_bidi and has_rtl and ext in (".srt", ".vtt"):
        text = _apply_rtl_bidi_marks(text)

    dest_dir.mkdir(parents=True, exist_ok=True)
    utf8_path = dest_dir / f"{base_name}{ext}"
    utf8_path.write_text(text, encoding="utf-8")

    # Convert .vtt (or .ass when MP4 soft-sub requires SRT) to clean .srt via FFmpeg
    needs_convert = (ext == ".vtt" and force_srt) or (ext in (".ass", ".ssa") and force_srt)
    if needs_convert and ffmpeg_exe:
        srt_out = dest_dir / f"{base_name}.srt"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(utf8_path), str(srt_out)],
            capture_output=True,
            text=True,
            creationflags=creationflags,
        )
        if proc.returncode == 0 and srt_out.is_file():
            if fix_rtl_bidi and has_rtl:
                converted_txt = srt_out.read_text(encoding="utf-8", errors="replace")
                srt_out.write_text(_apply_rtl_bidi_marks(converted_txt), encoding="utf-8")
            return srt_out, has_rtl

    return utf8_path, has_rtl


def probe_video_duration(ffmpeg_exe: str, video_path: str) -> float:
    """Return video duration in seconds using ffprobe or ffmpeg stderr fallback."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ff_dir = Path(ffmpeg_exe).parent
    ffprobe = ff_dir / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if not ffprobe.is_file():
        found = shutil.which("ffprobe")
        ffprobe = Path(found) if found else ffprobe

    if ffprobe.is_file():
        try:
            proc = subprocess.run(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=creationflags,
            )
            val = (proc.stdout or "").strip()
            if val:
                return max(0.0, float(val))
        except Exception:
            pass

    # Fallback: parse Duration: HH:MM:SS.xx from ffmpeg -i
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-i", str(video_path)],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=creationflags,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def _json3_to_srt(raw_json: str) -> str:
    """Convert YouTube timedtext JSON3 subtitle payload cleanly into standard SRT."""
    import json

    data = json.loads(raw_json)
    events = data.get("events") or []
    cues: list[tuple[int, int, str]] = []

    for ev in events:
        if not isinstance(ev, dict):
            continue
        segs = ev.get("segs")
        if not segs:
            continue
        text = "".join(str(s.get("utf8") or "") for s in segs if isinstance(s, dict))
        text = re.sub(r"[ \t]+", " ", text).strip()
        if not text:
            continue
        start_ms = int(ev.get("tStartMs") or 0)
        dur_ms = int(ev.get("dDurationMs") or 2500)
        end_ms = max(start_ms + 200, start_ms + dur_ms)
        cues.append((start_ms, end_ms, text))

    def _fmt_ts(ms: int) -> str:
        ms = max(0, ms)
        h, rem = divmod(ms, 3_600_000)
        m, rem = divmod(rem, 60_000)
        s, millis = divmod(rem, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"

    lines: list[str] = []
    for idx, (s_ms, e_ms, txt) in enumerate(cues, start=1):
        lines.append(f"{idx}\n{_fmt_ts(s_ms)} --> {_fmt_ts(e_ms)}\n{txt}\n")
    return "\n".join(lines)


def _download_single_sub_track_http(
    tracks: list[dict[str, Any]],
    lang: str,
    dest_dir: Path,
    ffmpeg_exe: str | None,
    cookiejar: Any,
    proxy: ResolvedProxy | None,
    target_format: str = "srt",
    cancel_event: threading.Event | None = None,
    on_status: Callable[[str], None] | None = None,
) -> Path | None:
    """Download one subtitle track from yt-dlp track metadata with format fallback (json3/vtt/srv3/ttml) & 429 retry."""
    import urllib.request

    from proxy_helper import http_get_bytes

    out_fmt = (target_format or "srt").strip().lower().lstrip(".")
    if out_fmt not in ("srt", "vtt", "ass"):
        out_fmt = "srt"

    # Prefer json3 first (rarely 429-throttled on YouTube, zero rolling-cue duplication!), then vtt, srt, ttml
    fmt_priority = {"json3": 0, "srt": 1, "vtt": 2, "srv3": 3, "ttml": 4}
    if out_fmt == "vtt":
        fmt_priority = {"vtt": 0, "json3": 1, "srt": 2, "srv3": 3, "ttml": 4}
    candidates = [t for t in (tracks or []) if isinstance(t, dict) and t.get("url")]
    candidates.sort(key=lambda t: fmt_priority.get(str(t.get("ext") or "").lower(), 9))

    def _cookie_hdr(target_url: str) -> str:
        if cookiejar is None:
            return ""
        try:
            r = urllib.request.Request(target_url)
            cookiejar.add_cookie_header(r)
            return r.get_header("Cookie") or r.get_unredirected_header("Cookie") or ""
        except Exception:
            return ""

    def _sleep_check(secs: float) -> None:
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if cancel_event and cancel_event.is_set():
                raise SubtitleCancelled("Cancelled by user")
            time.sleep(0.15)

    safe_lang = re.sub(r"[^A-Za-z0-9_-]", "_", lang)
    for cand in candidates[:4]:
        ext = str(cand.get("ext") or "vtt").lower()
        t_url = str(cand["url"])
        for attempt in range(3):
            if cancel_event and cancel_event.is_set():
                raise SubtitleCancelled("Cancelled by user")
            try:
                req_headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                    "Accept-Language": "en-US,en;q=0.9",
                }
                ck = _cookie_hdr(t_url)
                if ck:
                    req_headers["Cookie"] = ck
                st_code, raw = http_get_bytes(t_url, proxy=proxy, headers=req_headers, timeout=15.0)
                if st_code == 429:
                    if attempt < 2:
                        if on_status:
                            on_status(f"Downloading subtitle ({lang}) — waiting for YouTube...")
                        _sleep_check(2.0 * (attempt + 1))
                        continue
                    break
                if st_code >= 400 or not raw:
                    break
                if ext == "json3":
                    srt_txt = _json3_to_srt(raw.decode("utf-8", errors="replace"))
                    if not srt_txt.strip():
                        break
                    srt_file = dest_dir / f"track.{safe_lang}.srt"
                    srt_file.write_text(srt_txt, encoding="utf-8")
                    if out_fmt == "srt" or not ffmpeg_exe:
                        return srt_file
                    conv_out = dest_dir / f"track.{safe_lang}.{out_fmt}"
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    proc = subprocess.run(
                        [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(srt_file), str(conv_out)],
                        capture_output=True,
                        text=True,
                        creationflags=creationflags,
                    )
                    if proc.returncode == 0 and conv_out.is_file() and conv_out.stat().st_size > 10:
                        srt_file.unlink(missing_ok=True)
                        return conv_out
                    return srt_file
                raw_file = dest_dir / f"track.{safe_lang}.{ext}"
                raw_file.write_bytes(raw)
                if ext == out_fmt:
                    return raw_file
                if ffmpeg_exe:
                    out_file = dest_dir / f"track.{safe_lang}.{out_fmt}"
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    proc = subprocess.run(
                        [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw_file), str(out_file)],
                        capture_output=True,
                        text=True,
                        creationflags=creationflags,
                    )
                    if proc.returncode == 0 and out_file.is_file() and out_file.stat().st_size > 10:
                        raw_file.unlink(missing_ok=True)
                        return out_file
                return raw_file
            except SubtitleCancelled:
                raise
            except Exception:
                if attempt < 1:
                    _sleep_check(1.0)
                    continue
                break
    return None


def download_subtitles_for_url(
    url: str,
    langs: list[str],
    dest_dir: Path,
    ffmpeg_exe: str | None = None,
    cookies_opts: dict[str, Any] | None = None,
    proxy: ResolvedProxy | None = None,
    force_ipv4: bool = True,
    preextracted_info: dict[str, Any] | None = None,
    cookiejar: Any = None,
    target_format: str = "srt",
    cancel_event: threading.Event | None = None,
    on_status: Callable[[str], None] | None = None,
) -> list[tuple[str, Path]]:
    """Resilient subtitle download with json3/vtt fallback, 429 retry backoff, and per-track fault isolation."""
    import yt_dlp

    out_fmt = (target_format or "srt").strip().lower().lstrip(".")
    if out_fmt not in ("srt", "vtt", "ass"):
        out_fmt = "srt"

    clean_langs = [l.strip() for l in (langs or []) if l and l.strip()]
    if not clean_langs:
        clean_langs = ["en"]

    dest_dir.mkdir(parents=True, exist_ok=True)

    # 1. Fast & 429-resilient path: use pre-extracted info or extract_info(download=False) + per-track fetch with json3 priority
    info = preextracted_info
    jar = cookiejar
    if info is None:
        extract_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "socket_timeout": 18,
            "js_runtimes": {"node": {}, "deno": {}},
            "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
        }
        if force_ipv4:
            extract_opts["source_address"] = "0.0.0.0"
        if proxy:
            if proxy.active and proxy.ytdlp_proxy:
                extract_opts["proxy"] = proxy.ytdlp_proxy
            else:
                extract_opts["proxy"] = ""
        if cookies_opts:
            extract_opts.update(cookies_opts)
        try:
            with yt_dlp.YoutubeDL(extract_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                jar = getattr(ydl, "cookiejar", None)
        except Exception:
            info = None

    ordered: list[tuple[str, Path]] = []
    if isinstance(info, dict):
        manual_map = info.get("subtitles") or {}
        auto_map = info.get("automatic_captions") or {}

        def _find_tracks(req_code: str) -> tuple[str, list[dict[str, Any]]] | None:
            rl = req_code.lower()
            for source_map in (manual_map, auto_map):
                for k, v in source_map.items():
                    if str(k).lower() == rl and isinstance(v, list):
                        return str(k), v
            for source_map in (manual_map, auto_map):
                for k, v in source_map.items():
                    kl = str(k).lower()
                    if (kl.startswith(rl + "-") or kl.startswith(rl + "_")) and isinstance(v, list):
                        return str(k), v
            return None

        for idx, req in enumerate(clean_langs):
            if cancel_event and cancel_event.is_set():
                raise SubtitleCancelled("Cancelled by user")
            found = _find_tracks(req)
            if not found:
                continue
            actual_code, tracks = found
            if idx > 0:
                time.sleep(1.5)  # Polite gap prevents YouTube timedtext HTTP 429 bursts
            saved = _download_single_sub_track_http(
                tracks,
                actual_code,
                dest_dir,
                ffmpeg_exe,
                jar,
                proxy,
                target_format=out_fmt,
                cancel_event=cancel_event,
                on_status=on_status,
            )
            if saved and saved.is_file():
                ordered.append((actual_code, saved))

    if ordered:
        return ordered

    # 2. Fallback to yt-dlp native subtitle downloader with polite sleep & ignoreerrors
    if cancel_event and cancel_event.is_set():
        raise SubtitleCancelled("Cancelled by user")
    if on_status:
        on_status("Downloading subtitle via yt-dlp...")

    outtmpl = str(dest_dir / "track.%(ext)s")
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "ignoreerrors": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": clean_langs,
        "subtitlesformat": f"{out_fmt}/srt/vtt/best",
        "sleep_interval_subtitles": 2,
        "retries": 4,
        "outtmpl": outtmpl,
        "socket_timeout": 20,
        "js_runtimes": {"node": {}, "deno": {}},
        "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
    }
    if ffmpeg_exe:
        opts["ffmpeg_location"] = os.path.dirname(ffmpeg_exe)
        opts["postprocessors"] = [{"key": "FFmpegSubtitlesConvertor", "format": out_fmt}]
    if force_ipv4:
        opts["source_address"] = "0.0.0.0"
    if proxy:
        if proxy.active and proxy.ytdlp_proxy:
            opts["proxy"] = proxy.ytdlp_proxy
        else:
            opts["proxy"] = ""
    if cookies_opts:
        opts.update(cookies_opts)

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception as exc:
        logger.warning("yt-dlp subtitle fallback failed for %s: %s", url, exc)

    found_by_lang: dict[str, Path] = {}
    for child in sorted(dest_dir.iterdir()):
        if not child.is_file() or child.suffix.lower() not in SUBTITLE_EXTENSIONS:
            continue
        stem = child.stem
        lang_part = stem[len("track.") :] if stem.startswith("track.") else "und"
        prev = found_by_lang.get(lang_part.lower())
        if prev is None or child.suffix.lower() == ".srt":
            found_by_lang[lang_part.lower()] = child

    used: set[str] = set()
    for req in clean_langs:
        rl = req.lower()
        if rl in found_by_lang:
            ordered.append((req, found_by_lang[rl]))
            used.add(rl)
        else:
            for k, p in found_by_lang.items():
                if k not in used and (k.startswith(rl + "-") or k.startswith(rl + "_")):
                    ordered.append((k, p))
                    used.add(k)
                    break

    for k, p in found_by_lang.items():
        if k not in used:
            ordered.append((k, p))

    return ordered


def _count_subtitle_streams(ffmpeg_exe: str, video_path: Path) -> int:
    """Count existing subtitle streams in a video file so newly added tracks get exact metadata indices."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ff_dir = Path(ffmpeg_exe).parent
    ffprobe = ff_dir / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if not ffprobe.is_file():
        found = shutil.which("ffprobe")
        ffprobe = Path(found) if found else ffprobe
    if not ffprobe.is_file():
        return 0
    try:
        proc = subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-select_streams",
                "s",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=creationflags,
        )
        return len([ln for ln in (proc.stdout or "").splitlines() if ln.strip()])
    except Exception:
        return 0


def embed_soft_subtitles(
    ffmpeg_exe: str,
    video_path: str | Path,
    sub_tracks: list[tuple[str, Path]],
    output_path: str | Path,
    fmt: str = "",
    cancel_event: threading.Event | None = None,
) -> Path:
    """Losslessly embed one or more subtitle tracks into MKV, MP4, or WEBM (<1s stream copy)."""
    if not sub_tracks:
        raise ValueError("No subtitle tracks provided.")

    vid = Path(video_path)
    out = Path(output_path)
    target_fmt = (fmt or out.suffix.lstrip(".") or vid.suffix.lstrip(".") or "mkv").lower()
    if target_fmt not in ("mp4", "mkv", "webm", "mov", "m4v"):
        target_fmt = "mkv"

    existing_sub_count = _count_subtitle_streams(ffmpeg_exe, vid)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    work_dir = Path(tempfile.mkdtemp(prefix="md_softsub_"))

    try:
        if cancel_event and cancel_event.is_set():
            raise SubtitleCancelled("Cancelled by user")

        norm_tracks: list[tuple[str, Path]] = []
        force_srt = target_fmt in ("mp4", "mov", "m4v")
        for idx, (lang, spath) in enumerate(sub_tracks):
            npath, _ = normalize_subtitle_file(
                spath,
                work_dir,
                ffmpeg_exe=ffmpeg_exe,
                base_name=f"sub_{idx}",
                force_srt=force_srt,
            )
            norm_tracks.append((lang or "und", npath))

        cmd: list[str] = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(vid)]
        for _, npath in norm_tracks:
            cmd.extend(["-i", str(npath)])

        # Map original video, audio, and any existing subtitle tracks, then newly added subtitle tracks
        cmd.extend(["-map", "0:v?", "-map", "0:a?", "-map", "0:s?"])
        for i in range(len(norm_tracks)):
            cmd.extend(["-map", f"{i + 1}:0"])

        cmd.extend(["-c:v", "copy", "-c:a", "copy"])

        if target_fmt in ("mp4", "mov", "m4v"):
            cmd.extend(["-c:s", "mov_text", "-movflags", "+faststart"])
        elif target_fmt == "webm":
            cmd.extend(["-c:s", "webvtt"])
        else:
            # MKV natively supports SRT and ASS
            all_ass = all(p.suffix.lower() in (".ass", ".ssa") for _, p in norm_tracks)
            cmd.extend(["-c:s", "ass" if all_ass else "srt"])

        # Clear default flag on prior subtitle tracks so the newly attached one is default
        if existing_sub_count > 0:
            cmd.extend(["-disposition:s", "0"])

        for i, (lang, _) in enumerate(norm_tracks):
            stream_idx = existing_sub_count + i
            iso3 = iso639_2_code(lang)
            title = friendly_lang_name(lang) if lang and lang != "und" else "Subtitle"
            cmd.extend([f"-metadata:s:s:{stream_idx}", f"language={iso3}"])
            cmd.extend([f"-metadata:s:s:{stream_idx}", f"title={title}"])

        # Mark first newly attached subtitle as default so players display it immediately
        cmd.extend([f"-disposition:s:{existing_sub_count}", "default"])

        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".{out.stem}.softsub_tmp.{target_fmt}"
        if tmp_out.exists():
            tmp_out.unlink()
        cmd.append(str(tmp_out))

        with subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=creationflags,
        ) as proc:
            while proc.poll() is None:
                if cancel_event and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
                    if tmp_out.exists():
                        tmp_out.unlink(missing_ok=True)
                    raise SubtitleCancelled("Cancelled by user")
                time.sleep(0.08)

            _, stderr_txt = proc.communicate()
            rc = proc.returncode
        if rc != 0:
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)
            raise RuntimeError((stderr_txt or "FFmpeg soft-sub embed failed").strip()[:220])

        os.replace(tmp_out, out)
        return out
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def burn_hard_subtitle(
    ffmpeg_exe: str,
    video_path: str | Path,
    sub_path: str | Path,
    output_path: str | Path,
    fmt: str = "",
    font_size: str = "medium",
    duration_hint: float = 0.0,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> Path:
    """Burn subtitle permanently into video frames with live 0->100% progress & Persian/RTL support."""
    vid = Path(video_path)
    out = Path(output_path)
    target_fmt = (fmt or out.suffix.lstrip(".") or vid.suffix.lstrip(".") or "mp4").lower()
    if target_fmt not in ("mp4", "mkv", "webm", "mov"):
        target_fmt = "mp4"

    duration = float(duration_hint or 0.0)
    if duration <= 0:
        duration = probe_video_duration(ffmpeg_exe, str(vid))

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    work_dir = Path(tempfile.mkdtemp(prefix="md_hardsub_"))

    try:
        if cancel_event and cancel_event.is_set():
            raise SubtitleCancelled("Cancelled by user")

        # Keep .ass native if user picked a styled ASS file; normalize SRT/VTT to clean UTF-8 SRT + RTL BiDi marks
        src_ext = Path(sub_path).suffix.lower()
        norm_path, has_rtl = normalize_subtitle_file(
            sub_path,
            work_dir,
            ffmpeg_exe=ffmpeg_exe,
            base_name="sub",
            force_srt=(src_ext == ".vtt"),
            fix_rtl_bidi=True,
        )

        # Using cwd=work_dir with bare ASCII filename eliminates ALL Windows colon/quote/Unicode filter escaping bugs!
        bare_name = norm_path.name
        if norm_path.suffix.lower() in (".ass", ".ssa"):
            vf_filter = f"ass={bare_name}"
        else:
            fsize = FONT_SIZE_MAP.get((font_size or "medium").lower(), 21)
            font_name = pick_best_subtitle_font(has_rtl)
            style = (
                f"FontName={font_name},FontSize={fsize},"
                "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                "BackColour=&H64000000,BorderStyle=1,Outline=1.8,Shadow=0.8,MarginV=24"
            )
            vf_filter = f"subtitles={bare_name}:charenc=UTF-8:force_style='{style}'"

        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out.parent / f".{out.stem}.hardsub_tmp.{target_fmt}"
        if tmp_out.exists():
            tmp_out.unlink()

        cmd: list[str] = [
            ffmpeg_exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-progress",
            "pipe:1",
            "-nostats",
            "-i",
            str(vid),
            "-vf",
            vf_filter,
        ]

        if target_fmt == "webm":
            cmd.extend(["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "4", "-crf", "30", "-b:v", "0", "-c:a", "copy"])
        else:
            cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy"])
            if target_fmt in ("mp4", "mov"):
                cmd.extend(["-movflags", "+faststart"])

        cmd.append(str(tmp_out))

        with subprocess.Popen(
            cmd,
            cwd=str(work_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        ) as proc:
            # Read stderr in background so pipes can never deadlock
            stderr_chunks: list[str] = []

            def _drain_stderr() -> None:
                if proc.stderr:
                    try:
                        stderr_chunks.append(proc.stderr.read())
                    except Exception:
                        pass

            err_thread = threading.Thread(target=_drain_stderr, daemon=True)
            err_thread.start()

            last_emit = 0.0
            cur_pct = 0.0
            if on_progress:
                on_progress(0.0, "Burning subtitle (Hard-sub)...")

            assert proc.stdout is not None
            while True:
                if cancel_event and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
                    err_thread.join(timeout=1.0)
                    if tmp_out.exists():
                        tmp_out.unlink(missing_ok=True)
                    raise SubtitleCancelled("Cancelled by user")

                line = proc.stdout.readline()
                if not line:
                    if proc.poll() is not None:
                        break
                    time.sleep(0.05)
                    continue

                line = line.strip()
                if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                    raw_val = line.split("=", 1)[1].strip()
                    if raw_val.isdigit() and duration > 0:
                        sec = int(raw_val) / 1_000_000.0
                        cur_pct = max(0.0, min(99.5, (sec / duration) * 100.0))
                        now = time.monotonic()
                        if on_progress and (now - last_emit) >= 0.18:
                            last_emit = now
                            on_progress(cur_pct, f"Burning subtitle (Hard-sub {int(cur_pct)}%)...")
                elif line == "progress=end":
                    if on_progress:
                        on_progress(100.0, "Finalizing Hard-sub...")

            proc.wait()
            err_thread.join(timeout=2.0)
            rc = proc.returncode

        if rc != 0:
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)
            err_msg = "".join(stderr_chunks).strip()
            # If audio codec wasn't MP4-compatible with -c:a copy, retry with fast AAC re-encode
            if target_fmt in ("mp4", "mov") and ("could not find tag" in err_msg.lower() or "codec" in err_msg.lower()):
                return _burn_hard_subtitle_aac_fallback(
                    ffmpeg_exe, vid, work_dir, vf_filter, tmp_out, out, duration, cancel_event, on_progress
                )
            raise RuntimeError((err_msg or "FFmpeg hard-sub burn failed").splitlines()[-1][:220])

        os.replace(tmp_out, out)
        return out
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _burn_hard_subtitle_aac_fallback(
    ffmpeg_exe: str,
    vid: Path,
    work_dir: Path,
    vf_filter: str,
    tmp_out: Path,
    out: Path,
    duration: float,
    cancel_event: threading.Event | None,
    on_progress: Callable[[float, str], None] | None,
) -> Path:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        "-i",
        str(vid),
        "-vf",
        vf_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(tmp_out),
    ]
    with subprocess.Popen(
        cmd,
        cwd=str(work_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    ) as proc:
        stderr_chunks: list[str] = []

        def _drain() -> None:
            if proc.stderr:
                try:
                    stderr_chunks.append(proc.stderr.read())
                except Exception:
                    pass

        et = threading.Thread(target=_drain, daemon=True)
        et.start()

        last_emit = 0.0
        assert proc.stdout is not None
        while True:
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                et.join(timeout=1.0)
                if tmp_out.exists():
                    tmp_out.unlink(missing_ok=True)
                raise SubtitleCancelled("Cancelled by user")
            line = proc.stdout.readline()
            if not line:
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
                continue
            line = line.strip()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                raw_val = line.split("=", 1)[1].strip()
                if raw_val.isdigit() and duration > 0:
                    pct = max(0.0, min(99.5, (int(raw_val) / 1_000_000.0 / duration) * 100.0))
                    now = time.monotonic()
                    if on_progress and (now - last_emit) >= 0.18:
                        last_emit = now
                        on_progress(pct, f"Burning subtitle (Hard-sub {int(pct)}%)...")

        proc.wait()
        et.join(timeout=2.0)
        rc = proc.returncode
    if rc != 0:
        if tmp_out.exists():
            tmp_out.unlink(missing_ok=True)
        err_msg = "".join(stderr_chunks).strip()
        raise RuntimeError((err_msg or "FFmpeg hard-sub burn failed").splitlines()[-1][:220])
    os.replace(tmp_out, out)
    return out
