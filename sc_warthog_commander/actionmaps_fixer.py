"""
ActionMaps Fixer & Star Citizen Thruster / Device Doctor
Deteta, diagnostica e repara automaticamente:
1. Inversão de IDs (js1 vs js2) entre Manche (0402) e Manete (0404).
2. Bloqueio dos Thrusters causado por v_ifcs_speed_limiter_rel no eixo js2_rotz (Manete Direita).
3. Curvas exponenciais extremas na manete (ex: exponent="2.9000001") e falta de inversão (invert="1").
4. Falta de v_pitch (js1_y), v_throttle_abs (js2_rotz), v_speed_range_abs (js2_slider1) e spaceship_weapons.
5. Bloqueio de botões de Cutoff (js2_button29 / js2_button30).
"""

import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from typing import Optional, Tuple
from warthog_constants import (
    WARTHOG_JOYSTICK_GUID_SUBSTR,
    WARTHOG_THROTTLE_GUID_SUBSTR
)

STANDARD_SC_REL_PATHS = [
    r"Program Files\Roberts Space Industries\StarCitizen\LIVE",
    r"Roberts Space Industries\StarCitizen\LIVE",
    r"Games\Roberts Space Industries\StarCitizen\LIVE",
    r"Games\StarCitizen\LIVE",
    r"StarCitizen\LIVE",
    r"Program Files\Roberts Space Industries\StarCitizen\HOTFIX",
    r"Roberts Space Industries\StarCitizen\HOTFIX",
    r"Program Files\Roberts Space Industries\StarCitizen\PTU",
    r"Roberts Space Industries\StarCitizen\PTU",
]


def normalize_sc_live_dir(raw_path: Optional[str]) -> Optional[str]:
    """
    Aceita qualquer subcaminho ou pasta pai do Star Citizen (LIVE, PTU, HOTFIX,
    StarCitizen, user/client/0/controls/mappings, ou actionmaps.xml) e devolve
    a pasta raiz do canal (ex: ...\\StarCitizen\\LIVE).
    """
    if not raw_path:
        return None
    p = os.path.abspath(str(raw_path).strip().strip('"').strip("'"))
    if not os.path.exists(p):
        return None
    if os.path.isfile(p):
        p = os.path.dirname(p)

    # Se o utilizador apontou para dentro de ...\LIVE\user\client\0\...
    parts = p.replace("/", "\\").split("\\")
    low = [seg.lower() for seg in parts]
    if "user" in low:
        idx = low.index("user")
        if idx > 0:
            candidate = "\\".join(parts[:idx])
            if os.path.isdir(candidate):
                p = candidate

    # Se o utilizador escolheu a pasta pai 'StarCitizen' ou 'Roberts Space Industries'
    for sub in ("LIVE", "HOTFIX", "PTU", "EPTU", r"StarCitizen\LIVE", r"StarCitizen\HOTFIX", r"StarCitizen\PTU"):
        cand = os.path.join(p, sub)
        if os.path.isdir(cand) and (
            os.path.exists(os.path.join(cand, "user"))
            or os.path.exists(os.path.join(cand, "Bin64"))
            or os.path.exists(os.path.join(cand, "Data.p4k"))
            or os.path.exists(os.path.join(cand, "StarCitizen.exe"))
        ):
            return cand

    if os.path.isdir(p) and (
        os.path.exists(os.path.join(p, "user"))
        or os.path.exists(os.path.join(p, "Bin64"))
        or os.path.exists(os.path.join(p, "Data.p4k"))
        or os.path.exists(os.path.join(p, "StarCitizen.exe"))
    ):
        return p
    return None


def _discover_sc_from_rsi_launcher() -> list[str]:
    """Lê os logs do RSI Launcher (%APPDATA%\\rsilauncher) para encontrar pastas personalizadas."""
    found = []
    appdata = os.environ.get("APPDATA") or ""
    if not appdata:
        return found
    for rel in (r"rsilauncher\logs\log.log", r"rsilauncher\log.log"):
        log_p = os.path.join(appdata, rel)
        if not os.path.isfile(log_p):
            continue
        try:
            with open(log_p, "r", encoding="utf-8", errors="ignore") as f:
                tail = f.read()[-200000:]
            for m in re.findall(r'([A-Za-z]:[/\\][^"\r\n<>|]+?StarCitizen[/\\](?:LIVE|HOTFIX|PTU|EPTU))', tail, flags=re.IGNORECASE):
                norm = m.replace("\\\\", "\\").replace("/", "\\")
                if norm not in found:
                    found.append(norm)
        except Exception:
            pass
    return found


def find_sc_live_dir(custom_path: Optional[str] = None) -> Optional[str]:
    """Localiza o diretório LIVE (ou PTU/HOTFIX) do Star Citizen em qualquer disco (C:..Z:)."""
    if custom_path:
        norm = normalize_sc_live_dir(custom_path)
        if norm:
            return norm

    # 1. Verifica discos C:..Z:
    candidates = []
    for drive_letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = f"{drive_letter}:\\"
        if not os.path.exists(root):
            continue
        for rel in STANDARD_SC_REL_PATHS:
            candidates.append(os.path.join(root, rel))

    # 2. Fallback via logs do RSI Launcher
    candidates.extend(_discover_sc_from_rsi_launcher())

    for p in candidates:
        norm = normalize_sc_live_dir(p)
        if norm:
            return norm
    return None


def read_sc_device_products(xml_path: str) -> dict[str, str]:
    """Extrai os nomes exatos de Product (GUID DirectInput) de js1 (stick) e js2 (throttle) do actionmaps.xml."""
    out: dict[str, str] = {}
    if not xml_path or not os.path.exists(xml_path):
        return out
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        for opt in root.findall(".//options[@type='joystick']"):
            prod = (opt.get("Product") or "").strip()
            if not prod:
                continue
            is_stick, is_thr, _ = _classify_sc_joystick_product(prod)
            if is_stick and "stick" not in out:
                out["stick"] = prod
            elif is_thr and "throttle" not in out:
                out["throttle"] = prod
    except Exception:
        pass
    return out


def copy_file_with_uac(src_file: str, dst_file: str) -> tuple[bool, str]:
    """
    Copia um ficheiro para uma pasta protegida (ex: C:\\Program Files\\...) pedindo
    elevação UAC ao Windows de forma limpa via PowerShell (-Verb RunAs).
    """
    try:
        src_abs = os.path.abspath(src_file)
        dst_abs = os.path.abspath(dst_file)
        dst_dir = os.path.dirname(dst_abs)

        def _psq(s: str) -> str:
            return "'" + s.replace("'", "''") + "'"

        inner_cmd = (
            f"New-Item -ItemType Directory -Force -Path {_psq(dst_dir)} | Out-Null; "
            f"Copy-Item -LiteralPath {_psq(src_abs)} -Destination {_psq(dst_abs)} -Force"
        )
        ps_exe = os.path.join(
            os.environ.get("SystemRoot") or r"C:\Windows",
            "System32", "WindowsPowerShell", "v1.0", "powershell.exe",
        )
        if not os.path.exists(ps_exe):
            ps_exe = "powershell.exe"

        outer = (
            f"$p = Start-Process -FilePath {_psq(ps_exe)} "
            f"-ArgumentList @('-NoProfile','-NonInteractive','-WindowStyle','Hidden','-Command',{_psq(inner_cmd)}) "
            f"-Verb RunAs -PassThru -Wait; exit $p.ExitCode"
        )
        res = subprocess.run(
            [ps_exe, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", outer],
            timeout=60,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and os.path.exists(dst_abs):
            return True, f"Instalado com elevação UAC em: {dst_abs}"
        return False, "Elevação UAC cancelada ou recusada pelo utilizador."
    except Exception as e:
        return False, f"Erro ao solicitar permissão de Administrador (UAC): {e}"


def pick_sc_folder_native(initial_dir: str = "") -> Optional[str]:
    """Abre um seletor nativo de pasta do Windows (FolderBrowserDialog) para escolher a pasta StarCitizen\\LIVE."""
    try:
        ps_exe = os.path.join(
            os.environ.get("SystemRoot") or r"C:\Windows",
            "System32", "WindowsPowerShell", "v1.0", "powershell.exe",
        )
        if not os.path.exists(ps_exe):
            ps_exe = "powershell.exe"
        init_esc = (initial_dir or "").replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$dlg.Description = 'Seleciona a pasta LIVE do Star Citizen (ex: C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE)'; "
            "$dlg.ShowNewFolderButton = $false; "
            + (f"if (Test-Path -LiteralPath '{init_esc}') {{ $dlg.SelectedPath = '{init_esc}' }}; " if init_esc else "")
            + "if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($dlg.SelectedPath) }"
        )
        res = subprocess.run(
            [ps_exe, "-STA", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            timeout=120,
            capture_output=True,
            text=True,
        )
        chosen = (res.stdout or "").strip()
        return chosen if chosen else None
    except Exception:
        return None


def get_actionmaps_path(sc_live_dir: str) -> str:
    """Retorna o caminho do actionmaps.xml ativo do Star Citizen."""
    return os.path.join(sc_live_dir, "user", "client", "0", "Profiles", "default", "actionmaps.xml")


def get_mappings_dir(sc_live_dir: str) -> str:
    """Retorna o caminho da pasta controls/mappings."""
    return os.path.join(sc_live_dir, "user", "client", "0", "controls", "mappings")


def _classify_sc_joystick_product(prod: str) -> tuple[bool, bool, str]:
    """Classifica o atributo Product do Star Citizen (is_stick, is_throttle, kit_id)."""
    p = (prod or "").strip()
    pl = p.lower()
    pu = p.upper()

    # Thrustmaster HOTAS Warthog
    if (WARTHOG_JOYSTICK_GUID_SUBSTR in pu) or ("joystick" in pl and "warthog" in pl):
        return True, False, "warthog"
    if (WARTHOG_THROTTLE_GUID_SUBSTR in pu) or ("throttle" in pl and "warthog" in pl):
        return False, True, "warthog"

    # Logitech G / Saitek X56 & X55 Rhino
    if any(g in pu for g in ("22210738", "222106A3", "C221046D", "2221046D", "22150738")) or (
        any(k in pl for k in ("x56", "x-56", "x55", "x-55", "rhino")) and "throttle" not in pl
    ):
        return True, False, "saitek_x56"
    if any(g in pu for g in ("A2210738", "A22106A3", "A221046D", "A2150738")) or (
        any(k in pl for k in ("x56", "x-56", "x55", "x-55", "rhino")) and "throttle" in pl
    ):
        return False, True, "saitek_x56"

    # Thrustmaster T.16000M / TWCS / TCA / T.Flight
    if "B10A044F" in pu or "t.16000" in pl or "t16000" in pl:
        return True, False, "tm_t16000m"
    if "B687044F" in pu or "twcs" in pl:
        return False, True, "tm_t16000m"
    if "tca" in pl and "quadrant" in pl:
        return False, True, "tm_tca"
    if "tca" in pl or "t.flight" in pl or "t-flight" in pl:
        return True, False, "tm_tca" if "tca" in pl else "tm_tflight"

    # Genérico por nome
    if "throttle" in pl:
        return False, True, "generic"
    if "stick" in pl or "joystick" in pl:
        return True, False, "generic"
    return False, False, "unknown"


def diagnose_actionmaps(xml_path: str) -> dict:
    """
    Analisa profundamente o actionmaps.xml do Star Citizen e deteta todas as causas
    pelas quais os Thrusters (propulsores), a Manete ou o Manche falham no jogo.
    """
    report = {
        "exists": False,
        "path": xml_path,
        "instances": {},
        "is_swapped": False,
        "anomalies": [],
        "healthy": False,
        "summary": ""
    }

    if not os.path.exists(xml_path):
        report["summary"] = f"Ficheiro não encontrado: {xml_path}"
        return report

    report["exists"] = True

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()

        # 1. Analisa opções de joystick
        stick_inst = None
        throttle_inst = None

        for opt in root.findall(".//options[@type='joystick']"):
            inst = opt.get("instance")
            prod = opt.get("Product", "") or ""
            is_stick, is_throttle, dev_kit = _classify_sc_joystick_product(prod)

            report["instances"][inst] = {
                "product": prod,
                "is_stick": is_stick,
                "is_throttle": is_throttle,
                "kit": dev_kit
            }

            if is_stick and stick_inst is None:
                stick_inst = inst
            elif is_throttle and throttle_inst is None:
                throttle_inst = inst
                # Verifica expoente excessivo nos thrusters
                strafe_lon = opt.find("flight_strafe_longitudinal")
                if strafe_lon is not None:
                    exp_str = strafe_lon.get("exponent", "1.0")
                    try:
                        if float(exp_str) > 1.5:
                            report["anomalies"].append(
                                f"THRUSTERS: Expoente demasiado alto ({exp_str}) em flight_strafe_longitudinal na Manete (cria zona morta gigante nos propulsores)."
                            )
                    except ValueError:
                        pass
                    if strafe_lon.get("invert") != "1":
                        report["anomalies"].append(
                            "THRUSTERS: Falta invert='1' em flight_strafe_longitudinal na Manete (eixo Z invertido)."
                        )

        # 2. Avalia alinhamento de instâncias
        if stick_inst == "2" and throttle_inst == "1":
            report["is_swapped"] = True
            report["anomalies"].append("CRÍTICO: O Star Citizen trocou a Manete (js1) com o Manche (js2).")
        elif not stick_inst and not throttle_inst:
            report["anomalies"].append("AVISO: Nenhum joystick HOTAS reconhecido no cabeçalho de opções do Star Citizen.")

        # 3. Analisa conflitos de Thrusters e Eixos em spaceship_movement
        mov_map = root.find(".//actionmap[@name='spaceship_movement']")
        has_pitch = False
        has_roll = False
        has_thruster_axis = False

        if mov_map is not None:
            for action in mov_map.findall("action"):
                name = action.get("name", "")
                for rebind in action.findall("rebind"):
                    inp = (rebind.get("input", "") or "").strip()

                    if name == "v_pitch" and inp == "js1_y":
                        has_pitch = True
                    if name == "v_roll" and inp == "js1_x":
                        has_roll = True
                    if name in ("v_strafe_longitudinal", "v_throttle_abs") and inp in ("js2_z", "js2_rotz"):
                        has_thruster_axis = True

                    # BUG CRÍTICO DOS THRUSTERS: js2_rotz ligado a v_ifcs_speed_limiter_rel!
                    if name == "v_ifcs_speed_limiter_rel" and inp in ("js2_rotz", "js2_z"):
                        report["anomalies"].append(
                            f"BLOQUEIO DE THRUSTERS CRÍTICO: A alavanca principal da Manete ('{inp}') está ligada a 'v_ifcs_speed_limiter_rel' (Limitador Relativo), bloqueando a velocidade da nave em 0 m/s!"
                        )

                    if name == "v_roll" and inp.startswith("js2_"):
                        report["anomalies"].append(f"CONFLITO DE EIXO: v_roll está na Manete ('{inp}') em vez do Manche ('js1_x').")
                    if name == "v_pitch" and inp.startswith("js2_"):
                        report["anomalies"].append(f"CONFLITO DE EIXO: v_pitch está na Manete ('{inp}') em vez do Manche ('js1_y').")

        if not has_pitch:
            report["anomalies"].append("FALTA EIXO PRIMÁRIO: 'v_pitch' (Arfagem) não está mapeado para 'js1_y' (Manche) em spaceship_movement.")
        if not has_roll:
            report["anomalies"].append("FALTA EIXO PRIMÁRIO: 'v_roll' (Rolamento) não está mapeado para 'js1_x' (Manche).")
        if not has_thruster_axis:
            report["anomalies"].append("FALTA PROPULSÃO: Nenhum eixo de manete ('js2_z' / 'js2_rotz') ligado aos propulsores.")

        # 4. Verifica se spaceship_weapons existe
        wpn_map = root.find(".//actionmap[@name='spaceship_weapons']")
        if wpn_map is None:
            report["anomalies"].append("FALTA ARMAMENTO: Secção 'spaceship_weapons' ausente (Gatilhos Etapa 1 e 2 não mapeados).")

        # 5. Verifica se botões 29 ou 30 (Idle Cutoff) foram gravados por acidente
        for rebind in root.findall(".//rebind"):
            inp = (rebind.get("input", "") or "").strip()
            if inp in ("js2_button29", "js2_button30"):
                report["anomalies"].append(
                    f"BLOQUEIO IDLE CUTOFF: O detentor físico '{inp}' está mapeado diretamente no XML, o que bloqueia comandos quando a manete está em OFF."
                )

        if not report["is_swapped"] and not report["anomalies"]:
            report["healthy"] = True
            report["summary"] = "✅ Perfil 100% saudável! Thrusters, Manche (19B) e Manete (32B) sincronizados sem conflitos."
        else:
            report["healthy"] = False
            report["summary"] = f"⚠️ Detetados {len(report['anomalies'])} problemas que afetam os Thrusters / Controlos no Star Citizen."

    except Exception as e:
        report["summary"] = f"Erro ao analisar XML: {e}"

    return report


def create_backup(xml_path: str) -> Optional[str]:
    """Cria uma cópia de segurança com carimbo temporal antes de qualquer modificação."""
    if not os.path.exists(xml_path):
        return None
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    backup_path = f"{xml_path}.bak_{timestamp}"
    try:
        shutil.copy2(xml_path, backup_path)
        return backup_path
    except PermissionError:
        from config import get_app_dir
        local_profiles_dir = os.path.join(get_app_dir(), "profiles")
        os.makedirs(local_profiles_dir, exist_ok=True)
        local_backup = os.path.join(local_profiles_dir, f"actionmaps.xml.bak_{timestamp}")
        shutil.copy2(xml_path, local_backup)
        return local_backup
    except Exception as e:
        print(f"[ActionMapsFixer] Erro ao criar backup: {e}")
        return None


def _set_action_rebind(actionmap_elem: ET.Element, action_name: str, input_val: str):
    """Cria ou atualiza uma ação dentro de um <actionmap>."""
    act = actionmap_elem.find(f"action[@name='{action_name}']")
    if act is None:
        act = ET.SubElement(actionmap_elem, "action", {"name": action_name})
    reb = act.find("rebind")
    if reb is None:
        reb = ET.SubElement(act, "rebind", {"input": input_val})
    else:
        reb.set("input", input_val)


def _get_or_create_actionmap(profile_elem: ET.Element, map_name: str) -> ET.Element:
    """Obtém ou cria um bloco <actionmap name='...'>."""
    am = profile_elem.find(f"actionmap[@name='{map_name}']")
    if am is None:
        am = ET.SubElement(profile_elem, "actionmap", {"name": map_name})
    return am


def fix_actionmaps(xml_path: str, fix_roll_pitch: bool = True, allow_uac: bool = True) -> Tuple[bool, str]:
    """
    Repara completamente o actionmaps.xml do Star Citizen:
    1. Garante js1 = Manche (0402) e js2 = Manete (0404).
    2. Elimina o conflito de js2_rotz em v_ifcs_speed_limiter_rel que impedia os thrusters de acelerar.
    3. Configura os propulsores (v_strafe_longitudinal em js2_z e v_throttle_abs em js2_rotz) com invert='1' e exponent='1.0'.
    4. Configura o Limitador de Velocidade absoluto (v_speed_range_abs) na Roda Cinzenta Central (js2_slider1).
    5. Injeta o mapeamento completo de todas as teclas, hats e eixos do Manche e da Manete.
    """
    if not os.path.exists(xml_path):
        return False, f"Ficheiro não existe: {xml_path}"

    backup_file = create_backup(xml_path)
    if not backup_file:
        return False, (
            "Permissão de Administrador necessária para modificar o ficheiro do Star Citizen em 'C:\\Program Files\\...'.\n"
            "Execute o 'run.bat' (que agora solicita elevação UAC automaticamente) ou clique com o botão direito > 'Executar como Administrador'."
        )

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        profile = root.find("ActionProfiles")
        if profile is None:
            profile = root

        # 1. Corrige <options type="joystick"> para Manche (instance 1) e Manete (instance 2)
        opt_stick = None
        opt_throttle = None
        detected_xml_kit = "warthog"
        for opt in profile.findall("options[@type='joystick']"):
            prod = opt.get("Product", "") or ""
            is_stick, is_throttle, dev_kit = _classify_sc_joystick_product(prod)
            if is_stick and opt_stick is None:
                opt_stick = opt
                if dev_kit not in ("unknown", "generic"):
                    detected_xml_kit = dev_kit
            elif is_throttle and opt_throttle is None:
                opt_throttle = opt
                if dev_kit not in ("unknown", "generic"):
                    detected_xml_kit = dev_kit

        is_x56 = (detected_xml_kit == "saitek_x56")

        if opt_stick is not None:
            opt_stick.set("instance", "1")

        if opt_throttle is not None:
            opt_throttle.set("instance", "2")
            # Corrige opções de inversão e expoente dos Thrusters na Manete
            strafe_lon = opt_throttle.find("flight_strafe_longitudinal")
            if strafe_lon is None:
                strafe_lon = ET.SubElement(opt_throttle, "flight_strafe_longitudinal")
            strafe_lon.set("invert", "1")
            strafe_lon.set("exponent", "1.0")

            thr_abs = opt_throttle.find("flight_throttle_abs")
            if thr_abs is None:
                thr_abs = ET.SubElement(opt_throttle, "flight_throttle_abs")
            thr_abs.set("invert", "1")
            thr_abs.set("exponent", "1.0")

            spd_abs = opt_throttle.find("flight_move_speed_range_abs")
            if spd_abs is None:
                spd_abs = ET.SubElement(opt_throttle, "flight_move_speed_range_abs")
            spd_abs.set("invert", "1")

        # 2. Remove bindings acidentais nos botões de Cutoff (29 e 30) APENAS no Warthog
        # (No Logitech X56, os botões 29 e 30 são interruptores normais da base)
        if not is_x56:
            for rebind in profile.findall(".//rebind"):
                inp = (rebind.get("input", "") or "").strip()
                if inp in ("js2_button29", "js2_button30"):
                    rebind.set("input", "js2_ ")

        # 3. Aplica o Mapeamento Completo e Corrigido em todas as categorias do Star Citizen
        # 3.1 Movimento e Propulsores (spaceship_movement)
        am_mov = _get_or_create_actionmap(profile, "spaceship_movement")
        _set_action_rebind(am_mov, "v_pitch", "js1_y")
        _set_action_rebind(am_mov, "v_roll", "js1_x")
        if is_x56:
            # Logitech G / Saitek X56 Rhino:
            # Stick possui Twist Yaw (js1_rotz); Throttle usa X/Y para as duas alavancas,
            # slider1 para o rotativo F no polegar (Speed Limiter) e rotx/roty para o mini-stick do polegar!
            _set_action_rebind(am_mov, "v_yaw", "js1_rotz")
            _set_action_rebind(am_mov, "v_strafe_longitudinal", "js2_x")
            _set_action_rebind(am_mov, "v_throttle_abs", "js2_y")
            _set_action_rebind(am_mov, "v_speed_range_abs", "js2_slider1")
            _set_action_rebind(am_mov, "v_strafe_lateral", "js2_rotx")
            _set_action_rebind(am_mov, "v_strafe_vertical", "js2_roty")
        else:
            _set_action_rebind(am_mov, "v_strafe_lateral", "js2_x")
            _set_action_rebind(am_mov, "v_strafe_vertical", "js2_y")
            _set_action_rebind(am_mov, "v_strafe_longitudinal", "js2_z")
            _set_action_rebind(am_mov, "v_throttle_abs", "js2_rotz")
            _set_action_rebind(am_mov, "v_speed_range_abs", "js2_slider1")
        _set_action_rebind(am_mov, "v_strafe_longitudinal_invert", "js2_button12")
        _set_action_rebind(am_mov, "v_strafe_back", "js2_button12")
        _set_action_rebind(am_mov, "v_ifcs_speed_limiter_rel", "js2_ ")  # Liberta eixo da manete!
        _set_action_rebind(am_mov, "v_accel_range_rel", "js2_ ")
        _set_action_rebind(am_mov, "v_strafe_up", "js2_hat1_up")
        _set_action_rebind(am_mov, "v_strafe_down", "js2_hat1_down")
        _set_action_rebind(am_mov, "v_yaw_left", "js2_hat1_left")
        _set_action_rebind(am_mov, "v_yaw_right", "js2_hat1_right")
        _set_action_rebind(am_mov, "v_afterburner", "js2_button11")
        _set_action_rebind(am_mov, "v_space_brake", "js2_button8")
        _set_action_rebind(am_mov, "v_ifcs_toggle_cruise_control", "js2_button7")
        _set_action_rebind(am_mov, "v_ifcs_toggle_vector_decoupling", "js1_button4")
        _set_action_rebind(am_mov, "v_target_match_vel", "js2_button1")
        _set_action_rebind(am_mov, "v_toggle_landing_system", "js2_button25")
        _set_action_rebind(am_mov, "v_retract_landing_system", "js2_button22")
        _set_action_rebind(am_mov, "v_deploy_landing_system", "js2_ ")
        _set_action_rebind(am_mov, "v_vtol_toggle", "js2_button23")
        _set_action_rebind(am_mov, "v_toggle_vtol", "js2_button23")
        _set_action_rebind(am_mov, "v_atc_request", "js2_button21")

        # 3.2 Modos de Assento (seat_general)
        am_seat = _get_or_create_actionmap(profile, "seat_general")
        _set_action_rebind(am_seat, "v_toggle_quantum_mode", "js1_button5")
        _set_action_rebind(am_seat, "v_toggle_guns_mode", "js2_button10")
        _set_action_rebind(am_seat, "v_toggle_missile_mode", "js2_button26")
        _set_action_rebind(am_seat, "v_toggle_scan_mode", "js2_button3")
        _set_action_rebind(am_seat, "v_toggle_mining_mode", "js2_button5")
        _set_action_rebind(am_seat, "v_eject", "js2_button32")

        # 3.3 Geral da Nave (spaceship_general)
        am_gen = _get_or_create_actionmap(profile, "spaceship_general")
        _set_action_rebind(am_gen, "v_flightready", "js2_button20")
        _set_action_rebind(am_gen, "v_open_all_doors", "js2_button27")
        _set_action_rebind(am_gen, "v_close_all_doors", "js2_button15")
        _set_action_rebind(am_gen, "v_lock_all_doors", "js2_button28")

        # 3.4 Câmara (spaceship_view)
        am_view = _get_or_create_actionmap(profile, "spaceship_view")
        _set_action_rebind(am_view, "v_view_cycle_fwd", "js2_button4")
        _set_action_rebind(am_view, "v_view_freelook_mode", "js2_ ")

        # 3.5 Quantum Drive (spaceship_quantum)
        am_qd = _get_or_create_actionmap(profile, "spaceship_quantum")
        _set_action_rebind(am_qd, "v_toggle_qdrive_engagement", "js2_button9")

        # 3.6 Armas (spaceship_weapons)
        am_wpn = _get_or_create_actionmap(profile, "spaceship_weapons")
        _set_action_rebind(am_wpn, "v_attack1_group1", "js1_button1")
        _set_action_rebind(am_wpn, "v_attack1_group2", "js1_button6")
        _set_action_rebind(am_wpn, "v_weapon_cycle_aimmode", "js1_button3")

        # 3.7 Mísseis (spaceship_missiles)
        am_mis = _get_or_create_actionmap(profile, "spaceship_missiles")
        _set_action_rebind(am_mis, "v_weapon_toggle_launch_missile", "js1_button2")
        _set_action_rebind(am_mis, "v_weapon_cycle_missile_fwd", "js1_button16")
        _set_action_rebind(am_mis, "v_weapon_cycle_missile_back", "js1_button18")
        _set_action_rebind(am_mis, "v_weapon_increase_max_missiles", "js1_button19")
        _set_action_rebind(am_mis, "v_weapon_bombing_toggle_desired_impact_point_hold", "js2_button14")

        # 3.8 Contramedidas e Defesa (spaceship_defensive)
        am_def = _get_or_create_actionmap(profile, "spaceship_defensive")
        _set_action_rebind(am_def, "v_weapon_countermeasure_noise_launch", "js1_button15")
        _set_action_rebind(am_def, "v_weapon_countermeasure_decoy_burst_increase", "js1_button16")
        _set_action_rebind(am_def, "v_weapon_countermeasure_decoy_launch", "js1_button17")
        _set_action_rebind(am_def, "v_weapon_countermeasure_decoy_burst_decrease", "js1_button18")
        _set_action_rebind(am_def, "v_weapon_countermeasure_decoy_launch_panic", "js1_button19")
        _set_action_rebind(am_def, "v_shield_reset_level", "js1_button13")

        # 3.9 Targeting & Radar (spaceship_targeting, spaceship_targeting_advanced, spaceship_radar, spaceship_scanning)
        am_tgt = _get_or_create_actionmap(profile, "spaceship_targeting")
        _set_action_rebind(am_tgt, "v_target_lock_selected", "js1_button7")
        _set_action_rebind(am_tgt, "v_target_pin_selected", "js1_button10")

        am_tgta = _get_or_create_actionmap(profile, "spaceship_targeting_advanced")
        _set_action_rebind(am_tgta, "v_target_cycle_in_view_fwd", "js1_button7")
        _set_action_rebind(am_tgta, "v_target_cycle_in_view_reset", "js1_button7")
        _set_action_rebind(am_tgta, "v_target_cycle_hostile_fwd", "js1_button8")
        _set_action_rebind(am_tgta, "v_target_cycle_hostile_reset", "js1_button9")
        _set_action_rebind(am_tgta, "v_target_cycle_hostile_back", "js1_button10")
        _set_action_rebind(am_tgta, "v_target_cycle_all_fwd", "js1_button12")
        _set_action_rebind(am_tgta, "v_target_cycle_all_back", "js1_button14")

        am_rad = _get_or_create_actionmap(profile, "spaceship_radar")
        _set_action_rebind(am_rad, "v_invoke_ping", "js1_button11")
        _set_action_rebind(am_rad, "v_inc_ping_focus_angle", "js1_button12")
        _set_action_rebind(am_rad, "v_dec_ping_focus_angle", "js1_button14")

        am_scan = _get_or_create_actionmap(profile, "spaceship_scanning")
        _set_action_rebind(am_scan, "v_scanning_trigger_scan", "js1_button1")
        _set_action_rebind(am_scan, "v_inc_scan_focus_level", "js1_button11")
        _set_action_rebind(am_scan, "v_dec_scan_focus_level", "js1_button13")

        # 3.10 Mineração, Capacitor e Energia
        am_min = _get_or_create_actionmap(profile, "spaceship_mining")
        _set_action_rebind(am_min, "v_toggle_mining_laser_fire", "js1_button1")
        _set_action_rebind(am_min, "v_toggle_mining_laser_type", "js1_button2")
        _set_action_rebind(am_min, "v_mining_throttle", "js2_slider1")

        am_cap = _get_or_create_actionmap(profile, "vehicle_capacitor_assignment")
        _set_action_rebind(am_cap, "v_capacitor_assignment_engine_combined_increase_max", "js1_hat1_up")
        _set_action_rebind(am_cap, "v_capacitor_assignment_shield_combined_increase_max", "js1_hat1_right")
        _set_action_rebind(am_cap, "v_capacitor_assignment_weapon_combined_increase_max", "js1_hat1_left")
        _set_action_rebind(am_cap, "v_capacitor_assignment_reset", "js1_hat1_down")

        am_pwr = _get_or_create_actionmap(profile, "spaceship_power")
        _set_action_rebind(am_pwr, "v_power_toggle_thrusters", "js2_button16")
        _set_action_rebind(am_pwr, "v_power_set_thrusters_off", "js2_button18")
        _set_action_rebind(am_pwr, "v_power_toggle_weapons", "js2_button17")
        _set_action_rebind(am_pwr, "v_power_set_weapons_off", "js2_button19")
        _set_action_rebind(am_pwr, "v_power_toggle_shields", "js2_button24")

        am_lgt = _get_or_create_actionmap(profile, "lights_controller")
        _set_action_rebind(am_lgt, "v_lights", "js2_button13")
        _set_action_rebind(am_lgt, "v_toggle_cabin_lights", "js2_button14")
        _set_action_rebind(am_lgt, "v_lights_on", "js2_ ")
        _set_action_rebind(am_lgt, "v_lights_off", "js2_ ")

        am_hud = _get_or_create_actionmap(profile, "spaceship_hud")
        _set_action_rebind(am_hud, "visor_wipe", "js2_button31")

        am_voip = _get_or_create_actionmap(profile, "player_input_optical_tracking")
        _set_action_rebind(am_voip, "foip_pushtotalk", "js2_button2")

        # Guarda sempre uma cópia local reparada em profiles/actionmaps_REPARADO.xml
        from config import get_app_dir
        local_profiles_dir = os.path.join(get_app_dir(), "profiles")
        os.makedirs(local_profiles_dir, exist_ok=True)
        local_repaired = os.path.join(local_profiles_dir, "actionmaps_REPARADO.xml")
        tree.write(local_repaired, encoding="utf-8", xml_declaration=True)

        # Salva o ficheiro XML corrigido diretamente no Star Citizen
        tree.write(xml_path, encoding="utf-8", xml_declaration=True)
        return True, (
            f"✅ Reparado com sucesso! Backup salvo em {os.path.basename(backup_file)}.\n"
            "• Conflito de Thrusters (js2_rotz vs Speed Limiter) eliminado!\n"
            "• Propulsores (Z e Rz), Limitador (Slider 1), Manche (19B) e Manete (32B) 100% mapeados!"
        )

    except PermissionError:
        if allow_uac:
            uac_ok, uac_msg = copy_file_with_uac(local_repaired, xml_path)
            if uac_ok:
                return True, (
                    f"✅ Reparado com sucesso (via permissão Admin UAC)! Backup salvo em {os.path.basename(backup_file)}.\n"
                    "• Conflito de Thrusters eliminado e controlos aplicados diretamente ao actionmaps.xml!"
                )
            return False, (
                f"Permissão de Administrador necessária para gravar em 'C:\\Program Files\\...' ({uac_msg}).\n"
                f"✅ Uma cópia 100% reparada do teu actionmaps.xml foi guardada em:\n{local_repaired}"
            )
        return False, (
            f"Permissão de Administrador necessária para gravar em '{xml_path}'.\n"
            f"Cópia local guardada em: {local_repaired}"
        )
    except Exception as e:
        return False, f"Erro ao aplicar correções: {e}"


def list_backups(xml_path: str) -> list[str]:
    """Retorna lista de cópias de segurança existentes para o actionmaps."""
    folder = os.path.dirname(xml_path)
    base_name = os.path.basename(xml_path)
    if not os.path.exists(folder):
        return []
    backups = []
    for f in os.listdir(folder):
        if f.startswith(f"{base_name}.bak_"):
            backups.append(os.path.join(folder, f))
    backups.sort(reverse=True)
    return backups


def restore_backup(backup_path: str, target_xml_path: str) -> Tuple[bool, str]:
    """Restaura uma cópia de segurança selecionada."""
    if not os.path.exists(backup_path):
        return False, "Ficheiro de backup não encontrado."
    try:
        shutil.copy2(backup_path, target_xml_path)
        return True, f"Backup restaurado com sucesso a partir de {os.path.basename(backup_path)}"
    except Exception as e:
        return False, f"Falha ao restaurar backup: {e}"



def apply_axis_calibration_to_xml(xml_path: str, axis_cal: dict) -> tuple[bool, str]:
    """
    Aplica as curvas individuais (exponent), saturação e zonas mortas anti-drift
    (deadzone + compensação de center_offset) dos eixos X/Y/Z e mini-sticks analógicos
    (slew_x/slew_y e stick_rx/stick_ry) diretamente no actionmaps.xml do Star Citizen.
    """
    if not xml_path or not os.path.exists(xml_path):
        return False, "Ficheiro actionmaps.xml do Star Citizen não encontrado."

    def _effective_dz(cfg: dict) -> float:
        dz = max(0.0, min(50.0, float(cfg.get("deadzone", 3) or 0)))
        off = abs(float(cfg.get("center_offset", 0.0) or 0.0))
        return max(0.0, min(0.55, (dz + off) / 100.0))

    try:
        create_backup(xml_path)
        tree = ET.parse(xml_path)
        root = tree.getroot()
        profile = root.find(".//ActionProfiles") or root

        # Encontra <options type="joystick" instance="1"> (Stick) e instance="2" (Throttle / Slew)
        opt_stick = None
        opt_thr = None
        for opt in profile.findall("options[@type='joystick']"):
            inst = opt.get("instance")
            if inst == "1":
                opt_stick = opt
            elif inst == "2":
                opt_thr = opt
        if opt_stick is None:
            opt_stick = ET.SubElement(profile, "options", {"type": "joystick", "instance": "1"})

        axis_tag_map = {
            "x": "flight_move_roll",
            "y": "flight_move_pitch",
            "z": "flight_move_yaw",
        }

        for ax_key, xml_tag in axis_tag_map.items():
            cfg = axis_cal.get(ax_key)
            if not isinstance(cfg, dict):
                continue
            el = opt_stick.find(xml_tag)
            if el is None:
                el = ET.SubElement(opt_stick, xml_tag)

            ctype = str(cfg.get("curve_type", "expo"))
            exp_val = 1.0 if ctype == "linear" else max(1.0, min(3.5, float(cfg.get("exponent", 1.8))))
            dz_val = _effective_dz(cfg)
            sat_val = max(0.50, min(1.0, float(cfg.get("saturation", 100) or 100) / 100.0))
            inv_val = "1" if cfg.get("invert", False) else "0"

            el.set("exponent", f"{exp_val:.2f}")
            el.set("deadzone", f"{dz_val:.3f}")
            el.set("saturation", f"{sat_val:.2f}")
            el.set("invert", inv_val)

        def _write_deviceoptions(prod_name: str, hw_map: dict):
            if not prod_name:
                return
            dev_opt = None
            for dopt in profile.findall("deviceoptions"):
                if (dopt.get("name") or "").strip() == prod_name:
                    dev_opt = dopt
                    break
            if dev_opt is None:
                dev_opt = ET.SubElement(profile, "deviceoptions", {"name": prod_name})
            for ax_key, hw_input in hw_map.items():
                cfg = axis_cal.get(ax_key)
                if not isinstance(cfg, dict):
                    continue
                dz_val = _effective_dz(cfg)
                sat_val = max(0.50, min(1.0, float(cfg.get("saturation", 100) or 100) / 100.0))
                opt_el = None
                for o in dev_opt.findall("option"):
                    if o.get("input") == hw_input:
                        opt_el = o
                        break
                if opt_el is None:
                    opt_el = ET.SubElement(dev_opt, "option", {"input": hw_input})
                opt_el.set("deadzone", f"{dz_val:.3f}")
                opt_el.set("saturation", f"{sat_val:.2f}")

        # Aplica deadzone anti-drift de hardware para o Stick (X, Y, Twist Z, Mini-Stick Rx/Ry)
        stick_prod = (opt_stick.get("Product") or "").strip()
        _write_deviceoptions(stick_prod, {
            "x": "x", "y": "y", "z": "rotz",
            "stick_rx": "rotx", "stick_ry": "roty",
        })

        # Aplica deadzone anti-drift de hardware para o Mini-Stick Slew da Manete (js2 x/y)
        if opt_thr is not None:
            thr_prod = (opt_thr.get("Product") or "").strip()
            _write_deviceoptions(thr_prod, {"slew_x": "x", "slew_y": "y"})

        from config import get_app_dir
        local_profiles_dir = os.path.join(get_app_dir(), "profiles")
        os.makedirs(local_profiles_dir, exist_ok=True)
        local_cal = os.path.join(local_profiles_dir, "actionmaps_CALIBRADO.xml")
        tree.write(local_cal, encoding="utf-8", xml_declaration=False)
        try:
            tree.write(xml_path, encoding="utf-8", xml_declaration=False)
        except PermissionError:
            uac_ok, uac_msg = copy_file_with_uac(local_cal, xml_path)
            if not uac_ok:
                return False, f"Sem permissão de escrita em actionmaps.xml ({uac_msg}). Cópia guardada em: {local_cal}"
        return True, (
            f"Curvas e Anti-Drift Analógico aplicados ao Star Citizen XML "
            f"(X:{axis_cal.get('x',{}).get('deadzone',3)}% | Y:{axis_cal.get('y',{}).get('deadzone',3)}% | "
            f"Z:{axis_cal.get('z',{}).get('deadzone',4)}% | Slew:{axis_cal.get('slew_x',{}).get('deadzone',10)}%)."
        )
    except Exception as e:
        return False, f"Erro ao aplicar curvas ao XML: {e}"
