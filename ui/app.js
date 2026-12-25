/* MediaDrop Pro v2 — 60fps Frontend Controller (Turbo, Proxy, Smart Duplicate & Playlist Picker) */
(() => {
  const VIDEO_FORMATS = [
    { value: "mp4", label: "MP4 (Universal)" },
    { value: "mkv", label: "MKV (Fastest <1s merge)" },
    { value: "webm", label: "WEBM" },
  ];
  const VIDEO_QUALITIES = ["Best", "2160p (4K)", "1440p", "1080p", "720p", "480p", "360p"];
  const AUDIO_FORMATS = [
    { value: "mp3", label: "MP3" },
    { value: "m4a", label: "M4A (Fast)" },
    { value: "opus", label: "OPUS (Fast)" },
    { value: "flac", label: "FLAC (Lossless)" },
    { value: "wav", label: "WAV" },
  ];
  const AUDIO_QUALITIES = ["320k", "256k", "192k", "128k"];
  const SUBTITLE_FORMATS = [
    { value: "srt", label: "SRT (Universal — PotPlayer / VLC / TV)" },
    { value: "vtt", label: "VTT (WebVTT)" },
    { value: "ass", label: "ASS (Advanced SubStation)" },
  ];

  const FILTERS = [
    { id: "all", key: "filter_all" },
    { id: "downloading", key: "filter_downloading" },
    { id: "paused", key: "filter_paused" },
    { id: "completed", key: "filter_completed" },
    { id: "playlists", key: "filter_playlists" },
    { id: "audio", key: "filter_audio" },
    { id: "subtitles", key: "filter_subtitles" },
    { id: "failed", key: "filter_failed" },
  ];

  const I18N = {
    en: {
      filter_all: "All downloads",
      filter_downloading: "Downloading",
      filter_paused: "Paused",
      filter_completed: "Completed",
      filter_playlists: "Playlists",
      filter_audio: "Audio",
      filter_subtitles: "Subtitles",
      filter_failed: "Failed",
      search_placeholder: "Search downloads",
      clear_done: "Clear done",
      open_folder: "Open folder",
      new_download: "New download",
      ready: "Ready",
      ffmpeg_missing: "FFmpeg missing",
      ffmpeg_banner_text: "⚠️ FFmpeg is not installed — required for HD video, MP3 & subtitles.",
      install_ffmpeg: "Install FFmpeg (Auto)",
      install_ffmpeg_short: "Install FFmpeg",
      installing_ffmpeg: "Installing... {pct}%",
      extracting_ffmpeg: "Extracting FFmpeg...",
      ffmpeg_installed_toast: "FFmpeg installed and ready!",
      install_deno_short: "Install Deno (JS)",
      installing_deno: "Deno... {pct}%",
      extracting_deno: "Extracting Deno...",
      deno_installed_toast: "Deno JS runtime installed and ready!",
      active_n: "{n} active",
      resume_all: "▶ Resume all",
      resume_banner_one: "1 paused download saved — resume right where you left off.",
      resume_banner_many: "{n} paused downloads saved — resume right where you left off.",
      empty_title: "No downloads yet",
      empty_sub: "Press Ctrl+V anywhere to paste link(s), drop a .txt file, or click + New download.",
      empty_no_match: "No matching downloads",
      empty_no_filter: "No {label}",
      empty_try_search: "Try a different search term.",
      empty_status_hint: "Items matching this status will appear here.",
      show_all: "Show all downloads",
      turbo_label: "⚡ Turbo",
      slow_mode: "Slow mode",
      completed: "Completed",
      failed: "Failed",
      dbl_open: "Double-click to open",
      waiting_queue: "Waiting in queue...",
      paused_resume: "Paused — ready to resume",
      connecting: "Connecting...",
      playlist: "Playlist",
      subs_only_pill: "Subtitles only",
      soft_sub: "Soft-sub",
      hard_sub: "Hard-sub",
      srt_file: ".srt file",
      ctx_play: "▶  Play / Open file",
      ctx_attach_sub: "💬  Attach subtitle (Soft / Hard)...",
      ctx_explorer: "📁  Show in Explorer",
      ctx_pause: "⏸  Pause download",
      ctx_resume: "▶  Resume / Retry",
      ctx_copy: "🔗  Copy source link",
      ctx_remove: "Remove from list",
      ctx_delete: "Move file to Recycle Bin...",
      confirm_delete_title: "Move file to Recycle Bin?",
      confirm_delete_body: "This removes the item from MediaDrop and moves the downloaded file to the Windows Recycle Bin.",
      confirm_delete_pl_body: "This removes the playlist from MediaDrop and moves all {n} downloaded files to the Windows Recycle Bin.",
      confirm_delete_ok: "Move to Recycle Bin",
      confirm_cancel_title: "Cancel active download?",
      confirm_cancel_body: "This download is currently in progress. Cancel and remove it from the queue?",
      confirm_cancel_ok: "Cancel download",
      loading_playlist: "Loading playlist...",
      wait_playlist_preview: "Please wait a moment for the playlist to finish loading so you can choose videos.",
      err_invalid_url: "Please paste a valid link starting with http:// or https://",
      err_select_pl_1: "Please select at least 1 video from the playlist.",
      err_choose_local_sub: "Please choose a local subtitle file (.srt, .ass, or .vtt) or switch source to 'From video'.",
      err_select_sub_lang: "Please select at least 1 subtitle language.",
      err_download_generic: "Download error",
      pl_downloaded_pill: "Downloaded",
      pl_no_match: 'No videos match "{q}"',
      sub_no_match: "No matching languages found.",
      ready_to_dl: "Ready to download",
      n_skipped: "{n} skipped",
      updating_btn: "Updating...",
      toast_burning_hard: "Burning Hard-sub in queue...",
      toast_embedding_soft: "Embedding Soft-sub...",
      ctx_inp_paste: "📋  Paste",
      ctx_inp_copy: "📄  Copy",
      ctx_inp_cut: "✂️  Cut",
      ctx_inp_select_all: "Select all",
      ctx_inp_clear: "Clear",
      copied_link: "Link copied to clipboard",
      media_link: "Media or playlist link",
      input_single: "Single link",
      input_batch: "Batch / List",
      batch_links_label: "Links (one per line)",
      batch_links_ph: "https://www.youtube.com/watch?v=...\nhttps://www.instagram.com/reel/...\nOr drop a .txt file here",
      import_txt: "Import .txt",
      batch_1_ready: "1 link ready",
      batch_n_ready: "{n} links ready",
      batch_no_valid: "No valid links yet",
      batch_over_limit: "{n} / {max} max",
      batch_dup_skipped: "1 duplicate skipped",
      batch_dups_skipped: "{n} duplicates skipped",
      batch_inv_ignored: "{n} invalid ignored",
      batch_enter_links: "Add links to download",
      batch_too_many_btn: "Max {max} links per batch",
      batch_err_empty: "Please enter at least one valid link starting with http:// or https://",
      batch_err_too_many: "Too many links in one batch (maximum {max}).",
      batch_sub_hint: "Applied to all links in batch",
      batch_auto_switched: "Switched to Batch mode — {n} links detected",
      batch_loaded_file: "Loaded {n} link(s) from {name}",
      batch_file_no_links: "No valid links found in {name}",
      batch_drop_txt_only: "Please drop a plain text (.txt) file containing links.",
      batch_file_too_large: "File is too large (max 2 MB).",
      batch_queued_toast: "Added {n} link(s) to download queue",
      drop_overlay_text: "Drop link or .txt file to download",
      paste: "Paste",
      preview: "Preview",
      loading: "Loading...",
      preview_idle_title: "Paste a link to preview or start immediately",
      preview_idle_sub: "Supports YouTube, Instagram, direct files & 1,000+ sites",
      preview_unavailable_hint: "Preview unavailable — you can still click Start download.",
      fetching_info: "Fetching media info...",
      fetching_hint: "You can also click Start download immediately without waiting.",
      signin_yt: "Sign in to YouTube",
      opening_yt: "Opening YouTube...",
      signed_in_toast: "Signed in to YouTube!",
      yt_signin_needed_title: "YouTube sign-in required (common on VPNs)",
      yt_signin_needed_sub: "YouTube asked to verify you're not a bot. Your password is never stored and the Google session is wiped right after saving — for extra safety, using a secondary Gmail is recommended.",
      yt_privacy_title: "Before signing in to YouTube",
      yt_privacy_body: "We've designed sign-in to keep your account as safe as possible: MediaDrop never sees or stores your Google password, your Google sign-in session is wiped as soon as the window closes, and only YouTube cookies are saved encrypted locally on this PC (nothing is sent to any server).",
      yt_privacy_tip: "💡 For extra peace of mind, we recommend signing in with a secondary (non-primary) Google account.",
      yt_privacy_continue: "Continue to YouTube",
      preview_failed_title: "Could not preview link",
      load_playlist: "Load full playlist",
      single_video: "Single video only",
      already_downloaded: "Already downloaded",
      prev_downloaded: "Previously downloaded",
      archive_sub: "Recorded in your downloaded_archive.txt history.",
      open_file: "Open file",
      download_again: "Download again",
      dup_footer_hint: "Duplicate detected — click Open file or Download again.",
      turbo_active_hint: "⚡ Turbo Aria2c active",
      pl_selected: "Selected: {sel} / {tot}",
      pl_downloaded_badge: "{n} already downloaded",
      pl_all: "All",
      pl_none: "None",
      pl_invert: "Invert",
      pl_only_new: "Only new",
      pl_search_ph: "Filter playlist titles... (Shift+Click for range)",
      pl_range_ph: "Range: 1-10, 15",
      apply: "Apply",
      mode_video: "Video",
      mode_audio: "Audio only",
      mode_subs: "Subtitles only",
      format: "Format",
      sub_format: "Subtitle format",
      quality: "Quality",
      audio_track: "Audio track",
      audio_track_auto: "Auto (Best audio)",
      audio_tracks_n: "🔊 {n} tracks",
      audio_multilang: "🌐 Multi-language ({n})",
      add_subtitles: "Add subtitles (Soft / Hard)",
      trim_clip: "✂️ Trim / Clip",
      clip_start: "Start time",
      clip_end: "End time",
      clip_hint: "Format: MM:SS or HH:MM:SS — downloads only this exact segment.",
      clip_err_range: "End time must be greater than start time (e.g. 01:00 to 03:30).",
      clip_err_empty: "Please enter a start or end time for the clip (e.g. 01:20).",
      embed_cover: "Embed cover art",
      skip_existing: "Skip already downloaded",
      attach_style: "Attach style",
      source: "Source",
      from_video: "From video",
      from_computer: "From computer",
      sub_search_ph: "Search language (e.g. Persian, fa, English)...",
      sub_codes_ph: "Language codes e.g. fa,en",
      sub_file_ph: "Choose a .srt, .ass, or .vtt subtitle file...",
      browse: "Browse",
      burn_text_size: "Burn text size",
      size_small: "Small",
      size_medium: "Medium",
      size_medium_def: "Medium (Default)",
      size_large: "Large",
      hint_sub_only: "Downloads ONLY the selected subtitle file(s) — zero video or audio downloaded.",
      hint_sub_soft: "Soft-sub embeds subtitles inside the video in <1s (lossless, toggleable in PotPlayer/VLC).",
      hint_sub_hard: "Hard-sub burns 1 subtitle permanently onto video frames (re-encodes video; Persian RTL & CP1256 supported).",
      hint_sub_srt: "Saves separate .srt subtitle file(s) right next to the downloaded video.",
      file_name_opt: "File name (optional)",
      file_name_ph: "Leave blank to use original title",
      save_to_folder: "Save to folder",
      cancel: "Cancel",
      start_download: "Start download",
      dl_n_videos: "Download {n} videos",
      dl_1_video: "Download 1 video",
      dl_n_audio: "Download {n} audio files",
      dl_1_audio: "Download 1 audio file",
      dl_n_subs: "Download {n} subtitles",
      dl_1_sub: "Download 1 subtitle",
      select_at_least_1: "Select at least 1 item",
      disk_warn_low: "Low disk space: ~{est} estimated, only {free} free on target drive.",
      disk_warn_full: "Not enough disk space! ~{est} estimated exceeds {free} free on target drive.",
      settings: "Settings",
      set_tab_general: "General",
      set_tab_network: "Network & Speed",
      set_tab_accounts: "Accounts",
      set_tab_about: "About & Tools",
      set_appearance_section: "Appearance",
      theme_label: "Theme",
      theme_light: "Light",
      theme_dark: "Dark",
      theme_system: "System",
      accent_label: "Accent color",
      accent_hint: "Buttons, active tabs & progress bars",
      about_app_section: "Application & diagnostics",
      engines_section: "External engines & tools",
      engine_required: "REQUIRED",
      engine_ready: "Ready",
      engine_missing: "Missing",
      engine_ytdlp_desc: "Core media downloader engine",
      engine_ffmpeg_desc: "Audio, HD video merge & subtitles",
      engine_aria2_desc: "Multi-connection Turbo downloads",
      engine_js_desc: "JavaScript runtime for YouTube formats",
      restore_defaults: "↺ Restore defaults",
      defaults_restored_toast: "Defaults loaded — click Save settings to apply.",
      set_queue_section: "Queue & startup",
      set_vpn_section: "VPN & Proxy (v2rayN Set System Proxy)",
      refresh: "Refresh",
      proxy_mode: "Proxy mode",
      proxy_opt_system: "Auto (System Proxy / VPN / Direct)",
      proxy_opt_v2ray: "Always use local v2ray port (auto)",
      proxy_opt_custom: "Custom HTTP / SOCKS5 proxy",
      proxy_opt_direct: "Direct connection (no proxy)",
      detect_v2ray: "Detect v2ray",
      proxy_hint: "Routes yt-dlp, Aria2c Turbo connections, and thumbnails directly through your active v2ray tunnel.",
      proxy_active_lbl: "Active proxy: {lbl}",
      proxy_direct_lbl: "Direct connection (no active proxy)",
      set_yt_section: "YouTube account & cookies",
      signed_in_yt: "Signed in to YouTube",
      not_signed_in: "Not signed in",
      resignin_yt: "Re-sign in",
      sign_out: "Sign out",
      signed_out_hint: "Signed out and wiped encrypted YouTube cookies & login session.",
      yt_auth_hint: "Optional (fixes VPN bot checks). No password is stored and the Google session is wiped after saving — only YouTube cookies stay encrypted locally. Using a secondary Gmail is recommended.",
      cookie_source: "Cookie source",
      cookie_none: "None (default)",
      cookie_yt: "In-app YouTube Sign-In",
      cookie_file: "cookies.txt file...",
      pick_file: "Pick file",
      set_perf_section: "Turbo engine & network performance",
      turbo_conns: "Turbo connections per stream (Aria2c)",
      conn_4: "4 connections",
      conn_8: "8 (Best for YouTube)",
      conn_12: "12 connections",
      conn_16: "16 (Max)",
      force_ipv4: "Force IPv4 (eliminates 5–10s VPN IPv6 stalls)",
      parallel_dl: "Parallel queue downloads",
      slow_limit: "Slow mode speed limit",
      auto_resume: "Auto-resume unfinished downloads on startup",
      default_folder: "Default downloads folder",
      sub_defaults: "Subtitles defaults",
      pref_sub_langs: "Preferred language codes",
      default_hard_size: "Default Hard-sub text size",
      engines_updates: "Engines & updates",
      open_logs: "Open logs",
      check_updates: "Check for updates",
      checking_updates: "Checking...",
      download_update: "Download update",
      app_up_to_date: "You are on the latest version ({ver}).",
      app_update_avail: "New version {ver} is available on GitHub!",
      app_update_err: "Could not check for updates: {err}",
      update_ytdlp: "Update yt-dlp",
      save_settings: "Save settings",
      settings_saved: "Settings saved",
      attach_title: "Attach subtitle to video",
      how_to_attach: "How to attach",
      attach_soft_btn: "Soft-sub (Embed • <1s)",
      attach_hard_btn: "Hard-sub (Burn on video)",
      sub_source_label: "Subtitle source",
      attach_local_btn: "From computer (.srt / .ass / .vtt)",
      from_video_link: "From video link",
      sub_file_label: "Subtitle file",
      reload: "Reload",
      hard_text_size: "Hard-sub text size",
      rtl_auto_hint: "Auto-detects Persian (RTL) script and Windows-1256 encoding for crisp rendering.",
      keep_original: "Keep original video (save as a new copy)",
      attach_confirm: "Attach subtitle",
      attach_hint_soft: "Embeds subtitle track losslessly inside the video in <1s. Turn on/off anytime in PotPlayer or VLC.",
      attach_hint_hard: "Burns subtitle permanently into the video image (re-encodes video, works on every phone & TV).",
      attach_footer_soft: "Fast lossless FFmpeg muxing (<1s)",
      attach_footer_hard: "Hard-sub burn shows live progress in queue",
      turbo_on_toast: "⚡ Turbo Aria2c enabled",
      turbo_off_toast: "Turbo disabled (using standard downloader)",
      lang_switched_toast: "Language switched to English",
    },
    fa: {
      filter_all: "همه دانلودها",
      filter_downloading: "در حال دانلود",
      filter_paused: "متوقف‌شده",
      filter_completed: "تکمیل‌شده",
      filter_playlists: "پلی‌لیست‌ها",
      filter_audio: "صوتی",
      filter_subtitles: "زیرنویس‌ها",
      filter_failed: "ناموفق",
      search_placeholder: "جستجو در دانلودها",
      clear_done: "پاک کردن تکمیل‌شده‌ها",
      open_folder: "باز کردن پوشه",
      new_download: "دانلود جدید",
      ready: "آماده",
      ffmpeg_missing: "FFmpeg نصب نیست",
      ffmpeg_banner_text: "⚠️ پیش‌نیاز FFmpeg نصب نیست — برای ویدیو باکیفیت، MP3 و زیرنویس لازم است.",
      install_ffmpeg: "نصب خودکار FFmpeg",
      install_ffmpeg_short: "نصب FFmpeg",
      installing_ffmpeg: "در حال نصب... {pct}٪",
      extracting_ffmpeg: "در حال استخراج FFmpeg...",
      ffmpeg_installed_toast: "FFmpeg با موفقیت نصب و آماده شد!",
      install_deno_short: "نصب Deno (موتور JS)",
      installing_deno: "نصب Deno... {pct}٪",
      extracting_deno: "در حال استخراج Deno...",
      deno_installed_toast: "موتور جاوااسکریپت Deno نصب و آماده شد!",
      active_n: "{n} فعال",
      resume_all: "▶ ادامه همه",
      resume_banner_one: "۱ دانلود متوقف‌شده ذخیره شده — دقیقاً از ادامه دانلود کنید.",
      resume_banner_many: "{n} دانلود متوقف‌شده ذخیره شده — دقیقاً از ادامه دانلود کنید.",
      empty_title: "هنوز دانلودی ثبت نشده",
      empty_sub: "هر جای صفحه Ctrl+V بزنید، فایل .txt رها کنید، یا روی + دانلود جدید کلیک کنید.",
      empty_no_match: "دانلودی با این مشخصات پیدا نشد",
      empty_no_filter: "موردی در «{label}» نیست",
      empty_try_search: "عبارت جستجوی دیگری امتحان کنید.",
      empty_status_hint: "دانلودهای مربوط به این دسته اینجا نمایش داده می‌شوند.",
      show_all: "نمایش همه دانلودها",
      turbo_label: "⚡ توربو",
      slow_mode: "حالت آهسته",
      completed: "تکمیل شد",
      failed: "ناموفق",
      dbl_open: "دوبار کلیک برای باز کردن",
      waiting_queue: "در صف انتظار...",
      paused_resume: "متوقف — آماده ادامه",
      connecting: "در حال اتصال...",
      playlist: "پلی‌لیست",
      subs_only_pill: "فقط زیرنویس",
      soft_sub: "زیرنویس نرم",
      hard_sub: "زیرنویس چسبیده",
      srt_file: "فایل .srt",
      ctx_play: "▶  پخش / باز کردن فایل",
      ctx_attach_sub: "💬  چسباندن زیرنویس (نرم / دائم)...",
      ctx_explorer: "📁  نمایش در پوشه",
      ctx_pause: "⏸  توقف دانلود",
      ctx_resume: "▶  ادامه / تلاش مجدد",
      ctx_copy: "🔗  کپی لینک اصلی",
      ctx_remove: "حذف از لیست",
      ctx_delete: "انتقال فایل به سطل زباله...",
      confirm_delete_title: "انتقال فایل به سطل زباله؟",
      confirm_delete_body: "این مورد از لیست MediaDrop حذف شده و فایل دانلودشده به سطل زباله ویندوز (Recycle Bin) منتقل می‌شود.",
      confirm_delete_pl_body: "این پلی‌لیست از لیست MediaDrop حذف شده و هر {n} فایل دانلودشده آن به سطل زباله ویندوز منتقل می‌شوند.",
      confirm_delete_ok: "انتقال به سطل زباله",
      confirm_cancel_title: "لغو دانلود در حال اجرا؟",
      confirm_cancel_body: "این دانلود هنوز در حال انجام است. مطمئنید می‌خواهید لغو و از صف حذف شود؟",
      confirm_cancel_ok: "بله، لغو شود",
      loading_playlist: "در حال دریافت پلی‌لیست...",
      wait_playlist_preview: "لطفاً چند لحظه صبر کنید تا لیست ویدیوهای پلی‌لیست بارگذاری شود.",
      err_invalid_url: "لطفاً یک لینک معتبر با شروع http:// یا https:// وارد کنید.",
      err_select_pl_1: "لطفاً حداقل ۱ ویدیو از پلی‌لیست انتخاب کنید.",
      err_choose_local_sub: "لطفاً یک فایل زیرنویس (.srt، .ass یا .vtt) انتخاب کنید یا منبع را روی «از خود ویدیو» بگذارید.",
      err_select_sub_lang: "لطفاً حداقل ۱ زبان زیرنویس انتخاب کنید.",
      err_download_generic: "خطا در دانلود",
      pl_downloaded_pill: "دانلود شده",
      pl_no_match: 'ویدیویی مطابق «{q}» پیدا نشد',
      sub_no_match: "زبانی با این مشخصات پیدا نشد.",
      ready_to_dl: "آماده دانلود",
      n_skipped: "{n} مورد رد شد",
      updating_btn: "در حال آپدیت...",
      toast_burning_hard: "حک زیرنویس (Hard-sub) در صف شروع شد...",
      toast_embedding_soft: "در حال چسباندن زیرنویس (Soft-sub)...",
      ctx_inp_paste: "📋  پیست (چسباندن)",
      ctx_inp_copy: "📄  کپی",
      ctx_inp_cut: "✂️  برش (Cut)",
      ctx_inp_select_all: "انتخاب همه",
      ctx_inp_clear: "پاک کردن",
      copied_link: "لینک در کلیپ‌بورد کپی شد",
      media_link: "لینک ویدیو یا پلی‌لیست",
      input_single: "تک لینک",
      input_batch: "دانلود گروهی (Batch)",
      batch_links_label: "لینک‌ها (هر لینک در یک خط)",
      batch_links_ph: "https://www.youtube.com/watch?v=...\nhttps://www.instagram.com/reel/...\nیا یک فایل .txt را اینجا رها کنید",
      import_txt: "انتخاب فایل .txt",
      batch_1_ready: "۱ لینک آماده",
      batch_n_ready: "{n} لینک آماده",
      batch_no_valid: "لینک معتبری پیدا نشد",
      batch_over_limit: "{n} از حداکثر {max}",
      batch_dup_skipped: "۱ تکراری حذف شد",
      batch_dups_skipped: "{n} تکراری حذف شد",
      batch_inv_ignored: "{n} خط نامعتبر نادیده گرفته شد",
      batch_enter_links: "لینک‌ها را وارد کنید",
      batch_too_many_btn: "حداکثر {max} لینک در هر گروه",
      batch_err_empty: "لطفاً حداقل یک لینک معتبر با شروع http:// یا https:// وارد کنید.",
      batch_err_too_many: "تعداد لینک‌ها بیش از حد مجاز است (حداکثر {max} لینک).",
      batch_sub_hint: "برای همه لینک‌های گروه اعمال می‌شود",
      batch_auto_switched: "حالت گروهی فعال شد — {n} لینک شناسایی شد",
      batch_loaded_file: "{n} لینک از فایل {name} اضافه شد",
      batch_file_no_links: "لینک معتبری در فایل {name} پیدا نشد",
      batch_drop_txt_only: "لطفاً یک فایل متنی (.txt) حاوی لینک‌ها رها کنید.",
      batch_file_too_large: "حجم فایل بیش از حد مجاز است (حداکثر ۲ مگابایت).",
      batch_queued_toast: "{n} لینک به صف دانلود اضافه شد",
      drop_overlay_text: "لینک یا فایل .txt را برای دانلود رها کنید",
      paste: "پیست",
      preview: "پیش‌نمایش",
      loading: "در حال دریافت...",
      preview_idle_title: "لینک را پیست کنید یا مستقیم دانلود را شروع کنید",
      preview_idle_sub: "پشتیبانی از یوتیوب، اینستاگرام، لینک مستقیم و بیش از ۱۰۰۰ سایت دیگر",
      preview_unavailable_hint: "پیش‌نمایش در دسترس نیست — می‌توانید مستقیم دانلود را شروع کنید.",
      fetching_info: "در حال دریافت اطلاعات...",
      fetching_hint: "بدون صبر کردن هم می‌توانید دکمه شروع دانلود را بزنید.",
      signin_yt: "ورود به حساب یوتیوب",
      opening_yt: "در حال باز کردن یوتیوب...",
      signed_in_toast: "ورود به حساب یوتیوب انجام شد!",
      yt_signin_needed_title: "نیاز به ورود به حساب یوتیوب (معمول روی VPN)",
      yt_signin_needed_sub: "یوتیوب برای اطمینان از ربات نبودن، ورود به اکانت می‌خواهد. هیچ رمزی ذخیره نمی‌شود و نشست گوگل بلافاصله پس از ورود پاک می‌گردد — برای اطمینان بیشتر، استفاده از یک جیمیل غیر اصلی پیشنهاد می‌شود.",
      yt_privacy_title: "نکته امنیتی قبل از ورود به یوتیوب",
      yt_privacy_body: "تلاش شده اطلاعات حساب شما تا جای ممکن امن و محفوظ بماند: MediaDrop هیچ دسترسی به رمز جیمیل شما ندارد و رمزی ذخیره نمی‌کند، نشست ورود گوگل بلافاصله پس از بستن پنجره پاک می‌شود و فقط کوکی یوتیوب به‌صورت رمزنگاری‌شده روی همین سیستم ذخیره می‌گردد (هیچ اطلاعاتی به هیچ سروری ارسال نمی‌شود).",
      yt_privacy_tip: "💡 با این حال، برای خیال راحت‌تر پیشنهاد می‌کنیم با یک جیمیل فرعی (غیر اصلی) وارد شوید.",
      yt_privacy_continue: "ادامه و ورود به یوتیوب",
      preview_failed_title: "خطا در پیش‌نمایش لینک",
      load_playlist: "نمایش کل پلی‌لیست",
      single_video: "فقط همین ویدیو",
      already_downloaded: "قبلاً دانلود شده",
      prev_downloaded: "قبلاً دانلود شده",
      archive_sub: "در تاریخچه downloaded_archive.txt ثبت شده است.",
      open_file: "باز کردن فایل",
      download_again: "دانلود مجدد",
      dup_footer_hint: "فایل تکراری است — می‌توانید فایل را باز کنید یا دوباره دانلود کنید.",
      turbo_active_hint: "⚡ موتور توربو Aria2c فعال است",
      pl_selected: "انتخاب‌شده: {sel} از {tot}",
      pl_downloaded_badge: "{n} مورد قبلاً دانلود شده",
      pl_all: "همه",
      pl_none: "هیچ‌کدام",
      pl_invert: "معکوس",
      pl_only_new: "فقط جدیدها",
      pl_search_ph: "جستجو در عنوان ویدیوها... (Shift+Click برای بازه)",
      pl_range_ph: "بازه: 1-10, 15",
      apply: "اعمال",
      mode_video: "ویدیو",
      mode_audio: "فقط صدا",
      mode_subs: "فقط زیرنویس",
      format: "فرمت",
      sub_format: "فرمت زیرنویس",
      quality: "کیفیت",
      audio_track: "فایل صوتی ویدیو (تراک صدا)",
      audio_track_auto: "خودکار (بهترین صدا)",
      audio_tracks_n: "🔊 {n} تراک صدا",
      audio_multilang: "🌐 چندزبانه ({n} تراک)",
      add_subtitles: "افزودن زیرنویس (نرم / دائم)",
      trim_clip: "✂️ برش زمانی (کلیپ)",
      clip_start: "زمان شروع",
      clip_end: "زمان پایان",
      clip_hint: "فرمت: MM:SS یا HH:MM:SS — فقط همین بخش از ویدیو دانلود می‌شود.",
      clip_err_range: "زمان پایان باید از زمان شروع بیشتر باشد (مثلاً 01:00 تا 03:30).",
      clip_err_empty: "لطفاً زمان شروع یا پایان برش را وارد کنید (مثلاً 01:20).",
      embed_cover: "چسباندن کاور ویدیو",
      skip_existing: "رد کردن فایل‌های قبلاً دانلودشده",
      attach_style: "نوع چسباندن",
      source: "منبع زیرنویس",
      from_video: "از خود ویدیو",
      from_computer: "از کامپیوتر",
      sub_search_ph: "جستجوی زبان (مثلاً فارسی، fa، English)...",
      sub_codes_ph: "کد زبان‌ها مثلاً fa,en",
      sub_file_ph: "یک فایل زیرنویس .srt، .ass یا .vtt انتخاب کنید...",
      browse: "انتخاب",
      burn_text_size: "اندازه فونت زیرنویس",
      size_small: "کوچک",
      size_medium: "متوسط",
      size_medium_def: "متوسط (پیش‌فرض)",
      size_large: "بزرگ",
      hint_sub_only: "فقط فایل زیرنویس انتخاب‌شده دانلود می‌شود — بدون دانلود ویدیو یا صدا.",
      hint_sub_soft: "زیرنویس نرم زیر ۱ ثانیه داخل ویدیو قرار می‌گیرد (بدون افت کیفیت، قابل خاموش/روشن در پلیر).",
      hint_sub_hard: "زیرنویس دائم روی تصویر حک می‌شود (پشتیبانی کامل از فارسی راست‌به‌چپ و انکدینگ CP1256).",
      hint_sub_srt: "فایل زیرنویس .srt جداگانه کنار فایل ویدیو ذخیره می‌شود.",
      file_name_opt: "نام فایل (اختیاری)",
      file_name_ph: "خالی بگذارید تا از عنوان اصلی استفاده شود",
      save_to_folder: "پوشه ذخیره‌سازی",
      cancel: "انصراف",
      start_download: "شروع دانلود",
      dl_n_videos: "دانلود {n} ویدیو",
      dl_1_video: "دانلود ۱ ویدیو",
      dl_n_audio: "دانلود {n} فایل صوتی",
      dl_1_audio: "دانلود ۱ فایل صوتی",
      dl_n_subs: "دانلود {n} زیرنویس",
      dl_1_sub: "دانلود ۱ زیرنویس",
      select_at_least_1: "حداقل ۱ مورد انتخاب کنید",
      disk_warn_low: "هشدار کمبود فضای دیسک: حجم تخمینی ~{est} است و فقط {free} فضای خالی دارید.",
      disk_warn_full: "فضای دیسک کافی نیست! حجم تخمینی ~{est} بیشتر از {free} فضای خالی این درایو است.",
      settings: "تنظیمات",
      set_tab_general: "عمومی",
      set_tab_network: "شبکه و سرعت",
      set_tab_accounts: "حساب‌ها",
      set_tab_about: "درباره و ابزارها",
      set_appearance_section: "ظاهر برنامه",
      theme_label: "تم رنگی",
      theme_light: "روشن",
      theme_dark: "تیره",
      theme_system: "سیستم",
      accent_label: "رنگ اصلی",
      accent_hint: "دکمه‌ها، تب‌های فعال و نوار پیشرفت",
      about_app_section: "برنامه و عیب‌یابی",
      engines_section: "موتورها و ابزارهای جانبی",
      engine_required: "ضروری",
      engine_ready: "آماده",
      engine_missing: "نصب نشده",
      engine_ytdlp_desc: "موتور اصلی دانلود ویدیو و صدا",
      engine_ffmpeg_desc: "ادغام ویدیو HD، تبدیل صدا و زیرنویس",
      engine_aria2_desc: "دانلود چنداتصالی با سرعت بالا",
      engine_js_desc: "موتور جاوااسکریپت برای فرمت‌های یوتیوب",
      restore_defaults: "↺ بازگشت به پیش‌فرض",
      defaults_restored_toast: "تنظیمات پیش‌فرض بارگذاری شد — برای اعمال، ذخیره را بزنید.",
      set_queue_section: "صف دانلود و شروع",
      set_vpn_section: "فیلترشکن و پروکسی (v2rayN Set System Proxy)",
      refresh: "بروزرسانی",
      proxy_mode: "حالت پروکسی",
      proxy_opt_system: "خودکار (System Proxy / VPN / مستقیم)",
      proxy_opt_v2ray: "استفاده خودکار از پورت محلی v2ray",
      proxy_opt_custom: "پروکسی دستی HTTP / SOCKS5",
      proxy_opt_direct: "اتصال مستقیم (بدون پروکسی)",
      detect_v2ray: "شناسایی v2ray",
      proxy_hint: "اتصال‌های yt-dlp، موتور توربو Aria2c و کاورها را مستقیم از تونل v2ray عبور می‌دهد.",
      proxy_active_lbl: "پروکسی فعال: {lbl}",
      proxy_direct_lbl: "اتصال مستقیم (بدون پروکسی فعال)",
      set_yt_section: "حساب یوتیوب و کوکی‌ها",
      signed_in_yt: "وارد حساب یوتیوب شده‌اید",
      not_signed_in: "وارد نشده‌اید",
      resignin_yt: "ورود مجدد",
      sign_out: "خروج",
      signed_out_hint: "خارج شدید؛ کوکی رمزنگاری‌شده یوتیوب و نشست ورود پاک شد.",
      yt_auth_hint: "اختیاری (برای رفع خطای ربات VPN). هیچ رمزی ذخیره نمی‌شود و نشست گوگل بلافاصله پاک می‌گردد؛ فقط کوکی یوتیوب به‌صورت رمزنگاری‌شده روی همین سیستم می‌ماند. استفاده از جیمیل غیر اصلی پیشنهاد می‌شود.",
      cookie_source: "منبع کوکی",
      cookie_none: "هیچ‌کدام (پیش‌فرض)",
      cookie_yt: "ورود داخلی یوتیوب",
      cookie_file: "فایل cookies.txt...",
      pick_file: "انتخاب فایل",
      set_perf_section: "موتور توربو و عملکرد شبکه",
      turbo_conns: "تعداد اتصال همزمان توربو (Aria2c)",
      conn_4: "۴ اتصال",
      conn_8: "۸ اتصال (بهترین برای یوتیوب)",
      conn_12: "۱۲ اتصال",
      conn_16: "۱۶ اتصال (حداکثر)",
      force_ipv4: "اجبار به IPv4 (حذف مکث ۵ تا ۱۰ ثانیه‌ای IPv6 روی VPN)",
      parallel_dl: "تعداد دانلود همزمان در صف",
      slow_limit: "محدودیت سرعت حالت آهسته",
      auto_resume: "ادامه خودکار دانلودهای ناتمام هنگام باز شدن برنامه",
      default_folder: "پوشه پیش‌فرض دانلودها",
      sub_defaults: "تنظیمات پیش‌فرض زیرنویس",
      pref_sub_langs: "کد زبان‌های ترجیحی",
      default_hard_size: "اندازه فونت پیش‌فرض Hard-sub",
      engines_updates: "موتورها و آپدیت",
      open_logs: "باز کردن لاگ‌ها",
      check_updates: "بررسی آپدیت برنامه",
      checking_updates: "در حال بررسی...",
      download_update: "دانلود نسخه جدید",
      app_up_to_date: "شما از آخرین نسخه ({ver}) استفاده می‌کنید.",
      app_update_avail: "نسخه جدید {ver} در گیت‌هاب منتشر شده است!",
      app_update_err: "خطا در بررسی آپدیت: {err}",
      update_ytdlp: "آپدیت yt-dlp",
      save_settings: "ذخیره تنظیمات",
      settings_saved: "تنظیمات ذخیره شد",
      attach_title: "چسباندن زیرنویس به ویدیو",
      how_to_attach: "روش چسباندن",
      attach_soft_btn: "Soft-sub (زیر ۱ ثانیه • قابل تنظیم)",
      attach_hard_btn: "Hard-sub (حک دائم روی تصویر)",
      sub_source_label: "منبع زیرنویس",
      attach_local_btn: "از کامپیوتر (.srt / .ass / .vtt)",
      from_video_link: "از لینک ویدیو",
      sub_file_label: "فایل زیرنویس",
      reload: "بارگذاری مجدد",
      hard_text_size: "اندازه فونت Hard-sub",
      rtl_auto_hint: "تشخیص خودکار زبان فارسی (راست‌به‌چپ) و تبدیل انکدینگ Windows-1256 برای نمایش بی‌نقص.",
      keep_original: "نگه داشتن ویدیوی اصلی (ذخیره در فایل جدید)",
      attach_confirm: "چسباندن زیرنویس",
      attach_hint_soft: "زیرنویس را زیر ۱ ثانیه و بدون افت کیفیت داخل فایل ویدیو قرار می‌دهد (قابل روشن/خاموش در PotPlayer و VLC).",
      attach_hint_hard: "زیرنویس را به‌طور دائم روی تصویر ویدیو حک می‌کند (قابل پخش در همه گوشی‌ها و تلویزیون‌ها).",
      attach_footer_soft: "ادغام سریع و بدون افت کیفیت با FFmpeg",
      attach_footer_hard: "پیشرفت حک زیرنویس به‌صورت زنده در صف نمایش داده می‌شود",
      turbo_on_toast: "⚡ موتور توربو Aria2c فعال شد",
      turbo_off_toast: "توربو خاموش شد (استفاده از موتور عادی)",
      lang_switched_toast: "زبان برنامه به فارسی تغییر کرد",
    },
  };

  function currentLang() {
    return (state.settings && state.settings.language === "fa") ? "fa" : "en";
  }

  function t(key, vars) {
    const lang = currentLang();
    let str = (I18N[lang] && I18N[lang][key]) || (I18N.en && I18N.en[key]) || key;
    if (vars) {
      Object.keys(vars).forEach((k) => {
        str = str.replace(new RegExp(`\\{${k}\\}`, "g"), String(vars[k]));
      });
    }
    return str;
  }

  function localizeBackendText(raw) {
    const s = String(raw || "").trim();
    if (!s || currentLang() !== "fa") return s;

    // Status details & progress messages
    if (s === "Completed") return "تکمیل شد";
    if (s === "Starting...") return "در حال شروع...";
    if (s === "Resuming...") return "در حال ادامه دانلود...";
    if (s === "Connecting...") return "در حال اتصال...";
    if (s === "Downloading...") return "در حال دانلود...";
    if (s === "Paused — ready to resume") return "متوقف — آماده ادامه";
    if (s === "Paused on close — ready to resume") return "متوقف هنگام خروج — آماده ادامه";
    if (s === "Preparing subtitle...") return "در حال آماده‌سازی زیرنویس...";
    if (s === "Downloading subtitle...") return "در حال دانلود زیرنویس...";
    if (s === "Downloading playlist subtitles...") return "در حال دانلود زیرنویس‌های پلی‌لیست...";
    if (s === "Fetching subtitles...") return "در حال دریافت زیرنویس...";
    if (s === "Embedding subtitle (Soft-sub)...") return "در حال چسباندن زیرنویس نرم (Soft-sub)...";
    if (s === "Burning subtitle (Hard-sub)...") return "در حال حک زیرنویس روی ویدیو (Hard-sub)...";
    if (s === "Finalizing Hard-sub...") return "در حال نهایی‌سازی Hard-sub...";
    if (s === "Merging streams (<1s)...") return "در حال ادغام تصویر و صدا (<۱ ثانیه)...";
    if (s === "Finalizing file...") return "در حال نهایی‌سازی فایل...";
    if (s === "Finalizing audio...") return "در حال نهایی‌سازی صدا...";
    if (s === "Finalizing...") return "در حال نهایی‌سازی...";
    if (s === "Converting audio...") return "در حال تبدیل فرمت صوتی...";
    if (s === "Embedding cover art...") return "در حال افزودن کاور...";
    if (s === "Preparing subtitles...") return "در حال آماده‌سازی زیرنویس‌ها...";
    if (s === "Stream 1/2 (Video)...") return "جریان ۱ از ۲ (ویدیو)...";
    if (s === "Stream 2/2 (Audio)...") return "جریان ۲ از ۲ (صدا)...";

    let m;
    if ((m = s.match(/^Connecting \((.+)\)\.\.\.$/))) return `در حال اتصال (${m[1]})...`;
    if ((m = s.match(/^Turbo (\d+x) • Video \+ Audio$/))) return `توربو ${m[1]} • ویدیو + صدا`;
    if ((m = s.match(/^Turbo (\d+x) • Downloading\.\.\.$/))) return `توربو ${m[1]} • در حال دانلود...`;
    if ((m = s.match(/^Burning subtitle \(Hard-sub (\d+)%\)\.\.\.$/))) return `در حال حک زیرنویس (Hard-sub ${m[1]}٪)...`;
    if ((m = s.match(/^Downloading ([A-Z0-9]+) subtitle\.\.\.$/))) return `در حال دانلود زیرنویس ${m[1]}...`;
    if ((m = s.match(/^Downloading subtitle \((.+)\) — waiting for YouTube\.\.\.$/))) return `دانلود زیرنویس (${m[1]}) — در انتظار پاسخ یوتیوب...`;

    // Warnings
    if ((m = s.match(/^(\d+) playlist video\(s\) failed$/))) return `${m[1]} ویدیو از پلی‌لیست ناموفق بود`;
    if ((m = s.match(/^(\d+) playlist subtitle\(s\) failed$/))) return `${m[1]} زیرنویس از پلی‌لیست ناموفق بود`;
    if (s === "Subtitle download failed — right-click to attach") return "دانلود زیرنویس ناموفق بود — برای چسباندن راست‌کلیک کنید";
    if (s === "Subtitle attach failed — right-click to attach") return "چسباندن زیرنویس ناموفق بود — برای تلاش مجدد راست‌کلیک کنید";
    if (s.startsWith("Attach subtitle failed:")) return `خطا در چسباندن زیرنویس: ${s.slice(23).trim()}`;

    // Friendly backend errors
    if (s.startsWith("Needs YouTube sign-in")) return "نیاز به ورود به حساب یوتیوب — از ⚙ وارد شوید";
    if (s.startsWith("Login required for this site")) return "این سایت نیاز به ورود دارد — در ⚙ تنظیمات، کوکی مرورگر را انتخاب کنید";
    if (s.startsWith("Server temporarily unavailable")) return "سرور موقتاً در دسترس نیست (خطای 5xx) — کمی بعد دوباره تلاش کنید";
    if (s.startsWith("Not enough disk space")) return "فضای خالی دیسک کافی نیست";
    if (s.startsWith("Media not found (404)")) return "لینک یا رسانه پیدا نشد (خطای 404)";
    if (s.startsWith("Selected quality or audio track is unavailable")) return "کیفیت یا تراک صدای انتخابی موجود نیست — حالت خودکار را امتحان کنید";
    if (s.startsWith("Private video")) return "ویدیو خصوصی است (عدم دسترسی)";
    if (s.startsWith("DRM-protected")) return "این ویدیو دارای قفل DRM است و پشتیبانی نمی‌شود";
    if (s.startsWith("Temporarily rate-limited")) return "محدودیت موقت درخواست (خطای 429) — چند ثانیه بعد دوباره تلاش کنید";
    if (s === "Video unavailable") return "ویدیو در دسترس نیست";
    if (s.startsWith("Network/Proxy dropped")) return "اتصال اینترنت یا پروکسی قطع شد — VPN را چک کرده و ↻ را بزنید";
    if (s.startsWith("Recycle Bin is not supported")) return "سطل زباله روی درایو شبکه یا فلش پشتیبانی نمی‌شود — فایل‌ها برای امنیت نگه داشته شدند.";
    if (s.startsWith("Could not move file")) return "انتقال فایل به سطل زباله ممکن نشد (شاید فایل در برنامه دیگری باز است). فایل حفظ شد.";
    if (s.startsWith("All playlist items failed")) return "دانلود هیچ‌یک از ویدیوهای پلی‌لیست موفق نبود.";
    if (s.startsWith("YouTube blocked this auto-translated subtitle")) return "یوتیوب موقتاً این زیرنویس ترجمه‌شده را محدود کرد (429) — چند ثانیه بعد دوباره تلاش کنید.";
    if (s === "File is too large (max 2 MB).") return "حجم فایل بیش از حد مجاز است (حداکثر ۲ مگابایت).";
    if (s === "Please choose a plain text (.txt) file.") return "لطفاً یک فایل متنی (.txt) انتخاب کنید.";
    if (s === "Please enter at least one valid http:// or https:// link.") return "لطفاً حداقل یک لینک معتبر با شروع http:// یا https:// وارد کنید.";
    if ((m = s.match(/^Too many links in one batch \(maximum (\d+)\)\.$/))) return `تعداد لینک‌ها بیش از حد مجاز است (حداکثر ${m[1]} لینک).`;

    return s;
  }

  function applyLanguage(lang) {
    const clean = lang === "fa" ? "fa" : "en";
    document.documentElement.lang = clean;
    document.documentElement.dir = clean === "fa" ? "rtl" : "ltr";
    const langText = $("langBtnText");
    if (langText) langText.textContent = clean === "fa" ? "EN" : "فارسی";

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key);
    });
    document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
      const key = el.getAttribute("data-i18n-ph");
      if (key) el.setAttribute("placeholder", t(key));
    });
    if ($("openFolderBtn")) $("openFolderBtn").title = t("open_folder");
    if ($("clearDoneBtn")) $("clearDoneBtn").title = t("clear_done");
    if ($("newDownloadBtn")) $("newDownloadBtn").title = `${t("new_download")} (Ctrl+N)`;
    if ($("settingsBtn")) $("settingsBtn").title = t("settings");
    if ($("newModal") && $("newModal").classList.contains("open") && state.newInputMode === "batch") {
      renderBatchSummaryUI();
      renderNewSubPanel();
    }
  }

  const ICONS = {
    sun: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>`,
    moon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`,
    pause: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>`,
    play: `<svg viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>`,
    retry: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>`,
    folder: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
    trash: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>`,
    close: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
    check: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`,
    alert: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
    video: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polygon points="5 3 19 12 5 21 5 3"/></svg>`,
    audio: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`,
  };

  const PREVIEW_ART = {
    video: `<svg class="preview-art" viewBox="0 0 104 58" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="mdVidBg" x1="0" y1="0" x2="104" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#D97706" stop-opacity="0.16"/>
          <stop offset="100%" stop-color="#16A34A" stop-opacity="0.08"/>
        </linearGradient>
        <linearGradient id="mdAmber" x1="36" y1="12" x2="68" y2="44" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#F59E0B"/>
          <stop offset="100%" stop-color="#D97706"/>
        </linearGradient>
      </defs>
      <rect width="104" height="58" fill="url(#mdVidBg)"/>
      <rect x="8" y="8" width="88" height="34" rx="5" stroke="currentColor" stroke-opacity="0.16" stroke-width="1" stroke-dasharray="3 3"/>
      <circle cx="88" cy="14" r="2.6" fill="#16A34A" opacity="0.85"/>
      <rect x="37" y="13" width="30" height="24" rx="7" fill="url(#mdAmber)"/>
      <polygon points="49,20 59,25 49,30" fill="#FFFFFF"/>
      <rect x="14" y="47" width="76" height="3.2" rx="1.6" fill="currentColor" fill-opacity="0.14"/>
      <rect x="14" y="47" width="32" height="3.2" rx="1.6" fill="#D97706" opacity="0.85"/>
      <circle cx="46" cy="48.6" r="2.6" fill="#D97706"/>
    </svg>`,
    audio: `<svg class="preview-art" viewBox="0 0 104 58" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="mdAudBg" x1="0" y1="0" x2="104" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#D97706" stop-opacity="0.16"/>
          <stop offset="100%" stop-color="#F59E0B" stop-opacity="0.06"/>
        </linearGradient>
      </defs>
      <rect width="104" height="58" fill="url(#mdAudBg)"/>
      <rect x="14" y="25" width="3.5" height="8" rx="1.75" fill="#D97706" opacity="0.38"/>
      <rect x="21" y="19" width="3.5" height="20" rx="1.75" fill="#D97706" opacity="0.55"/>
      <rect x="28" y="23" width="3.5" height="12" rx="1.75" fill="#D97706" opacity="0.45"/>
      <rect x="72.5" y="23" width="3.5" height="12" rx="1.75" fill="#D97706" opacity="0.45"/>
      <rect x="79.5" y="18" width="3.5" height="22" rx="1.75" fill="#D97706" opacity="0.55"/>
      <rect x="86.5" y="25" width="3.5" height="8" rx="1.75" fill="#D97706" opacity="0.38"/>
      <circle cx="52" cy="29" r="14" fill="#D97706"/>
      <path d="M49 34V24.5L57.5 23V32.5" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="47.2" cy="34" r="2.2" fill="#FFFFFF"/>
      <circle cx="55.7" cy="32.5" r="2.2" fill="#FFFFFF"/>
    </svg>`,
    subtitles: `<svg class="preview-art" viewBox="0 0 104 58" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="mdSubBg" x1="0" y1="0" x2="104" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#16A34A" stop-opacity="0.14"/>
          <stop offset="100%" stop-color="#D97706" stop-opacity="0.12"/>
        </linearGradient>
      </defs>
      <rect width="104" height="58" fill="url(#mdSubBg)"/>
      <rect x="14" y="10" width="76" height="38" rx="6" stroke="currentColor" stroke-opacity="0.18" stroke-width="1.2"/>
      <rect x="37" y="16" width="30" height="12" rx="4" fill="#D97706"/>
      <text x="52" y="25" text-anchor="middle" fill="#FFFFFF" font-size="8.5" font-weight="700" font-family="Segoe UI, sans-serif">CC</text>
      <rect x="24" y="34" width="56" height="3.5" rx="1.75" fill="#16A34A" opacity="0.8"/>
      <rect x="32" y="40" width="40" height="3" rx="1.5" fill="currentColor" fill-opacity="0.28"/>
    </svg>`,
  };

  function getPreviewPlaceholderSvg() {
    return PREVIEW_ART[state.newMode] || PREVIEW_ART.video;
  }

  const state = {
    settings: null,
    items: [],
    engine: {
      ffmpeg_ok: true,
      ffmpeg_ver: "",
      aria2_ok: true,
      aria2_ver: "",
      js_ok: true,
      js_ver: "",
      ytdlp_ver: "",
      signed_in: false,
      disk_free: "",
      disk_free_bytes: 0,
      proxy_active: false,
      proxy_label: "Direct",
    },
    activeFilter: "all",
    searchQuery: "",
    settingsTab: "general",
    settingsDraftTheme: "light",
    settingsDraftAccent: "amber",
    bannerDismissed: false,
    newInputMode: "single",   // "single" | "batch"
    newMode: "video",
    tabPrefs: {
      video: { format: "mp4", quality: "1080p", audioTrack: "auto", subs: false, thumb: false, clip: false },
      audio: { format: "mp3", quality: "320k", thumb: true, clip: false },
      subtitles: { format: "srt" },
    },
    wantPlaylist: null,
    fetchedInfo: null,
    duplicateInfo: null,
    previewThumbPath: "",
    previewThumbData: "",
    playlistEntries: [],
    selectedIndices: new Set(),
    plSearch: "",
    lastClickedPlPos: -1,
    fetchSeq: 0,
    rowEls: new Map(),
    pendingActions: new Map(),
    // New Download subtitle picker state
    newSubMode: "soft",       // "soft" | "hard" | "separate"
    newSubSource: "video",    // "video" | "local"
    newSubFontSize: "medium", // "small" | "medium" | "large"
    newSubAvailable: [],      // [{code, name, auto}]
    newSubSelected: new Set(),
    newSubSearch: "",
    availableQualities: [],   // Dynamic per-video qualities e.g. ["Best", "1080p", "720p", "480p", "360p"]
    qualitySizes: {},         // Exact/approx bytes per quality label e.g. {"1080p": 142000000}
    availableAudioTracks: [], // Selectable per-video audio tracks (languages / codecs / bitrates)
    targetDriveFreeBytes: 0,  // Live free space on currently chosen save_dir drive
    // Attach Subtitle modal state (right-click on completed video)
    attachItem: null,
    attachMode: "soft",       // "soft" | "hard"
    attachSource: "local",    // "local" | "video"
    attachFontSize: "medium",
    attachAvailable: [],
    attachSelected: new Set(),
    attachSearch: "",
    attachFetchedUrl: "",
  };

  const $ = (id) => document.getElementById(id);

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 2400);
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let val = bytes;
    for (let i = 0; i < units.length; i++) {
      if (val < 1024 || i === units.length - 1) {
        return i === 0 ? `${Math.round(val)} B` : `${val.toFixed(1)} ${units[i]}`;
      }
      val /= 1024;
    }
    return "";
  }

  function formatSpeed(bps, unit) {
    if (!bps || bps <= 0) return "";
    if (unit === "Mbps") {
      const mbps = (bps * 8) / 1_000_000;
      return mbps < 1 ? `${Math.round((bps * 8) / 1000)} Kbps` : `${mbps.toFixed(1)} Mbps`;
    }
    const mbs = bps / (1024 * 1024);
    return mbs < 1 ? `${Math.round(bps / 1024)} KB/s` : `${mbs.toFixed(1)} MB/s`;
  }

  function formatEta(sec) {
    if (sec === null || sec === undefined || sec < 0) return "";
    const total = Math.round(sec);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
  }

  function formatDuration(sec) {
    if (!sec || sec <= 0) return "";
    const total = Math.round(sec);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
  }

  function matchesFilter(it, filterId) {
    switch (filterId) {
      case "downloading": return it.status === "downloading" || it.status === "queued";
      case "paused": return it.status === "paused";
      case "completed": return it.status === "completed";
      case "playlists": return !!it.is_playlist;
      case "audio": return it.mode === "audio";
      case "subtitles": return it.mode === "subtitles";
      case "failed": return it.status === "failed";
      default: return true;
    }
  }

  function matchesSearch(it, q) {
    if (!q) return true;
    const hay = `${it.title} ${it.channel} ${it.url} ${it.format} ${it.quality}`.toLowerCase();
    return hay.includes(q);
  }

  /* ---------------- GPU Sliding Pill Indicator for All Segmented Controls ---------------- */
  const _segResizeObs = typeof ResizeObserver === "function"
    ? new ResizeObserver((entries) => {
        entries.forEach((ent) => syncSegmentedSlider(ent.target, false));
      })
    : null;

  function syncSegmentedSlider(segEl, animate = true) {
    if (!segEl) return;
    let slider = segEl.querySelector(":scope > .seg-slider");
    if (!slider) {
      slider = document.createElement("span");
      slider.className = "seg-slider";
      slider.setAttribute("aria-hidden", "true");
      segEl.insertBefore(slider, segEl.firstChild);
      segEl.classList.add("has-slider");
      if (_segResizeObs) _segResizeObs.observe(segEl);
    }
    const active = segEl.querySelector(":scope > .seg-btn.active");
    if (!active || active.offsetWidth <= 0) {
      return;
    }
    if (!animate) slider.classList.add("no-anim");
    slider.style.width = `${active.offsetWidth}px`;
    slider.style.transform = `translate3d(${active.offsetLeft}px, 0, 0)`;
    slider.style.opacity = "1";
    if (!animate) {
      void slider.offsetWidth;
      slider.classList.remove("no-anim");
    }
  }

  function refreshAllSegmentedSliders(animate = false) {
    document.querySelectorAll(".segmented").forEach((seg) => syncSegmentedSlider(seg, animate));
  }

  let activeThemeVT = null;

  const VALID_ACCENTS = ["amber", "slate", "blue", "green", "purple", "rose", "teal"];

  function resolveEffectiveTheme(themePref) {
    const t = String(themePref || "light").toLowerCase();
    if (t === "system") {
      return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light";
    }
    return t === "dark" ? "dark" : "light";
  }

  function applyAccentColor(accent) {
    const valid = VALID_ACCENTS.includes(accent) ? accent : "amber";
    document.documentElement.setAttribute("data-accent", valid);
  }

  function applyTheme(themePref, animate = false, originEl = null) {
    const theme = resolveEffectiveTheme(themePref);
    const cur = document.documentElement.getAttribute("data-theme");
    const doApply = () => {
      document.documentElement.setAttribute("data-theme", theme);
      const btn = $("themeBtn");
      btn.innerHTML = theme === "dark" ? ICONS.moon : ICONS.sun;
      if (animate) {
        btn.classList.remove("popping");
        void btn.offsetWidth;
        btn.classList.add("popping");
      }
    };

    if (!animate || cur === theme) {
      if (cur !== theme || !$("themeBtn").innerHTML) doApply();
      return;
    }

    // Pure GPU-composited opacity cross-fade via View Transitions API:
    // Zero software clip-path rasterization = rock-solid 60fps even on weak laptops, safe on rapid clicks!
    const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (typeof document.startViewTransition === "function" && !reduceMotion && !document.hidden) {
      if (activeThemeVT) {
        try { activeThemeVT.skipTransition(); } catch (_) {}
        activeThemeVT = null;
      }
      try {
        const vt = document.startViewTransition(() => {
          doApply();
        });
        activeThemeVT = vt;
        vt.finished.finally(() => {
          if (activeThemeVT === vt) activeThemeVT = null;
        });
        return;
      } catch (_) {}
    }

    // Lightweight CSS fallback
    document.documentElement.classList.add("theme-anim");
    doApply();
    clearTimeout(applyTheme._t);
    applyTheme._t = setTimeout(() => document.documentElement.classList.remove("theme-anim"), 280);
  }

  /* ---------------- Top & Bottom Bars ---------------- */
  function renderTopAndBottomBars() {
    if (!state.settings) return;
    applyLanguage(state.settings.language || "en");

    const counts = {};
    FILTERS.forEach((f) => {
      counts[f.id] = state.items.filter((it) => matchesFilter(it, f.id)).length;
    });
    const curFilter = FILTERS.find((f) => f.id === state.activeFilter) || FILTERS[0];
    $("filterLabel").textContent = t(curFilter.key);
    $("filterCount").textContent = counts[curFilter.id] || 0;

    const menu = $("filterMenu");
    const curLang = currentLang();
    if (menu.dataset.builtLang !== curLang || menu.children.length !== FILTERS.length) {
      menu.dataset.builtLang = curLang;
      menu.innerHTML = "";
      FILTERS.forEach((f) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.dataset.filterId = f.id;
        btn.className = "dropdown-item" + (f.id === state.activeFilter ? " active" : "");
        btn.innerHTML = `<span class="dd-label">${escapeHtml(t(f.key))}</span><span class="count-pill">${counts[f.id]}</span>`;
        btn.onclick = () => {
          state.activeFilter = f.id;
          menu.classList.remove("open");
          $("filterBtn").classList.remove("menu-open");
          renderAll();
        };
        menu.appendChild(btn);
      });
    } else {
      // Update counts and active state in-place so open dropdown clicks are never lost during live ticks
      for (let i = 0; i < menu.children.length; i++) {
        const btn = menu.children[i];
        const fid = btn.dataset.filterId;
        btn.classList.toggle("active", fid === state.activeFilter);
        const pill = btn.querySelector(".count-pill");
        const nextVal = String(counts[fid] || 0);
        if (pill && pill.textContent !== nextVal) pill.textContent = nextVal;
      }
    }

    $("clearDoneBtn").style.display = counts.completed > 0 ? "inline-flex" : "none";

    // Engine, Auth & Live Proxy Pill
    const activeCount = state.items.filter((it) => it.status === "downloading").length;
    $("dotEngine").className = "dot " + (!state.engine.ffmpeg_ok ? "dot-red" : activeCount > 0 ? "dot-green dot-pulse" : "dot-green");
    $("dotAuth").className = "dot " + (state.engine.signed_in ? "dot-green" : "dot-orange");
    $("statusPillText").textContent = !state.engine.ffmpeg_ok
      ? t("ffmpeg_missing")
      : activeCount > 0
      ? t("active_n", { n: activeCount })
      : t("ready");

    const proxyBadge = $("proxyBadge");
    if (state.engine.proxy_active) {
      proxyBadge.textContent = "VPN";
      proxyBadge.title = `Proxy: ${state.engine.proxy_label}`;
      proxyBadge.classList.add("on");
    } else {
      proxyBadge.classList.remove("on");
    }

    // FFmpeg Prerequisite Banner (ONLY shown when FFmpeg is missing)
    const ffBanner = $("ffmpegBanner");
    if (ffBanner) {
      ffBanner.classList.toggle("visible", !state.engine.ffmpeg_ok);
    }
    const ffSetBtn = $("installFfmpegSettingsBtn");
    if (ffSetBtn) {
      ffSetBtn.style.display = state.engine.ffmpeg_ok ? "none" : "inline-flex";
    }

    // Resume Banner
    const pausedCount = counts.paused;
    const banner = $("resumeBanner");
    if (pausedCount > 0 && !state.bannerDismissed) {
      $("resumeBannerText").textContent = pausedCount === 1
        ? t("resume_banner_one")
        : t("resume_banner_many", { n: pausedCount });
      banner.classList.add("visible");
    } else {
      banner.classList.remove("visible");
    }

    // Bottom Bar
    $("diskFreeText").textContent = state.engine.disk_free || "";
    const totalSpeed = state.items.reduce((acc, it) => acc + (it.status === "downloading" ? (it.speed_bps || 0) : 0), 0);
    $("totalSpeedText").textContent = totalSpeed > 0 ? `↓ ${formatSpeed(totalSpeed, state.settings.speed_unit)}` : "";

    const turboOn = state.settings.turbo_mode !== false;
    $("turboModeToggle").checked = turboOn;
    $("turboSwitchLabel").classList.toggle("turbo-on", turboOn);

    $("unitMbs").classList.toggle("active", state.settings.speed_unit === "MB/s");
    $("unitMbps").classList.toggle("active", state.settings.speed_unit === "Mbps");
    syncSegmentedSlider($("unitMbs").parentElement, true);
    applyAccentColor(state.settings.accent_color || "amber");
    applyTheme(state.settings.theme, false);
  }

  /* ---------------- Queue Rows ---------------- */
  function buildRowStatusHtml(it, unit) {
    if (it.status === "completed") {
      const subParts = [];
      if (it.total_bytes > 0) subParts.push(formatBytes(it.total_bytes));
      if (it.skipped_count > 0) subParts.push(t("n_skipped", { n: it.skipped_count }));
      if (it.warning_note) {
        subParts.push(`⚠️ ${localizeBackendText(it.warning_note)}`);
      } else {
        subParts.push(t("dbl_open"));
      }
      const badgeCls = it.warning_note ? "status-badge warn" : "status-badge done";
      return `
        <div class="${badgeCls}">${ICONS.check}<span>${escapeHtml(t("completed"))}</span></div>
        <div class="status-meta" title="${escapeHtml(subParts.join("  •  "))}">${escapeHtml(subParts.join("  •  "))}</div>
      `;
    }
    if (it.status === "failed") {
      const locErr = localizeBackendText(it.error_message || "") || t("err_download_generic");
      return `
        <div class="status-badge err">${ICONS.alert}<span>${escapeHtml(t("failed"))}</span></div>
        <div class="status-meta" title="${escapeHtml(locErr)}">${escapeHtml(locErr)}</div>
      `;
    }

    const isPaused = it.status === "paused";
    const detail = it.status_detail || "";
    const locDetail = localizeBackendText(detail);
    const isBurning = detail.includes("Burning subtitle");
    const isSubOnlyActive = it.mode === "subtitles" && it.status === "downloading";
    const isPostProc = detail.includes("Merging") || detail.includes("Finalizing") || detail.includes("Converting") || detail.includes("Embedding") || detail.includes("Fetching subtitle") || detail.includes("Downloading subtitle") || detail.includes("Downloading ") && isSubOnlyActive || detail.includes("Preparing subtitle");
    const isConnecting = !isPaused && (it.status === "queued" || isSubOnlyActive || (it.progress <= 0.1 && (!it.downloaded_bytes || it.downloaded_bytes === 0)));
    const pct = Math.max(0, Math.min(100, it.progress || 0));
    const fillClass = isPaused ? "progress-fill paused" : (isConnecting || (isPostProc && !isBurning && pct < 100)) ? "progress-fill indeterminate" : "progress-fill";

    let metaText = "";
    if (it.status === "queued") {
      metaText = t("waiting_queue");
    } else if (isPaused) {
      metaText = `${Math.round(pct)}%  •  ${locDetail || t("paused_resume")}`;
    } else if (isBurning) {
      metaText = pct > 0.1 ? locDetail : localizeBackendText("Burning subtitle (Hard-sub)...");
    } else if (isSubOnlyActive) {
      metaText = locDetail || localizeBackendText("Downloading subtitle...");
    } else if (isPostProc) {
      metaText = pct > 0.1 ? `${Math.round(pct)}%  •  ${locDetail}` : locDetail;
    } else if (isConnecting) {
      metaText = locDetail || t("connecting");
    } else {
      const parts = [`${Math.round(pct)}%`];
      if (it.total_bytes > 0 && it.downloaded_bytes > 0) {
        parts.push(`${formatBytes(it.downloaded_bytes)} / ${formatBytes(it.total_bytes)}`);
      }
      const spd = formatSpeed(it.speed_bps, unit);
      if (spd) parts.push(spd);
      const eta = formatEta(it.eta);
      if (eta) parts.push(`ETA ${eta}`);
      else if (it.skipped_count > 0) parts.push(t("n_skipped", { n: it.skipped_count }));
      if (detail.startsWith("Turbo")) {
        parts.push("⚡");
      } else if (detail.startsWith("Stream")) {
        parts.push(locDetail.replace("...", ""));
      }
      metaText = parts.join("  •  ");
    }

    return `
      <div class="progress-track"><div class="${fillClass}" style="width:${pct.toFixed(1)}%"></div></div>
      <div class="status-meta">${escapeHtml(metaText)}</div>
    `;
  }

  function formatLangsPill(rawCsv) {
    const parts = String(rawCsv || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (parts.length === 0) return { label: "", full: "" };
    if (parts.length <= 2) return { label: parts.join(", "), full: parts.join(", ") };
    return {
      label: `${parts[0]}, ${parts[1]} +${parts.length - 2}`,
      full: parts.join(", "),
    };
  }

  function updateSingleRowDOM(el, it) {
    const unit = state.settings ? state.settings.speed_unit : "MB/s";
    el.className = "dl-row" + (it.status === "completed" ? " completed" : "");

    const thumbBox = el.querySelector(".thumb-wrap");
    const badgeText = it.is_playlist
      ? (it.playlist_count > 0 ? `${it.playlist_index || 0}/${it.playlist_count}` : "LIST")
      : formatDuration(it.duration);

    const curThumbSrc = el.dataset.thumbSrc || "";
    const newThumbSrc = (it.thumb_data && String(it.thumb_data).startsWith("data:image/")) ? String(it.thumb_data) : "";
    if (newThumbSrc && newThumbSrc !== curThumbSrc) {
      el.dataset.thumbSrc = newThumbSrc;
      thumbBox.innerHTML = `<img src="${escapeHtml(newThumbSrc)}" alt="" />` + (badgeText ? `<span class="thumb-badge">${escapeHtml(badgeText)}</span>` : "");
    } else if (!newThumbSrc && !el.dataset.placeholderSet) {
      el.dataset.placeholderSet = "1";
      thumbBox.innerHTML = (it.mode === "audio" ? ICONS.audio : ICONS.video) + (badgeText ? `<span class="thumb-badge">${escapeHtml(badgeText)}</span>` : "");
    } else {
      const b = thumbBox.querySelector(".thumb-badge");
      if (b && badgeText) b.textContent = badgeText;
    }

    const titleEl = el.querySelector(".row-title");
    titleEl.textContent = it.title || it.url;
    titleEl.title = it.title || it.url;

    const pillsEl = el.querySelector(".row-pills");
    const pills = [
      `<span class="pill">${escapeHtml((it.format || "").toUpperCase())}</span>`,
    ];
    if (it.mode === "subtitles") {
      const langSrc = it.subtitle_langs || it.quality || "";
      const lp = formatLangsPill(langSrc);
      if (lp.label) {
        pills.push(`<span class="pill" title="${escapeHtml(lp.full)}" dir="ltr">${escapeHtml(lp.label)}</span>`);
      }
    } else if (it.quality) {
      pills.push(`<span class="pill">${escapeHtml(it.quality)}</span>`);
    }
    if (it.is_playlist) {
      const plWord = t("playlist");
      const plTxt = it.playlist_count > 0
        ? (it.playlist_index > 0 ? `${plWord} ${it.playlist_index}/${it.playlist_count}` : `${plWord} (${it.playlist_count})`)
        : plWord;
      pills.push(`<span class="pill pill-amber">${escapeHtml(plTxt)}</span>`);
    }
    if (it.mode === "subtitles") {
      pills.push(`<span class="pill pill-green">${escapeHtml(t("subs_only_pill"))}</span>`);
    } else if (it.subtitles) {
      const sm = (it.subtitle_mode || "").toLowerCase();
      if (sm === "soft") pills.push(`<span class="pill pill-green">${escapeHtml(t("soft_sub"))}</span>`);
      else if (sm === "hard") pills.push(`<span class="pill pill-amber">${escapeHtml(t("hard_sub"))}</span>`);
      else pills.push(`<span class="pill">CC</span>`);
    }
    if (it.audio_track_label && it.mode === "video") {
      pills.push(`<span class="pill" dir="ltr">🔊 ${escapeHtml(it.audio_track_label)}</span>`);
    }
    if (it.clip_start || it.clip_end) {
      const cTxt = `✂ ${it.clip_start || "00:00"}–${it.clip_end || "end"}`;
      pills.push(`<span class="pill pill-amber" dir="ltr">${escapeHtml(cTxt)}</span>`);
    }
    if (it.channel) pills.push(`<span class="pill pill-channel">${escapeHtml(it.channel)}</span>`);
    const nextPillsHtml = pills.join("");
    if (pillsEl.dataset.lastHtml !== nextPillsHtml) {
      pillsEl.dataset.lastHtml = nextPillsHtml;
      pillsEl.innerHTML = nextPillsHtml;
    }

    el.querySelector(".row-status").innerHTML = buildRowStatusHtml(it, unit);

    // Only replace primaryBtn SVG when the action mode actually changes!
    // Rewriting innerHTML on every 140ms progress tick destroyed the clicked SVG mid-click (mousedown->mouseup), causing missed first clicks!
    const primaryBtn = el.querySelector(".act-primary");
    const nextActMode = (it.status === "downloading" || it.status === "queued")
      ? "pause"
      : it.status === "paused"
      ? "play"
      : it.status === "failed"
      ? "retry"
      : "folder";
    if (primaryBtn.dataset.actMode !== nextActMode) {
      primaryBtn.dataset.actMode = nextActMode;
      if (nextActMode === "pause") {
        primaryBtn.innerHTML = ICONS.pause;
        primaryBtn.title = "Pause download";
        primaryBtn.className = "btn btn-icon act-primary";
      } else if (nextActMode === "play") {
        primaryBtn.innerHTML = ICONS.play;
        primaryBtn.title = "Resume download";
        primaryBtn.className = "btn btn-icon accent act-primary";
      } else if (nextActMode === "retry") {
        primaryBtn.innerHTML = ICONS.retry;
        primaryBtn.title = "Retry download";
        primaryBtn.className = "btn btn-icon accent act-primary";
      } else {
        primaryBtn.innerHTML = ICONS.folder;
        primaryBtn.title = "Show in Explorer";
        primaryBtn.className = "btn btn-icon act-primary";
      }
    }

    const trashBtn = el.querySelector(".act-trash");
    if (trashBtn) {
      const hasDiskFile =
        it.status === "completed" &&
        Boolean(it.output_path || (Array.isArray(it.output_paths) && it.output_paths.length > 0));
      trashBtn.style.display = hasDiskFile ? "inline-flex" : "none";
      trashBtn.title = t("ctx_delete");
    }
    const removeBtn = el.querySelector(".act-remove");
    if (removeBtn) removeBtn.title = t("ctx_remove");
  }

  function createRowDOM(it) {
    const el = document.createElement("div");
    el.className = "dl-row";
    el.dataset.id = it.id;
    el.innerHTML = `
      <div class="thumb-wrap"></div>
      <div class="row-info">
        <div class="row-title"></div>
        <div class="row-pills"></div>
      </div>
      <div class="row-status"></div>
      <div class="row-actions">
        <button class="btn btn-icon act-primary" type="button"></button>
        <button class="btn btn-icon danger act-trash" type="button" style="display:none;">${ICONS.trash}</button>
        <button class="btn btn-icon danger act-remove" type="button">${ICONS.close}</button>
      </div>
    `;

    el.querySelector(".act-primary").onclick = (e) => {
      e.stopPropagation();
      const cur = state.items.find((x) => x.id === it.id);
      if (!cur || !api()) return;
      if (cur.status === "completed") {
        api().open_item(cur.id, false);
        return;
      }

      if (cur.status === "downloading" || cur.status === "queued") {
        // 0ms optimistic Pause UI + guard against stale in-flight downloading ticks
        state.pendingActions.set(cur.id, { expect: "paused", until: Date.now() + 2000 });
        cur.status = "paused";
        cur.speed_bps = 0;
        cur.eta = null;
        cur.status_detail = t("paused_resume");
        updateSingleRowDOM(el, cur);
        renderTopAndBottomBars();
        api().pause_item(cur.id);
      } else if (cur.status === "paused" || cur.status === "failed") {
        // 0ms optimistic Resume UI + guard against stale in-flight paused ticks
        state.pendingActions.set(cur.id, { expect: "downloading", until: Date.now() + 2000 });
        cur.status = "downloading";
        cur.error_message = "";
        cur.status_detail = "Resuming...";
        updateSingleRowDOM(el, cur);
        renderTopAndBottomBars();
        api().resume_item(cur.id);
      }
    };

    el.querySelector(".act-trash").onclick = (e) => {
      e.stopPropagation();
      const cur = state.items.find((x) => x.id === it.id);
      if (!cur || !api()) return;
      openDeleteConfirm(cur);
    };

    el.querySelector(".act-remove").onclick = (e) => {
      e.stopPropagation();
      const cur = state.items.find((x) => x.id === it.id);
      if (!cur || !api()) return;
      if (cur.status === "downloading" || cur.status === "queued") {
        openCancelConfirm(cur);
      } else {
        api().remove_item(cur.id, false);
      }
    };

    el.ondblclick = () => {
      const cur = state.items.find((x) => x.id === it.id);
      if (cur && cur.status === "completed" && api()) {
        api().open_item(cur.id, true);
      }
    };

    el.oncontextmenu = (e) => {
      e.preventDefault();
      const cur = state.items.find((x) => x.id === it.id);
      if (cur) openContextMenu(e.clientX, e.clientY, cur);
    };

    updateSingleRowDOM(el, it);
    return el;
  }

  function renderList() {
    const visible = state.items.filter(
      (it) => matchesFilter(it, state.activeFilter) && matchesSearch(it, state.searchQuery)
    );
    const listEl = $("downloadList");
    const emptyEl = $("emptyState");

    if (visible.length === 0) {
      listEl.innerHTML = "";
      state.rowEls.clear();
      emptyEl.style.display = "flex";
      if (state.items.length === 0) {
        $("emptyTitle").textContent = t("empty_title");
        $("emptySub").textContent = t("empty_sub");
        $("resetFilterBtn").style.display = "none";
      } else {
        const curFilter = FILTERS.find((f) => f.id === state.activeFilter);
        const fLabel = curFilter ? t(curFilter.key) : "";
        $("emptyTitle").textContent = state.searchQuery
          ? t("empty_no_match")
          : t("empty_no_filter", { label: fLabel });
        $("emptySub").textContent = state.searchQuery
          ? t("empty_try_search")
          : t("empty_status_hint");
        $("resetFilterBtn").style.display = "inline-block";
      }
      return;
    }

    emptyEl.style.display = "none";

    const visibleIds = new Set(visible.map((x) => x.id));
    for (const [id, rowEl] of state.rowEls.entries()) {
      if (!visibleIds.has(id)) {
        rowEl.remove();
        state.rowEls.delete(id);
      }
    }

    visible.forEach((it, idx) => {
      let rowEl = state.rowEls.get(it.id);
      if (!rowEl) {
        rowEl = createRowDOM(it);
        state.rowEls.set(it.id, rowEl);
      } else {
        updateSingleRowDOM(rowEl, it);
      }
      const currentChild = listEl.children[idx];
      if (currentChild !== rowEl) {
        listEl.insertBefore(rowEl, currentChild || null);
      }
    });
  }

  function renderAll() {
    renderTopAndBottomBars();
    renderList();
  }

  /* ---------------- Context Menu ---------------- */
  function openContextMenu(x, y, item) {
    const menu = $("ctxMenu");
    const entries = [];

    if (item.status === "completed") {
      entries.push({ label: t("ctx_play"), action: () => api().open_item(item.id, true) });
      if (item.mode === "video" && item.output_path) {
        entries.push({ label: t("ctx_attach_sub"), action: () => openAttachSubModal(item) });
      }
    }
    entries.push({ label: t("ctx_explorer"), action: () => api().open_item(item.id, false) });

    if (item.status === "downloading" || item.status === "queued") {
      entries.push({ label: t("ctx_pause"), action: () => api().pause_item(item.id) });
    } else if (item.status === "paused" || item.status === "failed") {
      entries.push({ label: t("ctx_resume"), action: () => api().resume_item(item.id) });
    }

    entries.push({
      label: t("ctx_copy"),
      action: () => {
        navigator.clipboard.writeText(item.url).catch(() => {});
        toast(t("copied_link"));
      },
    });
    entries.push({ sep: true });
    entries.push({ label: t("ctx_remove"), action: () => api().remove_item(item.id, false) });
    if (item.output_path) {
      entries.push({
        label: t("ctx_delete"),
        danger: true,
        action: () => openDeleteConfirm(item),
      });
    }

    menu.innerHTML = "";
    entries.forEach((ent) => {
      if (ent.sep) {
        const sep = document.createElement("div");
        sep.className = "ctx-sep";
        menu.appendChild(sep);
        return;
      }
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ctx-item" + (ent.danger ? " danger" : "");
      b.textContent = ent.label;
      b.onclick = () => {
        menu.classList.remove("open");
        ent.action();
      };
      menu.appendChild(b);
    });

    menu.classList.add("open");
    const rect = menu.getBoundingClientRect();
    const posX = Math.min(x, window.innerWidth - rect.width - 8);
    const posY = Math.min(y, window.innerHeight - rect.height - 8);
    menu.style.left = `${Math.max(8, posX)}px`;
    menu.style.top = `${Math.max(8, posY)}px`;
  }

  function openInputContextMenu(x, y, inputEl) {
    const menu = $("ctxMenu");
    const hasVal = !!inputEl.value;
    const selStart = inputEl.selectionStart ?? 0;
    const selEnd = inputEl.selectionEnd ?? 0;
    const hasSel = selEnd > selStart;
    const isReadOnly = !!inputEl.readOnly || !!inputEl.disabled;

    const entries = [];
    if (!isReadOnly) {
      entries.push({
        label: t("ctx_inp_paste"),
        action: async () => {
          let clip = "";
          try { clip = (await navigator.clipboard.readText()) || ""; } catch (_) {}
          if (!clip && api()) clip = (await api().read_clipboard()) || "";
          if (!clip) return;
          const v = inputEl.value || "";
          const nextVal = v.slice(0, selStart) + clip + v.slice(selEnd);
          inputEl.value = nextVal;
          const caret = selStart + clip.length;
          try { inputEl.setSelectionRange(caret, caret); } catch (_) {}
          inputEl.focus();
          inputEl.dispatchEvent(new Event("input", { bubbles: true }));
          if (inputEl.id === "urlInput") {
            if (hasMultipleUrls(clip)) {
              setNewInputMode("batch", true);
              appendTextToBatch(clip);
              toast(t("batch_auto_switched", { n: parseBatchUrls(clip).totalValid }));
              return;
            }
            state.wantPlaylist = null;
            const trimmed = inputEl.value.trim();
            if (/^https?:\/\/\S+\.\S+/i.test(trimmed)) {
              triggerPreviewFetch();
            }
          }
        },
      });
    }
    if (hasSel) {
      entries.push({
        label: t("ctx_inp_copy"),
        action: () => {
          const text = inputEl.value.slice(selStart, selEnd);
          navigator.clipboard.writeText(text).catch(() => {});
        },
      });
      if (!isReadOnly) {
        entries.push({
          label: t("ctx_inp_cut"),
          action: () => {
            const text = inputEl.value.slice(selStart, selEnd);
            navigator.clipboard.writeText(text).catch(() => {});
            inputEl.value = inputEl.value.slice(0, selStart) + inputEl.value.slice(selEnd);
            try { inputEl.setSelectionRange(selStart, selStart); } catch (_) {}
            inputEl.focus();
            inputEl.dispatchEvent(new Event("input", { bubbles: true }));
          },
        });
      }
    }
    if (hasVal) {
      entries.push({
        label: t("ctx_inp_select_all"),
        action: () => {
          inputEl.focus();
          inputEl.select();
        },
      });
      if (!isReadOnly) {
        entries.push({ sep: true });
        entries.push({
          label: t("ctx_inp_clear"),
          danger: true,
          action: () => {
            inputEl.value = "";
            inputEl.focus();
            inputEl.dispatchEvent(new Event("input", { bubbles: true }));
          },
        });
      }
    }
    if (entries.length === 0) return;

    menu.innerHTML = "";
    entries.forEach((ent) => {
      if (ent.sep) {
        const sep = document.createElement("div");
        sep.className = "ctx-sep";
        menu.appendChild(sep);
        return;
      }
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ctx-item" + (ent.danger ? " danger" : "");
      b.textContent = ent.label;
      b.onclick = () => {
        menu.classList.remove("open");
        ent.action();
      };
      menu.appendChild(b);
    });

    menu.classList.add("open");
    const rect = menu.getBoundingClientRect();
    const posX = Math.min(x, window.innerWidth - rect.width - 8);
    const posY = Math.min(y, window.innerHeight - rect.height - 8);
    menu.style.left = `${Math.max(8, posX)}px`;
    menu.style.top = `${Math.max(8, posY)}px`;
  }

  let pendingConfirmItemId = null;
  let pendingConfirmAction = "delete_disk";

  function openDeleteConfirm(item) {
    if (!item) return;
    pendingConfirmItemId = item.id;
    pendingConfirmAction = "delete_disk";
    const fileCount = Array.isArray(item.output_paths) && item.output_paths.length > 1 ? item.output_paths.length : 1;
    $("confirmTitle").textContent = t("confirm_delete_title");
    $("confirmMessage").textContent = fileCount > 1
      ? t("confirm_delete_pl_body", { n: fileCount })
      : t("confirm_delete_body");
    $("confirmFileName").textContent = fileCount > 1
      ? `${item.title || ""} (${fileCount})`
      : (item.output_path || item.title || "");
    $("okConfirmBtn").textContent = t("confirm_delete_ok");
    $("confirmModal").classList.add("open");
  }

  function openCancelConfirm(item) {
    if (!item) return;
    pendingConfirmItemId = item.id;
    pendingConfirmAction = "cancel_active";
    $("confirmTitle").textContent = t("confirm_cancel_title");
    $("confirmMessage").textContent = t("confirm_cancel_body");
    $("confirmFileName").textContent = item.title || item.url || "";
    $("okConfirmBtn").textContent = t("confirm_cancel_ok");
    $("confirmModal").classList.add("open");
  }

  function closeDeleteConfirm() {
    pendingConfirmItemId = null;
    $("confirmModal").classList.remove("open");
  }

  let ytPrivacyResolver = null;

  function askYoutubeSigninNotice() {
    const modal = $("ytPrivacyModal");
    if (!modal) return Promise.resolve(true);
    if (ytPrivacyResolver) {
      ytPrivacyResolver(false);
      ytPrivacyResolver = null;
    }
    return new Promise((resolve) => {
      ytPrivacyResolver = resolve;
      modal.classList.add("open");
    });
  }

  function closeYtPrivacyModal(accepted = false) {
    const modal = $("ytPrivacyModal");
    if (modal) modal.classList.remove("open");
    if (ytPrivacyResolver) {
      const done = ytPrivacyResolver;
      ytPrivacyResolver = null;
      done(Boolean(accepted));
    }
  }

  /* ---------------- Smart Duplicate Banner & Playlist Picker ---------------- */
  const MAX_BATCH_URLS = 500;
  const MAX_BATCH_FILE_BYTES = 2 * 1024 * 1024;
  const _URL_EXTRACT_RE = /https?:\/\/[^\s<>"'`]+/gi;
  const _VALID_HTTP_URL_RE = /^https?:\/\/(?:localhost(?::\d+)?|[^\s/]+\.[^\s/]+)(?:[/?#]\S*)?$/i;

  function parseBatchUrls(rawText) {
    const normalized = String(rawText || "").replace(/^\uFEFF/, "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const urls = [];
    const seen = new Set();
    let duplicateCount = 0;
    let invalidCount = 0;

    for (const rawLine of normalized.split("\n")) {
      const line = rawLine.trim();
      if (!line || line.startsWith("#") || line.startsWith("//")) continue;
      let candidates = [];
      if (_VALID_HTTP_URL_RE.test(line)) {
        candidates = [line];
      } else {
        const matches = line.match(_URL_EXTRACT_RE) || [];
        for (const m of matches) {
          const cleaned = m.replace(/[.,;)>\]'"]+$/, "");
          if (_VALID_HTTP_URL_RE.test(cleaned)) candidates.push(cleaned);
        }
      }
      if (candidates.length === 0) {
        invalidCount++;
        continue;
      }
      for (const cand of candidates) {
        if (seen.has(cand)) duplicateCount++;
        else {
          seen.add(cand);
          urls.push(cand);
        }
      }
    }
    return { urls, totalValid: urls.length, duplicateCount, invalidCount };
  }

  function hasMultipleUrls(rawText) {
    return parseBatchUrls(rawText).totalValid > 1;
  }

  function appendTextToBatch(rawText) {
    const ta = $("batchUrlInput");
    if (!ta) return;
    const addition = String(rawText || "").replace(/^\uFEFF/, "").trim();
    if (!addition) return;
    const existing = ta.value.trim();
    ta.value = existing ? `${existing}\n${addition}` : addition;
    $("newModalError").style.display = "none";
    renderBatchSummaryUI();
  }

  function renderBatchSummaryUI() {
    const ta = $("batchUrlInput");
    const badge = $("batchCounterBadge");
    const warnEl = $("batchWarnHint");
    const clearBtn = $("batchClearBtn");
    if (!ta || !badge) return;

    const raw = ta.value;
    const parsed = parseBatchUrls(raw);
    const hasAnyText = raw.trim().length > 0;
    if (clearBtn) clearBtn.style.display = hasAnyText ? "inline-flex" : "none";

    badge.classList.remove("empty", "over-limit");
    if (parsed.totalValid === 0) {
      badge.style.display = hasAnyText ? "inline-flex" : "none";
      badge.classList.add("empty");
      badge.textContent = t("batch_no_valid");
    } else if (parsed.totalValid > MAX_BATCH_URLS) {
      badge.style.display = "inline-flex";
      badge.classList.add("over-limit");
      badge.textContent = t("batch_over_limit", { n: parsed.totalValid, max: MAX_BATCH_URLS });
    } else {
      badge.style.display = "inline-flex";
      badge.textContent = parsed.totalValid === 1
        ? t("batch_1_ready")
        : t("batch_n_ready", { n: parsed.totalValid });
    }

    if (warnEl) {
      const notes = [];
      if (parsed.duplicateCount === 1) notes.push(t("batch_dup_skipped"));
      else if (parsed.duplicateCount > 1) notes.push(t("batch_dups_skipped", { n: parsed.duplicateCount }));
      if (parsed.invalidCount > 0) notes.push(t("batch_inv_ignored", { n: parsed.invalidCount }));
      warnEl.textContent = notes.join(" · ");
      warnEl.style.display = notes.length > 0 ? "inline" : "none";
    }

    if (state.newInputMode !== "batch") return;

    const startBtn = $("startDownloadBtn");
    if (parsed.totalValid === 0) {
      startBtn.disabled = true;
      startBtn.textContent = t("batch_enter_links");
    } else if (parsed.totalValid > MAX_BATCH_URLS) {
      startBtn.disabled = true;
      startBtn.textContent = t("batch_too_many_btn", { max: MAX_BATCH_URLS });
    } else {
      startBtn.disabled = false;
      const n = parsed.totalValid;
      if (state.newMode === "subtitles") {
        startBtn.textContent = n === 1 ? t("dl_1_sub") : t("dl_n_subs", { n });
      } else if (state.newMode === "audio") {
        startBtn.textContent = n === 1 ? t("dl_1_audio") : t("dl_n_audio", { n });
      } else {
        startBtn.textContent = n === 1 ? t("dl_1_video") : t("dl_n_videos", { n });
      }
    }
    $("newFooterHint").textContent = state.settings && state.settings.turbo_mode !== false
      ? t("turbo_active_hint")
      : "";
  }

  function setNewInputMode(mode, animate = true) {
    const isBatch = mode === "batch";
    state.newInputMode = isBatch ? "batch" : "single";
    if ($("inputModeSingleBtn")) $("inputModeSingleBtn").classList.toggle("active", !isBatch);
    if ($("inputModeBatchBtn")) $("inputModeBatchBtn").classList.toggle("active", isBatch);
    syncSegmentedSlider($("newInputModeSeg"), animate);

    if ($("singleInputBlock")) $("singleInputBlock").style.display = isBatch ? "none" : "block";
    if ($("batchInputBlock")) $("batchInputBlock").style.display = isBatch ? "flex" : "none";
    $("newModalError").style.display = "none";

    if (isBatch) {
      state.fetchSeq++;
      setPreviewLoadingVisible(false);
      setPreviewCardVisible(false);
      const singleVal = ($("urlInput").value || "").trim();
      const batchVal = ($("batchUrlInput").value || "").trim();
      if (!batchVal && singleVal) {
        $("batchUrlInput").value = singleVal;
      }
      state.availableQualities = [];
      state.qualitySizes = {};
      state.availableAudioTracks = [];
      state.newSubAvailable = [];
      state.newSubSource = "video";
      populateQualityOptions();
      populateAudioTrackOptions("auto");
      renderDuplicateAndPlaylistUI();
      renderNewSubPanel();
      renderClipPanel();
      renderBatchSummaryUI();
      if ($("newModal").classList.contains("open")) {
        setTimeout(() => $("batchUrlInput").focus(), 20);
      }
    } else {
      const singleVal = ($("urlInput").value || "").trim();
      const parsedBatch = parseBatchUrls($("batchUrlInput").value);
      if (!singleVal && parsedBatch.totalValid === 1) {
        $("urlInput").value = parsedBatch.urls[0];
      }
      renderDuplicateAndPlaylistUI();
      renderNewSubPanel();
      renderClipPanel();
      syncNewModalExpansion();
      if ($("newModal").classList.contains("open")) {
        if (isValidLink($("urlInput").value) && !(state.fetchedInfo && state.fetchedInfo.url === $("urlInput").value.trim())) {
          triggerPreviewFetch();
        }
        setTimeout(() => $("urlInput").focus(), 20);
      }
    }
  }

  function renderDuplicateAndPlaylistUI() {
    if (state.newInputMode === "batch") {
      $("newModalCard").classList.remove("modal-wide");
      $("dupBanner").classList.remove("visible");
      $("playlistPicker").classList.remove("visible");
      $("plSkipWrap").style.display = "none";
      $("chkClipWrap").style.display = "none";
      $("newChecksCard").style.display = state.newMode === "subtitles" ? "none" : "flex";
      const cnRow = $("customNameRow");
      if (cnRow) cnRow.style.display = "none";
      const switchBtn = $("switchPlaylistModeBtn");
      if (switchBtn) switchBtn.style.display = "none";
      const qBadge = $("qualitySizeBadge");
      if (qBadge) qBadge.style.display = "none";
      const warnBanner = $("diskWarnBanner");
      if (warnBanner) warnBanner.classList.remove("visible", "danger");
      renderClipPanel();
      renderBatchSummaryUI();
      return;
    }

    const dup = state.duplicateInfo;
    const info = state.fetchedInfo;
    const isPl = !!(info && info.is_playlist);

    const isSubsOnly = state.newMode === "subtitles";
    $("newModalCard").classList.toggle("modal-wide", isPl);
    $("plSkipWrap").style.display = isPl ? "inline-flex" : "none";
    $("chkClipWrap").style.display = (!isPl && !isSubsOnly) ? "inline-flex" : "none";
    renderClipPanel();
    $("newChecksCard").style.display = (isSubsOnly && !isPl) ? "none" : "flex";
    const cnRow = $("customNameRow");
    if (cnRow) cnRow.style.display = isPl ? "none" : "block";

    // Switch between Single Video <-> Full Playlist when URL has &list=
    const switchBtn = $("switchPlaylistModeBtn");
    if (info && info.has_list_param) {
      switchBtn.style.display = "inline-flex";
      switchBtn.textContent = isPl ? t("single_video") : t("load_playlist");
    } else {
      switchBtn.style.display = "none";
    }

    // 1. Single-Video Duplicate Banner (ONLY shown when actually duplicate & not in Subtitles-only mode!)
    const dupBanner = $("dupBanner");
    const startBtn = $("startDownloadBtn");
    if (!isPl && !isSubsOnly && dup && dup.is_duplicate) {
      dupBanner.classList.add("visible");
      if (dup.existing_path) {
        const fname = dup.existing_path.split(/[\\/]/).pop();
        $("dupTitle").textContent = t("already_downloaded");
        $("dupSub").textContent = fname;
        $("dupOpenBtn").style.display = "inline-flex";
      } else {
        $("dupTitle").textContent = t("prev_downloaded");
        $("dupSub").textContent = t("archive_sub");
        $("dupOpenBtn").style.display = "none";
      }
      startBtn.textContent = t("download_again");
      startBtn.disabled = false;
      $("newFooterHint").textContent = t("dup_footer_hint");
    } else {
      dupBanner.classList.remove("visible");
      startBtn.textContent = t("start_download");
      $("newFooterHint").textContent = state.settings && state.settings.turbo_mode !== false
        ? t("turbo_active_hint")
        : "";
    }

    // 2. Interactive Playlist Video Picker
    const picker = $("playlistPicker");
    if (!isPl) {
      picker.classList.remove("visible");
      startBtn.disabled = false;
      return;
    }

    picker.classList.add("visible");
    const total = state.playlistEntries.length;
    const selCount = state.selectedIndices.size;
    const dupCount = state.playlistEntries.filter((e) => e.already_downloaded).length;

    $("plSelectedText").textContent = t("pl_selected", { sel: selCount, tot: total });
    updateSizeIndicators();
    if (dupCount > 0) {
      $("plDupBadge").style.display = "inline-block";
      $("plDupBadge").textContent = t("pl_downloaded_badge", { n: dupCount });
      $("plBtnNew").style.display = "inline-flex";
    } else {
      $("plDupBadge").style.display = "none";
      $("plBtnNew").style.display = "none";
    }

    startBtn.disabled = selCount === 0;
    if (selCount === 0) {
      startBtn.textContent = t("select_at_least_1");
    } else if (state.newMode === "subtitles") {
      startBtn.textContent = selCount === 1 ? t("dl_1_sub") : t("dl_n_subs", { n: selCount });
    } else if (state.newMode === "audio") {
      startBtn.textContent = selCount === 1 ? t("dl_1_audio") : t("dl_n_audio", { n: selCount });
    } else {
      startBtn.textContent = selCount === 1 ? t("dl_1_video") : t("dl_n_videos", { n: selCount });
    }

    renderPlaylistRows();
  }

  function renderPlaylistRows() {
    const listEl = $("plList");
    const q = state.plSearch.trim().toLowerCase();
    const filtered = state.playlistEntries.filter(
      (e) => !q || e.title.toLowerCase().includes(q) || String(e.index) === q
    );

    if (filtered.length === 0) {
      listEl.innerHTML = `<div style="padding:16px;text-align:center;color:var(--text-subtle);font-size:12px;">${escapeHtml(t("pl_no_match", { q: state.plSearch }))}</div>`;
      return;
    }

    listEl.innerHTML = "";
    filtered.forEach((ent, visiblePos) => {
      const isChecked = state.selectedIndices.has(ent.index);
      const row = document.createElement("div");
      row.className = "pl-item" + (isChecked ? " selected" : "");
      const durStr = formatDuration(ent.duration);
      const estBytes = estimateDurationBytes(ent.duration, state.newMode, $("formatSelect").value, $("qualitySelect").value);
      const estStr = estBytes > 0 ? `~${formatBytes(estBytes)}` : "";
      row.innerHTML = `
        <input type="checkbox" ${isChecked ? "checked" : ""} tabindex="-1" />
        <span class="pl-idx">#${String(ent.index).padStart(2, "0")}</span>
        <span class="pl-title" title="${escapeHtml(ent.title)}">${escapeHtml(ent.title)}</span>
        ${ent.already_downloaded ? `<span class="pill pill-green">${escapeHtml(t("pl_downloaded_pill"))}</span>` : ""}
        ${estStr ? `<span class="pl-size">${escapeHtml(estStr)}</span>` : ""}
        ${durStr ? `<span class="pl-dur">${escapeHtml(durStr)}</span>` : ""}
      `;

      row.onclick = (ev) => {
        const targetVal = !state.selectedIndices.has(ent.index);
        if (ev.shiftKey && state.lastClickedPlPos >= 0 && state.lastClickedPlPos < filtered.length) {
          const lo = Math.min(state.lastClickedPlPos, visiblePos);
          const hi = Math.max(state.lastClickedPlPos, visiblePos);
          for (let i = lo; i <= hi; i++) {
            const idx = filtered[i].index;
            if (targetVal) state.selectedIndices.add(idx);
            else state.selectedIndices.delete(idx);
          }
        } else {
          if (targetVal) state.selectedIndices.add(ent.index);
          else state.selectedIndices.delete(ent.index);
        }
        state.lastClickedPlPos = visiblePos;
        renderDuplicateAndPlaylistUI();
      };

      listEl.appendChild(row);
    });
  }

  function applyPlaylistRangeSpec(spec) {
    const clean = (spec || "").trim();
    if (!clean) return;
    const validSet = new Set(state.playlistEntries.map((e) => e.index));
    const next = new Set();
    clean.split(",").forEach((part) => {
      const p = part.trim();
      if (!p) return;
      if (p.includes("-")) {
        const [a, b] = p.split("-", 2).map((x) => parseInt(x.trim(), 10));
        if (!isNaN(a) && !isNaN(b)) {
          const lo = Math.min(a, b);
          const hi = Math.max(a, b);
          for (let k = lo; k <= hi; k++) {
            if (validSet.has(k)) next.add(k);
          }
        }
      } else {
        const n = parseInt(p, 10);
        if (!isNaN(n) && validSet.has(n)) next.add(n);
      }
    });
    if (next.size > 0) {
      state.selectedIndices = next;
      renderDuplicateAndPlaylistUI();
      toast(`Selected ${next.size} videos from range`);
    }
  }

  /* ---------------- New Download Modal ---------------- */
  function parseQualityHeight(label) {
    if (!label || label === "Best") return 99999;
    const m = String(label).match(/(\d{3,4})p/i);
    return m ? parseInt(m[1], 10) : 0;
  }

  // Realistic average total bitrates (bps) for YouTube duration-based estimation (playlists & audio)
  const VIDEO_TIER_BPS = {
    4320: 36_000_000,
    2160: 16_000_000,
    1440: 8_500_000,
    1080: 3_800_000,
    720: 2_000_000,
    480: 1_050_000,
    360: 620_000,
    240: 320_000,
    144: 170_000,
  };

  function estimateDurationBytes(durationSec, mode, fmt, quality) {
    const dur = Number(durationSec || 0);
    if (dur <= 0 || mode === "subtitles") return 0;
    if (mode === "audio") {
      const f = (fmt || "mp3").toLowerCase();
      if (f === "wav") return Math.round((1_411_200 / 8) * dur);
      if (f === "flac") return Math.round((850_000 / 8) * dur);
      const kbps = parseInt(String(quality || "192k").replace(/[^0-9]/g, ""), 10) || 192;
      return Math.round(((kbps * 1000) / 8) * dur);
    }
    const h = parseQualityHeight(quality);
    const bps = h === 99999 ? VIDEO_TIER_BPS[1080] : (VIDEO_TIER_BPS[h] || VIDEO_TIER_BPS[1080]);
    return Math.round((bps / 8) * dur);
  }

  function parseTimestampSec(raw) {
    if (!raw || !String(raw).trim()) return null;
    // Normalize Persian/Arabic digits to ASCII
    const clean = String(raw)
      .trim()
      .replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
      .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));
    const parts = clean.split(":");
    if (parts.length > 3) return NaN;
    const nums = parts.map((p) => Number(p.trim()));
    if (nums.some((n) => isNaN(n) || n < 0)) return NaN;
    if (nums.length === 1) return nums[0];
    if (nums.length === 2) return nums[0] * 60 + nums[1];
    return nums[0] * 3600 + nums[1] * 60 + nums[2];
  }

  function getActiveClipSpanSec() {
    const info = state.fetchedInfo;
    if (!$("chkClip") || !$("chkClip").checked || state.newMode === "subtitles" || (info && info.is_playlist)) {
      return null;
    }
    const s = parseTimestampSec($("clipStartInput").value);
    const e = parseTimestampSec($("clipEndInput").value);
    if (isNaN(s) || isNaN(e)) return null;
    if (s === null && e === null) return null;
    const startSec = s || 0;
    const endSec = e !== null ? e : (info && info.duration > 0 ? info.duration : null);
    if (endSec === null || endSec <= startSec) return null;
    return endSec - startSec;
  }

  function renderClipPanel() {
    const panel = $("newClipPanel");
    const info = state.fetchedInfo;
    const isPl = !!(info && info.is_playlist);
    const isBatch = state.newInputMode === "batch";
    const enabled = !isBatch && !isPl && state.newMode !== "subtitles" && $("chkClip").checked;
    panel.classList.toggle("visible", enabled);
    if (!enabled) {
      $("clipSummaryBadge").style.display = "none";
      updateSizeIndicators();
      return;
    }
    if (info && info.duration > 0) {
      $("clipEndInput").placeholder = formatDuration(info.duration);
    } else {
      $("clipEndInput").placeholder = "05:00";
    }
    const span = getActiveClipSpanSec();
    const badge = $("clipSummaryBadge");
    if (span && span > 0) {
      const est = getSelectedEstimatedBytes();
      badge.textContent = est > 0 ? `✂ ${formatDuration(span)} (~${formatBytes(est)})` : `✂ ${formatDuration(span)}`;
      badge.style.display = "inline-block";
    } else {
      badge.style.display = "none";
    }
    updateSizeIndicators();
  }

  function getSelectedEstimatedBytes() {
    const info = state.fetchedInfo;
    if (!info || state.newMode === "subtitles") return 0;
    const fmt = $("formatSelect").value;
    const qual = $("qualitySelect").value;

    if (info.is_playlist) {
      let total = 0;
      state.playlistEntries.forEach((ent) => {
        if (state.selectedIndices.has(ent.index) && ent.duration > 0) {
          total += estimateDurationBytes(ent.duration, state.newMode, fmt, qual);
        }
      });
      return total;
    }

    let fullBytes = 0;
    if (state.newMode === "video") {
      if (state.qualitySizes && state.qualitySizes[qual] > 0) {
        fullBytes = state.qualitySizes[qual];
      } else {
        fullBytes = estimateDurationBytes(info.duration, "video", fmt, qual);
      }
    } else {
      fullBytes = estimateDurationBytes(info.duration, "audio", fmt, qual);
    }

    const clipSpan = getActiveClipSpanSec();
    if (clipSpan && clipSpan > 0) {
      if (info.duration > 0 && fullBytes > 0) {
        return Math.max(50_000, Math.round(fullBytes * Math.min(1, clipSpan / info.duration)));
      }
      return estimateDurationBytes(clipSpan, state.newMode, fmt, qual);
    }
    return fullBytes;
  }

  function updateSizeIndicators() {
    const qBadge = $("qualitySizeBadge");
    const plBadge = $("plSizeBadge");
    const warnBanner = $("diskWarnBanner");
    const warnText = $("diskWarnText");
    if (!qBadge) return;

    const info = state.fetchedInfo;
    if (!info || state.newMode === "subtitles") {
      qBadge.style.display = "none";
      if (plBadge) plBadge.style.display = "none";
      if (warnBanner) warnBanner.classList.remove("visible", "danger");
      return;
    }

    const totalBytes = getSelectedEstimatedBytes();
    if (totalBytes > 0) {
      const label = `~${formatBytes(totalBytes)}`;
      qBadge.textContent = label;
      qBadge.style.display = "inline-block";
      if (plBadge) {
        if (info.is_playlist && state.selectedIndices.size > 0) {
          plBadge.textContent = label;
          plBadge.style.display = "inline-block";
        } else {
          plBadge.style.display = "none";
        }
      }
    } else {
      qBadge.style.display = "none";
      if (plBadge) plBadge.style.display = "none";
    }

    // Disk space safety check (warn if estimated size >= 65% of drive free space or leaves < 1.5 GB, danger if >= 95%)
    if (warnBanner && warnText) {
      const freeBytes = state.targetDriveFreeBytes || (state.engine && state.engine.disk_free_bytes) || 0;
      const MIN_HEADROOM = 1.5 * 1024 * 1024 * 1024;
      if (totalBytes > 0 && freeBytes > 0 && (totalBytes >= freeBytes * 0.65 || (freeBytes - totalBytes) < MIN_HEADROOM)) {
        const isCritical = totalBytes >= freeBytes * 0.95;
        warnBanner.classList.add("visible");
        warnBanner.classList.toggle("danger", isCritical);
        warnText.textContent = t(isCritical ? "disk_warn_full" : "disk_warn_low", {
          est: formatBytes(totalBytes),
          free: formatBytes(freeBytes),
        });
      } else {
        warnBanner.classList.remove("visible", "danger");
      }
    }
  }

  async function refreshTargetDriveFreeSpace() {
    if (!api()) return;
    try {
      const res = await api().get_folder_free_space($("saveDirInput").value.trim());
      if (res && typeof res.free_bytes === "number") {
        state.targetDriveFreeBytes = res.free_bytes;
        updateSizeIndicators();
      }
    } catch (_) {}
  }

  function populateQualityOptions(preferred) {
    const qualSel = $("qualitySelect");
    const isAudio = state.newMode === "audio";
    const isSubsOnly = state.newMode === "subtitles";
    if (isSubsOnly) {
      updateSizeIndicators();
      return;
    }

    const quals = isAudio
      ? AUDIO_QUALITIES
      : (Array.isArray(state.availableQualities) && state.availableQualities.length > 0
          ? state.availableQualities
          : VIDEO_QUALITIES);

    const prevVal = preferred || qualSel.value || (state.settings
      ? (isAudio ? state.settings.default_audio_quality : state.settings.default_video_quality)
      : (isAudio ? "320k" : "1080p"));

    const info = state.fetchedInfo;
    const isSingle = !!(info && !info.is_playlist);
    const fmt = $("formatSelect").value;

    qualSel.innerHTML = quals.map((q) => {
      let szBytes = 0;
      if (isSingle) {
        if (!isAudio && state.qualitySizes && state.qualitySizes[q] > 0) {
          szBytes = state.qualitySizes[q];
        } else if (info.duration > 0) {
          szBytes = estimateDurationBytes(info.duration, isAudio ? "audio" : "video", fmt, q);
        }
      }
      const txt = szBytes > 0 ? `${q}  (~${formatBytes(szBytes)})` : q;
      return `<option value="${escapeHtml(q)}">${escapeHtml(txt)}</option>`;
    }).join("");

    if (quals.includes(prevVal)) {
      qualSel.value = prevVal;
    } else if (!isAudio && quals.length > 0) {
      // Pick closest lower-or-equal available quality (e.g. if user wanted 1440p and video max is 1080p -> 1080p)
      const targetH = parseQualityHeight(prevVal);
      const numeric = quals.filter((q) => q !== "Best");
      const pick = numeric.find((q) => parseQualityHeight(q) <= targetH) || numeric[0] || quals[0];
      qualSel.value = pick;
    } else if (quals.length > 0) {
      qualSel.value = quals[0];
    }

    if (state.tabPrefs && state.tabPrefs[state.newMode] && qualSel.value) {
      state.tabPrefs[state.newMode].quality = qualSel.value;
    }

    updateSizeIndicators();
    if (info && info.is_playlist) {
      renderPlaylistRows();
    }
  }

  function populateAudioTrackOptions(preferred) {
    const reveal = $("audioTrackReveal");
    const sel = $("audioTrackSelect");
    const badge = $("audioTrackBadge");
    if (!reveal || !sel) return;

    const info = state.fetchedInfo;
    const isPl = !!(info && info.is_playlist);
    const isBatch = state.newInputMode === "batch";
    const tracks = Array.isArray(state.availableAudioTracks) ? state.availableAudioTracks : [];
    const show = !isBatch && state.newMode === "video" && !isPl && tracks.length > 0;
    reveal.classList.toggle("open", show);
    if (!show) return;

    const prevVal = preferred || (state.tabPrefs && state.tabPrefs.video.audioTrack) || sel.value || "auto";
    const opts = [`<option value="auto">${escapeHtml(t("audio_track_auto"))}</option>`];
    tracks.forEach((tr) => {
      opts.push(`<option value="${escapeHtml(tr.selector)}">${escapeHtml(tr.label)}</option>`);
    });
    sel.innerHTML = opts.join("");

    const validSelectors = new Set(["auto", ...tracks.map((tr) => tr.selector)]);
    sel.value = validSelectors.has(prevVal) ? prevVal : "auto";
    if (state.tabPrefs) state.tabPrefs.video.audioTrack = sel.value;

    if (badge) {
      const multiLang = tracks.some((tr) => tr.is_multi_lang);
      badge.textContent = multiLang
        ? t("audio_multilang", { n: tracks.length })
        : t("audio_tracks_n", { n: tracks.length });
      badge.style.display = "inline-block";
    }
  }

  function saveCurrentTabPrefs() {
    if (!state.tabPrefs) return;
    const mode = state.newMode;
    const fmtVal = $("formatSelect").value;
    const qualVal = $("qualitySelect").value;
    if (mode === "video") {
      if (VIDEO_FORMATS.some((f) => f.value === fmtVal)) state.tabPrefs.video.format = fmtVal;
      if (qualVal) state.tabPrefs.video.quality = qualVal;
      if ($("audioTrackSelect") && $("audioTrackSelect").value) {
        state.tabPrefs.video.audioTrack = $("audioTrackSelect").value;
      }
      state.tabPrefs.video.subs = $("chkSubs").checked;
      state.tabPrefs.video.thumb = $("chkThumb").checked;
      state.tabPrefs.video.clip = $("chkClip").checked;
    } else if (mode === "audio") {
      if (AUDIO_FORMATS.some((f) => f.value === fmtVal)) state.tabPrefs.audio.format = fmtVal;
      if (AUDIO_QUALITIES.includes(qualVal)) state.tabPrefs.audio.quality = qualVal;
      state.tabPrefs.audio.thumb = $("chkThumb").checked;
      state.tabPrefs.audio.clip = $("chkClip").checked;
    } else if (mode === "subtitles") {
      if (SUBTITLE_FORMATS.some((f) => f.value === fmtVal)) state.tabPrefs.subtitles.format = fmtVal;
    }
  }

  function setNewMode(mode, preserveCurrent = true) {
    if (preserveCurrent && state.newMode !== mode) {
      saveCurrentTabPrefs();
    }
    state.newMode = mode;
    const isVideo = mode === "video";
    const isAudio = mode === "audio";
    const isSubsOnly = mode === "subtitles";
    $("modeVideoBtn").classList.toggle("active", isVideo);
    $("modeAudioBtn").classList.toggle("active", isAudio);
    $("modeSubsBtn").classList.toggle("active", isSubsOnly);
    syncSegmentedSlider($("modeVideoBtn").parentElement, preserveCurrent);

    const fmtSel = $("formatSelect");
    const fmts = isSubsOnly ? SUBTITLE_FORMATS : isAudio ? AUDIO_FORMATS : VIDEO_FORMATS;

    $("formatFieldLabel").textContent = isSubsOnly ? t("sub_format") : t("format");
    $("qualityCol").style.display = isSubsOnly ? "none" : "block";
    $("formatQualityGrid").style.gridTemplateColumns = isSubsOnly ? "1fr" : "1fr 1fr";

    fmtSel.innerHTML = fmts.map((f) => `<option value="${escapeHtml(f.value)}">${escapeHtml(f.label)}</option>`).join("");

    const validValues = fmts.map((f) => f.value);
    const savedTab = state.tabPrefs && state.tabPrefs[mode];
    const savedFmt = savedTab && savedTab.format;
    if (validValues.includes(savedFmt)) {
      fmtSel.value = savedFmt;
    } else if (isSubsOnly) {
      const defSub = state.settings && state.settings.default_subtitle_format;
      fmtSel.value = validValues.includes(defSub) ? defSub : "srt";
    } else if (state.settings) {
      fmtSel.value = isAudio
        ? (validValues.includes(state.settings.default_audio_format) ? state.settings.default_audio_format : "mp3")
        : (validValues.includes(state.settings.default_video_format) ? state.settings.default_video_format : "mp4");
    }

    const prefQual = (savedTab && savedTab.quality) || (state.settings
      ? (isAudio ? state.settings.default_audio_quality : state.settings.default_video_quality)
      : (isAudio ? "320k" : "1080p"));
    populateQualityOptions(prefQual);
    populateAudioTrackOptions(isVideo && savedTab ? savedTab.audioTrack : "auto");

    // Show "Add subtitles" ONLY in Video mode (never in Audio only or Subtitles only)
    const isBatch = state.newInputMode === "batch";
    $("chkSubsWrap").style.display = isVideo ? "inline-flex" : "none";
    $("chkThumbWrap").style.display = isSubsOnly ? "none" : "inline-flex";
    const isPl = !!(state.fetchedInfo && state.fetchedInfo.is_playlist);
    $("chkClipWrap").style.display = (!isBatch && !isPl && !isSubsOnly) ? "inline-flex" : "none";
    $("newChecksCard").style.display = (isSubsOnly && (!isPl || isBatch)) ? "none" : "flex";
    const cnRow = $("customNameRow");
    if (cnRow) cnRow.style.display = (isPl || isBatch) ? "none" : "block";

    if (isVideo) {
      $("chkSubs").disabled = false;
      $("chkSubs").checked = !!(savedTab && savedTab.subs);
      $("chkThumb").checked = !!(savedTab && savedTab.thumb);
      $("chkClip").checked = !!(savedTab && savedTab.clip);
    } else if (isAudio) {
      $("chkSubs").disabled = true;
      $("chkThumb").checked = savedTab ? !!savedTab.thumb : true;
      $("chkClip").checked = !!(savedTab && savedTab.clip);
    }
    if (!state.previewThumbData) {
      $("previewThumb").innerHTML = getPreviewPlaceholderSvg();
    }
    renderDuplicateAndPlaylistUI();
    renderNewSubPanel();
    renderClipPanel();
    recheckLocalDuplicate();
  }

  /* ---------------- Subtitle Panel Helpers (New Download & Attach Modal) ---------------- */
  const QUICK_FALLBACK_SUBS = [
    { code: "fa", name: "Persian (فارسی)", auto: false },
    { code: "en", name: "English", auto: false },
    { code: "ar", name: "Arabic (العربية)", auto: false },
    { code: "tr", name: "Turkish (Türkçe)", auto: false },
    { code: "de", name: "German", auto: false },
    { code: "fr", name: "French", auto: false },
    { code: "es", name: "Spanish", auto: false },
  ];

  function setSegmentedValue(segId, val) {
    const seg = $(segId);
    if (!seg) return;
    seg.querySelectorAll(".seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.val === val);
    });
    syncSegmentedSlider(seg, true);
  }

  function renderSubtitleChips(containerEl, list, selectedSet, searchText, singleOnly, onToggle) {
    const q = (searchText || "").trim().toLowerCase();
    const filtered = list.filter(
      (s) => !q || s.code.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)
    );
    // Cap initial visible list to 60 items when search is empty so 150 auto-translations stay snappy
    const visible = q ? filtered.slice(0, 80) : filtered.slice(0, 48);

    if (visible.length === 0) {
      containerEl.innerHTML = `<span class="hint-text" style="padding:4px 6px;">${escapeHtml(t("sub_no_match"))}</span>`;
      return;
    }

    containerEl.innerHTML = "";
    visible.forEach((sub) => {
      const isSel = selectedSet.has(sub.code);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sub-chip" + (isSel ? " selected" : "");
      btn.title = `${sub.name} (${sub.code})${sub.auto ? " — Auto-generated" : ""}`;
      btn.innerHTML = `<span>${escapeHtml(sub.name)}</span>` + (sub.auto ? `<span class="sub-chip-tag">Auto</span>` : "");
      btn.onclick = () => {
        if (singleOnly) {
          selectedSet.clear();
          selectedSet.add(sub.code);
        } else {
          if (selectedSet.has(sub.code)) selectedSet.delete(sub.code);
          else selectedSet.add(sub.code);
        }
        onToggle();
      };
      containerEl.appendChild(btn);
    });
  }

  function autoSelectPreferredSubs(availList, preferredCsv, singleOnly) {
    const sel = new Set();
    if (!availList || availList.length === 0) return sel;
    const prefs = (preferredCsv || "fa,en")
      .split(",")
      .map((x) => x.trim().toLowerCase())
      .filter(Boolean);

    for (const p of prefs) {
      const match =
        availList.find((s) => s.code.toLowerCase() === p && !s.auto) ||
        availList.find((s) => s.code.toLowerCase().startsWith(p + "-") && !s.auto) ||
        availList.find((s) => s.code.toLowerCase() === p) ||
        availList.find((s) => s.code.toLowerCase().startsWith(p + "-"));
      if (match) {
        sel.add(match.code);
        if (singleOnly) break;
      }
    }
    if (sel.size === 0 && availList.length > 0) {
      sel.add(availList[0].code);
    }
    return sel;
  }

  function renderNewSubPanel() {
    const panel = $("newSubPanel");
    const isSubsOnly = state.newMode === "subtitles";
    const enabled = isSubsOnly || (state.newMode === "video" && $("chkSubs").checked);
    panel.classList.toggle("visible", enabled);
    if (!enabled) return;

    const isBatch = state.newInputMode === "batch";
    $("newSubModeRow").style.display = isSubsOnly ? "none" : "flex";
    $("newSubSourceRow").style.display = (isSubsOnly || isBatch) ? "none" : "flex";

    setSegmentedValue("newSubModeSeg", state.newSubMode);
    setSegmentedValue("newSubSourceSeg", isBatch ? "video" : state.newSubSource);
    setSegmentedValue("newSubFontSeg", state.newSubFontSize);

    const isHard = !isSubsOnly && state.newSubMode === "hard";
    const isLocal = !isSubsOnly && !isBatch && state.newSubSource === "local";

    // If switched to Hard-sub with >1 selected languages, keep only the first one
    if (isHard && state.newSubSelected.size > 1) {
      const first = Array.from(state.newSubSelected)[0];
      state.newSubSelected = new Set([first]);
    }

    $("newSubVideoBox").style.display = isLocal ? "none" : "flex";
    $("newSubLocalBox").style.display = isLocal ? "flex" : "none";
    $("newSubFontRow").style.display = isHard ? "flex" : "none";

    if (!isLocal) {
      const hasFetchedSubs = !isBatch && Array.isArray(state.newSubAvailable) && state.newSubAvailable.length > 0;
      const listToShow = hasFetchedSubs ? state.newSubAvailable : QUICK_FALLBACK_SUBS;
      if (isBatch) {
        $("newSubCountHint").textContent = t("batch_sub_hint");
        $("newSubManualLangRow").style.display = "flex";
      } else if (hasFetchedSubs) {
        $("newSubCountHint").textContent = `${state.newSubAvailable.length} tracks • ${state.newSubSelected.size} selected`;
        $("newSubManualLangRow").style.display = "none";
      } else if (state.fetchedInfo && !state.fetchedInfo.is_playlist && !state.fetchedInfo._quickOnly) {
        $("newSubCountHint").textContent = isSubsOnly ? "No subtitles found on this video" : "No online subs found — try 'From computer'";
        $("newSubManualLangRow").style.display = "flex";
      } else if (state.fetchedInfo && state.fetchedInfo._quickOnly) {
        $("newSubCountHint").textContent = "Loading video subtitle tracks...";
        $("newSubManualLangRow").style.display = "flex";
      } else {
        $("newSubCountHint").textContent = state.fetchedInfo && state.fetchedInfo.is_playlist
          ? "Playlist languages"
          : "Quick pick (or click Preview)";
        $("newSubManualLangRow").style.display = "flex";
      }
      renderSubtitleChips(
        $("newSubChips"),
        listToShow,
        state.newSubSelected,
        state.newSubSearch,
        isHard,
        () => {
          if (!hasFetchedSubs) {
            $("newSubManualLangInput").value = Array.from(state.newSubSelected).join(",");
          }
          renderNewSubPanel();
        }
      );
    }

    if (isSubsOnly) {
      $("newSubHint").textContent = t("hint_sub_only");
    } else if (state.newSubMode === "soft") {
      $("newSubHint").textContent = t("hint_sub_soft");
    } else if (state.newSubMode === "hard") {
      $("newSubHint").textContent = t("hint_sub_hard");
    } else {
      $("newSubHint").textContent = t("hint_sub_srt");
    }
    requestAnimationFrame(() => {
      syncSegmentedSlider($("newSubModeSeg"), false);
      syncSegmentedSlider($("newSubSourceSeg"), false);
      syncSegmentedSlider($("newSubFontSeg"), false);
    });
  }

  function isValidLink(raw) {
    return /^https?:\/\/\S+\.\S+/i.test((raw || "").trim());
  }

  function isPurePlaylistUrl(raw) {
    const s = (raw || "").trim();
    return /\/playlist(?:\?|$)/i.test(s) && /[?&]list=/i.test(s);
  }

  function setPreviewCardVisible(show) {
    const el = $("previewCardReveal");
    if (el) el.classList.toggle("open", !!show);
  }

  function setPreviewLoadingVisible(show) {
    const el = $("previewLoadingReveal");
    if (el) el.classList.toggle("open", !!show);
  }

  function syncNewModalExpansion() {
    if (!isValidLink($("urlInput").value)) {
      setPreviewLoadingVisible(false);
      setPreviewCardVisible(false);
    }
  }

  function resetPreviewState() {
    state.fetchedInfo = null;
    state.duplicateInfo = null;
    state.wantPlaylist = null;
    state.previewThumbPath = "";
    state.previewThumbData = "";
    state.playlistEntries = [];
    state.selectedIndices.clear();
    state.plSearch = "";
    state.lastClickedPlPos = -1;
    state.newSubAvailable = [];
    state.newSubSearch = "";
    state.availableQualities = [];
    state.qualitySizes = {};
    state.availableAudioTracks = [];
    populateAudioTrackOptions("auto");
    updateSizeIndicators();

    $("plSearchInput").value = "";
    const cnInput = $("customNameInput");
    if (cnInput) {
      cnInput.value = "";
      cnInput.placeholder = t("file_name_ph");
    }
    const cnRow = $("customNameRow");
    if (cnRow) cnRow.style.display = "block";
    $("plRangeInput").value = "";
    $("newSubSearchInput").value = "";
    $("previewThumb").classList.remove("loading");
    $("previewThumb").innerHTML = getPreviewPlaceholderSvg();
    $("previewTitle").textContent = "";
    $("previewMeta").textContent = "";
    $("inlineSigninBtn").style.display = "none";
    $("switchPlaylistModeBtn").style.display = "none";
    $("newModalError").style.display = "none";
    setPreviewLoadingVisible(false);
    setPreviewCardVisible(false);
    renderDuplicateAndPlaylistUI();
    renderNewSubPanel();
  }

  let bootPromise = null;

  async function openNewModal(initialUrl = "", initialMode = "single") {
    if (!state.settings && bootPromise) {
      await bootPromise;
    }
    if (!state.settings) return;
    resetPreviewState();

    const savedSubMode = state.settings.subtitle_mode || (state.settings.subtitles ? "soft" : "none");
    state.tabPrefs = {
      video: {
        format: state.settings.default_video_format || "mp4",
        quality: state.settings.default_video_quality || "1080p",
        audioTrack: "auto",
        subs: savedSubMode !== "none",
        thumb: false,
        clip: false,
      },
      audio: {
        format: state.settings.default_audio_format || "mp3",
        quality: state.settings.default_audio_quality || "320k",
        thumb: true,
        clip: false,
      },
      subtitles: {
        format: state.settings.default_subtitle_format || "srt",
      },
    };

    state.newSubMode = savedSubMode !== "none" ? savedSubMode : "soft";
    state.newSubSource = "video";
    state.newSubFontSize = state.settings.subtitle_font_size || "medium";
    const prefLangs = (state.settings.subtitle_langs || "en")
      .split(",")
      .map((x) => x.trim())
      .filter(Boolean);
    state.newSubSelected = new Set(prefLangs.length ? prefLangs : ["en"]);
    $("newSubManualLangInput").value = Array.from(state.newSubSelected).join(",");
    $("newSubFileInput").value = "";

    $("chkSkip").checked = true;
    $("clipStartInput").value = "";
    $("clipEndInput").value = "";
    $("batchUrlInput").value = "";

    const startUrl = (initialUrl || "").trim();
    const useBatch = initialMode === "batch" || hasMultipleUrls(startUrl);
    if (useBatch) {
      $("urlInput").value = "";
      $("batchUrlInput").value = startUrl;
      state.newInputMode = "batch";
    } else {
      $("urlInput").value = startUrl;
      state.newInputMode = "single";
    }

    setNewMode(state.settings.default_mode || "video", false);
    setNewInputMode(useBatch ? "batch" : "single", false);

    $("saveDirInput").value = state.settings.download_dir || "";
    state.targetDriveFreeBytes = (state.engine && state.engine.disk_free_bytes) || 0;
    refreshTargetDriveFreeSpace();

    $("newModal").classList.add("open");
    requestAnimationFrame(() => refreshAllSegmentedSliders(false));
    setTimeout(() => {
      if (useBatch) $("batchUrlInput").focus();
      else $("urlInput").focus();
    }, 30);

    if (!useBatch && isValidLink(startUrl)) {
      triggerPreviewFetch();
    }
  }

  function closeNewModal() {
    state.fetchSeq++;
    $("newModal").classList.remove("open");
  }

  async function recheckLocalDuplicate() {
    if (state.newInputMode === "batch" || !state.fetchedInfo || !api()) return;
    const info = state.fetchedInfo;
    const qual = state.newMode === "subtitles" ? "" : ($("qualitySelect") ? $("qualitySelect").value : "");
    const aTrack = (state.newMode === "video" && !info.is_playlist && $("audioTrackSelect") && $("audioTrackSelect").value !== "auto")
      ? $("audioTrackSelect").value
      : "";
    const dup = await api().check_url_duplicate(
      info.url,
      info.title,
      info.id,
      info.is_playlist,
      state.playlistEntries,
      $("saveDirInput").value.trim(),
      $("formatSelect").value,
      qual,
      aTrack
    );
    if (dup) {
      state.duplicateInfo = dup;
      if (info.is_playlist && Array.isArray(dup.entries)) {
        state.playlistEntries = dup.entries;
      }
      renderDuplicateAndPlaylistUI();
    }
  }

  function applyFetchedPreviewResult(res, url) {
    state.fetchedInfo = res.info;
    state.duplicateInfo = res.duplicate || null;
    state.previewThumbPath = res.thumb_path || state.previewThumbPath;
    state.previewThumbData = res.thumb_data || state.previewThumbData;

    $("previewTitle").textContent = res.info.title || url;
    const parts = [];
    if (res.info.channel) parts.push(res.info.channel);
    if (res.info.is_playlist) {
      parts.push(`${t("playlist")} (${res.info.playlist_count})`);
      state.availableQualities = [];
      state.qualitySizes = {};
      state.availableAudioTracks = [];
      state.playlistEntries = Array.isArray(res.info.entries) ? res.info.entries : [];
      const newOnes = state.playlistEntries.filter((e) => !e.already_downloaded);
      const toSelect = (newOnes.length > 0 && newOnes.length < state.playlistEntries.length)
        ? newOnes
        : state.playlistEntries;
      state.selectedIndices = new Set(toSelect.map((e) => e.index));
      $("chkSkip").checked = newOnes.length > 0;
      populateQualityOptions();
      populateAudioTrackOptions("auto");
    } else {
      state.playlistEntries = [];
      state.selectedIndices.clear();
      const cnInput = $("customNameInput");
      if (cnInput) cnInput.placeholder = res.info.title || t("file_name_ph");
      if (res.info.duration) parts.push(formatDuration(res.info.duration));
      const availQuals = Array.isArray(res.info.available_qualities) ? res.info.available_qualities : [];
      state.availableQualities = availQuals;
      state.qualitySizes = (res.info.quality_sizes && typeof res.info.quality_sizes === "object") ? res.info.quality_sizes : {};
      state.availableAudioTracks = Array.isArray(res.info.available_audio_tracks) ? res.info.available_audio_tracks : [];
      populateQualityOptions();
      populateAudioTrackOptions();
      const availSubs = Array.isArray(res.info.available_subtitles) ? res.info.available_subtitles : [];
      state.newSubAvailable = availSubs;
      if (availSubs.length > 0) {
        parts.push(`${availSubs.length} subs`);
        state.newSubSelected = autoSelectPreferredSubs(
          availSubs,
          state.settings ? state.settings.subtitle_langs : "fa,en",
          state.newMode === "video" && state.newSubMode === "hard"
        );
      }
    }
    $("previewMeta").textContent = parts.join("  •  ") || t("ready_to_dl");
    if (res.thumb_data && String(res.thumb_data).startsWith("data:image/")) {
      $("previewThumb").innerHTML = `<img src="${escapeHtml(res.thumb_data)}" alt="" />`;
    } else {
      $("previewThumb").innerHTML = getPreviewPlaceholderSvg();
    }
    setPreviewLoadingVisible(false);
    setPreviewCardVisible(true);
    renderDuplicateAndPlaylistUI();
    renderNewSubPanel();
    renderClipPanel();
    // Re-verify duplicate status with the exact resolved quality dropdown value
    recheckLocalDuplicate();
  }

  async function triggerPreviewFetch() {
    if (state.newInputMode === "batch") return;
    const url = $("urlInput").value.trim();
    if (!isValidLink(url) || !api()) return;
    syncNewModalExpansion();
    const seq = ++state.fetchSeq;
    const saveDir = $("saveDirInput").value.trim();
    const targetExt = $("formatSelect").value;
    const targetQual = state.newMode === "subtitles" ? "" : ($("qualitySelect") ? $("qualitySelect").value : "");
    const targetAudio = (state.newMode === "video" && $("audioTrackSelect") && $("audioTrackSelect").value !== "auto")
      ? $("audioTrackSelect").value
      : "";

    const isSameUrl = !!(state.fetchedInfo && state.fetchedInfo.url === url);
    $("fetchInfoBtn").disabled = true;
    $("fetchInfoBtn").textContent = t("loading");
    $("inlineSigninBtn").style.display = "none";
    $("switchPlaylistModeBtn").style.display = "none";
    if (!isSameUrl) {
      state.fetchedInfo = null;
      state.duplicateInfo = null;
      state.playlistEntries = [];
      state.selectedIndices.clear();
      const cnInput = $("customNameInput");
      if (cnInput) cnInput.placeholder = t("file_name_ph");
      state.availableAudioTracks = [];
      state.availableQualities = [];
      state.qualitySizes = {};
      state.previewThumbData = "";
      state.previewThumbPath = "";
      populateAudioTrackOptions("auto");
      populateQualityOptions();
      renderDuplicateAndPlaylistUI();
      setPreviewCardVisible(false);
    }

    try {
      // Check warm in-memory cache first (<1ms for BOTH single videos AND playlists!)
      if (state.wantPlaylist === null) {
        try {
          const qres = await api().quick_preview_url(url, saveDir, targetExt, targetQual, targetAudio);
          if (seq !== state.fetchSeq) return;
          if (qres && qres.ok && qres.from_cache && qres.info) {
            if (qres.engine) {
              Object.assign(state.engine, qres.engine);
              renderTopAndBottomBars();
            }
            applyFetchedPreviewResult(qres, url);
            return;
          }
        } catch (_) {}
      }

      // Show sleek hairline loading bar only when a network fetch is actually running
      setPreviewLoadingVisible(true);
      const isWaitingPl = isPurePlaylistUrl(url) || state.wantPlaylist === true;
      if (isWaitingPl) {
        $("startDownloadBtn").disabled = true;
        $("startDownloadBtn").textContent = t("loading_playlist");
      }

      const res = await api().preview_url(url, state.wantPlaylist, saveDir, targetExt, targetQual, targetAudio);
      if (seq !== state.fetchSeq) return;
      setPreviewLoadingVisible(false);
      if (res.engine) {
        Object.assign(state.engine, res.engine);
        renderTopAndBottomBars();
      }
      if (res.ok) {
        applyFetchedPreviewResult(res, url);
      } else {
        state.fetchedInfo = null;
        state.duplicateInfo = null;
        state.playlistEntries = [];
        state.availableAudioTracks = [];
        populateAudioTrackOptions("auto");
        renderDuplicateAndPlaylistUI();
        if (res.needs_signin) {
          $("previewThumb").innerHTML = getPreviewPlaceholderSvg();
          $("previewTitle").textContent = t("yt_signin_needed_title");
          $("previewMeta").textContent = t("yt_signin_needed_sub");
          $("inlineSigninBtn").textContent = t("signin_yt");
          $("inlineSigninBtn").style.display = "inline-flex";
          setPreviewCardVisible(true);
        } else {
          // Site has no preview or returned an error (e.g. non-YouTube login required) — surface error cleanly if informative
          if (res.error && !res.error.toLowerCase().includes("could not read media info")) {
            $("previewThumb").innerHTML = getPreviewPlaceholderSvg();
            $("previewTitle").textContent = t("preview_failed_title");
            $("previewMeta").textContent = res.error;
            $("inlineSigninBtn").style.display = "none";
            setPreviewCardVisible(true);
          } else {
            setPreviewCardVisible(false);
          }
          $("newFooterHint").textContent = t("preview_unavailable_hint");
        }
      }
    } catch (err) {
      if (seq === state.fetchSeq) {
        setPreviewLoadingVisible(false);
        setPreviewCardVisible(false);
        renderDuplicateAndPlaylistUI();
        $("newFooterHint").textContent = t("preview_unavailable_hint");
      }
    } finally {
      if (seq === state.fetchSeq) {
        setPreviewLoadingVisible(false);
        $("fetchInfoBtn").disabled = false;
        $("fetchInfoBtn").textContent = t("preview");
        $("previewThumb").classList.remove("loading");
      }
    }
  }

  async function submitNewDownload() {
    const errEl = $("newModalError");
    if (state.newInputMode === "batch") {
      if (!api()) return;
      const parsed = parseBatchUrls($("batchUrlInput").value);
      if (parsed.totalValid === 0) {
        errEl.textContent = t("batch_err_empty");
        errEl.style.display = "block";
        return;
      }
      if (parsed.totalValid > MAX_BATCH_URLS) {
        errEl.textContent = t("batch_err_too_many", { max: MAX_BATCH_URLS });
        errEl.style.display = "block";
        return;
      }

      const isSubsOnly = state.newMode === "subtitles";
      const subsEnabled = isSubsOnly || (state.newMode === "video" && !$("chkSubs").disabled && $("chkSubs").checked);
      let subLangsStr = "";
      if (subsEnabled) {
        const manualTxt = $("newSubManualLangInput").value.trim();
        subLangsStr = manualTxt || Array.from(state.newSubSelected).join(",");
        if (!subLangsStr) {
          errEl.textContent = t("err_select_sub_lang");
          errEl.style.display = "block";
          return;
        }
      }

      const batchPayload = {
        urls: parsed.urls,
        mode: state.newMode,
        format: $("formatSelect").value,
        quality: isSubsOnly ? subLangsStr : $("qualitySelect").value,
        save_dir: $("saveDirInput").value.trim(),
        subtitles: subsEnabled,
        subtitle_mode: isSubsOnly ? "separate" : (subsEnabled ? state.newSubMode : "none"),
        subtitle_source: "video",
        subtitle_file: "",
        subtitle_langs: subLangsStr,
        subtitle_font_size: state.newSubFontSize,
        embed_thumbnail: isSubsOnly ? false : $("chkThumb").checked,
      };

      closeNewModal();
      const res = await api().start_batch_download(batchPayload);
      if (res && res.ok) {
        toast(t("batch_queued_toast", { n: res.count || parsed.totalValid }));
      } else if (res && res.error) {
        toast(localizeBackendText(res.error));
      }
      return;
    }

    const url = $("urlInput").value.trim();
    if (!/^https?:\/\//i.test(url)) {
      errEl.textContent = t("err_invalid_url");
      errEl.style.display = "block";
      return;
    }
    if (!api()) return;

    const matchedInfo = (state.fetchedInfo && state.fetchedInfo.url === url) ? state.fetchedInfo : null;
    // Prevent hitting Enter on a pure /playlist?list= link before its playlist picker finishes loading
    if ((isPurePlaylistUrl(url) || state.wantPlaylist === true) && !matchedInfo) {
      errEl.textContent = t("wait_playlist_preview");
      errEl.style.display = "block";
      if (!$("fetchInfoBtn").disabled) triggerPreviewFetch();
      return;
    }
    const isPl = !!(matchedInfo && matchedInfo.is_playlist);
    if (isPl && state.selectedIndices.size === 0) {
      errEl.textContent = t("err_select_pl_1");
      errEl.style.display = "block";
      return;
    }

    const isSingleDuplicate = !isPl && !!(matchedInfo && state.duplicateInfo && state.duplicateInfo.is_duplicate);
    let selectedIndicesPayload = null;
    if (isPl && state.selectedIndices.size < state.playlistEntries.length) {
      selectedIndicesPayload = Array.from(state.selectedIndices).sort((a, b) => a - b);
    }

    // If user explicitly picked already-downloaded items in playlist picker while 'Skip' would block all of them, honor their selection!
    let skipExistingFlag = true;
    if (isPl) {
      const anyNewPicked = state.playlistEntries.some((e) => state.selectedIndices.has(e.index) && !e.already_downloaded);
      skipExistingFlag = anyNewPicked ? $("chkSkip").checked : false;
    }

    const isSubsOnly = state.newMode === "subtitles";
    const subsEnabled = isSubsOnly || (state.newMode === "video" && !$("chkSubs").disabled && $("chkSubs").checked);
    let subLangsStr = "";
    let subFileStr = "";
    if (subsEnabled) {
      if (!isSubsOnly && state.newSubSource === "local") {
        subFileStr = $("newSubFileInput").value.trim();
        if (!subFileStr) {
          errEl.textContent = t("err_choose_local_sub");
          errEl.style.display = "block";
          return;
        }
      } else {
        const hasFetchedSubs = Array.isArray(state.newSubAvailable) && state.newSubAvailable.length > 0;
        if (hasFetchedSubs) {
          subLangsStr = Array.from(state.newSubSelected).join(",");
        } else {
          const manualTxt = $("newSubManualLangInput").value.trim();
          subLangsStr = manualTxt || Array.from(state.newSubSelected).join(",");
        }
        if (!subLangsStr) {
          errEl.textContent = t("err_select_sub_lang");
          errEl.style.display = "block";
          return;
        }
      }
    }

    let clipStartStr = "";
    let clipEndStr = "";
    if (!isPl && !isSubsOnly && $("chkClip").checked) {
      clipStartStr = $("clipStartInput").value.trim();
      clipEndStr = $("clipEndInput").value.trim();
      const s = parseTimestampSec(clipStartStr);
      const e = parseTimestampSec(clipEndStr);
      if (isNaN(s) || isNaN(e)) {
        errEl.textContent = t("clip_err_range");
        errEl.style.display = "block";
        return;
      }
      if (s === null && e === null) {
        errEl.textContent = t("clip_err_empty");
        errEl.style.display = "block";
        return;
      }
      if (s !== null && e !== null && e <= s) {
        errEl.textContent = t("clip_err_range");
        errEl.style.display = "block";
        return;
      }
    }

    let selectedAudioTrack = "";
    let selectedAudioLabel = "";
    if (!isPl && state.newMode === "video" && $("audioTrackSelect")) {
      const aVal = $("audioTrackSelect").value;
      if (aVal && aVal !== "auto") {
        selectedAudioTrack = aVal;
        const found = (state.availableAudioTracks || []).find((tr) => tr.selector === aVal);
        selectedAudioLabel = found ? (found.short_label || found.label) : "";
      }
    }

    const payload = {
      url,
      mode: state.newMode,
      format: $("formatSelect").value,
      quality: isSubsOnly ? subLangsStr : $("qualitySelect").value,
      audio_track: selectedAudioTrack,
      audio_track_label: selectedAudioLabel,
      custom_filename: isPl ? "" : (($("customNameInput") && $("customNameInput").value.trim()) || ""),
      save_dir: $("saveDirInput").value.trim(),
      is_playlist: isPl,
      selected_indices: selectedIndicesPayload,
      skip_existing: skipExistingFlag,
      force_overwrite: isSingleDuplicate,
      subtitles: subsEnabled,
      subtitle_mode: isSubsOnly ? "separate" : (subsEnabled ? state.newSubMode : "none"),
      subtitle_source: isSubsOnly ? "video" : state.newSubSource,
      subtitle_file: subFileStr,
      subtitle_langs: subLangsStr,
      subtitle_font_size: state.newSubFontSize,
      clip_start: clipStartStr,
      clip_end: clipEndStr,
      embed_thumbnail: isSubsOnly ? false : $("chkThumb").checked,
      fetched_info: matchedInfo,
      preview_thumb_path: matchedInfo ? state.previewThumbPath : "",
    };

    closeNewModal();
    await api().start_download(payload);
  }

  /* ---------------- Attach Subtitle Modal (Right-Click on Completed Video) ---------------- */
  function openAttachSubModal(item) {
    if (!item || !item.output_path) return;
    state.attachItem = item;
    state.attachMode = "soft";
    state.attachSource = "local";
    state.attachFontSize = (state.settings && state.settings.subtitle_font_size) || "medium";
    state.attachSearch = "";
    if (state.attachFetchedUrl !== item.url) {
      state.attachAvailable = [];
      state.attachSelected = new Set();
      state.attachFetchedUrl = "";
    }

    $("attachTargetTitle").textContent = item.title || "Video";
    $("attachTargetFile").textContent = item.output_path;
    $("attachFileInput").value = "";
    $("attachSubSearchInput").value = "";
    $("attachModalError").style.display = "none";
    $("attachKeepOriginal").checked = false;

    const hasUrl = !!(item.url && /^https?:\/\//i.test(item.url));
    $("attachSourceVideoBtn").style.display = hasUrl ? "inline-flex" : "none";

    renderAttachSubUI();
    $("attachSubModal").classList.add("open");
    requestAnimationFrame(() => refreshAllSegmentedSliders(false));
  }

  function closeAttachSubModal() {
    $("attachSubModal").classList.remove("open");
    state.attachItem = null;
  }

  function renderAttachSubUI() {
    setSegmentedValue("attachModeSeg", state.attachMode);
    setSegmentedValue("attachSourceSeg", state.attachSource);
    setSegmentedValue("attachFontSeg", state.attachFontSize);

    const isHard = state.attachMode === "hard";
    const isLocal = state.attachSource === "local";

    if (isHard && state.attachSelected.size > 1) {
      state.attachSelected = new Set([Array.from(state.attachSelected)[0]]);
    }

    $("attachLocalBox").style.display = isLocal ? "block" : "none";
    $("attachVideoBox").style.display = isLocal ? "none" : "block";
    $("attachFontBox").style.display = isHard ? "flex" : "none";

    $("attachModeHint").textContent = isHard ? t("attach_hint_hard") : t("attach_hint_soft");
    $("attachFooterHint").textContent = isHard ? t("attach_footer_hard") : t("attach_footer_soft");

    if (!isLocal) {
      if (state.attachAvailable.length > 0) {
        renderSubtitleChips(
          $("attachSubChips"),
          state.attachAvailable,
          state.attachSelected,
          state.attachSearch,
          isHard,
          () => renderAttachSubUI()
        );
        $("attachSubStatusHint").textContent = `${state.attachAvailable.length} subtitles available • ${state.attachSelected.size} selected`;
      } else {
        $("attachSubChips").innerHTML = `<span class="hint-text" style="padding:6px;">No subtitles loaded yet.</span>`;
      }
    }
    requestAnimationFrame(() => {
      syncSegmentedSlider($("attachModeSeg"), false);
      syncSegmentedSlider($("attachSourceSeg"), false);
      syncSegmentedSlider($("attachFontSeg"), false);
    });
  }

  async function fetchAttachVideoSubtitles() {
    if (!state.attachItem || !state.attachItem.url || !api()) return;
    const btn = $("attachFetchSubsBtn");
    btn.disabled = true;
    btn.textContent = "Loading...";
    $("attachSubStatusHint").textContent = "Fetching available subtitles from video link...";
    $("attachSubChips").innerHTML = `<span class="hint-text" style="padding:6px;">Loading subtitle tracks...</span>`;
    try {
      const res = await api().fetch_video_subtitles(state.attachItem.url);
      if (res && res.ok) {
        state.attachAvailable = Array.isArray(res.subtitles) ? res.subtitles : [];
        state.attachFetchedUrl = state.attachItem.url;
        state.attachSelected = autoSelectPreferredSubs(
          state.attachAvailable,
          state.settings ? state.settings.subtitle_langs : "fa,en",
          state.attachMode === "hard"
        );
        if (state.attachAvailable.length === 0) {
          $("attachSubStatusHint").textContent = "This video has no online subtitles — use 'From computer' instead.";
        }
      } else {
        $("attachSubStatusHint").textContent = (res && res.error) || "Could not fetch subtitles.";
      }
    } catch (e) {
      $("attachSubStatusHint").textContent = String(e);
    } finally {
      btn.disabled = false;
      btn.textContent = "Reload";
      renderAttachSubUI();
    }
  }

  async function submitAttachSub() {
    if (!state.attachItem || !api()) return;
    const errEl = $("attachModalError");
    errEl.style.display = "none";

    const isLocal = state.attachSource === "local";
    const subFile = $("attachFileInput").value.trim();
    const subLangs = Array.from(state.attachSelected).join(",");

    if (isLocal && !subFile) {
      errEl.textContent = "Please choose a subtitle file (.srt, .ass, or .vtt).";
      errEl.style.display = "block";
      return;
    }
    if (!isLocal && !subLangs) {
      errEl.textContent = "Please select a subtitle language from the list.";
      errEl.style.display = "block";
      return;
    }

    const payload = {
      item_id: state.attachItem.id,
      subtitle_mode: state.attachMode,
      subtitle_source: state.attachSource,
      subtitle_file: subFile,
      subtitle_langs: subLangs,
      font_size: state.attachFontSize,
      keep_original: $("attachKeepOriginal").checked,
    };

    const res = await api().attach_subtitle_to_item(payload);
    if (res && res.ok) {
      closeAttachSubModal();
      toast(payload.subtitle_mode === "hard" ? t("toast_burning_hard") : t("toast_embedding_soft"));
    } else {
      errEl.textContent = localizeBackendText((res && res.error) || "Could not start subtitle task.");
      errEl.style.display = "block";
    }
  }

  /* ---------------- Settings Modal ---------------- */
  function setSettingsTab(tabId, animate = true) {
    const valid = ["general", "network", "accounts", "about"];
    const nextTab = valid.includes(tabId) ? tabId : "general";
    state.settingsTab = nextTab;
    const bar = $("settingsTabBar");
    if (bar) {
      bar.querySelectorAll(".seg-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.tab === nextTab);
      });
    }
    const modal = $("settingsModal");
    if (modal) {
      modal.querySelectorAll(".settings-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.dataset.tab === nextTab);
      });
      const body = modal.querySelector(".settings-modal-body");
      if (body) body.scrollTop = 0;
    }
    if (bar) syncSegmentedSlider(bar, animate);
  }

  function syncAppearancePickerUI(themeChoice, accentChoice) {
    const validTheme = ["light", "dark", "system"].includes(themeChoice) ? themeChoice : "light";
    const validAccent = VALID_ACCENTS.includes(accentChoice) ? accentChoice : "amber";
    document.querySelectorAll("#themeCardGroup .theme-card").forEach((card) => {
      card.classList.toggle("active", card.dataset.themeChoice === validTheme);
    });
    document.querySelectorAll("#accentSwatchGroup .accent-swatch").forEach((sw) => {
      sw.classList.toggle("active", sw.dataset.accentChoice === validAccent);
    });
  }

  function refreshSettingsEngineRows() {
    const eng = state.engine || {};
    const setRow = (dotId, verId, pillId, ok, verText, showMissingPill) => {
      const dot = $(dotId);
      if (dot) dot.className = "dot " + (ok ? "dot-green" : "dot-orange");
      const ver = $(verId);
      if (ver) {
        ver.textContent = verText;
        ver.title = verText;
      }
      const pill = $(pillId);
      if (pill) {
        if (ok) {
          pill.style.display = "inline-flex";
          pill.className = "ready-pill";
          pill.innerHTML = `<span class="ready-check">✓</span><span>${escapeHtml(t("engine_ready"))}</span>`;
        } else if (showMissingPill) {
          pill.style.display = "inline-flex";
          pill.className = "ready-pill missing";
          pill.innerHTML = `<span>${escapeHtml(t("engine_missing"))}</span>`;
        } else {
          pill.style.display = "none";
        }
      }
    };

    const ytVer = eng.ytdlp_ver || "--";
    setRow("ytdlpDot", "ytdlpVerText", "ytdlpStatusPill", Boolean(ytVer && ytVer !== "--" && ytVer !== "Not installed"), ytVer, true);
    setRow("ffmpegDot", "ffmpegVerText", "ffmpegStatusPill", !!eng.ffmpeg_ok, eng.ffmpeg_ok ? (eng.ffmpeg_ver || "Ready") : t("engine_missing"), false);
    setRow("aria2Dot", "aria2VerText", "aria2StatusPill", !!eng.aria2_ok, eng.aria2_ok ? (eng.aria2_ver || "Ready") : t("engine_missing"), true);
    setRow("jsRuntimeDot", "jsRuntimeVerText", "jsRuntimeStatusPill", !!eng.js_ok, eng.js_ok ? (eng.js_ver || "Ready") : t("engine_missing"), false);

    if ($("installFfmpegSettingsBtn")) {
      $("installFfmpegSettingsBtn").style.display = eng.ffmpeg_ok ? "none" : "inline-flex";
    }
    if ($("installDenoSettingsBtn")) {
      $("installDenoSettingsBtn").style.display = eng.js_ok ? "none" : "inline-flex";
    }
  }

  function refreshSettingsAuthAndProxyUI() {
    const signed = !!state.engine.signed_in;
    $("ytAuthDot").className = "dot " + (signed ? "dot-green" : "dot-muted");
    $("ytAuthLabel").textContent = signed ? t("signed_in_yt") : t("not_signed_in");
    $("ytSigninBtn").style.display = signed ? "none" : "inline-flex";
    $("ytRefreshBtn").style.display = signed ? "inline-flex" : "none";
    $("ytSignoutBtn").style.display = signed ? "inline-flex" : "none";

    const pxOn = !!state.engine.proxy_active;
    $("setProxyDot").className = "dot " + (pxOn ? "dot-green" : "dot-muted");
    $("setProxyStatus").textContent = pxOn
      ? t("proxy_active_lbl", { lbl: state.engine.proxy_label })
      : t("proxy_direct_lbl");

    const aboutDot = $("settingsAboutDot");
    if (aboutDot) {
      aboutDot.style.display = (!state.engine.ffmpeg_ok || !state.engine.js_ok) ? "inline-block" : "none";
    }
    refreshSettingsEngineRows();
  }

  function openSettingsModal(initialTab = "general") {
    if (!state.settings) return;
    state.settingsDraftTheme = state.settings.theme || "light";
    state.settingsDraftAccent = VALID_ACCENTS.includes(state.settings.accent_color) ? state.settings.accent_color : "amber";
    syncAppearancePickerUI(state.settingsDraftTheme, state.settingsDraftAccent);

    refreshSettingsAuthAndProxyUI();
    $("setProxyMode").value = state.settings.proxy_mode || "system";
    $("setCustomProxy").value = state.settings.custom_proxy || "";
    $("customProxyRow").style.display = $("setProxyMode").value === "custom" ? "flex" : "none";

    $("cookieSourceSelect").value = state.settings.cookies_source || "none";
    $("cookieFileInput").value = state.settings.cookies_file || "";
    $("cookieFileRow").style.display = $("cookieSourceSelect").value === "file" ? "flex" : "none";

    $("setTurboConns").value = String(state.settings.turbo_connections || 8);
    $("setForceIpv4").checked = state.settings.force_ipv4 !== false;
    $("setDownloadDir").value = state.settings.download_dir || "";
    if ($("setSlowMode")) $("setSlowMode").checked = !!state.settings.slow_mode;
    $("setSlowLimit").value = String(Number(state.settings.slow_mode_mbs || 2.0).toFixed(1));
    $("setConcurrent").value = String(state.settings.max_concurrent || 2);
    $("setAutoResume").checked = !!state.settings.auto_resume_on_startup;
    $("setSubLangs").value = state.settings.subtitle_langs || "en";
    $("setSubFontSize").value = state.settings.subtitle_font_size || "medium";

    $("appVerText").textContent = `MediaDrop v${state.engine.app_version || "1.0.0"}`;
    $("appUpdateStatusText").style.display = "none";
    $("openAppUpdateBtn").style.display = "none";
    refreshSettingsEngineRows();
    $("updateStatusText").style.display = "none";
    setSettingsTab(initialTab, false);
    $("settingsModal").classList.add("open");
    requestAnimationFrame(() => syncSegmentedSlider($("settingsTabBar"), false));
  }

  function closeSettingsModal(revertPreview = true) {
    $("settingsModal").classList.remove("open");
    if (revertPreview && state.settings) {
      applyAccentColor(state.settings.accent_color || "amber");
      applyTheme(state.settings.theme || "light", false);
    }
  }

  async function saveSettingsFromModal() {
    if (!api()) return;
    const patch = {
      theme: state.settingsDraftTheme || "light",
      accent_color: state.settingsDraftAccent || "amber",
      proxy_mode: $("setProxyMode").value,
      custom_proxy: $("setCustomProxy").value.trim(),
      cookies_source: $("cookieSourceSelect").value,
      cookies_file: $("cookieFileInput").value.trim(),
      turbo_connections: parseInt($("setTurboConns").value, 10) || 8,
      force_ipv4: $("setForceIpv4").checked,
      download_dir: $("setDownloadDir").value.trim(),
      slow_mode: $("setSlowMode") ? $("setSlowMode").checked : false,
      slow_mode_mbs: parseFloat($("setSlowLimit").value) || 2.0,
      max_concurrent: parseInt($("setConcurrent").value, 10) || 2,
      auto_resume_on_startup: $("setAutoResume").checked,
      subtitle_langs: $("setSubLangs").value.trim() || "en",
      subtitle_font_size: $("setSubFontSize").value || "medium",
    };
    if (state.settings) Object.assign(state.settings, patch);
    closeSettingsModal(false);
    await api().update_settings(patch);
    toast(t("settings_saved"));
  }

  /* ---------------- Event Wiring ---------------- */
  function bindEvents() {
    $("filterBtn").onclick = (e) => {
      e.stopPropagation();
      const willOpen = !$("filterMenu").classList.contains("open");
      $("filterMenu").classList.toggle("open", willOpen);
      $("filterBtn").classList.toggle("menu-open", willOpen);
    };

    document.addEventListener("click", () => {
      $("filterMenu").classList.remove("open");
      $("filterBtn").classList.remove("menu-open");
      $("ctxMenu").classList.remove("open");
    });

    window.addEventListener("resize", () => refreshAllSegmentedSliders(false));

    document.addEventListener("contextmenu", (e) => {
      const target = e.target;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) {
        const tp = (target.type || "text").toLowerCase();
        if (tp === "text" || tp === "url" || tp === "search" || target.tagName === "TEXTAREA") {
          e.preventDefault();
          e.stopPropagation();
          openInputContextMenu(e.clientX, e.clientY, target);
        }
      }
    });

    $("resetFilterBtn").onclick = () => {
      state.activeFilter = "all";
      state.searchQuery = "";
      renderAll();
    };

    $("clearDoneBtn").onclick = () => api() && api().clear_completed();
    $("langBtn").onclick = () => {
      const next = currentLang() === "fa" ? "en" : "fa";
      if (state.settings) state.settings.language = next;
      applyLanguage(next);
      renderAll();
      requestAnimationFrame(() => refreshAllSegmentedSliders(false));
      if (api()) api().update_settings({ language: next });
      toast(t("lang_switched_toast"));
    };
    $("statusPill").onclick = () => openSettingsModal(state.engine && !state.engine.ffmpeg_ok ? "about" : "network");
    $("openFolderBtn").onclick = () => api() && api().open_default_folder();
    $("newDownloadBtn").onclick = () => openNewModal();
    $("settingsTabBar").querySelectorAll(".seg-btn").forEach((btn) => {
      btn.onclick = () => setSettingsTab(btn.dataset.tab, true);
    });

    const startFfmpegInstall = async () => {
      if (!api()) return;
      const b1 = $("installFfmpegBannerBtn");
      const b2 = $("installFfmpegSettingsBtn");
      if (b1) { b1.disabled = true; b1.textContent = t("installing_ffmpeg", { pct: 0 }); }
      if (b2) { b2.disabled = true; b2.textContent = t("installing_ffmpeg", { pct: 0 }); }
      if ($("ffmpegBannerDetail")) {
        $("ffmpegBannerDetail").style.display = "inline";
        $("ffmpegBannerDetail").textContent = "Connecting...";
      }
      await api().install_ffmpeg();
    };
    if ($("installFfmpegBannerBtn")) $("installFfmpegBannerBtn").onclick = startFfmpegInstall;
    if ($("installFfmpegSettingsBtn")) $("installFfmpegSettingsBtn").onclick = startFfmpegInstall;

    if ($("installDenoSettingsBtn")) {
      $("installDenoSettingsBtn").onclick = async () => {
        if (!api()) return;
        const btn = $("installDenoSettingsBtn");
        btn.disabled = true;
        btn.textContent = t("installing_deno", { pct: 0 });
        await api().install_deno();
      };
    }

    $("resumeAllBtn").onclick = () => api() && api().resume_all();
    $("dismissBannerBtn").onclick = () => {
      state.bannerDismissed = true;
      renderTopAndBottomBars();
    };

    // Bottom bar toggles (instant 0ms optimistic UI + lightweight backend sync)
    $("turboModeToggle").onchange = (e) => {
      const on = e.target.checked;
      if (state.settings) state.settings.turbo_mode = on;
      $("turboSwitchLabel").classList.toggle("turbo-on", on);
      if (api()) api().update_settings({ turbo_mode: on });
      toast(on ? t("turbo_on_toast") : t("turbo_off_toast"));
    };
    $("unitMbs").onclick = () => {
      if (state.settings) state.settings.speed_unit = "MB/s";
      renderTopAndBottomBars();
      if (api()) api().update_settings({ speed_unit: "MB/s" });
    };
    $("unitMbps").onclick = () => {
      if (state.settings) state.settings.speed_unit = "Mbps";
      renderTopAndBottomBars();
      if (api()) api().update_settings({ speed_unit: "Mbps" });
    };
    $("themeBtn").onclick = () => {
      const next = resolveEffectiveTheme(state.settings && state.settings.theme) === "dark" ? "light" : "dark";
      if (state.settings) state.settings.theme = next;
      state.settingsDraftTheme = next;
      applyTheme(next, true, $("themeBtn"));
      if (api()) api().update_settings({ theme: next });
    };

    if (window.matchMedia) {
      const darkMQ = window.matchMedia("(prefers-color-scheme: dark)");
      const onSysThemeChange = () => {
        if (state.settings && state.settings.theme === "system") {
          applyTheme("system", true);
          if (api()) api().update_settings({ theme: "system" });
        }
      };
      if (typeof darkMQ.addEventListener === "function") darkMQ.addEventListener("change", onSysThemeChange);
    }

    document.querySelectorAll("#themeCardGroup .theme-card").forEach((card) => {
      card.onclick = () => {
        const choice = card.dataset.themeChoice || "light";
        state.settingsDraftTheme = choice;
        syncAppearancePickerUI(choice, state.settingsDraftAccent);
        applyTheme(choice, true);
      };
    });

    document.querySelectorAll("#accentSwatchGroup .accent-swatch").forEach((sw) => {
      sw.onclick = () => {
        const choice = sw.dataset.accentChoice || "amber";
        state.settingsDraftAccent = choice;
        syncAppearancePickerUI(state.settingsDraftTheme, choice);
        applyAccentColor(choice);
      };
    });

    const restoreBtn = $("restoreDefaultsBtn");
    if (restoreBtn) {
      restoreBtn.onclick = () => {
        state.settingsDraftTheme = "light";
        state.settingsDraftAccent = "amber";
        syncAppearancePickerUI("light", "amber");
        applyAccentColor("amber");
        applyTheme("light", true);
        $("setProxyMode").value = "system";
        $("setCustomProxy").value = "";
        $("customProxyRow").style.display = "none";
        $("setTurboConns").value = "8";
        $("setForceIpv4").checked = true;
        if ($("setSlowMode")) $("setSlowMode").checked = false;
        $("setSlowLimit").value = "2.0";
        $("setConcurrent").value = "2";
        $("setAutoResume").checked = false;
        $("setSubLangs").value = "en";
        $("setSubFontSize").value = "medium";
        toast(t("defaults_restored_toast"));
      };
    }
    $("settingsBtn").onclick = () => openSettingsModal();

    // New Download Modal
    $("closeNewModal").onclick = closeNewModal;
    $("cancelNewBtn").onclick = closeNewModal;
    $("newModal").onclick = (e) => { if (e.target === $("newModal")) closeNewModal(); };

    $("modeVideoBtn").onclick = () => setNewMode("video", true);
    $("modeAudioBtn").onclick = () => setNewMode("audio", true);
    $("modeSubsBtn").onclick = () => setNewMode("subtitles", true);
    if ($("inputModeSingleBtn")) $("inputModeSingleBtn").onclick = () => setNewInputMode("single", true);
    if ($("inputModeBatchBtn")) $("inputModeBatchBtn").onclick = () => setNewInputMode("batch", true);
    if ($("batchUrlInput")) {
      $("batchUrlInput").oninput = () => {
        $("newModalError").style.display = "none";
        renderBatchSummaryUI();
      };
      $("batchUrlInput").onkeydown = (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
          e.preventDefault();
          submitNewDownload();
        }
      };
    }
    if ($("batchImportTxtBtn")) {
      $("batchImportTxtBtn").onclick = async () => {
        if (!api()) return;
        const res = await api().pick_batch_links_file();
        if (!res || res.cancelled) return;
        if (!res.ok) {
          toast(localizeBackendText(res.error || "Could not read selected file."));
          return;
        }
        if (!res.total_valid || !Array.isArray(res.urls) || res.urls.length === 0) {
          toast(t("batch_file_no_links", { name: res.filename || "file" }));
          return;
        }
        appendTextToBatch(res.urls.join("\n"));
        toast(t("batch_loaded_file", { n: res.total_valid, name: res.filename || "file" }));
      };
    }
    if ($("batchPasteBtn")) {
      $("batchPasteBtn").onclick = async () => {
        let clip = "";
        try { clip = (await navigator.clipboard.readText()) || ""; } catch (_) {}
        if (!clip && api()) clip = (await api().read_clipboard()) || "";
        if (clip && clip.trim()) appendTextToBatch(clip);
      };
    }
    if ($("batchClearBtn")) {
      $("batchClearBtn").onclick = () => {
        $("batchUrlInput").value = "";
        $("newModalError").style.display = "none";
        renderBatchSummaryUI();
        $("batchUrlInput").focus();
      };
    }
    $("formatSelect").onchange = () => {
      saveCurrentTabPrefs();
      populateQualityOptions($("qualitySelect").value);
      recheckLocalDuplicate();
    };
    $("qualitySelect").onchange = () => {
      saveCurrentTabPrefs();
      updateSizeIndicators();
      if ($("chkClip").checked) renderClipPanel();
      if (state.fetchedInfo && state.fetchedInfo.is_playlist) {
        renderPlaylistRows();
      } else {
        recheckLocalDuplicate();
      }
    };
    $("audioTrackSelect").onchange = () => {
      saveCurrentTabPrefs();
      updateSizeIndicators();
      recheckLocalDuplicate();
    };
    $("saveDirInput").onchange = () => {
      refreshTargetDriveFreeSpace();
      recheckLocalDuplicate();
    };

    // New Download Subtitle & Clip Panel controls
    $("chkSubs").onchange = () => {
      saveCurrentTabPrefs();
      renderNewSubPanel();
    };
    $("chkThumb").onchange = () => saveCurrentTabPrefs();
    $("chkClip").onchange = () => {
      saveCurrentTabPrefs();
      renderClipPanel();
    };
    $("clipStartInput").oninput = () => renderClipPanel();
    $("clipEndInput").oninput = () => renderClipPanel();
    $("newSubModeSeg").querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        state.newSubMode = b.dataset.val;
        renderNewSubPanel();
      };
    });
    $("newSubSourceSeg").querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        state.newSubSource = b.dataset.val;
        renderNewSubPanel();
      };
    });
    $("newSubFontSeg").querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        state.newSubFontSize = b.dataset.val;
        renderNewSubPanel();
      };
    });
    $("newSubSearchInput").oninput = (e) => {
      state.newSubSearch = e.target.value;
      renderNewSubPanel();
    };
    $("newSubManualLangInput").oninput = (e) => {
      const codes = e.target.value.split(",").map((x) => x.trim()).filter(Boolean);
      state.newSubSelected = new Set(codes);
    };
    $("newSubBrowseBtn").onclick = async () => {
      if (!api()) return;
      const picked = await api().pick_subtitle_file($("saveDirInput").value);
      if (picked) {
        $("newSubFileInput").value = picked;
        $("newModalError").style.display = "none";
      }
    };

    // Attach Subtitle Modal controls (right-click on completed video)
    $("closeAttachSubModal").onclick = closeAttachSubModal;
    $("cancelAttachSubBtn").onclick = closeAttachSubModal;
    $("attachSubModal").onclick = (e) => { if (e.target === $("attachSubModal")) closeAttachSubModal(); };
    $("confirmAttachSubBtn").onclick = submitAttachSub;

    $("attachModeSeg").querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        state.attachMode = b.dataset.val;
        // Default "keep original" ON for Hard-sub so user never accidentally loses clean video
        if (state.attachMode === "hard") $("attachKeepOriginal").checked = true;
        renderAttachSubUI();
      };
    });
    $("attachSourceSeg").querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        state.attachSource = b.dataset.val;
        renderAttachSubUI();
        if (state.attachSource === "video" && state.attachAvailable.length === 0) {
          fetchAttachVideoSubtitles();
        }
      };
    });
    $("attachFontSeg").querySelectorAll(".seg-btn").forEach((b) => {
      b.onclick = () => {
        state.attachFontSize = b.dataset.val;
        renderAttachSubUI();
      };
    });
    $("attachSubSearchInput").oninput = (e) => {
      state.attachSearch = e.target.value;
      renderAttachSubUI();
    };
    $("attachFetchSubsBtn").onclick = fetchAttachVideoSubtitles;
    $("attachBrowseBtn").onclick = async () => {
      if (!api()) return;
      const initDir = state.attachItem ? state.attachItem.save_dir : "";
      const picked = await api().pick_subtitle_file(initDir);
      if (picked) {
        $("attachFileInput").value = picked;
        $("attachModalError").style.display = "none";
      }
    };

    let debounceTimer = null;
    $("urlInput").oninput = () => {
      $("newModalError").style.display = "none";
      state.wantPlaylist = null;
      clearTimeout(debounceTimer);
      const val = $("urlInput").value.trim();
      if (state.fetchedInfo && state.fetchedInfo.url !== val) {
        state.fetchSeq++;
        resetPreviewState();
      }
      syncNewModalExpansion();
      if (isValidLink(val)) {
        debounceTimer = setTimeout(triggerPreviewFetch, 300);
      } else {
        state.fetchSeq++;
        resetPreviewState();
        syncNewModalExpansion();
      }
    };
    $("urlInput").onpaste = (e) => {
      const pasted = (e.clipboardData && e.clipboardData.getData("text")) || "";
      if (hasMultipleUrls(pasted)) {
        e.preventDefault();
        clearTimeout(debounceTimer);
        $("urlInput").value = "";
        setNewInputMode("batch", true);
        appendTextToBatch(pasted);
        toast(t("batch_auto_switched", { n: parseBatchUrls(pasted).totalValid }));
        return;
      }
      $("newModalError").style.display = "none";
      state.wantPlaylist = null;
      clearTimeout(debounceTimer);
      setTimeout(() => {
        const val = $("urlInput").value.trim();
        if (state.fetchedInfo && state.fetchedInfo.url !== val) {
          state.fetchSeq++;
          resetPreviewState();
        }
        syncNewModalExpansion();
        if (isValidLink(val)) {
          triggerPreviewFetch();
        }
      }, 20);
    };
    $("urlInput").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitNewDownload();
      }
    };

    $("pasteUrlBtn").onclick = async () => {
      let clip = "";
      try { clip = (await navigator.clipboard.readText()) || ""; } catch (_) {}
      if (!clip && api()) clip = (await api().read_clipboard()) || "";
      clip = clip.trim();
      if (clip) {
        if (hasMultipleUrls(clip)) {
          setNewInputMode("batch", true);
          appendTextToBatch(clip);
          toast(t("batch_auto_switched", { n: parseBatchUrls(clip).totalValid }));
          return;
        }
        state.wantPlaylist = null;
        $("urlInput").value = clip;
        syncNewModalExpansion();
        if (isValidLink(clip)) {
          triggerPreviewFetch();
        }
      }
    };

    $("fetchInfoBtn").onclick = triggerPreviewFetch;

    $("switchPlaylistModeBtn").onclick = () => {
      const currentlyPl = !!(state.fetchedInfo && state.fetchedInfo.is_playlist);
      state.wantPlaylist = !currentlyPl;
      triggerPreviewFetch();
    };

    $("dupOpenBtn").onclick = () => {
      if (state.duplicateInfo && state.duplicateInfo.existing_path && api()) {
        api().open_path(state.duplicateInfo.existing_path, false);
      }
    };

    // Playlist Picker Controls
    $("plBtnAll").onclick = () => {
      state.selectedIndices = new Set(state.playlistEntries.map((e) => e.index));
      renderDuplicateAndPlaylistUI();
    };
    $("plBtnNone").onclick = () => {
      state.selectedIndices.clear();
      renderDuplicateAndPlaylistUI();
    };
    $("plBtnInvert").onclick = () => {
      const next = new Set();
      state.playlistEntries.forEach((e) => {
        if (!state.selectedIndices.has(e.index)) next.add(e.index);
      });
      state.selectedIndices = next;
      renderDuplicateAndPlaylistUI();
    };
    $("plBtnNew").onclick = () => {
      state.selectedIndices = new Set(
        state.playlistEntries.filter((e) => !e.already_downloaded).map((e) => e.index)
      );
      renderDuplicateAndPlaylistUI();
    };
    $("plSearchInput").oninput = (e) => {
      state.plSearch = e.target.value;
      state.lastClickedPlPos = -1;
      renderPlaylistRows();
    };
    $("plApplyRangeBtn").onclick = () => applyPlaylistRangeSpec($("plRangeInput").value);
    $("plRangeInput").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        applyPlaylistRangeSpec($("plRangeInput").value);
      }
    };

    $("browseSaveDirBtn").onclick = async () => {
      if (!api()) return;
      const picked = await api().pick_folder($("saveDirInput").value);
      if (picked) {
        $("saveDirInput").value = picked;
        refreshTargetDriveFreeSpace();
        recheckLocalDuplicate();
      }
    };
    $("startDownloadBtn").onclick = submitNewDownload;

    $("inlineSigninBtn").onclick = async () => {
      if (!api()) return;
      if (!(await askYoutubeSigninNotice())) return;
      $("inlineSigninBtn").disabled = true;
      $("inlineSigninBtn").textContent = t("opening_yt");
      const res = await api().youtube_signin(false);
      $("inlineSigninBtn").disabled = false;
      $("inlineSigninBtn").textContent = t("signin_yt");
      if (res && res.ok) {
        toast(t("signed_in_toast"));
        triggerPreviewFetch();
      } else if (res && res.message) {
        $("previewMeta").textContent = res.message;
      }
    };

    // Settings Modal
    $("closeSettingsModal").onclick = closeSettingsModal;
    $("cancelSettingsBtn").onclick = closeSettingsModal;
    $("settingsModal").onclick = (e) => { if (e.target === $("settingsModal")) closeSettingsModal(); };
    $("saveSettingsBtn").onclick = saveSettingsFromModal;

    $("setProxyMode").onchange = (e) => {
      $("customProxyRow").style.display = e.target.value === "custom" ? "flex" : "none";
    };
    $("refreshProxyBtn").onclick = async () => {
      if (!api()) return;
      const eng = await api().refresh_proxy_status();
      if (eng) {
        Object.assign(state.engine, eng);
        refreshSettingsAuthAndProxyUI();
        renderTopAndBottomBars();
      }
    };
    $("detectV2rayBtn").onclick = async () => {
      if (!api()) return;
      const res = await api().detect_v2ray();
      if (res && res.ok && res.proxy) {
        $("setCustomProxy").value = res.proxy;
        toast(`Detected proxy: ${res.proxy}`);
      } else {
        toast("No open local v2ray/Clash port found on 127.0.0.1");
      }
    };

    $("cookieSourceSelect").onchange = (e) => {
      $("cookieFileRow").style.display = e.target.value === "file" ? "flex" : "none";
    };
    $("pickCookieFileBtn").onclick = async () => {
      if (!api()) return;
      const picked = await api().pick_cookie_file();
      if (picked) $("cookieFileInput").value = picked;
    };
    $("browseDefaultDirBtn").onclick = async () => {
      if (!api()) return;
      const picked = await api().pick_folder($("setDownloadDir").value);
      if (picked) $("setDownloadDir").value = picked;
    };

    const handleSettingsAuth = async (refresh) => {
      if (!api()) return;
      if (!(await askYoutubeSigninNotice())) return;
      const btn = refresh ? $("ytRefreshBtn") : $("ytSigninBtn");
      const oldTxt = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Waiting...";
      $("ytAuthHint").textContent = "YouTube window opened — sign in and click Save & Close.";
      const res = await api().youtube_signin(refresh);
      btn.disabled = false;
      btn.textContent = oldTxt;
      if (res && res.ok) {
        $("cookieSourceSelect").value = "youtube_signin";
        $("cookieFileRow").style.display = "none";
        $("ytAuthHint").textContent = res.message;
        refreshSettingsAuthAndProxyUI();
      } else if (res && res.message) {
        $("ytAuthHint").textContent = res.message;
      }
    };
    $("ytSigninBtn").onclick = () => handleSettingsAuth(false);
    $("ytRefreshBtn").onclick = () => handleSettingsAuth(false);
    $("ytSignoutBtn").onclick = async () => {
      if (!api()) return;
      await api().youtube_signout();
      $("cookieSourceSelect").value = "none";
      $("ytAuthHint").textContent = t("signed_out_hint");
      refreshSettingsAuthAndProxyUI();
    };

    $("openLogsBtn").onclick = () => {
      if (api()) api().open_logs_folder();
    };
    let latestReleaseUrl = "";
    $("checkAppUpdateBtn").onclick = async () => {
      if (!api()) return;
      const btn = $("checkAppUpdateBtn");
      const openBtn = $("openAppUpdateBtn");
      const st = $("appUpdateStatusText");
      btn.disabled = true;
      btn.textContent = t("checking_updates");
      openBtn.style.display = "none";
      st.style.display = "block";
      st.textContent = t("checking_updates");
      const res = await api().check_app_updates();
      btn.disabled = false;
      btn.textContent = t("check_updates");
      if (res && res.ok) {
        if (res.has_update) {
          latestReleaseUrl = res.url || "";
          st.textContent = t("app_update_avail", { ver: res.latest });
          openBtn.style.display = "inline-flex";
        } else {
          st.textContent = t("app_up_to_date", { ver: res.current || "v1.0.0" });
        }
      } else {
        st.textContent = t("app_update_err", { err: (res && res.error) || "Network error" });
      }
    };
    $("openAppUpdateBtn").onclick = () => {
      if (latestReleaseUrl && api()) api().open_external_url(latestReleaseUrl);
    };
    const creditBtn = $("githubCreditBtn");
    if (creditBtn) {
      creditBtn.onclick = () => {
        const repo = (state.engine && state.engine.github_repo) || "Mohamadreza656/MediaDrop";
        if (api()) api().open_external_url(`https://github.com/${repo}`);
      };
    }

    $("updateYtdlpBtn").onclick = async () => {
      if (!api()) return;
      const btn = $("updateYtdlpBtn");
      const st = $("updateStatusText");
      btn.disabled = true;
      btn.textContent = t("updating_btn");
      st.style.display = "block";
      st.textContent = t("updating_btn");
      const res = await api().run_ytdlp_update();
      btn.disabled = false;
      btn.textContent = t("update_ytdlp");
      st.textContent = res ? res.message : "Update finished";
    };

    // Confirm Modal (Recycle Bin Delete OR Active Download Cancel)
    $("closeConfirmModal").onclick = closeDeleteConfirm;
    $("cancelConfirmBtn").onclick = closeDeleteConfirm;
    $("confirmModal").onclick = (e) => { if (e.target === $("confirmModal")) closeDeleteConfirm(); };
    $("okConfirmBtn").onclick = async () => {
      const targetId = pendingConfirmItemId;
      const action = pendingConfirmAction;
      closeDeleteConfirm();
      if (targetId && api()) {
        const res = await api().remove_item(targetId, action === "delete_disk");
        if (res && res.ok === false && res.error) {
          toast(localizeBackendText(res.error));
        }
      }
    };

    // YouTube Sign-In Privacy Notice Modal
    $("closeYtPrivacyModal").onclick = () => closeYtPrivacyModal(false);
    $("cancelYtPrivacyBtn").onclick = () => closeYtPrivacyModal(false);
    $("continueYtPrivacyBtn").onclick = () => closeYtPrivacyModal(true);
    $("ytPrivacyModal").onclick = (e) => { if (e.target === $("ytPrivacyModal")) closeYtPrivacyModal(false); };

    // Global Keyboard Shortcuts (use e.code so Ctrl+N/V work on BOTH English & Persian keyboard layouts!)
    document.addEventListener("keydown", async (e) => {
      if (e.key === "Escape") {
        if ($("ytPrivacyModal").classList.contains("open")) {
          closeYtPrivacyModal(false);
          return;
        }
        closeNewModal();
        closeSettingsModal();
        closeAttachSubModal();
        closeDeleteConfirm();
        $("filterMenu").classList.remove("open");
        $("filterBtn").classList.remove("menu-open");
        $("ctxMenu").classList.remove("open");
        return;
      }
      const keyLow = (e.key || "").toLowerCase();
      if ((e.ctrlKey || e.metaKey) && (e.code === "KeyN" || keyLow === "n")) {
        e.preventDefault();
        openNewModal();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && (e.code === "KeyV" || keyLow === "v")) {
        const tag = (document.activeElement && document.activeElement.tagName) || "";
        if (tag === "INPUT" || tag === "TEXTAREA") return;
        let clip = "";
        try { clip = (await navigator.clipboard.readText()) || ""; } catch (_) {}
        if (!clip && api()) clip = (await api().read_clipboard()) || "";
        clip = clip.trim();
        const parsed = parseBatchUrls(clip);
        if (parsed.totalValid > 0) {
          e.preventDefault();
          openNewModal(clip, parsed.totalValid > 1 ? "batch" : "single");
        }
      }
    });

    let dragDepth = 0;
    const dropOverlay = $("dropOverlay");
    const hideDropOverlay = () => {
      dragDepth = 0;
      if (dropOverlay) dropOverlay.classList.remove("visible");
    };
    document.addEventListener("dragenter", (e) => {
      e.preventDefault();
      dragDepth++;
      if (dropOverlay) dropOverlay.classList.add("visible");
    });
    document.addEventListener("dragleave", (e) => {
      dragDepth--;
      if (dragDepth <= 0) hideDropOverlay();
    });
    document.addEventListener("dragover", (e) => {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
    });
    document.addEventListener("drop", async (e) => {
      e.preventDefault();
      hideDropOverlay();
      const dt = e.dataTransfer;
      if (!dt) return;

      if (dt.files && dt.files.length > 0) {
        const txtFiles = Array.from(dt.files).filter((f) => {
          const nm = (f.name || "").toLowerCase();
          return nm.endsWith(".txt") || (f.type || "").toLowerCase() === "text/plain";
        });
        if (txtFiles.length === 0) {
          toast(t("batch_drop_txt_only"));
          return;
        }
        const collected = [];
        let sawTooLarge = false;
        for (const f of txtFiles) {
          if (f.size > MAX_BATCH_FILE_BYTES) {
            sawTooLarge = true;
            continue;
          }
          try {
            const txt = await f.text();
            if (txt.includes("\u0000")) continue;
            const parsed = parseBatchUrls(txt);
            if (parsed.urls.length > 0) collected.push(...parsed.urls);
          } catch (_) {}
        }
        const deduped = parseBatchUrls(collected.join("\n"));
        const fileLabel = txtFiles.length === 1 ? txtFiles[0].name : `${txtFiles.length} files`;
        if (deduped.totalValid === 0) {
          toast(sawTooLarge ? t("batch_file_too_large") : t("batch_file_no_links", { name: fileLabel }));
          return;
        }
        if ($("newModal").classList.contains("open")) {
          setNewInputMode("batch", true);
          appendTextToBatch(deduped.urls.join("\n"));
        } else {
          openNewModal(deduped.urls.join("\n"), "batch");
        }
        toast(t("batch_loaded_file", { n: deduped.totalValid, name: fileLabel }));
        return;
      }

      const text = dt.getData("text") || "";
      const parsed = parseBatchUrls(text);
      if (parsed.totalValid > 1) {
        if ($("newModal").classList.contains("open")) {
          setNewInputMode("batch", true);
          appendTextToBatch(text);
        } else {
          openNewModal(text, "batch");
        }
      } else if (parsed.totalValid === 1) {
        if ($("newModal").classList.contains("open") && state.newInputMode === "batch") {
          appendTextToBatch(parsed.urls[0]);
        } else {
          openNewModal(parsed.urls[0], "single");
        }
      }
    });

    // Periodically refresh live Windows System Proxy indicator every 6s so toggling v2rayN updates badge automatically!
    setInterval(async () => {
      if (!api() || document.hidden) return;
      try {
        const eng = await api().refresh_proxy_status();
        if (eng && (eng.proxy_active !== state.engine.proxy_active || eng.proxy_label !== state.engine.proxy_label)) {
          Object.assign(state.engine, eng);
          renderTopAndBottomBars();
        }
      } catch (_) {}
    }, 6000);
  }

  /* ---------------- Python -> JS Push Hook ---------------- */
  function reconcilePendingItem(incoming) {
    const pend = state.pendingActions.get(incoming.id);
    if (!pend) return incoming;
    if (Date.now() >= pend.until) {
      state.pendingActions.delete(incoming.id);
      return incoming;
    }
    const st = incoming.status;
    if (st === "completed" || st === "failed") {
      state.pendingActions.delete(incoming.id);
      return incoming;
    }
    if (pend.expect === "paused") {
      if (st === "paused") {
        state.pendingActions.delete(incoming.id);
        return incoming;
      }
      // Stale in-flight downloading/queued progress tick sent right before pause_item arrived
      return Object.assign({}, incoming, {
        status: "paused",
        speed_bps: 0,
        eta: null,
        status_detail: t("paused_resume"),
      });
    }
    if (pend.expect === "downloading") {
      if (st === "downloading" || st === "queued") {
        state.pendingActions.delete(incoming.id);
        return incoming;
      }
      // Stale in-flight paused tick sent right before resume_item arrived
      return Object.assign({}, incoming, {
        status: "downloading",
        error_message: "",
        status_detail: "Resuming...",
      });
    }
    return incoming;
  }

  window.__onFfmpegInstall = (ev) => {
    if (!ev) return;
    const b1 = $("installFfmpegBannerBtn");
    const b2 = $("installFfmpegSettingsBtn");
    const det = $("ffmpegBannerDetail");
    const stText = $("updateStatusText");

    if (ev.state === "downloading") {
      const lbl = t("installing_ffmpeg", { pct: Math.round(ev.percent || 0) });
      if (b1) { b1.disabled = true; b1.textContent = lbl; }
      if (b2) { b2.disabled = true; b2.textContent = lbl; }
      if (det) { det.style.display = "inline"; det.textContent = ev.detail || ""; }
      if (stText && $("settingsModal").classList.contains("open")) {
        stText.style.display = "block";
        stText.textContent = `${lbl} ${ev.detail || ""}`;
      }
    } else if (ev.state === "extracting") {
      const lbl = t("extracting_ffmpeg");
      if (b1) { b1.disabled = true; b1.textContent = lbl; }
      if (b2) { b2.disabled = true; b2.textContent = lbl; }
      if (det) { det.style.display = "inline"; det.textContent = ev.detail || ""; }
    } else if (ev.state === "done") {
      if (b1) { b1.disabled = false; b1.textContent = t("install_ffmpeg"); }
      if (b2) { b2.disabled = false; b2.textContent = t("install_ffmpeg_short"); }
      if (det) det.style.display = "none";
      if (stText && $("settingsModal").classList.contains("open")) {
        stText.style.display = "block";
        stText.textContent = t("ffmpeg_installed_toast");
      }
      toast(t("ffmpeg_installed_toast"));
    } else if (ev.state === "error") {
      if (b1) { b1.disabled = false; b1.textContent = t("install_ffmpeg"); }
      if (b2) { b2.disabled = false; b2.textContent = t("install_ffmpeg_short"); }
      if (det) { det.style.display = "inline"; det.textContent = ev.detail || "Error"; }
      toast(ev.detail || "FFmpeg install failed");
    }
  };

  window.__onDenoInstall = (ev) => {
    if (!ev) return;
    const btn = $("installDenoSettingsBtn");
    const stText = $("updateStatusText");
    if (ev.state === "downloading") {
      const lbl = t("installing_deno", { pct: Math.round(ev.percent || 0) });
      if (btn) { btn.disabled = true; btn.textContent = lbl; }
      if (stText && $("settingsModal").classList.contains("open")) {
        stText.style.display = "block";
        stText.textContent = `${lbl} ${ev.detail || ""}`;
      }
    } else if (ev.state === "extracting") {
      if (btn) { btn.disabled = true; btn.textContent = t("extracting_deno"); }
    } else if (ev.state === "done") {
      if (btn) { btn.disabled = false; btn.textContent = t("install_deno_short"); btn.style.display = "none"; }
      if (state.engine) {
        state.engine.js_ok = true;
        state.engine.js_ver = ev.detail || "Deno";
      }
      refreshSettingsEngineRows();
      if (stText && $("settingsModal").classList.contains("open")) {
        stText.style.display = "block";
        stText.textContent = t("deno_installed_toast");
      }
      toast(t("deno_installed_toast"));
    } else if (ev.state === "error") {
      if (btn) { btn.disabled = false; btn.textContent = t("install_deno_short"); }
      if (stText && $("settingsModal").classList.contains("open")) {
        stText.style.display = "block";
        stText.textContent = ev.detail || "Deno install failed";
      }
      toast(ev.detail || "Deno install failed");
    }
  };

  window.__onBackendState = (snapshot) => {
    if (!snapshot) return;
    if (snapshot.settings) state.settings = snapshot.settings;
    if (snapshot.engine) state.engine = snapshot.engine;
    if (snapshot.items) state.items = snapshot.items.map(reconcilePendingItem);
    renderAll();
    if ($("settingsModal").classList.contains("open")) {
      refreshSettingsAuthAndProxyUI();
    }
  };

  window.__onItemPatch = (itemPayload, enginePayload) => {
    if (enginePayload) Object.assign(state.engine, enginePayload);
    const cleanItem = reconcilePendingItem(itemPayload);
    const idx = state.items.findIndex((x) => x.id === cleanItem.id);
    if (idx >= 0) {
      if (!("thumb_data" in itemPayload) && state.items[idx].thumb_data) {
        cleanItem.thumb_data = state.items[idx].thumb_data;
      }
      state.items[idx] = cleanItem;
      const rowEl = state.rowEls.get(cleanItem.id);
      if (
        rowEl &&
        matchesFilter(cleanItem, state.activeFilter) &&
        matchesSearch(cleanItem, state.searchQuery)
      ) {
        updateSingleRowDOM(rowEl, cleanItem);
        renderTopAndBottomBars();
        return;
      }
    } else {
      state.items.unshift(cleanItem);
    }
    renderAll();
  };

  async function boot() {
    bindEvents();
    const waitReady = () =>
      new Promise((resolve) => {
        if (api()) return resolve();
        window.addEventListener("pywebviewready", () => resolve(), { once: true });
      });
    await waitReady();
    const snap = await api().get_initial_state();
    window.__onBackendState(snap);
    requestAnimationFrame(() => refreshAllSegmentedSliders(false));
  }

  bootPromise = boot();
})();
