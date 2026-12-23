"""Live Windows System Proxy & local v2rayN / Clash / Nekoray proxy resolver.

Ensures yt-dlp, aria2c (--all-proxy), and thumbnail requests seamlessly route through
v2rayN's 'Set System Proxy' mode or local mixed/HTTP/SOCKS5 ports on Windows.
"""

from __future__ import annotations

import socket
import urllib.parse
from dataclasses import dataclass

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
        return ResolvedProxy(mode="custom", active=True, ytdlp_proxy=s, aria2_proxy="", label=s)

    is_local = host in ("127.0.0.1", "localhost", "::1")

    # If local and scheme wasn't explicitly socks, verify whether port is mixed/HTTP or pure SOCKS5
    if is_local and not explicit_scheme:
        proto = probe_port_protocol(host, port)
        if proto == "socks5":
            scheme = "socks5h"

    label = f"{host}:{port}"
    if scheme.startswith("socks"):
        ytdlp_url = f"socks5h://{host}:{port}"
        aria2_url = ""
        # Check if this port itself is actually a v2ray mixed port (accepts HTTP too!), or port+1 is HTTP
        if is_local:
            if probe_port_protocol(host, port) == "http":
                aria2_url = f"http://{host}:{port}"
            elif probe_port_protocol(host, port + 1) == "http":
                aria2_url = f"http://{host}:{port + 1}"
        return ResolvedProxy(
            mode="custom",
            active=True,
            ytdlp_proxy=ytdlp_url,
            aria2_proxy=aria2_url,
            label=label,
            is_socks_only=not bool(aria2_url),
        )

    http_url = f"http://{host}:{port}"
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
