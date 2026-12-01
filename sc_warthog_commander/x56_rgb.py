"""
Logitech G / Saitek X56 Rhino RGB Backlight Controller (True Dual-Engine)
Controla a cor RGB de 24 bits e o brilho (0..100%) do Manche (VID_0738&PID_2221) e da
Manete (VID_0738&PID_A221) Logitech G / Saitek X56 Rhino usando DOIS motores nativos:

1. Motor Direto USB HID (HidD_SetFeature na Interface 2 / MI_02 / UsagePage 0xFF00):
   - Funciona IMEDIATAMENTE no Windows 10/11 SEM precisar do software Logitech nem DirectOutput.dll!
   - Envia os pacotes exatos de 64 bytes verificados no descritor HID do X56:
       • Feature Report ID 0x09: [0x09, 0x00, 0x03, R, G, B, 0x00...] (cor escalada pelo brilho)
       • Feature Report ID 0x01: [0x01, 0x01, 0x00...]                (commit / aplicar no MCU)

2. Motor Oficial DirectOutput.dll (protocolo exato de X56.cs / spreedated):
   - Usa os GUIDs oficiais do X56 (Throttle EE9E44A9-... / Stick 40D17E5E-...).
   - Executa a sequência completa AddPage(1,1) -> SetLed(1,0,brilho) -> SetLed(1,1,cor24) -> RemovePage(1)
     em cada alteração para nunca sofrer E_PAGENOTACTIVE quando o software Logitech está ativo.
"""

import colorsys
import ctypes
from ctypes import wintypes
import math
import os
import threading
import time
import winreg
from typing import Callable, Optional

# ---------------------------------------------------------------------------
# Constantes USB HID (Logitech / Saitek / Mad Catz X56 Rhino)
# ---------------------------------------------------------------------------
X56_VIDS = (0x0738, 0x046D)
X56_STICK_PID = 0x2221
X56_THROTTLE_PID = 0xA221
X56_HID_USAGE_PAGE_CTRL = 0xFF00
X56_HID_FEATURE_LEN = 64

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
DIGCF_PRESENT = 0x00000002
DIGCF_DEVICEINTERFACE = 0x00000010
HIDP_STATUS_SUCCESS = 0x00110000

# ---------------------------------------------------------------------------
# Constantes DirectOutput SDK (verificadas de neXn.X56.DirectOutput / X56.cs)
# ---------------------------------------------------------------------------
FLAG_SET_AS_ACTIVE = 0x00000001
X56_PAGE_ID = 1
X56_LED_IDX_BRIGHTNESS = 0  # 0..100
X56_LED_IDX_COLOR = 1       # (R << 16) | (G << 8) | B (0..16777215)

X56_THROTTLE_TYPE_GUID = "EE9E44A9-46CD-470B-B650-9C5859992240"
X56_STICK_TYPE_GUID = "40D17E5E-8091-409F-A2B5-24EF1915A812"

# Dispositivos Saitek que NÃO são X56
_NON_X56_DEVICE_TYPE_GUIDS = {
    "29DAD506-F93B-4F20-85FA-1E02C04FAC17",  # Saitek X52 Pro
    "3E083CD8-6A37-4A58-80A8-3D6A2C07513E",  # Saitek Flight Instrument Panel (FIP)
}

# Cores táticas Star Citizen por perfil (quando profile_sync está ativo)
DEFAULT_PROFILE_RGB_COLORS = {
    "combat": "#FF1E2D",  # Aegis Red (Combate + menor consumo USB)
    "mining": "#FF9900",  # Drake Amber (Mineração / Salvage)
    "cargo":  "#00D2FF",  # UEE Cyan (Carga / Exploração)
    "ground": "#00E676",  # Anvil Green (Veículos Terrestres)
}

# Modos/Efeitos RGB suportados no Logitech G / Saitek X56
RGB_EFFECT_MODES = (
    "solid",
    "breathing",
    "quantum_starlight",
    "missile_lock",
    "afterburner",
    "radar_scan",
    "strobe",
    "police_alert",
    "rainbow_nebula",
)

DEFAULT_X56_RGB_CONFIG = {
    "linked": True,
    "stick_color": "#00D2FF",
    "throttle_color": "#00D2FF",
    "brightness": 80,
    "effect": "solid",
    "effect_speed": 5,
    "profile_sync": False,
    "profile_colors": dict(DEFAULT_PROFILE_RGB_COLORS),
}


# ---------------------------------------------------------------------------
# Estruturas Win32 (64-bit safe)
# ---------------------------------------------------------------------------
class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class _HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


class _VS_FIXEDFILEINFO(ctypes.Structure):
    _fields_ = [
        ("dwSignature", wintypes.DWORD),
        ("dwStrucVersion", wintypes.DWORD),
        ("dwFileVersionMS", wintypes.DWORD),
        ("dwFileVersionLS", wintypes.DWORD),
        ("dwProductVersionMS", wintypes.DWORD),
        ("dwProductVersionLS", wintypes.DWORD),
        ("dwFileFlagsMask", wintypes.DWORD),
        ("dwFileFlags", wintypes.DWORD),
        ("dwFileOS", wintypes.DWORD),
        ("dwFileType", wintypes.DWORD),
        ("dwFileSubtype", wintypes.DWORD),
        ("dwFileDateMS", wintypes.DWORD),
        ("dwFileDateLS", wintypes.DWORD),
    ]


# Configura instâncias privadas WinDLL (evita conflitos de argtypes com warthog_leds.py!)
_setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
_hid = ctypes.WinDLL("hid", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_GUID)]
_hid.HidD_GetHidGuid.restype = None

_hid.HidD_GetAttributes.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDD_ATTRIBUTES)]
_hid.HidD_GetAttributes.restype = wintypes.BOOLEAN

_hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN

_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidD_FreePreparsedData.restype = wintypes.BOOLEAN

_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]
_hid.HidP_GetCaps.restype = ctypes.c_long

_hid.HidD_SetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
_hid.HidD_SetFeature.restype = wintypes.BOOLEAN

_setupapi.SetupDiGetClassDevsW.argtypes = [
    ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD
]
_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p

_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID),
    wintypes.DWORD, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA)
]
_setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL

_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
]
_setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL

_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
_setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
    ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p
]
_kernel32.CreateFileW.restype = ctypes.c_void_p

_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = wintypes.BOOL


# Callbacks DirectOutput (__stdcall via WINFUNCTYPE)
_PFN_DEVICE_CHANGE = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p)
_PFN_ENUMERATE = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)


# ---------------------------------------------------------------------------
# Utilitários de cor e pacotes
# ---------------------------------------------------------------------------
def _guid_to_key(g: _GUID) -> str:
    d4 = "".join(f"{b:02X}" for b in g.Data4)
    return f"{g.Data1:08X}-{g.Data2:04X}-{g.Data3:04X}-{d4}"


def _guid_to_standard_str(g: _GUID) -> str:
    d4_hi = "".join(f"{b:02X}" for b in g.Data4[:2])
    d4_lo = "".join(f"{b:02X}" for b in g.Data4[2:])
    return f"{g.Data1:08X}-{g.Data2:04X}-{g.Data3:04X}-{d4_hi}-{d4_lo}"


def normalize_rgb_effect(effect: Optional[str]) -> str:
    ef = str(effect or "solid").strip().lower()
    return ef if ef in RGB_EFFECT_MODES else "solid"


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    u = max(0.0, min(1.0, float(t)))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * u)),
        int(round(c1[1] + (c2[1] - c1[1]) * u)),
        int(round(c1[2] + (c2[2] - c1[2]) * u)),
    )


def compute_effect_frame(
    effect: str,
    base_hex: str,
    brightness: int,
    t_sec: float,
    role: str = "throttle",
    speed: int = 5,
) -> tuple[str, int]:
    """
    Calcula o frame exato (hex_color, brightness) num dado instante `t_sec`
    para os 9 modos RGB do Logitech G X56 (Stick e Manete com ligeiro desfasamento tático!).
    """
    ef = normalize_rgb_effect(effect)
    br = max(0, min(100, int(brightness)))
    r0, g0, b0, norm_hex = parse_hex_color(base_hex)

    if ef == "solid" or br == 0:
        return norm_hex, br

    spd = max(1, min(10, int(speed or 5)))
    rate = 0.35 + (spd * 0.18)  # speed 5 => 1.25x
    phase_off = 0.9 if role == "stick" else 0.0
    t = t_sec * rate

    if ef == "breathing":
        # Respiração suave e orgânica (14% .. 100% do brilho)
        wave = 0.5 - 0.5 * math.cos(t * 2.2)
        eff_br = max(4, int(round(br * (0.14 + 0.86 * (wave ** 1.35)))))
        return norm_hex, eff_br

    if ef == "quantum_starlight":
        # Azul Estrelado (Quantum Drive): azul cósmico profundo com cintilações ciano/branco gelo!
        nebula = 0.5 + 0.5 * math.sin(t * 1.4 + phase_off * 0.7)
        base_col = _lerp_rgb((6, 26, 115), (0, 128, 255), nebula)
        # Dois harmónicos irracionais geram cintilações estelares naturais e distintas no Stick vs Manete
        s1 = math.sin(t * 5.7 + phase_off * 2.3)
        s2 = math.sin(t * 9.13 + phase_off * 4.1)
        twinkle = max(0.0, s1 * s2)
        if twinkle > 0.52:
            spark = min(1.0, (twinkle - 0.52) / 0.48)
            col = _lerp_rgb(base_col, (215, 248, 255), spark)
            eff_br = min(100, int(round(br * (0.72 + 0.28 * spark))))
        else:
            col = base_col
            eff_br = max(12, int(round(br * (0.45 + 0.35 * nebula))))
        return f"#{col[0]:02X}{col[1]:02X}{col[2]:02X}", eff_br

    if ef == "missile_lock":
        # Alerta Míssil: duplo batimento cardíaco vermelho urgente (lub-dub ... pausa)
        cyc = (t * 1.35) % 1.0
        if cyc < 0.14:
            p = math.sin((cyc / 0.14) * math.pi)
            col = _lerp_rgb((255, 16, 28), (255, 95, 45), p * 0.5)
            eff_br = max(15, int(round(br * (0.35 + 0.65 * p))))
        elif 0.20 <= cyc < 0.34:
            p = math.sin(((cyc - 0.20) / 0.14) * math.pi)
            col = _lerp_rgb((255, 10, 20), (255, 120, 60), p * 0.65)
            eff_br = max(15, int(round(br * (0.40 + 0.60 * p))))
        else:
            col = (190, 8, 18)
            eff_br = max(8, int(round(br * 0.18)))
        return f"#{col[0]:02X}{col[1]:02X}{col[2]:02X}", eff_br

    if ef == "afterburner":
        # Pós-Combustão (Chama): plasma laranja/dourado com rajadas azul-ião
        f1 = 0.5 + 0.5 * math.sin(t * 7.3 + phase_off)
        f2 = 0.5 + 0.5 * math.sin(t * 11.9 + phase_off * 1.7)
        ion = max(0.0, math.sin(t * 3.7 + phase_off * 2.1))
        if ion > 0.86:
            col = _lerp_rgb((255, 165, 20), (65, 220, 255), (ion - 0.86) / 0.14)
        else:
            col = _lerp_rgb((255, 48, 0), (255, 185, 15), 0.5 * f1 + 0.5 * f2)
        eff_br = max(25, int(round(br * (0.68 + 0.32 * f1))))
        return f"#{col[0]:02X}{col[1]:02X}{col[2]:02X}", eff_br

    if ef == "radar_scan":
        # Varredura Radar / Ping: azul-petróleo escuro que dispara num ping ciano vivo e desvanece
        cyc = (t * 0.85 + (0.15 if role == "stick" else 0.0)) % 1.0
        if cyc < 0.18:
            p = cyc / 0.18
            col = _lerp_rgb((0, 75, 105), (140, 255, 255), p)
            eff_br = max(12, int(round(br * (0.30 + 0.70 * p))))
        else:
            decay = math.exp(-4.2 * (cyc - 0.18))
            col = _lerp_rgb((0, 42, 62), (0, 225, 255), decay)
            eff_br = max(10, int(round(br * (0.16 + 0.84 * decay))))
        return f"#{col[0]:02X}{col[1]:02X}{col[2]:02X}", eff_br

    if ef == "strobe":
        # Strobe Tático: duplo flash nítido da cor escolhida
        cyc = (t * 1.6) % 1.0
        on = (cyc < 0.12) or (0.20 <= cyc < 0.32)
        return norm_hex, (br if on else max(3, int(round(br * 0.08))))

    if ef == "police_alert":
        # Emergência Vermelho <-> Azul (Stick e Manete alternam em oposição!)
        cyc = (t * 2.1 + (0.5 if role == "stick" else 0.0)) % 1.0
        is_red = cyc < 0.5
        sub = (cyc % 0.5) / 0.5
        flash = 1.0 if (sub < 0.35 or (0.48 <= sub < 0.82)) else 0.2
        col = (255, 10, 28) if is_red else (0, 105, 255)
        return f"#{col[0]:02X}{col[1]:02X}{col[2]:02X}", max(8, int(round(br * flash)))

    if ef == "rainbow_nebula":
        # Nebulosa Arco-Íris suave (com desfasamento de cor entre Manche e Manete)
        hue = (t * 0.16 + (0.16 if role == "stick" else 0.0)) % 1.0
        rf, gf, bf = colorsys.hsv_to_rgb(hue, 0.95, 1.0)
        return f"#{int(rf*255):02X}{int(gf*255):02X}{int(bf*255):02X}", br

    return norm_hex, br


def parse_hex_color(color_str: str, fallback: str = "#00D2FF") -> tuple[int, int, int, str]:
    """Valida uma cor hexadecimal (#RRGGBB ou #RGB) e devolve (r, g, b, '#RRGGBB')."""
    raw = str(color_str or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        raw = fallback.lstrip("#")
    try:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
    except ValueError:
        fb = fallback.lstrip("#")
        r, g, b = int(fb[0:2], 16), int(fb[2:4], 16), int(fb[4:6], 16)
    r = max(0, min(255, r))
    g = max(0, min(255, g))
    b = max(0, min(255, b))
    return r, g, b, f"#{r:02X}{g:02X}{b:02X}"


def rgb_to_int24(r: int, g: int, b: int) -> int:
    """Empacota (R, G, B) num inteiro 24-bit (65536*R + 256*G + B) exigido pelo DirectOutput X56."""
    return ((max(0, min(255, int(r))) & 0xFF) << 16) | \
           ((max(0, min(255, int(g))) & 0xFF) << 8) | \
           (max(0, min(255, int(b))) & 0xFF)


def build_x56_hid_rgb_packets(
    hex_color: str,
    brightness: int,
    report_len: int = X56_HID_FEATURE_LEN,
) -> tuple[bytes, bytes]:
    """
    Constrói os 2 pacotes USB HID Feature Report de 64 bytes para a Interface 2 (MI_02) do X56:
      1) Report ID 0x09: [0x09, 0x00, 0x03, R_scaled, G_scaled, B_scaled, 0x00...]
      2) Report ID 0x01: [0x01, 0x01, 0x00...] (commit / aplicar cor no firmware do X56)
    """
    r, g, b, _ = parse_hex_color(hex_color)
    br = max(0, min(100, int(brightness)))
    scale = br / 100.0
    r_eff = max(0, min(255, int(round(r * scale))))
    g_eff = max(0, min(255, int(round(g * scale))))
    b_eff = max(0, min(255, int(round(b * scale))))

    size = max(64, int(report_len or 64))
    pkt_color = bytearray(size)
    pkt_color[0] = 0x09
    pkt_color[1] = 0x00
    pkt_color[2] = 0x03
    pkt_color[3] = r_eff
    pkt_color[4] = g_eff
    pkt_color[5] = b_eff

    pkt_commit = bytearray(size)
    pkt_commit[0] = 0x01
    pkt_commit[1] = 0x01
    return bytes(pkt_color), bytes(pkt_commit)


def _open_hid_handle(path: str) -> Optional[int]:
    """Abre um caminho HID do Windows tentando RW primeiro e depois acesso 0 (permitido para HidD_SetFeature)."""
    for access in (GENERIC_READ | GENERIC_WRITE, 0):
        h = _kernel32.CreateFileW(
            path,
            access,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if h and h != INVALID_HANDLE_VALUE:
            return int(h)
    return None


def enumerate_x56_hid_rgb_interfaces() -> list[dict]:
    """
    Descobre todas as interfaces USB HID de controlo RGB (MI_02 / UsagePage 0xFF00 / FeatureLen=64)
    do Logitech G / Saitek X56 Stick (PID 0x2221) e Throttle (PID 0xA221) diretamente via SetupAPI.
    Funciona sem qualquer driver Logitech ou DirectOutput.dll!
    """
    found: list[dict] = []
    hid_guid = _GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(hid_guid))

    dev_info = _setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid), None, None, DIGCF_DEVICEINTERFACE | DIGCF_PRESENT
    )
    if not dev_info or dev_info == INVALID_HANDLE_VALUE:
        return found

    idx = 0
    seen_paths: set[str] = set()
    try:
        while True:
            if_data = _SP_DEVICE_INTERFACE_DATA()
            if_data.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
            if not _setupapi.SetupDiEnumDeviceInterfaces(
                dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(if_data)
            ):
                break
            idx += 1

            req_size = wintypes.DWORD(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(if_data), None, 0, ctypes.byref(req_size), None
            )
            if req_size.value <= 4:
                continue

            buf = ctypes.create_string_buffer(req_size.value)
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = (
                8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            )
            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(if_data), buf, req_size.value, None, None
            ):
                continue

            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            pl = path.lower()
            if pl in seen_paths:
                continue

            # Filtra rapidamente por VID_0738 (ou 046D) + PID_2221 / PID_A221
            if not (("vid_0738" in pl or "vid_046d" in pl) and ("pid_2221" in pl or "pid_a221" in pl)):
                continue

            h = _open_hid_handle(path)
            if not h:
                continue

            try:
                attrs = _HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(_HIDD_ATTRIBUTES)
                vid = 0x0738 if "vid_0738" in pl else 0x046D
                pid = X56_STICK_PID if "pid_2221" in pl else X56_THROTTLE_PID
                if _hid.HidD_GetAttributes(ctypes.c_void_p(h), ctypes.byref(attrs)):
                    vid = int(attrs.VendorID)
                    pid = int(attrs.ProductID)

                if vid not in X56_VIDS or pid not in (X56_STICK_PID, X56_THROTTLE_PID):
                    continue

                usage_page = 0
                usage = 0
                feat_len = 0
                ppd = ctypes.c_void_p(0)
                if _hid.HidD_GetPreparsedData(ctypes.c_void_p(h), ctypes.byref(ppd)) and ppd.value:
                    try:
                        caps = _HIDP_CAPS()
                        if _hid.HidP_GetCaps(ppd, ctypes.byref(caps)) == HIDP_STATUS_SUCCESS:
                            usage_page = int(caps.UsagePage)
                            usage = int(caps.Usage)
                            feat_len = int(caps.FeatureReportByteLength)
                    finally:
                        _hid.HidD_FreePreparsedData(ppd)

                # Interface 2 (MI_02) de controlo RGB do X56 tem UsagePage 0xFF00 e FeatureReportByteLength == 64
                is_ctrl_if = (
                    (usage_page == X56_HID_USAGE_PAGE_CTRL and feat_len >= 64)
                    or ("mi_02" in pl and feat_len >= 64)
                )
                if not is_ctrl_if:
                    continue

                seen_paths.add(pl)
                found.append({
                    "path": path,
                    "vid": vid,
                    "pid": pid,
                    "role": "stick" if pid == X56_STICK_PID else "throttle",
                    "usage_page": usage_page,
                    "usage": usage,
                    "feature_len": feat_len or X56_HID_FEATURE_LEN,
                })
            finally:
                _kernel32.CloseHandle(ctypes.c_void_p(h))
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(dev_info)

    return found


def send_x56_hid_rgb(path: str, hex_color: str, brightness: int, feature_len: int = 64) -> tuple[bool, str]:
    """Envia os 2 Feature Reports USB HID (0x09 cor + 0x01 commit) diretamente para a interface MI_02 do X56 (com retry)."""
    pkt_color, pkt_commit = build_x56_hid_rgb_packets(hex_color, brightness, feature_len)
    last_err = ""
    for attempt in range(2):
        h = _open_hid_handle(path)
        if not h:
            err = ctypes.get_last_error()
            last_err = f"CreateFileW falhou (Win32={err})"
            if attempt == 0:
                time.sleep(0.015)
            continue

        try:
            buf_c = (ctypes.c_ubyte * len(pkt_color)).from_buffer_copy(pkt_color)
            ok1 = bool(_hid.HidD_SetFeature(ctypes.c_void_p(h), ctypes.byref(buf_c), len(pkt_color)))
            if not ok1:
                err1 = ctypes.get_last_error()
                last_err = f"HidD_SetFeature(0x09) falhou (Win32={err1})"
                if attempt == 0:
                    time.sleep(0.015)
                continue

            time.sleep(0.012)

            buf_k = (ctypes.c_ubyte * len(pkt_commit)).from_buffer_copy(pkt_commit)
            ok2 = bool(_hid.HidD_SetFeature(ctypes.c_void_p(h), ctypes.byref(buf_k), len(pkt_commit)))
            if not ok2:
                err2 = ctypes.get_last_error()
                if attempt == 0:
                    time.sleep(0.015)
                    # Tenta reenviar commit 0x01 uma vez no mesmo handle
                    ok2 = bool(_hid.HidD_SetFeature(ctypes.c_void_p(h), ctypes.byref(buf_k), len(pkt_commit)))
                if not ok2:
                    # Em alguns firmwares o pacote 0x09 já aplica a cor mesmo se 0x01 retornar erro
                    return True, f"HidD_SetFeature(0x09 OK; 0x01 Win32={err2})"

            return True, ""
        except Exception as e:
            last_err = f"Erro HID SetFeature: {e}"
            if attempt == 0:
                time.sleep(0.015)
        finally:
            _kernel32.CloseHandle(ctypes.c_void_p(h))
    return False, last_err or "Falha HID SetFeature X56"


def _get_file_version(dll_path: str) -> tuple[int, int, int, int]:
    """Lê a versão de ficheiro Win32 (ex.: 8.0.213.0) de DirectOutput.dll."""
    if not dll_path or not os.path.isfile(dll_path):
        return (0, 0, 0, 0)
    try:
        ver = ctypes.WinDLL("version.dll")
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [
            ctypes.c_void_p, wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT),
        ]
        ver.VerQueryValueW.restype = wintypes.BOOL

        dummy = wintypes.DWORD(0)
        size = ver.GetFileVersionInfoSizeW(dll_path, ctypes.byref(dummy))
        if not size:
            return (0, 0, 0, 0)
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(dll_path, 0, size, buf):
            return (0, 0, 0, 0)
        ptr = ctypes.c_void_p(0)
        length = wintypes.UINT(0)
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
            return (0, 0, 0, 0)
        if not ptr.value or length.value < ctypes.sizeof(_VS_FIXEDFILEINFO):
            return (0, 0, 0, 0)
        info = ctypes.cast(ptr, ctypes.POINTER(_VS_FIXEDFILEINFO)).contents
        return (
            (info.dwFileVersionMS >> 16) & 0xFFFF,
            info.dwFileVersionMS & 0xFFFF,
            (info.dwFileVersionLS >> 16) & 0xFFFF,
            info.dwFileVersionLS & 0xFFFF,
        )
    except Exception:
        return (0, 0, 0, 0)


def find_directoutput_dll() -> Optional[str]:
    """Localiza o ficheiro oficial DirectOutput.dll dos drivers Logitech / Saitek X56."""
    candidates: list[str] = []

    # 1. Registo do Windows (Saitek\DirectOutput é a chave usada pelo X56 mesmo em drivers Logitech!)
    reg_paths = [
        r"SOFTWARE\Saitek\DirectOutput",
        r"SOFTWARE\Logitech\DirectOutput",
        r"SOFTWARE\Mad Catz\DirectOutput",
    ]
    access_flags = [
        winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
        winreg.KEY_READ,
    ]
    for rp in reg_paths:
        for flags in access_flags:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rp, 0, flags) as key:
                    val, _ = winreg.QueryValueEx(key, "DirectOutput")
                    if val:
                        p = str(val).strip().strip('"')
                        if p and p not in candidates:
                            candidates.append(p)
            except OSError:
                continue

    # 2. Caminhos padrão Logitech / Saitek / Mad Catz (64-bit)
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    windir = os.environ.get("WINDIR", r"C:\Windows")
    static_paths = [
        os.path.join(prog_files, "Logitech", "DirectOutput", "DirectOutput.dll"),
        os.path.join(prog_files, "Saitek", "DirectOutput", "DirectOutput.dll"),
        os.path.join(prog_files, "Mad Catz", "DirectOutput", "DirectOutput.dll"),
        os.path.join(prog_files, "Logitech", "X56", "DirectOutput.dll"),
        os.path.join(prog_files, "Logitech", "SD6", "DirectOutput.dll"),
        os.path.join(windir, "System32", "DirectOutput.dll"),
    ]
    for sp in static_paths:
        if sp not in candidates:
            candidates.append(sp)

    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


class X56RGBController:
    """
    Controlador Dual-Engine RGB para o Logitech G / Saitek X56 Rhino HOTAS:
      - Motor 1 (Direto, zero drivers): USB HID Feature Reports na Interface 2 (MI_02 / 0xFF00)
      - Motor 2 (Oficial Logitech/Saitek): DirectOutput.dll com ciclo AddPage -> SetLed -> RemovePage
    """

    def __init__(self, initial_settings: Optional[dict] = None):
        self._lock = threading.RLock()

        # Estado Motor DirectOutput.dll
        self._dll = None
        self._dll_path: Optional[str] = None
        self._dll_version: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._dll_dir_handle = None
        self._initialized: bool = False
        self._use_4arg_addpage: bool = False
        self._devices: dict[int, dict] = {}
        self._di_devices_cache: list[dict] = []

        # Estado Motor USB HID Direto (MI_02)
        self._hid_devices: list[dict] = []

        # Diagnóstico
        self._last_error: str = ""
        self._last_backend_used: str = ""

        # Mantém referências vivas aos callbacks ctypes DirectOutput
        self._cb_device_change = _PFN_DEVICE_CHANGE(self._on_device_change)
        self._cb_enumerate = _PFN_ENUMERATE(self._on_device_enumerated)

        # Estado RGB persistível
        cfg = dict(DEFAULT_X56_RGB_CONFIG)
        if isinstance(initial_settings, dict):
            cfg.update(initial_settings)

        self.linked: bool = bool(cfg.get("linked", True))
        _, _, _, self.stick_color = parse_hex_color(cfg.get("stick_color", "#00D2FF"))
        _, _, _, self.throttle_color = parse_hex_color(cfg.get("throttle_color", "#00D2FF"))
        self.brightness: int = max(0, min(100, int(cfg.get("brightness", 80))))
        self.effect: str = normalize_rgb_effect(cfg.get("effect", "solid"))
        self.effect_speed: int = max(1, min(10, int(cfg.get("effect_speed", 5) or 5)))
        self.profile_sync: bool = bool(cfg.get("profile_sync", False))

        p_colors = dict(DEFAULT_PROFILE_RGB_COLORS)
        if isinstance(cfg.get("profile_colors"), dict):
            for k, v in cfg["profile_colors"].items():
                _, _, _, hex_v = parse_hex_color(v, fallback=p_colors.get(k, "#00D2FF"))
                p_colors[k] = hex_v
        self.profile_colors: dict[str, str] = p_colors

        # Camadas de RGB temporário/dinâmico por ação:
        # 1. _flash_override (temporizado X ms)
        # 2. _hold_rgb_stack (enquanto botão premido)
        # 3. _toggle_override (toggle ON/OFF ex.: Mísseis Respirar Vermelho / Quantum Azul Estrelado)
        self._flash_override: Optional[dict] = None
        self._flash_expires_at: float = 0.0
        self._flash_timer: Optional[threading.Timer] = None
        self._hold_rgb_stack: list[dict] = []
        self._toggle_override: Optional[dict] = None

        # Cache para evitar envios USB redundantes quando um frame animado não muda os bytes RGB
        self._last_pushed_rgb: dict[str, tuple[int, int, int]] = {}
        self._live_preview_hex: str = self.throttle_color
        self._last_ui_emit_ts: float = 0.0
        self._last_keepalive_ts: float = time.perf_counter()
        self._last_empty_rescan_ts: float = 0.0
        self._keepalive_interval_s: float = 6.0
        self._anim_t0: float = time.perf_counter()
        self.on_usb_write: Optional[Callable[[], None]] = None

        # Worker assíncrono + motor de animação suave (~11.8 FPS apenas quando efeito != 'solid')
        self._hw_cond = threading.Condition()
        self._hw_dirty = False
        self._hw_force = False
        self._hw_closed = False
        self._hw_thread = threading.Thread(target=self._hw_worker_loop, daemon=True)
        self._hw_thread.start()

        self.on_state_change: Optional[Callable[[dict], None]] = None

        # Deteta ambos os motores ao arrancar (nunca levanta exceção se o X56 não estiver ligado)
        self._scan_hid_devices_locked()
        self._try_connect_directoutput()

    def _is_animated_active_locked(self) -> bool:
        _, eff, br, _ = self._resolve_active_layer_locked("throttle")
        return (eff != "solid") and (br > 0)

    def _hw_worker_loop(self) -> None:
        while True:
            now_mono = time.perf_counter()
            flash_expired = False
            with self._hw_cond:
                animated = False
                wait_s = 1.0
                with self._lock:
                    if self._flash_override is not None and self._flash_expires_at > 0.0:
                        rem = self._flash_expires_at - now_mono
                        if rem <= 0.0:
                            self._flash_override = None
                            self._flash_expires_at = 0.0
                            self._last_pushed_rgb.clear()
                            flash_expired = True
                        else:
                            wait_s = min(wait_s, max(0.03, rem))
                    animated = self._is_animated_active_locked()
                if animated:
                    wait_s = min(wait_s, 0.085)
                if not self._hw_dirty and not flash_expired and not self._hw_closed:
                    self._hw_cond.wait(timeout=wait_s)
                if self._hw_closed:
                    return
                dirty = self._hw_dirty or flash_expired
                force = self._hw_force or flash_expired
                self._hw_dirty = False
                self._hw_force = False

            now_mono = time.perf_counter()
            with self._lock:
                # Verifica expiração de flash novamente ao acordar
                if self._flash_override is not None and self._flash_expires_at > 0.0 and now_mono >= self._flash_expires_at:
                    self._flash_override = None
                    self._flash_expires_at = 0.0
                    self._last_pushed_rgb.clear()
                    dirty = True
                    force = True
                    flash_expired = True
                animated_now = self._is_animated_active_locked()
                has_hw = bool(self._hid_devices or self._devices)

            # Se nenhum X56 estiver detetado ainda, re-escaneia USB HID a cada 4s (hotplug automático)
            if not has_hw and (now_mono - self._last_empty_rescan_ts) >= 4.0:
                self._last_empty_rescan_ts = now_mono
                with self._lock:
                    self._scan_hid_devices_locked()
                    if self._hid_devices:
                        dirty = True
                        force = True
                        has_hw = True

            # Keepalive suave (6s) em modo estático: garante que o X56 recupera a cor se o Windows/Logitech a resetar!
            keepalive_due = has_hw and (not animated_now) and ((now_mono - self._last_keepalive_ts) >= self._keepalive_interval_s)
            if dirty or animated_now or keepalive_due:
                try:
                    sent = self.apply_to_hardware(force=(force or keepalive_due))
                    if sent > 0 or keepalive_due:
                        self._last_keepalive_ts = now_mono
                except Exception:
                    pass
                if flash_expired:
                    self._emit_state()
                elif animated_now:
                    if (now_mono - self._last_ui_emit_ts) >= 0.25:
                        self._last_ui_emit_ts = now_mono
                        self._emit_state()

    def request_hardware_apply_async(self, force: bool = False) -> None:
        """Agenda aplicação ao hardware em background (zero latência para o motor de botões)."""
        with self._hw_cond:
            if not self._hw_closed:
                self._hw_dirty = True
                if force:
                    self._hw_force = True
                self._hw_cond.notify()

    def _scan_hid_devices_locked(self) -> list[dict]:
        try:
            self._hid_devices = enumerate_x56_hid_rgb_interfaces()
        except Exception:
            self._hid_devices = []
        return self._hid_devices

    def _configure_dll_prototypes(self, dll) -> None:
        dll.DirectOutput_Initialize.argtypes = [wintypes.LPCWSTR]
        dll.DirectOutput_Initialize.restype = ctypes.c_long

        dll.DirectOutput_Deinitialize.argtypes = []
        dll.DirectOutput_Deinitialize.restype = ctypes.c_long

        dll.DirectOutput_RegisterDeviceCallback.argtypes = [_PFN_DEVICE_CHANGE, ctypes.c_void_p]
        dll.DirectOutput_RegisterDeviceCallback.restype = ctypes.c_long

        dll.DirectOutput_Enumerate.argtypes = [_PFN_ENUMERATE, ctypes.c_void_p]
        dll.DirectOutput_Enumerate.restype = ctypes.c_long

        dll.DirectOutput_GetDeviceType.argtypes = [ctypes.c_void_p, ctypes.POINTER(_GUID)]
        dll.DirectOutput_GetDeviceType.restype = ctypes.c_long

        if hasattr(dll, "DirectOutput_GetDeviceInstance"):
            dll.DirectOutput_GetDeviceInstance.argtypes = [ctypes.c_void_p, ctypes.POINTER(_GUID)]
            dll.DirectOutput_GetDeviceInstance.restype = ctypes.c_long

        if self._use_4arg_addpage:
            dll.DirectOutput_AddPage.argtypes = [
                ctypes.c_void_p, wintypes.DWORD, wintypes.LPCWSTR, wintypes.DWORD
            ]
        else:
            dll.DirectOutput_AddPage.argtypes = [
                ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD
            ]
        dll.DirectOutput_AddPage.restype = ctypes.c_long

        dll.DirectOutput_RemovePage.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        dll.DirectOutput_RemovePage.restype = ctypes.c_long

        dll.DirectOutput_SetLed.argtypes = [
            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD
        ]
        dll.DirectOutput_SetLed.restype = ctypes.c_long

    def _try_connect_directoutput(self) -> bool:
        """Inicializa DirectOutput.dll seguindo a ordem exata de X56.cs (Initialize -> Enumerate -> RegisterCallback)."""
        with self._lock:
            if self._initialized and self._dll is not None:
                return True

            dll_path = find_directoutput_dll()
            self._dll_path = dll_path

            try:
                if dll_path:
                    dll_dir = os.path.dirname(dll_path)
                    if dll_dir and os.path.isdir(dll_dir) and hasattr(os, "add_dll_directory"):
                        try:
                            self._dll_dir_handle = os.add_dll_directory(dll_dir)
                        except OSError:
                            pass
                    self._dll_version = _get_file_version(dll_path)
                    major = self._dll_version[0]
                    self._use_4arg_addpage = (0 < major <= 7)
                    dll = ctypes.WinDLL(dll_path)
                else:
                    self._dll_version = (0, 0, 0, 0)
                    self._use_4arg_addpage = False
                    dll = ctypes.WinDLL("DirectOutput.dll")
                    self._dll_path = "DirectOutput.dll"
            except OSError:
                self._dll = None
                self._initialized = False
                return False

            try:
                self._configure_dll_prototypes(dll)
                hr = dll.DirectOutput_Initialize("SC_Warthog_Commander")
                if hr != 0:
                    self._last_error = f"DirectOutput_Initialize falhou (0x{hr & 0xFFFFFFFF:08X})"
                    self._dll = None
                    self._initialized = False
                    return False

                self._dll = dll
                self._initialized = True
                self._devices.clear()

                # Ordem exata verificada em X56.cs: Enumerate primeiro, depois RegisterDeviceCallback
                dll.DirectOutput_Enumerate(self._cb_enumerate, None)
                dll.DirectOutput_RegisterDeviceCallback(self._cb_device_change, None)
                self._reclassify_devices_locked()
                return True
            except Exception as e:
                self._last_error = f"Erro DirectOutput: {e}"
                self._dll = None
                self._initialized = False
                return False

    def _on_device_enumerated(self, h_device, _p_ctxt):
        if not h_device:
            return
        self._register_handle(int(h_device))

    def _on_device_change(self, h_device, b_added, _p_ctxt):
        if not h_device:
            return
        h_int = int(h_device)
        if b_added:
            self._register_handle(h_int)
            with self._lock:
                self._reclassify_devices_locked()
                self._scan_hid_devices_locked()
            self.apply_to_hardware()
        else:
            with self._lock:
                self._devices.pop(h_int, None)
                self._scan_hid_devices_locked()
        self._emit_state()

    def _register_handle(self, h_int: int) -> None:
        with self._lock:
            if not self._dll or h_int in self._devices:
                return

            type_guid_std = ""
            inst_guid_key = ""
            try:
                g_type = _GUID()
                if self._dll.DirectOutput_GetDeviceType(ctypes.c_void_p(h_int), ctypes.byref(g_type)) == 0:
                    type_guid_std = _guid_to_standard_str(g_type)
            except Exception:
                pass

            if type_guid_std in _NON_X56_DEVICE_TYPE_GUIDS:
                return

            try:
                if hasattr(self._dll, "DirectOutput_GetDeviceInstance"):
                    g_inst = _GUID()
                    if self._dll.DirectOutput_GetDeviceInstance(ctypes.c_void_p(h_int), ctypes.byref(g_inst)) == 0:
                        inst_guid_key = _guid_to_key(g_inst)
            except Exception:
                pass

            # Identifica diretamente pelos GUIDs oficiais do X56 (de X56.cs)
            role = "x56"
            if type_guid_std == X56_THROTTLE_TYPE_GUID:
                role = "throttle"
            elif type_guid_std == X56_STICK_TYPE_GUID:
                role = "stick"

            self._devices[h_int] = {
                "handle": h_int,
                "role": role,
                "type_guid": type_guid_std,
                "instance_guid": inst_guid_key,
            }

    def _reclassify_devices_locked(self) -> None:
        """Refina a classificação Stick vs Throttle usando GUID oficial DirectOutput + GUID DirectInput8."""
        if not self._devices:
            return

        di_by_guid: dict[str, dict] = {}
        for d in self._di_devices_cache or []:
            gkey = str(d.get("guid_key") or d.get("slot") or "").upper()
            if gkey:
                di_by_guid[gkey] = d

        assigned_roles: set[str] = set()
        unmatched: list[dict] = []

        for info in self._devices.values():
            if info.get("type_guid") == X56_THROTTLE_TYPE_GUID:
                info["role"] = "throttle"
                assigned_roles.add("throttle")
                continue
            if info.get("type_guid") == X56_STICK_TYPE_GUID:
                info["role"] = "stick"
                assigned_roles.add("stick")
                continue

            inst = (info.get("instance_guid") or "").upper()
            di = di_by_guid.get(inst) if inst else None
            if di:
                if di.get("pid") == X56_STICK_PID or di.get("role") == "stick":
                    info["role"] = "stick"
                    assigned_roles.add("stick")
                    continue
                if di.get("pid") == X56_THROTTLE_PID or di.get("role") == "throttle":
                    info["role"] = "throttle"
                    assigned_roles.add("throttle")
                    continue
            unmatched.append(info)

        for info in unmatched:
            if "throttle" not in assigned_roles:
                info["role"] = "throttle"
                assigned_roles.add("throttle")
            elif "stick" not in assigned_roles:
                info["role"] = "stick"
                assigned_roles.add("stick")
            else:
                info["role"] = "x56"

    def sync_di_devices(self, di_devices: Optional[list[dict]]) -> None:
        with self._lock:
            self._di_devices_cache = list(di_devices or [])
            self._reclassify_devices_locked()

    def rescan(self, di_devices: Optional[list[dict]] = None) -> dict:
        """Re-deteta interfaces USB HID MI_02 e dispositivos DirectOutput.dll do X56 e aplica a cor."""
        with self._lock:
            if di_devices is not None:
                self._di_devices_cache = list(di_devices)
            self._scan_hid_devices_locked()
            if not self._initialized or self._dll is None:
                self._try_connect_directoutput()
            else:
                try:
                    self._devices.clear()
                    self._dll.DirectOutput_Enumerate(self._cb_enumerate, None)
                    self._reclassify_devices_locked()
                except Exception as e:
                    self._last_error = f"Erro ao re-enumerar DirectOutput: {e}"
        self.apply_to_hardware()
        status = self.get_status()
        self._emit_state()
        return status

    def _add_page_locked(self, h_ptr) -> int:
        if self._use_4arg_addpage:
            return self._dll.DirectOutput_AddPage(h_ptr, X56_PAGE_ID, "SC_RGB", FLAG_SET_AS_ACTIVE)
        return self._dll.DirectOutput_AddPage(h_ptr, X56_PAGE_ID, FLAG_SET_AS_ACTIVE)

    def _send_directoutput_to_handle_locked(self, h_int: int, hex_color: str, brightness: int) -> tuple[bool, str]:
        """
        Executa a transação exata de X56.cs (SetLedObject):
          AddPage(h, 1, 1) -> SetLed(h, 1, 0, brightness) -> SetLed(h, 1, 1, rgb24) -> RemovePage(h, 1)
        """
        if not self._dll or not self._initialized:
            return False, "DirectOutput não inicializado"

        r, g, b, _ = parse_hex_color(hex_color)
        br = max(0, min(100, int(brightness)))
        if r == 0 and g == 0 and b == 0:
            br = 0
        rgb_int = 0 if br == 0 else rgb_to_int24(r, g, b)

        h_ptr = ctypes.c_void_p(h_int)
        try:
            hr_add = self._add_page_locked(h_ptr)
            # Se a página 1 já existia (E_INVALIDARG 0x80070057), remove e volta a adicionar ativa!
            if hr_add != 0:
                self._dll.DirectOutput_RemovePage(h_ptr, X56_PAGE_ID)
                hr_add = self._add_page_locked(h_ptr)

            hr_br = self._dll.DirectOutput_SetLed(h_ptr, X56_PAGE_ID, X56_LED_IDX_BRIGHTNESS, br)
            hr_col = self._dll.DirectOutput_SetLed(h_ptr, X56_PAGE_ID, X56_LED_IDX_COLOR, rgb_int)
            self._dll.DirectOutput_RemovePage(h_ptr, X56_PAGE_ID)

            if hr_br == 0 and hr_col == 0:
                return True, ""
            return False, (
                f"DirectOutput SetLed add=0x{hr_add & 0xFFFFFFFF:08X} "
                f"br=0x{hr_br & 0xFFFFFFFF:08X} col=0x{hr_col & 0xFFFFFFFF:08X}"
            )
        except Exception as e:
            return False, f"Erro DirectOutput SetLed: {e}"

    def _target_color_for_role(self, role: str) -> str:
        if self.linked:
            return self.throttle_color
        return self.stick_color if role == "stick" else self.throttle_color

    def _resolve_active_layer_locked(self, role: str) -> tuple[str, str, int, int]:
        """Devolve (base_hex, effect, brightness, speed) respeitando Flash > Hold > Toggle > Base."""
        if self._flash_override is not None:
            f = self._flash_override
            eff_br = f["brightness"] if f["brightness"] is not None else (self.brightness if self.brightness > 0 else 85)
            return f["hex"], f["effect"], max(0, min(100, int(eff_br))), f["speed"]
        if self._hold_rgb_stack:
            h = self._hold_rgb_stack[-1]
            eff_br = self.brightness if self.brightness > 0 else 85
            return h["hex"], h["effect"], max(0, min(100, int(eff_br))), h["speed"]
        if self._toggle_override is not None:
            tg = self._toggle_override
            eff_br = self.brightness if self.brightness > 0 else 85
            return tg["hex"], tg["effect"], max(0, min(100, int(eff_br))), tg["speed"]
        return self._target_color_for_role(role), self.effect, self.brightness, self.effect_speed

    def _effective_color_and_brightness_locked(self, role: str, t_sec: Optional[float] = None) -> tuple[str, int]:
        """Resolve cor e brilho efetivos no instante `t_sec` (incluindo frames de animações!)."""
        base_hex, effect, br, spd = self._resolve_active_layer_locked(role)
        if effect == "solid" or br == 0:
            return base_hex, br
        t = (time.perf_counter() - self._anim_t0) if t_sec is None else t_sec
        return compute_effect_frame(effect, base_hex, br, t, role=role, speed=spd)

    def trigger_temporary_color(
        self,
        hex_color: str,
        duration_ms: int = 1200,
        brightness: Optional[int] = None,
        effect: str = "solid",
        speed: Optional[int] = None,
    ) -> None:
        """
        Aplica cor ou efeito animado temporário no X56 durante `duration_ms` ms
        (ex.: Mísseis Respirar Vermelho, Quantum Azul Estrelado, Strobe, etc.)
        e restaura automaticamente o estado anterior ao terminar.
        """
        ef = normalize_rgb_effect(effect)
        raw = str(hex_color or "").strip()
        if not raw and ef == "solid":
            return
        _, _, _, norm_hex = parse_hex_color(raw or "#00D2FF")
        dur_ms = max(200, min(120000, int(duration_ms or 1200)))
        br_val = None if brightness is None else max(0, min(100, int(brightness)))
        spd_val = max(1, min(10, int(speed if speed is not None else self.effect_speed)))

        new_flash = {
            "hex": norm_hex,
            "effect": ef,
            "brightness": br_val,
            "speed": spd_val,
        }
        now_mono = time.perf_counter()
        new_exp = now_mono + (dur_ms / 1000.0)

        with self._lock:
            if self._flash_timer is not None:
                try:
                    self._flash_timer.cancel()
                except Exception:
                    pass
                self._flash_timer = None
            same_flash = (self._flash_override == new_flash)
            self._flash_override = new_flash
            self._flash_expires_at = new_exp
            if not same_flash:
                self._last_pushed_rgb.clear()

        # Só força escrita USB e broadcast UI se a cor/efeito realmente mudou!
        # Evita inundar o MCU USB do X56 a 20Hz durante telemetria reativa contínua.
        if not same_flash:
            self.request_hardware_apply_async(force=True)
            self._emit_state()
        else:
            with self._hw_cond:
                if not self._hw_closed:
                    self._hw_cond.notify()

    def set_action_hold_color(
        self,
        action_id: str,
        hex_color: Optional[str],
        effect: str = "solid",
        speed: Optional[int] = None,
    ) -> None:
        """Ativa cor/efeito RGB enquanto um botão está premido e restaura ao soltar."""
        aid = str(action_id or "").strip()
        if not aid:
            return
        ef = normalize_rgb_effect(effect)
        spd_val = max(1, min(10, int(speed if speed is not None else self.effect_speed)))
        changed = False
        with self._lock:
            prev_stack = list(self._hold_rgb_stack)
            self._hold_rgb_stack = [h for h in self._hold_rgb_stack if h["action_id"] != aid]
            if (hex_color and str(hex_color).strip()) or (hex_color is not None and ef != "solid"):
                _, _, _, norm_hex = parse_hex_color(str(hex_color or "#00D2FF").strip())
                self._hold_rgb_stack.append({
                    "action_id": aid,
                    "hex": norm_hex,
                    "effect": ef,
                    "speed": spd_val,
                })
            changed = (self._hold_rgb_stack != prev_stack)
            if changed:
                self._last_pushed_rgb.clear()

        if changed:
            self.request_hardware_apply_async(force=True)
            self._emit_state()

    def toggle_action_color(
        self,
        action_id: str,
        hex_color: str,
        effect: str = "breathing",
        speed: Optional[int] = None,
    ) -> bool:
        """
        Ativa/Desativa um modo RGB em Toggle (ex.: ligar Mísseis -> Respirar Vermelho;
        premir de novo -> regressa à cor base; premir Quantum -> muda logo para Azul Estrelado!).
        Retorna True se ficou ativo, False se desligou.
        """
        aid = str(action_id or "").strip()
        if not aid:
            return False
        ef = normalize_rgb_effect(effect)
        _, _, _, norm_hex = parse_hex_color(str(hex_color or "#00D2FF").strip())
        spd_val = max(1, min(10, int(speed if speed is not None else self.effect_speed)))

        with self._lock:
            if self._toggle_override and self._toggle_override.get("action_id") == aid:
                self._toggle_override = None
                active = False
            else:
                self._toggle_override = {
                    "action_id": aid,
                    "hex": norm_hex,
                    "effect": ef,
                    "speed": spd_val,
                }
                active = True
            self._last_pushed_rgb.clear()

        self.request_hardware_apply_async(force=True)
        self._emit_state()
        return active

    def clear_temporary_colors(self) -> None:
        """Cancela qualquer cor/efeito temporário (flash, hold ou toggle) e restaura a cor base."""
        with self._lock:
            if self._flash_timer is not None:
                try:
                    self._flash_timer.cancel()
                except Exception:
                    pass
                self._flash_timer = None
            had_temp = (
                (self._flash_override is not None)
                or bool(self._hold_rgb_stack)
                or (self._toggle_override is not None)
            )
            self._flash_override = None
            self._flash_expires_at = 0.0
            self._hold_rgb_stack.clear()
            self._toggle_override = None
            self._last_pushed_rgb.clear()
        if had_temp:
            self.request_hardware_apply_async(force=True)
            self._emit_state()

    @staticmethod
    def _scaled_rgb_tuple(hex_color: str, brightness: int) -> tuple[int, int, int]:
        r, g, b, _ = parse_hex_color(hex_color)
        scale = max(0, min(100, int(brightness))) / 100.0
        return (
            max(0, min(255, int(round(r * scale)))),
            max(0, min(255, int(round(g * scale)))),
            max(0, min(255, int(round(b * scale)))),
        )

    def apply_to_hardware(self, force: bool = True) -> int:
        """
        Aplica a cor/efeito e brilho atuais (ou override ativo) ao X56 com prioridade USB HID Direto:
          1) USB HID Feature Report direto (MI_02: 0x09 cor + 0x01 commit) — prioritário, sem conflitos com Logitech!
          2) DirectOutput.dll (fallback automático apenas para módulos Stick/Throttle não atingidos por USB HID)
        """
        sent_do = 0
        sent_hid = 0
        hid_roles_ok: set[str] = set()
        errors: list[str] = []
        now_t = time.perf_counter() - self._anim_t0

        with self._lock:
            # Atualiza cor de pré-visualização ao vivo para o Dashboard
            prev_hex, _ = self._effective_color_and_brightness_locked("throttle", t_sec=now_t)
            self._live_preview_hex = prev_hex

            # Motor 1 (PRIORITÁRIO): Direct USB HID Feature Reports (MI_02 / UsagePage 0xFF00)
            if not self._hid_devices:
                self._scan_hid_devices_locked()

            if self._hid_devices:
                failed_hid = False
                succeeded_keys: set[str] = set()
                for dev in list(self._hid_devices):
                    role = dev.get("role", "x56")
                    target_hex, target_br = self._effective_color_and_brightness_locked(role, t_sec=now_t)
                    rgb_key = f"hid:{dev['path']}"
                    rgb_val = self._scaled_rgb_tuple(target_hex, target_br)
                    if not force and self._last_pushed_rgb.get(rgb_key) == rgb_val:
                        sent_hid += 1
                        hid_roles_ok.add(role)
                        succeeded_keys.add(rgb_key)
                        continue
                    ok, err = send_x56_hid_rgb(
                        dev["path"], target_hex, target_br, dev.get("feature_len", 64)
                    )
                    if ok:
                        self._last_pushed_rgb[rgb_key] = rgb_val
                        sent_hid += 1
                        hid_roles_ok.add(role)
                        succeeded_keys.add(rgb_key)
                        if self.on_usb_write:
                            try:
                                self.on_usb_write()
                            except Exception:
                                pass
                    else:
                        failed_hid = True
                        if err:
                            errors.append(err)

                # Se QUALQUER módulo (Stick OU Throttle) falhou por handle obsoleto/replug, re-escaneia e reenvia!
                if failed_hid:
                    self._scan_hid_devices_locked()
                    for dev in list(self._hid_devices):
                        rgb_key = f"hid:{dev['path']}"
                        if rgb_key in succeeded_keys:
                            continue
                        role = dev.get("role", "x56")
                        target_hex, target_br = self._effective_color_and_brightness_locked(role, t_sec=now_t)
                        ok, err = send_x56_hid_rgb(
                            dev["path"], target_hex, target_br, dev.get("feature_len", 64)
                        )
                        if ok:
                            self._last_pushed_rgb[rgb_key] = self._scaled_rgb_tuple(target_hex, target_br)
                            sent_hid += 1
                            hid_roles_ok.add(role)
                            if self.on_usb_write:
                                try:
                                    self.on_usb_write()
                                except Exception:
                                    pass
                        elif err:
                            errors.append(err)

            # Motor 2 (FALLBACK): DirectOutput.dll apenas para módulos que NÃO foram atualizados via USB HID
            # (evita que DirectOutput.RemovePage sobrescreva ou trave o endpoint USB depois do HID direto!)
            if self._initialized and self._dll and self._devices:
                for h_int, info in list(self._devices.items()):
                    role = info.get("role", "x56")
                    if role in hid_roles_ok:
                        continue
                    target_hex, target_br = self._effective_color_and_brightness_locked(role, t_sec=now_t)
                    rgb_key = f"do:{h_int}"
                    rgb_val = self._scaled_rgb_tuple(target_hex, target_br)
                    if not force and self._last_pushed_rgb.get(rgb_key) == rgb_val:
                        sent_do += 1
                        continue
                    ok, err = self._send_directoutput_to_handle_locked(h_int, target_hex, target_br)
                    if ok:
                        self._last_pushed_rgb[rgb_key] = rgb_val
                        sent_do += 1
                        if self.on_usb_write:
                            try:
                                self.on_usb_write()
                            except Exception:
                                pass
                    elif err:
                        errors.append(err)

            if sent_hid > 0 and sent_do > 0:
                self._last_backend_used = "hid+directoutput"
                self._last_error = ""
            elif sent_hid > 0:
                self._last_backend_used = "usb_hid"
                self._last_error = ""
            elif sent_do > 0:
                self._last_backend_used = "directoutput"
                self._last_error = ""
            elif errors:
                self._last_error = errors[-1]

        return max(sent_hid, sent_do)

    def update_settings(
        self,
        linked: Optional[bool] = None,
        stick_color: Optional[str] = None,
        throttle_color: Optional[str] = None,
        color: Optional[str] = None,
        brightness: Optional[int] = None,
        effect: Optional[str] = None,
        effect_speed: Optional[int] = None,
        profile_sync: Optional[bool] = None,
        profile_colors: Optional[dict] = None,
        push: bool = True,
    ) -> dict:
        """Atualiza cor, brilho, efeito animado, velocidade, sync e envia ao X56."""
        with self._lock:
            if linked is not None:
                self.linked = bool(linked)

            if color is not None:
                _, _, _, norm_hex = parse_hex_color(color, fallback=self.throttle_color)
                self.throttle_color = norm_hex
                self.stick_color = norm_hex
            else:
                if throttle_color is not None:
                    _, _, _, self.throttle_color = parse_hex_color(throttle_color, fallback=self.throttle_color)
                if stick_color is not None:
                    _, _, _, self.stick_color = parse_hex_color(stick_color, fallback=self.stick_color)
                if self.linked:
                    self.stick_color = self.throttle_color

            if brightness is not None:
                try:
                    self.brightness = max(0, min(100, int(brightness)))
                except (ValueError, TypeError):
                    pass

            if effect is not None:
                self.effect = normalize_rgb_effect(effect)
                # Ao mudar manualmente o modo RGB no Dashboard, limpa qualquer toggle anterior
                self._toggle_override = None

            if effect_speed is not None:
                try:
                    self.effect_speed = max(1, min(10, int(effect_speed)))
                except (ValueError, TypeError):
                    pass

            if profile_sync is not None:
                self.profile_sync = bool(profile_sync)

            if isinstance(profile_colors, dict):
                for k, v in profile_colors.items():
                    _, _, _, norm_v = parse_hex_color(v, fallback=DEFAULT_PROFILE_RGB_COLORS.get(k, "#00D2FF"))
                    self.profile_colors[str(k)] = norm_v

            if push:
                # Mudança manual no Dashboard sobrepõe imediatamente qualquer flash/toggle temporário!
                self._flash_override = None
                self._flash_expires_at = 0.0
                if (color is not None) or (throttle_color is not None) or (stick_color is not None) or (effect is not None):
                    self._toggle_override = None

            self._last_pushed_rgb.clear()

        if push:
            self.apply_to_hardware(force=True)
            self._last_keepalive_ts = time.perf_counter()
            self.request_hardware_apply_async(force=False)
        status = self.get_status()
        self._emit_state()
        return status

    def apply_profile_color(self, profile_id: str) -> bool:
        """Se profile_sync estiver ativo, muda automaticamente a cor do X56 para a cor do perfil."""
        if not self.profile_sync:
            return False
        target = self.profile_colors.get(profile_id) or DEFAULT_PROFILE_RGB_COLORS.get(profile_id)
        if not target:
            return False
        with self._lock:
            _, _, _, norm_hex = parse_hex_color(target)
            self.throttle_color = norm_hex
            self.stick_color = norm_hex
            self._last_pushed_rgb.clear()
        self.apply_to_hardware(force=True)
        self._emit_state()
        return True

    def export_config(self) -> dict:
        """Devolve o dicionário limpo para persistir em config.json."""
        with self._lock:
            return {
                "linked": self.linked,
                "stick_color": self.stick_color,
                "throttle_color": self.throttle_color,
                "brightness": self.brightness,
                "effect": self.effect,
                "effect_speed": self.effect_speed,
                "profile_sync": self.profile_sync,
                "profile_colors": dict(self.profile_colors),
            }

    def get_status(self) -> dict:
        """Devolve estado completo dos dois motores RGB + efeito ativo para o Dashboard."""
        with self._lock:
            hid_roles = [d.get("role", "x56") for d in self._hid_devices]
            do_roles = [d.get("role", "x56") for d in self._devices.values()]
            hid_count = len(self._hid_devices)
            do_count = len(self._devices)
            dev_count = max(hid_count, do_count)
            ver_str = ".".join(str(x) for x in self._dll_version) if any(self._dll_version) else ""

            stick_ready = ("stick" in hid_roles) or ("stick" in do_roles) or (dev_count >= 2)
            throttle_ready = ("throttle" in hid_roles) or ("throttle" in do_roles) or (dev_count >= 1)

            mods = []
            if stick_ready:
                mods.append("Manche")
            if throttle_ready:
                mods.append("Manete")
            mods_txt = " + ".join(mods) if mods else f"{dev_count} módulo(s)"

            if hid_count > 0 and do_count > 0:
                status_code = "ready"
                backend_label = "USB HID + DIRECTOUTPUT"
                message = f"RGB Dual-Engine ativo ({mods_txt}) — USB HID MI_02 + DirectOutput"
            elif hid_count > 0:
                status_code = "ready"
                backend_label = "USB HID DIRETO"
                message = f"USB HID Direto ativo ({mods_txt}) — controlo nativo sem drivers Logitech!"
            elif do_count > 0:
                status_code = "ready"
                backend_label = "DIRECTOUTPUT"
                message = f"Logitech DirectOutput ativo ({mods_txt})."
            else:
                status_code = "waiting_device"
                backend_label = "AGUARDANDO X56"
                message = "Liga o Logitech X56 por USB e clica em 🔄 (funciona via USB HID direto ou DirectOutput)."

            if self._last_error and status_code == "ready":
                message = f"{message} • Nota: {self._last_error}"

            active_temp = ""
            active_temp_effect = ""
            active_temp_kind = ""
            if self._flash_override is not None:
                active_temp = self._flash_override["hex"]
                active_temp_effect = self._flash_override["effect"]
                active_temp_kind = "flash"
            elif self._hold_rgb_stack:
                active_temp = self._hold_rgb_stack[-1]["hex"]
                active_temp_effect = self._hold_rgb_stack[-1]["effect"]
                active_temp_kind = "hold"
            elif self._toggle_override is not None:
                active_temp = self._toggle_override["hex"]
                active_temp_effect = self._toggle_override["effect"]
                active_temp_kind = "toggle"

            return {
                "status": status_code,
                "backend": backend_label,
                "hid_count": hid_count,
                "directoutput_count": do_count,
                "dll_found": bool(self._initialized),
                "dll_path": self._dll_path or "",
                "dll_version": ver_str,
                "devices_count": dev_count,
                "stick_ready": stick_ready,
                "throttle_ready": throttle_ready,
                "linked": self.linked,
                "color": self.throttle_color,
                "stick_color": self.stick_color,
                "throttle_color": self.throttle_color,
                "live_preview_color": self._live_preview_hex,
                "effect": self.effect,
                "effect_speed": self.effect_speed,
                "active_temp_color": active_temp,
                "active_temp_effect": active_temp_effect,
                "active_temp_kind": active_temp_kind,
                "brightness": self.brightness,
                "profile_sync": self.profile_sync,
                "profile_colors": dict(self.profile_colors),
                "message": message,
                "last_error": self._last_error,
            }

    def _emit_state(self) -> None:
        cb = self.on_state_change
        if cb:
            try:
                cb(self.get_status())
            except Exception:
                pass

    def close(self) -> None:
        """Encerra a sessão DirectOutput e timers/worker de forma limpa."""
        with self._hw_cond:
            self._hw_closed = True
            self._hw_cond.notify_all()
        with self._lock:
            if self._flash_timer is not None:
                try:
                    self._flash_timer.cancel()
                except Exception:
                    pass
                self._flash_timer = None
            self._flash_override = None
            self._flash_expires_at = 0.0
            self._hold_rgb_stack.clear()
            self._toggle_override = None
            self._last_pushed_rgb.clear()
            if self._dll and self._initialized:
                try:
                    self._dll.DirectOutput_Deinitialize()
                except Exception:
                    pass
            self._devices.clear()
            self._hid_devices.clear()
            self._initialized = False
            self._dll = None
            if self._dll_dir_handle is not None:
                try:
                    self._dll_dir_handle.close()
                except Exception:
                    pass
                self._dll_dir_handle = None
