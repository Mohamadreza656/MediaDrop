"""Native Windows Taskbar Progress Bar (ITaskbarList3 via ctypes COM, zero dependencies)."""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import POINTER, Structure, byref, c_int, c_uint, c_uint32, c_uint64, c_ushort, c_void_p, c_ubyte
from typing import Any

TBPF_NOPROGRESS = 0x0
TBPF_INDETERMINATE = 0x1
TBPF_NORMAL = 0x2
TBPF_ERROR = 0x4
TBPF_PAUSED = 0x8

MODE_TO_FLAG = {
    "none": TBPF_NOPROGRESS,
    "indeterminate": TBPF_INDETERMINATE,
    "normal": TBPF_NORMAL,
    "error": TBPF_ERROR,
    "paused": TBPF_PAUSED,
}


class _GUID(Structure):
    _fields_ = [
        ("Data1", c_uint32),
        ("Data2", c_ushort),
        ("Data3", c_ushort),
        ("Data4", c_ubyte * 8),
    ]


# CLSID_TaskbarList: {56FDF344-FD6D-11D0-958A-006097C9A090}
_CLSID_TASKBAR_LIST = _GUID(
    0x56FDF344,
    0xFD6D,
    0x11D0,
    (c_ubyte * 8)(0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90),
)

# IID_ITaskbarList3: {EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}
_IID_ITASKBAR_LIST3 = _GUID(
    0xEA1AFB91,
    0x9E28,
    0x4B86,
    (c_ubyte * 8)(0x90, 0xE9, 0x9E, 0x9F, 0x8A, 0x5E, 0xEF, 0xAF),
)

_CLSCTX_INPROC_SERVER = 0x1
_COINIT_APARTMENTTHREADED = 0x2

# Vtable function prototypes for ITaskbarList3 (COM stdcall on Windows)
if sys.platform == "win32":
    _FUNC_RELEASE = ctypes.WINFUNCTYPE(c_uint32, c_void_p)
    _FUNC_HRINIT = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p)
    _FUNC_SET_VALUE = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, c_void_p, c_uint64, c_uint64)
    _FUNC_SET_STATE = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, c_void_p, c_int)


class TaskbarProgress:
    """Thread-safe Windows Taskbar progress controller backed by a dedicated COM STA thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._hwnd: int = 0
        self._desired: tuple[str, int, int] = ("none", 0, 1000)
        self._closed = False
        self._started = False
        self._thread: threading.Thread | None = None

    def attach(self, hwnd: int) -> None:
        if sys.platform != "win32" or not hwnd:
            return
        with self._lock:
            self._hwnd = int(hwnd)
            if not self._started and not self._closed:
                self._started = True
                self._thread = threading.Thread(target=self._run_loop, name="TaskbarProgressCOM", daemon=True)
                self._thread.start()
        self._event.set()

    def set_progress(self, mode: str, completed: int = 0, total: int = 1000) -> None:
        if sys.platform != "win32":
            return
        clean_mode = mode if mode in MODE_TO_FLAG else "none"
        tot = max(1, int(total))
        comp = max(0, min(tot, int(completed)))
        with self._lock:
            if self._closed:
                return
            self._desired = (clean_mode, comp, tot)
        self._event.set()

    def clear(self) -> None:
        self.set_progress("none", 0, 1000)

    def close(self) -> None:
        with self._lock:
            self._desired = ("none", 0, 1000)
            self._closed = True
        self._event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.5)

    def _run_loop(self) -> None:
        ole32 = ctypes.windll.ole32
        ole32.CoInitializeEx.argtypes = [c_void_p, c_uint32]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoCreateInstance.argtypes = [
            POINTER(_GUID),
            c_void_p,
            c_uint32,
            POINTER(_GUID),
            POINTER(c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None

        hr_init_com = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        com_inited = hr_init_com in (0, 1)  # S_OK or S_FALSE
        ptr = c_void_p(0)

        try:
            hr = ole32.CoCreateInstance(
                byref(_CLSID_TASKBAR_LIST),
                None,
                _CLSCTX_INPROC_SERVER,
                byref(_IID_ITASKBAR_LIST3),
                byref(ptr),
            )
            if hr != 0 or not ptr.value:
                return

            vtable = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
            fn_release = _FUNC_RELEASE(vtable[2])
            fn_hrinit = _FUNC_HRINIT(vtable[3])
            fn_set_value = _FUNC_SET_VALUE(vtable[9])
            fn_set_state = _FUNC_SET_STATE(vtable[10])

            if fn_hrinit(ptr) != 0:
                fn_release(ptr)
                ptr = c_void_p(0)
                return

            last_applied: tuple[int, str, int, int] | None = None

            while True:
                self._event.wait(timeout=1.0)
                self._event.clear()

                with self._lock:
                    hwnd = self._hwnd
                    mode, comp, tot = self._desired
                    closing = self._closed

                if hwnd:
                    cur_key = (hwnd, mode, comp, tot)
                    if cur_key != last_applied:
                        flag = MODE_TO_FLAG.get(mode, TBPF_NOPROGRESS)
                        try:
                            if mode in ("normal", "paused", "error"):
                                fn_set_state(ptr, c_void_p(hwnd), flag)
                                fn_set_value(ptr, c_void_p(hwnd), comp, tot)
                            else:
                                fn_set_state(ptr, c_void_p(hwnd), flag)
                            last_applied = cur_key
                        except Exception:
                            pass

                if closing:
                    break

            try:
                fn_release(ptr)
            except Exception:
                pass
        except Exception:
            pass
        finally:
            if com_inited:
                try:
                    ole32.CoUninitialize()
                except Exception:
                    pass


def compute_taskbar_progress(items: list[Any]) -> tuple[str, int, int]:
    """Compute aggregate Windows Taskbar (mode, completed, total) across queue items."""
    downloading = [it for it in items if getattr(it, "status", "") in ("downloading", "queued")]
    if downloading:
        known_tot = 0
        known_done = 0
        all_have_bytes = True
        any_determinate = False
        pct_sum = 0.0

        for it in downloading:
            status = getattr(it, "status", "")
            detail = str(getattr(it, "status_detail", "") or "")
            mode = str(getattr(it, "mode", "") or "")
            pct = float(getattr(it, "progress", 0.0) or 0.0)
            tot = int(getattr(it, "total_bytes", 0) or 0)
            done = int(getattr(it, "downloaded_bytes", 0) or 0)

            is_connecting = (
                status == "queued"
                or mode == "subtitles"
                or (pct <= 0.1 and done == 0 and "Burning subtitle" not in detail)
            )
            if not is_connecting:
                any_determinate = True

            if tot > 0 and done > 0 and "Burning subtitle" not in detail:
                known_tot += tot
                known_done += min(done, tot)
            else:
                all_have_bytes = False
            pct_sum += max(0.0, min(100.0, pct))

        if not any_determinate:
            return ("indeterminate", 0, 1000)

        if all_have_bytes and known_tot > 0:
            ratio = max(0.01, min(1.0, known_done / known_tot))
        else:
            avg_pct = pct_sum / max(1, len(downloading))
            ratio = max(0.01, min(1.0, avg_pct / 100.0))
        return ("normal", int(round(ratio * 1000)), 1000)

    paused = [it for it in items if getattr(it, "status", "") == "paused"]
    if paused:
        tot_sum = 0
        done_sum = 0
        pct_sum = 0.0
        for it in paused:
            tot = int(getattr(it, "total_bytes", 0) or 0)
            done = int(getattr(it, "downloaded_bytes", 0) or 0)
            pct = float(getattr(it, "progress", 0.0) or 0.0)
            if tot > 0:
                tot_sum += tot
                done_sum += min(done, tot)
            pct_sum += max(0.0, min(100.0, pct))
        if tot_sum > 0 and done_sum > 0:
            ratio = max(0.02, min(1.0, done_sum / tot_sum))
        else:
            avg_pct = pct_sum / max(1, len(paused))
            ratio = max(0.02, min(1.0, avg_pct / 100.0)) if avg_pct > 0 else 0.05
        return ("paused", int(round(ratio * 1000)), 1000)

    return ("none", 0, 1000)
