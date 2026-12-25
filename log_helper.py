"""Lightweight rotating file logger with automatic secret redaction."""

from __future__ import annotations

import logging
import logging.handlers
import re
import sys
import threading
from pathlib import Path
from typing import Any

from settings import LOG_PATH

_LOG_ROOT_NAME = "mediadrop"
_HANDLER_TAG = "_mediadrop_log_handler"
_HOOKS_INSTALLED = False
_HOOK_LOCK = threading.Lock()

_INIT_ROOT_LOGGER = logging.getLogger(_LOG_ROOT_NAME)
_INIT_ROOT_LOGGER.propagate = False
if not _INIT_ROOT_LOGGER.handlers:
    _INIT_ROOT_LOGGER.addHandler(logging.NullHandler())

_PROXY_CRED_RE = re.compile(r"((?:https?|socks[45]h?)://)[^:@/\s]+:[^@/\s]+@")
_PROXY_USER_ONLY_RE = re.compile(r"((?:https?|socks[45]h?)://)[^:@/\s]+@")
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:sig|signature|token|access_token|id_token|refresh_token|api_key|apikey|key|auth|password|pass|secret|session|sid|lsig)=)[^&\s\"']+",
    re.IGNORECASE,
)
_HEADER_SECRET_RE = re.compile(r"(?i)\b(cookie|authorization)\s*:\s*[^\r\n]+")
_BARE_COOKIE_RE = re.compile(
    r"\b(LOGIN_INFO|SAPISID|APISID|HSID|SSID|SID|__Secure-1PSID|__Secure-3PSID)\s*=\s*[^\s;,\"']+"
)
_WIN_USER_PATH_RE = re.compile(r"(?i)([A-Z]:[\\/]+Users[\\/]+)([^\\/:*?\"<>|\r\n]+)")


def redact_secrets(text: str) -> str:
    """Mask proxy credentials, signed URL tokens, auth/cookie headers, raw cookies, and Windows usernames."""
    if not text:
        return ""
    out = _PROXY_CRED_RE.sub(r"\1***:***@", text)
    out = _PROXY_USER_ONLY_RE.sub(r"\1***@", out)
    out = _QUERY_SECRET_RE.sub(r"\1***", out)
    out = _HEADER_SECRET_RE.sub(r"\1: ***", out)
    out = _BARE_COOKIE_RE.sub(r"\1=***", out)
    out = _WIN_USER_PATH_RE.sub(r"\1<user>", out)
    return out


class _RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


def _clear_mediadrop_handlers(root_logger: logging.Logger) -> None:
    for h in list(root_logger.handlers):
        if getattr(h, _HANDLER_TAG, False):
            try:
                h.flush()
            except Exception:
                pass
            try:
                h.close()
            except Exception:
                pass
            root_logger.removeHandler(h)


def setup_logging(log_path: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Configure rotating file logging for MediaDrop (idempotent for the same path)."""
    target = Path(log_path) if log_path is not None else Path(LOG_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    target_resolved = str(target.resolve())

    root_logger = logging.getLogger(_LOG_ROOT_NAME)
    root_logger.setLevel(level)
    root_logger.propagate = False

    for h in root_logger.handlers:
        if getattr(h, _HANDLER_TAG, False):
            existing = getattr(h, "baseFilename", "")
            if existing and str(Path(existing).resolve()) == target_resolved:
                return root_logger

    _clear_mediadrop_handlers(root_logger)

    handler = logging.handlers.RotatingFileHandler(
        target,
        maxBytes=1_000_000,
        backupCount=2,
        encoding="utf-8",
        delay=True,
    )
    handler.setLevel(level)
    handler.setFormatter(
        _RedactingFormatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    setattr(handler, _HANDLER_TAG, True)
    root_logger.addHandler(handler)
    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced MediaDrop child logger."""
    return logging.getLogger(f"{_LOG_ROOT_NAME}.{name}")


def install_exception_hooks() -> None:
    """Log uncaught main-thread and worker-thread exceptions without swallowing them."""
    global _HOOKS_INSTALLED
    with _HOOK_LOCK:
        if _HOOKS_INSTALLED:
            return
        _HOOKS_INSTALLED = True

        orig_sys_hook = sys.excepthook
        orig_thread_hook = threading.excepthook
        uncaught_log = get_logger("uncaught")

        def _sys_hook(exc_type: type[BaseException], exc_value: BaseException, exc_tb: Any) -> None:
            try:
                if not issubclass(exc_type, KeyboardInterrupt):
                    uncaught_log.critical(
                        "Uncaught exception",
                        exc_info=(exc_type, exc_value, exc_tb),
                    )
            except Exception:
                pass
            orig_sys_hook(exc_type, exc_value, exc_tb)

        def _thread_hook(args: threading.ExceptHookArgs) -> None:
            try:
                if args.exc_type is not None and not issubclass(args.exc_type, SystemExit):
                    t_name = getattr(args.thread, "name", "unknown")
                    uncaught_log.critical(
                        "Uncaught thread exception [%s]",
                        t_name,
                        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
                    )
            except Exception:
                pass
            orig_thread_hook(args)

        sys.excepthook = _sys_hook
        threading.excepthook = _thread_hook


def shutdown_logging() -> None:
    """Flush, close, and detach all MediaDrop file handlers cleanly."""
    root_logger = logging.getLogger(_LOG_ROOT_NAME)
    _clear_mediadrop_handlers(root_logger)
    if not root_logger.handlers:
        root_logger.addHandler(logging.NullHandler())
