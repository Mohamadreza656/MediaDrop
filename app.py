"""MediaDrop Pro — Native 60fps Edge WebView2 desktop host & async Turbo download controller."""

from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import webview

from downloader import (
    DownloadCancelled,
    DownloadPaused,
    _CombinedStopEvent,
    build_cookie_options,
    build_ydl_options,
    check_aria2c,
    check_duplicate_status,
    check_ffmpeg,
    check_js_runtime,
    clear_turbo_stream_cache,
    compress_playlist_indices,
    count_playlist_items_spec,
    download_media,
    download_subtitles_only,
    download_thumbnail,
    extract_youtube_video_id,
    fetch_info,
    fetch_youtube_oembed_fast,
    find_ffmpeg,
    format_bytes,
    get_ytdlp_version,
    next_noncolliding_path,
    sanitize_custom_filename,
    update_ytdlp,
)
from history_store import DownloadItem, HistoryStore
from proxy_helper import (
    ResolvedProxy,
    detect_local_v2ray_proxy,
    http_download_to_file,
    http_get_bytes,
    resolve_proxy,
)
from log_helper import get_logger, install_exception_hooks, setup_logging, shutdown_logging
from settings import (
    APP_DIR,
    APP_VERSION,
    BUNDLE_DIR,
    CACHE_DIR,
    GITHUB_REPO,
    IS_FROZEN,
    LOG_PATH,
    LOGS_DIR,
    THUMBS_DIR,
    AppSettings,
    load_settings,
    save_settings,
)

logger = get_logger("app")
from subtitle_helper import (
    SubtitleCancelled,
    burn_hard_subtitle,
    download_subtitles_for_url,
    embed_soft_subtitles,
)
from taskbar_progress import TaskbarProgress, compute_taskbar_progress
from youtube_auth import (
    cleanup_stale_webview_profiles,
    is_signed_in,
    launch_signin_process,
    migrate_legacy_cookies,
    sign_out,
)

UI_DIR = BUNDLE_DIR / "ui"
ICON_PATH = BUNDLE_DIR / "assets" / "mediadrop.ico"
VAZIRMATN_FONT_PATH = BUNDLE_DIR / "assets" / "fonts" / "Vazirmatn.woff2"
MAIN_WEBVIEW_STORAGE = CACHE_DIR / "ui_storage"


def _build_embedded_font_css() -> str:
    """Embed bundled Vazirmatn variable woff2 offline so Persian renders crisply in both EN and FA modes."""
    if not VAZIRMATN_FONT_PATH.is_file():
        return ""
    try:
        b64 = base64.b64encode(VAZIRMATN_FONT_PATH.read_bytes()).decode("ascii")
        src = f'url("data:font/woff2;base64,{b64}") format("woff2")'
        fa_range = "U+0600-06FF, U+0750-077F, U+08A0-08FF, U+FB50-FDFF, U+FE70-FEFF, U+200C-200D, U+0660-0669, U+06F0-06F9"
        return (
            "@font-face {"
            '  font-family: "VazirmatnFA";'
            f"  src: {src};"
            "  font-weight: 100 900;"
            "  font-style: normal;"
            "  font-display: swap;"
            f"  unicode-range: {fa_range};"
            "}\n"
            "@font-face {"
            '  font-family: "Vazirmatn";'
            f"  src: {src};"
            "  font-weight: 100 900;"
            "  font-style: normal;"
            "  font-display: swap;"
            "}\n"
        )
    except Exception:
        return ""


def assemble_ui_html() -> str:
    """Assemble modular index.html + embedded Vazirmatn font + styles.css + app.js without needing a local TCP port."""
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    css = _build_embedded_font_css() + (UI_DIR / "styles.css").read_text(encoding="utf-8")
    js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    html = html.replace("/*__STYLES__*/", css, 1)
    html = html.replace("/*__SCRIPT__*/", js, 1)
    return html


def read_win32_clipboard() -> str:
    """Fast native Win32 Unicode clipboard reader (zero Tkinter overhead)."""
    CF_UNICODETEXT = 13
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_wchar_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

    if not user32.OpenClipboard(0):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        locked = kernel32.GlobalLock(handle)
        try:
            return str(locked or "")
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def path_supports_recycle_bin(path: str) -> bool:
    """Verify the target path sits on a local fixed drive that supports Windows Recycle Bin (never UNC/network shares)."""
    if not path:
        return False
    norm = os.path.normpath(path)
    # UNC / network share paths (\\server\share or \\?\UNC\...) have no Recycle Bin on Windows
    if norm.startswith("\\\\") or norm.upper().startswith("\\\\?\\UNC\\"):
        return False
    drive, _ = os.path.splitdrive(norm)
    if not drive:
        return False
    try:
        DRIVE_FIXED = 3
        root = drive + "\\"
        dtype = ctypes.windll.kernel32.GetDriveTypeW(root)
        return int(dtype) == DRIVE_FIXED
    except Exception:
        return False


def send_to_recycle_bin_many(paths: list[str]) -> bool:
    """Safely move one or more local files to Windows Recycle Bin in a single atomic SHFileOperationW call."""
    existing = [os.path.normpath(p) for p in paths if p and os.path.exists(p)]
    if not existing:
        return False
    if not all(path_supports_recycle_bin(p) for p in existing):
        return False
    try:
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_uint16),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_SILENT = 0x0004
        FOF_NOCONFIRMATION = 0x0010
        FOF_ALLOWUNDO = 0x0040
        FOF_NOERRORUI = 0x0400

        norm_multi = "\0".join(existing) + "\0\0"
        op = SHFILEOPSTRUCTW(
            hwnd=None,
            wFunc=FO_DELETE,
            pFrom=norm_multi,
            pTo=None,
            fFlags=FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI,
            fAnyOperationsAborted=False,
            hNameMappings=None,
            lpszProgressTitle=None,
        )
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False


def send_to_recycle_bin(path: str) -> bool:
    """Safely move a single local file to Windows Recycle Bin (recoverable instead of permanent delete)."""
    return send_to_recycle_bin_many([path])


def open_in_explorer(path: str, play_file: bool = False) -> None:
    """Play media file directly or reveal it inside Windows Explorer."""
    if not path:
        return
    try:
        if play_file and os.path.isfile(path):
            os.startfile(path)  # type: ignore[attr-defined]
            return
        if os.path.isfile(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            return
        target = path if os.path.isdir(path) else os.path.dirname(path)
        if target and os.path.isdir(target):
            os.startfile(target)  # type: ignore[attr-defined]
    except Exception:
        pass


MAX_BATCH_FILE_BYTES = 2 * 1024 * 1024
MAX_BATCH_URLS = 500
_URL_EXTRACT_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_VALID_HTTP_URL_RE = re.compile(
    r"^https?://(?:localhost(?::\d+)?|[^\s/]+\.[^\s/]+)(?:[/?#]\S*)?$",
    re.IGNORECASE,
)
_PURE_PLAYLIST_URL_RE = re.compile(r"/playlist(?:\?|$)", re.IGNORECASE)


def parse_batch_urls(raw_text: str) -> dict[str, Any]:
    """Parse pasted text or .txt content into deduplicated valid HTTP(S) URLs."""
    normalized = str(raw_text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    urls: list[str] = []
    seen: set[str] = set()
    duplicate_count = 0
    invalid_count = 0

    for raw_line in normalized.split("\n"):
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if _VALID_HTTP_URL_RE.match(line):
            candidates = [line]
        else:
            candidates = []
            for m in _URL_EXTRACT_RE.findall(line):
                cleaned = m.rstrip(".,;)>]'\"")
                if _VALID_HTTP_URL_RE.match(cleaned):
                    candidates.append(cleaned)
        if not candidates:
            invalid_count += 1
            continue
        for cand in candidates:
            if cand in seen:
                duplicate_count += 1
            else:
                seen.add(cand)
                urls.append(cand)

    return {
        "urls": urls,
        "total_valid": len(urls),
        "duplicate_count": duplicate_count,
        "invalid_count": invalid_count,
    }


def read_batch_links_file(file_path: str | Path) -> dict[str, Any]:
    """Safely read and parse a plain text (.txt) file containing download links."""
    p = Path(file_path)
    if not p.is_file():
        return {"ok": False, "error": "Selected file was not found."}
    try:
        if p.stat().st_size > MAX_BATCH_FILE_BYTES:
            return {"ok": False, "error": "File is too large (max 2 MB)."}
        raw = p.read_bytes()
    except Exception:
        return {"ok": False, "error": "Could not read selected file."}
    if b"\x00" in raw:
        return {"ok": False, "error": "Please choose a plain text (.txt) file."}

    text = ""
    for enc in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue

    parsed = parse_batch_urls(text)
    return {"ok": True, "filename": p.name, "text": text, **parsed}


class MediaDropController:
    """Python backend exposed to the 60fps WebView2 frontend via pywebview js_api."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._settings: AppSettings = load_settings()
        self._store: HistoryStore = HistoryStore()

        self._ffmpeg_ok, self._ffmpeg_ver = check_ffmpeg()
        self._aria2_ok, self._aria2_ver = check_aria2c()
        self._js_ok, self._js_ver = check_js_runtime()
        self._ytdlp_ver = get_ytdlp_version()

        self._queue_lock = threading.RLock()
        self._cache_lock = threading.Lock()
        self._active_controls: dict[str, tuple[threading.Event, threading.Event]] = {}
        self._active_threads: dict[str, threading.Thread] = {}
        self._last_save_ts: dict[str, float] = {}
        self._thumb_cache: dict[str, str] = {}
        self._preview_cache: dict[tuple[str, bool | None], tuple[float, dict[str, Any]]] = {}
        self._closing = False
        self._push_lock = threading.Lock()
        self._taskbar = TaskbarProgress()
        self._hwnd: int = 0
        self._ffmpeg_installing = False
        self._deno_installing = False
        px = self._current_proxy()
        logger.info(
            "Engines ready: ffmpeg=%s (%s), aria2=%s (%s), js=%s (%s), yt-dlp=%s, proxy=%s",
            self._ffmpeg_ok,
            self._ffmpeg_ver,
            self._aria2_ok,
            self._aria2_ver,
            self._js_ok,
            self._js_ver,
            self._ytdlp_ver,
            px.label,
        )

    def _bind_window(self, window: webview.Window) -> None:
        self._window = window
        window.events.closing += self._on_closing
        window.events.loaded += self._on_loaded

    def _attach_taskbar(self, hwnd: int) -> None:
        if hwnd:
            self._hwnd = hwnd
            apply_win32_dark_titlebar(hwnd, _effective_is_dark(self._settings.theme))
            self._taskbar.attach(hwnd)
            self._sync_taskbar_progress()

    def _sync_taskbar_progress(self) -> None:
        if self._closing:
            return
        mode, comp, tot = compute_taskbar_progress(self._store.all())
        self._taskbar.set_progress(mode, comp, tot)

    def _on_loaded(self) -> None:
        self._sync_taskbar_progress()
        if self._settings.auto_resume_on_startup:
            threading.Timer(0.5, self.resume_all).start()

    # ------------------------------------------------------------------
    # Serialization & Proxy Helpers
    # ------------------------------------------------------------------

    def _current_proxy(self) -> ResolvedProxy:
        return resolve_proxy(self._settings.proxy_mode, self._settings.custom_proxy)

    def _thumb_data_uri(self, thumb_path: str) -> str:
        if not thumb_path or not os.path.isfile(thumb_path):
            return ""
        with self._cache_lock:
            cached = self._thumb_cache.get(thumb_path)
        if cached is not None:
            return cached
        try:
            raw = Path(thumb_path).read_bytes()
            uri = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
            with self._cache_lock:
                if len(self._thumb_cache) > 250:
                    self._thumb_cache.clear()
                self._thumb_cache[thumb_path] = uri
            return uri
        except Exception:
            return ""

    def _serialize_item(self, item: DownloadItem, include_thumb: bool = True) -> dict[str, Any]:
        d = item.to_dict()
        if include_thumb:
            d["thumb_data"] = self._thumb_data_uri(item.thumbnail_path)
        return d

    def _folder_free_bytes(self, folder_path: str = "") -> int:
        try:
            target = Path((folder_path or "").strip() or self._settings.download_dir)
            probe = target if target.exists() else target.parent
            while not probe.exists() and probe.parent != probe:
                probe = probe.parent
            usage = shutil.disk_usage(probe)
            return int(usage.free)
        except Exception:
            return 0

    def _disk_free_str(self) -> str:
        free_b = self._folder_free_bytes()
        return f"{format_bytes(free_b)} free" if free_b > 0 else ""

    def get_folder_free_space(self, folder_path: str = "") -> dict[str, Any]:
        free_b = self._folder_free_bytes(folder_path)
        return {"free_bytes": free_b, "free_text": format_bytes(free_b) if free_b > 0 else ""}

    def _engine_payload(self) -> dict[str, Any]:
        px = self._current_proxy()
        free_b = self._folder_free_bytes()
        return {
            "app_version": APP_VERSION,
            "github_repo": GITHUB_REPO,
            "ffmpeg_ok": self._ffmpeg_ok,
            "ffmpeg_ver": self._ffmpeg_ver,
            "aria2_ok": self._aria2_ok,
            "aria2_ver": self._aria2_ver,
            "js_ok": self._js_ok,
            "js_ver": self._js_ver,
            "ytdlp_ver": self._ytdlp_ver,
            "signed_in": is_signed_in(),
            "disk_free": f"{format_bytes(free_b)} free" if free_b > 0 else "",
            "disk_free_bytes": free_b,
            "proxy_active": px.active,
            "proxy_label": px.label,
        }

    def _push_full_state(self) -> None:
        self._sync_taskbar_progress()
        if self._closing or not self._window:
            return
        snap = self.get_initial_state()
        js = f"window.__onBackendState && window.__onBackendState({json.dumps(snap, ensure_ascii=True)});"
        self._eval_js_safe(js)

    def _push_item_patch(self, item_id: str, include_engine: bool = False, include_thumb: bool = False) -> None:
        self._sync_taskbar_progress()
        if self._closing or not self._window:
            return
        item = self._store.get(item_id)
        if not item:
            self._push_full_state()
            return
        it_json = json.dumps(self._serialize_item(item, include_thumb=include_thumb), ensure_ascii=True)
        eng_json = json.dumps(self._engine_payload(), ensure_ascii=True) if include_engine else "null"
        self._eval_js_safe(f"window.__onItemPatch && window.__onItemPatch({it_json}, {eng_json});")

    def _eval_js_safe(self, code: str) -> None:
        if self._closing or not self._window:
            return
        try:
            with self._push_lock:
                self._window.evaluate_js(code)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Public JS API methods (called asynchronously from ui/app.js)
    # ------------------------------------------------------------------

    def get_initial_state(self) -> dict[str, Any]:
        return {
            "settings": asdict(self._settings),
            "engine": self._engine_payload(),
            "items": [self._serialize_item(it) for it in self._store.all()],
        }

    def refresh_proxy_status(self) -> dict[str, Any]:
        return self._engine_payload()

    def detect_v2ray(self) -> dict[str, Any]:
        found = detect_local_v2ray_proxy()
        return {"ok": bool(found), "proxy": found}

    def read_clipboard(self) -> str:
        return read_win32_clipboard()

    def open_default_folder(self) -> None:
        os.makedirs(self._settings.download_dir, exist_ok=True)
        open_in_explorer(self._settings.download_dir)

    def open_path(self, path: str, play_file: bool = False) -> None:
        open_in_explorer(path, play_file=bool(play_file))

    def pick_folder(self, initial_dir: str = "") -> str:
        if not self._window:
            return ""
        start = initial_dir if (initial_dir and os.path.isdir(initial_dir)) else self._settings.download_dir
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        try:
            res = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
            if res:
                return str(res[0]) if isinstance(res, (list, tuple)) else str(res)
        except Exception:
            pass
        return ""

    def pick_cookie_file(self) -> str:
        if not self._window:
            return ""
        try:
            res = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                file_types=("Cookie files (*.txt)", "All files (*.*)"),
            )
            if res:
                return str(res[0]) if isinstance(res, (list, tuple)) else str(res)
        except Exception:
            pass
        return ""

    def pick_subtitle_file(self, initial_dir: str = "") -> str:
        if not self._window:
            return ""
        start = initial_dir if (initial_dir and os.path.isdir(initial_dir)) else self._settings.download_dir
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        try:
            res = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                directory=start,
                file_types=("Subtitle files (*.srt;*.ass;*.ssa;*.vtt)", "All files (*.*)"),
            )
            if res:
                return str(res[0]) if isinstance(res, (list, tuple)) else str(res)
        except Exception:
            pass
        return ""

    def pick_batch_links_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "cancelled": True}
        start_dir = self._settings.download_dir
        if not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~")
        try:
            res = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                directory=start_dir,
                file_types=("Text files (*.txt)", "All files (*.*)"),
            )
            if not res:
                return {"ok": False, "cancelled": True}
            picked = str(res[0]) if isinstance(res, (list, tuple)) else str(res)
            if not picked:
                return {"ok": False, "cancelled": True}
            return read_batch_links_file(picked)
        except Exception as exc:
            logger.warning("Failed to pick/read batch links file: %s", exc)
            return {"ok": False, "error": "Could not read selected file."}

    def fetch_video_subtitles(self, url: str) -> dict[str, Any]:
        """Fetch available subtitle languages for a video URL (used in Attach Subtitle modal)."""
        clean_url = (url or "").strip()
        if not clean_url or not clean_url.lower().startswith(("http://", "https://")):
            return {"ok": False, "error": "No valid video URL found for this item.", "subtitles": []}
        px = self._current_proxy()
        try:
            info = fetch_info(
                clean_url,
                cookies_source=self._settings.cookies_source,
                cookies_file=self._settings.cookies_file,
                proxy=px,
                force_ipv4=self._settings.force_ipv4,
                want_playlist=False,
            )
            return {"ok": True, "subtitles": info.available_subtitles}
        except Exception as exc:
            msg = str(exc).splitlines()[0] if str(exc) else "Could not fetch subtitles"
            return {"ok": False, "error": msg.replace("ERROR:", "").strip()[:140], "subtitles": []}

    def attach_subtitle_to_item(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Attach (Soft-sub or Hard-sub) a local or online subtitle to an already-downloaded video."""
        item_id = str(payload.get("item_id") or "")
        src_item = self._store.get(item_id)
        if not src_item or not src_item.output_path or not os.path.isfile(src_item.output_path):
            return {"ok": False, "error": "Video file not found on disk."}

        ffmpeg_exe = find_ffmpeg()
        if not ffmpeg_exe:
            return {"ok": False, "error": "FFmpeg is required to attach subtitles."}

        sub_mode = str(payload.get("subtitle_mode") or "soft").strip().lower()
        if sub_mode not in ("soft", "hard"):
            sub_mode = "soft"
        sub_source = str(payload.get("subtitle_source") or "local").strip().lower()
        sub_file = str(payload.get("subtitle_file") or "").strip()
        sub_langs = str(payload.get("subtitle_langs") or "").strip()
        font_size = str(payload.get("font_size") or self._settings.subtitle_font_size or "medium").strip().lower()
        keep_original = bool(payload.get("keep_original", sub_mode == "hard"))

        if sub_source == "local":
            if not sub_file or not os.path.isfile(sub_file):
                return {"ok": False, "error": "Please choose a valid subtitle file (.srt, .ass, .vtt)."}
        elif not sub_langs:
            return {"ok": False, "error": "Please select at least one subtitle language."}

        src_path = Path(src_item.output_path)
        target_fmt = src_path.suffix.lstrip(".").lower() or src_item.format or "mp4"

        with self._queue_lock:
            if keep_original:
                tag = "Hard-sub" if sub_mode == "hard" else "Soft-sub"
                target_out = next_noncolliding_path(src_path.with_name(f"{src_path.stem} [{tag}]{src_path.suffix}"))

                work_item = DownloadItem(
                    url=src_item.url,
                    title=f"{src_item.title} [{tag}]",
                    video_id=src_item.video_id,
                    extractor=src_item.extractor,
                    channel=src_item.channel,
                    duration=src_item.duration,
                    thumbnail_url=src_item.thumbnail_url,
                    thumbnail_path=src_item.thumbnail_path,
                    mode="video",
                    format=target_fmt,
                    quality=src_item.quality,
                    save_dir=str(src_path.parent),
                    is_playlist=False,
                    subtitles=True,
                    subtitle_langs=sub_langs if sub_source == "video" else Path(sub_file).stem[:24],
                    subtitle_mode=sub_mode,
                    subtitle_source=sub_source,
                    subtitle_file=sub_file if sub_source == "local" else "",
                    subtitle_font_size=font_size,
                    resume_target_path=str(target_out),
                    task_kind="attach_sub",
                    attach_source_path=str(src_path),
                    attach_keep_original=True,
                    status="queued",
                    progress=0.0,
                    status_detail="Preparing subtitle...",
                )
                self._store.add(work_item)
                work_id = work_item.id
            else:
                if src_item.id in self._active_controls:
                    return {"ok": False, "error": "This item is currently busy."}
                target_out = src_path
                work_item = src_item
                work_id = src_item.id
                work_item.task_kind = "attach_sub"
                work_item.attach_source_path = str(src_path)
                work_item.attach_keep_original = False
                work_item.resume_target_path = str(target_out)
                work_item.subtitle_mode = sub_mode
                work_item.subtitle_source = sub_source
                work_item.subtitle_file = sub_file if sub_source == "local" else ""
                work_item.subtitle_langs = sub_langs if sub_source == "video" else Path(sub_file).stem[:24]
                work_item.subtitle_font_size = font_size
                work_item.status = "queued"
                work_item.progress = 0.0
                work_item.speed_bps = 0.0
                work_item.eta = None
                work_item.error_message = ""
                work_item.warning_note = ""
                work_item.status_detail = "Preparing subtitle..."
                self._store.save()

            self._push_full_state()
            self._start_worker(work_id)

        return {"ok": True, "id": work_id}

    def _run_attach_sub_job(
        self,
        work_item: DownloadItem,
        pause_ev: threading.Event,
        cancel_ev: threading.Event,
    ) -> None:
        """Execute Soft-sub or Hard-sub attachment on an existing local video (supports Pause/Close/Resume cleanly)."""
        import tempfile as _tf

        work_id = work_item.id
        keep_original = bool(work_item.attach_keep_original)
        src_path = Path(work_item.attach_source_path or work_item.output_path)
        if not src_path.is_file():
            raise RuntimeError("Source video file not found on disk.")
        ffmpeg_exe = find_ffmpeg()
        if not ffmpeg_exe:
            raise RuntimeError("FFmpeg is required to attach subtitles.")

        target_out = Path(work_item.resume_target_path) if work_item.resume_target_path else src_path
        target_fmt = target_out.suffix.lstrip(".").lower() or work_item.format or "mp4"
        sub_mode = (work_item.subtitle_mode or "soft").strip().lower()
        sub_source = (work_item.subtitle_source or "local").strip().lower()
        sub_file = (work_item.subtitle_file or "").strip()
        sub_langs = (work_item.subtitle_langs or "").strip()
        font_size = (work_item.subtitle_font_size or self._settings.subtitle_font_size or "medium").strip().lower()
        stop_ev: Any = _CombinedStopEvent(pause_ev, cancel_ev)

        temp_dl_dir = Path(_tf.mkdtemp(prefix="md_attach_sub_"))
        try:
            if stop_ev.is_set():
                raise SubtitleCancelled("Stopped")
            tracks: list[tuple[str, Path]] = []
            if sub_source == "local":
                if not sub_file or not os.path.isfile(sub_file):
                    raise RuntimeError("Subtitle file not found on disk.")
                tracks = [("und", Path(sub_file))]
            else:
                work_item.status_detail = "Downloading subtitle..."
                self._push_item_patch(work_id)
                req_langs = [l.strip() for l in sub_langs.split(",") if l.strip()]
                live_px = self._current_proxy()
                cookie_opts = build_cookie_options(self._settings.cookies_source, self._settings.cookies_file)
                tracks = download_subtitles_for_url(
                    url=work_item.url,
                    langs=req_langs,
                    dest_dir=temp_dl_dir,
                    ffmpeg_exe=ffmpeg_exe,
                    cookies_opts=cookie_opts,
                    proxy=live_px,
                    force_ipv4=self._settings.force_ipv4,
                    cancel_event=stop_ev,
                )
                if stop_ev.is_set():
                    raise SubtitleCancelled("Stopped")
                if not tracks:
                    raise RuntimeError("Selected subtitle track could not be downloaded.")

            if sub_mode == "soft":
                work_item.status_detail = "Embedding subtitle (Soft-sub)..."
                work_item.progress = 50.0
                self._push_item_patch(work_id)
                embed_soft_subtitles(
                    ffmpeg_exe=ffmpeg_exe,
                    video_path=src_path,
                    sub_tracks=tracks,
                    output_path=target_out,
                    fmt=target_fmt,
                    cancel_event=stop_ev,
                )
            else:
                def _on_prog(pct: float, detail: str) -> None:
                    if stop_ev.is_set():
                        return
                    work_item.progress = pct
                    work_item.status_detail = detail
                    self._push_item_patch(work_id)

                burn_hard_subtitle(
                    ffmpeg_exe=ffmpeg_exe,
                    video_path=src_path,
                    sub_path=tracks[0][1],
                    output_path=target_out,
                    fmt=target_fmt,
                    font_size=font_size,
                    duration_hint=float(work_item.duration or 0.0),
                    cancel_event=stop_ev,
                    on_progress=_on_prog,
                )

            work_item.status = "completed"
            work_item.progress = 100.0
            work_item.speed_bps = 0.0
            work_item.eta = None
            work_item.subtitles = True
            work_item.output_path = str(target_out)
            work_item.output_paths = [str(target_out)]
            work_item.resume_target_path = ""
            work_item.task_kind = "download"
            work_item.status_detail = "Completed"
            if target_out.is_file():
                try:
                    work_item.total_bytes = target_out.stat().st_size
                except Exception:
                    pass
            self._store.save()
        except SubtitleCancelled:
            if pause_ev.is_set() and not cancel_ev.is_set():
                raise DownloadPaused("Paused by user")
            if keep_original:
                if target_out != src_path and target_out.is_file():
                    target_out.unlink(missing_ok=True)
            else:
                work_item.status = "completed"
                work_item.progress = 100.0
                work_item.task_kind = "download"
                work_item.resume_target_path = ""
                work_item.status_detail = "Completed"
                self._store.save()
            raise DownloadCancelled("Cancelled by user")
        finally:
            shutil.rmtree(temp_dl_dir, ignore_errors=True)

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        patch = patch or {}
        for k, v in patch.items():
            if hasattr(self._settings, k):
                setattr(self._settings, k, v)
        self._settings.__post_init__()
        save_settings(self._settings)

        # Sync native Windows titlebar dark/light chrome instantaneously (<1ms)
        if "theme" in patch and self._hwnd:
            apply_win32_dark_titlebar(self._hwnd, _effective_is_dark(self._settings.theme))

        # Fast-path for pure visual toggles: avoid spawning ffmpeg/aria2 subprocesses or interrupting the 60fps theme transition!
        fast_ui_keys = {"theme", "accent_color", "language", "speed_unit", "turbo_mode", "slow_mode"}
        if patch and set(patch.keys()).issubset(fast_ui_keys):
            if set(patch.keys()).issubset({"theme", "accent_color"}):
                return {"ok": True}
            self._push_full_state()
            return {"ok": True}

        if any(k in patch for k in ("proxy_mode", "custom_proxy", "cookies_source", "cookies_file")):
            with self._cache_lock:
                self._preview_cache.clear()
            clear_turbo_stream_cache()
        self._ffmpeg_ok, self._ffmpeg_ver = check_ffmpeg()
        self._aria2_ok, self._aria2_ver = check_aria2c()
        self._js_ok, self._js_ver = check_js_runtime()
        self._ytdlp_ver = get_ytdlp_version()
        self._push_full_state()
        self._kick_queue()
        return {"ok": True}

    def check_url_duplicate(
        self,
        url: str,
        title: str = "",
        video_id: str = "",
        is_playlist: bool = False,
        entries: list[dict[str, Any]] | None = None,
        save_dir: str = "",
        target_ext: str = "",
        quality: str = "",
        audio_track: str = "",
    ) -> dict[str, Any]:
        folder = (save_dir or "").strip() or self._settings.download_dir
        ent_list = list(entries or [])
        dup = check_duplicate_status(
            url=url,
            title=title,
            video_id=video_id,
            is_playlist=bool(is_playlist),
            entries=ent_list,
            save_dir=folder,
            history_items=self._store.all(),
            target_ext=target_ext,
            quality=quality,
            audio_track=audio_track,
        )
        dup["entries"] = ent_list
        return dup

    def quick_preview_url(
        self,
        url: str,
        save_dir: str = "",
        target_ext: str = "",
        quality: str = "",
        audio_track: str = "",
    ) -> dict[str, Any]:
        """Instant (<1ms) cache check before full preview."""
        clean_url = (url or "").strip()
        folder = (save_dir or "").strip() or self._settings.download_dir

        with self._cache_lock:
            cached = self._preview_cache.get((clean_url, None))
        if cached and (time.monotonic() - cached[0]) < 300.0:
            res = dict(cached[1])
            info_d = res["info"]
            res["duplicate"] = check_duplicate_status(
                url=clean_url,
                title=info_d.get("title", ""),
                video_id=info_d.get("id", ""),
                is_playlist=bool(info_d.get("is_playlist")),
                entries=info_d.get("entries") or [],
                save_dir=folder,
                history_items=self._store.all(),
                target_ext=target_ext,
                quality=quality,
                audio_track=audio_track,
            )
            res["from_cache"] = True
            return res
        return {"ok": False}

    def preview_url(
        self,
        url: str,
        want_playlist: bool | None = None,
        save_dir: str = "",
        target_ext: str = "",
        quality: str = "",
        audio_track: str = "",
    ) -> dict[str, Any]:
        clean_url = (url or "").strip()
        if not clean_url.lower().startswith(("http://", "https://")):
            return {
                "ok": False,
                "needs_signin": False,
                "error": "Please enter a valid http:// or https:// URL.",
                "engine": self._engine_payload(),
            }
        px = self._current_proxy()
        folder = (save_dir or "").strip() or self._settings.download_dir

        cache_key = (clean_url, want_playlist)
        with self._cache_lock:
            cached = self._preview_cache.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < 300.0:
            res = dict(cached[1])
            info_d = res["info"]
            res["duplicate"] = check_duplicate_status(
                url=clean_url,
                title=info_d.get("title", ""),
                video_id=info_d.get("id", ""),
                is_playlist=bool(info_d.get("is_playlist")),
                entries=info_d.get("entries") or [],
                save_dir=folder,
                history_items=self._store.all(),
                target_ext=target_ext,
                quality=quality,
                audio_track=audio_track,
            )
            return res

        # Start fetching lightweight YouTube thumbnail IN PARALLEL with metadata/subtitles/qualities (~0ms added latency!)
        thumb_key = "preview_" + hashlib.sha1(clean_url.encode("utf-8", errors="ignore")).hexdigest()[:16]
        existing_thumb = CACHE_DIR / "thumbs" / f"{thumb_key}.jpg"
        pre_thumb_box: list[str] = [str(existing_thumb) if existing_thumb.is_file() else ""]
        pre_thumb_thread: threading.Thread | None = None
        yt_vid = extract_youtube_video_id(clean_url)
        if yt_vid and not pre_thumb_box[0] and want_playlist is not True and "/playlist?" not in clean_url.lower():
            def _grab_yt_thumb() -> None:
                pre_thumb_box[0] = download_thumbnail(f"https://i.ytimg.com/vi/{yt_vid}/mqdefault.jpg", thumb_key, proxy=px)

            pre_thumb_thread = threading.Thread(target=_grab_yt_thumb, daemon=True)
            pre_thumb_thread.start()

        try:
            info = fetch_info(
                clean_url,
                cookies_source=self._settings.cookies_source,
                cookies_file=self._settings.cookies_file,
                proxy=px,
                force_ipv4=self._settings.force_ipv4,
                want_playlist=want_playlist,
            )
            dup = check_duplicate_status(
                url=clean_url,
                title=info.title,
                video_id=info.id,
                is_playlist=info.is_playlist,
                entries=info.entries,
                save_dir=folder,
                history_items=self._store.all(),
                target_ext=target_ext,
                quality=quality,
                audio_track=audio_track,
            )
            if pre_thumb_thread is not None:
                pre_thumb_thread.join(timeout=2.5)
            thumb_path = pre_thumb_box[0]
            if not thumb_path and info.thumbnail_url:
                thumb_path = download_thumbnail(info.thumbnail_url, thumb_key, proxy=px)
            payload = {
                "ok": True,
                "info": asdict(info),
                "duplicate": dup,
                "thumb_path": thumb_path,
                "thumb_data": self._thumb_data_uri(thumb_path),
                "engine": self._engine_payload(),
            }
            with self._cache_lock:
                if len(self._preview_cache) > 25:
                    self._preview_cache.clear()
                self._preview_cache[cache_key] = (time.monotonic(), payload)
            return payload
        except Exception as exc:
            logger.warning("Preview failed for %s: %s", clean_url, exc)
            msg = str(exc).splitlines()[0] if str(exc) else "Could not read link"
            low = msg.lower()
            low_url = clean_url.lower()
            is_yt = ("youtube.com" in low_url) or ("youtu.be" in low_url)
            needs_signin = is_yt and any(
                tok in low
                for tok in (
                    "not a bot",
                    "sign in",
                    "sign-in",
                    "confirm your age",
                    "confirm you",
                    "login required",
                    "cookies",
                    "age-restricted",
                    "failed to extract any player response",
                )
            )
            return {
                "ok": False,
                "needs_signin": needs_signin,
                "error": msg.replace("ERROR:", "").strip()[:150],
                "engine": self._engine_payload(),
            }

    def youtube_signin(self, refresh_only: bool = False) -> dict[str, Any]:
        ok, msg = launch_signin_process(refresh_only=bool(refresh_only))
        if ok:
            self._settings.cookies_source = "youtube_signin"
            save_settings(self._settings)
            with self._cache_lock:
                self._preview_cache.clear()
            clear_turbo_stream_cache()
        self._push_full_state()
        return {"ok": ok, "message": msg}

    def youtube_signout(self) -> dict[str, Any]:
        cleaned = sign_out()
        if not cleaned:
            logger.warning("YouTube sign-out could not remove all local auth files")
        with self._cache_lock:
            self._preview_cache.clear()
        clear_turbo_stream_cache()
        if self._settings.cookies_source == "youtube_signin":
            self._settings.cookies_source = "none"
            save_settings(self._settings)
        self._push_full_state()
        return {"ok": bool(cleaned)}

    def run_ytdlp_update(self) -> dict[str, Any]:
        px = self._current_proxy()
        ok, msg = update_ytdlp(proxy_url=(px.aria2_proxy or px.ytdlp_proxy) if px.active else "")
        self._ytdlp_ver = get_ytdlp_version()
        self._push_full_state()
        return {"ok": ok, "message": msg}

    def install_ffmpeg(self) -> dict[str, Any]:
        """Download and install official FFmpeg Essentials (ffmpeg.exe + ffprobe.exe) into APP_DIR/bin (HTTP/SOCKS5/auth proxy-aware + SHA256)."""
        if self._ffmpeg_installing:
            return {"ok": False, "error": "Installation already in progress."}
        self._ffmpeg_installing = True

        def _push_status(st: str, pct: float = 0.0, detail: str = "") -> None:
            payload = {"state": st, "percent": round(pct, 1), "detail": detail}
            self._eval_js_safe(
                f"window.__onFfmpegInstall && window.__onFfmpegInstall({json.dumps(payload, ensure_ascii=True)});"
            )

        def _worker() -> None:
            import tempfile
            import zipfile

            zip_url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
            sha_url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256"
            tmp_zip = Path(tempfile.gettempdir()) / f"mediadrop_ffmpeg_{os.getpid()}.zip"
            try:
                _push_status("downloading", 0.0, "Connecting to ffmpeg builds...")
                px = self._current_proxy()
                hdrs = {"User-Agent": f"MediaDrop/{APP_VERSION}"}

                # Fetch official SHA256 checksum first (routes cleanly through HTTP, SOCKS5, or auth proxy)
                expected_sha = ""
                st_code, sha_bytes = http_get_bytes(sha_url, proxy=px, headers=hdrs, timeout=18.0)
                if st_code < 400 and sha_bytes:
                    raw_sha = sha_bytes.decode("utf-8", errors="ignore").strip().split()
                    if raw_sha and len(raw_sha[0]) == 64:
                        expected_sha = raw_sha[0].lower()
                if not expected_sha:
                    raise RuntimeError("Could not fetch official SHA256 checksum to verify FFmpeg download.")

                last_emit = [0.0]

                def _on_chunk(done: int, total: int) -> None:
                    now = time.monotonic()
                    if now - last_emit[0] >= 0.15 or (total > 0 and done >= total):
                        last_emit[0] = now
                        pct = (done / total * 100.0) if total > 0 else 0.0
                        detail = f"{format_bytes(done)} / {format_bytes(total)}" if total > 0 else format_bytes(done)
                        _push_status("downloading", pct, detail)

                actual_sha = http_download_to_file(
                    zip_url,
                    tmp_zip,
                    proxy=px,
                    headers=hdrs,
                    timeout=45.0,
                    on_progress=_on_chunk,
                    should_abort=lambda: self._closing,
                )
                if actual_sha != expected_sha:
                    raise RuntimeError("SHA256 verification failed — downloaded FFmpeg archive may be corrupted.")

                _push_status("extracting", 100.0, "Verified SHA256 • Extracting ffmpeg.exe...")
                bin_dir = APP_DIR / "bin"
                bin_dir.mkdir(parents=True, exist_ok=True)
                extracted_ffmpeg = False

                with zipfile.ZipFile(tmp_zip, "r") as zf:
                    for member in zf.infolist():
                        name = Path(member.filename).name.lower()
                        if name in ("ffmpeg.exe", "ffprobe.exe"):
                            target = bin_dir / name
                            tmp_bin = bin_dir / f"{name}.tmp"
                            with zf.open(member, "r") as src, tmp_bin.open("wb") as dst:
                                shutil.copyfileobj(src, dst, length=262144)
                            os.replace(tmp_bin, target)
                            if name == "ffmpeg.exe":
                                extracted_ffmpeg = True

                if not extracted_ffmpeg:
                    raise RuntimeError("ffmpeg.exe was not found inside the downloaded archive.")

                self._ffmpeg_ok, self._ffmpeg_ver = check_ffmpeg()
                if not self._ffmpeg_ok:
                    raise RuntimeError("FFmpeg extracted but verification failed.")

                _push_status("done", 100.0, self._ffmpeg_ver)
                self._push_full_state()
            except InterruptedError:
                pass
            except Exception as exc:
                logger.error("FFmpeg install failed: %s", exc, exc_info=True)
                err_msg = str(exc).splitlines()[0] if str(exc) else "Download failed"
                _push_status("error", 0.0, err_msg[:110])
            finally:
                self._ffmpeg_installing = False
                try:
                    if tmp_zip.exists():
                        tmp_zip.unlink()
                except Exception:
                    pass

        threading.Thread(target=_worker, name="FFmpegInstaller", daemon=True).start()
        return {"ok": True}

    def install_deno(self) -> dict[str, Any]:
        """Download and install official Deno JS runtime (deno.exe) into APP_DIR/bin with SHA256 verification."""
        if self._deno_installing:
            return {"ok": False, "error": "Deno installation already in progress."}
        self._deno_installing = True

        def _push_status(st: str, pct: float = 0.0, detail: str = "") -> None:
            payload = {"state": st, "percent": round(pct, 1), "detail": detail}
            self._eval_js_safe(
                f"window.__onDenoInstall && window.__onDenoInstall({json.dumps(payload, ensure_ascii=True)});"
            )

        def _worker() -> None:
            import tempfile
            import zipfile

            zip_url = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"
            sha_url = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip.sha256sum"
            tmp_zip = Path(tempfile.gettempdir()) / f"mediadrop_deno_{os.getpid()}.zip"
            try:
                _push_status("downloading", 0.0, "Connecting to GitHub releases...")
                px = self._current_proxy()
                hdrs = {"User-Agent": f"MediaDrop/{APP_VERSION}"}

                expected_sha = ""
                st_code, sha_bytes = http_get_bytes(sha_url, proxy=px, headers=hdrs, timeout=18.0)
                if st_code < 400 and sha_bytes:
                    tokens = sha_bytes.decode("utf-8", errors="ignore").strip().split()
                    for tok in tokens:
                        clean_tok = tok.strip().lower()
                        if len(clean_tok) == 64 and all(c in "0123456789abcdef" for c in clean_tok):
                            expected_sha = clean_tok
                            break
                if not expected_sha:
                    raise RuntimeError("Could not fetch official SHA256 checksum to verify Deno download.")

                last_emit = [0.0]

                def _on_chunk(done: int, total: int) -> None:
                    now = time.monotonic()
                    if now - last_emit[0] >= 0.15 or (total > 0 and done >= total):
                        last_emit[0] = now
                        pct = (done / total * 100.0) if total > 0 else 0.0
                        detail = f"{format_bytes(done)} / {format_bytes(total)}" if total > 0 else format_bytes(done)
                        _push_status("downloading", pct, detail)

                actual_sha = http_download_to_file(
                    zip_url,
                    tmp_zip,
                    proxy=px,
                    headers=hdrs,
                    timeout=45.0,
                    on_progress=_on_chunk,
                    should_abort=lambda: self._closing,
                )
                if actual_sha != expected_sha:
                    raise RuntimeError("SHA256 verification failed — downloaded Deno archive may be corrupted.")

                _push_status("extracting", 100.0, "Verified SHA256 • Extracting deno.exe...")
                bin_dir = APP_DIR / "bin"
                bin_dir.mkdir(parents=True, exist_ok=True)
                extracted = False
                with zipfile.ZipFile(tmp_zip, "r") as zf:
                    for member in zf.infolist():
                        if Path(member.filename).name.lower() == "deno.exe":
                            target = bin_dir / "deno.exe"
                            tmp_bin = bin_dir / "deno.exe.tmp"
                            with zf.open(member, "r") as src, tmp_bin.open("wb") as dst:
                                shutil.copyfileobj(src, dst, length=262144)
                            os.replace(tmp_bin, target)
                            extracted = True
                            break

                if not extracted:
                    raise RuntimeError("deno.exe was not found inside the downloaded archive.")

                self._js_ok, self._js_ver = check_js_runtime()
                if not self._js_ok:
                    raise RuntimeError("Deno extracted but runtime verification failed.")

                _push_status("done", 100.0, self._js_ver)
                self._push_full_state()
            except InterruptedError:
                pass
            except Exception as exc:
                logger.error("Deno install failed: %s", exc, exc_info=True)
                err_msg = str(exc).splitlines()[0] if str(exc) else "Deno install failed"
                _push_status("error", 0.0, err_msg[:110])
            finally:
                self._deno_installing = False
                try:
                    if tmp_zip.exists():
                        tmp_zip.unlink()
                except Exception:
                    pass

        threading.Thread(target=_worker, name="DenoInstaller", daemon=True).start()
        return {"ok": True}

    def open_external_url(self, url: str) -> None:
        clean = (url or "").strip()
        if clean.startswith(("http://", "https://")):
            try:
                import webbrowser

                webbrowser.open(clean)
            except Exception:
                pass

    def check_app_updates(self) -> dict[str, Any]:
        """Check GitHub Releases for a newer MediaDrop version (HTTP/SOCKS5/auth proxy-aware)."""
        api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        px = self._current_proxy()

        def _ver_tuple(v: str) -> tuple[int, ...]:
            clean = (v or "").strip().lstrip("vV").split("-", 1)[0]
            nums = []
            for p in clean.split("."):
                try:
                    nums.append(int(p))
                except ValueError:
                    nums.append(0)
            return tuple(nums) or (0,)

        try:
            st_code, raw_body = http_get_bytes(
                api_url,
                proxy=px,
                headers={"User-Agent": f"MediaDrop/{APP_VERSION}", "Accept": "application/vnd.github+json"},
                timeout=12.0,
            )
            if st_code == 404:
                return {
                    "ok": True,
                    "has_update": False,
                    "no_release": True,
                    "current": f"v{APP_VERSION}",
                    "url": f"https://github.com/{GITHUB_REPO}/releases",
                }
            if st_code >= 400:
                return {"ok": False, "error": f"GitHub HTTP {st_code}"}
            data = json.loads(raw_body.decode("utf-8", errors="replace"))
            tag = str(data.get("tag_name") or "").strip()
            html_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases")
            if tag and _ver_tuple(tag) > _ver_tuple(APP_VERSION):
                return {
                    "ok": True,
                    "has_update": True,
                    "latest": tag,
                    "current": f"v{APP_VERSION}",
                    "url": html_url,
                }
            return {
                "ok": True,
                "has_update": False,
                "latest": tag or f"v{APP_VERSION}",
                "current": f"v{APP_VERSION}",
                "url": html_url,
            }
        except Exception as exc:
            logger.warning("Update check failed: %s", exc)
            return {"ok": False, "error": str(exc)[:110]}

    def start_download(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = str(payload.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            return {"ok": False, "error": "Please enter a valid http:// or https:// URL."}
        mode = str(payload.get("mode") or "video").lower()
        if mode not in ("video", "audio", "subtitles"):
            mode = "video"
        default_fmt = "srt" if mode == "subtitles" else ("mp3" if mode == "audio" else "mp4")
        default_qual = "SUBS" if mode == "subtitles" else ("320k" if mode == "audio" else "1080p")
        fmt = str(payload.get("format") or default_fmt).lower()
        if fmt not in {"mp4", "mkv", "webm", "mp3", "m4a", "flac", "wav", "opus", "srt", "vtt", "ass"}:
            fmt = default_fmt
        qual = str(payload.get("quality") or default_qual)
        save_dir = str(payload.get("save_dir") or "").strip() or self._settings.download_dir
        is_playlist = bool(payload.get("is_playlist"))
        raw_custom_name = str(payload.get("custom_filename") or "").strip() if not is_playlist else ""
        custom_filename = sanitize_custom_filename(raw_custom_name, target_ext=fmt)
        force_overwrite = True if custom_filename else bool(payload.get("force_overwrite", False))
        skip_existing = False if force_overwrite else bool(payload.get("skip_existing", True))

        # Handle selected playlist video indices
        raw_indices = payload.get("selected_indices")
        playlist_items_spec = str(payload.get("playlist_items") or "").strip()
        if is_playlist and isinstance(raw_indices, list) and raw_indices:
            playlist_items_spec = compress_playlist_indices([int(x) for x in raw_indices])

        # Subtitle options (None / Soft-sub / Hard-sub / Separate .srt / Subtitles-only mode)
        if mode == "subtitles":
            sub_mode = "separate"
            sub_source = "video"
            sub_file = ""
            sub_langs = str(payload.get("subtitle_langs") or "").strip() or self._settings.subtitle_langs
            sub_font_size = self._settings.subtitle_font_size
            has_subs = True
            qual = sub_langs
        else:
            sub_mode = str(payload.get("subtitle_mode") or "").strip().lower()
            if not sub_mode:
                sub_mode = "separate" if payload.get("subtitles") else "none"
            if mode == "audio" or sub_mode not in ("none", "soft", "hard", "separate"):
                sub_mode = "none"
            sub_source = str(payload.get("subtitle_source") or "video").strip().lower()
            if sub_source not in ("video", "local"):
                sub_source = "video"
            sub_file = str(payload.get("subtitle_file") or "").strip() if sub_source == "local" else ""
            sub_langs = str(payload.get("subtitle_langs") or "").strip() or self._settings.subtitle_langs
            sub_font_size = str(payload.get("subtitle_font_size") or self._settings.subtitle_font_size or "medium").strip().lower()
            if sub_font_size not in ("small", "medium", "large"):
                sub_font_size = "medium"
            has_subs = sub_mode != "none"

        # Remember user's preferred mode/format/quality & subtitle defaults
        if mode == "subtitles":
            if fmt in ("srt", "vtt", "ass"):
                self._settings.default_subtitle_format = fmt
            if sub_langs:
                self._settings.subtitle_langs = sub_langs
        else:
            self._settings.default_mode = mode
            if mode == "audio":
                self._settings.default_audio_format = fmt
                self._settings.default_audio_quality = qual
            else:
                self._settings.default_video_format = fmt
                self._settings.default_video_quality = qual
                self._settings.subtitle_mode = sub_mode
                self._settings.subtitle_font_size = sub_font_size
                self._settings.subtitles = has_subs
                if has_subs and sub_source == "video" and sub_langs:
                    self._settings.subtitle_langs = sub_langs
        self._settings.download_playlist = is_playlist
        save_settings(self._settings)

        fetched = payload.get("fetched_info") or {}
        total_pl_count = int(fetched.get("playlist_count") or 0)
        if is_playlist and playlist_items_spec:
            picked_cnt = count_playlist_items_spec(playlist_items_spec)
            if picked_cnt > 0:
                total_pl_count = picked_cnt

        clip_start = str(payload.get("clip_start") or "").strip() if (not is_playlist and mode != "subtitles") else ""
        clip_end = str(payload.get("clip_end") or "").strip() if (not is_playlist and mode != "subtitles") else ""
        audio_track = str(payload.get("audio_track") or "").strip() if (not is_playlist and mode == "video") else ""
        if audio_track == "auto":
            audio_track = ""
        audio_track_label = str(payload.get("audio_track_label") or "").strip() if audio_track else ""

        item = DownloadItem(
            url=url,
            title=custom_filename or str(fetched.get("title") or url),
            custom_filename=custom_filename,
            video_id=str(fetched.get("id") or extract_youtube_video_id(url)),
            extractor=str(fetched.get("extractor") or ""),
            channel=str(fetched.get("channel") or ""),
            duration=int(fetched.get("duration") or 0),
            thumbnail_url=str(fetched.get("thumbnail_url") or ""),
            thumbnail_path=str(payload.get("preview_thumb_path") or ""),
            mode=mode,
            format=fmt,
            quality=qual,
            audio_track=audio_track,
            audio_track_label=audio_track_label,
            save_dir=save_dir,
            is_playlist=is_playlist,
            playlist_items=playlist_items_spec if is_playlist else "",
            skip_existing=skip_existing,
            force_overwrite=force_overwrite,
            subtitles=has_subs,
            subtitle_langs=sub_langs,
            subtitle_mode=sub_mode,
            subtitle_source=sub_source,
            subtitle_file=sub_file,
            subtitle_font_size=sub_font_size,
            clip_start=clip_start,
            clip_end=clip_end,
            embed_thumbnail=bool(payload.get("embed_thumbnail", mode == "audio")),
            playlist_count=total_pl_count if is_playlist else 0,
            status="queued",
            status_detail="Starting...",
        )
        self._store.add(item)
        self._push_full_state()
        self._kick_queue()
        return {"ok": True, "id": item.id}

    def start_batch_download(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload = payload or {}
        if isinstance(payload.get("urls"), list):
            raw_input = "\n".join(str(x or "") for x in payload["urls"])
        else:
            raw_input = str(payload.get("raw_text") or "")

        parsed = parse_batch_urls(raw_input)
        urls = parsed["urls"]
        if not urls:
            return {"ok": False, "error": "Please enter at least one valid http:// or https:// link."}
        if len(urls) > MAX_BATCH_URLS:
            return {"ok": False, "error": f"Too many links in one batch (maximum {MAX_BATCH_URLS})."}

        mode = str(payload.get("mode") or "video").lower()
        if mode not in ("video", "audio", "subtitles"):
            mode = "video"
        default_fmt = "srt" if mode == "subtitles" else ("mp3" if mode == "audio" else "mp4")
        default_qual = "SUBS" if mode == "subtitles" else ("320k" if mode == "audio" else "1080p")
        fmt = str(payload.get("format") or default_fmt).lower()
        if fmt not in {"mp4", "mkv", "webm", "mp3", "m4a", "flac", "wav", "opus", "srt", "vtt", "ass"}:
            fmt = default_fmt
        qual = str(payload.get("quality") or default_qual)
        save_dir = str(payload.get("save_dir") or "").strip() or self._settings.download_dir

        if mode == "subtitles":
            sub_mode = "separate"
            sub_langs = str(payload.get("subtitle_langs") or "").strip() or self._settings.subtitle_langs
            sub_font_size = self._settings.subtitle_font_size
            has_subs = True
            qual = sub_langs
        else:
            sub_mode = str(payload.get("subtitle_mode") or "").strip().lower()
            if not sub_mode:
                sub_mode = "separate" if payload.get("subtitles") else "none"
            if mode == "audio" or sub_mode not in ("none", "soft", "hard", "separate"):
                sub_mode = "none"
            sub_langs = str(payload.get("subtitle_langs") or "").strip() or self._settings.subtitle_langs
            sub_font_size = str(
                payload.get("subtitle_font_size") or self._settings.subtitle_font_size or "medium"
            ).strip().lower()
            if sub_font_size not in ("small", "medium", "large"):
                sub_font_size = "medium"
            has_subs = sub_mode != "none"

        # Remember user's preferred mode/format/quality & subtitle defaults once for the batch
        if mode == "subtitles":
            if fmt in ("srt", "vtt", "ass"):
                self._settings.default_subtitle_format = fmt
            if sub_langs:
                self._settings.subtitle_langs = sub_langs
        else:
            self._settings.default_mode = mode
            if mode == "audio":
                self._settings.default_audio_format = fmt
                self._settings.default_audio_quality = qual
            else:
                self._settings.default_video_format = fmt
                self._settings.default_video_quality = qual
                self._settings.subtitle_mode = sub_mode
                self._settings.subtitle_font_size = sub_font_size
                self._settings.subtitles = has_subs
                if has_subs and sub_langs:
                    self._settings.subtitle_langs = sub_langs
        save_settings(self._settings)

        embed_thumb = bool(payload.get("embed_thumbnail", mode == "audio")) if mode != "subtitles" else False
        items: list[DownloadItem] = []
        for url in urls:
            is_pl = bool(_PURE_PLAYLIST_URL_RE.search(url) and re.search(r"[?&]list=", url, re.IGNORECASE))
            items.append(
                DownloadItem(
                    url=url,
                    title=url,
                    custom_filename="",
                    video_id=extract_youtube_video_id(url),
                    mode=mode,
                    format=fmt,
                    quality=qual,
                    save_dir=save_dir,
                    is_playlist=is_pl,
                    skip_existing=True,
                    force_overwrite=False,
                    subtitles=has_subs,
                    subtitle_langs=sub_langs,
                    subtitle_mode=sub_mode,
                    subtitle_source="video",
                    subtitle_file="",
                    subtitle_font_size=sub_font_size,
                    clip_start="",
                    clip_end="",
                    embed_thumbnail=embed_thumb,
                    status="queued",
                    status_detail="Waiting in queue...",
                )
            )

        self._store.add_many(items)
        self._push_full_state()
        self._kick_queue()
        return {
            "ok": True,
            "count": len(items),
            "ids": [it.id for it in items],
            "duplicate_count": parsed["duplicate_count"],
            "invalid_count": parsed["invalid_count"],
        }

    def pause_item(self, item_id: str) -> None:
        with self._queue_lock:
            item = self._store.get(item_id)
            if not item:
                return
            ctrl = self._active_controls.get(item_id)
            if ctrl:
                pause_ev, _cancel_ev = ctrl
                pause_ev.set()
                item.status = "paused"
                item.speed_bps = 0.0
                item.eta = None
                item.status_detail = "Paused — ready to resume"
                self._store.save()
            elif item.status == "queued":
                item.status = "paused"
                item.status_detail = "Paused — ready to resume"
                self._store.save()
            else:
                return
        self._push_item_patch(item_id)

    def resume_item(self, item_id: str) -> None:
        with self._queue_lock:
            item = self._store.get(item_id)
            if not item:
                return
            old_thread = self._active_threads.get(item_id)
        # Wait briefly outside _queue_lock if previous paused worker is still flushing
        if old_thread is not None and old_thread.is_alive():
            old_thread.join(timeout=1.5)
        with self._queue_lock:
            item = self._store.get(item_id)
            if not item or item.status not in ("paused", "failed"):
                return
            item.status = "queued"
            item.error_message = ""
            item.status_detail = "Resuming..."
            self._store.save()
        self._push_item_patch(item_id)
        self._kick_queue()

    def resume_all(self) -> None:
        with self._queue_lock:
            changed = False
            for item in self._store.all():
                if item.status == "paused":
                    item.status = "queued"
                    item.error_message = ""
                    item.status_detail = "Resuming..."
                    changed = True
            if changed:
                self._store.save()
        if changed:
            self._push_full_state()
            self._kick_queue()

    def remove_item(self, item_id: str, delete_disk_file: bool = False) -> dict[str, Any]:
        with self._queue_lock:
            item = self._store.get(item_id)
            if not item:
                return {"ok": True}
            # Collect ALL downloaded files (supports multi-file playlists as well as single videos)
            raw_candidates: list[str] = list(item.output_paths or [])
            if item.output_path and item.output_path not in raw_candidates:
                raw_candidates.append(item.output_path)
            files_to_trash = [p for p in dict.fromkeys(raw_candidates) if p and os.path.isfile(p)]

            # Verify Recycle Bin support & move ALL files BEFORE removing the item — NEVER permanently delete!
            if delete_disk_file and files_to_trash:
                if not all(path_supports_recycle_bin(p) for p in files_to_trash):
                    logger.warning("Delete refused (Recycle Bin unsupported) [id=%s]", item_id)
                    return {
                        "ok": False,
                        "error": "Recycle Bin is not supported on network/removable drives — files were kept safe.",
                    }
                if not send_to_recycle_bin_many(files_to_trash):
                    logger.warning("Recycle Bin move failed [id=%s] files=%d", item_id, len(files_to_trash))
                    return {
                        "ok": False,
                        "error": "Could not move file(s) to Recycle Bin (a file may be open in another app). Kept safe.",
                    }
                # Clean empty playlist folder only if every file inside was trashed
                if item.is_playlist:
                    parent_dirs = {Path(p).parent for p in files_to_trash}
                    save_root = Path(item.save_dir).resolve() if item.save_dir else None
                    for pd in parent_dirs:
                        try:
                            if pd.is_dir() and (save_root is None or pd.resolve() != save_root) and not any(pd.iterdir()):
                                pd.rmdir()
                        except Exception:
                            pass

            ctrl = self._active_controls.get(item_id)
            if ctrl:
                _pause_ev, cancel_ev = ctrl
                cancel_ev.set()

            # Clean ONLY this item's Aria2 temp part files (never touch other qualities of the same video!)
            if item.save_dir:
                parts_dir = Path(item.save_dir) / ".mediadrop_parts"
                if parts_dir.is_dir():
                    for cand in parts_dir.glob(f"*{item.id}*"):
                        try:
                            if cand.is_dir():
                                shutil.rmtree(cand, ignore_errors=True)
                            else:
                                cand.unlink(missing_ok=True)
                        except Exception:
                            pass
            if delete_disk_file:
                for p_base in (item.output_path, item.resume_target_path):
                    if p_base:
                        part_file = p_base + ".part"
                        if os.path.isfile(part_file) and path_supports_recycle_bin(part_file):
                            try:
                                send_to_recycle_bin(part_file)
                            except Exception:
                                pass

            # If cancelling an in-place attach_sub on an already completed video, keep the original item intact!
            if item.task_kind == "attach_sub" and not item.attach_keep_original and not delete_disk_file and item.output_path and os.path.isfile(item.output_path):
                item.task_kind = "download"
                item.resume_target_path = ""
                item.status = "completed"
                item.progress = 100.0
                item.speed_bps = 0.0
                item.eta = None
                item.status_detail = "Completed"
                self._store.save()
            else:
                old_thumb = item.thumbnail_path
                self._store.remove(item_id)
                self._cleanup_orphan_thumbnail(old_thumb)
        self._push_full_state()
        self._kick_queue()
        return {"ok": True}

    def _cleanup_orphan_thumbnail(self, thumb_path: str) -> None:
        """Delete a cached thumbnail file inside THUMBS_DIR only if no remaining history item references it."""
        if not thumb_path:
            return
        try:
            tp = Path(thumb_path).resolve()
            if tp.parent != THUMBS_DIR.resolve():
                return
            if any(it.thumbnail_path == thumb_path for it in self._store.all()):
                return
            tp.unlink(missing_ok=True)
            with self._cache_lock:
                self._thumb_cache.pop(thumb_path, None)
        except OSError:
            pass

    def clear_completed(self) -> None:
        completed_items = [(it.id, it.thumbnail_path) for it in self._store.all() if it.status == "completed"]
        for cid, _old_thumb in completed_items:
            self._store.remove(cid)
        for _cid, old_thumb in completed_items:
            self._cleanup_orphan_thumbnail(old_thumb)
        self._push_full_state()

    def open_logs_folder(self) -> dict[str, Any]:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        target = str(LOG_PATH) if LOG_PATH.is_file() else str(LOGS_DIR)
        open_in_explorer(target, play_file=False)
        return {"ok": True, "path": target}

    def open_item(self, item_id: str, play_file: bool = False) -> None:
        item = self._store.get(item_id)
        if not item:
            return
        if item.output_path and os.path.exists(item.output_path):
            open_in_explorer(item.output_path, play_file=bool(play_file))
        else:
            open_in_explorer(item.save_dir, play_file=False)

    # ------------------------------------------------------------------
    # Background Download Worker Engine
    # ------------------------------------------------------------------

    def _kick_queue(self) -> None:
        if self._closing:
            return
        with self._queue_lock:
            if len(self._active_controls) >= self._settings.max_concurrent:
                return
            queued = [it for it in reversed(self._store.all()) if it.status == "queued" and it.id not in self._active_controls]
            for item in queued:
                if len(self._active_controls) >= self._settings.max_concurrent:
                    break
                self._start_worker(item.id)

    def _start_worker(self, item_id: str) -> None:
        with self._queue_lock:
            if self._closing or item_id in self._active_controls:
                return
            item = self._store.get(item_id)
            if not item or item.status != "queued":
                return

            pause_event = threading.Event()
            cancel_event = threading.Event()
            self._active_controls[item_id] = (pause_event, cancel_event)

            px = self._current_proxy()
            item.status = "downloading"
            item.error_message = ""
            item.warning_note = ""
            if item.task_kind == "attach_sub":
                item.status_detail = "Preparing subtitle..."
            else:
                item.status_detail = f"Connecting ({px.label})..." if px.active else "Connecting..."
            self._store.save()
            logger.info(
                "Starting job [id=%s kind=%s mode=%s fmt=%s quality=%s proxy=%s]",
                item.id,
                item.task_kind,
                item.mode,
                item.format,
                item.quality,
                px.label,
            )

        self._push_item_patch(item_id, include_engine=True)

        if item.thumbnail_url and not item.thumbnail_path:
            self._cache_thumb_in_background(item, item.thumbnail_url, px)

        def worker() -> None:
            try:
                if item.task_kind == "attach_sub":
                    self._run_attach_sub_job(item, pause_event, cancel_event)
                    return

                live_px = self._current_proxy()
                selected_total = count_playlist_items_spec(item.playlist_items) if item.is_playlist else 0

                is_resuming = bool(item.resume_target_path) or (item.downloaded_bytes > 0) or (item.progress > 0.1)
                ydl_opts = build_ydl_options(
                    save_dir=item.save_dir,
                    mode=item.mode,
                    fmt=item.format,
                    quality=item.quality,
                    audio_track=item.audio_track,
                    is_playlist=item.is_playlist,
                    playlist_items=item.playlist_items,
                    skip_existing=item.skip_existing,
                    force_overwrite=item.force_overwrite,
                    is_resuming=is_resuming,
                    item_id=item.id,
                    resume_target_path=item.resume_target_path,
                    subtitles=item.subtitles,
                    subtitle_langs=item.subtitle_langs or self._settings.subtitle_langs,
                    subtitle_mode=item.subtitle_mode or ("separate" if item.subtitles else "none"),
                    subtitle_source=item.subtitle_source or "video",
                    subtitle_file=item.subtitle_file or "",
                    subtitle_font_size=item.subtitle_font_size or self._settings.subtitle_font_size,
                    clip_start=item.clip_start or "",
                    clip_end=item.clip_end or "",
                    embed_thumbnail=item.embed_thumbnail,
                    cookies_source=self._settings.cookies_source,
                    cookies_file=self._settings.cookies_file,
                    slow_mode=self._settings.slow_mode,
                    slow_mode_mbs=self._settings.slow_mode_mbs,
                    turbo_mode=self._settings.turbo_mode,
                    turbo_connections=self._settings.turbo_connections,
                    force_ipv4=self._settings.force_ipv4,
                    proxy=live_px,
                    custom_filename=item.custom_filename,
                )

                def on_progress(data: dict[str, Any]) -> None:
                    if pause_event.is_set() or cancel_event.is_set():
                        return
                    ev = data.get("event")
                    if ev == "target_path":
                        tp = str(data.get("target_path") or "")
                        if tp and item.resume_target_path != tp:
                            item.resume_target_path = tp
                            self._store.save()
                        return
                    if ev == "file_done":
                        fp = str(data.get("filepath") or "")
                        if fp and fp not in item.output_paths:
                            item.output_paths.append(fp)
                        return
                    if ev == "meta":
                        if data.get("title") and not item.custom_filename and (item.title == item.url or item.title == "Fetching info..."):
                            item.title = str(data["title"])
                        if data.get("channel") and not item.channel:
                            item.channel = str(data["channel"])
                        if data.get("duration") and not item.duration:
                            item.duration = int(data["duration"])
                        if data.get("video_id") and not item.video_id:
                            item.video_id = str(data["video_id"])
                        if data.get("extractor") and not item.extractor:
                            item.extractor = str(data["extractor"])
                        if data.get("playlist_index"):
                            item.playlist_index = int(data["playlist_index"])
                        if selected_total > 0:
                            item.playlist_count = selected_total
                        elif data.get("playlist_count"):
                            item.playlist_count = int(data["playlist_count"])
                        t_url = str(data.get("thumbnail_url") or "")
                        if t_url and not item.thumbnail_path:
                            item.thumbnail_url = t_url
                            self._cache_thumb_in_background(item, t_url, live_px)
                        self._store.save()
                        self._push_item_patch(item_id)
                        return

                    if ev == "downloading":
                        item.progress = float(data.get("percent") or 0.0)
                        item.downloaded_bytes = int(data.get("downloaded_bytes") or 0)
                        item.total_bytes = int(data.get("total_bytes") or item.total_bytes)
                        item.speed_bps = float(data.get("speed_bps") or 0.0)
                        item.eta = data.get("eta")
                        if data.get("playlist_index"):
                            item.playlist_index = int(data["playlist_index"])
                        if selected_total > 0:
                            item.playlist_count = selected_total
                        elif data.get("playlist_count"):
                            item.playlist_count = int(data["playlist_count"])
                        item.skipped_count = int(data.get("skipped_count") or item.skipped_count)
                        item.status_detail = str(data.get("status_detail") or "Downloading...")
                    elif ev == "processing":
                        item.progress = float(data["percent"]) if "percent" in data and data["percent"] is not None else 100.0
                        item.speed_bps = 0.0
                        item.eta = None
                        item.status_detail = str(data.get("status_detail") or "Finalizing file...")
                    elif ev == "skipped":
                        item.skipped_count = int(data.get("skipped_count") or item.skipped_count)
                    elif ev == "warning":
                        item.warning_note = str(data.get("message") or "")

                    now = time.monotonic()
                    if pause_event.is_set() or cancel_event.is_set():
                        return
                    if now - self._last_save_ts.get(item_id, 0.0) >= 2.0:
                        self._last_save_ts[item_id] = now
                        self._store.save()
                    self._push_item_patch(item_id)

                if item.mode == "subtitles":
                    final_path = download_subtitles_only(
                        url=item.url,
                        save_dir=item.save_dir,
                        fmt=item.format or "srt",
                        subtitle_langs=item.subtitle_langs or self._settings.subtitle_langs,
                        is_playlist=item.is_playlist,
                        playlist_items=item.playlist_items,
                        cookies_source=self._settings.cookies_source,
                        cookies_file=self._settings.cookies_file,
                        force_ipv4=self._settings.force_ipv4,
                        proxy=live_px,
                        pause_event=pause_event,
                        cancel_event=cancel_event,
                        on_progress=on_progress,
                        custom_filename=item.custom_filename,
                    )
                else:
                    final_path = download_media(
                        url=item.url,
                        ydl_opts=ydl_opts,
                        pause_event=pause_event,
                        cancel_event=cancel_event,
                        on_progress=on_progress,
                    )

                if cancel_event.is_set():
                    raise DownloadCancelled("Cancelled by user")
                if pause_event.is_set():
                    raise DownloadPaused("Paused by user")

                item.status = "completed"
                item.progress = 100.0
                item.speed_bps = 0.0
                item.eta = None
                item.force_overwrite = False
                item.resume_target_path = ""
                item.status_detail = item.warning_note or "Completed"
                if final_path:
                    item.output_path = final_path
                    if os.path.isfile(final_path) and final_path not in item.output_paths:
                        item.output_paths.append(final_path)
                # Keep only existing final files (prunes intermediate unmerged streams) & sum true total size across playlists
                existing_files = [p for p in dict.fromkeys(item.output_paths) if p and os.path.isfile(p)]
                item.output_paths = existing_files
                if existing_files:
                    total_sz = 0
                    for fp in existing_files:
                        try:
                            total_sz += os.path.getsize(fp)
                        except Exception:
                            pass
                    if total_sz > 0:
                        item.total_bytes = total_sz
                elif final_path and os.path.isfile(final_path):
                    try:
                        item.total_bytes = os.path.getsize(final_path)
                    except Exception:
                        pass
                self._store.save()
                logger.info(
                    "Job completed [id=%s mode=%s bytes=%d files=%d]",
                    item.id,
                    item.mode,
                    item.total_bytes,
                    len(item.output_paths),
                )

            except DownloadPaused:
                with self._queue_lock:
                    # Never overwrite if user already clicked Resume while this old worker was winding down!
                    if self._active_controls.get(item_id) == (pause_event, cancel_event) and item.status != "queued":
                        item.status = "paused"
                        item.speed_bps = 0.0
                        item.eta = None
                        item.status_detail = "Paused — ready to resume"
                        self._store.save()

            except DownloadCancelled:
                pass

            except Exception as exc:
                logger.error("Job failed [id=%s mode=%s]: %s", item.id, item.mode, exc, exc_info=True)
                if item.task_kind == "attach_sub" and not item.attach_keep_original and item.output_path and os.path.isfile(item.output_path):
                    err_short = str(exc).splitlines()[0][:75] if str(exc) else "Subtitle attach failed"
                    item.task_kind = "download"
                    item.resume_target_path = ""
                    item.status = "completed"
                    item.progress = 100.0
                    item.speed_bps = 0.0
                    item.eta = None
                    item.warning_note = f"Attach subtitle failed: {err_short}"
                    item.status_detail = item.warning_note
                    self._store.save()
                else:
                    friendly = self._friendly_error(str(exc).strip(), url=item.url, extractor=item.extractor)
                    item.status = "failed"
                    item.speed_bps = 0.0
                    item.eta = None
                    item.error_message = friendly
                    item.status_detail = friendly
                    self._store.save()

            finally:
                with self._queue_lock:
                    if self._active_controls.get(item_id) == (pause_event, cancel_event):
                        self._active_controls.pop(item_id, None)
                        self._active_threads.pop(item_id, None)
                if not self._closing:
                    self._push_item_patch(item_id, include_engine=True)
                    self._kick_queue()

        t = threading.Thread(target=worker, daemon=True)
        with self._queue_lock:
            self._active_threads[item_id] = t
        t.start()

    def _cache_thumb_in_background(self, item: DownloadItem, url: str, proxy: ResolvedProxy) -> None:
        def grab() -> None:
            path = download_thumbnail(url, item.id, proxy=proxy)
            if path and not self._closing:
                item.thumbnail_path = path
                self._store.save()
                self._push_item_patch(item.id, include_thumb=True)

        threading.Thread(target=grab, daemon=True).start()

    def _friendly_error(self, raw: str, url: str = "", extractor: str = "") -> str:
        low = (raw or "").lower()
        low_url = (url or "").lower()
        low_ext = (extractor or "").lower()
        is_yt = ("youtube" in low_ext) or ("youtube.com" in low_url) or ("youtu.be" in low_url) or ("youtube" in low)

        # 1. Server 5xx / Service Unavailable BEFORE "video unavailable"
        if (
            re.search(r"\bhttp(?:\s+error)?\s+50[0234]\b", low)
            or "service unavailable" in low
            or "bad gateway" in low
            or "gateway timeout" in low
            or "internal server error" in low
        ):
            return "Server temporarily unavailable (HTTP 5xx) — try again shortly"

        # 2. Disk space / storage errors
        if any(tok in low for tok in ("no space left", "enospc", "disk full", "not enough space")):
            return "Not enough disk space on target drive"

        # 3. 404 / Page Not Found (strict HTTP 404 regex so video IDs like 'abc404xyz' never false-match!)
        if (
            re.search(r"\bhttp(?:\s+error)?\s+404\b", low)
            or "404 not found" in low
            or "page not found" in low
        ) and "format" not in low:
            return "Media not found (404) — check the link"

        # 4. Sign-in / Age / Bot verification (site-aware: YouTube vs Instagram/TikTok/X/etc.)
        has_auth_err = bool(re.search(r"\blogin\b", low)) or any(
            tok in low
            for tok in (
                "sign in",
                "sign-in",
                "log in",
                "age-restricted",
                "confirm your age",
                "not a bot",
                "failed to extract any player response",
                "cookies",
            )
        )
        if has_auth_err:
            if is_yt:
                return "Needs YouTube sign-in — click ⚙ → Sign in to YouTube"
            return "Login required for this site — select browser cookies in ⚙ Settings"

        if "requested format is not available" in low:
            return "Selected quality or audio track is unavailable — try Auto"
        if "private video" in low or "this video is private" in low:
            return "Private video (no access)"
        if re.search(r"\bdrm\b", low):
            return "DRM-protected stream (not supported)"
        if "429" in low or "too many requests" in low:
            return "Temporarily rate-limited (HTTP 429) — retry in a moment"
        if any(
            tok in low
            for tok in (
                "video unavailable",
                "video is unavailable",
                "this video is not available",
                "has been removed",
            )
        ):
            return "Video unavailable"
        if any(
            tok in low
            for tok in (
                "timed out",
                "connection",
                "urlopen",
                "getaddrinfo",
                "proxy",
                "ssl",
                "reset by peer",
                "network is unreachable",
            )
        ):
            return "Network/Proxy dropped — check VPN or click ↻ to resume"
        first_line = raw.splitlines()[0] if raw else "Download failed"
        return first_line.replace("ERROR:", "").strip()[:95]

    def _on_closing(self) -> None:
        self._closing = True
        self._taskbar.close()
        with self._queue_lock:
            controls = list(self._active_controls.values())
            threads = list(self._active_threads.values())
        for pause_ev, _cancel_ev in controls:
            pause_ev.set()
        for t in threads:
            t.join(timeout=2.8)
        self._store.mark_active_as_paused()
        save_settings(self._settings)
        logger.info("MediaDrop shutting down")
        shutdown_logging()


def set_windows_app_id(app_id: str = "MediaDrop.Desktop.App.1") -> None:
    """Assign a dedicated Windows AppUserModelID so the Taskbar shows MediaDrop's icon instead of pythonw.exe."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def get_win32_window_hwnd(window: webview.Window) -> int:
    try:
        native = getattr(window, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                return int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
        return int(ctypes.windll.user32.FindWindowW(None, window.title) or 0)
    except Exception:
        return 0


def is_windows_dark_theme() -> bool:
    """Return True if Windows AppsUseLightTheme is set to Dark (0)."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def _effective_is_dark(theme: str) -> bool:
    t = (theme or "light").strip().lower()
    if t == "dark":
        return True
    if t == "system":
        return is_windows_dark_theme()
    return False


def apply_win32_dark_titlebar(hwnd: int, is_dark: bool) -> None:
    """Sync native Windows 10/11 titlebar chrome with MediaDrop Light/Dark theme via DWM + Win10 immediate repaint."""
    if not hwnd:
        return
    try:
        val = ctypes.c_int(1 if is_dark else 0)
        dwmapi = ctypes.windll.dwmapi
        applied = False
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win11/Win10 20H1+ and legacy 1903+)
            res = dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
            if res == 0:
                applied = True
                break
        if applied:
            # Windows 10 DWM caches the non-client titlebar until an activation/frame redraw occurs!
            user32 = ctypes.windll.user32
            WM_NCACTIVATE = 0x0086
            SWP_NOSIZE = 0x0001
            SWP_NOMOVE = 0x0002
            SWP_NOZORDER = 0x0004
            SWP_NOACTIVATE = 0x0010
            SWP_FRAMECHANGED = 0x0020
            hwnd_ptr = ctypes.c_void_p(hwnd)
            user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetAncestor.restype = ctypes.c_void_p
            fg = user32.GetForegroundWindow()
            fg_root = user32.GetAncestor(ctypes.c_void_p(fg), 2) if fg else 0
            is_fg = (fg == hwnd) or (fg_root == hwnd)
            user32.SendMessageW(hwnd_ptr, WM_NCACTIVATE, ctypes.c_void_p(0), ctypes.c_void_p(0))
            if is_fg:
                user32.SendMessageW(hwnd_ptr, WM_NCACTIVATE, ctypes.c_void_p(1), ctypes.c_void_p(0))
            user32.SetWindowPos(
                hwnd_ptr,
                ctypes.c_void_p(0),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
    except Exception:
        pass


def apply_win32_window_icon(window: webview.Window, icon_path: Path) -> int:
    """Force BOTH small (titlebar) and big (taskbar / Alt+Tab) Win32 HICONs on the pywebview window."""
    hwnd = get_win32_window_hwnd(window)
    if not hwnd or not icon_path.is_file():
        return hwnd
    try:
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1

        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]

        ico_str = str(icon_path)
        h_small = user32.LoadImageW(0, ico_str, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        h_big = user32.LoadImageW(0, ico_str, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        if not h_big:
            h_big = user32.LoadImageW(0, ico_str, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        if h_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, h_small)
        if h_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, h_big)
    except Exception:
        pass
    return hwnd


def is_webview2_installed() -> bool:
    """Fast Windows Registry check for Microsoft Edge WebView2 Runtime."""
    try:
        import winreg

        guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        paths = [
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"),
        ]
        for root, subkey in paths:
            try:
                with winreg.OpenKey(root, subkey) as k:
                    pv, _ = winreg.QueryValueEx(k, "pv")
                    if pv and str(pv).strip() and str(pv).strip() != "0.0.0.0":
                        return True
            except OSError:
                continue
    except Exception:
        return True
    return False


_SINGLE_INSTANCE_MUTEX: Any = None


def acquire_single_instance_mutex() -> bool:
    """Ensure only one MediaDrop desktop instance runs at a time; focus existing window if already open."""
    global _SINGLE_INSTANCE_MUTEX
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, 0, "Local\\MediaDrop_SingleInstance_Mutex_v1")
        if not handle:
            return True
        err = kernel32.GetLastError()
        _SINGLE_INSTANCE_MUTEX = handle
        if err == 183:  # ERROR_ALREADY_EXISTS
            try:
                user32 = ctypes.windll.user32
                hwnd = user32.FindWindowW(None, "MediaDrop")
                if hwnd:
                    SW_RESTORE = 9
                    if user32.IsIconic(hwnd):
                        user32.ShowWindow(hwnd, SW_RESTORE)
                    else:
                        user32.ShowWindow(hwnd, 5)  # SW_SHOW
                    user32.SetForegroundWindow(hwnd)
            except Exception:
                pass
            return False
        return True
    except Exception:
        return True


def verify_windows_authenticode(path: str | Path) -> bool:
    """Verify a Windows executable has a valid Authenticode signature via WinVerifyTrust."""
    if os.name != "nt":
        return False
    target = Path(path)
    if not target.is_file():
        return False
    try:
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class WINTRUST_FILE_INFO(ctypes.Structure):
            _fields_ = [
                ("cbStruct", wintypes.DWORD),
                ("pcwszFilePath", wintypes.LPCWSTR),
                ("hFile", wintypes.HANDLE),
                ("pgKnownSubject", ctypes.c_void_p),
            ]

        class WINTRUST_DATA(ctypes.Structure):
            _fields_ = [
                ("cbStruct", wintypes.DWORD),
                ("pPolicyCallbackData", ctypes.c_void_p),
                ("pSIPClientData", ctypes.c_void_p),
                ("dwUIChoice", wintypes.DWORD),
                ("fdwRevocationChecks", wintypes.DWORD),
                ("dwUnionChoice", wintypes.DWORD),
                ("pFile", ctypes.POINTER(WINTRUST_FILE_INFO)),
                ("dwStateAction", wintypes.DWORD),
                ("hWVTStateData", wintypes.HANDLE),
                ("pwszURLReference", wintypes.LPCWSTR),
                ("dwProvFlags", wintypes.DWORD),
                ("dwUIContext", wintypes.DWORD),
                ("pSignatureSettings", ctypes.c_void_p),
            ]

        wintrust = ctypes.windll.wintrust
        wintrust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.c_void_p]
        wintrust.WinVerifyTrust.restype = ctypes.c_long

        guid = GUID(0x00AAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
        fi = WINTRUST_FILE_INFO(ctypes.sizeof(WINTRUST_FILE_INFO), str(target), None, None)
        wd = WINTRUST_DATA()
        wd.cbStruct = ctypes.sizeof(WINTRUST_DATA)
        wd.dwUIChoice = 2  # WTD_UI_NONE
        wd.fdwRevocationChecks = 0  # WTD_REVOKE_NONE
        wd.dwUnionChoice = 1  # WTD_CHOICE_FILE
        wd.pFile = ctypes.pointer(fi)
        wd.dwStateAction = 1  # WTD_STATEACTION_VERIFY
        try:
            res = int(wintrust.WinVerifyTrust(None, ctypes.byref(guid), ctypes.byref(wd)))
        finally:
            wd.dwStateAction = 2  # WTD_STATEACTION_CLOSE
            wintrust.WinVerifyTrust(None, ctypes.byref(guid), ctypes.byref(wd))
        return res == 0
    except Exception:
        return False


def ensure_webview2_runtime() -> bool:
    """Prompt user with a native Windows dialog to auto-install Edge WebView2 Runtime if missing on older Win10."""
    if is_webview2_installed():
        return True
    MB_YESNO = 0x04
    MB_ICONINFORMATION = 0x40
    IDYES = 6
    choice = ctypes.windll.user32.MessageBoxW(
        0,
        "MediaDrop needs Microsoft Edge WebView2 Runtime to run.\n\n"
        "Click Yes to download and install it automatically (~1.7 MB).",
        "MediaDrop — Missing Prerequisite",
        MB_YESNO | MB_ICONINFORMATION,
    )
    if choice != IDYES:
        return False
    import tempfile
    import webbrowser

    url = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
    tmp_dir = Path(tempfile.mkdtemp(prefix="mediadrop_wv2_"))
    setup_path = tmp_dir / "MicrosoftEdgeWebview2Setup.exe"
    try:
        cfg = load_settings()
        px = resolve_proxy(cfg.proxy_mode, cfg.custom_proxy)
        st_code, raw_exe = http_get_bytes(url, proxy=px, headers={"User-Agent": f"MediaDrop/{APP_VERSION}"}, timeout=25.0)
        if st_code >= 400 or not raw_exe:
            raise RuntimeError(f"HTTP {st_code}")
        setup_path.write_bytes(raw_exe)
        if not verify_windows_authenticode(setup_path):
            raise RuntimeError("WebView2 installer signature verification failed.")
        subprocess.run([str(setup_path)], check=False)
        return is_webview2_installed()
    except Exception:
        webbrowser.open("https://developer.microsoft.com/en-us/microsoft-edge/webview2/")
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    import sys

    # Internal child-process dispatch for YouTube Sign-In inside standalone MediaDrop.exe
    if len(sys.argv) >= 2 and sys.argv[1] == "--youtube-signin":
        from youtube_auth import main as yt_auth_main

        raise SystemExit(yt_auth_main(sys.argv[2:]))

    parser = argparse.ArgumentParser(description="MediaDrop Desktop Downloader")
    parser.add_argument("--allow-multi-instance", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if not args.allow_multi_instance and not acquire_single_instance_mutex():
        return

    setup_logging()
    install_exception_hooks()
    try:
        migrate_legacy_cookies()
        cleanup_stale_webview_profiles()
    except Exception as exc:
        logger.warning("Startup auth cleanup warning: %s", exc)
    logger.info(
        "MediaDrop v%s starting (frozen=%s, python=%s)",
        APP_VERSION,
        IS_FROZEN,
        sys.version.split()[0],
    )

    set_windows_app_id()
    if not ensure_webview2_runtime():
        return

    controller = MediaDropController()
    bg_color = "#111113" if _effective_is_dark(controller._settings.theme) else "#FFFFFF"

    window = webview.create_window(
        title="MediaDrop",
        html=assemble_ui_html(),
        js_api=controller,
        width=1060,
        height=660,
        min_size=(640, 480),
        background_color=bg_color,
        text_select=False,
    )
    controller._bind_window(window)

    def after_start() -> None:
        # Apply crisp Win32 big + small icons and bind Windows Taskbar progress bar (ITaskbarList3)
        for delay in (0.15, 0.6):
            time.sleep(delay)
            hwnd = apply_win32_window_icon(window, ICON_PATH)
            if hwnd:
                controller._attach_taskbar(hwnd)

    MAIN_WEBVIEW_STORAGE.mkdir(parents=True, exist_ok=True)
    webview.start(
        func=after_start,
        gui="edgechromium",
        private_mode=False,
        storage_path=str(MAIN_WEBVIEW_STORAGE),
        icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
    )


if __name__ == "__main__":
    main()
