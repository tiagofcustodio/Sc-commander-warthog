"""Unified Star Inventory Service integrated into SC COMMANDER.
Coordinates OCR scanning (Auto-Sweep & Hover Tooltip), global hotkeys (Ctrl+F10 / Ctrl+F12),
topmost click-through HUD banner, thumbnail gallery serving, and persistent JSON exports.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from PIL import Image

from .auto_scanner import AutoSweepWorker
from .capture import ScreenCapturer, get_cursor_pos
from .card_memory import AlignmentStatus, CardMemory
from .catalog import StarCitizenItemCatalog
from .hotkey import Win32GlobalHotkeys
from .models import (
    ALL_LOADOUT_SLOTS,
    DetectedBox,
    InventoryItem,
    PanelRegions,
    Region,
    classify_item_category,
    infer_loadout_slot,
)
from .ocr_engine import InventoryAnalyzer
from .overlay_hud import StarInventoryOverlayHUD

_SAFE_HOVER_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class StarInventoryService:
    """Backend service managing Star Inventory OCR scanner & item database."""

    def __init__(
        self,
        app_dir: str,
        initial_config: Optional[dict] = None,
        on_update: Optional[Callable[[dict], None]] = None,
    ) -> None:
        cfg = initial_config or {}
        self.app_dir = Path(app_dir)
        self.exports_dir = self.app_dir / "star_inventory_exports"
        self.images_dir = self.exports_dir / "images"
        self.memory_dir = self.exports_dir / "memory"
        self.icons_dir = self.exports_dir / "icons"
        self.state_file = self.exports_dir / "inventory_latest.json"

        self.overlay_hotkey: str = str(cfg.get("hotkey", "ctrl+f10") or "ctrl+f10")
        self.scan_hotkey: str = str(cfg.get("scan_hotkey", "ctrl+f12") or "ctrl+f12")
        self.hotkeys_enabled: bool = bool(cfg.get("hotkeys_enabled", True))
        self.external_source_dir: str = str(cfg.get("external_source_dir", "") or self._detect_external_star_inventory_dir())
        self.ocr_threshold: float = float(cfg.get("ocr_confidence_threshold", 0.55))

        self.on_update = on_update
        self._lock = threading.Lock()
        self._items: list[dict] = []
        self._loadout: dict = {}
        self._source_label: str = "Modo Rato (OCR Pronto)"
        self._scanning: bool = False
        self._hover_active: bool = False
        self._overlay_visible: bool = False
        self._status_msg: str = f"Modo Rato pronto • Prime {self.scan_hotkey.upper()} ou clica em 'Modo Rato', passa o rato sobre um item e o programa guarda imagem, nome e descrição!"
        self._alignment: Optional[dict] = None
        self._last_export_file: str = ""

        self._capturer: Optional[ScreenCapturer] = None
        self._analyzer: Optional[InventoryAnalyzer] = None
        self._sweep_worker: Optional[AutoSweepWorker] = None
        self._hover_stop = threading.Event()
        self._hover_thread: Optional[threading.Thread] = None
        self.catalog = StarCitizenItemCatalog(self.exports_dir)
        self._hud = StarInventoryOverlayHUD()
        self._hotkeys = Win32GlobalHotkeys(
            overlay_hotkey=self.overlay_hotkey,
            scan_hotkey=self.scan_hotkey,
            on_overlay=self.toggle_overlay,
            on_scan=self.toggle_hover_scan,
        )

        self._load_persisted_or_external()

    @staticmethod
    def _detect_external_star_inventory_dir() -> str:
        candidates = [
            Path.home() / "Downloads" / "star inventory",
            Path.home() / "Desktop" / "star inventory",
            Path.home() / "Documents" / "star inventory",
        ]
        for c in candidates:
            if (c / "exports").is_dir():
                return str(c)
        return ""

    def start(self) -> None:
        if self.hotkeys_enabled:
            self._hotkeys.start(self.overlay_hotkey, self.scan_hotkey)

    def close(self) -> None:
        self.stop_all_scans()
        self._hotkeys.stop()
        self._hud.close()
        if self._analyzer is not None:
            self._analyzer.close()
            self._analyzer = None
        if self._capturer is not None:
            self._capturer.close()
            self._capturer = None

    def _ensure_vision_ready(self) -> tuple[ScreenCapturer, InventoryAnalyzer]:
        if self._capturer is None:
            self._capturer = ScreenCapturer()
        if self._analyzer is None:
            self.icons_dir.mkdir(parents=True, exist_ok=True)
            self._analyzer = InventoryAnalyzer(
                icons_dir=self.icons_dir,
                ocr_threshold=self.ocr_threshold,
            )
        return self._capturer, self._analyzer

    def _notify(self, event_type: str = "star_inventory_state") -> None:
        if self.on_update:
            try:
                self.on_update({"type": event_type, **self.get_state()})
            except Exception:
                pass

    def _normalize_item_dict(self, raw: dict, idx: int = 0) -> dict:
        name = str(raw.get("name") or raw.get("item_name") or "Item").strip() or "Item"
        zone_raw = str(raw.get("zone") or raw.get("location") or "BACKPACK").upper()
        zone_map = {
            "LOCAL": "EXTERNAL",
            "EXTERNAL": "EXTERNAL",
            "WAREHOUSE": "WAREHOUSE",
            "ELEVATOR": "ELEVATOR",
            "EQUIPPED": "EQUIPPED",
            "BACKPACK": "BACKPACK",
            "PERSONAL": "BACKPACK",
            "SHIP": "SHIP",
        }
        zone = zone_map.get(zone_raw, "BACKPACK")
        cat = str(raw.get("category") or "").strip().lower()
        if cat not in ("armor", "weapon", "ammo", "medical", "ship_part", "cargo"):
            cat = classify_item_category(name)
        img_path = str(raw.get("image_path") or "").strip()
        thumb_url = ""
        if img_path and os.path.exists(img_path):
            thumb_url = f"/api/star-inventory/thumb?path={os.path.basename(img_path)}"
        elif raw.get("thumb_url"):
            thumb_url = str(raw.get("thumb_url"))
        details_list = list(raw.get("details") or []) if isinstance(raw.get("details"), list) else []
        description = str(raw.get("description") or "").strip()
        if not description and details_list:
            description = "\n".join(str(d).strip() for d in details_list if str(d).strip())
        slot = str(raw.get("slot") or "").strip().lower()
        if not slot or slot not in ALL_LOADOUT_SLOTS:
            slot = infer_loadout_slot(name, description)
        return {
            "id": str(raw.get("id") or f"si_{int(time.time()*1000)}_{idx}"),
            "name": name,
            "description": description,
            "quantity": max(1, int(raw.get("quantity") or raw.get("qty") or 1)),
            "zone": zone,
            "slot": slot,
            "stat_badge": str(raw.get("stat_badge") or "").strip(),
            "category": cat,
            "value_auec": max(0, int(raw.get("value_auec") or raw.get("price") or 0)),
            "registered_to_you": bool(raw.get("registered_to_you", False)),
            "confidence": round(float(raw.get("confidence", 1.0) or 1.0), 3),
            "source": str(raw.get("source") or "manual"),
            "image_path": img_path,
            "thumb_url": thumb_url,
            "details": details_list,
            "last_seen": str(raw.get("last_seen") or datetime.now().strftime("%H:%M:%S")),
        }

    def resolve_thumbnail_path(self, filename: str) -> Optional[Path]:
        """Resolve a safe basename thumbnail from local star_inventory_exports/images or external star inventory."""
        safe_name = os.path.basename(str(filename or ""))
        if not safe_name or ".." in safe_name:
            return None
        search_dirs = [self.images_dir, self.catalog.images_dir]
        if self.external_source_dir:
            search_dirs.append(Path(self.external_source_dir) / "exports" / "images")
        for d in search_dirs:
            cand = d / safe_name
            if cand.is_file():
                return cand
        return None

    def resolve_catalog_image_path(self, filename: str) -> Optional[Path]:
        return self.catalog.resolve_local_image_path(filename)

    def search_catalog(self, query: str = "", category: str = "all", only_with_image: bool = False, limit: int = 60) -> dict:
        return self.catalog.search(query=query, category=category, only_with_image=only_with_image, limit=limit)

    def sync_catalog_from_p4k(self, sc_live_dir: str) -> tuple[bool, str]:
        def _prog(_msg: str):
            self._notify()
        ok, msg = self.catalog.sync_from_game_p4k(sc_live_dir, progress_cb=_prog)
        self._notify()
        return ok, msg

    def sync_catalog_from_wiki(self) -> tuple[bool, str]:
        def _prog(_msg: str):
            self._notify()
        ok, msg = self.catalog.sync_from_fandom_wiki(progress_cb=_prog)
        self._notify()
        return ok, msg

    def resolve_catalog_item_image(self, item_name: str, item_id: str = "") -> Optional[dict]:
        resolved = self.catalog.resolve_item_online(item_name, download_local=True)
        if not resolved:
            return None
        if item_id:
            with self._lock:
                for idx, it in enumerate(self._items):
                    if it.get("id") == item_id:
                        updated = dict(it)
                        if resolved.get("thumb_url"):
                            updated["thumb_url"] = resolved["thumb_url"]
                            if resolved.get("local_image"):
                                updated["image_path"] = str(self.catalog.images_dir / resolved["local_image"])
                        if resolved.get("description") and len(resolved["description"]) > len(updated.get("description") or ""):
                            updated["description"] = resolved["description"]
                        self._items[idx] = updated
                        for sk, sv in list(self._loadout.items()):
                            if isinstance(sv, dict) and sv.get("id") == item_id:
                                self._loadout[sk] = dict(updated, slot=sk)
                        break
            self._save_state()
        self._notify()
        return resolved

    def add_item_from_catalog(self, item_name: str, zone: str = "BACKPACK", equip: bool = False) -> Optional[dict]:
        info = self.catalog.lookup_official_info(item_name)
        if not info:
            info = self.catalog.resolve_item_online(item_name, download_local=True)
        if not info:
            return None

        # Tenta garantir imagem local em cache (descarrega se só tiver URL remota)
        local_img = str(info.get("local_image") or "").strip()
        img_url = str(info.get("image_url") or "").strip()
        if img_url and not local_img:
            local_img = self.catalog.download_image_locally(img_url, info["name"])
            if local_img:
                self.catalog.resolve_item_online(info["name"], download_local=True)
        thumb_url = ""
        img_path = ""
        if local_img and (self.catalog.images_dir / local_img).is_file():
            img_path = str(self.catalog.images_dir / local_img)
            thumb_url = f"/api/star-inventory/catalog-img?file={local_img}"
        elif img_url:
            thumb_url = img_url

        slot = str(info.get("slot") or "").strip().lower() or infer_loadout_slot(info["name"], info.get("description", ""))
        target_zone = "EQUIPPED" if (equip or str(zone).upper() == "EQUIPPED") else str(zone or "BACKPACK").upper()
        norm = self._normalize_item_dict({
            "name": info["name"],
            "description": info.get("description", ""),
            "category": info.get("category") or classify_item_category(info["name"]),
            "zone": target_zone,
            "slot": slot,
            "quantity": 1,
            "source": "import",
            "image_path": img_path,
            "thumb_url": thumb_url,
        }, len(self._items))
        with self._lock:
            self._items.insert(0, norm)
            self._auto_place_loadout_unlocked(norm)
            self._status_msg = f"✅ Adicionado do Catálogo SC: {norm['name']} ({norm['zone']})"
        self._save_state()
        self._notify()
        return norm

    def enrich_existing_items(self, replace_images: bool = False) -> tuple[int, str]:
        """Enriquece os itens já no inventário com descrições oficiais (Data.p4k) e imagens da Wiki."""
        with self._lock:
            items_snap = list(self._items)
        updated_count = 0
        for it in items_snap:
            nm = str(it.get("name") or "").strip()
            if not nm:
                continue
            need_img = replace_images or (not it.get("thumb_url"))
            info = self.catalog.lookup_official_info(nm)
            if need_img and (not info or not (info.get("image_url") or info.get("local_image"))):
                resolved = self.catalog.resolve_item_online(nm, download_local=True)
                if resolved:
                    info = resolved
            if not info:
                continue
            local_img = str(info.get("local_image") or "").strip()
            img_url = str(info.get("image_url") or "").strip()
            if need_img and img_url and not local_img:
                local_img = self.catalog.download_image_locally(img_url, nm)
            new_thumb = ""
            new_path = ""
            if local_img and (self.catalog.images_dir / local_img).is_file():
                new_path = str(self.catalog.images_dir / local_img)
                new_thumb = f"/api/star-inventory/catalog-img?file={local_img}"
            elif img_url:
                new_thumb = img_url
            new_desc = str(info.get("description") or "").strip()

            changed = False
            with self._lock:
                for idx, cur in enumerate(self._items):
                    if cur.get("id") != it.get("id"):
                        continue
                    merged = dict(cur)
                    if new_desc and len(new_desc) > len(merged.get("description") or ""):
                        merged["description"] = new_desc
                        changed = True
                    if need_img and new_thumb:
                        merged["thumb_url"] = new_thumb
                        if new_path:
                            merged["image_path"] = new_path
                        changed = True
                    if changed:
                        self._items[idx] = merged
                        for sk, sv in list(self._loadout.items()):
                            if isinstance(sv, dict) and sv.get("id") == cur.get("id"):
                                self._loadout[sk] = dict(merged, slot=sk)
                    break
            if changed:
                updated_count += 1
        if updated_count > 0:
            self._save_state()
        msg = f"✨ Enriquecimento concluído: {updated_count} item(ns) atualizado(s) com dados oficiais / fotos Wiki."
        self._status_msg = msg
        self._notify()
        return updated_count, msg

    def _load_persisted_or_external(self) -> None:
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                items = [self._normalize_item_dict(it, i) for i, it in enumerate(data.get("items") or [])]
                self._items = items
                self._loadout = dict(data.get("loadout") or {})
                self._source_label = str(data.get("source_label") or "Star Inventory Local")
                return
            except Exception:
                pass

        # Auto-import latest scan from external 'star inventory/exports' if present!
        if self.external_source_dir:
            self.import_from_external_folder(self.external_source_dir, save=True, notify=False)

    def _save_state(self) -> None:
        try:
            self.exports_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "exported_at": datetime.now().isoformat(),
                "source_label": self._source_label,
                "count": len(self._items),
                "loadout": self._loadout,
                "items": self._items,
            }
            self.state_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def import_from_external_folder(self, folder_path: Optional[str] = None, save: bool = True, notify: bool = True) -> tuple[bool, str]:
        target = Path(folder_path or self.external_source_dir or "")
        if not target.exists():
            return False, "Pasta Star Inventory não encontrada."
        exp_dir = target / "exports" if (target / "exports").is_dir() else target
        json_files = sorted(exp_dir.glob("inventario_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not json_files:
            json_files = sorted(exp_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not json_files:
            return False, f"Nenhum ficheiro JSON encontrado em {exp_dir}."

        latest = json_files[0]
        try:
            data = json.loads(latest.read_text(encoding="utf-8"))
            raw_list = data if isinstance(data, list) else (data.get("items") or [])
            if str(target) and not self.external_source_dir:
                self.external_source_dir = str(target)
            with self._lock:
                self._items = [self._normalize_item_dict(it, i) for i, it in enumerate(raw_list)]
                if isinstance(data, dict) and isinstance(data.get("loadout"), dict):
                    self._loadout = dict(data["loadout"])
                self._source_label = f"Importado ({latest.name})"
                self._status_msg = f"✅ {len(self._items)} itens carregados de {latest.name}"
            if save:
                self._save_state()
            if notify:
                self._notify()
            return True, f"Importados {len(self._items)} itens de {latest.name}."
        except Exception as e:
            return False, f"Erro ao importar {latest.name}: {e}"

    def import_items_payload(self, data: object) -> tuple[bool, str]:
        raw_list = data if isinstance(data, list) else (data.get("items") if isinstance(data, dict) else None)
        if not isinstance(raw_list, list):
            return False, "JSON inválido: esperada lista de itens."
        with self._lock:
            self._items = [self._normalize_item_dict(it, i) for i, it in enumerate(raw_list)]
            if isinstance(data, dict) and isinstance(data.get("loadout"), dict):
                self._loadout = dict(data["loadout"])
            self._source_label = "JSON Importado"
            self._status_msg = f"✅ {len(self._items)} itens importados com sucesso."
        self._save_state()
        self._notify()
        return True, f"Importados {len(self._items)} itens."

    def add_manual_item(self, item_data: dict) -> dict:
        norm = self._normalize_item_dict({**item_data, "source": "manual"}, len(self._items))
        with self._lock:
            self._items.insert(0, norm)
            self._auto_place_loadout_unlocked(norm)
        self._save_state()
        self._notify()
        return norm

    def remove_item(self, item_id: str) -> None:
        with self._lock:
            self._items = [it for it in self._items if it.get("id") != item_id]
            for sk, sv in list(self._loadout.items()):
                if isinstance(sv, dict) and sv.get("id") == item_id:
                    del self._loadout[sk]
        self._save_state()
        self._notify()

    def update_item(self, item_id: str, updates: dict) -> bool:
        if not item_id or not isinstance(updates, dict):
            return False
        updated_item = None
        explicit_slot_present = "slot" in updates
        explicit_slot = str(updates.get("slot") or "").strip().lower() if explicit_slot_present else ""
        with self._lock:
            for idx, it in enumerate(self._items):
                if it.get("id") == item_id:
                    merged = dict(it)
                    for k in ("name", "description", "zone", "category", "quantity", "slot", "stat_badge"):
                        if k in updates and updates[k] is not None:
                            merged[k] = updates[k]
                    norm = self._normalize_item_dict(merged, idx)
                    norm["id"] = item_id
                    if explicit_slot_present:
                        norm["slot"] = explicit_slot if explicit_slot in ALL_LOADOUT_SLOTS else ""
                    self._items[idx] = norm
                    updated_item = norm
                    # Remove de slots antigos se o slot mudou, foi limpo ou saiu de EQUIPPED
                    for sk, sv in list(self._loadout.items()):
                        if isinstance(sv, dict) and sv.get("id") == item_id:
                            if norm.get("zone") != "EQUIPPED" or (explicit_slot_present and sk != norm.get("slot")):
                                del self._loadout[sk]
                            else:
                                self._loadout[sk] = dict(norm, slot=sk)
                    # Se foi atribuído a um slot válido, coloca-o automaticamente no loadout
                    if explicit_slot_present and norm.get("slot") in ALL_LOADOUT_SLOTS:
                        norm["zone"] = "EQUIPPED"
                        self._items[idx] = norm
                        self._loadout[norm["slot"]] = dict(norm)
                    break
        if updated_item:
            self._save_state()
            self._notify()
            return True
        return False

    def assign_loadout_slot(self, slot_key: str, item_id: Optional[str]) -> bool:
        sk = str(slot_key or "").strip().lower()
        if sk not in ALL_LOADOUT_SLOTS:
            return False
        with self._lock:
            if not item_id:
                self._loadout.pop(sk, None)
            else:
                found = next((it for it in self._items if it.get("id") == item_id), None)
                if not found:
                    return False
                # Evita duplicar o mesmo item em 2 slots simultâneos
                for old_sk, old_sv in list(self._loadout.items()):
                    if old_sk != sk and isinstance(old_sv, dict) and old_sv.get("id") == item_id:
                        del self._loadout[old_sk]
                found["slot"] = sk
                found["zone"] = "EQUIPPED"
                self._loadout[sk] = dict(found)
        self._save_state()
        self._notify()
        return True

    def _auto_place_loadout_unlocked(self, norm: dict) -> None:
        """Coloca automaticamente itens equipados (Estilo 1 & Estilo 2) no slot livre adequado."""
        if norm.get("zone") != "EQUIPPED":
            return
        base_slot = str(norm.get("slot") or "").strip().lower()
        if not base_slot or base_slot not in ALL_LOADOUT_SLOTS:
            return
        # Multi-slots (primary1/2, mag1..4, consumable1..4, throwable1..2)
        group_map = {
            "primary1": ("primary1", "primary2"),
            "mag1": ("mag1", "mag2", "mag3", "mag4"),
            "consumable1": ("consumable1", "consumable2", "consumable3", "consumable4"),
            "throwable1": ("throwable1", "throwable2"),
        }
        if base_slot in group_map:
            candidates = group_map[base_slot]
            # Se já existir com mesmo nome num slot do grupo, atualiza esse
            for c in candidates:
                ex = self._loadout.get(c)
                if isinstance(ex, dict) and ex.get("name", "").lower() == norm.get("name", "").lower():
                    self._loadout[c] = dict(norm, slot=c)
                    return
            # Senão preenche o primeiro slot livre do grupo
            for c in candidates:
                if c not in self._loadout or not self._loadout.get(c):
                    self._loadout[c] = dict(norm, slot=c)
                    return
            self._loadout[candidates[0]] = dict(norm, slot=candidates[0])
        else:
            self._loadout[base_slot] = dict(norm, slot=base_slot)

    def clear_items(self) -> None:
        with self._lock:
            self._items = []
            self._loadout = {}
            self._status_msg = "Lista de itens limpa. Pronto para novo varrimento."
        self._save_state()
        self._notify()

    def export_timestamped_json(self) -> tuple[bool, str]:
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = self.exports_dir / f"inventario_{ts}.json"
        with self._lock:
            payload = {
                "exported_at": datetime.now().isoformat(),
                "count": len(self._items),
                "loadout": self._loadout,
                "items": self._items,
            }
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        self._last_export_file = str(out_path)
        self._status_msg = f"💾 Exportado ({len(self._items)} itens) para {out_path.name}"
        self._notify()
        return True, str(out_path)

    def update_settings(self, overlay_hotkey: Optional[str] = None, scan_hotkey: Optional[str] = None, hotkeys_enabled: Optional[bool] = None) -> None:
        changed = False
        if overlay_hotkey and overlay_hotkey.strip().lower() != self.overlay_hotkey:
            self.overlay_hotkey = overlay_hotkey.strip().lower()
            changed = True
        if scan_hotkey and scan_hotkey.strip().lower() != self.scan_hotkey:
            self.scan_hotkey = scan_hotkey.strip().lower()
            changed = True
        if hotkeys_enabled is not None and bool(hotkeys_enabled) != self.hotkeys_enabled:
            self.hotkeys_enabled = bool(hotkeys_enabled)
            changed = True
        if changed:
            if self.hotkeys_enabled:
                self._hotkeys.start(self.overlay_hotkey, self.scan_hotkey)
            else:
                self._hotkeys.stop()
            self._notify()

    def export_config(self) -> dict:
        return {
            "hotkey": self.overlay_hotkey,
            "scan_hotkey": self.scan_hotkey,
            "hotkeys_enabled": self.hotkeys_enabled,
            "external_source_dir": self.external_source_dir,
            "ocr_confidence_threshold": self.ocr_threshold,
        }

    # -------------------- OVERLAY HUD & LIVE SCANNERS --------------------
    def toggle_overlay(self) -> None:
        if self._overlay_visible:
            self._overlay_visible = False
            self._hud.hide()
            self._status_msg = "HUD Overlay fechado."
        else:
            self._overlay_visible = True
            self._hud.show(
                "STAR INVENTORY // HUD ATIVO",
                f"Prima {self.scan_hotkey.upper()} para ativar/parar o Modo Rato (passa sobre o item para guardar)",
                tone="info",
            )
            self._status_msg = f"HUD Overlay ativo sobre o jogo ({self.scan_hotkey.upper()} ativa/para o Modo Rato)."
        self._notify()

    def toggle_hover_scan(self) -> None:
        if self._hover_active:
            self.stop_all_scans()
        else:
            self.start_hover_scan()

    def toggle_auto_sweep(self) -> None:
        self.toggle_hover_scan()

    def start_auto_sweep(self, clear_existing: bool = False) -> tuple[bool, str]:
        if self._scanning:
            return False, "Já existe um varrimento em curso."
        self.stop_hover_scan()
        capturer, analyzer = self._ensure_vision_ready()
        if clear_existing:
            with self._lock:
                self._items = []
        self._scanning = True
        self._alignment = None
        self._overlay_visible = True
        self._status_msg = "🚀 Auto-Sweep iniciado! Posicione-se em frente ao Freight Manager (Borderless)..."
        self._hud.show("STAR INVENTORY // AUTO-SWEEP", self._status_msg, tone="scan")
        self._notify()

        def _on_align(align: AlignmentStatus):
            self._alignment = align.to_dict()
            self._hud.update_banner(
                "STAR INVENTORY // ALINHAMENTO" if not align.is_centered else "STAR INVENTORY // A VARRER",
                align.guidance,
                tone="warn" if not align.is_centered else "scan",
            )
            self._notify()

        def _on_status(msg: str):
            self._status_msg = msg
            self._hud.update_banner(
                f"STAR INVENTORY // AUTO-SWEEP ({len(self._items)} itens • {self.scan_hotkey.upper()} parar)",
                msg,
                tone="scan",
            )
            self._notify()

        def _on_item(item: InventoryItem, _box: DetectedBox):
            norm = self._normalize_item_dict(item.to_dict(), len(self._items))
            with self._lock:
                self._items.insert(0, norm)
                self._source_label = f"Auto-Sweep OCR ({analyzer.acceleration_backend})"
            self._notify()

        def _on_finished(total: int):
            self._scanning = False
            self._save_state()
            self._status_msg = f"✅ Varrimento concluído! {total} cartão(ões) lidos nesta sessão ({len(self._items)} total)."
            self._hud.update_banner("STAR INVENTORY // CONCLUÍDO", self._status_msg, tone="ok")
            self._notify()

        self._sweep_worker = AutoSweepWorker(
            capturer=capturer,
            analyzer=analyzer,
            images_dir=self.images_dir,
            memory_writable_dir=self.memory_dir,
            on_alignment=_on_align,
            on_status=_on_status,
            on_item=_on_item,
            on_finished=_on_finished,
        )
        self._sweep_worker.start()
        return True, self._status_msg

    def _capture_hover_item_image(
        self,
        capturer: ScreenCapturer,
        cx: int,
        cy: int,
        item_name: str,
        card_memory: CardMemory,
        slot_hint: str = "",
    ) -> str:
        """Captura a imagem do item sob o cursor adaptada aos 2 estilos de inventário do Star Citizen."""
        bounds = capturer.screen_bounds
        base_sz = max(120, min(192, int(bounds.width * 0.078)))
        self.images_dir.mkdir(parents=True, exist_ok=True)

        # Adapta proporção do recorte ao tipo de slot do Star Citizen (Estilo 1 & Estilo 2)
        if slot_hint in ("primary1", "primary2", "sidearm"):
            crop_w, crop_h = int(base_sz * 1.85), int(base_sz * 0.92)
        elif slot_hint == "undersuit":
            crop_w, crop_h = int(base_sz * 0.95), int(base_sz * 1.75)
        else:
            crop_w, crop_h = base_sz, base_sz

        # 1. Tenta detetar o cartão exato que contém o cursor usando CardMemory (cartões de grelha)
        crop_bgr = None
        if slot_hint not in ("primary1", "primary2", "sidearm", "undersuit"):
            try:
                search_sz = max(360, base_sz * 3)
                area_reg = capturer.clamp_region(Region(
                    left=cx - search_sz // 2,
                    top=cy - search_sz // 2,
                    width=search_sz,
                    height=search_sz,
                ))
                area_bgr = capturer.grab_region(area_reg)
                if area_bgr is not None:
                    rel_x = cx - area_reg.left
                    rel_y = cy - area_reg.top
                    cards = card_memory.detect_cards(area_bgr, "WAREHOUSE")
                    for c in cards:
                        if c.x <= rel_x <= c.x + c.w and c.y <= rel_y <= c.y + c.h:
                            sub = area_bgr[c.y : c.y + c.h, c.x : c.x + c.w]
                            if sub.size > 0:
                                crop_bgr = sub
                                break
            except Exception:
                crop_bgr = None

        # 2. Recorte centrado limpo com a proporção exata do slot do Star Citizen
        if crop_bgr is None:
            icon_reg = capturer.clamp_region(Region(
                left=cx - crop_w // 2,
                top=cy - crop_h // 2,
                width=crop_w,
                height=crop_h,
            ))
            crop_bgr = capturer.grab_region(icon_reg)

        if crop_bgr is None or crop_bgr.size == 0:
            return ""

        safe = _SAFE_HOVER_NAME_RE.sub("_", item_name.strip().lower()).strip("_")[:50] or "item"
        fname = f"hover_{int(time.time() * 1000)}_{safe}.png"
        out_path = self.images_dir / fname
        try:
            rgb = crop_bgr[:, :, ::-1]
            Image.fromarray(rgb).save(str(out_path), format="PNG")
            return str(out_path)
        except Exception:
            return ""

    def start_hover_scan(self) -> tuple[bool, str]:
        if self._hover_active:
            return False, "Modo Rato já está ativo."
        self.stop_all_scans()
        capturer, analyzer = self._ensure_vision_ready()
        card_memory = CardMemory(writable_dir=self.memory_dir)
        self._hover_active = True
        self._hover_stop.clear()
        self._overlay_visible = True
        self._status_msg = f"🖱️ Modo Rato ATIVO — passa o rato sobre um item no Star Citizen para guardar imagem, nome e descrição ({self.scan_hotkey.upper()} para parar)."
        self._hud.show("STAR INVENTORY // MODO RATO ATIVO", "Passa o rato sobre um item para guardar imagem, nome e descrição", tone="scan")
        self._notify()

        def _hover_loop():
            last_saved_key = ""
            last_saved_pos = (-999, -999)
            anchor_pos = get_cursor_pos()
            anchor_ts = time.perf_counter()

            while not self._hover_stop.is_set():
                try:
                    cx, cy = get_cursor_pos()
                    now = time.perf_counter()
                    # Aguarda o rato estabilizar ~240ms sobre o item antes de capturar (evita leituras tremidas)
                    if abs(cx - anchor_pos[0]) > 14 or abs(cy - anchor_pos[1]) > 14:
                        anchor_pos = (cx, cy)
                        anchor_ts = now
                        self._hover_stop.wait(0.11)
                        continue

                    if (now - anchor_ts) < 0.24:
                        self._hover_stop.wait(0.10)
                        continue

                    # Se já guardámos exatamente nesta posição, aguarda o utilizador mover para outro item
                    if abs(cx - last_saved_pos[0]) <= 22 and abs(cy - last_saved_pos[1]) <= 22:
                        self._hover_stop.wait(0.16)
                        continue

                    bounds = capturer.screen_bounds
                    bw = max(640, min(960, int(bounds.width * 0.36)))
                    bh = max(380, min(560, int(bounds.height * 0.38)))
                    tip_reg = capturer.clamp_region(Region(
                        left=cx - bw // 2,
                        top=cy - bh // 2,
                        width=bw,
                        height=bh,
                    ))
                    crop = capturer.grab_region(tip_reg)
                    if crop is not None:
                        res = analyzer.analyze_hover_tooltip(crop, (0, 0))
                        if res.items:
                            it = res.items[0]
                            key = it.name.strip().lower()
                            if key:
                                slot_hint = it.slot or infer_loadout_slot(it.name, it.description)
                                img_path = self._capture_hover_item_image(capturer, cx, cy, it.name, card_memory, slot_hint=slot_hint)
                                if it.zone == "UNKNOWN":
                                    # Se não leu cabeçalho, coloca em EQUIPPED se for armadura/arma clara, senão BACKPACK
                                    it.zone = "EQUIPPED" if slot_hint in ("undersuit", "helmet", "core", "arms", "legs", "backpack", "primary1", "sidearm") else "BACKPACK"
                                it.source = "hover"
                                # Enriquecimento instantâneo a partir do Catálogo (Data.p4k + Wiki)
                                cat_info = self.catalog.lookup_official_info(it.name)
                                if cat_info:
                                    off_desc = str(cat_info.get("description") or "").strip()
                                    if off_desc and len(off_desc) > len(it.description or ""):
                                        it.description = off_desc
                                if img_path:
                                    it.image_path = img_path
                                norm = self._normalize_item_dict(it.to_dict(), len(self._items))
                                if not norm.get("thumb_url") and cat_info:
                                    c_loc = str(cat_info.get("local_image") or "").strip()
                                    if c_loc and (self.catalog.images_dir / c_loc).is_file():
                                        norm["thumb_url"] = f"/api/star-inventory/catalog-img?file={c_loc}"
                                    elif cat_info.get("image_url"):
                                        norm["thumb_url"] = str(cat_info["image_url"])
                                with self._lock:
                                    replaced = False
                                    for idx_ex, ex in enumerate(self._items):
                                        if ex.get("name", "").strip().lower() == key:
                                            if not norm.get("description") and ex.get("description"):
                                                norm["description"] = ex["description"]
                                            if not norm.get("image_path") and ex.get("image_path"):
                                                norm["image_path"] = ex["image_path"]
                                                norm["thumb_url"] = ex.get("thumb_url", "")
                                            norm["id"] = ex.get("id", norm["id"])
                                            self._items[idx_ex] = norm
                                            replaced = True
                                            break
                                    if not replaced:
                                        self._items.insert(0, norm)
                                    self._auto_place_loadout_unlocked(norm)
                                    self._source_label = f"Modo Rato OCR ({analyzer.acceleration_backend})"
                                self._save_state()
                                last_saved_key = key
                                last_saved_pos = (cx, cy)
                                desc_preview = (norm.get("description") or "").replace("\n", " • ")[:65]
                                desc_suffix = f" — {desc_preview}" if desc_preview else ""
                                self._status_msg = f"✅ Guardado ({res.ocr_ms:.0f}ms): {it.name} x{it.quantity}{desc_suffix}"
                                self._hud.update_banner(f"✓ GUARDADO: {it.name} (x{it.quantity})", desc_preview or "Imagem + Nome guardados!", tone="ok")
                                self._notify()
                except Exception:
                    pass
                self._hover_stop.wait(0.18)

        self._hover_thread = threading.Thread(target=_hover_loop, daemon=True)
        self._hover_thread.start()
        return True, self._status_msg

    def stop_hover_scan(self) -> None:
        if self._hover_active:
            self._hover_stop.set()
            self._hover_active = False

    def stop_all_scans(self) -> None:
        if self._sweep_worker is not None and self._sweep_worker.is_alive():
            self._sweep_worker.request_stop()
        self.stop_hover_scan()
        self._scanning = False
        self._status_msg = f"⏹️ Modo Rato parado. Prime {self.scan_hotkey.upper()} ou clica em 'Modo Rato' para reativar."
        if self._overlay_visible:
            self._hud.update_banner("STAR INVENTORY // PARADO", f"Prima {self.scan_hotkey.upper()} para ativar o Modo Rato", tone="info")
        self._notify()

    def get_state(self) -> dict:
        with self._lock:
            items_copy = list(self._items)
            loadout_copy = dict(self._loadout)
        backend_ocr = self._analyzer.acceleration_backend if self._analyzer else "Windows Native OCR (WinRT)"
        backend_cap = self._capturer.backend_name if self._capturer else "Auto (DXGI / Win32)"
        return {
            "items": items_copy,
            "loadout": loadout_copy,
            "count": len(items_copy),
            "total_units": sum(int(i.get("quantity", 1) or 1) for i in items_copy),
            "scanning": self._scanning,
            "hover_active": self._hover_active,
            "overlay_visible": self._overlay_visible,
            "status_msg": self._status_msg,
            "source_label": self._source_label,
            "alignment": self._alignment,
            "ocr_backend": backend_ocr,
            "capture_backend": backend_cap,
            "overlay_hotkey": self.overlay_hotkey,
            "scan_hotkey": self.scan_hotkey,
            "hotkeys_enabled": self.hotkeys_enabled,
            "external_source_dir": self.external_source_dir,
            "last_export_file": self._last_export_file,
            "catalog": self.catalog.get_summary(),
        }
