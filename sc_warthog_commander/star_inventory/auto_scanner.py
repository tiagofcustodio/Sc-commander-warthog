"""Automated Freight Manager sweep worker (pure threading, zero PySide6):
Detects Elevator & Warehouse, verifies W/A/S/D terminal centering, hovers each item card,
saves cropped icon PNG + OCR tooltip metadata, and scrolls down automatically until the bottom.
"""

from __future__ import annotations

import ctypes
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image

from .capture import ScreenCapturer
from .card_memory import AlignmentStatus, CardMemory, _bgr_to_gray, _resize_gray, check_computer_centered
from .models import DetectedBox, InventoryItem, PanelRegions, Region, ZoneType
from .ocr_engine import InventoryAnalyzer
from .panel_detector import _read_tile_quantity, detect_freight_panels, detect_grid_tiles

_MOUSEEVENTF_WHEEL = 0x0800
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _move_mouse(x: int, y: int) -> None:
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


def _scroll_down(clicks: int = 4) -> None:
    ctypes.windll.user32.mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, -120 * clicks, 0)


def _safe_filename(name: str) -> str:
    cleaned = _SAFE_FILENAME_RE.sub("_", name.strip().lower()).strip("_")
    return cleaned[:60] or "item"


def _save_bgr_png(bgr: np.ndarray, path: Path) -> None:
    rgb = bgr[:, :, ::-1]
    Image.fromarray(rgb).save(str(path), format="PNG")


class AutoSweepWorker(threading.Thread):
    """Background worker that sweeps Elevator & Warehouse item grids in Star Citizen."""

    def __init__(
        self,
        capturer: ScreenCapturer,
        analyzer: InventoryAnalyzer,
        images_dir: Path,
        memory_writable_dir: Path,
        hover_box_w: int = 560,
        hover_box_h: int = 300,
        on_panels: Optional[Callable[[PanelRegions], None]] = None,
        on_alignment: Optional[Callable[[AlignmentStatus], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        on_item: Optional[Callable[[InventoryItem, DetectedBox], None]] = None,
        on_finished: Optional[Callable[[int], None]] = None,
    ) -> None:
        super().__init__(daemon=True)
        self.capturer = capturer
        self.analyzer = analyzer
        self.images_dir = Path(images_dir)
        self.card_memory = CardMemory(writable_dir=memory_writable_dir)
        self.hover_box_w = max(480, int(hover_box_w))
        self.hover_box_h = max(280, int(hover_box_h))
        self.on_panels = on_panels
        self.on_alignment = on_alignment
        self.on_status = on_status
        self.on_item = on_item
        self.on_finished = on_finished
        self._stop_evt = threading.Event()
        self._total_scanned = 0

    def request_stop(self) -> None:
        self._stop_evt.set()

    def _emit_status(self, msg: str) -> None:
        if self.on_status:
            try:
                self.on_status(msg)
            except Exception:
                pass

    def _sleep_interruptible(self, ms: int) -> bool:
        return not self._stop_evt.wait(timeout=max(0.01, ms / 1000.0))

    def run(self) -> None:
        self._total_scanned = 0
        bounds = self.capturer.screen_bounds
        self._emit_status("A verificar alinhamento do terminal Freight Manager (W / A / S / D)...")

        panels = PanelRegions()
        while not self._stop_evt.is_set():
            full_screen = self.capturer.grab_region(bounds)
            if full_screen is None:
                if not self._sleep_interruptible(250):
                    break
                continue

            panels = detect_freight_panels(full_screen, bounds, self.analyzer)
            if self.on_panels:
                try:
                    self.on_panels(panels)
                except Exception:
                    pass

            align = check_computer_centered(panels, bounds)
            if self.on_alignment:
                try:
                    self.on_alignment(align)
                except Exception:
                    pass
            self._emit_status(align.guidance)

            if align.is_centered:
                break

            if not self._sleep_interruptible(350):
                break

        if self._stop_evt.is_set():
            if self.on_finished:
                self.on_finished(self._total_scanned)
            return

        self.images_dir.mkdir(parents=True, exist_ok=True)
        for zone, region in (("ELEVATOR", panels.elevator), ("WAREHOUSE", panels.warehouse)):
            if self._stop_evt.is_set():
                break
            if region is not None:
                self._sweep_panel(zone, region, bounds)

        if self.on_finished:
            try:
                self.on_finished(self._total_scanned)
            except Exception:
                pass

    def _sweep_panel(self, zone: ZoneType, region: Region, bounds: Region) -> None:
        prev_page_sigs: list[tuple[int, int, int, np.ndarray]] = []
        max_scroll_pages = 80

        for page in range(max_scroll_pages):
            if self._stop_evt.is_set():
                return

            self._emit_status(f"A varrer {zone} (página {page + 1} • {self._total_scanned} itens)...")
            panel_bgr = self.capturer.grab_region(region)
            if panel_bgr is None:
                return

            tiles = detect_grid_tiles(panel_bgr, zone, analyzer=None, memory=self.card_memory)
            if not tiles:
                if page == 0:
                    self._emit_status(f"{zone}: nenhum item detetado.")
                return

            curr_page_sigs: list[tuple[int, int, int, np.ndarray]] = []
            used_prev: set[int] = set()
            new_items_on_page = 0
            readable_tooltips_on_page = 0
            pending_page_items: list[tuple[InventoryItem, DetectedBox, np.ndarray, str]] = []

            for idx, tile in enumerate(tiles):
                if self._stop_evt.is_set():
                    return

                tile_crop = panel_bgr[tile.y : tile.y + tile.h, tile.x : tile.x + tile.w]
                if tile_crop.size == 0:
                    continue
                icon_sig = _resize_gray(_bgr_to_gray(tile_crop), (20, 20))
                curr_page_sigs.append((tile.x, tile.y, tile.w, icon_sig))

                matched_prev_idx = None
                for p_idx, (px, py, pw, psig) in enumerate(prev_page_sigs):
                    if p_idx in used_prev:
                        continue
                    diff_val = float(np.mean(np.abs(icon_sig.astype(np.float32) - psig.astype(np.float32))))
                    if tile.y < py - 10 and abs(tile.x - px) < max(16, int(pw * 0.35)) and diff_val < 9.0:
                        matched_prev_idx = p_idx
                        break

                if matched_prev_idx is not None:
                    used_prev.add(matched_prev_idx)
                    continue

                tile.quantity_hint = _read_tile_quantity(tile_crop, self.analyzer)

                sx = region.left + tile.x + tile.w // 2
                sy = region.top + tile.y + tile.h // 2
                _move_mouse(sx, sy)

                if not self._sleep_interruptible(260):
                    return

                tip_region = self.capturer.clamp_region(
                    Region(
                        left=sx - self.hover_box_w // 2,
                        top=sy - self.hover_box_h // 2,
                        width=self.hover_box_w,
                        height=self.hover_box_h,
                    )
                )
                scan_res = None
                for attempt in range(2):
                    tip_bgr = self.capturer.grab_region(tip_region)
                    if tip_bgr is not None:
                        scan_res = self.analyzer.analyze_hover_tooltip(tip_bgr, (0, 0))
                        if scan_res.items:
                            break
                    if attempt == 0 and not self._sleep_interruptible(140):
                        return

                if scan_res is not None and scan_res.items:
                    readable_tooltips_on_page += 1
                    item = scan_res.items[0]
                    item.zone = zone
                    item.source = "auto_sweep"
                    if tile.quantity_hint > 1 and item.quantity <= 1:
                        item.quantity = tile.quantity_hint
                else:
                    item = InventoryItem(
                        name=f"Item_{zone}_{page + 1}_{idx + 1}",
                        quantity=tile.quantity_hint,
                        zone=zone,
                        confidence=0.5,
                        source="auto_sweep",
                        details=["Tooltip não legível — guardada imagem do ícone"],
                    )

                new_items_on_page += 1
                box = DetectedBox(
                    x=region.left + tile.x - bounds.left,
                    y=region.top + tile.y - bounds.top,
                    w=tile.w,
                    h=tile.h,
                    label=f"{item.name} (x{item.quantity})",
                    confidence=item.confidence,
                    source="auto_sweep",
                    zone=zone,
                )
                pending_page_items.append((item, box, tile_crop, _safe_filename(item.name)))

            if zone == "ELEVATOR" and page == 0 and readable_tooltips_on_page == 0:
                self._emit_status("ELEVATOR vazio — a passar para o WAREHOUSE...")
                return

            for item, box, tile_crop, safe_name in pending_page_items:
                self._total_scanned += 1
                img_filename = f"{zone.lower()}_{self._total_scanned:03d}_{safe_name}.png"
                img_path = self.images_dir / img_filename
                try:
                    _save_bgr_png(tile_crop, img_path)
                    item.image_path = str(img_path)
                except Exception:
                    pass
                if self.on_item:
                    try:
                        self.on_item(item, box)
                    except Exception:
                        pass

            if page > 0 and new_items_on_page == 0:
                return

            prev_page_sigs = curr_page_sigs

            before_thumb = _resize_gray(_bgr_to_gray(panel_bgr), (64, 64)).astype(np.float32)
            _move_mouse(region.left + region.width // 2, region.top + region.height // 2)
            _scroll_down(clicks=4)

            if not self._sleep_interruptible(380):
                return

            after_bgr = self.capturer.grab_region(region)
            if after_bgr is None:
                return
            after_thumb = _resize_gray(_bgr_to_gray(after_bgr), (64, 64)).astype(np.float32)
            if float(np.mean(np.abs(before_thumb - after_thumb))) < 3.5:
                return
