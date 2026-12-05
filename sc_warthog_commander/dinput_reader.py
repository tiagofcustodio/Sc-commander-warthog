"""
DirectInput8 & WinMM Hardware Reader (True Dual-Engine)
Motor Primário: DirectInput8 nativo (dinput8.dll) — exatamente a mesma API usada pelo Star Citizen!
Suporta até 128 botões e 8 eixos (incluindo Sliders 0/1, Rx/Ry, Twist Rz), resolvendo 100%
a deteção do Logitech G / Saitek X56 Rhino Throttle (VID_0738&PID_A221 — 36 botões / 8 eixos),
Thrustmaster HOTAS Warthog, Dual T.16000M HOSAS, TWCS, TCA e T.Flight.
Fallback automático para WinMM (joyGetPosEx) sem exigir POV Hat.
"""

import ctypes
from ctypes import wintypes
import time
import threading
import winreg
from typing import Callable, Optional

from warthog_constants import (
    TM_VENDOR_ID,
    WARTHOG_JOYSTICK_PID,
    WARTHOG_THROTTLE_PID,
)
from hotas_devices import (
    identify_usb_device,
    VID_THRUSTMASTER,
    VID_SAITEK_MADCATZ,
    VID_SAITEK_LOGITECH,
    VID_LOGITECH,
)
from directinput8_backend import DirectInput8Manager, DirectInput8Device

winmm = ctypes.windll.winmm

JOY_RETURNX = 0x00000001
JOY_RETURNY = 0x00000002
JOY_RETURNZ = 0x00000004
JOY_RETURNR = 0x00000008
JOY_RETURNU = 0x00000010
JOY_RETURNV = 0x00000020
JOY_RETURNPOV = 0x00000040
JOY_RETURNBUTTONS = 0x00000080

JOY_RETURNALL = (
    JOY_RETURNX | JOY_RETURNY | JOY_RETURNZ |
    JOY_RETURNR | JOY_RETURNU | JOY_RETURNV |
    JOY_RETURNPOV | JOY_RETURNBUTTONS
)
JOY_RETURN_NOPOV = (
    JOY_RETURNX | JOY_RETURNY | JOY_RETURNZ |
    JOY_RETURNR | JOY_RETURNU | JOY_RETURNV |
    JOY_RETURNBUTTONS
)
JOY_RETURN_BASIC = (
    JOY_RETURNX | JOY_RETURNY | JOY_RETURNZ |
    JOY_RETURNR | JOY_RETURNPOV | JOY_RETURNBUTTONS
)
JOY_RETURN_4AXIS_NOPOV = (
    JOY_RETURNX | JOY_RETURNY | JOY_RETURNZ |
    JOY_RETURNR | JOY_RETURNBUTTONS
)
JOY_RETURN_XYB = JOY_RETURNX | JOY_RETURNY | JOY_RETURNBUTTONS

JOYERR_NOERROR = 0

# Palavras-chave de periféricos que NÃO são joysticks/manetes HOTAS (ex.: ratos gaming com analógico)
_IGNORED_PERIPHERAL_KEYWORDS = (
    "chakram", "mouse", "keyboard", "teclado", "rato", "headset",
    "wooting", "razer tartarus", "razer orbweaver", "3dconnexion",
    "spacemouse", "stream deck", "touchscreen", "virtual keyboard",
)

# Pares fisicamente impossíveis na Manete Logitech G / Saitek X56 Rhino:
# Se ambos os bits aparecerem a 1 no mesmo frame USB, trata-se 100% de um pacote corrompido / ghost input do X56!
_X56_THROTTLE_MUTEX_PAIRS = (
    (6, 7), (8, 9), (10, 11),                # SW 1-6 (toggles 2 posições opostas)
    (12, 13), (14, 15), (16, 17), (18, 19),  # TGL 1-4 (toggles 2 posições opostas)
    (20, 22), (21, 23),                      # H3 Hat (Cima/Baixo, Dir/Esq)
    (24, 26), (25, 27),                      # H4 Hat (Cima/Baixo, Dir/Esq)
    (28, 29),                                # K1 Rocker (Cima/Baixo)
    (30, 31),                                # Scroll Wheel (Frente/Trás)
    (34, 35), (34, 36), (35, 36),            # Seletor Rotativo MODE M1/M2/S1
)
_X56_THROTTLE_BASE_TOGGLES = frozenset(range(6, 20)) | frozenset((33,))
_X56_THROTTLE_MODE_BUTTONS = frozenset((34, 35, 36))


class JOYINFOEX(ctypes.Structure):
    _fields_ = [
        ('dwSize', wintypes.DWORD),
        ('dwFlags', wintypes.DWORD),
        ('dwXpos', wintypes.DWORD),
        ('dwYpos', wintypes.DWORD),
        ('dwZpos', wintypes.DWORD),
        ('dwRpos', wintypes.DWORD),
        ('dwUpos', wintypes.DWORD),
        ('dwVpos', wintypes.DWORD),
        ('dwButtons', wintypes.DWORD),
        ('dwButtonNumber', wintypes.DWORD),
        ('dwPOV', wintypes.DWORD),
        ('dwReserved1', wintypes.DWORD),
        ('dwReserved2', wintypes.DWORD)
    ]


class JOYCAPSW(ctypes.Structure):
    _fields_ = [
        ('wMid', wintypes.WORD),
        ('wPid', wintypes.WORD),
        ('szPname', wintypes.WCHAR * 32),
        ('wXmin', wintypes.UINT),
        ('wXmax', wintypes.UINT),
        ('wYmin', wintypes.UINT),
        ('wYmax', wintypes.UINT),
        ('wZmin', wintypes.UINT),
        ('wZmax', wintypes.UINT),
        ('wNumButtons', wintypes.UINT),
        ('wPeriodMin', wintypes.UINT),
        ('wPeriodMax', wintypes.UINT),
        ('wRmin', wintypes.UINT),
        ('wRmax', wintypes.UINT),
        ('wUmin', wintypes.UINT),
        ('wUmax', wintypes.UINT),
        ('wVmin', wintypes.UINT),
        ('wVmax', wintypes.UINT),
        ('wCaps', wintypes.UINT),
        ('wMaxAxes', wintypes.UINT),
        ('wNumAxes', wintypes.UINT),
        ('wMaxButtons', wintypes.UINT),
        ('szRegKey', wintypes.WCHAR * 32),
        ('szOEMVxD', wintypes.WCHAR * 260),
    ]


def _get_oem_device_name(mid: int, pid: int) -> str:
    """Obtém o nome real do dispositivo OEM no Registo do Windows (ex: 'Throttle - HOTAS Warthog')."""
    try:
        key_path = f"SYSTEM\\CurrentControlSet\\Control\\MediaProperties\\PrivateProperties\\Joystick\\OEM\\VID_{mid:04X}&PID_{pid:04X}"
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, key_path) as k:
                    val, _ = winreg.QueryValueEx(k, "OEMName")
                    if val:
                        return str(val)
            except OSError:
                continue
    except Exception:
        pass
    return ""


def _is_ignored_peripheral(name: str, btns: int, axes: int) -> bool:
    """Ignora interfaces HID vazias (0 botões e 0 eixos) e ratos/teclados gaming (ex: ROG Chakram)."""
    if btns == 0 and axes == 0:
        return True
    nl = (name or "").lower()
    return any(k in nl for k in _IGNORED_PERIPHERAL_KEYWORDS)


def _pov_to_dir(pov: int, prev_dir: str = "CENTER") -> str:
    """
    Converte valor de ângulo POV (centésimos de grau) em direção cardinal com histerese anti-diagonal:
    - Direções cardinais puras (±22.5°) disparam UP / RIGHT / DOWN / LEFT.
    - Diagonais (45°, 135°, 225°, 315°) mantêm a direção anterior (evita disparar 2 teclas ao inclinar o polegar num Hat 8-way!).
    """
    if pov < 0 or pov == 0xFFFF or pov > 36000:
        return "CENTER"
    if pov >= 33750 or pov <= 2250:
        return "UP"
    if 6750 <= pov <= 11250:
        return "RIGHT"
    if 15750 <= pov <= 20250:
        return "DOWN"
    if 24750 <= pov <= 29250:
        return "LEFT"
    # Zona diagonal intermédia (NE/SE/SW/NW): preserva direção ativa sem gerar falso disparo cruzado!
    return prev_dir if prev_dir != "CENTER" else "CENTER"


class WarthogDeviceWatcher:
    """
    Monitora em tempo real controladores HOTAS / HOSAS via DirectInput8 (primário)
    e WinMM (fallback), suportando Thrustmaster Warthog, Logitech G / Saitek X56 Rhino,
    Dual T.16000M HOSAS, TWCS, TCA e T.Flight.
    """

    def __init__(self):
        self.running = False
        self._thread: Optional[threading.Thread] = None

        # Backend DirectInput8 nativo (detecta >32 botões, 8 eixos, X56 Throttle sem falhas WinMM)
        self._di8 = DirectInput8Manager()
        self._di_stick_dev: Optional[DirectInput8Device] = None
        self._di_throttle_dev: Optional[DirectInput8Device] = None
        self._di_stick_info: Optional[dict] = None
        self._di_throttle_info: Optional[dict] = None
        self._backend_mode: str = "dinput8" if self._di8.available() else "winmm"
        self._winmm_slot_flags: dict[int, int] = {}

        # Slots/identificadores ativos confirmados (int WinMM ou guid_key DirectInput8)
        self.stick_slot = None
        self.throttle_slot = None
        self.stick_name: str = "Desconectado"
        self.throttle_name: str = "Desconectado"
        self.stick_ids: str = ""
        self.throttle_ids: str = ""
        self.detected_kit: str = "warthog"
        self.detected_stick_kit: Optional[str] = None
        self.detected_throttle_kit: Optional[str] = None
        self.left_device_role: str = "throttle"  # 'throttle' (HOTAS), 'stick' (HOSAS 2 Joysticks), ou 'none' (1 Stick)
        self.detected_devices: list[dict] = []
        self.diag_fast_poll: bool = False

        # Estados de botões anteriores (bitmasks arbitrárias até 64 bits)
        self.prev_stick_buttons = 0
        self.prev_throttle_buttons = 0
        self.prev_stick_pov = "CENTER"
        self.prev_throttle_pov = "CENTER"

        # Filtro Anti-Ghosting / Escudo X56 (5 camadas: mutex, burst, debounce base 55ms, pós-RGB, release-debounce)
        self.debounce_ms: int = 45
        self._pending_stick_press: dict[int, float] = {}
        self._pending_throttle_press: dict[int, float] = {}
        self._pending_throttle_release: dict[int, float] = {}
        self._pending_req_db_ms: dict[tuple[str, int], int] = {}
        self._confirmed_press_start: dict[tuple[str, int], float] = {}
        self._last_button_duration_ms: dict[tuple[str, int], int] = {}
        self._hat_press_start: dict[str, tuple[str, float]] = {}
        self._last_hat_duration_ms: dict[str, int] = {}
        self._last_hat_prev_dir: dict[str, str] = {}
        self._last_throttle_snap_off_ts: float = 0.0
        self._last_throttle_snap_off_btn: int = 0
        self._x56_quarantine_until: float = 0.0
        self._x56_rgb_transient_until: float = 0.0
        self._x56_last_ghost_log_ts: float = 0.0
        self._ghost_dedup_ts: dict[tuple, float] = {}
        self.x56_ghosts_blocked: int = 0

        # Estado do Detentor Físico IDLE CUTOFF (Apenas Warthog: Botões 29 e 30 da Manete)
        self.cutoff_left = False
        self.cutoff_right = False

        # Eixos atuais (0..65535)
        self.stick_axes = {"x": 32767, "y": 32767, "rz": 32767, "rx": 32767, "ry": 32767}
        self.throttle_axes = {
            "z": 65535,      # Manete Esquerda (0=Máx Frente, 65535=Idle Trás)
            "rz": 65535,     # Manete Direita Principal (0=Máx Frente, 65535=Idle Trás)
            "slider": 32767, # Roda Fricção / Rotativo F (Slider 1 / Speed Limiter)
            "slider2": 32767,# Rotativo G (Slider 2 — X56)
            "rty3": 32767,   # Rotativo Base RTY 3 (X56)
            "rty4": 32767,   # Rotativo Base RTY 4 (X56)
            "slew_x": 32767, # Mini-stick Slew / Polegar X
            "slew_y": 32767  # Mini-stick Slew / Polegar Y
        }

        # Callbacks
        self.on_button_change: Optional[Callable[[str, int, bool], None]] = None
        self.on_hat_change: Optional[Callable[[str, str], None]] = None
        self.on_axis_change: Optional[Callable[[str, str, int], None]] = None
        self.on_device_status_change: Optional[Callable[[bool, bool], None]] = None
        self.on_cutoff_change: Optional[Callable[[bool, bool], None]] = None
        self.on_ghost_blocked: Optional[Callable[[str], None]] = None
        self.on_ghost_event: Optional[Callable[[dict], None]] = None
        self.on_raw_sample: Optional[Callable[[str, Optional[int], int, Optional[dict], float], None]] = None
        self.on_log: Optional[Callable[[str], None]] = None

    def log(self, message: str):
        if self.on_log:
            self.on_log(message)
        else:
            print(f"[HOTASWatcher] {message}")

    def _poll_winmm_slot(self, slot: int, jie: JOYINFOEX) -> bool:
        """Lê um slot WinMM com fallback progressivo (inclui modo sem POV para X56 Throttle!)."""
        preferred = self._winmm_slot_flags.get(slot)
        flag_sequence = (
            [preferred] if preferred else []
        ) + [
            JOY_RETURNALL,
            JOY_RETURN_NOPOV,
            JOY_RETURN_BASIC,
            JOY_RETURN_4AXIS_NOPOV,
            JOY_RETURN_XYB,
            JOY_RETURNBUTTONS,
        ]
        seen = set()
        for fl in flag_sequence:
            if not fl or fl in seen:
                continue
            seen.add(fl)
            jie.dwSize = ctypes.sizeof(JOYINFOEX)
            jie.dwFlags = fl
            if winmm.joyGetPosEx(slot, ctypes.byref(jie)) == JOYERR_NOERROR:
                self._winmm_slot_flags[slot] = fl
                return True
        return False

    def _collect_raw_devices(self) -> tuple[str, list[dict]]:
        """
        Recolhe todos os dispositivos fisicamente ligados usando DirectInput8 (primário)
        e faz fallback automático para WinMM caso DI8 não encontre nenhum controlador.
        """
        # 1. Tenta DirectInput8 nativo (vê TODOS os dispositivos do Star Citizen: X56 36B/8E, Warthog, T.16000M...)
        if self._di8.available():
            di_devs = self._di8.enumerate_devices()
            enriched = []
            for d in di_devs:
                mid, pid = d["mid"], d["pid"]
                btns, axes = d["btns"], d["axes"]
                oem_name = d["name"] or _get_oem_device_name(mid, pid)
                if _is_ignored_peripheral(oem_name, btns, axes):
                    continue
                matched = identify_usb_device(mid, pid, oem_name)
                enriched.append({
                    **d,
                    "slot": d["guid_key"],
                    "backend": "dinput8",
                    "name": oem_name,
                    "matched": matched,
                    "kit": matched["kit"] if matched else "generic",
                    "role": matched["role"] if matched else ("throttle" if ("throttle" in oem_name.lower() or btns >= 20) else "stick"),
                    "brand": matched["brand"] if matched else "USB HID",
                    "model": matched["model"] if matched else oem_name,
                })
            if enriched:
                return "dinput8", enriched

        # 2. Fallback WinMM (joyGetDevCapsW + joyGetPosEx sem obrigar POV)
        num_devs = winmm.joyGetNumDevs()
        caps = JOYCAPSW()
        caps_size = ctypes.sizeof(JOYCAPSW)
        test_jie = JOYINFOEX()
        winmm_devs = []

        for slot in range(num_devs):
            if winmm.joyGetDevCapsW(slot, ctypes.byref(caps), caps_size) != JOYERR_NOERROR:
                continue
            if not self._poll_winmm_slot(slot, test_jie):
                continue

            mid = caps.wMid
            pid = caps.wPid
            btns = caps.wNumButtons
            axes = caps.wNumAxes
            oem_name = _get_oem_device_name(mid, pid) or caps.szPname
            if _is_ignored_peripheral(oem_name, btns, axes):
                continue
            matched = identify_usb_device(mid, pid, oem_name)
            winmm_devs.append({
                "slot": slot,
                "backend": "winmm",
                "mid": mid,
                "pid": pid,
                "vid_hex": f"{mid:04X}",
                "pid_hex": f"{pid:04X}",
                "btns": btns,
                "axes": axes,
                "name": oem_name,
                "matched": matched,
                "kit": matched["kit"] if matched else "generic",
                "role": matched["role"] if matched else ("throttle" if ("throttle" in oem_name.lower() or btns >= 20) else "stick"),
                "brand": matched["brand"] if matched else "USB HID",
                "model": matched["model"] if matched else oem_name,
            })

        return "winmm", winmm_devs

    def scan_devices(self):
        """
        Varre todos os controladores USB ligados em 2 passagens prioritárias:
        - Passagem 1: Atribui manetes dedicadas (Throttle) e o Manche principal (Stick) —
          impedindo que interfaces compostas ou 2º stick roubem o slot da manete!
        - Passagem 2: Só se NÃO houver manete dedicada, atribui um 2º stick real como HOSAS (Dual Stick).
        """
        backend, devs = self._collect_raw_devices()
        self._backend_mode = backend

        stick_dev = None
        throttle_dev = None
        left_role = "none"

        # PASSAGEM 1: Dispositivos conhecidos (matched) — Throttle dedicado + 1º Stick
        for d in devs:
            m = d.get("matched")
            if not m:
                continue
            if m["role"] == "throttle" and throttle_dev is None:
                throttle_dev = d
                left_role = "throttle"
            elif m["role"] == "stick" and stick_dev is None:
                stick_dev = d

        # PASSAGEM 2: Deteção por nome / assinatura de botões para controladores não tabelados
        for d in devs:
            if d is stick_dev or d is throttle_dev:
                continue
            nl = d["name"].lower()
            is_thr_hint = any(k in nl for k in ("throttle", "quadrant", "twcs", "tqs")) or d["btns"] >= 24
            if is_thr_hint and throttle_dev is None:
                throttle_dev = d
                left_role = "throttle"
            elif stick_dev is None and d["btns"] >= 8:
                stick_dev = d

        # PASSAGEM 3: Modo HOSAS (2º Joystick ligado simultaneamente quando NÃO há manete dedicada!)
        if throttle_dev is None:
            for d in devs:
                if d is stick_dev:
                    continue
                if d["btns"] >= 8 and d["axes"] >= 2:
                    throttle_dev = d
                    left_role = "stick"
                    break

        # PASSAGEM 4: Fallback para VIDs suportados (Thrustmaster / Saitek / Logitech)
        supported_vids = (VID_THRUSTMASTER, VID_SAITEK_MADCATZ, VID_SAITEK_LOGITECH, VID_LOGITECH)
        if stick_dev is None:
            for d in devs:
                if d is not throttle_dev and d["mid"] in supported_vids:
                    stick_dev = d
                    break
        if throttle_dev is None:
            for d in devs:
                if d is not stick_dev and d["mid"] in supported_vids:
                    throttle_dev = d
                    left_role = "throttle" if d["role"] == "throttle" else "stick"
                    break

        # Atualiza nomes, kits e info para abertura DirectInput8
        stick_found = stick_dev["slot"] if stick_dev else None
        throttle_found = throttle_dev["slot"] if throttle_dev else None
        self._di_stick_info = stick_dev if (stick_dev and backend == "dinput8") else None
        self._di_throttle_info = throttle_dev if (throttle_dev and backend == "dinput8") else None

        self.stick_name = stick_dev["model"] if stick_dev else "Desconectado"
        self.stick_ids = f"VID_{stick_dev['vid_hex']}&PID_{stick_dev['pid_hex']}" if stick_dev else ""
        if throttle_dev:
            self.throttle_name = (
                f"{throttle_dev['model']} (Esq. / HOSAS)"
                if left_role == "stick"
                else throttle_dev["model"]
            )
            self.throttle_ids = f"VID_{throttle_dev['vid_hex']}&PID_{throttle_dev['pid_hex']}"
        else:
            self.throttle_name = "Desconectado"
            self.throttle_ids = ""

        stick_kit = stick_dev["kit"] if (stick_dev and stick_dev["kit"] != "generic") else None
        throttle_kit = throttle_dev["kit"] if (throttle_dev and throttle_dev["kit"] != "generic") else None

        self.detected_stick_kit = stick_kit
        self.detected_throttle_kit = throttle_kit
        self.left_device_role = left_role if throttle_found is not None else "none"

        if stick_kit == "tm_t16000m" and throttle_kit == "tm_t16000m" and left_role == "stick":
            self.detected_kit = "tm_t16000m_hosas"
        elif stick_kit == "tm_t16000m" and throttle_found is None:
            self.detected_kit = "tm_t16000m_single"
        elif stick_kit or throttle_kit:
            self.detected_kit = stick_kit or throttle_kit

        # Guarda lista limpa (serializável em JSON para o WebSocket)
        self.detected_devices = [
            {
                "slot": str(d["slot"])[:12] if backend == "dinput8" else d["slot"],
                "backend": d["backend"],
                "mid": d["mid"],
                "pid": d["pid"],
                "vid_hex": d["vid_hex"],
                "pid_hex": d["pid_hex"],
                "btns": d["btns"],
                "axes": d["axes"],
                "name": d["name"],
                "kit": d["kit"],
                "role": d["role"],
                "brand": d["brand"],
                "model": d["model"],
            }
            for d in devs
        ]
        return stick_found, throttle_found

    def _close_di_stick(self):
        if self._di_stick_dev:
            self._di_stick_dev.close()
            self._di_stick_dev = None

    def _close_di_throttle(self):
        if self._di_throttle_dev:
            self._di_throttle_dev.close()
            self._di_throttle_dev = None

    def set_debounce_ms(self, ms: int) -> int:
        """Define o tempo mínimo (ms) de estabilidade de um botão antes de disparar (anti-ghosting X56: 0..200ms)."""
        try:
            self.debounce_ms = max(0, min(200, int(ms)))
        except (TypeError, ValueError):
            self.debounce_ms = 45
        return self.debounce_ms

    def notify_x56_usb_transient(self, duration_ms: int = 95):
        """Chamado quando o controlador X56 RGB escreve LEDs por USB — ativa guarda anti-queda de tensão 5V."""
        until = time.perf_counter() + max(0.02, duration_ms / 1000.0)
        if until > self._x56_rgb_transient_until:
            self._x56_rgb_transient_until = until

    def get_last_button_duration_ms(self, device: str, button: int) -> Optional[int]:
        return self._last_button_duration_ms.get((device, int(button)))

    def get_last_hat_duration_ms(self, device: str) -> Optional[int]:
        return self._last_hat_duration_ms.get(device)

    def get_last_hat_prev_dir(self, device: str) -> str:
        return self._last_hat_prev_dir.get(device, "CENTER")

    def _emit_ghost_blocked(
        self,
        reason: str,
        now_perf: float,
        device: str = "throttle",
        buttons: Optional[list[int]] = None,
        kind: str = "ghost",
        duration_ms: Optional[int] = None,
        threshold_ms: Optional[int] = None,
    ):
        btn_list = sorted(int(b) for b in (buttons or []) if int(b) > 0)
        dedup_key = (device, kind, tuple(btn_list))
        last_ts = self._ghost_dedup_ts.get(dedup_key, 0.0)
        min_gap = 0.16 if kind in ("quarantine", "mutex", "burst") else 0.05
        if (now_perf - last_ts) < min_gap:
            return
        self._ghost_dedup_ts[dedup_key] = now_perf
        self.x56_ghosts_blocked += 1

        event = {
            "device": device,
            "buttons": btn_list,
            "kind": kind,
            "duration_ms": int(duration_ms) if duration_ms is not None else None,
            "threshold_ms": int(threshold_ms) if threshold_ms is not None else None,
            "reason": reason,
            "total_blocked": self.x56_ghosts_blocked,
        }
        if self.on_ghost_event:
            try:
                self.on_ghost_event(event)
            except Exception:
                pass
        elif self.on_ghost_blocked:
            try:
                self.on_ghost_blocked(reason)
            except Exception:
                pass

    def _clear_pending_req_db(self, device: str):
        for k in [k for k in self._pending_req_db_ms if k[0] == device]:
            self._pending_req_db_ms.pop(k, None)

    def _clear_device_timing_state(self, device: str):
        self._clear_pending_req_db(device)
        for k in [k for k in self._confirmed_press_start if k[0] == device]:
            self._confirmed_press_start.pop(k, None)
        for k in [k for k in self._last_button_duration_ms if k[0] == device]:
            self._last_button_duration_ms.pop(k, None)
        self._hat_press_start.pop(device, None)
        self._last_hat_duration_ms.pop(device, None)
        self._last_hat_prev_dir.pop(device, None)

    def _fire_button_press(self, device: str, b: int, start_perf: float):
        self._confirmed_press_start[(device, b)] = start_perf
        self._last_button_duration_ms.pop((device, b), None)
        if self.on_button_change:
            self.on_button_change(device, b, True)

    def _fire_button_release(self, device: str, b: int, now_perf: float):
        start_ts = self._confirmed_press_start.pop((device, b), None)
        if start_ts is not None:
            self._last_button_duration_ms[(device, b)] = max(1, int(round((now_perf - start_ts) * 1000.0)))
        else:
            self._last_button_duration_ms.pop((device, b), None)
        if self.on_button_change:
            self.on_button_change(device, b, False)

    def _process_button_mask(
        self,
        device: str,
        curr_buttons: int,
        prev_buttons: int,
        pending_map: dict[int, float],
        max_btn: int,
        now_perf: float,
        exempt_buttons: tuple[int, ...] = (),
        latching_buttons: tuple[int, ...] = (),
        pending_release_map: Optional[dict[int, float]] = None,
        is_x56_throttle: bool = False,
    ) -> int:
        """
        Processa transições de botões com Escudo Anti-Ghost de 5 camadas (X56 & Warthog):
        1. Pares fisicamente impossíveis no X56 (ex: SW1+SW2, TGL ▲+▼, H3/H4 opostos) -> descarta frame + quarentena 180ms.
        2. Rajadas simultâneas (ghost bursts do X56: >=2 toggles da base ou >=3 botões em <45ms) -> bloqueio + quarentena 180ms.
        3. Debounce inteligente: base toggles X56 (SW1-6 / TGL1-4) têm mínimo de 55ms; pós-escrita RGB exige 85ms.
        4. Release-debounce simétrico + guarda pós-snap de 55ms nos switches metálicos latching (evita crosstalk ao passar a OFF).
        5. Scroll wheel X56 (BTN 30/31) protegido contra picos de 1 frame (<20ms), pares impossíveis e quarentena.
        Todos os bloqueios ghost são reportados ao Monitor de Eventos com botão e duração exata (ms).
        """
        db_sec = self.debounce_ms / 1000.0
        new_prev = prev_buttons

        # CAMADA 1 (X56): Deteção de pares fisicamente impossíveis no mesmo pacote USB (shift-register corrompido!)
        if is_x56_throttle and db_sec > 0.0:
            for a, b in _X56_THROTTLE_MUTEX_PAIRS:
                if (curr_buttons & (1 << (a - 1))) and (curr_buttons & (1 << (b - 1))):
                    pending_map.clear()
                    self._clear_pending_req_db(device)
                    self._x56_quarantine_until = max(self._x56_quarantine_until, now_perf + 0.180)
                    self._emit_ghost_blocked(
                        f"Pacote USB X56 corrompido (BTN {a:02d}+{b:02d} impossíveis em simultâneo)",
                        now_perf,
                        device=device,
                        buttons=[a, b],
                        kind="mutex",
                        duration_ms=0,
                    )
                    return new_prev

        # CAMADA 2 (X56): Deteção de rajadas multi-botão (ghost burst clássico de queda de tensão 5V no X56 Throttle!)
        in_x56_quarantine = is_x56_throttle and db_sec > 0.0 and (now_perf < self._x56_quarantine_until)
        burst_triggered_this_frame = False
        if is_x56_throttle and db_sec > 0.0 and not in_x56_quarantine:
            rising_mask = curr_buttons & (~prev_buttons)
            if rising_mask:
                burst_btns = set()
                earliest_ts = now_perf
                for b_idx in range(1, max_btn + 1):
                    if b_idx in _X56_THROTTLE_MODE_BUTTONS:
                        continue
                    if rising_mask & (1 << (b_idx - 1)):
                        burst_btns.add(b_idx)
                for pb, first_ts in list(pending_map.items()):
                    if pb not in _X56_THROTTLE_MODE_BUTTONS and (now_perf - first_ts) <= 0.045:
                        burst_btns.add(pb)
                        if first_ts < earliest_ts:
                            earliest_ts = first_ts
                base_burst = sum(1 for b_idx in burst_btns if b_idx in _X56_THROTTLE_BASE_TOGGLES)
                if base_burst >= 2 or len(burst_btns) >= 3:
                    span_ms = max(1, int(round((now_perf - earliest_ts) * 1000.0)))
                    pending_map.clear()
                    self._clear_pending_req_db(device)
                    self._x56_quarantine_until = max(self._x56_quarantine_until, now_perf + 0.180)
                    btn_list = sorted(burst_btns)
                    self._emit_ghost_blocked(
                        f"Rajada Ghost X56 ({len(btn_list)} botões simultâneos na manete)",
                        now_perf,
                        device=device,
                        buttons=btn_list,
                        kind="burst",
                        duration_ms=span_ms,
                    )
                    in_x56_quarantine = True
                    burst_triggered_this_frame = True

        # 1. Verifica subidas/descidas em todos os botões alterados ou em espera de confirmação
        check_mask = (curr_buttons ^ prev_buttons)
        for pb in list(pending_map.keys()):
            check_mask |= (1 << (pb - 1))
        if pending_release_map:
            for pb in list(pending_release_map.keys()):
                check_mask |= (1 << (pb - 1))

        if not check_mask:
            return new_prev

        # Se um interruptor latching da manete acabou de passar para OFF (<50ms), exige confirmação extra (55ms)
        # em QUALQUER outro botão que tente disparar imediatamente a seguir (bloqueia crosstalk mecânico/EMI!)
        crosstalk_active = (
            device == "throttle"
            and db_sec > 0.0
            and (now_perf - self._last_throttle_snap_off_ts) < 0.050
        )
        x56_rgb_guard = is_x56_throttle and db_sec > 0.0 and (now_perf < self._x56_rgb_transient_until)

        for b in range(1, max_btn + 1):
            mask = 1 << (b - 1)
            if not (check_mask & mask):
                continue
            is_phys_down = bool(curr_buttons & mask)
            was_confirmed_down = bool(prev_buttons & mask)

            if is_phys_down:
                # Se recuperou antes do release-debounce terminar -> micro-corte/crosstalk reportado como ghost!
                if pending_release_map is not None:
                    rel_ts = pending_release_map.pop(b, None)
                    if rel_ts is not None:
                        drop_ms = max(1, int(round((now_perf - rel_ts) * 1000.0)))
                        self._emit_ghost_blocked(
                            f"Micro-corte / Crosstalk filtrado em BTN {b:02d}",
                            now_perf,
                            device=device,
                            buttons=[b],
                            kind="release_glitch",
                            duration_ms=drop_ms,
                            threshold_ms=int(round(min(db_sec, 0.035) * 1000.0)),
                        )

                if not was_confirmed_down:
                    # Durante quarentena ghost do X56, ignora novas subidas e reporta ao Monitor de Eventos!
                    if in_x56_quarantine:
                        pending_map.pop(b, None)
                        self._pending_req_db_ms.pop((device, b), None)
                        if not burst_triggered_this_frame:
                            self._emit_ghost_blocked(
                                f"Bloqueado em quarentena Anti-Ghost X56 (BTN {b:02d})",
                                now_perf,
                                device=device,
                                buttons=[b],
                                kind="quarantine",
                                duration_ms=0,
                            )
                        continue
                    if db_sec <= 0.0 or b in exempt_buttons:
                        pending_map.pop(b, None)
                        self._pending_req_db_ms.pop((device, b), None)
                        new_prev |= mask
                        self._fire_button_press(device, b, now_perf)
                    else:
                        req_db = db_sec
                        guard_tag = ""
                        if is_x56_throttle:
                            if b in (30, 31):
                                req_db = min(db_sec, 0.020) if db_sec < 0.060 else min(db_sec, 0.035)
                            elif b in _X56_THROTTLE_BASE_TOGGLES and db_sec >= 0.020:
                                req_db = max(req_db, 0.055)
                            if x56_rgb_guard:
                                req_db = max(req_db, 0.085)
                                guard_tag = "pós-RGB"
                        if crosstalk_active and b != self._last_throttle_snap_off_btn:
                            req_db = max(req_db, 0.055)
                            guard_tag = "crosstalk"

                        req_ms = int(round(req_db * 1000.0))
                        first_ts = pending_map.get(b)
                        if first_ts is None:
                            pending_map[b] = now_perf
                            self._pending_req_db_ms[(device, b)] = req_ms
                        else:
                            if req_ms > self._pending_req_db_ms.get((device, b), 0):
                                self._pending_req_db_ms[(device, b)] = req_ms
                            if (now_perf - first_ts) >= req_db:
                                pending_map.pop(b, None)
                                self._pending_req_db_ms.pop((device, b), None)
                                new_prev |= mask
                                self._fire_button_press(device, b, first_ts)
            else:
                # Se caiu antes do tempo de debounce -> PULSO GHOST detetado e enviado ao Monitor de Eventos!
                aborted_ts = pending_map.pop(b, None)
                req_ms_saved = self._pending_req_db_ms.pop((device, b), int(round(db_sec * 1000.0)))
                if aborted_ts is not None and not was_confirmed_down:
                    ghost_ms = max(1, int(round((now_perf - aborted_ts) * 1000.0)))
                    extra_ctx = " (guarda pós-RGB)" if x56_rgb_guard else (" (crosstalk)" if crosstalk_active else "")
                    self._emit_ghost_blocked(
                        f"Pulso Ghost curto rejeitado{extra_ctx} (< {req_ms_saved}ms)",
                        now_perf,
                        device=device,
                        buttons=[b],
                        kind="debounce_spike",
                        duration_ms=ghost_ms,
                        threshold_ms=req_ms_saved,
                    )

                if was_confirmed_down:
                    if pending_release_map is not None and db_sec > 0.0 and b in latching_buttons:
                        first_rel = pending_release_map.get(b)
                        if first_rel is None:
                            pending_release_map[b] = now_perf
                        elif (now_perf - first_rel) >= min(db_sec, 0.035):
                            pending_release_map.pop(b, None)
                            new_prev &= ~mask
                            if device == "throttle":
                                self._last_throttle_snap_off_ts = now_perf
                                self._last_throttle_snap_off_btn = b
                            self._fire_button_release(device, b, first_rel)
                    else:
                        new_prev &= ~mask
                        if device == "throttle" and b in latching_buttons:
                            self._last_throttle_snap_off_ts = now_perf
                            self._last_throttle_snap_off_btn = b
                        self._fire_button_release(device, b, now_perf)

        return new_prev

    def rescan_now(self):
        """Força re-scan imediato e reabre handles DirectInput8 (usado pelo botão Re-escanear USB)."""
        new_stick, new_throttle = self.scan_devices()
        self._close_di_stick()
        self._close_di_throttle()
        self._pending_stick_press.clear()
        self._pending_throttle_press.clear()
        self._pending_throttle_release.clear()
        self._clear_device_timing_state("stick")
        self._clear_device_timing_state("throttle")
        self.stick_slot = new_stick
        self.throttle_slot = new_throttle
        if self._backend_mode == "dinput8":
            if new_stick is not None and self._di_stick_info:
                self._di_stick_dev = self._di8.open_device(self._di_stick_info)
                if self._di_stick_dev:
                    self._di_stick_dev.poll()
                    self.prev_stick_buttons = self._di_stick_dev.get_buttons_mask()
            if new_throttle is not None and self._di_throttle_info:
                self._di_throttle_dev = self._di8.open_device(self._di_throttle_info)
                if self._di_throttle_dev:
                    self._di_throttle_dev.poll()
                    self.prev_throttle_buttons = self._di_throttle_dev.get_buttons_mask()
        else:
            jie = JOYINFOEX()
            if isinstance(new_stick, int) and self._poll_winmm_slot(new_stick, jie):
                self.prev_stick_buttons = jie.dwButtons
            if isinstance(new_throttle, int) and self._poll_winmm_slot(new_throttle, jie):
                self.prev_throttle_buttons = jie.dwButtons
        return new_stick, new_throttle

    def start(self):
        """Inicia a thread de monitorização a 50Hz."""
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self.log(f"Monitorização HOTAS iniciada (Motor: {self._backend_mode.upper()}).")

    def stop(self):
        """Para a monitorização e liberta handles DirectInput8."""
        self.running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._close_di_stick()
        self._close_di_throttle()
        self.log("Monitorização de dispositivos parada.")

    def _sync_initial_throttle_switches(self, buttons_mask: int):
        """Sincroniza o estado físico inicial dos interruptores fixos da Manete Warthog."""
        for b in (6, 7, 8, 9, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23, 25, 26, 29, 30):
            is_down = bool(buttons_mask & (1 << (b - 1)))
            if is_down and self.on_button_change:
                self.on_button_change("throttle", b, True)

    def _read_stick_state(self, jie_stick: JOYINFOEX) -> Optional[tuple[int, int, dict]]:
        """Devolve (buttons_mask, pov, axes_dict) ou None se desconectado."""
        if self._backend_mode == "dinput8":
            if self._di_stick_dev and self._di_stick_dev.poll():
                return (
                    self._di_stick_dev.get_buttons_mask(),
                    self._di_stick_dev.get_pov(),
                    self._di_stick_dev.get_axes(),
                )
            return None
        else:
            if isinstance(self.stick_slot, int) and self._poll_winmm_slot(self.stick_slot, jie_stick):
                return (
                    jie_stick.dwButtons,
                    jie_stick.dwPOV,
                    {
                        "x": jie_stick.dwXpos,
                        "y": jie_stick.dwYpos,
                        "z": jie_stick.dwZpos,
                        "rx": jie_stick.dwUpos,
                        "ry": jie_stick.dwVpos,
                        "rz": jie_stick.dwRpos,
                        "slider0": jie_stick.dwUpos,
                        "slider1": jie_stick.dwVpos,
                    },
                )
            return None

    def _read_throttle_state(self, jie_throttle: JOYINFOEX) -> Optional[tuple[int, int, dict]]:
        """Devolve (buttons_mask, pov, axes_dict) ou None se desconectado."""
        if self._backend_mode == "dinput8":
            if self._di_throttle_dev and self._di_throttle_dev.poll():
                return (
                    self._di_throttle_dev.get_buttons_mask(),
                    self._di_throttle_dev.get_pov(),
                    self._di_throttle_dev.get_axes(),
                )
            return None
        else:
            if isinstance(self.throttle_slot, int) and self._poll_winmm_slot(self.throttle_slot, jie_throttle):
                return (
                    jie_throttle.dwButtons,
                    jie_throttle.dwPOV,
                    {
                        "x": jie_throttle.dwXpos,
                        "y": jie_throttle.dwYpos,
                        "z": jie_throttle.dwZpos,
                        "rx": jie_throttle.dwUpos,
                        "ry": jie_throttle.dwVpos,
                        "rz": jie_throttle.dwRpos,
                        "slider0": jie_throttle.dwUpos,
                        "slider1": jie_throttle.dwVpos,
                    },
                )
            return None

    def _loop(self):
        jie_stick = JOYINFOEX()
        jie_throttle = JOYINFOEX()

        last_scan_time = 0.0
        last_stick_status = False
        last_throttle_status = False

        while self.running:
            now = time.time()
            # Re-escaneia dispositivos a cada 1.5s se faltar stick ou manete
            if (self.stick_slot is None or self.throttle_slot is None) and (now - last_scan_time > 1.5):
                new_stick, new_throttle = self.scan_devices()

                if new_stick != self.stick_slot:
                    self._close_di_stick()
                    self.stick_slot = new_stick
                    if new_stick is not None:
                        if self._backend_mode == "dinput8" and self._di_stick_info:
                            self._di_stick_dev = self._di8.open_device(self._di_stick_info)
                            if self._di_stick_dev:
                                self._di_stick_dev.poll()
                                self.prev_stick_buttons = self._di_stick_dev.get_buttons_mask()
                        self.log(f"Manche detetado ({self._backend_mode}): {self.stick_name}")

                if new_throttle != self.throttle_slot:
                    self._close_di_throttle()
                    self.throttle_slot = new_throttle
                    if new_throttle is not None:
                        if self._backend_mode == "dinput8" and self._di_throttle_info:
                            self._di_throttle_dev = self._di8.open_device(self._di_throttle_info)
                            if self._di_throttle_dev:
                                self._di_throttle_dev.poll()
                                init_mask = self._di_throttle_dev.get_buttons_mask()
                                self.prev_throttle_buttons = init_mask
                                if self.detected_throttle_kit == "warthog":
                                    self._sync_initial_throttle_switches(init_mask)
                        elif isinstance(new_throttle, int) and self._poll_winmm_slot(new_throttle, jie_throttle):
                            self.prev_throttle_buttons = jie_throttle.dwButtons
                            if self.detected_throttle_kit == "warthog":
                                self._sync_initial_throttle_switches(jie_throttle.dwButtons)
                        self.log(f"Manete detetada ({self._backend_mode}): {self.throttle_name}")

                last_scan_time = now

            stick_connected = False
            throttle_connected = False

            now_perf = time.perf_counter()

            # 1. Leitura do Manche (Stick)
            if self.stick_slot is not None:
                st = self._read_stick_state(jie_stick)
                if st is not None:
                    stick_connected = True
                    curr_buttons, pov_raw, ax = st
                    if self.on_raw_sample:
                        try:
                            self.on_raw_sample("stick", curr_buttons, pov_raw, ax, now_perf)
                        except Exception:
                            pass
                    self.prev_stick_buttons = self._process_button_mask(
                        "stick", curr_buttons, self.prev_stick_buttons,
                        self._pending_stick_press, 32, now_perf,
                    )

                    pov_dir = _pov_to_dir(pov_raw, self.prev_stick_pov)
                    if pov_dir != self.prev_stick_pov:
                        prev_d = self.prev_stick_pov
                        self.prev_stick_pov = pov_dir
                        self._last_hat_prev_dir["stick"] = prev_d
                        old_entry = self._hat_press_start.pop("stick", None)
                        if old_entry is not None:
                            self._last_hat_duration_ms["stick"] = max(1, int(round((now_perf - old_entry[1]) * 1000.0)))
                        else:
                            self._last_hat_duration_ms.pop("stick", None)
                        if pov_dir != "CENTER":
                            self._hat_press_start["stick"] = (pov_dir, now_perf)
                        if self.on_hat_change:
                            self.on_hat_change("stick", pov_dir)

                    self.stick_axes["x"] = ax["x"]
                    self.stick_axes["y"] = ax["y"]
                    self.stick_axes["rz"] = ax["rz"]
                    self.stick_axes["rx"] = ax["rx"]
                    self.stick_axes["ry"] = ax["ry"]
                    if self.on_axis_change:
                        self.on_axis_change("stick", "x", ax["x"])
                        self.on_axis_change("stick", "y", ax["y"])
                        self.on_axis_change("stick", "rz", ax["rz"])
                else:
                    if self.on_raw_sample:
                        try:
                            self.on_raw_sample("stick", None, 0xFFFF, None, now_perf)
                        except Exception:
                            pass
                    self._close_di_stick()
                    self._pending_stick_press.clear()
                    self._clear_device_timing_state("stick")
                    self.prev_stick_buttons = 0
                    self.prev_stick_pov = "CENTER"
                    self.stick_slot = None
                    self.stick_name = "Desconectado"

            # 2. Leitura da Manete (Throttle / 2º Stick HOSAS)
            if self.throttle_slot is not None:
                th = self._read_throttle_state(jie_throttle)
                if th is not None:
                    throttle_connected = True
                    curr_buttons, pov_raw, ax = th
                    if self.on_raw_sample:
                        try:
                            self.on_raw_sample("throttle", curr_buttons, pov_raw, ax, now_perf)
                        except Exception:
                            pass

                    # Idle Cutoff apenas no Thrustmaster Warthog (Botões 29/30)
                    if self.detected_throttle_kit == "warthog":
                        cut_l = bool(curr_buttons & (1 << 28))
                        cut_r = bool(curr_buttons & (1 << 29))
                    else:
                        cut_l = False
                        cut_r = False
                    if (cut_l != self.cutoff_left) or (cut_r != self.cutoff_right):
                        self.cutoff_left = cut_l
                        self.cutoff_right = cut_r
                        if self.on_cutoff_change:
                            self.on_cutoff_change(cut_l, cut_r)

                    # Lê até 40 botões com Escudo Anti-Ghost 5 camadas (X56 mutex + burst + debounce + release-debounce)
                    is_x56_thr = (self.detected_throttle_kit == "saitek_x56")
                    latching_thr = (
                        (6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 33, 34, 35, 36)
                        if is_x56_thr
                        else (7, 9, 10, 13, 14, 16, 17, 18, 19, 20, 22, 23, 24, 25, 27, 28, 29, 30, 31, 32)
                    )
                    self.prev_throttle_buttons = self._process_button_mask(
                        "throttle", curr_buttons, self.prev_throttle_buttons,
                        self._pending_throttle_press, 40, now_perf,
                        exempt_buttons=(),
                        latching_buttons=latching_thr,
                        pending_release_map=self._pending_throttle_release,
                        is_x56_throttle=is_x56_thr,
                    )

                    pov_dir = _pov_to_dir(pov_raw, self.prev_throttle_pov)
                    if pov_dir != self.prev_throttle_pov:
                        prev_d = self.prev_throttle_pov
                        self.prev_throttle_pov = pov_dir
                        self._last_hat_prev_dir["throttle"] = prev_d
                        old_entry = self._hat_press_start.pop("throttle", None)
                        if old_entry is not None:
                            self._last_hat_duration_ms["throttle"] = max(1, int(round((now_perf - old_entry[1]) * 1000.0)))
                        else:
                            self._last_hat_duration_ms.pop("throttle", None)
                        if pov_dir != "CENTER":
                            self._hat_press_start["throttle"] = (pov_dir, now_perf)
                        if self.on_hat_change:
                            self.on_hat_change("throttle", pov_dir)

                    # Mapeamento de Eixos da Manete consoante o hardware ligado:
                    # - Logitech / Saitek X56 Throttle:
                    #   x = Alavanca Esq., y = Alavanca Dir., slider0 = Rotativo F (Speed Limiter),
                    #   rx/ry = Mini-Stick do Polegar
                    # - Thrustmaster Warthog / outros:
                    #   z = Alavanca Esq., rz = Alavanca Dir., slider0 = Roda Cinzenta (Slider 1),
                    #   x/y = Mini-Stick Slew
                    if self.detected_throttle_kit == "saitek_x56":
                        self.throttle_axes["z"] = ax["x"]
                        self.throttle_axes["rz"] = ax["y"]
                        self.throttle_axes["slider"] = ax["slider0"] if self._backend_mode == "dinput8" else ax["z"]
                        self.throttle_axes["slider2"] = ax["slider1"]
                        self.throttle_axes["rty3"] = ax["rz"]
                        self.throttle_axes["rty4"] = ax["z"]
                        self.throttle_axes["slew_x"] = ax["rx"]
                        self.throttle_axes["slew_y"] = ax["ry"]
                    else:
                        self.throttle_axes["z"] = ax["z"]
                        self.throttle_axes["rz"] = ax["rz"]
                        self.throttle_axes["slider"] = ax["slider0"]
                        self.throttle_axes["slider2"] = ax["slider1"]
                        self.throttle_axes["rty3"] = ax["rz"]
                        self.throttle_axes["rty4"] = ax["z"]
                        self.throttle_axes["slew_x"] = ax["x"]
                        self.throttle_axes["slew_y"] = ax["y"]

                    if self.on_axis_change:
                        self.on_axis_change("throttle", "z", self.throttle_axes["z"])
                        self.on_axis_change("throttle", "rz", self.throttle_axes["rz"])
                        self.on_axis_change("throttle", "slider", self.throttle_axes["slider"])
                else:
                    if self.on_raw_sample:
                        try:
                            self.on_raw_sample("throttle", None, 0xFFFF, None, now_perf)
                        except Exception:
                            pass
                    self._close_di_throttle()
                    self._pending_throttle_press.clear()
                    self._pending_throttle_release.clear()
                    self._clear_device_timing_state("throttle")
                    self.prev_throttle_buttons = 0
                    self.prev_throttle_pov = "CENTER"
                    self.throttle_slot = None
                    self.throttle_name = "Desconectado"

            # Notifica mudança de status de conexão
            if (stick_connected != last_stick_status) or (throttle_connected != last_throttle_status):
                last_stick_status = stick_connected
                last_throttle_status = throttle_connected
                if self.on_device_status_change:
                    self.on_device_status_change(stick_connected, throttle_connected)

            # Polling a ~333Hz durante o diagnóstico de ghosting ou 100Hz (~10ms) em operação normal
            time.sleep(0.003 if self.diag_fast_poll else 0.01)
