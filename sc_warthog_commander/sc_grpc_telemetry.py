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
            tmp_cache = cache_path + ".tmp"
            with open(tmp_cache, "w", encoding="utf-8") as cf:
                json.dump({"sig": sig, "fds_hex": [b.hex() for b in found_fds]}, cf)
            os.replace(tmp_cache, cache_path)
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
# SCHEMA EMBUTIDO OFICIAL SC 4.10.3 (FALLBACK GARANTIDO SEM DEPENDER DO .EXE)
# ==============================================================================
def _build_builtin_sc_v1_descriptors() -> list[bytes]:
    """Constrói os FileDescriptorProto oficiais de sc/game/telemetry/v1 (types.proto + api.proto)."""
    if not PROTOBUF_AVAILABLE:
        return []
    F = descriptor_pb2.FieldDescriptorProto

    def _add_field(msg, num, name, ftype, type_name="", label=F.LABEL_OPTIONAL):
        fld = msg.field.add()
        fld.number = num
        fld.name = name
        fld.type = ftype
        fld.label = label
        if type_name:
            fld.type_name = type_name

    def _add_enum(parent, name, values):
        en = parent.enum_type.add()
        en.name = name
        for num, vname in values:
            ev = en.value.add()
            ev.number = num
            ev.name = vname

    types_fd = descriptor_pb2.FileDescriptorProto()
    types_fd.name = "sc/game/telemetry/v1/types.proto"
    types_fd.package = "sc.game.telemetry.v1"
    types_fd.syntax = "proto3"

    _add_enum(types_fd, "VehicleComponentDeploymentState", [
        (0, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_UNSPECIFIED"),
        (1, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"),
        (2, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING"),
        (3, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"),
        (4, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTING"),
    ])
    _add_enum(types_fd, "VehicleType", [
        (0, "VEHICLE_TYPE_UNSPECIFIED"), (1, "VEHICLE_TYPE_SPACESHIP"),
        (2, "VEHICLE_TYPE_GROUND"), (3, "VEHICLE_TYPE_GRAVLEV"), (4, "VEHICLE_TYPE_BOAT"),
    ])
    _add_enum(types_fd, "ActorLocomotionState", [
        (0, "ACTOR_LOCOMOTION_STATE_UNSPECIFIED"), (1, "ACTOR_LOCOMOTION_STATE_ON_FOOT"),
        (2, "ACTOR_LOCOMOTION_STATE_EVA"), (3, "ACTOR_LOCOMOTION_STATE_SEATED"),
    ])
    _add_enum(types_fd, "ActorCrewRole", [
        (0, "ACTOR_CREW_ROLE_UNSPECIFIED"), (1, "ACTOR_CREW_ROLE_PILOT"),
        (2, "ACTOR_CREW_ROLE_GUNNER"), (3, "ACTOR_CREW_ROLE_CREW"),
    ])

    m = types_fd.message_type.add(); m.name = "Availability"
    _add_field(m, 1, "enabled", F.TYPE_BOOL)
    _add_field(m, 2, "active", F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "Gauge"
    _add_field(m, 1, "current", F.TYPE_FLOAT)
    _add_field(m, 2, "max", F.TYPE_FLOAT)

    m = types_fd.message_type.add(); m.name = "VehicleDoorState"
    _add_enum(m, "DoorOpenState", [(0, "DOOR_OPEN_STATE_UNSPECIFIED"), (1, "DOOR_OPEN_STATE_OPENED"), (2, "DOOR_OPEN_STATE_CLOSED")])
    _add_enum(m, "DoorLockState", [(0, "DOOR_LOCK_STATE_UNSPECIFIED"), (1, "DOOR_LOCK_STATE_UNLOCKED"), (2, "DOOR_LOCK_STATE_LOCKED")])
    _add_field(m, 1, "open_state", F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleDoorState.DoorOpenState")
    _add_field(m, 2, "lock_state", F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleDoorState.DoorLockState")

    m = types_fd.message_type.add(); m.name = "VehicleFlightSettings"
    for num, nm in [(1, "ifcs_coupled"), (2, "ifcs_esp"), (3, "ifcs_gravity_compensation"), (4, "ifcs_g_safe"),
                    (5, "ifcs_cruise_mode"), (7, "ifcs_speed_limiter"), (8, "ifcs_proximity_assist"),
                    (9, "ifcs_proximity_assist_landing"), (10, "ifcs_stability"), (11, "ifcs_core"),
                    (16, "ifcs_wind_compensation"), (18, "ifcs_command_behaviour")]:
        _add_field(m, num, nm, F.TYPE_MESSAGE, ".sc.game.telemetry.v1.Availability")
    for num, nm in [(6, "ifcs_spacebreak_enables_boost"), (12, "advanced_hud_enabled_scm"), (13, "advanced_hud_enabled_nav"),
                    (14, "advanced_hud_labels"), (15, "course_prediction"), (17, "ifcs_g_safe_disabled_by_boost"),
                    (19, "flight_light_amplification")]:
        _add_field(m, num, nm, F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "VehicleFlightState"
    _add_field(m, 1, "is_landed", F.TYPE_BOOL)
    _add_field(m, 2, "gear", F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleComponentDeploymentState")
    _add_field(m, 3, "vtol", F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleComponentDeploymentState")
    _add_field(m, 4, "transformation", F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleComponentDeploymentState")

    m = types_fd.message_type.add(); m.name = "VehicleThrusterBoost"
    _add_field(m, 1, "engaged", F.TYPE_BOOL)
    _add_field(m, 2, "output", F.TYPE_FLOAT)
    _add_field(m, 3, "reserves", F.TYPE_FLOAT)
    _add_field(m, 4, "critical", F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "VehicleFlightInstruments"
    _add_field(m, 1, "speed", F.TYPE_FLOAT)
    _add_field(m, 2, "hydrogen_fuel", F.TYPE_FLOAT)
    _add_field(m, 3, "quantum_fuel", F.TYPE_FLOAT)
    _add_field(m, 4, "g_meter", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.Gauge")
    _add_field(m, 5, "boost", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleThrusterBoost")
    _add_field(m, 6, "altitude", F.TYPE_FLOAT)
    _add_field(m, 7, "radar_altitude", F.TYPE_FLOAT)
    _add_field(m, 8, "vertical_speed_indicator", F.TYPE_FLOAT)
    _add_field(m, 9, "atmospheric_density", F.TYPE_FLOAT)
    _add_field(m, 10, "heading", F.TYPE_FLOAT)

    m = types_fd.message_type.add(); m.name = "VehicleFlight"
    _add_field(m, 1, "state", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleFlightState")
    _add_field(m, 2, "settings", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleFlightSettings")
    _add_field(m, 3, "instruments", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleFlightInstruments")

    m = types_fd.message_type.add(); m.name = "VehiclePowerState"
    for num, nm in [(1, "powerplants"), (2, "engines"), (3, "weapons"), (4, "coolers"), (5, "life_support"),
                    (6, "gravity_generators"), (7, "sensors"), (8, "shield_generators"), (9, "shield_emitters")]:
        _add_field(m, num, nm, F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "VehicleAnnunciator"
    _add_enum(m, "AnnunciatorState", [
        (0, "ANNUNCIATOR_STATE_UNSPECIFIED"), (1, "ANNUNCIATOR_STATE_NOMINAL"), (2, "ANNUNCIATOR_STATE_OFF"),
        (3, "ANNUNCIATOR_STATE_MINOR_FLASHING"), (4, "ANNUNCIATOR_STATE_MINOR_ON"),
        (5, "ANNUNCIATOR_STATE_MAJOR_FLASHING"), (6, "ANNUNCIATOR_STATE_MAJOR_ON"),
    ])
    for num, nm in [(1, "pwr"), (2, "wpn"), (3, "thr"), (4, "shld"), (5, "cool"),
                    (6, "qdrv"), (7, "radr"), (8, "prox"), (9, "hit"), (10, "misl")]:
        _add_field(m, num, nm, F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleAnnunciator.AnnunciatorState")

    m = types_fd.message_type.add(); m.name = "VehicleState"
    _add_field(m, 1, "name", F.TYPE_STRING)
    _add_field(m, 2, "class_name", F.TYPE_STRING)
    _add_field(m, 3, "manufacturer", F.TYPE_STRING)
    _add_field(m, 4, "type", F.TYPE_ENUM, ".sc.game.telemetry.v1.VehicleType")
    _add_field(m, 5, "lights_enabled", F.TYPE_BOOL)
    _add_field(m, 6, "doors", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleDoorState")
    _add_field(m, 7, "annunciators", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleAnnunciator")
    _add_field(m, 8, "flight", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleFlight")
    _add_field(m, 9, "power", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehiclePowerState")

    m = types_fd.message_type.add(); m.name = "VehicleFrame"
    _add_field(m, 2, "state", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleState")

    m = types_fd.message_type.add(); m.name = "WeaponsSettings"
    for num, nm in [(1, "fallback_convergence_distance"), (2, "magnified_ui"), (3, "precision_lines"),
                    (4, "staggered_fire"), (5, "use_lag_pips"), (6, "use_single_pips"),
                    (7, "use_fading_pips"), (8, "gimbals_locked")]:
        _add_field(m, num, nm, F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "WeaponState"
    _add_field(m, 1, "name", F.TYPE_STRING)
    _add_field(m, 2, "is_powered", F.TYPE_BOOL)
    _add_field(m, 3, "ready_to_fire", F.TYPE_BOOL)
    _add_field(m, 4, "contained_in_preset", F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "Countermeasures"
    _add_enum(m, "CountermeasureType", [(0, "COUNTERMEASURE_TYPE_UNSPECIFIED"), (1, "COUNTERMEASURE_TYPE_DECOY"), (2, "COUNTERMEASURE_TYPE_NOISE")])
    _add_field(m, 1, "type", F.TYPE_ENUM, ".sc.game.telemetry.v1.Countermeasures.CountermeasureType")
    _add_field(m, 2, "amount", F.TYPE_UINT32)

    m = types_fd.message_type.add(); m.name = "WeaponsFrame"
    _add_field(m, 1, "settings", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.WeaponsSettings")
    _add_field(m, 2, "preset_index", F.TYPE_UINT32)
    _add_field(m, 3, "preset_name", F.TYPE_STRING)
    _add_field(m, 4, "weapons", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.WeaponState", F.LABEL_REPEATED)
    _add_field(m, 5, "countermeasures", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.Countermeasures", F.LABEL_REPEATED)

    m = types_fd.message_type.add(); m.name = "GameEvent"
    _add_enum(m, "GameEventType", [
        (0, "GAME_EVENT_TYPE_UNSPECIFIED"), (1, "GAME_EVENT_TYPE_ACTOR_SPAWN"), (2, "GAME_EVENT_TYPE_ACTOR_DEAD"),
        (3, "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"), (4, "GAME_EVENT_TYPE_ACTOR_LEAVE_SEAT"),
        (5, "GAME_EVENT_TYPE_ACTOR_RESPAWN"), (6, "GAME_EVENT_TYPE_ACTOR_DOWNED"),
    ])
    _add_field(m, 1, "type", F.TYPE_ENUM, ".sc.game.telemetry.v1.GameEvent.GameEventType")

    m = types_fd.message_type.add(); m.name = "EventsFrame"
    _add_field(m, 1, "events", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.GameEvent", F.LABEL_REPEATED)

    m = types_fd.message_type.add(); m.name = "AxisFeedback"
    _add_field(m, 1, "resistance", F.TYPE_FLOAT)
    _add_field(m, 2, "damping", F.TYPE_FLOAT)

    m = types_fd.message_type.add(); m.name = "FeedbackAxes"
    _add_field(m, 1, "x", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.AxisFeedback")
    _add_field(m, 2, "y", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.AxisFeedback")
    _add_field(m, 3, "z", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.AxisFeedback")

    m = types_fd.message_type.add(); m.name = "ForceFeedbackFrame"
    _add_field(m, 2, "angular", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.FeedbackAxes")
    _add_field(m, 3, "linear", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.FeedbackAxes")
    _add_field(m, 4, "gunfire", F.TYPE_FLOAT)
    _add_field(m, 5, "stick_shaker", F.TYPE_FLOAT)

    m = types_fd.message_type.add(); m.name = "ActorVitals"
    for num, nm in [(1, "health"), (2, "oxygen"), (3, "hunger"), (4, "thirst"), (5, "body_temperature")]:
        _add_field(m, num, nm, F.TYPE_MESSAGE, ".sc.game.telemetry.v1.Gauge")
    _add_field(m, 7, "heart_rate", F.TYPE_FLOAT)
    _add_field(m, 8, "gravity", F.TYPE_FLOAT)
    _add_field(m, 9, "pressure", F.TYPE_FLOAT)
    _add_field(m, 10, "intoxication_level", F.TYPE_INT32)

    m = types_fd.message_type.add(); m.name = "ActorEnvironment"
    _add_field(m, 1, "external_temperature", F.TYPE_FLOAT)
    _add_field(m, 2, "ambient_radiation_rate", F.TYPE_FLOAT)
    _add_field(m, 3, "breathable_atmosphere", F.TYPE_BOOL)

    m = types_fd.message_type.add(); m.name = "ActorState"
    _add_field(m, 1, "locomotion", F.TYPE_ENUM, ".sc.game.telemetry.v1.ActorLocomotionState")
    _add_field(m, 2, "crew_role", F.TYPE_ENUM, ".sc.game.telemetry.v1.ActorCrewRole")
    _add_field(m, 3, "seat_name", F.TYPE_STRING)
    _add_field(m, 4, "uec_balance", F.TYPE_INT64)

    m = types_fd.message_type.add(); m.name = "ActorFrame"
    _add_field(m, 1, "vitals", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.ActorVitals")
    _add_field(m, 2, "state", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.ActorState")
    _add_field(m, 3, "environment", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.ActorEnvironment")

    m = types_fd.message_type.add(); m.name = "TurretFrame"
    _add_field(m, 1, "light_amplification", F.TYPE_BOOL)

    api_fd = descriptor_pb2.FileDescriptorProto()
    api_fd.name = "sc/game/telemetry/v1/api.proto"
    api_fd.package = "sc.game.telemetry.v1"
    api_fd.syntax = "proto3"
    api_fd.dependency.append("sc/game/telemetry/v1/types.proto")

    m = api_fd.message_type.add(); m.name = "TelemetryStreamRequest"
    m = api_fd.message_type.add(); m.name = "TelemetryStreamResponse"
    _add_field(m, 3, "vehicle", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.VehicleFrame")
    _add_field(m, 4, "weapons", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.WeaponsFrame")
    _add_field(m, 5, "events", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.EventsFrame")
    _add_field(m, 6, "actor", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.ActorFrame")
    _add_field(m, 7, "force_feedback", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.ForceFeedbackFrame")
    _add_field(m, 8, "turret", F.TYPE_MESSAGE, ".sc.game.telemetry.v1.TurretFrame")

    svc = api_fd.service.add(); svc.name = "GameTelemetryService"
    meth = svc.method.add()
    meth.name = "TelemetryStream"
    meth.input_type = ".sc.game.telemetry.v1.TelemetryStreamRequest"
    meth.output_type = ".sc.game.telemetry.v1.TelemetryStreamResponse"
    meth.server_streaming = True
    meth.client_streaming = False

    return [types_fd.SerializeToString(), api_fd.SerializeToString()]


# ==============================================================================
# NORMALIZADOR DE TELEMETRIA (EXATO SC 4.10.3 / 5.0 + FALLBACK GENÉRICO)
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
            "quantum_reason": "",
            "flight_mode": "STANDBY",
            "_qfuel_last_raw": None,
            "_qfuel_drop_ts": 0.0,
            "_qfuel_drop_streak": 0,
            "_qfuel_veh_key": "",
        },
        "environment": {
            "external_temp_c": 21.0,
            "radiation_level": 0.0,
            "pressure_atm": 1.0,
            "gravity_g": 1.0,
            "breathable_atmosphere": True,
        },
        # Sistemas da Nave / Veículo
        "ship": {
            "in_vehicle": False,
            "vehicle_name": "",
            "vehicle_type": "",
            "hull_hp_pct": 100.0,
            "shield_pct": 100.0,
            "fuel_pct": 100.0,
            "quantum_fuel_pct": 100.0,
            "boost_pct": 100.0,
            "boost_engaged": False,
            "power_on": True,
            "engines_on": True,
            "weapons_on": True,
            "shields_on": True,
            "ammo_pct": 100.0,
            "weapons_preset": "",
            "countermeasures_decoy": 0,
            "countermeasures_noise": 0,
            "doors_open": False,
            "doors_locked": False,
            "lights_on": False,
            "landing_gear_down": False,
            "is_landed": False,
            "vtol_on": False,
            "warnings": [],
            "annunciators": {},
            "taking_vehicle_damage": False,
            "last_vehicle_damage_ts": 0.0,
            "repairing": False,
            "last_vehicle_heal_ts": 0.0,
        },
        # Vitais do Piloto / Personagem
        "player": {
            "health_pct": 100.0,
            "damage_taken_pct": 0.0,
            "last_hit_pct": 0.0,
            "oxygen_pct": 100.0,
            "hunger_pct": 100.0,
            "thirst_pct": 100.0,
            "body_temp_c": 36.5,
            "heart_rate_bpm": 60.0,
            "intoxication_level": 0,
            "locomotion": "ON_FOOT",
            "crew_role": "",
            "seat_name": "",
            "balance_auec": 0,
            "bleeding": False,
            "taking_player_damage": False,
            "last_player_damage_ts": 0.0,
            "healing": False,
            "last_player_heal_ts": 0.0,
            "_hp_peak_ref": 100.0,
            "_hp_peak_ts": 0.0,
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


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _to_int(val: Any) -> Optional[int]:
    f = _to_float(val)
    return int(round(f)) if f is not None else None


def _read_gauge_pct(gauge: Any) -> Optional[float]:
    """Lê um protobuf Gauge {current, max} devolvendo percentagem exata 0..100."""
    if not isinstance(gauge, dict):
        return None
    cur = _to_float(gauge.get("current"))
    mx = _to_float(gauge.get("max"))
    if cur is None and mx is None:
        return None
    cur = cur if cur is not None else 0.0
    if mx is not None and mx > 0.0:
        return round(max(0.0, min(100.0, (cur / mx) * 100.0)), 1)
    return _norm_pct(cur)


def _strip_enum(val: Any, prefix: str) -> str:
    s = str(val or "").strip().upper()
    if s.startswith(prefix):
        s = s[len(prefix):]
    return "" if s in ("", "UNSPECIFIED") else s


def _pick_float(flat: dict[str, Any], patterns: tuple[str, ...]) -> Optional[float]:
    for pat in patterns:
        for k, v in flat.items():
            if pat in k:
                fv = _to_float(v)
                if fv is not None:
                    return fv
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


def _detect_explicit_quantum_in_vehicle(vs: dict) -> tuple[bool, bool]:
    """
    Deteta campos explícitos de Quantum Drive ou Master Mode (NAV / QT) caso uma build
    mais recente do Star Citizen exponha campos adicionais no proto (via Reflection ou .exe).
    Devolve (explicit_qt, explicit_nav).
    """
    explicit_qt = False
    explicit_nav = False
    if not isinstance(vs, dict):
        return False, False
    flat = _flatten_dict(vs)
    for k, v in flat.items():
        if "advanced_hud_" in k or "annunciator" in k:
            continue
        if any(tok in k for tok in ("quantum", "qdrive", "qdrv")):
            if any(skip in k for skip in ("fuel", "tank", "capacity", "reserve")):
                continue
            if isinstance(v, bool) and v:
                explicit_qt = True
            elif isinstance(v, str):
                uv = v.strip().upper()
                if uv and not any(off in uv for off in ("OFF", "IDLE", "NONE", "INACTIVE", "DISABLED", "UNSPECIFIED", "STANDBY")):
                    if any(on in uv for on in ("TRAVEL", "JUMP", "SPOOL", "CALIBRAT", "ENGAG", "ACTIVE", "BOOST", "QT", "QUANTUM", "READY", "CHARG")):
                        explicit_qt = True
        elif any(tok in k for tok in ("master_mode", "operator_mode", "flight_mode")):
            if isinstance(v, str):
                uv = v.strip().upper()
                if "QT" in uv or "QUANTUM" in uv:
                    explicit_qt = True
                    explicit_nav = True
                elif "NAV" in uv:
                    explicit_nav = True
    return explicit_qt, explicit_nav


def _merge_official_sc_v1_payload(state: dict, payload_dict: dict, now: float) -> None:
    """
    Descodificador EXATO para sc.game.telemetry.v1.TelemetryStreamResponse (Star Citizen 4.10.3+ / 5.0):
      - actor: vitals (Gauge current/max, heart_rate, gravity, pressure), state (uec_balance int64/str, locomotion, crew_role), environment (external_temperature, ambient_radiation_rate, breathable_atmosphere)
      - vehicle: state (name/class_name/manufacturer, lights_enabled, doors, annunciators, flight, power)
      - weapons: preset_name, weapons[], countermeasures[] (DECOY / NOISE)
      - events: events[] (ACTOR_DEAD, ACTOR_DOWNED, ACTOR_SPAWN, etc.)
    """
    # --- 1. ACTOR (PILOTO / PERSONAGEM) ---
    actor = payload_dict.get("actor")
    locomotion = state["player"].get("locomotion", "ON_FOOT")
    if isinstance(actor, dict):
        vitals = actor.get("vitals")
        if isinstance(vitals, dict):
            raw_hp = vitals.get("health")
            hp = _read_gauge_pct(raw_hp)
            if hp is None and raw_hp is not None:
                hp = _norm_pct(_to_float(raw_hp))
            if hp is not None:
                state["player"]["health_pct"] = hp
            o2 = _read_gauge_pct(vitals.get("oxygen"))
            if o2 is None and vitals.get("oxygen") is not None:
                o2 = _norm_pct(_to_float(vitals.get("oxygen")))
            if o2 is not None:
                state["player"]["oxygen_pct"] = o2
            hun = _read_gauge_pct(vitals.get("hunger"))
            if hun is not None:
                state["player"]["hunger_pct"] = hun
            thi = _read_gauge_pct(vitals.get("thirst"))
            if thi is not None:
                state["player"]["thirst_pct"] = thi
            bt = vitals.get("body_temperature")
            if isinstance(bt, dict):
                bt_cur = _to_float(bt.get("current"))
                if bt_cur is not None:
                    state["player"]["body_temp_c"] = round(bt_cur, 1)
            hr = _to_float(vitals.get("heart_rate"))
            if hr is not None:
                state["player"]["heart_rate_bpm"] = round(hr, 1)
            grav = _to_float(vitals.get("gravity"))
            if grav is not None:
                state["environment"]["gravity_g"] = round(grav, 2)
            pres = _to_float(vitals.get("pressure"))
            if pres is not None:
                state["environment"]["pressure_atm"] = round(pres, 2)
            intox = _to_int(vitals.get("intoxication_level"))
            if intox is not None:
                state["player"]["intoxication_level"] = intox
            # Caso futuras builds do SC exponham bleeding/injuries diretamente em ActorVitals
            for bk in ("bleeding", "is_bleeding", "injured", "is_injured", "incapacitated"):
                if bk in vitals:
                    bval = bool(vitals.get(bk))
                    if bval:
                        state["player"]["bleeding"] = True
                        state["player"]["last_player_damage_ts"] = now

        a_state = actor.get("state")
        if isinstance(a_state, dict):
            # Protobuf int64 uec_balance vem frequentemente como string JSON ("217201")!
            if "uec_balance" in a_state:
                bal = _to_int(a_state.get("uec_balance"))
                if bal is not None:
                    state["player"]["balance_auec"] = bal
            loc = _strip_enum(a_state.get("locomotion"), "ACTOR_LOCOMOTION_STATE_")
            if loc:
                locomotion = loc
                state["player"]["locomotion"] = loc
            role = _strip_enum(a_state.get("crew_role"), "ACTOR_CREW_ROLE_")
            if role:
                state["player"]["crew_role"] = role
            elif loc in ("ON_FOOT", "EVA"):
                state["player"]["crew_role"] = ""
            if "seat_name" in a_state:
                state["player"]["seat_name"] = str(a_state.get("seat_name") or "").strip()

        a_env = actor.get("environment")
        if isinstance(a_env, dict):
            ext_t = _to_float(a_env.get("external_temperature"))
            if ext_t is not None:
                state["environment"]["external_temp_c"] = round(ext_t, 1)
            # Em proto3 valores 0.0 podem ser omitidos; se o bloco environment existe, default 0.0 limpa radiação antiga
            rad = _to_float(a_env.get("ambient_radiation_rate"))
            state["environment"]["radiation_level"] = round(max(0.0, rad or 0.0), 2)
            if "breathable_atmosphere" in a_env:
                state["environment"]["breathable_atmosphere"] = bool(a_env.get("breathable_atmosphere"))
            else:
                state["environment"]["breathable_atmosphere"] = False

    # --- 2. VEHICLE (NAVE / VEÍCULO) ---
    veh = payload_dict.get("vehicle")
    if isinstance(veh, dict) and isinstance(veh.get("state"), dict):
        vs = veh["state"]
        prev_in_vehicle = bool(state["ship"].get("in_vehicle", False))
        state["ship"]["in_vehicle"] = True
        v_name = str(vs.get("name") or "").strip()
        v_cls = str(vs.get("class_name") or "").strip()
        v_mfg = str(vs.get("manufacturer") or "").strip()
        # Limpa sufixos de entity ID (ex.: "ANVL_Liberator_964747874249" -> "ANVL Liberator")
        if v_cls:
            clean_vname = f"{v_mfg} {v_cls}".strip() if (v_mfg and v_mfg.lower() not in v_cls.lower()) else v_cls
        else:
            clean_vname = re.sub(r"_\d{6,}$", "", v_name)
        clean_vname = clean_vname.replace("_", " ").strip()
        if clean_vname:
            state["ship"]["vehicle_name"] = clean_vname
        v_type = _strip_enum(vs.get("type"), "VEHICLE_TYPE_")
        if v_type:
            state["ship"]["vehicle_type"] = v_type
        state["ship"]["lights_on"] = bool(vs.get("lights_enabled", False))

        doors = vs.get("doors")
        if isinstance(doors, dict):
            ost = _strip_enum(doors.get("open_state"), "DOOR_OPEN_STATE_")
            lst = _strip_enum(doors.get("lock_state"), "DOOR_LOCK_STATE_")
            if ost:
                state["ship"]["doors_open"] = (ost == "OPENED")
            if lst:
                state["ship"]["doors_locked"] = (lst == "LOCKED")

        pwr = vs.get("power")
        if isinstance(pwr, dict):
            state["ship"]["power_on"] = bool(pwr.get("powerplants", False))
            state["ship"]["engines_on"] = bool(pwr.get("engines", False))
            state["ship"]["weapons_on"] = bool(pwr.get("weapons", False))
            state["ship"]["shields_on"] = bool(pwr.get("shield_generators", False) or pwr.get("shield_emitters", False))

        qf_raw: Optional[float] = None
        fl = vs.get("flight")
        if isinstance(fl, dict):
            fst = fl.get("state")
            if isinstance(fst, dict):
                state["ship"]["is_landed"] = bool(fst.get("is_landed", False))
                gear_s = _strip_enum(fst.get("gear"), "VEHICLE_COMPONENT_DEPLOYMENT_STATE_")
                vtol_s = _strip_enum(fst.get("vtol"), "VEHICLE_COMPONENT_DEPLOYMENT_STATE_")
                if gear_s:
                    state["ship"]["landing_gear_down"] = gear_s in ("DEPLOYED", "DEPLOYING")
                if vtol_s:
                    state["ship"]["vtol_on"] = vtol_s in ("DEPLOYED", "DEPLOYING")

            inst = fl.get("instruments")
            if isinstance(inst, dict):
                spd = _to_float(inst.get("speed"))
                state["flight"]["speed_ms"] = round(abs(spd or 0.0), 1)
                ralt = _to_float(inst.get("radar_altitude"))
                alt = _to_float(inst.get("altitude"))
                if ralt is not None and ralt > 0:
                    state["flight"]["altitude_m"] = round(ralt, 1)
                elif alt is not None:
                    state["flight"]["altitude_m"] = round(alt, 1)
                hdg = _to_float(inst.get("heading"))
                if hdg is not None:
                    state["flight"]["heading_deg"] = round(hdg % 360.0, 1)
                gm = inst.get("g_meter")
                if isinstance(gm, dict):
                    gcur = _to_float(gm.get("current"))
                    if gcur is not None:
                        state["flight"]["g_force"] = round(gcur, 2)
                hf = _to_float(inst.get("hydrogen_fuel"))
                if hf is not None:
                    state["ship"]["fuel_pct"] = _norm_pct(hf)
                raw_qf_obj = inst.get("quantum_fuel")
                if isinstance(raw_qf_obj, dict):
                    qf_raw = _to_float(raw_qf_obj.get("current"))
                    qf_pct = _read_gauge_pct(raw_qf_obj)
                else:
                    qf_raw = _to_float(raw_qf_obj)
                    qf_pct = _norm_pct(qf_raw)
                if qf_pct is not None:
                    state["ship"]["quantum_fuel_pct"] = qf_pct
                boost = inst.get("boost")
                if isinstance(boost, dict):
                    state["ship"]["boost_engaged"] = bool(boost.get("engaged", False))
                    bres = _to_float(boost.get("reserves"))
                    if bres is not None:
                        state["ship"]["boost_pct"] = _norm_pct(bres)

        # Rastreio contínuo do consumo de Quantum Fuel (único fenómeno que consome qfuel é Quantum Drive / Boost!)
        fl_st = state["flight"]
        is_landed = bool(state["ship"].get("is_landed", False))
        power_on = bool(state["ship"].get("power_on", False))
        engines_on = bool(state["ship"].get("engines_on", False))
        weapons_on = bool(state["ship"].get("weapons_on", True))
        shields_on = bool(state["ship"].get("shields_on", True))
        veh_key = state["ship"].get("vehicle_name") or "__veh__"

        if (not prev_in_vehicle) or (fl_st.get("_qfuel_veh_key") != veh_key):
            fl_st["_qfuel_veh_key"] = veh_key
            fl_st["_qfuel_last_raw"] = qf_raw
            fl_st["_qfuel_drop_ts"] = 0.0
            fl_st["_qfuel_drop_streak"] = 0
        elif is_landed or (not power_on):
            fl_st["_qfuel_drop_ts"] = 0.0
            fl_st["_qfuel_drop_streak"] = 0
            if qf_raw is not None:
                fl_st["_qfuel_last_raw"] = qf_raw
        elif qf_raw is not None:
            prev_qf = fl_st.get("_qfuel_last_raw")
            if prev_qf is None:
                fl_st["_qfuel_last_raw"] = qf_raw
            else:
                delta_qf = float(prev_qf) - float(qf_raw)
                max_step = 0.15 if float(prev_qf) <= 1.05 else max(10.0, float(prev_qf) * 0.15)
                if 1e-6 < delta_qf < max_step:
                    streak = int(fl_st.get("_qfuel_drop_streak", 0)) + 1
                    fl_st["_qfuel_drop_streak"] = streak
                    sig_step = 0.0004 if float(prev_qf) <= 1.05 else 0.05
                    if streak >= 2 or delta_qf >= sig_step:
                        fl_st["_qfuel_drop_ts"] = now
                    fl_st["_qfuel_last_raw"] = qf_raw
                elif float(qf_raw) > float(prev_qf) + 1e-6 or delta_qf >= max_step:
                    # Reabastecimento ou troca de nave -> limpa deteção
                    fl_st["_qfuel_drop_ts"] = 0.0
                    fl_st["_qfuel_drop_streak"] = 0
                    fl_st["_qfuel_last_raw"] = qf_raw
                elif (now - float(fl_st.get("_qfuel_drop_ts", 0.0))) > 2.2:
                    fl_st["_qfuel_drop_streak"] = 0

        qfuel_burning = (
            (not is_landed)
            and power_on
            and ((now - float(fl_st.get("_qfuel_drop_ts", 0.0))) < 2.2)
        )

        # Annunciators oficiais do Star Citizen (pwr, wpn, thr, shld, cool, qdrv, radr, prox, hit, misl)
        ann = vs.get("annunciators")
        warnings_set = set()
        if isinstance(ann, dict):
            ann_clean = {}
            for ak, av in ann.items():
                st_str = _strip_enum(av, "ANNUNCIATOR_STATE_")
                if st_str:
                    ann_clean[ak] = st_str
            state["ship"]["annunciators"] = ann_clean
        else:
            ann_clean = dict(state["ship"].get("annunciators") or {})

        def _is_major(key):
            return "MAJOR" in ann_clean.get(key, "")

        def _is_flashing(key):
            return "FLASHING" in ann_clean.get(key, "")

        cur_speed = float(fl_st.get("speed_ms", 0.0))
        qdrv_st = ann_clean.get("qdrv", "")
        explicit_qt, explicit_nav = _detect_explicit_quantum_in_vehicle(vs)

        # Modo NAV real (Master Modes): armas e escudos desligam intencionalmente e QDRV acende;
        # NÃO depender de advanced_hud_enabled_nav (que é apenas uma preferência de HUD nas opções do jogo!).
        is_nav_mode = (
            explicit_nav
            or (
                (not is_landed)
                and power_on
                and (
                    cur_speed > 600.0
                    or (
                        (not weapons_on)
                        and (not shields_on)
                        and (qdrv_st not in ("", "OFF"))
                    )
                )
            )
        )

        # Deteção multi-sinal de Quantum Drive (à prova de diferenças entre naves e patches SC 4.x/5.0):
        #  1. Campo explícito de Quantum no proto (builds mais recentes)
        #  2. Velocidade > 2000 m/s (voo NAV máximo de qualquer nave ~1450 m/s)
        #  3. Consumo ativo de Quantum Fuel (funciona mesmo quando instruments.speed só reporta velocidade IFCS!)
        #  4. Annunciator QDRV a piscar (spool / calibração / alerta ativo) em voo
        #  5. Modo NAV-QT ativo (QDRV ligado/NOMINAL + armas e escudos desligados + motores ligados em voo)
        qt_reason = ""
        if explicit_qt and (not is_landed):
            qt_reason = "proto_field"
        elif cur_speed > 2000.0:
            qt_reason = "speed"
        elif qfuel_burning:
            qt_reason = "quantum_fuel_burn"
        elif (not is_landed) and power_on and qdrv_st in ("MINOR_FLASHING", "MAJOR_FLASHING"):
            qt_reason = "qdrv_flashing"
        elif (
            (not is_landed)
            and power_on
            and engines_on
            and (not weapons_on)
            and (not shields_on)
            and qdrv_st in ("NOMINAL", "MINOR_ON", "MAJOR_ON")
        ):
            qt_reason = "nav_qdrv_active"

        qdrv_active = bool(qt_reason)
        fl_st["quantum_active"] = qdrv_active
        fl_st["quantum_reason"] = qt_reason

        if qdrv_active:
            fl_st["flight_mode"] = "NAV-QT"
        elif is_landed:
            fl_st["flight_mode"] = "LANDED"
        elif is_nav_mode:
            fl_st["flight_mode"] = "NAV"
        else:
            fl_st["flight_mode"] = "SCM"

        if ann_clean:
            # Dano no casco/nave: apenas quando HIT está ativo/a piscar (MINOR_FLASHING / MAJOR_ON / MAJOR_FLASHING)
            if _is_major("hit") or _is_flashing("hit"):
                state["ship"]["last_vehicle_damage_ts"] = now
                warnings_set.add("hull_damage")

            # Alerta de Míssil: EXCLUSIVAMENTE no annunciator MISL em estado MAJOR (e NUNCA durante Salto Quântico!)
            if (not qdrv_active) and _is_major("misl"):
                warnings_set.add("missile_lock")

            # Escudos em baixo: apenas em estado MAJOR (colapso sob fogo) e NUNCA durante Quantum/NAV onde os escudos desligam de propósito!
            if (not qdrv_active) and (not is_nav_mode) and _is_major("shld"):
                warnings_set.add("shield_down")

            if (not qdrv_active) and _is_major("prox"):
                warnings_set.add("proximity")

        state["ship"]["warnings"] = sorted(warnings_set)
    elif locomotion in ("ON_FOOT", "EVA"):
        # Sem veículo ativo no pacote -> a pé / EVA (limpa avisos/velocidade de nave antiga!)
        state["ship"]["in_vehicle"] = False
        state["ship"]["vehicle_name"] = ""
        state["ship"]["warnings"] = []
        state["flight"]["speed_ms"] = 0.0
        state["flight"]["altitude_m"] = 0.0
        state["flight"]["quantum_active"] = False
        state["flight"]["quantum_reason"] = ""
        state["flight"]["_qfuel_last_raw"] = None
        state["flight"]["_qfuel_drop_ts"] = 0.0
        state["flight"]["_qfuel_drop_streak"] = 0
        state["flight"]["_qfuel_veh_key"] = ""
        state["flight"]["flight_mode"] = locomotion

    # --- 3. WEAPONS & COUNTERMEASURES ---
    wpns = payload_dict.get("weapons")
    if isinstance(wpns, dict):
        if "preset_name" in wpns:
            state["ship"]["weapons_preset"] = str(wpns.get("preset_name") or "").strip()
        wlist = wpns.get("weapons")
        if isinstance(wlist, list) and len(wlist) > 0:
            ready = sum(1 for w in wlist if isinstance(w, dict) and w.get("ready_to_fire"))
            state["ship"]["ammo_pct"] = round((ready / float(len(wlist))) * 100.0, 1)
        cms = wpns.get("countermeasures")
        if isinstance(cms, list):
            decoy_tot = 0
            noise_tot = 0
            for cm in cms:
                if not isinstance(cm, dict):
                    continue
                ctype = _strip_enum(cm.get("type"), "COUNTERMEASURE_TYPE_")
                amt = _to_int(cm.get("amount")) or 0
                if ctype == "DECOY":
                    decoy_tot += max(0, amt)
                elif ctype == "NOISE":
                    noise_tot += max(0, amt)
            state["ship"]["countermeasures_decoy"] = decoy_tot
            state["ship"]["countermeasures_noise"] = noise_tot

    # --- 4. GAME EVENTS (DEAD / DOWNED / RESPAWN) ---
    evs_frame = payload_dict.get("events")
    if isinstance(evs_frame, dict) and isinstance(evs_frame.get("events"), list):
        for ev in evs_frame["events"]:
            if not isinstance(ev, dict):
                continue
            et = _strip_enum(ev.get("type"), "GAME_EVENT_TYPE_")
            if et == "ACTOR_DEAD":
                state["player"]["health_pct"] = 0.0
                state["player"]["bleeding"] = True
                state["player"]["last_player_damage_ts"] = now
            elif et == "ACTOR_DOWNED":
                state["player"]["bleeding"] = True
                state["player"]["last_player_damage_ts"] = now
            elif et in ("ACTOR_SPAWN", "ACTOR_RESPAWN"):
                state["player"]["bleeding"] = False
                state["player"]["last_player_damage_ts"] = 0.0
                state["player"]["taking_player_damage"] = False
                state["player"]["damage_taken_pct"] = 0.0
                state["player"]["last_hit_pct"] = 0.0
                state["player"]["_hp_peak_ref"] = 100.0
                state["player"]["_hp_peak_ts"] = now
            elif ("ACTOR" in et or "PLAYER" in et) and any(
                w in et for w in ("DAMAGE", "INJUR", "BLEED", "HIT", "HURT")
            ):
                state["player"]["last_player_damage_ts"] = now


def _update_damage_and_healing_flags(
    state: dict,
    prev_player_hp: float,
    prev_ship_hull: float,
    prev_ship_shld: float,
    now: float,
):
    """
    Atualiza flags de dano vs recuperação (cura/reparação):
    - Deteta quer impactos súbitos (-0.2%+) quer dano pessoal gradual/contínuo em pacotes rápidos 10–30Hz
      (hemorragia, queimadura, radiação, asfixia, tiros rápidos) comparando com pico deslizante `_hp_peak_ref`.
    - Assim que a saúde do piloto começa a subir (+0.05% MedPen/MedGun/regen), PARA imediatamente as luzes de dano e bleeding!
    - Assim que o casco ou escudos da nave começam a subir (sem impacto ativo), PARA imediatamente as luzes de dano do veículo!
    """
    p = state["player"]
    cur_hp = float(p.get("health_pct", 100.0))
    p["damage_taken_pct"] = round(max(0.0, 100.0 - cur_hp), 1)

    peak_ref = float(p.get("_hp_peak_ref", prev_player_hp))
    peak_ts = float(p.get("_hp_peak_ts", 0.0))
    if prev_player_hp > peak_ref:
        peak_ref = prev_player_hp

    already_hit_now = float(p.get("last_player_damage_ts", 0.0)) >= (now - 0.01)

    if cur_hp > prev_player_hp + 0.05:
        # Vida a subir -> parar imediatamente luzes de dano e bleeding!
        p["last_player_damage_ts"] = 0.0
        p["bleeding"] = False
        p["last_player_heal_ts"] = now
        p["_hp_peak_ref"] = cur_hp
        p["_hp_peak_ts"] = now
    elif cur_hp < prev_player_hp - 0.05 or already_hit_now:
        inst_drop = max(0.0, prev_player_hp - cur_hp)
        cum_drop = max(0.0, peak_ref - cur_hp)
        if already_hit_now or inst_drop >= 0.2 or cum_drop >= 0.25:
            p["last_player_damage_ts"] = now
            p["last_player_heal_ts"] = 0.0
            p["last_hit_pct"] = round(max(inst_drop, cum_drop), 1)
        p["_hp_peak_ref"] = peak_ref
        p["_hp_peak_ts"] = now
    else:
        # Sem alteração de HP neste pacote -> após 3.5s calmo, re-ancora o pico de referência
        if (now - peak_ts) > 3.5 and (now - float(p.get("last_player_damage_ts", 0.0))) > 3.0:
            p["_hp_peak_ref"] = cur_hp
            p["_hp_peak_ts"] = now

    p_healing = (now - float(p.get("last_player_heal_ts", 0.0))) < 2.5
    p["healing"] = p_healing
    p["taking_player_damage"] = (
        (not p_healing)
        and ((now - float(p.get("last_player_damage_ts", 0.0))) < 3.0)
    )

    cur_hull = float(state["ship"].get("hull_hp_pct", 100.0))
    cur_shld = float(state["ship"].get("shield_pct", 100.0))
    ship_taking_new_hit = (
        cur_hull < prev_ship_hull - 0.5
        or cur_shld < prev_ship_shld - 2.5
        or (float(state["ship"].get("last_vehicle_damage_ts", 0.0)) >= now - 0.01)
    )
    if ship_taking_new_hit:
        state["ship"]["last_vehicle_damage_ts"] = now
        state["ship"]["last_vehicle_heal_ts"] = 0.0
    elif (cur_hull > prev_ship_hull + 0.1) or (cur_shld > prev_ship_shld + 0.25):
        # Casco ou escudos a subir -> parar imediatamente luzes de dano do veículo!
        state["ship"]["last_vehicle_damage_ts"] = 0.0
        state["ship"]["last_vehicle_heal_ts"] = now

    v_repairing = (now - float(state["ship"].get("last_vehicle_heal_ts", 0.0))) < 2.5
    state["ship"]["repairing"] = v_repairing
    state["ship"]["taking_vehicle_damage"] = (
        (not v_repairing)
        and ((now - float(state["ship"].get("last_vehicle_damage_ts", 0.0))) < 2.5)
    )


def merge_telemetry_payload(state: dict, payload_dict: dict, now_ts: Optional[float] = None) -> dict:
    """
    Atualiza o estado unificado de telemetria a partir do stream oficial sc.game.telemetry.v1
    (Star Citizen 4.10.3 LIVE / 5.0 PTU) ou de payloads genéricos/simulados, detetando
    automaticamente eventos instantâneos de Dano Pessoal e Dano no Veículo!
    """
    now = now_ts if now_ts is not None else time.time()

    prev_player_hp = float(state["player"].get("health_pct", 100.0))
    prev_ship_hull = float(state["ship"].get("hull_hp_pct", 100.0))
    prev_ship_shld = float(state["ship"].get("shield_pct", 100.0))

    # Caminho 1 (PRIORITÁRIO): Schema oficial sc.game.telemetry.v1.TelemetryStreamResponse
    if any(k in payload_dict for k in ("actor", "vehicle", "weapons", "events", "force_feedback", "turret")):
        _merge_official_sc_v1_payload(state, payload_dict, now)
        _update_damage_and_healing_flags(state, prev_player_hp, prev_ship_hull, prev_ship_shld, now)
        state["last_update_ts"] = now
        return state

    # Caminho 2 (FALLBACK GENÉRICO): payloads de teste / futuros schemas diferentes
    flat = _flatten_dict(payload_dict)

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
    bal = _pick_float(flat, ("uec_balance", "balance", "auec", "money", "wallet"))
    if bal is not None:
        state["player"]["balance_auec"] = int(bal)
    bleed = _pick_bool(flat, ("bleeding", "injured", "incapacitated"))
    if bleed is not None:
        state["player"]["bleeding"] = bleed

    # Deteção automática de impacto / dano instantâneo e paragem imediata quando a vida/escudos sobem!
    _update_damage_and_healing_flags(state, prev_player_hp, prev_ship_hull, prev_ship_shld, now)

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
        "/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream",
        "/sc.game.telemetry.v1.GameTelemetryService/StreamTelemetry",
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
            # Mantém flags de dano vs cura/reparação atualizadas no snapshot
            p = self.state["player"]
            s = self.state["ship"]
            p["damage_taken_pct"] = round(max(0.0, 100.0 - float(p.get("health_pct", 100.0))), 1)
            p_healing = (now - float(p.get("last_player_heal_ts", 0.0))) < 2.5
            p["healing"] = p_healing
            p["taking_player_damage"] = (not p_healing) and (
                (now - float(p.get("last_player_damage_ts", 0.0))) < 3.0
            )
            v_repairing = (now - float(s.get("last_vehicle_heal_ts", 0.0))) < 2.5
            s["repairing"] = v_repairing
            s["taking_vehicle_damage"] = (not v_repairing) and (
                (now - float(s.get("last_vehicle_damage_ts", 0.0))) < 3.0
            )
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
        # 3. Usa o schema oficial sc.game.telemetry.v1 embutido (garante descodificação exata mesmo sem .exe)
        builtin_fds = _build_builtin_sc_v1_descriptors()
        if builtin_fds and self._load_descriptors_into_pool(builtin_fds, "Schema SC v1 (embutido)"):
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
            self.state["player"]["damage_taken_pct"] = 0.0
            self.state["player"]["last_hit_pct"] = 0.0
            self.state["player"]["_hp_peak_ref"] = 100.0
            self.state["player"]["_hp_peak_ts"] = now
            self.state["player"]["heart_rate_bpm"] = 60.0
            self.state["player"]["oxygen_pct"] = 100.0
            self.state["player"]["hunger_pct"] = 95.0
            self.state["player"]["thirst_pct"] = 92.0
            self.state["player"]["bleeding"] = False
            self.state["player"]["last_player_damage_ts"] = 0.0
            self.state["player"]["healing"] = False
            self.state["player"]["last_player_heal_ts"] = 0.0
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
            self.state["ship"]["repairing"] = False
            self.state["ship"]["last_vehicle_heal_ts"] = 0.0
            self.state["flight"]["speed_ms"] = 215.0
            self.state["flight"]["altitude_m"] = 1840.0
            self.state["flight"]["heading_deg"] = 142.0
            self.state["flight"]["quantum_active"] = False
            self.state["flight"]["quantum_reason"] = ""
            self.state["flight"]["_qfuel_last_raw"] = None
            self.state["flight"]["_qfuel_drop_ts"] = 0.0
            self.state["flight"]["_qfuel_drop_streak"] = 0
            self.state["flight"]["flight_mode"] = "SCM"
            self.state["environment"]["external_temp_c"] = -18.0
            self.state["environment"]["radiation_level"] = 0.0

            if sc in ("normal", "stop"):
                pass
            elif sc == "player_damage":
                self.state["player"]["health_pct"] = 32.0
                self.state["player"]["damage_taken_pct"] = 68.0
                self.state["player"]["last_hit_pct"] = 68.0
                self.state["player"]["heart_rate_bpm"] = 138.0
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
                self.state["flight"]["quantum_reason"] = "simulated"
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
