"""Abstract base adapter and shared helpers for DomoLink Électroménager."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable

import aiohttp

from ..models import ApplianceAlert, ApplianceCategory, ApplianceDevice, ConsumableItem


class AdapterAuthError(Exception):
    """Raised when authentication or token refresh fails."""


class AdapterConnectionError(Exception):
    """Raised when cloud or local device communication fails."""


class BaseApplianceAdapter(ABC):
    """Base interface implemented by all 19 brand adapters."""

    brand_key: str = ""
    display_name: str = ""
    supports_local: bool = False

    def __init__(
        self,
        session: aiohttp.ClientSession,
        config: dict[str, Any],
        entry_id: str,
    ) -> None:
        self.session = session
        self.config = dict(config)
        self.entry_id = entry_id
        self.hass: Any = None

    @abstractmethod
    async def async_authenticate(self) -> dict[str, Any] | None:
        """Authenticate and optionally return updated token/session fields to persist."""

    @abstractmethod
    async def async_fetch_appliances(self) -> list[ApplianceDevice]:
        """Fetch all appliances and normalize them into ApplianceDevice instances."""

    @abstractmethod
    async def async_execute_command(
        self,
        appliance_id: str,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        """Execute a normalized command on a specific appliance."""

    async def async_start_push_listener(
        self,
        on_update: Callable[[ApplianceDevice], None],
    ) -> None:
        """Optional real-time push listener (MQTT / WebSocket / local)."""
        return None

    async def async_close(self) -> None:
        """Release any persistent connections (MQTT/WS/local sockets)."""
        return None

    def make_uid(self, native_id: str) -> str:
        return f"{self.entry_id}_{native_id}"

    @staticmethod
    def build_consumable(
        key: str,
        label: str,
        remaining_pct: int,
        resettable: bool = False,
    ) -> ConsumableItem:
        pct = max(0, min(100, int(remaining_pct)))
        status = "replace" if pct <= 10 else "warning" if pct <= 25 else "ok"
        return ConsumableItem(
            key=key,
            label=label,
            remaining_pct=pct,
            status=status,
            resettable=resettable,
        )

    @staticmethod
    def build_alert(code: str, severity: str, message: str) -> ApplianceAlert:
        return ApplianceAlert(code=code, severity=severity, message=message)

    @staticmethod
    def normalize_state(raw: str | None) -> str:
        if not raw:
            return "idle"
        val = str(raw).strip().lower()
        mapping = {
            "run": "running",
            "running": "running",
            "active": "running",
            "cleaning": "running",
            "washing": "running",
            "drying": "running",
            "brewing": "running",
            "cooking": "running",
            "pause": "paused",
            "paused": "paused",
            "delay": "delayed",
            "delayed": "delayed",
            "delayedstart": "delayed",
            "finished": "finished",
            "done": "finished",
            "complete": "finished",
            "docked": "docked",
            "returning": "running",
            "charging": "charging",
            "error": "error",
            "fault": "error",
            "offline": "offline",
            "disconnected": "offline",
            "ready": "idle",
            "standby": "idle",
            "off": "idle",
            "inactive": "idle",
        }
        return mapping.get(val, val if val in {"idle", "running", "paused", "delayed", "finished", "docked", "charging", "error", "offline"} else "idle")

    @staticmethod
    def infer_category(raw_type: str | None) -> ApplianceCategory:
        if not raw_type:
            return ApplianceCategory.OTHER
        val = raw_type.lower()
        if any(k in val for k in ("dishwasher", "dish", "dw")):
            return ApplianceCategory.DISHWASHER
        if any(k in val for k in ("washer", "dryer", "laundry", "styler", "shoedresser", "washtower", "wm", "td", "wd")):
            return ApplianceCategory.LAUNDRY
        if any(k in val for k in ("oven", "hob", "cooktop", "hood", "microwave", "airfryer", "thermomix", "cook", "range", "ov", "ih", "ho", "mw")):
            return ApplianceCategory.COOKING
        if any(k in val for k in ("fridge", "freezer", "refrigerator", "wine", "biofresh", "ref", "wc")):
            return ApplianceCategory.REFRIGERATION
        if any(k in val for k in ("coffee", "espresso", "barista")):
            return ApplianceCategory.COFFEE
        if any(k in val for k in ("robot", "vacuum", "cleaner", "mop", "roomba", "braava", "deebot", "roborock", "dreame", "narwal", "rvc")):
            return ApplianceCategory.ROBOT_VACUUM
        if any(k in val for k in ("air", "purifier", "humidifier", "dehumidifier", "fan", "dyson", "ac", "ap")):
            return ApplianceCategory.AIR_TREATMENT
        if any(k in val for k in ("projector", "beamer", "pjlink", "videoproject")):
            return ApplianceCategory.PROJECTOR
        if any(k in val for k in ("avr", "receiver", "ampli", "onkyo", "denon", "marantz", "pioneer", "integra", "homecinema")):
            return ApplianceCategory.AVR
        if any(k in val for k in ("speaker", "soundbar", "sonos", "devialet", "phantom", "dione", "mania", "musiccast", "heos", "audio", "hifi")):
            return ApplianceCategory.AUDIO
        if any(k in val for k in ("oic.d.tv", "television", "bravia", "webos", "smarttv", "qled", "oled", "uhd", "tv")):
            return ApplianceCategory.TV
        return ApplianceCategory.OTHER
