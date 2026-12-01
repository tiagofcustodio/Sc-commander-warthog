"""
Input Sender - Hardware Scancode Emulation (DirectInput / Star Citizen Ready)
Módulo de injeção de teclas e rato ao nível de hardware (SendInput com Scancodes Set-1):
- Suporte exato e independente para LSHIFT / RSHIFT, LCTRL / RCTRL, LALT / RALT (sem bugs de flag EXTENDEDKEY)
- Suporte completo para pontuação, F1-F12, Numpad, setas, botões do rato (MOUSE1..5) e roda (MWHEEL_UP/DOWN)
- Suporte para clique contínuo (Hold) com ou sem modificadores
- Proteção de foco configurável: 'sc_only' (só envia dentro do StarCitizen.exe), 'anywhere' (Notepad/outros jogos)
  ou 'simulate' (teste seguro sem enviar teclas ao Windows)
"""

import ctypes
from ctypes import wintypes
import os
import time
import threading
from typing import Optional

# Instâncias WinDLL privadas (evita conflitos globais de argtypes)
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Win32 Constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
XBUTTON1 = 0x0001
XBUTTON2 = 0x0002
WHEEL_DELTA = 120

KEYEVENTF_KEYDOWN = 0x0000
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

MAPVK_VK_TO_VSC = 0
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Protótipos Win32 64-bit safe
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND

_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD

_user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
_user32.MapVirtualKeyW.restype = wintypes.UINT

_user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
_user32.VkKeyScanW.restype = ctypes.c_short

_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = ctypes.c_void_p

_kernel32.QueryFullProcessImageNameW.argtypes = [
    ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = wintypes.BOOL


# Mouse button mapping: key_name -> (down_flag, up_flag, mouseData)
MOUSE_BUTTONS = {
    "MOUSE1": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, 0),
    "LMB": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, 0),
    "MOUSE2": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, 0),
    "RMB": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, 0),
    "MOUSE3": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
    "MMB": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
    "MOUSE4": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON1),
    "MOUSE5": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON2),
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT(ctypes.Structure):
    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", _INPUT_UNION),
    ]


_user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
_user32.SendInput.restype = wintypes.UINT

# Tabela exata de Scancodes Hardware IBM AT Set-1: nome -> (scancode, is_extended)
# Nota crítica: RSHIFT (0x36) NÃO é extended! Apenas RCTRL (0xE0 0x1D) e RALT (0xE0 0x38) são extended!
EXACT_SCANCODES: dict[str, tuple[int, bool]] = {
    # Modificadores (Esquerda vs Direita exatos para Star Citizen / DirectInput)
    "SHIFT": (0x2A, False),
    "LSHIFT": (0x2A, False),
    "RSHIFT": (0x36, False),
    "CTRL": (0x1D, False),
    "LCTRL": (0x1D, False),
    "RCTRL": (0x1D, True),
    "ALT": (0x38, False),
    "LALT": (0x38, False),
    "RALT": (0x38, True),
    "ALTGR": (0x38, True),
    "LWIN": (0x5B, True),
    "RWIN": (0x5C, True),

    # Teclas especiais / controlo
    "ESC": (0x01, False),
    "ESCAPE": (0x01, False),
    "BACKSPACE": (0x0E, False),
    "TAB": (0x0F, False),
    "ENTER": (0x1C, False),
    "RETURN": (0x1C, False),
    "SPACE": (0x39, False),
    "CAPSLOCK": (0x3A, False),
    "SCROLLLOCK": (0x46, False),
    "NUMLOCK": (0x45, True),
    "PRINTSCREEN": (0x37, True),
    "PAUSE": (0x45, False),

    # Navegação (todas extended 0xE0)
    "INSERT": (0x52, True),
    "DELETE": (0x53, True),
    "HOME": (0x47, True),
    "END": (0x4F, True),
    "PGUP": (0x49, True),
    "PAGEUP": (0x49, True),
    "PGDN": (0x51, True),
    "PAGEDOWN": (0x51, True),
    "UP": (0x48, True),
    "DOWN": (0x50, True),
    "LEFT": (0x4B, True),
    "RIGHT": (0x4D, True),

    # Teclas de Função F1..F12
    "F1": (0x3B, False), "F2": (0x3C, False), "F3": (0x3D, False), "F4": (0x3E, False),
    "F5": (0x3F, False), "F6": (0x40, False), "F7": (0x41, False), "F8": (0x42, False),
    "F9": (0x43, False), "F10": (0x44, False), "F11": (0x57, False), "F12": (0x58, False),

    # Numpad (scancodes físicos do teclado numérico)
    "NUM0": (0x52, False), "NUMPAD0": (0x52, False),
    "NUM1": (0x4F, False), "NUMPAD1": (0x4F, False),
    "NUM2": (0x50, False), "NUMPAD2": (0x50, False),
    "NUM3": (0x51, False), "NUMPAD3": (0x51, False),
    "NUM4": (0x4B, False), "NUMPAD4": (0x4B, False),
    "NUM5": (0x4C, False), "NUMPAD5": (0x4C, False),
    "NUM6": (0x4D, False), "NUMPAD6": (0x4D, False),
    "NUM7": (0x47, False), "NUMPAD7": (0x47, False),
    "NUM8": (0x48, False), "NUMPAD8": (0x48, False),
    "NUM9": (0x49, False), "NUMPAD9": (0x49, False),
    "NUM_ADD": (0x4E, False), "NUMPADADD": (0x4E, False),
    "NUM_SUB": (0x4A, False), "NUMPADSUBTRACT": (0x4A, False),
    "NUM_MUL": (0x37, False), "NUMPADMULTIPLY": (0x37, False),
    "NUM_DIV": (0x35, True),  "NUMPADDIVIDE": (0x35, True),
    "NUM_DEC": (0x53, False), "NUMPADDECIMAL": (0x53, False),
    "NUM_ENTER": (0x1C, True), "NUMPADENTER": (0x1C, True),

    # Pontuação comum (nomes explícitos)
    "MINUS": (0x0C, False),
    "EQUAL": (0x0D, False),
    "EQUALS": (0x0D, False),
    "LBRACKET": (0x1A, False),
    "RBRACKET": (0x1B, False),
    "SEMICOLON": (0x27, False),
    "QUOTE": (0x28, False),
    "BACKQUOTE": (0x29, False),
    "GRAVE": (0x29, False),
    "TILDE": (0x29, False),
    "BACKSLASH": (0x2B, False),
    "COMMA": (0x33, False),
    "PERIOD": (0x34, False),
    "SLASH": (0x35, False),
}

# Normalização de modificadores
MODIFIER_ALIASES = {
    "ALT": "LALT",
    "LEFT ALT": "LALT",
    "LALT": "LALT",
    "RALT": "RALT",
    "RIGHT ALT": "RALT",
    "ALTGR": "RALT",
    "CTRL": "LCTRL",
    "CONTROL": "LCTRL",
    "LEFT CTRL": "LCTRL",
    "LCTRL": "LCTRL",
    "RCTRL": "RCTRL",
    "RIGHT CTRL": "RCTRL",
    "SHIFT": "LSHIFT",
    "LEFT SHIFT": "LSHIFT",
    "LSHIFT": "LSHIFT",
    "RSHIFT": "RSHIFT",
    "RIGHT SHIFT": "RSHIFT",
}

_input_lock = threading.Lock()
# Serializa pulsos de teclas para impedir contaminação cruzada de modificadores (ex.: LALT vazar para a tecla seguinte!)
_pulse_lock = threading.Lock()

# Controlo de modo de envio:
# - "sc_only":  Envia teclas reais APENAS quando StarCitizen.exe está em primeiro plano (seguro fora do jogo!)
# - "anywhere": Envia teclas reais em qualquer janela focada (ex: Notepad para testes ou outros simuladores)
# - "simulate": Modo simulação/teste puro — NUNCA envia teclas reais ao Windows
_input_send_mode: str = "sc_only"
# Contadores de referência (refcount) impedem que soltar 1 botão liberte o LALT/LCTRL de outro botão ainda premido!
_active_held_scancodes: dict[tuple[int, bool], int] = {}
_active_held_mouse: dict[str, int] = {}

# Tempo de estabilização dos modificadores (35ms > 1 frame completo de 30fps no Star Citizen!)
MODIFIER_SETTLE_SEC = 0.035


def normalize_modifier(mod: str) -> str:
    m = str(mod or "").strip().upper()
    return MODIFIER_ALIASES.get(m, m)


def normalize_modifiers(mods: Optional[list[str]]) -> list[str]:
    out = []
    for m in (mods or []):
        nm = normalize_modifier(m)
        if nm and nm not in out:
            out.append(nm)
    return out


def set_input_send_mode(mode: str) -> str:
    global _input_send_mode
    m = str(mode or "sc_only").strip().lower()
    if m not in ("sc_only", "anywhere", "simulate"):
        m = "sc_only"
    _input_send_mode = m
    if m == "simulate":
        release_all_held_inputs()
    return _input_send_mode


def get_input_send_mode() -> str:
    return _input_send_mode


def get_foreground_process_name() -> str:
    """Devolve o nome do ficheiro .exe da janela atualmente em primeiro plano (ex.: 'StarCitizen.exe')."""
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        h_proc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not h_proc:
            return ""
        try:
            buf_len = wintypes.DWORD(512)
            buf = ctypes.create_unicode_buffer(512)
            if _kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(buf_len)):
                return os.path.basename(buf.value)
        finally:
            _kernel32.CloseHandle(h_proc)
    except Exception:
        pass
    return ""


def is_star_citizen_foreground() -> bool:
    return get_foreground_process_name().lower() == "starcitizen.exe"


def should_inject_os_input(force_allow: bool = False) -> tuple[bool, str]:
    """
    Decide se devemos injetar eventos reais via SendInput consoante o modo ativo.
    Retorna (allowed: bool, reason: str).
    """
    if _input_send_mode == "simulate":
        return False, "simulate"
    if force_allow or _input_send_mode == "anywhere":
        return True, "anywhere"
    if is_star_citizen_foreground():
        return True, "sc_focused"
    return False, "outside_sc"


def get_input_guard_status() -> dict:
    fg = get_foreground_process_name()
    sc_fg = (fg.lower() == "starcitizen.exe")
    return {
        "input_send_mode": _input_send_mode,
        "foreground_app": fg,
        "sc_focused": sc_fg,
        "armed": (_input_send_mode == "anywhere") or (_input_send_mode == "sc_only" and sc_fg),
    }


def key_to_scancode(key_name: str) -> tuple[int, bool]:
    """
    Converte um nome de tecla ('R', 'SPACE', 'F1', 'RALT', '-', etc.) no scancode Set-1.
    Retorna (scancode, is_extended).
    """
    k_raw = str(key_name or "").strip()
    if not k_raw:
        return 0, False
    k = k_raw.upper()

    # 1. Tabela exata (inclui todos os modificadores L/R, F1-F12, Numpad, setas, navegação)
    if k in EXACT_SCANCODES:
        return EXACT_SCANCODES[k]

    # 2. Carácter único (letras A-Z, dígitos 0-9 ou pontuação pelo layout ativo do Windows)
    if len(k_raw) == 1:
        ch = k_raw[0]
        if ("A" <= k <= "Z") or ("0" <= k <= "9"):
            vk = ord(k)
            sc = _user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
            return int(sc), False
        # Pontuação (ex.: '-', '=', ',', '.', '/', ';', '[', ']', '\\', '\'')
        vk_scan = _user32.VkKeyScanW(ch)
        if vk_scan != -1:
            vk = vk_scan & 0xFF
            sc = _user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
            if sc > 0:
                return int(sc), False

    return 0, False


def _send_key_event(scancode: int, flags: int):
    """Dispara um evento de teclado via SendInput com scancode de hardware."""
    if scancode <= 0:
        return
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki.wVk = 0
    inp.u.ki.wScan = scancode
    inp.u.ki.dwFlags = KEYEVENTF_SCANCODE | flags
    inp.u.ki.time = 0
    inp.u.ki.dwExtraInfo = None
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _send_mouse_wheel(delta: int):
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.u.mi.dx = 0
    inp.u.mi.dy = 0
    inp.u.mi.mouseData = ctypes.c_ulong(delta & 0xFFFFFFFF).value
    inp.u.mi.dwFlags = MOUSEEVENTF_WHEEL
    inp.u.mi.time = 0
    inp.u.mi.dwExtraInfo = None
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _send_mouse_button(key_upper: str, is_down: bool):
    spec = MOUSE_BUTTONS.get(key_upper)
    if not spec:
        return
    down_flag, up_flag, mdata = spec
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.u.mi.dx = 0
    inp.u.mi.dy = 0
    inp.u.mi.mouseData = mdata
    inp.u.mi.dwFlags = down_flag if is_down else up_flag
    inp.u.mi.time = 0
    inp.u.mi.dwExtraInfo = None
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def release_all_held_inputs():
    """Liberta todas as teclas ou botões do rato mantidos ativos (segurança ao mudar modo/Alt+Tab/desconexão USB)."""
    with _input_lock:
        for mk in list(_active_held_mouse.keys()):
            _send_mouse_button(mk, False)
        _active_held_mouse.clear()
        for sc, ext in list(_active_held_scancodes.keys()):
            flags = (KEYEVENTF_EXTENDEDKEY if ext else 0) | KEYEVENTF_KEYUP
            _send_key_event(sc, flags)
        _active_held_scancodes.clear()


def _precise_sleep(seconds: float):
    """Espera precisa com perf_counter() para respeitar exatamente a duração do impulso (hold_ms)."""
    if seconds <= 0:
        return
    target = time.perf_counter() + seconds
    if seconds > 0.025:
        time.sleep(seconds - 0.015)
    while time.perf_counter() < target:
        rem = target - time.perf_counter()
        if rem > 0.005:
            time.sleep(0.002)
        else:
            time.sleep(0)


def send_key_state(key: str, is_down: bool, modifiers: Optional[list[str]] = None) -> tuple[bool, str]:
    """
    Pressiona ou liberta continuamente uma tecla ou botão do rato (incluindo modificadores L/R!).
    - Na descida (is_down=True): respeita input_send_mode ('sc_only' / 'anywhere' / 'simulate').
    - Na subida (is_down=False): liberta SEMPRE se a tecla/rato tiver sido realmente pressionado (evita teclas presas!).
    """
    k = (key or "").strip().upper()
    if not k:
        return False, "empty"

    norm_mods = normalize_modifiers(modifiers)

    if is_down:
        allowed, reason = should_inject_os_input()
        if not allowed:
            return False, reason

        if k in ("MWHEEL_UP", "MWHEEL_DOWN"):
            mod_scs = []
            with _input_lock:
                for mod in norm_mods:
                    m_sc, m_ext = key_to_scancode(mod)
                    if m_sc > 0:
                        _send_key_event(m_sc, KEYEVENTF_EXTENDEDKEY if m_ext else 0)
                        mod_scs.append((m_sc, m_ext))
            if mod_scs:
                _precise_sleep(MODIFIER_SETTLE_SEC)
            with _input_lock:
                _send_mouse_wheel(WHEEL_DELTA if k == "MWHEEL_UP" else -WHEEL_DELTA)
            if mod_scs:
                _precise_sleep(MODIFIER_SETTLE_SEC)
                with _input_lock:
                    for m_sc, m_ext in reversed(mod_scs):
                        _send_key_event(m_sc, (KEYEVENTF_EXTENDEDKEY if m_ext else 0) | KEYEVENTF_KEYUP)
            return True, reason

        # 1. Pressiona modificadores primeiro (com refcount!) e aguarda estabilização se algum for novo
        newly_pressed_mods = []
        if norm_mods:
            with _input_lock:
                for mod in norm_mods:
                    m_sc, m_ext = key_to_scancode(mod)
                    if m_sc > 0:
                        key_pair = (m_sc, m_ext)
                        prev_cnt = _active_held_scancodes.get(key_pair, 0)
                        _active_held_scancodes[key_pair] = prev_cnt + 1
                        if prev_cnt == 0:
                            _send_key_event(m_sc, KEYEVENTF_EXTENDEDKEY if m_ext else 0)
                            newly_pressed_mods.append(key_pair)
            if newly_pressed_mods:
                _precise_sleep(MODIFIER_SETTLE_SEC)

        # 2. Pressiona tecla principal ou botão do rato
        if k in MOUSE_BUTTONS:
            with _input_lock:
                prev_m = _active_held_mouse.get(k, 0)
                _active_held_mouse[k] = prev_m + 1
                if prev_m == 0:
                    _send_mouse_button(k, True)
            return True, reason

        sc, ext = key_to_scancode(k)
        if sc <= 0:
            # Reverte refcount dos modificadores caso a tecla seja inválida
            if norm_mods:
                with _input_lock:
                    for mod in reversed(norm_mods):
                        m_sc, m_ext = key_to_scancode(mod)
                        kp = (m_sc, m_ext)
                        cnt = _active_held_scancodes.get(kp, 0)
                        if cnt <= 1:
                            _active_held_scancodes.pop(kp, None)
                            if cnt == 1:
                                _send_key_event(m_sc, (KEYEVENTF_EXTENDEDKEY if m_ext else 0) | KEYEVENTF_KEYUP)
                        else:
                            _active_held_scancodes[kp] = cnt - 1
            return False, "unknown_key"
        with _input_lock:
            kp = (sc, ext)
            prev_k = _active_held_scancodes.get(kp, 0)
            _active_held_scancodes[kp] = prev_k + 1
            if prev_k == 0:
                _send_key_event(sc, KEYEVENTF_EXTENDEDKEY if ext else 0)
        return True, reason

    # is_down == False -> liberta tecla principal primeiro, depois modificadores na ordem inversa (respeitando refcount!)
    if k in ("MWHEEL_UP", "MWHEEL_DOWN"):
        return True, "release"

    did_release = False
    if k in MOUSE_BUTTONS:
        with _input_lock:
            cnt = _active_held_mouse.get(k, 0)
            if cnt > 0:
                if cnt <= 1:
                    _active_held_mouse.pop(k, None)
                    _send_mouse_button(k, False)
                    did_release = True
                else:
                    _active_held_mouse[k] = cnt - 1
    else:
        sc, ext = key_to_scancode(k)
        if sc > 0:
            kp = (sc, ext)
            with _input_lock:
                cnt = _active_held_scancodes.get(kp, 0)
                if cnt > 0:
                    if cnt <= 1:
                        _active_held_scancodes.pop(kp, None)
                        _send_key_event(sc, (KEYEVENTF_EXTENDEDKEY if ext else 0) | KEYEVENTF_KEYUP)
                        did_release = True
                    else:
                        _active_held_scancodes[kp] = cnt - 1

    if norm_mods:
        if did_release:
            _precise_sleep(0.015)
        with _input_lock:
            for mod in reversed(norm_mods):
                m_sc, m_ext = key_to_scancode(mod)
                kp = (m_sc, m_ext)
                cnt = _active_held_scancodes.get(kp, 0)
                if m_sc > 0 and cnt > 0:
                    if cnt <= 1:
                        _active_held_scancodes.pop(kp, None)
                        _send_key_event(m_sc, (KEYEVENTF_EXTENDEDKEY if m_ext else 0) | KEYEVENTF_KEYUP)
                    else:
                        _active_held_scancodes[kp] = cnt - 1
    return did_release, "release"


def send_key_pulse(
    key: str,
    modifiers: Optional[list[str]] = None,
    hold_ms: int = 60,
    blocking: bool = False,
    force_allow: bool = False,
) -> tuple[bool, str]:
    """
    Envia um pulso limpo da tecla, botão do rato ou roda do rato com modificadores L/R exatos.
    Retorna (injected: bool, reason: str) de imediato (ou após concluir se blocking=True).
    """
    if not key or not key.strip():
        return False, "empty"

    allowed, reason = should_inject_os_input(force_allow=force_allow)
    if not allowed:
        return False, reason

    try:
        hold_ms_int = max(20, int(hold_ms))
    except (TypeError, ValueError):
        hold_ms_int = 60

    norm_mods = normalize_modifiers(modifiers)

    def _worker():
        # Serializa pulsos sobrepostos para impedir contaminação cruzada de modificadores (ex.: LALT+N a contaminar K/C/Y!)
        with _pulse_lock:
            k_upper = key.strip().upper()
            mod_scancodes = []

            # 1. Pressiona modificadores (respeitando refcount caso outro botão já segure o mesmo modificador)
            if norm_mods:
                with _input_lock:
                    for mod in norm_mods:
                        m_sc, m_ext = key_to_scancode(mod)
                        if m_sc > 0:
                            kp = (m_sc, m_ext)
                            prev_c = _active_held_scancodes.get(kp, 0)
                            _active_held_scancodes[kp] = prev_c + 1
                            flags = KEYEVENTF_EXTENDEDKEY if m_ext else 0
                            if prev_c == 0:
                                _send_key_event(m_sc, flags)
                            mod_scancodes.append((m_sc, m_ext, flags))
                if mod_scancodes:
                    _precise_sleep(MODIFIER_SETTLE_SEC)

            sleep_time = hold_ms_int / 1000.0

            # 2. Executa tecla principal / botão do rato / roda do rato
            if k_upper in ("MWHEEL_UP", "MWHEEL_DOWN"):
                with _input_lock:
                    _send_mouse_wheel(WHEEL_DELTA if k_upper == "MWHEEL_UP" else -WHEEL_DELTA)
                _precise_sleep(sleep_time)
            elif k_upper in MOUSE_BUTTONS:
                with _input_lock:
                    _send_mouse_button(k_upper, True)
                _precise_sleep(sleep_time)
                with _input_lock:
                    _send_mouse_button(k_upper, False)
            else:
                main_sc, main_ext = key_to_scancode(k_upper)
                if main_sc > 0:
                    down_flags = KEYEVENTF_EXTENDEDKEY if main_ext else 0
                    with _input_lock:
                        _send_key_event(main_sc, down_flags)
                    _precise_sleep(sleep_time)
                    with _input_lock:
                        _send_key_event(main_sc, down_flags | KEYEVENTF_KEYUP)

            # 3. Solta os modificadores na ordem inversa após estabilização (respeitando refcount!)
            if mod_scancodes:
                _precise_sleep(MODIFIER_SETTLE_SEC)
                with _input_lock:
                    for m_sc, m_ext, m_flags in reversed(mod_scancodes):
                        kp = (m_sc, m_ext)
                        cnt = _active_held_scancodes.get(kp, 0)
                        if cnt <= 1:
                            _active_held_scancodes.pop(kp, None)
                            if cnt == 1:
                                _send_key_event(m_sc, m_flags | KEYEVENTF_KEYUP)
                        else:
                            _active_held_scancodes[kp] = cnt - 1

    if blocking:
        _worker()
    else:
        threading.Thread(target=_worker, daemon=True).start()
    return True, reason
