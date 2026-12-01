"""Data models for Star Inventory screen regions, detections, and normalized items."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional

DetectionSource = Literal["ocr", "template", "hover", "auto_sweep", "manual", "import"]
ZoneType = Literal["EQUIPPED", "BACKPACK", "EXTERNAL", "WAREHOUSE", "ELEVATOR", "SHIP", "UNKNOWN"]

ALL_LOADOUT_SLOTS = (
    "undersuit", "helmet", "visor", "core", "arms", "legs", "backpack",
    "primary1", "primary2", "sidearm", "multitool", "knife",
    "mag1", "mag2", "mag3", "mag4",
    "consumable1", "consumable2", "consumable3", "consumable4",
    "throwable1", "throwable2",
)


def _match_loadout_slot_text(text: str) -> str:
    if any(k in text for k in ("magazine", " mag", "mag ", "battery", "ammo", "cartridge")):
        return "mag1"
    if any(k in text for k in ("grenade", "frag", "emp ", "smoke ", "throwable")):
        return "throwable1"
    if any(k in text for k in ("medpen", "hemozal", "roxaphen", "demexatrine", "resurgera", "opiophen", "oxypen", "medgel")):
        return "consumable1"
    if any(k in text for k in ("undersuit", "flight suit", "flightsuit", "odyssey ii", "beacon undersuit", "stoneskin", "lamont", "pembroke suit")):
        return "undersuit"
    if any(k in text for k in ("helmet", "helm")):
        return "helmet"
    if any(k in text for k in ("visor", "glasses", "goggles", "eyewear")):
        return "visor"
    if any(k in text for k in ("backpack", "rucksack", "macflex rucksack", "ardent", "warden backpack", "csp-68", "sinkhole")):
        return "backpack"
    if any(k in text for k in ("core", "torso", "chest", "vest", "cuirass")):
        return "core"
    if any(k in text for k in ("arms", "arm armor", "bracer", "gauntlet")):
        return "arms"
    if any(k in text for k in ("legs", "leg armor", "greaves", "boots")):
        return "legs"
    if any(k in text for k in ("multi-tool", "multitool", "pyro ryt", "maxlift", "tractor beam", "paramed", "medgun")):
        return "multitool"
    if any(k in text for k in ("knife", "blade", "dagger", "tanto", "fsk-", "sawtooth")):
        return "knife"
    if any(k in text for k in ("pistol", "sidearm", "arclight", "lh86", "coda", "salvo", "s-38", "yubarev")):
        return "sidearm"
    if any(k in text for k in ("rifle", "smg", "shotgun", "sniper", "lmg", "launcher", "railgun", "p4-ar", "p8-", "fs-9", "karna", "gallant", "custodian", "demeco", "s71", "c54", "r97", "ravager", "arrowhead", "scalpel")):
        return "primary1"
    return ""


def infer_loadout_slot(name: str, description: str = "") -> str:
    """Infere o slot exato de equipamento do Star Citizen (Estilo 1 & Estilo 2) a partir do nome/descrição."""
    name_hit = _match_loadout_slot_text(str(name or "").lower())
    if name_hit:
        return name_hit
    if description:
        return _match_loadout_slot_text(str(description).lower())
    return ""


def classify_item_category(name: str) -> str:
    """Classifica automaticamente itens do Star Citizen em categorias do SC COMMANDER."""
    low = str(name or "").lower()
    if any(k in low for k in ("magazine", " mag", "mag ", "ammo", "battery", "cell", "grenade", "missile", "torpedo", "round", "shell", "cartridge")):
        return "ammo"
    if any(k in low for k in ("medpen", "hemozal", "roxaphen", "demexatrine", "resurgera", "opiophen", "oxypen", "medgel", "medical", "med ", "water", "cruz", "burrito", "ration", "drink", "food", "mre", "vestal", "lux", "bottle")):
        return "medical"
    if any(k in low for k in ("helmet", "core", "arms", "legs", "undersuit", "backpack", "armor", "armour", "visor", "adp", "pembroke", "novikov", "morozov", "inquisitor", "lynx", "artimex", "paladin", "macflex", "venture", "beacon", "odyssey")):
        return "armor"
    if any(k in low for k in ("rifle", "pistol", "smg", "shotgun", "sniper", "lmg", "launcher", "railgun", "p4-ar", "p8-", "fs-9", "karna", "gallant", "custodian", "coda", "arclight", "lh86", "demeco", "s71", "c54", "r97", "arrow", "beh", "knife", "multi-tool", "multitool", "pyro ryt", "tractor", "maxlift", "medgun", "paramed")):
        return "weapon"
    if any(k in low for k in ("shield", "cooler", "power plant", "quantum drive", "thruster", "repeater", "cannon", "gatling", "gimbal", "turret", "paint", "livery", "distortion", "attrition", "fr-66", "fr-76", "xl-1", "atlas", "vk-00", "js-300", "js-400")):
        return "ship_part"
    return "cargo"


@dataclass
class Region:
    """Rectangular screen region in virtual desktop coordinates."""

    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def to_dict(self) -> dict[str, int]:
        return {
            "left": int(self.left),
            "top": int(self.top),
            "width": int(self.width),
            "height": int(self.height),
        }

    @classmethod
    def from_dict(cls, data: dict[str, int]) -> "Region":
        return cls(
            left=int(data.get("left", 140)),
            top=int(data.get("top", 150)),
            width=int(data.get("width", 920)),
            height=int(data.get("height", 720)),
        )

    def to_mss(self) -> dict[str, int]:
        return self.to_dict()

    def to_bbox(self) -> tuple[int, int, int, int]:
        return (int(self.left), int(self.top), int(self.right), int(self.bottom))


@dataclass
class PanelRegions:
    """Auto-detected Freight Manager panels (Elevator = yellow, Warehouse = green)."""

    elevator: Optional[Region] = None
    warehouse: Optional[Region] = None


@dataclass
class TileBox:
    """A single item tile detected inside an Elevator or Warehouse grid."""

    x: int
    y: int
    w: int
    h: int
    zone: ZoneType
    quantity_hint: int = 1


@dataclass
class DetectedBox:
    """Visual bounding box detected inside a region."""

    x: int
    y: int
    w: int
    h: int
    label: str
    confidence: float
    source: DetectionSource
    zone: ZoneType = "UNKNOWN"


@dataclass
class InventoryItem:
    """Normalized Star Citizen inventory item parsed from OCR, icon match, or manual entry."""

    name: str
    quantity: int = 1
    zone: ZoneType = "UNKNOWN"
    registered_to_you: bool = False
    confidence: float = 0.0
    source: DetectionSource = "ocr"
    image_path: Optional[str] = None
    description: str = ""
    details: list[str] = field(default_factory=list)
    last_seen: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))
    category: str = ""
    slot: str = ""
    stat_badge: str = ""
    value_auec: int = 0
    item_id: str = ""
    quantity_detected: bool = False
    match_method: str = ""

    def __post_init__(self) -> None:
        if not self.category:
            self.category = classify_item_category(self.name)
        if not self.description and self.details:
            self.description = " • ".join(str(d).strip() for d in self.details if str(d).strip())
        if not self.slot:
            self.slot = infer_loadout_slot(self.name, self.description)
        if not self.item_id:
            self.item_id = f"si_{abs(hash((self.name, self.zone, self.image_path or ''))) % 10**9}"

    def to_dict(self) -> dict:
        desc = str(self.description or "").strip()
        if not desc and self.details:
            desc = " • ".join(str(d).strip() for d in self.details if str(d).strip())
        return {
            "id": self.item_id,
            "name": self.name,
            "description": desc,
            "quantity": int(max(1, self.quantity)),
            "quantity_detected": bool(self.quantity_detected),
            "match_method": str(self.match_method or ""),
            "zone": self.zone,
            "slot": self.slot or infer_loadout_slot(self.name, desc),
            "stat_badge": self.stat_badge,
            "category": self.category or classify_item_category(self.name),
            "value_auec": int(max(0, self.value_auec)),
            "registered_to_you": bool(self.registered_to_you),
            "confidence": round(float(self.confidence), 3),
            "source": self.source,
            "image_path": self.image_path,
            "details": list(self.details or []),
            "last_seen": self.last_seen,
        }


@dataclass
class ScanResult:
    """Output of a single OCR / vision analysis pass."""

    boxes: list[DetectedBox] = field(default_factory=list)
    items: list[InventoryItem] = field(default_factory=list)
    raw_texts: list[str] = field(default_factory=list)
    needs_hover_fallback: bool = False
    hover_box_rect: Optional[tuple[int, int, int, int]] = None
    ocr_ms: float = 0.0
    mode: Literal["auto", "hover"] = "auto"
