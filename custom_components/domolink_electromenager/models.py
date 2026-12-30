"""Unified data models and multi-brand registry for DomoLink Électroménager."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class ApplianceCategory(StrEnum):
    """Normalized appliance and multimedia categories across all brands."""

    LAUNDRY = "laundry"
    DISHWASHER = "dishwasher"
    COOKING = "cooking"
    REFRIGERATION = "refrigeration"
    COFFEE = "coffee"
    ROBOT_VACUUM = "robot_vacuum"
    LAWN_MOWER = "lawn_mower"
    AIR_TREATMENT = "air_treatment"
    TV = "tv"
    PROJECTOR = "projector"
    AVR = "avr"
    AUDIO = "audio"
    OTHER = "other"


MULTIMEDIA_CATEGORIES: frozenset[ApplianceCategory] = frozenset(
    {
        ApplianceCategory.TV,
        ApplianceCategory.PROJECTOR,
        ApplianceCategory.AVR,
        ApplianceCategory.AUDIO,
    }
)


CATEGORY_LABELS_FR: dict[str, str] = {
    ApplianceCategory.LAUNDRY: "Lavage & Séchage",
    ApplianceCategory.DISHWASHER: "Lave-vaisselle",
    ApplianceCategory.COOKING: "Cuisson & Cuisine",
    ApplianceCategory.REFRIGERATION: "Froid & Cave à vin",
    ApplianceCategory.COFFEE: "Café & Boissons",
    ApplianceCategory.ROBOT_VACUUM: "Robots Aspirateurs",
    ApplianceCategory.LAWN_MOWER: "Tondeuses Robots",
    ApplianceCategory.AIR_TREATMENT: "Traitement de l'air",
    ApplianceCategory.TV: "TV & Écrans",
    ApplianceCategory.PROJECTOR: "Vidéoprojecteurs",
    ApplianceCategory.AVR: "Amplis & Home-Cinéma",
    ApplianceCategory.AUDIO: "Audio & Enceintes Hi-Fi",
    ApplianceCategory.OTHER: "Autres appareils",
}


@dataclass(slots=True)
class ConsumableItem:
    """Consumable / maintenance indicator."""

    key: str
    label: str
    remaining_pct: int
    status: str = "ok"  # "ok" | "warning" | "replace"
    resettable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ApplianceAlert:
    """Active appliance alert or warning."""

    code: str
    severity: str  # "info" | "warning" | "critical"
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ApplianceDevice:
    """Normalized representation of any connected home appliance."""

    uid: str
    entry_id: str
    native_id: str
    brand: str
    brand_display: str
    adapter: str
    model: str
    name: str
    category: ApplianceCategory
    room: str | None = None
    connection_mode: str = "cloud_rest"  # "local" | "cloud_mqtt" | "cloud_ws" | "cloud_rest"
    online: bool = True

    # Normalized operational state
    state: str = "idle"
    program_name: str | None = None
    program_phase: str | None = None
    progress_pct: int | None = None
    remaining_seconds: int | None = None
    elapsed_seconds: int | None = None
    delay_start_seconds: int | None = None

    # Common cycle parameters
    target_temp: float | None = None
    current_temp: float | None = None
    min_temp: float | None = None
    max_temp: float | None = None
    spin_speed: str | None = None
    dryness_level: str | None = None

    # Control capabilities
    supports_power: bool = False
    is_on: bool | None = None
    supports_start_pause: bool = False
    supports_stop: bool = False
    supports_delay_start: bool = False
    remote_start_ready: bool | None = None
    child_lock: bool | None = None
    door_open: bool | None = None
    supported_programs: list[str] = field(default_factory=list)
    supported_options: dict[str, list[str]] = field(default_factory=dict)

    # Energy, water, consumables & alerts
    power_w: float | None = None
    energy_kwh_cycle: float | None = None
    energy_kwh_total: float | None = None
    water_l_cycle: float | None = None
    consumables: list[ConsumableItem] = field(default_factory=list)
    alerts: list[ApplianceAlert] = field(default_factory=list)

    # Brand/category-specific telemetry (zones, air quality, robot dock/map, etc.)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize appliance for WebSocket/HTTP panel payload."""
        data = asdict(self)
        data["category"] = str(self.category)
        data["category_label"] = CATEGORY_LABELS_FR.get(self.category, "Autres")
        return data


class ApplianceRegistry:
    """Central multi-brand, multi-entry registry feeding the unified DomoLink panel."""

    def __init__(self) -> None:
        self._coordinators: dict[str, Any] = {}

    def register_coordinator(self, entry_id: str, coordinator: Any) -> None:
        self._coordinators[entry_id] = coordinator

    def unregister_coordinator(self, entry_id: str) -> None:
        self._coordinators.pop(entry_id, None)

    def get_coordinator(self, entry_id: str) -> Any | None:
        return self._coordinators.get(entry_id)

    @property
    def entry_count(self) -> int:
        return len(self._coordinators)

    def all_appliances(self) -> list[ApplianceDevice]:
        items: list[ApplianceDevice] = []
        for coord in self._coordinators.values():
            if coord.data:
                items.extend(coord.data.values())
        return items

    def any_sidebar_enabled(self) -> bool:
        for coord in self._coordinators.values():
            if getattr(coord, "show_sidebar_panel", True):
                return True
        return False

    def build_dashboard_payload(self) -> dict[str, Any]:
        """Build complete dashboard payload with grouping metadata and KPIs."""
        appliances = self.all_appliances()
        active_states = {"running", "delayed", "cleaning", "preheating"}
        active_count = sum(1 for a in appliances if a.state in active_states)
        total_power_w = round(sum(a.power_w or 0.0 for a in appliances), 1)
        alert_count = sum(len(a.alerts) for a in appliances) + sum(
            1 for a in appliances for c in a.consumables if c.remaining_pct <= 15
        )
        rooms = sorted({a.room or "Non assigné" for a in appliances})
        brands = sorted({a.brand_display for a in appliances})
        categories = sorted({str(a.category) for a in appliances})

        return {
            "kpis": {
                "total": len(appliances),
                "active": active_count,
                "total_power_w": total_power_w,
                "alerts": alert_count,
                "brands_count": len(brands),
            },
            "facets": {
                "rooms": rooms,
                "brands": brands,
                "categories": categories,
            },
            "appliances": [a.to_dict() for a in appliances],
        }
