"""Native Windows Edge WebView2 YouTube Sign-In window with Back, Reload, Switch Account, and Save.

Runs as a separate process on a clean WinForms STA UI thread (zero background polling threads,
zero Tkinter conflicts). Exports ALL YouTube/Google cookies via CoreWebView2 CookieManager
strictly to a local Netscape cookies.txt file on this PC.
"""

from __future__ import annotations

import argparse
import ctypes
import email.utils
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from log_helper import get_logger
from settings import (
    APP_DIR,
    BUNDLE_DIR,
    IS_FROZEN,
    WEBVIEW_PROFILE_DIR,
    YOUTUBE_COOKIES_ENC_PATH,
    YOUTUBE_COOKIES_PATH,
)

logger = get_logger("youtube_auth")

_DPAPI_MAGIC = b"MDYT1"
_DPAPI_ENTROPY = b"MediaDrop.YouTubeCookies.v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_EPHEMERAL_PROFILE_PREFIX = "mediadrop_yt_signin_"

ALLOWED_SIGNIN_HOST_SUFFIXES = (
    "youtube.com",
    "youtu.be",
    "google.com",
    "gstatic.com",
    "googleapis.com",
    "googleusercontent.com",
    "ytimg.com",
)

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


def _is_youtube_domain(domain: str) -> bool:
    clean = (domain or "").strip().lstrip(".").lower()
    return clean == "youtube.com" or clean.endswith(".youtube.com")


_REGIONAL_GOOGLE_HOST_RE = re.compile(
    r"^(?:[a-z0-9-]+\.)?google\.(?:co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2,3})$"
)


def _is_allowed_signin_url(uri: str) -> bool:
    raw = (uri or "").strip()
    if not raw:
        return False
    if raw.lower() == "about:blank":
        return True
    try:
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme.lower() != "https":
            return False
        host = (parsed.hostname or "").strip().lstrip(".").lower()
        if not host:
            return False
        if _is_youtube_domain(host) and parsed.path.lower().startswith("/redirect"):
            return False
        if _REGIONAL_GOOGLE_HOST_RE.match(host):
            return True
        return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_SIGNIN_HOST_SUFFIXES)
    except Exception:
        return False


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _make_blob(data: bytes) -> tuple[_DATA_BLOB, Any]:
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _get_dpapi_funcs() -> tuple[Any, Any, Any]:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32.CryptProtectData, crypt32.CryptUnprotectData, kernel32.LocalFree


def dpapi_encrypt(plaintext: bytes, entropy: bytes = _DPAPI_ENTROPY) -> bytes:
    """Encrypt bytes with Windows DPAPI (bound to this Windows user account & PC)."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required to store YouTube cookies securely.")
    protect_fn, _unprotect_fn, local_free = _get_dpapi_funcs()
    in_blob, _keep_in = _make_blob(plaintext)
    ent_blob, _keep_ent = _make_blob(entropy)
    out_blob = _DATA_BLOB()
    ok = protect_fn(
        ctypes.byref(in_blob),
        "MediaDrop YouTube Cookies",
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok or not out_blob.pbData:
        raise RuntimeError("Windows DPAPI encryption failed — cookies were not written.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        local_free(out_blob.pbData)


def dpapi_decrypt(ciphertext: bytes, entropy: bytes = _DPAPI_ENTROPY) -> bytes:
    """Decrypt bytes previously encrypted with Windows DPAPI on this Windows account & PC."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required to decrypt YouTube cookies.")
    _protect_fn, unprotect_fn, local_free = _get_dpapi_funcs()
    in_blob, _keep_in = _make_blob(ciphertext)
    ent_blob, _keep_ent = _make_blob(entropy)
    out_blob = _DATA_BLOB()
    ok = unprotect_fn(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok or not out_blob.pbData:
        raise RuntimeError("Windows DPAPI decryption failed (different user/PC or corrupted file).")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        local_free(out_blob.pbData)


def _secure_delete_file(path: Path) -> bool:
    """Best-effort zero-overwrite (<=2MB) then unlink a sensitive file. Returns True if gone."""
    try:
        if not path.exists():
            return True
        try:
            st = path.stat()
            if path.is_file() and 0 < st.st_size <= 2_000_000:
                with path.open("r+b") as f:
                    f.write(b"\x00" * st.st_size)
                    f.flush()
                    try:
                        os.fsync(f.fileno())
                    except OSError:
                        pass
        except OSError:
            pass
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        path.unlink(missing_ok=True)
        return not path.exists()
    except OSError as exc:
        logger.warning("Could not delete sensitive file %s: %s", path.name, exc)
        return False


def _rmtree_with_retry(path: Path, attempts: int = 12, delay: float = 0.2) -> bool:
    """Reliably remove a WebView2 profile folder even if helper processes release file locks slightly late."""
    if not path.exists():
        return True

    def _clear_readonly(func: Any, target: str, _exc: Any) -> None:
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(target)

    for attempt in range(max(1, attempts)):
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=_clear_readonly)
            else:
                shutil.rmtree(path, onerror=_clear_readonly)
            return True
        except OSError:
            if not path.exists():
                return True
            if attempt + 1 < attempts:
                time.sleep(delay)
    logger.warning("Could not fully delete WebView2 profile folder: %s", path.name)
    return not path.exists()


def cleanup_stale_webview_profiles(
    legacy_profile_dir: Path = WEBVIEW_PROFILE_DIR,
    temp_root: Path | None = None,
) -> bool:
    """Remove the legacy persistent Google WebView2 profile and any leftover ephemeral sign-in temp dirs."""
    all_ok = True
    if legacy_profile_dir and legacy_profile_dir.exists():
        if not _rmtree_with_retry(legacy_profile_dir, attempts=12, delay=0.2):
            all_ok = False
    try:
        root = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir())
        if root.is_dir():
            for child in root.iterdir():
                if child.is_dir() and child.name.startswith(_EPHEMERAL_PROFILE_PREFIX):
                    if not _rmtree_with_retry(child, attempts=8, delay=0.15):
                        all_ok = False
    except OSError as exc:
        logger.warning("Error scanning temp dir for stale sign-in profiles: %s", exc)
        all_ok = False
    return all_ok


class InMemoryCookieStream:
    """Reusable read-only Netscape cookie stream for yt-dlp (keeps decrypted cookies strictly in RAM)."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._lines = text.splitlines(keepends=True)
        self._pos = 0
        self._lock = threading.Lock()

    def __iter__(self):
        return iter(self._lines)

    def read(self, size: int = -1) -> str:
        with self._lock:
            if size is None or size < 0:
                out = self._text[self._pos :]
                self._pos = len(self._text)
                return out
            out = self._text[self._pos : self._pos + size]
            self._pos += len(out)
            return out

    def readline(self, size: int = -1) -> str:
        with self._lock:
            if self._pos >= len(self._text):
                return ""
            nl = self._text.find("\n", self._pos)
            end = len(self._text) if nl == -1 else nl + 1
            if size is not None and size >= 0:
                end = min(end, self._pos + size)
            out = self._text[self._pos : end]
            self._pos = end
            return out

    def seek(self, offset: int, whence: int = 0) -> int:
        with self._lock:
            if whence == 0:
                self._pos = max(0, min(len(self._text), offset))
            elif whence == 1:
                self._pos = max(0, min(len(self._text), self._pos + offset))
            elif whence == 2:
                self._pos = max(0, min(len(self._text), len(self._text) + offset))
            return self._pos

    def tell(self) -> int:
        with self._lock:
            return self._pos

    def truncate(self, _size: int | None = None) -> int:
        return 0

    def write(self, s: str) -> int:
        # YoutubeDLCookieJar.save() calls write() on exit; ignore so RAM cookies remain untouched
        return len(s)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass

    def __enter__(self) -> InMemoryCookieStream:
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False

    def __repr__(self) -> str:
        return "<MediaDrop in-memory YouTube cookies>"

    __str__ = __repr__


def _text_has_complete_youtube_login(cookie_text: str) -> bool:
    if not cookie_text:
        return False
    found: set[str] = set()
    for line in cookie_text.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if (
            len(parts) >= 7
            and _domain_matches(parts[0])
            and _is_youtube_domain(parts[0])
            and parts[5] in AUTH_COOKIE_NAMES
            and len(parts[6].strip()) >= 8
        ):
            found.add(parts[5])
    return _has_complete_youtube_login(found)


def _atomic_write_bytes(out_path: Path, data: bytes) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f".{out_path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, out_path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def save_netscape_cookies(
    raw_cookies: Iterable[RawCookie],
    out_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    legacy_plain_path: Path | None = None,
) -> set[str]:
    """Encrypt YouTube-only Netscape cookies with Windows DPAPI and write atomically."""
    lines, found_auth = cookies_to_netscape_lines(raw_cookies)
    if not _has_complete_youtube_login(found_auth):
        return found_auth
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    encrypted = _DPAPI_MAGIC + dpapi_encrypt(payload)
    _atomic_write_bytes(out_path, encrypted)
    if legacy_plain_path is None and out_path == YOUTUBE_COOKIES_ENC_PATH:
        legacy_plain_path = YOUTUBE_COOKIES_PATH
    if legacy_plain_path is not None and legacy_plain_path != out_path and legacy_plain_path.exists():
        _secure_delete_file(legacy_plain_path)
    return found_auth


def migrate_legacy_cookies(
    enc_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    legacy_path: Path = YOUTUBE_COOKIES_PATH,
) -> bool:
    """One-time upgrade: encrypt legacy plaintext youtube_cookies.txt via DPAPI and securely wipe it."""
    if not legacy_path.is_file():
        return False
    migrated = False
    try:
        if not enc_path.is_file() and os.name == "nt":
            raw_txt = legacy_path.read_text(encoding="utf-8", errors="ignore")
            kept_lines: list[str] = [
                "# Netscape HTTP Cookie File",
                "# Encrypted locally by MediaDrop (Windows DPAPI)",
                "",
            ]
            for line in raw_txt.splitlines():
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 7 and _domain_matches(parts[0]):
                    kept_lines.append(line)
            filtered_txt = "\n".join(kept_lines) + "\n"
            if _text_has_complete_youtube_login(filtered_txt):
                encrypted = _DPAPI_MAGIC + dpapi_encrypt(filtered_txt.encode("utf-8"))
                _atomic_write_bytes(enc_path, encrypted)
                migrated = True
                logger.info("Migrated legacy plaintext YouTube cookies to DPAPI storage")
        _secure_delete_file(legacy_path)
        return migrated
    except Exception as exc:
        logger.warning("Legacy YouTube cookie migration failed: %s", exc)
        return False


def load_youtube_cookies_text(
    enc_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    legacy_path: Path | None = None,
) -> str:
    """Decrypt YouTube cookies into memory (never writes plaintext to disk)."""
    if legacy_path is None and enc_path == YOUTUBE_COOKIES_ENC_PATH:
        legacy_path = YOUTUBE_COOKIES_PATH
    if legacy_path is not None and legacy_path.is_file():
        migrate_legacy_cookies(enc_path, legacy_path)
    if not enc_path.is_file():
        return ""
    try:
        raw = enc_path.read_bytes()
        if not raw.startswith(_DPAPI_MAGIC):
            logger.warning("Encrypted YouTube cookie file has unrecognized header; ignoring")
            return ""
        decrypted = dpapi_decrypt(raw[len(_DPAPI_MAGIC) :])
        return decrypted.decode("utf-8", errors="replace")
    except Exception as exc:
        logger.warning("Could not decrypt YouTube cookies: %s", exc)
        return ""


def get_youtube_cookie_stream(
    enc_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    legacy_path: Path | None = None,
) -> InMemoryCookieStream | None:
    """Return a reusable in-memory cookie stream for yt-dlp, or None if not signed in."""
    text = load_youtube_cookies_text(enc_path, legacy_path)
    if not text or not _text_has_complete_youtube_login(text):
        return None
    return InMemoryCookieStream(text)


def load_youtube_cookiejar(
    enc_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    legacy_path: Path | None = None,
) -> tuple[Any, dict[str, str]]:
    """Load DPAPI-encrypted YouTube cookies strictly in RAM into a YoutubeDLCookieJar + dict."""
    stream = get_youtube_cookie_stream(enc_path, legacy_path)
    if stream is None:
        return None, {}
    try:
        from yt_dlp.cookies import YoutubeDLCookieJar

        jar = YoutubeDLCookieJar(stream)
        jar.load(ignore_discard=True, ignore_expires=True)
        cd = {c.name: c.value for c in jar if _is_youtube_domain(c.domain)}
        return jar, cd
    except Exception as exc:
        logger.warning("Could not parse in-memory YouTube cookie jar: %s", exc)
        return None, {}


def is_signed_in(
    cookie_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    legacy_path: Path | None = None,
) -> bool:
    """Return True if valid DPAPI-encrypted YouTube login cookies exist for this Windows user."""
    text = load_youtube_cookies_text(cookie_path, legacy_path)
    return _text_has_complete_youtube_login(text)


def sign_out(
    cookie_path: Path = YOUTUBE_COOKIES_ENC_PATH,
    profile_dir: Path = WEBVIEW_PROFILE_DIR,
    legacy_cookie_path: Path | None = None,
) -> bool:
    """Securely wipe encrypted/legacy YouTube cookies and any WebView2 login profiles."""
    if legacy_cookie_path is None and cookie_path == YOUTUBE_COOKIES_ENC_PATH:
        legacy_cookie_path = YOUTUBE_COOKIES_PATH
    ok = _secure_delete_file(cookie_path)
    if legacy_cookie_path is not None and legacy_cookie_path != cookie_path:
        if not _secure_delete_file(legacy_cookie_path):
            ok = False
    if not cleanup_stale_webview_profiles(legacy_profile_dir=profile_dir):
        ok = False
    if not ok:
        logger.warning("YouTube sign-out finished with incomplete cleanup")
    return ok


def launch_signin_process(refresh_only: bool = False) -> tuple[bool, str]:
    """Launch the ephemeral native WebView2 sign-in window and wipe its Google profile right after exit."""
    ephemeral_dir = Path(tempfile.mkdtemp(prefix=_EPHEMERAL_PROFILE_PREFIX))
    if IS_FROZEN:
        cmd = [
            sys.executable,
            "--youtube-signin",
            "--out",
            str(YOUTUBE_COOKIES_ENC_PATH),
            "--storage",
            str(ephemeral_dir),
        ]
    else:
        script_path = BUNDLE_DIR / "youtube_auth.py"
        cmd = [
            sys.executable,
            str(script_path),
            "--out",
            str(YOUTUBE_COOKIES_ENC_PATH),
            "--storage",
            str(ephemeral_dir),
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
        if proc.returncode == 0 and is_signed_in(YOUTUBE_COOKIES_ENC_PATH):
            return True, "Signed in to YouTube! Cookies encrypted locally (Google session cleared)."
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
    finally:
        # Guaranteed wipe of the Google/Gmail WebView2 session folder once the child process exits
        _rmtree_with_retry(ephemeral_dir, attempts=12, delay=0.2)
        cleanup_stale_webview_profiles()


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
    # Always start fresh at account chooser (ephemeral Google profile is wiped on close)
    start_url = YOUTUBE_ACCOUNT_CHOOSER_URL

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

        def _wipe_webview_session() -> None:
            """Clear in-browser cookies and profile browsing data before tearing down the ephemeral window."""
            try:
                if wv.CoreWebView2 is not None:
                    wv.CoreWebView2.CookieManager.DeleteAllCookies()
                    try:
                        profile = getattr(wv.CoreWebView2, "Profile", None)
                        if profile is not None:
                            profile.ClearBrowsingDataAsync()
                    except Exception:
                        pass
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
                                _wipe_webview_session()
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
                    except Exception as exc:
                        logger.warning("YouTube cookie export failed: %s", exc)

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
                    # If an account was already saved during THIS window session, wipe it so cancelling
                    # after clicking Switch Account never leaves Account A's cookies behind.
                    if result_state["saved"]:
                        _secure_delete_file(out_path)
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

        def on_nav_starting(_sender, args) -> None:
            # Block insecure schemes (http/file/edge/ms-msdt) and youtube.com/redirect external hops
            try:
                uri = str(args.Uri or "").strip()
                if not uri or uri.lower() == "about:blank":
                    return
                parsed = urllib.parse.urlparse(uri)
                if parsed.scheme.lower() != "https":
                    args.Cancel = True
                    return
                host = (parsed.hostname or "").strip().lstrip(".").lower()
                if _is_youtube_domain(host) and parsed.path.lower().startswith("/redirect"):
                    args.Cancel = True
            except Exception:
                pass

        def on_new_window(_sender, args) -> None:
            # Keep Google popups / 2FA redirects inside the same clean window, block external hosts
            try:
                uri = str(args.Uri or "")
                args.Handled = True
                if _is_allowed_signin_url(uri):
                    wv.CoreWebView2.Navigate(uri)
            except Exception:
                pass

        def on_form_closing(_sender, _args) -> None:
            _wipe_webview_session()
            try:
                wv.Dispose()
            except Exception:
                pass

        form.FormClosing += on_form_closing

        def on_core_init_completed(_sender, args) -> None:
            try:
                if not args.IsSuccess:
                    set_status("Edge WebView2 failed to start. Try cookies.txt in Settings.", danger)
                    return
                try:
                    wv.CoreWebView2.Settings.IsPasswordAutosaveEnabled = False
                except Exception:
                    pass
                try:
                    wv.CoreWebView2.Settings.IsGeneralAutofillEnabled = False
                except Exception:
                    pass
                try:
                    wv.CoreWebView2.Settings.AreDevToolsEnabled = False
                except Exception:
                    pass
                result_state["ready"] = True
                wv.CoreWebView2.NavigationStarting += on_nav_starting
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

    # Best-effort immediate cleanup (parent process guarantees full wipe after exit)
    _rmtree_with_retry(storage_dir, attempts=6, delay=0.15)
    return 0 if result_state["saved"] else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaDrop local YouTube sign-in helper")
    parser.add_argument("--out", default=str(YOUTUBE_COOKIES_ENC_PATH))
    parser.add_argument("--storage", default="")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--smoke-close-ms", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    owns_storage = not bool(args.storage)
    storage_dir = Path(args.storage) if args.storage else Path(tempfile.mkdtemp(prefix=_EPHEMERAL_PROFILE_PREFIX))
    try:
        return _run_native_webview_signin(
            Path(args.out),
            storage_dir,
            refresh_only=args.refresh,
            smoke_close_ms=args.smoke_close_ms,
        )
    finally:
        if owns_storage:
            _rmtree_with_retry(storage_dir, attempts=10, delay=0.2)


if __name__ == "__main__":
    raise SystemExit(main())
