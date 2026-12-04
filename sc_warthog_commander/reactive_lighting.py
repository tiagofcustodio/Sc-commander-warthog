"""
Reactive Telemetry-to-Lighting Rules Engine (v6.3)
Liga a telemetria gRPC em tempo real do Star Citizen (127.0.0.1:2942) à iluminação
do Teclado Razer Chroma, Monitor Philips Ambilight/Ambiglow e HOTAS Logitech X56 RGB!

Cada evento (Danos Pessoais, Danos de Veículo, Mísseis, Escudos Baixos, Oxigénio,
Radiação, Combustível, Quantum, Voo Normal, A Pé/FPS) é 100% personalizável:
  - Ativo/Inativo + Limiar (%)
  - Cor Primária & Cor Secundária
  - Estilo/Animação (Cor Fixa, Respirar, Onda, Impacto/Dano, Quantum Estrelado,
    Varredura Radar, Chama, Barra de Vida F1-F12, Strobe, Emergência, Nebulosa RGB)
  - Velocidade (1..10) & Brilho (0..100%)
  - Dispositivos alvo individuais: Razer | Philips Ambilight | X56 RGB
"""

import copy
import time
import threading
from typing import Callable, Optional


DEFAULT_REACTIVE_RULES: list[dict] = [
    {
        "id": "player_damage_hit",
        "name": "Dano Pessoal (Impacto / Ferimento)",
        "icon": "🩸",
        "description": "Dispara quando a saúde do piloto cai ou está a sangrar",
        "enabled": True,
        "has_threshold": False,
        "threshold": 0,
        "threshold_unit": "",
        "color": "#FF0022",
        "secondary_color": "#55000A",
        "style": "damage_vignette",
        "speed": 8,
        "brightness": 100,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "player_low_health",
        "name": "Saúde Crítica do Piloto",
        "icon": "❤️",
        "description": "Ativo enquanto a saúde da personagem está abaixo do limiar",
        "enabled": True,
        "has_threshold": True,
        "threshold": 40,
        "threshold_unit": "%",
        "color": "#D90429",
        "secondary_color": "#3A0008",
        "style": "breathing",
        "speed": 6,
        "brightness": 95,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "vehicle_damage_hit",
        "name": "Dano no Veículo / Nave (Impacto)",
        "icon": "💥",
        "description": "Dispara quando o casco ou escudos da nave/veículo sofrem impacto",
        "enabled": True,
        "has_threshold": False,
        "threshold": 0,
        "threshold_unit": "",
        "color": "#FF3B00",
        "secondary_color": "#7A0000",
        "style": "damage_vignette",
        "speed": 8,
        "brightness": 100,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "vehicle_low_hull",
        "name": "Casco do Veículo Danificado",
        "icon": "🛠️",
        "description": "Ativo quando a integridade do casco da nave/veículo está baixa",
        "enabled": True,
        "has_threshold": True,
        "threshold": 55,
        "threshold_unit": "%",
        "color": "#FF5500",
        "secondary_color": "#330800",
        "style": "strobe",
        "speed": 5,
        "brightness": 90,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "missile_warning",
        "name": "Alerta de Míssil (Inimigo Travado)",
        "icon": "🚀",
        "description": "Ativo APENAS quando há míssil travado ou a aproximar-se (ignora modo NAV / Quantum)",
        "enabled": True,
        "has_threshold": False,
        "threshold": 0,
        "threshold_unit": "",
        "color": "#FF0033",
        "secondary_color": "#0044FF",
        "style": "police_emergency",
        "speed": 8,
        "brightness": 100,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "low_shields",
        "name": "Escudos Baixos / Caídos",
        "icon": "🛡️",
        "description": "Ativo quando os escudos da nave caem abaixo do limiar",
        "enabled": True,
        "has_threshold": True,
        "threshold": 25,
        "threshold_unit": "%",
        "color": "#7C3AED",
        "secondary_color": "#1E1B4B",
        "style": "breathing",
        "speed": 6,
        "brightness": 90,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "low_oxygen",
        "name": "Oxigénio Baixo",
        "icon": "🫁",
        "description": "Ativo quando o nível de oxigénio do fato está crítico",
        "enabled": True,
        "has_threshold": True,
        "threshold": 35,
        "threshold_unit": "%",
        "color": "#38BDF8",
        "secondary_color": "#FFFFFF",
        "style": "strobe",
        "speed": 6,
        "brightness": 95,
        "targets": {"razer": True, "ambilight": True, "x56": False},
    },
    {
        "id": "hazard_env",
        "name": "Radiação / Temperatura Extrema",
        "icon": "☢️",
        "description": "Ativo sob radiação elevada ou temperaturas extremas (±85°C)",
        "enabled": True,
        "has_threshold": True,
        "threshold": 5,
        "threshold_unit": " REM",
        "color": "#39FF14",
        "secondary_color": "#0A3300",
        "style": "wave",
        "speed": 6,
        "brightness": 90,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "low_fuel",
        "name": "Combustível Baixo",
        "icon": "⛽",
        "description": "Ativo quando o combustível de hidrogénio está abaixo do limiar",
        "enabled": True,
        "has_threshold": True,
        "threshold": 20,
        "threshold_unit": "%",
        "color": "#F59E0B",
        "secondary_color": "#451A03",
        "style": "breathing",
        "speed": 5,
        "brightness": 85,
        "targets": {"razer": True, "ambilight": True, "x56": False},
    },
    {
        "id": "quantum_travel",
        "name": "Salto Quântico (Quantum Drive)",
        "icon": "🌌",
        "description": "Ativo durante o salto ou spool do motor quântico",
        "enabled": True,
        "has_threshold": False,
        "threshold": 0,
        "threshold_unit": "",
        "color": "#0077FF",
        "secondary_color": "#A5F3FC",
        "style": "quantum_stars",
        "speed": 7,
        "brightness": 95,
        "targets": {"razer": True, "ambilight": True, "x56": True},
    },
    {
        "id": "in_flight_idle",
        "name": "Em Voo Normal (Cockpit / Nave)",
        "icon": "🛸",
        "description": "Iluminação ambiente normal dentro da nave (com barra de casco/escudos no Razer)",
        "enabled": True,
        "has_threshold": False,
        "threshold": 0,
        "threshold_unit": "",
        "color": "#00D2FF",
        "secondary_color": "#003366",
        "style": "health_bar_fkeys",
        "speed": 4,
        "brightness": 80,
        "targets": {"razer": True, "ambilight": True, "x56": False},
    },
    {
        "id": "on_foot_idle",
        "name": "A Pé / FPS (Fora da Nave)",
        "icon": "🚶",
        "description": "Iluminação ambiente normal a pé (com barra de saúde/O2 no Razer)",
        "enabled": True,
        "has_threshold": False,
        "threshold": 0,
        "threshold_unit": "",
        "color": "#00E676",
        "secondary_color": "#003D22",
        "style": "health_bar_fkeys",
        "speed": 4,
        "brightness": 75,
        "targets": {"razer": True, "ambilight": True, "x56": False},
    },
]

# Mapeia estilos Razer/Ambilight para os efeitos nativos do X56RGBController
_STYLE_TO_X56_EFFECT = {
    "solid": "solid",
    "breathing": "breathing",
    "wave": "breathing",
    "damage_vignette": "missile_lock",
    "quantum_stars": "quantum_starlight",
    "radar_sweep": "radar_scan",
    "reactor_flame": "afterburner",
    "health_bar_fkeys": "solid",
    "strobe": "strobe",
    "police_emergency": "police_alert",
    "rainbow_nebula": "rainbow_nebula",
}


def merge_reactive_rules(saved_rules: Optional[list]) -> list[dict]:
    """Combina regras guardadas pelo utilizador com as predefinições de fábrica."""
    by_id = {}
    if isinstance(saved_rules, list):
        for r in saved_rules:
            if isinstance(r, dict) and r.get("id"):
                by_id[str(r["id"])] = r
    merged = []
    for base in DEFAULT_REACTIVE_RULES:
        entry = copy.deepcopy(base)
        ov = by_id.get(base["id"])
        if ov:
            for k in ("enabled", "threshold", "color", "secondary_color", "style", "speed", "brightness"):
                if k in ov:
                    entry[k] = ov[k]
            if isinstance(ov.get("targets"), dict):
                entry["targets"].update({
                    tk: bool(ov["targets"][tk])
                    for tk in ("razer", "ambilight", "x56")
                    if tk in ov["targets"]
                })
        entry["color"] = str(entry.get("color") or "#00D2FF").upper()
        entry["secondary_color"] = str(entry.get("secondary_color") or "#002244").upper()
        entry["speed"] = max(1, min(10, int(entry.get("speed", 5) or 5)))
        entry["brightness"] = max(0, min(100, int(entry.get("brightness", 85) if entry.get("brightness") is not None else 85)))
        merged.append(entry)
    return merged


class ReactiveLightingEngine:
    """
    Avalia o estado de telemetria gRPC do Star Citizen contra a lista priorizada de regras
    personalizáveis e sincroniza Razer Chroma + Philips Ambilight + Logitech X56 RGB!
    """

    def __init__(
        self,
        razer_ctrl,
        ambilight_ctrl,
        x56_rgb_ctrl=None,
        initial_config: Optional[dict] = None,
    ):
        self.razer = razer_ctrl
        self.ambilight = ambilight_ctrl
        self.x56_rgb = x56_rgb_ctrl

        cfg = initial_config or {}
        self.reactive_enabled: bool = bool(cfg.get("reactive_enabled", True))
        self.rules: list[dict] = merge_reactive_rules(cfg.get("rules"))

        self._lock = threading.Lock()
        self._active_rule_id: str = ""
        self._active_rule_name: str = "Modo Manual"
        self._manual_preview_until: float = 0.0
        self.on_state_change: Optional[Callable[[dict], None]] = None

    def _rule_matches(self, rule: dict, telem: dict) -> bool:
        if not rule.get("enabled", True):
            return False
        rid = rule["id"]
        thr = float(rule.get("threshold", 0) or 0)
        ship = telem.get("ship") or {}
        player = telem.get("player") or {}
        flight = telem.get("flight") or {}
        env = telem.get("environment") or {}
        warnings = set(str(w).lower() for w in (ship.get("warnings") or []))
        in_veh = bool(ship.get("in_vehicle", False))

        in_qt = bool(flight.get("quantum_active")) or float(flight.get("speed_ms", 0.0)) > 2000.0

        if rid == "player_damage_hit":
            if player.get("healing"):
                return False
            return bool(player.get("taking_player_damage") or player.get("bleeding"))
        if rid == "player_low_health":
            if player.get("healing"):
                return False
            return float(player.get("health_pct", 100.0)) <= thr
        if rid == "vehicle_damage_hit":
            if ship.get("repairing"):
                return False
            return in_veh and bool(ship.get("taking_vehicle_damage"))
        if rid == "vehicle_low_hull":
            if ship.get("repairing"):
                return False
            return in_veh and (float(ship.get("hull_hp_pct", 100.0)) <= thr or "hull_damage" in warnings)
        if rid == "missile_warning":
            # Nunca dispara alerta de míssil durante Salto Quântico nem por master_warning de armas/escudos em NAV!
            if in_qt:
                return False
            return "missile_lock" in warnings
        if rid == "low_shields":
            # Em modo NAV / Salto Quântico os escudos desligam intencionalmente — não sobrepor Quantum!
            if in_qt:
                return False
            return in_veh and (float(ship.get("shield_pct", 100.0)) <= thr or "shield_down" in warnings)
        if rid == "low_oxygen":
            return float(player.get("oxygen_pct", 100.0)) <= thr
        if rid == "hazard_env":
            rad = float(env.get("radiation_level", 0.0))
            temp = float(env.get("external_temp_c", 21.0))
            if in_qt:
                # No espaço / Quantum a temperatura externa é extrema (-270°C) — só interromper Quantum por radiação real!
                return rad >= max(0.5, thr)
            return (rad >= max(0.5, thr)) or (temp >= 85.0) or (temp <= -85.0)
        if rid == "low_fuel":
            return in_veh and (float(ship.get("fuel_pct", 100.0)) <= thr or "low_fuel" in warnings)
        if rid == "quantum_travel":
            return in_qt
        if rid == "in_flight_idle":
            return in_veh
        if rid == "on_foot_idle":
            return not in_veh
        return False

    def evaluate_telemetry(self, telem: dict) -> Optional[dict]:
        """Avalia telemetria ao vivo ou simulada e aplica a regra vencedora aos dispositivos alvo."""
        with self._lock:
            if not self.reactive_enabled:
                return None
            if time.time() < self._manual_preview_until:
                return None
            if not (telem.get("connected") or telem.get("simulated")):
                return None
            rules_snap = copy.deepcopy(self.rules)

        ship = telem.get("ship") or {}
        player = telem.get("player") or {}
        in_veh = bool(ship.get("in_vehicle", False))
        bars = {
            "primary_pct": float(ship.get("hull_hp_pct", 100.0)) if in_veh else float(player.get("health_pct", 100.0)),
            "secondary_pct": float(ship.get("shield_pct", 100.0)) if in_veh else float(player.get("oxygen_pct", 100.0)),
        }

        matched = None
        for rule in rules_snap:
            if self._rule_matches(rule, telem):
                matched = rule
                break

        if not matched:
            return None

        self._apply_rule_to_devices(matched, bars)
        with self._lock:
            changed = (matched["id"] != self._active_rule_id)
            self._active_rule_id = matched["id"]
            self._active_rule_name = f"{matched.get('icon', '')} {matched['name']}".strip()
        if changed and self.on_state_change:
            try:
                self.on_state_change(self.get_status())
            except Exception:
                pass
        return matched

    def _apply_rule_to_devices(self, rule: dict, bars: Optional[dict] = None, is_test: bool = False):
        targets = rule.get("targets") or {}
        style = str(rule.get("style") or "solid")
        col = str(rule.get("color") or "#00D2FF").upper()
        sec = str(rule.get("secondary_color") or "#001133").upper()
        br = int(rule.get("brightness", 85))
        spd = int(rule.get("speed", 5))
        label = f"{rule.get('icon', '')} {rule.get('name', rule.get('id', ''))}".strip()

        if targets.get("razer", True) and self.razer is not None:
            self.razer.apply_reactive_effect(
                style=style, color=col, secondary_color=sec,
                brightness=br, speed=spd, rule_label=label, telemetry_bars=bars,
            )
        if targets.get("ambilight", True) and self.ambilight is not None:
            self.ambilight.apply_reactive_effect(
                style=style, color=col, secondary_color=sec,
                brightness=br, speed=spd, rule_label=label, telemetry_bars=bars,
            )
        if targets.get("x56", False) and self.x56_rgb is not None:
            x56_eff = _STYLE_TO_X56_EFFECT.get(style, "solid")
            dur = 3500 if is_test else 3000
            self.x56_rgb.trigger_temporary_color(
                col, dur, brightness=br, effect=x56_eff, speed=spd
            )

    def hold_manual_preview(self, duration_sec: float = 5.0, label: str = "Manual (Preview)"):
        """Mantém um teste manual por alguns segundos sem que a telemetria idle o sobreponha de imediato."""
        with self._lock:
            self._manual_preview_until = time.time() + max(1.0, float(duration_sec))
            self._active_rule_id = ""
            self._active_rule_name = label

    def preview_rule(self, rule_id: str, duration_sec: float = 4.0) -> Optional[dict]:
        """Dispara uma pré-visualização imediata de uma regra específica em todos os dispositivos selecionados."""
        with self._lock:
            target = next((copy.deepcopy(r) for r in self.rules if r["id"] == rule_id), None)
            if not target:
                return None
            self._manual_preview_until = time.time() + max(1.0, float(duration_sec))
            self._active_rule_id = target["id"]
            self._active_rule_name = f"▶ Teste: {target.get('icon', '')} {target['name']}".strip()
        self._apply_rule_to_devices(target, {"primary_pct": 65.0, "secondary_pct": 45.0}, is_test=True)
        if self.on_state_change:
            try:
                self.on_state_change(self.get_status())
            except Exception:
                pass
        return target

    def update_config(self, reactive_enabled: Optional[bool] = None, rules: Optional[list] = None):
        with self._lock:
            if reactive_enabled is not None:
                self.reactive_enabled = bool(reactive_enabled)
            if isinstance(rules, list):
                self.rules = merge_reactive_rules(rules)
        if self.on_state_change:
            try:
                self.on_state_change(self.get_status())
            except Exception:
                pass

    def reset_rules_to_default(self):
        with self._lock:
            self.rules = copy.deepcopy(DEFAULT_REACTIVE_RULES)
        if self.on_state_change:
            try:
                self.on_state_change(self.get_status())
            except Exception:
                pass

    def export_config(self) -> dict:
        with self._lock:
            return {
                "reactive_enabled": self.reactive_enabled,
                "rules": copy.deepcopy(self.rules),
            }

    def get_status(self) -> dict:
        with self._lock:
            return {
                "reactive_enabled": self.reactive_enabled,
                "active_rule_id": self._active_rule_id,
                "active_rule_name": self._active_rule_name,
                "rules": copy.deepcopy(self.rules),
            }
