"""
Main Entry Point - Star Citizen Warthog Commander
Suporta modo gráfico interativo (GUI) e modo CLI / Daemon para automações.
"""

import os
import sys
import argparse

# Configura saída UTF-8 segura no Windows (e suporta executável sem consola)
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
elif hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
elif hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from actionmaps_fixer import (
    find_sc_live_dir,
    get_actionmaps_path,
    get_mappings_dir,
    diagnose_actionmaps,
    fix_actionmaps
)
from profile_generator import write_profile_to_sc
from config import load_config
from dinput_reader import WarthogDeviceWatcher
from switch_engine import SwitchEngine
import time

def parse_args():
    parser = argparse.ArgumentParser(
        description="SC COMMANDER — Controlo HOTAS/HOSAS, Telemetria gRPC, Luzes RGB/Ambilight e Inventário para Star Citizen."
    )
    parser.add_argument("--legacy-gui", action="store_true", help="Inicia a interface clássica Tkinter")
    parser.add_argument("--diagnose", action="store_true", help="Executa diagnóstico rápido do Star Citizen na consola")
    parser.add_argument("--fix-ids", action="store_true", help="Corrige a inversão de IDs e eixos no actionmaps.xml")
    parser.add_argument("--install-profile", action="store_true", help="Instala layout_warthog_sc_fixed.xml na pasta mappings do SC")
    parser.add_argument("--generate-3d", action="store_true", help="Gera o diagrama Ultra-HD e os modelos 3D (.STL / .SVG) da Manete Dupla")
    parser.add_argument("--daemon", action="store_true", help="Executa o motor de tradução de interruptores em modo serviço (headless)")
    return parser.parse_args()

def _ensure_admin_privileges(args) -> None:
    """Garante execução elevada como Administrador no Windows (essencial para USB HID Direto e prioridade sobre outras apps)."""
    if sys.platform != "win32" or args.diagnose:
        return
    try:
        import ctypes
        if ctypes.windll.shell32.IsUserAnAdmin():
            return
        if os.environ.get("SC_COMMANDER_ELEVATION_TRIED") == "1":
            return
        os.environ["SC_COMMANDER_ELEVATION_TRIED"] = "1"
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = " ".join(f'"{a}"' for a in sys.argv[1:])
        else:
            exe = sys.executable
            params = " ".join(f'"{a}"' for a in sys.argv)
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, os.getcwd(), 1)
        if rc > 32:
            sys.exit(0)
    except Exception:
        pass


def main():
    args = parse_args()
    _ensure_admin_privileges(args)
    config = load_config()
    sc_live = find_sc_live_dir(config.get("star_citizen_live_path"))

    if args.diagnose:
        print("\n================ DIAGNÓSTICO STAR CITIZEN ================")
        if not sc_live:
            print("❌ Pasta LIVE do Star Citizen não foi encontrada.")
            sys.exit(1)
        xml_path = get_actionmaps_path(sc_live)
        print(f"Diretório LIVE: {sc_live}")
        print(f"ActionMaps: {xml_path}")
        report = diagnose_actionmaps(xml_path)
        print(f"Status: {report['summary']}")
        for inst, inf in report["instances"].items():
            print(f"  • Dispositivo js{inst}: {inf['product']}")
        if report["anomalies"]:
            print("\nAnomalias Encontradas:")
            for a in report["anomalies"]:
                print(f"  - {a}")
        print("==========================================================\n")
        sys.exit(0)

    if args.fix_ids:
        print("\n[ActionMaps Fixer] A verificar e corrigir actionmaps.xml...")
        if not sc_live:
            print("❌ Pasta LIVE do Star Citizen não encontrada.")
            sys.exit(1)
        xml_path = get_actionmaps_path(sc_live)
        success, msg = fix_actionmaps(xml_path, fix_roll_pitch=True)
        print(f"Resultado: {msg}")
        sys.exit(0 if success else 1)

    if args.install_profile:
        print("\n[Profile Generator] A instalar perfil otimizado...")
        if not sc_live:
            print("❌ Pasta LIVE do Star Citizen não encontrada.")
            sys.exit(1)
        mappings_dir = get_mappings_dir(sc_live)
        success, msg = write_profile_to_sc(mappings_dir)
        print(f"Resultado: {msg}")
        sys.exit(0 if success else 1)

    if args.generate_3d:
        from pathlib import Path
        from print3d_generator import generate_all_warthog_3d_and_diagrams
        from config import get_app_dir
        out_dir = Path(get_app_dir()) / "profiles"
        res = generate_all_warthog_3d_and_diagrams(out_dir)
        print("\n[3D & Diagram Generator] Ficheiros gerados com sucesso:")
        for k, v in res.items():
            print(f"  • {k}: {v}")
        sys.exit(0)

    if args.daemon:
        print("\n[SC COMMANDER] A iniciar daemon de interruptores em segundo plano...")
        watcher = WarthogDeviceWatcher()
        engine = SwitchEngine(config.get("mappings", {}), config.get("pulse_hold_ms", 60))
        watcher.on_button_change = engine.handle_button_event
        engine.on_action_triggered = lambda act, key, desc: print(f"[{time.strftime('%X')}] {act} -> {key} ({desc})")
        watcher.start()
        print("Motor ativo! Pressione Ctrl+C para encerrar.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            watcher.stop()
            print("Encerrado com sucesso.")
        sys.exit(0)

    # Interface Clássica Tkinter se solicitada
    if args.legacy_gui:
        from gui import run_gui
        run_gui()
        sys.exit(0)

    # Por padrão, abre o novo Dashboard Glassmorphism Star Citizen
    from web_app import run_glassmorphism_app
    run_glassmorphism_app()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except SystemExit as se:
        code = se.code if isinstance(se.code, int) else (0 if se.code is None else 1)
        if code == 0:
            raise
        import traceback
        tb = traceback.format_exc()
        if getattr(sys, "frozen", False):
            try:
                log_path = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "crash_log.txt")
                with open(log_path, "a", encoding="utf-8") as cf:
                    cf.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] FATAL EXIT (code={code}):\n{tb}\n")
            except Exception:
                pass
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    0,
                    f"O SC COMMANDER encerrou inesperadamente (código {code}).\n\nVerifica se já existe uma instância presa no Gestor de Tarefas e consulta crash_log.txt.",
                    "SC COMMANDER - Aviso de Arranque",
                    0x10,
                )
            except Exception:
                pass
        raise
    except Exception as exc:
        import traceback
        tb = traceback.format_exc()
        if getattr(sys, "frozen", False):
            try:
                log_path = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "crash_log.txt")
                with open(log_path, "a", encoding="utf-8") as cf:
                    cf.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] FATAL STARTUP ERROR:\n{tb}\n")
            except Exception:
                pass
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    0,
                    f"Erro ao iniciar SC COMMANDER:\n\n{exc}\n\nDetalhes guardados em crash_log.txt",
                    "SC COMMANDER - Erro",
                    0x10,
                )
            except Exception:
                pass
        raise
