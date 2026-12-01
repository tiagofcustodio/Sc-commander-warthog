"""
Scanner & Gestor de Conflitos RGB (Teclados, Ratos/Tapetes, Joysticks/HOTAS & Monitores)
v6.4.4 — Inspeciona processos ativos, serviços do Windows e a Iluminação Dinâmica do Windows 11
para descobrir exatamente que aplicações estão a controlar ou competir pelas luzes dos teclados
e joysticks, permitindo aos utilizadores desativá-las facilmente com 1 clique ou instruções claras.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any

try:
    import psutil
except Exception:
    psutil = None

try:
    import winreg
except Exception:
    winreg = None


# Catálogo verificado de controladores RGB de Teclados, Joysticks/HOTAS e Monitores.
# IMPORTANTE: Apenas IDs desta lista branca podem ser parados/fechados pelo botão "Parar / Desativar".
RGB_CONFLICT_CATALOG: list[dict[str, Any]] = [
    # --- TECLADOS / PERIFÉRICOS RAZER & MULTI-MARCA ---
    {
        "id": "razer_synapse",
        "name": "Razer Synapse 3 / 4 & Chroma SDK",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / Tapete Razer",
        "severity": "high",
        "processes": (
            "razer synapse 3.exe",
            "razer synapse.exe",
            "razerappengine.exe",
            "razer central.exe",
            "razercentralservice.exe",
            "razersynapseservice.exe",
            "razer synapse service process.exe",
            "rzchromastreamserver.exe",
            "rzsdkserver.exe",
            "rzsdkservice.exe",
            "gmservice.exe",
            "razer game manager service.exe",
        ),
        "services": (
            "Razer Synapse Service",
            "Razer Chroma SDK Server",
            "Razer Chroma SDK Service",
            "Razer Chroma Stream Server",
            "Razer Game Manager Service",
            "RzActionSvc",
        ),
        "tip": (
            "Com o SC COMMANDER em 'USB HID Direto', o Razer Synapse compete pelas cores do teclado/tapete. "
            "Fecha o Synapse no ícone do relógio (Sair de todas as apps) ou clica em 'Parar Agora' para controlo exclusivo."
        ),
        "can_stop": True,
    },
    {
        "id": "wallpaper_engine",
        "name": "Wallpaper Engine (Plugin LED / Chroma)",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / LEDs",
        "severity": "high",
        "processes": (
            "wallpaper64.exe",
            "wallpaper32.exe",
            "wallpaperservice64.exe",
            "wallpaperservice32.exe",
        ),
        "services": (),
        "tip": (
            "O plugin LED do Wallpaper Engine rouba constantemente as luzes do teclado/tapete. "
            "Desativa em: Wallpaper Engine ➔ Definições ➔ Plugins ➔ desmarcar 'Plugin LED (iCUE & Chroma SDK)'."
        ),
        "can_stop": True,
    },
    {
        "id": "signalrgb",
        "name": "SignalRGB",
        "scope": "all",
        "scope_label": "🌐 Todos (Teclados / Ratos / LEDs)",
        "severity": "high",
        "processes": (
            "signalrgb.exe",
            "signalrgbcore.exe",
            "signalrgblauncher.exe",
            "whirlwindfx.exe",
        ),
        "services": ("SignalRGB",),
        "tip": (
            "O SignalRGB toma controlo USB exclusivo de todos os teclados, tapetes e LEDs. "
            "Fecha-o ou desativa o dispositivo específico em SignalRGB ➔ Devices enquanto usas o SC COMMANDER."
        ),
        "can_stop": True,
    },
    {
        "id": "openrgb",
        "name": "OpenRGB",
        "scope": "all",
        "scope_label": "🌐 Todos (Teclados / Periféricos)",
        "severity": "medium",
        "processes": ("openrgb.exe",),
        "services": (),
        "tip": (
            "O OpenRGB acede diretamente ao barramento USB dos teclados e periféricos RGB. "
            "Fecha o OpenRGB (ou desativa efeitos contínuos lá) se estiveres a usar USB HID Direto."
        ),
        "can_stop": True,
    },
    {
        "id": "msi_mystic_light",
        "name": "MSI Center / Mystic Light",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / Motherboard RGB",
        "severity": "high",
        "processes": (
            "mystic_light_service.exe",
            "lightkeeperservice.exe",
            "msi.centralserver.exe",
            "ledkeeper2.exe",
            "ledkeeper.exe",
            "msi.terminalserver.exe",
        ),
        "services": (
            "MSI_Central_Service",
            "LightKeeperService",
            "LEDKeeper2",
        ),
        "tip": (
            "Em MSI Center ➔ Mystic Light ➔ Definições (⚙️), desativa 'Sincronizar com Razer Chroma / Terceiros' "
            "e 'Sobrescrever software de iluminação de terceiros'."
        ),
        "can_stop": True,
    },
    {
        "id": "corsair_icue",
        "name": "Corsair iCUE",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / Periféricos RGB",
        "severity": "medium",
        "processes": (
            "icue.exe",
            "corsair.service.exe",
            "icuedevicepluginhost.exe",
            "corsairllaccess64.exe",
        ),
        "services": ("CorsairService", "CorsairLLAService"),
        "tip": (
            "Em Corsair iCUE ➔ Definições ➔ Integrações de Software e Jogos, desativa integrações externas "
            "ou fecha o iCUE se estiver a competir pelas luzes."
        ),
        "can_stop": True,
    },
    {
        "id": "asus_armoury_crate",
        "name": "ASUS Armoury Crate / Aura Sync",
        "scope": "all",
        "scope_label": "🌐 Teclados / LampArray / Aura",
        "severity": "high",
        "processes": (
            "lightingservice.exe",
            "armourycrate.service.exe",
            "armourycrate.usersessionhelper.exe",
            "aacambienthal.exe",
            "rog_live_service.exe",
            "asus_framework.exe",
        ),
        "services": (
            "LightingService",
            "ArmouryCrateService",
            "ROG Live Service",
        ),
        "tip": (
            "O serviço ASUS LightingService/Aura compete por dispositivos USB HID LampArray e Chroma. "
            "Desativa 'Aura Sync' para periféricos ou para o serviço abaixo."
        ),
        "can_stop": True,
    },
    {
        "id": "gigabyte_rgb",
        "name": "Gigabyte Control Center / RGB Fusion",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / LEDs RGB",
        "severity": "medium",
        "processes": ("gcc.exe", "rgbfusion.exe", "selledv2.exe", "gbt_rgb_sync.exe"),
        "services": ("GBT_RGB_Sync",),
        "tip": "Desativa a sincronização de periféricos no Gigabyte Control Center / RGB Fusion.",
        "can_stop": True,
    },
    {
        "id": "steelseries_gg",
        "name": "SteelSeries GG / Prism RGB",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / Periféricos RGB",
        "severity": "medium",
        "processes": ("steelseriesgg.exe", "steelseriesggclient.exe", "steelseriesprism.exe"),
        "services": (),
        "tip": "Desativa o módulo Prism / Apps RGB dentro do SteelSeries GG se estiver a sobrepor cores.",
        "can_stop": True,
    },
    {
        "id": "hyperx_ngenuity",
        "name": "HyperX NGENUITY",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / LampArray",
        "severity": "medium",
        "processes": ("ngenuity2helper.exe", "hyperx_ngenuity.exe"),
        "services": (),
        "tip": "Fecha o HyperX NGENUITY se estiver a competir por dispositivos USB HID LampArray.",
        "can_stop": True,
    },
    {
        "id": "roccat_swarm",
        "name": "ROCCAT / Turtle Beach Swarm",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / AIMO RGB",
        "severity": "medium",
        "processes": ("roccat_swarm_monitor.exe", "swarm_ii.exe"),
        "services": (),
        "tip": "Desativa a iluminação AIMO / Swarm caso esteja a interferir com o teclado.",
        "can_stop": True,
    },
    {
        "id": "nzxt_cam",
        "name": "NZXT CAM",
        "scope": "keyboard",
        "scope_label": "⌨️ LEDs / Controlador USB",
        "severity": "medium",
        "processes": ("nzxt cam.exe", "cam_helper.exe"),
        "services": (),
        "tip": "Verifica a secção Lighting do NZXT CAM caso note piscar em dispositivos USB.",
        "can_stop": True,
    },
    {
        "id": "artemis_aurora",
        "name": "Artemis RGB / Aurora RGB",
        "scope": "all",
        "scope_label": "🌐 Todos (Controlador RGB Externo)",
        "severity": "high",
        "processes": ("artemis.ui.windows.exe", "aurora.exe"),
        "services": (),
        "tip": "Artemis/Aurora ligam-se diretamente ao Razer SDK e Logitech LED SDK; fecha-os ao usar o SC COMMANDER.",
        "can_stop": True,
    },
    {
        "id": "oem_rgb_suite",
        "name": "AlienFX / OMEN Light Studio / ASRock Polychrome",
        "scope": "keyboard",
        "scope_label": "⌨️ Teclado / LEDs OEM",
        "severity": "medium",
        "processes": (
            "awcc.exe",
            "awcc.background.server.exe",
            "omenlightstudio.exe",
            "hpomenlightstudio.exe",
            "asrpolychromergb.exe",
            "asrled.exe",
            "glorious core.exe",
        ),
        "services": ("AWCCService",),
        "tip": "Desativa a sincronização de iluminação de periféricos/teclado na app do fabricante.",
        "can_stop": True,
    },
    # --- JOYSTICKS & HOTAS (LOGITECH X56, SAITEK, WARTHOG, VIRPIL, VKB, WINWING) ---
    {
        "id": "logitech_x56_software",
        "name": "Logitech / Saitek X56 H.O.T.A.S. Software & DirectOutput",
        "scope": "joystick",
        "scope_label": "🕹️ Joystick / Manete X56",
        "severity": "high",
        "processes": (
            "h.o.t.a.s.exe",
            "x56_hotas.exe",
            "x56_profiler.exe",
            "profileru.exe",
            "saismarttechnology.exe",
            "stsd.exe",
            "directoutputservice.exe",
            "saitekdirectoutput.exe",
        ),
        "services": (
            "DirectOutput",
            "SaiSsd",
            "Saitek DirectOutput",
        ),
        "tip": (
            "O software/serviço oficial do Logitech X56 repõe a cor fixa do perfil no Manche/Manete e pode bloquear "
            "as atualizações RGB do SC COMMANDER! Fecha o software X56 (o SC COMMANDER controla os LEDs do X56 por USB HID Direto)."
        ),
        "can_stop": True,
    },
    {
        "id": "logitech_ghub",
        "name": "Logitech G HUB (LIGHTSYNC)",
        "scope": "all",
        "scope_label": "🕹️⌨️ Joystick & Teclado Logitech",
        "severity": "high",
        "processes": (
            "lghub.exe",
            "lghub_agent.exe",
            "lghub_system_tray.exe",
            "lghub_updater.exe",
        ),
        "services": ("LGHUBUpdaterService",),
        "tip": (
            "O Logitech G HUB pode assumir o controlo LIGHTSYNC de teclados/ratos e dispositivos Logitech/Saitek. "
            "Desativa 'Permitir que jogos e apps controlem a iluminação' apenas se conflituar, ou fecha o G HUB."
        ),
        "can_stop": True,
    },
    {
        "id": "logitech_lgs",
        "name": "Logitech Gaming Software (LGS)",
        "scope": "all",
        "scope_label": "🕹️⌨️ Joystick & Teclado Logitech",
        "severity": "medium",
        "processes": ("lcore.exe",),
        "services": (),
        "tip": "O Logitech Gaming Software antigo controla LEDs de periféricos Logitech; fecha-o se competir pelas luzes.",
        "can_stop": True,
    },
    {
        "id": "thrustmaster_target",
        "name": "Thrustmaster T.A.R.G.E.T. (Warthog / HOTAS)",
        "scope": "joystick",
        "scope_label": "🕹️ Joystick / Manete Warthog",
        "severity": "high",
        "processes": (
            "targetgui.exe",
            "targetscripteditor.exe",
            "tmfastservice.exe",
        ),
        "services": ("FASTService",),
        "tip": (
            "O Thrustmaster T.A.R.G.E.T. combina o Warthog num dispositivo virtual e assume os 5 LEDs + Backlight da manete. "
            "Fecha o T.A.R.G.E.T. para o SC COMMANDER controlar os LEDs e interruptores diretamente."
        ),
        "can_stop": True,
    },
    {
        "id": "hotas_led_tools",
        "name": "WinWing SimAppPro / SPAD.neXt / VPC / VKB Tool",
        "scope": "joystick",
        "scope_label": "🕹️ Joystick / Painéis HOTAS",
        "severity": "medium",
        "processes": (
            "simapppro.exe",
            "spad.next.exe",
            "vpc_joy_setup.exe",
            "vpc_link_tool.exe",
            "vkbdevcfg-c.exe",
        ),
        "services": (),
        "tip": "Estas ferramentas controlam LEDs e backlight de joysticks/HOTAS em paralelo; desativa o controlo de LEDs nelas se houver conflito.",
        "can_stop": True,
    },
    # --- MONITORES AMBILIGHT / AMBIGLOW ---
    {
        "id": "philips_evnia_center",
        "name": "Philips Evnia Precision Center / SmartControl",
        "scope": "monitor",
        "scope_label": "🖥️ Monitor Philips Evnia",
        "severity": "high",
        "processes": (
            "evnia precision center.exe",
            "evniaserve.exe",
            "smartcontrol.exe",
        ),
        "services": (),
        "tip": (
            "O Evnia Precision Center repõe o modo Ambiglow do monitor. "
            "Fecha-o (ou desativa Ambiglow lá) para o SC COMMANDER controlar as luzes traseiras sem interferências."
        ),
        "can_stop": True,
    },
    {
        "id": "philips_hue_sync",
        "name": "Philips Hue Sync",
        "scope": "monitor",
        "scope_label": "🖥️ Philips Hue / Ambilight",
        "severity": "medium",
        "processes": ("huesync.exe",),
        "services": (),
        "tip": "Para a sincronização no Philips Hue Sync enquanto o SC COMMANDER controla o grupo Hue.",
        "can_stop": True,
    },
]

_CATALOG_BY_ID: dict[str, dict[str, Any]] = {entry["id"]: entry for entry in RGB_CONFLICT_CATALOG}


def _check_windows_dynamic_lighting() -> dict[str, Any]:
    """Verifica no registo do Windows 11 se a Iluminação Dinâmica (LampArray OS) está ligada."""
    enabled = False
    reg_val = None
    if winreg is not None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Lighting") as k:
                val, _ = winreg.QueryValueEx(k, "AmbientLightingEnabled")
                reg_val = int(val or 0)
                enabled = (reg_val != 0)
        except Exception:
            pass
    return {"enabled": enabled, "raw_value": reg_val}


def disable_windows_dynamic_lighting() -> tuple[bool, str]:
    """Desativa a Iluminação Dinâmica do Windows 11 (HKCU\\Software\\Microsoft\\Lighting\\AmbientLightingEnabled = 0)."""
    if sys.platform != "win32" or winreg is None:
        return False, "Função disponível apenas no Windows."
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Lighting") as k:
            winreg.SetValueEx(k, "AmbientLightingEnabled", 0, winreg.REG_DWORD, 0)
        return True, (
            "Iluminação Dinâmica do Windows desativada (AmbientLightingEnabled = 0)! "
            "O SC COMMANDER pode agora controlar dispositivos USB HID LampArray sem interferência do Windows."
        )
    except Exception as e:
        return False, f"Não foi possível alterar o registo do Windows: {e}"


def open_windows_lighting_settings() -> tuple[bool, str]:
    """Abre diretamente as Definições de Iluminação Dinâmica do Windows 11."""
    if sys.platform != "win32":
        return False, "Disponível apenas no Windows."
    try:
        os.startfile("ms-settings:personalization-lighting")
        return True, "A abrir Definições ➔ Personalização ➔ Iluminação Dinâmica..."
    except Exception as e:
        return False, f"Não foi possível abrir as definições do Windows: {e}"


def _list_running_windows_services() -> dict[str, dict[str, str]]:
    """Lista serviços Windows em execução (mapa nome_lower -> {name, display_name, status})."""
    out: dict[str, dict[str, str]] = {}
    if psutil is None or not hasattr(psutil, "win_service_iter"):
        return out
    try:
        for svc in psutil.win_service_iter():
            try:
                status = (svc.status() or "").lower()
                if status in ("running", "start_pending"):
                    nm = svc.name()
                    out[nm.lower()] = {
                        "name": nm,
                        "display_name": svc.display_name() or nm,
                        "status": status,
                    }
            except Exception:
                continue
    except Exception:
        pass
    return out


def scan_rgb_controllers() -> dict[str, Any]:
    """
    Faz uma verificação completa ao PC (processos, serviços Windows e Iluminação Dinâmica Win11)
    para identificar TUDO o que está a controlar luzes de teclados, tapetes, joysticks/HOTAS e monitores.
    """
    scanned_at = time.strftime("%H:%M:%S")
    running_procs: dict[str, list[int]] = {}
    if psutil is not None:
        for p in psutil.process_iter(["pid", "name"]):
            try:
                nm = (p.info.get("name") or "").strip().lower()
                pid = int(p.info.get("pid") or 0)
                if nm and pid > 0:
                    running_procs.setdefault(nm, []).append(pid)
            except Exception:
                continue

    running_svcs = _list_running_windows_services()
    conflicts: list[dict[str, Any]] = []

    for entry in RGB_CONFLICT_CATALOG:
        matched_procs: list[str] = []
        matched_pids: list[int] = []
        for pname in entry["processes"]:
            pl = pname.lower()
            if pl in running_procs:
                matched_procs.append(pname)
                matched_pids.extend(running_procs[pl])

        matched_svcs: list[str] = []
        for sname in entry.get("services") or ():
            sl = sname.lower()
            if sl in running_svcs:
                matched_svcs.append(running_svcs[sl]["name"])

        if matched_procs or matched_svcs:
            primary_proc = matched_procs[0] if matched_procs else f"Serviço: {matched_svcs[0]}"
            conflicts.append({
                "id": entry["id"],
                "name": entry["name"],
                "scope": entry["scope"],
                "scope_label": entry["scope_label"],
                "severity": entry["severity"],
                "process": primary_proc,
                "processes": matched_procs,
                "pids": sorted(set(matched_pids)),
                "services": matched_svcs,
                "tip": entry["tip"],
                "can_stop": bool(entry.get("can_stop", True)),
                "kind": "app",
            })

    # Verifica Iluminação Dinâmica do Windows 11
    wdl = _check_windows_dynamic_lighting()
    if wdl["enabled"]:
        conflicts.append({
            "id": "windows_dynamic_lighting",
            "name": "Windows 11 Dynamic Lighting (Iluminação Dinâmica)",
            "scope": "all",
            "scope_label": "🌐 Teclados / Monitores LampArray",
            "severity": "high",
            "process": "Windows 11 (Registo)",
            "processes": [],
            "pids": [],
            "services": [],
            "tip": (
                "A Iluminação Dinâmica do Windows 11 sobrepõe-se a teclados Razer V3/V4 e monitores Philips Evnia. "
                "Clica em 'Desativar no Windows' ou vai a Definições ➔ Personalização ➔ Iluminação Dinâmica."
            ),
            "can_stop": True,
            "kind": "windows_setting",
        })

    # Ordena: alta severidade primeiro, depois por nome
    conflicts.sort(key=lambda c: (0 if c["severity"] == "high" else 1, c["name"].lower()))

    kb_list = [c for c in conflicts if c["scope"] in ("keyboard", "all")]
    joy_list = [c for c in conflicts if c["scope"] in ("joystick", "all")]
    mon_list = [c for c in conflicts if c["scope"] in ("monitor", "all")]

    return {
        "scanned_at": scanned_at,
        "total_conflicts": len(conflicts),
        "conflicts": conflicts,
        "summary": {
            "keyboard_count": len(kb_list),
            "joystick_count": len(joy_list),
            "monitor_count": len(mon_list),
            "keyboard_clear": len(kb_list) == 0,
            "joystick_clear": len(joy_list) == 0,
            "monitor_clear": len(mon_list) == 0,
        },
        "windows_dynamic_lighting_enabled": wdl["enabled"],
        "is_admin": _is_running_as_admin(),
    }


def _is_running_as_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def stop_rgb_conflict(conflict_id: str) -> tuple[bool, str]:
    """
    Desativa ou para de forma segura um conflito RGB conhecido (apenas IDs da lista branca RGB_CONFLICT_CATALOG
    ou 'windows_dynamic_lighting'). Nunca toca em processos críticos do Windows.
    """
    cid = str(conflict_id or "").strip().lower()
    if cid == "windows_dynamic_lighting":
        return disable_windows_dynamic_lighting()

    entry = _CATALOG_BY_ID.get(cid)
    if not entry:
        return False, f"Controlador '{cid}' não reconhecido na lista segura."

    stopped_svcs: list[str] = []
    failed_svcs: list[str] = []
    for svc_name in entry.get("services") or ():
        try:
            res = subprocess.run(
                ["sc", "stop", svc_name],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode == 0:
                stopped_svcs.append(svc_name)
            else:
                # 1062 = serviço já parado (não é erro)
                out_txt = f"{res.stdout} {res.stderr}"
                if "1062" not in out_txt and "1060" not in out_txt:
                    failed_svcs.append(svc_name)
        except Exception:
            failed_svcs.append(svc_name)

    killed_procs: list[str] = []
    denied_procs: list[str] = []
    target_names = {p.lower() for p in entry.get("processes") or ()}

    if psutil is not None and target_names:
        to_wait = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                nm = (proc.info.get("name") or "").strip().lower()
                if nm in target_names:
                    proc.terminate()
                    to_wait.append((proc, nm))
            except psutil.AccessDenied:
                denied_procs.append(proc.info.get("name") or "?")
            except Exception:
                continue

        if to_wait:
            gone, alive = psutil.wait_procs([p for p, _ in to_wait], timeout=1.5)
            for p in gone:
                try:
                    killed_procs.append(p.name())
                except Exception:
                    pass
            for p in alive:
                try:
                    p.kill()
                    killed_procs.append(p.name())
                except psutil.AccessDenied:
                    denied_procs.append(p.name())
                except Exception:
                    pass

    parts = []
    if stopped_svcs:
        parts.append(f"Serviços parados: {', '.join(stopped_svcs)}")
    if killed_procs:
        uniq = sorted(set(killed_procs))
        parts.append(f"Processos encerrados: {', '.join(uniq)}")

    if parts:
        msg = f"{entry['name']} desativado! " + " • ".join(parts)
        if denied_procs or failed_svcs:
            msg += " (alguns sub-serviços protegidos podem precisar de ser fechados na própria app)."
        return True, msg

    if denied_procs or failed_svcs:
        return False, (
            f"Acesso negado ao parar {entry['name']} (executa o SC COMMANDER como Administrador ou fecha a app no ícone do relógio)."
        )
    return True, f"{entry['name']} já não estava em execução."
