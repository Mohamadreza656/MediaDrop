"""Crash-safe persistent download queue and history stored in history.json."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from settings import APP_DIR

HISTORY_PATH = APP_DIR / "history.json"


@dataclass
class DownloadItem:
    url: str
    title: str = "Fetching info..."
    custom_filename: str = ""
    video_id: str = ""
    extractor: str = ""
    channel: str = ""
    duration: int = 0
    thumbnail_url: str = ""
    thumbnail_path: str = ""
    mode: str = "video"  # "video" | "audio"
    format: str = "mp4"
    quality: str = "1080p"
    audio_track: str = ""
    audio_track_label: str = ""
    save_dir: str = ""
    is_playlist: bool = False
    playlist_items: str = ""  # Optional 1-based selection e.g. "1,3,5-10"
    skip_existing: bool = True
    force_overwrite: bool = False
    subtitles: bool = False
    subtitle_langs: str = "en"
    subtitle_mode: str = "none"  # "none" | "soft" | "hard" | "separate"
    subtitle_source: str = "video"  # "video" | "local"
    subtitle_file: str = ""
    subtitle_font_size: str = "medium"
    clip_start: str = ""
    clip_end: str = ""
    embed_thumbnail: bool = False
    status: str = "queued"  # queued | downloading | paused | completed | failed
    progress: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed_bps: float = 0.0
    eta: int | None = None
    playlist_index: int = 0
    playlist_count: int = 0
    skipped_count: int = 0
    output_path: str = ""
    output_paths: list[str] = field(default_factory=list)
    resume_target_path: str = ""
    task_kind: str = "download"  # "download" | "attach_sub"
    attach_source_path: str = ""
    attach_keep_original: bool = True
    error_message: str = ""
    warning_note: str = ""
    status_detail: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DownloadItem:
        valid = set(cls.__dataclass_fields__)
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)


class HistoryStore:
    """Thread-safe atomic storage for download items so progress survives restarts."""

    def __init__(self, path: Path = HISTORY_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._items: list[DownloadItem] = []
        self.load()

    def load(self) -> list[DownloadItem]:
        with self._lock:
            self._items = []
            if not self.path.exists():
                return []
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    for entry in raw:
                        if isinstance(entry, dict) and (entry.get("url") or entry.get("task_kind") == "attach_sub"):
                            item = DownloadItem.from_dict(entry)
                            if item.status in ("downloading", "queued"):
                                item.status = "paused"
                                item.speed_bps = 0.0
                                item.eta = None
                                if (
                                    not item.status_detail
                                    or item.status_detail.startswith(("Downloading", "Turbo", "Burning", "Embedding", "Preparing", "Connecting", "Resuming"))
                                ):
                                    item.status_detail = "Paused — ready to resume"
                            self._items.append(item)
            except Exception:
                # Preserve corrupted history.json as a timestamped backup before resetting
                try:
                    if self.path.exists() and self.path.stat().st_size > 0:
                        backup = self.path.with_name(f"{self.path.name}.corrupt.{int(time.time())}.bak")
                        import shutil

                        shutil.copy2(self.path, backup)
                except Exception:
                    pass
                self._items = []
            return list(self._items)

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        payload = [item.to_dict() for item in self._items]
        try:
            tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            for attempt in range(3):
                try:
                    os.replace(tmp, self.path)
                    break
                except PermissionError:
                    if attempt == 2:
                        raise
                    time.sleep(0.04)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    def all(self) -> list[DownloadItem]:
        with self._lock:
            return list(self._items)

    def get(self, item_id: str) -> DownloadItem | None:
        with self._lock:
            for item in self._items:
                if item.id == item_id:
                    return item
            return None

    def add(self, item: DownloadItem) -> None:
        with self._lock:
            self._items.insert(0, item)
            self._save_locked()

    def add_many(self, items: list[DownloadItem]) -> None:
        if not items:
            return
        with self._lock:
            for item in items:
                self._items.insert(0, item)
            self._save_locked()

    def remove(self, item_id: str) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = [it for it in self._items if it.id != item_id]
            changed = len(self._items) != before
            if changed:
                self._save_locked()
            return changed

    def mark_active_as_paused(self) -> None:
        """Called right before app exits so unfinished downloads resume cleanly next launch."""
        with self._lock:
            changed = False
            for item in self._items:
                if item.status in ("downloading", "queued"):
                    item.status = "paused"
                    item.speed_bps = 0.0
                    item.eta = None
                    item.status_detail = "Paused on close — ready to resume"
                    changed = True
            if changed:
                self._save_locked()
