"""Diagnóstico de joysticks / HOTAS (cliques falsos, ghosting, quedas USB, ruído de eixos).

Lê o estado BRUTO do dispositivo (antes do escudo anti-ghost), regista assinaturas de falha
e gera um relatório com a causa mais provável e os passos para resolver.

Nota: a tensão USB (5 V) não é exposta pelo Windows a programas; os problemas de energia são
inferidos pelas suas assinaturas (quedas de ligação, vários botões a mudar no mesmo instante,
ghosts simultâneos em dois dispositivos) e pelas definições de energia USB do Windows.
"""

from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import threading
import time
from collections import Counter, deque
from datetime import datetime
from typing import Callable, Optional

SHORT_PULSE_MS = 25          # pulsos mais curtos que isto não são carregados por um humano
SPIKE_JUMP = 6000            # salto de eixo (0..65535) considerado pico
SPIKE_RETURN_TOL = 1500      # tolerância para "voltou ao valor anterior"
SPIKE_RETURN_S = 0.06        # tempo máximo para o pico voltar
SIMULT_WINDOW_S = 0.03       # janela para eventos simultâneos manche+manete
RGB_WINDOW_S = 0.20          # janela após escrita RGB
DIAG_POLL_INTERVAL_S = 0.003 # ~333 Hz durante o diagnóstico

# Bits da manete X56 que são interruptores com posição fixa (toggles TGL + seletor de modo)
X56_THROTTLE_TOGGLES = frozenset(range(6, 20)) | frozenset((33,))
X56_THROTTLE_MODE = frozenset((34, 35, 36))

_DEVICE_LABEL = {"stick": "MANCHE", "throttle": "MANETE"}

_CONFLICT_SOFTWARE = (
    ("lghub", "Logitech G HUB"),
    ("lcore", "Logitech Gaming Software"),
    ("logitechg", "Logitech G (serviço)"),
    ("x56", "Software Logitech/Saitek X56"),
    ("saitek", "Software Saitek"),
    ("madcatz", "Software Mad Catz"),
    ("smarttechnology", "Saitek Smart Technology (SST)"),
    ("joystickgremlin", "Joystick Gremlin"),
    ("vjoy", "vJoy"),
    ("hidhide", "HidHide"),
    ("ds4windows", "DS4Windows"),
    ("rewasd", "reWASD"),
    ("x360ce", "x360ce"),
    ("joytokey", "JoyToKey"),
    ("voiceattack", "VoiceAttack"),
    ("icue", "Corsair iCUE"),
    ("armourycrate", "ASUS Armoury Crate"),
    ("lightingservice", "ASUS Aura (LightingService)"),
    ("signalrgb", "SignalRGB"),
    ("openrgb", "OpenRGB"),
    ("razer synapse", "Razer Synapse"),
    ("razersynapse", "Razer Synapse"),
    ("steam.exe", "Steam (Steam Input)"),
    ("opentrack", "OpenTrack"),
    ("trackir", "TrackIR"),
)


def _fmt_dur(seconds: float) -> str:
    s = int(max(0, seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


def _fmt_rel(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"+{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


class _AxisStats:
    __slots__ = ("n", "mean", "m2", "vmin", "vmax", "last", "spikes", "pending")

    def __init__(self) -> None:
        self.n = 0
        self.mean = 0.0
        self.m2 = 0.0
        self.vmin = 65535
        self.vmax = 0
        self.last: Optional[int] = None
        self.spikes = 0
        self.pending: Optional[tuple[int, float]] = None  # (valor antes do salto, t)

    def feed(self, v: int, t: float) -> bool:
        """Devolve True se foi detetado um pico (salto e regresso rápido)."""
        spike = False
        if self.last is not None:
            if self.pending is not None:
                pre, t0 = self.pending
                if abs(v - pre) <= SPIKE_RETURN_TOL and (t - t0) <= SPIKE_RETURN_S:
                    self.spikes += 1
                    spike = True
                    self.pending = None
                elif (t - t0) > SPIKE_RETURN_S:
                    self.pending = None
            if self.pending is None and abs(v - self.last) >= SPIKE_JUMP:
                self.pending = (self.last, t)
        self.last = v
        self.n += 1
        d = v - self.mean
        self.mean += d / self.n
        self.m2 += d * (v - self.mean)
        if v < self.vmin:
            self.vmin = v
        if v > self.vmax:
            self.vmax = v
        return spike

    @property
    def std(self) -> float:
        return (self.m2 / (self.n - 1)) ** 0.5 if self.n > 1 else 0.0


class _DeviceStats:
    def __init__(self, device: str) -> None:
        self.device = device
        self.name = ""
        self.ids = ""
        self.samples = 0
        self.first_t: Optional[float] = None
        self.last_t: Optional[float] = None
        self.max_gap = 0.0
        self.read_failures = 0
        self.dropouts: list[dict] = []
        self.in_dropout_since: Optional[float] = None
        self.prev_mask: Optional[int] = None
        self.start_mask = 0
        self.prev_pov: Optional[int] = None
        self.press_t: dict[int, float] = {}
        self.btn = {}  # b -> {"presses", "short", "durs"}
        self.multi_frames = 0
        self.multi_max_bits = 0
        self.multi_examples: list[list[int]] = []
        self.pov_changes = 0
        self.pov_short = 0
        self.pov_press_t: Optional[float] = None
        self.axes: dict[str, _AxisStats] = {}
        self.axis_voltage_dips = 0
        self.accepted_presses = Counter()
        self.shield = Counter()
        self.current_pressed: list[int] = []
        self.current_axes: dict[str, int] = {}
        self.current_pov = 0xFFFF

    def bstat(self, b: int) -> dict:
        st = self.btn.get(b)
        if st is None:
            st = {"presses": 0, "short": 0, "durs": deque(maxlen=400)}
            self.btn[b] = st
        return st


class InputDiagnostics:
    """Gravação e análise de diagnóstico dos joysticks (thread-safe)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.mode = "hands_off"
        self.duration_s = 0
        self.t0 = 0.0
        self.started_at = ""
        self.ended_at = ""
        self.stop_reason = ""
        self.context: dict = {}
        self.system: dict = {}
        self.system_ready = False
        self.dev: dict[str, _DeviceStats] = {}
        self.events: deque = deque(maxlen=6000)
        self.candidates: list[tuple[float, str]] = []  # (t, device) eventos suspeitos
        self.rgb_writes: deque = deque(maxlen=200_000)
        self.last_report: Optional[dict] = None
        self.on_finished: Optional[Callable[[dict], None]] = None
        self._timer: Optional[threading.Timer] = None

    # ------------------------------------------------------------------ controlo
    def start(self, duration_min: float, mode: str, context: dict) -> None:
        with self._lock:
            self.running = True
            self.mode = "interactive" if mode == "interactive" else "hands_off"
            self.duration_s = int(max(0, float(duration_min or 0)) * 60)
            self.t0 = time.perf_counter()
            self.started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.ended_at = ""
            self.stop_reason = ""
            self.context = dict(context or {})
            self.dev = {"stick": _DeviceStats("stick"), "throttle": _DeviceStats("throttle")}
            for d in ("stick", "throttle"):
                self.dev[d].name = str(self.context.get(f"{d}_name") or "")
                self.dev[d].ids = str(self.context.get(f"{d}_ids") or "")
            self.events.clear()
            self.candidates = []
            self.rgb_writes.clear()
            self.last_report = None
            self.system = {}
            self.system_ready = False
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if self.duration_s > 0:
            self._timer = threading.Timer(self.duration_s, lambda: self.stop("tempo concluído"))
            self._timer.daemon = True
            self._timer.start()
        threading.Thread(target=self._probe_system_bg, daemon=True).start()

    def stop(self, reason: str = "parado pelo utilizador") -> Optional[dict]:
        with self._lock:
            if not self.running:
                return self.last_report
            self.running = False
            self.stop_reason = reason
            self.ended_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            now = time.perf_counter()
            for ds in self.dev.values():
                if ds.in_dropout_since is not None:
                    ds.dropouts.append({"t": ds.in_dropout_since - self.t0, "dur": now - ds.in_dropout_since, "open": True})
                    ds.in_dropout_since = None
            self._elapsed_final = now - self.t0
        if self._timer:
            self._timer.cancel()
            self._timer = None
        # espera curta pela sonda do sistema
        for _ in range(60):
            if self.system_ready:
                break
            time.sleep(0.1)
        report = self.build_report()
        self.last_report = report
        if self.on_finished:
            try:
                self.on_finished(report)
            except Exception:
                pass
        return report

    def elapsed(self) -> float:
        if self.running:
            return time.perf_counter() - self.t0
        return float(getattr(self, "_elapsed_final", 0.0))

    # ------------------------------------------------------------------ entradas (hot path)
    def feed_raw(self, device: str, buttons: Optional[int], pov: int, axes: Optional[dict], t: float) -> None:
        if not self.running:
            return
        with self._lock:
            ds = self.dev.get(device)
            if ds is None:
                return
            rel = t - self.t0
            if buttons is None:
                ds.read_failures += 1
                if ds.in_dropout_since is None:
                    ds.in_dropout_since = t
                    self._event(rel, device, "drop", [], None, "Ligação perdida / leitura falhou")
                    self.candidates.append((rel, device))
                return

            if ds.in_dropout_since is not None:
                dur = t - ds.in_dropout_since
                ds.dropouts.append({"t": ds.in_dropout_since - self.t0, "dur": dur, "open": False})
                self._event(rel, device, "reconnect", [], int(dur * 1000), f"Voltou após {dur * 1000:.0f} ms")
                ds.in_dropout_since = None
                ds.prev_mask = None  # re-sincroniza sem contar falsos cliques

            if ds.last_t is not None:
                gap = t - ds.last_t
                if gap > ds.max_gap:
                    ds.max_gap = gap
            if ds.first_t is None:
                ds.first_t = t
            ds.last_t = t
            ds.samples += 1

            mask = int(buttons) & ((1 << 64) - 1)
            if ds.prev_mask is None:
                ds.prev_mask = mask
                if ds.samples == 1:
                    ds.start_mask = mask
            changed = mask ^ ds.prev_mask
            if changed:
                bits = [i + 1 for i in range(64) if (changed >> i) & 1]
                pressed = [b for b in bits if (mask >> (b - 1)) & 1]
                released = [b for b in bits if not (mask >> (b - 1)) & 1]
                is_mode_switch = device == "throttle" and set(bits) <= X56_THROTTLE_MODE and len(bits) == 2
                if len(bits) >= 3 or (len(bits) == 2 and not is_mode_switch and self.mode == "hands_off"):
                    ds.multi_frames += 1
                    ds.multi_max_bits = max(ds.multi_max_bits, len(bits))
                    if len(ds.multi_examples) < 12:
                        ds.multi_examples.append(bits)
                    self._event(rel, device, "multi", bits, None, f"{len(bits)} botões mudaram no mesmo instante")
                    self.candidates.append((rel, device))
                for b in pressed:
                    st = ds.bstat(b)
                    st["presses"] += 1
                    ds.press_t[b] = t
                    if self.mode == "hands_off":
                        self._event(rel, device, "press", [b], None, "Clique sem ninguém tocar")
                        self.candidates.append((rel, device))
                for b in released:
                    t_on = ds.press_t.pop(b, None)
                    if t_on is None:
                        continue
                    dur_ms = (t - t_on) * 1000.0
                    st = ds.bstat(b)
                    st["durs"].append(dur_ms)
                    if dur_ms <= SHORT_PULSE_MS:
                        st["short"] += 1
                        self._event(rel, device, "pulse", [b], int(round(dur_ms)), f"Pulso de {dur_ms:.0f} ms")
                        if self.mode != "hands_off":
                            self.candidates.append((rel, device))
                ds.prev_mask = mask
            ds.current_pressed = [i + 1 for i in range(64) if (mask >> i) & 1]

            pv = int(pov) & 0xFFFF
            if ds.prev_pov is None:
                ds.prev_pov = pv
            elif pv != ds.prev_pov:
                ds.pov_changes += 1
                if pv != 0xFFFF:
                    ds.pov_press_t = t
                    if self.mode == "hands_off":
                        self._event(rel, device, "pov", [], None, f"Chapéu POV moveu ({pv // 100}°)")
                        self.candidates.append((rel, device))
                elif ds.pov_press_t is not None:
                    dur_ms = (t - ds.pov_press_t) * 1000.0
                    if dur_ms <= SHORT_PULSE_MS:
                        ds.pov_short += 1
                    ds.pov_press_t = None
                ds.prev_pov = pv
            ds.current_pov = pv

            if axes:
                jumped_axes = []
                for name, val in axes.items():
                    try:
                        v = int(val)
                    except (TypeError, ValueError):
                        continue
                    ax = ds.axes.get(name)
                    if ax is None:
                        ax = _AxisStats()
                        ds.axes[name] = ax
                    prev_v = ax.last
                    if prev_v is not None and abs(v - prev_v) >= 280:
                        jumped_axes.append(name)
                    if ax.feed(v, t):
                        self._event(rel, device, "spike", [], None, f"Pico no eixo {name.upper()}")
                        self.candidates.append((rel, device))
                if self.mode == "hands_off" and len(jumped_axes) >= 2:
                    ds.axis_voltage_dips += 1
                    self._event(rel, device, "v_dip", [], None, f"Oscilação simultânea em {len(jumped_axes)} eixos ({', '.join(a.upper() for a in jumped_axes[:4])}) — possível queda 5V")
                    self.candidates.append((rel, device))
                ds.current_axes = {k: int(v) for k, v in axes.items()}

    def feed_shield(self, event: dict) -> None:
        if not self.running:
            return
        with self._lock:
            ds = self.dev.get(str(event.get("device") or "throttle"))
            if ds is not None:
                ds.shield[str(event.get("kind") or "ghost")] += 1

    def feed_accepted(self, device: str, button: int, is_down: bool) -> None:
        if not self.running or not is_down:
            return
        with self._lock:
            ds = self.dev.get(device)
            if ds is not None:
                ds.accepted_presses[int(button)] += 1

    def feed_rgb_write(self) -> None:
        if self.running:
            self.rgb_writes.append(time.perf_counter() - self.t0)

    def _event(self, rel: float, device: str, kind: str, buttons: list, dur_ms, text: str) -> None:
        self.events.append({"t": rel, "device": device, "kind": kind, "buttons": list(buttons), "dur_ms": dur_ms, "text": text})

    # ------------------------------------------------------------------ live
    def probe_now(self, context: Optional[dict] = None) -> dict:
        """Corre apenas a sonda USB/Energia/Voltagens/Software imediatamente (mesmo sem gravação ativa)."""
        ctx = dict(context or self.context or {})
        info = probe_system(ctx.get("vidpid_regex", ""))
        with self._lock:
            self.system = info
            self.system_ready = True
        return info

    def live_snapshot(self) -> dict:
        with self._lock:
            el = self.elapsed()
            devs = {}
            for d, ds in self.dev.items():
                span = (ds.last_t - ds.first_t) if (ds.first_t and ds.last_t and ds.last_t > ds.first_t) else 0.0
                axes_live = {}
                for an, ax in ds.axes.items():
                    axes_live[an] = {
                        "val": int(ds.current_axes.get(an, ax.last or 32767)),
                        "std": round(ax.std, 1),
                        "mv_noise": round((ax.std / 65535.0) * 5000.0, 1),
                        "range": max(0, ax.vmax - ax.vmin) if ax.n else 0,
                        "spikes": ax.spikes,
                    }
                devs[d] = {
                    "name": ds.name,
                    "ids": ds.ids,
                    "connected": ds.samples > 0 and ds.in_dropout_since is None,
                    "hz": round(ds.samples / span) if span > 0.5 else 0,
                    "samples": ds.samples,
                    "pressed": ds.current_pressed[:40],
                    "pov": ds.current_pov,
                    "axes": ds.current_axes,
                    "axes_detail": axes_live,
                    "raw_presses": sum(s["presses"] for s in ds.btn.values()),
                    "short": sum(s["short"] for s in ds.btn.values()),
                    "multi": ds.multi_frames,
                    "drops": len(ds.dropouts) + (1 if ds.in_dropout_since is not None else 0),
                    "axis_dips": ds.axis_voltage_dips,
                    "accepted": sum(ds.accepted_presses.values()),
                    "shield": sum(ds.shield.values()),
                    "spikes": sum(a.spikes for a in ds.axes.values()),
                }
            ev = list(self.events)[-50:]
            return {
                "running": self.running,
                "mode": self.mode,
                "elapsed": round(el, 1),
                "duration": self.duration_s,
                "devices": devs,
                "suspects": len(self.candidates),
                "rgb_writes": len(self.rgb_writes),
                "events": [{**e, "t_lbl": _fmt_rel(e["t"])} for e in ev],
                "system_ready": self.system_ready,
                "system": dict(self.system) if self.system_ready else {},
            }

    # ------------------------------------------------------------------ sonda do sistema
    def _probe_system_bg(self) -> None:
        try:
            info = probe_system(self.context.get("vidpid_regex", ""))
        except Exception as e:  # pragma: no cover
            info = {"error": str(e)}
        with self._lock:
            self.system = info
            self.system_ready = True

    # ------------------------------------------------------------------ análise
    def build_report(self) -> dict:
        with self._lock:
            el = max(1.0, self.elapsed())
            hours = el / 3600.0
            dev_out = {}
            for d, ds in self.dev.items():
                span = (ds.last_t - ds.first_t) if (ds.first_t and ds.last_t and ds.last_t > ds.first_t) else 0.0
                buttons = []
                for b, st in ds.btn.items():
                    durs = list(st["durs"])
                    buttons.append({
                        "button": b,
                        "presses": st["presses"],
                        "short": st["short"],
                        "median_ms": round(statistics.median(durs), 1) if durs else None,
                        "min_ms": round(min(durs), 1) if durs else None,
                        "toggle": d == "throttle" and b in X56_THROTTLE_TOGGLES,
                        "accepted": ds.accepted_presses.get(b, 0),
                    })
                buttons.sort(key=lambda x: (x["presses"], x["short"]), reverse=True)
                axes = {}
                for name, ax in ds.axes.items():
                    axes[name] = {
                        "std": round(ax.std, 1),
                        "mv_noise": round((ax.std / 65535.0) * 5000.0, 1),
                        "range": max(0, ax.vmax - ax.vmin) if ax.n else 0,
                        "spikes": ax.spikes,
                        "min": ax.vmin if ax.n else 0,
                        "max": ax.vmax if ax.n else 0,
                        "mean": round(ax.mean) if ax.n else 0,
                    }
                all_short_durs = [x for st in ds.btn.values() for x in st["durs"] if x <= SHORT_PULSE_MS]
                dev_out[d] = {
                    "name": ds.name,
                    "ids": ds.ids,
                    "samples": ds.samples,
                    "hz": round(ds.samples / span) if span > 0.5 else 0,
                    "max_gap_ms": round(ds.max_gap * 1000),
                    "read_failures": ds.read_failures,
                    "dropouts": list(ds.dropouts),
                    "axis_voltage_dips": ds.axis_voltage_dips,
                    "start_pressed": [i + 1 for i in range(64) if (ds.start_mask >> i) & 1],
                    "raw_presses": sum(s["presses"] for s in ds.btn.values()),
                    "short_pulses": sum(s["short"] for s in ds.btn.values()),
                    "short_p95_ms": round(sorted(all_short_durs)[int(len(all_short_durs) * 0.95) - 1], 1) if len(all_short_durs) >= 5 else None,
                    "multi_frames": ds.multi_frames,
                    "multi_max_bits": ds.multi_max_bits,
                    "multi_examples": ds.multi_examples,
                    "pov_changes": ds.pov_changes,
                    "pov_short": ds.pov_short,
                    "buttons": buttons,
                    "axes": axes,
                    "accepted": sum(ds.accepted_presses.values()),
                    "shield": dict(ds.shield),
                }
            cands = sorted(self.candidates)
            rgb = list(self.rgb_writes)
            events = list(self.events)
            meta = {
                "started_at": self.started_at,
                "ended_at": self.ended_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "elapsed_s": round(el, 1),
                "mode": self.mode,
                "stop_reason": self.stop_reason,
                "context": dict(self.context),
            }
            system = dict(self.system)

        # --- correlações ---
        cross = 0
        by_dev = {"stick": [t for t, d in cands if d == "stick"], "throttle": [t for t, d in cands if d == "throttle"]}
        if by_dev["stick"] and by_dev["throttle"]:
            j = 0
            thr = by_dev["throttle"]
            for t in by_dev["stick"]:
                while j < len(thr) and thr[j] < t - SIMULT_WINDOW_S:
                    j += 1
                if j < len(thr) and abs(thr[j] - t) <= SIMULT_WINDOW_S:
                    cross += 1
        n_c = len(cands)

        rgb_corr = None
        if rgb and n_c >= 5:
            k = 0
            hit = 0
            for t, _d in cands:
                while k < len(rgb) and rgb[k] < t - RGB_WINDOW_S:
                    k += 1
                if k < len(rgb) and rgb[k] <= t:
                    hit += 1
            # cobertura temporal das janelas RGB (probabilidade de coincidência ao acaso)
            covered = 0.0
            last_end = -1.0
            for t in rgb:
                s, e = t, t + RGB_WINDOW_S
                if s < last_end:
                    s = last_end
                if e > s:
                    covered += e - s
                    last_end = e
            expected = min(1.0, covered / el)
            rgb_corr = {"ratio": hit / n_c, "expected": expected, "writes": len(rgb)}

        periodic = None
        times = [t for t, _ in cands]
        if len(times) >= 8:
            iv = [b - a for a, b in zip(times, times[1:]) if b - a > 0.05]
            if len(iv) >= 7:
                mean_iv = statistics.mean(iv)
                cv = statistics.pstdev(iv) / mean_iv if mean_iv > 0 else 9
                periodic = {"mean_s": round(mean_iv, 2), "cv": round(cv, 2), "is_periodic": cv < 0.25}

        buckets = Counter(int(t // 300) for t in times)
        rec_db = None
        all_p95 = [ds["short_p95_ms"] for ds in dev_out.values() if ds.get("short_p95_ms")]
        if all_p95:
            rec_db = int(min(120, max(45, round(max(all_p95) + 18))))
        elif sum(ds["short_pulses"] for ds in dev_out.values()) >= 3 or sum(ds["multi_frames"] for ds in dev_out.values()) >= 2:
            rec_db = 60

        report = {
            "meta": meta,
            "devices": dev_out,
            "suspects": n_c,
            "suspects_per_hour": round(n_c / hours, 1),
            "cross_simultaneous": cross,
            "rgb_correlation": rgb_corr,
            "periodicity": periodic,
            "buckets_5min": {str(k * 5): v for k, v in sorted(buckets.items())},
            "recommended_debounce_ms": rec_db,
            "system": system,
            "events": [{**e, "t_lbl": _fmt_rel(e["t"])} for e in events[-80:]],
        }
        report["findings"] = analyze(report)
        report["text"] = render_text(report)
        return report


# ====================================================================== sonda do sistema
_PS_PROBE = r"""
$ErrorActionPreference = 'SilentlyContinue'
$rx = '__RX__'
$out = @{ devices = @(); usb_events = @(); suspend = @(); plan = ''; voltages = @(); voltage_source = '' }
$all = Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match $rx }
foreach ($d in $all) {
  $p = @{}
  foreach ($k in 'DEVPKEY_Device_Parent','DEVPKEY_Device_LocationInfo','DEVPKEY_Device_ProblemCode','DEVPKEY_Device_BusReportedDeviceDesc','DEVPKEY_Device_LocationPaths') {
    $v = (Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName $k).Data
    if ($v -is [array]) { $v = ($v -join ' | ') }
    $p[$k] = "$v"
  }
  $parentName = ''
  $grandParent = ''
  $grandParentName = ''
  if ($p['DEVPKEY_Device_Parent']) {
    $parentName = (Get-PnpDevice -InstanceId $p['DEVPKEY_Device_Parent']).FriendlyName
    $gp = (Get-PnpDeviceProperty -InstanceId $p['DEVPKEY_Device_Parent'] -KeyName 'DEVPKEY_Device_Parent').Data
    if ($gp) {
      $grandParent = "$gp"
      $grandParentName = (Get-PnpDevice -InstanceId $grandParent).FriendlyName
    }
  }
  $reg = @{}
  $rp = "HKLM:\SYSTEM\CurrentControlSet\Enum\$($d.InstanceId)\Device Parameters"
  foreach ($n in 'EnhancedPowerManagementEnabled','SelectiveSuspendEnabled','AllowIdleIrpInD3','DeviceSelectiveSuspended') {
    $val = (Get-ItemProperty -Path $rp -Name $n).$n
    if ($null -ne $val) { if ($val -is [byte[]]) { $val = [int]$val[0] }; $reg[$n] = "$val" }
  }
  $out.devices += @{ name = "$($d.FriendlyName)"; cls = "$($d.Class)"; status = "$($d.Status)"; id = "$($d.InstanceId)";
                     parent = $p['DEVPKEY_Device_Parent']; parent_name = "$parentName";
                     grandparent = $grandParent; grandparent_name = "$grandParentName";
                     location = $p['DEVPKEY_Device_LocationInfo'];
                     problem = $p['DEVPKEY_Device_ProblemCode']; bus_desc = $p['DEVPKEY_Device_BusReportedDeviceDesc']; reg = $reg }
}
$q = (powercfg /query SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226) -join "`n"
$out.suspend = @([regex]::Matches($q, '0x[0-9a-fA-F]{8}') | ForEach-Object { $_.Value })
$out.plan = ((powercfg /getactivescheme) -join ' ')
foreach ($ns in 'root\LibreHardwareMonitor','root\OpenHardwareMonitor') {
  $sens = Get-CimInstance -Namespace $ns -ClassName Sensor -Filter "SensorType='Voltage'"
  if ($sens) {
    $out.voltage_source = $ns
    foreach ($s in $sens) {
      if ($s.Name -match '5V|3\.3V|12V|VCC|AVCC|3VCC|5VSB|VCore') {
        $out.voltages += @{ name = "$($s.Name)"; value = [math]::Round([double]$s.Value, 3); min = [math]::Round([double]$s.Min, 3); max = [math]::Round([double]$s.Max, 3) }
      }
    }
    break
  }
}
$since = (Get-Date).AddHours(-48)
$ev = Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-Kernel-PnP/Configuration'; Id = 400,410,420,430; StartTime = $since } -MaxEvents 250
foreach ($e in $ev) {
  $inst = ''
  if ($e.Properties -and $e.Properties.Count -gt 0) { $inst = "$($e.Properties[0].Value)" }
  if ($inst -match $rx) {
    $out.usb_events += @{ t = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'); id = $e.Id; log = 'Kernel-PnP'; prov = "$($e.ProviderName)"; msg = "PnP Event $($e.Id): $inst" }
  }
}
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$out | ConvertTo-Json -Depth 5 -Compress
"""


def probe_system(vidpid_regex: str) -> dict:
    """Recolhe informação do Windows: ligação USB, gestão de energia, voltagens WMI (se disponível), software e eventos USB."""
    info: dict = {
        "devices": [], "usb_events": [], "suspend_ac": None, "suspend_dc": None,
        "plan": "", "software": [], "voltages": [], "voltage_source": "", "errors": [],
    }
    rx = vidpid_regex or r"VID_(0738|06A3|046D|044F)&PID_"
    if os.name == "nt":
        try:
            ps_bin = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
            script = _PS_PROBE.replace("__RX__", rx.replace("'", "''"))
            r = subprocess.run(
                [ps_bin if os.path.exists(ps_bin) else "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                capture_output=True, timeout=45, creationflags=0x08000000,
            )
            raw = r.stdout.decode("utf-8", errors="replace").strip()
            if raw and "{" in raw:
                data = json.loads(raw[raw.find("{"):])
                devs = data.get("devices") or []
                info["devices"] = devs if isinstance(devs, list) else [devs]
                evs = data.get("usb_events") or []
                info["usb_events"] = evs if isinstance(evs, list) else [evs]
                volts = data.get("voltages") or []
                info["voltages"] = volts if isinstance(volts, list) else [volts]
                info["voltage_source"] = str(data.get("voltage_source") or "")
                sus = data.get("suspend") or []
                sus = sus if isinstance(sus, list) else [sus]
                if len(sus) >= 2:
                    info["suspend_ac"] = int(sus[-2], 16)
                    info["suspend_dc"] = int(sus[-1], 16)
                info["plan"] = str(data.get("plan") or "").strip()
        except Exception as e:
            info["errors"].append(f"Sonda PowerShell: {e}")
    try:
        import psutil  # type: ignore

        found = {}
        for p in psutil.process_iter(["name"]):
            nm = (p.info.get("name") or "").lower()
            for key, label in _CONFLICT_SOFTWARE:
                if key in nm:
                    found[label] = p.info.get("name")
        info["software"] = sorted(found.keys())
    except Exception as e:
        info["errors"].append(f"Processos: {e}")
    return info


# ====================================================================== regras
def _f(sev: str, score: int, title: str, evidence: str, fixes: list[str]) -> dict:
    return {"severity": sev, "score": score, "title": title, "evidence": evidence, "fixes": fixes}


FIX_USB_POWER = [
    "Liga o X56 (manche E manete) diretamente a portas USB TRASEIRAS da motherboard — nada de hubs sem alimentação nem portas frontais.",
    "Desativa a 'Suspensão seletiva USB': Painel de Controlo → Opções de energia → Alterar definições do plano → Definições avançadas → Definições USB → Desativado.",
    "Gestor de Dispositivos → cada 'Hub de raiz USB' e o próprio X56 → Gestão de energia → desmarca 'Permitir que o computador desligue este dispositivo'.",
    "Se tiveres de usar hub, usa um hub USB COM fonte de alimentação própria.",
    "Troca o cabo USB / experimenta outra controladora (uma porta USB 2.0 costuma ser mais estável para o X56 que USB 3.x).",
]
FIX_ESD = [
    "Afasta os cabos do X56 de cabos de alimentação, colunas e da fonte do PC; não enroles o excesso de cabo.",
    "Toca numa superfície metálica antes de pegar no HOTAS; considera um tapete antiestático (eletricidade estática é causa conhecida de ghosts no X56).",
    "Coloca uma ferrite (anel de ferrite clip-on) no cabo USB perto do conector do PC.",
]


def analyze(rep: dict) -> list[dict]:
    out: list[dict] = []
    meta = rep["meta"]
    hands_off = meta["mode"] == "hands_off"
    el_h = max(1e-6, meta["elapsed_s"] / 3600.0)
    devs = rep["devices"]
    sysi = rep.get("system") or {}
    total_s = rep["suspects"]

    # 0) dispositivos
    for d, ds in devs.items():
        if ds["samples"] == 0:
            out.append(_f("info", 5, f"{_DEVICE_LABEL[d]} não foi lido durante o teste",
                          "Nenhuma amostra recebida (dispositivo desligado ou não detetado).",
                          ["Confirma que está ligado e que aparece em 'Configurar controladores de jogo USB' (joy.cpl)."]))

    # 1) quedas USB
    for d, ds in devs.items():
        n = len(ds["dropouts"])
        if n:
            longest = max(x["dur"] for x in ds["dropouts"]) * 1000
            out.append(_f("crit", 95, f"Quedas de ligação USB no {_DEVICE_LABEL[d]}",
                          f"{n} queda(s) durante o teste (a maior durou {longest:.0f} ms). Ao voltar, o dispositivo pode enviar estados falsos.",
                          FIX_USB_POWER))

    # 2) pacotes com vários botões ao mesmo tempo
    for d, ds in devs.items():
        if ds["multi_frames"] >= 3 and (ds["multi_frames"] >= 0.08 * max(1, total_s)):
            ex = ", ".join("+".join(f"B{b}" for b in e) for e in ds["multi_examples"][:4])
            out.append(_f("crit", 90, f"Leituras corrompidas no {_DEVICE_LABEL[d]} (vários botões no mesmo instante)",
                          f"{ds['multi_frames']} vezes mudaram vários botões no mesmo milissegundo (até {ds['multi_max_bits']} de uma vez). Ex.: {ex}. "
                          "Um humano não carrega assim — é assinatura de queda de tensão, interferência elétrica ou estática.",
                          FIX_USB_POWER[:3] + FIX_ESD))

    # 3) simultâneo manche + manete
    min_dev_ev = min(
        devs.get("stick", {}).get("raw_presses", 0) + len(devs.get("stick", {}).get("dropouts", [])),
        devs.get("throttle", {}).get("raw_presses", 0) + len(devs.get("throttle", {}).get("dropouts", [])),
    )
    if rep["cross_simultaneous"] >= 3 and (
        rep["cross_simultaneous"] >= 0.25 * max(1, min_dev_ev)
        or rep["cross_simultaneous"] >= 5
    ):
        out.append(_f("crit", 88, "Cliques falsos no manche e na manete AO MESMO TEMPO",
                      f"{rep['cross_simultaneous']} eventos aconteceram nos dois dispositivos com menos de {int(SIMULT_WINDOW_S * 1000)} ms de diferença. "
                      "Dois aparelhos independentes a falhar juntos apontam para causa comum: alimentação USB do PC, controladora USB ou estática.",
                      FIX_USB_POWER + FIX_ESD[:1]))

    # 4) correlação com escritas RGB
    rc = rep.get("rgb_correlation")
    if rc and rc["ratio"] >= 0.45 and rc["ratio"] >= 2.0 * rc["expected"] + 0.1:
        out.append(_f("crit", 85, "Os cliques falsos surgem logo após mudanças dos LEDs RGB do X56",
                      f"{rc['ratio'] * 100:.0f}% dos eventos ocorreram até {int(RGB_WINDOW_S * 1000)} ms depois de uma escrita RGB "
                      f"(ao acaso seria ~{rc['expected'] * 100:.0f}%). A escrita dos LEDs puxa corrente/USB e perturba a leitura dos botões.",
                      ["No SC COMMANDER, separador Luzes → X56 RGB: usa cor FIXA ou desativa os efeitos animados/reativos.",
                       "Fecha o Logitech G HUB / software X56 para não haver dois programas a controlar os LEDs.",
                       *FIX_USB_POWER[:2]]))

    # 5) periodicidade
    pr = rep.get("periodicity")
    if pr and pr["is_periodic"]:
        out.append(_f("warn", 70, f"Cliques falsos com ritmo regular (≈ a cada {pr['mean_s']:.1f} s)",
                      f"Os intervalos entre eventos são muito regulares (variação {pr['cv'] * 100:.0f}%). Isto aponta para software a consultar "
                      "o dispositivo periodicamente ou para gestão de energia USB a ligar/desligar a porta.",
                      ["Fecha os programas listados em 'Software em execução' e repete o teste.", FIX_USB_POWER[1], FIX_USB_POWER[2]]))

    # 6) botão concentrado / toggles
    for d, ds in devs.items():
        bl = [b for b in ds["buttons"] if b["presses"] > 0 or b["short"] > 0]
        tot = sum(b["presses"] for b in bl)
        if tot >= 5:
            top = bl[:2]
            share = sum(b["presses"] for b in top) / tot
            multi_share = ds["multi_frames"] / max(1, tot)
            if share >= 0.7 and multi_share < 0.3 and (hands_off or sum(b["short"] for b in top) >= 5):
                names = ", ".join(f"B{b['button']} (×{b['presses']}, duração mediana {b['median_ms']} ms)" for b in top)
                is_tgl = all(b["toggle"] for b in top)
                if is_tgl:
                    out.append(_f("warn", 75, f"Interruptor(es) de alavanca da base do {_DEVICE_LABEL[d]} a oscilar",
                                  f"{share * 100:.0f}% dos cliques falsos vêm de: {names}. São toggles (TGL) com posição fixa; o contacto está a falhar.",
                                  ["Mexe cada toggle TGL várias vezes até ao fim do curso (às vezes ficam a meio).",
                                   "Limpeza do contacto com spray limpa-contactos (com o aparelho desligado).",
                                   "No jogo, desassocia temporariamente esse botão; se o problema persistir, aciona a garantia Logitech."]))
                else:
                    out.append(_f("warn", 78, f"Falha concentrada em botão(ões) específico(s) do {_DEVICE_LABEL[d]}",
                                  f"{share * 100:.0f}% dos cliques falsos vêm de: {names}. Quando é sempre o mesmo botão, a causa costuma ser mecânica "
                                  "(microswitch gasto, sujidade ou fio interno solto) e não o PC.",
                                  ["Abre 'joy.cpl' e confirma se esse botão pisca sozinho também fora do programa.",
                                   "Limpeza com spray limpa-contactos / verificar cabo interno (com o aparelho desligado).",
                                   "Desassocia esse botão no Star Citizen enquanto não for reparado.",
                                   "Se estiver na garantia, contacta o suporte Logitech com este relatório."]))

    # 7) pulsos curtos
    for d, ds in devs.items():
        tot = max(1, ds["raw_presses"])
        if ds["short_pulses"] >= 5 and ds["short_pulses"] / tot >= 0.5:
            p95 = ds.get("short_p95_ms") or SHORT_PULSE_MS
            rec = int(min(90, max(35, p95 + 15)))
            out.append(_f("info", 40, f"Pulsos muito curtos no {_DEVICE_LABEL[d]} (< {SHORT_PULSE_MS} ms)",
                          f"{ds['short_pulses']} de {ds['raw_presses']} cliques duraram menos de {SHORT_PULSE_MS} ms (95% abaixo de {p95} ms). "
                          "Isto é ruído elétrico, não uma pessoa a carregar.",
                          [f"Enquanto resolves a causa: sobe o filtro 'Debounce' do programa para {rec} ms (atual: {meta['context'].get('debounce_ms', '?')} ms)."]))

    # 8) cliques que chegaram ao jogo
    acc = sum(ds["accepted"] for ds in devs.values())
    shield = sum(sum(ds["shield"].values()) for ds in devs.values())
    if hands_off and (acc or shield):
        out.append(_f("warn" if acc else "info", 50 if acc else 20,
                      "Filtro anti-ghost do programa",
                      f"Bloqueados pelo escudo: {shield}. Passaram para o jogo: {acc} (sem ninguém tocar).",
                      ["Os que passaram são os cliques falsos que o jogo vê. Resolver a causa acima elimina-os; "
                       "subir o Debounce reduz os que passam."] if acc else ["O escudo está a apanhar os falsos — mas a causa continua presente."]))

    # 9) eixos + quedas simultâneas de referência 5V + conector do punho destacável do X56 Stick
    for d, ds in devs.items():
        ax_map = ds.get("axes") or {}
        if d == "stick" and "x56" in (ds.get("name") or "").lower():
            xy_clean = (ax_map.get("x", {}).get("spikes", 0) == 0 and ax_map.get("y", {}).get("spikes", 0) == 0
                        and ax_map.get("x", {}).get("std", 0) < 40 and ax_map.get("y", {}).get("std", 0) < 40)
            grip_spikes = ax_map.get("rx", {}).get("spikes", 0) + ax_map.get("ry", {}).get("spikes", 0) + ax_map.get("rz", {}).get("spikes", 0)
            if xy_clean and (grip_spikes >= 10 or ds.get("axis_voltage_dips", 0) >= 5):
                out.append(_f("crit", 91, "Mau contacto no conector do punho destacável do X56 Stick (eixos RX/RY/RZ)",
                              f"Os sensores Hall da base (X/Y) estão 100% estáveis (0 picos), mas os sensores dentro do punho (RX/RY/RZ) tiveram {grip_spikes} picos e {ds.get('axis_voltage_dips', 0)} oscilações simultâneas.",
                              ["Desaperta a porca/anel roscado na base do punho do X56 Stick, retira o punho e limpa os pinos metálicos de contacto (álcool isopropílico ou spray limpa-contactos).",
                               "Volta a encaixar o punho firme e aperta bem o anel roscado sem folga.",
                               "No Star Citizen / Logitech G HUB, adiciona zona morta (deadzone 8–12%) ao mini-stick RX/RY ou desativa-o se não usares."]))
        if ds.get("axis_voltage_dips", 0) >= 3:
            out.append(_f("crit", 86, f"Oscilações simultâneas em vários eixos do {_DEVICE_LABEL[d]} (assinatura de queda 5V)",
                          f"{ds['axis_voltage_dips']} vezes 2+ eixos analógicos saltaram juntos sem ninguém tocar — nos potenciómetros do X56 isso acontece quando a linha de 5V oscila.",
                          FIX_USB_POWER))
        for name, ax in ds["axes"].items():
            if ax["spikes"] >= 3:
                out.append(_f("warn", 60, f"Picos no eixo {name.upper()} do {_DEVICE_LABEL[d]}",
                              f"{ax['spikes']} saltos bruscos que voltaram logo ao valor anterior (salto ≥ {SPIKE_JUMP}, ruído ±{ax.get('mv_noise', 0)} mV eq.).",
                              ["Potenciómetro/sensor ou ligação do eixo com mau contacto; se coincidir com cliques falsos, é alimentação/interferência.",
                               *FIX_USB_POWER[:1]]))
            elif hands_off and ax["range"] >= 2500 and ax["std"] >= 250:
                out.append(_f("info", 30, f"Eixo {name.upper()} do {_DEVICE_LABEL[d]} a variar sem toque",
                              f"Amplitude {ax['range']} (≈{ax['range'] / 655.35:.1f}%), desvio {ax['std']} (±{ax.get('mv_noise', 0)} mV eq.).",
                              ["Ruído/deriva do sensor. Aumenta a zona morta desse eixo ou recalibra."]))

    # 10) pausas de leitura
    for d, ds in devs.items():
        if ds["max_gap_ms"] >= 250 and ds["samples"] > 0:
            out.append(_f("info", 15, f"Pausa longa na leitura do {_DEVICE_LABEL[d]}",
                          f"Maior intervalo entre leituras: {ds['max_gap_ms']} ms (PC ocupado ou dispositivo a não responder).",
                          ["Se coincidir com quedas, é USB; caso contrário, é carga do PC e não afeta os ghosts."]))

    # 11) sistema (energia USB, hubs partilhados, sensores +5V WMI, eventos 48h, software)
    if sysi.get("suspend_ac") == 1 or sysi.get("suspend_dc") == 1:
        out.append(_f("warn", 65, "Suspensão seletiva USB está ATIVA no Windows",
                      f"Plano: {sysi.get('plan', '')[:90]} | AC={'ativa' if sysi.get('suspend_ac') == 1 else 'desativada'}, "
                      f"bateria={'ativa' if sysi.get('suspend_dc') == 1 else 'desativada'}.",
                      [FIX_USB_POWER[1]]))
    pm_on = []
    hubs = []
    problems = []
    usb_parents: dict[str, set[str]] = {}
    for dv in sysi.get("devices") or []:
        reg = dv.get("reg") or {}
        if str(reg.get("EnhancedPowerManagementEnabled", "")) == "1" or str(reg.get("SelectiveSuspendEnabled", "")) == "1":
            pm_on.append(dv.get("name") or dv.get("id"))
        pname = (dv.get("parent_name") or "").lower()
        par = (dv.get("parent") or "").upper()
        if dv.get("cls") == "USB":
            if par:
                lbl = dv.get("bus_desc") or dv.get("name") or dv.get("id")
                usb_parents.setdefault(par, set()).add(lbl)
            if par.startswith("USB\\VID_") and "root" not in pname:
                hubs.append(f"{dv.get('bus_desc') or dv.get('name')} → {dv.get('parent_name') or par}")
        if dv.get("problem") not in (None, "", "0") or (dv.get("status") or "OK").upper() not in ("OK", ""):
            problems.append(f"{dv.get('name')} (estado {dv.get('status')}, código {dv.get('problem')})")
    shared_hub = [f"{', '.join(sorted(devs_on))} no mesmo Hub ({par})" for par, devs_on in usb_parents.items() if len(devs_on) >= 2]
    if shared_hub:
        out.append(_f("warn", 74, "Manche e Manete partilham o mesmo Hub / Controlador USB",
                      "; ".join(shared_hub)[:300] + ". A Manete X56 consome até ~500 mA com LEDs; partilhar o mesmo hub provoca quedas breves de 5V.",
                      ["Separa a Manete e o Manche para portas USB de controladores diferentes na traseira do PC (ex.: uma numa porta USB 2.0 preta e outra numa USB 3.0 azul), ou liga a Manete num hub USB com alimentação externa."]))
    for v_item in sysi.get("voltages") or []:
        v_nm = str(v_item.get("name") or "")
        v_min = float(v_item.get("min") or v_item.get("value") or 0)
        v_val = float(v_item.get("value") or 0)
        if "5v" in v_nm.lower() and "5vsb" not in v_nm.lower() and 3.0 < v_min < 4.75:
            out.append(_f("crit", 92, f"Linha de alimentação {v_nm} da motherboard abaixo de 4,75 V",
                          f"Leitura via {sysi.get('voltage_source')}: atual {v_val:.3f} V (mínimo {v_min:.3f} V). Abaixo de 4,75 V o X56 gera ghost clicks.",
                          ["Verifica a fonte de alimentação (PSU) do PC ou usa um hub USB com alimentador externo de 5V dedicado para o X56."]))
    if pm_on:
        out.append(_f("warn", 62, "Windows autorizado a desligar o X56 para poupar energia",
                      "Gestão de energia ativa em: " + "; ".join(sorted(set(pm_on)))[:300],
                      [FIX_USB_POWER[2]]))
    if hubs:
        out.append(_f("warn", 68, "X56 ligado através de um hub USB",
                      "; ".join(sorted(set(hubs)))[:300],
                      [FIX_USB_POWER[0], FIX_USB_POWER[3]]))
    if problems:
        out.append(_f("crit", 80, "O Windows reporta problema no dispositivo", "; ".join(problems)[:300],
                      ["Desliga e volta a ligar; reinstala o dispositivo no Gestor de Dispositivos (Desinstalar → Procurar alterações de hardware)."]))
    evs = sysi.get("usb_events") or []
    reconnects = [e for e in evs if str(e.get("id")) in ("400", "410", "420", "430", "225")]
    if len(reconnects) >= 4:
        out.append(_f("crit", 82, "O Windows registou várias (re)ligações do HOTAS nas últimas 48 h",
                      f"{len(reconnects)} eventos de ligação/remoção. Último: {reconnects[-1].get('t', '')}. Desligamentos sem tocar no cabo = energia/cabo/porta.",
                      FIX_USB_POWER))
    sw = sysi.get("software") or []
    if sw:
        out.append(_f("warn", 55, "Software em execução que também acede a joysticks/LEDs",
                      ", ".join(sw),
                      ["Fecha estes programas (incluindo na bandeja do sistema) e repete o teste para isolar a causa.",
                       "Em particular: nunca ter Logitech G HUB/software X56 e o RGB do SC COMMANDER a controlar os LEDs ao mesmo tempo."]))

    # 12) resultado limpo
    if hands_off and total_s == 0 and meta["elapsed_s"] >= 300:
        out.append(_f("ok", 10, "Nenhum clique falso durante o teste",
                      f"{_fmt_dur(meta['elapsed_s'])} sem eventos suspeitos.",
                      ["Repete nas condições em que acontece (Star Citizen aberto, LEDs/efeitos ativos, mais tempo).",
                       "Se só acontece com o jogo aberto, a causa pode ser outro software ou carga de energia do PC."]))

    volts = sysi.get("voltages") or []
    if volts:
        v_txt = ", ".join(f"{v['name']}={v['value']}V (min {v['min']}V)" for v in volts[:5])
        out.append(_f("info", 2, f"Sensores de tensão da motherboard lidos ({sysi.get('voltage_source')})",
                      v_txt + ". Nota: a tensão individual da porta USB continua a não ser exposta pelo Windows; usa-se esta leitura + assinaturas elétricas.",
                      ["Para medir exatamente na ficha USB do X56, um medidor USB em linha (~10 €) deve manter-se entre 4,75 e 5,25 V."]))
    else:
        out.append(_f("info", 1, "Sobre as tensões (voltagem USB / 5V)",
                      "O Windows não expõe a tensão de 5 V das portas USB a programas (nenhum LibreHardwareMonitor/OpenHardwareMonitor WMI ativo). As falhas de energia são detetadas pelas assinaturas acima (quedas USB, bursts multi-botão, oscilações simultâneas nos eixos e topologia de hubs).",
                      ["Opcional: se tiveres o LibreHardwareMonitor aberto em segundo plano, o diagnóstico lê também as linhas +5V/+3.3V/+12V da motherboard.",
                       "Para medir na ficha USB do X56, um testador USB em linha (~10 €) deve marcar 4,75–5,25 V."]))

    order = {"crit": 0, "warn": 1, "info": 2, "ok": 3}
    out.sort(key=lambda f: (order.get(f["severity"], 9), -f["score"]))
    return out


def render_text(rep: dict) -> str:
    m = rep["meta"]
    ctx = m.get("context") or {}
    L: list[str] = []
    L.append(f"=== SC COMMANDER — DIAGNÓSTICO DE JOYSTICKS (v{ctx.get('app_version', '?')}) ===")
    L.append(f"Início: {m['started_at']}  |  Fim: {m['ended_at']}  |  Duração: {_fmt_dur(m['elapsed_s'])}  ({m.get('stop_reason') or '-'})")
    L.append(f"Modo: {'MÃOS FORA (ninguém tocou no HOTAS)' if m['mode'] == 'hands_off' else 'INTERATIVO (a usar os botões)'}")
    L.append(f"Leitura: {ctx.get('backend', '?')}  |  Debounce do programa: {ctx.get('debounce_ms', '?')} ms  |  Kit: {ctx.get('kit', '?')}")
    for d in ("stick", "throttle"):
        ds = rep["devices"].get(d) or {}
        L.append(f"{_DEVICE_LABEL[d]}: {ds.get('name') or '—'} {('[' + ds['ids'] + ']') if ds.get('ids') else ''}")
    L.append("")
    crit = [f for f in rep["findings"] if f["severity"] in ("crit", "warn")]
    if crit:
        L.append(f"► CAUSA MAIS PROVÁVEL: {crit[0]['title']}")
    else:
        ok = [f for f in rep["findings"] if f["severity"] == "ok"]
        L.append(f"► RESULTADO: {ok[0]['title'] if ok else 'Sem anomalias graves detetadas'}")
    L.append(f"► Eventos suspeitos: {rep['suspects']} ({rep['suspects_per_hour']}/h)")
    L.append("")
    tag = {"crit": "CRÍTICO", "warn": "AVISO", "info": "INFO", "ok": "OK"}
    L.append("------------------------------ DIAGNÓSTICO ------------------------------")
    for f in rep["findings"]:
        L.append(f"[{tag.get(f['severity'], f['severity'])}] {f['title']}")
        L.append(f"   Evidência: {f['evidence']}")
        for i, fx in enumerate(f["fixes"], 1):
            L.append(f"   {i}) {fx}")
        L.append("")
    L.append("--------------------------- DADOS POR DISPOSITIVO ---------------------------")
    for d in ("stick", "throttle"):
        ds = rep["devices"].get(d)
        if not ds:
            continue
        L.append(f"{_DEVICE_LABEL[d]}: {ds['samples']:,} leituras ({ds['hz']} Hz) | quedas USB: {len(ds['dropouts'])} | maior pausa: {ds['max_gap_ms']} ms".replace(",", "."))
        L.append(f"   Cliques brutos: {ds['raw_presses']} | pulsos <{SHORT_PULSE_MS}ms: {ds['short_pulses']} | multi-botão: {ds['multi_frames']} "
                 f"| POV: {ds['pov_changes']} | chegaram ao jogo: {ds['accepted']} | bloqueados pelo escudo: {sum(ds['shield'].values())}")
        if ds["start_pressed"]:
            L.append(f"   Botões já ativos no início (posições fixas/toggles): {', '.join('B' + str(b) for b in ds['start_pressed'])}")
        top = [b for b in ds["buttons"] if b["presses"] or b["short"]][:8]
        if top:
            L.append("   Botões mais afetados: " + "; ".join(
                f"B{b['button']}{' (TGL)' if b['toggle'] else ''} ×{b['presses']} [curtos {b['short']}, mediana {b['median_ms']} ms]" for b in top))
        if ds["axes"]:
            L.append("   Eixos: " + " | ".join(
                f"{n.upper()} ruído ±{a['std']:.0f} amp {a['range']} picos {a['spikes']}" for n, a in sorted(ds["axes"].items())))
        if ds["shield"]:
            L.append("   Escudo por camada: " + ", ".join(f"{k}={v}" for k, v in ds["shield"].items()))
        L.append("")
    rc = rep.get("rgb_correlation")
    pr = rep.get("periodicity")
    L.append(f"Simultâneos manche+manete: {rep['cross_simultaneous']}")
    if rc:
        L.append(f"Correlação com LEDs RGB: {rc['ratio'] * 100:.0f}% (acaso ≈ {rc['expected'] * 100:.0f}%, {rc['writes']} escritas)")
    if pr:
        L.append(f"Ritmo dos eventos: intervalo médio {pr['mean_s']} s, variação {pr['cv'] * 100:.0f}% ({'PERIÓDICO' if pr['is_periodic'] else 'irregular'})")
    if rep["buckets_5min"]:
        L.append("Eventos por bloco de 5 min: " + ", ".join(f"{k}′={v}" for k, v in rep["buckets_5min"].items()))
    L.append("")
    s = rep.get("system") or {}
    L.append("------------------------------- SISTEMA -------------------------------")
    sa = {1: "ATIVA", 0: "desativada"}
    L.append(f"Suspensão seletiva USB: corrente={sa.get(s.get('suspend_ac'), '?')} | bateria={sa.get(s.get('suspend_dc'), '?')}")
    if s.get("plan"):
        L.append(f"Plano de energia: {s['plan'][:120]}")
    if s.get("voltages"):
        L.append(f"Tensões motherboard ({s.get('voltage_source', '')}): " + " | ".join(
            f"{v['name']}={v['value']}V (min {v['min']}V / max {v['max']}V)" for v in s["voltages"]))
    else:
        L.append("Tensões motherboard/USB: não expostas pelo Windows (sem LibreHardwareMonitor/OpenHardwareMonitor WMI ativo)")
    for dv in s.get("devices") or []:
        if dv.get("cls") not in ("USB", "HIDClass"):
            continue
        reg = dv.get("reg") or {}
        regs = ", ".join(f"{k}={v}" for k, v in reg.items())
        L.append(f"• {dv.get('bus_desc') or dv.get('name')} [{dv.get('cls')}] estado={dv.get('status')} "
                 f"→ ligado a: {dv.get('parent_name') or dv.get('parent') or '?'} {('| ' + regs) if regs else ''}")
    L.append(f"Software em execução relevante: {', '.join(s.get('software') or []) or 'nenhum detetado'}")
    evs = s.get("usb_events") or []
    L.append(f"Eventos do HOTAS no registo do Windows (48 h): {len(evs)}")
    for e in evs[-8:]:
        L.append(f"   {e.get('t')} id={e.get('id')} {str(e.get('msg') or '')[:110]}")
    for err in s.get("errors") or []:
        L.append(f"(aviso sonda: {err})")
    L.append("")
    L.append("--------------------------- ÚLTIMOS EVENTOS ---------------------------")
    for e in rep.get("events", [])[-50:]:
        btn = "+".join(f"B{b}" for b in e.get("buttons") or [])
        L.append(f"{e['t_lbl']} {_DEVICE_LABEL.get(e['device'], e['device'])} {e['kind']:9s} {btn:14s} {e['text']}")
    return "\n".join(L)
