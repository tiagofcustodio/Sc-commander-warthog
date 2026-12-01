"""Automatic detection of Star Citizen Freight Manager panels (Elevator & Warehouse) and item tiles."""

from __future__ import annotations

import re
from typing import Optional

import numpy as np
from PIL import Image

from .card_memory import CardMemory, _bgr_to_gray, sort_tiles_row_major
from .models import PanelRegions, Region, TileBox, ZoneType
from .ocr_engine import InventoryAnalyzer, _upscale_bgr

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None

_QTY_BADGE_RE = re.compile(r"[x×]\s*(\d+)", re.IGNORECASE)


def _resize_bgr(img: np.ndarray, w: int, h: int) -> np.ndarray:
    if cv2 is not None:
        return cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
    rgb = img[:, :, ::-1]
    out = np.asarray(Image.fromarray(rgb).resize((w, h), Image.Resampling.BILINEAR))
    return out[:, :, ::-1].copy()


def detect_freight_panels(
    screen_bgr: np.ndarray,
    screen_bounds: Region,
    analyzer: InventoryAnalyzer,
) -> PanelRegions:
    """Locate the yellow [ELEVATOR] and green [WAREHOUSE] item grid regions automatically."""
    sh, sw = screen_bgr.shape[:2]
    scale = 1.0
    if sw > 1600:
        scale = 1600.0 / sw
        resized = _resize_bgr(screen_bgr, 1600, max(1, int(sh * scale)))
    else:
        resized = screen_bgr

    ocr_hits = analyzer._run_ocr(resized)

    elev_hdr = None
    ware_hdr = None
    move_to_ware = None
    move_to_elev = None
    clear_filters = None

    for (rx, ry, rw, rh), text, _ in ocr_hits:
        x = int(rx / scale)
        y = int(ry / scale)
        w = int(rw / scale)
        h = int(rh / scale)
        norm = text.strip().lower().replace(" ", "")

        if "movetowarehouse" in norm:
            move_to_ware = (x, y, w, h)
        elif "movetoelevator" in norm:
            move_to_elev = (x, y, w, h)
        elif "clearfilters" in norm:
            clear_filters = (x, y, w, h)
        elif "elevator" in norm and "move" not in norm:
            if elev_hdr is None or y < elev_hdr[1]:
                elev_hdr = (x, y, w, h)
        elif "warehouse" in norm and "move" not in norm:
            if ware_hdr is None or y < ware_hdr[1]:
                ware_hdr = (x, y, w, h)

    if elev_hdr is None and ware_hdr is None:
        return PanelRegions()

    if elev_hdr and ware_hdr:
        split_x = int((elev_hdr[0] + elev_hdr[2] + ware_hdr[0]) / 2)
    elif elev_hdr:
        split_x = elev_hdr[0] + elev_hdr[2] + int(sw * 0.03)
    else:
        split_x = ware_hdr[0] - int(sw * 0.03)

    panel_w_est = max(int(sw * 0.36), min(int(sw * 0.45), split_x - int(sw * 0.05)))
    left_edge = max(0, split_x - panel_w_est)
    right_edge = min(sw, split_x + panel_w_est)

    hdr_y = ware_hdr[1] if ware_hdr else elev_hdr[1]
    hdr_h = ware_hdr[3] if ware_hdr else elev_hdr[3]

    elev_top = hdr_y + int(hdr_h * 3.8)
    if clear_filters is not None:
        ware_top = clear_filters[1] + clear_filters[3] + int(hdr_h * 0.5)
    else:
        ware_top = hdr_y + int(hdr_h * 4.5)

    bottom_candidates = [b[1] for b in (move_to_ware, move_to_elev) if b is not None]
    if bottom_candidates:
        grid_bottom = min(bottom_candidates) - int(hdr_h * 0.6)
    else:
        grid_bottom = min(sh - 20, hdr_y + int(sh * 0.65))

    elevator_region = Region(
        left=screen_bounds.left + left_edge,
        top=screen_bounds.top + elev_top,
        width=max(120, split_x - left_edge - 8),
        height=max(120, grid_bottom - elev_top),
    )
    warehouse_region = Region(
        left=screen_bounds.left + split_x + 8,
        top=screen_bounds.top + ware_top,
        width=max(120, right_edge - (split_x + 8)),
        height=max(120, grid_bottom - ware_top),
    )
    return PanelRegions(elevator=elevator_region, warehouse=warehouse_region)


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax1 + aw, bx1 + bw), min(ay1 + ah, by1 + bh)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _read_tile_quantity(tile_bgr: np.ndarray, analyzer: InventoryAnalyzer) -> int:
    th, tw = tile_bgr.shape[:2]
    badge = tile_bgr[0 : max(18, int(th * 0.28)), int(tw * 0.50) : tw]
    if badge.size == 0:
        return 1
    up = _upscale_bgr(badge, 2.0)
    hits = analyzer._run_ocr(up)
    for _, text, _ in hits:
        m = _QTY_BADGE_RE.search(text)
        if m:
            try:
                return max(1, int(m.group(1)))
            except ValueError:
                pass
    return 1


def detect_grid_tiles(
    panel_bgr: np.ndarray,
    zone: ZoneType,
    analyzer: Optional[InventoryAnalyzer] = None,
    memory: Optional[CardMemory] = None,
) -> list[TileBox]:
    """Detect occupied item tiles (1x1 squares & 2x1 rectangles) inside an Elevator or Warehouse grid."""
    ph, pw = panel_bgr.shape[:2]
    if ph < 80 or pw < 80:
        return []

    if memory is not None:
        mem_tiles = memory.detect_cards(panel_bgr, zone)
        if mem_tiles:
            if analyzer is not None:
                for tile in mem_tiles:
                    crop = panel_bgr[tile.y : tile.y + tile.h, tile.x : tile.x + tile.w]
                    tile.quantity_hint = _read_tile_quantity(crop, analyzer)
            memory.save()
            return mem_tiles

    gray = _bgr_to_gray(panel_bgr)
    unique: list[tuple[int, int, int, int]] = []

    if cv2 is not None:
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 15, -4)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=1)
        contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        min_w, max_w = int(pw * 0.16), int(pw * 0.30)
        min_h, max_h = int(pw * 0.16), int(pw * 0.32)
        candidates = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if min_w <= w <= max_w and min_h <= h <= max_h and (0.75 <= (w / float(h)) <= 1.35):
                candidates.append((x, y, w, h))
        candidates.sort(key=lambda r: r[2] * r[3], reverse=True)
        for rect in candidates:
            if not any(_iou(rect, kept) > 0.30 for kept in unique):
                unique.append(rect)

    # Fallback 4-column Star Citizen Freight Manager grid
    usable_w = int(pw * 0.94)
    if len(unique) < 2:
        cell_w = max(40, usable_w // 4)
        cell_h = cell_w
        unique = []
        y = 4
        while y + int(cell_h * 0.75) <= ph:
            for col in range(4):
                x = 4 + col * cell_w
                w = min(cell_w - 6, usable_w - x)
                h = min(cell_h - 6, ph - y)
                if w >= 36 and h >= 36:
                    unique.append((x, y, w, h))
            y += cell_h

    avg_h = sum(r[3] for r in unique) / max(1, len(unique))
    row_tol = max(20, int(avg_h * 0.5))

    tiles: list[TileBox] = []
    for x, y, w, h in unique:
        pad_x = max(6, int(w * 0.20))
        pad_y = max(6, int(h * 0.22))
        interior = gray[y + pad_y : y + h - pad_y, x + pad_x : x + w - pad_x]
        if interior.size == 0 or float(np.std(interior)) < 12.0:
            continue
        qty = 1
        if analyzer is not None:
            tile_crop = panel_bgr[y : y + h, x : x + w]
            qty = _read_tile_quantity(tile_crop, analyzer)
        tiles.append(TileBox(x=x, y=y, w=w, h=h, zone=zone, quantity_hint=qty))

    return sort_tiles_row_major(tiles, row_tol)
