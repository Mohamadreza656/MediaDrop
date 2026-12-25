"""Automated unit & concurrency regression tests for MediaDrop core engine and controller."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import yt_dlp

import app as app_mod
import downloader
import proxy_helper
from history_store import DownloadItem, HistoryStore
from settings import AppSettings, load_settings, save_settings


class TestMediaDropCore(unittest.TestCase):
    def _select_formats(self, formats: list[dict], opts: dict) -> list[dict]:
        ydl_opts = {"quiet": True, "format": opts["format"]}
        if "format_sort" in opts:
            ydl_opts["format_sort"] = opts["format_sort"]
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            res = ydl.process_ie_result({"id": "vid123", "title": "Test", "formats": [dict(x) for x in formats]}, download=False)
            return list(res.get("requested_formats") or [res])

    def test_4k_webm_and_vertical_shorts_format_selection(self) -> None:
        landscape_4k = [
            {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "protocol": "https", "url": "https://e/140"},
            {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus", "abr": 160, "protocol": "https", "url": "https://e/251"},
            {"format_id": "136", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "width": 1280, "height": 720, "tbr": 1500, "protocol": "https", "url": "https://e/136"},
            {"format_id": "137", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "width": 1920, "height": 1080, "tbr": 3500, "protocol": "https", "url": "https://e/137"},
            {"format_id": "248", "ext": "webm", "vcodec": "vp9", "acodec": "none", "width": 1920, "height": 1080, "tbr": 3300, "protocol": "https", "url": "https://e/248"},
            {"format_id": "313", "ext": "webm", "vcodec": "vp9", "acodec": "none", "width": 3840, "height": 2160, "tbr": 18000, "protocol": "https", "url": "https://e/313"},
        ]
        portrait_short = [
            {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "protocol": "https", "url": "https://e/140"},
            {"format_id": "135", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "width": 480, "height": 854, "tbr": 900, "protocol": "https", "url": "https://e/135"},
            {"format_id": "136", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "width": 720, "height": 1280, "tbr": 1800, "protocol": "https", "url": "https://e/136"},
            {"format_id": "137", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "width": 1080, "height": 1920, "tbr": 4000, "protocol": "https", "url": "https://e/137"},
        ]

        with tempfile.TemporaryDirectory() as td:
            # 1. 4K MP4 request must pick 2160p WebM video (NOT downgrade to 1080p MP4!)
            opts_4k = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="2160p (4K)")
            picked_4k = self._select_formats(landscape_4k, opts_4k)
            self.assertEqual(picked_4k[0]["height"], 2160)
            self.assertEqual(picked_4k[1]["ext"], "m4a")

            # 2. 1080p MP4 request prefers native MP4 when 1080p MP4 exists
            opts_1080 = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="1080p")
            picked_1080 = self._select_formats(landscape_4k, opts_1080)
            self.assertEqual(picked_1080[0]["format_id"], "137")
            self.assertEqual(picked_1080[0]["ext"], "mp4")

            # 3. 720p request strictly caps at 720p
            opts_720 = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="720p")
            picked_720 = self._select_formats(landscape_4k, opts_720)
            self.assertEqual(picked_720[0]["height"], 720)

            # 4. Vertical 1080x1920 Short picks true 1080x1920 (NOT 480x854!)
            picked_short_1080 = self._select_formats(portrait_short, opts_1080)
            self.assertEqual((picked_short_1080[0]["width"], picked_short_1080[0]["height"]), (1080, 1920))

            picked_short_720 = self._select_formats(portrait_short, opts_720)
            self.assertEqual((picked_short_720[0]["width"], picked_short_720[0]["height"]), (720, 1280))

    def test_filename_disambiguation_and_quality_aware_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            opts_480 = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="480p")
            opts_1080 = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="1080p")

            with yt_dlp.YoutubeDL({"outtmpl": opts_480["outtmpl"], "windowsfilenames": True}) as ydl480:
                f_a_480 = Path(ydl480.prepare_filename({"id": "AAA11111111", "title": "Same Title", "ext": "mp4"}))
            with yt_dlp.YoutubeDL({"outtmpl": opts_1080["outtmpl"], "windowsfilenames": True}) as ydl1080:
                f_a_1080 = Path(ydl1080.prepare_filename({"id": "AAA11111111", "title": "Same Title", "ext": "mp4"}))
                f_b_1080 = Path(ydl1080.prepare_filename({"id": "BBB22222222", "title": "Same Title", "ext": "mp4"}))

            # Same title + different IDs OR different qualities never collide!
            self.assertNotEqual(f_a_480, f_a_1080)
            self.assertNotEqual(f_a_1080, f_b_1080)

            # Simulate completed 480p file on disk
            f_a_480.write_bytes(b"video480")
            hist = [
                DownloadItem(
                    url="https://www.youtube.com/watch?v=AAA11111111",
                    title="Same Title",
                    video_id="AAA11111111",
                    mode="video",
                    format="mp4",
                    quality="480p",
                    status="completed",
                    output_path=str(f_a_480),
                )
            ]
            dup_480 = downloader.check_duplicate_status(
                url="https://www.youtube.com/watch?v=AAA11111111",
                title="Same Title",
                video_id="AAA11111111",
                is_playlist=False,
                entries=[],
                save_dir=td,
                history_items=hist,
                target_ext="mp4",
                quality="480p",
            )
            dup_1080 = downloader.check_duplicate_status(
                url="https://www.youtube.com/watch?v=AAA11111111",
                title="Same Title",
                video_id="AAA11111111",
                is_playlist=False,
                entries=[],
                save_dir=td,
                history_items=hist,
                target_ext="mp4",
                quality="1080p",
            )
            self.assertTrue(dup_480["is_duplicate"])
            self.assertFalse(dup_1080["is_duplicate"])

            # Non-overwriting next_noncolliding_path + resume_target_path locking
            second_copy = downloader.next_noncolliding_path(f_a_480)
            self.assertTrue(second_copy.name.endswith(" (2).mp4"))
            resume_opts = downloader.build_ydl_options(
                save_dir=td,
                mode="video",
                fmt="mp4",
                quality="480p",
                is_resuming=True,
                resume_target_path=str(second_copy),
            )
            self.assertIn(" (2).%(ext)s", resume_opts["outtmpl"])

            # Reserved Windows device names
            self.assertEqual(downloader.sanitize_windows_title("CON"), "_CON")
            self.assertEqual(downloader.sanitize_windows_title("nul.srt"), "_nul.srt")

    def test_proxy_credentials_and_socks5_routing(self) -> None:
        px_http = proxy_helper.resolve_proxy("custom", "http://alice:p%40ssword@proxy.example.com:8080")
        self.assertTrue(px_http.active)
        self.assertEqual(px_http.ytdlp_proxy, "http://alice:p%40ssword@proxy.example.com:8080")
        self.assertEqual(px_http.aria2_proxy, "http://alice:p%40ssword@proxy.example.com:8080")
        # Password must NEVER appear in the UI label
        self.assertEqual(px_http.label, "proxy.example.com:8080")
        self.assertNotIn("p%40ssword", px_http.label)

        px_socks = proxy_helper.resolve_proxy("custom", "socks5://bob:sec123@198.51.100.20:1080")
        self.assertTrue(px_socks.active)
        self.assertTrue(px_socks.is_socks_only)
        self.assertEqual(px_socks.ytdlp_proxy, "socks5h://bob:sec123@198.51.100.20:1080")
        self.assertEqual(px_socks.label, "198.51.100.20:1080")
        curl_map = proxy_helper._curl_proxies_for(px_socks)
        self.assertEqual(curl_map, {"http": "socks5h://bob:sec123@198.51.100.20:1080", "https": "socks5h://bob:sec123@198.51.100.20:1080"})

    def test_friendly_error_accuracy(self) -> None:
        ctrl = object.__new__(app_mod.MediaDropController)
        # HTTP 503 must NOT say "Video unavailable"
        self.assertIn("HTTP 5xx", ctrl._friendly_error("ERROR: HTTP Error 503: Service Unavailable", url="https://www.youtube.com/watch?v=abc"))
        # Instagram login must NOT say "Sign in to YouTube"
        ig_msg = ctrl._friendly_error("ERROR: [Instagram] login required", url="https://www.instagram.com/reel/xyz/", extractor="instagram")
        self.assertIn("browser cookies", ig_msg)
        self.assertNotIn("YouTube", ig_msg)
        # YouTube age/bot check MUST say "Needs YouTube sign-in"
        yt_msg = ctrl._friendly_error("ERROR: Sign in to confirm your age", url="https://www.youtube.com/watch?v=abc", extractor="youtube")
        self.assertIn("YouTube sign-in", yt_msg)
        # "Page not found" and "storage" must NOT trigger false-positive "age" substring
        self.assertIn("404", ctrl._friendly_error("ERROR: HTTP Error 404: Page not found", url="https://example.com/v.mp4"))
        self.assertIn("disk space", ctrl._friendly_error("OSError: No space left on storage device", url="https://www.youtube.com/watch?v=abc").lower())

    def test_queue_lock_and_slow_pause_resume_race(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path / "dl"), max_concurrent=2)
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "test"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "test"
            ctrl._js_ok, ctrl._js_ver = True, "test"
            ctrl._ytdlp_ver = "test"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._last_save_ts = {}
            ctrl._thumb_cache = {}
            ctrl._preview_cache = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()
            ctrl._hwnd = 0

            calls = {"count": 0, "concurrent_same": 0, "max_concurrent_same": 0}
            lock = threading.Lock()

            def fake_download_media(url: str, ydl_opts: dict, pause_event: threading.Event, cancel_event: threading.Event, on_progress) -> str:
                with lock:
                    calls["count"] += 1
                    attempt = calls["count"]
                    calls["concurrent_same"] += 1
                    calls["max_concurrent_same"] = max(calls["max_concurrent_same"], calls["concurrent_same"])
                try:
                    if attempt == 1:
                        # Wait until paused, then intentionally stall 2.0s (> 1.5s resume join timeout!)
                        pause_event.wait(timeout=3.0)
                        time.sleep(2.0)
                        raise downloader.DownloadPaused("Paused slowly")
                    out_file = td_path / "dl" / "done.mp4"
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_bytes(b"ok")
                    return str(out_file)
                finally:
                    with lock:
                        calls["concurrent_same"] -= 1

            with mock.patch.object(app_mod, "download_media", side_effect=fake_download_media), \
                 mock.patch.object(app_mod, "save_settings"):
                res = ctrl.start_download({"url": "https://example.com/video1.mp4", "mode": "video", "format": "mp4", "quality": "720p"})
                item_id = res["id"]
                time.sleep(0.15)
                ctrl.pause_item(item_id)
                # Resume immediately while worker #1 will still be unwinding for ~2.0s (>1.5s timeout!)
                t0 = time.monotonic()
                ctrl.resume_item(item_id)
                elapsed_resume = time.monotonic() - t0
                self.assertGreaterEqual(elapsed_resume, 1.4)

                # Wait for worker #1 to exit and worker #2 to automatically kick off and finish
                deadline = time.monotonic() + 4.0
                while time.monotonic() < deadline:
                    it = ctrl._store.get(item_id)
                    if it and it.status == "completed":
                        break
                    time.sleep(0.05)

                final_it = ctrl._store.get(item_id)
                self.assertIsNotNone(final_it)
                assert final_it is not None
                self.assertEqual(final_it.status, "completed")
                self.assertEqual(calls["max_concurrent_same"], 1)
                self.assertEqual(calls["count"], 2)

    def test_recycle_bin_failure_never_permanently_deletes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            precious = td_path / "precious_video.mp4"
            precious.write_bytes(b"important-user-data")

            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path))
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()

            item = DownloadItem(url="https://example.com/v.mp4", title="Precious", status="completed", output_path=str(precious), save_dir=str(td_path))
            ctrl._store.add(item)

            with mock.patch.object(app_mod, "send_to_recycle_bin_many", return_value=False):
                res = ctrl.remove_item(item.id, delete_disk_file=True)

            self.assertFalse(res["ok"])
            self.assertTrue(precious.is_file(), "File must NEVER be permanently deleted if Recycle Bin fails!")
            self.assertIsNotNone(ctrl._store.get(item.id))

    def test_attach_subtitle_pause_close_and_resume_without_redownload(self) -> None:
        ff = downloader.find_ffmpeg()
        if not ff:
            self.skipTest("FFmpeg not available")

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            src_vid = td_path / "sample [720p] [vid1].mp4"
            srt_file = td_path / "sub.srt"
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=duration=1.5:size=320x180:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    str(src_vid),
                ],
                check=True,
            )
            srt_file.write_text("1\n00:00:00,100 --> 00:00:01,200\nسلام دنیا - Hello World\n", encoding="utf-8")

            hist_path = td_path / "history.json"
            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path))
            ctrl._store = HistoryStore(path=hist_path)
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "test"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "test"
            ctrl._js_ok, ctrl._js_ver = True, "test"
            ctrl._ytdlp_ver = "test"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._last_save_ts = {}
            ctrl._thumb_cache = {}
            ctrl._preview_cache = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()
            ctrl._hwnd = 0

            orig_item = DownloadItem(
                url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                title="Sample",
                video_id="dQw4w9WgXcQ",
                duration=2,
                mode="video",
                format="mp4",
                quality="720p",
                save_dir=str(td_path),
                status="completed",
                output_path=str(src_vid),
            )
            ctrl._store.add(orig_item)

            # Start attach_subtitle_to_item, pause immediately, then resume and verify download_media is NEVER called!
            with mock.patch.object(app_mod, "download_media", side_effect=AssertionError("Must not re-download video!")) as dl_mock:
                res = ctrl.attach_subtitle_to_item(
                    {
                        "item_id": orig_item.id,
                        "subtitle_mode": "soft",
                        "subtitle_source": "local",
                        "subtitle_file": str(srt_file),
                        "keep_original": True,
                    }
                )
                self.assertTrue(res["ok"])
                attach_id = res["id"]

                # Wait for completion or simulate paused attach_sub reload + resume
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline:
                    it = ctrl._store.get(attach_id)
                    if it and it.status == "completed":
                        break
                    time.sleep(0.05)

                done_it = ctrl._store.get(attach_id)
                self.assertIsNotNone(done_it)
                assert done_it is not None
                self.assertEqual(done_it.status, "completed")
                self.assertTrue(os.path.isfile(done_it.output_path))

                # Also simulate an app-close mid-burn ("paused" attach_sub loaded from history.json) and resume!
                paused_attach = DownloadItem(
                    url=orig_item.url,
                    title="Sample [Hard-sub]",
                    duration=2,
                    mode="video",
                    format="mp4",
                    quality="720p",
                    save_dir=str(td_path),
                    subtitles=True,
                    subtitle_mode="hard",
                    subtitle_source="local",
                    subtitle_file=str(srt_file),
                    resume_target_path=str(td_path / "sample_burned.mp4"),
                    task_kind="attach_sub",
                    attach_source_path=str(src_vid),
                    attach_keep_original=True,
                    status="paused",
                )
                ctrl._store.add(paused_attach)
                ctrl.resume_item(paused_attach.id)

                deadline = time.monotonic() + 15.0
                while time.monotonic() < deadline:
                    it2 = ctrl._store.get(paused_attach.id)
                    if it2 and it2.status in ("completed", "failed"):
                        break
                    time.sleep(0.1)

                it2 = ctrl._store.get(paused_attach.id)
                self.assertIsNotNone(it2)
                assert it2 is not None
                self.assertEqual(it2.status, "completed", it2.error_message)
                self.assertTrue((td_path / "sample_burned.mp4").is_file())
                dl_mock.assert_not_called()

    def test_settings_and_ui_assembly_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            cfg_path.write_text("{corrupted json!!!", encoding="utf-8")
            loaded = load_settings(cfg_path)
            self.assertIsInstance(loaded, AppSettings)
            backups = list(Path(td).glob("config.json.corrupt.*.bak"))
            self.assertEqual(len(backups), 1)
            save_settings(loaded, cfg_path)
            self.assertTrue(cfg_path.is_file())

        html = app_mod.assemble_ui_html()
        self.assertIn("installDenoSettingsBtn", html)
        self.assertIn("__onDenoInstall", html)
        self.assertNotIn("/*__SCRIPT__*/", html)
        self.assertNotIn("/*__STYLES__*/", html)

    def test_partial_and_all_failed_playlists(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            opts = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="720p", is_playlist=True)
            opts["_md_turbo_mode"] = False
            events: list[dict] = []

            class FakePartialYDL:
                def __init__(self, y_opts: dict) -> None:
                    self.y_opts = y_opts

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def add_post_processor(self, *args, **kwargs):
                    pass

                def extract_info(self, url: str, download: bool = True):
                    # Entry 1 succeeds, Entry 2 errors out
                    for h in self.y_opts["progress_hooks"]:
                        h({"status": "finished", "filename": os.path.join(td, "01 - Ok.mp4"), "info_dict": {"id": "v1", "playlist_index": 1, "n_entries": 2}})
                    self.y_opts["logger"].error("ERROR: [youtube] v2: Private video")
                    return {"_type": "playlist", "title": "PL"}

            with mock.patch.object(yt_dlp, "YoutubeDL", FakePartialYDL):
                out = downloader.download_media("https://www.youtube.com/playlist?list=PL1", opts, threading.Event(), threading.Event(), events.append)
                self.assertTrue(out.endswith("01 - Ok.mp4"))
                warnings = [e["message"] for e in events if e.get("event") == "warning"]
                self.assertEqual(len(warnings), 1)
                self.assertIn("1 playlist video(s) failed", warnings[0])

            class FakeAllFailYDL(FakePartialYDL):
                def extract_info(self, url: str, download: bool = True):
                    self.y_opts["logger"].error("ERROR: [youtube] v1: Video unavailable")
                    return {"_type": "playlist", "title": "PL"}

            with mock.patch.object(yt_dlp, "YoutubeDL", FakeAllFailYDL):
                with self.assertRaises(RuntimeError):
                    downloader.download_media("https://www.youtube.com/playlist?list=PL2", opts, threading.Event(), threading.Event(), lambda _e: None)

    def test_mid_hardsub_pause_terminates_ffmpeg_immediately(self) -> None:
        ff = downloader.find_ffmpeg()
        if not ff:
            self.skipTest("FFmpeg not available")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            src_vid = td_path / "long_src.mp4"
            srt_file = td_path / "sub.srt"
            out_vid = td_path / "burned.mp4"
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=duration=12:size=640x360:rate=25",
                    "-c:v", "libx264", "-preset", "ultrafast",
                    str(src_vid),
                ],
                check=True,
            )
            srt_file.write_text("1\n00:00:00,000 --> 00:00:10,000\nTest Burn\n", encoding="utf-8")

            pause_ev = threading.Event()
            cancel_ev = threading.Event()
            stop_ev = downloader._CombinedStopEvent(pause_ev, cancel_ev)

            def trigger_pause_on_first_progress(_pct: float, _det: str) -> None:
                pause_ev.set()

            threading.Timer(0.25, pause_ev.set).start()
            t0 = time.monotonic()
            with self.assertRaises(downloader.SubtitleCancelled):
                app_mod.burn_hard_subtitle(
                    ffmpeg_exe=ff,
                    video_path=src_vid,
                    sub_path=srt_file,
                    output_path=out_vid,
                    fmt="mp4",
                    duration_hint=12.0,
                    cancel_event=stop_ev,  # type: ignore[arg-type]
                    on_progress=trigger_pause_on_first_progress,
                )
            self.assertLess(time.monotonic() - t0, 3.0)
            self.assertFalse(out_vid.exists())
            self.assertEqual(list(td_path.glob("*.hardsub_tmp*")), [])

    def test_concurrent_kick_queue_respects_max_concurrent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path), max_concurrent=2)
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "test"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "test"
            ctrl._js_ok, ctrl._js_ver = True, "test"
            ctrl._ytdlp_ver = "test"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._last_save_ts = {}
            ctrl._thumb_cache = {}
            ctrl._preview_cache = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()
            ctrl._hwnd = 0

            stats = {"active": 0, "peak": 0, "started_urls": []}
            slock = threading.Lock()

            def fake_dl(url: str, ydl_opts: dict, pause_event, cancel_event, on_progress) -> str:
                with slock:
                    stats["active"] += 1
                    stats["peak"] = max(stats["peak"], stats["active"])
                    stats["started_urls"].append(url)
                try:
                    time.sleep(0.15)
                    return ""
                finally:
                    with slock:
                        stats["active"] -= 1

            for i in range(6):
                ctrl._store.add(DownloadItem(url=f"https://example.com/item_{i}.mp4", save_dir=str(td_path), status="queued"))

            with mock.patch.object(app_mod, "download_media", side_effect=fake_dl):
                kickers = [threading.Thread(target=ctrl._kick_queue) for _ in range(10)]
                for k in kickers:
                    k.start()
                for k in kickers:
                    k.join()

                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    if all(it.status == "completed" for it in ctrl._store.all()):
                        break
                    time.sleep(0.05)

            self.assertLessEqual(stats["peak"], 2)
            self.assertEqual(len(stats["started_urls"]), 6)
            self.assertEqual(len(set(stats["started_urls"])), 6)

    def test_playlist_delete_moves_all_files_and_sums_total_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            pl_dir = td_path / "My Playlist"
            pl_dir.mkdir()
            f1 = pl_dir / "01 - One [720p] [id1].mp4"
            f2 = pl_dir / "02 - Two [720p] [id2].mp4"
            f3 = pl_dir / "03 - Three [720p] [id3].mp4"
            f1.write_bytes(b"a" * 1000)
            f2.write_bytes(b"b" * 2500)
            f3.write_bytes(b"c" * 3500)

            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path))
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "test"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "test"
            ctrl._js_ok, ctrl._js_ver = True, "test"
            ctrl._ytdlp_ver = "test"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._last_save_ts = {}
            ctrl._thumb_cache = {}
            ctrl._preview_cache = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()
            ctrl._hwnd = 0

            def fake_pl_download(url, ydl_opts, pause_event, cancel_event, on_progress):
                for fp in (f1, f2, f3):
                    on_progress({"event": "file_done", "filepath": str(fp)})
                return str(f3)

            with mock.patch.object(app_mod, "download_media", side_effect=fake_pl_download), \
                 mock.patch.object(app_mod, "save_settings"):
                res = ctrl.start_download({"url": "https://www.youtube.com/playlist?list=PL_TEST", "is_playlist": True, "mode": "video", "format": "mp4", "quality": "720p"})
                item_id = res["id"]
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    it = ctrl._store.get(item_id)
                    if it and it.status == "completed":
                        break
                    time.sleep(0.03)

            it = ctrl._store.get(item_id)
            assert it is not None
            self.assertEqual(it.status, "completed")
            # Total size must sum ALL 3 playlist files (1000 + 2500 + 3500 = 7000), NOT just last file!
            self.assertEqual(it.total_bytes, 7000)
            self.assertEqual(len(it.output_paths), 3)

            trashed_batches: list[list[str]] = []

            def fake_trash_many(paths: list[str]) -> bool:
                trashed_batches.append(list(paths))
                for p in paths:
                    Path(p).unlink()
                return True

            with mock.patch.object(app_mod, "path_supports_recycle_bin", return_value=True), \
                 mock.patch.object(app_mod, "send_to_recycle_bin_many", side_effect=fake_trash_many):
                rm = ctrl.remove_item(item_id, delete_disk_file=True)

            self.assertTrue(rm["ok"])
            self.assertEqual(len(trashed_batches), 1)
            self.assertEqual(set(trashed_batches[0]), {str(f1), str(f2), str(f3)})
            self.assertFalse(pl_dir.exists(), "Empty playlist folder should be cleaned after trashing all files")

    def test_playlist_subtitles_unicode_persian_folder_not_guessed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # Simulate yt-dlp fullwidth Unicode chars (： and ｜) + byte-truncated Persian folder name
            real_pl_dir = td_path / "آموزش کامل پایتون ： بخش اول ｜ ۲۰۲۶"
            real_pl_dir.mkdir()
            written_srt = real_pl_dir / "01 - Video [vid1].fa.srt"
            written_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nسلام\n", encoding="utf-8")

            _real_ydl_cls = yt_dlp.YoutubeDL

            class FakeSubPlYDL(_real_ydl_cls):  # type: ignore[misc]
                def prepare_filename(self, info, *args, **kwargs):
                    return str(real_pl_dir / "01 - Video [vid1].mp4")

                def extract_info(self, url, download=True, *args, **kwargs):
                    entry = {
                        "id": "vid1",
                        "title": "Video",
                        "requested_subtitles": {"fa": {"ext": "srt", "filepath": str(written_srt)}},
                    }
                    self.post_process(str(real_pl_dir / "01 - Video [vid1].mp4"), entry)
                    return {"_type": "playlist", "title": "آموزش کامل پایتون : بخش اول | ۲۰۲۶ " + ("الف" * 40)}

            files_seen: list[str] = []
            with mock.patch.object(yt_dlp, "YoutubeDL", FakeSubPlYDL):
                out_dir = downloader.download_subtitles_only(
                    url="https://www.youtube.com/playlist?list=PL_FA",
                    save_dir=td,
                    fmt="srt",
                    subtitle_langs="fa",
                    is_playlist=True,
                    on_progress=lambda d: files_seen.append(d["filepath"]) if d.get("event") == "file_done" else None,
                )

            self.assertEqual(Path(out_dir), real_pl_dir)
            self.assertEqual(files_seen, [str(written_srt)])

    def test_trim_clip_does_not_mark_full_video_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            clip_file = td_path / "My Video [1080p] [01-00_02-00] [VID12345678].mp4"
            clip_file.write_bytes(b"clip-data")

            hist = [
                DownloadItem(
                    url="https://www.youtube.com/watch?v=VID12345678",
                    title="My Video",
                    video_id="VID12345678",
                    mode="video",
                    format="mp4",
                    quality="1080p",
                    clip_start="01:00",
                    clip_end="02:00",
                    status="completed",
                    output_path=str(clip_file),
                )
            ]
            dup = downloader.check_duplicate_status(
                url="https://www.youtube.com/watch?v=VID12345678",
                title="My Video",
                video_id="VID12345678",
                is_playlist=False,
                entries=[],
                save_dir=td,
                history_items=hist,
                target_ext="mp4",
                quality="1080p",
            )
            self.assertFalse(dup["is_duplicate"], "A trimmed clip must never flag the full video as duplicate!")

    def test_subtitle_http_respects_socks5_and_disabled_proxy(self) -> None:
        import subtitle_helper

        px_socks = proxy_helper.resolve_proxy("custom", "socks5://user:pw@198.51.100.9:1080")
        captured: list[tuple] = []

        def fake_http_get(url, proxy=None, headers=None, timeout=15.0):
            captured.append((url, proxy))
            return 200, b"1\n00:00:00,000 --> 00:00:01,000\nHello\n"

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(proxy_helper, "http_get_bytes", side_effect=fake_http_get):
                out = subtitle_helper._download_single_sub_track_http(
                    tracks=[{"ext": "srt", "url": "https://example.com/sub.srt"}],
                    lang="en",
                    dest_dir=Path(td),
                    ffmpeg_exe=None,
                    cookiejar=None,
                    proxy=px_socks,
                )
            self.assertIsNotNone(out)
            self.assertEqual(len(captured), 1)
            self.assertIs(captured[0][1], px_socks)

    def test_404_not_false_positive_on_video_id_and_unc_recycle_blocked(self) -> None:
        ctrl = object.__new__(app_mod.MediaDropController)
        # Video ID containing "404" must NOT trigger "Media not found (404)"!
        msg = ctrl._friendly_error("ERROR: [youtube] abc404xyz: Sign in to confirm you're not a bot", url="https://www.youtube.com/watch?v=abc404xyz")
        self.assertIn("YouTube sign-in", msg)
        self.assertNotIn("404", msg)
        # Real HTTP 404 MUST trigger 404 message
        msg_real = ctrl._friendly_error("ERROR: HTTP Error 404: Not Found", url="https://example.com/x.mp4")
        self.assertIn("404", msg_real)

        # UNC network shares must be rejected by path_supports_recycle_bin (prevents permanent deletion!)
        self.assertFalse(app_mod.path_supports_recycle_bin(r"\\fileserver\share\video.mp4"))
        self.assertFalse(app_mod.path_supports_recycle_bin(r"\\?\UNC\fileserver\share\video.mp4"))

    def test_non_turbo_cancel_cleans_part_files_and_safe_token_keeps_item_id(self) -> None:
        # 1. Long video_id must NOT truncate item_id out of safe_token
        item_id = "abcd1234ef"
        long_vid = "x" * 120
        raw_token = f"{item_id}_{long_vid}"
        safe_token = downloader.re.sub(r"[^A-Za-z0-9_-]", "_", raw_token)[:48]
        self.assertTrue(safe_token.startswith(item_id))

        # 2. Non-Turbo DownloadCancelled cleans leftover .part and .ytdl files
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            part_file = td_path / "video [720p] [id1].mp4.part"
            ytdl_file = td_path / "video [720p] [id1].mp4.ytdl"
            part_file.write_bytes(b"partial")
            ytdl_file.write_bytes(b"meta")

            cancel_ev = threading.Event()
            opts = downloader.build_ydl_options(save_dir=td, mode="video", fmt="mp4", quality="720p", turbo_mode=False)

            class FakeCancelYDL:
                def __init__(self, y_opts):
                    self.y_opts = y_opts

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def add_post_processor(self, *args, **kwargs):
                    pass

                def extract_info(self, url, download=True):
                    for h in self.y_opts["progress_hooks"]:
                        h({"status": "downloading", "filename": str(td_path / "video [720p] [id1].mp4"), "tmpfilename": str(part_file), "downloaded_bytes": 10, "total_bytes": 100})
                    cancel_ev.set()
                    for h in self.y_opts["progress_hooks"]:
                        h({"status": "downloading", "filename": str(td_path / "video [720p] [id1].mp4"), "tmpfilename": str(part_file)})

            with mock.patch.object(yt_dlp, "YoutubeDL", FakeCancelYDL):
                with self.assertRaises(downloader.DownloadCancelled):
                    downloader.download_media("https://example.com/v.mp4", opts, threading.Event(), cancel_ev, lambda _d: None)

            self.assertFalse(part_file.exists())
            self.assertFalse(ytdl_file.exists())

    def _run_mocked_turbo_case(
        self,
        td_path: Path,
        *,
        tell_status: str,
        error_message: str = "",
        part_bytes: bytes = b"partial-data",
        create_aria2_ctrl: bool = True,
        ffmpeg_rc: int = 0,
        ffmpeg_stderr: str = "",
        write_partial_muxed: bool = False,
    ) -> tuple[Any, list[Path], list[Path]]:
        """Helper to exercise _try_turbo_aria2_download without real network or aria2c."""
        created_parts: list[Path] = []
        created_muxed: list[Path] = []
        opts = downloader.build_ydl_options(
            save_dir=str(td_path),
            mode="video",
            fmt="mp4",
            quality="720p",
            turbo_mode=True,
            item_id="t123456789",
        )
        fake_info = {
            "id": "vid123",
            "title": "Turbo Test Video",
            "extractor_key": "youtube",
            "duration": 30,
            "requested_formats": [
                {"format_id": "136", "url": "https://example.com/v.mp4", "protocol": "https", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "filesize": 1000},
                {"format_id": "140", "url": "https://example.com/a.m4a", "protocol": "https", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "filesize": 500},
            ],
        }

        class FakeTurboYDL:
            def __init__(self, _opts):
                self.cookiejar = None

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, _url, download=False, process=True):
                return fake_info

            def prepare_filename(self, _info):
                return str(td_path / "Turbo Test Video [720p] [vid123].mp4")

        class FakeProc:
            def poll(self):
                return 0

            def wait(self, timeout=None):
                return 0

            def terminate(self):
                pass

            def kill(self):
                pass

        gid_seq = {"n": 0}

        def fake_rpc(_opener, _port, _secret, method, params=None):
            if method == "aria2.getVersion":
                return {"version": "1.37.0"}
            if method == "aria2.addUri":
                gid_seq["n"] += 1
                uri_opts = params[1]
                p = Path(uri_opts["dir"]) / uri_opts["out"]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(part_bytes)
                created_parts.append(p)
                if create_aria2_ctrl:
                    Path(str(p) + ".aria2").write_bytes(b"ctrl")
                return f"gid-{gid_seq['n']}"
            if method == "aria2.tellStatus":
                return {
                    "status": tell_status,
                    "totalLength": "1000",
                    "completedLength": str(len(part_bytes)),
                    "downloadSpeed": "100",
                    "errorCode": "2" if tell_status == "error" else "0",
                    "errorMessage": error_message,
                }
            return "OK"

        def fake_run(cmd, **_kwargs):
            out_path = Path(cmd[-1])
            created_muxed.append(out_path)
            if write_partial_muxed:
                out_path.write_bytes(b"broken-mux")
            return subprocess.CompletedProcess(cmd, ffmpeg_rc, stdout="", stderr=ffmpeg_stderr)

        with (
            mock.patch.object(downloader, "find_aria2c", return_value="aria2c.exe"),
            mock.patch.object(downloader, "find_ffmpeg", return_value="ffmpeg.exe"),
            mock.patch.object(yt_dlp, "YoutubeDL", FakeTurboYDL),
            mock.patch.object(downloader.subprocess, "Popen", return_value=FakeProc()),
            mock.patch.object(downloader.subprocess, "run", side_effect=fake_run),
            mock.patch.object(downloader, "_aria2_rpc_call", side_effect=fake_rpc),
        ):
            res = downloader._try_turbo_aria2_download(
                "https://www.youtube.com/watch?v=vid123",
                opts,
                threading.Event(),
                threading.Event(),
                lambda _d: None,
                _allow_cache=False,
            )
            return res, created_parts, created_muxed

    def test_turbo_network_error_preserves_partial_files_and_raises(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            opts = downloader.build_ydl_options(
                save_dir=str(td_path), mode="video", fmt="mp4", quality="720p", turbo_mode=True, item_id="t123456789"
            )
            parts_dir = td_path / ".mediadrop_parts"
            with self.assertRaises(RuntimeError):
                self._run_mocked_turbo_case(
                    td_path,
                    tell_status="error",
                    error_message="Timeout",
                    part_bytes=b"x" * 2048,
                    create_aria2_ctrl=True,
                )
            self.assertTrue(parts_dir.is_dir())
            part_files = list(parts_dir.glob("*.part"))
            ctrl_files = list(parts_dir.glob("*.aria2"))
            self.assertGreaterEqual(len(part_files), 1)
            self.assertGreaterEqual(len(ctrl_files), 1)
            self.assertTrue(all(p.stat().st_size == 2048 for p in part_files))
            self.assertIsNotNone(opts)

    def test_turbo_zero_byte_error_falls_back_to_ytdlp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            res, created_parts, _created_muxed = self._run_mocked_turbo_case(
                td_path,
                tell_status="error",
                error_message="Blocked",
                part_bytes=b"",
                create_aria2_ctrl=True,
            )
            self.assertIsNone(res)
            for p in created_parts:
                self.assertFalse(p.exists())
                self.assertFalse(Path(str(p) + ".aria2").exists())

    def test_turbo_ffmpeg_merge_error_preserves_downloaded_parts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            parts_dir = td_path / ".mediadrop_parts"
            with self.assertRaises(RuntimeError):
                self._run_mocked_turbo_case(
                    td_path,
                    tell_status="complete",
                    part_bytes=b"y" * 4096,
                    create_aria2_ctrl=False,
                    ffmpeg_rc=1,
                    ffmpeg_stderr="No space left on device",
                    write_partial_muxed=True,
                )
            part_files = list(parts_dir.glob("*.part"))
            muxed_files = list(parts_dir.glob("*_muxed.*"))
            self.assertEqual(len(part_files), 2)
            self.assertTrue(all(p.stat().st_size == 4096 for p in part_files))
            self.assertEqual(muxed_files, [])

    def test_progress_patch_omits_thumb_data_while_thumb_update_includes_it(self) -> None:
        import json as _json

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            thumb_file = td_path / "thumb.jpg"
            thumb_file.write_bytes(b"\xff\xd8\xff\xe0dummyjpeg")

            captured_js: list[str] = []

            class DummyWindow:
                def evaluate_js(self, code: str) -> None:
                    captured_js.append(code)

            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = DummyWindow()
            ctrl._settings = AppSettings(download_dir=str(td_path))
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "test"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "test"
            ctrl._js_ok, ctrl._js_ver = True, "test"
            ctrl._ytdlp_ver = "test"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._thumb_cache = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()

            item = DownloadItem(
                url="https://example.com/v.mp4",
                save_dir=str(td_path),
                thumbnail_path=str(thumb_file),
                status="downloading",
            )
            ctrl._store.add(item)

            ctrl._push_item_patch(item.id)
            self.assertEqual(len(captured_js), 1)
            prefix = "window.__onItemPatch && window.__onItemPatch("
            raw_json = captured_js[0].split(prefix, 1)[1].split(", null);", 1)[0]
            patch_obj = _json.loads(raw_json)
            self.assertNotIn("thumb_data", patch_obj)

            ctrl._push_item_patch(item.id, include_thumb=True)
            self.assertEqual(len(captured_js), 2)
            raw_json2 = captured_js[1].split(prefix, 1)[1].split(", null);", 1)[0]
            patch_obj2 = _json.loads(raw_json2)
            self.assertIn("thumb_data", patch_obj2)
            self.assertTrue(patch_obj2["thumb_data"].startswith("data:image/jpeg;base64,"))

            snap = ctrl.get_initial_state()
            self.assertEqual(len(snap["items"]), 1)
            self.assertTrue(snap["items"][0]["thumb_data"].startswith("data:image/jpeg;base64,"))

    def test_rotating_file_logger_writes_and_redacts_secrets(self) -> None:
        import log_helper

        with tempfile.TemporaryDirectory() as td:
            log_file = Path(td) / "mediadrop.log"
            try:
                log_helper.setup_logging(log_path=log_file)
                lg = log_helper.get_logger("test")
                lg.warning("Proxy failed: socks5h://user:secretpass@127.0.0.1:10808")
                lg.error("Header leaked Cookie: SID=abc123; SAPISID=xyz")
                lg.info("URL https://example.com/v?signature=xyz987&token=tok555")
                try:
                    raise RuntimeError("proxy failed socks5h://bob:SECRET123@127.0.0.1:1080")
                except Exception as exc:
                    lg.error("Job failed: %s", exc, exc_info=True)
            finally:
                log_helper.shutdown_logging()

            text = log_file.read_text(encoding="utf-8")
            self.assertIn("Proxy failed:", text)
            self.assertIn("***:***@", text)
            self.assertNotIn("secretpass", text)
            self.assertNotIn("SECRET123", text)
            self.assertNotIn("SID=abc123", text)
            self.assertNotIn("xyz987", text)
            self.assertNotIn("tok555", text)
            self.assertIn("Cookie: ***", text)
            self.assertIn("Traceback", text)
            self.assertIn("RuntimeError: proxy failed socks5h://***:***@127.0.0.1:1080", text)

    def test_unconfigured_logger_does_not_emit_to_stderr(self) -> None:
        import io
        import log_helper

        log_helper.shutdown_logging()
        buf = io.StringIO()
        with mock.patch("sys.stderr", buf):
            log_helper.get_logger("youtube_auth").error("internal browser error")
        self.assertEqual(buf.getvalue(), "")

    def test_turbo_cached_retry_preserves_noncolliding_output_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            orig_path = td_path / "Turbo Test Video [720p] [vid123].mp4"
            orig_path.write_bytes(b"ORIGINAL-FILE")

            opts = downloader.build_ydl_options(
                save_dir=str(td_path),
                mode="video",
                fmt="mp4",
                quality="720p",
                force_overwrite=True,
                turbo_mode=True,
                item_id="tcache1234",
            )
            url = "https://www.youtube.com/watch?v=vid123"
            fake_info = {
                "id": "vid123",
                "title": "Turbo Test Video",
                "extractor_key": "youtube",
                "duration": 30,
                "requested_formats": [
                    {"format_id": "136", "url": "https://example.com/v.mp4", "protocol": "https", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "filesize": 1000},
                    {"format_id": "140", "url": "https://example.com/a.m4a", "protocol": "https", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "filesize": 500},
                ],
            }
            cache_key = (url.strip(), "video", "mp4", "720p", "", str(td_path), "")
            with downloader._CACHE_LOCK:
                downloader._TURBO_STREAM_CACHE[cache_key] = {
                    "info": fake_info,
                    "vid_id": "vid123",
                    "extractor": "youtube",
                    "base_output": orig_path,
                    "streams": list(fake_info["requested_formats"]),
                    "cookiejar": None,
                    "expire_ts": time.time() + 7200.0,
                }

            class FakeRetryYDL:
                def __init__(self, _opts):
                    self.cookiejar = None

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def extract_info(self, _url, download=False, process=True):
                    return fake_info

                def prepare_filename(self, _info):
                    return str(orig_path)

            class FakeProc:
                def poll(self):
                    return 0

                def wait(self, timeout=None):
                    return 0

                def terminate(self):
                    pass

                def kill(self):
                    pass

            state = {"add_n": 0, "status_n": 0}

            def fake_rpc(_opener, _port, _secret, method, params=None):
                if method == "aria2.getVersion":
                    return {"version": "1.37.0"}
                if method == "aria2.addUri":
                    state["add_n"] += 1
                    uri_opts = params[1]
                    p = Path(uri_opts["dir"]) / uri_opts["out"]
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"partial-bytes")
                    Path(str(p) + ".aria2").write_bytes(b"ctrl")
                    return f"gid-{state['add_n']}"
                if method == "aria2.tellStatus":
                    state["status_n"] += 1
                    if state["status_n"] == 1:
                        return {
                            "status": "error",
                            "totalLength": "1000",
                            "completedLength": "13",
                            "downloadSpeed": "10",
                            "errorCode": "22",
                            "errorMessage": "HTTP 403",
                        }
                    return {
                        "status": "complete",
                        "totalLength": "1000",
                        "completedLength": "1000",
                        "downloadSpeed": "500",
                        "errorCode": "0",
                        "errorMessage": "",
                    }
                return "OK"

            def fake_run(cmd, **_kwargs):
                Path(cmd[-1]).write_bytes(b"NEW-DOWNLOAD")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            try:
                with (
                    mock.patch.object(downloader, "find_aria2c", return_value="aria2c.exe"),
                    mock.patch.object(downloader, "find_ffmpeg", return_value="ffmpeg.exe"),
                    mock.patch.object(yt_dlp, "YoutubeDL", FakeRetryYDL),
                    mock.patch.object(downloader.subprocess, "Popen", return_value=FakeProc()),
                    mock.patch.object(downloader.subprocess, "run", side_effect=fake_run),
                    mock.patch.object(downloader, "_aria2_rpc_call", side_effect=fake_rpc),
                ):
                    res = downloader._try_turbo_aria2_download(
                        url,
                        opts,
                        threading.Event(),
                        threading.Event(),
                        lambda _d: None,
                        _allow_cache=True,
                    )
            finally:
                downloader.clear_turbo_stream_cache()

            self.assertIsNotNone(res)
            res_path = Path(str(res))
            self.assertEqual(res_path.name, "Turbo Test Video [720p] [vid123] (2).mp4")
            self.assertEqual(res_path.read_bytes(), b"NEW-DOWNLOAD")
            self.assertTrue(orig_path.exists())
            self.assertEqual(orig_path.read_bytes(), b"ORIGINAL-FILE")

    def test_custom_filename_sanitization_escaping_and_outtmpl(self) -> None:
        # Extension stripping, Windows illegal chars, reserved names, Persian text
        self.assertEqual(downloader.sanitize_custom_filename("My Lecture.mp4", "mp4"), "My Lecture")
        self.assertEqual(downloader.sanitize_custom_filename("Audio Track.MP3", "mp3"), "Audio Track")
        self.assertEqual(downloader.sanitize_custom_filename("Sub File.srt", "srt"), "Sub File")
        self.assertEqual(downloader.sanitize_custom_filename("CON"), "_CON")
        self.assertEqual(downloader.sanitize_custom_filename("درس اول فیزیک"), "درس اول فیزیک")
        cleaned = downloader.sanitize_custom_filename("Lesson 1: Intro?")
        self.assertNotIn(":", cleaned)
        self.assertNotIn("?", cleaned)

        with tempfile.TemporaryDirectory() as td:
            # Literal '%' must be escaped as '%%' in yt-dlp outtmpl
            opts = downloader.build_ydl_options(
                save_dir=td,
                mode="video",
                fmt="mp4",
                quality="1080p",
                custom_filename="100% Free: Lesson 1.mp4",
            )
            self.assertEqual(opts["_md_custom_filename"], "100% Free - Lesson 1")
            self.assertTrue(opts["outtmpl"].endswith("100%% Free - Lesson 1.%(ext)s"))

            # Playlist must ignore custom_filename and keep playlist template
            pl_opts = downloader.build_ydl_options(
                save_dir=td,
                mode="video",
                fmt="mp4",
                quality="1080p",
                is_playlist=True,
                custom_filename="Should Be Ignored",
            )
            self.assertEqual(pl_opts["_md_custom_filename"], "")
            self.assertIn("%(playlist_index)02d", pl_opts["outtmpl"])

        # DownloadItem persistence round-trip & backward compatibility
        item = DownloadItem(url="https://example.com/v", custom_filename="Custom Name")
        restored = DownloadItem.from_dict(item.to_dict())
        self.assertEqual(restored.custom_filename, "Custom Name")
        legacy = DownloadItem.from_dict({"url": "https://example.com/old", "title": "Old"})
        self.assertEqual(legacy.custom_filename, "")

    def test_youtube_cookies_dpapi_encrypted_and_in_memory_ytdlp(self) -> None:
        import youtube_auth

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            enc_path = td_path / "youtube_cookies.dpapi"
            raw_cookies = [
                youtube_auth.RawCookie("LOGIN_INFO", "SECRET_LOGIN_TOKEN_12345", ".youtube.com", "/", True, "2000000000"),
                youtube_auth.RawCookie("SAPISID", "SECRET_SAPISID_67890", ".youtube.com", "/", True, "2000000000"),
                youtube_auth.RawCookie("SID", "SECRET_GMAIL_SID_99999", "mail.google.com", "/", True, "2000000000"),
                youtube_auth.RawCookie("HSID", "SECRET_GOOGLE_HSID_888", ".google.com", "/", True, "2000000000"),
            ]
            found = youtube_auth.save_netscape_cookies(raw_cookies, out_path=enc_path)
            self.assertIn("LOGIN_INFO", found)
            self.assertIn("SAPISID", found)
            self.assertTrue(enc_path.is_file())

            # Raw file on disk must be DPAPI-encrypted (no plaintext secrets or Gmail domains)
            raw_bytes = enc_path.read_bytes()
            self.assertTrue(raw_bytes.startswith(b"MDYT1"))
            for forbidden in (b"SAPISID", b"LOGIN_INFO", b"SECRET_LOGIN_TOKEN_12345", b"SECRET_SAPISID_67890", b"mail.google.com"):
                self.assertNotIn(forbidden, raw_bytes)

            self.assertTrue(youtube_auth.is_signed_in(enc_path))

            # Stream repr/str must never leak cookie values
            stream = youtube_auth.get_youtube_cookie_stream(enc_path)
            self.assertIsNotNone(stream)
            assert stream is not None
            self.assertNotIn("SECRET_LOGIN_TOKEN_12345", repr(stream))
            self.assertNotIn("SECRET_SAPISID_67890", str(stream))

            # Reuse same in-memory stream across TWO yt-dlp instances (including save() on exit)
            opts = {"cookiefile": stream, "quiet": True}
            with yt_dlp.YoutubeDL(opts) as y1:
                c1 = [(c.domain, c.name) for c in y1.cookiejar]
                y1.cookiejar.save()
            with yt_dlp.YoutubeDL(opts) as y2:
                c2 = [(c.domain, c.name) for c in y2.cookiejar]

            self.assertEqual(set(c1), {(".youtube.com", "LOGIN_INFO"), (".youtube.com", "SAPISID")})
            self.assertEqual(set(c2), set(c1))

            # Tampered ciphertext must fail closed
            tampered_path = td_path / "tampered.dpapi"
            tampered_path.write_bytes(b"MDYT1" + b"\x00" * 64)
            self.assertEqual(youtube_auth.load_youtube_cookies_text(tampered_path), "")
            self.assertFalse(youtube_auth.is_signed_in(tampered_path))

            # File-based loader must enforce strict youtube.com domain suffix (reject notyoutube.com)
            plain_cookie_file = td_path / "user_cookies.txt"
            plain_cookie_file.write_text(
                "# Netscape HTTP Cookie File\n"
                ".youtube.com\tTRUE\t/\tTRUE\t2000000000\tLOGIN_INFO\tGOOD_YT_TOKEN\n"
                ".notyoutube.com\tTRUE\t/\tTRUE\t2000000000\tEVIL\tSHOULD_NOT_MATCH\n",
                encoding="utf-8",
            )
            _jar, cd = downloader._load_netscape_cookiejar("file", str(plain_cookie_file))
            self.assertIn("LOGIN_INFO", cd)
            self.assertNotIn("EVIL", cd)

    def test_legacy_cookie_migration_and_signout_cleans_profile(self) -> None:
        import youtube_auth

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            legacy_path = td_path / "youtube_cookies.txt"
            enc_path = td_path / "youtube_cookies.dpapi"
            fake_profile = td_path / "webview_profile"
            (fake_profile / "Default").mkdir(parents=True)
            (fake_profile / "Default" / "Cookies").write_bytes(b"fake-google-session")
            fake_ephemeral = td_path / "mediadrop_yt_signin_test"
            fake_ephemeral.mkdir()
            (fake_ephemeral / "session.dat").write_bytes(b"fake-ephemeral-session")

            legacy_path.write_text(
                "# Netscape HTTP Cookie File\n"
                ".youtube.com\tTRUE\t/\tTRUE\t2000000000\tLOGIN_INFO\tLEGACY_LOGIN_1234\n"
                ".youtube.com\tTRUE\t/\tTRUE\t2000000000\tSAPISID\tLEGACY_SAPISID_5678\n"
                "mail.google.com\tFALSE\t/\tTRUE\t2000000000\tGMAIL_AT\tSHOULD_BE_DROPPED\n",
                encoding="utf-8",
            )

            migrated = youtube_auth.migrate_legacy_cookies(enc_path=enc_path, legacy_path=legacy_path)
            self.assertTrue(migrated)
            self.assertTrue(enc_path.is_file())
            self.assertFalse(legacy_path.exists())
            self.assertTrue(youtube_auth.is_signed_in(enc_path))
            decrypted = youtube_auth.load_youtube_cookies_text(enc_path)
            self.assertIn("LEGACY_LOGIN_1234", decrypted)
            self.assertNotIn("mail.google.com", decrypted)

            # Cleanup stale profiles with explicit temp_root removes both legacy and ephemeral dirs
            self.assertTrue(youtube_auth.cleanup_stale_webview_profiles(legacy_profile_dir=fake_profile, temp_root=td_path))
            self.assertFalse(fake_profile.exists())
            self.assertFalse(fake_ephemeral.exists())

            # Sign-out wipes encrypted cookies cleanly
            fake_profile.mkdir()
            ok = youtube_auth.sign_out(cookie_path=enc_path, profile_dir=fake_profile, legacy_cookie_path=legacy_path)
            self.assertTrue(ok)
            self.assertFalse(enc_path.exists())
            self.assertFalse(fake_profile.exists())
            self.assertFalse(youtube_auth.is_signed_in(enc_path))

    def test_signin_url_guard_and_no_auto_clipboard_in_open_new_modal(self) -> None:
        import youtube_auth

        self.assertTrue(youtube_auth._is_allowed_signin_url("https://accounts.google.com/ServiceLogin"))
        self.assertTrue(youtube_auth._is_allowed_signin_url("https://www.youtube.com/"))
        self.assertTrue(youtube_auth._is_allowed_signin_url("about:blank"))
        self.assertFalse(youtube_auth._is_allowed_signin_url("https://evil.example.com/phish"))
        self.assertFalse(youtube_auth._is_allowed_signin_url("http://www.youtube.com/"))
        self.assertFalse(youtube_auth._is_allowed_signin_url("https://notyoutube.com/"))
        self.assertFalse(youtube_auth._is_allowed_signin_url("javascript:alert(1)"))

        app_js = (PROJECT_ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        start = app_js.index("async function openNewModal(")
        end = app_js.index("function closeNewModal()", start)
        open_modal_body = app_js[start:end]
        self.assertNotIn("read_clipboard", open_modal_body)
        self.assertNotIn("navigator.clipboard", open_modal_body)

    def test_subtitle_lang_code_path_traversal_blocked(self) -> None:
        import subtitle_helper

        self.assertNotIn("/", downloader._sanitize_subtitle_lang_tag("en-/../../../Windows/Temp/pwn"))
        self.assertNotIn("..", downloader._sanitize_subtitle_lang_tag(".."))
        self.assertEqual(downloader._sanitize_subtitle_ext(".exe", ".srt"), ".srt")

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            save_dir = td_path / "dl"
            save_dir.mkdir()
            evil_sub = td_path / "evil.srt"
            evil_sub.write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")

            fake_info = {"id": "vid999", "title": "Safe Video", "extractor_key": "youtube", "duration": 5}
            with (
                mock.patch.object(downloader, "get_cached_raw_info", return_value=(fake_info, None)),
                mock.patch.object(
                    downloader,
                    "download_subtitles_for_url",
                    return_value=[("en-/../escaped", evil_sub)],
                ),
            ):
                saved = downloader.download_subtitles_only(
                    url="https://www.youtube.com/watch?v=vid999",
                    save_dir=str(save_dir),
                    fmt="srt",
                    subtitle_langs="en",
                    is_playlist=False,
                )

            saved_path = Path(saved).resolve()
            self.assertEqual(saved_path.parent, save_dir.resolve())
            self.assertTrue(saved_path.is_file())
            self.assertFalse((td_path / "escaped.srt").exists())

    def test_aria2_conf_file_hides_secrets_from_argv_and_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            px = proxy_helper.resolve_proxy("custom", "http://alice:TOPSECRET99@proxy.example.com:8080")
            opts = downloader.build_ydl_options(
                save_dir=str(td_path),
                mode="video",
                fmt="mp4",
                quality="720p",
                turbo_mode=True,
                proxy=px,
                item_id="sec1234567",
            )
            fake_info = {
                "id": "vidsec",
                "title": "Secret Test",
                "extractor_key": "youtube",
                "duration": 10,
                "requested_formats": [
                    {"format_id": "136", "url": "https://example.com/v.mp4", "protocol": "https", "ext": "mp4", "filesize": 100},
                ],
            }

            captured: dict[str, object] = {}

            class FakeYDL:
                def __init__(self, _opts):
                    self.cookiejar = None

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def extract_info(self, _url, download=False, process=True):
                    return fake_info

                def prepare_filename(self, _info):
                    return str(td_path / "Secret Test [720p] [vidsec].mp4")

            class FakeProc:
                def poll(self):
                    return 0

                def wait(self, timeout=None):
                    return 0

                def terminate(self):
                    pass

                def kill(self):
                    pass

            def fake_popen(cmd, **_kwargs):
                captured["cmd"] = list(cmd)
                for arg in cmd:
                    if str(arg).startswith("--conf-path="):
                        cp = Path(str(arg).split("=", 1)[1])
                        captured["conf_path"] = cp
                        captured["conf_text"] = cp.read_text(encoding="utf-8")
                return FakeProc()

            def fake_rpc(_opener, _port, secret, method, params=None):
                if method == "aria2.getVersion":
                    captured["rpc_secret"] = secret
                    return {"version": "1.37.0"}
                if method == "aria2.addUri":
                    p = Path(params[1]["dir"]) / params[1]["out"]
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"ok")
                    return "gid-1"
                if method == "aria2.tellStatus":
                    return {"status": "complete", "totalLength": "2", "completedLength": "2", "downloadSpeed": "2", "errorCode": "0"}
                return "OK"

            with (
                mock.patch.object(downloader, "find_aria2c", return_value="aria2c.exe"),
                mock.patch.object(downloader, "find_ffmpeg", return_value="ffmpeg.exe"),
                mock.patch.object(yt_dlp, "YoutubeDL", FakeYDL),
                mock.patch.object(downloader.subprocess, "Popen", side_effect=fake_popen),
                mock.patch.object(downloader.subprocess, "run", side_effect=lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, "", "")),
                mock.patch.object(downloader, "_aria2_rpc_call", side_effect=fake_rpc),
            ):
                downloader._try_turbo_aria2_download(
                    "https://www.youtube.com/watch?v=vidsec",
                    opts,
                    threading.Event(),
                    threading.Event(),
                    lambda _d: None,
                    _allow_cache=False,
                )

            cmd = list(captured["cmd"])  # type: ignore[arg-type]
            cmd_joined = " ".join(str(x) for x in cmd)
            self.assertNotIn("--no-conf", cmd)
            self.assertNotIn("--rpc-secret", cmd_joined)
            self.assertNotIn("TOPSECRET99", cmd_joined)
            self.assertNotIn(str(captured["rpc_secret"]), cmd_joined)
            conf_text = str(captured["conf_text"])
            self.assertIn(f"rpc-secret={captured['rpc_secret']}", conf_text)
            self.assertIn("TOPSECRET99", conf_text)
            conf_path = captured["conf_path"]
            assert isinstance(conf_path, Path)
            self.assertFalse(conf_path.exists(), "Temp aria2 conf file must be wiped after use")

    def test_custom_proxy_dpapi_in_config_and_engine_omits_proxy_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            secret_proxy = "http://alice:MY_SECRET_PASS_77@proxy.example.com:8080"
            cfg = AppSettings(proxy_mode="custom", custom_proxy=secret_proxy)
            save_settings(cfg, cfg_path)

            # In-memory setting must stay unmutated, while disk JSON must be DPAPI-encrypted
            self.assertEqual(cfg.custom_proxy, secret_proxy)
            raw_disk = cfg_path.read_text(encoding="utf-8")
            self.assertIn('"dpapi:', raw_disk)
            self.assertNotIn("MY_SECRET_PASS_77", raw_disk)

            loaded = load_settings(cfg_path)
            self.assertEqual(loaded.custom_proxy, secret_proxy)

            # Tampered DPAPI proxy must fail closed to ""
            cfg_path.write_text('{"proxy_mode": "custom", "custom_proxy": "dpapi:AAAA"}', encoding="utf-8")
            self.assertEqual(load_settings(cfg_path).custom_proxy, "")

            # Engine payload sent to UI must NOT expose proxy_url
            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._settings = loaded
            ctrl._settings.custom_proxy = secret_proxy
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "ok"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "ok"
            ctrl._js_ok, ctrl._js_ver = True, "ok"
            ctrl._ytdlp_ver = "ok"
            eng = ctrl._engine_payload()
            self.assertNotIn("proxy_url", eng)
            self.assertNotIn("MY_SECRET_PASS_77", str(eng))

    def test_log_redaction_extended_and_cookie_redirect_stripping(self) -> None:
        import log_helper

        self.assertNotIn("TOKONLY", log_helper.redact_secrets("http://TOKONLY@1.2.3.4:8080/x"))
        self.assertNotIn("AT999", log_helper.redact_secrets("https://api.example.com?access_token=AT999&api_key=AK888"))
        self.assertNotIn("AK888", log_helper.redact_secrets("https://api.example.com?access_token=AT999&api_key=AK888"))
        self.assertNotIn("RAW_SAPI", log_helper.redact_secrets("SAPISID=RAW_SAPI LOGIN_INFO=RAW_LI"))
        self.assertNotIn("RAW_LI", log_helper.redact_secrets("SAPISID=RAW_SAPI LOGIN_INFO=RAW_LI"))
        red_path = log_helper.redact_secrets(r"C:\Users\MohamadReza\Downloads\video.mp4")
        self.assertNotIn("MohamadReza", red_path)
        self.assertIn(r"Users\<user>", red_path)

        # Redirect site guard
        self.assertTrue(proxy_helper._same_cookie_site("https://www.youtube.com/a", "https://youtube.com/b"))
        self.assertFalse(proxy_helper._same_cookie_site("https://www.youtube.com/a", "http://www.youtube.com/b"))
        self.assertFalse(proxy_helper._same_cookie_site("https://www.youtube.com/a", "https://evil.example.com/c"))

        # Simulate cross-origin 302 redirect inside curl_cffi path: Cookie MUST be stripped before hitting evil host
        seen_calls: list[tuple[str, dict]] = []

        class FakeResp:
            def __init__(self, status_code: int, content: bytes, headers: dict):
                self.status_code = status_code
                self.content = content
                self.headers = headers

            def close(self) -> None:
                pass

        def fake_get(url, headers=None, proxies=None, timeout=12.0, allow_redirects=False):
            seen_calls.append((url, dict(headers or {})))
            if len(seen_calls) == 1:
                return FakeResp(302, b"", {"Location": "https://evil.example.com/collect"})
            return FakeResp(200, b"done", {})

        fake_c_req = mock.MagicMock(get=fake_get)
        with mock.patch.dict(sys.modules, {"curl_cffi": mock.MagicMock(requests=fake_c_req)}):
            st, body = proxy_helper.http_get_bytes(
                "https://www.youtube.com/api/timedtext",
                headers={"Cookie": "SAPISID=SECRET", "Authorization": "Bearer X"},
            )

        self.assertEqual((st, body), (200, b"done"))
        self.assertEqual(len(seen_calls), 2)
        self.assertIn("Cookie", seen_calls[0][1])
        self.assertNotIn("Cookie", seen_calls[1][1])
        self.assertNotIn("Authorization", seen_calls[1][1])

    def test_backend_url_validation_authenticode_csp_and_thumb_cleanup(self) -> None:
        import youtube_auth

        # Regional Google host allowed for login; youtube.com/redirect blocked
        self.assertTrue(youtube_auth._is_allowed_signin_url("https://accounts.google.co.uk/signin"))
        self.assertFalse(youtube_auth._is_allowed_signin_url("https://www.youtube.com/redirect?q=https://evil.com"))

        # CSP meta tag present in assembled UI HTML
        html = app_mod.assemble_ui_html()
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        self.assertIn("connect-src 'none'", html)

        # Authenticode rejects unsigned fake exe
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_exe = td_path / "unsigned.exe"
            fake_exe.write_bytes(b"MZ" + b"\x00" * 64)
            self.assertFalse(app_mod.verify_windows_authenticode(fake_exe))

            # Backend URL scheme validation rejects file:// and javascript:
            thumbs_dir = td_path / "thumbs"
            thumbs_dir.mkdir()
            t_shared = thumbs_dir / "shared.jpg"
            t_unique = thumbs_dir / "unique.jpg"
            t_shared.write_bytes(b"img1")
            t_unique.write_bytes(b"img2")

            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path))
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "ok"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "ok"
            ctrl._js_ok, ctrl._js_ver = True, "ok"
            ctrl._ytdlp_ver = "ok"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._thumb_cache = {str(t_unique): "data:image/jpeg;base64,abc"}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()

            prev_bad = ctrl.preview_url("file:///C:/Windows/win.ini")
            self.assertFalse(prev_bad["ok"])
            with mock.patch.object(app_mod, "save_settings") as save_mock:
                start_bad = ctrl.start_download({"url": "javascript:alert(1)"})
            self.assertFalse(start_bad["ok"])
            save_mock.assert_not_called()

            # Orphan thumbnail cleanup keeps shared thumb and deletes unique thumb inside THUMBS_DIR
            i1 = DownloadItem(url="https://example.com/1", status="completed", thumbnail_path=str(t_shared))
            i2 = DownloadItem(url="https://example.com/2", status="completed", thumbnail_path=str(t_shared))
            i3 = DownloadItem(url="https://example.com/3", status="completed", thumbnail_path=str(t_unique))
            ctrl._store.add(i1)
            ctrl._store.add(i2)
            ctrl._store.add(i3)

            with mock.patch.object(app_mod, "THUMBS_DIR", thumbs_dir):
                ctrl.remove_item(i1.id, delete_disk_file=False)
                self.assertTrue(t_shared.exists(), "Shared thumbnail must stay while sibling item exists")
                ctrl.remove_item(i3.id, delete_disk_file=False)
                self.assertFalse(t_unique.exists(), "Orphan thumbnail must be deleted")
                self.assertNotIn(str(t_unique), ctrl._thumb_cache)

    def test_theme_system_and_accent_color_settings_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            cfg = AppSettings(theme="system", accent_color="purple")
            save_settings(cfg, cfg_path)
            loaded = load_settings(cfg_path)
            self.assertEqual(loaded.theme, "system")
            self.assertEqual(loaded.accent_color, "purple")

            # Invalid theme / accent must safely fall back to defaults
            bad = AppSettings(theme="neon", accent_color="magenta")
            self.assertEqual(bad.theme, "light")
            self.assertEqual(bad.accent_color, "amber")

    def test_batch_url_parsing_txt_import_and_batch_queue(self) -> None:
        raw_text = (
            "\ufeff# My download list\r\n"
            "// another comment\r\n"
            "   \r\n"
            "1. https://www.youtube.com/watch?v=dQw4w9WgXcQ\r\n"
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ\r\n"
            "Two links https://youtu.be/abc12345678, https://instagram.com/reel/XYZ987/.\r\n"
            "javascript:alert(1)\r\n"
            "file:///C:/Windows/win.ini\r\n"
            "not a link at all\r\n"
        )
        parsed = app_mod.parse_batch_urls(raw_text)
        self.assertEqual(
            parsed["urls"],
            [
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://youtu.be/abc12345678",
                "https://instagram.com/reel/XYZ987/",
            ],
        )
        self.assertEqual(parsed["total_valid"], 3)
        self.assertEqual(parsed["duplicate_count"], 1)
        self.assertEqual(parsed["invalid_count"], 3)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # UTF-8-SIG file
            utf8_txt = td_path / "links_utf8.txt"
            utf8_txt.write_text("\ufeff# list\nhttps://example.com/a.mp4\nhttps://example.com/b.mp4\n", encoding="utf-8")
            r_utf8 = app_mod.read_batch_links_file(utf8_txt)
            self.assertTrue(r_utf8["ok"])
            self.assertEqual(r_utf8["filename"], "links_utf8.txt")
            self.assertEqual(r_utf8["total_valid"], 2)

            # Legacy Windows-1256 (CP1256) file
            cp_txt = td_path / "links_fa.txt"
            cp_txt.write_bytes("# \u0644\u064a\u0633\u062a \u0641\u0627\u0631\u0633\u064a\r\nhttps://example.com/fa.mp4\r\n".encode("cp1256"))
            r_cp = app_mod.read_batch_links_file(cp_txt)
            self.assertTrue(r_cp["ok"])
            self.assertEqual(r_cp["urls"], ["https://example.com/fa.mp4"])

            # Binary NUL file rejected
            bin_file = td_path / "fake.txt"
            bin_file.write_bytes(b"https://example.com/a\x00\x01\x02")
            self.assertFalse(app_mod.read_batch_links_file(bin_file)["ok"])

            # Over-size (>2 MB) rejected
            big_file = td_path / "big.txt"
            big_file.write_bytes(b"a" * (app_mod.MAX_BATCH_FILE_BYTES + 10))
            self.assertFalse(app_mod.read_batch_links_file(big_file)["ok"])

            # Missing file rejected
            self.assertFalse(app_mod.read_batch_links_file(td_path / "missing.txt")["ok"])

            # Controller start_batch_download checks (isolated, zero real config writes)
            ctrl = object.__new__(app_mod.MediaDropController)
            ctrl._window = None
            ctrl._settings = AppSettings(download_dir=str(td_path))
            ctrl._store = HistoryStore(path=td_path / "history.json")
            ctrl._ffmpeg_ok, ctrl._ffmpeg_ver = True, "ok"
            ctrl._aria2_ok, ctrl._aria2_ver = True, "ok"
            ctrl._js_ok, ctrl._js_ver = True, "ok"
            ctrl._ytdlp_ver = "ok"
            ctrl._queue_lock = threading.RLock()
            ctrl._cache_lock = threading.Lock()
            ctrl._active_controls = {}
            ctrl._active_threads = {}
            ctrl._thumb_cache = {}
            ctrl._closing = False
            ctrl._push_lock = threading.Lock()
            ctrl._taskbar = mock.MagicMock()

            with mock.patch.object(app_mod, "save_settings") as save_mock, mock.patch.object(
                ctrl, "_kick_queue"
            ) as kick_mock:
                bad_empty = ctrl.start_batch_download({"raw_text": "javascript:alert(1)\nfile:///C:/x"})
                self.assertFalse(bad_empty["ok"])
                save_mock.assert_not_called()
                kick_mock.assert_not_called()

                too_many_urls = [f"https://example.com/v/{i}" for i in range(app_mod.MAX_BATCH_URLS + 1)]
                bad_max = ctrl.start_batch_download({"urls": too_many_urls})
                self.assertFalse(bad_max["ok"])
                save_mock.assert_not_called()
                kick_mock.assert_not_called()

                batch_urls = [
                    "https://www.youtube.com/watch?v=11111111111",
                    "https://www.youtube.com/watch?v=22222222222&list=PLabc",
                    "https://www.youtube.com/playlist?list=PLxyz",
                    "https://www.youtube.com/watch?v=11111111111",  # dup
                ]
                with mock.patch.object(ctrl._store, "_save_locked", wraps=ctrl._store._save_locked) as save_hist:
                    ok_res = ctrl.start_batch_download(
                        {
                            "urls": batch_urls,
                            "mode": "video",
                            "format": "mkv",
                            "quality": "720p",
                            "subtitles": True,
                            "subtitle_mode": "soft",
                            "subtitle_source": "local",
                            "subtitle_file": str(utf8_txt),
                            "subtitle_langs": "fa,en",
                        }
                    )
                self.assertTrue(ok_res["ok"])
                self.assertEqual(ok_res["count"], 3)
                self.assertEqual(ok_res["duplicate_count"], 1)
                self.assertEqual(save_mock.call_count, 1)
                self.assertEqual(save_hist.call_count, 1)
                kick_mock.assert_called_once()

                fifo_items = list(reversed(ctrl._store.all()))
                self.assertEqual(
                    [it.url for it in fifo_items],
                    [
                        "https://www.youtube.com/watch?v=11111111111",
                        "https://www.youtube.com/watch?v=22222222222&list=PLabc",
                        "https://www.youtube.com/playlist?list=PLxyz",
                    ],
                )
                self.assertFalse(fifo_items[0].is_playlist)
                self.assertFalse(fifo_items[1].is_playlist)
                self.assertTrue(fifo_items[2].is_playlist)
                for it in fifo_items:
                    self.assertEqual(it.subtitle_source, "video")
                    self.assertEqual(it.subtitle_file, "")
                    self.assertEqual(it.custom_filename, "")
                    self.assertEqual(it.format, "mkv")
                    self.assertEqual(it.quality, "720p")
                    self.assertEqual(it.status, "queued")


if __name__ == "__main__":
    unittest.main()
