"""Zero-dependency Win32 RegisterHotKey global hotkey listener for Star Inventory."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from typing import Callable, Optional

_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_WIN = 0x0008
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012


def _parse_hotkey(combo: str) -> tuple[int, int]:
    """Parse 'ctrl+f10' / 'ctrl+f12' / 'alt+i' into (win32_mods, vk_code)."""
    parts = [p.strip().lower() for p in str(combo or "").split("+") if p.strip()]
    mods = _MOD_NOREPEAT
    vk = 0
    for p in parts:
        if p in ("ctrl", "control"):
            mods |= _MOD_CONTROL
        elif p == "alt":
            mods |= _MOD_ALT
        elif p == "shift":
            mods |= _MOD_SHIFT
        elif p in ("win", "cmd", "super"):
            mods |= _MOD_WIN
        elif p.startswith("f") and p[1:].isdigit():
            fn = int(p[1:])
            if 1 <= fn <= 24:
                vk = 0x70 + (fn - 1)
        elif len(p) == 1:
            vk = ord(p.upper())
    return mods, vk


class Win32GlobalHotkeys:
    """Runs a dedicated Win32 message thread listening to global hotkeys even over Star Citizen."""

    def __init__(
        self,
        overlay_hotkey: str = "ctrl+f10",
        scan_hotkey: str = "ctrl+f12",
        on_overlay: Optional[Callable[[], None]] = None,
        on_scan: Optional[Callable[[], None]] = None,
    ) -> None:
        self.overlay_hotkey = overlay_hotkey
        self.scan_hotkey = scan_hotkey
        self.on_overlay = on_overlay
        self.on_scan = on_scan
        self._thread: Optional[threading.Thread] = None
        self._tid: int = 0
        self._stop_evt = threading.Event()

    def start(self, overlay_hotkey: Optional[str] = None, scan_hotkey: Optional[str] = None) -> None:
        if overlay_hotkey:
            self.overlay_hotkey = overlay_hotkey
        if scan_hotkey:
            self.scan_hotkey = scan_hotkey
        self.stop()
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._tid, _WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.2)
        self._thread = None
        self._tid = 0

    def _loop(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._tid = int(kernel32.GetCurrentThreadId())

        ov_mods, ov_vk = _parse_hotkey(self.overlay_hotkey)
        sc_mods, sc_vk = _parse_hotkey(self.scan_hotkey)
        reg_ov = bool(ov_vk and user32.RegisterHotKey(None, 1, ov_mods, ov_vk))
        reg_sc = bool(sc_vk and user32.RegisterHotKey(None, 2, sc_mods, sc_vk))

        msg = wintypes.MSG()
        try:
            while not self._stop_evt.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == _WM_HOTKEY:
                    hk_id = int(msg.wParam)
                    if hk_id == 1 and self.on_overlay:
                        threading.Thread(target=self.on_overlay, daemon=True).start()
                    elif hk_id == 2 and self.on_scan:
                        threading.Thread(target=self.on_scan, daemon=True).start()
        finally:
            if reg_ov:
                try:
                    user32.UnregisterHotKey(None, 1)
                except Exception:
                    pass
            if reg_sc:
                try:
                    user32.UnregisterHotKey(None, 2)
                except Exception:
                    pass
