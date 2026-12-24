"""Native Windows Edge WebView2 YouTube Sign-In window with Back, Reload, Switch Account, and Save.

Runs as a separate process on a clean WinForms STA UI thread (zero background polling threads,
zero Tkinter conflicts). Exports ALL YouTube/Google cookies via CoreWebView2 CookieManager
strictly to a local Netscape cookies.txt file on this PC.
"""

from __future__ import annotations

import argparse
import email.utils
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from log_helper import get_logger
from settings import APP_DIR, BUNDLE_DIR, IS_FROZEN, WEBVIEW_PROFILE_DIR, YOUTUBE_COOKIES_PATH

logger = get_logger("youtube_auth")

YOUTUBE_SIGNIN_COMPLETE_URL = (
    "https://www.youtube.com/signin"
    "?action_handle_signin=true&app=desktop&next=https%3A%2F%2Fwww.youtube.com%2F"
)
YOUTUBE_ACCOUNT_CHOOSER_URL = (
    "https://accounts.google.com/AccountChooser"
    "?service=youtube"
    "&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin"
    "%3Faction_handle_signin%3Dtrue%26app%3Ddesktop%26next%3Dhttps%253A%252F%252Fwww.youtube.com%252F"
)
YOUTUBE_HOME_URL = "https://www.youtube.com/"

AUTH_COOKIE_NAMES = {
    "LOGIN_INFO",
    "SAPISID",
    "__Secure-3PSID",
    "__Secure-1PSID",
    "SID",
    "HSID",
    "SSID",
    "APISID",
}

STRONG_AUTH_COOKIES = {"SAPISID", "__Secure-3PSID", "__Secure-1PSID", "SID"}

ALLOWED_DOMAIN_SUFFIXES = (
    "youtube.com",
    "googlevideo.com",
    "ytimg.com",
)


@dataclass
class RawCookie:
    name: str
    value: str
    domain: str
    path: str
    secure: bool
    expires_raw: str


def _parse_expiry(expires_raw: str) -> int:
    """Convert RFC date string or epoch seconds into Netscape epoch integer (0 for session)."""
    if not expires_raw:
        return 0
    s = str(expires_raw).strip()
    try:
        num = float(s)
        if num <= 0 or num > 4_102_444_800:  # year 2100
            return 0
        return int(num)
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.year < 1980 or dt.year > 2100:
            return 0
        ts = int(dt.timestamp())
        return ts if ts > 0 else 0
    except Exception:
        return 0


def _domain_matches(domain: str) -> bool:
    clean = (domain or "").strip().lstrip(".").lower()
    if not clean:
        return False
    return any(clean == suffix or clean.endswith("." + suffix) for suffix in ALLOWED_DOMAIN_SUFFIXES)


def cookies_to_netscape_lines(raw_cookies: Iterable[RawCookie]) -> tuple[list[str], set[str]]:
    """Convert RawCookie items into strict Netscape HTTP Cookie File lines."""
    seen: dict[tuple[str, str, str], tuple[str, str, str, str, int, str, str]] = {}
    found_auth: set[str] = set()

    for c in raw_cookies:
        domain = (c.domain or "").strip() or ".youtube.com"
        if not _domain_matches(domain):
            continue

        path = (c.path or "/").strip() or "/"
        include_sub = "TRUE" if domain.startswith(".") else "FALSE"
        secure = "TRUE" if c.secure else "FALSE"
        expires = _parse_expiry(c.expires_raw)

        safe_name = (c.name or "").replace("\t", "").replace("\r", "").replace("\n", "")
        safe_val = (c.value or "").replace("\t", " ").replace("\r", "").replace("\n", "")
        if not safe_name:
            continue

        if safe_name in AUTH_COOKIE_NAMES and len(safe_val) >= 8:
            found_auth.add(safe_name)

        key = (domain.lower(), path, safe_name)
        seen[key] = (domain, include_sub, path, secure, expires, safe_name, safe_val)

    lines = [
        "# Netscape HTTP Cookie File",
        "# Generated locally by MediaDrop (never leaves this computer)",
        "",
    ]
    for domain, include_sub, path, secure, expires, name, val in seen.values():
        lines.append(f"{domain}\t{include_sub}\t{path}\t{secure}\t{expires}\t{name}\t{val}")
    return lines, found_auth


def _has_complete_youtube_login(found_auth: set[str]) -> bool:
    """YouTube requires LOGIN_INFO on .youtube.com alongside SAPISID/SID/__Secure-3PSID.
    Without LOGIN_INFO, YouTube redirects yt-dlp to accounts.google.com/v3/signin/continue.
    """
    return "LOGIN_INFO" in found_auth and bool(found_auth & STRONG_AUTH_COOKIES)


def save_netscape_cookies(raw_cookies: Iterable[RawCookie], out_path: Path) -> set[str]:
    """Write Netscape cookies atomically if complete YouTube login exists; returns found auth cookie names."""
    lines, found_auth = cookies_to_netscape_lines(raw_cookies)
    if not _has_complete_youtube_login(found_auth):
        return found_auth
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".txt.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, out_path)
    return found_auth


def is_signed_in(cookie_path: Path = YOUTUBE_COOKIES_PATH) -> bool:
    """Return True if a local signed-in YouTube cookie file exists with LOGIN_INFO + auth tokens."""
    if not cookie_path.is_file():
        return False
    try:
        found = set()
        for line in cookie_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 7 and "youtube.com" in parts[0].lower() and parts[5] in AUTH_COOKIE_NAMES and len(parts[6].strip()) >= 8:
                found.add(parts[5])
        return _has_complete_youtube_login(found)
    except Exception:
        return False


def sign_out(
    cookie_path: Path = YOUTUBE_COOKIES_PATH,
    profile_dir: Path = WEBVIEW_PROFILE_DIR,
) -> None:
    """Remove local YouTube cookies and embedded WebView2 login profile."""
    try:
        if cookie_path.exists():
            cookie_path.unlink()
    except Exception:
        pass
    try:
        if profile_dir.exists():
            shutil.rmtree(profile_dir, ignore_errors=True)
    except Exception:
        pass


def launch_signin_process(refresh_only: bool = False) -> tuple[bool, str]:
    """Launch the native WebView2 sign-in window in its own process and wait for completion."""
    if IS_FROZEN:
        cmd = [
            sys.executable,
            "--youtube-signin",
            "--out",
            str(YOUTUBE_COOKIES_PATH),
            "--storage",
            str(WEBVIEW_PROFILE_DIR),
        ]
    else:
        script_path = BUNDLE_DIR / "youtube_auth.py"
        cmd = [
            sys.executable,
            str(script_path),
            "--out",
            str(YOUTUBE_COOKIES_PATH),
            "--storage",
            str(WEBVIEW_PROFILE_DIR),
        ]
    if refresh_only:
        cmd.append("--refresh")

    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,
            creationflags=creationflags,
        )
        if proc.returncode == 0 and is_signed_in(YOUTUBE_COOKIES_PATH):
            return True, "Signed in to YouTube! Cookies saved locally on your PC."
        if proc.returncode == 2:
            return False, "Sign-in window closed before saving a YouTube login."
        err = (proc.stderr or proc.stdout or "").strip()
        last_line = err.splitlines()[-1] if err else "Could not open sign-in window."
        logger.warning("YouTube sign-in exited with code %s: %s", proc.returncode, last_line[:160])
        return False, last_line[:160]
    except subprocess.TimeoutExpired:
        logger.warning("YouTube sign-in timed out")
        return False, "Sign-in timed out. Please try again."
    except Exception as exc:
        logger.error("YouTube sign-in launch failed: %s", exc)
        return False, str(exc)


def _run_native_webview_signin(
    out_path: Path,
    storage_dir: Path,
    refresh_only: bool = False,
    smoke_close_ms: int = 0,
) -> int:
    """Native WinForms window with Back, Reload, Switch Account, Save & Close + Edge WebView2."""
    # Ensure STA thread for WinForms + WebView2 COM
    try:
        import clr
    except Exception:
        os.environ["PYTHONNET_RUNTIME"] = "coreclr"
        import clr

    from webview.util import interop_dll_path

    for platform in ("win-x64", "win-arm64", "win-x86"):
        dll_dir = interop_dll_path(platform)
        if dll_dir and dll_dir not in os.environ.get("Path", ""):
            os.environ["Path"] = dll_dir + ";" + os.environ.get("Path", "")

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    clr.AddReference("System.Collections")
    clr.AddReference("System.Threading")
    clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.Core.dll"))
    clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.WinForms.dll"))

    import System.Windows.Forms as WinForms
    from Microsoft.Web.WebView2.Core import CoreWebView2Cookie
    from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2
    from System import Action, Uri
    from System.Collections.Generic import List
    from System.Drawing import Color, Font, FontStyle, Icon, Point, Size
    from System.Globalization import CultureInfo
    from System.Threading import ApartmentState, Thread, ThreadStart
    from System.Threading.Tasks import Task, TaskScheduler

    # Enable crisp scaling and modern controls
    try:
        WinForms.Application.EnableVisualStyles()
        WinForms.Application.SetCompatibleTextRenderingDefault(False)
    except Exception:
        pass

    result_state = {"saved": False, "ready": False, "tried_handshake": False}
    storage_dir.mkdir(parents=True, exist_ok=True)
    start_url = YOUTUBE_SIGNIN_COMPLETE_URL if refresh_only else YOUTUBE_ACCOUNT_CHOOSER_URL

    def run_ui() -> None:
        form = WinForms.Form()
        form.Text = "Sign in to YouTube — MediaDrop"
        form.Size = Size(1040, 740)
        form.MinimumSize = Size(820, 560)
        form.StartPosition = WinForms.FormStartPosition.CenterScreen
        form.BackColor = Color.White

        ico_path = BUNDLE_DIR / "assets" / "mediadrop.ico"
        if ico_path.is_file():
            try:
                form.Icon = Icon(str(ico_path))
            except Exception:
                pass

        # ---- Top Toolbar (Plexo minimalist style) ----
        toolbar = WinForms.Panel()
        toolbar.Dock = WinForms.DockStyle.Top
        toolbar.Height = 54
        toolbar.BackColor = Color.FromArgb(250, 250, 250)

        border_line = WinForms.Panel()
        border_line.Dock = WinForms.DockStyle.Bottom
        border_line.Height = 1
        border_line.BackColor = Color.FromArgb(229, 231, 235)
        toolbar.Controls.Add(border_line)

        def make_btn(
            text: str,
            x: int,
            width: int,
            bg: Color,
            fg: Color,
            bold: bool = False,
            anchor_right: bool = False,
        ) -> WinForms.Button:
            btn = WinForms.Button()
            btn.Text = text
            btn.Location = Point(x, 10)
            btn.Size = Size(width, 34)
            btn.FlatStyle = WinForms.FlatStyle.Flat
            btn.FlatAppearance.BorderSize = 0 if bg.R == 217 else 1
            btn.FlatAppearance.BorderColor = Color.FromArgb(229, 231, 235)
            btn.BackColor = bg
            btn.ForeColor = fg
            btn.Font = Font("Segoe UI", 9.5, FontStyle.Bold if bold else FontStyle.Regular)
            btn.Cursor = WinForms.Cursors.Hand
            btn.TabStop = False
            if anchor_right:
                btn.Anchor = WinForms.AnchorStyles.Top | WinForms.AnchorStyles.Right
            return btn

        white = Color.White
        dark_text = Color.FromArgb(24, 24, 27)
        muted_text = Color.FromArgb(113, 113, 122)
        amber = Color.FromArgb(217, 119, 6)
        green = Color.FromArgb(22, 163, 74)
        danger = Color.FromArgb(220, 38, 38)

        back_btn = make_btn("← Back", 14, 78, white, dark_text)
        reload_btn = make_btn("↻ Reload", 98, 86, white, dark_text)
        switch_btn = make_btn("Switch account", 190, 124, white, dark_text)

        save_btn = make_btn("Save & Close", form.ClientSize.Width - 134, 120, amber, white, bold=True, anchor_right=True)

        status_lbl = WinForms.Label()
        status_lbl.Text = "Sign in to YouTube, then click Save & Close"
        status_lbl.Location = Point(326, 17)
        status_lbl.Size = Size(form.ClientSize.Width - 472, 22)
        status_lbl.Anchor = WinForms.AnchorStyles.Top | WinForms.AnchorStyles.Left | WinForms.AnchorStyles.Right
        status_lbl.Font = Font("Segoe UI", 9.5, FontStyle.Regular)
        status_lbl.ForeColor = muted_text
        status_lbl.AutoEllipsis = True

        toolbar.Controls.Add(back_btn)
        toolbar.Controls.Add(reload_btn)
        toolbar.Controls.Add(switch_btn)
        toolbar.Controls.Add(status_lbl)
        toolbar.Controls.Add(save_btn)

        # ---- Edge WebView2 control ----
        wv = WebView2()
        wv.Dock = WinForms.DockStyle.Fill
        props = CoreWebView2CreationProperties()
        props.UserDataFolder = str(storage_dir)
        wv.CreationProperties = props

        # Add WebView first, toolbar second so DockStyle.Fill respects DockStyle.Top
        form.Controls.Add(wv)
        form.Controls.Add(toolbar)

        ui_scheduler = TaskScheduler.FromCurrentSynchronizationContext()

        def set_status(text: str, color: Color, bold: bool = False) -> None:
            try:
                status_lbl.Text = text
                status_lbl.ForeColor = color
                status_lbl.Font = Font("Segoe UI", 9.5, FontStyle.Bold if bold else FontStyle.Regular)
            except Exception:
                pass

        def export_all_cookies(close_on_success: bool, show_not_signed_in_msg: bool) -> None:
            if not result_state["ready"] or wv.CoreWebView2 is None:
                return
            try:
                def on_got_cookies(task: Task) -> None:
                    try:
                        if task.IsFaulted or task.IsCanceled:
                            return
                        net_cookies = task.Result
                        raw_list: list[RawCookie] = []
                        for c in net_cookies:
                            try:
                                exp_str = c.Expires.ToString("r", CultureInfo.GetCultureInfo("en-US"))
                            except Exception:
                                exp_str = ""
                            raw_list.append(
                                RawCookie(
                                    name=str(c.Name),
                                    value=str(c.Value),
                                    domain=str(c.Domain),
                                    path=str(c.Path),
                                    secure=bool(c.IsSecure),
                                    expires_raw=exp_str,
                                )
                            )

                        found = save_netscape_cookies(raw_list, out_path)
                        if _has_complete_youtube_login(found):
                            result_state["saved"] = True
                            set_status("✓ Signed in to YouTube! Click Save & Close.", green, bold=True)
                            if close_on_success:
                                form.Close()
                        elif (found & STRONG_AUTH_COOKIES) and not result_state["tried_handshake"]:
                            # Google auth cookies exist, trigger YouTube's /signin handshake to get LOGIN_INFO!
                            result_state["tried_handshake"] = True
                            set_status("Finishing YouTube sign-in handshake... please wait a moment.", muted_text)
                            wv.CoreWebView2.Navigate(YOUTUBE_SIGNIN_COMPLETE_URL)
                        elif show_not_signed_in_msg:
                            set_status(
                                "Not fully signed in on YouTube yet — wait for your YouTube profile icon, then click Save & Close.",
                                danger,
                            )
                    except Exception:
                        pass

                # Passing "" retrieves ALL cookies across youtube.com + google.com (including HttpOnly!)
                wv.CoreWebView2.CookieManager.GetCookiesAsync("").ContinueWith(
                    Action[Task[List[CoreWebView2Cookie]]](on_got_cookies),
                    ui_scheduler,
                )
            except Exception:
                pass

        def on_back(_sender, _args) -> None:
            try:
                if result_state["ready"] and wv.CanGoBack:
                    wv.GoBack()
            except Exception:
                pass

        def on_reload(_sender, _args) -> None:
            try:
                if result_state["ready"]:
                    wv.Reload()
            except Exception:
                pass

        def on_switch_account(_sender, _args) -> None:
            try:
                if result_state["ready"] and wv.CoreWebView2 is not None:
                    result_state["saved"] = False
                    result_state["tried_handshake"] = False
                    wv.CoreWebView2.CookieManager.DeleteAllCookies()
                    set_status("Cleared session — choose another Google / YouTube account.", muted_text)
                    wv.CoreWebView2.Navigate(YOUTUBE_ACCOUNT_CHOOSER_URL)
            except Exception:
                pass

        def on_save_click(_sender, _args) -> None:
            set_status("Checking YouTube login...", muted_text)
            export_all_cookies(close_on_success=True, show_not_signed_in_msg=True)

        back_btn.Click += on_back
        reload_btn.Click += on_reload
        switch_btn.Click += on_switch_account
        save_btn.Click += on_save_click

        def on_nav_completed(_sender, _args) -> None:
            try:
                back_btn.Enabled = bool(wv.CanGoBack)
                cur = str(wv.Source).lower() if wv.Source is not None else ""
                if (
                    "youtube.com" in cur
                    and "accounts.google.com" not in cur
                    and "/signin" not in cur
                    and "servicelogin" not in cur
                ):
                    # Gently check once per YouTube page load (no tight polling!)
                    export_all_cookies(close_on_success=refresh_only, show_not_signed_in_msg=False)
            except Exception:
                pass

        def on_new_window(_sender, args) -> None:
            # Keep Google popups / 2FA redirects inside the same clean window
            try:
                uri = str(args.Uri or "")
                if uri.startswith("http://") or uri.startswith("https://"):
                    args.Handled = True
                    wv.CoreWebView2.Navigate(uri)
            except Exception:
                pass

        def on_core_init_completed(_sender, args) -> None:
            try:
                if not args.IsSuccess:
                    set_status("Edge WebView2 failed to start. Try cookies.txt in Settings.", danger)
                    return
                result_state["ready"] = True
                wv.CoreWebView2.NewWindowRequested += on_new_window
                wv.NavigationCompleted += on_nav_completed
                wv.CoreWebView2.Navigate(start_url)
            except Exception as exc:
                logger.error("YouTube sign-in browser init error: %s", exc)
                set_status(f"Browser init error: {exc}", danger)

        wv.CoreWebView2InitializationCompleted += on_core_init_completed

        def on_shown(_sender, _args) -> None:
            try:
                wv.EnsureCoreWebView2Async(None)
            except Exception as exc:
                logger.error("YouTube sign-in WebView2 start error: %s", exc)
                set_status(f"Could not start browser: {exc}", danger)

            if smoke_close_ms > 0:
                timer = WinForms.Timer()
                timer.Interval = smoke_close_ms
                timer.Tick += lambda _s, _e: (timer.Stop(), form.Close())
                timer.Start()

        form.Shown += on_shown
        WinForms.Application.Run(form)

    # Guarantee WinForms runs on a dedicated STA thread (required by WebView2 COM)
    sta_thread = Thread(ThreadStart(run_ui))
    sta_thread.SetApartmentState(ApartmentState.STA)
    sta_thread.Start()
    sta_thread.Join()

    return 0 if result_state["saved"] else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaDrop local YouTube sign-in helper")
    parser.add_argument("--out", default=str(YOUTUBE_COOKIES_PATH))
    parser.add_argument("--storage", default=str(WEBVIEW_PROFILE_DIR))
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--smoke-close-ms", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    return _run_native_webview_signin(
        Path(args.out),
        Path(args.storage),
        refresh_only=args.refresh,
        smoke_close_ms=args.smoke_close_ms,
    )


if __name__ == "__main__":
    raise SystemExit(main())
