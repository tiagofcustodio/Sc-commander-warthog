"""
Configuration Manager (v6.0)
Gerencia a persistência atómica das configurações em JSON (com fallback gravável em %APPDATA%)
e exportação / importação completa de Backups em XML e JSON.
"""

import copy
import datetime
import json
import os
import sys
import threading
import xml.etree.ElementTree as ET
from warthog_constants import DEFAULT_SC_MAPPINGS
from input_sender import normalize_modifiers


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

DEFAULT_CONFIG = {
    "star_citizen_live_path": DEFAULT_SC_PATH,
    "pulse_hold_ms": 60,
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
        if k in ("x56_rgb", "voice_settings", "axis_calibration") and isinstance(v, dict):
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

    if hasattr(ET, "indent"):
        ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def import_config_from_xml(xml_str: str) -> dict:
    """Lê um ficheiro XML de backup e devolve o dicionário completo de configuração pronto a aplicar."""
    root = ET.fromstring(xml_str)
    if root.tag != "SC_HOTAS_Commander_Backup":
        raise ValueError(f"Elemento raiz XML inválido: <{root.tag}> (esperado <SC_HOTAS_Commander_Backup>).")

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

    return _merge_defaults(parsed)


def export_config_to_json(cfg: dict, app_version: str = "6.0.0") -> str:
    payload = {
        "_backup_format": "SC_HOTAS_Commander_JSON",
        "_version": str(app_version),
        "_exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "config": cfg,
    }
    return json.dumps(payload, indent=4, ensure_ascii=False)


def import_config_auto(raw_text: str) -> dict:
    """Deteta automaticamente XML ou JSON de backup e devolve a configuração normalizada."""
    txt = str(raw_text or "").lstrip("\ufeff \t\r\n")
    if not txt:
        raise ValueError("Ficheiro de backup vazio.")
    if txt.startswith("<"):
        return import_config_from_xml(txt)
    data = json.loads(txt)
    if not isinstance(data, dict):
        raise ValueError("JSON de backup inválido (esperado objeto raiz).")
    if "config" in data and isinstance(data["config"], dict):
        data = data["config"]
    return _merge_defaults(data)
