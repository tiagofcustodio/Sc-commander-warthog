"""
Switch Engine - Logic & State Transition Engine (v6.0)
Processa todas as transições físicas dos interruptores do Warthog e Logitech G X56:
- Clique contínuo (Hold) automático por defeito quando não existe ação de pressão longa
- Suporte a modificadores L/R independentes (LALT/RALT, LCTRL/RCTRL, LSHIFT/RSHIFT)
- Qualquer tecla/botão pode mudar de Modo (incluindo M1/M2/S1 100% mapeáveis livremente)
- Modo Único opcional (teclas iguais para tudo, sem troca acidental de modos)
- Motor de Macros com Loop (uma vez, N repetições, toggle ON/OFF, enquanto premido) + Paragem de Emergência
- RGB temporário no Logitech X56 por ação ou macro (temporizado ou enquanto premido)
- Feedback claro de modo Simulação / Bloqueio Fora do Star Citizen
"""

import time
import threading
from typing import Callable, Optional
from warthog_constants import (
    DEFAULT_SC_MAPPINGS,
    STICK_BUTTONS,
    THROTTLE_BUTTONS,
    X56_STICK_BUTTONS,
    X56_THROTTLE_BUTTONS,
)
from input_sender import (
    send_key_pulse,
    send_key_state,
    normalize_modifiers,
    release_all_held_inputs,
)
from warthog_leds import WarthogLEDController

# Mínimo de 35ms para cliques contínuos rápidos (ex.: switches com mola SW 1-6 / TGL 1-4 no X56)
MIN_CONTINUOUS_HOLD_SEC = 0.035


def _format_combo(key: str, modifiers: list[str]) -> str:
    norm_mods = normalize_modifiers(modifiers)
    mod_str = "+".join(norm_mods) + "+" if norm_mods else ""
    return f"{mod_str}{key}" if key else ""


def _tag_guard_reason(combo: str, injected: bool, reason: str) -> str:
    if injected:
        return combo
    if reason == "simulate":
        return f"{combo} [SIMULADO]"
    if reason == "outside_sc":
        return f"{combo} [FORA SC]"
    return combo


class SwitchEngine:
    """Motor de transição, clique contínuo, camada Shift, Macros c/ Loop, RGB temporário e Ação Dupla."""

    def __init__(
        self,
        mappings: dict,
        default_hold_ms: int = 60,
        led_controller: Optional[WarthogLEDController] = None,
        macros: Optional[dict] = None,
        x56_rgb=None,
        single_mode_enabled: bool = True,
    ):
        self.mappings = mappings
        self.default_hold_ms = default_hold_ms
        self.led_controller = led_controller or WarthogLEDController()
        self.x56_rgb = x56_rgb
        self.macros: dict = macros or {}
        self.single_mode_enabled: bool = bool(single_mode_enabled)

        # Dual-Action (Tap Curto vs Pressão Longa)
        self._hold_timers: dict[str, threading.Timer] = {}
        self._hold_fired: dict[str, bool] = {}
        self._hold_lock = threading.Lock()

        # Clique Contínuo (Hold ativo por botão + temporizadores de release canceláveis)
        self._active_holds: dict[str, dict] = {}
        self._release_timers: dict[str, threading.Timer] = {}
        self._active_holds_lock = threading.Lock()
        self._shift_consumed_buttons: set[int] = set()

        # Macros em Loop
        self._active_loops: dict[str, dict] = {}
        self._loops_lock = threading.RLock()

        # Callbacks
        self.on_action_triggered: Optional[Callable[[str, str, str], None]] = None
        self.on_shift_change: Optional[Callable[[bool], None]] = None
        self.on_afterburner_change: Optional[Callable[[bool], None]] = None
        self.on_profile_cycle_requested: Optional[Callable[[], None]] = None
        self.on_profile_select_requested: Optional[Callable[[str], None]] = None
        self.on_loops_changed: Optional[Callable[[list[dict]], None]] = None

        # Estado da Camada Shift (Pinky Lever - Botão 4 no Warthog, Botão 6 no Logitech X56)
        self.active_kit = "warthog"
        self.shift_active = False

        # Pós-combustão por eixo desativada para evitar LSHIFT preso
        self.afterburner_enabled = False
        self.afterburner_active = False
        self.afterburner_threshold = 5500

        # Anti-duplo disparo para quando as duas manetes Warthog (Botões 29 e 30) saem/entram no Cutoff unidas
        self._last_cutoff_event_time = 0.0
        self._last_cutoff_state: Optional[bool] = None

        # Estados dos Sistemas de Voo para os 5 LEDs físicos da Manete Warthog
        self.flight_state = {
            "nav_mode": False,       # LED 1 (EAC / Master Mode)
            "gear_down": False,      # LED 2 (RDR ALTM - Trem de Aterragem)
            "vtol_on": False,        # LED 3 (Flaps Down - VTOL)
            "lights_on": False,      # LED 4 (Pinky FWD - Faróis)
            "quantum_spool": False,  # LED 5 (Boat FWD - Quantum)
        }

        # Rastreio de estados dos 7 interruptores de 3-posições do Warthog
        self._3way_states = {
            "speedbrake": None,
            "boat": None,
            "pinky": None,
            "eng_l": None,
            "eng_r": None,
            "flaps": None,
            "ap_mode": None,
        }

    def set_single_mode(self, enabled: bool):
        self.single_mode_enabled = bool(enabled)
        self.cancel_all_hold_timers()
        if self.single_mode_enabled and self.shift_active:
            self.shift_active = False
            if self.on_shift_change:
                self.on_shift_change(False)

    def cancel_all_hold_timers(self):
        """Cancela temporizadores pendentes de Pressão Longa e de libertação de Clique Contínuo."""
        with self._hold_lock:
            for t in self._hold_timers.values():
                try:
                    t.cancel()
                except Exception:
                    pass
            self._hold_timers.clear()
            self._hold_fired.clear()
        with self._active_holds_lock:
            for rt in self._release_timers.values():
                try:
                    rt.cancel()
                except Exception:
                    pass
            self._release_timers.clear()
        self._shift_consumed_buttons.clear()

    def update_mappings(self, new_mappings: dict, hold_ms: int, afterburner_enabled: bool = False):
        self.release_all_active_holds()
        self.mappings = new_mappings
        self.default_hold_ms = hold_ms
        if self.shift_active:
            self.shift_active = False
            if self.on_shift_change:
                self.on_shift_change(False)
        if self.afterburner_active:
            self.afterburner_active = False
            send_key_state("LSHIFT", False)
            if self.on_afterburner_change:
                self.on_afterburner_change(False)
        self.afterburner_enabled = False

    def release_all_active_holds(self):
        """Liberta todos os botões em clique contínuo, cancela timers pendentes e limpa cores temporárias hold."""
        self.cancel_all_hold_timers()
        with self._active_holds_lock:
            items = list(self._active_holds.values())
            self._active_holds.clear()
        for h in items:
            try:
                send_key_state(h["key"], False, h["modifiers"])
            except Exception:
                pass
            if h.get("rgb_hold") and self.x56_rgb:
                self.x56_rgb.set_action_hold_color(h["action_id"], None)
        release_all_held_inputs()

    def _trigger_temp_rgb(
        self,
        hex_color: str,
        duration_ms: int = 1200,
        effect: str = "solid",
        rgb_mode: str = "timed",
        action_id: str = "",
    ):
        if not self.x56_rgb:
            return
        col = str(hex_color or "").strip()
        ef = str(effect or "solid").strip().lower()
        if not col and ef == "solid":
            return
        mode = str(rgb_mode or "timed").strip().lower()
        if mode == "toggle" and action_id:
            self.x56_rgb.toggle_action_color(action_id, col or "#00D2FF", effect=ef)
            return
        dur = max(250, int(duration_ms or 1200))
        self.x56_rgb.trigger_temporary_color(col or "#00D2FF", dur, effect=ef)

    def _trigger_mapping_rgb(self, action_id: str, mapping: dict, is_continuous_hold: bool = False) -> bool:
        """
        Ativa o efeito RGB configurado na ação (Fixo, Respirar Vermelho, Quantum Azul Estrelado, etc.)
        em modo Temporizado, Enquanto Premido ou Toggle ON/OFF.
        Retorna True se ativou modo 'while_held' (para libertar quando soltar o botão).
        """
        if not self.x56_rgb or not mapping:
            return False
        col = str(mapping.get("rgb_color", "") or "").strip()
        ef = str(mapping.get("rgb_effect", "solid") or "solid").strip().lower()
        if not col and ef == "solid":
            return False
        try:
            dur = int(mapping.get("rgb_duration_ms", 1200) if mapping.get("rgb_duration_ms") is not None else 1200)
        except (TypeError, ValueError):
            dur = 1200
        mode = str(mapping.get("rgb_mode", "") or "").strip().lower()
        if mode not in ("timed", "while_held", "toggle"):
            mode = "while_held" if dur == 0 else "timed"

        if mode == "toggle":
            self.x56_rgb.toggle_action_color(action_id, col or "#00D2FF", effect=ef)
            return False
        if mode == "while_held" and is_continuous_hold:
            self.x56_rgb.set_action_hold_color(action_id, col or "#00D2FF", effect=ef)
            return True
        self.x56_rgb.trigger_temporary_color(col or "#00D2FF", max(250, dur or 1500), effect=ef)
        return False

    def _execute_mode_action(self, action_id: str, mode_action: str, desc: str) -> bool:
        """Executa troca ou ciclo de Modo a partir de QUALQUER botão configurado com mode_action."""
        ma = str(mode_action or "").strip()
        if not ma:
            return False
        if self.single_mode_enabled:
            if self.on_action_triggered:
                self.on_action_triggered(
                    action_id,
                    "🔒 MODO ÚNICO",
                    f"{desc} (desativa Modo Único para alternar modos)",
                )
            return True

        if ma == "cycle":
            if self.on_profile_cycle_requested:
                self.on_profile_cycle_requested()
            return True

        if self.on_profile_select_requested:
            self.on_profile_select_requested(ma)
        return True

    def handle_axis_event(self, device: str, axis_name: str, value: int):
        """Desativado: Não injeta LSHIFT no eixo Z para evitar conflitos."""
        if self.afterburner_active:
            self.afterburner_active = False
            send_key_state("LSHIFT", False)
            if self.on_afterburner_change:
                self.on_afterburner_change(False)
        return

    def handle_hat_event(self, device: str, direction: str):
        """Processa movimentos dos POV Hats usando os mapeamentos editáveis."""
        if direction == "CENTER":
            return

        if device == "stick":
            hat_map = {
                "UP": ("TRIM_HAT_UP", "F6", "Capacitor: Energia Máxima aos Propulsores (F6)"),
                "RIGHT": ("TRIM_HAT_RIGHT", "F7", "Capacitor: Energia Máxima aos Escudos (F7)"),
                "LEFT": ("TRIM_HAT_LEFT", "F5", "Capacitor: Energia Máxima às Armas (F5)"),
                "DOWN": ("TRIM_HAT_DOWN", "F8", "Capacitor: Equilibrar Energia (F8)"),
            }
            if direction in hat_map:
                act_id, default_key, default_desc = hat_map[direction]
                if act_id in self.mappings:
                    self._dispatch_action(act_id, default_desc)
                else:
                    inj, reason = send_key_pulse(default_key, [], self.default_hold_ms)
                    if self.on_action_triggered:
                        self.on_action_triggered(act_id, _tag_guard_reason(default_key, inj, reason), default_desc)

        elif device == "throttle":
            coolie_desc = {
                "UP": ("COOLIE_UP", "Strafe Up", "Propulsor Vertical: Subir"),
                "DOWN": ("COOLIE_DOWN", "Strafe Down", "Propulsor Vertical: Descer"),
                "LEFT": ("COOLIE_LEFT", "Yaw Left", "Guiada: Esquerda"),
                "RIGHT": ("COOLIE_RIGHT", "Yaw Right", "Guiada: Direita"),
            }
            if direction in coolie_desc:
                act_id, key_lbl, desc = coolie_desc[direction]
                m = self.mappings.get(act_id) or {}
                if (m.get("key") or "").strip() or (m.get("macro_id") or "").strip() or (m.get("mode_action") or "").strip():
                    self._dispatch_action(act_id, desc)
                elif self.on_action_triggered:
                    self.on_action_triggered(act_id, key_lbl, desc)

    def set_active_kit(self, kit_id: str):
        if kit_id:
            self.active_kit = kit_id

    def handle_button_event(self, device: str, button: int, is_down: bool):
        """Processa todos os botões do Manche (1 a 32) e da Manete (1 a 40)."""

        # ======================================================================
        # 1. MANCHE (STICK)
        # ======================================================================
        if device == "stick":
            pinky_btn = 6 if self.active_kit == "saitek_x56" else 4
            if button == pinky_btn:
                pinky_act_id = "X56_STK_6" if self.active_kit == "saitek_x56" else "STICK_BTN_4"
                pm = self.mappings.get(pinky_act_id) or {}
                pinky_has_custom_action = bool(
                    str(pm.get("key", "")).strip()
                    or str(pm.get("macro_id", "")).strip()
                    or str(pm.get("mode_action", "")).strip()
                    or str(pm.get("long_key", "")).strip()
                    or str(pm.get("long_macro_id", "")).strip()
                    or str(pm.get("rgb_color", "")).strip()
                    or (str(pm.get("rgb_effect", "solid") or "solid").strip().lower() not in ("", "solid"))
                )
                # Só ativa Camada Shift se o Pinky Lever NÃO tiver ação mapeada E não estiver em Modo Único!
                if (not pinky_has_custom_action) and (not self.single_mode_enabled):
                    self.shift_active = is_down
                    if self.on_shift_change:
                        self.on_shift_change(is_down)
                    if is_down and self.on_action_triggered:
                        lbl = "X56 PINKY (HOLD)" if self.active_kit == "saitek_x56" else "S4 PINKY (HOLD)"
                        self.on_action_triggered("SHIFT_MODIFIER_ON", lbl, "Camada Shift Ativada")
                    return
                if self.shift_active:
                    self.shift_active = False
                    if self.on_shift_change:
                        self.on_shift_change(False)

            # Se o botão foi premido na Camada Shift, consome também a libertação para não disparar ação normal!
            if (not is_down) and (button in self._shift_consumed_buttons):
                self._shift_consumed_buttons.discard(button)
                return

            if self.shift_active and is_down:
                if button == 3:
                    self._shift_consumed_buttons.add(button)
                    if not self.single_mode_enabled and self.on_profile_cycle_requested:
                        self.on_profile_cycle_requested()
                    elif self.single_mode_enabled and self.on_action_triggered:
                        self.on_action_triggered("SHIFT_CYCLE_MODE", "🔒 MODO ÚNICO", "Troca de modos bloqueada pelo Modo Único")
                    return

                shift_combos = {
                    2: ("S2_SHIFT", "J", ["LALT"], "Ejetar Carga / Jettison Cargo (LAlt+J)"),
                    5: ("S1_SHIFT", "K", [], "Alternar Modo VTOL (K)"),
                    7: ("TMS_UP_SHIFT", "8", [], "Sub-Target: Próximo Sub-componente (8)"),
                    8: ("TMS_RIGHT_SHIFT", "6", [], "Selecionar Próximo Aliado (6)"),
                    9: ("TMS_DOWN_SHIFT", "8", ["LALT"], "Reset Sub-componente (LAlt+8)"),
                    11: ("DMS_UP_SHIFT", "NUM8", [], "Reforçar Escudo Frontal (Num 8)"),
                    12: ("DMS_RIGHT_SHIFT", "NUM6", [], "Reforçar Escudo Direito (Num 6)"),
                    13: ("DMS_DOWN_SHIFT", "NUM2", [], "Reforçar Escudo Traseiro (Num 2)"),
                    14: ("DMS_LEFT_SHIFT", "NUM4", [], "Reforçar Escudo Esquerdo (Num 4)"),
                    16: ("CMS_RIGHT_SHIFT", "G", [], "Aumentar Mísseis Armados (G)"),
                    18: ("CMS_LEFT_SHIFT", "G", ["LALT"], "Reset Mísseis Armados (LAlt+G)"),
                }
                if button in shift_combos:
                    self._shift_consumed_buttons.add(button)
                    act_id, default_key, default_mods, default_desc = shift_combos[button]
                    if act_id in self.mappings:
                        self._dispatch_action(act_id, f"[SHIFT] {default_desc}")
                    else:
                        inj, reason = send_key_pulse(default_key, default_mods, self.default_hold_ms)
                        if self.on_action_triggered:
                            combo = _format_combo(default_key, default_mods)
                            self.on_action_triggered(act_id, _tag_guard_reason(combo, inj, reason), f"[SHIFT] {default_desc}")
                    return

            if self.active_kit == "saitek_x56":
                info = X56_STICK_BUTTONS.get(button, {"name": f"X56 BTN {button}", "desc": f"Botão Stick {button}"})
                act_id = f"X56_STK_{button}"
                self._handle_dual_action(
                    f"x56_stk_{button}",
                    is_down,
                    act_id,
                    info["desc"],
                    fallback_name=info["name"],
                    allow_continuous_hold=True,
                )
                return

            if button in STICK_BUTTONS:
                info = STICK_BUTTONS[button]
                act_id = f"STICK_BTN_{button}"
                self._handle_dual_action(
                    f"stick_{button}",
                    is_down,
                    act_id,
                    info["desc"],
                    fallback_name=info["name"],
                    allow_continuous_hold=True,
                )
            return

        # ======================================================================
        # 2. MANETE DUPLA (THROTTLE)
        # ======================================================================
        if device != "throttle":
            return

        if self.active_kit == "saitek_x56":
            self._handle_x56_throttle_button(button, is_down)
            return

        # --- A. DETENTORES FÍSICOS IDLE CUTOFF (Apenas Thrustmaster Warthog: Botões 29 e 30) ---
        if button in (29, 30) and self.active_kit == "warthog":
            now = time.time()
            if (now - self._last_cutoff_event_time < 0.35) and (self._last_cutoff_state == is_down):
                return
            self._last_cutoff_event_time = now
            self._last_cutoff_state = is_down

            if button == 30:
                if is_down:
                    self._dispatch_action("IDLE_L_OFF", "Manete Esq. em CUTOFF (Motores OFF)")
                else:
                    self._dispatch_toggle_off("IDLE_L_IDLE", "IDLE_L_OFF", "Manete Esq. em IDLE (Arranque Propulsores)")
            else:
                if is_down:
                    self._dispatch_action("IDLE_R_OFF", "Manete Dir. em CUTOFF (Motores OFF)")
                else:
                    self._dispatch_toggle_off("IDLE_R_IDLE", "IDLE_R_OFF", "Manete Dir. em IDLE (Arranque Propulsores)")
            return

        # --- B. INTERRUPTORES DE 2 POSIÇÕES DA BASE (2-WAY TOGGLES) ---
        if button == 16:
            if is_down:
                self._dispatch_action("FUEL_L_ON", "Fuel Left NORM (Propulsores ON)")
            else:
                self._dispatch_toggle_off("FUEL_L_OFF", "FUEL_L_ON", "Fuel Left OVERRIDE (OFF)")

        elif button == 17:
            if is_down:
                self._dispatch_action("FUEL_R_ON", "Fuel Right NORM (Armas ON)")
            else:
                self._dispatch_toggle_off("FUEL_R_OFF", "FUEL_R_ON", "Fuel Right OVERRIDE (OFF)")

        elif button == 20:
            if is_down:
                self._dispatch_action("APU_ON", "APU Switch START (Flight Ready)")
            else:
                self._dispatch_toggle_off("APU_OFF", "APU_ON", "APU Switch OFF (Power Off)")

        elif button == 24:
            self.flight_state["nav_mode"] = is_down
            self._update_leds()
            if is_down:
                self._dispatch_action("EAC_ON", "EAC ARM [LED 1 ON]")
            else:
                self._dispatch_toggle_off("EAC_OFF", "EAC_ON", "EAC OFF [LED 1 OFF]")

        elif button == 25:
            self.flight_state["gear_down"] = not is_down
            self._update_leds()
            if is_down:
                self._dispatch_action("RDR_ALTM_ON", "RDR ALTM NRM (Recolher Trem)")
            else:
                self._dispatch_toggle_off("RDR_ALTM_OFF", "RDR_ALTM_ON", "RDR ALTM DIS (Baixar Trem) [LED 2 ON]")

        elif button == 21:
            self._handle_dual_action("throttle_21", is_down, "LDGHORN_PRESS", "Chamar Torre ATC / Pedir Aterragem (LAlt+N)", allow_continuous_hold=True)

        elif button == 26:
            self._handle_dual_action("throttle_26", is_down, "AP_ENGAGE_PRESS", "Autopilot Engage: Chamar ATC / Aterragem (LAlt+N)", allow_continuous_hold=True)

        # --- C. INTERRUPTORES DE 3 POSIÇÕES (3-WAY TOGGLES COM CENTRO SINTETIZADO) ---
        elif button in (22, 23):
            self.flight_state["vtol_on"] = (button == 23 and is_down)
            self._update_leds()
            self._handle_3way(
                "flaps", button, is_down, btn_a=22, btn_b=23,
                act_a="FLAPS_UP", act_b="FLAPS_DN", act_mid="FLAPS_MID",
                name_a="Flaps UP (Cruise)", name_b="Flaps DN (VTOL) [LED 3 ON]", name_mid="Flaps MVR (Voo Normal)",
            )

        elif button in (13, 14):
            self.flight_state["lights_on"] = (button == 13 and is_down)
            self._update_leds()
            self._handle_3way(
                "pinky", button, is_down, btn_a=13, btn_b=14,
                act_a="PINKY_FWD", act_b="PINKY_AFT", act_mid="PINKY_MID",
                name_a="Pinky FWD (Faróis ON) [LED 4 ON]", name_b="Pinky AFT (Luzes Cabine)", name_mid="Pinky MID (Faróis OFF)",
            )

        elif button in (9, 10):
            self.flight_state["quantum_spool"] = (button == 9 and is_down)
            self._update_leds()
            self._handle_3way(
                "boat", button, is_down, btn_a=9, btn_b=10,
                act_a="BOAT_FWD", act_b="BOAT_AFT", act_mid="BOAT_MID",
                name_a="Boat FWD (Quantum Mode) [LED 5 ON]", name_b="Boat AFT (SCM / Armas)", name_mid="Boat MID (Neutro)",
            )

        elif button in (7, 8):
            if button == 8:
                # Speedbrake AFT (mola): suporta clique contínuo com modificadores e RGB temporário
                self._handle_dual_action(
                    "throttle_spdbrk_8",
                    is_down,
                    "SPDBRK_AFT",
                    "Space Brake Ativo (Travão Espacial)",
                    fallback_name="SPDBRK AFT",
                    allow_continuous_hold=True,
                )
            else:
                self._handle_3way(
                    "speedbrake", button, is_down, btn_a=7, btn_b=8,
                    act_a="SPDBRK_FWD", act_b="SPDBRK_AFT", act_mid="SPDBRK_MID",
                    name_a="Speedbrake FWD (Cruise Control)", name_b="Speedbrake AFT (Space Brake)", name_mid="Speedbrake Neutro",
                )

        elif button in (31, 18):
            self._handle_3way(
                "eng_l", button, is_down, btn_a=31, btn_b=18,
                act_a="ENG_L_IGN", act_b="ENG_L_MOTOR", act_mid="ENG_L_NORM",
                name_a="Eng L IGN (Limpar Visor LAlt+X)", name_b="Eng L MOTOR (Motores OFF)", name_mid="Eng L NORM (Motores ON)",
            )

        elif button in (32, 19):
            self._handle_3way(
                "eng_r", button, is_down, btn_a=32, btn_b=19,
                act_a="ENG_R_IGN", act_b="ENG_R_MOTOR", act_mid="ENG_R_NORM",
                name_a="Eng R IGN (Armas)", name_b="Eng R MOTOR (Armas OFF)", name_mid="Eng R NORM (Armas ON)",
            )

        elif button in (27, 28):
            self._handle_3way(
                "ap_mode", button, is_down, btn_a=27, btn_b=28,
                act_a="AP_PATH", act_b="AP_ALT", act_mid="AP_MID",
                name_a="AP PATH (Abrir Portas)", name_b="AP ALT (Trancar Portas)", name_mid="AP ALT/HDG (Fechar Portas)",
            )

        # --- D. BOTÕES MOMENTÂNEOS DAS PEGAS DA MANETE (1..6, 11, 12, 15) ---
        else:
            momentary_map = {
                1: "SLEW_PUSH_PRESS",
                2: "MIC_PUSH_PRESS",
                3: "MIC_UP_PRESS",
                4: "MIC_RIGHT_PRESS",
                5: "MIC_DOWN_PRESS",
                6: "MIC_LEFT_PRESS",
                11: "CHINA_FWD_PRESS",
                12: "CHINA_AFT_PRESS",
                15: "LTB_PRESS",
            }
            if button in momentary_map:
                info = THROTTLE_BUTTONS.get(button, {})
                self._handle_dual_action(
                    f"throttle_{button}",
                    is_down,
                    momentary_map[button],
                    info.get("desc", f"Botão {button}"),
                    fallback_name=info.get("name", f"BTN {button}"),
                    allow_continuous_hold=True,
                )
            elif is_down and button in THROTTLE_BUTTONS and self.on_action_triggered:
                info = THROTTLE_BUTTONS[button]
                self.on_action_triggered(f"THROTTLE_BTN_{button}", info["name"], info["desc"])

    def _handle_x56_throttle_button(self, button: int, is_down: bool):
        """
        Processamento dedicado para Logitech G / Saitek X56 Rhino Throttle (Botões 1..36):
        - MODE M1/M2/S1 (BTN 34/35/36) são 100% mapeáveis a qualquer tecla, macro ou modo!
        - Seletor MODE e SLD (BTN 33) são físicos latching -> usam pulso por defeito em auto (nunca prendem tecla!).
        - Todos os restantes botões momentâneos/mola (1..32) suportam clique contínuo (Hold) por defeito
          quando não existe ação de pressão longa, mais Macros com Loop e RGB temporário.
        """
        act_id = f"X56_THR_{button}"
        info = X56_THROTTLE_BUTTONS.get(button, {"name": f"X56 THR {button}", "desc": f"Botão Manete {button}"})
        m = self.mappings.get(act_id) or {}
        key = str(m.get("key", "")).strip()
        macro_id = str(m.get("macro_id", "")).strip()
        mode_action = str(m.get("mode_action", "")).strip()
        desc = m.get("desc") or info["desc"]

        # Seletor Rotativo MODE do X56 (BTN 34 = M1, BTN 35 = M2, BTN 36 = S1):
        # Fica continuamente fechado enquanto selecionado — dispara apenas na entrada (is_down=True)!
        if button in (34, 35, 36):
            if not is_down:
                return
            if mode_action:
                self._execute_mode_action(act_id, mode_action, desc)
                self._trigger_mapping_rgb(act_id, m, is_continuous_hold=False)
                return
            if key or macro_id:
                self._dispatch_action(act_id, desc)
                return
            # Sem mapeamento personalizado: se Modo Único estiver OFF, usa M1/M2/S1 como seletor rápido padrão
            if self.single_mode_enabled:
                if self.on_action_triggered:
                    self.on_action_triggered(
                        act_id,
                        f"{info['name']} (Livre)",
                        f"{desc} — Modo Único ativo (edita para atribuir uma tecla/macro)",
                    )
                return
            mode_profile_map = {34: ("combat", "MODE M1"), 35: ("mining", "MODE M2"), 36: ("cargo", "MODE S1")}
            target_prof, mode_lbl = mode_profile_map[button]
            if self.on_profile_select_requested:
                self.on_profile_select_requested(target_prof)
            if self.on_action_triggered:
                self.on_action_triggered(act_id, mode_lbl, desc)
            return

        # Botão 33 (SLD) é slide latching -> pulso por defeito em "auto" (hold apenas se o utilizador forçar "hold")
        is_latching_hw = (button == 33)
        self._handle_dual_action(
            f"x56_thr_{button}",
            is_down,
            act_id,
            desc,
            fallback_name=info["name"],
            allow_continuous_hold=(not is_latching_hw),
        )

    def update_macros(self, macros: dict):
        self.macros = macros or {}

    def get_active_loops(self) -> list[dict]:
        with self._loops_lock:
            return [
                {
                    "macro_id": mid,
                    "name": st["name"],
                    "icon": st["icon"],
                    "loop_mode": st["loop_mode"],
                    "iteration": st["iteration"],
                    "total": st["total"],
                }
                for mid, st in self._active_loops.items()
            ]

    def _emit_loops_changed(self):
        cb = self.on_loops_changed
        if cb:
            try:
                cb(self.get_active_loops())
            except Exception:
                pass

    def stop_macro(self, macro_id: str, log_stop: bool = True) -> bool:
        with self._loops_lock:
            st = self._active_loops.pop(macro_id, None)
        if not st:
            return False
        st["stop_event"].set()
        if st.get("rgb_hold_id") and self.x56_rgb:
            self.x56_rgb.set_action_hold_color(st["rgb_hold_id"], None)
        self._emit_loops_changed()
        if log_stop and self.on_action_triggered:
            self.on_action_triggered(f"MACRO_STOP:{macro_id}", "⏹ LOOP PARADO", f"{st['icon']} {st['name']}")
        return True

    def stop_macro_by_hold_key(self, hold_key: str) -> int:
        to_stop = []
        with self._loops_lock:
            for mid, st in list(self._active_loops.items()):
                if st.get("hold_key") == hold_key:
                    to_stop.append(mid)
        for mid in to_stop:
            self.stop_macro(mid, log_stop=False)
        return len(to_stop)

    def stop_all_macros(self) -> int:
        with self._loops_lock:
            items = list(self._active_loops.items())
            self._active_loops.clear()
        for _, st in items:
            st["stop_event"].set()
            if st.get("rgb_hold_id") and self.x56_rgb:
                self.x56_rgb.set_action_hold_color(st["rgb_hold_id"], None)
        if items:
            self._emit_loops_changed()
            if self.on_action_triggered:
                self.on_action_triggered("MACRO_STOP_ALL", f"⏹ {len(items)} LOOP(S) PARADOS", "Todas as macros em loop foram interrompidas")
        return len(items)

    def run_macro(self, macro_id: str, trigger_label: str = "", hold_key: Optional[str] = None):
        """
        Executa uma macro multi-passo com suporte completo a Loops:
          - 'once':       executa 1 vez
          - 'count':      repete N vezes (loop_count)
          - 'toggle':     arranca loop infinito; voltar a premir pára imediatamente
          - 'while_held': repete enquanto o botão estiver premido (ou toggle se disparado manualmente na UI)
        """
        macro = self.macros.get(macro_id)
        if not macro:
            return
        steps = macro.get("steps", [])
        name = macro.get("name", macro_id)
        icon = macro.get("icon", "⚡")
        loop_mode = str(macro.get("loop_mode", "once") or "once").strip().lower()
        if loop_mode not in ("once", "count", "toggle", "while_held"):
            loop_mode = "once"
        try:
            loop_count = max(1, min(999, int(macro.get("loop_count", 2) or 2)))
        except (TypeError, ValueError):
            loop_count = 2
        try:
            loop_delay_ms = max(0, min(60000, int(macro.get("loop_delay_ms", 300) or 0)))
        except (TypeError, ValueError):
            loop_delay_ms = 300

        macro_rgb = str(macro.get("rgb_color", "") or "").strip()
        macro_rgb_eff = str(macro.get("rgb_effect", "solid") or "solid").strip().lower()
        try:
            macro_rgb_dur = int(macro.get("rgb_duration_ms", 1200))
        except (TypeError, ValueError):
            macro_rgb_dur = 1200

        # Toggle (ou while_held disparado por clique manual na UI): se já está a correr, pára!
        is_toggle_like = (loop_mode == "toggle") or (loop_mode == "while_held" and hold_key is None)
        with self._loops_lock:
            if macro_id in self._active_loops:
                if is_toggle_like:
                    self.stop_macro(macro_id, log_stop=True)
                    return
                # Cancela execução anterior antes de reiniciar
                prev = self._active_loops.pop(macro_id)
                prev["stop_event"].set()
                if prev.get("rgb_hold_id") and self.x56_rgb:
                    self.x56_rgb.set_action_hold_color(prev["rgb_hold_id"], None)

            stop_event = threading.Event()
            total_runs = 1 if loop_mode == "once" else (loop_count if loop_mode == "count" else None)
            has_macro_rgb = bool(macro_rgb or macro_rgb_eff != "solid")
            rgb_hold_id = f"macro_loop:{macro_id}" if (has_macro_rgb and (macro_rgb_dur == 0 or loop_mode in ("toggle", "while_held"))) else None

            state_rec = {
                "macro_id": macro_id,
                "name": name,
                "icon": icon,
                "loop_mode": loop_mode,
                "stop_event": stop_event,
                "hold_key": hold_key,
                "iteration": 1,
                "total": total_runs,
                "rgb_hold_id": rgb_hold_id,
            }
            if loop_mode != "once":
                self._active_loops[macro_id] = state_rec

        if rgb_hold_id and self.x56_rgb:
            self.x56_rgb.set_action_hold_color(rgb_hold_id, macro_rgb or "#00D2FF", effect=macro_rgb_eff)
        elif has_macro_rgb:
            self._trigger_temp_rgb(macro_rgb or "#00D2FF", macro_rgb_dur, effect=macro_rgb_eff)

        if loop_mode != "once":
            self._emit_loops_changed()

        if self.on_action_triggered:
            mode_badge = {
                "once": f"⚡ {len(steps)} passos",
                "count": f"🔁 {loop_count}x ({len(steps)} passos)",
                "toggle": f"🔁 LOOP ON ({len(steps)} passos)",
                "while_held": f"🔁 HOLD LOOP ({len(steps)} passos)",
            }.get(loop_mode, f"⚡ {len(steps)} passos")
            lbl = f"{icon} MACRO: {name}" + (f" ({trigger_label})" if trigger_label else "")
            self.on_action_triggered(f"MACRO:{macro_id}", mode_badge, lbl)

        def _exec_steps():
            iteration = 0
            try:
                while not stop_event.is_set():
                    iteration += 1
                    state_rec["iteration"] = iteration
                    for step in steps:
                        if stop_event.is_set():
                            break
                        s_key = str(step.get("key", "")).strip().upper()
                        s_mods = normalize_modifiers(step.get("modifiers", []))
                        try:
                            s_hold = max(20, int(step.get("hold_ms") or self.default_hold_ms))
                        except (TypeError, ValueError):
                            s_hold = self.default_hold_ms
                        try:
                            s_delay = max(0, int(step.get("delay_after_ms") or 0))
                        except (TypeError, ValueError):
                            s_delay = 0
                        if s_key:
                            send_key_pulse(s_key, s_mods, s_hold, blocking=True)
                        if s_delay > 0:
                            if stop_event.wait(s_delay / 1000.0):
                                break

                    if loop_mode == "once":
                        break
                    if loop_mode == "count" and iteration >= loop_count:
                        break
                    if stop_event.is_set():
                        break
                    if loop_delay_ms > 0:
                        if stop_event.wait(loop_delay_ms / 1000.0):
                            break
                    else:
                        # Evita CPU spin em loop infinito sem atraso configurado
                        if stop_event.wait(0.025):
                            break
            finally:
                removed = False
                with self._loops_lock:
                    if self._active_loops.get(macro_id) is state_rec:
                        self._active_loops.pop(macro_id, None)
                        removed = True
                if rgb_hold_id and self.x56_rgb:
                    self.x56_rgb.set_action_hold_color(rgb_hold_id, None)
                if removed:
                    self._emit_loops_changed()

        threading.Thread(target=_exec_steps, daemon=True).start()

    def _has_long_press(self, action_id: str) -> bool:
        m = self.mappings.get(action_id)
        if not m:
            return False
        return bool((m.get("long_key") or "").strip() or (m.get("long_macro_id") or "").strip())

    def _should_use_continuous_hold(self, action_id: str, mapping: dict, allow_continuous_hold: bool) -> bool:
        """
        Decide se o botão deve usar clique contínuo (manter tecla/rato premido enquanto o botão está premido):
        - Por defeito ('auto'): ATIVO automaticamente em qualquer botão momentâneo quando NÃO há ação de pressão longa,
          nem macro, nem mode_action, nem roda do rato, nem impulso longo manual (> 100ms).
        - 'hold': força clique contínuo sempre que houver tecla/rato (e não houver pressão longa).
        - 'pulse': força sempre impulso temporizado (hold_ms).
        """
        if not mapping or self._has_long_press(action_id):
            return False
        if (mapping.get("macro_id") or "").strip() or (mapping.get("mode_action") or "").strip():
            return False
        key = str(mapping.get("key", "")).strip().upper()
        if not key or key in ("MWHEEL_UP", "MWHEEL_DOWN"):
            return False

        press_mode = str(mapping.get("press_mode", "auto") or "auto").strip().lower()
        if press_mode == "pulse":
            return False
        if press_mode == "hold":
            return True

        # Modo 'auto' (padrão): clique contínuo por defeito em botões momentâneos sem impulso longo manual (>100ms)
        if not allow_continuous_hold:
            return False
        try:
            configured_hold = int(mapping.get("hold_ms") or self.default_hold_ms)
        except (TypeError, ValueError):
            configured_hold = self.default_hold_ms
        return configured_hold <= 100

    def _handle_continuous_hold(self, btn_key: str, is_down: bool, action_id: str, mapping: dict, fallback_desc: str):
        key = str(mapping.get("key", "")).strip().upper()
        mods = normalize_modifiers(mapping.get("modifiers", []))
        desc = mapping.get("desc", fallback_desc)

        if is_down:
            # Cancela qualquer timer de release pendente (<35ms) para evitar soltar um novo clique!
            with self._active_holds_lock:
                pending_rt = self._release_timers.pop(btn_key, None)
                already_held = self._active_holds.get(btn_key)
            if pending_rt is not None:
                try:
                    pending_rt.cancel()
                except Exception:
                    pass
                # O botão físico voltou a carregar antes do KEYUP — liberta estado anterior limpo antes de reiniciar
                if already_held is None:
                    send_key_state(key, False, mods)

            inj, reason = send_key_state(key, True, mods)
            rgb_is_hold = self._trigger_mapping_rgb(action_id, mapping, is_continuous_hold=True)
            with self._active_holds_lock:
                self._active_holds[btn_key] = {
                    "action_id": action_id,
                    "key": key,
                    "modifiers": mods,
                    "down_ts": time.perf_counter(),
                    "rgb_hold": rgb_is_hold,
                }
            if self.on_action_triggered:
                combo = f"{_format_combo(key, mods)} (HOLD)"
                self.on_action_triggered(action_id, _tag_guard_reason(combo, inj, reason), desc)
        else:
            with self._active_holds_lock:
                held = self._active_holds.pop(btn_key, None)
                old_rt = self._release_timers.pop(btn_key, None)
            if old_rt is not None:
                try:
                    old_rt.cancel()
                except Exception:
                    pass
            if not held:
                return
            elapsed = time.perf_counter() - held["down_ts"]
            rem = MIN_CONTINUOUS_HOLD_SEC - elapsed

            def _do_release():
                with self._active_holds_lock:
                    self._release_timers.pop(btn_key, None)
                send_key_state(held["key"], False, held["modifiers"])
                if held.get("rgb_hold") and self.x56_rgb:
                    self.x56_rgb.set_action_hold_color(held["action_id"], None)

            if rem > 0.002:
                t = threading.Timer(rem, _do_release)
                t.daemon = True
                with self._active_holds_lock:
                    self._release_timers[btn_key] = t
                t.start()
            else:
                _do_release()

    def _handle_dual_action(
        self,
        btn_key: str,
        is_down: bool,
        action_id: str,
        fallback_desc: str,
        fallback_name: str = "",
        allow_continuous_hold: bool = True,
    ):
        """
        Gere Clique Contínuo, Macros while_held e Ação Dupla (Toque Curto vs Pressão Longa):
        - Sem Pressão Longa:
          • Macro em modo 'while_held' -> repete enquanto premido e pára ao soltar.
          • Tecla/Rato em modo 'auto'/'hold' -> mantém tecla premida continuamente enquanto segurado (zero latência!).
          • Caso contrário (mode_action, macro normal, roda do rato, modo 'pulse') -> dispara instantaneamente em is_down.
        - Com Pressão Longa:
          • Temporizador decide entre Pressão Longa (>= limiar) e Toque Curto (ao soltar antes do limiar).
        """
        mapping = self.mappings.get(action_id) or {}

        if not self._has_long_press(action_id):
            # 1. Macro 'while_held'
            macro_id = str(mapping.get("macro_id", "") or "").strip()
            if macro_id and macro_id in self.macros:
                m_loop_mode = str(self.macros[macro_id].get("loop_mode", "once") or "once").strip().lower()
                if m_loop_mode == "while_held":
                    if is_down:
                        self.run_macro(macro_id, trigger_label=action_id, hold_key=btn_key)
                    else:
                        self.stop_macro_by_hold_key(btn_key)
                    return

            # 2. Clique Contínuo por defeito (ou forçado)
            if self._should_use_continuous_hold(action_id, mapping, allow_continuous_hold):
                self._handle_continuous_hold(btn_key, is_down, action_id, mapping, fallback_desc)
                return

            # 3. Se estava um hold ativo anteriormente (ex: edição em voo), garante release ao soltar
            if not is_down:
                with self._active_holds_lock:
                    held = self._active_holds.pop(btn_key, None)
                if held:
                    send_key_state(held["key"], False, held["modifiers"])
                    if held.get("rgb_hold") and self.x56_rgb:
                        self.x56_rgb.set_action_hold_color(held["action_id"], None)
                return

            # 4. Disparo instantâneo em is_down (pulso, macro, mode_action ou nativo XML)
            has_binding = bool(
                (mapping.get("key") or "").strip()
                or (mapping.get("macro_id") or "").strip()
                or (mapping.get("mode_action") or "").strip()
            )
            if has_binding:
                self._dispatch_action(action_id, fallback_desc)
            elif self.on_action_triggered:
                self._trigger_mapping_rgb(action_id, mapping, is_continuous_hold=False)
                self.on_action_triggered(action_id, fallback_name or "Nativo XML", fallback_desc)
            return

        # Com Pressão Longa configurada -> temporizador Tap vs Hold
        threshold_ms = max(180, int(mapping.get("long_threshold_ms", 450)))

        with self._hold_lock:
            existing = self._hold_timers.pop(btn_key, None)
            if existing:
                existing.cancel()

            if is_down:
                self._hold_fired[btn_key] = False

                def _on_long_timeout():
                    with self._hold_lock:
                        self._hold_fired[btn_key] = True
                        self._hold_timers.pop(btn_key, None)
                    self._dispatch_long_action(action_id, fallback_desc)

                t = threading.Timer(threshold_ms / 1000.0, _on_long_timeout)
                t.daemon = True
                self._hold_timers[btn_key] = t
                t.start()
            else:
                # Só dispara ação curta se houve um is_down=True válido registado (impede falso disparo ao soltar!)
                if btn_key not in self._hold_fired:
                    return
                was_long = self._hold_fired.pop(btn_key, False)
                if not was_long:
                    self._dispatch_action(action_id, f"[CURTO] {fallback_desc}")

    def _dispatch_long_action(self, action_id: str, label: str):
        mapping = self.mappings.get(action_id)
        if not mapping:
            return

        self._trigger_mapping_rgb(action_id, mapping, is_continuous_hold=False)

        long_macro = (mapping.get("long_macro_id") or "").strip()
        if long_macro and long_macro in self.macros:
            self.run_macro(long_macro, trigger_label="Pressão Longa")
            return

        key = (mapping.get("long_key") or "").strip().upper()
        modifiers = normalize_modifiers(mapping.get("long_modifiers", []))
        hold_ms = max(20, int(mapping.get("long_hold_ms", 120)))
        desc = mapping.get("desc", label)

        injected, reason = (True, "")
        if key:
            injected, reason = send_key_pulse(key, modifiers, hold_ms)

        if self.on_action_triggered:
            combo = _format_combo(key, modifiers)
            key_combo = f"⏱️ HOLD: {combo}" if combo else "⏱️ HOLD"
            self.on_action_triggered(
                f"{action_id}_LONG",
                _tag_guard_reason(key_combo, injected, reason) if key else key_combo,
                f"[PRESSÃO LONGA] {desc}",
            )

    def _update_leds(self):
        if self.led_controller:
            self.led_controller.sync_flight_state(
                self.flight_state["nav_mode"],
                self.flight_state["gear_down"],
                self.flight_state["vtol_on"],
                self.flight_state["lights_on"],
                self.flight_state["quantum_spool"],
            )

    def _handle_3way(
        self,
        group: str,
        button: int,
        is_down: bool,
        btn_a: int,
        btn_b: int,
        act_a: str,
        act_b: str,
        act_mid: str,
        name_a: str,
        name_b: str,
        name_mid: str,
    ):
        last = self._3way_states[group]
        if is_down:
            if button == btn_a:
                self._3way_states[group] = btn_a
                self._dispatch_action(act_a, name_a)
            elif button == btn_b:
                self._3way_states[group] = btn_b
                self._dispatch_action(act_b, name_b)
        else:
            if last == button:
                self._3way_states[group] = "MID"
                # Nos switches ENG_L (31/18) e ENG_R (32/19), a posição IGN (31/32) tem mola de retorno:
                # ao largar IGN de volta ao centro, nunca disparar o default antigo de ENG_*_NORM (evita duplo clique ou ativar outro botão!).
                if group in ("eng_l", "eng_r") and button in (31, 32):
                    if self._is_untouched_factory_mapping(act_mid, self.mappings.get(act_mid)):
                        return
                src_on = act_a if button == btn_a else act_b
                self._dispatch_toggle_off(act_mid, src_on, name_mid)

    @staticmethod
    def _is_untouched_factory_mapping(action_id: str, mapping: Optional[dict]) -> bool:
        """Deteta se um estado OFF/MID ainda está com o padrão de fábrica intocado (nunca editado pelo utilizador)."""
        if not mapping:
            return True
        if mapping.get("auto_synced_off"):
            return True
        if "press_mode" in mapping:
            return False
        default_m = DEFAULT_SC_MAPPINGS.get(action_id)
        if not default_m:
            return False
        return (
            str(mapping.get("key", "") or "").strip().upper() == str(default_m.get("key", "") or "").strip().upper()
            and normalize_modifiers(mapping.get("modifiers", [])) == normalize_modifiers(default_m.get("modifiers", []))
            and not str(mapping.get("macro_id", "") or "").strip()
            and not str(mapping.get("mode_action", "") or "").strip()
        )

    def _dispatch_toggle_off(self, off_action_id: str, paired_on_id: str, label: str):
        """
        Despacha o estado OFF/Centro de um interruptor latching da manete (ex.: BTN 16, 17, 18, 19, 20, 24, 25):
        - Se o utilizador editou explicitamente o estado OFF -> usa exatamente o que configurou.
        - Se o estado OFF ficou com o padrão de fábrica antigo enquanto o estado ON foi alterado ou limpo
          pelo utilizador -> NUNCA dispara a tecla antiga de outro sistema! Espelha a tecla ON (ou silencia se ON foi limpo).
        """
        off_m = self.mappings.get(off_action_id)
        on_m = self.mappings.get(paired_on_id)
        if on_m is not None and self._is_untouched_factory_mapping(off_action_id, off_m):
            on_edited = not self._is_untouched_factory_mapping(paired_on_id, on_m)
            if on_edited:
                on_key = str(on_m.get("key", "") or "").strip().upper()
                on_mods = normalize_modifiers(on_m.get("modifiers", []))
                on_macro = str(on_m.get("macro_id", "") or "").strip()
                on_mode = str(on_m.get("mode_action", "") or "").strip()
                # Se o utilizador limpou o estado ON -> estado OFF também não dispara nada!
                if not on_key and not on_macro and not on_mode:
                    return
                # Se o utilizador mudou a tecla ON para outra tecla diferente da fábrica do OFF
                # (ex.: BTN 16 FUEL_L_ON='U' vs FUEL_L_OFF antigo='I') -> espelha a tecla ON sem tocar noutros botões!
                off_key = str((off_m or {}).get("key", "") or "").strip().upper()
                off_mods = normalize_modifiers((off_m or {}).get("modifiers", []))
                if on_key and (on_key != off_key or on_mods != off_mods):
                    try:
                        hold_ms = max(20, int(on_m.get("hold_ms") or self.default_hold_ms))
                    except (TypeError, ValueError):
                        hold_ms = self.default_hold_ms
                    injected, reason = send_key_pulse(on_key, on_mods, hold_ms)
                    if self.on_action_triggered:
                        combo = _format_combo(on_key, on_mods)
                        base_lbl = f"{combo} ({hold_ms}ms)" if hold_ms > 100 else combo
                        key_combo = _tag_guard_reason(base_lbl, injected, reason)
                        self.on_action_triggered(off_action_id, key_combo, f"{on_m.get('desc') or label} [OFF]")
                    return
        self._dispatch_action(off_action_id, label)

    def _dispatch_action(self, action_id: str, label: str):
        mapping = self.mappings.get(action_id)
        if not mapping:
            return

        # RGB temporário / animado / toggle por ação (dispara sempre em paralelo, sem atrasar a tecla!)
        self._trigger_mapping_rgb(action_id, mapping, is_continuous_hold=False)

        # Troca de Modo configurável em qualquer botão
        mode_action = str(mapping.get("mode_action", "") or "").strip()
        if mode_action:
            self._execute_mode_action(action_id, mode_action, mapping.get("desc", label))
            return

        macro_id = (mapping.get("macro_id") or "").strip()
        if macro_id and macro_id in self.macros:
            self.run_macro(macro_id, trigger_label=action_id)
            return

        key = str(mapping.get("key", "") or "").strip().upper()
        modifiers = normalize_modifiers(mapping.get("modifiers", []))
        try:
            hold_ms = max(20, int(mapping.get("hold_ms") or self.default_hold_ms))
        except (TypeError, ValueError):
            hold_ms = self.default_hold_ms
        desc = mapping.get("desc", label)

        injected, reason = (True, "")
        if key:
            injected, reason = send_key_pulse(key, modifiers, hold_ms)

        if self.on_action_triggered:
            if key:
                combo = _format_combo(key, modifiers)
                base_lbl = f"{combo} ({hold_ms}ms)" if hold_ms > 100 else combo
                key_combo = _tag_guard_reason(base_lbl, injected, reason)
            else:
                key_combo = "Nativo XML"
            self.on_action_triggered(action_id, key_combo, desc)
