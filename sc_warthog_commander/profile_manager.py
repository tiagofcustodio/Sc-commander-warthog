"""
Profile Manager - Star Citizen Multi-Activity & Custom Modes Manager (v6.0)
Gere perfis/modos de fábrica (Combate, Mineração, Carga, Terrestre) e modos personalizados
criados à parte pelo utilizador, com suporte a Modo Único (teclas iguais para tudo),
clique contínuo, modificadores L/R, troca de modo em qualquer tecla e RGB temporário por ação.
"""

import copy
import re
from typing import Optional
from warthog_constants import DEFAULT_SC_MAPPINGS
from input_sender import normalize_modifiers

BUILTIN_PROFILE_ORDER = ["combat", "mining", "cargo", "ground"]
PROFILE_ORDER = list(BUILTIN_PROFILE_ORDER)

# Ações físicas globais do seletor rotativo MODE (M1/M2/S1) do X56:
# Quando editadas, propagam-se por TODOS os modos para não desaparecerem ao mudar de modo!
GLOBAL_MODE_ACTION_IDS = ("X56_THR_34", "X56_THR_35", "X56_THR_36")

PROFILES = {
    "combat": {
        "id": "combat",
        "name": "⚔️ Combate / Dogfight",
        "description": "Otimizado para Master Modes (SCM/NAV), seleção rápida de alvos e contramedidas em pânico.",
        "icon": "⚔️",
        "is_custom": False,
        "afterburner_auto_boost": False,
        "split_throttle_mode": "speed_limiter",
        "slider_label": "LIMITADOR VELOC. (Slider 1):",
        "curve_type": "expo",
        "curve_exponent": 2.0,
        "highlights": "EAC: Master Mode (B) • SPDBRK: Cruise(C)/Travão(X) • BOAT: Quantum(B)/SCM • Boost: China FWD (B11)",
        "ui_cards": {},
        "mappings": {
            **DEFAULT_SC_MAPPINGS,
            "EAC_ON": {"key": "B", "modifiers": [], "desc": "Alternar Master Mode (SCM / NAV - B)", "hold_ms": 300},
            "EAC_OFF": {"key": "B", "modifiers": [], "desc": "Regressar a Modo Combate SCM (B)", "hold_ms": 300},
            "SPDBRK_FWD": {"key": "C", "modifiers": [], "desc": "Cruise Control ON/OFF (C)", "hold_ms": 60},
            "SPDBRK_AFT": {"key": "X", "modifiers": [], "desc": "Space Brake / Travão de Emergência (X)", "hold_ms": 80},
            "BOAT_FWD": {"key": "B", "modifiers": [], "desc": "Quantum Spool / Salto (B)", "hold_ms": 60},
            "BOAT_AFT": {"key": "B", "modifiers": [], "desc": "Cancelar Quantum / SCM (B)", "hold_ms": 60},
            "CHINA_FWD_PRESS": {"key": "LSHIFT", "modifiers": [], "desc": "Boost / Pós-Combustão (Left Shift)", "hold_ms": 100},
            "CHINA_AFT_PRESS": {"key": "S", "modifiers": [], "desc": "Inverter Propulsão / Recuar (S)", "hold_ms": 80},
        },
    },
    "mining": {
        "id": "mining",
        "name": "⛏️ Mineração & Salvage",
        "description": "Manete esquerda e Slider dedicados à potência do laser de mineração, ajuste de raio trator, scanner de rochas e consumíveis.",
        "icon": "⛏️",
        "is_custom": False,
        "afterburner_auto_boost": False,
        "split_throttle_mode": "mining_laser",
        "slider_label": "POTÊNCIA LASER (Slider 1):",
        "curve_type": "linear",
        "curve_exponent": 1.0,
        "highlights": "EAC: Modo Mineração(M) • SPDBRK: Potência/Trator(Wheel) • BOAT: Módulos(LAlt+1/2) • CHINA: Ping(Tab)/Jettison",
        "ui_cards": {},
        "mappings": {
            **DEFAULT_SC_MAPPINGS,
            "EAC_ON": {"key": "M", "modifiers": [], "desc": "Ativar Modo Mineração / Salvage (M)", "hold_ms": 60},
            "EAC_OFF": {"key": "M", "modifiers": [], "desc": "Sair do Modo Mineração (M)", "hold_ms": 60},
            "BOAT_FWD": {"key": "1", "modifiers": ["LALT"], "desc": "Ativar Consumível de Mineração 1 (LAlt+1)", "hold_ms": 60},
            "BOAT_AFT": {"key": "2", "modifiers": ["LALT"], "desc": "Ativar Consumível de Mineração 2 (LAlt+2)", "hold_ms": 60},
            "SPDBRK_FWD": {"key": "MWHEEL_UP", "modifiers": [], "desc": "Aumentar Potência Laser / Distância Trator (Wheel Up)", "hold_ms": 60},
            "SPDBRK_AFT": {"key": "MWHEEL_DOWN", "modifiers": [], "desc": "Diminuir Potência Laser / Distância Trator (Wheel Down)", "hold_ms": 60},
            "CHINA_FWD_PRESS": {"key": "TAB", "modifiers": [], "desc": "Disparar Ping de Scanner de Rochas (Tab)", "hold_ms": 80},
            "CHINA_AFT_PRESS": {"key": "J", "modifiers": ["LALT"], "desc": "Ejetar Carga Instável Quantanium (LAlt+J)", "hold_ms": 80},
        },
    },
    "cargo": {
        "id": "cargo",
        "name": "📦 Carga & Transporte",
        "description": "Manobras suaves em hangar sem boost acidental, chamada rápida a torres ATC, controlo de portas/rampas e VTOL pesado.",
        "icon": "📦",
        "is_custom": False,
        "afterburner_auto_boost": False,
        "split_throttle_mode": "speed_limiter",
        "slider_label": "LIMITADOR DOCAGEM (Slider 1):",
        "curve_type": "expo",
        "curve_exponent": 1.6,
        "highlights": "EAC: Portas/Rampas(LAlt+K) • BOAT: Quantum(B)/Torre ATC(LAlt+N) • B15: AutoLand(N)",
        "ui_cards": {},
        "mappings": {
            **DEFAULT_SC_MAPPINGS,
            "EAC_ON": {"key": "K", "modifiers": ["LALT"], "desc": "Abrir/Fechar Rampas e Portas Exteriores (LAlt+K)", "hold_ms": 60},
            "EAC_OFF": {"key": "K", "modifiers": ["LALT"], "desc": "Fechar Rampas e Portas Exteriores (LAlt+K)", "hold_ms": 60},
            "BOAT_FWD": {"key": "B", "modifiers": [], "desc": "Modo Quantum / Spool de Rota (B)", "hold_ms": 60},
            "BOAT_AFT": {"key": "N", "modifiers": ["LALT"], "desc": "Chamar Torre ATC / Hangar (LAlt+N)", "hold_ms": 80},
            "LDGHORN_PRESS": {"key": "N", "modifiers": ["LALT"], "desc": "Pedir Autorização de Aterragem ATC (LAlt+N)", "hold_ms": 80},
            "FLAPS_UP": {"key": "C", "modifiers": [], "desc": "Cruise Control de Rota (C)", "hold_ms": 60},
            "FLAPS_DN": {"key": "K", "modifiers": [], "desc": "VTOL / Propulsores de Carga Pesada (K)", "hold_ms": 60},
            "LTB_PRESS": {"key": "N", "modifiers": [], "desc": "AutoLand / Aterragem Automática no Pad (Hold N)", "hold_ms": 1200},
        },
    },
    "ground": {
        "id": "ground",
        "name": "🚜 Veículos Terrestres",
        "description": "Controlo dedicado para Rovers e Tanques (Ursa, Nova Tonk, Spartan, Cyclone) com travão de mão (Space), faróis e torre.",
        "icon": "🚜",
        "is_custom": False,
        "afterburner_auto_boost": False,
        "split_throttle_mode": "speed_limiter",
        "slider_label": "LIMITADOR TERRESTRE (Slider 1):",
        "curve_type": "expo",
        "curve_exponent": 1.5,
        "highlights": "EAC: Faróis Veículo(L) • SPDBRK AFT: Travão de Mão(Space) • BOAT: Centrar Torre(R)/Scan(V)",
        "ui_cards": {},
        "mappings": {
            **DEFAULT_SC_MAPPINGS,
            "SPDBRK_FWD": {"key": "C", "modifiers": [], "desc": "Cruise / Marcha Constante Terrestre (C)", "hold_ms": 60},
            "SPDBRK_AFT": {"key": "SPACE", "modifiers": [], "desc": "Travão de Mão Terrestre / Paragem (Space)", "hold_ms": 80},
            "EAC_ON": {"key": "L", "modifiers": [], "desc": "Ligar Faróis do Veículo Terrestre (L)", "hold_ms": 60},
            "EAC_OFF": {"key": "L", "modifiers": [], "desc": "Desligar Faróis do Veículo Terrestre (L)", "hold_ms": 60},
            "BOAT_FWD": {"key": "R", "modifiers": [], "desc": "Centrar Torre do Tanque / Gimbal Lock (R)", "hold_ms": 60},
            "BOAT_AFT": {"key": "V", "modifiers": [], "desc": "Modo Scan Terrestre (V)", "hold_ms": 60},
            "FLAPS_UP": {"key": "I", "modifiers": [], "desc": "Ligar Motor do Veículo (I)", "hold_ms": 60},
            "FLAPS_DN": {"key": "U", "modifiers": [], "desc": "Desligar Sistemas do Veículo (U)", "hold_ms": 60},
        },
    },
}

FACTORY_PROFILES = copy.deepcopy(PROFILES)


def _normalize_mapping_entry(action_id: str, raw: dict, current: Optional[dict] = None) -> dict:
    cur = current or {}

    def _safe_int(val, fallback: int, minimum: int = 0) -> int:
        try:
            return max(minimum, int(val))
        except (TypeError, ValueError):
            return max(minimum, int(fallback))

    press_mode = str(raw.get("press_mode", cur.get("press_mode", "auto")) or "auto").strip().lower()
    if press_mode not in ("auto", "hold", "pulse"):
        press_mode = "auto"

    rgb_dur_raw = raw.get("rgb_duration_ms", cur.get("rgb_duration_ms", 1200))
    if rgb_dur_raw is None or rgb_dur_raw == "":
        rgb_dur_val = 1200
    else:
        rgb_dur_val = _safe_int(rgb_dur_raw, 1200, minimum=0)

    rgb_effect = str(raw.get("rgb_effect", cur.get("rgb_effect", "solid")) or "solid").strip().lower()
    rgb_mode = str(raw.get("rgb_mode", cur.get("rgb_mode", "")) or "").strip().lower()
    if rgb_mode not in ("timed", "while_held", "toggle"):
        rgb_mode = "while_held" if rgb_dur_val == 0 else "timed"

    return {
        "key": str(raw.get("key", cur.get("key", "")) or "").strip().upper(),
        "modifiers": normalize_modifiers(raw.get("modifiers", cur.get("modifiers", []))),
        "desc": str(raw.get("desc", cur.get("desc", action_id)) or action_id),
        "hold_ms": _safe_int(raw.get("hold_ms", cur.get("hold_ms", 60)), 60, minimum=20),
        "press_mode": press_mode,
        "mode_action": str(raw.get("mode_action", cur.get("mode_action", "")) or "").strip(),
        "rgb_color": str(raw.get("rgb_color", cur.get("rgb_color", "")) or "").strip(),
        "rgb_effect": rgb_effect,
        "rgb_mode": rgb_mode,
        "rgb_duration_ms": rgb_dur_val,
        "macro_id": str(raw.get("macro_id", cur.get("macro_id", "")) or "").strip(),
        "long_key": str(raw.get("long_key", cur.get("long_key", "")) or "").strip().upper(),
        "long_modifiers": normalize_modifiers(raw.get("long_modifiers", cur.get("long_modifiers", []))),
        "long_hold_ms": _safe_int(raw.get("long_hold_ms", cur.get("long_hold_ms", 120)), 120, minimum=20),
        "long_macro_id": str(raw.get("long_macro_id", cur.get("long_macro_id", "")) or "").strip(),
        "long_threshold_ms": _safe_int(raw.get("long_threshold_ms", cur.get("long_threshold_ms", 450)), 450, minimum=180),
    }


def _slugify_mode_id(name: str, existing_ids: set[str]) -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")
    base = f"mode_{clean[:24]}" if clean else "mode_custom"
    cand = base
    n = 2
    while cand in existing_ids:
        cand = f"{base}_{n}"
        n += 1
    return cand


class ProfileManager:
    """Gerencia modos de fábrica + modos personalizados criados à parte e Modo Único."""

    def __init__(
        self,
        initial_profile: str = "combat",
        custom_overrides: Optional[dict] = None,
        custom_modes: Optional[dict] = None,
        single_mode_enabled: bool = True,
    ):
        self.single_mode_enabled: bool = bool(single_mode_enabled)
        self.profiles: dict[str, dict] = copy.deepcopy(FACTORY_PROFILES)
        self.profile_order: list[str] = list(BUILTIN_PROFILE_ORDER)

        if custom_modes and isinstance(custom_modes, dict):
            self.load_custom_modes(custom_modes)

        self.active_profile_id = initial_profile if initial_profile in self.profiles else "combat"

        if custom_overrides and isinstance(custom_overrides, dict):
            self.load_custom_overrides(custom_overrides)

        self._sync_module_globals()

    def _sync_module_globals(self):
        PROFILE_ORDER[:] = list(self.profile_order)

    def reload_from_config(
        self,
        active_profile: str,
        custom_overrides: Optional[dict],
        custom_modes: Optional[dict],
        single_mode_enabled: bool,
    ):
        """Recarrega completamente todos os modos e overrides (usado ao importar um Backup XML/JSON)."""
        self.single_mode_enabled = bool(single_mode_enabled)
        self.profiles = copy.deepcopy(FACTORY_PROFILES)
        self.profile_order = list(BUILTIN_PROFILE_ORDER)
        if custom_modes and isinstance(custom_modes, dict):
            self.load_custom_modes(custom_modes)
        self.active_profile_id = active_profile if active_profile in self.profiles else "combat"
        if custom_overrides and isinstance(custom_overrides, dict):
            self.load_custom_overrides(custom_overrides)
        self._sync_module_globals()

    def set_single_mode(self, enabled: bool):
        self.single_mode_enabled = bool(enabled)

    def load_custom_modes(self, custom_modes: dict):
        """Carrega modos personalizados criados à parte pelo utilizador."""
        for mid, mdata in custom_modes.items():
            if not isinstance(mdata, dict):
                continue
            mode_id = str(mid or mdata.get("id", "")).strip()
            if not mode_id or mode_id in BUILTIN_PROFILE_ORDER:
                continue
            name = str(mdata.get("name") or mode_id).strip()
            icon = str(mdata.get("icon") or "🎛️").strip() or "🎛️"
            desc = str(mdata.get("description") or f"Modo personalizado: {name}").strip()
            rgb_color = str(mdata.get("rgb_color") or "#00D2FF").strip()
            self.profiles[mode_id] = {
                "id": mode_id,
                "name": name,
                "description": desc,
                "icon": icon,
                "is_custom": True,
                "rgb_color": rgb_color,
                "afterburner_auto_boost": False,
                "split_throttle_mode": "speed_limiter",
                "slider_label": "LIMITADOR VELOC. (Slider 1):",
                "curve_type": "expo",
                "curve_exponent": 1.8,
                "highlights": desc,
                "ui_cards": {},
                "mappings": copy.deepcopy(DEFAULT_SC_MAPPINGS),
            }
            if mode_id not in self.profile_order:
                self.profile_order.append(mode_id)
        self._sync_module_globals()

    def create_mode(
        self,
        name: str,
        icon: str = "🎛️",
        description: str = "",
        clone_from: Optional[str] = None,
        rgb_color: str = "#00D2FF",
    ) -> dict:
        """Cria um novo Modo personalizado à parte, copiando os mapeamentos base."""
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("Nome do modo não pode ser vazio.")
        mode_id = _slugify_mode_id(clean_name, set(self.profiles.keys()))
        src_pid = clone_from if (clone_from and clone_from in self.profiles) else self.active_profile_id
        base_maps = copy.deepcopy(self.profiles[src_pid]["mappings"])
        clean_icon = str(icon or "🎛️").strip() or "🎛️"
        clean_desc = str(description or f"Modo personalizado criado pelo utilizador ({clean_name})").strip()

        self.profiles[mode_id] = {
            "id": mode_id,
            "name": clean_name,
            "description": clean_desc,
            "icon": clean_icon,
            "is_custom": True,
            "rgb_color": str(rgb_color or "#00D2FF").strip(),
            "afterburner_auto_boost": False,
            "split_throttle_mode": "speed_limiter",
            "slider_label": "LIMITADOR VELOC. (Slider 1):",
            "curve_type": "expo",
            "curve_exponent": 1.8,
            "highlights": clean_desc,
            "ui_cards": {},
            "mappings": base_maps,
        }
        self.profile_order.append(mode_id)
        self._sync_module_globals()
        return self.profiles[mode_id]

    def delete_mode(self, mode_id: str) -> bool:
        """Elimina um Modo personalizado (modos de fábrica não podem ser apagados)."""
        mid = str(mode_id or "").strip()
        if not mid or mid in BUILTIN_PROFILE_ORDER or mid not in self.profiles:
            return False
        self.profiles.pop(mid, None)
        if mid in self.profile_order:
            self.profile_order.remove(mid)
        if self.active_profile_id == mid:
            self.active_profile_id = "combat"
        self._sync_module_globals()
        return True

    def export_custom_modes(self) -> dict:
        out = {}
        for pid in self.profile_order:
            p = self.profiles.get(pid)
            if p and p.get("is_custom"):
                out[pid] = {
                    "id": pid,
                    "name": p["name"],
                    "icon": p["icon"],
                    "description": p["description"],
                    "rgb_color": p.get("rgb_color", "#00D2FF"),
                }
        return out

    def load_custom_overrides(self, custom_overrides: dict):
        """Aplica mapeamentos personalizados guardados pelo utilizador em cada modo."""
        global_mode_overrides = {}
        for pid, p_maps in custom_overrides.items():
            if pid in self.profiles and isinstance(p_maps, dict):
                for act_id, m_val in p_maps.items():
                    if isinstance(m_val, dict):
                        cur = self.profiles[pid]["mappings"].get(act_id, {})
                        entry = _normalize_mapping_entry(act_id, m_val, cur)
                        self.profiles[pid]["mappings"][act_id] = entry
                        if act_id in GLOBAL_MODE_ACTION_IDS and (entry["key"] or entry["macro_id"] or entry["mode_action"]):
                            global_mode_overrides[act_id] = dict(entry)

        # Propaga configurações de M1/M2/S1 para todos os modos
        for act_id, entry in global_mode_overrides.items():
            for pid in self.profiles:
                self.profiles[pid]["mappings"][act_id] = dict(entry)

    def update_single_mapping(self, action_id: str, mapping_data: dict, profile_id: Optional[str] = None) -> dict:
        """
        Atualiza uma única tecla/ação (incluindo press_mode, mode_action, RGB temporário, Macro e Pressão Longa).
        - Quando single_mode_enabled está ATIVO (ou ação é M1/M2/S1), propaga para TODOS os modos!
        """
        pid = profile_id if (profile_id and profile_id in self.profiles) else self.active_profile_id
        current = self.profiles[pid]["mappings"].get(action_id, {})
        entry = _normalize_mapping_entry(action_id, mapping_data, current)

        if self.single_mode_enabled or action_id in GLOBAL_MODE_ACTION_IDS:
            for p in self.profiles:
                self.profiles[p]["mappings"][action_id] = copy.deepcopy(entry)
        else:
            self.profiles[pid]["mappings"][action_id] = entry
        return entry

    def update_bulk_mappings(self, mappings_dict: dict, profile_id: Optional[str] = None) -> dict:
        pid = profile_id if (profile_id and profile_id in self.profiles) else self.active_profile_id
        if isinstance(mappings_dict, dict):
            for act_id, m_val in mappings_dict.items():
                if isinstance(m_val, dict):
                    self.update_single_mapping(act_id, m_val, pid)
        return self.get_active_profile()

    def reset_profile_mappings(self, profile_id: Optional[str] = None) -> dict:
        pid = profile_id if (profile_id and profile_id in self.profiles) else self.active_profile_id
        if pid in FACTORY_PROFILES:
            self.profiles[pid]["mappings"] = copy.deepcopy(FACTORY_PROFILES[pid]["mappings"])
        else:
            self.profiles[pid]["mappings"] = copy.deepcopy(DEFAULT_SC_MAPPINGS)
        return self.profiles[pid]

    def get_active_profile(self) -> dict:
        return self.profiles[self.active_profile_id]

    def set_active_profile(self, profile_id: str) -> dict:
        if profile_id in self.profiles:
            self.active_profile_id = profile_id
        return self.get_active_profile()

    def cycle_next_profile(self) -> tuple[str, dict]:
        try:
            idx = self.profile_order.index(self.active_profile_id)
        except ValueError:
            idx = 0
        next_id = self.profile_order[(idx + 1) % len(self.profile_order)]
        self.active_profile_id = next_id
        return next_id, self.get_active_profile()

    def get_all_profiles_summary(self) -> list[dict]:
        summary = []
        for pid in self.profile_order:
            pdata = self.profiles.get(pid)
            if not pdata:
                continue
            summary.append({
                "id": pid,
                "name": pdata["name"],
                "description": pdata["description"],
                "icon": pdata["icon"],
                "is_custom": bool(pdata.get("is_custom", False)),
                "rgb_color": pdata.get("rgb_color", ""),
                "afterburner_auto_boost": pdata["afterburner_auto_boost"],
                "split_throttle_mode": pdata["split_throttle_mode"],
                "curve_type": pdata["curve_type"],
                "curve_exponent": pdata["curve_exponent"],
                "highlights": pdata.get("highlights", ""),
                "is_active": (pid == self.active_profile_id),
            })
        return summary
