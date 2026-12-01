"""Card memory (1x1 squares & 2x1 rectangles) and computer centering alignment checker.
Works with OpenCV (cv2) when available OR pure NumPy + Pillow inside the compact frozen .exe!
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from .models import PanelRegions, Region, TileBox, ZoneType

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None


def _default_bundled_memory_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        p = Path(sys._MEIPASS) / "star_inventory_assets" / "memory"
        if p.exists():
            return p
    return Path(__file__).resolve().parent / "assets" / "memory"


def _bgr_to_gray(bgr: np.ndarray) -> np.ndarray:
    if bgr.ndim == 2:
        return bgr
    if cv2 is not None:
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    # Standard BT.601 BGR -> Gray
    return np.clip(
        0.114 * bgr[:, :, 0] + 0.587 * bgr[:, :, 1] + 0.299 * bgr[:, :, 2],
        0,
        255,
    ).astype(np.uint8)


def _resize_gray(gray: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    w, h = int(size[0]), int(size[1])
    if cv2 is not None:
        return cv2.resize(gray, (w, h), interpolation=cv2.INTER_AREA)
    return np.asarray(Image.fromarray(gray).resize((w, h), Image.Resampling.BILINEAR))


def _match_template_ncc(gray: np.ndarray, tmpl: np.ndarray) -> np.ndarray:
    """Normalized cross-correlation template matching (cv2 fast path or FFT/strided NumPy)."""
    if cv2 is not None:
        return cv2.matchTemplate(gray, tmpl, cv2.TM_CCOEFF_NORMED)

    g = gray.astype(np.float32)
    t = tmpl.astype(np.float32)
    th, tw = t.shape
    gh, gw = g.shape
    if th > gh or tw > gw:
        return np.zeros((1, 1), dtype=np.float32)

    t_zero = t - float(np.mean(t))
    t_norm = float(np.sqrt(np.sum(t_zero * t_zero))) + 1e-6
    oh, ow = gh - th + 1, gw - tw + 1

    # Fast FFT cross-correlation + integral image local energy
    fh = 1 << (gh + th - 1).bit_length()
    fw = 1 << (gw + tw - 1).bit_length()
    fg = np.fft.rfft2(g, s=(fh, fw))
    ft = np.fft.rfft2(t_zero[::-1, ::-1], s=(fh, fw))
    corr = np.fft.irfft2(fg * ft, s=(fh, fw))[th - 1 : th - 1 + oh, tw - 1 : tw - 1 + ow]

    # Local mean & variance via summed-area tables
    integ = np.pad(g, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)
    integ2 = np.pad(g * g, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)
    area = float(th * tw)
    s1 = integ[th:, tw:] - integ[:-th, tw:] - integ[th:, :-tw] + integ[:-th, :-tw]
    s2 = integ2[th:, tw:] - integ2[:-th, tw:] - integ2[th:, :-tw] + integ2[:-th, :-tw]
    var = np.maximum(1e-3, s2 - (s1 * s1) / area)
    return (corr / (np.sqrt(var) * t_norm)).astype(np.float32)


def sort_tiles_row_major(tiles: list[TileBox], row_tol: int) -> list[TileBox]:
    if not tiles:
        return []
    by_y = sorted(tiles, key=lambda t: t.y)
    rows: list[list[TileBox]] = []
    for tile in by_y:
        if not rows or abs(tile.y - rows[-1][0].y) > row_tol:
            rows.append([tile])
        else:
            rows[-1].append(tile)
    ordered: list[TileBox] = []
    for row in rows:
        row.sort(key=lambda t: t.x)
        ordered.extend(row)
    return ordered


@dataclass
class AlignmentStatus:
    """Result of checking whether the Freight Manager computer is centered on screen."""

    is_centered: bool
    guidance: str
    suggested_keys: list[str]
    offset_x_ratio: float = 0.0
    width_ratio: float = 0.0

    def to_dict(self) -> dict:
        return {
            "is_centered": self.is_centered,
            "guidance": self.guidance,
            "suggested_keys": list(self.suggested_keys),
            "offset_x_ratio": round(self.offset_x_ratio, 3),
            "width_ratio": round(self.width_ratio, 3),
        }


def check_computer_centered(panels: PanelRegions, screen_bounds: Region) -> AlignmentStatus:
    """Verify that the Freight Manager terminal is centered before starting the sweep."""
    if panels.elevator is None or panels.warehouse is None:
        return AlignmentStatus(
            is_centered=False,
            guidance="Computador não detetado. Posicione-se em frente ao Freight Manager (W/A/S/D).",
            suggested_keys=["W", "A", "S", "D"],
        )

    el = panels.elevator
    wh = panels.warehouse
    combined_left = min(el.left, wh.left)
    combined_right = max(el.right, wh.right)
    combined_w = combined_right - combined_left
    terminal_center_x = (combined_left + combined_right) / 2.0

    screen_center_x = screen_bounds.left + screen_bounds.width / 2.0
    offset_x_ratio = (terminal_center_x - screen_center_x) / float(max(1, screen_bounds.width))
    width_ratio = combined_w / float(max(1, screen_bounds.width))

    keys: list[str] = []
    hints: list[str] = []

    if offset_x_ratio < -0.07:
        keys.append("A")
        hints.append("A (esquerda)")
    elif offset_x_ratio > 0.07:
        keys.append("D")
        hints.append("D (direita)")

    if width_ratio < 0.55:
        keys.append("W")
        hints.append("W (aproximar)")
    elif width_ratio > 0.96:
        keys.append("S")
        hints.append("S (afastar)")

    if keys:
        return AlignmentStatus(
            is_centered=False,
            guidance=f"Centre o computador antes do varrimento — Use: {' + '.join(hints)}",
            suggested_keys=keys,
            offset_x_ratio=offset_x_ratio,
            width_ratio=width_ratio,
        )

    return AlignmentStatus(
        is_centered=True,
        guidance="Computador centrado! A iniciar varrimento...",
        suggested_keys=[],
        offset_x_ratio=offset_x_ratio,
        width_ratio=width_ratio,
    )


class CardMemory:
    """Persistent visual memory of Star Citizen 1x1 square and 2x1 rectangle item cards."""

    def __init__(self, memory_dir: Optional[Path] = None, writable_dir: Optional[Path] = None) -> None:
        bundled = _default_bundled_memory_dir()
        self.memory_dir = Path(memory_dir) if memory_dir else bundled
        self.writable_dir = Path(writable_dir) if writable_dir else self.memory_dir
        self.memory_path = self.writable_dir / "card_memory.json"
        self.badge_path = self.memory_dir / "info_badge.png"

        self.square_aspect: float = 1.063
        self.rect_aspect: float = 1.970
        self.samples_learned: int = 2
        self.info_badge_tmpl: Optional[np.ndarray] = None
        self._load(bundled)

    def _load(self, bundled: Path) -> None:
        for cand in (self.memory_path, bundled / "card_memory.json"):
            if cand.exists():
                try:
                    data = json.loads(cand.read_text(encoding="utf-8"))
                    self.square_aspect = float(data.get("square_aspect_ratio", 1.063))
                    self.rect_aspect = float(data.get("rectangle_aspect_ratio", 1.970))
                    self.samples_learned = int(data.get("samples_learned", 2))
                    break
                except Exception:
                    pass
        for bp in (self.badge_path, bundled / "info_badge.png"):
            if bp.exists():
                try:
                    self.info_badge_tmpl = np.asarray(Image.open(bp).convert("L"))
                    break
                except Exception:
                    pass

    def save(self) -> None:
        try:
            self.writable_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "square_aspect_ratio": round(self.square_aspect, 3),
                "rectangle_aspect_ratio": round(self.rect_aspect, 3),
                "samples_learned": self.samples_learned,
            }
            self.memory_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception:
            pass

    def learn_card(self, w: int, h: int) -> None:
        if h <= 0 or w <= 0:
            return
        aspect = w / float(h)
        alpha = 0.1
        if 0.85 <= aspect <= 1.28:
            self.square_aspect = (1 - alpha) * self.square_aspect + alpha * aspect
            self.samples_learned += 1
        elif 1.65 <= aspect <= 2.35:
            self.rect_aspect = (1 - alpha) * self.rect_aspect + alpha * aspect
            self.samples_learned += 1

    def detect_info_badges(self, panel_bgr: np.ndarray, unit_w: int) -> list[tuple[int, int, int, int]]:
        if self.info_badge_tmpl is None:
            return []
        gray = _bgr_to_gray(panel_bgr)
        target_bw = max(10, int(unit_w * 0.13))
        th, tw = self.info_badge_tmpl.shape[:2]
        base_scale = target_bw / float(max(1, tw))

        hits: list[tuple[int, int, int, int, float]] = []
        for mult in (0.85, 1.0, 1.15):
            s = base_scale * mult
            rw = max(8, int(tw * s))
            rh = max(8, int(th * s))
            if rh >= gray.shape[0] or rw >= gray.shape[1]:
                continue
            resized = _resize_gray(self.info_badge_tmpl, (rw, rh))
            res = _match_template_ncc(gray, resized)
            ys, xs = np.where(res >= 0.68)
            for y, x in zip(ys, xs):
                hits.append((int(x), int(y), rw, rh, float(res[y, x])))

        hits.sort(key=lambda h: h[4], reverse=True)
        kept: list[tuple[int, int, int, int, float]] = []
        for x, y, w, h, score in hits:
            if any(abs(x - kx) < max(14, w) and abs(y - ky) < max(14, h) for kx, ky, _, _, _ in kept):
                continue
            kept.append((x, y, w, h, score))
        return [(x, y, w, h) for x, y, w, h, _ in kept]

    def detect_qty_pills(self, panel_bgr: np.ndarray, unit_w: int) -> list[tuple[int, int, int, int]]:
        """Find bright mint-cyan x1/x2/x500 quantity pills."""
        min_pw = max(12, int(unit_w * 0.11))
        max_pw = max(24, int(unit_w * 0.30))
        min_ph = max(8, int(unit_w * 0.06))
        max_ph = max(18, int(unit_w * 0.20))

        if cv2 is not None:
            hsv = cv2.cvtColor(panel_bgr, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, (65, 20, 145), (110, 170, 255))
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            pills: list[tuple[int, int, int, int]] = []
            for cnt in contours:
                x, y, w, h = cv2.boundingRect(cnt)
                if min_pw <= w <= max_pw and min_ph <= h <= max_ph:
                    pills.append((x, y, w, h))
            return pills

        # Pure NumPy cyan/mint pill detection fallback
        b = panel_bgr[:, :, 0].astype(np.int16)
        g = panel_bgr[:, :, 1].astype(np.int16)
        r = panel_bgr[:, :, 2].astype(np.int16)
        mask = (g >= 145) & (b >= 135) & ((g - r) >= 18)
        ys, xs = np.where(mask)
        if ys.size < 20:
            return []
        # Fast coarse clustering on 4px grid
        pills = []
        visited = np.zeros(mask.shape, dtype=bool)
        for y, x in zip(ys[::4], xs[::4]):
            if visited[y, x]:
                continue
            y1, y2 = max(0, y - max_ph), min(mask.shape[0], y + max_ph)
            x1, x2 = max(0, x - max_pw), min(mask.shape[1], x + max_pw)
            sub = mask[y1:y2, x1:x2]
            sy, sx = np.where(sub)
            if sy.size < 16:
                continue
            bx1, bx2 = int(x1 + sx.min()), int(x1 + sx.max())
            by1, by2 = int(y1 + sy.min()), int(y1 + sy.max())
            bw, bh = bx2 - bx1, by2 - by1
            visited[by1:by2 + 1, bx1:bx2 + 1] = True
            if min_pw <= bw <= max_pw and min_ph <= bh <= max_ph:
                pills.append((bx1, by1, bw, bh))
        return pills

    def detect_cards(self, panel_bgr: np.ndarray, zone: ZoneType) -> list[TileBox]:
        ph, pw = panel_bgr.shape[:2]
        if ph < 80 or pw < 80:
            return []

        usable_w = int(pw * 0.94)
        unit_w = max(40, usable_w // 4)
        unit_h = max(36, int(unit_w / self.square_aspect))

        badges = self.detect_info_badges(panel_bgr, unit_w)
        pills = self.detect_qty_pills(panel_bgr, unit_w)
        if not badges:
            return []

        gray = _bgr_to_gray(panel_bgr)
        tiles: list[TileBox] = []
        for bx, by, bw, bh in badges:
            if any(
                t.x <= bx <= t.x + t.w - 8 and t.y <= by <= t.y + t.h - 8
                for t in tiles
            ):
                continue

            card_x = max(0, bx - max(4, int(bw * 0.45)))
            card_y = max(0, by - max(4, int(bh * 0.45)))

            same_row_pills = [
                p for p in pills
                if abs(p[1] - by) < max(16, int(bh * 1.2)) and p[0] > bx + int(unit_w * 0.45)
            ]
            same_row_pills.sort(key=lambda p: p[0])

            if same_row_pills:
                px, _, ppw, _ = same_row_pills[0]
                span = (px + ppw + max(4, int(bw * 0.4))) - card_x
                if span > unit_w * 1.45:
                    cols = min(4, max(2, round(span / float(unit_w))))
                    card_w = min(usable_w - card_x, int(cols * unit_w) - 4)
                else:
                    card_w = min(usable_w - card_x, unit_w - 4)
            else:
                card_w = min(usable_w - card_x, unit_w - 4)

            card_h = min(ph - card_y, unit_h - 4)
            if card_w >= 32 and card_h >= 32:
                pad_x = max(4, int(card_w * 0.14))
                pad_y = max(4, int(card_h * 0.16))
                interior = gray[card_y + pad_y : card_y + card_h - pad_y, card_x + pad_x : card_x + card_w - pad_x]
                if interior.size == 0 or float(np.std(interior)) < 10.0:
                    continue
                tiles.append(TileBox(x=card_x, y=card_y, w=card_w, h=card_h, zone=zone))
                self.learn_card(card_w, card_h)

        row_tol = max(18, int(unit_h * 0.45))
        return sort_tiles_row_major(tiles, row_tol)
