"""
Philips Ambilight / Evnia Ambiglow Monitor Controller (v6.3)
Controla a iluminação Ambilight/Ambiglow de monitores Philips (e TVs/fitas Hue) em tempo real,
reagindo à telemetria do Star Citizen (danos pessoais, danos no veículo, mísseis, radiação, Quantum...).

Suporta 4 protocolos nativos (ZERO bibliotecas externas necessárias!):
  1. USB HID LampArray (Usage Page 0x59) — Monitores Philips Evnia Ambiglow ligados via cabo USB Upstream
     (ex: 27M2N8500, 34M2C7600MV, 49M2C8900, etc.) com envio direto de LampRangeUpdate / LampMultiUpdate!
  2. Philips Ambilight JointSpace LAN API — Monitores/TVs Philips na rede local (http://<ip>:1925/6/ambilight/cached)
  3. Philips Hue Bridge Local API — Hue Play Bars / Gradient Lightstrip atrás do monitor (http://<ip>/api/<key>/...)
  4. OpenRGB Local SDK (TCP 127.0.0.1:6742) — Compatível com qualquer LED / Ambiglow gerido pelo OpenRGB!
"""

import colorsys
import ctypes
from ctypes import wintypes
import json
import math
import re
import socket
import struct
import time
import threading
import urllib.request
from typing import Callable, Optional

from razer_chroma import hex_to_rgb, scale_rgb, blend_rgb

try:
    import winreg
except Exception:
    winreg = None


# VIDs de periféricos (teclados, ratos, headsets) que NUNCA devem ser confundidos com monitores Ambilight!
_NON_MONITOR_VIDS = {
    0x1532,  # Razer
    0x046D,  # Logitech
    0x1B1C,  # Corsair
    0x1038,  # SteelSeries
    0x2516,  # Cooler Master
    0x0951,  # Kingston / HyperX
    0x03F0,  # HP / HyperX
    0x3434,  # Keychron
    0x31E3,  # Wooting
    0x04D9,  # Holtek keyboards
    0x0C45,  # Microdia keyboards
    0x320F,  # Glorious / OEM keyboards
    0x258A,  # SINO WEALTH keyboards
}
_NON_MONITOR_NAME_WORDS = (
    "keyboard", "mouse", "headset", "keypad", "blackwidow", "huntsman", "ornata",
    "cynosa", "deathstalker", "orbweaver", "tartarus", "goliathus", "razer", "logitech",
    "corsair", "steelseries", "hyperx", "wooting", "keychron", "controller", "gamepad",
)
_MONITOR_VIDS = {0x0CF2, 0x0471, 0x2109, 0x1D5C, 0x0BDA}
_MONITOR_NAME_WORDS = (
    "philips", "evnia", "ambiglow", "ambilight", "monitor", "display", "ultragear",
    "odyssey", "alienware", "momentum", "oled",
)

_PNP_MANUFACTURERS = {
    "PHL": "Philips",
    "AOC": "AOC",
    "SAM": "Samsung",
    "GSM": "LG",
    "DEL": "Dell",
    "AUS": "ASUS",
    "ACI": "ASUS",
    "MSI": "MSI",
    "ACR": "Acer",
    "BNQ": "BenQ",
    "GBT": "Gigabyte",
    "LEN": "Lenovo",
    "HPN": "HP",
    "HWP": "HP",
    "VSC": "ViewSonic",
    "SNY": "Sony",
    "AWM": "Alienware",
    "IIY": "iiyama",
    "ENC": "EIZO",
    "NEC": "NEC",
    "LGD": "LG Display",
    "BOE": "BOE",
    "CSO": "CSOT",
}

# Padrões de modelos de monitores Philips/outros que possuem Ambiglow / Ambilight embutido
_PHILIPS_AMBILIGHT_MODEL_RE = re.compile(
    r"(EVNIA|AMBIGLOW|AMBILIGHT|MOMENTUM|\d{2}M2[CN]\d+|\d{2}M1[CN]\d+|559M|436M|326M|276C|328M|49M2|34M2|42M2|27M2)",
    re.IGNORECASE,
)


class _DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


def _parse_edid(edid: bytes) -> Optional[dict]:
    if not edid or len(edid) < 128:
        return None
    mfg_raw = (edid[8] << 8) | edid[9]
    c1 = chr(((mfg_raw >> 10) & 0x1F) + 64)
    c2 = chr(((mfg_raw >> 5) & 0x1F) + 64)
    c3 = chr((mfg_raw & 0x1F) + 64)
    mfg = f"{c1}{c2}{c3}"
    prod_code = edid[10] | (edid[11] << 8)
    model_name = ""
    for off in (54, 72, 90, 108):
        blk = edid[off:off + 18]
        if blk[0] == 0 and blk[1] == 0 and blk[2] == 0 and blk[3] == 0xFC:
            model_name = blk[5:18].decode("ascii", errors="ignore").strip("\x00\n\r ")
            break
    return {"mfg": mfg, "product_hex": f"{prod_code:04X}", "model": model_name}


def _is_monitor_lamparray_device(vid: int, prod_name: str, lamp_kind: int) -> bool:
    """Garante que apenas monitores/dispositivos de luz ambiente (e NUNCA teclados/ratos) sejam aceites."""
    nlow = (prod_name or "").lower()
    if vid in _NON_MONITOR_VIDS:
        return False
    if any(w in nlow for w in _NON_MONITOR_NAME_WORDS):
        return False
    # LampArrayKind: 1=Keyboard, 2=Mouse, 3=GameController, 8=Headset -> rejeita sempre!
    if lamp_kind in (1, 2, 3, 8):
        return False
    # Aceita se for VID conhecido de monitor, ou nome de monitor, ou LampArrayKind Scene(5)/Display(10)
    if vid in _MONITOR_VIDS or any(w in nlow for w in _MONITOR_NAME_WORDS) or lamp_kind in (5, 10):
        return True
    return False


AMBILIGHT_MODES = {
    "auto": "Auto (USB HID Evnia ➔ OpenRGB ➔ LAN)",
    "hid_lamparray": "USB HID LampArray (Monitor Philips Evnia Ambiglow)",
    "jointspace": "Philips Ambilight Rede Local (JointSpace IP:1925)",
    "hue_bridge": "Philips Hue Bridge (Hue Play / Lightstrip)",
    "openrgb": "OpenRGB SDK Local (127.0.0.1:6742)",
}

AMBILIGHT_STYLES = {
    "solid": "Cor Fixa (Sólida)",
    "breathing": "Respirar (Breathing)",
    "wave": "Onda Ambilight (Perímetro)",
    "damage_vignette": "Pulso de Dano / Impacto",
    "quantum_stars": "Quantum Azul Estrelado",
    "radar_sweep": "Varredura Radar",
    "reactor_flame": "Propulsor / Chama",
    "health_bar_fkeys": "Gradiente de Vida / Casco",
    "strobe": "Strobe Alerta",
    "police_emergency": "Emergência (Esquerda/Direita)",
    "rainbow_nebula": "Nebulosa RGB (Arco-Íris)",
}


# ==============================================================================
# 1. BACKEND USB HID LAMPARRAY (USAGE PAGE 0x59 — PHILIPS EVNIA AMBIGLOW)
# ==============================================================================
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
        ("Reserved", ctypes.c_void_p),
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


class _HIDP_VALUE_CAPS(ctypes.Structure):
    _fields_ = [
        ("UsagePage", wintypes.USHORT),
        ("ReportID", ctypes.c_ubyte),
        ("IsAlias", ctypes.c_ubyte),
        ("BitField", wintypes.USHORT),
        ("LinkCollection", wintypes.USHORT),
        ("LinkUsage", wintypes.USHORT),
        ("LinkUsagePage", wintypes.USHORT),
        ("IsRange", ctypes.c_ubyte),
        ("IsStringRange", ctypes.c_ubyte),
        ("IsDesignatorRange", ctypes.c_ubyte),
        ("IsAbsolute", ctypes.c_ubyte),
        ("HasNull", ctypes.c_ubyte),
        ("Reserved", ctypes.c_ubyte),
        ("BitSize", wintypes.USHORT),
        ("ReportCount", wintypes.USHORT),
        ("Reserved2", wintypes.USHORT * 5),
        ("UnitsExp", wintypes.ULONG),
        ("Units", wintypes.ULONG),
        ("LogicalMin", ctypes.c_long),
        ("LogicalMax", ctypes.c_long),
        ("PhysicalMin", ctypes.c_long),
        ("PhysicalMax", ctypes.c_long),
        ("UsageMin", wintypes.USHORT),
        ("UsageMax", wintypes.USHORT),
        ("StringMin", wintypes.USHORT),
        ("StringMax", wintypes.USHORT),
        ("DesignatorMin", wintypes.USHORT),
        ("DesignatorMax", wintypes.USHORT),
        ("DataIndexMin", wintypes.USHORT),
        ("DataIndexMax", wintypes.USHORT),
    ]


class HIDLampArrayBackend:
    """
    Driver USB HID LampArray puro (Usage Page 0x59) via Windows hid.dll + setupapi.dll.
    Funciona nativamente em monitores Philips Evnia Ambiglow (VID 0x0CF2 PID 0xB207 e qualquer
    outro monitor/periférico compatível com Microsoft HID LampArray / Windows Dynamic Lighting).
    """

    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    DIGCF_PRESENT = 0x00000002
    DIGCF_DEVICEINTERFACE = 0x00000010

    def __init__(self):
        self.handle = None
        self.device_name: str = ""
        self.vid: int = 0
        self.pid: int = 0
        self.lamp_count: int = 30
        self.feature_len: int = 65
        self.output_len: int = 65
        self.min_update_interval_sec: float = 0.025
        self.lamp_zones: list[int] = []  # Mapa físico por LED: 0=Esquerda, 1=Topo, 2=Direita, 3=Baixo
        # Report IDs padrão USB-IF HID LampArray (auto-descobertos via HidP_GetValueCaps quando disponível!)
        self.rid_attrs: int = 1
        self.rid_lamp_req: int = 2
        self.rid_lamp_resp: int = 3
        self.rid_multi: int = 4
        self.rid_range: int = 5
        self.rid_control: int = 6
        self.use_feature_for_updates: bool = True

        self._hid = None
        self._setupapi = None
        self._kernel32 = None
        self._init_win32_dlls()

    def _init_win32_dlls(self):
        try:
            self._hid = ctypes.WinDLL("hid.dll")
            self._setupapi = ctypes.WinDLL("setupapi.dll")
            self._kernel32 = ctypes.WinDLL("kernel32.dll")

            self._hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_GUID)]
            self._hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_HIDD_ATTRIBUTES)]
            self._hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
            self._hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            self._hid.HidD_GetProductString.restype = wintypes.BOOLEAN
            self._hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
            self._hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
            self._hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
            self._hid.HidD_FreePreparsedData.restype = wintypes.BOOLEAN
            self._hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]
            self._hid.HidP_GetCaps.restype = ctypes.c_long
            self._hid.HidP_GetValueCaps.argtypes = [
                ctypes.c_int, ctypes.POINTER(_HIDP_VALUE_CAPS),
                ctypes.POINTER(wintypes.USHORT), ctypes.c_void_p,
            ]
            self._hid.HidP_GetValueCaps.restype = ctypes.c_long
            self._hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            self._hid.HidD_GetFeature.restype = wintypes.BOOLEAN
            self._hid.HidD_SetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            self._hid.HidD_SetFeature.restype = wintypes.BOOLEAN

            self._setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
            self._setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
            self._setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID),
                wintypes.DWORD, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
            ]
            self._setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
            self._setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
                ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
            ]
            self._setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
            self._setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

            self._kernel32.CreateFileW.argtypes = [
                wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
            ]
            self._kernel32.CreateFileW.restype = wintypes.HANDLE
            self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            self._kernel32.WriteFile.argtypes = [
                wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
            ]
            self._kernel32.WriteFile.restype = wintypes.BOOL
        except Exception:
            self._hid = None

    def _inspect_report_ids(self, preparsed, caps: _HIDP_CAPS):
        """Descobre os Report IDs exatos do dispositivo para LampArray Attributes/Multi/Range/Control."""
        for report_type, count in ((2, caps.NumberFeatureValueCaps), (1, caps.NumberOutputValueCaps)):
            if count <= 0:
                continue
            arr = (_HIDP_VALUE_CAPS * count)()
            ln = wintypes.USHORT(count)
            if self._hid.HidP_GetValueCaps(report_type, arr, ctypes.byref(ln), preparsed) == 0x00110000:
                for i in range(ln.value):
                    vc = arr[i]
                    if vc.UsagePage != 0x59:
                        continue
                    lu = vc.LinkUsage
                    if lu == 0x01 or vc.UsageMin == 0x02:
                        self.rid_attrs = vc.ReportID
                    elif lu == 0x50:
                        self.rid_multi = vc.ReportID
                        self.use_feature_for_updates = (report_type == 2)
                    elif lu == 0x60:
                        self.rid_range = vc.ReportID
                        self.use_feature_for_updates = (report_type == 2)
                    elif lu == 0x70 or vc.UsageMin == 0x71:
                        self.rid_control = vc.ReportID

    def connect(self) -> bool:
        self.close()
        if not self._hid:
            return False
        hid_guid = _GUID()
        self._hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
        dev_info = self._setupapi.SetupDiGetClassDevsW(
            ctypes.byref(hid_guid), None, None, self.DIGCF_PRESENT | self.DIGCF_DEVICEINTERFACE
        )
        if not dev_info or dev_info == self.INVALID_HANDLE_VALUE:
            return False

        candidates = []
        try:
            idx = 0
            while True:
                if_data = _SP_DEVICE_INTERFACE_DATA()
                if_data.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
                if not self._setupapi.SetupDiEnumDeviceInterfaces(dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(if_data)):
                    break
                idx += 1

                req_size = wintypes.DWORD(0)
                self._setupapi.SetupDiGetDeviceInterfaceDetailW(dev_info, ctypes.byref(if_data), None, 0, ctypes.byref(req_size), None)
                if req_size.value <= 4:
                    continue
                buf = ctypes.create_string_buffer(req_size.value)
                cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
                struct.pack_into("<I", buf, 0, cb)
                if not self._setupapi.SetupDiGetDeviceInterfaceDetailW(dev_info, ctypes.byref(if_data), buf, req_size.value, None, None):
                    continue
                dev_path = ctypes.wstring_at(ctypes.addressof(buf) + 4)

                h = self._kernel32.CreateFileW(
                    dev_path, self.GENERIC_READ | self.GENERIC_WRITE,
                    self.FILE_SHARE_READ | self.FILE_SHARE_WRITE, None, self.OPEN_EXISTING, 0, None
                )
                if not h or h == self.INVALID_HANDLE_VALUE:
                    continue

                preparsed = ctypes.c_void_p(0)
                matched = False
                try:
                    if self._hid.HidD_GetPreparsedData(h, ctypes.byref(preparsed)):
                        caps = _HIDP_CAPS()
                        if self._hid.HidP_GetCaps(preparsed, ctypes.byref(caps)) == 0x00110000:
                            # UsagePage 0x59 = USB HID Lighting and Illumination (LampArray)
                            if caps.UsagePage == 0x59:
                                attrs = _HIDD_ATTRIBUTES()
                                attrs.Size = ctypes.sizeof(_HIDD_ATTRIBUTES)
                                self._hid.HidD_GetAttributes(h, ctypes.byref(attrs))
                                name_buf = ctypes.create_unicode_buffer(256)
                                prod_name = ""
                                if self._hid.HidD_GetProductString(h, name_buf, ctypes.sizeof(name_buf)):
                                    prod_name = name_buf.value.strip()
                                # Lê LampCount + LampArrayKind (byte 15) para distinguir monitores (5/10) de teclados (1)!
                                lamp_kind = 0
                                lamp_cnt = 0
                                flen = max(32, int(caps.FeatureReportByteLength or 65))
                                try:
                                    fbuf = ctypes.create_string_buffer(flen)
                                    fbuf[0] = 1
                                    if self._hid.HidD_GetFeature(h, fbuf, flen):
                                        lc = struct.unpack_from("<H", fbuf, 1)[0]
                                        if 1 <= lc <= 1024:
                                            lamp_cnt = lc
                                        if flen >= 19:
                                            lamp_kind = struct.unpack_from("<I", fbuf, 15)[0]
                                except Exception:
                                    pass
                                if _is_monitor_lamparray_device(attrs.VendorID, prod_name, lamp_kind):
                                    is_philips = (
                                        attrs.VendorID in (0x0CF2, 0x0471)
                                        or any(k in prod_name.lower() for k in ("philips", "evnia", "ambiglow", "ambilight"))
                                    )
                                    candidates.append((0 if is_philips else 1, dev_path, attrs.VendorID, attrs.ProductID, prod_name or "Monitor Ambilight HID", lamp_cnt))
                                    matched = True
                        self._hid.HidD_FreePreparsedData(preparsed)
                finally:
                    self._kernel32.CloseHandle(h)
        finally:
            self._setupapi.SetupDiDestroyDeviceInfoList(dev_info)

        if not candidates:
            return False

        candidates.sort(key=lambda x: x[0])
        _, best_path, vid, pid, prod_name, _lc = candidates[0]
        h = self._kernel32.CreateFileW(
            best_path, self.GENERIC_READ | self.GENERIC_WRITE,
            self.FILE_SHARE_READ | self.FILE_SHARE_WRITE, None, self.OPEN_EXISTING, 0, None
        )
        if not h or h == self.INVALID_HANDLE_VALUE:
            return False

        self.handle = h
        self.vid = vid
        self.pid = pid
        self.device_name = prod_name
        preparsed = ctypes.c_void_p(0)
        if self._hid.HidD_GetPreparsedData(h, ctypes.byref(preparsed)):
            caps = _HIDP_CAPS()
            if self._hid.HidP_GetCaps(preparsed, ctypes.byref(caps)) == 0x00110000:
                self.feature_len = max(16, int(caps.FeatureReportByteLength or 65))
                self.output_len = max(16, int(caps.OutputReportByteLength or 65))
                self._inspect_report_ids(preparsed, caps)
            self._hid.HidD_FreePreparsedData(preparsed)

        # Lê LampCount, BoundingBox e MinUpdateInterval do LampArrayAttributesReport (RID=1)
        bb_x, bb_y = 0, 0
        try:
            fbuf = ctypes.create_string_buffer(self.feature_len)
            fbuf[0] = self.rid_attrs
            if self._hid.HidD_GetFeature(h, fbuf, self.feature_len):
                raw1 = bytes(fbuf[:24])
                lc = struct.unpack_from("<H", raw1, 1)[0]
                if 1 <= lc <= 1024:
                    self.lamp_count = lc
                if len(raw1) >= 23:
                    _, bb_x, bb_y, _bb_z, _kind, min_us = struct.unpack_from("<HIIIII", raw1, 1)
                    if 1000 <= min_us <= 250000:
                        self.min_update_interval_sec = max(0.020, min_us / 1_000_000.0)
        except Exception:
            pass

        # Lê as posições espaciais reais (x, y) de cada LED via RID=2/3 para mapear Esquerda/Topo/Direita/Baixo com exatidão!
        self.lamp_zones = []
        if bb_x > 0 and bb_y > 0 and self.lamp_count <= 128:
            try:
                zones_map: list[int] = []
                for lid in range(self.lamp_count):
                    b_req = ctypes.create_string_buffer(self.feature_len)
                    struct.pack_into("<BH", b_req, 0, self.rid_lamp_req, lid)
                    if not self._hid.HidD_SetFeature(h, b_req, self.feature_len):
                        break
                    b_rsp = ctypes.create_string_buffer(self.feature_len)
                    b_rsp[0] = self.rid_lamp_resp
                    if not self._hid.HidD_GetFeature(h, b_rsp, self.feature_len):
                        break
                    px, py = struct.unpack_from("<II", bytes(b_rsp[:16]), 3)
                    if px <= bb_x * 0.16:
                        zones_map.append(0)  # Esquerda
                    elif px >= bb_x * 0.84:
                        zones_map.append(2)  # Direita
                    elif py <= bb_y * 0.50:
                        zones_map.append(1)  # Topo
                    else:
                        zones_map.append(3)  # Baixo
                if len(zones_map) == self.lamp_count:
                    self.lamp_zones = zones_map
            except Exception:
                self.lamp_zones = []

        # Desativa modo autónomo do firmware para assumir controlo RGB em tempo real
        self._set_autonomous_mode(False)
        return True

    def _send_report(self, payload: bytes, force_feature: bool = False) -> bool:
        if not self.handle:
            return False
        if force_feature or self.use_feature_for_updates:
            buf = bytearray(self.feature_len)
            buf[:len(payload)] = payload[:self.feature_len]
            cbuf = ctypes.create_string_buffer(bytes(buf), self.feature_len)
            if self._hid.HidD_SetFeature(self.handle, cbuf, self.feature_len):
                return True
        # Fallback Output report via WriteFile
        if self.output_len > 0:
            obuf = bytearray(self.output_len)
            obuf[:len(payload)] = payload[:self.output_len]
            written = wintypes.DWORD(0)
            cbuf = ctypes.create_string_buffer(bytes(obuf), self.output_len)
            return bool(self._kernel32.WriteFile(self.handle, cbuf, self.output_len, ctypes.byref(written), None))
        return False

    def _set_autonomous_mode(self, autonomous: bool):
        pkt = struct.pack("<BB", self.rid_control, 1 if autonomous else 0)
        self._send_report(pkt, force_feature=True)

    def _push_multi_lamp_colors(self, lamp_rgb_list: list[tuple[int, int, int]], intensity: int = 255) -> bool:
        """
        Envia cores por índice via RID=4 (LampMultiUpdateReport — lotes de 8 LEDs),
        exatamente o protocolo nativo usado pelo Windows Dynamic Lighting e Razer WDL no Philips Evnia!
        """
        if not self.handle or not lamp_rgb_list or self.feature_len < 51:
            return False
        total = len(lamp_rgb_list)
        inten = max(0, min(255, int(intensity)))
        for start in range(0, total, 8):
            batch = lamp_rgb_list[start:start + 8]
            cnt = len(batch)
            is_last = (start + cnt >= total)
            pkt = bytearray(self.feature_len)
            pkt[0] = self.rid_multi
            pkt[1] = cnt
            pkt[2] = 1 if is_last else 0  # LampUpdateComplete apenas no último lote!
            for i, (r, g, b) in enumerate(batch):
                struct.pack_into("<H", pkt, 3 + i * 2, start + i)
                pkt[19 + i * 4:19 + i * 4 + 4] = bytes([
                    max(0, min(255, int(r))),
                    max(0, min(255, int(g))),
                    max(0, min(255, int(b))),
                    inten,
                ])
            if not self._send_report(bytes(pkt)):
                return False
        return True

    def push_solid(self, r: int, g: int, b: int, intensity: int = 255) -> bool:
        if not self.handle:
            return False
        col = (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))))
        if self._push_multi_lamp_colors([col] * self.lamp_count, intensity=intensity):
            return True
        # Fallback RID=5 (LampRangeUpdateReport)
        pkt = struct.pack(
            "<BBHHBBBB",
            self.rid_range,
            1,
            0,
            max(0, self.lamp_count - 1),
            col[0], col[1], col[2],
            max(0, min(255, int(intensity))),
        )
        return self._send_report(pkt)

    def push_zones(self, zone_colors: list[tuple[int, int, int]]) -> bool:
        """Aplica cores por zona física [Esquerda, Topo, Direita, Baixo] via RID=4 (LampMultiUpdate) com fallback RID=5."""
        if not self.handle or not zone_colors:
            return False
        n_zones = len(zone_colors)
        if n_zones == 1:
            return self.push_solid(*zone_colors[0])

        # Constrói cor exata para cada LED usando o mapa espacial (x, y) lido do monitor!
        per_zone = max(1, self.lamp_count // n_zones)
        lamp_colors: list[tuple[int, int, int]] = []
        for lid in range(self.lamp_count):
            if self.lamp_zones and lid < len(self.lamp_zones):
                z_idx = self.lamp_zones[lid] % n_zones
            else:
                z_idx = min(n_zones - 1, lid // per_zone)
            lamp_colors.append(zone_colors[z_idx])

        if self._push_multi_lamp_colors(lamp_colors, intensity=255):
            return True

        # Fallback RID=5 (LampRangeUpdateReport)
        ok = True
        for z_idx, (r, g, b) in enumerate(zone_colors):
            start_id = z_idx * per_zone
            end_id = (self.lamp_count - 1) if z_idx == n_zones - 1 else min(self.lamp_count - 1, start_id + per_zone - 1)
            if start_id > end_id:
                continue
            flags = 1 if z_idx == n_zones - 1 else 0
            pkt = struct.pack("<BBHHBBBB", self.rid_range, flags, start_id, end_id, r, g, b, 255)
            ok = self._send_report(pkt) and ok
        return ok

    def close(self):
        if self.handle:
            try:
                self._set_autonomous_mode(True)
            except Exception:
                pass
            try:
                self._kernel32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None

    def enumerate_monitor_lamparrays(self) -> list[dict]:
        """Devolve todos os monitores USB HID LampArray detetados (sem manter handle aberto)."""
        found = []
        if not self._hid:
            return found
        hid_guid = _GUID()
        self._hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
        dev_info = self._setupapi.SetupDiGetClassDevsW(
            ctypes.byref(hid_guid), None, None, self.DIGCF_PRESENT | self.DIGCF_DEVICEINTERFACE
        )
        if not dev_info or dev_info == self.INVALID_HANDLE_VALUE:
            return found
        seen = set()
        try:
            idx = 0
            while True:
                if_data = _SP_DEVICE_INTERFACE_DATA()
                if_data.cbSize = ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA)
                if not self._setupapi.SetupDiEnumDeviceInterfaces(dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(if_data)):
                    break
                idx += 1
                req_size = wintypes.DWORD(0)
                self._setupapi.SetupDiGetDeviceInterfaceDetailW(dev_info, ctypes.byref(if_data), None, 0, ctypes.byref(req_size), None)
                if req_size.value <= 4:
                    continue
                buf = ctypes.create_string_buffer(req_size.value)
                struct.pack_into("<I", buf, 0, 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)
                if not self._setupapi.SetupDiGetDeviceInterfaceDetailW(dev_info, ctypes.byref(if_data), buf, req_size.value, None, None):
                    continue
                dev_path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                h = self._kernel32.CreateFileW(dev_path, 0, self.FILE_SHARE_READ | self.FILE_SHARE_WRITE, None, self.OPEN_EXISTING, 0, None)
                if not h or h == self.INVALID_HANDLE_VALUE:
                    continue
                try:
                    preparsed = ctypes.c_void_p(0)
                    if self._hid.HidD_GetPreparsedData(h, ctypes.byref(preparsed)):
                        caps = _HIDP_CAPS()
                        if self._hid.HidP_GetCaps(preparsed, ctypes.byref(caps)) == 0x00110000 and caps.UsagePage == 0x59:
                            attrs = _HIDD_ATTRIBUTES()
                            attrs.Size = ctypes.sizeof(attrs)
                            self._hid.HidD_GetAttributes(h, ctypes.byref(attrs))
                            nbuf = ctypes.create_unicode_buffer(256)
                            pname = nbuf.value.strip() if self._hid.HidD_GetProductString(h, nbuf, ctypes.sizeof(nbuf)) else ""
                            lamp_kind = 0
                            lamp_cnt = 0
                            h_rw = self._kernel32.CreateFileW(
                                dev_path, self.GENERIC_READ | self.GENERIC_WRITE,
                                self.FILE_SHARE_READ | self.FILE_SHARE_WRITE, None, self.OPEN_EXISTING, 0, None
                            )
                            if h_rw and h_rw != self.INVALID_HANDLE_VALUE:
                                try:
                                    flen = max(32, int(caps.FeatureReportByteLength or 65))
                                    fbuf = ctypes.create_string_buffer(flen)
                                    fbuf[0] = 1
                                    if self._hid.HidD_GetFeature(h_rw, fbuf, flen):
                                        lc = struct.unpack_from("<H", fbuf, 1)[0]
                                        if 1 <= lc <= 1024:
                                            lamp_cnt = lc
                                        if flen >= 19:
                                            lamp_kind = struct.unpack_from("<I", fbuf, 15)[0]
                                except Exception:
                                    pass
                                finally:
                                    self._kernel32.CloseHandle(h_rw)
                            if _is_monitor_lamparray_device(attrs.VendorID, pname, lamp_kind):
                                key = (attrs.VendorID, attrs.ProductID)
                                if key not in seen:
                                    seen.add(key)
                                    found.append({
                                        "vid_hex": f"{attrs.VendorID:04X}",
                                        "pid_hex": f"{attrs.ProductID:04X}",
                                        "name": pname or "Monitor Ambilight HID",
                                        "lamp_count": lamp_cnt,
                                        "lamp_kind": lamp_kind,
                                    })
                        self._hid.HidD_FreePreparsedData(preparsed)
                finally:
                    self._kernel32.CloseHandle(h)
        finally:
            self._setupapi.SetupDiDestroyDeviceInfoList(dev_info)
        return found


def detect_user_monitors(hid_backend: Optional[HIDLampArrayBackend] = None) -> dict:
    """
    Deteta os monitores ligados no Windows (via EnumDisplayDevicesW + EDID do Registo)
    e cruza com dispositivos USB HID LampArray de monitor (ex.: Philips Evnia Ambiglow).
    Devolve {monitors: [...], has_ambilight_monitor: bool, ambilight_monitor_name: str}.
    """
    usb_monitors = (hid_backend or HIDLampArrayBackend()).enumerate_monitor_lamparrays()
    monitors: list[dict] = []

    try:
        user32 = ctypes.windll.user32
        i = 0
        while True:
            dd = _DISPLAY_DEVICEW()
            dd.cb = ctypes.sizeof(dd)
            if not user32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
                break
            i += 1
            if not (dd.StateFlags & 0x1):  # DISPLAY_DEVICE_ACTIVE
                continue
            j = 0
            while True:
                dm = _DISPLAY_DEVICEW()
                dm.cb = ctypes.sizeof(dm)
                if not user32.EnumDisplayDevicesW(dd.DeviceName, j, ctypes.byref(dm), 1):
                    break
                j += 1
                if not (dm.StateFlags & 0x1):
                    continue
                mfg_code = ""
                mfg_name = ""
                model = ""
                parts = str(dm.DeviceID or "").replace("\\\\?\\", "").split("#")
                if len(parts) >= 3 and parts[0].upper() == "DISPLAY" and winreg is not None:
                    reg_path = f"SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\{parts[1]}\\{parts[2]}\\Device Parameters"
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as rk:
                            edid, _ = winreg.QueryValueEx(rk, "EDID")
                            info = _parse_edid(edid)
                            if info:
                                mfg_code = info["mfg"]
                                mfg_name = _PNP_MANUFACTURERS.get(mfg_code, mfg_code)
                                model = info["model"]
                    except Exception:
                        pass
                display_name = f"{mfg_name} {model}".strip() or dm.DeviceString or dd.DeviceName

                # Verifica correspondência com USB HID LampArray (ex.: EDID '34M2C5501' dentro de 'Philips Evnia Gaming Monitor 34M2C5501A')
                matched_usb = None
                for um in usb_monitors:
                    uname = um["name"].lower()
                    if (model and model.lower() in uname) or (mfg_code == "PHL" and ("philips" in uname or "evnia" in uname)):
                        matched_usb = um
                        break

                has_ambi = False
                reason = ""
                lamp_cnt = 0
                if matched_usb:
                    has_ambi = True
                    lamp_cnt = int(matched_usb.get("lamp_count", 0))
                    display_name = matched_usb["name"]
                    reason = f"USB HID Ambiglow/LampArray ({lamp_cnt} LEDs)" if lamp_cnt else "USB HID Ambiglow/LampArray"
                elif mfg_code == "PHL" and _PHILIPS_AMBILIGHT_MODEL_RE.search(model or display_name):
                    has_ambi = True
                    reason = "Monitor Philips Ambiglow/Ambilight (liga o cabo USB Upstream ou IP JointSpace)"

                monitors.append({
                    "display_device": dd.DeviceName,
                    "manufacturer_code": mfg_code,
                    "manufacturer": mfg_name or "Monitor",
                    "model": model or dm.DeviceString,
                    "display_name": display_name,
                    "has_ambilight": has_ambi,
                    "ambilight_reason": reason,
                    "usb_hid_connected": bool(matched_usb),
                    "lamp_count": lamp_cnt,
                })
    except Exception:
        pass

    # Se existir um USB HID LampArray de monitor que não correspondeu a nenhum EDID (ex.: fita dedicada), inclui-o!
    for um in usb_monitors:
        if not any(m["display_name"].lower() == um["name"].lower() for m in monitors):
            monitors.append({
                "display_device": "USB HID",
                "manufacturer_code": "USB",
                "manufacturer": "Philips" if ("philips" in um["name"].lower() or "evnia" in um["name"].lower()) else "Monitor",
                "model": um["name"],
                "display_name": um["name"],
                "has_ambilight": True,
                "ambilight_reason": f"USB HID LampArray ({um.get('lamp_count', 0)} LEDs)",
                "usb_hid_connected": True,
                "lamp_count": int(um.get("lamp_count", 0)),
            })

    ambi_mons = [m for m in monitors if m.get("has_ambilight")]
    return {
        "monitors": monitors,
        "has_ambilight_monitor": len(ambi_mons) > 0,
        "ambilight_monitor_name": ambi_mons[0]["display_name"] if ambi_mons else "",
    }


# ==============================================================================
# 2. BACKEND OPENRGB SDK LOCAL (TCP 127.0.0.1:6742 — ZERO DEPENDÊNCIAS)
# ==============================================================================
class OpenRGBBackend:
    """Cliente minimalista do OpenRGB Network SDK (porta TCP 6742)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 6742):
        self.host = host
        self.port = int(port)
        self.sock: Optional[socket.socket] = None
        self.device_count: int = 0

    def _send_pkt(self, dev_idx: int, pkt_id: int, data: bytes = b""):
        hdr = b"ORGB" + struct.pack("<III", dev_idx, pkt_id, len(data))
        self.sock.sendall(hdr + data)

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("OpenRGB closed")
            buf.extend(chunk)
        return bytes(buf)

    def _recv_pkt(self) -> tuple[int, int, bytes]:
        hdr = self._recv_exact(16)
        if hdr[:4] != b"ORGB":
            raise ValueError("Invalid OpenRGB header")
        dev_idx, pkt_id, ln = struct.unpack("<III", hdr[4:])
        data = self._recv_exact(ln) if ln > 0 else b""
        return dev_idx, pkt_id, data

    def connect(self) -> bool:
        self.close()
        try:
            s = socket.create_connection((self.host, self.port), timeout=1.0)
            s.settimeout(1.0)
            self.sock = s
            # SetClientName (pkt_id = 50)
            self._send_pkt(0, 50, b"SC_HOTAS_Commander\x00")
            # RequestControllerCount (pkt_id = 0)
            self._send_pkt(0, 0, b"")
            _, _, data = self._recv_pkt()
            self.device_count = struct.unpack("<I", data[:4])[0] if len(data) >= 4 else 0
            return self.device_count > 0
        except Exception:
            self.close()
            return False

    def push_solid(self, r: int, g: int, b: int) -> bool:
        if not self.sock or self.device_count <= 0:
            return False
        try:
            # UpdateLEDs (pkt_id = 1050) para cada dispositivo: [data_size(u32), led_count(u16), RGBA...]
            # Usa 60 LEDs como bloco compatível de preenchimento
            n_leds = 60
            color_bytes = struct.pack("<BBBB", r, g, b, 0) * n_leds
            body = struct.pack("<IH", 2 + len(color_bytes), n_leds) + color_bytes
            for idx in range(min(8, self.device_count)):
                self._send_pkt(idx, 1050, body)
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
        self.device_count = 0


# ==============================================================================
# 3. CONVERSÃO RGB -> CIE XY PARA PHILIPS HUE BRIDGE
# ==============================================================================
def rgb_to_hue_xy_bri(r: int, g: int, b: int) -> tuple[float, float, int]:
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    bri = max(1, min(254, int(round(max(rf, gf, bf) * 254))))
    rf = ((rf + 0.055) / 1.055) ** 2.4 if rf > 0.04045 else rf / 12.92
    gf = ((gf + 0.055) / 1.055) ** 2.4 if gf > 0.04045 else gf / 12.92
    bf = ((bf + 0.055) / 1.055) ** 2.4 if bf > 0.04045 else bf / 12.92
    X = rf * 0.664511 + gf * 0.154324 + bf * 0.162028
    Y = rf * 0.283881 + gf * 0.668433 + bf * 0.047685
    Z = rf * 0.000088 + gf * 0.072310 + bf * 0.986039
    s = X + Y + Z
    if s <= 1e-6:
        return 0.3127, 0.3290, 1
    return round(X / s, 4), round(Y / s, 4), bri


# ==============================================================================
# CONTROLADOR UNIFICADO PHILIPS AMBILIGHT / AMBIGLOW
# ==============================================================================
class PhilipsAmbilightController:
    """
    Controlador unificado de Ambilight para Monitores Philips (Evnia USB HID LampArray,
    Philips JointSpace LAN, Philips Hue Bridge e OpenRGB SDK) com animação suave em tempo real!
    """

    def __init__(self, initial_settings: Optional[dict] = None):
        cfg = initial_settings or {}
        self.enabled: bool = bool(cfg.get("enabled", True))
        self.mode: str = str(cfg.get("mode", "auto") or "auto").strip().lower()
        self.host: str = str(cfg.get("host", "") or "").strip()
        self.port: int = int(cfg.get("port", 1925) or 1925)
        self.api_key: str = str(cfg.get("api_key", "") or "").strip()
        self.group_id: str = str(cfg.get("group_id", "1") or "1").strip()

        self.manual_style: str = str(cfg.get("style", "solid") or "solid").strip().lower()
        self.manual_color: str = str(cfg.get("color", "#00D2FF") or "#00D2FF").upper()
        self.manual_secondary: str = str(cfg.get("secondary_color", "#003388") or "#003388").upper()
        self.brightness: int = max(0, min(100, int(cfg.get("brightness", 90))))
        self.speed: int = max(1, min(10, int(cfg.get("speed", 5))))

        self._lock = threading.Lock()
        self._hid_backend = HIDLampArrayBackend()
        self._openrgb_backend = OpenRGBBackend()
        self._active_backend: str = ""
        self._connected: bool = False
        self._status_msg: str = "A detetar monitores e Philips Ambiglow (USB HID LampArray)..."
        self._last_scan_ts: float = 0.0
        self._last_push_ts: float = 0.0
        self._last_auto_reassert_ts: float = 0.0
        self._jointspace_manual_set: bool = False

        self._detected_monitors: list[dict] = []
        self._has_ambilight_monitor: bool = False
        self._ambilight_monitor_name: str = ""

        self._active_style: str = self.manual_style
        self._active_color: str = self.manual_color
        self._active_secondary: str = self.manual_secondary
        self._active_brightness: int = self.brightness
        self._active_speed: int = self.speed
        self._active_rule_label: str = "Manual"
        self._telemetry_bars: dict = {"primary_pct": 100.0, "secondary_pct": 100.0}
        self._dirty: bool = True

        self.on_status_change: Optional[Callable[[dict], None]] = None
        self._refresh_monitors()

        self._stop_evt = threading.Event()
        self._thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._thread.start()

    def _refresh_monitors(self):
        info = detect_user_monitors(self._hid_backend)
        with self._lock:
            self._detected_monitors = info["monitors"]
            self._has_ambilight_monitor = bool(info["has_ambilight_monitor"])
            self._ambilight_monitor_name = info["ambilight_monitor_name"]

    def _notify_status(self):
        if self.on_status_change:
            try:
                self.on_status_change(self.get_status())
            except Exception:
                pass

    def rescan_now(self):
        with self._lock:
            self._last_scan_ts = 0.0
            self._connected = False
            self._dirty = True

    def update_manual_settings(
        self,
        enabled: Optional[bool] = None,
        mode: Optional[str] = None,
        host: Optional[str] = None,
        port: Optional[int] = None,
        api_key: Optional[str] = None,
        group_id: Optional[str] = None,
        style: Optional[str] = None,
        color: Optional[str] = None,
        secondary_color: Optional[str] = None,
        brightness: Optional[int] = None,
        speed: Optional[int] = None,
    ):
        need_rescan = False
        with self._lock:
            if enabled is not None:
                self.enabled = bool(enabled)
            if mode is not None and mode != self.mode:
                self.mode = str(mode).strip().lower() or "auto"
                need_rescan = True
            if host is not None and host != self.host:
                self.host = str(host).strip()
                need_rescan = True
            if port is not None:
                try:
                    self.port = max(1, min(65535, int(port)))
                except (TypeError, ValueError):
                    pass
            if api_key is not None:
                self.api_key = str(api_key).strip()
            if group_id is not None:
                self.group_id = str(group_id).strip() or "1"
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

            self._active_style = self.manual_style
            self._active_color = self.manual_color
            self._active_secondary = self.manual_secondary
            self._active_brightness = self.brightness
            self._active_speed = self.speed
            self._active_rule_label = "Manual"
            self._dirty = True
            if need_rescan:
                self._connected = False
                self._last_scan_ts = 0.0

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

    def compute_ambilight_zones(
        self,
        style: str,
        primary_rgb: tuple[int, int, int],
        secondary_rgb: tuple[int, int, int],
        brightness: int,
        t: float,
        speed: int = 5,
        telemetry_bars: Optional[dict] = None,
    ) -> list[tuple[int, int, int]]:
        """Calcula 4 zonas RGB (Esquerda, Topo, Direita, Baixo) para o monitor Ambilight."""
        br = max(0.0, min(1.0, int(brightness) / 100.0))
        spd = 0.4 + (max(1, min(10, int(speed))) * 0.25)
        ef = str(style or "solid").strip().lower()

        if br <= 0.001:
            return [(0, 0, 0)] * 4

        if ef == "solid":
            c = scale_rgb(primary_rgb, br)
            return [c, c, c, c]

        if ef == "breathing":
            w = 0.20 + 0.80 * (0.5 + 0.5 * math.sin(t * 2.2 * spd))
            c = scale_rgb(primary_rgb, br * w)
            return [c, c, c, c]

        if ef == "strobe":
            on = math.sin(t * 10.0 * spd) > 0.0
            c = scale_rgb(primary_rgb, br) if on else scale_rgb(secondary_rgb, br * 0.15)
            return [c, c, c, c]

        if ef == "police_emergency":
            flip = int(t * 4.5 * spd) % 2 == 0
            c1 = scale_rgb(primary_rgb, br) if flip else scale_rgb(secondary_rgb, br * 0.25)
            c2 = scale_rgb(secondary_rgb, br) if not flip else scale_rgb(primary_rgb, br * 0.25)
            return [c1, c1, c2, c2]

        if ef == "wave":
            zones = []
            for z in range(4):
                ph = 0.5 + 0.5 * math.sin(t * 2.8 * spd - z * 1.45)
                zones.append(scale_rgb(blend_rgb(secondary_rgb, primary_rgb, ph), br))
            return zones

        if ef == "damage_vignette":
            pulse = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 7.8 * spd))
            edge = scale_rgb(primary_rgb, br * pulse)
            top = scale_rgb(blend_rgb(secondary_rgb, primary_rgb, pulse), br * (0.5 + 0.5 * pulse))
            return [edge, top, edge, top]

        if ef == "quantum_stars":
            zones = []
            for z in range(4):
                tw = 0.5 + 0.5 * math.sin(t * 3.4 * spd + z * 2.3)
                col = blend_rgb(primary_rgb, (210, 245, 255), 0.15 + 0.65 * (tw ** 3))
                zones.append(scale_rgb(col, br))
            return zones

        if ef == "radar_sweep":
            active_z = int(t * 3.0 * spd) % 4
            return [
                scale_rgb(primary_rgb, br) if z == active_z else scale_rgb(secondary_rgb, br * 0.22)
                for z in range(4)
            ]

        if ef == "reactor_flame":
            zones = []
            for z in range(4):
                fl = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 7.5 * spd + z * 1.9))
                zones.append(scale_rgb(blend_rgb(secondary_rgb, primary_rgb, fl), br * fl))
            return zones

        if ef == "rainbow_nebula":
            zones = []
            for z in range(4):
                hue = ((z * 0.25) + (t * 0.14 * spd)) % 1.0
                rf, gf, bf = colorsys.hsv_to_rgb(hue, 0.92, br)
                zones.append((int(rf * 255), int(gf * 255), int(bf * 255)))
            return zones

        if ef == "health_bar_fkeys":
            pct = max(0.0, min(100.0, float((telemetry_bars or {}).get("primary_pct", 100.0))))
            col = (0, 230, 118) if pct > 60 else ((255, 170, 0) if pct > 30 else (255, 25, 45))
            c = scale_rgb(col, br)
            return [c, c, c, c]

        c = scale_rgb(primary_rgb, br)
        return [c, c, c, c]

    def _try_connect(self) -> bool:
        mode = self.mode
        self._hid_backend.close()
        self._openrgb_backend.close()
        self._active_backend = ""
        self._jointspace_manual_set = False
        self._refresh_monitors()

        # 1. USB HID LampArray (Philips Evnia Ambiglow)
        if mode in ("auto", "hid_lamparray"):
            if self._hid_backend.connect():
                self._active_backend = "hid_lamparray"
                self._connected = True
                self._status_msg = (
                    f"USB HID LampArray conectado: {self._hid_backend.device_name} "
                    f"(VID_{self._hid_backend.vid:04X}:PID_{self._hid_backend.pid:04X} • {self._hid_backend.lamp_count} LEDs)"
                )
                self._notify_status()
                return True
            if mode == "hid_lamparray":
                self._connected = False
                self._status_msg = "Monitor Philips USB HID LampArray não detetado (liga o cabo USB Upstream do monitor e desativa Windows Dynamic Lighting se houver conflito)."
                self._notify_status()
                return False

        # 2. Philips JointSpace LAN (TV/Monitor IP:1925)
        if mode == "jointspace" or (mode == "auto" and self.host and not self.api_key):
            if self.host:
                try:
                    url = f"http://{self.host}:{self.port}/6/ambilight/mode"
                    req = urllib.request.Request(
                        url,
                        data=json.dumps({"current": "manual"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=1.2):
                        pass
                    self._active_backend = "jointspace"
                    self._jointspace_manual_set = True
                    self._connected = True
                    self._status_msg = f"Philips Ambilight JointSpace conectado ({self.host}:{self.port})"
                    self._notify_status()
                    return True
                except Exception as e:
                    if mode == "jointspace":
                        self._connected = False
                        self._status_msg = f"JointSpace {self.host}:{self.port} indisponível ({e})"
                        self._notify_status()
                        return False
            elif mode == "jointspace":
                self._connected = False
                self._status_msg = "Indica o IP local do monitor/TV Philips para usar JointSpace."
                self._notify_status()
                return False

        # 3. Philips Hue Bridge
        if mode == "hue_bridge" or (mode == "auto" and self.host and self.api_key):
            if self.host and self.api_key:
                try:
                    url = f"http://{self.host}/api/{self.api_key}/groups/{self.group_id}"
                    with urllib.request.urlopen(url, timeout=1.2) as resp:
                        if resp.status == 200:
                            self._active_backend = "hue_bridge"
                            self._connected = True
                            self._status_msg = f"Philips Hue Bridge conectado ({self.host} • Grupo {self.group_id})"
                            self._notify_status()
                            return True
                except Exception as e:
                    if mode == "hue_bridge":
                        self._connected = False
                        self._status_msg = f"Hue Bridge {self.host} indisponível ({e})"
                        self._notify_status()
                        return False
            elif mode == "hue_bridge":
                self._connected = False
                self._status_msg = "Indica o IP da Philips Hue Bridge e a API Key (username)."
                self._notify_status()
                return False

        # 4. OpenRGB SDK Local (127.0.0.1:6742)
        if mode in ("auto", "openrgb"):
            if self._openrgb_backend.connect():
                self._active_backend = "openrgb"
                self._connected = True
                self._status_msg = f"OpenRGB SDK conectado ({self._openrgb_backend.device_count} dispositivo(s) LED)"
                self._notify_status()
                return True

        self._connected = False
        self._status_msg = (
            "Nenhum Philips Ambiglow USB (cabo USB Upstream), OpenRGB (6742) ou IP JointSpace/Hue ativo."
        )
        self._notify_status()
        return False

    def _push_frame(self, t: float):
        with self._lock:
            backend = self._active_backend
            style = self._active_style
            p_rgb = hex_to_rgb(self._active_color)
            s_rgb = hex_to_rgb(self._active_secondary, (0, 20, 60))
            br = self._active_brightness
            spd = self._active_speed
            bars = dict(self._telemetry_bars)
            host = self.host
            port = self.port
            api_key = self.api_key
            group_id = self.group_id
            self._dirty = False

        zones = self.compute_ambilight_zones(style, p_rgb, s_rgb, br, t, spd, bars)

        try:
            if backend == "hid_lamparray":
                if not self._hid_backend.push_zones(zones):
                    self._hid_backend._set_autonomous_mode(False)
                    if not self._hid_backend.push_zones(zones):
                        self._connected = False
            elif backend == "openrgb":
                if not self._openrgb_backend.push_solid(*zones[0]):
                    self._connected = False
            elif backend == "jointspace" and host:
                def _z(c):
                    return {"r": c[0], "g": c[1], "b": c[2]}
                payload = {
                    "layer1": {
                        "left": {str(i): _z(zones[0]) for i in range(4)},
                        "top": {str(i): _z(zones[1]) for i in range(7)},
                        "right": {str(i): _z(zones[2]) for i in range(4)},
                        "bottom": {str(i): _z(zones[3]) for i in range(7)},
                    }
                }
                req = urllib.request.Request(
                    f"http://{host}:{port}/6/ambilight/cached",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=0.9):
                    pass
            elif backend == "hue_bridge" and host and api_key:
                x, y, bri = rgb_to_hue_xy_bri(*zones[0])
                payload = {"on": br > 0, "xy": [x, y], "bri": bri, "transitiontime": 1}
                req = urllib.request.Request(
                    f"http://{host}/api/{api_key}/groups/{group_id}/action",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PUT",
                )
                with urllib.request.urlopen(req, timeout=0.9):
                    pass
        except Exception:
            self._connected = False

    def _worker_loop(self):
        while not self._stop_evt.is_set():
            if not self.enabled:
                if self._connected:
                    self._hid_backend.close()
                    self._openrgb_backend.close()
                    self._connected = False
                    self._notify_status()
                time.sleep(0.5)
                continue

            now = time.time()
            if not self._connected:
                if now - self._last_scan_ts >= 6.0:
                    self._last_scan_ts = now
                    self._try_connect()
                time.sleep(0.4)
                continue

            is_animated = self._active_style not in ("solid", "health_bar_fkeys")
            # Refresh contínuo anti-sobreposição (impede Evnia Precision Center / firmware de roubar o Ambiglow!)
            keepalive_interval = 0.75 if self._active_backend in ("hue_bridge", "jointspace") else 0.30
            need_keepalive = (now - self._last_push_ts >= keepalive_interval)
            if self._dirty or is_animated or need_keepalive:
                self._push_frame(now)
                self._last_push_ts = now
                step = 0.22 if self._active_backend in ("hue_bridge", "jointspace") else 0.065
                time.sleep(step if is_animated else 0.14)
            else:
                time.sleep(0.10)

    def export_config(self) -> dict:
        with self._lock:
            return {
                "enabled": self.enabled,
                "mode": self.mode,
                "host": self.host,
                "port": self.port,
                "api_key": self.api_key,
                "group_id": self.group_id,
                "style": self.manual_style,
                "color": self.manual_color,
                "secondary_color": self.manual_secondary,
                "brightness": self.brightness,
                "speed": self.speed,
            }

    def get_status(self) -> dict:
        with self._lock:
            has_ambi = bool(
                self._has_ambilight_monitor
                or self._connected
                or (self.mode in ("jointspace", "hue_bridge") and bool(self.host))
            )
            return {
                "enabled": self.enabled,
                "connected": self._connected,
                "backend": self._active_backend or self.mode,
                "status": "ready" if (self.enabled and self._connected) else ("disabled" if not self.enabled else "offline"),
                "message": self._status_msg if self.enabled else "Philips Ambilight desativado",
                "detected_monitors": list(self._detected_monitors),
                "has_ambilight_monitor": has_ambi,
                "ambilight_monitor_name": self._ambilight_monitor_name or self._hid_backend.device_name,
                "mode": self.mode,
                "host": self.host,
                "port": self.port,
                "group_id": self.group_id,
                "has_api_key": bool(self.api_key),
                "style": self._active_style,
                "manual_style": self.manual_style,
                "color": self._active_color,
                "secondary_color": self._active_secondary,
                "brightness": self._active_brightness,
                "speed": self._active_speed,
                "active_rule": self._active_rule_label,
                "modes": AMBILIGHT_MODES,
                "styles": AMBILIGHT_STYLES,
            }

    def close(self):
        self._stop_evt.set()
        self._hid_backend.close()
        self._openrgb_backend.close()
