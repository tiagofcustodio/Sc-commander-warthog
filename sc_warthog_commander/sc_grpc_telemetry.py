"""
Star Citizen Local gRPC Telemetry Client (v6.3)
Liga-se ao servidor gRPC local embutido no Star Citizen (127.0.0.1:2942),
ativado via variável de ambiente GRPC_CLIENT_SERVER_ENABLED=true (4.10.3 LIVE, read-only)
ou server.game.telemetry.enabled 1 (PTU 5.0), sem leitura de memória e 100% compatível com EAC.

Descoberta automática de schema em 3 níveis (à prova de patches futuros):
  1. gRPC Server Reflection (grpc.reflection.v1 & v1alpha) em 127.0.0.1:2942
  2. Extração automática dos FileDescriptorProto embutidos em StarCitizen.exe
     (sc/game/telemetry/v1/types.proto e api.proto — com cache local por tamanho/mtime)
  3. Fallback universal com descodificador protobuf raw (wire-level) + nomes de métodos conhecidos
"""

import os
import re
import time
import json
import struct
import socket
import threading
import subprocess
from typing import Any, Callable, Optional

try:
    import grpc
    GRPC_AVAILABLE = True
except Exception:
    grpc = None
    GRPC_AVAILABLE = False

try:
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory, json_format
    PROTOBUF_AVAILABLE = True
except Exception:
    descriptor_pb2 = descriptor_pool = message_factory = json_format = None
    PROTOBUF_AVAILABLE = False


DEFAULT_GRPC_HOST = "127.0.0.1"
DEFAULT_GRPC_PORT = 2942

# ==============================================================================
# WINDOWS ENV VAR HELPERS (GRPC_CLIENT_SERVER_ENABLED=true)
# ==============================================================================
def check_sc_grpc_env_enabled() -> dict:
    """Verifica se GRPC_CLIENT_SERVER_ENABLED=true está ativo no processo ou no registo do utilizador (HKCU)."""
    proc_val = str(os.environ.get("GRPC_CLIENT_SERVER_ENABLED", "") or "").strip().lower()
    reg_val = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            val, _ = winreg.QueryValueEx(k, "GRPC_CLIENT_SERVER_ENABLED")
            reg_val = str(val or "").strip().lower()
    except Exception:
        pass
    enabled = (reg_val in ("true", "1", "yes")) or (proc_val in ("true", "1", "yes"))
    return {
        "enabled": enabled,
        "registry_value": reg_val,
        "process_value": proc_val,
    }


def set_sc_grpc_env_enabled(enable: bool = True) -> tuple[bool, str]:
    """Define ou remove GRPC_CLIENT_SERVER_ENABLED=true no ambiente do utilizador Windows (via setx / HKCU)."""
    val = "true" if enable else "false"
    try:
        res = subprocess.run(
            ["setx", "GRPC_CLIENT_SERVER_ENABLED", val],
            timeout=15,
            capture_output=True,
            text=True,
        )
        os.environ["GRPC_CLIENT_SERVER_ENABLED"] = val
        if res.returncode == 0:
            if enable:
                return True, (
                    "Variável GRPC_CLIENT_SERVER_ENABLED=true ativada no Windows! "
                    "Reinicia o RSI Launcher e o Star Citizen para abrir o servidor local 127.0.0.1:2942."
                )
            return True, "Variável GRPC_CLIENT_SERVER_ENABLED definida para false."
        return False, f"setx devolveu erro: {(res.stderr or res.stdout).strip()}"
    except Exception as e:
        return False, f"Erro ao configurar variável de ambiente: {e}"


# ==============================================================================
# RAW PROTOBUF WIRE HELPERS (ZERO DEPENDÊNCIAS EXTRA PARA REFLECTION & FALLBACK)
# ==============================================================================
def _encode_varint(n: int) -> bytes:
    out = bytearray()
    n = int(n) & 0xFFFFFFFFFFFFFFFF
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _decode_varint(buf: bytes, pos: int) -> tuple[int, int]:
    shift = 0
    val = 0
    length = len(buf)
    while pos < length:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
        if shift > 70:
            raise ValueError("Invalid varint")
    raise ValueError("Truncated varint")


def _encode_len_delim(field_num: int, payload: bytes) -> bytes:
    tag = (field_num << 3) | 2
    return _encode_varint(tag) + _encode_varint(len(payload)) + payload


def decode_raw_protobuf(buf: bytes, depth: int = 0) -> dict:
    """Descodificador protobuf genérico wire-level (usado como fallback se não houver .proto)."""
    if not buf or depth > 6:
        return {}
    out: dict[str, Any] = {}
    pos = 0
    end = len(buf)
    while pos < end:
        try:
            tag, pos = _decode_varint(buf, pos)
        except ValueError:
            break
        field_num = tag >> 3
        wire_type = tag & 0x7
        if field_num <= 0:
            break
        key = f"f{field_num}"
        val: Any = None
        try:
            if wire_type == 0:  # varint
                val, pos = _decode_varint(buf, pos)
            elif wire_type == 1:  # 64-bit double/fixed64
                if pos + 8 > end:
                    break
                val = struct.unpack_from("<d", buf, pos)[0]
                pos += 8
            elif wire_type == 2:  # length-delimited (string / embedded message / packed)
                ln, pos = _decode_varint(buf, pos)
                if ln < 0 or pos + ln > end:
                    break
                raw = buf[pos:pos + ln]
                pos += ln
                # Tenta texto UTF-8 legível primeiro, caso contrário sub-mensagem protobuf
                is_text = False
                if 0 < len(raw) <= 256:
                    try:
                        txt = raw.decode("utf-8")
                        if all((c.isprintable() or c in "\r\n\t") for c in txt):
                            val = txt
                            is_text = True
                    except UnicodeDecodeError:
                        pass
                if not is_text:
                    sub = decode_raw_protobuf(raw, depth + 1)
                    val = sub if sub else raw.hex()[:64]
            elif wire_type == 5:  # 32-bit float/fixed32
                if pos + 4 > end:
                    break
                val = struct.unpack_from("<f", buf, pos)[0]
                pos += 4
            else:
                break
        except Exception:
            break

        if key in out:
            if not isinstance(out[key], list):
                out[key] = [out[key]]
            out[key].append(val)
        else:
            out[key] = val
    return out


# ==============================================================================
# EXTRAÇÃO AUTOMÁTICA DE DESCRIPTORS (gRPC REFLECTION + StarCitizen.exe)
# ==============================================================================
def _parse_reflection_response_bytes(raw: bytes) -> tuple[list[str], list[bytes]]:
    """
    Extrai (services_list, file_descriptor_protos) de uma resposta ServerReflectionResponse:
      field 4 = file_descriptor_response { repeated bytes file_descriptor_proto = 1; }
      field 6 = list_services_response { repeated ServiceResponse service = 1 { string name = 1; } }
    """
    services: list[str] = []
    fd_protos: list[bytes] = []
    pos = 0
    end = len(raw)
    while pos < end:
        try:
            tag, pos = _decode_varint(raw, pos)
        except ValueError:
            break
        fnum = tag >> 3
        wtype = tag & 0x7
        if wtype == 2:
            ln, pos = _decode_varint(raw, pos)
            chunk = raw[pos:pos + ln]
            pos += ln
            if fnum == 4:  # file_descriptor_response
                sp = 0
                while sp < len(chunk):
                    st, sp = _decode_varint(chunk, sp)
                    if (st & 7) == 2:
                        sln, sp = _decode_varint(chunk, sp)
                        sub = chunk[sp:sp + sln]
                        sp += sln
                        if (st >> 3) == 1:
                            fd_protos.append(sub)
                    elif (st & 7) == 0:
                        _, sp = _decode_varint(chunk, sp)
                    else:
                        break
            elif fnum == 6:  # list_services_response
                sp = 0
                while sp < len(chunk):
                    st, sp = _decode_varint(chunk, sp)
                    if (st & 7) == 2:
                        sln, sp = _decode_varint(chunk, sp)
                        svc_msg = chunk[sp:sp + sln]
                        sp += sln
                        if (st >> 3) == 1:
                            mp = 0
                            while mp < len(svc_msg):
                                mt, mp = _decode_varint(svc_msg, mp)
                                if (mt & 7) == 2:
                                    mln, mp = _decode_varint(svc_msg, mp)
                                    nm = svc_msg[mp:mp + mln]
                                    mp += mln
                                    if (mt >> 3) == 1:
                                        services.append(nm.decode("utf-8", errors="ignore"))
                                else:
                                    break
                    else:
                        break
        elif wtype == 0:
            _, pos = _decode_varint(raw, pos)
        elif wtype == 1:
            pos += 8
        elif wtype == 5:
            pos += 4
        else:
            break
    return services, fd_protos


def _discover_via_grpc_reflection(channel) -> tuple[list[bytes], list[str]]:
    """Consulta grpc.reflection.v1 / v1alpha para obter os FileDescriptorProto do servidor."""
    if not GRPC_AVAILABLE:
        return [], []

    for refl_path in (
        "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
        "/grpc.reflection.v1alpha.ServerReflection/ServerReflectionInfo",
    ):
        try:
            call = channel.stream_stream(
                refl_path,
                request_serializer=lambda x: x,
                response_deserializer=lambda x: x,
            )
            # Request 1: list_services = "" (field 7)
            req_list = _encode_len_delim(7, b"")
            responses = list(call(iter([req_list]), timeout=3.0))
            services: list[str] = []
            for resp in responses:
                svcs, _ = _parse_reflection_response_bytes(resp)
                services.extend(svcs)
            if not services:
                continue

            # Request 2: file_containing_symbol (field 4) para cada serviço telemetry/game
            target_svcs = [s for s in services if "telemetry" in s.lower() or "sc.game" in s.lower()] or services
            reqs = [_encode_len_delim(4, s.encode("utf-8")) for s in target_svcs]
            fd_bytes: list[bytes] = []
            seen = set()
            for resp in call(iter(reqs), timeout=4.0):
                _, fds = _parse_reflection_response_bytes(resp)
                for fd in fds:
                    if fd not in seen:
                        seen.add(fd)
                        fd_bytes.append(fd)
            if fd_bytes or services:
                return fd_bytes, services
        except Exception:
            continue
    return [], []


def extract_sc_descriptors_from_exe(exe_path: str, cache_path: Optional[str] = None) -> list[bytes]:
    """
    Extrai os FileDescriptorProto embutidos no StarCitizen.exe (sc/game/telemetry/v1/*.proto)
    tal como o sc_make_proto, com cache em disco para não reler o executável em cada arranque.
    """
    if not PROTOBUF_AVAILABLE or not exe_path or not os.path.isfile(exe_path):
        return []

    try:
        st = os.stat(exe_path)
        sig = f"{st.st_size}:{int(st.st_mtime)}"
        if cache_path and os.path.isfile(cache_path):
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if cached.get("sig") == sig and isinstance(cached.get("fds_hex"), list) and cached["fds_hex"]:
                return [bytes.fromhex(h) for h in cached["fds_hex"]]
    except Exception:
        sig = ""

    found_fds: list[bytes] = []
    seen_names: set[str] = set()
    markers = [
        b"sc/game/telemetry/v1/types.proto",
        b"sc/game/telemetry/v1/api.proto",
        b"game_telemetry.proto",
        b"telemetry.proto",
    ]
    chunk_size = 8 * 1024 * 1024
    overlap = 65536

    try:
        with open(exe_path, "rb") as f:
            tail = b""
            while True:
                blk = f.read(chunk_size)
                if not blk:
                    break
                buf = tail + blk
                for mk in markers:
                    start = 0
                    while True:
                        idx = buf.find(mk, start)
                        if idx == -1:
                            break
                        start = idx + len(mk)
                        # Um FileDescriptorProto começa com 0x0A <len(name)> <name>
                        if idx >= 2 and buf[idx - 2] == 0x0A and buf[idx - 1] == len(mk):
                            fd_start = idx - 2
                            # Procura o tamanho válido por tentativa decrescente/crescente via ParseFromString
                            window = buf[fd_start:fd_start + 131072]
                            parsed_bytes = _carve_file_descriptor_proto(window, mk.decode("ascii"))
                            if parsed_bytes:
                                fdp = descriptor_pb2.FileDescriptorProto()
                                fdp.ParseFromString(parsed_bytes)
                                if fdp.name not in seen_names:
                                    seen_names.add(fdp.name)
                                    found_fds.append(parsed_bytes)
                tail = buf[-overlap:] if len(buf) > overlap else buf
    except Exception:
        pass

    if found_fds and cache_path:
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as cf:
                json.dump({"sig": sig, "fds_hex": [b.hex() for b in found_fds]}, cf)
        except Exception:
            pass
    return found_fds


def _carve_file_descriptor_proto(window: bytes, expected_name: str) -> Optional[bytes]:
    """Caminha pelos campos wire-format de um FileDescriptorProto até ao fim exato da estrutura."""
    pos = 0
    end = len(window)
    valid_top_fields = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14}
    last_good = 0
    while pos < end:
        try:
            tag, next_pos = _decode_varint(window, pos)
        except ValueError:
            break
        fnum = tag >> 3
        wtype = tag & 0x7
        if fnum not in valid_top_fields:
            break
        if wtype == 0:
            try:
                _, next_pos = _decode_varint(window, next_pos)
            except ValueError:
                break
        elif wtype == 2:
            try:
                ln, next_pos = _decode_varint(window, next_pos)
            except ValueError:
                break
            if ln < 0 or next_pos + ln > end or ln > 65536:
                break
            next_pos += ln
        else:
            break
        pos = next_pos
        last_good = pos

    if last_good < len(expected_name) + 4:
        return None
    candidate = window[:last_good]
    try:
        fdp = descriptor_pb2.FileDescriptorProto()
        fdp.ParseFromString(candidate)
        if fdp.name == expected_name and (len(fdp.message_type) > 0 or len(fdp.service) > 0):
            return candidate
    except Exception:
        return None
    return None


# ==============================================================================
# NORMALIZADOR DE TELEMETRIA (MAPEIA QUALQUER SCHEMA 4.10.3 / 5.0 PARA JSON UNIFICADO)
# ==============================================================================
def create_default_telemetry_state() -> dict:
    return {
        "connected": False,
        "simulated": False,
        "status": "idle",
        "message": "A aguardar servidor gRPC do Star Citizen (127.0.0.1:2942)...",
        "endpoint": f"{DEFAULT_GRPC_HOST}:{DEFAULT_GRPC_PORT}",
        "active_method": "",
        "schema_source": "",
        "packets_received": 0,
        "last_update_ts": 0.0,
        "env_var": check_sc_grpc_env_enabled(),
        # Voo & Ambiente
        "flight": {
            "speed_ms": 0.0,
            "altitude_m": 0.0,
            "heading_deg": 0.0,
            "g_force": 0.0,
            "quantum_active": False,
            "flight_mode": "STANDBY",
        },
        "environment": {
            "external_temp_c": 21.0,
            "radiation_level": 0.0,
            "pressure_atm": 1.0,
        },
        # Sistemas da Nave / Veículo
        "ship": {
            "in_vehicle": False,
            "vehicle_name": "",
            "hull_hp_pct": 100.0,
            "shield_pct": 100.0,
            "fuel_pct": 100.0,
            "quantum_fuel_pct": 100.0,
            "power_on": True,
            "engines_on": True,
            "weapons_on": True,
            "shields_on": True,
            "ammo_pct": 100.0,
            "countermeasures_decoy": 0,
            "countermeasures_noise": 0,
            "doors_open": False,
            "lights_on": False,
            "landing_gear_down": False,
            "vtol_on": False,
            "warnings": [],
            "taking_vehicle_damage": False,
            "last_vehicle_damage_ts": 0.0,
        },
        # Vitais do Piloto / Personagem
        "player": {
            "health_pct": 100.0,
            "oxygen_pct": 100.0,
            "hunger_pct": 100.0,
            "thirst_pct": 100.0,
            "balance_auec": 0,
            "bleeding": False,
            "taking_player_damage": False,
            "last_player_damage_ts": 0.0,
        },
        "raw_preview": {},
    }


def _flatten_dict(d: Any, prefix: str = "", out: Optional[dict] = None) -> dict[str, Any]:
    if out is None:
        out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            nk = f"{prefix}.{k}".lower() if prefix else str(k).lower()
            if isinstance(v, (dict, list)):
                _flatten_dict(v, nk, out)
            else:
                out[nk] = v
    elif isinstance(d, list):
        for i, item in enumerate(d[:16]):
            _flatten_dict(item, f"{prefix}[{i}]", out)
    elif prefix:
        out[prefix] = d
    return out


def _pick_float(flat: dict[str, Any], patterns: tuple[str, ...]) -> Optional[float]:
    for pat in patterns:
        for k, v in flat.items():
            if pat in k and isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
    return None


def _pick_bool(flat: dict[str, Any], patterns: tuple[str, ...]) -> Optional[bool]:
    for pat in patterns:
        for k, v in flat.items():
            if pat in k:
                if isinstance(v, bool):
                    return v
                if isinstance(v, (int, float)):
                    return bool(v)
                if isinstance(v, str) and v.lower() in ("true", "false", "1", "0", "on", "off", "open", "closed", "down", "up"):
                    return v.lower() in ("true", "1", "on", "open", "down")
    return None


def _pick_str(flat: dict[str, Any], patterns: tuple[str, ...]) -> Optional[str]:
    for pat in patterns:
        for k, v in flat.items():
            if pat in k and isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _norm_pct(val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    if 0.0 <= val <= 1.0:
        return round(val * 100.0, 1)
    return round(max(0.0, min(100.0, val)), 1)


def merge_telemetry_payload(state: dict, payload_dict: dict, now_ts: Optional[float] = None) -> dict:
    """
    Atualiza o estado unificado de telemetria a partir de qualquer payload JSON/dict
    proveniente do stream gRPC do Star Citizen (4.10.3 LIVE ou 5.0 PTU) e deteta
    automaticamente eventos instantâneos de Dano Pessoal e Dano no Veículo!
    """
    now = now_ts if now_ts is not None else time.time()
    flat = _flatten_dict(payload_dict)

    prev_player_hp = float(state["player"].get("health_pct", 100.0))
    prev_ship_hull = float(state["ship"].get("hull_hp_pct", 100.0))
    prev_ship_shld = float(state["ship"].get("shield_pct", 100.0))

    # --- VOO ---
    spd = _pick_float(flat, ("speed", "velocity_mag", "airspeed", "forward_speed", "linear_velocity"))
    if spd is not None:
        state["flight"]["speed_ms"] = round(abs(spd), 1)
    alt = _pick_float(flat, ("altitude", "agl", "elevation"))
    if alt is not None:
        state["flight"]["altitude_m"] = round(alt, 1)
    hdg = _pick_float(flat, ("heading", "bearing", "compass", "yaw_deg"))
    if hdg is not None:
        state["flight"]["heading_deg"] = round(hdg % 360.0, 1)
    gf = _pick_float(flat, ("g_force", "gforce", "g_load"))
    if gf is not None:
        state["flight"]["g_force"] = round(gf, 2)
    q_act = _pick_bool(flat, ("quantum_active", "in_quantum", "quantum_travel", "qdrive_active", "spooling"))
    if q_act is not None:
        state["flight"]["quantum_active"] = q_act
    fmode = _pick_str(flat, ("flight_mode", "master_mode", "operator_mode"))
    if fmode:
        state["flight"]["flight_mode"] = fmode.upper()

    # --- AMBIENTE ---
    ext_t = _pick_float(flat, ("external_temp", "ambient_temp", "temperature", "env_temp"))
    if ext_t is not None:
        state["environment"]["external_temp_c"] = round(ext_t, 1)
    rad = _pick_float(flat, ("radiation", "rem", "sievert"))
    if rad is not None:
        state["environment"]["radiation_level"] = round(max(0.0, rad), 2)

    # --- SISTEMAS DA NAVE / VEÍCULO ---
    vname = _pick_str(flat, ("vehicle_name", "ship_name", "ship_class", "vehicle_type"))
    if vname:
        state["ship"]["vehicle_name"] = vname
        state["ship"]["in_vehicle"] = True
    in_veh = _pick_bool(flat, ("in_vehicle", "in_ship", "is_piloting", "in_cockpit"))
    if in_veh is not None:
        state["ship"]["in_vehicle"] = in_veh

    hull = _norm_pct(_pick_float(flat, ("hull_hp", "hull_health", "hull_integrity", "vehicle_health", "ship_health", "hull_pct")))
    if hull is not None:
        state["ship"]["hull_hp_pct"] = hull
    shld = _norm_pct(_pick_float(flat, ("shield_pct", "shield_health", "shield_ratio", "shields_total", "shield_level")))
    if shld is not None:
        state["ship"]["shield_pct"] = shld
    fuel = _norm_pct(_pick_float(flat, ("hydrogen_fuel", "fuel_pct", "fuel_level", "fuel_ratio", "thruster_fuel")))
    if fuel is not None:
        state["ship"]["fuel_pct"] = fuel
    qfuel = _norm_pct(_pick_float(flat, ("quantum_fuel", "qfuel")))
    if qfuel is not None:
        state["ship"]["quantum_fuel_pct"] = qfuel

    pwr = _pick_bool(flat, ("power_on", "ship_power", "power_state", "power_enabled"))
    if pwr is not None:
        state["ship"]["power_on"] = pwr
    eng = _pick_bool(flat, ("engines_on", "thrusters_on", "engine_power"))
    if eng is not None:
        state["ship"]["engines_on"] = eng
    wpn = _pick_bool(flat, ("weapons_on", "weapon_power"))
    if wpn is not None:
        state["ship"]["weapons_on"] = wpn
    shd_on = _pick_bool(flat, ("shields_on", "shield_power"))
    if shd_on is not None:
        state["ship"]["shields_on"] = shd_on

    ammo = _norm_pct(_pick_float(flat, ("ammo_pct", "weapon_ammo", "capacitor_ammo")))
    if ammo is not None:
        state["ship"]["ammo_pct"] = ammo
    decoy = _pick_float(flat, ("decoy", "flare"))
    if decoy is not None:
        state["ship"]["countermeasures_decoy"] = int(max(0, decoy))
    noise = _pick_float(flat, ("noise", "chaff"))
    if noise is not None:
        state["ship"]["countermeasures_noise"] = int(max(0, noise))

    doors = _pick_bool(flat, ("doors_open", "door_open", "ramp_open"))
    if doors is not None:
        state["ship"]["doors_open"] = doors
    lights = _pick_bool(flat, ("lights_on", "headlights", "exterior_lights"))
    if lights is not None:
        state["ship"]["lights_on"] = lights
    gear = _pick_bool(flat, ("landing_gear", "gear_down", "landing_system"))
    if gear is not None:
        state["ship"]["landing_gear_down"] = gear
    vtol = _pick_bool(flat, ("vtol_on", "vtol_active", "vtol_mode"))
    if vtol is not None:
        state["ship"]["vtol_on"] = vtol

    # Avisos (Warnings) — suporta listas na raiz ou aninhadas (ex.: ship.warnings / vehicle.warnings) e flags booleanas
    warnings_set = set()
    had_warnings_field = ("warnings" in payload_dict)
    if isinstance(payload_dict.get("warnings"), list):
        for w in payload_dict["warnings"]:
            if str(w).strip():
                warnings_set.add(str(w).strip().lower())
    for fk, fv in flat.items():
        if "warning" in fk or "alert" in fk:
            had_warnings_field = True
            if isinstance(fv, str) and fv.strip() and fv.strip().lower() not in ("none", "false", "0", "off", "ok"):
                warnings_set.add(fv.strip().lower())
    warn_checks = {
        "missile_lock": ("missile_lock", "missile_warning", "incoming_missile", "missile_alert"),
        "master_warning": ("master_warning", "critical_warning", "alarm_active"),
        "shield_down": ("shield_down", "shields_down"),
        "hull_damage": ("hull_damage", "hull_critical", "major_torque"),
        "low_fuel": ("low_fuel", "fuel_warning"),
        "overheat": ("overheat", "thermal_warning"),
    }
    for w_code, pats in warn_checks.items():
        if _pick_bool(flat, pats):
            warnings_set.add(w_code)
    if warnings_set or had_warnings_field:
        state["ship"]["warnings"] = sorted(warnings_set)

    # --- VITAIS DO PILOTO ---
    php = _norm_pct(_pick_float(flat, ("player_health", "actor_health", "character_health", "health_pct", "vitals.health", "health")))
    if php is not None:
        state["player"]["health_pct"] = php
    oxy = _norm_pct(_pick_float(flat, ("oxygen", "o2_pct", "o2_level")))
    if oxy is not None:
        state["player"]["oxygen_pct"] = oxy
    hun = _norm_pct(_pick_float(flat, ("hunger", "nutrition", "food")))
    if hun is not None:
        state["player"]["hunger_pct"] = hun
    thi = _norm_pct(_pick_float(flat, ("thirst", "hydration", "water")))
    if thi is not None:
        state["player"]["thirst_pct"] = thi
    bal = _pick_float(flat, ("balance", "auec", "money", "wallet"))
    if bal is not None:
        state["player"]["balance_auec"] = int(bal)
    bleed = _pick_bool(flat, ("bleeding", "injured", "incapacitated"))
    if bleed is not None:
        state["player"]["bleeding"] = bleed

    # Deteção automática de impacto / dano instantâneo (queda > 0.8% em saúde ou casco/escudos)
    if state["player"]["health_pct"] < prev_player_hp - 0.8:
        state["player"]["last_player_damage_ts"] = now
    state["player"]["taking_player_damage"] = (now - float(state["player"].get("last_player_damage_ts", 0.0))) < 2.8

    if (
        state["ship"]["hull_hp_pct"] < prev_ship_hull - 0.8
        or state["ship"]["shield_pct"] < prev_ship_shld - 3.0
    ):
        state["ship"]["last_vehicle_damage_ts"] = now
    state["ship"]["taking_vehicle_damage"] = (now - float(state["ship"].get("last_vehicle_damage_ts", 0.0))) < 2.8

    state["last_update_ts"] = now
    return state


# ==============================================================================
# CLIENTE gRPC EM BACKGROUND (127.0.0.1:2942) + SIMULADOR INTEGRADO
# ==============================================================================
class StarCitizenGRPCTelemetryClient:
    """
    Cliente gRPC assíncrono em thread dedicada para 127.0.0.1:2942.
    - Reconecta automaticamente quando o Star Citizen abrir o servidor gRPC.
    - Descobre dinamicamente o schema (Reflection -> StarCitizen.exe -> Fallback wire decoder).
    - Permite simular eventos de telemetria (dano pessoal, dano na nave, míssil, quantum, radiação)
      para testar luzes Razer Chroma, Philips Ambilight e X56 RGB mesmo fora do jogo!
    """

    KNOWN_STREAM_METHODS = [
        "/sc.game.telemetry.v1.GameTelemetryService/StreamTelemetry",
        "/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream",
        "/sc.game.telemetry.v1.GameTelemetryService/SubscribeTelemetry",
        "/sc.game.telemetry.v1.GameTelemetryService/Subscribe",
        "/sc.game.telemetry.v1.GameTelemetryService/GetTelemetryStream",
    ]

    def __init__(
        self,
        host: str = DEFAULT_GRPC_HOST,
        port: int = DEFAULT_GRPC_PORT,
        enabled: bool = True,
        sc_live_dir: Optional[str] = None,
        cache_dir: Optional[str] = None,
    ):
        self.host = str(host or DEFAULT_GRPC_HOST).strip() or DEFAULT_GRPC_HOST
        self.port = int(port or DEFAULT_GRPC_PORT)
        self.enabled = bool(enabled)
        self.sc_live_dir = sc_live_dir or ""
        self.cache_dir = cache_dir or ""

        self._lock = threading.Lock()
        self.state = create_default_telemetry_state()
        self.state["endpoint"] = f"{self.host}:{self.port}"
        self.on_telemetry_update: Optional[Callable[[dict], None]] = None

        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._sim_until_ts: float = 0.0

        # Descriptor pool dinâmico (preenchido via reflection ou StarCitizen.exe)
        self._pool = None
        self._stream_methods: list[tuple[str, Any, Any]] = []
        self._schema_loaded = False

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_evt.set()

    def configure(self, host: Optional[str] = None, port: Optional[int] = None, enabled: Optional[bool] = None, sc_live_dir: Optional[str] = None):
        with self._lock:
            if host is not None:
                self.host = str(host).strip() or DEFAULT_GRPC_HOST
            if port is not None:
                try:
                    self.port = max(1, min(65535, int(port)))
                except (TypeError, ValueError):
                    pass
            if enabled is not None:
                self.enabled = bool(enabled)
            if sc_live_dir is not None:
                self.sc_live_dir = sc_live_dir
            self.state["endpoint"] = f"{self.host}:{self.port}"
            self.state["env_var"] = check_sc_grpc_env_enabled()

    def refresh_env_status(self) -> dict:
        with self._lock:
            self.state["env_var"] = check_sc_grpc_env_enabled()
        return self.get_snapshot()

    def get_snapshot(self) -> dict:
        with self._lock:
            now = time.time()
            # Limpa flags instantâneas de impacto após 2.8s
            self.state["player"]["taking_player_damage"] = (
                now - float(self.state["player"].get("last_player_damage_ts", 0.0))
            ) < 2.8
            self.state["ship"]["taking_vehicle_damage"] = (
                now - float(self.state["ship"].get("last_vehicle_damage_ts", 0.0))
            ) < 2.8
            if self.state.get("simulated") and now > self._sim_until_ts:
                self.state["simulated"] = False
            snap = json.loads(json.dumps(self.state))
        return snap

    def _emit_update(self):
        if self.on_telemetry_update:
            try:
                self.on_telemetry_update(self.get_snapshot())
            except Exception:
                pass

    def _is_port_open(self, timeout: float = 0.45) -> bool:
        try:
            with socket.create_connection((self.host, self.port), timeout=timeout):
                return True
        except OSError:
            return False

    def _load_descriptors_into_pool(self, fd_bytes_list: list[bytes], source_label: str) -> bool:
        if not PROTOBUF_AVAILABLE or not fd_bytes_list:
            return False
        try:
            pool = descriptor_pool.DescriptorPool()
            # Adiciona dependências primeiro (types.proto antes de api.proto)
            parsed = []
            for raw in fd_bytes_list:
                fdp = descriptor_pb2.FileDescriptorProto()
                fdp.ParseFromString(raw)
                parsed.append(fdp)
            parsed.sort(key=lambda x: (0 if "types" in x.name.lower() else 1, len(x.dependency)))
            for fdp in parsed:
                try:
                    pool.Add(fdp)
                except Exception:
                    pass

            discovered_methods = []
            for fdp in parsed:
                pkg = fdp.package
                for svc in fdp.service:
                    full_svc = f"{pkg}.{svc.name}" if pkg else svc.name
                    for m in svc.method:
                        if m.server_streaming:
                            in_name = m.input_type.lstrip(".")
                            out_name = m.output_type.lstrip(".")
                            in_cls = None
                            out_cls = None
                            try:
                                in_cls = message_factory.GetMessageClass(pool.FindMessageTypeByName(in_name))
                            except Exception:
                                pass
                            try:
                                out_cls = message_factory.GetMessageClass(pool.FindMessageTypeByName(out_name))
                            except Exception:
                                pass
                            discovered_methods.append((f"/{full_svc}/{m.name}", in_cls, out_cls))
            if discovered_methods:
                self._pool = pool
                self._stream_methods = discovered_methods
                self._schema_loaded = True
                with self._lock:
                    self.state["schema_source"] = source_label
                return True
        except Exception:
            pass
        return False

    def _ensure_schema(self, channel):
        if self._schema_loaded:
            return
        # 1. Tenta gRPC Server Reflection diretamente no 127.0.0.1:2942
        fds, _svcs = _discover_via_grpc_reflection(channel)
        if fds and self._load_descriptors_into_pool(fds, "gRPC Reflection (ao vivo)"):
            return
        # 2. Tenta extrair FileDescriptorProto embutidos no StarCitizen.exe
        if self.sc_live_dir:
            exe_p = os.path.join(self.sc_live_dir, "Bin64", "StarCitizen.exe")
            cache_p = os.path.join(self.cache_dir, "sc_telemetry_descriptors.json") if self.cache_dir else None
            exe_fds = extract_sc_descriptors_from_exe(exe_p, cache_path=cache_p)
            if exe_fds and self._load_descriptors_into_pool(exe_fds, "StarCitizen.exe (proto extraído)"):
                return
        with self._lock:
            self.state["schema_source"] = "Wire Decoder Dinâmico (fallback)"

    def _run_loop(self):
        while not self._stop_evt.is_set():
            if not self.enabled or not GRPC_AVAILABLE:
                with self._lock:
                    self.state["connected"] = False
                    self.state["status"] = "disabled" if not self.enabled else "no_grpc"
                    self.state["message"] = (
                        "Telemetria gRPC desativada."
                        if not self.enabled
                        else "Biblioteca grpcio indisponível."
                    )
                time.sleep(1.5)
                continue

            if not self._is_port_open():
                with self._lock:
                    was_conn = self.state["connected"]
                    self.state["connected"] = False
                    self.state["status"] = "waiting"
                    env_ok = check_sc_grpc_env_enabled()["enabled"]
                    self.state["env_var"] = check_sc_grpc_env_enabled()
                    self.state["message"] = (
                        f"A aguardar Star Citizen abrir {self.host}:{self.port}..."
                        if env_ok
                        else f"Servidor {self.host}:{self.port} offline — ativa GRPC_CLIENT_SERVER_ENABLED=true e reinicia o RSI Launcher/SC."
                    )
                if was_conn:
                    self._emit_update()
                time.sleep(2.0)
                continue

            # Porta aberta! Liga canal gRPC local (insecure localhost, sem EAC/memória)
            channel = None
            try:
                channel = grpc.insecure_channel(f"{self.host}:{self.port}")
                self._ensure_schema(channel)

                candidates = list(self._stream_methods)
                known_paths = {c[0] for c in candidates}
                for m_path in self.KNOWN_STREAM_METHODS:
                    if m_path not in known_paths:
                        candidates.append((m_path, None, None))

                stream_ok = False
                for method_path, req_cls, resp_cls in candidates:
                    if self._stop_evt.is_set() or not self.enabled:
                        break
                    try:
                        req_bytes = req_cls().SerializeToString() if req_cls else b""
                        rpc = channel.unary_stream(
                            method_path,
                            request_serializer=lambda x: x,
                            response_deserializer=lambda x: x,
                        )
                        with self._lock:
                            self.state["connected"] = True
                            self.state["simulated"] = False
                            self.state["status"] = "connected"
                            self.state["active_method"] = method_path
                            self.state["message"] = f"Conectado ao Star Citizen gRPC ({self.host}:{self.port})"
                        self._emit_update()

                        for raw_msg in rpc(req_bytes):
                            if self._stop_evt.is_set() or not self.enabled:
                                break
                            stream_ok = True
                            payload_dict = self._decode_message(raw_msg, resp_cls)
                            if payload_dict:
                                with self._lock:
                                    self.state["packets_received"] = int(self.state.get("packets_received", 0)) + 1
                                    self.state["raw_preview"] = {k: v for k, v in list(payload_dict.items())[:12]}
                                    merge_telemetry_payload(self.state, payload_dict)
                                self._emit_update()
                    except grpc.RpcError as e:
                        code = e.code()
                        if code == grpc.StatusCode.UNIMPLEMENTED:
                            continue
                        break
                    if stream_ok:
                        break
            except Exception as e:
                with self._lock:
                    self.state["connected"] = False
                    self.state["status"] = "error"
                    self.state["message"] = f"Erro gRPC {self.host}:{self.port}: {e}"
            finally:
                if channel is not None:
                    try:
                        channel.close()
                    except Exception:
                        pass
            time.sleep(2.0)

    def _decode_message(self, raw_msg: bytes, resp_cls: Any) -> dict:
        if resp_cls is not None and json_format is not None:
            try:
                inst = resp_cls()
                inst.ParseFromString(raw_msg)
                return json_format.MessageToDict(inst, preserving_proto_field_name=True)
            except Exception:
                pass
        return decode_raw_protobuf(raw_msg)

    # --------------------------------------------------------------------------
    # SIMULADOR DE CENÁRIOS DE TELEMETRIA (PARA TESTAR LUZES SEM ENTRAR NO JOGO!)
    # --------------------------------------------------------------------------
    def simulate_scenario(self, scenario: str) -> dict:
        """Injeta um cenário realista de telemetria para testar Razer Chroma, Philips Ambilight e X56 RGB."""
        sc = str(scenario or "normal").strip().lower()
        now = time.time()
        with self._lock:
            self.state["simulated"] = (sc != "stop")
            self._sim_until_ts = (now + 8.0) if sc == "normal" else ((now + 20.0) if sc != "stop" else 0.0)
            self.state["packets_received"] = int(self.state.get("packets_received", 0)) + 1

            # Sempre repõe uma base limpa antes de aplicar o cenário escolhido (evita bleeding/warnings presos de testes anteriores!)
            self.state["player"]["health_pct"] = 100.0
            self.state["player"]["oxygen_pct"] = 100.0
            self.state["player"]["hunger_pct"] = 95.0
            self.state["player"]["thirst_pct"] = 92.0
            self.state["player"]["bleeding"] = False
            self.state["player"]["last_player_damage_ts"] = 0.0
            self.state["ship"]["in_vehicle"] = True
            self.state["ship"]["vehicle_name"] = "Aegis Gladius"
            self.state["ship"]["hull_hp_pct"] = 100.0
            self.state["ship"]["shield_pct"] = 100.0
            self.state["ship"]["fuel_pct"] = 86.0
            self.state["ship"]["quantum_fuel_pct"] = 92.0
            self.state["ship"]["power_on"] = True
            self.state["ship"]["lights_on"] = True
            self.state["ship"]["landing_gear_down"] = False
            self.state["ship"]["warnings"] = []
            self.state["ship"]["last_vehicle_damage_ts"] = 0.0
            self.state["flight"]["speed_ms"] = 215.0
            self.state["flight"]["altitude_m"] = 1840.0
            self.state["flight"]["heading_deg"] = 142.0
            self.state["flight"]["quantum_active"] = False
            self.state["flight"]["flight_mode"] = "SCM"
            self.state["environment"]["external_temp_c"] = -18.0
            self.state["environment"]["radiation_level"] = 0.0

            if sc in ("normal", "stop"):
                pass
            elif sc == "player_damage":
                self.state["player"]["health_pct"] = 32.0
                self.state["player"]["bleeding"] = True
                self.state["player"]["last_player_damage_ts"] = now
                self.state["ship"]["in_vehicle"] = False
                self.state["ship"]["warnings"] = []
            elif sc == "vehicle_damage":
                self.state["ship"]["in_vehicle"] = True
                self.state["ship"]["vehicle_name"] = "Aegis Gladius"
                self.state["ship"]["hull_hp_pct"] = 44.0
                self.state["ship"]["shield_pct"] = 18.0
                self.state["ship"]["last_vehicle_damage_ts"] = now
                self.state["ship"]["warnings"] = ["hull_damage", "shield_down"]
                self.state["flight"]["speed_ms"] = 340.0
            elif sc == "missile_warning":
                self.state["ship"]["in_vehicle"] = True
                self.state["ship"]["warnings"] = ["missile_lock", "master_warning"]
                self.state["flight"]["speed_ms"] = 420.0
            elif sc == "low_shields":
                self.state["ship"]["in_vehicle"] = True
                self.state["ship"]["hull_hp_pct"] = 85.0
                self.state["ship"]["shield_pct"] = 12.0
                self.state["ship"]["warnings"] = ["shield_down"]
                self.state["ship"]["last_vehicle_damage_ts"] = 0.0
            elif sc == "low_oxygen":
                self.state["player"]["oxygen_pct"] = 18.0
                self.state["player"]["health_pct"] = 80.0
                self.state["ship"]["in_vehicle"] = False
            elif sc == "radiation":
                self.state["environment"]["radiation_level"] = 48.5
                self.state["environment"]["external_temp_c"] = 135.0
                self.state["player"]["health_pct"] = 76.0
                self.state["ship"]["warnings"] = []
            elif sc == "low_fuel":
                self.state["ship"]["in_vehicle"] = True
                self.state["ship"]["fuel_pct"] = 11.0
                self.state["ship"]["hull_hp_pct"] = 95.0
                self.state["ship"]["shield_pct"] = 100.0
                self.state["ship"]["warnings"] = ["low_fuel"]
            elif sc == "quantum":
                self.state["ship"]["in_vehicle"] = True
                self.state["flight"]["quantum_active"] = True
                self.state["flight"]["flight_mode"] = "NAV-QT"
                self.state["flight"]["speed_ms"] = 198500000.0
                self.state["ship"]["warnings"] = []
            elif sc == "on_foot":
                self.state["ship"]["in_vehicle"] = False
                self.state["player"]["health_pct"] = 100.0
                self.state["player"]["oxygen_pct"] = 100.0
                self.state["flight"]["speed_ms"] = 0.0
                self.state["flight"]["quantum_active"] = False
                self.state["ship"]["warnings"] = []
                self.state["environment"]["radiation_level"] = 0.0

            self.state["last_update_ts"] = now

        snap = self.get_snapshot()
        self._emit_update()
        return snap
