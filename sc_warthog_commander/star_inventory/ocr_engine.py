"""Multi-backend OCR engine (RapidOCR GPU/CPU -> Windows Native WinRT OCR) + Star Citizen tooltip parser.
Zero PySide6 dependency; Windows Native WinRT OCR runs in ~4ms/frame with 0 MB extra footprint in the .exe!
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from .card_memory import _bgr_to_gray, _match_template_ncc
from .models import DetectedBox, InventoryItem, ScanResult

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None

_UI_CHROME_WORDS = {
    "personal inventory", "personal / backpack", "personal/backpack", "personal",
    "external / all", "external/all", "external", "looting view", "equipment",
    "weapons loadout", "magazine", "magazines", "throwables", "backpack",
    "clear filters", "clear filter", "freight elevator", "elevator platform",
    "location", "local", "vehicle", "storage", "capacity", "search", "filter",
    "sort", "all", "armor", "weapons", "attachments", "utilities", "consumables",
    "commodities", "flair", "other", "transfer", "move all", "drop", "equip",
    "close", "scu", "warehouse", "elevator",
}
_UI_CHROME_NOSPACE = {w.replace(" ", "") for w in _UI_CHROME_WORDS}

# Suporta AMBOS os estilos do Star Citizen: "x 10" / "x1" (HUD Rápido) e "10x" / "3x" (Inventário Completo)!
_QTY_PATTERN = re.compile(r"^(?:[x×]\s*(\d+)|(\d+)\s*[x×])$", re.IGNORECASE)
_INLINE_QTY_PATTERN = re.compile(r"(?:\b[x×]\s*(\d+)\b|\b(\d+)\s*[x×]\b)", re.IGNORECASE)
_REGISTERED_RE = re.compile(
    r"[\(\[]?[rfi]?[\)\]]?\s*reg[il1j]?stered\s*[tvl][o0]\s*(?:\S{1,3}\s+)?[yvfpkmb]?[o0u]+\b",
    re.IGNORECASE,
)
_MOVE_BTN_RE = re.compile(r"\bmove\s*t[o0]\s*(?:el\w*|ware\w*)\b", re.IGNORECASE)
_RATIO_RE = re.compile(r"^\d+[kKmM]?\s*/\s*\d+[kKmM]?(?:\s*scu)?$", re.IGNORECASE)
_PCT_RE = re.compile(r"^\d+\s*%$")
_SERIAL_CODE_RE = re.compile(r"^\d{3}\s*\d{3}\s*//\s*\d{3}$")


def _extract_qty_from_match(m: re.Match) -> int:
    val = m.group(1) or m.group(2)
    return max(1, int(val)) if val else 1


def detect_zone_from_raw_texts(raw_texts: list[str]) -> str:
    """Identifica a zona do Star Citizen (EQUIPPED / BACKPACK / EXTERNAL / WAREHOUSE / ELEVATOR) a partir dos cabeçalhos visíveis."""
    joined = " | ".join(str(t or "").lower() for t in raw_texts)
    if "external" in joined:
        return "EXTERNAL"
    if "freight elevator" in joined or ("elevator" in joined and "move" not in joined):
        return "ELEVATOR"
    if "warehouse" in joined and "move" not in joined:
        return "WAREHOUSE"
    if any(k in joined for k in ("weapons loadout", "equipment", "armor", "magazine", "consumables", "throwables")):
        return "EQUIPPED"
    if "backpack" in joined or "personal" in joined:
        return "BACKPACK"
    return ""

_WINRT_OCR_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    if ($langs.Count -gt 0) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0])
    }
}
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::WriteLine("READY")
[Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line -eq 'EXIT') { break }
    try {
        $fs = [System.IO.File]::OpenRead($line)
        $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $items = @()
        foreach ($ln in $res.Lines) {
            if ($ln.Words.Count -eq 0) { continue }
            $x1 = 999999; $y1 = 999999; $x2 = 0; $y2 = 0
            foreach ($w in $ln.Words) {
                $r = $w.BoundingRect
                if ($r.X -lt $x1) { $x1 = [int]$r.X }
                if ($r.Y -lt $y1) { $y1 = [int]$r.Y }
                $rx2 = [int]($r.X + $r.Width)
                $ry2 = [int]($r.Y + $r.Height)
                if ($rx2 -gt $x2) { $x2 = $rx2 }
                if ($ry2 -gt $y2) { $y2 = $ry2 }
            }
            $items += ,@($x1, $y1, [Math]::Max(1, $x2 - $x1), [Math]::Max(1, $y2 - $y1), $ln.Text)
        }
        $stream.Dispose()
        $fs.Dispose()
        $json = ConvertTo-Json -InputObject $items -Compress -Depth 4
        [Console]::WriteLine($json)
    } catch {
        [Console]::WriteLine("[]")
    }
    [Console]::Out.Flush()
}
"""


def _clean_item_name(name: str) -> str:
    cleaned = _REGISTERED_RE.sub("", name)
    cleaned = _MOVE_BTN_RE.sub("", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip(" -|")


def _is_ui_chrome(text: str) -> bool:
    cleaned = text.strip().lower()
    if len(cleaned) <= 2:
        return True
    if cleaned in _UI_CHROME_WORDS or cleaned.replace(" ", "") in _UI_CHROME_NOSPACE:
        return True
    if _MOVE_BTN_RE.search(cleaned):
        return True
    if _RATIO_RE.match(cleaned) or _PCT_RE.match(cleaned) or _SERIAL_CODE_RE.match(cleaned):
        return True
    if _QTY_PATTERN.match(cleaned):
        return True
    if cleaned.replace(".", "").replace("%", "").replace(" ", "").isdigit():
        return True
    return False


class _WinRTOcrBridge:
    """Persistent Windows 10/11 Native OCR subprocess (~4ms/frame after warm-up, 0 extra DLLs)."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._tmp_img = os.path.join(tempfile.gettempdir(), f"sc_cmd_ocr_{os.getpid()}.png")
        self._ready = False

    def _ensure_started(self) -> bool:
        if self._proc is not None and self._proc.poll() is None and self._ready:
            return True
        self.close()
        try:
            ps_bin = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
            if not os.path.exists(ps_bin):
                ps_bin = "powershell.exe"
            self._proc = subprocess.Popen(
                [ps_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _WINRT_OCR_PS],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            line = self._proc.stdout.readline().strip() if self._proc.stdout else ""
            self._ready = (line == "READY")
            return self._ready
        except Exception:
            self.close()
            return False

    def recognize(self, image_bgr: np.ndarray) -> list[tuple[tuple[int, int, int, int], str, float]]:
        with self._lock:
            if not self._ensure_started() or self._proc is None or not self._proc.stdin or not self._proc.stdout:
                return []
            try:
                rgb = image_bgr[:, :, ::-1] if image_bgr.ndim == 3 else image_bgr
                Image.fromarray(rgb).save(self._tmp_img, format="PNG")
                self._proc.stdin.write(self._tmp_img + "\n")
                self._proc.stdin.flush()
                raw = self._proc.stdout.readline().strip()
                if not raw:
                    return []
                parsed = json.loads(raw)
                # ConvertTo-Json flattens a 1-element array of arrays unless handled
                if isinstance(parsed, list) and parsed and not isinstance(parsed[0], list):
                    parsed = [parsed]
                out: list[tuple[tuple[int, int, int, int], str, float]] = []
                for entry in (parsed or []):
                    if isinstance(entry, list) and len(entry) >= 5:
                        x, y, w, h, txt = int(entry[0]), int(entry[1]), int(entry[2]), int(entry[3]), str(entry[4]).strip()
                        if txt:
                            out.append(((x, y, max(1, w), max(1, h)), txt, 0.90))
                return out
            except Exception:
                self.close()
                return []

    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.write("EXIT\n")
                    self._proc.stdin.flush()
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
        self._ready = False
        try:
            if os.path.exists(self._tmp_img):
                os.remove(self._tmp_img)
        except Exception:
            pass


def _upscale_bgr(image_bgr: np.ndarray, factor: float) -> np.ndarray:
    if factor == 1.0:
        return image_bgr
    h, w = image_bgr.shape[:2]
    nw, nh = max(2, int(w * factor)), max(2, int(h * factor))
    if cv2 is not None:
        return cv2.resize(image_bgr, (nw, nh), interpolation=cv2.INTER_CUBIC)
    rgb = image_bgr[:, :, ::-1]
    res = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.Resampling.BICUBIC))
    return res[:, :, ::-1].copy()


class InventoryAnalyzer:
    """Combines RapidOCR (or Windows Native WinRT OCR) + icon template matching for Star Citizen."""

    def __init__(
        self,
        icons_dir: Optional[Path] = None,
        ocr_threshold: float = 0.55,
        template_threshold: float = 0.82,
    ) -> None:
        self.ocr_threshold = float(ocr_threshold)
        self.template_threshold = float(template_threshold)
        self.templates: dict[str, np.ndarray] = {}
        self._rapid_ocr = None
        self._winrt_ocr: Optional[_WinRTOcrBridge] = None
        self.acceleration_backend = "Windows Native OCR"
        self._initialized = False

        if icons_dir is not None:
            self.reload_templates(icons_dir)

    def _ensure_ocr_backend(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore
            import onnxruntime as ort  # type: ignore

            providers = ort.get_available_providers()
            if "DmlExecutionProvider" in providers:
                self._rapid_ocr = RapidOCR(det_use_dml=True, cls_use_dml=True, rec_use_dml=True)
                self.acceleration_backend = "RapidOCR (GPU DirectML)"
            elif "CUDAExecutionProvider" in providers:
                self._rapid_ocr = RapidOCR(det_use_cuda=True, cls_use_cuda=True, rec_use_cuda=True)
                self.acceleration_backend = "RapidOCR (GPU CUDA)"
            else:
                self._rapid_ocr = RapidOCR()
                self.acceleration_backend = "RapidOCR (CPU)"
            return
        except Exception:
            self._rapid_ocr = None

        self._winrt_ocr = _WinRTOcrBridge()
        self.acceleration_backend = "Windows Native OCR (WinRT)"

    def reload_templates(self, icons_dir: Path) -> None:
        self.templates.clear()
        if not icons_dir or not icons_dir.exists():
            return
        for img_path in sorted(icons_dir.glob("*.png")):
            try:
                gray = np.asarray(Image.open(img_path).convert("L"))
                label = img_path.stem.replace("_", " ").title()
                self.templates[label] = gray
            except Exception:
                continue

    def _run_template_matching(self, frame_bgr: np.ndarray) -> tuple[list[DetectedBox], list[InventoryItem]]:
        boxes: list[DetectedBox] = []
        items: list[InventoryItem] = []
        if not self.templates:
            return boxes, items
        gray = _bgr_to_gray(frame_bgr)
        fh, fw = gray.shape[:2]
        for label, tmpl in self.templates.items():
            th, tw = tmpl.shape[:2]
            if th > fh or tw > fw:
                continue
            res = _match_template_ncc(gray, tmpl)
            idx = int(np.argmax(res))
            y, x = divmod(idx, res.shape[1])
            max_val = float(res[y, x])
            if max_val >= self.template_threshold:
                boxes.append(DetectedBox(x=int(x), y=int(y), w=tw, h=th, label=f"{label} ({max_val:.0%})", confidence=max_val, source="template"))
                items.append(InventoryItem(name=label, quantity=1, confidence=max_val, source="template", details=["Detetado por ícone de referência"]))
        return boxes, items

    def _run_ocr(self, image_bgr: np.ndarray) -> list[tuple[tuple[int, int, int, int], str, float]]:
        self._ensure_ocr_backend()
        if self._rapid_ocr is not None:
            result, _ = self._rapid_ocr(image_bgr)
            if not result:
                return []
            parsed = []
            for entry in result:
                poly, text, conf = entry[0], str(entry[1]).strip(), float(entry[2])
                if not text or conf < self.ocr_threshold:
                    continue
                xs = [int(p[0]) for p in poly]
                ys = [int(p[1]) for p in poly]
                x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
                parsed.append(((x1, y1, max(1, x2 - x1), max(1, y2 - y1)), text, conf))
            return parsed

        if self._winrt_ocr is not None:
            return self._winrt_ocr.recognize(image_bgr)
        return []

    def analyze_auto(self, frame_bgr: np.ndarray) -> ScanResult:
        t0 = time.perf_counter()
        boxes, items = self._run_template_matching(frame_bgr)
        ocr_hits = self._run_ocr(frame_bgr)
        raw_texts: list[str] = []
        candidate_lines = []
        for (x, y, w, h), text, conf in ocr_hits:
            raw_texts.append(text)
            if _is_ui_chrome(text) or "registeredtoyou" in text.lower().replace(" ", ""):
                continue
            candidate_lines.append(((x, y, w, h), text, conf))

        grouped = self._group_lines(candidate_lines)
        for (gx, gy, gw, gh), combined_text, avg_conf in grouped:
            if len(combined_text) < 4:
                continue
            qty = 1
            m = _INLINE_QTY_PATTERN.search(combined_text)
            if m:
                qty = _extract_qty_from_match(m)
            boxes.append(DetectedBox(x=gx, y=gy, w=gw, h=gh, label=combined_text, confidence=avg_conf, source="ocr"))
            items.append(InventoryItem(
                name=combined_text,
                quantity=qty,
                registered_to_you=any("registeredtoyou" in t.lower().replace(" ", "") for t in raw_texts),
                confidence=avg_conf,
                source="ocr",
            ))

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return ScanResult(
            boxes=boxes, items=items, raw_texts=raw_texts,
            needs_hover_fallback=(len(items) == 0), ocr_ms=elapsed_ms, mode="auto",
        )

    def analyze_hover_tooltip(
        self,
        crop_bgr: np.ndarray,
        crop_offset_in_roi: tuple[int, int] = (0, 0),
    ) -> ScanResult:
        t0 = time.perf_counter()
        scale = 2.0 if self._rapid_ocr is None else 1.5
        upscaled = _upscale_bgr(crop_bgr, scale)
        ocr_hits = self._run_ocr(upscaled)

        ox, oy = crop_offset_in_roi
        raw_texts: list[str] = []
        title_candidates = []
        details: list[str] = []
        registered = False
        quantity = 1
        quantity_detected = False
        stat_badge = ""

        for (ux, uy, uw, uh), text, conf in ocr_hits:
            x = int(ux / scale) + ox
            y = int(uy / scale) + oy
            w = int(uw / scale)
            h = int(uh / scale)
            raw_texts.append(text)

            lower = text.lower()
            if "registeredtoyou" in lower.replace(" ", "") or _REGISTERED_RE.search(text):
                registered = True
                if "Registered To You" not in details:
                    details.append("Registered To You")
                cleaned_line = _clean_item_name(text)
                if not cleaned_line or _is_ui_chrome(cleaned_line):
                    continue
                text = cleaned_line

            qty_m = _QTY_PATTERN.match(text.strip())
            if qty_m:
                quantity = _extract_qty_from_match(qty_m)
                quantity_detected = True
                continue

            # Guarda badges de munição/durabilidade (ex.: "25/25", "0/60", "100%") sem poluir o nome
            st_clean = text.strip()
            if _RATIO_RE.match(st_clean) or _PCT_RE.match(st_clean):
                if not stat_badge and "001" not in st_clean and "002" not in st_clean and "k" not in st_clean.lower():
                    stat_badge = st_clean.replace(" ", "")
                continue

            if _is_ui_chrome(text):
                continue
            cleaned_cand = _clean_item_name(text)
            if not cleaned_cand or _is_ui_chrome(cleaned_cand):
                continue
            title_candidates.append(((x, y, w, h), cleaned_cand, conf))

        boxes: list[DetectedBox] = []
        items: list[InventoryItem] = []

        if title_candidates:
            # Ordena de cima para baixo (no Star Citizen o NOME do item aparece no topo do tooltip
            # e a DESCRIÇÃO/fabricante/atributos aparecem nas linhas abaixo!)
            ordered = sorted(title_candidates, key=lambda item: (item[0][1], item[0][0]))

            # Seleciona a 1ª linha válida de título (evita escolher um parágrafo enorme como título se houver cabeçalho)
            title_idx = 0
            for idx_c, (_, txt_c, _) in enumerate(ordered):
                if len(txt_c) <= 64 and not txt_c.endswith("."):
                    title_idx = idx_c
                    break

            (tx, ty, tw, th), main_name, main_conf = ordered[title_idx]
            used_indices = {title_idx}

            # Se a linha logo abaixo continuar o título (curta, alinhada e sem parecer stat/frase), junta ao nome
            if title_idx + 1 < len(ordered):
                (nx, ny, nw, nh), ntxt, nconf = ordered[title_idx + 1]
                vgap = ny - (ty + th)
                looks_like_desc = (
                    ":" in ntxt
                    or "." in ntxt
                    or len(ntxt) > 36
                    or ntxt.lower().startswith(("manufacturer", "type", "volume", "size", "weight", "damage", "grade", "class", "capacity", "resistance", "temp"))
                )
                if (not looks_like_desc) and len(main_name) < 32 and (-4 <= vgap <= max(10, int(th * 0.65))) and abs(nx - tx) < max(90, tw):
                    main_name = f"{main_name} {ntxt}".strip()
                    main_conf = (main_conf + nconf) / 2.0
                    tw = max(tx + tw, nx + nw) - min(tx, nx)
                    th = (ny + nh) - ty
                    tx = min(tx, nx)
                    used_indices.add(title_idx + 1)

            # Extrai quantidade inline (ex.: "P4-AR Rifle x2" ou "10x Cruz Lux") se presente no nome
            m_qty = _INLINE_QTY_PATTERN.search(main_name)
            if m_qty:
                if quantity <= 1:
                    quantity = _extract_qty_from_match(m_qty)
                quantity_detected = True
                main_name = _INLINE_QTY_PATTERN.sub("", main_name).strip(" -|")

            # Todas as restantes linhas formam a DESCRIÇÃO completa do item
            desc_lines: list[str] = []
            for idx_c, (_, txt_c, _) in enumerate(ordered):
                if idx_c in used_indices:
                    continue
                if txt_c and txt_c.lower() != main_name.lower() and txt_c not in desc_lines:
                    desc_lines.append(txt_c)
            for d_extra in details:
                if d_extra and d_extra not in desc_lines:
                    desc_lines.append(d_extra)

            description_str = "\n".join(desc_lines).strip()
            inferred_zone = detect_zone_from_raw_texts(raw_texts) or "UNKNOWN"

            if main_name and not _is_ui_chrome(main_name):
                boxes.append(DetectedBox(x=tx, y=ty, w=tw, h=th, label=main_name, confidence=main_conf, source="hover"))
                items.append(InventoryItem(
                    name=main_name,
                    quantity=quantity,
                    quantity_detected=quantity_detected,
                    zone=inferred_zone,  # type: ignore
                    stat_badge=stat_badge,
                    registered_to_you=registered,
                    confidence=main_conf,
                    source="hover",
                    description=description_str,
                    details=desc_lines,
                ))

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return ScanResult(
            boxes=boxes, items=items, raw_texts=raw_texts,
            needs_hover_fallback=(len(items) == 0), ocr_ms=elapsed_ms, mode="hover",
        )

    @staticmethod
    def _group_lines(lines):
        if not lines:
            return []
        sorted_lines = sorted(lines, key=lambda item: (item[0][1], item[0][0]))
        groups = []
        for entry in sorted_lines:
            (x, y, w, h), text, conf = entry
            placed = False
            for group in groups:
                (gx, gy, gw, gh), _, _ = group[-1]
                vertical_gap = y - (gy + gh)
                horizontal_overlap = abs(x - gx) < max(120, gw)
                if -8 <= vertical_gap <= max(18, int(gh * 1.1)) and horizontal_overlap:
                    group.append(entry)
                    placed = True
                    break
            if not placed:
                groups.append([entry])

        merged = []
        for group in groups:
            x1 = min(item[0][0] for item in group)
            y1 = min(item[0][1] for item in group)
            x2 = max(item[0][0] + item[0][2] for item in group)
            y2 = max(item[0][1] + item[0][3] for item in group)
            combined_text = " ".join(item[1] for item in group)
            avg_conf = sum(item[2] for item in group) / len(group)
            merged.append(((x1, y1, x2 - x1, y2 - y1), combined_text, avg_conf))
        return merged

    def close(self) -> None:
        if self._winrt_ocr is not None:
            self._winrt_ocr.close()
            self._winrt_ocr = None
