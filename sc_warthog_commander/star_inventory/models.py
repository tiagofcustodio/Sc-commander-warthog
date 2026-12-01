"""Data models for Star Inventory screen regions, detections, and normalized items."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional

DetectionSource = Literal["ocr", "template", "hover", "auto_sweep", "manual", "import"]
ZoneType = Literal["ELEVATOR", "WAREHOUSE", "EQUIPPED", "SHIP", "UNKNOWN"]


def classify_item_category(name: str) -> str:
    """Classifica automaticamente itens do Star Citizen em categorias do SC COMMANDER."""
    low = str(name or "").lower()
    if any(k in low for k in ("helmet", "core", "arms", "legs", "undersuit", "backpack", "armor", "armour", "adp", "pembroke", "novikov", "morozov", "inquisitor", "lynx", "artimex", "paladin", "macflex", "venture", "beacon", "odyssey")):
        return "armor"
    if any(k in low for k in ("rifle", "pistol", "smg", "shotgun", "sniper", "lmg", "launcher", "railgun", "p4-ar", "p8-", "fs-9", "karna", "gallant", "custodian", "coda", "arclight", "lh86", "demeco", "s71", "arrow", "beh", "knife", "multi-tool", "multitool", "pyro ryt", "tractor", "maxlift", "medgun", "paramed")):
        return "weapon"
    if any(k in low for k in ("magazine", "mag ", "ammo", "battery", "cell", "grenade", "missile", "torpedo", "round", "shell", "cartridge")):
        return "ammo"
    if any(k in low for k in ("medpen", "hemozal", "roxaphen", "demexatrine", "resurgera", "opiophen", "oxypen", "medgel", "medical", "med ", "water", "cruz", "burrito", "ration", "drink", "food", "mre", "vestal")):
        return "medical"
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
    value_auec: int = 0
    item_id: str = ""

    def __post_init__(self) -> None:
        if not self.category:
            self.category = classify_item_category(self.name)
        if not self.description and self.details:
            self.description = " • ".join(str(d).strip() for d in self.details if str(d).strip())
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
            "zone": self.zone,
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
