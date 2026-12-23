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

            with mock.patch.object(app_mod, "send_to_recycle_bin", return_value=False):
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


if __name__ == "__main__":
    unittest.main()
