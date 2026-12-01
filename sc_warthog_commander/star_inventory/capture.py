"""High-speed passive screen capture (BetterCam DXGI -> mss -> PIL.ImageGrab fallback)."""

from __future__ import annotations

import ctypes
import time
from collections import deque
from typing import Optional

import numpy as np
from PIL import ImageGrab

from .models import Region


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_cursor_pos() -> tuple[int, int]:
    """Return current global mouse cursor (x, y) in screen coordinates."""
    pt = _POINT()
    try:
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)
    except Exception:
        return 0, 0


def _get_primary_screen_size() -> tuple[int, int]:
    try:
        user32 = ctypes.windll.user32
        w = int(user32.GetSystemMetrics(0))
        h = int(user32.GetSystemMetrics(1))
        if w > 0 and h > 0:
            return w, h
    except Exception:
        pass
    return 1920, 1080


class ScreenCapturer:
    """Passive OS-level screen capturer (100% EAC safe, zero DLL injection)."""

    def __init__(self) -> None:
        self._sct = None
        self._cam = None
        self._screen_left = 0
        self._screen_top = 0
        self._screen_w, self._screen_h = _get_primary_screen_size()
        self.backend_name = "PIL ImageGrab (Win32)"

        try:
            import mss  # type: ignore

            self._sct = mss.mss()
            mon = self._sct.monitors[1]
            self._screen_w = int(mon["width"])
            self._screen_h = int(mon["height"])
            self._screen_left = int(mon["left"])
            self._screen_top = int(mon["top"])
            self.backend_name = "mss"
        except Exception:
            self._sct = None

        try:
            import bettercam  # type: ignore

            self._cam = bettercam.create(output_color="BGR")
            if self._cam is not None:
                self.backend_name = "BetterCam (DXGI)"
        except Exception:
            self._cam = None

        self._frame_times: deque[float] = deque(maxlen=60)
        self.actual_fps: float = 0.0

    @property
    def screen_bounds(self) -> Region:
        return Region(
            left=self._screen_left,
            top=self._screen_top,
            width=self._screen_w,
            height=self._screen_h,
        )

    def clamp_region(self, region: Region) -> Region:
        left = max(self._screen_left, min(region.left, self._screen_left + self._screen_w - 32))
        top = max(self._screen_top, min(region.top, self._screen_top + self._screen_h - 32))
        right = min(self._screen_left + self._screen_w, max(left + 32, region.right))
        bottom = min(self._screen_top + self._screen_h, max(top + 32, region.bottom))
        return Region(left=left, top=top, width=right - left, height=bottom - top)

    def grab_region(self, region: Region) -> Optional[np.ndarray]:
        """Capture a BGR numpy array for the given screen region."""
        clamped = self.clamp_region(region)
        frame: Optional[np.ndarray] = None

        if self._cam is not None:
            try:
                bbox = (
                    clamped.left - self._screen_left,
                    clamped.top - self._screen_top,
                    clamped.right - self._screen_left,
                    clamped.bottom - self._screen_top,
                )
                frame = self._cam.grab(region=bbox)
            except Exception:
                frame = None

        if frame is None and self._sct is not None:
            try:
                raw = np.asarray(self._sct.grab(clamped.to_mss()))
                frame = raw[:, :, :3].copy()  # BGRA -> BGR
            except Exception:
                frame = None

        if frame is None:
            try:
                img = ImageGrab.grab(bbox=clamped.to_bbox(), all_screens=True)
                rgb = np.asarray(img.convert("RGB"))
                frame = rgb[:, :, ::-1].copy()  # RGB -> BGR
            except Exception:
                frame = None

        if frame is not None:
            now = time.perf_counter()
            self._frame_times.append(now)
            if len(self._frame_times) >= 2:
                elapsed = self._frame_times[-1] - self._frame_times[0]
                if elapsed > 0:
                    self.actual_fps = (len(self._frame_times) - 1) / elapsed

        return frame

    def close(self) -> None:
        if self._cam is not None:
            try:
                self._cam.release()
            except Exception:
                pass
            self._cam = None
        if self._sct is not None:
            try:
                self._sct.close()
            except Exception:
                pass
            self._sct = None
