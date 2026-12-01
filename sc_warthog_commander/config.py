"""
Configuration Manager (v6.0)
Gerencia a persistência atómica das configurações em JSON (com fallback gravável em %APPDATA%)
e exportação / importação completa de Backups em XML e JSON.
"""

import copy
import datetime
import json
import os
import re
import sys
import threading
import xml.etree.ElementTree as ET
from typing import Optional
from warthog_constants import DEFAULT_SC_MAPPINGS
from input_sender import normalize_modifiers
from reactive_lighting import DEFAULT_REACTIVE_RULES, merge_reactive_rules


def get_resource_dir() -> str:
    """Pasta de recursos empacotados (web/, ícones). Usa sys._MEIPASS no .exe PyInstaller."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def get_app_dir() -> str:
    """Pasta gravável de dados do utilizador (config.json, profiles/). Junto ao .exe quando empacotado."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_fallback_appdata_dir(create: bool = False) -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "SC_HOTAS_Commander")
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def _resolve_initial_config_file() -> str:
    local_cfg = os.path.join(get_app_dir(), "config.json")
    if os.path.exists(local_cfg):
        return local_cfg
    # Se o utilizador estiver a correr numa pasta protegida (ex.: Program Files), usa %APPDATA%
    try:
        test_probe = os.path.join(get_app_dir(), ".write_probe")
        with open(test_probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(test_probe)
        return local_cfg
    except OSError:
        return os.path.join(get_fallback_appdata_dir(create=False), "config.json")


CONFIG_FILE = _resolve_initial_config_file()
_save_lock = threading.Lock()

GITHUB_REPO_URL = "https://github.com/tiagofcustodio/Sc-commander-warthog"
DONATE_URL = "https://paypal.me/tcustodio"

DEFAULT_SC_PATH = r"C:\Program Files\Roberts Space Industries\StarCitizen\LIVE"

DEFAULT_MACROS = {
    "macro_full_landing": {
        "id": "macro_full_landing",
        "name": "Aterragem Completa (ATC + Trem + VTOL + Faróis)",
        "icon": "🛬",
        "voice_text": "",
        "loop_mode": "once",
        "loop_count": 2,
        "loop_delay_ms": 300,
        "rgb_color": "",
        "rgb_duration_ms": 1500,
        "steps": [
            {"key": "N", "modifiers": ["LALT"], "hold_ms": 80, "delay_after_ms": 450, "note": "Chamar Torre ATC"},
            {"key": "N", "modifiers": [], "hold_ms": 80, "delay_after_ms": 350, "note": "Baixar Trem de Aterragem"},
            {"key": "K", "modifiers": [], "hold_ms": 80, "delay_after_ms": 350, "note": "Ativar VTOL / Hover"},
            {"key": "L", "modifiers": [], "hold_ms": 80, "delay_after_ms": 0, "note": "Ligar Faróis Exteriores"},
        ],
    },
    "macro_combat_ready": {
        "id": "macro_combat_ready",
        "name": "Pronto para Combate (Flight Ready + Ping + Capacitores)",
        "icon": "⚔️",
        "voice_text": "",
        "loop_mode": "once",
        "loop_count": 2,
        "loop_delay_ms": 300,
        "rgb_color": "",
        "rgb_duration_ms": 1500,
        "steps": [
            {"key": "R", "modifiers": ["LALT"], "hold_ms": 80, "delay_after_ms": 600, "note": "Flight Ready (Ligar Tudo)"},
            {"key": "TAB", "modifiers": [], "hold_ms": 100, "delay_after_ms": 300, "note": "Ping de Radar"},
            {"key": "F8", "modifiers": [], "hold_ms": 60, "delay_after_ms": 0, "note": "Equilibrar Capacitores"},
        ],
    },
    "macro_quantum_prep": {
        "id": "macro_quantum_prep",
        "name": "Preparação Salto Quantum (NAV + Propulsores)",
        "icon": "🌌",
        "voice_text": "",
        "loop_mode": "once",
        "loop_count": 2,
        "loop_delay_ms": 300,
        "rgb_color": "",
        "rgb_duration_ms": 1500,
        "steps": [
            {"key": "B", "modifiers": [], "hold_ms": 350, "delay_after_ms": 500, "note": "Master Mode NAV / Spool"},
            {"key": "F6", "modifiers": [], "hold_ms": 80, "delay_after_ms": 0, "note": "Energia Máxima Propulsores"},
        ],
    },
}

DEFAULT_VOICE_SETTINGS = {
    "enabled": True,
    "lang": "en",
    "rate": 1.05,
    "pitch": 0.85,
    "volume": 0.85,
    "custom_callouts": {},
    "muted_callouts": [],
}

DEFAULT_AXIS_CALIBRATION = {
    "x": {"curve_type": "expo", "exponent": 1.8, "deadzone": 3, "saturation": 100, "invert": False},
    "y": {"curve_type": "expo", "exponent": 1.8, "deadzone": 3, "saturation": 100, "invert": False},
    "z": {"curve_type": "expo", "exponent": 1.5, "deadzone": 4, "saturation": 100, "invert": False},
}

DEFAULT_X56_RGB = {
    "linked": True,
    "stick_color": "#00D2FF",
    "throttle_color": "#00D2FF",
    "brightness": 80,
    "effect": "solid",
    "effect_speed": 5,
    "profile_sync": False,
    "profile_colors": {
        "combat": "#FF1E2D",
        "mining": "#FF9900",
        "cargo": "#00D2FF",
        "ground": "#00E676",
    },
}

DEFAULT_SC_GRPC_TELEMETRY = {
    "enabled": True,
    "host": "127.0.0.1",
    "port": 2942,
}

DEFAULT_RAZER_CHROMA = {
    "enabled": True,
    "mode": "razer_usb",
    "sync_other_devices": True,
    "style": "health_bar_fkeys",
    "color": "#00D2FF",
    "secondary_color": "#0044AA",
    "fkeys_primary_color": "#00E676",
    "fkeys_secondary_color": "#FF1E2D",
    "numrow_primary_color": "#00D2FF",
    "numrow_secondary_color": "#FF9900",
    "brightness": 85,
    "speed": 5,
}

DEFAULT_PHILIPS_AMBILIGHT = {
    "enabled": True,
    "mode": "auto",
    "host": "",
    "port": 1925,
    "api_key": "",
    "group_id": "1",
    "style": "solid",
    "color": "#00D2FF",
    "secondary_color": "#003388",
    "brightness": 90,
    "speed": 5,
}

DEFAULT_REACTIVE_LIGHTING = {
    "reactive_enabled": True,
    "rules": copy.deepcopy(DEFAULT_REACTIVE_RULES),
}

DEFAULT_CONFIG = {
    "star_citizen_live_path": DEFAULT_SC_PATH,
    "pulse_hold_ms": 60,
    "button_debounce_ms": 45,
    "slew_deadzone_percent": 12,
    "virtual_yaw_assist": False,
    "virtual_yaw_source": "slew_x",
    "auto_fix_ids_on_start": True,
    "active_profile": "combat",
    "single_mode_enabled": True,
    "input_send_mode": "sc_only",
    "custom_modes": {},
    "afterburner_auto_boost": False,
    "throttle_led_brightness": 3,
    "x56_rgb": DEFAULT_X56_RGB,
    "sc_grpc_telemetry": DEFAULT_SC_GRPC_TELEMETRY,
    "razer_chroma": DEFAULT_RAZER_CHROMA,
    "philips_ambilight": DEFAULT_PHILIPS_AMBILIGHT,
    "reactive_lighting": DEFAULT_REACTIVE_LIGHTING,
    "curve_type": "expo",
    "curve_exponent": 1.8,
    "split_throttle_mode": "speed_limiter",
    "mappings": DEFAULT_SC_MAPPINGS,
    "custom_profile_mappings": {},
    "macros": DEFAULT_MACROS,
    "voice_settings": DEFAULT_VOICE_SETTINGS,
    "selected_hotas_kit": "warthog",
    "auto_check_updates": True,
    "auto_apply_updates": False,
    "update_source": "tiagofcustodio/Sc-commander-warthog",
    "axis_calibration": DEFAULT_AXIS_CALIBRATION,
}

_SCALAR_SETTING_KEYS = (
    "star_citizen_live_path",
    "pulse_hold_ms",
    "button_debounce_ms",
    "slew_deadzone_percent",
    "virtual_yaw_assist",
    "virtual_yaw_source",
    "auto_fix_ids_on_start",
    "active_profile",
    "single_mode_enabled",
    "input_send_mode",
    "afterburner_auto_boost",
    "throttle_led_brightness",
    "curve_type",
    "curve_exponent",
    "split_throttle_mode",
    "selected_hotas_kit",
    "auto_check_updates",
    "auto_apply_updates",
    "update_source",
)


def _merge_defaults(data: dict) -> dict:
    merged = copy.deepcopy(DEFAULT_CONFIG)
    if not isinstance(data, dict):
        return merged
    for k, v in data.items():
        if k in (
            "x56_rgb",
            "voice_settings",
            "axis_calibration",
            "sc_grpc_telemetry",
            "razer_chroma",
            "philips_ambilight",
            "reactive_lighting",
        ) and isinstance(v, dict):
            base = copy.deepcopy(merged.get(k, {}))
            if k == "x56_rgb":
                pcols = dict(base.get("profile_colors", {}))
                if isinstance(v.get("profile_colors"), dict):
                    pcols.update(v["profile_colors"])
                base.update(v)
                base["profile_colors"] = pcols
            elif k == "axis_calibration":
                for axis_k, axis_v in v.items():
                    if isinstance(axis_v, dict):
                        ax_base = dict(base.get(axis_k, DEFAULT_AXIS_CALIBRATION["x"]))
                        ax_base.update(axis_v)
                        base[axis_k] = ax_base
            elif k == "reactive_lighting":
                base["reactive_enabled"] = bool(v.get("reactive_enabled", base.get("reactive_enabled", True)))
                base["rules"] = merge_reactive_rules(v.get("rules"))
            else:
                base.update(v)
            merged[k] = base
        else:
            merged[k] = copy.deepcopy(v)

    # Normaliza macros para garantir campos de loop/RGB em macros antigas
    if isinstance(merged.get("macros"), dict):
        for mid, mac in merged["macros"].items():
            if isinstance(mac, dict):
                mac.setdefault("id", mid)
                mac.setdefault("name", mid)
                mac.setdefault("icon", "⚡")
                mac.setdefault("voice_text", "")
                mac.setdefault("loop_mode", "once")
                mac.setdefault("loop_count", 2)
                mac.setdefault("loop_delay_ms", 300)
                mac.setdefault("rgb_color", "")
                mac.setdefault("rgb_duration_ms", 1200)
                steps = mac.get("steps")
                if not isinstance(steps, list):
                    mac["steps"] = []
                else:
                    for st in steps:
                        if isinstance(st, dict):
                            st["modifiers"] = normalize_modifiers(st.get("modifiers", []))

    if merged.get("input_send_mode") not in ("sc_only", "anywhere", "simulate"):
        merged["input_send_mode"] = "sc_only"
    merged["single_mode_enabled"] = bool(merged.get("single_mode_enabled", True))
    if not isinstance(merged.get("custom_modes"), dict):
        merged["custom_modes"] = {}
    if not isinstance(merged.get("custom_profile_mappings"), dict):
        merged["custom_profile_mappings"] = {}
    return merged


def get_config_path() -> str:
    return CONFIG_FILE


def load_config() -> dict:
    """Carrega a configuração existente (local ou %APPDATA%) ou cria a padrão."""
    global CONFIG_FILE
    candidates = [CONFIG_FILE]
    appdata_cfg = os.path.join(get_fallback_appdata_dir(create=False), "config.json")
    if appdata_cfg not in candidates:
        candidates.append(appdata_cfg)

    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                CONFIG_FILE = path
                return _merge_defaults(raw)
            except Exception as e:
                print(f"[Config] Erro ao ler {path}: {e}")

    cfg = copy.deepcopy(DEFAULT_CONFIG)
    save_config(cfg)
    return cfg


def _atomic_write_json(path: str, payload: dict) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=4, ensure_ascii=False)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp_path, path)


def save_config(config_data: dict) -> bool:
    """Salva os dados de configuração em JSON de forma atómica (com fallback %APPDATA% se pasta read-only)."""
    global CONFIG_FILE
    with _save_lock:
        try:
            _atomic_write_json(CONFIG_FILE, config_data)
            return True
        except Exception as e:
            print(f"[Config] Aviso ao gravar em {CONFIG_FILE}: {e}")
            try:
                fallback_path = os.path.join(get_fallback_appdata_dir(create=True), "config.json")
                _atomic_write_json(fallback_path, config_data)
                CONFIG_FILE = fallback_path
                print(f"[Config] Configuração guardada em fallback: {CONFIG_FILE}")
                return True
            except Exception as e2:
                print(f"[Config] Erro crítico ao gravar configuração: {e2}")
                return False


# ---------------------------------------------------------------------------
# Exportação e Importação de Backups (XML e JSON)
# ---------------------------------------------------------------------------
def _parse_bool(val: str, default: bool = False) -> bool:
    s = str(val or "").strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off"):
        return False
    return default


def _append_mapping_elem(parent: ET.Element, act_id: str, m: dict) -> None:
    if not isinstance(m, dict):
        return
    mods = ",".join(normalize_modifiers(m.get("modifiers", [])))
    lmods = ",".join(normalize_modifiers(m.get("long_modifiers", [])))
    attrs = {
        "action_id": str(act_id),
        "key": str(m.get("key", "") or "").strip().upper(),
        "modifiers": mods,
        "desc": str(m.get("desc", act_id) or ""),
        "hold_ms": str(m.get("hold_ms", 60)),
        "press_mode": str(m.get("press_mode", "auto") or "auto"),
        "mode_action": str(m.get("mode_action", "") or ""),
        "rgb_color": str(m.get("rgb_color", "") or ""),
        "rgb_effect": str(m.get("rgb_effect", "solid") or "solid"),
        "rgb_mode": str(m.get("rgb_mode", "timed") or "timed"),
        "rgb_duration_ms": str(m.get("rgb_duration_ms", 1200) if m.get("rgb_duration_ms") is not None else 1200),
        "macro_id": str(m.get("macro_id", "") or ""),
        "long_key": str(m.get("long_key", "") or "").strip().upper(),
        "long_modifiers": lmods,
        "long_hold_ms": str(m.get("long_hold_ms", 120)),
        "long_macro_id": str(m.get("long_macro_id", "") or ""),
        "long_threshold_ms": str(m.get("long_threshold_ms", 450)),
    }
    ET.SubElement(parent, "Mapping", attrs)


def _read_mapping_elem(elem: ET.Element) -> tuple[str, dict]:
    act_id = (elem.attrib.get("action_id") or "").strip()
    mods_raw = (elem.attrib.get("modifiers") or "").split(",")
    lmods_raw = (elem.attrib.get("long_modifiers") or "").split(",")

    def _safe_int(attr: str, default: int) -> int:
        try:
            return int(elem.attrib.get(attr, default))
        except (TypeError, ValueError):
            return default

    entry = {
        "key": (elem.attrib.get("key") or "").strip().upper(),
        "modifiers": normalize_modifiers([x for x in mods_raw if x.strip()]),
        "desc": elem.attrib.get("desc", act_id),
        "hold_ms": max(20, _safe_int("hold_ms", 60)),
        "press_mode": (elem.attrib.get("press_mode") or "auto").strip().lower(),
        "mode_action": (elem.attrib.get("mode_action") or "").strip(),
        "rgb_color": (elem.attrib.get("rgb_color") or "").strip(),
        "rgb_effect": (elem.attrib.get("rgb_effect") or "solid").strip().lower(),
        "rgb_mode": (elem.attrib.get("rgb_mode") or "timed").strip().lower(),
        "rgb_duration_ms": max(0, _safe_int("rgb_duration_ms", 1200)),
        "macro_id": (elem.attrib.get("macro_id") or "").strip(),
        "long_key": (elem.attrib.get("long_key") or "").strip().upper(),
        "long_modifiers": normalize_modifiers([x for x in lmods_raw if x.strip()]),
        "long_hold_ms": max(20, _safe_int("long_hold_ms", 120)),
        "long_macro_id": (elem.attrib.get("long_macro_id") or "").strip(),
        "long_threshold_ms": max(180, _safe_int("long_threshold_ms", 450)),
    }
    return act_id, entry


def export_config_to_xml(cfg: dict, app_version: str = "6.0.0") -> str:
    """Serializa toda a configuração (teclas, modos, macros c/ loops, RGB, voz e curvas) para XML limpo."""
    root = ET.Element(
        "SC_HOTAS_Commander_Backup",
        {
            "version": str(app_version),
            "exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
        },
    )

    # 1. Definições escalares
    settings_el = ET.SubElement(root, "Settings")
    for key in _SCALAR_SETTING_KEYS:
        if key not in cfg:
            continue
        val = cfg[key]
        if isinstance(val, bool):
            t_name, s_val = "bool", "true" if val else "false"
        elif isinstance(val, int):
            t_name, s_val = "int", str(val)
        elif isinstance(val, float):
            t_name, s_val = "float", str(val)
        else:
            t_name, s_val = "str", str(val if val is not None else "")
        ET.SubElement(settings_el, "Setting", {"name": key, "type": t_name, "value": s_val})

    # 2. Logitech X56 RGB
    rgb = cfg.get("x56_rgb") or DEFAULT_X56_RGB
    rgb_el = ET.SubElement(
        root,
        "X56RGB",
        {
            "linked": "true" if rgb.get("linked", True) else "false",
            "stick_color": str(rgb.get("stick_color", "#00D2FF")),
            "throttle_color": str(rgb.get("throttle_color", "#00D2FF")),
            "brightness": str(rgb.get("brightness", 80)),
            "effect": str(rgb.get("effect", "solid") or "solid"),
            "effect_speed": str(rgb.get("effect_speed", 5)),
            "profile_sync": "true" if rgb.get("profile_sync", False) else "false",
        },
    )
    for pid, pcol in (rgb.get("profile_colors") or {}).items():
        ET.SubElement(rgb_el, "ProfileColor", {"profile": str(pid), "color": str(pcol)})

    # 3. Voz AI
    vs = cfg.get("voice_settings") or DEFAULT_VOICE_SETTINGS
    vs_el = ET.SubElement(
        root,
        "VoiceSettings",
        {
            "enabled": "true" if vs.get("enabled", True) else "false",
            "lang": str(vs.get("lang", "en")),
            "rate": str(vs.get("rate", 1.05)),
            "pitch": str(vs.get("pitch", 0.85)),
            "volume": str(vs.get("volume", 0.85)),
        },
    )
    for cid, ctext in (vs.get("custom_callouts") or {}).items():
        ET.SubElement(vs_el, "CustomCallout", {"id": str(cid), "text": str(ctext)})
    for mid in (vs.get("muted_callouts") or []):
        ET.SubElement(vs_el, "MutedCallout", {"id": str(mid)})

    # 4. Calibração de Eixos
    cal_el = ET.SubElement(root, "AxisCalibration")
    for ax_id, ax in (cfg.get("axis_calibration") or DEFAULT_AXIS_CALIBRATION).items():
        if isinstance(ax, dict):
            ET.SubElement(
                cal_el,
                "Axis",
                {
                    "id": str(ax_id),
                    "curve_type": str(ax.get("curve_type", "expo")),
                    "exponent": str(ax.get("exponent", 1.8)),
                    "deadzone": str(ax.get("deadzone", 3)),
                    "saturation": str(ax.get("saturation", 100)),
                    "invert": "true" if ax.get("invert", False) else "false",
                },
            )

    # 5. Modos Personalizados
    modes_el = ET.SubElement(root, "CustomModes")
    for mid, mdata in (cfg.get("custom_modes") or {}).items():
        if isinstance(mdata, dict):
            ET.SubElement(
                modes_el,
                "Mode",
                {
                    "id": str(mid),
                    "name": str(mdata.get("name", mid)),
                    "icon": str(mdata.get("icon", "🎛️")),
                    "description": str(mdata.get("description", "")),
                    "rgb_color": str(mdata.get("rgb_color", "#00D2FF")),
                },
            )

    # 6. Mapeamentos Personalizados por Perfil/Modo
    pm_el = ET.SubElement(root, "ProfileMappings")
    for pid, p_maps in (cfg.get("custom_profile_mappings") or {}).items():
        if isinstance(p_maps, dict):
            p_node = ET.SubElement(pm_el, "Profile", {"id": str(pid)})
            for act_id, m in p_maps.items():
                _append_mapping_elem(p_node, act_id, m)

    # 7. Mapeamentos Ativos (snapshot)
    am_el = ET.SubElement(root, "ActiveMappings")
    for act_id, m in (cfg.get("mappings") or {}).items():
        _append_mapping_elem(am_el, act_id, m)

    # 8. Macros (incluindo Loop e RGB temporário)
    macros_el = ET.SubElement(root, "Macros")
    for mid, mac in (cfg.get("macros") or {}).items():
        if not isinstance(mac, dict):
            continue
        m_node = ET.SubElement(
            macros_el,
            "Macro",
            {
                "id": str(mac.get("id", mid)),
                "name": str(mac.get("name", mid)),
                "icon": str(mac.get("icon", "⚡")),
                "voice_text": str(mac.get("voice_text", "") or ""),
                "loop_mode": str(mac.get("loop_mode", "once") or "once"),
                "loop_count": str(mac.get("loop_count", 2)),
                "loop_delay_ms": str(mac.get("loop_delay_ms", 300)),
                "rgb_color": str(mac.get("rgb_color", "") or ""),
                "rgb_effect": str(mac.get("rgb_effect", "solid") or "solid"),
                "rgb_duration_ms": str(mac.get("rgb_duration_ms", 1200)),
            },
        )
        for st in (mac.get("steps") or []):
            if not isinstance(st, dict):
                continue
            ET.SubElement(
                m_node,
                "Step",
                {
                    "key": str(st.get("key", "") or "").strip().upper(),
                    "modifiers": ",".join(normalize_modifiers(st.get("modifiers", []))),
                    "hold_ms": str(st.get("hold_ms", 60)),
                    "delay_after_ms": str(st.get("delay_after_ms", 0)),
                    "note": str(st.get("note", "") or ""),
                },
            )

    # 9. Telemetria SC gRPC + Razer Chroma + Philips Ambilight + Regras Reativas
    tl_el = ET.SubElement(root, "TelemetryLightingConfig")
    tl_el.text = json.dumps(
        {
            "sc_grpc_telemetry": cfg.get("sc_grpc_telemetry") or DEFAULT_SC_GRPC_TELEMETRY,
            "razer_chroma": cfg.get("razer_chroma") or DEFAULT_RAZER_CHROMA,
            "philips_ambilight": cfg.get("philips_ambilight") or DEFAULT_PHILIPS_AMBILIGHT,
            "reactive_lighting": cfg.get("reactive_lighting") or DEFAULT_REACTIVE_LIGHTING,
        },
        ensure_ascii=False,
    )

    if hasattr(ET, "indent"):
        ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


# ---------------------------------------------------------------------------
# Importador Nativo de XML do Star Citizen (<ActionMaps> / <ActionProfiles>)
# ---------------------------------------------------------------------------
_WARTHOG_THR_BTN_TO_ACTION = {
    1: "SLEW_PUSH_PRESS", 2: "MIC_PUSH_PRESS", 3: "MIC_UP_PRESS", 4: "MIC_RIGHT_PRESS",
    5: "MIC_DOWN_PRESS", 6: "MIC_LEFT_PRESS", 7: "SPDBRK_FWD", 8: "SPDBRK_AFT",
    9: "BOAT_FWD", 10: "BOAT_AFT", 11: "CHINA_FWD_PRESS", 12: "CHINA_AFT_PRESS",
    13: "PINKY_FWD", 14: "PINKY_AFT", 15: "LTB_PRESS", 16: "FUEL_L_ON",
    17: "FUEL_R_ON", 18: "ENG_L_MOTOR", 19: "ENG_R_MOTOR", 20: "APU_ON",
    21: "LDGHORN_PRESS", 22: "FLAPS_UP", 23: "FLAPS_DN", 24: "EAC_ON",
    25: "RDR_ALTM_ON", 26: "AP_ENGAGE_PRESS", 27: "AP_PATH", 28: "AP_ALT",
    29: "IDLE_R_OFF", 30: "IDLE_L_OFF", 31: "ENG_L_IGN", 32: "ENG_R_IGN",
}

_PRIMARY_SC_ACTIONMAPS = {
    "seat_general",
    "spaceship_general",
    "spaceship_view",
    "spaceship_movement",
    "spaceship_quantum",
    "spaceship_weapons",
    "spaceship_missiles",
    "spaceship_defensive",
    "spaceship_targeting",
    "spaceship_targeting_advanced",
    "spaceship_radar",
    "vehicle_capacitor_assignment",
    "spaceship_power",
    "lights_controller",
    "spaceship_hud",
    "player_input_optical_tracking",
}

# Mapeamento oficial de ações Star Citizen 4.x -> (tecla, modificadores L/R, descrição PT, hold_ms)
SC_ACTION_DEFAULT_KEYS: dict[str, tuple[str, list[str], str, int]] = {
    "v_flightready": ("R", ["LALT"], "Flight Ready — Ligar Tudo (LAlt+R)", 80),
    "v_power_toggle": ("U", [], "Energia Geral ON/OFF (U)", 60),
    "v_toggle_quantum_mode": ("B", [], "Master Mode / Quantum (B)", 350),
    "v_toggle_qdrive_engagement": ("B", [], "Salto Quântico / Spool (B)", 60),
    "v_toggle_guns_mode": ("B", [], "Modo Armas / SCM (B)", 60),
    "v_toggle_missile_mode": ("MOUSE3", [], "Modo Mísseis (Mouse3)", 60),
    "v_toggle_scan_mode": ("V", [], "Modo Scan (V)", 60),
    "v_toggle_mining_mode": ("M", [], "Modo Mineração / Salvage (M)", 60),
    "v_eject": ("Y", ["LALT"], "Ejeção de Emergência (LAlt+Y)", 300),
    "v_open_all_doors": ("K", ["LALT"], "Abrir Portas / Rampas (LAlt+K)", 60),
    "v_close_all_doors": ("O", ["LALT"], "Fechar Portas / Rampas (LAlt+O)", 60),
    "v_lock_all_doors": ("L", ["LALT"], "Trancar Portas (LAlt+L)", 60),
    "v_view_cycle_fwd": ("F4", [], "Câmara Externa 3ª Pessoa (F4)", 60),
    "v_afterburner": ("LSHIFT", [], "Boost / Pós-Combustão (LShift)", 60),
    "v_space_brake": ("X", [], "Space Brake / Travão Espacial (X)", 60),
    "v_ifcs_toggle_cruise_control": ("C", [], "Cruise Control ON/OFF (C)", 60),
    "v_ifcs_toggle_vector_decoupling": ("C", ["LALT"], "Modo Decoupled (LAlt+C)", 60),
    "v_target_match_vel": ("F", [], "Igualar Velocidade / Interação (F)", 60),
    "v_strafe_longitudinal_invert": ("S", [], "Inverter Propulsão / Recuar (S)", 60),
    "v_strafe_back": ("S", [], "Propulsor Traseiro / Recuar (S)", 60),
    "v_strafe_up": ("SPACE", [], "Strafe Cima (Space)", 60),
    "v_strafe_down": ("LCTRL", [], "Strafe Baixo (LCtrl)", 60),
    "v_strafe_left": ("A", [], "Strafe Esquerda (A)", 60),
    "v_strafe_right": ("D", [], "Strafe Direita (D)", 60),
    "v_yaw_left": ("A", [], "Guiada Esquerda", 60),
    "v_yaw_right": ("D", [], "Guiada Direita", 60),
    "v_toggle_landing_system": ("N", [], "Trem de Aterragem (N)", 60),
    "v_retract_landing_system": ("N", [], "Recolher Trem de Aterragem (N)", 60),
    "v_deploy_landing_system": ("N", [], "Baixar Trem de Aterragem (N)", 60),
    "v_vtol_toggle": ("K", [], "Alternar Modo VTOL / Hover (K)", 60),
    "v_toggle_vtol": ("K", [], "Alternar Modo VTOL / Hover (K)", 60),
    "v_atc_request": ("N", ["LALT"], "Chamar Torre ATC (LAlt+N)", 80),
    "v_attack1_group1": ("MOUSE1", [], "Disparo Primário Grupo 1 (Mouse1)", 60),
    "v_attack1_group2": ("MOUSE2", [], "Disparo Secundário Grupo 2 (Mouse2)", 60),
    "v_weapon_cycle_aimmode": ("G", [], "Alternar Modo Gimbal (G)", 60),
    "v_weapon_toggle_launch_missile": ("MOUSE3", [], "Travar / Lançar Míssil (Mouse3)", 60),
    "v_weapon_cycle_missile_fwd": ("G", [], "Próximo Tipo de Míssil (G)", 60),
    "v_weapon_cycle_missile_back": ("G", ["LALT"], "Míssil Anterior (LAlt+G)", 60),
    "v_weapon_increase_max_missiles": ("G", [], "Aumentar Salva de Mísseis (G)", 60),
    "v_weapon_bombing_toggle_desired_impact_point_hold": ("T", ["LALT"], "Mira Bombardeamento (LAlt+T)", 80),
    "v_weapon_countermeasure_noise_launch": ("J", [], "Lançar Ruído / Chaff (J)", 60),
    "v_weapon_countermeasure_decoy_launch": ("H", [], "Lançar Decoy / Flare (H)", 60),
    "v_weapon_countermeasure_decoy_burst_increase": ("H", ["RALT"], "Aumentar Salva Decoy (RAlt+H)", 60),
    "v_weapon_countermeasure_decoy_burst_decrease": ("H", ["LALT"], "Diminuir Salva Decoy (LAlt+H)", 60),
    "v_weapon_countermeasure_decoy_launch_panic": ("H", [], "Salva de Pânico Contramedidas (H)", 250),
    "v_shield_reset_level": ("NUM5", [], "Equilibrar Escudos (Num5)", 60),
    "v_target_lock_selected": ("T", [], "Selecionar Alvo na Mira (T)", 60),
    "v_target_pin_selected": ("1", [], "Fixar Alvo (Pin)", 60),
    "v_target_cycle_in_view_fwd": ("T", [], "Selecionar Alvo na Mira (T)", 60),
    "v_target_cycle_in_view_reset": ("T", [], "Selecionar Alvo na Mira (T)", 60),
    "v_target_cycle_hostile_fwd": ("5", [], "Próximo Alvo Hostil (5)", 60),
    "v_target_cycle_hostile_reset": ("4", [], "Alvo Hostil Mais Próximo (4)", 60),
    "v_target_cycle_hostile_back": ("5", ["LALT"], "Alvo Hostil Anterior (LAlt+5)", 60),
    "v_target_cycle_all_fwd": ("7", [], "Próximo Alvo Geral (7)", 60),
    "v_target_cycle_all_back": ("7", ["LALT"], "Alvo Geral Anterior (LAlt+7)", 60),
    "v_invoke_ping": ("TAB", [], "Ping de Radar (Tab)", 80),
    "v_inc_ping_focus_angle": ("PERIOD", [], "Aumentar Ângulo Ping", 60),
    "v_dec_ping_focus_angle": ("COMMA", [], "Diminuir Ângulo Ping", 60),
    "v_scanning_trigger_scan": ("MOUSE1", [], "Disparar Scan (Mouse1)", 60),
    "v_inc_scan_focus_level": ("MWHEEL_UP", [], "Aumentar Foco Scan", 60),
    "v_dec_scan_focus_level": ("MWHEEL_DOWN", [], "Diminuir Foco Scan", 60),
    "v_toggle_mining_laser_fire": ("MOUSE1", [], "Ativar Laser de Mineração (Mouse1)", 60),
    "v_toggle_mining_laser_type": ("MOUSE2", [], "Trocar Modo Laser Mineração (Mouse2)", 60),
    "v_capacitor_assignment_engine_combined_increase_max": ("F6", [], "Capacitor: Propulsores (F6)", 60),
    "v_capacitor_assignment_shield_combined_increase_max": ("F7", [], "Capacitor: Escudos (F7)", 60),
    "v_capacitor_assignment_weapon_combined_increase_max": ("F5", [], "Capacitor: Armas (F5)", 60),
    "v_capacitor_assignment_reset": ("F8", [], "Capacitor: Equilibrar (F8)", 60),
    "v_power_toggle_thrusters": ("I", [], "Energia Propulsores ON/OFF (I)", 60),
    "v_power_set_thrusters_off": ("I", [], "Desligar Propulsores (I)", 60),
    "v_power_toggle_weapons": ("P", [], "Energia Armas ON/OFF (P)", 60),
    "v_power_set_weapons_off": ("P", [], "Desligar Armas (P)", 60),
    "v_power_toggle_shields": ("O", [], "Energia Escudos ON/OFF (O)", 60),
    "v_lights": ("L", [], "Faróis Exteriores ON/OFF (L)", 60),
    "v_toggle_cabin_lights": ("L", [], "Luzes da Cabine (L)", 60),
    "visor_wipe": ("X", ["LALT"], "Limpar Visor do Capacete (LAlt+X)", 60),
    "foip_pushtotalk": ("NUM_ADD", [], "Push-to-Talk VOIP (Num+)", 60),
    "v_horn": ("SPACE", [], "Buzina Veículo (Space)", 60),
    "v_boost": ("LSHIFT", [], "Turbo Veículo (LShift)", 60),
    "v_brake": ("SPACE", [], "Travão de Mão (Space)", 60),
}

_SC_KB_MOD_MAP = {
    "lalt": "LALT", "ralt": "RALT", "alt": "LALT",
    "lctrl": "LCTRL", "rctrl": "RCTRL", "ctrl": "LCTRL",
    "lshift": "LSHIFT", "rshift": "RSHIFT", "shift": "LSHIFT",
}


def _parse_sc_kb_or_mouse_input(inp: str) -> tuple[str, list[str]]:
    """Converte um rebind Star Citizen kb1_... / mo1_... em (key, modifiers)."""
    s = str(inp or "").strip().lower()
    if s.startswith("mo1_"):
        token = s[4:].strip()
        m_map = {
            "mouse1": "MOUSE1", "mouse2": "MOUSE2", "mouse3": "MOUSE3",
            "mouse4": "MOUSE4", "mouse5": "MOUSE5",
            "mwheel_up": "MWHEEL_UP", "mwheel_down": "MWHEEL_DOWN",
        }
        return m_map.get(token, ""), []
    if s.startswith("kb1_"):
        rest = s[4:].strip()
        if not rest:
            return "", []
        parts = [p.strip() for p in rest.split("+") if p.strip()]
        mods = []
        key = ""
        for p in parts:
            if p in _SC_KB_MOD_MAP and len(parts) > 1:
                mods.append(_SC_KB_MOD_MAP[p])
            else:
                key = p.upper()
        if key.startswith("NP_"):
            key = "NUM" + key[3:]
        return key, normalize_modifiers(mods)
    return "", []


def _pretty_sc_action_name(action_name: str) -> str:
    clean = re.sub(r"^(v_|pc_|turret_|foip_)", "", str(action_name or "").strip())
    return clean.replace("_", " ").strip().title() or str(action_name)


def import_star_citizen_actionmaps_xml(root: ET.Element, base_config: Optional[dict] = None) -> tuple[dict, dict]:
    """
    Importa diretamente um XML nativo do Star Citizen (<ActionMaps> de Controls/Mappings
    ou <ActionProfiles> de actionmaps.xml) preservando Macros, RGB X56, Voz e Modos existentes!
    Retorna (merged_config, import_meta).
    """
    cfg = copy.deepcopy(base_config) if isinstance(base_config, dict) else copy.deepcopy(DEFAULT_CONFIG)
    cfg = _merge_defaults(cfg)

    profile_name = (
        root.attrib.get("profileName")
        or (root.find("CustomisationUIHeader").attrib.get("label") if root.find("CustomisationUIHeader") is not None else "")
        or "Star Citizen XML"
    )

    # 1. Deteta instâncias js1/js2 (stick vs throttle) e modelo HOTAS do XML
    js_roles: dict[int, str] = {1: "stick", 2: "throttle"}
    xml_kit: Optional[str] = None
    axis_cal = copy.deepcopy(cfg.get("axis_calibration") or DEFAULT_AXIS_CALIBRATION)
    axes_imported = 0

    for opt in root.findall(".//options"):
        if (opt.attrib.get("type") or "").lower() != "joystick":
            continue
        try:
            inst = int(opt.attrib.get("instance", "0"))
        except ValueError:
            continue
        prod = str(opt.attrib.get("Product") or "").lower()
        if "x56" in prod or "2221" in prod or "a221" in prod:
            xml_kit = "saitek_x56"
        elif "warthog" in prod or "0402" in prod or "0404" in prod:
            xml_kit = "warthog"
        elif "16000" in prod:
            xml_kit = "tm_t16000m"

        if "throttle" in prod or "a221" in prod or "0404" in prod:
            js_roles[inst] = "throttle"
        elif "stick" in prod or "joystick" in prod or "2221" in prod or "0402" in prod:
            js_roles[inst] = "stick"

        # Extrai expoentes e inversão de eixos
        axis_tag_map = {
            "flight_move_roll": "x",
            "flight_move_pitch": "y",
            "flight_move_yaw": "z",
            "flight_throttle_abs": "z",
        }
        for child in opt:
            ax_id = axis_tag_map.get(child.tag)
            if not ax_id:
                continue
            if "exponent" in child.attrib:
                try:
                    exp_val = max(1.0, min(3.5, float(child.attrib["exponent"])))
                    axis_cal.setdefault(ax_id, dict(DEFAULT_AXIS_CALIBRATION["x"]))["exponent"] = round(exp_val, 2)
                    axis_cal[ax_id]["curve_type"] = "linear" if abs(exp_val - 1.0) < 0.05 else "expo"
                    axes_imported += 1
                except ValueError:
                    pass
            if "invert" in child.attrib:
                axis_cal.setdefault(ax_id, dict(DEFAULT_AXIS_CALIBRATION["x"]))["invert"] = (str(child.attrib["invert"]) == "1")

    # Extrai deadzones de <deviceoptions>
    for devopt in root.findall(".//deviceoptions"):
        dname = str(devopt.attrib.get("name") or "").lower()
        is_stick_dev = ("stick" in dname or "joystick" in dname or "2221" in dname or "0402" in dname) and ("throttle" not in dname)
        for opt_el in devopt.findall("option"):
            inp = (opt_el.attrib.get("input") or "").lower()
            if "deadzone" not in opt_el.attrib:
                continue
            try:
                dz_pct = max(0, min(50, int(round(float(opt_el.attrib["deadzone"]) * 100))))
            except ValueError:
                continue
            if is_stick_dev and inp in ("x", "y"):
                axis_cal.setdefault(inp, dict(DEFAULT_AXIS_CALIBRATION["x"]))["deadzone"] = dz_pct
                axes_imported += 1
            elif inp in ("z", "rz") and is_stick_dev:
                axis_cal.setdefault("z", dict(DEFAULT_AXIS_CALIBRATION["z"]))["deadzone"] = dz_pct
                axes_imported += 1

    cfg["axis_calibration"] = axis_cal

    # 2. Primeira passagem: recolhe teclas kb1/mo1 definidas no próprio XML por nome de ação
    xml_kb_by_action: dict[str, tuple[str, list[str]]] = {}
    all_actionmaps = root.findall(".//actionmap")
    for am in all_actionmaps:
        for act in am.findall("action"):
            aname = (act.attrib.get("name") or "").strip()
            if not aname:
                continue
            for reb in act.findall("rebind"):
                inp = (reb.attrib.get("input") or "").strip()
                if inp.lower().startswith(("kb1_", "mo1_")):
                    k, mods = _parse_sc_kb_or_mouse_input(inp)
                    if k:
                        xml_kb_by_action[aname] = (k, mods)

    # 3. Segunda passagem: recolhe todos os rebinds js1/js2 com prioridade p/ actionmaps de voo principais
    # Chave: (role, kind, token) -> (priority, action_name, activation_mode)
    js_bindings: dict[tuple[str, str, str], tuple[int, str, str]] = {}
    re_btn = re.compile(r"^js(\d+)_button(\d+)$", re.IGNORECASE)
    re_hat = re.compile(r"^js(\d+)_hat\d+_(up|down|left|right)$", re.IGNORECASE)

    for am in all_actionmaps:
        am_name = (am.attrib.get("name") or "").strip().lower()
        prio = 2 if am_name in _PRIMARY_SC_ACTIONMAPS else 1
        for act in am.findall("action"):
            aname = (act.attrib.get("name") or "").strip()
            if not aname:
                continue
            for reb in act.findall("rebind"):
                inp = (reb.attrib.get("input") or "").strip()
                if not inp or inp.endswith("_"):
                    continue
                act_mode = (reb.attrib.get("activationMode") or "").strip().lower()

                mb = re_btn.match(inp)
                if mb:
                    inst = int(mb.group(1))
                    btn_num = mb.group(2)
                    role = js_roles.get(inst, "stick" if inst == 1 else "throttle")
                    bkey = (role, "button", btn_num)
                    prev = js_bindings.get(bkey)
                    if prev is None or prio > prev[0]:
                        js_bindings[bkey] = (prio, aname, act_mode)
                    continue

                mh = re_hat.match(inp)
                if mh:
                    inst = int(mh.group(1))
                    hdir = mh.group(2).upper()
                    role = js_roles.get(inst, "stick" if inst == 1 else "throttle")
                    bkey = (role, "hat", hdir)
                    prev = js_bindings.get(bkey)
                    if prev is None or prio > prev[0]:
                        js_bindings[bkey] = (prio, aname, act_mode)

    # 4. Converte para os action_ids do Commander (popula o kit ativo e o kit nativo do XML!)
    active_kit = str(cfg.get("selected_hotas_kit") or "warthog")
    target_kits = {active_kit}
    if xml_kit:
        target_kits.add(xml_kit)

    imported_mappings: dict[str, dict] = {}
    existing_active = copy.deepcopy(cfg.get("mappings") or DEFAULT_SC_MAPPINGS)

    for (role, kind, token), (_, aname, act_mode) in js_bindings.items():
        if aname in xml_kb_by_action:
            k_val, m_val = xml_kb_by_action[aname]
            _, _, def_desc, def_hold = SC_ACTION_DEFAULT_KEYS.get(aname, ("", [], _pretty_sc_action_name(aname), 60))
            desc_val = def_desc
            hold_val = 350 if act_mode == "hold" else def_hold
        elif aname in SC_ACTION_DEFAULT_KEYS:
            k_val, m_val, desc_val, def_hold = SC_ACTION_DEFAULT_KEYS[aname]
            hold_val = 350 if act_mode == "hold" else def_hold
        else:
            k_val, m_val, desc_val, hold_val = "", [], f"{_pretty_sc_action_name(aname)} ({aname})", 60

        target_action_ids: list[str] = []
        if kind == "hat":
            target_action_ids.append(f"TRIM_HAT_{token}" if role == "stick" else f"COOLIE_{token}")
        else:
            bnum = int(token)
            if "warthog" in target_kits or xml_kit != "saitek_x56":
                if role == "stick" and 1 <= bnum <= 19:
                    target_action_ids.append(f"STICK_BTN_{bnum}")
                elif role == "throttle" and bnum in _WARTHOG_THR_BTN_TO_ACTION:
                    target_action_ids.append(_WARTHOG_THR_BTN_TO_ACTION[bnum])
            if "saitek_x56" in target_kits:
                if role == "stick" and 1 <= bnum <= 17:
                    target_action_ids.append(f"X56_STK_{bnum}")
                elif role == "throttle" and 1 <= bnum <= 36:
                    target_action_ids.append(f"X56_THR_{bnum}")

        for aid in dict.fromkeys(target_action_ids):
            prev_m = existing_active.get(aid) or {}
            imported_mappings[aid] = {
                "key": k_val,
                "modifiers": normalize_modifiers(m_val),
                "desc": desc_val,
                "hold_ms": max(20, int(hold_val)),
                "press_mode": "hold" if act_mode == "hold" else prev_m.get("press_mode", "auto"),
                "mode_action": prev_m.get("mode_action", ""),
                "rgb_color": prev_m.get("rgb_color", ""),
                "rgb_effect": prev_m.get("rgb_effect", "solid"),
                "rgb_mode": prev_m.get("rgb_mode", "timed"),
                "rgb_duration_ms": prev_m.get("rgb_duration_ms", 1200),
                "macro_id": prev_m.get("macro_id", ""),
                "long_key": prev_m.get("long_key", ""),
                "long_modifiers": prev_m.get("long_modifiers", []),
                "long_hold_ms": prev_m.get("long_hold_ms", 120),
                "long_macro_id": prev_m.get("long_macro_id", ""),
                "long_threshold_ms": prev_m.get("long_threshold_ms", 450),
            }

    # Aplica ao perfil ativo (e a todos os perfis se Modo Único estiver ativo)
    active_pid = str(cfg.get("active_profile") or "combat")
    custom_all = cfg.setdefault("custom_profile_mappings", {})
    target_pids = (
        list({"combat", "mining", "cargo", "ground", active_pid, *cfg.get("custom_modes", {}).keys()})
        if cfg.get("single_mode_enabled", True)
        else [active_pid]
    )
    for pid in target_pids:
        p_dict = custom_all.setdefault(pid, {})
        for aid, entry in imported_mappings.items():
            p_dict[aid] = copy.deepcopy(entry)

    cfg.setdefault("mappings", {}).update(imported_mappings)

    meta = {
        "kind": "star_citizen_actionmaps",
        "profile_name": profile_name,
        "xml_kit": xml_kit or active_kit,
        "bindings_imported": len(js_bindings),
        "actions_updated": len(imported_mappings),
        "axes_imported": axes_imported,
    }
    return cfg, meta


def import_config_from_xml(xml_str: str, base_config: Optional[dict] = None) -> dict:
    """Lê um ficheiro XML de backup do Commander OU um XML nativo do Star Citizen (<ActionMaps>/<ActionProfiles>)."""
    root = ET.fromstring(xml_str)
    root_tag = root.tag.split("}", 1)[-1]
    if root_tag.lower() in ("actionmaps", "actionprofiles"):
        merged, _ = import_star_citizen_actionmaps_xml(root, base_config=base_config)
        return merged
    if root_tag != "SC_HOTAS_Commander_Backup":
        raise ValueError(
            f"Elemento raiz XML inválido: <{root_tag}> "
            f"(suportados: <SC_HOTAS_Commander_Backup>, <ActionMaps> ou <ActionProfiles> do Star Citizen)."
        )

    parsed: dict = {}

    # 1. Settings
    settings_el = root.find("Settings")
    if settings_el is not None:
        for s_el in settings_el.findall("Setting"):
            name = (s_el.attrib.get("name") or "").strip()
            t_name = (s_el.attrib.get("type") or "str").strip().lower()
            val_str = s_el.attrib.get("value", "")
            if not name:
                continue
            if t_name == "bool":
                parsed[name] = _parse_bool(val_str)
            elif t_name == "int":
                try:
                    parsed[name] = int(val_str)
                except ValueError:
                    pass
            elif t_name == "float":
                try:
                    parsed[name] = float(val_str)
                except ValueError:
                    pass
            else:
                parsed[name] = val_str

    # 2. X56 RGB
    rgb_el = root.find("X56RGB")
    if rgb_el is not None:
        pcols = {}
        for pc in rgb_el.findall("ProfileColor"):
            pid = (pc.attrib.get("profile") or "").strip()
            col = (pc.attrib.get("color") or "").strip()
            if pid and col:
                pcols[pid] = col
        parsed["x56_rgb"] = {
            "linked": _parse_bool(rgb_el.attrib.get("linked", "true"), True),
            "stick_color": rgb_el.attrib.get("stick_color", "#00D2FF"),
            "throttle_color": rgb_el.attrib.get("throttle_color", "#00D2FF"),
            "brightness": int(rgb_el.attrib.get("brightness", 80)),
            "effect": (rgb_el.attrib.get("effect") or "solid").strip().lower(),
            "effect_speed": int(rgb_el.attrib.get("effect_speed", 5)),
            "profile_sync": _parse_bool(rgb_el.attrib.get("profile_sync", "false"), False),
            "profile_colors": pcols or dict(DEFAULT_X56_RGB["profile_colors"]),
        }

    # 3. VoiceSettings
    vs_el = root.find("VoiceSettings")
    if vs_el is not None:
        cc = {}
        for c in vs_el.findall("CustomCallout"):
            cid = (c.attrib.get("id") or "").strip()
            if cid:
                cc[cid] = c.attrib.get("text", "")
        muted = [m.attrib.get("id", "").strip() for m in vs_el.findall("MutedCallout") if m.attrib.get("id", "").strip()]
        parsed["voice_settings"] = {
            "enabled": _parse_bool(vs_el.attrib.get("enabled", "true"), True),
            "lang": vs_el.attrib.get("lang", "en"),
            "rate": float(vs_el.attrib.get("rate", 1.05)),
            "pitch": float(vs_el.attrib.get("pitch", 0.85)),
            "volume": float(vs_el.attrib.get("volume", 0.85)),
            "custom_callouts": cc,
            "muted_callouts": muted,
        }

    # 4. AxisCalibration
    cal_el = root.find("AxisCalibration")
    if cal_el is not None:
        cal_dict = {}
        for ax in cal_el.findall("Axis"):
            ax_id = (ax.attrib.get("id") or "").strip()
            if ax_id:
                cal_dict[ax_id] = {
                    "curve_type": ax.attrib.get("curve_type", "expo"),
                    "exponent": float(ax.attrib.get("exponent", 1.8)),
                    "deadzone": int(ax.attrib.get("deadzone", 3)),
                    "saturation": int(ax.attrib.get("saturation", 100)),
                    "invert": _parse_bool(ax.attrib.get("invert", "false"), False),
                }
        if cal_dict:
            parsed["axis_calibration"] = cal_dict

    # 5. CustomModes
    modes_el = root.find("CustomModes")
    if modes_el is not None:
        c_modes = {}
        for m_el in modes_el.findall("Mode"):
            mid = (m_el.attrib.get("id") or "").strip()
            if mid:
                c_modes[mid] = {
                    "id": mid,
                    "name": m_el.attrib.get("name", mid),
                    "icon": m_el.attrib.get("icon", "🎛️"),
                    "description": m_el.attrib.get("description", ""),
                    "rgb_color": m_el.attrib.get("rgb_color", "#00D2FF"),
                }
        parsed["custom_modes"] = c_modes

    # 6. ProfileMappings
    pm_el = root.find("ProfileMappings")
    if pm_el is not None:
        custom_all = {}
        for p_el in pm_el.findall("Profile"):
            pid = (p_el.attrib.get("id") or "").strip()
            if not pid:
                continue
            p_maps = {}
            for m_el in p_el.findall("Mapping"):
                act_id, entry = _read_mapping_elem(m_el)
                if act_id:
                    p_maps[act_id] = entry
            custom_all[pid] = p_maps
        parsed["custom_profile_mappings"] = custom_all

    # 7. ActiveMappings
    am_el = root.find("ActiveMappings")
    if am_el is not None:
        a_maps = {}
        for m_el in am_el.findall("Mapping"):
            act_id, entry = _read_mapping_elem(m_el)
            if act_id:
                a_maps[act_id] = entry
        if a_maps:
            parsed["mappings"] = a_maps

    # 8. Macros
    macros_el = root.find("Macros")
    if macros_el is not None:
        macros_dict = {}
        for m_el in macros_el.findall("Macro"):
            mid = (m_el.attrib.get("id") or "").strip()
            if not mid:
                continue
            steps = []
            for st_el in m_el.findall("Step"):
                mods_raw = (st_el.attrib.get("modifiers") or "").split(",")
                steps.append({
                    "key": (st_el.attrib.get("key") or "").strip().upper(),
                    "modifiers": normalize_modifiers([x for x in mods_raw if x.strip()]),
                    "hold_ms": max(20, int(st_el.attrib.get("hold_ms", 60))),
                    "delay_after_ms": max(0, int(st_el.attrib.get("delay_after_ms", 0))),
                    "note": st_el.attrib.get("note", ""),
                })
            macros_dict[mid] = {
                "id": mid,
                "name": m_el.attrib.get("name", mid),
                "icon": m_el.attrib.get("icon", "⚡"),
                "voice_text": m_el.attrib.get("voice_text", ""),
                "loop_mode": (m_el.attrib.get("loop_mode") or "once").strip().lower(),
                "loop_count": max(1, int(m_el.attrib.get("loop_count", 2))),
                "loop_delay_ms": max(0, int(m_el.attrib.get("loop_delay_ms", 300))),
                "rgb_color": (m_el.attrib.get("rgb_color") or "").strip(),
                "rgb_effect": (m_el.attrib.get("rgb_effect") or "solid").strip().lower(),
                "rgb_duration_ms": max(0, int(m_el.attrib.get("rgb_duration_ms", 1200))),
                "steps": steps,
            }
        parsed["macros"] = macros_dict

    # 9. Telemetria SC gRPC + Razer Chroma + Philips Ambilight + Regras Reativas
    tl_el = root.find("TelemetryLightingConfig")
    if tl_el is not None and (tl_el.text or "").strip():
        try:
            tl_data = json.loads(tl_el.text)
            if isinstance(tl_data, dict):
                for tk in ("sc_grpc_telemetry", "razer_chroma", "philips_ambilight", "reactive_lighting"):
                    if isinstance(tl_data.get(tk), dict):
                        parsed[tk] = tl_data[tk]
        except Exception:
            pass

    return _merge_defaults(parsed)


def export_config_to_json(cfg: dict, app_version: str = "6.0.0") -> str:
    payload = {
        "_backup_format": "SC_HOTAS_Commander_JSON",
        "_version": str(app_version),
        "_exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "config": cfg,
    }
    return json.dumps(payload, indent=4, ensure_ascii=False)


def import_config_auto_with_meta(raw_text: str, base_config: Optional[dict] = None) -> tuple[dict, dict]:
    """
    Deteta automaticamente:
      - XML nativo do Star Citizen (<ActionMaps> ou <ActionProfiles>)
      - XML de backup do Commander (<SC_HOTAS_Commander_Backup>)
      - JSON de backup do Commander
    Devolve (config_normalizada, metadados_importacao).
    """
    txt = str(raw_text or "").lstrip("\ufeff \t\r\n")
    if not txt:
        raise ValueError("Ficheiro vazio.")
    if txt.startswith("<"):
        root = ET.fromstring(txt)
        root_tag = root.tag.split("}", 1)[-1]
        if root_tag.lower() in ("actionmaps", "actionprofiles"):
            return import_star_citizen_actionmaps_xml(root, base_config=base_config)
        cfg = import_config_from_xml(txt, base_config=base_config)
        return cfg, {"kind": "commander_xml"}
    data = json.loads(txt)
    if not isinstance(data, dict):
        raise ValueError("JSON de backup inválido (esperado objeto raiz).")
    if "config" in data and isinstance(data["config"], dict):
        data = data["config"]
    return _merge_defaults(data), {"kind": "commander_json"}


def import_config_auto(raw_text: str, base_config: Optional[dict] = None) -> dict:
    """Deteta automaticamente XML (Commander ou Star Citizen) ou JSON de backup e devolve a configuração normalizada."""
    cfg, _ = import_config_auto_with_meta(raw_text, base_config=base_config)
    return cfg
