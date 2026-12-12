"""Fan platform for DomoLink Électroménager."""
from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_SET_OPTION,
    CMD_SET_PROGRAM,
    CMD_START,
    CMD_STOP,
    DOMAIN,
)
from .coordinator import DomoLinkElectroCoordinator
from .entity import DomoLinkElectroEntity
from .models import ApplianceCategory


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DomoLink Électroménager fan/air-treatment entities."""
    registry = hass.data[DOMAIN]["registry"]
    coordinator: DomoLinkElectroCoordinator = registry.get_coordinator(entry.entry_id)

    entities = [
        DomoLinkAirTreatmentFan(coordinator, uid)
        for uid, device in (coordinator.data or {}).items()
        if device.category == ApplianceCategory.AIR_TREATMENT
    ]
    async_add_entities(entities)


class DomoLinkAirTreatmentFan(DomoLinkElectroEntity, FanEntity):
    """Fan entity for air purifiers, humidifiers, and fans."""

    _attr_name = None

    def __init__(
        self, coordinator: DomoLinkElectroCoordinator, appliance_uid: str
    ) -> None:
        super().__init__(coordinator, appliance_uid, "fan")

    @property
    def supported_features(self) -> FanEntityFeature:
        features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        dev = self.appliance
        if dev is not None:
            if dev.extra.get("speed_pct") is not None:
                features |= FanEntityFeature.SET_SPEED
            if dev.supported_programs:
                features |= FanEntityFeature.PRESET_MODE
        return features

    @property
    def is_on(self) -> bool | None:
        dev = self.appliance
        if dev is None:
            return None
        if dev.is_on is not None:
            return dev.is_on
        return dev.state == "running"

    @property
    def percentage(self) -> int | None:
        dev = self.appliance
        if dev is None:
            return None
        val = dev.extra.get("speed_pct")
        return int(val) if val is not None else None

    @property
    def preset_mode(self) -> str | None:
        dev = self.appliance
        if dev is None:
            return None
        return dev.program_name

    @property
    def preset_modes(self) -> list[str] | None:
        dev = self.appliance
        if dev is None or not dev.supported_programs:
            return None
        return list(dev.supported_programs)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        dev = self.appliance
        cmd = CMD_POWER_ON if (dev is not None and dev.supports_power) else CMD_START
        await self.coordinator.async_execute_command(self._appliance_uid, cmd)
        if percentage is not None:
            await self.async_set_percentage(percentage)
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)

    async def async_turn_off(self, **kwargs: Any) -> None:
        dev = self.appliance
        cmd = CMD_POWER_OFF if (dev is not None and dev.supports_power) else CMD_STOP
        await self.coordinator.async_execute_command(self._appliance_uid, cmd)

    async def async_set_percentage(self, percentage: int) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid,
            CMD_SET_OPTION,
            {"option": "speed_pct", "value": percentage},
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self.coordinator.async_execute_command(
            self._appliance_uid,
            CMD_SET_PROGRAM,
            {"program": preset_mode},
        )
