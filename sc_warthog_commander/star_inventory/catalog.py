"""Catálogo oficial Star Citizen (Data.p4k + Star Citizen Fandom Wiki + StarCitizen.tools).

Combina:
  1. Pasta do jogo (Data.p4k -> Data/Localization/english/global.ini): 5.000+ itens oficiais com
     nome exato e descrição/estatísticas oficiais do jogo (Damage Reduction, Temp Rating, Capacity, ROF, HEI/NDR...).
  2. Star Citizen Fandom Wiki (starcitizen.fandom.com): listas oficiais de Consumíveis & Utilitários,
     Armas FPS, Capacetes, Armaduras/Undersuits, Mochilas e Componentes de Nave com imagens reais.
  3. StarCitizen.tools (starcitizen.tools): fallback automático de recortes PNG limpos em alta resolução.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import struct
import threading
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .models import ALL_LOADOUT_SLOTS, classify_item_category, infer_loadout_slot

try:
    import zstandard as _zstd  # type: ignore
except Exception:
    _zstd = None


FANDOM_API_URL = "https://starcitizen.fandom.com/api.php"
SCTOOLS_API_URL = "https://starcitizen.tools/api.php"
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SC-Commander/6.5.5"

# Listas oficiais do site starcitizen.fandom.com (incluindo a lista exata indicada pelo utilizador!)
FANDOM_CATALOG_LISTS: list[tuple[str, str, str]] = [
    ("List_of_utility_and_consumable_items", "medical", "Consumíveis & Utilitários"),
    ("List_of_hand_weapons", "weapon", "Armas FPS"),
    ("List_of_helmets", "armor", "Capacetes"),
    ("List_of_backpacks", "armor", "Mochilas"),
    ("List_of_armors_and_undersuits", "armor", "Armaduras & Undersuits"),
    ("List_of_arm_armor", "armor", "Braços (Armadura)"),
    ("List_of_leg_armor", "armor", "Pernas (Armadura)"),
    ("List_of_ship_and_vehicle_components", "ship_part", "Componentes de Nave"),
]

_NORM_RE = re.compile(r"[^a-z0-9]+")
_PLACEHOLDER_IMG_TOKENS = (
    "placeholder",
    "no_image",
    "noimage",
    "missing",
    "logo_",
    "site-logo",
    "wiki_logo",
)
_ITEM_TYPE_RE = re.compile(r"Item Type:\s*([^\n\r]+)", re.IGNORECASE)


def _norm_key(name: str) -> str:
    return _NORM_RE.sub(" ", str(name or "").lower()).strip()


def _is_valid_real_image_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u.startswith(("http://", "https://")):
        return False
    low = u.lower()
    if any(tok in low for tok in _PLACEHOLDER_IMG_TOKENS):
        return False
    if low.endswith(".svg"):
        return False
    return True


def _http_get_json(url: str, timeout: float = 15.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def _classify_from_p4k(name: str, desc: str, key_hint: str = "") -> tuple[str, str]:
    """Determina categoria e slot exato usando o texto 'Item Type:' oficial do global.ini + heurísticas SC."""
    m = _ITEM_TYPE_RE.search(desc or "")
    itype = m.group(1).strip().lower() if m else ""
    kh = (key_hint or "").lower()

    slot = infer_loadout_slot(name, itype or desc[:160])
    if itype:
        if any(k in itype for k in ("undersuit", "flight suit")):
            return "armor", "undersuit"
        if "helmet" in itype:
            return "armor", "helmet"
        if "backpack" in itype:
            return "armor", "backpack"
        if any(k in itype for k in ("armor", "armour", "torso", "core", "arms", "legs", "clothing", "jacket", "shirt", "pants", "footwear", "gloves", "hat")):
            return "armor", slot
        if any(k in itype for k in ("magazine", "battery", "ammo", "grenade", "missile", "torpedo", "bomb")):
            return "ammo", slot or ("throwable1" if "grenade" in itype else "mag1")
        if any(k in itype for k in ("medical", "consumable", "food", "drink", "beverage", "snack", "water", "ration", "medpen")):
            return "medical", slot
        if any(k in itype for k in ("rifle", "pistol", "smg", "shotgun", "sniper", "lmg", "launcher", "railgun", "knife", "melee", "multi-tool", "tool", "attachment", "optic", "barrel", "underbarrel", "weapon")):
            if any(s in itype for s in ("ship", "vehicle", "turret", "gimbal", "repeater", "cannon", "gatling")):
                return "ship_part", ""
            return "weapon", slot
        if any(k in itype for k in ("shield", "cooler", "power plant", "quantum", "thruster", "radar", "mining laser", "salvage", "tractor", "paint", "livery", "component", "mount")):
            return "ship_part", ""

    cat = classify_item_category(name)
    if cat == "cargo" and any(k in kh for k in ("drink_", "food_", "consumable_", "healing", "medpen")):
        cat = "medical"
    elif cat == "cargo" and any(k in kh for k in ("armor_", "helmet_", "undersuit_", "backpack_")):
        cat = "armor"
    return cat, slot


def _is_clean_p4k_item(key_suffix: str, name: str, desc: str) -> bool:
    """Filtra placeholders internos, testes de dev e textos inválidos do global.ini."""
    if not name or len(name) < 3 or len(name) > 85:
        return False
    low_n = name.lower()
    low_k = key_suffix.lower()
    if any(bad in low_n for bad in ("[ph]", "placeholder", "<=", "test ", "debug", "todo", "do not use", "template", "uninitialized", "temp_", "_ph")):
        return False
    if any(bad in low_k for bad in ("test_", "_test", "placeholder", "debug_", "dev_", "npc_only")):
        return False
    if name.startswith(("@", "[", "{", "<", "_")) or "=" in name:
        return False
    # Só aceita itens reais que tenham descrição útil (estatísticas ou texto real)
    if not desc or len(desc.strip()) < 12:
        return False
    if "[ph]" in desc.lower() or "placeholder" in desc.lower():
        return False
    return True


def _extract_global_ini_from_p4k(p4k_path: Path) -> str:
    """Lê Data/Localization/english/global.ini diretamente do Data.p4k (ZIP64 + ZSTD, apenas leitura!)."""
    if _zstd is None:
        raise RuntimeError("Biblioteca 'zstandard' não instalada para descomprimir o Data.p4k.")
    if not p4k_path.is_file():
        raise FileNotFoundError(f"Data.p4k não encontrado em: {p4k_path}")

    fsize = p4k_path.stat().st_size
    with open(p4k_path, "rb") as f:
        tail_sz = min(131072, fsize)
        f.seek(fsize - tail_sz)
        tail = f.read(tail_sz)
        eocd64_pos = tail.rfind(b"PK\x06\x06")
        if eocd64_pos == -1:
            raise RuntimeError("Cabeçalho ZIP64 (PK0606) não encontrado no Data.p4k.")
        _, cd_size, cd_offset = struct.unpack_from("<QQQ", tail, eocd64_pos + 32)
        f.seek(cd_offset)
        cd = f.read(cd_size)

        pos = 0
        n = len(cd)
        target_lower = "data/localization/english/global.ini"
        while pos + 46 <= n:
            if cd[pos : pos + 4] != b"PK\x01\x02":
                break
            method = struct.unpack_from("<H", cd, pos + 10)[0]
            comp_sz, uncomp_sz, fname_len, extra_len, comment_len = struct.unpack_from("<IIHHH", cd, pos + 20)
            lhoff = struct.unpack_from("<I", cd, pos + 42)[0]
            fname = cd[pos + 46 : pos + 46 + fname_len].decode("utf-8", errors="replace").replace("\\", "/")
            extra = cd[pos + 46 + fname_len : pos + 46 + fname_len + extra_len]
            pos += 46 + fname_len + extra_len + comment_len

            if fname.lower() == target_lower:
                real_uncomp, real_comp, real_lhoff = uncomp_sz, comp_sz, lhoff
                ep = 0
                while ep + 4 <= len(extra):
                    etag, esz = struct.unpack_from("<HH", extra, ep)
                    if etag == 0x0001 and esz >= 8:
                        vals = struct.unpack_from(f"<{esz // 8}Q", extra, ep + 4)
                        idx = 0
                        if uncomp_sz == 0xFFFFFFFF and idx < len(vals):
                            real_uncomp = vals[idx]
                            idx += 1
                        if comp_sz == 0xFFFFFFFF and idx < len(vals):
                            real_comp = vals[idx]
                            idx += 1
                        if lhoff == 0xFFFFFFFF and idx < len(vals):
                            real_lhoff = vals[idx]
                            idx += 1
                    ep += 4 + esz

                f.seek(real_lhoff)
                lh = f.read(30)
                lh_flen, lh_elen = struct.unpack_from("<HH", lh, 26)
                f.seek(real_lhoff + 30 + lh_flen + lh_elen)
                comp_data = f.read(real_comp)
                if method == 100:
                    dctx = _zstd.ZstdDecompressor()
                    raw = dctx.decompress(comp_data, max_output_size=max(real_uncomp + 4096, 32 * 1024 * 1024))
                elif method == 0:
                    raw = comp_data
                else:
                    import zlib
                    raw = zlib.decompress(comp_data, -15)
                return raw.decode("utf-8-sig", errors="replace")

    raise RuntimeError("Ficheiro Data/Localization/english/global.ini não encontrado dentro do Data.p4k.")


class StarCitizenItemCatalog:
    """Base de dados persistente de itens Star Citizen (Data.p4k + Fandom Wiki + StarCitizen.tools)."""

    def __init__(self, exports_dir: Path) -> None:
        self.exports_dir = Path(exports_dir)
        self.cache_file = self.exports_dir / "catalog_cache.json"
        self.images_dir = self.exports_dir / "catalog_images"
        self._lock = threading.Lock()
        self._items_by_key: dict[str, dict] = {}
        self._meta: dict = {
            "p4k_synced_at": "",
            "wiki_synced_at": "",
            "p4k_count": 0,
            "wiki_count": 0,
            "syncing": False,
            "status_msg": "Catálogo pronto — clica em 'Extrair do Jogo (Data.p4k)' ou 'Sincronizar Wiki Imagens'.",
        }
        self._load_cache()

    def _load_cache(self) -> None:
        if not self.cache_file.is_file():
            return
        try:
            data = json.loads(self.cache_file.read_text(encoding="utf-8"))
            raw_items = data.get("items") or []
            by_key: dict[str, dict] = {}
            for it in raw_items:
                if not isinstance(it, dict) or not it.get("name"):
                    continue
                nk = _norm_key(it["name"])
                if nk:
                    by_key[nk] = it
            with self._lock:
                self._items_by_key = by_key
                meta = data.get("meta") or {}
                self._meta["p4k_synced_at"] = str(meta.get("p4k_synced_at") or "")
                self._meta["wiki_synced_at"] = str(meta.get("wiki_synced_at") or "")
                self._meta["p4k_count"] = int(meta.get("p4k_count") or 0)
                self._meta["wiki_count"] = int(meta.get("wiki_count") or 0)
                if by_key:
                    n_img = sum(1 for v in by_key.values() if v.get("image_url") or v.get("local_image"))
                    self._meta["status_msg"] = f"📚 Catálogo carregado: {len(by_key):,} itens ({n_img:,} com imagem)."
        except Exception:
            pass

    def _save_cache(self) -> None:
        try:
            self.exports_dir.mkdir(parents=True, exist_ok=True)
            with self._lock:
                items = sorted(self._items_by_key.values(), key=lambda x: str(x.get("name", "")).lower())
                meta_out = {
                    "p4k_synced_at": self._meta.get("p4k_synced_at", ""),
                    "wiki_synced_at": self._meta.get("wiki_synced_at", ""),
                    "p4k_count": self._meta.get("p4k_count", 0),
                    "wiki_count": self._meta.get("wiki_count", 0),
                }
            payload = {"version": "1.0", "meta": meta_out, "items": items}
            self.cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def get_summary(self) -> dict:
        with self._lock:
            total = len(self._items_by_key)
            with_img = sum(1 for v in self._items_by_key.values() if v.get("image_url") or v.get("local_image"))
            return {
                "total": total,
                "with_image": with_img,
                "p4k_synced_at": self._meta.get("p4k_synced_at", ""),
                "wiki_synced_at": self._meta.get("wiki_synced_at", ""),
                "syncing": bool(self._meta.get("syncing", False)),
                "status_msg": str(self._meta.get("status_msg", "")),
            }

    def set_status(self, msg: str, syncing: Optional[bool] = None) -> None:
        with self._lock:
            self._meta["status_msg"] = msg
            if syncing is not None:
                self._meta["syncing"] = bool(syncing)

    def resolve_local_image_path(self, filename: str) -> Optional[Path]:
        safe = os.path.basename(str(filename or ""))
        if not safe or ".." in safe:
            return None
        cand = self.images_dir / safe
        return cand if cand.is_file() else None

    def _merge_entry_unlocked(
        self,
        name: str,
        description: str = "",
        category: str = "",
        slot: str = "",
        image_url: str = "",
        local_image: str = "",
        wiki_url: str = "",
        source: str = "p4k",
    ) -> dict:
        nk = _norm_key(name)
        existing = self._items_by_key.get(nk)
        if existing:
            # Preserva sempre a descrição mais rica (ex.: stats do Data.p4k) e imagens válidas
            if description and (len(description) > len(existing.get("description", "")) or source == "p4k"):
                existing["description"] = description
            if category and (not existing.get("category") or existing.get("category") == "cargo"):
                existing["category"] = category
            if slot and slot in ALL_LOADOUT_SLOTS and not existing.get("slot"):
                existing["slot"] = slot
            if image_url and _is_valid_real_image_url(image_url) and not existing.get("image_url"):
                existing["image_url"] = image_url
            if local_image:
                existing["local_image"] = local_image
            if wiki_url and not existing.get("wiki_url"):
                existing["wiki_url"] = wiki_url
            srcs = set(str(existing.get("source") or "").split("+")) - {""}
            srcs.add(source)
            existing["source"] = "+".join(sorted(srcs))
            return existing

        cat = category or classify_item_category(name)
        sl = slot if slot in ALL_LOADOUT_SLOTS else infer_loadout_slot(name, description)
        entry = {
            "key": nk,
            "name": name.strip(),
            "category": cat,
            "slot": sl,
            "description": description.strip(),
            "image_url": image_url if _is_valid_real_image_url(image_url) else "",
            "local_image": local_image,
            "wiki_url": wiki_url,
            "source": source,
        }
        self._items_by_key[nk] = entry
        return entry

    # -------------------- 1. EXTRAÇÃO DA PASTA DO JOGO (Data.p4k) --------------------
    def sync_from_game_p4k(
        self,
        sc_live_dir: str,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> tuple[bool, str]:
        p4k = Path(sc_live_dir) / "Data.p4k" if sc_live_dir else Path("")
        if not p4k.is_file():
            msg = f"Data.p4k não encontrado em '{sc_live_dir}'. Configura a pasta StarCitizen\\LIVE."
            self.set_status(f"⚠️ {msg}", syncing=False)
            return False, msg

        self.set_status("🎮 A ler Data.p4k (Data/Localization/english/global.ini)...", syncing=True)
        if progress_cb:
            progress_cb("🎮 A ler índice do Data.p4k...")
        try:
            raw_txt = _extract_global_ini_from_p4k(p4k)
        except Exception as e:
            msg = f"Erro ao ler Data.p4k: {e}"
            self.set_status(f"⚠️ {msg}", syncing=False)
            return False, msg

        names: dict[str, str] = {}
        descs: dict[str, str] = {}
        for ln in raw_txt.splitlines():
            if "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            kl = k.strip().lower()
            if kl.startswith("item_name"):
                names[kl[9:]] = v.strip()
            elif kl.startswith("item_desc"):
                descs[kl[9:]] = v.strip().replace("\\n", "\n")

        added = 0
        with self._lock:
            for ks, nm in names.items():
                ds = descs.get(ks, "")
                if not _is_clean_p4k_item(ks, nm, ds):
                    continue
                cat, sl = _classify_from_p4k(nm, ds, ks)
                self._merge_entry_unlocked(
                    name=nm,
                    description=ds,
                    category=cat,
                    slot=sl,
                    source="p4k",
                )
                added += 1
            self._meta["p4k_synced_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            self._meta["p4k_count"] = added
            total = len(self._items_by_key)
            with_img = sum(1 for v in self._items_by_key.values() if v.get("image_url") or v.get("local_image"))
            msg = f"✅ Data.p4k sincronizado! {added:,} itens oficiais extraídos do jogo ({total:,} no catálogo • {with_img:,} c/ imagem)."
            self._meta["status_msg"] = msg
            self._meta["syncing"] = False

        self._save_cache()
        return True, msg

    # -------------------- 2. SINCRONIZAÇÃO FANDOM WIKI (IMAGENS + LISTAS) --------------------
    @staticmethod
    def _extract_fandom_list_titles(page_name: str) -> list[str]:
        url = f"{FANDOM_API_URL}?action=parse&page={urllib.parse.quote(page_name)}&redirects=1&prop=text&format=json"
        data = _http_get_json(url, timeout=18.0)
        raw_html = (data.get("parse") or {}).get("text", {}).get("*", "")
        titles: list[str] = []
        seen: set[str] = set()
        for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", raw_html, flags=re.DOTALL | re.IGNORECASE):
            tds = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, flags=re.DOTALL | re.IGNORECASE)
            if not tds:
                continue
            found = None
            for cell in tds[:2]:
                for m in re.finditer(r'<a\s+[^>]*href="/wiki/([^"#:]+)"[^>]*title="([^"]+)"', cell):
                    t = html.unescape(m.group(2)).strip()
                    if t and not t.lower().startswith(("file:", "category:", "template:", "special:")):
                        found = t
                        break
                if found:
                    break
            if found:
                k = found.lower()
                if k not in seen:
                    seen.add(k)
                    titles.append(found)
        return titles

    def sync_from_fandom_wiki(
        self,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> tuple[bool, str]:
        self.set_status("🌐 A obter listas oficiais de starcitizen.fandom.com...", syncing=True)
        total_items_seen = 0
        total_imgs_found = 0

        try:
            for idx_l, (page_name, default_cat, label_pt) in enumerate(FANDOM_CATALOG_LISTS, 1):
                st_msg = f"🌐 Wiki ({idx_l}/{len(FANDOM_CATALOG_LISTS)}): a ler {label_pt}..."
                self.set_status(st_msg, syncing=True)
                if progress_cb:
                    progress_cb(st_msg)
                try:
                    titles = self._extract_fandom_list_titles(page_name)
                except Exception:
                    continue
                if not titles:
                    continue

                # Consulta em lotes de 40 páginas (muito rápido na API MediaWiki!)
                batch_sz = 40
                for start in range(0, len(titles), batch_sz):
                    chunk = titles[start : start + batch_sz]
                    q_titles = "|".join(urllib.parse.quote(t) for t in chunk)
                    api_url = (
                        f"{FANDOM_API_URL}?action=query&titles={q_titles}&redirects=1"
                        f"&prop=pageimages|extracts&exintro=1&explaintext=1&exsentences=3"
                        f"&pithumbsize=260&format=json"
                    )
                    try:
                        res = _http_get_json(api_url, timeout=18.0)
                    except Exception:
                        continue
                    pages = (res.get("query") or {}).get("pages", {})
                    with self._lock:
                        for pinfo in pages.values():
                            if not isinstance(pinfo, dict) or pinfo.get("missing") is not None:
                                continue
                            title = html.unescape(str(pinfo.get("title") or "")).strip()
                            if not title:
                                continue
                            thumb = str((pinfo.get("thumbnail") or {}).get("source") or "").strip()
                            if not _is_valid_real_image_url(thumb):
                                thumb = ""
                            extract = str(pinfo.get("extract") or "").strip()
                            wiki_url = f"https://starcitizen.fandom.com/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
                            cat = classify_item_category(title)
                            if cat == "cargo" and default_cat:
                                cat = default_cat
                            sl = infer_loadout_slot(title, extract)
                            self._merge_entry_unlocked(
                                name=title,
                                description=extract,
                                category=cat,
                                slot=sl,
                                image_url=thumb,
                                wiki_url=wiki_url,
                                source="fandom",
                            )
                            total_items_seen += 1
                            if thumb:
                                total_imgs_found += 1

            with self._lock:
                self._meta["wiki_synced_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                self._meta["wiki_count"] = total_items_seen
                total = len(self._items_by_key)
                with_img = sum(1 for v in self._items_by_key.values() if v.get("image_url") or v.get("local_image"))
                msg = (
                    f"✅ Fandom Wiki sincronizada! {total_items_seen:,} itens verificados "
                    f"({total_imgs_found:,} imagens obtidas • Total catálogo: {total:,} itens / {with_img:,} c/ imagem)."
                )
                self._meta["status_msg"] = msg
                self._meta["syncing"] = False

            self._save_cache()
            return True, msg
        except Exception as e:
            msg = f"Erro ao sincronizar Fandom Wiki: {e}"
            self.set_status(f"⚠️ {msg}", syncing=False)
            return False, msg

    # -------------------- 3. PESQUISA & RESOLUÇÃO ON-DEMAND (FANDOM + SC.TOOLS) --------------------
    def lookup_official_info(self, item_name: str) -> Optional[dict]:
        """Lookup instantâneo em memória (0 ms) para enriquecer Modo Rato / OCR."""
        nk = _norm_key(item_name)
        if not nk:
            return None
        with self._lock:
            hit = self._items_by_key.get(nk)
            if hit:
                return dict(hit)
            # Tenta correspondência por prefixo / nome base (ex.: "Morozov-SH Helmet" -> "Morozov-SH Helmet Redshift")
            tokens = [t for t in nk.split() if len(t) >= 2]
            if not tokens:
                return None
            best = None
            best_score = 0.0
            for k, v in self._items_by_key.items():
                if nk in k or k in nk:
                    bonus = 0.25 if (v.get("image_url") or v.get("local_image")) else 0.0
                    sc = (min(len(nk), len(k)) / max(len(nk), len(k))) + bonus
                    if sc > best_score:
                        best_score = sc
                        best = v
            return dict(best) if (best and best_score >= 0.62) else None

    def _query_mediawiki_image(self, api_url: str, item_name: str, wiki_host: str) -> Optional[dict]:
        """Pesquisa 1 item numa API MediaWiki (starcitizen.fandom.com ou starcitizen.tools)."""
        q_tokens = {t for t in _norm_key(item_name).split() if len(t) >= 2}
        if not q_tokens:
            return None

        # 1) Tenta título exato primeiro
        for cand_title in (item_name.strip(), item_name.strip().replace(" ", "_")):
            try:
                u = (
                    f"{api_url}?action=query&titles={urllib.parse.quote(cand_title)}&redirects=1"
                    f"&prop=pageimages|extracts&exintro=1&explaintext=1&exsentences=3&pithumbsize=280&format=json"
                )
                d = _http_get_json(u, timeout=10.0)
                for pinfo in (d.get("query") or {}).get("pages", {}).values():
                    if not isinstance(pinfo, dict) or pinfo.get("missing") is not None:
                        continue
                    thumb = str((pinfo.get("thumbnail") or {}).get("source") or "").strip()
                    if _is_valid_real_image_url(thumb):
                        title = html.unescape(str(pinfo.get("title") or item_name))
                        return {
                            "title": title,
                            "image_url": thumb,
                            "description": str(pinfo.get("extract") or "").strip(),
                            "wiki_url": f"https://{wiki_host}/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                        }
            except Exception:
                pass
            break

        # 2) Fallback: generator=search exigindo sobreposição de tokens no título devolvido
        try:
            u = (
                f"{api_url}?action=query&generator=search&gsrsearch={urllib.parse.quote(item_name)}&gsrlimit=4"
                f"&prop=pageimages|extracts&exintro=1&explaintext=1&exsentences=3&pithumbsize=280&format=json"
            )
            d = _http_get_json(u, timeout=10.0)
            pages = sorted(
                (d.get("query") or {}).get("pages", {}).values(),
                key=lambda x: int(x.get("index", 99)),
            )
            for pinfo in pages:
                if not isinstance(pinfo, dict):
                    continue
                title = html.unescape(str(pinfo.get("title") or ""))
                t_tokens = {t for t in _norm_key(title).split() if len(t) >= 2}
                if not t_tokens:
                    continue
                overlap = len(q_tokens & t_tokens)
                if overlap == 0 or (len(q_tokens) >= 2 and overlap / len(q_tokens) < 0.5):
                    continue
                thumb = str((pinfo.get("thumbnail") or {}).get("source") or "").strip()
                if _is_valid_real_image_url(thumb):
                    return {
                        "title": title,
                        "image_url": thumb,
                        "description": str(pinfo.get("extract") or "").strip(),
                        "wiki_url": f"https://{wiki_host}/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                    }
        except Exception:
            pass
        return None

    def download_image_locally(self, image_url: str, item_name: str) -> str:
        """Descarrega imagem remota da Wiki para cache local (catalog_images/) e devolve o nome do ficheiro."""
        if not _is_valid_real_image_url(image_url):
            return ""
        self.images_dir.mkdir(parents=True, exist_ok=True)
        url_hash = hashlib.md5(image_url.encode("utf-8", errors="ignore")).hexdigest()[:12]
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", item_name).strip("_")[:34] or "item"
        low = image_url.lower()
        ext = ".webp" if ".webp" in low else (".png" if ".png" in low else ".jpg")
        fname = f"cat_{slug}_{url_hash}{ext}"
        out_path = self.images_dir / fname
        if out_path.is_file() and out_path.stat().st_size > 200:
            return fname
        try:
            req = urllib.request.Request(
                image_url,
                headers={
                    "User-Agent": _USER_AGENT,
                    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                    "Referer": "https://starcitizen.fandom.com/",
                },
            )
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                raw = resp.read()
            if len(raw) < 200:
                return ""
            out_path.write_bytes(raw)
            return fname
        except Exception:
            return ""

    def resolve_item_online(self, item_name: str, download_local: bool = True) -> Optional[dict]:
        """Resolve imagem real + descrição de 1 item (Cache -> Fandom Wiki -> StarCitizen.tools)."""
        clean_name = str(item_name or "").strip()
        if not clean_name:
            return None

        existing = self.lookup_official_info(clean_name)
        img_url = (existing or {}).get("image_url", "")
        local_img = (existing or {}).get("local_image", "")
        desc = (existing or {}).get("description", "")
        wiki_url = (existing or {}).get("wiki_url", "")
        src = "cache"

        if not img_url:
            hit = self._query_mediawiki_image(FANDOM_API_URL, clean_name, "starcitizen.fandom.com")
            src = "fandom"
            if not hit:
                hit = self._query_mediawiki_image(SCTOOLS_API_URL, clean_name, "starcitizen.tools")
                src = "sctools"
            if hit:
                img_url = hit["image_url"]
                if not desc and hit.get("description"):
                    desc = hit["description"]
                if not wiki_url and hit.get("wiki_url"):
                    wiki_url = hit["wiki_url"]

        if download_local and img_url and not local_img:
            local_img = self.download_image_locally(img_url, clean_name)

        if img_url or desc or local_img:
            with self._lock:
                entry = self._merge_entry_unlocked(
                    name=clean_name,
                    description=desc,
                    image_url=img_url,
                    local_image=local_img,
                    wiki_url=wiki_url,
                    source=src if src != "cache" else "fandom",
                )
            self._save_cache()
            return self._to_public_item(entry)
        return self._to_public_item(existing) if existing else None

    def _to_public_item(self, it: dict) -> dict:
        local_img = str(it.get("local_image") or "").strip()
        thumb_url = ""
        if local_img and (self.images_dir / local_img).is_file():
            thumb_url = f"/api/star-inventory/catalog-img?file={urllib.parse.quote(local_img)}"
        elif it.get("image_url"):
            thumb_url = str(it["image_url"])
        return {
            "key": it.get("key", _norm_key(it.get("name", ""))),
            "name": it.get("name", ""),
            "category": it.get("category", "cargo"),
            "slot": it.get("slot", ""),
            "description": it.get("description", ""),
            "image_url": it.get("image_url", ""),
            "local_image": local_img,
            "thumb_url": thumb_url,
            "wiki_url": it.get("wiki_url", ""),
            "source": it.get("source", ""),
        }

    def search(
        self,
        query: str = "",
        category: str = "all",
        only_with_image: bool = False,
        limit: int = 60,
    ) -> dict:
        q = _norm_key(query)
        cat = str(category or "all").strip().lower()
        lim = max(1, min(200, int(limit or 60)))

        with self._lock:
            vals = list(self._items_by_key.values())
            summary = {
                "total": len(vals),
                "with_image": sum(1 for v in vals if v.get("image_url") or v.get("local_image")),
                "p4k_synced_at": self._meta.get("p4k_synced_at", ""),
                "wiki_synced_at": self._meta.get("wiki_synced_at", ""),
                "syncing": bool(self._meta.get("syncing", False)),
                "status_msg": str(self._meta.get("status_msg", "")),
            }

        scored: list[tuple[int, str, dict]] = []
        for v in vals:
            if cat != "all" and v.get("category") != cat:
                continue
            has_img = bool(v.get("image_url") or v.get("local_image"))
            if only_with_image and not has_img:
                continue
            nk = v.get("key") or _norm_key(v.get("name", ""))
            if q:
                desc_l = str(v.get("description") or "").lower()
                if q in nk:
                    rank = 0 if nk.startswith(q) else 1
                elif q in desc_l:
                    rank = 2
                else:
                    continue
            else:
                rank = 0
            # Prioriza itens com imagem real no topo dos resultados
            img_rank = 0 if has_img else 1
            scored.append((rank * 2 + img_rank, str(v.get("name", "")).lower(), v))

        scored.sort(key=lambda x: (x[0], x[1]))
        items_out = [self._to_public_item(x[2]) for x in scored[:lim]]
        return {
            "summary": summary,
            "matched": len(scored),
            "items": items_out,
        }
