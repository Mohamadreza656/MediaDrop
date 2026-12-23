"""MediaDrop Pro — Native 60fps Edge WebView2 desktop host & async Turbo download controller."""

from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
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
    build_cookie_options,
    build_ydl_options,
    check_aria2c,
    check_duplicate_status,
    check_ffmpeg,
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
    update_ytdlp,
)
from history_store import DownloadItem, HistoryStore
from proxy_helper import ResolvedProxy, detect_local_v2ray_proxy, resolve_proxy
from settings import APP_DIR, APP_VERSION, BUNDLE_DIR, CACHE_DIR, GITHUB_REPO, AppSettings, load_settings, save_settings
from subtitle_helper import (
    SubtitleCancelled,
    burn_hard_subtitle,
    download_subtitles_for_url,
    embed_soft_subtitles,
)
from taskbar_progress import TaskbarProgress, compute_taskbar_progress
from youtube_auth import is_signed_in, launch_signin_process, sign_out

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


def send_to_recycle_bin(path: str) -> bool:
    """Safely move a file to Windows Recycle Bin via SHFileOperationW (recoverable instead of permanent delete)."""
    if not path or not os.path.exists(path):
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

        norm = os.path.normpath(path) + "\0\0"
        op = SHFILEOPSTRUCTW(
            hwnd=None,
            wFunc=FO_DELETE,
            pFrom=norm,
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


class MediaDropController:
    """Python backend exposed to the 60fps WebView2 frontend via pywebview js_api."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._settings: AppSettings = load_settings()
        self._store: HistoryStore = HistoryStore()

        self._ffmpeg_ok, self._ffmpeg_ver = check_ffmpeg()
        self._aria2_ok, self._aria2_ver = check_aria2c()
        self._ytdlp_ver = get_ytdlp_version()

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

    def _bind_window(self, window: webview.Window) -> None:
        self._window = window
        window.events.closing += self._on_closing
        window.events.loaded += self._on_loaded

    def _attach_taskbar(self, hwnd: int) -> None:
        if hwnd:
            self._hwnd = hwnd
            apply_win32_dark_titlebar(hwnd, self._settings.theme == "dark")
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
        cached = self._thumb_cache.get(thumb_path)
        if cached is not None:
            return cached
        try:
            raw = Path(thumb_path).read_bytes()
            uri = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
            if len(self._thumb_cache) > 250:
                self._thumb_cache.clear()
            self._thumb_cache[thumb_path] = uri
            return uri
        except Exception:
            return ""

    def _serialize_item(self, item: DownloadItem) -> dict[str, Any]:
        d = item.to_dict()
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
            "ytdlp_ver": self._ytdlp_ver,
            "signed_in": is_signed_in(),
            "disk_free": f"{format_bytes(free_b)} free" if free_b > 0 else "",
            "disk_free_bytes": free_b,
            "proxy_active": px.active,
            "proxy_label": px.label,
            "proxy_url": px.ytdlp_proxy,
        }

    def _push_full_state(self) -> None:
        self._sync_taskbar_progress()
        if self._closing or not self._window:
            return
        snap = self.get_initial_state()
        js = f"window.__onBackendState && window.__onBackendState({json.dumps(snap, ensure_ascii=True)});"
        self._eval_js_safe(js)

    def _push_item_patch(self, item_id: str, include_engine: bool = False) -> None:
        self._sync_taskbar_progress()
        if self._closing or not self._window:
            return
        item = self._store.get(item_id)
        if not item:
            self._push_full_state()
            return
        it_json = json.dumps(self._serialize_item(item), ensure_ascii=True)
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

        if keep_original:
            tag = "Hard-sub" if sub_mode == "hard" else "Soft-sub"
            candidate = src_path.with_name(f"{src_path.stem} [{tag}]{src_path.suffix}")
            counter = 2
            while candidate.exists():
                candidate = src_path.with_name(f"{src_path.stem} [{tag} {counter}]{src_path.suffix}")
                counter += 1
            target_out = candidate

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
                status="downloading",
                progress=0.0,
                status_detail="Preparing subtitle...",
            )
            self._store.add(work_item)
            work_id = work_item.id
            self._push_full_state()
        else:
            if src_item.id in self._active_controls:
                return {"ok": False, "error": "This item is currently busy."}
            target_out = src_path
            work_item = src_item
            work_id = src_item.id
            work_item.status = "downloading"
            work_item.progress = 0.0
            work_item.speed_bps = 0.0
            work_item.eta = None
            work_item.error_message = ""
            work_item.status_detail = "Preparing subtitle..."
            self._store.save()
            self._push_item_patch(work_id)

        pause_ev = threading.Event()
        cancel_ev = threading.Event()
        self._active_controls[work_id] = (pause_ev, cancel_ev)

        def _worker() -> None:
            import tempfile as _tf

            temp_dl_dir = Path(_tf.mkdtemp(prefix="md_attach_sub_"))
            try:
                tracks: list[tuple[str, Path]] = []
                if sub_source == "local":
                    tracks = [("und", Path(sub_file))]
                else:
                    work_item.status_detail = "Downloading subtitle..."
                    self._push_item_patch(work_id)
                    req_langs = [l.strip() for l in sub_langs.split(",") if l.strip()]
                    live_px = self._current_proxy()
                    cookie_opts = build_cookie_options(self._settings.cookies_source, self._settings.cookies_file)
                    tracks = download_subtitles_for_url(
                        url=src_item.url,
                        langs=req_langs,
                        dest_dir=temp_dl_dir,
                        ffmpeg_exe=ffmpeg_exe,
                        cookies_opts=cookie_opts,
                        proxy=live_px,
                        force_ipv4=self._settings.force_ipv4,
                    )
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
                        cancel_event=cancel_ev,
                    )
                else:
                    def _on_prog(pct: float, detail: str) -> None:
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
                        duration_hint=float(src_item.duration or 0.0),
                        cancel_event=cancel_ev,
                        on_progress=_on_prog,
                    )

                work_item.status = "completed"
                work_item.progress = 100.0
                work_item.speed_bps = 0.0
                work_item.eta = None
                work_item.subtitles = True
                work_item.subtitle_mode = sub_mode
                work_item.subtitle_langs = sub_langs if sub_source == "video" else Path(sub_file).stem[:24]
                work_item.output_path = str(target_out)
                work_item.status_detail = "Completed"
                if target_out.is_file():
                    try:
                        work_item.total_bytes = target_out.stat().st_size
                    except Exception:
                        pass
                self._store.save()
            except SubtitleCancelled:
                if keep_original:
                    self._store.remove(work_id)
                    if target_out.is_file():
                        target_out.unlink(missing_ok=True)
                else:
                    work_item.status = "completed"
                    work_item.progress = 100.0
                    work_item.status_detail = "Completed"
                    self._store.save()
            except Exception as exc:
                if keep_original:
                    work_item.status = "failed"
                    work_item.error_message = str(exc)[:110]
                    work_item.status_detail = work_item.error_message
                    self._store.save()
                else:
                    work_item.status = "completed"
                    work_item.progress = 100.0
                    work_item.error_message = str(exc)[:110]
                    work_item.status_detail = "Completed"
                    self._store.save()
            finally:
                shutil.rmtree(temp_dl_dir, ignore_errors=True)
                self._active_controls.pop(work_id, None)
                self._active_threads.pop(work_id, None)
                if not self._closing:
                    self._push_full_state()

        t = threading.Thread(target=_worker, daemon=True)
        self._active_threads[work_id] = t
        t.start()
        return {"ok": True, "id": work_id}

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        patch = patch or {}
        for k, v in patch.items():
            if hasattr(self._settings, k):
                setattr(self._settings, k, v)
        self._settings.__post_init__()
        save_settings(self._settings)

        # Sync native Windows titlebar dark/light chrome instantaneously (<1ms)
        if "theme" in patch and self._hwnd:
            apply_win32_dark_titlebar(self._hwnd, self._settings.theme == "dark")

        # Fast-path for pure visual toggles: avoid spawning ffmpeg/aria2 subprocesses or interrupting the 60fps theme transition!
        fast_ui_keys = {"theme", "language", "speed_unit", "turbo_mode", "slow_mode"}
        if patch and set(patch.keys()).issubset(fast_ui_keys):
            if set(patch.keys()) == {"theme"}:
                return {"ok": True}
            self._push_full_state()
            return {"ok": True}

        if any(k in patch for k in ("proxy_mode", "custom_proxy", "cookies_source", "cookies_file")):
            self._preview_cache.clear()
            clear_turbo_stream_cache()
        self._ffmpeg_ok, self._ffmpeg_ver = check_ffmpeg()
        self._aria2_ok, self._aria2_ver = check_aria2c()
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
        )
        dup["entries"] = ent_list
        return dup

    def quick_preview_url(
        self,
        url: str,
        save_dir: str = "",
        target_ext: str = "",
    ) -> dict[str, Any]:
        """Instant (<1ms) cache check before full preview."""
        clean_url = (url or "").strip()
        folder = (save_dir or "").strip() or self._settings.download_dir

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
    ) -> dict[str, Any]:
        clean_url = (url or "").strip()
        px = self._current_proxy()
        folder = (save_dir or "").strip() or self._settings.download_dir

        cache_key = (clean_url, want_playlist)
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
            )
            return res

        # Start fetching lightweight YouTube thumbnail IN PARALLEL with metadata/subtitles/qualities (~0ms added latency!)
        thumb_key = f"preview_{abs(hash(clean_url)) % 100000}"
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
            if len(self._preview_cache) > 25:
                self._preview_cache.clear()
            self._preview_cache[cache_key] = (time.monotonic(), payload)
            return payload
        except Exception as exc:
            msg = str(exc).splitlines()[0] if str(exc) else "Could not read link"
            low = msg.lower()
            needs_signin = any(
                tok in low
                for tok in (
                    "not a bot",
                    "sign in",
                    "sign-in",
                    "confirm you",
                    "login",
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
            self._preview_cache.clear()
            clear_turbo_stream_cache()
        self._push_full_state()
        return {"ok": ok, "message": msg}

    def youtube_signout(self) -> dict[str, Any]:
        sign_out()
        self._preview_cache.clear()
        clear_turbo_stream_cache()
        if self._settings.cookies_source == "youtube_signin":
            self._settings.cookies_source = "none"
            save_settings(self._settings)
        self._push_full_state()
        return {"ok": True}

    def run_ytdlp_update(self) -> dict[str, Any]:
        px = self._current_proxy()
        ok, msg = update_ytdlp(proxy_url=px.aria2_proxy if px.active else "")
        self._ytdlp_ver = get_ytdlp_version()
        self._push_full_state()
        return {"ok": ok, "message": msg}

    def install_ffmpeg(self) -> dict[str, Any]:
        """Download and install official FFmpeg Essentials (ffmpeg.exe + ffprobe.exe) into APP_DIR/bin with live progress."""
        if self._ffmpeg_installing:
            return {"ok": False, "error": "Installation already in progress."}
        self._ffmpeg_installing = True

        def _push_status(st: str, pct: float = 0.0, detail: str = "") -> None:
            payload = {"state": st, "percent": round(pct, 1), "detail": detail}
            self._eval_js_safe(
                f"window.__onFfmpegInstall && window.__onFfmpegInstall({json.dumps(payload, ensure_ascii=True)});"
            )

        def _worker() -> None:
            import hashlib
            import tempfile
            import urllib.request
            import zipfile

            zip_url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
            sha_url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256"
            tmp_zip = Path(tempfile.gettempdir()) / f"mediadrop_ffmpeg_{os.getpid()}.zip"
            try:
                _push_status("downloading", 0.0, "Connecting to ffmpeg builds...")
                px = self._current_proxy()
                handlers: list[Any] = []
                if px.active and px.aria2_proxy:
                    handlers.append(urllib.request.ProxyHandler({"http": px.aria2_proxy, "https": px.aria2_proxy}))
                else:
                    handlers.append(urllib.request.ProxyHandler({}))
                opener = urllib.request.build_opener(*handlers)

                # Fetch official SHA256 checksum before downloading so we verify integrity prior to extraction
                expected_sha = ""
                try:
                    sha_req = urllib.request.Request(sha_url, headers={"User-Agent": f"MediaDrop/{APP_VERSION}"})
                    with opener.open(sha_req, timeout=15) as sha_resp:
                        raw_sha = sha_resp.read().decode("utf-8", errors="ignore").strip().split()
                        if raw_sha and len(raw_sha[0]) == 64:
                            expected_sha = raw_sha[0].lower()
                except Exception:
                    expected_sha = ""

                req = urllib.request.Request(zip_url, headers={"User-Agent": f"MediaDrop/{APP_VERSION}"})
                hasher = hashlib.sha256()

                with opener.open(req, timeout=30) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    done = 0
                    last_emit = 0.0
                    with tmp_zip.open("wb") as out_f:
                        while True:
                            if self._closing:
                                return
                            chunk = resp.read(131072)
                            if not chunk:
                                break
                            out_f.write(chunk)
                            hasher.update(chunk)
                            done += len(chunk)
                            now = time.monotonic()
                            if now - last_emit >= 0.15 or (total > 0 and done >= total):
                                last_emit = now
                                pct = (done / total * 100.0) if total > 0 else 0.0
                                detail = (
                                    f"{format_bytes(done)} / {format_bytes(total)}"
                                    if total > 0
                                    else format_bytes(done)
                                )
                                _push_status("downloading", pct, detail)

                if not expected_sha:
                    raise RuntimeError("Could not fetch official SHA256 checksum to verify FFmpeg download.")
                actual_sha = hasher.hexdigest().lower()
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
            except Exception as exc:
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

    def open_external_url(self, url: str) -> None:
        clean = (url or "").strip()
        if clean.startswith(("http://", "https://")):
            try:
                import webbrowser

                webbrowser.open(clean)
            except Exception:
                pass

    def check_app_updates(self) -> dict[str, Any]:
        """Check GitHub Releases for a newer MediaDrop version (proxy-aware)."""
        import urllib.error
        import urllib.request

        api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        px = self._current_proxy()
        handlers: list[Any] = []
        if px.active and px.aria2_proxy:
            handlers.append(urllib.request.ProxyHandler({"http": px.aria2_proxy, "https": px.aria2_proxy}))
        elif px.mode == "direct":
            handlers.append(urllib.request.ProxyHandler({}))
        opener = urllib.request.build_opener(*handlers)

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
            req = urllib.request.Request(
                api_url,
                headers={"User-Agent": f"MediaDrop/{APP_VERSION}", "Accept": "application/vnd.github+json"},
            )
            with opener.open(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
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
        except urllib.error.HTTPError as he:
            if he.code == 404:
                return {
                    "ok": True,
                    "has_update": False,
                    "no_release": True,
                    "current": f"v{APP_VERSION}",
                    "url": f"https://github.com/{GITHUB_REPO}/releases",
                }
            return {"ok": False, "error": f"GitHub HTTP {he.code}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:110]}

    def start_download(self, payload: dict[str, Any]) -> dict[str, Any]:
        mode = str(payload.get("mode") or "video").lower()
        if mode not in ("video", "audio", "subtitles"):
            mode = "video"
        default_fmt = "srt" if mode == "subtitles" else ("mp3" if mode == "audio" else "mp4")
        default_qual = "SUBS" if mode == "subtitles" else ("320k" if mode == "audio" else "1080p")
        fmt = str(payload.get("format") or default_fmt).lower()
        qual = str(payload.get("quality") or default_qual)
        save_dir = str(payload.get("save_dir") or "").strip() or self._settings.download_dir
        is_playlist = bool(payload.get("is_playlist"))
        force_overwrite = bool(payload.get("force_overwrite", False))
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
        url = str(payload["url"]).strip()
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
            title=str(fetched.get("title") or url),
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

    def pause_item(self, item_id: str) -> None:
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
            self._push_item_patch(item_id)
        elif item.status == "queued":
            item.status = "paused"
            item.status_detail = "Paused — ready to resume"
            self._store.save()
            self._push_item_patch(item_id)

    def resume_item(self, item_id: str) -> None:
        item = self._store.get(item_id)
        if not item:
            return
        # If the previous pause worker is still finishing its ~50ms aria2 shutdown, wait briefly before restarting
        old_thread = self._active_threads.get(item_id)
        if old_thread is not None and old_thread.is_alive():
            old_thread.join(timeout=1.5)
        if item.status in ("paused", "failed"):
            item.status = "queued"
            item.error_message = ""
            item.status_detail = "Resuming..."
            self._store.save()
            self._push_item_patch(item_id)
            self._kick_queue()

    def resume_all(self) -> None:
        changed = False
        for item in self._store.all():
            if item.status == "paused":
                item.status = "queued"
                item.status_detail = "Resuming..."
                changed = True
        if changed:
            self._store.save()
            self._push_full_state()
            self._kick_queue()

    def remove_item(self, item_id: str, delete_disk_file: bool = False) -> None:
        ctrl = self._active_controls.get(item_id)
        if ctrl:
            _pause_ev, cancel_ev = ctrl
            cancel_ev.set()
        item = self._store.get(item_id)
        if item:
            # Clean any Aria2 temp part files if user explicitly removes item from queue
            if item.video_id and item.save_dir:
                parts_dir = Path(item.save_dir) / ".mediadrop_parts"
                if parts_dir.is_dir():
                    for cand in parts_dir.glob(f"*{item.video_id[:16]}*"):
                        try:
                            cand.unlink()
                        except Exception:
                            pass
            if delete_disk_file and item.output_path:
                try:
                    if os.path.isfile(item.output_path):
                        if not send_to_recycle_bin(item.output_path):
                            os.remove(item.output_path)
                    part_file = item.output_path + ".part"
                    if os.path.isfile(part_file):
                        os.remove(part_file)
                except Exception:
                    pass
        self._store.remove(item_id)
        self._push_full_state()

    def clear_completed(self) -> None:
        completed_ids = [it.id for it in self._store.all() if it.status == "completed"]
        for cid in completed_ids:
            self._store.remove(cid)
        self._push_full_state()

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
        if len(self._active_controls) >= self._settings.max_concurrent:
            return
        queued = [it for it in reversed(self._store.all()) if it.status == "queued"]
        for item in queued:
            if len(self._active_controls) >= self._settings.max_concurrent:
                break
            self._start_worker(item.id)

    def _start_worker(self, item_id: str) -> None:
        if item_id in self._active_controls:
            return
        item = self._store.get(item_id)
        if not item:
            return

        pause_event = threading.Event()
        cancel_event = threading.Event()
        self._active_controls[item_id] = (pause_event, cancel_event)

        px = self._current_proxy()
        item.status = "downloading"
        item.error_message = ""
        item.warning_note = ""
        item.status_detail = f"Connecting ({px.label})..." if px.active else "Connecting..."
        self._store.save()
        self._push_item_patch(item_id, include_engine=True)

        if item.thumbnail_url and not item.thumbnail_path:
            self._cache_thumb_in_background(item, item.thumbnail_url, px)

        def worker() -> None:
            try:
                live_px = self._current_proxy()
                selected_total = count_playlist_items_spec(item.playlist_items) if item.is_playlist else 0

                is_resuming = (item.downloaded_bytes > 0) or (item.progress > 0.1)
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
                )

                def on_progress(data: dict[str, Any]) -> None:
                    if pause_event.is_set() or cancel_event.is_set():
                        return
                    ev = data.get("event")
                    if ev == "meta":
                        if data.get("title") and (item.title == item.url or item.title == "Fetching info..."):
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
                item.status_detail = item.warning_note or "Completed"
                if final_path:
                    item.output_path = final_path
                    if os.path.isfile(final_path):
                        try:
                            item.total_bytes = os.path.getsize(final_path)
                        except Exception:
                            pass
                self._store.save()

            except DownloadPaused:
                # Only mark paused if user hasn't already clicked Resume again
                if self._active_controls.get(item_id) == (pause_event, cancel_event):
                    item.status = "paused"
                    item.speed_bps = 0.0
                    item.eta = None
                    item.status_detail = "Paused — ready to resume"
                    self._store.save()

            except DownloadCancelled:
                pass

            except Exception as exc:
                friendly = self._friendly_error(str(exc).strip())
                item.status = "failed"
                item.speed_bps = 0.0
                item.eta = None
                item.error_message = friendly
                item.status_detail = friendly
                self._store.save()

            finally:
                if self._active_controls.get(item_id) == (pause_event, cancel_event):
                    self._active_controls.pop(item_id, None)
                    self._active_threads.pop(item_id, None)
                if not self._closing:
                    self._push_item_patch(item_id, include_engine=True)
                    self._kick_queue()

        t = threading.Thread(target=worker, daemon=True)
        self._active_threads[item_id] = t
        t.start()

    def _cache_thumb_in_background(self, item: DownloadItem, url: str, proxy: ResolvedProxy) -> None:
        def grab() -> None:
            path = download_thumbnail(url, item.id, proxy=proxy)
            if path and not self._closing:
                item.thumbnail_path = path
                self._store.save()
                self._push_item_patch(item.id)

        threading.Thread(target=grab, daemon=True).start()

    def _friendly_error(self, raw: str) -> str:
        low = raw.lower()
        if any(
            tok in low
            for tok in (
                "sign in",
                "sign-in",
                "login",
                "age-restricted",
                "confirm your age",
                "not a bot",
                "failed to extract any player response",
            )
        ):
            return "Needs YouTube sign-in — click ⚙ → Sign in to YouTube"
        if "requested format is not available" in low:
            return "Selected quality or audio track is unavailable — try Auto"
        if "private video" in low:
            return "Private video (no access)"
        if "drm" in low:
            return "DRM-protected stream (not supported)"
        if "429" in low or "too many requests" in low:
            return "YouTube temporarily rate-limited subtitles (429) — retry in a moment"
        if "unavailable" in low:
            return "Video unavailable"
        if any(tok in low for tok in ("timed out", "connection", "urlopen", "getaddrinfo", "proxy")):
            return "Network/Proxy dropped — check VPN or click ↻ to resume"
        first_line = raw.splitlines()[0] if raw else "Download failed"
        return first_line.replace("ERROR:", "").strip()[:95]

    def _on_closing(self) -> None:
        self._closing = True
        self._taskbar.close()
        for pause_ev, _cancel_ev in list(self._active_controls.values()):
            pause_ev.set()
        for t in list(self._active_threads.values()):
            t.join(timeout=2.8)
        self._store.mark_active_as_paused()
        save_settings(self._settings)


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
    import urllib.request
    import webbrowser

    url = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
    setup_path = Path(tempfile.gettempdir()) / "MicrosoftEdgeWebview2Setup.exe"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"MediaDrop/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            setup_path.write_bytes(resp.read())
        subprocess.run([str(setup_path)], check=False)
        try:
            setup_path.unlink(missing_ok=True)
        except Exception:
            pass
        return is_webview2_installed()
    except Exception:
        webbrowser.open("https://developer.microsoft.com/en-us/microsoft-edge/webview2/")
        return False


def main() -> None:
    import sys

    # Internal child-process dispatch for YouTube Sign-In inside standalone MediaDrop.exe
    if len(sys.argv) >= 2 and sys.argv[1] == "--youtube-signin":
        from youtube_auth import main as yt_auth_main

        raise SystemExit(yt_auth_main(sys.argv[2:]))

    set_windows_app_id()
    if not ensure_webview2_runtime():
        return
    parser = argparse.ArgumentParser(description="MediaDrop Desktop Downloader")
    parser.add_argument("--smoke-screenshot", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    controller = MediaDropController()
    bg_color = "#111113" if controller._settings.theme == "dark" else "#FFFFFF"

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
        if not args.smoke_screenshot:
            return
        time.sleep(1.6)
        try:
            from PIL import ImageGrab

            shot = ImageGrab.grab()
            shot.save(args.smoke_screenshot)
        except Exception:
            pass
        window.destroy()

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
