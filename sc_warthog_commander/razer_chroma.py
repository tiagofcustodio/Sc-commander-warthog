"""
Razer Chroma RGB Engine (v6.3)
Controla teclados Razer Chroma (e opcionalmente rato, headset, mousepad e ChromaLink)
através da API REST local do Razer Synapse Chroma SDK (http://localhost:54235/razer/chromasdk).

Suporta:
- Sessão automática com heartbeat a cada 1.2s e libertação limpa (DELETE) ao fechar
- Efeitos de matriz tecla-a-tecla 6x22 (CHROMA_CUSTOM) + CHROMA_STATIC
- 11 modos de iluminação: Cor Fixa, Respirar, Onda, Impacto/Dano, Quantum Estrelado,
  Varredura Radar, Chama/Afterburner, Barra de Vida/Escudos nas Teclas F1-F12 + 1-0,
  Strobe, Emergência (Vermelho/Azul) e Nebulosa RGB!
"""

import colorsys
import json
import math
import time
import threading
import urllib.request
import urllib.error
from typing import Callable, Optional


CHROMA_SDK_URL = "http://localhost:54235/razer/chromasdk"
ROWS = 6
COLS = 22

RAZER_LIGHT_STYLES = {
    "solid": "Cor Fixa (Sólida)",
    "breathing": "Respirar (Breathing)",
    "wave": "Onda Espacial (Wave)",
    "damage_vignette": "Impacto / Dano (Choque)",
    "quantum_stars": "Quantum Azul Estrelado",
    "radar_sweep": "Varredura Radar / Scan",
    "reactor_flame": "Propulsor / Chama",
    "health_bar_fkeys": "Barra Vida/Nave (F1-F12 + 1-0)",
    "strobe": "Strobe Tático",
    "police_emergency": "Emergência (Vermelho / Azul)",
    "rainbow_nebula": "Nebulosa RGB (Arco-Íris)",
}


def hex_to_rgb(hex_color: str, fallback=(0, 210, 255)) -> tuple[int, int, int]:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return fallback
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError:
        return fallback


def rgb_to_razer_bgr(r: int, g: int, b: int) -> int:
    """Razer Chroma REST API usa inteiro BGR (0x00BBGGRR)."""
    rc = max(0, min(255, int(r)))
    gc = max(0, min(255, int(g)))
    bc = max(0, min(255, int(b)))
    return (bc << 16) | (gc << 8) | rc


def scale_rgb(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    f = max(0.0, min(1.0, float(factor)))
    return (
        int(round(rgb[0] * f)),
        int(round(rgb[1] * f)),
        int(round(rgb[2] * f)),
    )


def blend_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    k = max(0.0, min(1.0, float(t)))
    return (
        int(round(a[0] + (b[0] - a[0]) * k)),
        int(round(a[1] + (b[1] - a[1]) * k)),
        int(round(a[2] + (b[2] - a[2]) * k)),
    )


def render_razer_keyboard_matrix(
    style: str,
    primary_rgb: tuple[int, int, int],
    secondary_rgb: tuple[int, int, int],
    brightness: int,
    t: float,
    speed: int = 5,
    telemetry_bars: Optional[dict] = None,
) -> list[list[int]]:
    """Calcula a matriz 6x22 de cores BGR para qualquer estilo Razer Chroma."""
    br = max(0.0, min(1.0, int(brightness) / 100.0))
    spd = 0.4 + (max(1, min(10, int(speed))) * 0.25)
    ef = str(style or "solid").strip().lower()
    grid = [[0 for _ in range(COLS)] for _ in range(ROWS)]

    if br <= 0.001:
        return grid

    p_rgb = primary_rgb
    s_rgb = secondary_rgb

    if ef == "solid":
        col = rgb_to_razer_bgr(*scale_rgb(p_rgb, br))
        return [[col for _ in range(COLS)] for _ in range(ROWS)]

    if ef == "breathing":
        wave = 0.20 + 0.80 * (0.5 + 0.5 * math.sin(t * 2.2 * spd))
        col = rgb_to_razer_bgr(*scale_rgb(p_rgb, br * wave))
        return [[col for _ in range(COLS)] for _ in range(ROWS)]

    if ef == "strobe":
        on = (math.sin(t * 10.0 * spd) > 0.0)
        rgb = p_rgb if on else scale_rgb(s_rgb, 0.15)
        col = rgb_to_razer_bgr(*scale_rgb(rgb, br))
        return [[col for _ in range(COLS)] for _ in range(ROWS)]

    if ef == "police_emergency":
        flip = int(t * 4.5 * spd) % 2 == 0
        left_rgb = scale_rgb(p_rgb, br) if flip else scale_rgb(s_rgb, br * 0.25)
        right_rgb = scale_rgb(s_rgb, br) if not flip else scale_rgb(p_rgb, br * 0.25)
        l_bgr = rgb_to_razer_bgr(*left_rgb)
        r_bgr = rgb_to_razer_bgr(*right_rgb)
        for r in range(ROWS):
            for c in range(COLS):
                grid[r][c] = l_bgr if c < COLS // 2 else r_bgr
        return grid

    if ef == "wave":
        for c in range(COLS):
            phase = 0.5 + 0.5 * math.sin((c * 0.42) - (t * 3.0 * spd))
            rgb = scale_rgb(blend_rgb(s_rgb, p_rgb, phase), br)
            bgr = rgb_to_razer_bgr(*rgb)
            for r in range(ROWS):
                grid[r][c] = bgr
        return grid

    if ef == "damage_vignette":
        # Pulso de choque vermelho nas bordas + onda expansiva do centro
        pulse = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 7.5 * spd))
        for r in range(ROWS):
            for c in range(COLS):
                edge_dist = min(r, ROWS - 1 - r, c // 2, (COLS - 1 - c) // 2)
                is_border = edge_dist == 0
                mix = 1.0 if is_border else (0.35 * pulse)
                rgb = scale_rgb(blend_rgb(s_rgb, p_rgb, mix), br * (0.65 + 0.35 * pulse))
                grid[r][c] = rgb_to_razer_bgr(*rgb)
        return grid

    if ef == "quantum_stars":
        # Fundo azul cósmico + cintilação estelar branca/ciano determinística
        base = scale_rgb(p_rgb, br * 0.45)
        for r in range(ROWS):
            for c in range(COLS):
                twinkle = math.sin(t * (3.2 * spd) + r * 3.7 + c * 5.3) * math.cos(t * 2.1 + c * 2.9 - r * 1.7)
                if twinkle > 0.72:
                    star_f = min(1.0, (twinkle - 0.72) / 0.28)
                    rgb = scale_rgb(blend_rgb((120, 225, 255), (255, 255, 255), star_f), br)
                else:
                    rgb = base
                grid[r][c] = rgb_to_razer_bgr(*rgb)
        return grid

    if ef == "radar_sweep":
        beam_col = (0.5 + 0.5 * math.sin(t * 1.9 * spd)) * (COLS - 1)
        for c in range(COLS):
            dist = abs(c - beam_col)
            glow = max(0.0, 1.0 - dist / 3.5)
            rgb = scale_rgb(blend_rgb(scale_rgb(s_rgb, 0.15), p_rgb, glow), br)
            bgr = rgb_to_razer_bgr(*rgb)
            for r in range(ROWS):
                grid[r][c] = bgr
        return grid

    if ef == "reactor_flame":
        for r in range(ROWS):
            # Base mais quente em baixo, topo cintilante
            row_heat = (ROWS - 1 - r) / float(ROWS - 1)
            for c in range(COLS):
                flick = 0.5 + 0.5 * math.sin(t * 8.0 * spd + c * 1.3 + r * 2.1)
                mix = max(0.0, min(1.0, row_heat * 0.7 + flick * 0.45))
                rgb = scale_rgb(blend_rgb(s_rgb, p_rgb, mix), br * (0.45 + 0.55 * mix))
                grid[r][c] = rgb_to_razer_bgr(*rgb)
        return grid

    if ef == "rainbow_nebula":
        for c in range(COLS):
            hue = ((c / float(COLS)) + (t * 0.14 * spd)) % 1.0
            rf, gf, bf = colorsys.hsv_to_rgb(hue, 0.92, br)
            bgr = rgb_to_razer_bgr(int(rf * 255), int(gf * 255), int(bf * 255))
            for r in range(ROWS):
                grid[r][c] = bgr
        return grid

    if ef == "health_bar_fkeys":
        # Linha 0 (F1..F12: cols 3..14): barra de Saúde do Piloto ou Casco da Nave!
        # Linha 1 (1..0: cols 2..11): barra de Escudos / Oxigénio / Combustível!
        # Resto do teclado: cor ambiente suave!
        bars = telemetry_bars or {}
        top_pct = max(0.0, min(100.0, float(bars.get("primary_pct", 100.0))))
        sub_pct = max(0.0, min(100.0, float(bars.get("secondary_pct", 100.0))))
        amb_bgr = rgb_to_razer_bgr(*scale_rgb(p_rgb, br * 0.42))
        for r in range(ROWS):
            for c in range(COLS):
                grid[r][c] = amb_bgr

        # Row 0 F1..F12 (12 teclas: cols 3..14)
        lit_top = int(round((top_pct / 100.0) * 12))
        top_col = (0, 230, 118) if top_pct > 60 else ((255, 170, 0) if top_pct > 30 else (255, 25, 45))
        top_bgr = rgb_to_razer_bgr(*scale_rgb(top_col, br))
        dim_bgr = rgb_to_razer_bgr(*scale_rgb((20, 28, 40), br))
        for idx in range(12):
            grid[0][3 + idx] = top_bgr if idx < lit_top else dim_bgr

        # Row 1 1..0 (10 teclas: cols 2..11)
        lit_sub = int(round((sub_pct / 100.0) * 10))
        sub_col = (0, 200, 255) if sub_pct > 35 else (192, 64, 255)
        sub_bgr = rgb_to_razer_bgr(*scale_rgb(sub_col, br))
        for idx in range(10):
            grid[1][2 + idx] = sub_bgr if idx < lit_sub else dim_bgr
        return grid

    col = rgb_to_razer_bgr(*scale_rgb(p_rgb, br))
    return [[col for _ in range(COLS)] for _ in range(ROWS)]


class RazerChromaController:
    """Controlador Razer Chroma SDK REST com sessão persistente, heartbeat e motor de efeitos 6x22."""

    def __init__(self, initial_settings: Optional[dict] = None):
        cfg = initial_settings or {}
        self.enabled: bool = bool(cfg.get("enabled", True))
        self.sync_other_devices: bool = bool(cfg.get("sync_other_devices", True))
        self.manual_style: str = str(cfg.get("style", "health_bar_fkeys") or "solid")
        self.manual_color: str = str(cfg.get("color", "#00D2FF") or "#00D2FF").upper()
        self.manual_secondary: str = str(cfg.get("secondary_color", "#0044AA") or "#0044AA").upper()
        self.brightness: int = max(0, min(100, int(cfg.get("brightness", 85))))
        self.speed: int = max(1, min(10, int(cfg.get("speed", 5))))

        self._lock = threading.Lock()
        self._session_uri: str = ""
        self._connected: bool = False
        self._status_msg: str = "A aguardar Razer Synapse Chroma SDK (porta 54235)..."
        self._last_connect_try: float = 0.0
        self._last_heartbeat_ts: float = 0.0

        # Estado de efeito ativo (pode vir do motor reativo ou do controlo manual)
        self._active_style: str = self.manual_style
        self._active_color: str = self.manual_color
        self._active_secondary: str = self.manual_secondary
        self._active_brightness: int = self.brightness
        self._active_speed: int = self.speed
        self._active_rule_label: str = "Manual"
        self._telemetry_bars: dict = {"primary_pct": 100.0, "secondary_pct": 100.0}
        self._dirty: bool = True

        self.on_status_change: Optional[Callable[[dict], None]] = None

        self._stop_evt = threading.Event()
        self._thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._thread.start()

    def _http_json(self, method: str, url: str, payload: Optional[dict] = None, timeout: float = 1.2) -> Optional[dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore").strip()
            return json.loads(raw) if raw else {}

    def _connect_session(self) -> bool:
        payload = {
            "title": "SC HOTAS Commander PRO",
            "description": "Telemetria Star Citizen em tempo real para Teclados Razer Chroma",
            "author": {
                "name": "SC HOTAS Commander",
                "contact": "https://github.com/tiagofcustodio/Sc-commander-warthog",
            },
            "device_supported": ["keyboard", "mouse", "headset", "mousepad", "keypad", "chromalink"],
            "category": "application",
        }
        try:
            res = self._http_json("POST", CHROMA_SDK_URL, payload, timeout=1.5)
            uri = str((res or {}).get("uri", "") or "").strip()
            if uri:
                self._session_uri = uri
                self._connected = True
                self._last_heartbeat_ts = time.time()
                self._status_msg = "Razer Synapse Chroma SDK conectado (6x22 Per-Key ativo)"
                self._dirty = True
                self._notify_status()
                return True
        except Exception:
            pass
        was = self._connected
        self._connected = False
        self._session_uri = ""
        self._status_msg = "Razer Synapse / Chroma SDK não detetado (porta 54235 offline)"
        if was:
            self._notify_status()
        return False

    def _disconnect_session(self):
        uri = self._session_uri
        self._session_uri = ""
        was = self._connected
        self._connected = False
        if uri:
            try:
                self._http_json("DELETE", uri, None, timeout=0.8)
            except Exception:
                pass
        if was:
            self._notify_status()

    def _notify_status(self):
        if self.on_status_change:
            try:
                self.on_status_change(self.get_status())
            except Exception:
                pass

    def reconnect_now(self):
        with self._lock:
            self._last_connect_try = 0.0
            self._dirty = True

    def update_manual_settings(
        self,
        enabled: Optional[bool] = None,
        style: Optional[str] = None,
        color: Optional[str] = None,
        secondary_color: Optional[str] = None,
        brightness: Optional[int] = None,
        speed: Optional[int] = None,
        sync_other_devices: Optional[bool] = None,
    ):
        with self._lock:
            if enabled is not None:
                self.enabled = bool(enabled)
            if style is not None:
                self.manual_style = str(style).strip().lower() or "solid"
            if color is not None:
                self.manual_color = str(color).strip().upper()
            if secondary_color is not None:
                self.manual_secondary = str(secondary_color).strip().upper()
            if brightness is not None:
                self.brightness = max(0, min(100, int(brightness)))
            if speed is not None:
                self.speed = max(1, min(10, int(speed)))
            if sync_other_devices is not None:
                self.sync_other_devices = bool(sync_other_devices)

            self._active_style = self.manual_style
            self._active_color = self.manual_color
            self._active_secondary = self.manual_secondary
            self._active_brightness = self.brightness
            self._active_speed = self.speed
            self._active_rule_label = "Manual"
            self._dirty = True

    def apply_reactive_effect(
        self,
        style: str,
        color: str,
        secondary_color: str = "#001133",
        brightness: Optional[int] = None,
        speed: Optional[int] = None,
        rule_label: str = "",
        telemetry_bars: Optional[dict] = None,
    ):
        with self._lock:
            eff_br = self.brightness if brightness is None else max(0, min(100, int(brightness)))
            eff_spd = self.speed if speed is None else max(1, min(10, int(speed)))
            changed = (
                style != self._active_style
                or color.upper() != self._active_color
                or secondary_color.upper() != self._active_secondary
                or eff_br != self._active_brightness
                or eff_spd != self._active_speed
                or rule_label != self._active_rule_label
                or (telemetry_bars is not None and telemetry_bars != self._telemetry_bars)
            )
            self._active_style = str(style or "solid").strip().lower()
            self._active_color = str(color or "#00D2FF").strip().upper()
            self._active_secondary = str(secondary_color or "#001133").strip().upper()
            self._active_brightness = eff_br
            self._active_speed = eff_spd
            self._active_rule_label = rule_label or "Reativo"
            if telemetry_bars is not None:
                self._telemetry_bars = dict(telemetry_bars)
            if changed:
                self._dirty = True

    def export_config(self) -> dict:
        with self._lock:
            return {
                "enabled": self.enabled,
                "sync_other_devices": self.sync_other_devices,
                "style": self.manual_style,
                "color": self.manual_color,
                "secondary_color": self.manual_secondary,
                "brightness": self.brightness,
                "speed": self.speed,
            }

    def get_status(self) -> dict:
        with self._lock:
            return {
                "enabled": self.enabled,
                "connected": self._connected,
                "status": "ready" if (self.enabled and self._connected) else ("disabled" if not self.enabled else "offline"),
                "message": self._status_msg if self.enabled else "Razer Chroma desativado",
                "style": self._active_style,
                "manual_style": self.manual_style,
                "color": self._active_color,
                "secondary_color": self._active_secondary,
                "brightness": self._active_brightness,
                "speed": self._active_speed,
                "sync_other_devices": self.sync_other_devices,
                "active_rule": self._active_rule_label,
                "styles": RAZER_LIGHT_STYLES,
            }

    def _push_frame(self, t: float):
        with self._lock:
            uri = self._session_uri
            style = self._active_style
            p_rgb = hex_to_rgb(self._active_color)
            s_rgb = hex_to_rgb(self._active_secondary, (0, 20, 60))
            br = self._active_brightness
            spd = self._active_speed
            sync_other = self.sync_other_devices
            bars = dict(self._telemetry_bars)
            self._dirty = False

        if not uri:
            return

        try:
            if style == "solid":
                bgr = rgb_to_razer_bgr(*scale_rgb(p_rgb, br / 100.0))
                self._http_json("PUT", f"{uri}/keyboard", {"effect": "CHROMA_STATIC", "param": {"color": bgr}}, timeout=0.9)
                avg_bgr = bgr
            else:
                mat = render_razer_keyboard_matrix(style, p_rgb, s_rgb, br, t, spd, bars)
                self._http_json("PUT", f"{uri}/keyboard", {"effect": "CHROMA_CUSTOM", "param": mat}, timeout=0.9)
                avg_bgr = mat[2][COLS // 2]

            if sync_other:
                static_payload = {"effect": "CHROMA_STATIC", "param": {"color": avg_bgr}}
                for ep in ("mouse", "mousepad", "headset", "chromalink"):
                    try:
                        self._http_json("PUT", f"{uri}/{ep}", static_payload, timeout=0.4)
                    except Exception:
                        pass
        except Exception:
            self._disconnect_session()

    def _worker_loop(self):
        while not self._stop_evt.is_set():
            if not self.enabled:
                if self._connected:
                    self._disconnect_session()
                time.sleep(0.5)
                continue

            now = time.time()
            if not self._connected:
                if now - self._last_connect_try >= 5.0:
                    self._last_connect_try = now
                    self._connect_session()
                time.sleep(0.4)
                continue

            # Heartbeat obrigatório (<15s timeout no Razer Chroma SDK)
            if now - self._last_heartbeat_ts >= 1.2:
                try:
                    self._http_json("PUT", f"{self._session_uri}/heartbeat", {}, timeout=0.8)
                    self._last_heartbeat_ts = now
                except Exception:
                    self._disconnect_session()
                    continue

            is_animated = self._active_style not in ("solid", "health_bar_fkeys")
            if self._dirty or is_animated:
                self._push_frame(now)
                time.sleep(0.075 if is_animated else 0.15)
            else:
                time.sleep(0.15)

    def close(self):
        self._stop_evt.set()
        self._disconnect_session()
