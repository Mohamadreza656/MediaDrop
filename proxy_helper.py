"""Live Windows System Proxy & local v2rayN / Clash / Nekoray proxy resolver.

Ensures yt-dlp, aria2c (--all-proxy), and thumbnail requests seamlessly route through
v2rayN's 'Set System Proxy' mode or local mixed/HTTP/SOCKS5 ports on Windows.
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from log_helper import get_logger

logger = get_logger("proxy")

COMMON_LOCAL_PROXY_PORTS = (10808, 10809, 2080, 2081, 7890, 1080)


@dataclass
class ResolvedProxy:
    mode: str  # system | v2ray | custom | direct
    active: bool
    ytdlp_proxy: str  # "" for direct/default, or "http://..." / "socks5h://..."
    aria2_proxy: str  # "" or "http://host:port" (aria2c only supports HTTP proxy in --all-proxy)
    label: str  # Human-friendly badge text, e.g. "127.0.0.1:10808" or "Direct"
    is_socks_only: bool = False


def read_windows_registry_proxy() -> tuple[bool, str]:
    """Read live HKCU Internet Settings ProxyEnable & ProxyServer on Windows."""
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            try:
                enabled_val, _ = winreg.QueryValueEx(key, "ProxyEnable")
                enabled = bool(int(enabled_val))
            except OSError:
                enabled = False
            try:
                server_val, _ = winreg.QueryValueEx(key, "ProxyServer")
                server = str(server_val or "").strip()
            except OSError:
                server = ""
        return enabled, server
    except Exception:
        return False, ""


def probe_port_protocol(host: str, port: int, timeout: float = 0.12) -> str | None:
    """Fast local probe: returns 'http' (HTTP or mixed v2ray port), 'socks5', or None if closed."""
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return None

    try:
        with sock:
            sock.settimeout(timeout)
            # v2ray mixed/HTTP ports reply immediately with 'HTTP/1.1 400...' to a bare HTTP/1.0 line
            sock.sendall(b"HEAD / HTTP/1.0\r\n\r\n")
            data = sock.recv(16)
            if data.startswith(b"HTTP/"):
                return "http"
    except OSError:
        # Winsock sends RST (ConnectionResetError) if a pure SOCKS5 port closes early — fall through to SOCKS5 check!
        pass

    # Port accepted TCP connection, check if it's a pure SOCKS5 port
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock2:
            sock2.settimeout(timeout)
            sock2.sendall(b"\x05\x01\x00")
            reply = sock2.recv(4)
            if len(reply) >= 2 and reply[0] == 0x05:
                return "socks5"
    except OSError:
        return None

    return "http"


def detect_local_v2ray_proxy() -> str:
    """Scan registry ProxyServer port first, then common v2rayN/Clash/Nekoray ports on 127.0.0.1."""
    candidates: list[tuple[str, int]] = []
    _enabled, reg_server = read_windows_registry_proxy()
    parsed_reg = _extract_host_port_from_reg(reg_server)
    if parsed_reg:
        candidates.append(parsed_reg)
    for p in COMMON_LOCAL_PROXY_PORTS:
        if ("127.0.0.1", p) not in candidates:
            candidates.append(("127.0.0.1", p))

    # Prefer HTTP/mixed ports first because both yt-dlp and aria2c work at full speed on them
    socks_fallback = ""
    for host, port in candidates:
        proto = probe_port_protocol(host, port)
        if proto == "http":
            return f"http://{host}:{port}"
        if proto == "socks5" and not socks_fallback:
            socks_fallback = f"socks5h://{host}:{port}"
    return socks_fallback


def _extract_host_port_from_reg(raw: str) -> tuple[str, int] | None:
    s = (raw or "").strip()
    if not s:
        return None
    # Format like "http=127.0.0.1:10809;https=127.0.0.1:10809;socks=127.0.0.1:10808"
    if "=" in s:
        mapping: dict[str, str] = {}
        for part in s.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                mapping[k.strip().lower()] = v.strip()
        s = mapping.get("https") or mapping.get("http") or mapping.get("socks") or ""
    if not s:
        return None
    if "://" not in s:
        s = "http://" + s
    try:
        u = urllib.parse.urlparse(s)
        if u.hostname and u.port:
            return (u.hostname, int(u.port))
    except Exception:
        pass
    return None


def _normalize_proxy_url(raw: str) -> ResolvedProxy:
    """Normalize a raw proxy string and find an HTTP sibling for aria2c if SOCKS5 is given."""
    s = (raw or "").strip()
    if not s:
        return ResolvedProxy(mode="custom", active=False, ytdlp_proxy="", aria2_proxy="", label="Direct")

    # Handle Windows registry multi-scheme strings
    if "=" in s and "://" not in s:
        mapping: dict[str, str] = {}
        for part in s.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                mapping[k.strip().lower()] = v.strip()
        if mapping.get("https") or mapping.get("http"):
            hp = mapping.get("https") or mapping["http"]
            s = hp if "://" in hp else f"http://{hp}"
        elif mapping.get("socks"):
            sp = mapping["socks"]
            s = sp if "://" in sp else f"socks5h://{sp}"

    explicit_scheme = "://" in s
    if not explicit_scheme:
        s = "http://" + s

    try:
        u = urllib.parse.urlparse(s)
        host = u.hostname or "127.0.0.1"
        port = int(u.port or 10808)
        scheme = (u.scheme or "http").lower()
    except Exception:
        return ResolvedProxy(mode="custom", active=True, ytdlp_proxy=s, aria2_proxy="", label="Custom proxy")

    auth_prefix = ""
    if u.username is not None:
        user_enc = urllib.parse.quote(urllib.parse.unquote(u.username), safe="")
        if u.password is not None:
            pass_enc = urllib.parse.quote(urllib.parse.unquote(u.password), safe="")
            auth_prefix = f"{user_enc}:{pass_enc}@"
        else:
            auth_prefix = f"{user_enc}@"

    host_fmt = f"[{host}]" if (":" in host and not host.startswith("[")) else host
    is_local = host in ("127.0.0.1", "localhost", "::1")

    # If local and scheme wasn't explicitly socks, verify whether port is mixed/HTTP or pure SOCKS5
    if is_local and not explicit_scheme and not auth_prefix:
        proto = probe_port_protocol(host, port)
        if proto == "socks5":
            scheme = "socks5h"

    # Never expose credentials inside the UI badge label
    label = f"{host_fmt}:{port}"
    if scheme.startswith("socks"):
        ytdlp_url = f"socks5h://{auth_prefix}{host_fmt}:{port}"
        aria2_url = ""
        # Check if this local port itself is actually a v2ray mixed port (accepts HTTP too!), or port+1 is HTTP
        if is_local and not auth_prefix:
            if probe_port_protocol(host, port) == "http":
                aria2_url = f"http://{host_fmt}:{port}"
            elif probe_port_protocol(host, port + 1) == "http":
                aria2_url = f"http://{host_fmt}:{port + 1}"
        return ResolvedProxy(
            mode="custom",
            active=True,
            ytdlp_proxy=ytdlp_url,
            aria2_proxy=aria2_url,
            label=label,
            is_socks_only=not bool(aria2_url),
        )

    http_scheme = "https" if scheme == "https" else "http"
    http_url = f"{http_scheme}://{auth_prefix}{host_fmt}:{port}"
    return ResolvedProxy(
        mode="custom",
        active=True,
        ytdlp_proxy=http_url,
        aria2_proxy=http_url,
        label=label,
        is_socks_only=False,
    )


def resolve_proxy(proxy_mode: str = "system", custom_proxy: str = "") -> ResolvedProxy:
    """Resolve the currently active proxy right before a network/download operation."""
    mode = (proxy_mode or "system").strip().lower()

    if mode == "direct":
        # Empty string in yt-dlp explicitly disables environment/Windows system proxy
        return ResolvedProxy(
            mode="direct",
            active=False,
            ytdlp_proxy="",
            aria2_proxy="",
            label="Direct",
        )

    if mode == "custom":
        res = _normalize_proxy_url(custom_proxy)
        res.mode = "custom"
        return res

    if mode == "v2ray":
        detected = detect_local_v2ray_proxy()
        if detected:
            res = _normalize_proxy_url(detected)
            res.mode = "v2ray"
            return res
        return ResolvedProxy(mode="v2ray", active=False, ytdlp_proxy="", aria2_proxy="", label="v2ray off")

    # Default: "system" -> Auto (Windows System Proxy / v2rayN + Windscribe/VPN/Direct)
    enabled, server = read_windows_registry_proxy()
    if enabled and server:
        # If registry points to a local proxy (e.g. 127.0.0.1:10808), verify it is actually alive!
        # Prevents errors if user closed v2ray without turning off Windows System Proxy (e.g. switched to Windscribe/Direct).
        hp = _extract_host_port_from_reg(server)
        if hp and hp[0] in ("127.0.0.1", "localhost", "::1"):
            if probe_port_protocol(hp[0], hp[1]) is None:
                return ResolvedProxy(mode="system", active=False, ytdlp_proxy="", aria2_proxy="", label="Direct")
        res = _normalize_proxy_url(server)
        res.mode = "system"
        return res

    return ResolvedProxy(mode="system", active=False, ytdlp_proxy="", aria2_proxy="", label="Direct")


def _curl_proxies_for(proxy: ResolvedProxy | None) -> dict[str, str] | None:
    if proxy is None:
        return None
    if proxy.active and proxy.ytdlp_proxy:
        return {"http": proxy.ytdlp_proxy, "https": proxy.ytdlp_proxy}
    return {"http": "", "https": ""}


def _build_urllib_opener(proxy: ResolvedProxy | None) -> urllib.request.OpenerDirector:
    """Fallback opener for HTTP/Direct proxies (raises if pure SOCKS5 is requested without curl_cffi)."""
    if proxy and proxy.active:
        if proxy.is_socks_only and not proxy.aria2_proxy:
            raise RuntimeError("SOCKS5 proxy requires curl_cffi runtime.")
        px_url = proxy.aria2_proxy or proxy.ytdlp_proxy
        parsed = urllib.parse.urlparse(px_url)
        handlers: list[Any] = [urllib.request.ProxyHandler({"http": px_url, "https": px_url})]
        if parsed.username is not None:
            pwd_mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
            host_port = f"{parsed.hostname}:{parsed.port}" if parsed.port else (parsed.hostname or "")
            user = urllib.parse.unquote(parsed.username)
            pw = urllib.parse.unquote(parsed.password or "")
            for uri in (px_url, host_port, f"http://{host_port}", f"https://{host_port}"):
                if uri:
                    pwd_mgr.add_password(None, uri, user, pw)
            handlers.append(urllib.request.ProxyBasicAuthHandler(pwd_mgr))
        return urllib.request.build_opener(*handlers)
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _same_cookie_site(url_a: str, url_b: str) -> bool:
    """Return True if redirecting from url_a to url_b may safely carry Cookie/Authorization headers."""
    try:
        a = urllib.parse.urlparse(url_a)
        b = urllib.parse.urlparse(url_b)
        if a.scheme.lower() == "https" and b.scheme.lower() != "https":
            return False
        ha = (a.hostname or "").strip().lstrip(".").lower()
        hb = (b.hostname or "").strip().lstrip(".").lower()
        if not ha or not hb:
            return False
        if ha == hb:
            return True
        parts_a = ha.split(".")
        parts_b = hb.split(".")
        if len(parts_a) >= 2 and len(parts_b) >= 2 and not all(p.isdigit() for p in parts_a):
            return parts_a[-2:] == parts_b[-2:]
        return False
    except Exception:
        return False


def _strip_sensitive_headers(headers: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.lower() not in ("cookie", "authorization")}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def http_get_bytes(
    url: str,
    proxy: ResolvedProxy | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 12.0,
) -> tuple[int, bytes]:
    """Proxy-safe HTTP GET supporting SOCKS5, authenticated HTTP proxies, Direct mode, and redirect-safe Cookie stripping."""
    req_headers = dict(headers or {})
    req_headers.setdefault("User-Agent", "Mozilla/5.0")
    has_sensitive = any(k.lower() in ("cookie", "authorization") for k in req_headers)
    try:
        from curl_cffi import requests as c_req
    except ImportError:
        c_req = None  # type: ignore[assignment]

    if c_req is not None:
        if not has_sensitive:
            resp = c_req.get(
                url,
                headers=req_headers,
                proxies=_curl_proxies_for(proxy),
                timeout=timeout,
                allow_redirects=True,
            )
            try:
                return int(resp.status_code), bytes(resp.content)
            finally:
                try:
                    resp.close()
                except Exception:
                    pass

        cur_url = url
        cur_headers = dict(req_headers)
        for _ in range(6):
            resp = c_req.get(
                cur_url,
                headers=cur_headers,
                proxies=_curl_proxies_for(proxy),
                timeout=timeout,
                allow_redirects=False,
            )
            try:
                st = int(resp.status_code)
                loc = resp.headers.get("Location") or resp.headers.get("location") or ""
                if st in (301, 302, 303, 307, 308) and loc:
                    next_url = urllib.parse.urljoin(cur_url, loc)
                    if not _same_cookie_site(cur_url, next_url):
                        cur_headers = _strip_sensitive_headers(cur_headers)
                    cur_url = next_url
                    continue
                return st, bytes(resp.content)
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
        return 310, b""

    opener = _build_urllib_opener(proxy)
    if not has_sensitive:
        req = urllib.request.Request(url, headers=req_headers)
        try:
            with opener.open(req, timeout=timeout) as resp:
                return int(getattr(resp, "status", 200) or 200), resp.read()
        except urllib.error.HTTPError as he:
            return int(he.code), he.read() if he.fp else b""

    opener.add_handler(_NoRedirectHandler())
    cur_url = url
    cur_headers = dict(req_headers)
    for _ in range(6):
        req = urllib.request.Request(cur_url, headers=cur_headers)
        try:
            with opener.open(req, timeout=timeout) as resp:
                return int(getattr(resp, "status", 200) or 200), resp.read()
        except urllib.error.HTTPError as he:
            st = int(he.code)
            loc = he.headers.get("Location") if he.headers else ""
            if st in (301, 302, 303, 307, 308) and loc:
                next_url = urllib.parse.urljoin(cur_url, loc)
                if not _same_cookie_site(cur_url, next_url):
                    cur_headers = _strip_sensitive_headers(cur_headers)
                cur_url = next_url
                continue
            return st, he.read() if he.fp else b""
    return 310, b""


def http_download_to_file(
    url: str,
    dest_path: Path,
    proxy: ResolvedProxy | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    on_progress: Callable[[int, int], None] | None = None,
    should_abort: Callable[[], bool] | None = None,
) -> str:
    """Stream-download a binary archive through active HTTP/SOCKS5/authenticated proxy while computing SHA-256."""
    import hashlib

    req_headers = dict(headers or {})
    req_headers.setdefault("User-Agent", "Mozilla/5.0")
    hasher = hashlib.sha256()

    try:
        from curl_cffi import requests as c_req
    except ImportError:
        c_req = None  # type: ignore[assignment]

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if c_req is not None:
        resp = c_req.get(
            url,
            headers=req_headers,
            proxies=_curl_proxies_for(proxy),
            timeout=timeout,
            allow_redirects=True,
            stream=True,
        )
        try:
            if int(resp.status_code) >= 400:
                raise RuntimeError(f"HTTP {resp.status_code} while downloading {Path(url).name}")
            raw_cl = resp.headers.get("Content-Length") or resp.headers.get("content-length") or "0"
            total = int(raw_cl) if str(raw_cl).isdigit() else 0
            done = 0
            with dest_path.open("wb") as out_f:
                for chunk in resp.iter_content(chunk_size=131072):
                    if should_abort and should_abort():
                        raise InterruptedError("Download aborted")
                    if not chunk:
                        continue
                    out_f.write(chunk)
                    hasher.update(chunk)
                    done += len(chunk)
                    if on_progress:
                        on_progress(done, total)
            return hasher.hexdigest().lower()
        finally:
            try:
                resp.close()
            except Exception:
                pass

    opener = _build_urllib_opener(proxy)
    req = urllib.request.Request(url, headers=req_headers)
    with opener.open(req, timeout=timeout) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with dest_path.open("wb") as out_f:
            while True:
                if should_abort and should_abort():
                    raise InterruptedError("Download aborted")
                chunk = resp.read(131072)
                if not chunk:
                    break
                out_f.write(chunk)
                hasher.update(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
    return hasher.hexdigest().lower()
