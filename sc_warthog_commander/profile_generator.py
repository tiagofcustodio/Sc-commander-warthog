"""
Profile Generator - Complete Star Citizen 4.x XML Exporter
Gera o ficheiro de perfil XML 100% completo para o Thrustmaster HOTAS Warthog:
- Manche A-10C (js1 - VID_044F&PID_0402.dev): Todos os 19 botões + POV1 Hat (4 direções) + 2 Eixos (X, Y)
- Manete Dupla (js2 - VID_044F&PID_0404.dev): Todos os 32 botões + POV1 Coolie Hat (4 direções) + 5 Eixos (Z, Rz, Slider1, X, Y)
"""

import os
import re
import xml.etree.ElementTree as ET
from typing import Optional
from xml.sax.saxutils import escape as _xml_escape


def generate_warthog_xml_content() -> str:
    """Retorna a string XML completa para o Star Citizen 4.10+."""
    return """<ActionMaps version="1" optionsVersion="2" rebindVersion="2" profileName="Warthog_SC_Commander_Pro">
  <CustomisationUIHeader label="Warthog_SC_Commander_Pro" description="Perfil Completo 100% HOTAS Warthog (Manche 19B + Manete 32B + Thrusters Fix)" image="">
    <devices>
      <keyboard instance="1"/>
      <mouse instance="1"/>
      <joystick instance="1"/>
      <joystick instance="2"/>
    </devices>
    <categories>
      <category label="@ui_CCSeatGeneral"/>
      <category label="@ui_CCSpaceFlight"/>
      <category label="@ui_CCTurrets"/>
      <category label="@ui_CCLightControllerDesc"/>
      <category label="@ui_CCVehicle"/>
      <category label="@ui_CCEA_Interactive"/>
    </categories>
  </CustomisationUIHeader>

  <!-- Joystick 1 = Manche A-10C (PID 0402) | Joystick 2 = Manete Dupla (PID 0404) -->
  <deviceoptions name="Joystick - HOTAS Warthog  {0402044F-0000-0000-0000-504944564944}">
    <option input="x" deadzone="0.015"/>
    <option input="y" deadzone="0.015"/>
  </deviceoptions>
  <deviceoptions name="Throttle - HOTAS Warthog  {0404044F-0000-0000-0000-504944564944}">
    <option input="x" deadzone="0.049499996"/>
    <option input="y" deadzone="0.049499996"/>
  </deviceoptions>

  <options type="keyboard" instance="1" Product="Keyboard  {6F1D2B61-D5A0-11CF-BFC7-444553540000}"/>
  <options type="mouse" instance="1" Product="Mouse  {6F1D2B60-D5A0-11CF-BFC7-444553540000}"/>
  <options type="joystick" instance="1" Product="Joystick - HOTAS Warthog  {0402044F-0000-0000-0000-504944564944}">
    <flight_move_pitch exponent="1.2"/>
    <flight_move_roll exponent="1.2"/>
  </options>
  <options type="joystick" instance="2" Product="Throttle - HOTAS Warthog  {0404044F-0000-0000-0000-504944564944}">
    <flight_move_strafe_vertical invert="1" exponent="1.5"/>
    <flight_move_strafe_lateral exponent="1.5"/>
    <flight_strafe_longitudinal invert="1" exponent="1.0"/>
    <flight_throttle_abs invert="1" exponent="1.0"/>
  </options>

  <modifiers />

  <!-- ================= 1. ASSENTO E MODOS DE OPERAÇÃO (MASTER MODES) ================= -->
  <actionmap name="seat_general">
    <!-- B5 Manche = S1 (Master Mode Control Button) -->
    <action name="v_toggle_quantum_mode">
      <rebind input="js1_button5" activationMode="hold"/>
    </action>
    <!-- B10 Manete = BSB (Boat Switch AFT) -->
    <action name="v_toggle_guns_mode">
      <rebind input="js2_button10"/>
    </action>
    <!-- B26 Manete = APENG (Autopilot Engage Button) -->
    <action name="v_toggle_missile_mode">
      <rebind input="js2_button26"/>
    </action>
    <!-- B3 Manete = MSU (Mic Switch Up) -->
    <action name="v_toggle_scan_mode">
      <rebind input="js2_button3"/>
    </action>
    <!-- B5 Manete = MSD (Mic Switch Down) -->
    <action name="v_toggle_mining_mode">
      <rebind input="js2_button5"/>
    </action>
    <!-- B32 Manete = EORIGN (Eng Oper Right IGN) -->
    <action name="v_eject">
      <rebind input="js2_button32"/>
    </action>
  </actionmap>

  <!-- ================= 2. SISTEMAS GERAIS DA NAVE (PORTAS E FLIGHT READY) ================= -->
  <actionmap name="spaceship_general">
    <!-- B15 Manete = LTB (Left Throttle Button) & B20 = APUON -->
    <action name="v_flightready">
      <rebind input="js2_button20"/>
    </action>
    <!-- B27 Manete = APPAT (Autopilot PATH Up) -->
    <action name="v_open_all_doors">
      <rebind input="js2_button27"/>
    </action>
    <!-- B15 Manete = LTB (Left Throttle Button) -->
    <action name="v_close_all_doors">
      <rebind input="js2_button15"/>
    </action>
    <!-- B28 Manete = APALT (Autopilot ALT Down) -->
    <action name="v_lock_all_doors">
      <rebind input="js2_button28"/>
    </action>
  </actionmap>

  <!-- ================= 3. CÂMARA E VISÃO DE COCKPIT ================= -->
  <actionmap name="spaceship_view">
    <!-- B4 Manete = MSR (Mic Switch Right) -->
    <action name="v_view_cycle_fwd">
      <rebind input="js2_button4"/>
    </action>
    <!-- B6 Manete = MSL (Mic Switch Left) - Freelook/Z Desativado -->
    <action name="v_view_freelook_mode">
      <rebind input="js2_ "/>
    </action>
  </actionmap>

  <!-- ================= 4. MOVIMENTO E PROPULSORES (THRUSTERS CORRIGIDOS) ================= -->
  <actionmap name="spaceship_movement">
    <!-- Manche (js1): Pitch e Roll -->
    <action name="v_pitch">
      <rebind input="js1_y"/>
    </action>
    <action name="v_roll">
      <rebind input="js1_x"/>
    </action>

    <!-- Mini-Stick Slew da Manete (js2_x / js2_y): Strafe Lateral e Vertical Analógico -->
    <action name="v_strafe_lateral">
      <rebind input="js2_x"/>
    </action>
    <action name="v_strafe_vertical">
      <rebind input="js2_y"/>
    </action>

    <!-- Propulsores Principais (Manete Esquerda/Unida = js2_z | Manete Direita = js2_rotz) -->
    <action name="v_strafe_longitudinal">
      <rebind input="js2_z"/>
    </action>
    <action name="v_throttle_abs">
      <rebind input="js2_rotz"/>
    </action>
    <!-- B12 Manete = CHB (China Hat AFT): Inverter Propulsão / Recuar -->
    <action name="v_strafe_longitudinal_invert">
      <rebind input="js2_button12"/>
    </action>
    <action name="v_strafe_back">
      <rebind input="js2_button12"/>
    </action>

    <!-- Limitador de Velocidade na Roda Cinzenta Central (js2_slider1) - SEM CONFLITO COM Rz! -->
    <action name="v_speed_range_abs">
      <rebind input="js2_slider1"/>
    </action>
    <action name="v_ifcs_speed_limiter_rel">
      <rebind input="js2_ "/>
    </action>
    <action name="v_accel_range_rel">
      <rebind input="js2_ "/>
    </action>

    <!-- Coolie Hat da Manete (js2_hat1): Strafe Vertical + Guiada (Yaw) -->
    <action name="v_strafe_up">
      <rebind input="js2_hat1_up"/>
    </action>
    <action name="v_strafe_down">
      <rebind input="js2_hat1_down"/>
    </action>
    <action name="v_yaw_left">
      <rebind input="js2_hat1_left"/>
    </action>
    <action name="v_yaw_right">
      <rebind input="js2_hat1_right"/>
    </action>

    <!-- Boost / Pós-Combustão (B11 = CHF China Hat FWD), Space Brake (B8 = SPDB), Cruise (B7 = SPDF) e Decoupled (B4 Stick = S4) -->
    <action name="v_afterburner">
      <rebind input="js2_button11"/>
    </action>
    <action name="v_space_brake">
      <rebind input="js2_button8"/>
    </action>
    <action name="v_ifcs_toggle_cruise_control">
      <rebind input="js2_button7"/>
    </action>
    <action name="v_ifcs_toggle_vector_decoupling">
      <rebind input="js1_button4"/>
    </action>
    <!-- B1 Manete = SC (Slew Push) -->
    <action name="v_target_match_vel">
      <rebind input="js2_button1"/>
    </action>

    <!-- Trem de Aterragem (B25 = RDRNRM, B22 = FLAPU), VTOL (B23 = FLAPD) e Chamada ATC (B21 = LDGH) -->
    <action name="v_toggle_landing_system">
      <rebind input="js2_button25"/>
    </action>
    <action name="v_retract_landing_system">
      <rebind input="js2_button22"/>
    </action>
    <action name="v_deploy_landing_system">
      <rebind input="js2_ "/>
    </action>
    <action name="v_vtol_toggle">
      <rebind input="js2_button23"/>
    </action>
    <action name="v_toggle_vtol">
      <rebind input="js2_button23"/>
    </action>
    <action name="v_atc_request">
      <rebind input="js2_button21"/>
    </action>
  </actionmap>

  <!-- ================= 5. MOTOR QUÂNTICO (QUANTUM DRIVE) ================= -->
  <actionmap name="spaceship_quantum">
    <!-- B9 Manete = BSF (Boat Switch FWD) -->
    <action name="v_toggle_qdrive_engagement">
      <rebind input="js2_button9"/>
    </action>
  </actionmap>

  <!-- ================= 6. ARMAMENTO E GATILHO DUPLO (MANCHE js1) ================= -->
  <actionmap name="spaceship_weapons">
    <!-- B1 Manche = TG1 (Gatilho Etapa 1) -->
    <action name="v_attack1_group1">
      <rebind input="js1_button1"/>
    </action>
    <!-- B6 Manche = TG2 (Gatilho Etapa 2 Oficial VID_044F&PID_0402.dev) -->
    <action name="v_attack1_group2">
      <rebind input="js1_button6"/>
    </action>
    <!-- B3 Manche = S3 (Nosewheel Steering) -->
    <action name="v_weapon_cycle_aimmode">
      <rebind input="js1_button3"/>
    </action>
  </actionmap>

  <!-- ================= 7. MÍSSEIS E BOMBAS ================= -->
  <actionmap name="spaceship_missiles">
    <!-- B2 Manche = S2 (Weapon Release) -->
    <action name="v_weapon_toggle_launch_missile">
      <rebind input="js1_button2"/>
    </action>
    <action name="v_weapon_cycle_missile_fwd">
      <rebind input="js1_button16"/>
    </action>
    <action name="v_weapon_cycle_missile_back">
      <rebind input="js1_button18"/>
    </action>
    <action name="v_weapon_increase_max_missiles">
      <rebind input="js1_button19"/>
    </action>
    <action name="v_weapon_bombing_toggle_desired_impact_point_hold">
      <rebind input="js2_button14"/>
    </action>
  </actionmap>

  <!-- ================= 8. CONTRAMEDIDAS E ESCUDOS (CMS HAT B15..B19) ================= -->
  <actionmap name="spaceship_defensive">
    <action name="v_weapon_countermeasure_noise_launch">
      <rebind input="js1_button15"/>
    </action>
    <action name="v_weapon_countermeasure_decoy_burst_increase">
      <rebind input="js1_button16"/>
    </action>
    <action name="v_weapon_countermeasure_decoy_launch">
      <rebind input="js1_button17"/>
    </action>
    <action name="v_weapon_countermeasure_decoy_burst_decrease">
      <rebind input="js1_button18"/>
    </action>
    <action name="v_weapon_countermeasure_decoy_launch_panic">
      <rebind input="js1_button19"/>
    </action>
    <action name="v_shield_reset_level">
      <rebind input="js1_button13"/>
    </action>
  </actionmap>

  <!-- ================= 9. SELEÇÃO DE ALVOS (TMS B7..B10 & DMS B11..B14) ================= -->
  <actionmap name="spaceship_targeting">
    <action name="v_target_lock_selected">
      <rebind input="js1_button7"/>
    </action>
    <action name="v_target_pin_selected">
      <rebind input="js1_button10"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_targeting_advanced">
    <action name="v_target_cycle_in_view_fwd">
      <rebind input="js1_button7"/>
    </action>
    <action name="v_target_cycle_in_view_reset">
      <rebind input="js1_button7"/>
    </action>
    <action name="v_target_cycle_hostile_fwd">
      <rebind input="js1_button8"/>
    </action>
    <action name="v_target_cycle_hostile_reset">
      <rebind input="js1_button9"/>
    </action>
    <action name="v_target_cycle_hostile_back">
      <rebind input="js1_button10"/>
    </action>
    <action name="v_target_cycle_all_fwd">
      <rebind input="js1_button12"/>
    </action>
    <action name="v_target_cycle_all_back">
      <rebind input="js1_button14"/>
    </action>
  </actionmap>

  <!-- ================= 10. RADAR, PING E SCANNING (DMS HAT B11..B14) ================= -->
  <actionmap name="spaceship_radar">
    <action name="v_invoke_ping">
      <rebind input="js1_button11"/>
    </action>
    <action name="v_inc_ping_focus_angle">
      <rebind input="js1_button12"/>
    </action>
    <action name="v_dec_ping_focus_angle">
      <rebind input="js1_button14"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_scanning">
    <action name="v_scanning_trigger_scan">
      <rebind input="js1_button1"/>
    </action>
    <action name="v_inc_scan_focus_level">
      <rebind input="js1_button11"/>
    </action>
    <action name="v_dec_scan_focus_level">
      <rebind input="js1_button13"/>
    </action>
  </actionmap>

  <!-- ================= 11. MINERAÇÃO (MINING) ================= -->
  <actionmap name="spaceship_mining">
    <action name="v_toggle_mining_laser_fire">
      <rebind input="js1_button1"/>
    </action>
    <action name="v_toggle_mining_laser_type">
      <rebind input="js1_button2"/>
    </action>
    <action name="v_mining_throttle">
      <rebind input="js2_slider1"/>
    </action>
  </actionmap>

  <!-- ================= 12. CAPACITOR DE ENERGIA (TRIM HAT DO MANCHE) ================= -->
  <actionmap name="vehicle_capacitor_assignment">
    <action name="v_capacitor_assignment_engine_combined_increase_max">
      <rebind input="js1_hat1_up"/>
    </action>
    <action name="v_capacitor_assignment_shield_combined_increase_max">
      <rebind input="js1_hat1_right"/>
    </action>
    <action name="v_capacitor_assignment_weapon_combined_increase_max">
      <rebind input="js1_hat1_left"/>
    </action>
    <action name="v_capacitor_assignment_reset">
      <rebind input="js1_hat1_down"/>
    </action>
  </actionmap>

  <!-- ================= 13. ENERGIA DE MOTORES, ARMAS E ESCUDOS (B16..B19, B24) ================= -->
  <actionmap name="spaceship_power">
    <!-- B16 = EFLNORM, B18 = EOLMOTOR -->
    <action name="v_power_toggle_thrusters">
      <rebind input="js2_button16"/>
    </action>
    <action name="v_power_set_thrusters_off">
      <rebind input="js2_button18"/>
    </action>
    <!-- B17 = EFRNORM, B19 = EORMOTOR -->
    <action name="v_power_toggle_weapons">
      <rebind input="js2_button17"/>
    </action>
    <action name="v_power_set_weapons_off">
      <rebind input="js2_button19"/>
    </action>
    <!-- B24 = EACON -->
    <action name="v_power_toggle_shields">
      <rebind input="js2_button24"/>
    </action>
  </actionmap>

  <!-- ================= 14. ILUMINAÇÃO E HUD (B13, B14, B31) ================= -->
  <actionmap name="lights_controller">
    <!-- B13 = PSF (Pinky Switch FWD) -->
    <action name="v_lights">
      <rebind input="js2_button13"/>
    </action>
    <!-- B14 = PSB (Pinky Switch AFT) -->
    <action name="v_toggle_cabin_lights">
      <rebind input="js2_button14"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_hud">
    <!-- B31 = EOLIGN (Eng Oper Left IGN) -->
    <action name="visor_wipe">
      <rebind input="js2_button31"/>
    </action>
  </actionmap>

  <!-- ================= 15. COMUNICAÇÕES VOIP / FOIP (B2 = MSP) ================= -->
  <actionmap name="player_input_optical_tracking">
    <action name="foip_pushtotalk">
      <rebind input="js2_button2"/>
    </action>
  </actionmap>

  <!-- ================= 16. TORRES (TURRETS) ================= -->
  <actionmap name="turret_movement">
    <action name="turret_pitch">
      <rebind input="js1_y"/>
    </action>
    <action name="turret_yaw">
      <rebind input="js1_x"/>
    </action>
  </actionmap>

  <actionmap name="turret_advanced">
    <action name="turret_limiter_abs">
      <rebind input="js2_slider1"/>
    </action>
    <action name="turret_limiter_toggle">
      <rebind input="js2_button7"/>
    </action>
    <action name="turret_recenter">
      <rebind input="js2_button4"/>
    </action>
  </actionmap>

  <!-- ================= 17. VEÍCULOS TERRESTRES ================= -->
  <actionmap name="vehicle_general">
    <action name="v_attack1_group1">
      <rebind input="js1_button1"/>
    </action>
    <action name="v_attack1_group2">
      <rebind input="js1_button6"/>
    </action>
    <action name="v_horn">
      <rebind input="js2_button21"/>
    </action>
  </actionmap>

  <actionmap name="vehicle_driver">
    <action name="v_move_forward">
      <rebind input="js2_z"/>
    </action>
    <action name="v_move_back">
      <rebind input="js2_button12"/>
    </action>
    <action name="v_boost">
      <rebind input="js2_button11"/>
    </action>
    <action name="v_brake">
      <rebind input="js2_button8"/>
    </action>
    <action name="v_mgv_switch_brake_on_idle">
      <rebind input="js2_button7"/>
    </action>
  </actionmap>

  <!-- ================= 18. MODO DE INTERAÇÃO (INNER THOUGHT) ================= -->
  <actionmap name="player_choice">
    <action name="pc_interaction_mode">
      <rebind input="js2_button1"/>
    </action>
    <action name="pc_select">
      <rebind input="js1_button1"/>
    </action>
  </actionmap>
</ActionMaps>
"""


def generate_x56_xml_content() -> str:
    """Retorna a string XML completa otimizada para Logitech G / Saitek X56 Rhino no Star Citizen 4.x."""
    return """<ActionMaps version="1" optionsVersion="2" rebindVersion="2" profileName="Logitech_X56_SC_Commander_Pro">
  <CustomisationUIHeader label="Logitech_X56_SC_Commander_Pro" description="Perfil Completo Logitech G / Saitek X56 Rhino (Stick 17B + Twist Yaw + Throttle 32B Dual X/Y)" image="">
    <devices>
      <keyboard instance="1"/>
      <mouse instance="1"/>
      <joystick instance="1"/>
      <joystick instance="2"/>
    </devices>
    <categories>
      <category label="@ui_CCSeatGeneral"/>
      <category label="@ui_CCSpaceFlight"/>
      <category label="@ui_CCTurrets"/>
      <category label="@ui_CCLightControllerDesc"/>
      <category label="@ui_CCVehicle"/>
      <category label="@ui_CCEA_Interactive"/>
    </categories>
  </CustomisationUIHeader>

  <!-- Joystick 1 = Logitech/Saitek X56 Stick (PID 2221) | Joystick 2 = X56 Throttle (PID A221) -->
  <deviceoptions name="Saitek Pro Flight X-56 Rhino Stick  {22210738-0000-0000-0000-504944564944}">
    <option input="x" deadzone="0.025"/>
    <option input="y" deadzone="0.025"/>
    <option input="rotz" deadzone="0.04"/>
  </deviceoptions>
  <deviceoptions name="Saitek Pro Flight X-56 Rhino Throttle  {A2210738-0000-0000-0000-504944564944}">
    <option input="rotx" deadzone="0.06"/>
    <option input="roty" deadzone="0.06"/>
  </deviceoptions>

  <options type="keyboard" instance="1" Product="Keyboard  {6F1D2B61-D5A0-11CF-BFC7-444553540000}"/>
  <options type="mouse" instance="1" Product="Mouse  {6F1D2B60-D5A0-11CF-BFC7-444553540000}"/>
  <options type="joystick" instance="1" Product="Saitek Pro Flight X-56 Rhino Stick  {22210738-0000-0000-0000-504944564944}">
    <flight_move_pitch exponent="1.5"/>
    <flight_move_roll exponent="1.5"/>
    <flight_move_yaw exponent="1.6"/>
  </options>
  <options type="joystick" instance="2" Product="Saitek Pro Flight X-56 Rhino Throttle  {A2210738-0000-0000-0000-504944564944}">
    <flight_move_strafe_vertical invert="1" exponent="1.5"/>
    <flight_move_strafe_lateral exponent="1.5"/>
    <flight_strafe_longitudinal invert="1" exponent="1.0"/>
    <flight_throttle_abs invert="1" exponent="1.0"/>
    <flight_move_speed_range_abs invert="1"/>
  </options>

  <modifiers />

  <actionmap name="seat_general">
    <action name="v_toggle_quantum_mode">
      <rebind input="js1_button4" activationMode="hold"/>
    </action>
    <action name="v_toggle_scan_mode">
      <rebind input="js2_button20"/>
    </action>
    <action name="v_toggle_mining_mode">
      <rebind input="js2_button22"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_movement">
    <action name="v_pitch">
      <rebind input="js1_y"/>
    </action>
    <action name="v_roll">
      <rebind input="js1_x"/>
    </action>
    <action name="v_yaw">
      <rebind input="js1_rotz"/>
    </action>
    <action name="v_strafe_longitudinal">
      <rebind input="js2_x"/>
    </action>
    <action name="v_throttle_abs">
      <rebind input="js2_y"/>
    </action>
    <action name="v_speed_range_abs">
      <rebind input="js2_slider1"/>
    </action>
    <action name="v_ifcs_speed_limiter_rel">
      <rebind input="js2_ "/>
    </action>
    <action name="v_strafe_lateral">
      <rebind input="js2_rotx"/>
    </action>
    <action name="v_strafe_vertical">
      <rebind input="js2_roty"/>
    </action>
    <action name="v_afterburner">
      <rebind input="js2_button1"/>
    </action>
    <action name="v_ifcs_toggle_cruise_control">
      <rebind input="js2_button2"/>
    </action>
    <action name="v_space_brake">
      <rebind input="js2_button3"/>
    </action>
    <action name="v_strafe_longitudinal_invert">
      <rebind input="js2_button4"/>
    </action>
    <action name="v_ifcs_toggle_vector_decoupling">
      <rebind input="js1_button5"/>
    </action>
    <action name="v_toggle_landing_system">
      <rebind input="js2_button12"/>
    </action>
    <action name="v_toggle_vtol">
      <rebind input="js2_button14"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_weapons">
    <action name="v_attack1_group1">
      <rebind input="js1_button1"/>
    </action>
    <action name="v_attack1_group2">
      <rebind input="js1_button3"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_missiles">
    <action name="v_weapon_toggle_launch_missile">
      <rebind input="js1_button2"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_targeting">
    <action name="v_target_lock_selected">
      <rebind input="js1_button7"/>
    </action>
    <action name="v_target_cycle_hostile_fwd">
      <rebind input="js1_button8"/>
    </action>
    <action name="v_target_cycle_hostile_reset">
      <rebind input="js1_button9"/>
    </action>
    <action name="v_target_cycle_all_fwd">
      <rebind input="js1_button10"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_defensive">
    <action name="v_weapon_countermeasure_noise_launch">
      <rebind input="js1_button12"/>
    </action>
    <action name="v_weapon_countermeasure_decoy_launch">
      <rebind input="js1_button13"/>
    </action>
  </actionmap>

  <actionmap name="spaceship_radar">
    <action name="v_invoke_ping">
      <rebind input="js1_button11"/>
    </action>
  </actionmap>

  <actionmap name="vehicle_capacitor_assignment">
    <action name="v_capacitor_assignment_engine_combined_increase_max">
      <rebind input="js1_hat1_up"/>
    </action>
    <action name="v_capacitor_assignment_shield_combined_increase_max">
      <rebind input="js1_hat1_right"/>
    </action>
    <action name="v_capacitor_assignment_reset">
      <rebind input="js1_hat1_down"/>
    </action>
    <action name="v_capacitor_assignment_weapon_combined_increase_max">
      <rebind input="js1_hat1_left"/>
    </action>
  </actionmap>
</ActionMaps>
"""


# ==============================================================================
# GERADOR DINÂMICO DE XML STAR CITIZEN 4.x A PARTIR DAS CONFIGURAÇÕES DO PROGRAMA
# ==============================================================================
_KIT_DEFAULT_PRODUCTS = {
    "saitek_x56": (
        "Saitek Pro Flight X-56 Rhino Stick  {22210738-0000-0000-0000-504944564944}",
        "Saitek Pro Flight X-56 Rhino Throttle  {A2210738-0000-0000-0000-504944564944}",
        "Logitech_X56_SC_Commander",
        "layout_x56_sc_commander",
        "Logitech G / Saitek X56 Rhino",
    ),
    "warthog": (
        "Joystick - HOTAS Warthog  {0402044F-0000-0000-0000-504944564944}",
        "Throttle - HOTAS Warthog  {0404044F-0000-0000-0000-504944564944}",
        "Warthog_SC_Commander",
        "layout_warthog_sc_commander",
        "Thrustmaster HOTAS Warthog",
    ),
    "tm_t16000m": (
        "T.16000M Joystick  {B10A044F-0000-0000-0000-504944564944}",
        "TWCS Throttle  {B687044F-0000-0000-0000-504944564944}",
        "T16000M_TWCS_SC_Commander",
        "layout_t16000m_sc_commander",
        "Thrustmaster T.16000M + TWCS",
    ),
    "tm_t16000m_hosas": (
        "T.16000M Joystick  {B10A044F-0000-0000-0000-504944564944}",
        "T.16000M Joystick  {B10A044F-0000-0000-0000-504944564944}",
        "Dual_T16000M_SC_Commander",
        "layout_hosas_sc_commander",
        "Thrustmaster Dual T.16000M (HOSAS)",
    ),
    "tm_tca": (
        "T.A320 Pilot  {0405044F-0000-0000-0000-504944564944}",
        "TCA Q-Eng 1&2  {0407044F-0000-0000-0000-504944564944}",
        "TCA_Airbus_SC_Commander",
        "layout_tca_sc_commander",
        "Thrustmaster TCA Airbus",
    ),
    "tm_tflight": (
        "T.Flight Hotas X  {B108044F-0000-0000-0000-504944564944}",
        "T.Flight Hotas X  {B108044F-0000-0000-0000-504944564944}",
        "TFlight_SC_Commander",
        "layout_tflight_sc_commander",
        "Thrustmaster T.Flight HOTAS",
    ),
}

# Mapa reverso Warthog action_id -> botão físico js2_buttonN
_WARTHOG_ACTION_TO_THR_BTN = {
    "SLEW_PUSH_PRESS": 1, "MIC_PUSH_PRESS": 2, "MIC_UP_PRESS": 3, "MIC_RIGHT_PRESS": 4,
    "MIC_DOWN_PRESS": 5, "MIC_LEFT_PRESS": 6, "SPDBRK_FWD": 7, "SPDBRK_AFT": 8,
    "BOAT_FWD": 9, "BOAT_AFT": 10, "CHINA_FWD_PRESS": 11, "CHINA_AFT_PRESS": 12,
    "PINKY_FWD": 13, "PINKY_AFT": 14, "LTB_PRESS": 15, "FUEL_L_ON": 16,
    "FUEL_R_ON": 17, "ENG_L_MOTOR": 18, "ENG_R_MOTOR": 19, "APU_ON": 20,
    "LDGHORN_PRESS": 21, "FLAPS_UP": 22, "FLAPS_DN": 23, "EAC_ON": 24,
    "RDR_ALTM_ON": 25, "AP_ENGAGE_PRESS": 26, "AP_PATH": 27, "AP_ALT": 28,
    "ENG_L_IGN": 31, "ENG_R_IGN": 32,
}

# Regras de resolução (tecla + modificadores / palavras-chave na descrição) -> (actionmap, sc_action)
_DESC_KEYWORDS_TO_SC: list[tuple[tuple[str, ...], str, str]] = [
    (("flight ready", "ligar tudo", "pronto voo"), "spaceship_general", "v_flightready"),
    (("power off", "desligar energia", "energia geral"), "spaceship_power", "v_power_toggle"),
    (("quantum", "salto qu", "qdrive", "spool"), "spaceship_quantum", "v_toggle_qdrive_engagement"),
    (("master mode", "modo scm", "modo nav", "guns mode"), "seat_general", "v_toggle_quantum_mode"),
    (("modo m", "missile mode"), "seat_general", "v_toggle_missile_mode"),
    (("modo scan", "scan mode"), "seat_general", "v_toggle_scan_mode"),
    (("minera", "mining", "salvage"), "seat_general", "v_toggle_mining_mode"),
    (("eje", "eject"), "seat_general", "v_eject"),
    (("abrir portas", "open door"), "spaceship_general", "v_open_all_doors"),
    (("fechar portas", "close door"), "spaceship_general", "v_close_all_doors"),
    (("trancar portas", "lock door"), "spaceship_general", "v_lock_all_doors"),
    (("câmara", "camara", "3ª pessoa", "camera"), "spaceship_view", "v_view_cycle_fwd"),
    (("boost", "afterburner", "pós-combust", "pos-combust"), "spaceship_movement", "v_afterburner"),
    (("space brake", "travão", "travao", "brake"), "spaceship_movement", "v_space_brake"),
    (("cruise", "cruzeiro"), "spaceship_movement", "v_ifcs_toggle_cruise_control"),
    (("decouple", "acoplad"), "spaceship_movement", "v_ifcs_toggle_vector_decoupling"),
    (("match", "igualar veloc"), "spaceship_movement", "v_target_match_vel"),
    (("invert", "recuar", "marcha atr"), "spaceship_movement", "v_strafe_longitudinal_invert"),
    (("trem", "landing", "aterragem", "gear"), "spaceship_movement", "v_toggle_landing_system"),
    (("vtol", "hover"), "spaceship_movement", "v_toggle_vtol"),
    (("atc", "torre"), "spaceship_movement", "v_atc_request"),
    (("disparo prim", "grupo 1", "armas 1", "trigger", "fogo 1"), "spaceship_weapons", "v_attack1_group1"),
    (("disparo sec", "grupo 2", "armas 2", "fogo 2"), "spaceship_weapons", "v_attack1_group2"),
    (("gimbal", "aim mode"), "spaceship_weapons", "v_weapon_cycle_aimmode"),
    (("lançar míssil", "lancar missil", "travar / lançar", "launch missile"), "spaceship_missiles", "v_weapon_toggle_launch_missile"),
    (("próximo míssil", "tipo de míssil", "cycle missile"), "spaceship_missiles", "v_weapon_cycle_missile_fwd"),
    (("aumentar salva", "mais um míssil", "max missile"), "spaceship_missiles", "v_weapon_increase_max_missiles"),
    (("chaff", "ruído", "ruido", "noise"), "spaceship_defensive", "v_weapon_countermeasure_noise_launch"),
    (("flare", "decoy", "contramedida"), "spaceship_defensive", "v_weapon_countermeasure_decoy_launch"),
    (("equilibrar escudos", "reset escudo", "shield reset"), "spaceship_defensive", "v_shield_reset_level"),
    (("alvo na mira", "lock target", "selecionar alvo"), "spaceship_targeting", "v_target_lock_selected"),
    (("próximo hostil", "proximo hostil", "hostile fwd"), "spaceship_targeting_advanced", "v_target_cycle_hostile_fwd"),
    (("hostil mais próx", "hostil mais prox", "nearest hostile"), "spaceship_targeting_advanced", "v_target_cycle_hostile_reset"),
    (("próximo alvo", "proximo alvo", "cycle all"), "spaceship_targeting_advanced", "v_target_cycle_all_fwd"),
    (("ping", "radar"), "spaceship_radar", "v_invoke_ping"),
    (("propulsores (f6)", "energia propuls", "capacitor: propuls"), "vehicle_capacitor_assignment", "v_capacitor_assignment_engine_combined_increase_max"),
    (("escudos (f7)", "capacitor: escud"), "vehicle_capacitor_assignment", "v_capacitor_assignment_shield_combined_increase_max"),
    (("armas (f5)", "capacitor: armas"), "vehicle_capacitor_assignment", "v_capacitor_assignment_weapon_combined_increase_max"),
    (("equilibrar (f8)", "capacitor: equilibr"), "vehicle_capacitor_assignment", "v_capacitor_assignment_reset"),
    (("energia propulsores on", "power thruster"), "spaceship_power", "v_power_toggle_thrusters"),
    (("energia armas on", "power weapon"), "spaceship_power", "v_power_toggle_weapons"),
    (("energia escudos on", "power shield"), "spaceship_power", "v_power_toggle_shields"),
    (("amplif", "night vision", "luzes cabine", "cabin light"), "lights_controller", "v_toggle_cabin_lights"),
    (("faróis", "farois", "light", "luzes"), "lights_controller", "v_lights"),
    (("visor", "wipe"), "spaceship_hud", "visor_wipe"),
    (("voip", "push-to-talk", "ptt", "comunica"), "player_input_optical_tracking", "foip_pushtotalk"),
    (("strafe cima", "strafe up"), "spaceship_movement", "v_strafe_up"),
    (("strafe baixo", "strafe down"), "spaceship_movement", "v_strafe_down"),
    (("strafe esq", "strafe left"), "spaceship_movement", "v_strafe_left"),
    (("strafe dir", "strafe right"), "spaceship_movement", "v_strafe_right"),
]

_KEY_COMBO_TO_SC: dict[tuple[str, tuple[str, ...]], tuple[str, str]] = {
    ("MOUSE1", ()): ("spaceship_weapons", "v_attack1_group1"),
    ("MOUSE2", ()): ("spaceship_weapons", "v_attack1_group2"),
    ("MOUSE3", ()): ("spaceship_missiles", "v_weapon_toggle_launch_missile"),
    ("R", ("LALT",)): ("spaceship_general", "v_flightready"),
    ("U", ()): ("spaceship_power", "v_power_toggle"),
    ("B", ()): ("spaceship_quantum", "v_toggle_qdrive_engagement"),
    ("V", ()): ("seat_general", "v_toggle_scan_mode"),
    ("M", ()): ("seat_general", "v_toggle_mining_mode"),
    ("Y", ("LALT",)): ("seat_general", "v_eject"),
    ("K", ("LALT",)): ("spaceship_general", "v_open_all_doors"),
    ("O", ("LALT",)): ("spaceship_general", "v_close_all_doors"),
    ("L", ("LALT",)): ("spaceship_general", "v_lock_all_doors"),
    ("F4", ()): ("spaceship_view", "v_view_cycle_fwd"),
    ("LSHIFT", ()): ("spaceship_movement", "v_afterburner"),
    ("X", ()): ("spaceship_movement", "v_space_brake"),
    ("C", ()): ("spaceship_movement", "v_ifcs_toggle_cruise_control"),
    ("C", ("LALT",)): ("spaceship_movement", "v_ifcs_toggle_vector_decoupling"),
    ("F", ()): ("spaceship_movement", "v_target_match_vel"),
    ("S", ()): ("spaceship_movement", "v_strafe_back"),
    ("SPACE", ()): ("spaceship_movement", "v_strafe_up"),
    ("LCTRL", ()): ("spaceship_movement", "v_strafe_down"),
    ("A", ()): ("spaceship_movement", "v_strafe_left"),
    ("D", ()): ("spaceship_movement", "v_strafe_right"),
    ("N", ()): ("spaceship_movement", "v_toggle_landing_system"),
    ("K", ()): ("spaceship_movement", "v_toggle_vtol"),
    ("N", ("LALT",)): ("spaceship_movement", "v_atc_request"),
    ("G", ()): ("spaceship_weapons", "v_weapon_cycle_aimmode"),
    ("G", ("LALT",)): ("spaceship_missiles", "v_weapon_cycle_missile_back"),
    ("J", ()): ("spaceship_defensive", "v_weapon_countermeasure_noise_launch"),
    ("H", ()): ("spaceship_defensive", "v_weapon_countermeasure_decoy_launch"),
    ("H", ("RALT",)): ("spaceship_defensive", "v_weapon_countermeasure_decoy_burst_increase"),
    ("H", ("LALT",)): ("spaceship_defensive", "v_weapon_countermeasure_decoy_burst_decrease"),
    ("NUM5", ()): ("spaceship_defensive", "v_shield_reset_level"),
    ("T", ()): ("spaceship_targeting", "v_target_lock_selected"),
    ("5", ()): ("spaceship_targeting_advanced", "v_target_cycle_hostile_fwd"),
    ("4", ()): ("spaceship_targeting_advanced", "v_target_cycle_hostile_reset"),
    ("5", ("LALT",)): ("spaceship_targeting_advanced", "v_target_cycle_hostile_back"),
    ("7", ()): ("spaceship_targeting_advanced", "v_target_cycle_all_fwd"),
    ("7", ("LALT",)): ("spaceship_targeting_advanced", "v_target_cycle_all_back"),
    ("TAB", ()): ("spaceship_radar", "v_invoke_ping"),
    ("F5", ()): ("vehicle_capacitor_assignment", "v_capacitor_assignment_weapon_combined_increase_max"),
    ("F6", ()): ("vehicle_capacitor_assignment", "v_capacitor_assignment_engine_combined_increase_max"),
    ("F7", ()): ("vehicle_capacitor_assignment", "v_capacitor_assignment_shield_combined_increase_max"),
    ("F8", ()): ("vehicle_capacitor_assignment", "v_capacitor_assignment_reset"),
    ("I", ()): ("spaceship_power", "v_power_toggle_thrusters"),
    ("P", ()): ("spaceship_power", "v_power_toggle_weapons"),
    ("O", ()): ("spaceship_power", "v_power_toggle_shields"),
    ("L", ()): ("lights_controller", "v_lights"),
    ("L", ("RALT",)): ("lights_controller", "v_toggle_cabin_lights"),
    ("X", ("LALT",)): ("spaceship_hud", "visor_wipe"),
    ("NUM_ADD", ()): ("player_input_optical_tracking", "foip_pushtotalk"),
    ("MWHEEL_UP", ()): ("spaceship_movement", "v_ifcs_speed_limiter_up"),
    ("MWHEEL_DOWN", ()): ("spaceship_movement", "v_ifcs_speed_limiter_down"),
}


def _resolve_mapping_to_sc_action(entry: dict) -> Optional[tuple[str, str]]:
    """Traduz uma entrada de mapeamento do Commander (key + modifiers + desc) para (actionmap, sc_action) do Star Citizen 4.x."""
    if not isinstance(entry, dict):
        return None
    key = str(entry.get("key") or "").strip().upper()
    mods = tuple(sorted(str(m).strip().upper() for m in (entry.get("modifiers") or []) if str(m).strip()))
    desc_l = str(entry.get("desc") or "").strip().lower()

    # 1. Combinação exata de tecla + modificadores (prioridade mais alta e fiel ao que o utilizador configurou!)
    if key:
        exact = _KEY_COMBO_TO_SC.get((key, mods))
        if exact:
            # Desambigua tecla 'B' ou 'G' ou 'L' pela descrição se o utilizador escreveu explicitamente a ação
            if key in ("B", "G", "L", "T", "H", "C"):
                for kws, am, act in _DESC_KEYWORDS_TO_SC:
                    if any(kw in desc_l for kw in kws):
                        return am, act
            return exact

    # 2. Fallback por palavras-chave na descrição personalizada
    if desc_l:
        for kws, am, act in _DESC_KEYWORDS_TO_SC:
            if any(kw in desc_l for kw in kws):
                return am, act
    return None


def _action_id_to_sc_input(action_id: str, kit_id: str) -> Optional[str]:
    """Converte um action_id do Commander (ex: X56_STK_6, X56_THR_2, STICK_BTN_1, TRIM_HAT_UP) para input SC (js1_button6, etc.)."""
    if action_id.startswith("TRIM_HAT_"):
        return f"js1_hat1_{action_id[9:].lower()}"
    if action_id.startswith("COOLIE_"):
        return f"js2_hat1_{action_id[7:].lower()}"

    if kit_id == "saitek_x56":
        if action_id.startswith("X56_STK_"):
            try:
                n = int(action_id[8:])
                if 1 <= n <= 17:
                    return f"js1_button{n}"
            except ValueError:
                return None
        if action_id.startswith("X56_THR_"):
            try:
                n = int(action_id[8:])
                # Botões 34..36 são seletor MODE rotativo do X56 (não mapear como botão SC normal)
                if 1 <= n <= 33:
                    return f"js2_button{n}"
            except ValueError:
                return None
        return None

    # Warthog e restantes kits Thrustmaster
    if action_id.startswith("STICK_BTN_"):
        try:
            n = int(action_id[10:])
            if 1 <= n <= 19:
                return f"js1_button{n}"
        except ValueError:
            return None
    if action_id in _WARTHOG_ACTION_TO_THR_BTN:
        return f"js2_button{_WARTHOG_ACTION_TO_THR_BTN[action_id]}"
    return None


def generate_sc_xml_from_config(
    kit_id: str = "warthog",
    mappings: Optional[dict] = None,
    axis_calibration: Optional[dict] = None,
    sc_products: Optional[dict] = None,
    bind_mode: str = "full",
) -> tuple[str, dict]:
    """
    Gera um ficheiro XML 100% válido para Star Citizen 4.x refletindo as configurações REAIS do programa:
      - Kit HOTAS ativo (X56, Warthog, T.16000M, TCA, T.Flight) e Product GUIDs reais do actionmaps.xml
      - Curvas e deadzones anti-drift configuradas em axis_calibration (X, Y, Z)
      - Eixos de voo/manete sem conflito de Thrusters (v_ifcs_speed_limiter_rel desvinculado)
      - Botões & Hats mapeados pelo utilizador:
          * bind_mode="full": exporta todas as teclas/ações configuradas diretamente como rebinds SC nativos
          * bind_mode="companion": exporta eixos + botões nativos e desvincula no SC os botões controlados pelo Commander (zero conflito!)
    """
    kit_meta = _KIT_DEFAULT_PRODUCTS.get(kit_id, _KIT_DEFAULT_PRODUCTS["warthog"])
    def_stick_prod, def_thr_prod, profile_name, profile_stem, kit_display = kit_meta
    stick_prod = (sc_products or {}).get("stick") or def_stick_prod
    thr_prod = (sc_products or {}).get("throttle") or def_thr_prod
    is_x56 = (kit_id == "saitek_x56")
    mode_clean = "companion" if str(bind_mode or "").strip().lower() == "companion" else "full"

    cal = axis_calibration if isinstance(axis_calibration, dict) else {}
    def _ax(ax_key: str, def_exp: float, def_dz: int) -> tuple[float, float, int]:
        c = cal.get(ax_key) if isinstance(cal.get(ax_key), dict) else {}
        ctype = str(c.get("curve_type", "expo"))
        exp_v = 1.0 if ctype == "linear" else max(1.0, min(3.5, float(c.get("exponent", def_exp))))
        dz_v = max(0.0, min(0.50, float(c.get("deadzone", def_dz)) / 100.0))
        inv_v = 1 if c.get("invert", False) else 0
        return exp_v, dz_v, inv_v

    exp_x, dz_x, inv_x = _ax("x", 1.5 if is_x56 else 1.2, 2)
    exp_y, dz_y, inv_y = _ax("y", 1.5 if is_x56 else 1.2, 2)
    exp_z, dz_z, inv_z = _ax("z", 1.6 if is_x56 else 1.5, 4)

    # 1. Começa com a árvore base de eixos & controlos nativos do kit
    actionmaps: dict[str, dict[str, tuple[str, str]]] = {}

    def _put(am_name: str, act_name: str, sc_inp: str, act_mode: str = ""):
        actionmaps.setdefault(am_name, {})[act_name] = (sc_inp, act_mode)

    # Eixos essenciais (Thrusters sempre corrigidos e sem bloqueio de Speed Limiter!)
    _put("spaceship_movement", "v_pitch", "js1_y")
    _put("spaceship_movement", "v_roll", "js1_x")
    if is_x56:
        _put("spaceship_movement", "v_yaw", "js1_rotz")
        _put("spaceship_movement", "v_strafe_longitudinal", "js2_x")
        _put("spaceship_movement", "v_throttle_abs", "js2_y")
        _put("spaceship_movement", "v_speed_range_abs", "js2_slider1")
        _put("spaceship_movement", "v_strafe_lateral", "js2_rotx")
        _put("spaceship_movement", "v_strafe_vertical", "js2_roty")
    else:
        _put("spaceship_movement", "v_strafe_lateral", "js2_x")
        _put("spaceship_movement", "v_strafe_vertical", "js2_y")
        _put("spaceship_movement", "v_strafe_longitudinal", "js2_z")
        _put("spaceship_movement", "v_throttle_abs", "js2_rotz")
        _put("spaceship_movement", "v_speed_range_abs", "js2_slider1")
    _put("spaceship_movement", "v_ifcs_speed_limiter_rel", "js2_ ")
    _put("spaceship_movement", "v_accel_range_rel", "js2_ ")
    _put("spaceship_view", "v_view_freelook_mode", "js2_ ")
    _put("turret_movement", "turret_pitch", "js1_y")
    _put("turret_movement", "turret_yaw", "js1_x")
    _put("turret_advanced", "turret_limiter_abs", "js2_slider1")
    _put("spaceship_mining", "v_mining_throttle", "js2_slider1")

    # 2. Aplica TODOS os botões/hats configurados pelo utilizador no programa!
    buttons_mapped = 0
    buttons_unbound = 0
    custom_notes: list[str] = []
    used_sc_inputs: set[str] = set()

    if isinstance(mappings, dict):
        for act_id, entry in mappings.items():
            if not isinstance(entry, dict):
                continue
            sc_inp = _action_id_to_sc_input(act_id, kit_id)
            if not sc_inp:
                continue

            key_str = str(entry.get("key") or "").strip().upper()
            macro_id = str(entry.get("macro_id") or "").strip()
            mode_act = str(entry.get("mode_action") or "").strip()
            has_commander_action = bool(key_str or macro_id or mode_act)
            if not has_commander_action:
                continue

            if mode_clean == "companion":
                # No modo Companion, o Commander injeta as teclas/macros; evitamos conflito com ações nativas SC
                resolved = _resolve_mapping_to_sc_action(entry)
                if resolved:
                    am_n, sc_act = resolved
                    dev_prefix = "js1_ " if sc_inp.startswith("js1_") else "js2_ "
                    _put(am_n, sc_act, dev_prefix)
                    buttons_unbound += 1
                custom_notes.append(f"{act_id} ({sc_inp}) -> Commander [{key_str or macro_id or mode_act}]")
                continue

            # Modo FULL: exporta diretamente para a ação Star Citizen correspondente
            if macro_id or mode_act:
                custom_notes.append(f"{act_id} ({sc_inp}) -> Commander Macro/Modo [{macro_id or mode_act}]")
                continue

            resolved = _resolve_mapping_to_sc_action(entry)
            if resolved:
                am_n, sc_act = resolved
                act_mode = "hold" if str(entry.get("press_mode") or "").lower() == "hold" else ""
                _put(am_n, sc_act, sc_inp, act_mode)
                used_sc_inputs.add(sc_inp)
                buttons_mapped += 1
            else:
                mods_s = "+".join(entry.get("modifiers") or [])
                combo_s = f"{mods_s}+{key_str}" if mods_s else key_str
                custom_notes.append(f"{act_id} ({sc_inp}) -> Tecla Personalizada [{combo_s}] ({entry.get('desc', '')})")

    # 3. Se o utilizador tiver poucos botões explicitamente mapeados (ex.: botões deixados em "Nativo SC"),
    # garante os disparos essenciais (js1_button1 = Arma 1) caso js1_button1 ainda não esteja atribuído
    if mode_clean == "full" and "js1_button1" not in used_sc_inputs:
        _put("spaceship_weapons", "v_attack1_group1", "js1_button1")
        buttons_mapped += 1

    # 4. Serializa XML limpo e indentado para Star Citizen 4.x
    desc_mode = "Modo Companion (Anti-Conflito)" if mode_clean == "companion" else "Configurações Completas do Programa"
    lines = [
        f'<ActionMaps version="1" optionsVersion="2" rebindVersion="2" profileName="{_xml_escape(profile_name)}">',
        f'  <CustomisationUIHeader label="{_xml_escape(profile_name)}" description="{_xml_escape(kit_display + " - " + desc_mode)}" image="">',
        '    <devices>',
        '      <keyboard instance="1"/>',
        '      <mouse instance="1"/>',
        '      <joystick instance="1"/>',
        '      <joystick instance="2"/>',
        '    </devices>',
        '    <categories>',
        '      <category label="@ui_CCSeatGeneral"/>',
        '      <category label="@ui_CCSpaceFlight"/>',
        '      <category label="@ui_CCTurrets"/>',
        '      <category label="@ui_CCLightControllerDesc"/>',
        '      <category label="@ui_CCVehicle"/>',
        '      <category label="@ui_CCEA_Interactive"/>',
        '    </categories>',
        '  </CustomisationUIHeader>',
        '',
        f'  <deviceoptions name="{_xml_escape(stick_prod)}">',
        f'    <option input="x" deadzone="{dz_x:.3f}"/>',
        f'    <option input="y" deadzone="{dz_y:.3f}"/>',
    ]
    if is_x56:
        lines.append(f'    <option input="rotz" deadzone="{dz_z:.3f}"/>')
    lines.append('  </deviceoptions>')
    lines.append(f'  <deviceoptions name="{_xml_escape(thr_prod)}">')
    if is_x56:
        lines.append('    <option input="rotx" deadzone="0.060"/>')
        lines.append('    <option input="roty" deadzone="0.060"/>')
    else:
        lines.append('    <option input="x" deadzone="0.050"/>')
        lines.append('    <option input="y" deadzone="0.050"/>')
    lines.append('  </deviceoptions>')
    lines.append('')
    lines.append('  <options type="keyboard" instance="1" Product="Keyboard  {6F1D2B61-D5A0-11CF-BFC7-444553540000}"/>')
    lines.append('  <options type="mouse" instance="1" Product="Mouse  {6F1D2B60-D5A0-11CF-BFC7-444553540000}"/>')
    lines.append(f'  <options type="joystick" instance="1" Product="{_xml_escape(stick_prod)}">')
    lines.append(f'    <flight_move_pitch exponent="{exp_y:.2f}" invert="{inv_y}"/>')
    lines.append(f'    <flight_move_roll exponent="{exp_x:.2f}" invert="{inv_x}"/>')
    if is_x56:
        lines.append(f'    <flight_move_yaw exponent="{exp_z:.2f}" invert="{inv_z}"/>')
    lines.append('  </options>')
    lines.append(f'  <options type="joystick" instance="2" Product="{_xml_escape(thr_prod)}">')
    lines.append('    <flight_move_strafe_vertical invert="1" exponent="1.50"/>')
    lines.append('    <flight_move_strafe_lateral exponent="1.50"/>')
    lines.append('    <flight_strafe_longitudinal invert="1" exponent="1.00"/>')
    lines.append('    <flight_throttle_abs invert="1" exponent="1.00"/>')
    lines.append('    <flight_move_speed_range_abs invert="1"/>')
    lines.append('  </options>')
    lines.append('')
    lines.append('  <modifiers />')

    if custom_notes:
        lines.append('')
        lines.append('  <!-- Controlos adicionais geridos pelo SC HOTAS Commander em segundo plano:')
        for note in custom_notes[:45]:
            safe_note = note.replace("--", "-")
            lines.append(f'       * {safe_note}')
        lines.append('  -->')

    for am_name, acts in actionmaps.items():
        if not acts:
            continue
        lines.append('')
        lines.append(f'  <actionmap name="{_xml_escape(am_name)}">')
        for act_name, (sc_inp, act_mode) in acts.items():
            lines.append(f'    <action name="{_xml_escape(act_name)}">')
            if act_mode:
                lines.append(f'      <rebind input="{_xml_escape(sc_inp)}" activationMode="{_xml_escape(act_mode)}"/>')
            else:
                lines.append(f'      <rebind input="{_xml_escape(sc_inp)}"/>')
            lines.append('    </action>')
        lines.append('  </actionmap>')

    lines.append('</ActionMaps>')
    lines.append('')

    xml_str = "\n".join(lines)
    # Garante que o XML gerado é 100% bem-formado
    ET.fromstring(xml_str)

    stats = {
        "profile_name": profile_name,
        "profile_stem": profile_stem,
        "filename": f"{profile_stem}.xml",
        "kit_display": kit_display,
        "bind_mode": mode_clean,
        "buttons_mapped": buttons_mapped,
        "buttons_unbound": buttons_unbound,
        "custom_commander_only": len(custom_notes),
        "axes_configured": 8 if is_x56 else 7,
    }
    return xml_str, stats


def write_profile_to_sc(
    mappings_dir: str,
    kit_id: str = "warthog",
    mappings: Optional[dict] = None,
    axis_calibration: Optional[dict] = None,
    actionmaps_xml_path: Optional[str] = None,
    bind_mode: str = "full",
    allow_uac: bool = True,
) -> tuple[bool, str, dict]:
    """
    Gera o XML com as configurações REAIS do programa (teclas, curvas e eixos) e instala-o
    na pasta controls/mappings do Star Citizen (com elevação UAC automática se necessário).
    """
    from config import get_app_dir
    from actionmaps_fixer import read_sc_device_products, copy_file_with_uac

    sc_products = read_sc_device_products(actionmaps_xml_path) if actionmaps_xml_path else {}
    content, stats = generate_sc_xml_from_config(
        kit_id=kit_id,
        mappings=mappings,
        axis_calibration=axis_calibration,
        sc_products=sc_products,
        bind_mode=bind_mode,
    )
    profile_stem = stats["profile_stem"]
    filename = stats["filename"]

    local_profiles_dir = os.path.join(get_app_dir(), "profiles")
    os.makedirs(local_profiles_dir, exist_ok=True)
    local_file = os.path.join(local_profiles_dir, filename)
    with open(local_file, "w", encoding="utf-8") as f:
        f.write(content)

    stats["local_file"] = local_file
    stats["console_cmd"] = f"pp_rebindkeys {profile_stem}"

    if not mappings_dir:
        return False, (
            f"Pasta do Star Citizen (LIVE) não encontrada!\n"
            f"Escolhe a pasta LIVE em 'Auto-Doctor XML' (ex: C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE).\n"
            f"Cópia local gerada em: {local_file}"
        ), stats

    target_file = os.path.join(mappings_dir, filename)
    stats["target_file"] = target_file

    try:
        os.makedirs(mappings_dir, exist_ok=True)
        with open(target_file, "w", encoding="utf-8") as f:
            f.write(content)
        return True, (
            f"✅ XML instalado no Star Citizen ({stats['kit_display']})!\n"
            f"Ficheiro: {target_file}\n"
            f"Mapeados: {stats['buttons_mapped']} botões/hats + {stats['axes_configured']} eixos/curvas.\n"
            f"No jogo, abre a consola (~) e escreve: pp_rebindkeys {profile_stem}"
        ), stats
    except PermissionError:
        if allow_uac:
            uac_ok, uac_msg = copy_file_with_uac(local_file, target_file)
            if uac_ok:
                return True, (
                    f"✅ XML instalado no Star Citizen (com permissão Admin UAC)!\n"
                    f"Ficheiro: {target_file}\n"
                    f"Mapeados: {stats['buttons_mapped']} botões/hats + {stats['axes_configured']} eixos/curvas.\n"
                    f"No jogo, abre a consola (~) e escreve: pp_rebindkeys {profile_stem}"
                ), stats
            return False, (
                f"Permissão de Administrador necessária para gravar em '{mappings_dir}' ({uac_msg}).\n"
                f"✅ O XML com as tuas configurações foi guardado localmente em:\n{local_file}\n"
                f"Podes também descarregá-lo ou copiar para: {target_file}"
            ), stats
        return False, f"Sem permissão de escrita em '{mappings_dir}'. Cópia local em: {local_file}", stats
    except Exception as e:
        return False, f"Erro ao gravar perfil XML: {e}", stats
