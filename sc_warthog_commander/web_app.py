"""
Web App Server & Glassmorphism Dashboard Host
Inicia o servidor FastAPI local com WebSockets, gere Perfis de Atividade, LEDs da base,
Camada Shift do Pinky Lever, Detentor de Pós-Combustão, Monitor de Cutoff (Botões 29/30),
Telemetria em Tempo Real de Todos os Eixos e Monitor de Processo do Star Citizen.
"""

import os
import sys
import time
import json
import atexit
import asyncio
import threading
import subprocess
import webbrowser
from typing import Optional, Set

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, Response

from warthog_constants import (
    DEFAULT_SC_MAPPINGS,
    STICK_BUTTONS,
    STICK_HATS,
    STICK_AXES,
    THROTTLE_BUTTONS,
    THROTTLE_HATS,
    THROTTLE_AXES
)
from config import (
    load_config,
    save_config,
    get_app_dir,
    get_resource_dir,
    get_config_path,
    export_config_to_xml,
    export_config_to_json,
    import_config_auto,
    import_config_auto_with_meta,
)
from input_sender import (
    set_input_send_mode,
    get_input_guard_status,
    normalize_modifiers,
    send_key_pulse,
)
from dinput_reader import WarthogDeviceWatcher
from switch_engine import SwitchEngine
from warthog_leds import WarthogLEDController
from x56_rgb import X56RGBController
from razer_chroma import RazerChromaController
from rgb_conflict_scanner import (
    scan_rgb_controllers,
    stop_rgb_conflict,
    open_windows_lighting_settings,
)
from philips_ambilight import PhilipsAmbilightController
from reactive_lighting import ReactiveLightingEngine
from sc_grpc_telemetry import (
    StarCitizenGRPCTelemetryClient,
    check_sc_grpc_env_enabled,
    set_sc_grpc_env_enabled,
)
from profile_manager import ProfileManager, GLOBAL_MODE_ACTION_IDS, PROFILE_ORDER
from sc_process_monitor import StarCitizenProcessMonitor
from tray_service import WarthogTrayIcon
from actionmaps_fixer import (
    find_sc_live_dir,
    normalize_sc_live_dir,
    get_actionmaps_path,
    get_mappings_dir,
    read_sc_device_products,
    pick_sc_folder_native,
    diagnose_actionmaps,
    fix_actionmaps,
    create_backup,
    apply_axis_calibration_to_xml
)
from profile_generator import write_profile_to_sc, generate_sc_xml_from_config
from hotas_devices import HOTAS_KITS_META
from input_diagnostics import InputDiagnostics
from updater import APP_VERSION, check_for_updates, apply_update, create_zip_backup
from star_inventory import StarInventoryService

latest_update_info = {
    "status": "idle",
    "update_available": False,
    "current_version": APP_VERSION,
    "latest_version": APP_VERSION,
    "message": f"Versão atual v{APP_VERSION}"
}

WEB_DIR = os.path.join(get_resource_dir(), "web")
HOST = "127.0.0.1"
PORT = 8765

app = FastAPI(title="SC COMMANDER")

app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
async def get_index():
    return FileResponse(os.path.join(WEB_DIR, "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/style.css")
async def get_css():
    return FileResponse(os.path.join(WEB_DIR, "style.css"), headers={"Cache-Control": "no-store"})


@app.get("/app.js")
async def get_js():
    return FileResponse(os.path.join(WEB_DIR, "app.js"), headers={"Cache-Control": "no-store"})


@app.get("/api/version")
async def get_version():
    return {
        "version": APP_VERSION,
        "frozen": bool(getattr(sys, "frozen", False)),
        "config_path": get_config_path(),
        "update_info": latest_update_info,
    }


@app.get("/api/diagnostics/export")
async def export_diagnostics_report():
    """Exporta o último relatório de diagnóstico HOTAS em .txt pronto a enviar para análise."""
    rep = diagnostics.last_report
    if rep is None and diagnostics.running:
        rep = diagnostics.build_report()
    if rep is None:
        return Response(content="Nenhum diagnóstico concluído ainda.", media_type="text/plain; charset=utf-8", status_code=404)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    fname = f"SC_HOTAS_Diagnostico_{stamp}.txt"
    return Response(
        content=str(rep.get("text") or ""),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Cache-Control": "no-store",
        },
    )


def _sync_live_config_snapshot() -> dict:
    config["active_profile"] = profile_mgr.active_profile_id
    config["single_mode_enabled"] = profile_mgr.single_mode_enabled
    config["custom_modes"] = profile_mgr.export_custom_modes()
    config["mappings"] = profile_mgr.get_active_profile().get("mappings", DEFAULT_SC_MAPPINGS)
    config["x56_rgb"] = x56_rgb.export_config()
    config["sc_grpc_telemetry"] = {
        "enabled": sc_grpc.enabled,
        "host": sc_grpc.host,
        "port": sc_grpc.port,
    }
    config["razer_chroma"] = razer_chroma.export_config()
    config["philips_ambilight"] = philips_ambilight.export_config()
    config["reactive_lighting"] = reactive_lighting.export_config()
    config["star_inventory"] = star_inventory.export_config()
    config["input_send_mode"] = get_input_guard_status()["input_send_mode"]
    return config


@app.get("/api/backup/export")
async def export_backup(fmt: str = "xml"):
    """Exporta todas as configurações, teclas, modos, macros (com loops), RGB, voz e curvas em XML."""
    snap = _sync_live_config_snapshot()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    content = export_config_to_xml(snap, APP_VERSION)
    filename = f"SC_HOTAS_Commander_Backup_{stamp}.xml"
    return Response(
        content=content,
        media_type="application/xml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _apply_imported_backup(raw_text: str) -> tuple[bool, str]:
    """Valida, carrega, aplica e persiste apenas ficheiros XML (backup do Commander ou <ActionMaps>/<ActionProfiles> do Star Citizen)."""
    stripped = str(raw_text or "").lstrip("\ufeff \t\r\n")
    if not stripped.startswith("<"):
        return False, "Formato não suportado: importa apenas ficheiros XML (.xml)."
    try:
        base_snap = _sync_live_config_snapshot()
        imported, meta = import_config_auto_with_meta(raw_text, base_config=base_snap)
    except Exception as e:
        return False, f"Erro ao ler ficheiro XML: {e}"

    engine.stop_all_macros()
    engine.release_all_active_holds()

    config.clear()
    config.update(imported)

    set_input_send_mode(config.get("input_send_mode", "sc_only"))
    watcher.set_debounce_ms(config.get("button_debounce_ms", 25))
    single_mode = bool(config.get("single_mode_enabled", True))
    profile_mgr.reload_from_config(
        active_profile=config.get("active_profile", "combat"),
        custom_overrides=config.get("custom_profile_mappings", {}),
        custom_modes=config.get("custom_modes", {}),
        single_mode_enabled=single_mode,
    )
    pdata = profile_mgr.get_active_profile()
    engine.set_single_mode(single_mode)
    engine.update_mappings(
        pdata.get("mappings", DEFAULT_SC_MAPPINGS),
        config.get("pulse_hold_ms", 60),
        afterburner_enabled=False,
    )
    engine.update_macros(config.get("macros", {}))
    engine.set_active_kit(config.get("selected_hotas_kit", "warthog"))

    rgb_cfg = config.get("x56_rgb") or {}
    x56_rgb.update_settings(
        linked=rgb_cfg.get("linked", True),
        stick_color=rgb_cfg.get("stick_color", "#00D2FF"),
        throttle_color=rgb_cfg.get("throttle_color", "#00D2FF"),
        brightness=rgb_cfg.get("brightness", 80),
        effect=rgb_cfg.get("effect", "solid"),
        effect_speed=rgb_cfg.get("effect_speed", 5),
        profile_sync=rgb_cfg.get("profile_sync", False),
        profile_colors=rgb_cfg.get("profile_colors"),
        push=True,
    )
    led_controller.set_brightness(config.get("throttle_led_brightness", 3))

    grpc_cfg = config.get("sc_grpc_telemetry") or {}
    sc_grpc.configure(
        host=grpc_cfg.get("host", "127.0.0.1"),
        port=grpc_cfg.get("port", 2942),
        enabled=grpc_cfg.get("enabled", True),
        sc_live_dir=find_sc_live_dir(config.get("star_citizen_live_path")) or "",
    )
    rz_cfg = config.get("razer_chroma") or {}
    razer_chroma.update_manual_settings(
        enabled=rz_cfg.get("enabled", True),
        mode=rz_cfg.get("mode", "auto"),
        style=rz_cfg.get("style", "health_bar_fkeys"),
        color=rz_cfg.get("color", "#00D2FF"),
        secondary_color=rz_cfg.get("secondary_color", "#0044AA"),
        brightness=rz_cfg.get("brightness", 85),
        speed=rz_cfg.get("speed", 5),
        sync_other_devices=rz_cfg.get("sync_other_devices", True),
    )
    am_cfg = config.get("philips_ambilight") or {}
    philips_ambilight.update_manual_settings(
        enabled=am_cfg.get("enabled", True),
        mode=am_cfg.get("mode", "auto"),
        host=am_cfg.get("host", ""),
        port=am_cfg.get("port", 1925),
        api_key=am_cfg.get("api_key", ""),
        group_id=am_cfg.get("group_id", "1"),
        style=am_cfg.get("style", "solid"),
        color=am_cfg.get("color", "#00D2FF"),
        secondary_color=am_cfg.get("secondary_color", "#003388"),
        brightness=am_cfg.get("brightness", 90),
        speed=am_cfg.get("speed", 5),
    )
    rl_cfg = config.get("reactive_lighting") or {}
    reactive_lighting.update_config(
        reactive_enabled=rl_cfg.get("reactive_enabled", True),
        rules=rl_cfg.get("rules"),
    )

    config["mappings"] = pdata.get("mappings", DEFAULT_SC_MAPPINGS)
    config["active_profile"] = profile_mgr.active_profile_id
    save_config(config)

    if meta.get("kind") == "star_citizen_actionmaps":
        prof_label = meta.get("profile_name") or "Star Citizen XML"
        b_cnt = int(meta.get("bindings_imported", 0))
        a_cnt = int(meta.get("actions_updated", 0))
        ax_cnt = int(meta.get("axes_imported", 0))
        return True, (
            f"XML do Star Citizen importado ('{prof_label}'): {b_cnt} botões/hats "
            f"({a_cnt} ações mapeadas) e {ax_cnt} ajustes de eixos aplicados! "
            f"(Macros, RGB X56, Voz e Modos preservados.)"
        )
    return True, f"Backup restaurado com sucesso ({len(config.get('macros', {}))} macros, {len(profile_mgr.profile_order)} modos)."


@app.get("/api/sc/profile-xml")
async def download_sc_profile_xml(mode: str = "full"):
    """Gera e descarrega diretamente o XML Star Citizen 4.x com todas as configurações atuais do programa."""
    snap = _sync_live_config_snapshot()
    sc_live = find_sc_live_dir(config.get("star_citizen_live_path"))
    active_kit = (
        watcher.detected_kit
        if (watcher.stick_slot is not None or watcher.throttle_slot is not None)
        else config.get("selected_hotas_kit", "warthog")
    )
    sc_prods = read_sc_device_products(get_actionmaps_path(sc_live)) if sc_live else {}
    xml_str, stats = generate_sc_xml_from_config(
        kit_id=active_kit,
        mappings=snap.get("mappings") or engine.mappings,
        axis_calibration=snap.get("axis_calibration"),
        sc_products=sc_prods,
        bind_mode=mode,
    )
    return Response(
        content=xml_str,
        media_type="application/xml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{stats["filename"]}"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/backup/import")
async def import_backup_http(request: Request):
    raw_bytes = await request.body()
    raw_text = raw_bytes.decode("utf-8", errors="replace")
    ok, msg = _apply_imported_backup(raw_text)
    if ok:
        await _broadcast_full_state_after_import(msg)
        return JSONResponse({"ok": True, "message": msg})
    return JSONResponse({"ok": False, "message": msg}, status_code=400)


@app.get("/api/star-inventory/state")
async def api_star_inventory_state():
    return JSONResponse(star_inventory.get_state(), headers={"Cache-Control": "no-store"})


@app.get("/api/star-inventory/export-xml")
async def api_star_inventory_export_xml():
    stamp = time.strftime("%Y%m%d_%H%M%S")
    xml_str = star_inventory.export_items_to_xml()
    return Response(
        content=xml_str,
        media_type="application/xml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="star_inventory_{stamp}.xml"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/star-inventory/thumb")
async def api_star_inventory_thumb(path: str = ""):
    resolved = star_inventory.resolve_thumbnail_path(path)
    if resolved and resolved.is_file():
        return FileResponse(str(resolved), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
    return Response(status_code=404)


@app.get("/api/star-inventory/catalog-img")
async def api_star_inventory_catalog_img(file: str = ""):
    resolved = star_inventory.resolve_catalog_image_path(file)
    if resolved and resolved.is_file():
        ext = resolved.suffix.lower()
        mtype = "image/webp" if ext == ".webp" else ("image/png" if ext == ".png" else "image/jpeg")
        return FileResponse(str(resolved), media_type=mtype, headers={"Cache-Control": "public, max-age=86400"})
    return Response(status_code=404)


@app.get("/api/star-inventory/catalog/search")
async def api_star_inventory_catalog_search(q: str = "", cat: str = "all", only_img: bool = False, limit: int = 60):
    res = star_inventory.search_catalog(query=q, category=cat, only_with_image=bool(only_img), limit=limit)
    return JSONResponse(res, headers={"Cache-Control": "no-store"})


@app.get("/favicon.ico")
async def get_favicon():
    ico_path = os.path.join(WEB_DIR, "app_icon.ico")
    if os.path.exists(ico_path):
        return FileResponse(ico_path, media_type="image/x-icon")
    return FileResponse(os.path.join(WEB_DIR, "app_icon.png"), media_type="image/png")


@app.get("/{filename}.png")
async def get_png(filename: str):
    file_path = os.path.join(WEB_DIR, f"{filename}.png")
    if os.path.exists(file_path):
        return FileResponse(file_path, media_type="image/png")
    return FileResponse(os.path.join(WEB_DIR, "index.html"))


class WebSocketHub:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.discard(websocket)

    async def broadcast(self, message: dict):
        dead = []
        for connection in list(self.active_connections):
            try:
                await connection.send_text(json.dumps(message))
            except Exception:
                dead.append(connection)
        for d in dead:
            self.active_connections.discard(d)


hub = WebSocketHub()

# Global state instances
config = load_config()
set_input_send_mode(config.get("input_send_mode", "sc_only"))
led_controller = WarthogLEDController(initial_brightness=config.get("throttle_led_brightness", 3))
x56_rgb = X56RGBController(initial_settings=config.get("x56_rgb"))
razer_chroma = RazerChromaController(initial_settings=config.get("razer_chroma"))
philips_ambilight = PhilipsAmbilightController(initial_settings=config.get("philips_ambilight"))
reactive_lighting = ReactiveLightingEngine(
    razer_ctrl=razer_chroma,
    ambilight_ctrl=philips_ambilight,
    x56_rgb_ctrl=x56_rgb,
    initial_config=config.get("reactive_lighting"),
)
_sc_grpc_cfg = config.get("sc_grpc_telemetry") or {}
sc_grpc = StarCitizenGRPCTelemetryClient(
    host=_sc_grpc_cfg.get("host", "127.0.0.1"),
    port=_sc_grpc_cfg.get("port", 2942),
    enabled=_sc_grpc_cfg.get("enabled", True),
    sc_live_dir=find_sc_live_dir(config.get("star_citizen_live_path")) or "",
    cache_dir=get_app_dir(),
)
star_inventory = StarInventoryService(
    app_dir=get_app_dir(),
    initial_config=config.get("star_inventory"),
)
atexit.register(x56_rgb.close)
atexit.register(razer_chroma.close)
atexit.register(philips_ambilight.close)
atexit.register(sc_grpc.stop)
atexit.register(star_inventory.close)
profile_mgr = ProfileManager(
    config.get("active_profile", "combat"),
    config.get("custom_profile_mappings", {}),
    custom_modes=config.get("custom_modes", {}),
    single_mode_enabled=config.get("single_mode_enabled", True),
)
sc_monitor = StarCitizenProcessMonitor()

active_profile_data = profile_mgr.get_active_profile()

watcher = WarthogDeviceWatcher()
watcher.set_debounce_ms(config.get("button_debounce_ms", 25))
diagnostics = InputDiagnostics()
_diag_live_task_running = False


def _build_diag_context() -> dict:
    vids = {"0738", "06A3", "046D", "044F"}
    for d in (watcher.detected_devices or []):
        vh = str(d.get("vid_hex") or "").upper()
        if len(vh) == 4:
            vids.add(vh)
    return {
        "app_version": APP_VERSION,
        "backend": getattr(watcher, "_backend_mode", "dinput8"),
        "debounce_ms": watcher.debounce_ms,
        "kit": watcher.detected_kit or config.get("selected_hotas_kit", "warthog"),
        "stick_name": watcher.stick_name,
        "throttle_name": watcher.throttle_name,
        "stick_ids": getattr(watcher, "stick_ids", ""),
        "throttle_ids": getattr(watcher, "throttle_ids", ""),
        "vidpid_regex": "VID_(" + "|".join(sorted(vids)) + ")&PID_",
    }


def _on_x56_rgb_usb_write():
    watcher.notify_x56_usb_transient()
    diagnostics.feed_rgb_write()


def _on_diag_finished(report: dict):
    watcher.diag_fast_poll = False
    broadcast_threadsafe({"type": "diag_report", "report": report})
    suspects = int(report.get("suspects") or 0)
    top = next((f["title"] for f in (report.get("findings") or []) if f.get("severity") in ("crit", "warn")), "Sem falhas críticas")
    broadcast_threadsafe({
        "type": "log",
        "timestamp": time.strftime("%H:%M:%S"),
        "text": f"Diagnóstico HOTAS concluído ({suspects} eventos suspeitos): {top}",
        "key_hit": "🩺 DIAGNÓSTICO",
    })


def _start_diag_live_ticker():
    global _diag_live_task_running
    if _diag_live_task_running:
        return
    _diag_live_task_running = True

    def _tick():
        global _diag_live_task_running
        try:
            while diagnostics.running:
                broadcast_threadsafe({"type": "diag_live", **diagnostics.live_snapshot()})
                time.sleep(0.25)
            # Envia um último snapshot parado para atualizar o estado do popup
            broadcast_threadsafe({"type": "diag_live", **diagnostics.live_snapshot()})
        finally:
            _diag_live_task_running = False

    threading.Thread(target=_tick, daemon=True).start()


diagnostics.on_finished = _on_diag_finished
engine = SwitchEngine(
    active_profile_data.get("mappings", DEFAULT_SC_MAPPINGS),
    config.get("pulse_hold_ms", 60),
    led_controller=led_controller,
    macros=config.get("macros", {}),
    x56_rgb=x56_rgb,
    single_mode_enabled=config.get("single_mode_enabled", True),
)
engine.set_active_kit(config.get("selected_hotas_kit", "warthog"))
engine.afterburner_enabled = False

main_event_loop: asyncio.AbstractEventLoop = None
tray_icon_ref = None


def broadcast_threadsafe(message: dict):
    global main_event_loop
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(hub.broadcast(message), main_event_loop)


star_inventory.on_update = broadcast_threadsafe


# Hardware Callbacks
def on_hardware_button(device: str, button: int, is_down: bool):
    diagnostics.feed_accepted(device, button, is_down)
    engine.handle_button_event(device, button, is_down)
    dur_ms = watcher.get_last_button_duration_ms(device, button) if not is_down else None
    broadcast_threadsafe({
        "type": "switch_event",
        "device": device,
        "button": button,
        "is_down": is_down,
        "duration_ms": dur_ms,
    })


def on_hardware_hat(device: str, direction: str):
    engine.handle_hat_event(device, direction)
    broadcast_threadsafe({
        "type": "hat_event",
        "device": device,
        "direction": direction,
        "prev_direction": watcher.get_last_hat_prev_dir(device),
        "duration_ms": watcher.get_last_hat_duration_ms(device),
    })


def on_hardware_axis(device: str, axis_name: str, value: int):
    engine.handle_axis_event(device, axis_name, value)


def on_cutoff_change(cut_left: bool, cut_right: bool):
    broadcast_threadsafe({
        "type": "cutoff_event",
        "left": cut_left,
        "right": cut_right
    })


def on_action_triggered(action_id: str, key_combo: str, desc: str):
    timestamp = time.strftime("%H:%M:%S")
    broadcast_threadsafe({
        "type": "log",
        "timestamp": timestamp,
        "action_id": action_id,
        "desc": desc,
        "text": f"Ação [{action_id}]",
        "key_hit": f"{key_combo} ({desc})"
    })


def on_shift_change(shift_active: bool):
    broadcast_threadsafe({
        "type": "shift_event",
        "active": shift_active
    })


def on_afterburner_change(afterburner_active: bool):
    broadcast_threadsafe({
        "type": "afterburner_event",
        "active": afterburner_active
    })


def on_led_state_change(leds: list[bool], brightness: int):
    broadcast_threadsafe({
        "type": "led_status",
        "leds": leds,
        "brightness": brightness
    })


def on_x56_rgb_change(status: dict):
    broadcast_threadsafe({
        "type": "x56_rgb_status",
        **status
    })


_sc_telem_bcast_state = {"ts": 0.0, "connected": None, "rule": ""}


def on_sc_telemetry_update(snap: dict):
    matched = reactive_lighting.evaluate_telemetry(snap)
    now = time.time()
    rl_status = reactive_lighting.get_status()
    cur_rule = rl_status.get("active_rule_id", "")
    cur_conn = bool(snap.get("connected"))
    urgent = (
        cur_conn != _sc_telem_bcast_state["connected"]
        or cur_rule != _sc_telem_bcast_state["rule"]
        or bool(snap.get("simulated"))
        or bool(matched and matched.get("id") in ("player_damage_hit", "vehicle_damage_hit"))
    )
    if urgent or (now - _sc_telem_bcast_state["ts"] >= 0.2):
        _sc_telem_bcast_state["ts"] = now
        _sc_telem_bcast_state["connected"] = cur_conn
        _sc_telem_bcast_state["rule"] = cur_rule
        broadcast_threadsafe({
            "type": "sc_telemetry_update",
            "telemetry": snap,
            "reactive": rl_status,
        })


def on_razer_status_change(status: dict):
    broadcast_threadsafe({
        "type": "razer_status",
        **status
    })


def on_ambilight_status_change(status: dict):
    broadcast_threadsafe({
        "type": "ambilight_status",
        **status
    })


def on_reactive_lighting_change(status: dict):
    broadcast_threadsafe({
        "type": "reactive_lighting_status",
        **status
    })


def on_loops_changed(loops: list[dict]):
    broadcast_threadsafe({
        "type": "active_loops_status",
        "loops": loops
    })


def _build_modes_state_payload() -> dict:
    return {
        "type": "modes_state",
        "single_mode_enabled": profile_mgr.single_mode_enabled,
        "active_profile": profile_mgr.active_profile_id,
        "profiles": profile_mgr.get_all_profiles_summary(),
    }


async def _broadcast_full_state_after_import(msg: str):
    pdata = profile_mgr.get_active_profile()
    await hub.broadcast(_build_modes_state_payload())
    await hub.broadcast({
        "type": "profile_changed",
        "profile_id": profile_mgr.active_profile_id,
        "profile_data": pdata,
    })
    await hub.broadcast({"type": "macros_updated", "macros": config.get("macros", {})})
    await hub.broadcast({"type": "voice_settings_updated", "voice_settings": config.get("voice_settings", {})})
    await hub.broadcast({"type": "axis_calibration_updated", "axis_calibration": config.get("axis_calibration", {})})
    await hub.broadcast({"type": "x56_rgb_status", **x56_rgb.get_status()})
    await hub.broadcast({"type": "razer_status", **razer_chroma.get_status()})
    await hub.broadcast({"type": "ambilight_status", **philips_ambilight.get_status()})
    await hub.broadcast({"type": "reactive_lighting_status", **reactive_lighting.get_status()})
    await hub.broadcast({
        "type": "sc_telemetry_update",
        "telemetry": sc_grpc.get_snapshot(),
        "reactive": reactive_lighting.get_status(),
    })
    await hub.broadcast({"type": "input_mode_status", **get_input_guard_status()})
    await hub.broadcast({"type": "active_loops_status", "loops": engine.get_active_loops()})
    await hub.broadcast({
        "type": "config",
        "config": {
            **config,
            "app_version": APP_VERSION,
            "config_path": get_config_path(),
            "active_profile": profile_mgr.active_profile_id,
            "single_mode_enabled": profile_mgr.single_mode_enabled,
            "mappings": engine.mappings,
        },
    })
    await hub.broadcast({"type": "backup_imported", "ok": True, "message": msg})
    await hub.broadcast({
        "type": "log",
        "timestamp": time.strftime("%H:%M:%S"),
        "text": msg,
        "key_hit": "📥 BACKUP IMPORTADO",
    })


def _build_hotas_info_payload(auto_switch: bool = False) -> dict:
    has_hw = (watcher.stick_slot is not None) or (watcher.throttle_slot is not None)
    selected = watcher.detected_kit if (auto_switch and has_hw and watcher.detected_kit in HOTAS_KITS_META) else config.get("selected_hotas_kit", watcher.detected_kit or "warthog")
    return {
        "type": "hotas_info",
        "kits": HOTAS_KITS_META,
        "selected_kit": selected,
        "detected_kit": watcher.detected_kit if has_hw else None,
        "detected_stick_kit": watcher.detected_stick_kit,
        "detected_throttle_kit": watcher.detected_throttle_kit,
        "left_device_role": watcher.left_device_role,
        "stick_connected": watcher.stick_slot is not None,
        "throttle_connected": watcher.throttle_slot is not None,
        "detected_devices": watcher.detected_devices,
        "auto_switch": bool(auto_switch and has_hw),
    }


def on_device_status(stick_conn: bool, throttle_conn: bool):
    # Proteção anti-teclas presas: se o manche ou manete sofrer micro-corte/desconexão USB, liberta logo todos os holds!
    if (not stick_conn) or (not throttle_conn):
        engine.release_all_active_holds()
    if throttle_conn and (watcher.detected_throttle_kit == "warthog" or watcher.detected_kit == "warthog"):
        led_controller._push_state_to_hardware()
    x56_rgb.sync_di_devices(watcher.detected_devices)
    if (stick_conn or throttle_conn) and (
        watcher.detected_kit == "saitek_x56"
        or watcher.detected_stick_kit == "saitek_x56"
        or watcher.detected_throttle_kit == "saitek_x56"
    ):
        x56_rgb.rescan(watcher.detected_devices)
    sc_live = find_sc_live_dir(config.get("star_citizen_live_path"))
    broadcast_threadsafe({
        "type": "device_status",
        "stick": stick_conn,
        "throttle": throttle_conn,
        "stick_name": watcher.stick_name,
        "throttle_name": watcher.throttle_name,
        "sc_live": bool(sc_live),
        "sc_running": sc_monitor.is_running
    })
    if stick_conn or throttle_conn:
        engine.set_active_kit(watcher.detected_kit)
        if watcher.detected_kit in HOTAS_KITS_META:
            config["selected_hotas_kit"] = watcher.detected_kit
            save_config(config)
        broadcast_threadsafe(_build_hotas_info_payload(auto_switch=True))


def on_sc_process_change(is_running: bool):
    broadcast_threadsafe({
        "type": "device_status",
        "stick": watcher.stick_slot is not None,
        "throttle": watcher.throttle_slot is not None,
        "stick_name": watcher.stick_name,
        "throttle_name": watcher.throttle_name,
        "sc_live": bool(find_sc_live_dir(config.get("star_citizen_live_path"))),
        "sc_running": is_running
    })
    broadcast_threadsafe({
        "type": "log",
        "timestamp": time.strftime("%H:%M:%S"),
        "text": f"Processo StarCitizen.exe: {'DETETADO EM EXECUÇÃO' if is_running else 'FINALIZADO'}",
        "key_hit": "AUTO-SYNC"
    })


def apply_and_persist_profile(pid: str) -> dict:
    """Aplica o perfil selecionado ao SwitchEngine, guarda no config.json e retorna os dados do perfil."""
    pdata = profile_mgr.set_active_profile(pid)
    actual_pid = profile_mgr.active_profile_id
    engine.update_mappings(
        pdata.get("mappings", DEFAULT_SC_MAPPINGS),
        config.get("pulse_hold_ms", 60),
        afterburner_enabled=False
    )
    config["active_profile"] = actual_pid
    config["afterburner_auto_boost"] = False
    config["split_throttle_mode"] = pdata.get("split_throttle_mode", "speed_limiter")
    config["curve_type"] = pdata.get("curve_type", "expo")
    config["curve_exponent"] = pdata.get("curve_exponent", 1.8)
    config["mappings"] = pdata.get("mappings", DEFAULT_SC_MAPPINGS)
    if x56_rgb.profile_sync:
        x56_rgb.apply_profile_color(actual_pid)
        config["x56_rgb"] = x56_rgb.export_config()
    save_config(config)
    return pdata


def on_profile_cycle_requested():
    """Cicla para o próximo modo quando um botão com mode_action='cycle' (ou S4+S3) é premido."""
    next_id, pdata = profile_mgr.cycle_next_profile()
    apply_and_persist_profile(next_id)
    broadcast_threadsafe(_build_modes_state_payload())
    broadcast_threadsafe({
        "type": "profile_changed",
        "profile_id": next_id,
        "profile_data": pdata
    })
    broadcast_threadsafe({
        "type": "log",
        "timestamp": time.strftime("%H:%M:%S"),
        "text": f"[MODO] Alternado para: {pdata['name']}",
        "key_hit": f"{pdata['icon']} {pdata.get('highlights', '')}"
    })


def on_profile_select_requested(profile_id: str):
    """Seleciona diretamente um modo (a partir de M1/M2/S1 ou qualquer botão com mode_action)."""
    pdata = apply_and_persist_profile(profile_id)
    actual_pid = profile_mgr.active_profile_id
    broadcast_threadsafe(_build_modes_state_payload())
    broadcast_threadsafe({
        "type": "profile_changed",
        "profile_id": actual_pid,
        "profile_data": pdata
    })
    broadcast_threadsafe({
        "type": "log",
        "timestamp": time.strftime("%H:%M:%S"),
        "text": f"[MODO] Modo selecionado: {pdata['name']}",
        "key_hit": f"{pdata['icon']} {pdata.get('highlights', '')}"
    })


def on_x56_ghost_blocked(reason: str):
    broadcast_threadsafe({
        "type": "ghost_event",
        "timestamp": time.strftime("%H:%M:%S"),
        "device": "throttle",
        "buttons": [],
        "kind": "ghost",
        "duration_ms": None,
        "threshold_ms": None,
        "reason": reason,
        "total_blocked": watcher.x56_ghosts_blocked,
    })


def on_x56_ghost_event(event: dict):
    diagnostics.feed_shield(event)
    broadcast_threadsafe({
        "type": "ghost_event",
        "timestamp": time.strftime("%H:%M:%S"),
        **event,
    })


watcher.on_button_change = on_hardware_button
watcher.on_hat_change = on_hardware_hat
watcher.on_axis_change = on_hardware_axis
watcher.on_cutoff_change = on_cutoff_change
watcher.on_device_status_change = on_device_status
watcher.on_ghost_blocked = on_x56_ghost_blocked
watcher.on_ghost_event = on_x56_ghost_event
watcher.on_raw_sample = diagnostics.feed_raw
engine.on_action_triggered = on_action_triggered
engine.on_shift_change = on_shift_change
engine.on_afterburner_change = on_afterburner_change
engine.on_profile_cycle_requested = on_profile_cycle_requested
engine.on_profile_select_requested = on_profile_select_requested
engine.on_loops_changed = on_loops_changed
led_controller.on_state_change = on_led_state_change
x56_rgb.on_state_change = on_x56_rgb_change
x56_rgb.on_usb_write = _on_x56_rgb_usb_write
razer_chroma.on_status_change = on_razer_status_change
philips_ambilight.on_status_change = on_ambilight_status_change
reactive_lighting.on_state_change = on_reactive_lighting_change
sc_grpc.on_telemetry_update = on_sc_telemetry_update
sc_monitor.on_state_change = on_sc_process_change


def start_focus_watcher():
    """
    Monitoriza a janela ativa do Windows para atualizar o indicador 'Só no SC / Livre / Simulação'
    e liberta automaticamente todas as teclas em Hold quando fazes Alt+Tab para fora do Star Citizen!
    """
    def _loop():
        prev = None
        while True:
            st = get_input_guard_status()
            if prev is not None and prev.get("armed") and not st.get("armed"):
                engine.release_all_active_holds()
            if st != prev:
                prev = dict(st)
                broadcast_threadsafe({"type": "input_mode_status", **st})
            time.sleep(0.15)

    threading.Thread(target=_loop, daemon=True).start()


# Background axis streamer (Slew Radar + Throttle Z / Rz / Slider + Stick X / Y)
def start_axis_streamer():
    def _loop():
        prev_state = {}
        while True:
            cur = {
                "slew_x": watcher.throttle_axes.get("slew_x", 32767),
                "slew_y": watcher.throttle_axes.get("slew_y", 32767),
                "z": watcher.throttle_axes.get("z", 65535),
                "rz": watcher.throttle_axes.get("rz", 65535),
                "slider": watcher.throttle_axes.get("slider", 32767),
                "slider2": watcher.throttle_axes.get("slider2", 32767),
                "rty3": watcher.throttle_axes.get("rty3", 32767),
                "rty4": watcher.throttle_axes.get("rty4", 32767),
                "stick_x": watcher.stick_axes.get("x", 32767),
                "stick_y": watcher.stick_axes.get("y", 32767),
                "stick_rz": watcher.stick_axes.get("rz", 32767),
                "stick_rx": watcher.stick_axes.get("rx", 32767),
                "stick_ry": watcher.stick_axes.get("ry", 32767),
            }
            changed = False
            for k, v in cur.items():
                if abs(v - prev_state.get(k, -9999)) > 64:
                    changed = True
                    break
            if changed:
                prev_state = dict(cur)
                broadcast_threadsafe({
                    "type": "axis_event",
                    **cur
                })
            time.sleep(0.05)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()


async def _send_initial_ws_state(websocket: WebSocket):
    sc_live = find_sc_live_dir(config.get("star_citizen_live_path"))
    diag = {"exists": False, "path": "", "sc_live_dir": sc_live or "", "summary": "Pasta Star Citizen LIVE não encontrada. Seleciona-a manualmente abaixo.", "anomalies": []}
    if sc_live:
        xml_p = get_actionmaps_path(sc_live)
        diag = diagnose_actionmaps(xml_p)
        diag["sc_live_dir"] = sc_live
        diag["mappings_dir"] = get_mappings_dir(sc_live)

    # Envia estados iniciais completos
    await websocket.send_text(json.dumps({
        "type": "device_status",
        "stick": watcher.stick_slot is not None,
        "throttle": watcher.throttle_slot is not None,
        "stick_name": watcher.stick_name,
        "throttle_name": watcher.throttle_name,
        "sc_live": bool(sc_live),
        "sc_running": sc_monitor.is_running
    }))

    await websocket.send_text(json.dumps({
        "type": "cutoff_event",
        "left": watcher.cutoff_left,
        "right": watcher.cutoff_right
    }))

    await websocket.send_text(json.dumps({
        "type": "led_status",
        "leds": led_controller.led_states,
        "brightness": led_controller.brightness
    }))

    await websocket.send_text(json.dumps({
        "type": "x56_rgb_status",
        **x56_rgb.get_status()
    }))

    await websocket.send_text(json.dumps({
        "type": "razer_status",
        **razer_chroma.get_status()
    }))

    await websocket.send_text(json.dumps({
        "type": "ambilight_status",
        **philips_ambilight.get_status()
    }))

    await websocket.send_text(json.dumps({
        "type": "reactive_lighting_status",
        **reactive_lighting.get_status()
    }))

    try:
        rgb_rep = await asyncio.to_thread(scan_rgb_controllers)
        await websocket.send_text(json.dumps({
            "type": "rgb_conflicts_report",
            **rgb_rep
        }))
    except Exception:
        pass

    await websocket.send_text(json.dumps({
        "type": "sc_telemetry_update",
        "telemetry": sc_grpc.refresh_env_status(),
        "reactive": reactive_lighting.get_status()
    }))

    await websocket.send_text(json.dumps({
        "type": "hardware_catalog",
        "stick_buttons": STICK_BUTTONS,
        "stick_hats": STICK_HATS,
        "stick_axes": STICK_AXES,
        "throttle_buttons": THROTTLE_BUTTONS,
        "throttle_hats": THROTTLE_HATS,
        "throttle_axes": THROTTLE_AXES
    }))

    await websocket.send_text(json.dumps({
        "type": "initial_throttle_state",
        "buttons_mask": watcher.prev_throttle_buttons & 0xFFFFFFFF,
        "active_buttons": [b for b in range(1, 41) if watcher.prev_throttle_buttons & (1 << (b - 1))],
        "pov": watcher.prev_throttle_pov,
        "stick_buttons_mask": watcher.prev_stick_buttons & 0xFFFFFFFF,
        "stick_pov": watcher.prev_stick_pov
    }))

    await websocket.send_text(json.dumps(_build_modes_state_payload()))

    await websocket.send_text(json.dumps({
        "type": "input_mode_status",
        **get_input_guard_status()
    }))

    await websocket.send_text(json.dumps({
        "type": "active_loops_status",
        "loops": engine.get_active_loops()
    }))

    await websocket.send_text(json.dumps({
        "type": "macros_updated",
        "macros": config.get("macros", {})
    }))

    await websocket.send_text(json.dumps({
        "type": "voice_settings_updated",
        "voice_settings": config.get("voice_settings", {})
    }))

    await websocket.send_text(json.dumps({
        "type": "axis_calibration_updated",
        "axis_calibration": config.get("axis_calibration", {})
    }))

    await websocket.send_text(json.dumps({
        "type": "profile_changed",
        "profile_id": profile_mgr.active_profile_id,
        "profile_data": profile_mgr.get_active_profile()
    }))

    await websocket.send_text(json.dumps({
        "type": "config",
        "config": {
            **config,
            "app_version": APP_VERSION,
            "config_path": get_config_path(),
            "active_profile": profile_mgr.active_profile_id,
            "single_mode_enabled": profile_mgr.single_mode_enabled,
            "input_send_mode": get_input_guard_status()["input_send_mode"],
            "mappings": engine.mappings
        }
    }))

    await websocket.send_text(json.dumps(_build_hotas_info_payload(auto_switch=True)))

    await websocket.send_text(json.dumps({
        "type": "update_status",
        **latest_update_info,
        "prompt_user": bool(latest_update_info.get("update_available")),
        "auto_check_updates": config.get("auto_check_updates", True),
        "update_source": config.get("update_source", "")
    }))

    await websocket.send_text(json.dumps({
        "type": "star_inventory_state",
        **star_inventory.get_state()
    }))

    if diag:
        await websocket.send_text(json.dumps({
            "type": "diagnosis",
            **diag
        }))


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    global main_event_loop
    main_event_loop = asyncio.get_running_loop()
    await hub.connect(websocket)

    try:
        await _send_initial_ws_state(websocket)
        while True:
            text = await websocket.receive_text()
            try:
                data = json.loads(text)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            msg_type = data.get("type")

            if msg_type == "set_profile":
                pid = data.get("profile", "combat")
                pdata = apply_and_persist_profile(pid)
                actual_pid = profile_mgr.active_profile_id

                await hub.broadcast(_build_modes_state_payload())
                await hub.broadcast({
                    "type": "profile_changed",
                    "profile_id": actual_pid,
                    "profile_data": pdata
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Modo alterado para: {pdata['name']}",
                    "key_hit": f"{pdata['icon']} {pdata.get('highlights', '')}"
                })

            elif msg_type == "set_debounce_ms":
                ms_val = watcher.set_debounce_ms(data.get("debounce_ms", 25))
                config["button_debounce_ms"] = ms_val
                save_config(config)
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Filtro Anti-Ghosting / Debounce definido para {ms_val}ms",
                    "key_hit": f"🛡️ {ms_val}ms",
                })

            elif msg_type == "set_input_send_mode":
                req_mode = str(data.get("mode", "sc_only")).strip().lower()
                actual_mode = set_input_send_mode(req_mode)
                config["input_send_mode"] = actual_mode
                save_config(config)
                st = get_input_guard_status()
                await hub.broadcast({"type": "input_mode_status", **st})
                mode_labels = {
                    "sc_only": "🎮 Só no Star Citizen (seguro fora do jogo)",
                    "anywhere": "📝 Livre — Envia p/ qualquer janela (Notepad/Teste)",
                    "simulate": "🧪 Simulação Pura — Sem enviar teclas ao Windows",
                }
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Modo de Envio de Teclas: {mode_labels.get(actual_mode, actual_mode)}",
                    "key_hit": actual_mode.upper(),
                })

            elif msg_type == "set_single_mode":
                en = bool(data.get("enabled", True))
                profile_mgr.set_single_mode(en)
                engine.set_single_mode(en)
                config["single_mode_enabled"] = en
                save_config(config)
                await hub.broadcast(_build_modes_state_payload())
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": "🔒 Modo Único ATIVADO (teclas iguais para tudo)" if en else "🎛️ Multi-Modos ATIVADO (podes alternar entre modos personalizados)",
                    "key_hit": "MODO ÚNICO" if en else "MULTI-MODOS",
                })

            elif msg_type == "create_mode":
                m_name = str(data.get("name", "")).strip()
                m_icon = str(data.get("icon", "🎛️")).strip() or "🎛️"
                m_desc = str(data.get("description", "")).strip()
                m_clone = str(data.get("clone_from", "")).strip() or None
                m_rgb = str(data.get("rgb_color", "#00D2FF")).strip() or "#00D2FF"
                if m_name:
                    try:
                        created = profile_mgr.create_mode(m_name, m_icon, m_desc, clone_from=m_clone, rgb_color=m_rgb)
                        config["custom_modes"] = profile_mgr.export_custom_modes()
                        if m_rgb:
                            x56_rgb.update_settings(profile_colors={created["id"]: m_rgb}, push=False)
                            config["x56_rgb"] = x56_rgb.export_config()
                        if data.get("activate", False):
                            apply_and_persist_profile(created["id"])
                        else:
                            save_config(config)
                        await hub.broadcast(_build_modes_state_payload())
                        await hub.broadcast({"type": "x56_rgb_status", **x56_rgb.get_status()})
                        if data.get("activate", False):
                            await hub.broadcast({
                                "type": "profile_changed",
                                "profile_id": profile_mgr.active_profile_id,
                                "profile_data": profile_mgr.get_active_profile(),
                            })
                        await hub.broadcast({
                            "type": "log",
                            "timestamp": time.strftime("%H:%M:%S"),
                            "text": f"Novo Modo criado: {created['icon']} {created['name']}",
                            "key_hit": f"ID: {created['id']}",
                        })
                    except Exception as e:
                        await hub.broadcast({
                            "type": "log",
                            "timestamp": time.strftime("%H:%M:%S"),
                            "text": f"Erro ao criar modo: {e}",
                            "key_hit": "⚠️ ERRO",
                        })

            elif msg_type == "delete_mode":
                mid = str(data.get("mode_id", "")).strip()
                if mid and profile_mgr.delete_mode(mid):
                    config["custom_modes"] = profile_mgr.export_custom_modes()
                    config.setdefault("custom_profile_mappings", {}).pop(mid, None)
                    pdata = profile_mgr.get_active_profile()
                    engine.update_mappings(pdata.get("mappings", DEFAULT_SC_MAPPINGS), config.get("pulse_hold_ms", 60))
                    config["active_profile"] = profile_mgr.active_profile_id
                    config["mappings"] = pdata.get("mappings", DEFAULT_SC_MAPPINGS)
                    save_config(config)
                    await hub.broadcast(_build_modes_state_payload())
                    await hub.broadcast({
                        "type": "profile_changed",
                        "profile_id": profile_mgr.active_profile_id,
                        "profile_data": pdata,
                    })
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Modo personalizado eliminado: {mid}",
                        "key_hit": "🗑️ REMOVIDO",
                    })

            elif msg_type == "import_backup":
                raw_content = str(data.get("content", ""))
                ok, msg = _apply_imported_backup(raw_content)
                if ok:
                    await _broadcast_full_state_after_import(msg)
                else:
                    await hub.broadcast({"type": "backup_imported", "ok": False, "message": msg})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": msg,
                        "key_hit": "⚠️ ERRO BACKUP",
                    })

            elif msg_type == "set_led":
                idx = data.get("led", 1)
                st = data.get("state", False)
                led_controller.set_led(idx, st)
                await hub.broadcast({
                    "type": "led_status",
                    "leds": led_controller.led_states,
                    "brightness": led_controller.brightness
                })

            elif msg_type == "set_brightness":
                br = data.get("brightness", 3)
                led_controller.set_brightness(br)
                config["throttle_led_brightness"] = br
                save_config(config)
                await hub.broadcast({
                    "type": "led_status",
                    "leds": led_controller.led_states,
                    "brightness": led_controller.brightness
                })

            elif msg_type == "set_x56_rgb":
                prev_sync = x56_rgb.profile_sync
                x56_rgb.update_settings(
                    linked=data.get("linked") if "linked" in data else None,
                    color=data.get("color") if "color" in data else None,
                    stick_color=data.get("stick_color") if "stick_color" in data else None,
                    throttle_color=data.get("throttle_color") if "throttle_color" in data else None,
                    brightness=data.get("brightness") if "brightness" in data else None,
                    effect=data.get("effect") if "effect" in data else None,
                    effect_speed=data.get("effect_speed") if "effect_speed" in data else None,
                    profile_sync=data.get("profile_sync") if "profile_sync" in data else None,
                    profile_colors=data.get("profile_colors") if "profile_colors" in data else None,
                    push=True,
                )
                if data.get("profile_sync") is True and not prev_sync:
                    x56_rgb.apply_profile_color(profile_mgr.active_profile_id)
                config["x56_rgb"] = x56_rgb.export_config()
                save_config(config)
                st = x56_rgb.get_status()
                await hub.broadcast({"type": "x56_rgb_status", **st})
                if data.get("log_event"):
                    lbl = str(data.get("preset_label") or st["throttle_color"])
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"X56 RGB: {lbl} ({st['brightness']}%)",
                        "key_hit": "🌈 RGB APLICADO" if st["status"] == "ready" else "🌈 GUARDADO"
                    })

            elif msg_type == "clear_x56_rgb_temp":
                x56_rgb.clear_temporary_colors()
                await hub.broadcast({"type": "x56_rgb_status", **x56_rgb.get_status()})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": "X56 RGB: Cor/efeito temporário limpo — restaurada cor base.",
                    "key_hit": "🌈 BASE RESTAURADA"
                })

            elif msg_type == "rescan_x56_rgb":
                st = await asyncio.to_thread(x56_rgb.rescan, watcher.detected_devices)
                await hub.broadcast({"type": "x56_rgb_status", **st})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"X56 RGB DirectOutput: {st['message']}",
                    "key_hit": "✅ RGB PRONTO" if st["status"] == "ready" else "⚠️ RGB"
                })

            elif msg_type == "set_auto_boost":
                en = data.get("enabled", True)
                engine.afterburner_enabled = en
                config["afterburner_auto_boost"] = en
                save_config(config)

            elif msg_type == "trigger_action":
                act_id = data.get("action_id")
                if data.get("preview"):
                    p_rgb = str(data.get("rgb_color", "") or "").strip()
                    p_rgb_eff = str(data.get("rgb_effect", "solid") or "solid").strip().lower()
                    p_rgb_dur = max(300, int(data.get("rgb_duration_ms") or 2500))
                    if p_rgb or p_rgb_eff != "solid":
                        x56_rgb.trigger_temporary_color(p_rgb or "#00D2FF", p_rgb_dur, effect=p_rgb_eff)
                    p_key = str(data.get("key", "") or "").strip().upper()
                    p_mods = normalize_modifiers(data.get("modifiers") or [])
                    p_hold = max(20, int(data.get("hold_ms") or 60))
                    if p_key:
                        inj, reason = send_key_pulse(p_key, p_mods, p_hold)
                        mod_str = "+".join(p_mods) + "+" if p_mods else ""
                        tag = "" if inj else (" [SIMULADO]" if reason == "simulate" else " [FORA SC]")
                        await hub.broadcast({
                            "type": "log",
                            "timestamp": time.strftime("%H:%M:%S"),
                            "action_id": act_id or "PREVIEW",
                            "text": f"Teste Manual [{act_id or p_key}]",
                            "key_hit": f"{mod_str}{p_key} ({p_hold}ms){tag}"
                        })
                    elif p_rgb or p_rgb_eff != "solid":
                        await hub.broadcast({
                            "type": "log",
                            "timestamp": time.strftime("%H:%M:%S"),
                            "action_id": act_id or "PREVIEW_RGB",
                            "text": f"Teste RGB [{p_rgb_eff}] no X56",
                            "key_hit": f"🌈 {p_rgb or p_rgb_eff} ({p_rgb_dur}ms)"
                        })
                else:
                    mode_btn_map = {"X56_THR_34": 34, "X56_THR_35": 35, "X56_THR_36": 36}
                    if act_id in mode_btn_map:
                        m_entry = engine.mappings.get(act_id) or {}
                        if m_entry.get("key") or m_entry.get("macro_id") or m_entry.get("mode_action"):
                            engine._dispatch_action(act_id, f"Teste Manual {act_id}")
                        else:
                            engine._handle_x56_throttle_button(mode_btn_map[act_id], True)
                    else:
                        engine._dispatch_action(act_id, f"Teste Manual {act_id}")

            elif msg_type == "update_mapping":
                act_id = data.get("action_id")
                if act_id:
                    active_pid = profile_mgr.active_profile_id
                    updated_entry = profile_mgr.update_single_mapping(act_id, data, active_pid)
                    # Sincroniza automaticamente o estado OFF/Centro de interruptores Warthog (BTN 16/17/18/19/20/24/25)
                    # se o estado OFF ainda estiver com o padrão de fábrica antigo (evita ativar outros botões ao passar a OFF!)
                    paired_off_map = {
                        "FUEL_L_ON": "FUEL_L_OFF",
                        "FUEL_R_ON": "FUEL_R_OFF",
                        "ENG_L_MOTOR": "ENG_L_NORM",
                        "ENG_R_MOTOR": "ENG_R_NORM",
                        "APU_ON": "APU_OFF",
                        "EAC_ON": "EAC_OFF",
                        "RDR_ALTM_ON": "RDR_ALTM_OFF",
                        "IDLE_L_OFF": "IDLE_L_IDLE",
                        "IDLE_R_OFF": "IDLE_R_IDLE",
                    }
                    paired_off_id = paired_off_map.get(act_id)
                    synced_off_entry = None
                    if paired_off_id:
                        cur_maps = profile_mgr.get_active_profile().get("mappings", {})
                        off_cur = cur_maps.get(paired_off_id)
                        if SwitchEngine._is_untouched_factory_mapping(paired_off_id, off_cur):
                            synced_off = {
                                "key": updated_entry.get("key", ""),
                                "modifiers": list(updated_entry.get("modifiers", [])),
                                "desc": f"{updated_entry.get('desc', paired_off_id)} [OFF]",
                                "hold_ms": updated_entry.get("hold_ms", 60),
                            }
                            synced_off_entry = profile_mgr.update_single_mapping(paired_off_id, synced_off, active_pid)
                            synced_off_entry["auto_synced_off"] = True
                    pdata = profile_mgr.get_active_profile()
                    engine.mappings = pdata["mappings"]

                    custom_all = config.setdefault("custom_profile_mappings", {})
                    if profile_mgr.single_mode_enabled or act_id in GLOBAL_MODE_ACTION_IDS:
                        for p in profile_mgr.profile_order:
                            custom_all.setdefault(p, {})[act_id] = dict(updated_entry)
                            if paired_off_id and synced_off_entry is not None:
                                custom_all.setdefault(p, {})[paired_off_id] = dict(synced_off_entry)
                    else:
                        custom_prof = custom_all.setdefault(active_pid, {})
                        custom_prof[act_id] = updated_entry
                        if paired_off_id and synced_off_entry is not None:
                            custom_prof[paired_off_id] = dict(synced_off_entry)
                    config["mappings"] = pdata["mappings"]
                    save_config(config)

                    mod_str = "+".join(updated_entry["modifiers"]) + "+" if updated_entry["modifiers"] else ""
                    if updated_entry.get("mode_action"):
                        ma = updated_entry["mode_action"]
                        combo_lbl = "🔄 Ciclar Modo" if ma == "cycle" else f"🎛️ Modo: {ma}"
                    elif updated_entry.get("macro_id"):
                        combo_lbl = f"⚡ MACRO: {updated_entry['macro_id']}"
                    elif updated_entry["key"]:
                        pm = updated_entry.get("press_mode", "auto")
                        pm_tag = " [HOLD]" if pm == "hold" else (" [PULSO]" if pm == "pulse" else "")
                        combo_lbl = f"{mod_str}{updated_entry['key']}{pm_tag}"
                    elif act_id in GLOBAL_MODE_ACTION_IDS:
                        combo_lbl = "Livre / Trocar Modo"
                    else:
                        combo_lbl = "Desativado / Nativo XML"
                    if updated_entry.get("rgb_color"):
                        combo_lbl += f" 🌈{updated_entry['rgb_color']}"
                    await hub.broadcast({
                        "type": "mapping_updated",
                        "profile_id": active_pid,
                        "action_id": act_id,
                        "mapping": updated_entry,
                        "mappings": pdata["mappings"]
                    })
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Tecla Guardada [{act_id}]: {updated_entry['desc']}",
                        "key_hit": combo_lbl
                    })

            elif msg_type == "save_all_mappings":
                new_maps = data.get("mappings", {})
                active_pid = profile_mgr.active_profile_id
                pdata = profile_mgr.update_bulk_mappings(new_maps, active_pid)
                engine.mappings = pdata["mappings"]

                custom_all = config.setdefault("custom_profile_mappings", {})
                custom_all[active_pid] = dict(pdata["mappings"])
                config["mappings"] = pdata["mappings"]
                save_config(config)

                await hub.broadcast({
                    "type": "profile_changed",
                    "profile_id": active_pid,
                    "profile_data": pdata
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Todos os mapeamentos guardados no perfil {pdata['name']}",
                    "key_hit": "💾 CONFIG GUARDADA"
                })

            elif msg_type == "reset_profile_mappings":
                active_pid = data.get("profile") or profile_mgr.active_profile_id
                pdata = profile_mgr.reset_profile_mappings(active_pid)
                engine.mappings = pdata["mappings"]

                custom_all = config.setdefault("custom_profile_mappings", {})
                custom_all.pop(active_pid, None)
                config["mappings"] = pdata["mappings"]
                save_config(config)

                await hub.broadcast({
                    "type": "profile_changed",
                    "profile_id": active_pid,
                    "profile_data": pdata
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Mapeamentos de fábrica restaurados para {pdata['name']}",
                    "key_hit": "🔄 PADRÃO RESTAURADO"
                })

            elif msg_type == "save_macro":
                macro = data.get("macro", {})
                mid = str(macro.get("id", "")).strip()
                if mid:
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
                    try:
                        rgb_dur = max(0, int(macro.get("rgb_duration_ms", 1200) if macro.get("rgb_duration_ms") is not None else 1200))
                    except (TypeError, ValueError):
                        rgb_dur = 1200

                    clean_steps = []
                    for st in (macro.get("steps") or []):
                        if isinstance(st, dict):
                            clean_steps.append({
                                "key": str(st.get("key", "") or "").strip().upper(),
                                "modifiers": normalize_modifiers(st.get("modifiers", [])),
                                "hold_ms": max(20, int(st.get("hold_ms") or 60)),
                                "delay_after_ms": max(0, int(st.get("delay_after_ms") or 0)),
                                "note": str(st.get("note", "") or ""),
                            })

                    macros_dict = config.setdefault("macros", {})
                    macros_dict[mid] = {
                        "id": mid,
                        "name": str(macro.get("name", mid)).strip(),
                        "icon": str(macro.get("icon", "⚡")).strip() or "⚡",
                        "voice_text": str(macro.get("voice_text", "")).strip(),
                        "loop_mode": loop_mode,
                        "loop_count": loop_count,
                        "loop_delay_ms": loop_delay_ms,
                        "rgb_color": str(macro.get("rgb_color", "") or "").strip(),
                        "rgb_effect": str(macro.get("rgb_effect", "solid") or "solid").strip().lower(),
                        "rgb_duration_ms": rgb_dur,
                        "steps": clean_steps,
                    }
                    engine.update_macros(macros_dict)
                    save_config(config)
                    loop_tag = f" • 🔁 {loop_mode}" if loop_mode != "once" else ""
                    await hub.broadcast({"type": "macros_updated", "macros": macros_dict})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Macro guardada: {macros_dict[mid]['name']}",
                        "key_hit": f"⚡ {len(clean_steps)} passos{loop_tag}"
                    })

            elif msg_type == "delete_macro":
                mid = str(data.get("macro_id", "")).strip()
                macros_dict = config.setdefault("macros", {})
                if mid in macros_dict:
                    engine.stop_macro(mid, log_stop=False)
                    removed_name = macros_dict[mid].get("name", mid)
                    macros_dict.pop(mid, None)
                    engine.update_macros(macros_dict)
                    save_config(config)
                    await hub.broadcast({"type": "macros_updated", "macros": macros_dict})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Macro eliminada: {removed_name}",
                        "key_hit": "🗑️ REMOVIDA"
                    })

            elif msg_type == "run_macro":
                mid = str(data.get("macro_id", "")).strip()
                if mid:
                    engine.run_macro(mid, trigger_label="Execução Manual")

            elif msg_type == "stop_macro":
                mid = str(data.get("macro_id", "")).strip()
                if mid:
                    engine.stop_macro(mid, log_stop=True)

            elif msg_type == "stop_all_macros":
                engine.stop_all_macros()

            elif msg_type == "save_voice_settings":
                vs = data.get("voice_settings", {})
                prev_vs = config.get("voice_settings", {})
                custom_map = vs.get("custom_callouts", prev_vs.get("custom_callouts", {}))
                muted_list = vs.get("muted_callouts", prev_vs.get("muted_callouts", []))
                config["voice_settings"] = {
                    "enabled": bool(vs.get("enabled", True)),
                    "lang": str(vs.get("lang", "en")),
                    "rate": float(vs.get("rate", 1.05)),
                    "pitch": float(vs.get("pitch", 0.85)),
                    "volume": float(vs.get("volume", 0.85)),
                    "custom_callouts": custom_map if isinstance(custom_map, dict) else {},
                    "muted_callouts": muted_list if isinstance(muted_list, list) else [],
                }
                save_config(config)
                await hub.broadcast({"type": "voice_settings_updated", "voice_settings": config["voice_settings"]})

            elif msg_type == "set_hotas_kit":
                kit_id = str(data.get("kit_id", "warthog")).strip()
                if kit_id in HOTAS_KITS_META:
                    config["selected_hotas_kit"] = kit_id
                    save_config(config)
                    engine.set_active_kit(kit_id)
                    await hub.broadcast(_build_hotas_info_payload(auto_switch=False))
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Kit HOTAS ativo alterado para: {HOTAS_KITS_META[kit_id]['name']}",
                        "key_hit": f"🕹️ {HOTAS_KITS_META[kit_id]['brand']}"
                    })

            elif msg_type == "save_update_settings":
                config["auto_check_updates"] = bool(data.get("auto_check_updates", True))
                config["update_source"] = str(data.get("update_source", "")).strip()
                save_config(config)
                await hub.broadcast({
                    "type": "update_status",
                    **latest_update_info,
                    "auto_check_updates": config["auto_check_updates"],
                    "update_source": config["update_source"]
                })

            elif msg_type == "check_updates":
                src = str(data.get("update_source", config.get("update_source", ""))).strip()
                if src != config.get("update_source", ""):
                    config["update_source"] = src
                    save_config(config)
                res = await asyncio.to_thread(check_for_updates, src)
                latest_update_info.clear()
                latest_update_info.update(res)
                await hub.broadcast({
                    "type": "update_status",
                    **latest_update_info,
                    "prompt_user": bool(res.get("update_available")),
                    "manual_check": True,
                    "auto_check_updates": config.get("auto_check_updates", True),
                    "update_source": config.get("update_source", "")
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Atualizações: {res.get('message', '')}",
                    "key_hit": "⬆️ UPDATE DISPONÍVEL" if res.get("update_available") else "✅ ATUALIZADO"
                })

            elif msg_type == "apply_update":
                dl_url = str(data.get("download_url") or latest_update_info.get("download_url", "")).strip()
                exp_sha = str(data.get("remote_blob_sha") or latest_update_info.get("remote_blob_sha", "")).strip()
                await hub.broadcast({
                    "type": "update_applying",
                    "message": "🔴 A criar backup ZIP e a fechar o programa antigo antes de iniciar a atualização..."
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": "Atualização confirmada pelo utilizador — a fechar o programa antigo antes de descarregar...",
                    "key_hit": "🔴 A FECHAR ANTIGO"
                })
                def _cleanup_before_restart():
                    try:
                        engine.stop_all_macros()
                        engine.release_all_active_holds()
                    except Exception:
                        pass
                    try:
                        x56_rgb.close()
                    except Exception:
                        pass
                    try:
                        razer_chroma.close()
                    except Exception:
                        pass
                    try:
                        philips_ambilight.close()
                    except Exception:
                        pass
                    try:
                        sc_grpc.stop()
                    except Exception:
                        pass
                    try:
                        if tray_icon_ref is not None:
                            tray_icon_ref.close_dashboard_windows()
                            tray_icon_ref.cleanup()
                    except Exception:
                        pass

                res = await asyncio.to_thread(apply_update, dl_url, exp_sha, _cleanup_before_restart)
                await hub.broadcast({
                    "type": "update_applied",
                    **res
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Updater: {res.get('message', '')}",
                    "key_hit": "🔴 A FECHAR & ATUALIZAR..." if res.get("ok") else "⚠️ AVISO"
                })

            elif msg_type == "create_app_backup":
                bpath = await asyncio.to_thread(create_zip_backup)
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Backup ZIP criado: {os.path.basename(bpath)}",
                    "key_hit": "📦 BACKUP OK"
                })
                await hub.broadcast({
                    "type": "update_status",
                    **latest_update_info,
                    "auto_check_updates": config.get("auto_check_updates", True),
                    "update_source": config.get("update_source", ""),
                    "message": f"Backup completo guardado em backups/{os.path.basename(bpath)}"
                })

            elif msg_type == "set_sc_live_path":
                raw_path = str(data.get("path", "") or "").strip()
                norm = normalize_sc_live_dir(raw_path) if raw_path else find_sc_live_dir(None)
                if norm:
                    sc_live = norm
                    config["star_citizen_live_path"] = norm
                    save_config(config)
                    sc_grpc.configure(sc_live_dir=sc_live)
                    xml_p = get_actionmaps_path(sc_live)
                    new_diag = diagnose_actionmaps(xml_p)
                    new_diag["sc_live_dir"] = sc_live
                    new_diag["mappings_dir"] = get_mappings_dir(sc_live)
                    await hub.broadcast({"type": "diagnosis", **new_diag})
                    await hub.broadcast({
                        "type": "profile_install_result",
                        "ok": True,
                        "sc_live_dir": sc_live,
                        "message": f"Pasta do Star Citizen definida: {sc_live}"
                    })
                else:
                    await hub.broadcast({
                        "type": "profile_install_result",
                        "ok": False,
                        "sc_live_dir": sc_live or "",
                        "message": f"Pasta Star Citizen inválida ou não encontrada: '{raw_path}'. Seleciona a pasta LIVE (ex: ...\\StarCitizen\\LIVE)."
                    })

            elif msg_type == "browse_sc_live_path":
                chosen = await asyncio.to_thread(pick_sc_folder_native, sc_live or "")
                if chosen:
                    norm = normalize_sc_live_dir(chosen) or chosen
                    sc_live = norm
                    config["star_citizen_live_path"] = norm
                    save_config(config)
                    sc_grpc.configure(sc_live_dir=sc_live)
                    xml_p = get_actionmaps_path(sc_live)
                    new_diag = diagnose_actionmaps(xml_p)
                    new_diag["sc_live_dir"] = sc_live
                    new_diag["mappings_dir"] = get_mappings_dir(sc_live)
                    await hub.broadcast({"type": "diagnosis", **new_diag})
                    await hub.broadcast({
                        "type": "profile_install_result",
                        "ok": True,
                        "sc_live_dir": sc_live,
                        "message": f"Pasta do Star Citizen selecionada: {sc_live}"
                    })

            elif msg_type == "fix_actionmaps":
                sc_live = find_sc_live_dir(config.get("star_citizen_live_path")) or sc_live
                if sc_live:
                    xml_p = get_actionmaps_path(sc_live)
                    success, msg = await asyncio.to_thread(fix_actionmaps, xml_p, True, True)
                    new_diag = diagnose_actionmaps(xml_p)
                    new_diag["sc_live_dir"] = sc_live
                    new_diag["mappings_dir"] = get_mappings_dir(sc_live)
                    await hub.broadcast({"type": "diagnosis", **new_diag})
                    await hub.broadcast({
                        "type": "profile_install_result",
                        "ok": success,
                        "sc_live_dir": sc_live,
                        "message": msg
                    })
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Auto-Doctor: {msg}",
                        "key_hit": "CORREÇÃO CONCLUÍDA" if success else "AVISO PERMISSÃO"
                    })
                else:
                    msg = "Pasta StarCitizen\\LIVE não encontrada! Clica em '📂 Escolher Pasta' e aponta para a pasta LIVE do Star Citizen."
                    await hub.broadcast({"type": "profile_install_result", "ok": False, "sc_live_dir": "", "message": msg})

            elif msg_type == "install_profile":
                custom_p = str(data.get("sc_path", "") or "").strip()
                if custom_p:
                    norm = normalize_sc_live_dir(custom_p)
                    if norm:
                        sc_live = norm
                        config["star_citizen_live_path"] = norm
                        save_config(config)
                sc_live = find_sc_live_dir(config.get("star_citizen_live_path")) or sc_live
                bind_mode = str(data.get("bind_mode", "full") or "full").strip().lower()
                active_kit = (
                    watcher.detected_kit
                    if (watcher.stick_slot is not None or watcher.throttle_slot is not None)
                    else config.get("selected_hotas_kit", "warthog")
                )
                snap = _sync_live_config_snapshot()
                m_dir = get_mappings_dir(sc_live) if sc_live else ""
                am_path = get_actionmaps_path(sc_live) if sc_live else None
                success, msg, stats = await asyncio.to_thread(
                    write_profile_to_sc,
                    m_dir,
                    active_kit,
                    snap.get("mappings") or engine.mappings,
                    snap.get("axis_calibration"),
                    am_path,
                    bind_mode,
                    True,
                )
                await hub.broadcast({
                    "type": "profile_install_result",
                    "ok": success,
                    "sc_live_dir": sc_live or "",
                    "message": msg,
                    "stats": stats,
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Instalação XML Star Citizen: {msg.splitlines()[0]}",
                    "key_hit": "✅ XML INSTALADO" if success else "⚠️ AVISO XML"
                })

            elif msg_type == "create_backup":
                sc_live = find_sc_live_dir(config.get("star_citizen_live_path")) or sc_live
                if sc_live:
                    xml_p = get_actionmaps_path(sc_live)
                    b_file = create_backup(xml_p)
                    msg = f"Backup Criado: {os.path.basename(b_file)}" if b_file else "Não foi possível criar backup (actionmaps.xml ausente ou sem permissão)."
                    await hub.broadcast({"type": "profile_install_result", "ok": bool(b_file), "sc_live_dir": sc_live, "message": msg})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": msg,
                        "key_hit": "BACKUP SALVO" if b_file else "⚠️ AVISO"
                    })
                else:
                    await hub.broadcast({"type": "profile_install_result", "ok": False, "sc_live_dir": "", "message": "Pasta StarCitizen\\LIVE não encontrada."})

            elif msg_type == "request_diagnosis":
                sc_live = find_sc_live_dir(config.get("star_citizen_live_path")) or sc_live
                if sc_live:
                    xml_p = get_actionmaps_path(sc_live)
                    new_diag = diagnose_actionmaps(xml_p)
                    new_diag["sc_live_dir"] = sc_live
                    new_diag["mappings_dir"] = get_mappings_dir(sc_live)
                    await hub.broadcast({"type": "diagnosis", **new_diag})
                else:
                    await hub.broadcast({
                        "type": "diagnosis",
                        "exists": False,
                        "healthy": False,
                        "sc_live_dir": "",
                        "summary": "Pasta StarCitizen\\LIVE não encontrada automaticamente. Usa '📂 Escolher Pasta'.",
                        "anomalies": ["Pasta Star Citizen LIVE não detetada nos discos locais."],
                    })

            elif msg_type == "rescan_hardware":
                watcher.rescan_now()
                if watcher.stick_slot is not None or watcher.throttle_slot is not None:
                    engine.set_active_kit(watcher.detected_kit)
                x56_rgb.rescan(watcher.detected_devices)
                await hub.broadcast({
                    "type": "device_status",
                    "stick": watcher.stick_slot is not None,
                    "throttle": watcher.throttle_slot is not None,
                    "stick_name": watcher.stick_name,
                    "throttle_name": watcher.throttle_name,
                    "sc_live": bool(sc_live),
                    "sc_running": sc_monitor.is_running
                })
                await hub.broadcast(_build_hotas_info_payload(auto_switch=True))
                await hub.broadcast({"type": "x56_rgb_status", **x56_rgb.get_status()})

            elif msg_type == "set_deadzone":
                dz = data.get("value", 12)
                config["slew_deadzone_percent"] = dz
                save_config(config)

            elif msg_type == "set_yaw_assist":
                ya = data.get("value", False)
                config["virtual_yaw_assist"] = ya
                save_config(config)

            elif msg_type == "set_curve_type":
                ct = data.get("curve_type", "expo")
                config["curve_type"] = ct
                save_config(config)

            elif msg_type == "set_curve_exponent":
                ce = data.get("exponent", 1.8)
                config["curve_exponent"] = ce
                save_config(config)

            elif msg_type == "save_axis_calibration":
                cal = data.get("axis_calibration")
                if isinstance(cal, dict):
                    config["axis_calibration"] = cal
                    save_config(config)
                    await hub.broadcast({"type": "axis_calibration_updated", "axis_calibration": cal})

            elif msg_type == "minimize_to_tray":
                if tray_icon_ref is not None:
                    tray_icon_ref.minimize_all_to_tray()

            elif msg_type == "apply_axis_calibration_xml":
                cal = data.get("axis_calibration") or config.get("axis_calibration", {})
                if isinstance(cal, dict):
                    config["axis_calibration"] = cal
                    save_config(config)
                if sc_live:
                    xml_p = get_actionmaps_path(sc_live)
                    ok, msg = apply_axis_calibration_to_xml(xml_p, cal)
                else:
                    ok, msg = False, "Pasta StarCitizen LIVE não encontrada — calibração guardada no config.json."
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Calibração X/Y/Z: {msg}",
                    "key_hit": "✅ ANTI-DRIFT XML" if ok else "💾 GUARDADO LOCAL"
                })

            elif msg_type == "set_sc_grpc_config":
                sc_grpc.configure(
                    host=data.get("host") if "host" in data else None,
                    port=data.get("port") if "port" in data else None,
                    enabled=data.get("enabled") if "enabled" in data else None,
                )
                config["sc_grpc_telemetry"] = {
                    "enabled": sc_grpc.enabled,
                    "host": sc_grpc.host,
                    "port": sc_grpc.port,
                }
                save_config(config)
                snap = sc_grpc.refresh_env_status()
                await hub.broadcast({
                    "type": "sc_telemetry_update",
                    "telemetry": snap,
                    "reactive": reactive_lighting.get_status(),
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Telemetria SC gRPC: {'ATIVA' if sc_grpc.enabled else 'DESATIVADA'} ({sc_grpc.host}:{sc_grpc.port})",
                    "key_hit": "📡 gRPC SC",
                })

            elif msg_type == "enable_sc_grpc_env":
                want_enable = bool(data.get("enable", True))
                ok, msg = await asyncio.to_thread(set_sc_grpc_env_enabled, want_enable)
                snap = sc_grpc.refresh_env_status()
                await hub.broadcast({
                    "type": "sc_grpc_env_result",
                    "ok": ok,
                    "message": msg,
                    "env_var": snap.get("env_var", {}),
                })
                await hub.broadcast({
                    "type": "sc_telemetry_update",
                    "telemetry": snap,
                    "reactive": reactive_lighting.get_status(),
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": msg,
                    "key_hit": "✅ ENV ATIVADA" if ok else "⚠️ AVISO ENV",
                })

            elif msg_type == "simulate_sc_telemetry":
                scenario = str(data.get("scenario", "normal") or "normal").strip().lower()
                snap = sc_grpc.simulate_scenario(scenario)
                await hub.broadcast({
                    "type": "sc_telemetry_update",
                    "telemetry": snap,
                    "reactive": reactive_lighting.get_status(),
                })
                await hub.broadcast({"type": "razer_status", **razer_chroma.get_status()})
                await hub.broadcast({"type": "ambilight_status", **philips_ambilight.get_status()})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Simulador Telemetria SC: cenário [{scenario.upper()}] disparado",
                    "key_hit": "🧪 SIM TELEMETRIA",
                })

            elif msg_type == "set_razer_settings":
                razer_chroma.update_manual_settings(
                    enabled=data.get("enabled") if "enabled" in data else None,
                    mode=data.get("mode") if "mode" in data else None,
                    style=data.get("style") if "style" in data else None,
                    color=data.get("color") if "color" in data else None,
                    secondary_color=data.get("secondary_color") if "secondary_color" in data else None,
                    fkeys_primary_color=data.get("fkeys_primary_color") if "fkeys_primary_color" in data else None,
                    fkeys_secondary_color=data.get("fkeys_secondary_color") if "fkeys_secondary_color" in data else None,
                    numrow_primary_color=data.get("numrow_primary_color") if "numrow_primary_color" in data else None,
                    numrow_secondary_color=data.get("numrow_secondary_color") if "numrow_secondary_color" in data else None,
                    brightness=data.get("brightness") if "brightness" in data else None,
                    speed=data.get("speed") if "speed" in data else None,
                    sync_other_devices=data.get("sync_other_devices") if "sync_other_devices" in data else None,
                    test_primary_pct=data.get("test_primary_pct") if "test_primary_pct" in data else None,
                    test_secondary_pct=data.get("test_secondary_pct") if "test_secondary_pct" in data else None,
                )
                config["razer_chroma"] = razer_chroma.export_config()
                save_config(config)
                if data.get("log_event") or ("test_primary_pct" in data) or ("test_secondary_pct" in data):
                    reactive_lighting.hold_manual_preview(6.0, "Manual Razer (Preview)")
                st = razer_chroma.get_status()
                await hub.broadcast({"type": "razer_status", **st})
                if data.get("log_event"):
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Razer Chroma: {st['style']} (F1-F12 {st['fkeys_primary_color']}/{st['fkeys_secondary_color']} • 1-0 {st['numrow_primary_color']}/{st['numrow_secondary_color']} • {st['brightness']}%)",
                        "key_hit": "⌨️ RAZER RGB",
                    })

            elif msg_type == "reconnect_razer":
                razer_chroma.reconnect_now()
                st = razer_chroma.get_status()
                await hub.broadcast({"type": "razer_status", **st})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": "Razer Chroma: a reconectar motor USB HID Direto...",
                    "key_hit": "🔄 RAZER",
                })

            elif msg_type == "scan_rgb_conflicts":
                report = await asyncio.to_thread(scan_rgb_controllers)
                await hub.broadcast({"type": "rgb_conflicts_report", **report})
                total_c = int(report.get("total_conflicts", 0))
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": (
                        f"Verificação RGB concluída: {total_c} programa(s)/serviço(s) a controlar luzes detetado(s)."
                        if total_c > 0
                        else "Verificação RGB concluída: nenhum programa externo a competir pelas luzes!"
                    ),
                    "key_hit": f"🔍 {total_c} CONFLITO(S)" if total_c > 0 else "✅ RGB LIVRE",
                })

            elif msg_type == "stop_rgb_conflict":
                cid = str(data.get("conflict_id") or "").strip().lower()
                ok, msg = await asyncio.to_thread(stop_rgb_conflict, cid)
                await asyncio.sleep(0.35)
                # Re-escaneia o PC e retoma o controlo das luzes Razer / X56 / Philips imediatamente!
                report = await asyncio.to_thread(scan_rgb_controllers)
                if ok:
                    razer_chroma.reconnect_now()
                    await asyncio.to_thread(x56_rgb.rescan, watcher.detected_devices)
                    philips_ambilight.rescan_now()
                await hub.broadcast({
                    "type": "rgb_conflict_action_result",
                    "conflict_id": cid,
                    "ok": ok,
                    "message": msg,
                })
                await hub.broadcast({"type": "rgb_conflicts_report", **report})
                await hub.broadcast({"type": "razer_status", **razer_chroma.get_status()})
                await hub.broadcast({"type": "x56_rgb_status", **x56_rgb.get_status()})
                await hub.broadcast({"type": "ambilight_status", **philips_ambilight.get_status()})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": msg,
                    "key_hit": "🛑 DESATIVADO" if ok else "⚠️ AVISO RGB",
                })

            elif msg_type == "open_win_lighting_settings":
                ok, msg = await asyncio.to_thread(open_windows_lighting_settings)
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": msg,
                    "key_hit": "⚙️ WIN11 RGB" if ok else "⚠️ AVISO",
                })

            elif msg_type == "set_ambilight_settings":
                philips_ambilight.update_manual_settings(
                    enabled=data.get("enabled") if "enabled" in data else None,
                    mode=data.get("mode") if "mode" in data else None,
                    host=data.get("host") if "host" in data else None,
                    port=data.get("port") if "port" in data else None,
                    api_key=data.get("api_key") if "api_key" in data else None,
                    group_id=data.get("group_id") if "group_id" in data else None,
                    style=data.get("style") if "style" in data else None,
                    color=data.get("color") if "color" in data else None,
                    secondary_color=data.get("secondary_color") if "secondary_color" in data else None,
                    brightness=data.get("brightness") if "brightness" in data else None,
                    speed=data.get("speed") if "speed" in data else None,
                )
                config["philips_ambilight"] = philips_ambilight.export_config()
                save_config(config)
                if data.get("log_event"):
                    reactive_lighting.hold_manual_preview(5.0, "Manual Ambilight (5s)")
                st = philips_ambilight.get_status()
                await hub.broadcast({"type": "ambilight_status", **st})
                if data.get("log_event"):
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Philips Ambilight [{st['mode']}]: {st['style']} ({st['color']} • {st['brightness']}%)",
                        "key_hit": "🖥️ AMBILIGHT",
                    })

            elif msg_type == "rescan_ambilight":
                philips_ambilight.rescan_now()
                st = philips_ambilight.get_status()
                await hub.broadcast({"type": "ambilight_status", **st})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Philips Ambilight: a procurar monitor Ambiglow USB / LAN / OpenRGB...",
                    "key_hit": "🔄 PHILIPS",
                })

            elif msg_type == "set_reactive_lighting_config":
                reactive_lighting.update_config(
                    reactive_enabled=data.get("reactive_enabled") if "reactive_enabled" in data else None,
                    rules=data.get("rules") if isinstance(data.get("rules"), list) else None,
                )
                config["reactive_lighting"] = reactive_lighting.export_config()
                save_config(config)
                st = reactive_lighting.get_status()
                await hub.broadcast({"type": "reactive_lighting_status", **st})
                if data.get("log_event"):
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Regras Reativas de Luz guardadas ({'ATIVAS' if st['reactive_enabled'] else 'PAUSADAS'}).",
                        "key_hit": "💾 REGRAS LUZ",
                    })

            elif msg_type == "preview_reactive_rule":
                rid = str(data.get("rule_id", "") or "").strip()
                rule = reactive_lighting.preview_rule(rid, duration_sec=4.5)
                if rule:
                    await hub.broadcast({"type": "razer_status", **razer_chroma.get_status()})
                    await hub.broadcast({"type": "ambilight_status", **philips_ambilight.get_status()})
                    await hub.broadcast({"type": "reactive_lighting_status", **reactive_lighting.get_status()})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Teste de Regra de Luz: {rule.get('icon', '')} {rule.get('name', rid)} ({rule.get('style')} {rule.get('color')})",
                        "key_hit": "▶ PREVIEW LUZ",
                    })

            elif msg_type == "reset_reactive_rules":
                reactive_lighting.reset_rules_to_default()
                config["reactive_lighting"] = reactive_lighting.export_config()
                save_config(config)
                st = reactive_lighting.get_status()
                await hub.broadcast({"type": "reactive_lighting_status", **st})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": "Regras de iluminação reativa (danos pessoais/veículo/avisos) restauradas para padrão.",
                    "key_hit": "🔄 REGRAS PADRÃO",
                })

            # -------------------- STAR INVENTORY (OCR & FREIGHT MANAGER) --------------------
            elif msg_type == "si_get_state":
                await websocket.send_text(json.dumps({"type": "star_inventory_state", **star_inventory.get_state()}))

            elif msg_type == "si_start_sweep":
                clear_ex = bool(data.get("clear_existing", False))
                ok, msg = star_inventory.start_auto_sweep(clear_existing=clear_ex)
                await hub.broadcast({"type": "star_inventory_state", **star_inventory.get_state()})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Star Inventory Auto-Sweep: {msg}",
                    "key_hit": "🚀 AUTO-SWEEP" if ok else "⚠️ SWEEP",
                })

            elif msg_type == "si_start_hover":
                ok, msg = star_inventory.start_hover_scan()
                await hub.broadcast({"type": "star_inventory_state", **star_inventory.get_state()})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Star Inventory Modo Rato: {msg}",
                    "key_hit": "🖱️ HOVER OCR" if ok else "⚠️ HOVER",
                })

            elif msg_type == "si_stop_scan":
                star_inventory.stop_all_scans()
                await hub.broadcast({"type": "star_inventory_state", **star_inventory.get_state()})

            elif msg_type == "si_toggle_overlay":
                star_inventory.toggle_overlay()
                await hub.broadcast({"type": "star_inventory_state", **star_inventory.get_state()})

            elif msg_type == "si_add_item":
                item_payload = data.get("item") or {}
                if isinstance(item_payload, dict) and str(item_payload.get("name", "")).strip():
                    star_inventory.add_manual_item(item_payload)

            elif msg_type == "si_remove_item":
                item_id = str(data.get("id") or "")
                if item_id:
                    star_inventory.remove_item(item_id)

            elif msg_type == "si_update_item":
                item_id = str(data.get("id") or "")
                updates = data.get("updates") or {}
                if item_id and isinstance(updates, dict):
                    star_inventory.update_item(item_id, updates)

            elif msg_type == "si_assign_slot":
                slot_key = str(data.get("slot") or "")
                item_id = data.get("item_id")
                if slot_key:
                    star_inventory.assign_loadout_slot(slot_key, str(item_id) if item_id else None)

            elif msg_type == "si_clear_items":
                star_inventory.clear_items()

            elif msg_type == "si_import_folder":
                folder = str(data.get("folder") or "").strip() or None
                ok, msg = await asyncio.to_thread(star_inventory.import_from_external_folder, folder, True, True)
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Star Inventory Import: {msg}",
                    "key_hit": "📂 STAR INVENTORY" if ok else "⚠️ IMPORT",
                })

            elif msg_type == "si_import_xml":
                xml_str = str(data.get("xml") or "")
                ok, msg = star_inventory.import_items_from_xml(xml_str)
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Star Inventory XML: {msg}",
                    "key_hit": "📥 XML OK" if ok else "⚠️ XML",
                })

            elif msg_type == "si_export_xml":
                ok, out_p = await asyncio.to_thread(star_inventory.export_timestamped_xml)
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Star Inventory exportado em XML para {os.path.basename(out_p)}",
                    "key_hit": "💾 XML EXPORTADO",
                })

            elif msg_type == "si_update_settings":
                star_inventory.update_settings(
                    overlay_hotkey=data.get("overlay_hotkey"),
                    scan_hotkey=data.get("scan_hotkey"),
                    hotkeys_enabled=data.get("hotkeys_enabled"),
                )
                config["star_inventory"] = star_inventory.export_config()
                save_config(config)

            elif msg_type == "si_catalog_sync_p4k":
                sc_live = find_sc_live_dir(config.get("star_citizen_live_path")) or sc_live
                async def _run_p4k_sync(live_dir: str):
                    ok, msg = await asyncio.to_thread(star_inventory.sync_catalog_from_p4k, live_dir or "")
                    await hub.broadcast({"type": "star_inventory_catalog_updated", "summary": star_inventory.catalog.get_summary()})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Catálogo SC (Data.p4k): {msg}",
                        "key_hit": "🎮 P4K OK" if ok else "⚠️ P4K",
                    })
                asyncio.create_task(_run_p4k_sync(sc_live or ""))

            elif msg_type == "si_catalog_sync_wiki":
                async def _run_wiki_sync():
                    ok, msg = await asyncio.to_thread(star_inventory.sync_catalog_from_wiki)
                    await hub.broadcast({"type": "star_inventory_catalog_updated", "summary": star_inventory.catalog.get_summary()})
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"Catálogo SC (Fandom Wiki): {msg}",
                        "key_hit": "🌐 WIKI OK" if ok else "⚠️ WIKI",
                    })
                asyncio.create_task(_run_wiki_sync())

            elif msg_type == "si_catalog_resolve_img":
                nm = str(data.get("name") or "").strip()
                item_id = str(data.get("item_id") or "").strip()
                if nm:
                    async def _run_resolve(target_nm: str, target_id: str):
                        res = await asyncio.to_thread(star_inventory.resolve_catalog_item_image, target_nm, target_id)
                        await hub.broadcast({
                            "type": "star_inventory_catalog_item_resolved",
                            "name": target_nm,
                            "item_id": target_id,
                            "item": res,
                            "summary": star_inventory.catalog.get_summary(),
                        })
                    asyncio.create_task(_run_resolve(nm, item_id))

            elif msg_type == "si_catalog_add_item":
                nm = str(data.get("name") or "").strip()
                zone = str(data.get("zone") or "BACKPACK").strip().upper()
                equip = bool(data.get("equip", False))
                if nm:
                    added = await asyncio.to_thread(star_inventory.add_item_from_catalog, nm, zone, equip)
                    if added:
                        await hub.broadcast({
                            "type": "log",
                            "timestamp": time.strftime("%H:%M:%S"),
                            "text": f"Adicionado do Catálogo SC: {added['name']} ({added['zone']})",
                            "key_hit": "📚 +ITEM",
                        })

            elif msg_type == "si_enrich_my_items":
                replace_imgs = bool(data.get("replace_images", False))
                async def _run_enrich(rep: bool):
                    cnt, msg = await asyncio.to_thread(star_inventory.enrich_existing_items, rep)
                    await hub.broadcast({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": msg,
                        "key_hit": f"✨ {cnt} ITENS",
                    })
                asyncio.create_task(_run_enrich(replace_imgs))

            # -------------------- DIAGNÓSTICO DE JOYSTICKS / X56 GHOSTING --------------------
            elif msg_type == "diag_get_state":
                snap = diagnostics.live_snapshot()
                await websocket.send_text(json.dumps({"type": "diag_live", **snap}))
                if diagnostics.last_report is not None:
                    await websocket.send_text(json.dumps({"type": "diag_report", "report": diagnostics.last_report}))

            elif msg_type == "diag_probe_now":
                ctx = _build_diag_context()
                async def _run_probe(c: dict):
                    sys_info = await asyncio.to_thread(diagnostics.probe_now, c)
                    await hub.broadcast({
                        "type": "diag_system_probe",
                        "system": sys_info,
                        "context": c,
                    })
                asyncio.create_task(_run_probe(ctx))

            elif msg_type == "diag_start":
                dur_min = float(data.get("duration_min", 5) or 0)
                mode = str(data.get("mode") or "hands_off").strip()
                ctx = _build_diag_context()
                watcher.diag_fast_poll = True
                diagnostics.start(dur_min, mode, ctx)
                _start_diag_live_ticker()
                await hub.broadcast({"type": "diag_live", **diagnostics.live_snapshot()})
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Diagnóstico HOTAS iniciado ({'Mãos Fora' if mode == 'hands_off' else 'Interativo'} • {'Manual' if dur_min <= 0 else f'{dur_min:g} min'} • ~333 Hz)",
                    "key_hit": "🩺 INICIADO",
                })

            elif msg_type == "diag_stop":
                watcher.diag_fast_poll = False
                async def _stop_diag():
                    await asyncio.to_thread(diagnostics.stop, "parado pelo utilizador")
                asyncio.create_task(_stop_diag())

            elif msg_type == "diag_apply_debounce":
                req_ms = int(data.get("ms", 60) or 60)
                actual = watcher.set_debounce_ms(req_ms)
                config["button_debounce_ms"] = actual
                save_config(config)
                await hub.broadcast({
                    "type": "config",
                    "config": {
                        **config,
                        "app_version": APP_VERSION,
                        "config_path": get_config_path(),
                        "active_profile": profile_mgr.active_profile_id,
                        "single_mode_enabled": profile_mgr.single_mode_enabled,
                        "input_send_mode": get_input_guard_status()["input_send_mode"],
                        "mappings": engine.mappings,
                    },
                })
                await hub.broadcast({
                    "type": "log",
                    "timestamp": time.strftime("%H:%M:%S"),
                    "text": f"Filtro Anti-Ghost (Debounce) atualizado pelo Diagnóstico para {actual} ms",
                    "key_hit": f"🛡️ {actual}ms",
                })

    except WebSocketDisconnect:
        hub.disconnect(websocket)
    except Exception:
        hub.disconnect(websocket)


def _wait_for_server_ready(host: str, port: int, timeout_s: float = 15.0) -> bool:
    """Aguarda ativamente que o servidor HTTP local esteja a aceitar ligações antes de abrir a janela."""
    import socket
    deadline = time.time() + max(1.0, float(timeout_s))
    while time.time() < deadline:
        try:
            with socket.create_connection((host, int(port)), timeout=0.35):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def _select_available_port(host: str, preferred_port: int = 8765) -> int:
    """
    Aguarda até 3s pela libertação da porta preferida (8765) após encerrar instância anterior;
    se outro programa externo estiver a ocupar 8765, escolhe automaticamente a próxima porta livre (8766..8780)
    para o executável NUNCA falhar silenciosamente no arranque!
    """
    import socket
    deadline = time.time() + 3.0
    while time.time() < deadline:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((host, int(preferred_port)))
            s.close()
            return int(preferred_port)
        except OSError:
            s.close()
            time.sleep(0.2)
    for cand in range(int(preferred_port) + 1, int(preferred_port) + 16):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((host, cand))
            s.close()
            return cand
        except OSError:
            s.close()
    return int(preferred_port)


def _log_startup_warn(stage: str, exc: Exception):
    """Regista avisos não-fatais de arranque em crash_log.txt sem impedir o Dashboard de abrir."""
    try:
        log_path = os.path.join(get_app_dir(), "crash_log.txt")
        with open(log_path, "a", encoding="utf-8") as cf:
            cf.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] STARTUP WARN ({stage}): {exc}\n")
    except Exception:
        pass


def open_desktop_window(port: Optional[int] = None):
    """
    Abre a janela do SC COMMANDER em modo app autónomo (Edge/Chrome) com perfil isolado
    (--user-data-dir separado para Admin vs normal) para funcionar 100% em Modo Administrador
    sem colidir com o SingletonLock do Edge normal, e faz fallback automático (os.startfile ->
    explorer.exe -> webbrowser) caso Edge/Chrome saia sem abrir nenhuma janela!
    """
    import tempfile
    from tray_service import _find_dashboard_hwnds

    target_port = int(port or PORT)
    url = f"http://{HOST}:{target_port}"

    # 1. Garante que o servidor HTTP já está a ouvir antes de lançar a janela (evita ERR_CONNECTION_REFUSED)
    _wait_for_server_ready(HOST, target_port, timeout_s=15.0)

    is_admin = False
    if sys.platform == "win32":
        try:
            import ctypes
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            is_admin = False

    local_app = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    profile_folder = "SC_Commander_WebUI_Admin" if is_admin else "SC_Commander_WebUI"
    ui_profile_dir = os.path.join(local_app, profile_folder)
    try:
        os.makedirs(ui_profile_dir, exist_ok=True)
    except OSError:
        ui_profile_dir = os.path.join(tempfile.gettempdir(), profile_folder)

    browser_candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    browser_bin = next((p for p in browser_candidates if os.path.exists(p)), None)

    opened = False
    if browser_bin:
        try:
            proc = subprocess.Popen([
                browser_bin,
                f"--app={url}",
                f"--user-data-dir={ui_profile_dir}",
                "--window-size=1360,920",
                "--window-position=60,30",
                "--no-first-run",
                "--no-default-browser-check",
            ])
            # Aguarda até 2.5s verificando se a janela do Dashboard abriu realmente
            for _ in range(10):
                time.sleep(0.25)
                if _find_dashboard_hwnds():
                    opened = True
                    break
                rc = proc.poll()
                if rc is not None and rc != 0:
                    opened = False
                    break
            if not opened:
                # Se o processo do browser continua vivo (ainda a renderizar a 1ª vez), considera aberto;
                # se já saiu e não existe NENHUMA janela do Dashboard, ativa os fallbacks abaixo!
                if proc.poll() is None or bool(_find_dashboard_hwnds()):
                    opened = True
        except Exception as exc:
            _log_startup_warn("open_desktop_window.browser", exc)
            opened = False

    if not opened:
        try:
            if sys.platform == "win32" and hasattr(os, "startfile"):
                os.startfile(url)
                opened = True
        except Exception as exc:
            _log_startup_warn("open_desktop_window.startfile", exc)
            opened = False
    if not opened and sys.platform == "win32":
        try:
            subprocess.Popen(["explorer.exe", url])
            opened = True
        except Exception as exc:
            _log_startup_warn("open_desktop_window.explorer", exc)
            opened = False
    if not opened:
        try:
            webbrowser.open(url)
        except Exception as exc:
            _log_startup_warn("open_desktop_window.webbrowser", exc)


def _terminate_previous_instances():
    """
    Garante instância única na porta 8765: se existir uma versão antiga do
    SC_Warthog_Commander.exe ainda aberta na System Tray a segurar a porta 8765,
    encerra-a antes de iniciar o novo servidor para nunca mostrar uma versão velha!
    """
    try:
        import psutil
        my_pid = os.getpid()
        parent_pid = os.getppid()
        my_exe_name = os.path.basename(sys.executable).lower() if getattr(sys, "frozen", False) else ""

        # 1. Encerra processos anteriores com o mesmo nome .exe (preserva PID atual e bootloader pai)
        if my_exe_name and my_exe_name not in ("python.exe", "pythonw.exe"):
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    pid = proc.info["pid"]
                    if pid in (my_pid, parent_pid):
                        continue
                    if (proc.info.get("name") or "").lower() == my_exe_name:
                        proc.terminate()
                        try:
                            proc.wait(timeout=2.0)
                        except Exception:
                            proc.kill()
                except Exception:
                    pass

        # 2. Se outro processo Python antigo ainda estiver a segurar a porta 8765, liberta-a
        for conn in psutil.net_connections(kind="inet"):
            try:
                if conn.laddr and conn.laddr.port == PORT and conn.status == psutil.CONN_LISTEN:
                    pid = conn.pid
                    if pid and pid not in (my_pid, parent_pid):
                        p = psutil.Process(pid)
                        pname = (p.name() or "").lower()
                        if "warthog" in pname or "python" in pname:
                            p.terminate()
                            try:
                                p.wait(timeout=2.0)
                            except Exception:
                                p.kill()
            except Exception:
                pass
    except Exception:
        pass


def run_glassmorphism_app():
    """Inicia os subsistemas, gera o perfil XML atualizado e abre o Dashboard."""
    global PORT
    _terminate_previous_instances()
    PORT = _select_available_port(HOST, PORT)
    sc_live = None
    try:
        sc_live = find_sc_live_dir(config.get("star_citizen_live_path"))
    except Exception as exc:
        _log_startup_warn("find_sc_live_dir", exc)

    s_found, t_found = None, None
    try:
        s_found, t_found = watcher.scan_devices()
    except Exception as exc:
        _log_startup_warn("watcher.scan_devices", exc)

    startup_kit = watcher.detected_kit if (s_found is not None or t_found is not None) else config.get("selected_hotas_kit", "warthog")
    engine.set_active_kit(startup_kit)
    try:
        x56_rgb.sync_di_devices(watcher.detected_devices)
        if startup_kit == "saitek_x56":
            if x56_rgb.profile_sync:
                x56_rgb.apply_profile_color(profile_mgr.active_profile_id)
            else:
                x56_rgb.apply_to_hardware()
    except Exception as exc:
        _log_startup_warn("x56_rgb.init", exc)

    if sc_live:
        try:
            xml_p = get_actionmaps_path(sc_live)
            write_profile_to_sc(
                get_mappings_dir(sc_live),
                kit_id=startup_kit,
                mappings=engine.mappings,
                axis_calibration=config.get("axis_calibration"),
                actionmaps_xml_path=xml_p,
                bind_mode="full",
                allow_uac=False,
            )
        except Exception as exc:
            _log_startup_warn("sc_profile_sync", exc)

    try:
        watcher.start()
    except Exception as exc:
        _log_startup_warn("watcher.start", exc)
    try:
        sc_monitor.start()
    except Exception as exc:
        _log_startup_warn("sc_monitor.start", exc)
    try:
        if sc_live:
            sc_grpc.configure(sc_live_dir=sc_live)
        sc_grpc.start()
    except Exception as exc:
        _log_startup_warn("sc_grpc.start", exc)
    try:
        start_axis_streamer()
        start_focus_watcher()
    except Exception as exc:
        _log_startup_warn("background_watchers", exc)
    try:
        star_inventory.start()
    except Exception as exc:
        _log_startup_warn("star_inventory.start", exc)

    global tray_icon_ref
    try:
        tray = WarthogTrayIcon(on_open_dashboard=open_desktop_window)
        tray_icon_ref = tray
        tray.start()
    except Exception as exc:
        _log_startup_warn("tray.start", exc)

    def _bg_update_loop():
        # Verifica ao arrancar (após 3s) e depois a cada 15 minutos — PERGUNTA SEMPRE ao utilizador antes de atualizar!
        time.sleep(3.0)
        while True:
            if config.get("auto_check_updates", True):
                res = check_for_updates(config.get("update_source", ""))
                latest_update_info.clear()
                latest_update_info.update(res)
                has_upd = bool(res.get("update_available"))
                broadcast_threadsafe({
                    "type": "update_status",
                    **latest_update_info,
                    "prompt_user": has_upd,
                    "auto_check_updates": config.get("auto_check_updates", True),
                    "update_source": config.get("update_source", "")
                })
                if has_upd:
                    broadcast_threadsafe({
                        "type": "log",
                        "timestamp": time.strftime("%H:%M:%S"),
                        "text": f"⬆️ Nova atualização detetada ({res.get('latest_version', '')}): {res.get('changelog', '')}",
                        "key_hit": "⬆️ CONFIRMAR UPDATE"
                    })
            time.sleep(900.0)  # Re-verifica a cada 15 minutos

    threading.Thread(target=_bg_update_loop, daemon=True).start()
    threading.Thread(target=open_desktop_window, daemon=True).start()

    print(f"\n⚡ [Warthog SC Commander Pro] Servidor ativo em http://{HOST}:{PORT}")
    uvicorn_kwargs = {"host": HOST, "port": PORT, "log_level": "warning"}
    if getattr(sys, "frozen", False) and (sys.stdout is None or not hasattr(sys.stdout, "isatty") or not sys.stdout.isatty()):
        uvicorn_kwargs["log_config"] = None
    uvicorn.run(app, **uvicorn_kwargs)


if __name__ == "__main__":
    run_glassmorphism_app()
