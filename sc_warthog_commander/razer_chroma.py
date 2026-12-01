"""
Universal Razer Keyboard & Peripherals RGB Engine (v6.3.1)
Suporta TODOS os teclados Razer (BlackWidow V1-V4 / TKL / Mini / Pro / Elite / Chroma,
Huntsman V1-V3 / Elite / Mini / TKL / Analog, Ornata V1-V3 / X, Cynosa / Lite / V2,
DeathStalker V1-V2 / Pro / TKL, Pro Type, Turret, Blade Laptops, Tartarus & Orbweaver)
através de 4 motores automáticos:

  1. Razer Synapse 3 & 4 Chroma SDK REST (http://localhost:54235/razer/chromasdk)
     - Matriz 6x22 Per-Key (CHROMA_CUSTOM) com fallback automático CHROMA_STATIC
       para teclados single-zone (ex.: Cynosa Lite / Ornata V3 X)
     - Sincronização opcional para Keypad (4x5 Orbweaver/Tartarus), Rato, Tapete, Headset e ChromaLink
  2. USB HID LampArray direto (Usage Page 0x59, VID 0x1532)
     - Controla teclados Razer modernos (BlackWidow V3/V4, Huntsman V2/V3, Ornata V3, DeathStalker V2...)
       mesmo com o Razer Synapse fechado ou com Windows Dynamic Lighting!
  3. Protocolo USB HID Direto Razer 90-byte (VID 0x1532, estilo OpenRazer)
     - Controlo direto via HidD_SetFeature (Extended Matrix 0x0F/0x02 + Legacy 0x03/0x0A)
       para teclados Razer antigos/sem Synapse!
  4. OpenRGB SDK Local (TCP 127.0.0.1:6742)
"""

import colorsys
import ctypes
from ctypes import wintypes
import json
import math
import socket
import ssl
import struct
import time
import threading
import urllib.request
import urllib.error
from typing import Callable, Optional

try:
    import psutil
except Exception:
    psutil = None

try:
    import winreg
except Exception:
    winreg = None


def detect_rgb_conflicts() -> list[dict]:
    """
    Deteta processos e serviços do Windows conhecidos por sobreporem o controlo RGB
    de teclados Razer / monitores Philips (ex.: Wallpaper Engine, MSI Mystic Light,
    Evnia Precision Center, SignalRGB, iCUE, Armoury Crate, Windows Dynamic Lighting).
    """
    conflicts: list[dict] = []
    seen_names: set[str] = set()

    known_apps = [
        (("wallpaper64.exe", "wallpaper32.exe", "wallpaperservice64.exe"),
         "Wallpaper Engine", "razer",
         "Desativa o plugin LED (Definições ➔ Plugins ➔ iCUE & Chroma SDK) ou coloca 'SC COMMANDER' no topo em Razer Synapse ➔ Connect ➔ Apps."),
        (("mystic_light_service.exe", "lightkeeperservice.exe", "msi.centralserver.exe"),
         "MSI Mystic Light", "razer",
         "Em MSI Center ➔ Mystic Light desativa 'Sincronizar com Razer Chroma / Terceiros'."),
        (("evnia precision center.exe", "evniaserve.exe"),
         "Philips Evnia Precision Center", "ambilight",
         "Fecha o Evnia Precision Center (ou desativa Ambiglow lá) se notar o monitor a voltar à cor anterior."),
        (("signalrgb.exe",),
         "SignalRGB", "all",
         "SignalRGB toma controlo exclusivo USB de todos os teclados/LEDs; fecha-o enquanto usas o SC Commander."),
        (("icue.exe",),
         "Corsair iCUE", "razer",
         "Desativa integrações SDK externas em iCUE se estiver a competir pelo teclado."),
        (("lightingservice.exe", "armourycrate.service.exe"),
         "ASUS Aura / Armoury Crate", "all",
         "Pode competir por dispositivos USB HID LampArray."),
    ]

    if psutil is not None:
        running = set()
        for p in psutil.process_iter(["name"]):
            try:
                nm = (p.info.get("name") or "").strip().lower()
                if nm:
                    running.add(nm)
            except Exception:
                pass
        for proc_names, label, scope, tip in known_apps:
            matched = [pn for pn in proc_names if pn in running]
            if matched and label not in seen_names:
                seen_names.add(label)
                conflicts.append({
                    "name": label,
                    "process": matched[0],
                    "scope": scope,
                    "tip": tip,
                })

    if winreg is not None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Lighting") as k:
                val, _ = winreg.QueryValueEx(k, "AmbientLightingEnabled")
                if int(val or 0) != 0:
                    conflicts.append({
                        "name": "Windows Dynamic Lighting",
                        "process": "Windows 11",
                        "scope": "all",
                        "tip": "Desativa 'Usar Iluminação Dinâmica' em Definições do Windows ➔ Personalização ➔ Iluminação Dinâmica.",
                    })
        except Exception:
            pass

    return conflicts


CHROMA_SDK_URLS = [
    "http://localhost:54235/razer/chromasdk",
    "https://chromasdk.io:54236/razer/chromasdk",
]
RAZER_VID = 0x1532
ROWS = 6
COLS = 22

RAZER_MODES = {
    "razer_usb": "USB HID Direto Razer 90-byte (Recomendado — Sobrepõe Synapse & Outras Apps!)",
    "auto": "Auto (USB Direto Razer 90-byte ➔ LampArray ➔ Synapse ➔ OpenRGB)",
    "hid_lamparray": "USB HID Direto Universal (Razer 90-byte + LampArray)",
    "synapse": "Razer Synapse 3/4 Chroma SDK (localhost:54235)",
    "openrgb": "OpenRGB SDK Local (127.0.0.1:6742)",
}


def _is_synapse_running() -> bool:
    """Verifica se o Razer Synapse 3/4 está realmente aberto (evita usar o serviço RzSDKServer quando SynapseOnline=0)."""
    if psutil is None:
        return True
    targets = {
        "razerappengine.exe",
        "razer synapse 3.exe",
        "razer synapse service process.exe",
        "razer synapse.exe",
    }
    try:
        for p in psutil.process_iter(["name"]):
            nm = (p.info.get("name") or "").strip().lower()
            if nm in targets:
                return True
    except Exception:
        return True
    return False

RAZER_LIGHT_STYLES = {
    "solid": "Cor Fixa (Sólida)",
    "breathing": "Respirar (Breathing)",
    "wave": "Onda Espacial (Wave)",
    "damage_vignette": "Impacto / Dano (Choque)",
    "quantum_stars": "Quantum Azul Estrelado",
    "radar_sweep": "Varredura Radar / Scan",
    "reactor_flame": "Propulsor / Chama",
    "health_bar_fkeys": "Barra Vida/Nave (F1-F12 / 1-0)",
    "strobe": "Strobe Tático",
    "police_emergency": "Emergência (Vermelho / Azul)",
    "rainbow_nebula": "Nebulosa RGB (Arco-Íris)",
}

# Catálogo abrangente de PIDs de teclados e keypads Razer (VID 0x1532): PID -> (Nome, Layout)
# Layouts: full | tkl | 75pct | 65pct | 60pct | keypad | single_zone
RAZER_KEYBOARD_PIDS: dict[int, tuple[str, str]] = {
    # Keypads (Tartarus / Orbweaver / Nostromo)
    0x0113: ("Razer Orbweaver", "keypad"),
    0x0207: ("Razer Orbweaver Chroma", "keypad"),
    0x0208: ("Razer Tartarus Chroma", "keypad"),
    0x022B: ("Razer Tartarus V2", "keypad"),
    0x0244: ("Razer Tartarus Pro", "keypad"),
    # BlackWidow Classic / Chroma / V2 / TE / Elite / Lite
    0x011B: ("Razer BlackWidow Ultimate", "full"),
    0x011C: ("Razer BlackWidow Tournament Edition (2014)", "tkl"),
    0x0203: ("Razer BlackWidow Chroma", "full"),
    0x0209: ("Razer BlackWidow Tournament Edition Chroma", "tkl"),
    0x0211: ("Razer BlackWidow Chroma Overwatch", "full"),
    0x0214: ("Razer BlackWidow Ultimate (2016)", "full"),
    0x0216: ("Razer BlackWidow X Chroma", "full"),
    0x0217: ("Razer BlackWidow X Ultimate", "full"),
    0x021A: ("Razer BlackWidow X Tournament Edition Chroma", "tkl"),
    0x0221: ("Razer BlackWidow Chroma V2", "full"),
    0x0223: ("Razer BlackWidow Tournament Edition Chroma V2", "tkl"),
    0x0224: ("Razer BlackWidow Tournament Edition Chroma V2", "tkl"),
    0x0228: ("Razer BlackWidow Elite", "full"),
    0x0235: ("Razer BlackWidow Lite", "tkl"),
    0x0237: ("Razer BlackWidow Essential", "full"),
    0x0241: ("Razer BlackWidow (2019)", "full"),
    # BlackWidow V3 Family
    0x024E: ("Razer BlackWidow V3", "full"),
    0x024F: ("Razer BlackWidow V3 Tenkeyless", "tkl"),
    0x0A24: ("Razer BlackWidow V3 Tenkeyless", "tkl"),
    0x0258: ("Razer BlackWidow V3 Mini HyperSpeed (Wired)", "65pct"),
    0x025A: ("Razer BlackWidow V3 Pro (Wired)", "full"),
    0x025C: ("Razer BlackWidow V3 Pro (Wireless)", "full"),
    0x0271: ("Razer BlackWidow V3 Mini HyperSpeed (Wireless)", "65pct"),
    # BlackWidow V4 Family
    0x0287: ("Razer BlackWidow V4 Pro", "full"),
    0x028A: ("Razer BlackWidow V4", "full"),
    0x0293: ("Razer BlackWidow V4 X", "full"),
    0x02A5: ("Razer BlackWidow V4 75%", "75pct"),
    0x02B3: ("Razer BlackWidow V4 Pro 75%", "75pct"),
    0x02B4: ("Razer BlackWidow V4 Low-Profile", "full"),
    0x02B5: ("Razer BlackWidow V4 Low-Profile TKL", "tkl"),
    # Huntsman Family
    0x0226: ("Razer Huntsman Elite", "full"),
    0x0227: ("Razer Huntsman", "full"),
    0x0243: ("Razer Huntsman Tournament Edition", "tkl"),
    0x0257: ("Razer Huntsman Mini", "60pct"),
    0x0266: ("Razer Huntsman V2 Analog", "full"),
    0x026B: ("Razer Huntsman V2 Tenkeyless", "tkl"),
    0x026C: ("Razer Huntsman V2", "full"),
    0x0282: ("Razer Huntsman Mini Analog", "60pct"),
    0x02A6: ("Razer Huntsman V3 Pro", "full"),
    0x02A7: ("Razer Huntsman V3 Pro Tenkeyless", "tkl"),
    0x02B0: ("Razer Huntsman V3 Pro Mini", "60pct"),
    # Ornata Family
    0x021E: ("Razer Ornata Chroma", "full"),
    0x021F: ("Razer Ornata", "full"),
    0x025D: ("Razer Ornata V2", "full"),
    0x028F: ("Razer Ornata V3", "full"),
    0x0294: ("Razer Ornata V3 X", "single_zone"),
    0x02A2: ("Razer Ornata V3 X", "single_zone"),
    0x02A3: ("Razer Ornata V3 Tenkeyless", "tkl"),
    # Cynosa Family
    0x022A: ("Razer Cynosa Chroma", "full"),
    0x022C: ("Razer Cynosa Chroma Pro", "full"),
    0x023F: ("Razer Cynosa Lite", "single_zone"),
    0x025E: ("Razer Cynosa V2", "full"),
    # DeathStalker & Pro Type & Turret
    0x0204: ("Razer DeathStalker Chroma", "full"),
    0x0290: ("Razer DeathStalker V2 Pro (Wireless)", "full"),
    0x0292: ("Razer DeathStalker V2 Pro (Wired)", "full"),
    0x0295: ("Razer DeathStalker V2", "full"),
    0x0296: ("Razer DeathStalker V2 Pro TKL (Wireless)", "tkl"),
    0x0298: ("Razer DeathStalker V2 Pro TKL (Wired)", "tkl"),
    0x0260: ("Razer Pro Type", "full"),
    0x0262: ("Razer Pro Type Ultra", "full"),
    0x023A: ("Razer Turret", "tkl"),
    # Razer Blade Laptops
    0x0220: ("Razer Blade Stealth", "75pct"),
    0x0232: ("Razer Blade 15", "75pct"),
    0x0233: ("Razer Blade 15 Advanced", "75pct"),
    0x0240: ("Razer Blade 15 (2019)", "75pct"),
    0x0246: ("Razer Blade Pro 17", "75pct"),
    0x0253: ("Razer Blade 15 (2020)", "75pct"),
    0x026E: ("Razer Blade 14", "75pct"),
    0x0276: ("Razer Blade 15 (2022)", "75pct"),
    0x029F: ("Razer Blade 16", "75pct"),
    0x02A0: ("Razer Blade 18", "75pct"),
}

_NON_KEYBOARD_KEYWORDS = (
    "mouse", "deathadder", "viper", "basilisk", "naga", "cobra", "orochi", "mamba", "lancehead",
    "headset", "blackshark", "kraken", "barracuda", "nari", "kaira", "opus", "hammerhead",
    "goliathus", "firefly", "strider", "mousepad", "mat", "base station", "chroma addressable",
    "nommo", "leviathan", "kiyo", "seiren", "wolverine", "raiju", "kitsune", "dock", "dongle",
)
_KEYBOARD_KEYWORDS = (
    "blackwidow", "huntsman", "ornata", "cynosa", "deathstalker", "tartarus", "orbweaver",
    "nostromo", "pro type", "turret", "anansi", "lycosa", "blade", "keyboard", "keypad",
)


def _infer_layout_from_name(name: str) -> str:
    n = (name or "").lower()
    if any(k in n for k in ("orbweaver", "tartarus", "nostromo", "keypad")):
        return "keypad"
    if "mini" in n and ("huntsman" in n or "60%" in n):
        return "60pct"
    if "mini" in n or "65%" in n:
        return "65pct"
    if "75%" in n or "blade" in n:
        return "75pct"
    if "tenkeyless" in n or "tkl" in n or "tournament" in n or "lite" in n and "blackwidow" in n:
        return "tkl"
    if "cynosa lite" in n or "ornata v3 x" in n or "essential" in n:
        return "single_zone"
    return "full"


# ==============================================================================
# CORES & RENDERIZADOR DE MATRIZ 6x22 (ADAPTÁVEL A FULL / TKL / 75% / 65% / 60% / KEYPAD)
# ==============================================================================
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
    layout: str = "full",
) -> list[list[int]]:
    """Calcula a matriz 6x22 de cores BGR para qualquer teclado Razer (Full/TKL/75%/65%/60%)."""
    br = max(0.0, min(1.0, int(brightness) / 100.0))
    spd = 0.4 + (max(1, min(10, int(speed))) * 0.25)
    ef = str(style or "solid").strip().lower()
    grid = [[0 for _ in range(COLS)] for _ in range(ROWS)]

    if br <= 0.001:
        return grid

    p_rgb = primary_rgb
    s_rgb = secondary_rgb
    # Em teclados compactos TKL/65%/60% a largura útil é menor (15..18 cols) — centra efeitos!
    active_cols = 15 if layout in ("60pct", "65pct") else (18 if layout in ("tkl", "75pct") else COLS)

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
        split_c = max(6, active_cols // 2)
        for r in range(ROWS):
            for c in range(COLS):
                grid[r][c] = l_bgr if c < split_c else r_bgr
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
        pulse = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 7.5 * spd))
        for r in range(ROWS):
            for c in range(COLS):
                edge_dist = min(r, ROWS - 1 - r, c // 2, max(0, (active_cols - 1 - c)) // 2)
                is_border = edge_dist == 0
                mix = 1.0 if is_border else (0.35 * pulse)
                rgb = scale_rgb(blend_rgb(s_rgb, p_rgb, mix), br * (0.65 + 0.35 * pulse))
                grid[r][c] = rgb_to_razer_bgr(*rgb)
        return grid

    if ef == "quantum_stars":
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
        beam_col = (0.5 + 0.5 * math.sin(t * 1.9 * spd)) * (active_cols - 1)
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
            row_heat = (ROWS - 1 - r) / float(ROWS - 1)
            for c in range(COLS):
                flick = 0.5 + 0.5 * math.sin(t * 8.0 * spd + c * 1.3 + r * 2.1)
                mix = max(0.0, min(1.0, row_heat * 0.7 + flick * 0.45))
                rgb = scale_rgb(blend_rgb(s_rgb, p_rgb, mix), br * (0.45 + 0.55 * mix))
                grid[r][c] = rgb_to_razer_bgr(*rgb)
        return grid

    if ef == "rainbow_nebula":
        for c in range(COLS):
            hue = ((c / float(active_cols)) + (t * 0.14 * spd)) % 1.0
            rf, gf, bf = colorsys.hsv_to_rgb(hue, 0.92, br)
            bgr = rgb_to_razer_bgr(int(rf * 255), int(gf * 255), int(bf * 255))
            for r in range(ROWS):
                grid[r][c] = bgr
        return grid

    if ef == "health_bar_fkeys":
        bars = telemetry_bars or {}
        top_pct = max(0.0, min(100.0, float(bars.get("primary_pct", 100.0))))
        sub_pct = max(0.0, min(100.0, float(bars.get("secondary_pct", 100.0))))

        # Resto do teclado fica apagado/neutro para que APENAS F1-F12 e 1-0 assumam as cores das barras!
        # F1-F12 (Vida/Casco) -> Cor Primária escolhida pelo utilizador
        # 1-0 (Escudos/O2)    -> Cor Secundária escolhida pelo utilizador
        top_pulse = (0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 7.5 * spd))) if top_pct <= 25.0 else 1.0
        top_bgr = rgb_to_razer_bgr(*scale_rgb(p_rgb, br * top_pulse))
        sub_bgr = rgb_to_razer_bgr(*scale_rgb(s_rgb, br))
        off_bgr = 0

        if layout in ("60pct", "65pct"):
            # Teclados 60%/65% não têm linha F1-F12: usa 1..0 (row 1) para Vida e Q..P (row 2) para Escudos/O2!
            lit_top = int(round((top_pct / 100.0) * 10))
            for idx in range(10):
                grid[1][2 + idx] = top_bgr if idx < lit_top else off_bgr
            lit_sub = int(round((sub_pct / 100.0) * 10))
            for idx in range(10):
                grid[2][2 + idx] = sub_bgr if idx < lit_sub else off_bgr
        else:
            # Teclados Full / TKL / 75%: F1..F12 (row 0, cols 3..14) + 1..0 (row 1, cols 2..11)
            lit_top = int(round((top_pct / 100.0) * 12))
            for idx in range(12):
                grid[0][3 + idx] = top_bgr if idx < lit_top else off_bgr
            lit_sub = int(round((sub_pct / 100.0) * 10))
            for idx in range(10):
                grid[1][2 + idx] = sub_bgr if idx < lit_sub else off_bgr
        return grid

    col = rgb_to_razer_bgr(*scale_rgb(p_rgb, br))
    return [[col for _ in range(COLS)] for _ in range(ROWS)]


def compute_representative_rgb(
    style: str,
    primary_rgb: tuple[int, int, int],
    secondary_rgb: tuple[int, int, int],
    brightness: int,
    t: float,
    speed: int = 5,
    telemetry_bars: Optional[dict] = None,
) -> tuple[int, int, int]:
    """Calcula a cor RGB representativa (para teclados single-zone, HID 90-byte e periféricos)."""
    br = max(0.0, min(1.0, int(brightness) / 100.0))
    spd = 0.4 + (max(1, min(10, int(speed))) * 0.25)
    ef = str(style or "solid").strip().lower()
    if br <= 0.001:
        return (0, 0, 0)
    if ef == "breathing":
        w = 0.20 + 0.80 * (0.5 + 0.5 * math.sin(t * 2.2 * spd))
        return scale_rgb(primary_rgb, br * w)
    if ef == "strobe":
        return scale_rgb(primary_rgb, br) if math.sin(t * 10.0 * spd) > 0.0 else scale_rgb(secondary_rgb, br * 0.15)
    if ef == "police_emergency":
        return scale_rgb(primary_rgb, br) if int(t * 4.5 * spd) % 2 == 0 else scale_rgb(secondary_rgb, br)
    if ef == "wave":
        ph = 0.5 + 0.5 * math.sin(t * 2.8 * spd)
        return scale_rgb(blend_rgb(secondary_rgb, primary_rgb, ph), br)
    if ef == "damage_vignette":
        p = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 7.5 * spd))
        return scale_rgb(blend_rgb(secondary_rgb, primary_rgb, p), br)
    if ef == "quantum_stars":
        tw = 0.5 + 0.5 * math.sin(t * 3.4 * spd)
        return scale_rgb(blend_rgb(primary_rgb, (210, 245, 255), 0.15 + 0.55 * (tw ** 2)), br)
    if ef == "rainbow_nebula":
        rf, gf, bf = colorsys.hsv_to_rgb((t * 0.14 * spd) % 1.0, 0.92, br)
        return (int(rf * 255), int(gf * 255), int(bf * 255))
    if ef == "health_bar_fkeys":
        # Periféricos sem teclas F1-F12 (tapete/keypad/rato) acompanham a Cor Primária escolhida
        return scale_rgb(primary_rgb, br)
    return scale_rgb(primary_rgb, br)


# ==============================================================================
# DETEÇÃO UNIVERSAL DE TECLADOS RAZER (VID 0x1532) + HID LAMPARRAY + HID 90-BYTE
# ==============================================================================
class _RazerGUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class _RazerSPDevIface(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", _RazerGUID), ("Flags", wintypes.DWORD), ("Reserved", ctypes.c_void_p)]


class _RazerHIDAttrs(ctypes.Structure):
    _fields_ = [("Size", wintypes.ULONG), ("VendorID", wintypes.USHORT), ("ProductID", wintypes.USHORT), ("VersionNumber", wintypes.USHORT)]


class _RazerHIDPCaps(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


class _RazerWin32HID:
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    INVALID_HANDLE = ctypes.c_void_p(-1).value
    DIGCF_PRESENT = 0x02
    DIGCF_DEVICEINTERFACE = 0x10

    def __init__(self):
        self.ok = False
        try:
            self.hid = ctypes.WinDLL("hid.dll")
            self.setupapi = ctypes.WinDLL("setupapi.dll")
            self.kernel32 = ctypes.WinDLL("kernel32.dll")

            self.hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_RazerGUID)]
            self.hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_RazerHIDAttrs)]
            self.hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
            self.hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            self.hid.HidD_GetProductString.restype = wintypes.BOOLEAN
            self.hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
            self.hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
            self.hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
            self.hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RazerHIDPCaps)]
            self.hid.HidP_GetCaps.restype = ctypes.c_long
            self.hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            self.hid.HidD_GetFeature.restype = wintypes.BOOLEAN
            self.hid.HidD_SetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            self.hid.HidD_SetFeature.restype = wintypes.BOOLEAN

            self.setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_RazerGUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
            self.setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
            self.setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_RazerGUID), wintypes.DWORD, ctypes.POINTER(_RazerSPDevIface)]
            self.setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
            self.setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RazerSPDevIface), ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
            self.setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
            self.setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

            self.kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            self.kernel32.CreateFileW.restype = wintypes.HANDLE
            self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            self.ok = True
        except Exception:
            self.ok = False


_WIN32_HID = _RazerWin32HID()


def detect_razer_devices() -> dict:
    """
    Deteta TODOS os teclados, keypads e periféricos Razer conectados via USB HID (VID 0x1532),
    identificando o modelo, layout (Full/TKL/75%/65%/60%/Keypad) e suporte USB HID LampArray!
    """
    result = {"keyboards": [], "peripherals": []}
    if not _WIN32_HID.ok:
        return result

    guid = _RazerGUID()
    _WIN32_HID.hid.HidD_GetHidGuid(ctypes.byref(guid))
    hdev = _WIN32_HID.setupapi.SetupDiGetClassDevsW(
        ctypes.byref(guid), None, None, _WIN32_HID.DIGCF_PRESENT | _WIN32_HID.DIGCF_DEVICEINTERFACE
    )
    if not hdev or hdev == _WIN32_HID.INVALID_HANDLE:
        return result

    by_pid: dict[int, dict] = {}
    try:
        idx = 0
        while True:
            iface = _RazerSPDevIface()
            iface.cbSize = ctypes.sizeof(iface)
            if not _WIN32_HID.setupapi.SetupDiEnumDeviceInterfaces(hdev, None, ctypes.byref(guid), idx, ctypes.byref(iface)):
                break
            idx += 1
            req = wintypes.DWORD(0)
            _WIN32_HID.setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(iface), None, 0, ctypes.byref(req), None)
            if req.value <= 4:
                continue
            buf = ctypes.create_string_buffer(req.value)
            struct.pack_into("<I", buf, 0, 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)
            if not _WIN32_HID.setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(iface), buf, req.value, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)

            h = _WIN32_HID.kernel32.CreateFileW(path, 0, _WIN32_HID.FILE_SHARE_READ | _WIN32_HID.FILE_SHARE_WRITE, None, _WIN32_HID.OPEN_EXISTING, 0, None)
            if not h or h == _WIN32_HID.INVALID_HANDLE:
                continue
            try:
                attrs = _RazerHIDAttrs()
                attrs.Size = ctypes.sizeof(attrs)
                if not _WIN32_HID.hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
                    continue
                vid = int(attrs.VendorID)
                pid = int(attrs.ProductID)

                up, usage, flen = 0, 0, 0
                pp = ctypes.c_void_p(0)
                if _WIN32_HID.hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                    caps = _RazerHIDPCaps()
                    if _WIN32_HID.hid.HidP_GetCaps(pp, ctypes.byref(caps)) == 0x00110000:
                        up = int(caps.UsagePage)
                        usage = int(caps.Usage)
                        flen = int(caps.FeatureReportByteLength)
                    _WIN32_HID.hid.HidD_FreePreparsedData(pp)

                # Aceita TODOS os dispositivos Razer (VID 0x1532) E qualquer teclado USB HID LampArray (UP 0x59) de outras marcas!
                if vid != RAZER_VID and up != 0x59:
                    continue

                pbuf = ctypes.create_unicode_buffer(128)
                prod = pbuf.value.strip() if _WIN32_HID.hid.HidD_GetProductString(h, pbuf, ctypes.sizeof(pbuf)) else ""

                dev_key = (vid, pid)
                rec = by_pid.get(dev_key)
                if not rec:
                    cat = RAZER_KEYBOARD_PIDS.get(pid) if vid == RAZER_VID else None
                    name = prod or (cat[0] if cat else f"USB Keyboard (VID {vid:04X}:PID {pid:04X})")
                    layout = cat[1] if cat else _infer_layout_from_name(name)
                    rec = {
                        "vid": vid,
                        "pid": pid,
                        "pid_hex": f"{pid:04X}",
                        "name": name,
                        "layout": layout,
                        "in_kb_catalog": cat is not None,
                        "has_kb_usage": False,
                        "has_lamparray": False,
                        "lamparray_path": "",
                        "lamparray_flen": 0,
                        "lamp_count": 0,
                        "lamp_kind": 0,
                        "feature90_path": "",
                        "feature90_paths": [],
                    }
                    by_pid[dev_key] = rec
                elif prod and rec["name"].startswith(("Razer USB", "USB Keyboard")):
                    rec["name"] = prod
                    if not rec["in_kb_catalog"]:
                        rec["layout"] = _infer_layout_from_name(prod)

                if up == 0x01 and usage == 0x06:
                    rec["has_kb_usage"] = True
                if vid == RAZER_VID and flen == 91:
                    if path not in rec["feature90_paths"]:
                        rec["feature90_paths"].append(path)
                    if not rec["feature90_path"]:
                        rec["feature90_path"] = path
                if up == 0x59:
                    rec["has_lamparray"] = True
                    rec["lamparray_path"] = path
                    rec["lamparray_flen"] = max(16, flen)
                    # Lê LampCount + LampArrayKind de forma segura
                    h_la = _WIN32_HID.kernel32.CreateFileW(
                        path, _WIN32_HID.GENERIC_READ | _WIN32_HID.GENERIC_WRITE,
                        _WIN32_HID.FILE_SHARE_READ | _WIN32_HID.FILE_SHARE_WRITE, None, _WIN32_HID.OPEN_EXISTING, 0, None
                    )
                    if h_la and h_la != _WIN32_HID.INVALID_HANDLE:
                        try:
                            fbuf = ctypes.create_string_buffer(max(32, flen))
                            fbuf[0] = 1
                            if _WIN32_HID.hid.HidD_GetFeature(h_la, fbuf, max(32, flen)):
                                lc = struct.unpack_from("<H", fbuf, 1)[0]
                                if 1 <= lc <= 1024:
                                    rec["lamp_count"] = lc
                                if len(fbuf) >= 19:
                                    rec["lamp_kind"] = struct.unpack_from("<I", fbuf, 15)[0]
                        except Exception:
                            pass
                        finally:
                            _WIN32_HID.kernel32.CloseHandle(h_la)
            finally:
                _WIN32_HID.kernel32.CloseHandle(h)
    finally:
        _WIN32_HID.setupapi.SetupDiDestroyDeviceInfoList(hdev)

    for rec in by_pid.values():
        nlow = rec["name"].lower()
        # Para marcas não-Razer, só aceita se for explicitamente LampArrayKind == 1 (Teclado) — NUNCA monitores Philips!
        if rec["vid"] != RAZER_VID:
            if rec["lamp_kind"] != 1:
                continue
            is_kb = True
        else:
            is_non_kb = any(k in nlow for k in _NON_KEYBOARD_KEYWORDS) and not any(k in nlow for k in _KEYBOARD_KEYWORDS)
            is_kb = (
                rec["in_kb_catalog"]
                or rec["lamp_kind"] == 1
                or any(k in nlow for k in _KEYBOARD_KEYWORDS)
                or (rec["has_kb_usage"] and not is_non_kb)
            )
        # Ordena interfaces 90-byte priorizando MI_02 (controlo RGB oficial Razer) -> MI_01 -> MI_03 -> MI_00
        def _mi_rank(p: str) -> int:
            pl = (p or "").lower()
            if "mi_02" in pl:
                return 0
            if "mi_01" in pl:
                return 1
            if "mi_03" in pl:
                return 2
            if "mi_00" in pl:
                return 3
            return 4

        f90_sorted = sorted(rec["feature90_paths"], key=_mi_rank)
        f90_primary = f90_sorted[0] if f90_sorted else rec["feature90_path"]
        summary = {
            "vid_hex": f"{rec['vid']:04X}",
            "pid_hex": rec["pid_hex"],
            "name": rec["name"],
            "layout": rec["layout"],
            "has_lamparray": rec["has_lamparray"],
            "lamp_count": rec["lamp_count"],
            "_lamparray_path": rec["lamparray_path"],
            "_lamparray_flen": rec["lamparray_flen"],
            "_feature90_path": f90_primary,
            "_feature90_paths": f90_sorted,
        }
        if is_kb:
            result["keyboards"].append(summary)
        elif rec["vid"] == RAZER_VID:
            result["peripherals"].append({
                "vid_hex": f"{rec['vid']:04X}",
                "pid_hex": rec["pid_hex"],
                "name": rec["name"],
                "layout": "peripheral",
                "has_lamparray": rec["has_lamparray"],
                "_feature90_path": f90_primary,
                "_feature90_paths": f90_sorted,
            })

    # Prioriza teclados completos/TKL/60% antes de keypads (Orbweaver/Tartarus)
    result["keyboards"].sort(key=lambda x: (1 if x["layout"] == "keypad" else 0, 0 if x["has_lamparray"] else 1, x["name"]))
    return result


class _RazerHIDLampArrayWriter:
    """Controlador direto HID LampArray (UP 0x59) com RID=4 (LampMultiUpdate) + fallback RID=5."""

    def __init__(self):
        self.handle = None
        self.flen = 64
        self.lamp_count = 88
        self.name = ""

    def connect(self, kb_info: dict) -> bool:
        self.close()
        path = kb_info.get("_lamparray_path", "")
        if not path or not _WIN32_HID.ok:
            return False
        h = _WIN32_HID.kernel32.CreateFileW(
            path, _WIN32_HID.GENERIC_READ | _WIN32_HID.GENERIC_WRITE,
            _WIN32_HID.FILE_SHARE_READ | _WIN32_HID.FILE_SHARE_WRITE, None, _WIN32_HID.OPEN_EXISTING, 0, None
        )
        if not h or h == _WIN32_HID.INVALID_HANDLE:
            h = _WIN32_HID.kernel32.CreateFileW(
                path, 0,
                _WIN32_HID.FILE_SHARE_READ | _WIN32_HID.FILE_SHARE_WRITE, None, _WIN32_HID.OPEN_EXISTING, 0, None
            )
        if not h or h == _WIN32_HID.INVALID_HANDLE:
            return False
        self.handle = h
        self.flen = max(51, int(kb_info.get("_lamparray_flen", 64) or 64))
        self.lamp_count = max(1, int(kb_info.get("lamp_count", 88) or 88))
        self.name = kb_info.get("name", "USB HID LampArray")
        self._set_autonomous(False)
        return True

    def _send_feature(self, payload: bytes) -> bool:
        if not self.handle:
            return False
        buf = bytearray(self.flen)
        buf[:len(payload)] = payload[:self.flen]
        cbuf = ctypes.create_string_buffer(bytes(buf), self.flen)
        return bool(_WIN32_HID.hid.HidD_SetFeature(self.handle, cbuf, self.flen))

    def _set_autonomous(self, auto: bool):
        self._send_feature(struct.pack("<BB", 6, 1 if auto else 0))

    def push_zones(self, rgb_zones: list[tuple[int, int, int]]) -> bool:
        if not self.handle or not rgb_zones:
            return False
        nz = len(rgb_zones)
        per = max(1, self.lamp_count // nz)
        # Usa RID=4 (LampMultiUpdate, lotes de 8 LEDs) — padrão oficial Windows Dynamic Lighting
        ok = True
        total = min(self.lamp_count, 256)
        for start in range(0, total, 8):
            cnt = min(8, total - start)
            is_last = (start + cnt >= total)
            pkt = bytearray(self.flen)
            pkt[0] = 4
            pkt[1] = cnt
            pkt[2] = 1 if is_last else 0
            for i in range(cnt):
                lid = start + i
                z_idx = min(nz - 1, lid // per)
                r, g, b = rgb_zones[z_idx]
                struct.pack_into("<H", pkt, 3 + i * 2, lid)
                pkt[19 + i * 4:19 + i * 4 + 4] = bytes([
                    max(0, min(255, int(r))),
                    max(0, min(255, int(g))),
                    max(0, min(255, int(b))),
                    255,
                ])
            if not self._send_feature(bytes(pkt)):
                ok = False
                break
        if ok:
            return True
        # Fallback RID=5 (LampRangeUpdate)
        ok5 = True
        for i, (r, g, b) in enumerate(rgb_zones):
            start_id = i * per
            end_id = (self.lamp_count - 1) if i == nz - 1 else min(self.lamp_count - 1, start_id + per - 1)
            flags = 1 if i == nz - 1 else 0
            pkt = struct.pack("<BBHHBBBB", 5, flags, start_id, end_id, max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))), 255)
            ok5 = self._send_feature(pkt) and ok5
        return ok5

    def close(self):
        if self.handle:
            try:
                self._set_autonomous(True)
            except Exception:
                pass
            try:
                _WIN32_HID.kernel32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None


class _RazerDirect90ByteWriter:
    """
    Controlador USB HID 90-byte Nativo Razer (estilo OpenRazer — funciona SEM Razer Synapse!):
    - Abre com dwDesiredAccess=0 (obrigatório no Windows para interfaces HID de rato/teclado MI_02!).
    - Auto-deteta tx_id (0x1F/0x3F/0xFF) e protocolo exato via firmware reply (status == 0x02):
      * 'ext_perkey':  Teclados modernos (BlackWidow V2/V3/V4, Huntsman, Ornata, Cynosa V2, DeathStalker V2) -> Matriz Per-Key 6x18/6x22 + Static!
      * 'ext_static_5': Extended Matrix Static em LED 0x05 (Backlight)
      * 'ext_static_0': Extended Matrix Static em LED 0x00 (Tapetes Goliathus Extended Chroma, Bases, etc.)
      * 'legacy':       Protocolo Legacy 0x03/0x0A (Orbweaver, BlackWidow V1, DeathStalker Chroma)
    """

    def __init__(self):
        self.handle = None
        self.name = ""
        self.layout = "full"
        self.is_peripheral = False
        self.tx_id = 0x1F
        self.custom_tx_id = 0x3F
        self.proto = "ext_static_5"
        self.matrix_cols = 22

    @staticmethod
    def _build_razer_pkt(tx_id: int, cmd_class: int, cmd_id: int, args: bytes) -> bytes:
        pkt = bytearray(91)  # Byte 0 = Report ID 0x00 + 90-byte Razer report
        pkt[1] = 0x00  # status
        pkt[2] = tx_id & 0xFF
        pkt[3] = 0x00
        pkt[4] = 0x00
        pkt[5] = 0x00
        pkt[6] = len(args) & 0xFF
        pkt[7] = cmd_class & 0xFF
        pkt[8] = cmd_id & 0xFF
        pkt[9:9 + len(args)] = args
        crc = 0
        for b in pkt[3:89]:
            crc ^= b
        pkt[89] = crc
        pkt[90] = 0x00
        return bytes(pkt)

    def _xfer(self, tx_id: int, cmd_class: int, cmd_id: int, args: bytes, wait_reply: bool = True) -> tuple[bool, int]:
        if not self.handle:
            return False, 0
        raw = self._build_razer_pkt(tx_id, cmd_class, cmd_id, args)
        cbuf = ctypes.create_string_buffer(raw, 91)
        if not _WIN32_HID.hid.HidD_SetFeature(self.handle, cbuf, 91):
            return False, 0
        if not wait_reply:
            return True, 0x02
        time.sleep(0.018)
        rbuf = ctypes.create_string_buffer(91)
        if not _WIN32_HID.hid.HidD_GetFeature(self.handle, rbuf, 91):
            return True, 0
        return True, int(rbuf[1][0]) if isinstance(rbuf[1], bytes) else int(rbuf[1])

    def _open_hid_handle(self, path: str):
        # CRÍTICO NO WINDOWS: interfaces HID de teclado/rato (MI_02) exigem dwDesiredAccess = 0 para HidD_SetFeature!
        h = _WIN32_HID.kernel32.CreateFileW(
            path, 0,
            _WIN32_HID.FILE_SHARE_READ | _WIN32_HID.FILE_SHARE_WRITE, None, _WIN32_HID.OPEN_EXISTING, 0, None
        )
        if not h or h == _WIN32_HID.INVALID_HANDLE:
            h = _WIN32_HID.kernel32.CreateFileW(
                path, _WIN32_HID.GENERIC_READ | _WIN32_HID.GENERIC_WRITE,
                _WIN32_HID.FILE_SHARE_READ | _WIN32_HID.FILE_SHARE_WRITE, None, _WIN32_HID.OPEN_EXISTING, 0, None
            )
        if not h or h == _WIN32_HID.INVALID_HANDLE:
            return None
        return h

    def connect(self, dev_info: dict) -> bool:
        self.close()
        if not _WIN32_HID.ok:
            return False
        cand_paths = list(dev_info.get("_feature90_paths") or [])
        single_p = dev_info.get("_feature90_path", "")
        if single_p and single_p not in cand_paths:
            cand_paths.append(single_p)
        if not cand_paths:
            return False

        self.name = dev_info.get("name", "Razer USB HID")
        self.layout = str(dev_info.get("layout", "full") or "full")
        self.is_peripheral = (self.layout == "peripheral")
        self.matrix_cols = 15 if self.layout in ("60pct", "65pct") else (18 if self.layout in ("tkl", "75pct") else 22)
        pid_hex = str(dev_info.get("pid_hex", "") or "").upper()
        # BlackWidow Chroma V1 / TE / X / V2 / Orbweaver / DeathStalker Chroma usam protocolo Standard Matrix (0x03)
        is_known_legacy_kb = pid_hex in ("0113", "011C", "0203", "0204", "0207", "0208", "0209", "0211", "0214", "0216", "0217", "021A", "021E", "021F", "0221", "0223", "0224")

        fallback_handle = None
        for path in cand_paths:
            h = self._open_hid_handle(path)
            if not h:
                continue
            self.handle = h
            if fallback_handle is None:
                fallback_handle = h

            # 1. Auto-probe do tx_id (0x3F primeiro p/ Goliathus/V2/V3/Huntsman, 0x1F p/ V3 TKL, 0xFF p/ BW TE V1!)
            tx_order = (0xFF, 0x3F, 0x1F) if is_known_legacy_kb else (0x3F, 0x1F, 0xFF)
            detected_tx = None
            for tx in tx_order:
                ok, st = self._xfer(tx, 0x00, 0x81, bytes([0x00, 0x00]), wait_reply=True)
                if ok and st == 0x02:
                    detected_tx = tx
                    break

            # Alguns teclados Legacy (ex: BlackWidow TE) não respondem a 0x00,0x81 mas aceitam 0x03 diretamente!
            probe_txs = [detected_tx] if detected_tx is not None else list(tx_order)

            for tx in probe_txs:
                self.tx_id = tx
                self.custom_tx_id = tx

                # A. Periféricos / Tapetes (ex.: Razer Goliathus Extended Chroma 0x0C02, Firefly V2, Bases):
                #    Exige tx_id=0x3F + brilho 0x0F,0x04 [0x01,0x00,0xFF] + Custom Frame 1-LED (0x0F,0x03 + 0x0F,0x02 0x08)!
                if self.is_peripheral:
                    for ptx in (0x3F, tx, 0x1F, 0xFF):
                        _, st_br = self._xfer(ptx, 0x0F, 0x04, bytes([0x01, 0x00, 0xFF]), wait_reply=True)
                        probe_1led = bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0, 210, 255]) + bytes(63)
                        _, st_c1 = self._xfer(ptx, 0x0F, 0x03, probe_1led, wait_reply=True)
                        _, st_ca = self._xfer(ptx, 0x0F, 0x02, bytes([0x00, 0x00, 0x08]) + bytes(9), wait_reply=True)
                        if st_c1 == 0x02 and st_ca == 0x02:
                            self.tx_id = ptx
                            self.custom_tx_id = ptx
                            self.proto = "ext_periph_custom"
                            if fallback_handle and fallback_handle != h:
                                _WIN32_HID.kernel32.CloseHandle(fallback_handle)
                            return True
                        _, st_ext0 = self._xfer(ptx, 0x0F, 0x02, bytes([0x01, 0x00, 0x01, 0x00, 0x00, 0x01, 0, 210, 255]), wait_reply=True)
                        if st_ext0 == 0x02 or st_br == 0x02:
                            self.tx_id = ptx
                            self.custom_tx_id = ptx
                            self.proto = "ext_static_0"
                            if fallback_handle and fallback_handle != h:
                                _WIN32_HID.kernel32.CloseHandle(fallback_handle)
                            return True

                # B. Teclados Modernos Extended Matrix (BlackWidow V3/V4, Huntsman, Ornata V2/V3, Cynosa V2, BW TE rev. Extended)
                if not self.is_peripheral:
                    _, st_ext5 = self._xfer(tx, 0x0F, 0x84, bytes([0x01, 0x05, 0x00]), wait_reply=True)
                    if st_ext5 == 0x02:
                        # Garante brilho de hardware a 100% (a escala de brilho é aplicada nos valores RGB!)
                        self._xfer(tx, 0x0F, 0x04, bytes([0x01, 0x05, 0xFF]), wait_reply=False)
                        if self.layout not in ("keypad", "single_zone"):
                            # Testa suporte Per-Key Custom Row (0x0F, 0x03 com data_size 0x47 = 71 bytes)
                            row_tx = 0x1F if self._xfer(0x1F, 0x0F, 0x03, bytes([0x00, 0x00, 0, 0, self.matrix_cols - 1]) + bytes(66), wait_reply=True)[1] == 0x02 else tx
                            _, st_pk = self._xfer(row_tx, 0x0F, 0x03, bytes([0x00, 0x00, 0, 0, self.matrix_cols - 1]) + bytes(66), wait_reply=True)
                            if st_pk == 0x02:
                                self.tx_id = row_tx
                                self.proto = "ext_perkey"
                                self.custom_tx_id = row_tx
                                for ctx in (0x3F, tx, row_tx):
                                    _, st_cf = self._xfer(ctx, 0x0F, 0x02, bytes([0x00, 0x00, 0x08]) + bytes(9), wait_reply=True)
                                    if st_cf == 0x02:
                                        self.custom_tx_id = ctx
                                        break
                            else:
                                self.proto = "ext_static_5"
                        else:
                            self.proto = "ext_static_5"
                        if fallback_handle and fallback_handle != h:
                            _WIN32_HID.kernel32.CloseHandle(fallback_handle)
                        return True

                # C. Teclados Legacy / Standard Matrix (BlackWidow Tournament Edition Chroma 0x0209, BW X TE 0x021A,
                #    BW TE V2 0x0223/0x0224, BW Chroma V1 0x0203, BW V2 0x0221, Ornata Chroma 0x021E, Orbweaver 0x0113/0x0207)
                _, st_leg_br = self._xfer(tx, 0x03, 0x83, bytes([0x01, 0x05, 0x00]), wait_reply=True)
                _, st_leg_st = self._xfer(tx, 0x03, 0x0A, bytes([0x06, 0, 210, 255]), wait_reply=True) if st_leg_br != 0x02 else (True, 0x02)
                if st_leg_br == 0x02 or st_leg_st == 0x02:
                    # Garante brilho de hardware a 100% no controlador Legacy
                    self._xfer(tx, 0x03, 0x03, bytes([0x01, 0x05, 0xFF]), wait_reply=False)
                    if not self.is_peripheral and self.layout not in ("keypad", "single_zone"):
                        # Testa Per-Key Standard Matrix (0x03, 0x0B = 70 bytes + 0x03, 0x0A [0x05, 0x00])
                        probe_lrow = bytes([0xFF, 0, 0, self.matrix_cols - 1]) + bytes(66)
                        _, st_lpk = self._xfer(tx, 0x03, 0x0B, probe_lrow, wait_reply=True)
                        _, st_lca = self._xfer(tx, 0x03, 0x0A, bytes([0x05, 0x00]), wait_reply=True)
                        if st_lpk == 0x02 and st_lca == 0x02:
                            self.proto = "legacy_perkey"
                        else:
                            self.proto = "legacy"
                    else:
                        self.proto = "legacy"
                    if fallback_handle and fallback_handle != h:
                        _WIN32_HID.kernel32.CloseHandle(fallback_handle)
                    return True

            if h != fallback_handle:
                _WIN32_HID.kernel32.CloseHandle(h)

        # Fallback seguro caso o firmware não tenha respondido ao GetFeature (mantém handle aberto na melhor MI_xx)
        if fallback_handle is None:
            return False
        self.handle = fallback_handle
        if is_known_legacy_kb:
            self.tx_id = 0xFF
            self.custom_tx_id = 0xFF
            self.proto = "legacy"
        elif self.is_peripheral:
            self.tx_id = 0x3F
            self.custom_tx_id = 0x3F
            self.proto = "ext_periph_custom"
        else:
            self.tx_id = 0x3F
            self.custom_tx_id = 0x3F
            self.proto = "ext_static_5"
        return True

    def push_solid(self, r: int, g: int, b: int) -> bool:
        if not self.handle:
            return False
        rc, gc, bc = max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b)))
        if self.proto == "ext_periph_custom":
            # Goliathus Extended Chroma (0x0C02) e tapetes Extended: Custom Frame 1-LED em RAM volátil (tx_id=0x3F)!
            row_args = bytes([0x00, 0x00, 0x00, 0x00, 0x00, rc, gc, bc]) + bytes(63)
            ok1, _ = self._xfer(self.tx_id, 0x0F, 0x03, row_args, wait_reply=False)
            time.sleep(0.0025)
            ok2, _ = self._xfer(self.custom_tx_id, 0x0F, 0x02, bytes([0x00, 0x00, 0x08]) + bytes(9), wait_reply=False)
            return ok1 and ok2
        if self.proto in ("ext_perkey", "ext_static_5"):
            ok, _ = self._xfer(self.custom_tx_id, 0x0F, 0x02, bytes([0x00, 0x05, 0x01, 0x00, 0x00, 0x01, rc, gc, bc]), wait_reply=False)
            return ok
        if self.proto == "ext_static_0":
            ok, _ = self._xfer(self.tx_id, 0x0F, 0x02, bytes([0x01, 0x00, 0x01, 0x00, 0x00, 0x01, rc, gc, bc]), wait_reply=False)
            return ok
        if self.proto in ("legacy", "legacy_perkey"):
            ok, _ = self._xfer(self.tx_id, 0x03, 0x0A, bytes([0x06, rc, gc, bc]), wait_reply=False)
            return ok
        ok, _ = self._xfer(self.tx_id, 0x0F, 0x02, bytes([0x00, 0x05, 0x01, 0x00, 0x00, 0x01, rc, gc, bc]), wait_reply=False)
        return ok

    def push_matrix(self, mat_bgr: list[list[int]]) -> bool:
        """
        Envia matriz Per-Key completa (6 linhas x 18/22 colunas) diretamente por USB 90-byte sem Synapse!
        Suporta AMBAS as gerações de teclados Razer:
          - Extended Matrix (BlackWidow V3/V4, Huntsman, Ornata V2/V3): 0x0F,0x03 (71B) + 0x0F,0x02 (12B ZERO_LED)
          - Standard/Legacy Matrix (BlackWidow TE Chroma 0x0209, BW X TE 0x021A, BW Chroma V1/V2): 0x03,0x0B (70B) + 0x03,0x0A [0x05,0x00]
        """
        if not self.handle or self.proto not in ("ext_perkey", "legacy_perkey"):
            return False
        n_cols = self.matrix_cols
        for r_idx in range(min(ROWS, len(mat_bgr))):
            row = mat_bgr[r_idx]
            rgb_bytes = bytearray(66)
            for c_idx in range(n_cols):
                bgr = int(row[c_idx]) if c_idx < len(row) else 0
                rgb_bytes[c_idx * 3] = bgr & 0xFF
                rgb_bytes[c_idx * 3 + 1] = (bgr >> 8) & 0xFF
                rgb_bytes[c_idx * 3 + 2] = (bgr >> 16) & 0xFF
            if self.proto == "legacy_perkey":
                args = bytes([0xFF, r_idx, 0, n_cols - 1]) + bytes(rgb_bytes)
                ok, _ = self._xfer(self.tx_id, 0x03, 0x0B, args, wait_reply=False)
            else:
                args = bytes([0x00, 0x00, r_idx, 0, n_cols - 1]) + bytes(rgb_bytes)
                ok, _ = self._xfer(self.tx_id, 0x0F, 0x03, args, wait_reply=False)
            if not ok:
                return False
            time.sleep(0.003)
        if self.proto == "legacy_perkey":
            ok, _ = self._xfer(self.tx_id, 0x03, 0x0A, bytes([0x05, 0x00]), wait_reply=False)
        else:
            ok, _ = self._xfer(self.custom_tx_id, 0x0F, 0x02, bytes([0x00, 0x00, 0x08]) + bytes(9), wait_reply=False)
        return ok

    def close(self):
        if self.handle:
            try:
                _WIN32_HID.kernel32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None


class _RazerOpenRGBClient:
    """Fallback OpenRGB TCP SDK (127.0.0.1:6742) para qualquer teclado Razer gerido pelo OpenRGB."""

    def __init__(self, host: str = "127.0.0.1", port: int = 6742):
        self.host = host
        self.port = port
        self.sock: Optional[socket.socket] = None
        self.dev_count = 0

    def connect(self) -> bool:
        self.close()
        try:
            s = socket.create_connection((self.host, self.port), timeout=0.8)
            s.settimeout(0.8)
            self.sock = s
            s.sendall(b"ORGB" + struct.pack("<III", 0, 50, 19) + b"SC_HOTAS_Commander\x00")
            s.sendall(b"ORGB" + struct.pack("<III", 0, 0, 0))
            hdr = s.recv(16)
            if len(hdr) == 16 and hdr[:4] == b"ORGB":
                _, _, ln = struct.unpack("<III", hdr[4:])
                data = s.recv(ln) if ln > 0 else b""
                self.dev_count = struct.unpack("<I", data[:4])[0] if len(data) >= 4 else 0
            return self.dev_count > 0
        except Exception:
            self.close()
            return False

    def push_solid(self, r: int, g: int, b: int) -> bool:
        if not self.sock or self.dev_count <= 0:
            return False
        try:
            n_leds = 120
            cbytes = struct.pack("<BBBB", r, g, b, 0) * n_leds
            body = struct.pack("<IH", 2 + len(cbytes), n_leds) + cbytes
            for idx in range(min(6, self.dev_count)):
                self.sock.sendall(b"ORGB" + struct.pack("<III", idx, 1050, len(body)) + body)
            return True
        except Exception:
            self.close()
            return False

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.dev_count = 0


# ==============================================================================
# CONTROLADOR UNIVERSAL RAZER CHROMA (SYNAPSE 3/4 + HID LAMPARRAY + USB + OPENRGB)
# ==============================================================================
class RazerChromaController:
    """Controlador universal para TODOS os teclados Razer com 4 backends automáticos."""

    def __init__(self, initial_settings: Optional[dict] = None):
        cfg = initial_settings or {}
        self.enabled: bool = bool(cfg.get("enabled", True))
        self.mode: str = str(cfg.get("mode", "razer_usb") or "razer_usb").strip().lower()
        self.sync_other_devices: bool = bool(cfg.get("sync_other_devices", True))
        self.manual_style: str = str(cfg.get("style", "health_bar_fkeys") or "solid")
        self.manual_color: str = str(cfg.get("color", "#00D2FF") or "#00D2FF").upper()
        self.manual_secondary: str = str(cfg.get("secondary_color", "#0044AA") or "#0044AA").upper()
        self.brightness: int = max(0, min(100, int(cfg.get("brightness", 85))))
        self.speed: int = max(1, min(10, int(cfg.get("speed", 5))))

        self._lock = threading.Lock()
        self._session_uri: str = ""
        self._active_backend: str = ""
        self._synapse_static_only: bool = False
        self._connected: bool = False
        self._status_msg: str = "A procurar teclado Razer (Synapse 3/4 / USB HID)..."
        self._last_connect_try: float = 0.0
        self._last_heartbeat_ts: float = 0.0

        self._lamparray_writers: list[_RazerHIDLampArrayWriter] = []
        self._razer90_writers: list[_RazerDirect90ByteWriter] = []
        self._openrgb_client = _RazerOpenRGBClient()
        self._last_push_ts: float = 0.0
        self._last_auto_reassert_ts: float = 0.0
        self._last_synapse_check_ts: float = 0.0
        self._rgb_conflicts: list[dict] = []

        self._detected_keyboards: list[dict] = []
        self._detected_peripherals: list[dict] = []
        self._active_kb_name: str = ""
        self._active_kb_layout: str = "full"

        # Estado de efeito ativo
        self._active_style: str = self.manual_style
        self._active_color: str = self.manual_color
        self._active_secondary: str = self.manual_secondary
        self._active_brightness: int = self.brightness
        self._active_speed: int = self.speed
        self._active_rule_label: str = "Manual"
        self._telemetry_bars: dict = {"primary_pct": 100.0, "secondary_pct": 100.0}
        self._dirty: bool = True

        self.on_status_change: Optional[Callable[[dict], None]] = None
        self._refresh_detected_hardware()

        self._stop_evt = threading.Event()
        self._thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._thread.start()

    def _refresh_detected_hardware(self):
        det = detect_razer_devices()
        conflicts = detect_rgb_conflicts()
        with self._lock:
            self._detected_keyboards = det["keyboards"]
            self._detected_peripherals = det["peripherals"]
            self._rgb_conflicts = conflicts
            if det["keyboards"]:
                self._active_kb_name = det["keyboards"][0]["name"]
                self._active_kb_layout = det["keyboards"][0]["layout"]
            else:
                self._active_kb_name = ""
                self._active_kb_layout = "full"

    def _http_json(self, method: str, url: str, payload: Optional[dict] = None, timeout: float = 1.2) -> Optional[dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        ctx = None
        if url.startswith("https://"):
            ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read().decode("utf-8", errors="ignore").strip()
            return json.loads(raw) if raw else {}

    def _connect_synapse(self) -> bool:
        payload = {
            "title": "SC COMMANDER",
            "description": "Telemetria Star Citizen em tempo real para TODOS os Teclados Razer Chroma",
            "author": {
                "name": "SC COMMANDER",
                "contact": "https://github.com/tiagofcustodio/Sc-commander-warthog",
            },
            "device_supported": ["keyboard", "mouse", "headset", "mousepad", "keypad", "chromalink"],
            "category": "game",
        }
        for sdk_url in CHROMA_SDK_URLS:
            try:
                res = self._http_json("POST", sdk_url, payload, timeout=1.4)
                uri = str((res or {}).get("uri", "") or "").strip()
                if uri:
                    self._session_uri = uri
                    self._active_backend = "synapse"
                    self._synapse_static_only = False
                    self._connected = True
                    self._last_heartbeat_ts = time.time()
                    kb_lbl = f" — {self._active_kb_name} ({self._active_kb_layout.upper()})" if self._active_kb_name else ""
                    self._status_msg = f"Razer Synapse Chroma SDK ativo{kb_lbl}"
                    self._dirty = True
                    self._notify_status()
                    return True
            except Exception:
                continue
        return False

    def _open_razer90_writers(self, kbs: list[dict], periphs: list[dict]) -> tuple[list[_RazerDirect90ByteWriter], list[str]]:
        writers90: list[_RazerDirect90ByteWriter] = []
        names90: list[str] = []
        targets = list(kbs) + list(periphs)
        for dev in targets:
            if dev.get("_feature90_path") or dev.get("_feature90_paths"):
                w90 = _RazerDirect90ByteWriter()
                if w90.connect(dev):
                    writers90.append(w90)
                    tag = (
                        "Per-Key" if w90.proto in ("ext_perkey", "legacy_perkey")
                        else ("Legacy" if w90.proto == "legacy" else ("Custom USB" if w90.proto == "ext_periph_custom" else "USB"))
                    )
                    names90.append(f"{dev['name']} [{tag}]")
        return writers90, names90

    def _connect_session(self) -> bool:
        self._disconnect_session(notify=False)
        self._refresh_detected_hardware()
        mode = self.mode
        kbs = list(self._detected_keyboards)
        periphs = list(self._detected_peripherals)
        synapse_alive = _is_synapse_running()

        # 1. Modo Synapse explícito (apenas se o utilizador escolher manualmente Synapse)
        if mode == "synapse":
            if not synapse_alive:
                self._status_msg = "Razer Synapse está fechado (SynapseOnline=0). Abre o Razer Synapse OU usa 'USB HID Direto Razer'!"
                self._notify_status()
                return False
            if self._connect_synapse():
                return True
            self._status_msg = "Razer Synapse Chroma SDK não detetado (porta 54235 offline — ativa Chroma Connect ou usa USB Direto)."
            self._notify_status()
            return False

        # 2. PRIORIDADE MÁXIMA (razer_usb / auto / hid_lamparray):
        #    Protocolo USB HID 90-byte Direto Razer (Per-Key Extended + Legacy BW TE + Keypad + Tapete Goliathus)
        #    Sobrepõe-se a Razer Synapse, Wallpaper Engine, MSI Mystic Light e Windows Dynamic Lighting!
        if mode in ("razer_usb", "auto", "hid_lamparray"):
            writers90, names90 = self._open_razer90_writers(kbs, periphs)
            connected_90_names = {w.name for w in writers90}
            non_razer_la: list[_RazerHIDLampArrayWriter] = []
            la_names: list[str] = []
            for kb in kbs:
                if kb.get("has_lamparray") and kb.get("name") not in connected_90_names:
                    w = _RazerHIDLampArrayWriter()
                    if w.connect(kb):
                        non_razer_la.append(w)
                        la_names.append(f"{kb['name']} ({kb.get('lamp_count', 88)} LEDs)")
            if writers90 or non_razer_la:
                self._razer90_writers = writers90
                self._lamparray_writers = non_razer_la
                self._active_backend = "razer_usb" if writers90 else "hid_lamparray"
                self._connected = True
                all_names = names90 + la_names
                self._status_msg = f"USB HID Direto Ativo (Prioridade Total): {', '.join(all_names)}"
                self._dirty = True
                self._notify_status()
                return True
            if mode == "razer_usb":
                self._status_msg = "Interface USB HID 90-byte Razer indisponível (verifica cabo USB ou permissões de Administrador)."
                self._notify_status()
                return False

        # 3. Fallback Synapse (em modo auto caso não exista interface USB HID 90-byte)
        if mode == "auto" and synapse_alive:
            if self._connect_synapse():
                return True

        # 3. USB HID LampArray puro (fallback caso algum teclado Razer futuro só exponha UP 0x59)
        if mode in ("auto", "hid_lamparray"):
            writers = []
            names = []
            for kb in kbs:
                if kb.get("has_lamparray"):
                    w = _RazerHIDLampArrayWriter()
                    if w.connect(kb):
                        writers.append(w)
                        names.append(f"{kb['name']} ({kb.get('lamp_count', 88)} LEDs)")
            if writers:
                self._lamparray_writers = writers
                self._active_backend = "hid_lamparray"
                self._connected = True
                self._status_msg = f"USB HID LampArray Direto ativo: {', '.join(names)}"
                self._dirty = True
                self._notify_status()
                return True
            if mode == "hid_lamparray":
                self._status_msg = "Nenhum teclado com USB HID LampArray (UP 0x59) encontrado."
                self._notify_status()
                return False

        # 4. OpenRGB SDK Local (127.0.0.1:6742)
        if mode in ("auto", "openrgb"):
            if self._openrgb_client.connect():
                self._active_backend = "openrgb"
                self._connected = True
                self._status_msg = f"Razer via OpenRGB SDK ativo ({self._openrgb_client.dev_count} dispositivo(s))"
                self._dirty = True
                self._notify_status()
                return True

        kb_hint = f" ({self._active_kb_name} detetado via USB)" if self._active_kb_name else ""
        self._status_msg = f"Nenhum controlador Razer ativo{kb_hint}. Liga o teclado por USB ou abre Razer Synapse."
        self._notify_status()
        return False

    def _disconnect_session(self, notify: bool = True):
        uri = self._session_uri
        self._session_uri = ""
        was = self._connected
        self._connected = False
        self._active_backend = ""
        if uri:
            try:
                self._http_json("DELETE", uri, None, timeout=0.6)
            except Exception:
                pass
        for w in self._lamparray_writers:
            w.close()
        self._lamparray_writers = []
        for w90 in self._razer90_writers:
            w90.close()
        self._razer90_writers = []
        self._openrgb_client.close()
        if was and notify:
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
            self._connected = False
            self._dirty = True

    def update_manual_settings(
        self,
        enabled: Optional[bool] = None,
        mode: Optional[str] = None,
        style: Optional[str] = None,
        color: Optional[str] = None,
        secondary_color: Optional[str] = None,
        brightness: Optional[int] = None,
        speed: Optional[int] = None,
        sync_other_devices: Optional[bool] = None,
    ):
        need_reconn = False
        with self._lock:
            if enabled is not None:
                self.enabled = bool(enabled)
            if mode is not None and str(mode).strip().lower() != self.mode:
                self.mode = str(mode).strip().lower() or "auto"
                need_reconn = True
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
            if need_reconn:
                self._connected = False
                self._last_connect_try = 0.0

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
                "mode": self.mode,
                "sync_other_devices": self.sync_other_devices,
                "style": self.manual_style,
                "color": self.manual_color,
                "secondary_color": self.manual_secondary,
                "brightness": self.brightness,
                "speed": self.speed,
            }

    def get_status(self) -> dict:
        with self._lock:
            kbs_public = [
                {
                    "pid_hex": k["pid_hex"],
                    "name": k["name"],
                    "layout": k["layout"],
                    "has_lamparray": k["has_lamparray"],
                    "lamp_count": k["lamp_count"],
                }
                for k in self._detected_keyboards
            ]
            periphs_public = [
                {
                    "pid_hex": p["pid_hex"],
                    "name": p["name"],
                    "has_lamparray": p.get("has_lamparray", False),
                }
                for p in self._detected_peripherals
            ]
            return {
                "enabled": self.enabled,
                "connected": self._connected,
                "mode": self.mode,
                "backend": self._active_backend or self.mode,
                "status": "ready" if (self.enabled and self._connected) else ("disabled" if not self.enabled else "offline"),
                "message": self._status_msg if self.enabled else "Razer Chroma desativado",
                "active_keyboard_name": self._active_kb_name,
                "keyboard_layout": self._active_kb_layout,
                "detected_keyboards": kbs_public,
                "detected_peripherals": periphs_public,
                "rgb_conflicts": list(self._rgb_conflicts),
                "style": self._active_style,
                "manual_style": self.manual_style,
                "color": self._active_color,
                "secondary_color": self._active_secondary,
                "brightness": self._active_brightness,
                "speed": self._active_speed,
                "sync_other_devices": self.sync_other_devices,
                "active_rule": self._active_rule_label,
                "modes": RAZER_MODES,
                "styles": RAZER_LIGHT_STYLES,
            }

    def _push_frame(self, t: float):
        with self._lock:
            backend = self._active_backend
            uri = self._session_uri
            style = self._active_style
            p_rgb = hex_to_rgb(self._active_color)
            s_rgb = hex_to_rgb(self._active_secondary, (0, 20, 60))
            br = self._active_brightness
            spd = self._active_speed
            sync_other = self.sync_other_devices
            bars = dict(self._telemetry_bars)
            layout = self._active_kb_layout
            static_only = self._synapse_static_only
            self._dirty = False

        try:
            if backend == "synapse" and uri:
                rep_rgb = compute_representative_rgb(style, p_rgb, s_rgb, br, t, spd, bars)
                rep_bgr = rgb_to_razer_bgr(*rep_rgb)
                if style == "solid" or layout == "single_zone" or static_only:
                    self._http_json("PUT", f"{uri}/keyboard", {"effect": "CHROMA_STATIC", "param": {"color": rep_bgr}}, timeout=0.9)
                    avg_bgr = rep_bgr
                else:
                    mat = render_razer_keyboard_matrix(style, p_rgb, s_rgb, br, t, spd, bars, layout=layout)
                    res = self._http_json("PUT", f"{uri}/keyboard", {"effect": "CHROMA_CUSTOM", "param": mat}, timeout=0.9)
                    # Se um teclado antigo/single-zone rejeitar CHROMA_CUSTOM, faz fallback limpo para CHROMA_STATIC!
                    if isinstance(res, dict) and int(res.get("result", 0) or 0) != 0:
                        self._synapse_static_only = True
                        self._http_json("PUT", f"{uri}/keyboard", {"effect": "CHROMA_STATIC", "param": {"color": rep_bgr}}, timeout=0.9)
                        avg_bgr = rep_bgr
                    else:
                        avg_bgr = mat[2][min(COLS - 1, 7)]

                if sync_other:
                    # Keypad (Orbweaver / Tartarus: matriz 4x5 ou static)
                    try:
                        kp_mat = [[avg_bgr for _ in range(5)] for _ in range(4)]
                        kp_res = self._http_json("PUT", f"{uri}/keypad", {"effect": "CHROMA_CUSTOM", "param": kp_mat}, timeout=0.4)
                        if isinstance(kp_res, dict) and int(kp_res.get("result", 0) or 0) != 0:
                            self._http_json("PUT", f"{uri}/keypad", {"effect": "CHROMA_STATIC", "param": {"color": avg_bgr}}, timeout=0.4)
                    except Exception:
                        pass
                    static_payload = {"effect": "CHROMA_STATIC", "param": {"color": avg_bgr}}
                    for ep in ("mouse", "mousepad", "headset", "chromalink"):
                        try:
                            self._http_json("PUT", f"{uri}/{ep}", static_payload, timeout=0.35)
                        except Exception:
                            pass

            elif backend in ("razer_usb", "hid_lamparray"):
                rep_rgb = compute_representative_rgb(style, p_rgb, s_rgb, br, t, spd, bars)
                any_ok = False
                if self._razer90_writers:
                    mat = None
                    if style != "solid":
                        mat = render_razer_keyboard_matrix(style, p_rgb, s_rgb, br, t, spd, bars, layout=layout)
                    for w90 in self._razer90_writers:
                        if w90.is_peripheral and not sync_other:
                            continue
                        if mat is not None and w90.proto in ("ext_perkey", "legacy_perkey"):
                            if w90.push_matrix(mat):
                                any_ok = True
                        else:
                            if w90.push_solid(*rep_rgb):
                                any_ok = True
                if self._lamparray_writers:
                    c1 = rep_rgb
                    c2 = compute_representative_rgb(style, p_rgb, s_rgb, br, t + 0.35, spd, bars)
                    c3 = compute_representative_rgb(style, p_rgb, s_rgb, br, t + 0.70, spd, bars)
                    c4 = compute_representative_rgb(style, p_rgb, s_rgb, br, t + 1.05, spd, bars)
                    for w in self._lamparray_writers:
                        if w.push_zones([c1, c2, c3, c4]):
                            any_ok = True
                if not any_ok:
                    self._disconnect_session()

            elif backend == "openrgb":
                rgb = compute_representative_rgb(style, p_rgb, s_rgb, br, t, spd, bars)
                if not self._openrgb_client.push_solid(*rgb):
                    self._disconnect_session()
            self._last_push_ts = t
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
                if now - self._last_connect_try >= 4.0:
                    self._last_connect_try = now
                    self._connect_session()
                time.sleep(0.4)
                continue

            # Se estava em Synapse e o utilizador fechou o Synapse, muda logo para USB Direto 90-byte!
            if self._active_backend == "synapse":
                if now - self._last_synapse_check_ts >= 2.5:
                    self._last_synapse_check_ts = now
                    if not _is_synapse_running():
                        self._disconnect_session()
                        self._last_connect_try = 0.0
                        continue
                # Heartbeat obrigatório (<15s timeout no Razer Synapse Chroma SDK)
                if now - self._last_heartbeat_ts >= 1.2:
                    try:
                        self._http_json("PUT", f"{self._session_uri}/heartbeat", {}, timeout=0.8)
                        self._last_heartbeat_ts = now
                    except Exception:
                        self._disconnect_session()
                        continue

            is_animated = self._active_style not in ("solid", "health_bar_fkeys")
            # Refresh contínuo anti-sobreposição (0.28s) para impedir Wallpaper Engine / outros serviços de roubar as luzes!
            need_keepalive_push = (now - self._last_push_ts >= 0.28)
            if self._dirty or is_animated or need_keepalive_push:
                self._push_frame(now)
                time.sleep(0.085 if is_animated else 0.14)
            else:
                time.sleep(0.10)

    def close(self):
        self._stop_evt.set()
        self._disconnect_session(notify=False)
